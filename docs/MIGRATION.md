# Migration from the prototype schema

The pre-1.0 schema used browser-generated strings as identity, global settings/logs, no
tenant columns, no RLS, and local ChromaDB. Those records cannot be assigned safely to
authenticated users automatically.

For the first production deployment:

1. Export any prototype data that must be retained.
2. Create a separate production Supabase project.
3. Apply `docs/supabase_schema.sql`.
4. Create users through Supabase Auth and verify the bootstrap trigger creates their
   personal tenant, membership, profile, and settings.
5. Assign Azure subscriptions/resource-group scopes to tenants.
6. Re-upload approved knowledge documents through an authenticated operator account.
7. Keep the prototype database offline and delete it after the retention window.

Do not run the new schema over the prototype tables in place: identical table names have
different identity, key, and RLS semantics. A bespoke data migration must map every legacy
session to a verified auth user and tenant before copying conversations or preferences.
