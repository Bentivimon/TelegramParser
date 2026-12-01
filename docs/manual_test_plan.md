# Manual test plan (Stage 1 acceptance)

This is the runbook for everything built this session that has **not**
been executed yet (see `CHANGELOG.md`/`STAGE_1_RESULTS.md` - testing was
deliberately deferred the whole way through). It complements, and does
not duplicate, two things that already exist:

- `testkit/README.md` / `testkit/run_tests.py` - the older, Telegram-collection-
  focused scenarios (auth, collect, completeness, restart, perf, async
  timeline). Run that first if you haven't recently - several sections
  below assume a working, authorized collection setup.
- `tests/` (pytest) - DB-free unit tests for the pure logic, run in CI.
  Section 1 below is just "how to actually run them locally."

Nothing in this document has been run by me. Every command below is
real (copy-pasted from the actual code, not invented), but the pass/fail
column in `docs/requirements_traceability.csv` and `STAGE_1_RESULTS.md`
still says "not measured" until you run these and fill them in.

Run sections in order - several later ones assume an earlier one's setup
(`.env`, migrations, a running stack) is already in place.

## 0. One-time setup

```bash
cp .env.example .env
# edit .env: set POSTGRES_PASSWORD, MANAGEMENT_API_KEY, ANALYTICS_API_TOKEN,
# and the new ANALYTICS_TRANSFER_KEY (see section 10 - required, not optional,
# the stack will not trigger analysis without it):
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Apply the schema. **Brand-new database** (no existing data):

```bash
docker compose up -d postgres
docker compose exec -T postgres psql -U postgres -d telegram < TelegramParser.ServerPy/sql/create_tables.sql
```

**Existing database** (real collected data already in it): back it up
first (`backup/README.md`), then:

```bash
docker compose up -d postgres
bash TelegramParser.ServerPy/sql/migrations/apply_all.sh   # applies 0001-0005, in order, idempotent
```

Then bring up everything else (this also (re)creates the
`collection_net`/`analytics_net` split - see section 10):

```bash
docker compose up -d --build
docker compose ps        # all 5 services should be "Up"
```

## 1. Automated unit tests (pytest)

Cheapest signal, no Docker stack required for most of these. One venv,
every service's dependencies (tests import across all three):

```bash
python3 -m venv .venv-tests && source .venv-tests/bin/activate
pip install pytest \
  -r TelegramParser.ServerPy/requirements.txt \
  -r TelegramParser.ChannelAudience/requirements.txt \
  -r TelegramParser.Detection/requirements.txt
pytest tests/ -v
```

Expected: everything passes or explicitly skips. Two files are still
skip-stubs despite the underlying capability now existing
(`test_integrity.py`, `test_recovery.py`) - and `test_collection.py`
stays a skip-stub because live Telegram collection genuinely isn't
something to automate - that's a separate, known gap (no dedicated
automated test yet for WORM tamper-detection or backup/restore), not a
regression. Everything else that imports real application code
(`test_worm.py`, `test_audit.py`, `test_audit_anchor.py`,
`test_metadata.py`, `test_lid.py`, `test_normalization.py`,
`test_rbac.py`, `test_search.py`, `test_sandbox.py`,
`test_analytics_topics.py`, `test_analytics_transfer.py`) should go
green. `.github/workflows/tests.yml` was updated this session to
actually install these deps (it previously only installed `pytest`
itself, which would have failed to even collect `test_rbac.py` /
`test_search.py` - a pre-existing CI gap, fixed as part of this pass).

`tests/test_end_to_end.py` (D3.1 integration) additionally needs a live,
migrated Postgres reachable on the **compose-published** port:

```bash
POSTGRES_HOST=localhost POSTGRES_PORT=5433 POSTGRES_USER=postgres \
POSTGRES_PASSWORD=<your .env value> POSTGRES_DB=telegram \
pytest tests/test_end_to_end.py -v
```

With no such database reachable it SKIPS itself with a clear reason
(by design) rather than failing - if you expect it to run, a skip here
means the env vars or the running stack, not the test, need fixing.

## 2. Z1-WORM - RAW storage write-once + re-verification

After at least one collection run (`raw_storage/<collection_id>/` should
exist):

```bash
docker compose exec management-app python raw_storage.py
```

Expected: one `OK` line per stored collection run, exits 0. Then try to
actually break the write-once guarantee:

```bash
ls -l raw_storage/<a-collection-id>/        # should show mode 444 (r--r--r--)
# attempting to overwrite should fail at the OS level:
echo "tampered" > raw_storage/<a-collection-id>/<the-artifact-file>   # Permission denied
```

## 3. Z1-AUDIT-ACCESS / P1-IB-AUDIT - AuditLog hash chain

```bash
docker compose exec postgres psql -U postgres -d telegram \
  -c 'SELECT "Id","OccurredAtUtc","Actor","Operation","Status" FROM "AuditLog" ORDER BY "Id" DESC LIMIT 20;'
```

The chain-math itself is covered DB-free by `tests/test_audit.py`
(valid chain / tampered field / deleted row / reordered pair); section 4
below exercises the *live* table via the anchor's cross-check, which is
the more meaningful end-to-end version of "did someone rewrite AuditLog."

## 4. Z1-AUDIT-ANCHOR - external anchor + tamper detection

```bash
docker compose exec management-app python write_anchor_checkpoint.py
docker compose exec management-app python verify_anchor_chain.py
# expected: "OK - N checkpoint(s) verified, no violations."
```

Now simulate the attack this module exists to catch - rewrite a row
in the live `AuditLog` table *after* it was anchored:

```bash
docker compose exec postgres psql -U postgres -d telegram \
  -c 'UPDATE "AuditLog" SET "Hash"='\''deadbeef'\'' WHERE "Id" = 1;'
docker compose exec management-app python verify_anchor_chain.py
# expected: exits 1, "FOUND 1 violation(s): checkpoint seq=0: audit log hash mismatch"
```

Restore the real value afterwards from a fresh backup/export if you need
`AuditLog` intact for later testing (this intentionally corrupts it).

## 5. Z1-RBAC - role-based access

Set `MANAGEMENT_API_KEYS` in `.env` (multi-key, per-role - see
`.env.example`/`docs/security_policy.md`'s Roles table), e.g.:

```
MANAGEMENT_API_KEYS={"key-analyst-1":{"actor":"test-analyst","role":"analyst"},"key-collector-1":{"actor":"test-collector","role":"collector"}}
```

`rbac.py` loads `MANAGEMENT_API_KEYS` once at import time, so recreate
the container (a plain `docker compose restart` reuses the old
environment snapshot and will NOT pick up a `.env` change):

```bash
docker compose up -d management-app
```

```bash
# analyst key: stats_query is allowed -> 200
curl -s -o /dev/null -w "%{http_code}\n" -H "X-Api-Key: key-analyst-1" \
  http://localhost:8030/api/telegram/stats/senders

# analyst key: qr_manage is NOT in _ANALYST_OPS -> 403
curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "X-Api-Key: key-analyst-1" \
  -H "Content-Type: application/json" -d '{}' \
  http://localhost:8030/api/telegram/qr/start

# collector key: the reverse should hold (403 on stats_query, allowed on qr_manage)
# unknown key -> 403 (rbac.get_identity)
curl -s -o /dev/null -w "%{http_code}\n" -H "X-Api-Key: not-a-real-key" \
  http://localhost:8030/api/telegram/stats/senders
```

`tests/test_rbac.py` covers the permission-table logic directly; this is
the live-server version.

## 6. Z1-SECRETS - confirm nothing hardcoded remains

```bash
grep -rn "***REMOVED***" --include="*.py" .   # should be empty
git log --all -p -- telegramparser.client/.env | head -50           # confirms history still has it (rotation reminder, not a bug to fix by rewriting history without asking)
```

## 7. Z2-P2-METADATA - required-field validation

After any collection run:

```bash
find raw_storage -name metadata_validation.json -exec cat {} \;
```

Expected JSON: `total_count`/`valid_count`/`invalid_count` plus separate
`unknown_sender_count`/`non_text_count`. This is where the real
"П2. Обов'язкові поля >=99%" figure comes from once you have a
representative sample - `docs/metadata_registry.md`/`STAGE_1_RESULTS.md`
still say "not measured", fill in the real ratio here.

## 8. Z1-CHAIN-OF-CUSTODY (RAW -> ANALYTICS) + analytics audit/RBAC

Trigger analysis (any collection queues it automatically - see
`statistics_worker.py` - or call `/analyze` directly):

```bash
# missing ApiToken -> 401
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8010/analyze

# correct token -> 200, {"status":"started",...} (Detection) / {"folder":...,"status":"queued"} (ChannelAudience)
curl -s -X POST -H "ApiToken: <your ANALYTICS_API_TOKEN>" http://localhost:8010/analyze
curl -s -X POST -H "ApiToken: <your ANALYTICS_API_TOKEN>" http://localhost:8020/analyze
```

Then inspect the most recent provenance manifest each service produced:

```bash
cat "$(ls -td output/telegram_analysis/*/ | head -1)provenance.json"       # channel-audience-app
cat "$(ls -td output-detection/*/ | head -1)provenance.json"               # detection-app
```

Expect `source.collection_ids` populated (non-empty) for any comment rows
collected after `sql/migrations/0001_collection_provenance.sql` was
applied, and `source.mode` to say which path was used (see section 10 -
`"transfer"` once the DMZ split is live, `"postgres"` if you test against
an un-split deployment). Then the access log both services write:

```bash
tail -f audit/channel-audience/analytics_audit.jsonl
tail -f audit/detection/analytics_audit.jsonl
```

Expect one JSON line per `/analyze`, `/results`, `/results/{filename}`
call, each with `operation`/`status`.

## 9. Z3 TF-IDF/NMF persistence

Requires migration `0005_topics.sql` applied (section 0). Trigger a
`channel-audience-app` analysis (section 8), then:

```bash
docker compose exec postgres psql -U postgres -d telegram \
  -c 'SELECT "TopicId","AnalysisRunId","ChannelUserName","TopicIndex","Keywords" FROM "Topics" ORDER BY "TopicId" DESC LIMIT 10;'
docker compose exec postgres psql -U postgres -d telegram \
  -c 'SELECT COUNT(*) FILTER (WHERE "TopicId" IS NOT NULL) AS with_topic, COUNT(*) AS total FROM "Comments";'
```

Expect `with_topic` to jump after the run (not necessarily to `total` -
only channels covered by that run's snapshot get assigned). If migration
0005 was *not* applied, this should still complete without error -
`channel-audience-app`'s logs should show a warning
(`write_topic_assignments: skipping topic write-back...`), not a crash:

```bash
docker compose logs channel-audience-app | grep "write_topic_assignments"
```

## 10. Z1-OFFLINE-FIRST - DMZ network separation

Confirm the two networks exist and are attached as expected:

```bash
docker network ls | grep -E "collection_net|analytics_net"
docker compose exec channel-audience-app python3 -c "import socket; socket.gethostbyname('postgres')"
# expected: socket.gaierror (name resolution failure) - no route to collection_net
docker compose exec management-app python3 -c "import socket; socket.gethostbyname('postgres')"
# expected: succeeds (prints an IP) - management-app is on both networks
```

Confirm the transfer actually happens. Trigger a collection (queues
`run_data_analysis_async()`), then:

```bash
ls -la analytics_transfer/                  # one <uuid>.csv.enc + one <uuid>.manifest.json per trigger
cat analytics_transfer/<uuid>.manifest.json  # row_count, encryption:"fernet", sha256/512
```

Confirm the file is actually encrypted, not a readable CSV:

```bash
head -c 200 analytics_transfer/<uuid>.csv.enc
# expected: base64url-looking gibberish (Fernet tokens are base64-encoded
# ciphertext+HMAC, so this IS printable text, just not meaningful text) -
# it must NOT show a readable CSV header like "Id,ChannelUserName,PostId,..."
```

Confirm each analytics service's provenance manifest (section 8) now
says `"mode": "transfer"` rather than `"postgres"`.

Negative test - confirm this is a hard requirement, not a silent
fallback (temporarily unset the key and confirm analysis stops rather
than quietly querying Postgres, which would be impossible anyway given
the network split):

```bash
# comment out ANALYTICS_TRANSFER_KEY in .env, then:
docker compose up -d management-app
# trigger a collection, then:
docker compose logs management-app | grep "Z1-OFFLINE-DMZ analytics transfer"
# expected: one error line per trigger, and no new files under analytics_transfer/
```

Restore `ANALYTICS_TRANSFER_KEY` in `.env` and run
`docker compose up -d management-app` again afterwards (same reason as
section 5 - a plain `restart` would not pick up the `.env` change).

Finally, `tests/test_analytics_transfer.py` already covers the
encryption round-trip, write-once enforcement, and wrong-key/missing-key
failure modes in isolation (section 1) - this section is specifically
about confirming the *network topology* and the *live* trigger path,
which no pytest run can check.

## 11. Z1-BACKUP

Not duplicated here - see `backup/README.md` directly (WAL archiving
check, `full_backup.ps1`, `restore_drill.ps1`, and its own "Known gaps"
section). `tests/test_recovery.py` is still a skip-stub (section 1).

## After running

Update `docs/requirements_traceability.csv`'s `result` column and
`STAGE_1_RESULTS.md` with what actually happened (pass/fail, real
numbers where the checklist asks for one - "П2 >=99%", "П3 search
p95<=2s@100k", etc.) - this document only gets you to the point of
having real data to record, it does not record it for you.

## Windows / PowerShell equivalents

Everything above was written bash-first. If you're running this from
PowerShell (not WSL/Git Bash), the syntax differs in a few places that
aren't obvious 1:1 translations - collected here rather than scattered
inline above.

- **No `<` stdin redirection.** PowerShell doesn't support bash's
  `command < file`. Pipe the file's content in instead:
  `Get-Content -Raw <file> | docker compose exec -T postgres psql -U postgres -d telegram`
- **`bash apply_all.sh` won't run** without Git Bash/WSL on PATH. Loop
  over the same files it does:
  ```powershell
  Get-ChildItem "TelegramParser.ServerPy\sql\migrations\000*.sql" | Sort-Object Name | ForEach-Object {
      Write-Host "=== $($_.Name) ==="
      Get-Content -Raw $_.FullName | docker compose exec -T postgres psql -U postgres -d telegram -v ON_ERROR_STOP=1
  }
  ```
- **venv**: `python -m venv .venv-tests` (not `python3` - see the
  python3/Microsoft Store alias issue from this session), then call the
  venv's own `python.exe`/no activation needed (sidesteps PowerShell's
  script-execution-policy prompt for `Activate.ps1` entirely):
  ```powershell
  .\.venv-tests\Scripts\python.exe -m pip install pytest `
    -r TelegramParser.ServerPy\requirements.txt `
    -r TelegramParser.ChannelAudience\requirements.txt `
    -r TelegramParser.Detection\requirements.txt
  .\.venv-tests\Scripts\python.exe -m pytest tests\ -v
  ```
- **Per-command env vars** (bash's `VAR=x command`) don't exist in
  PowerShell - set them as separate statements first:
  ```powershell
  $env:POSTGRES_HOST = "localhost"; $env:POSTGRES_PORT = "5433"
  $env:POSTGRES_USER = "postgres"; $env:POSTGRES_PASSWORD = "<from .env>"
  $env:POSTGRES_DB = "telegram"
  .\.venv-tests\Scripts\python.exe -m pytest tests\test_end_to_end.py -v
  ```
- **`curl` is aliased to `Invoke-WebRequest`** in PowerShell, which
  doesn't understand `-s`/`-o`/`-w`. Call the real, Windows-bundled
  binary explicitly as `curl.exe` instead of bare `curl`, and `NUL`
  instead of `/dev/null`:
  ```powershell
  curl.exe -s -o NUL -w "%{http_code}`n" -H "X-Api-Key: key-analyst-1" http://localhost:8030/api/telegram/stats/senders
  ```
- **Any `psql -c "..."` whose SQL contains double-quoted identifiers
  (`"AuditLog"`, `"Id"`, ...) silently loses those quotes** when
  PowerShell hands the argument to the native `docker.exe` - Windows'
  own command-line parsing (not PowerShell's own escaping) treats an
  unescaped embedded `"` as an argument delimiter, so e.g.
  `-c 'SELECT "Id" FROM "AuditLog"'` arrives at psql as
  `SELECT Id FROM AuditLog` (unquoted -> folded to lower-case) and fails
  with `relation "auditlog" does not exist` - a real failure hit while
  running this plan on 2026-12-01, not a hypothetical. Avoid the whole
  escaping problem by piping the SQL over stdin instead of passing it as
  a `-c` argument (same `-T` + pipe pattern as the migrations above),
  for every ad-hoc query against quoted-identifier tables (`AuditLog`,
  `Comments`, `Topics`, ...) - section 3's query, section 4's tamper
  UPDATE, sections 9/10's SELECTs:
  ```powershell
  @'
  SELECT "Id","OccurredAtUtc","Actor","Operation","Status" FROM "AuditLog" ORDER BY "Id" DESC LIMIT 20;
  '@ | docker compose exec -T postgres psql -U postgres -d telegram
  ```
  Section 4's tamper UPDATE the same way:
  ```powershell
  @'
  UPDATE "AuditLog" SET "Hash"='deadbeef' WHERE "Id" = 1;
  '@ | docker compose exec -T postgres psql -U postgres -d telegram
  ```
- **Section 2's write-once check must run inside the container, not
  from the Windows host.** `raw_storage/` is bind-mounted from NTFS;
  NTFS does not enforce the POSIX `chmod 0o444` the container set, so a
  write attempt from PowerShell against the host path can succeed even
  though the same write fails correctly from inside the (Linux)
  container - that would look like a false failure of the WORM
  guarantee when it's actually just NTFS not reflecting Unix permission
  bits:
  ```powershell
  docker compose exec management-app sh -c "ls -l /app/raw_storage/<collection-id>/"
  docker compose exec management-app sh -c "echo tampered > /app/raw_storage/<collection-id>/<file>"
  # expected: Permission denied
  ```
- **No `find -exec`/`head -c`/`tail -f` by default.** Nearest
  equivalents:
  ```powershell
  # find -name ... -exec cat {} \;
  Get-ChildItem -Recurse -Filter metadata_validation.json -Path raw_storage | ForEach-Object { Get-Content $_.FullName }

  # "$(ls -td dir/*/ | head -1)file.json"
  $latest = Get-ChildItem "output\telegram_analysis" -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
  Get-Content (Join-Path $latest.FullName "provenance.json")

  # head -c 200 file
  python -c "print(open(r'analytics_transfer\<uuid>.csv.enc','rb').read(200))"

  # tail -f file
  Get-Content -Path "audit\channel-audience\analytics_audit.jsonl" -Wait -Tail 20   # Ctrl+C to stop

  # grep -rn pattern --include=*.py .
  Get-ChildItem -Recurse -Filter *.py | Select-String -Pattern "***REMOVED***"
  ```
- `backup/*.ps1` are already PowerShell-native - section 11 needs no
  translation.
