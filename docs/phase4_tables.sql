-- ========================================================
-- Phase 4 — Additional Supabase tables
-- Run this in the Supabase SQL Editor
-- ========================================================

-- 1. Agent settings (key-value store for dashboard config)
CREATE TABLE IF NOT EXISTS agent_settings (
  id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  value TEXT NOT NULL DEFAULT '',
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Seed default settings
INSERT INTO agent_settings (key, value) VALUES
  ('tts_voice', 'en-US-AriaNeural'),
  ('default_region', ''),
  ('default_resource_group', ''),
  ('system_prompt', ''),
  ('enabled_tools', '[]')
ON CONFLICT (key) DO NOTHING;

-- 2. Activity log (separate from conversations — records all interactions with metadata)
CREATE TABLE IF NOT EXISTS activity_log (
  id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
  session_id TEXT,
  role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool', 'system')),
  content TEXT NOT NULL DEFAULT '',
  tool_name TEXT,
  metadata JSONB DEFAULT '{}',
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for efficient querying
CREATE INDEX IF NOT EXISTS idx_activity_log_created_at ON activity_log (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_activity_log_session_id ON activity_log (session_id);
CREATE INDEX IF NOT EXISTS idx_activity_log_content_search ON activity_log USING gin (to_tsvector('english', content));
