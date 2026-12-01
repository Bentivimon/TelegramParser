# Backup and recovery

**Status: implemented, not yet scheduled unattended.** Scripts now exist
(`backup/full_backup.ps1`, `backup/daily_check.ps1`,
`backup/restore_drill.ps1` - see [`backup/README.md`](../backup/README.md)
for the how-to) and continuous WAL archiving is configured in
`docker-compose.yml`'s `postgres` service. What is confirmed today
(2026-09-22 restart test): the named Docker volume `pg_data` survives
`docker compose down` (without `-v`) / `up`, and the Telethon `.session`
file under `sessions/` is unaffected by a container restart - row count
was identical before/after (249351 → 249351) and the session file was
byte-identical. That was persistence-across-restart, not a backup - the
scripts below are what actually give a second copy.

## Target (per checklist §1)

- Daily incremental + weekly full backups of at least: the `telegram`
  Postgres database, and the `sessions/` directory (treat as a secret -
  back it up to a location with the same access control as the live
  session, not a general-purpose backup bucket).
- RPO ≤ 24 hours, RTO ≤ 4 hours, with an actual restore drill run and timed
  (not just "the backup file exists").

## What now exists

- **Weekly full**: `backup/full_backup.ps1` runs `pg_basebackup` (physical,
  compressed) plus copies `sessions/`, with retention pruning.
- **Daily incremental**: WAL archiving is continuous (not literally
  once-daily - stronger than the target), configured via
  `docker-compose.yml`'s `archive_mode`/`archive_command`, written to
  `backups/wal_archive/`. `backup/daily_check.ps1` sanity-checks this is
  still happening and additionally copies `sessions/` daily on its own
  cadence (it is not a DB table, so WAL archiving does not cover it).
- **Restore drill**: `backup/restore_drill.ps1` restores the most recent
  weekly base backup into a throwaway, isolated container, verifies it
  comes up and is queryable, and times the run (RTO).

See `backup/README.md`'s "What this does and does not give you" /
"Known gaps" sections for the honest scope of all of the above (in
particular: point-in-time-to-latest recovery using the archived WAL past
a base backup is not yet scripted, only restoring the base backup on its
own is; nothing is scheduled to run unattended yet - that is a manual
Task Scheduler registration step).

## Not yet done

- **Scheduling.** Nothing above runs on its own yet - `backup/README.md`
  gives example `schtasks` commands, but they must be registered by hand.
- **Off-host/off-site copy.** All of `backups/` lives on the same machine
  as the live database today - a disk/machine failure takes out both.
- **An actual timed restore drill run**, with its RTO/row-count result
  recorded. Do not fill an RTO value into `STAGE_1_RESULTS.md` until
  `restore_drill.ps1` has actually been run and the result copied from
  there, not estimated.
