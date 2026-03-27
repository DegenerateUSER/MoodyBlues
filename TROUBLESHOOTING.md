# Troubleshooting Guide

This document addresses common errors and warnings you may encounter when running MoodyBlues.

## Issues and Solutions

### 1. Supabase Connection Error
**Error:** `ERROR:moodyblues:activity_log insert failed: [Errno 8] nodename nor servname provided, or not known`

**Cause:** Network/DNS resolution failure when connecting to Supabase.

**Solutions:**
- **Check your internet connection** - Ensure you can reach external services
- **Verify SUPABASE_URL** - Run this command to test:
  ```bash
  curl -I $(grep SUPABASE_URL= .env | cut -d= -f2)
  ```
- **Check Supabase project status** - Visit your Supabase dashboard to ensure the project is active
- **Verify .env format** - Ensure no trailing spaces or quotes around the URL:
  ```env
  SUPABASE_URL=https://your-project.supabase.co
  SUPABASE_KEY=your_key_here
  ```

### 2. Memory Not Initialized Warning
**Warning:** `WARNING:backend.memory.supabase:Memory not initialized, skipping add_message`

**Cause:** This is a consequence of the Supabase connection failure above.

**Impact:** Non-critical - the application continues to work but conversation history won't be persisted.

**Solution:** Fix the Supabase connection issue above.

### 3. Azure CLI Credential Warnings
**Warning:** `WARNING:azure.identity._internal.decorators:AzureCliCredential.get_token_info failed: Unexpected output from Azure CLI`

**Cause:** Known issue with Azure CLI on macOS where it returns empty output.

**Impact:** Non-critical - This is expected behavior and documented in `backend/config.py` line 27.

**Solutions:**
- **Ignore these warnings** - They don't affect functionality if you've run `az login`
- **Verify Azure login:**
  ```bash
  az account show
  ```
- **Re-login if needed:**
  ```bash
  az login
  ```

### 4. Groq API Rate Limiting
**Error:** `INFO:httpx:HTTP Request: POST https://api.groq.com/openai/v1/chat/completions "HTTP/1.1 429 Too Many Requests"`

**Cause:** You've exceeded Groq's free tier rate limits (typically 30 requests per minute).

**Solutions:**
- **Wait for the retry** - The SDK automatically retries with exponential backoff
- **Reduce request frequency** - Wait between consecutive queries
- **Upgrade to paid tier** - Visit [console.groq.com](https://console.groq.com) for higher limits
- **Implement request throttling** - See the code improvement section below

### 5. Diagnostic Commands

Run these commands to verify your setup:

```bash
# Check .env file format (no exposed values)
grep -E "^[A-Z_]+=" .env | sed 's/=.*/=***/'

# Test Supabase connectivity
curl -I $(grep SUPABASE_URL= .env | cut -d= -f2)/rest/v1/

# Verify Azure login
az account show --query name -o tsv

# Check Python dependencies
pip list | grep -E "supabase|groq|azure|deepgram"
```

## Quick Health Check Script

Create a file called `check_health.py` in the project root:

```python
#!/usr/bin/env python3
import os
import sys
from dotenv import load_dotenv

load_dotenv()

def check_env_var(name):
    value = os.getenv(name)
    status = "✓" if value else "✗"
    print(f"{status} {name}: {'Set' if value else 'Missing'}")
    return bool(value)

print("Environment Variables:")
all_good = True
all_good &= check_env_var("DEEPGRAM_API_KEY")
all_good &= check_env_var("GROQ_API_KEY")
all_good &= check_env_var("AZURE_SUBSCRIPTION_ID")
all_good &= check_env_var("SUPABASE_URL")
all_good &= check_env_var("SUPABASE_KEY")

print("\nTesting Supabase connection...")
try:
    from supabase import create_client
    client = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    result = client.table("users").select("id").limit(1).execute()
    print("✓ Supabase connection successful")
except Exception as e:
    print(f"✗ Supabase connection failed: {e}")
    all_good = False

print("\nTesting Azure CLI...")
try:
    import subprocess
    result = subprocess.run(["az", "account", "show"], capture_output=True, text=True)
    if result.returncode == 0:
        print("✓ Azure CLI authenticated")
    else:
        print("✗ Azure CLI not authenticated - run 'az login'")
        all_good = False
except Exception as e:
    print(f"✗ Azure CLI check failed: {e}")
    all_good = False

sys.exit(0 if all_good else 1)
```

Run it with:
```bash
python check_health.py
```

## Improving Error Handling

The current codebase handles these errors gracefully (non-fatal), but we can improve the logging. See `IMPROVEMENTS.md` for recommendations.
