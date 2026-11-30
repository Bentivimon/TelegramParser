# Backup and recovery

**Status: no explicit backup/recovery procedure exists yet.** What is
confirmed today (2026-09-22 restart test): the named Docker volume
`pg_data` survives `docker compose down` (without `-v`) / `up`, and the
Telethon `.session` file under `sessions/` is unaffected by a container
restart - row count was identical before/after (249351 → 249351) and the
session file was byte-identical. That is persistence-across-restart, not a
backup: there is no second copy anywhere, and `docker compose down -v`
would destroy `pg_data` with nothing to restore from.

## Target (per checklist §1)

- Daily incremental + weekly full backups of at least: the `telegram`
  Postgres database, and the `sessions/` directory (treat as a secret -
  back it up to a location with the same access control as the live
  session, not a general-purpose backup bucket).
- RPO ≤ 24 hours, RTO ≤ 4 hours, with an actual restore drill run and timed
  (not just "the backup file exists").

## Not yet done

- No backup job is scheduled anywhere in this repository
  (`docker-compose.yml` has no backup service/cron).
- No restore has ever been tested.
- No RPO/RTO measurement exists - do not fill this into
  `STAGE_1_RESULTS.md` until one does.
