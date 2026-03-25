-- ================================================================
-- MoodyBlues — Complete Supabase Schema
-- Run this entire file in the Supabase SQL Editor once.
-- It is safe to re-run (all statements use IF NOT EXISTS).
-- ================================================================


-- ──────────────────── Phase 3 Tables ────────────────────

-- 1. Users — one row per browser session
CREATE TABLE IF NOT EXISTS users (
    id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id TEXT        UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for fast session lookups
CREATE INDEX IF NOT EXISTS idx_users_session_id ON users (session_id);


-- 2. Conversations — chat history, per user
CREATE TABLE IF NOT EXISTS conversations (
    id         SERIAL      PRIMARY KEY,
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role       TEXT        NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content    TEXT        NOT NULL,
    tool_name  TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for fast history retrieval ordered by time
CREATE INDEX IF NOT EXISTS idx_conversations_user_created
    ON conversations (user_id, created_at ASC);


-- 3. User preferences — key-value store, per user
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    key        TEXT        NOT NULL,
    value      TEXT        NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (user_id, key)
);

-- Index for lookups by user
CREATE INDEX IF NOT EXISTS idx_user_preferences_user_id ON user_preferences (user_id);


-- ──────────────────── Phase 4 Tables ────────────────────

-- 4. Agent settings — dashboard-configurable settings (key-value)
CREATE TABLE IF NOT EXISTS agent_settings (
    id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    key        TEXT        NOT NULL UNIQUE,
    value      TEXT        NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Seed default settings (safe to re-run)
INSERT INTO agent_settings (key, value) VALUES
    ('tts_voice',              'en-US-AriaNeural'),
    ('default_region',         ''),
    ('default_resource_group', ''),
    ('system_prompt',          ''),
    ('enabled_tools',          '[]')
ON CONFLICT (key) DO NOTHING;


-- 5. Activity log — full audit trail with metadata and FTS index
CREATE TABLE IF NOT EXISTS activity_log (
    id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id TEXT,
    role       TEXT        NOT NULL CHECK (role IN ('user', 'assistant', 'tool', 'system')),
    content    TEXT        NOT NULL DEFAULT '',
    tool_name  TEXT,
    metadata   JSONB       DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index: time-ordered queries (Logs page default sort)
CREATE INDEX IF NOT EXISTS idx_activity_log_created_at
    ON activity_log (created_at DESC);

-- Index: filter by session
CREATE INDEX IF NOT EXISTS idx_activity_log_session_id
    ON activity_log (session_id);

-- Index: full-text search on content (used by /api/conversations?search=...)
CREATE INDEX IF NOT EXISTS idx_activity_log_content_fts
    ON activity_log USING gin (to_tsvector('english', content));
