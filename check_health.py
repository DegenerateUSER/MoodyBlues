#!/usr/bin/env python3
"""
MoodyBlues Health Check Script

Verifies environment configuration and connectivity to external services.
Run this to diagnose setup issues before starting the application.
"""

import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv

load_dotenv()


def check_env_var(name):
    """Check if an environment variable is set."""
    value = os.getenv(name)
    status = "✓" if value else "✗"
    print(f"{status} {name}: {'Set' if value else 'Missing'}")
    return bool(value)


def main():
    print("=" * 60)
    print("MoodyBlues Health Check")
    print("=" * 60)

    all_good = True

    print("\n1. Environment Variables:")
    print("-" * 60)
    all_good &= check_env_var("DEEPGRAM_API_KEY")
    all_good &= check_env_var("GROQ_API_KEY")
    all_good &= check_env_var("AZURE_SUBSCRIPTION_ID")
    all_good &= check_env_var("SUPABASE_URL")
    all_good &= check_env_var("SUPABASE_KEY")

    print("\n2. Testing Supabase Connection:")
    print("-" * 60)
    try:
        from supabase import create_client
        supabase_url = os.getenv("SUPABASE_URL")
        supabase_key = os.getenv("SUPABASE_KEY")

        if not supabase_url or not supabase_key:
            print("✗ Supabase credentials missing")
            all_good = False
        else:
            client = create_client(supabase_url, supabase_key)
            # Try to query users table
            result = client.table("users").select("id").limit(1).execute()
            print(f"✓ Supabase connection successful")
            print(f"  - URL: {supabase_url[:30]}...")
            print(f"  - Response status: OK")
    except Exception as e:
        print(f"✗ Supabase connection failed:")
        print(f"  Error: {e}")
        print(f"  Hint: Check your SUPABASE_URL and SUPABASE_KEY in .env")
        all_good = False

    print("\n3. Testing Azure CLI:")
    print("-" * 60)
    try:
        import subprocess
        result = subprocess.run(
            ["az", "account", "show"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            print("✓ Azure CLI authenticated")
            # Parse subscription name if possible
            import json
            try:
                account = json.loads(result.stdout)
                print(f"  - Subscription: {account.get('name', 'N/A')}")
                print(f"  - ID: {account.get('id', 'N/A')[:20]}...")
            except:
                pass
        else:
            print("✗ Azure CLI not authenticated")
            print("  Hint: Run 'az login' to authenticate")
            all_good = False
    except FileNotFoundError:
        print("✗ Azure CLI not installed")
        print("  Hint: Install from https://docs.microsoft.com/cli/azure/install-azure-cli")
        all_good = False
    except Exception as e:
        print(f"✗ Azure CLI check failed: {e}")
        all_good = False

    print("\n4. Testing Python Dependencies:")
    print("-" * 60)
    try:
        import supabase
        print("✓ supabase-py installed")
    except ImportError:
        print("✗ supabase-py not installed")
        all_good = False

    try:
        import groq
        print("✓ groq installed")
    except ImportError:
        print("✗ groq not installed")
        all_good = False

    try:
        import azure.identity
        print("✓ azure-identity installed")
    except ImportError:
        print("✗ azure-identity not installed")
        all_good = False

    try:
        import deepgram
        print("✓ deepgram-sdk installed")
    except ImportError:
        print("✗ deepgram-sdk not installed")
        all_good = False

    print("\n" + "=" * 60)
    if all_good:
        print("✓ All checks passed! You're ready to run MoodyBlues.")
        print("\nStart the backend with:")
        print("  python -m uvicorn backend.main:app --reload")
    else:
        print("✗ Some checks failed. Review the errors above.")
        print("\nCommon fixes:")
        print("  1. Copy .env.example to .env and fill in your credentials")
        print("  2. Run: pip install -r requirements.txt")
        print("  3. Run: az login")
        print("  4. Check Supabase project status at https://supabase.com")
    print("=" * 60)

    return 0 if all_good else 1


if __name__ == "__main__":
    sys.exit(main())
