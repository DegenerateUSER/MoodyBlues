# How to Fix Your Supabase Connection

## Problem
The error `[Errno 8] nodename nor servname provided, or not known` means your Supabase URL cannot be reached.

Based on your `.env` file, you're trying to connect to:
```
https://xtnjbzrunjgutcfqgnoy.supabase.co
```

This host cannot be resolved, which means:

## Possible Causes

### 1. Supabase Project Deleted or Paused
Your Supabase project might have been deleted or paused.

**Solution:**
1. Go to [supabase.com](https://supabase.com) and log in
2. Check if your project exists in the dashboard
3. If it doesn't exist:
   - Create a new project
   - Copy the new PROJECT_URL and PROJECT_API_KEY
   - Run the SQL schema: `docs/supabase_schema.sql`
   - Update your `.env` file with the new credentials

### 2. Incorrect Project URL
The project ID in your URL might be wrong.

**Solution:**
1. Go to [supabase.com](https://supabase.com)
2. Select your project
3. Go to **Settings** → **API**
4. Copy the **Project URL** (it should look like `https://xxxxx.supabase.co`)
5. Update `SUPABASE_URL` in your `.env` file
6. Copy the **anon/public** key and update `SUPABASE_KEY` in `.env`

### 3. Network/DNS Issues
Your network might be blocking access to Supabase.

**Solutions:**
- Check your internet connection
- Try accessing https://supabase.com in your browser
- If you're behind a corporate firewall or VPN, you may need to adjust settings
- Try switching networks (e.g., mobile hotspot) to test

## Steps to Fix

### Step 1: Verify Your Supabase Project

1. Visit https://supabase.com and log in
2. Do you see your project in the dashboard?
   - **YES** → Go to Step 2
   - **NO** → You need to create a new project (see Step 3)

### Step 2: Update Your .env File

From your Supabase project dashboard:

1. Click on **Project Settings** (gear icon)
2. Navigate to **API** section
3. Copy these values:

```env
SUPABASE_URL=<copy "Project URL" here>
SUPABASE_KEY=<copy "anon public" key here>
```

4. Update your `.env` file with these values

### Step 3: Create a New Supabase Project (if needed)

If your project doesn't exist:

1. Go to https://supabase.com
2. Click **New Project**
3. Enter:
   - Name: `moodyblues` (or any name)
   - Database Password: (save this - you'll need it)
   - Region: (choose closest to you)
4. Wait 2-3 minutes for the project to initialize
5. Once ready, go to **Settings** → **API**
6. Copy the **Project URL** and **anon public** key to your `.env`
7. Go to **SQL Editor**
8. Open `docs/supabase_schema.sql` from this project
9. Copy and paste the SQL into the editor
10. Click **Run** to create all required tables

### Step 4: Test the Connection

Run the health check script:

```bash
python check_health.py
```

You should see:
```
✓ Supabase connection successful
```

### Step 5: Restart the Backend

```bash
# Stop the server (Ctrl+C if running)
# Then restart:
source venv/bin/activate
python -m uvicorn backend.main:app --reload
```

You should now see:
```
✓ Supabase connection established
```

Instead of the error message.

## Testing Without Supabase (Optional)

If you want to run the application WITHOUT Supabase (no memory/logs):

1. Comment out the Supabase lines in `.env`:
```env
# SUPABASE_URL=
# SUPABASE_KEY=
```

2. The application will now run with these features disabled:
   - ❌ Conversation history (won't persist across sessions)
   - ❌ User preferences (e.g., "remember my preferred region")
   - ❌ Activity logs
   - ✅ Voice interface still works
   - ✅ Azure tools still work
   - ✅ Knowledge base (RAG) still works

The backend will log:
```
⚠ Supabase connection unavailable - memory features disabled
```

## Still Having Issues?

Run this diagnostic command:

```bash
# Test DNS resolution
nslookup xtnjbzrunjgutcfqgnoy.supabase.co

# Test with curl
curl -I https://xtnjbzrunjgutcfqgnoy.supabase.co/rest/v1/
```

If this fails, the project definitely doesn't exist or your network is blocking it.

## Quick Reference

| Issue | Solution |
|-------|----------|
| Cannot resolve host | Project deleted/wrong URL - get new credentials |
| Connection timeout | Network/firewall issue - check connectivity |
| 401/403 errors | Wrong API key - update SUPABASE_KEY |
| Missing tables | Run docs/supabase_schema.sql in SQL editor |

## Need Help?

Check the [Supabase docs](https://supabase.com/docs) or [MoodyBlues README](README.md) for more information.
