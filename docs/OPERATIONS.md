# Operations runbook

## Deployment invariants

- Deploy an immutable image digest built once by CI.
- Use Azure workload identity (`AZURE_AUTH_METHOD=default`); the image has no Azure CLI.
- Store Groq, Deepgram, Supabase service-role, and Redis credentials in a secret manager.
- Give Container Apps a read-only registry token (or make the GHCR package public); never
  use a token with package-write or repository permissions at runtime.
- Terminate TLS and enforce request-body limits at ingress.
- Keep `/livez` for process liveness and `/readyz` for routing readiness.
- Grant the runtime identity only the Azure roles/resource scopes represented in
  `tenants.azure_subscription_id` and `allowed_resource_groups`.
- Include `localhost` and the public application hostname in `ALLOWED_HOSTS`; health probes
  explicitly send `Host: localhost`.

Production startup intentionally fails when required security configuration is absent or
uses wildcard origins/hosts.

## Rollout and rollback

1. Apply backward-compatible database migrations before the application rollout.
2. Deploy a canary revision and wait for `/readyz`.
3. Verify authentication, one read-only Azure request, one approval rejection, and RAG
   search for a canary tenant.
4. Shift traffic gradually. Existing WebSockets receive code `1012` during shutdown and
   clients reconnect with a current access token.
5. Roll back by image digest. Never automatically repeat a VM mutation whose result is
   unknown.

## Monitoring

Set `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_SERVICE_NAME`. Alert on:

- readiness failures and restart loops;
- authentication/authorization failure spikes;
- HTTP 429 rates and Redis availability;
- Groq, Deepgram, Supabase, and Azure latency/error rates;
- agent turn and upload timeout rates;
- rejected/expired/executed Azure approval counts.

Application logs are JSON on stdout. Product audit events live in `activity_log`; configure
retention and export them before deletion when compliance requires it.

## Backups

- Enable Supabase point-in-time recovery appropriate to the environment.
- Exercise restore into an isolated project and verify tenant RLS before declaring success.
- pgvector knowledge documents and conversation history are included in the same backup.
- Redis contains disposable rate-limit state and requires no persistence.

## Incident actions

- **Suspected token compromise:** revoke the Supabase session, suspend the membership, and
  review `activity_log` by user/turn.
- **Suspected Azure credential compromise:** remove the workload-identity role assignments,
  rotate federated credentials if applicable, then audit Azure Activity Log.
- **Poisoned document:** disable knowledge search in tenant settings, delete the document,
  and review turns that retrieved it.
- **Dependency advisory:** verify whether the vulnerable code path is present in the final
  image, update `uv.lock`/`package-lock.json`, rebuild, scan, and deploy a new digest.

## Capacity controls

The application bounds text, audio frames/utterances, uploads, PDF pages, extracted text,
RAG chunks, TTS output, concurrent STT, and concurrent agent turns. Redis token buckets
provide cross-replica quotas. Configure matching or stricter limits at the gateway.
