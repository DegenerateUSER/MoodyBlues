from pathlib import Path

SCHEMA = Path("docs/supabase_schema.sql").read_text(encoding="utf-8")


def test_schema_revokes_direct_data_api_writes():
    assert "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated" in SCHEMA
    assert "GRANT EXECUTE ON FUNCTION public.match_knowledge" in SCHEMA
    assert ") FROM PUBLIC, anon, authenticated;" in SCHEMA
    assert ") TO service_role;" in SCHEMA


def test_security_critical_tables_enable_rls():
    for table in (
        "tenant_memberships",
        "conversations",
        "user_preferences",
        "agent_settings",
        "activity_log",
        "azure_operations",
        "knowledge_documents",
        "knowledge_chunks",
    ):
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in SCHEMA
