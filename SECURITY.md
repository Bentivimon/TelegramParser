# Security policy

## Supported versions

Pre-release / Stage 1 (I етап НДР) development. No tagged release yet
(see [`STAGE_1_RESULTS.md`](STAGE_1_RESULTS.md) and [`CHANGELOG.md`](CHANGELOG.md)).

## Reporting a vulnerability

Please do not open a public issue for a security problem. Contact a
maintainer listed in [`AUTHORS.md`](AUTHORS.md) directly instead.

## Known gaps as of this scaffolding pass (must be closed before a "0 critical
findings" ІБ-audit per checklist §2, П1)

These were found during earlier code review and are not yet fixed. Listed
here deliberately so they are tracked, not hidden:

- `TelegramParser.ServerPy/app.py` hardcodes `API_KEY` directly in source
  rather than reading it from an environment variable / secret store.
- `TelegramParser.Detection/app.py` hardcodes its own `API_TOKEN` the same
  way, and `check_token()` exists but is not wired in as an actual FastAPI
  dependency on the routes - i.e. the token is effectively not enforced.
- `docker-compose.yml` hardcodes `POSTGRES_PASSWORD` in plain text.
- RBAC does not exist yet for `/api/telegram/*` or the analytics services
  (checklist §1, "Аудит і доступ") - there is still one shared API key, no
  per-user identity. A tamper-evident `AuditLog` hash chain now does exist
  (`TelegramParser.ServerPy/audit_log.py`, `sql/migrations/0002_audit_log.sql`
  - not yet applied to the live database) and is wired into every
  `/api/telegram/*` route, but every row's actor is the constant
  `"api-key"`, and the chain has no external anchor (see
  `docs/security_policy.md`'s "Audit logging" section for the full
  picture). `CollectionRuns` (see `docs/chain_of_custody.md`) separately
  records start/finish/status per collection attempt.
- `CORSMiddleware(allow_origins=["*"], allow_credentials=True)` on the
  analytics services is permissive and should be scoped before any public
  deployment.

## Data handling

- `sessions/` (Telegram `.session` files = live account access) and
  `output*/` must never be committed or published - see `.gitignore`.
- Raw per-run test evidence under `testkit/results/` may contain real
  scraped comments and is intentionally excluded from the public repo
  (see checklist §6: only synthetic or properly de-identified/aggregated
  data belongs in a public release).
