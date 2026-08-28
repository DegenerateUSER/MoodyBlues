#!/usr/bin/env python3
"""Offline deployment preflight. It never prints credentials."""

from __future__ import annotations

import asyncio
import shutil
import sys

from backend.config import settings
from backend.db import Database
from backend.rate_limit import RateLimiter


async def main() -> int:
    failures = settings.validation_errors()
    for failure in failures:
        print(f"✗ {failure}")

    database = Database(settings)
    try:
        await database.connect()
        print("✓ Supabase schema and credentials")
    except Exception as exc:
        failures.append("Supabase connection/schema check failed")
        print(f"✗ Supabase connection/schema: {type(exc).__name__}")

    limiter = RateLimiter(settings.REDIS_URL, fail_closed=True)
    try:
        await limiter.connect()
        print("✓ Distributed rate limiter")
    except Exception as exc:
        failures.append("Redis connection failed")
        print(f"✗ Redis: {type(exc).__name__}")
    finally:
        await limiter.close()

    if settings.AZURE_AUTH_METHOD == "default":
        print("✓ Azure workload identity mode selected")
    else:
        try:
            executable = shutil.which("az")
            if not executable:
                raise FileNotFoundError("Azure CLI is not installed")
            process = await asyncio.create_subprocess_exec(
                executable,
                "account",
                "show",
                "--output",
                "none",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                await asyncio.wait_for(process.communicate(), timeout=10)
            except TimeoutError:
                process.kill()
                await process.wait()
                raise
            if process.returncode:
                raise RuntimeError("Azure CLI is not authenticated")
            print("✓ Azure CLI authentication")
        except Exception as exc:
            failures.append("Azure CLI authentication failed")
            print(f"✗ Azure CLI: {type(exc).__name__}")

    if failures:
        print(f"\nPreflight failed with {len(set(failures))} issue(s).")
        return 1
    print("\nPreflight passed.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
