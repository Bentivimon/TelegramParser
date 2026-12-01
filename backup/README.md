# Backup / recovery tooling (Z1-BACKUP)

Implements the checklist's "daily incremental + weekly full backup, restore
drill" line for the Postgres database and the `sessions/` directory (the
Telethon auth session - not a DB table). See
[`docs/backup_recovery.md`](../docs/backup_recovery.md) for the target and
current status; this file is the how-to.

**Nothing here runs automatically yet.** You need to (1) apply the
`docker-compose.yml` change once, and (2) register the scripts yourself,
e.g. via Windows Task Scheduler. Review each script before running it -
same posture as every other script in this repo.

## 1. One-time setup: enable WAL archiving

`docker-compose.yml`'s `postgres` service now has `archive_mode`/
`archive_command` set and a `./backups/wal_archive:/wal_archive` volume.
This needs the container **recreated**, not just restarted:

```powershell
docker compose up -d --force-recreate postgres
```

Verify it took effect:

```powershell
docker exec telegram_parser_db psql -U postgres -c "SHOW archive_mode;"
```

Should say `on`. WAL segments will start appearing under
`backups/wal_archive/` as the database is written to (not instantly - only
once a segment fills or is forced, e.g. by `SELECT pg_switch_wal();` or an
actual full base backup, which forces one).

## 2. Scripts

- **`full_backup.ps1`** - weekly full (physical base backup + `sessions/`
  copy + retention pruning). Run manually, or register as a weekly
  scheduled task:
  ```powershell
  schtasks /create /tn "TelegramParser full backup" /tr "powershell.exe -NoProfile -File G:\Projects\TelegramParser\backup\full_backup.ps1" /sc weekly /d SUN /st 02:00
  ```
- **`daily_check.ps1`** - daily WAL-archiving health check + `sessions/`
  copy. Register as a daily scheduled task:
  ```powershell
  schtasks /create /tn "TelegramParser daily backup check" /tr "powershell.exe -NoProfile -File G:\Projects\TelegramParser\backup\daily_check.ps1" /sc daily /st 02:30
  ```
- **`restore_drill.ps1`** - restores the most recent full backup into a
  throwaway, isolated container (never touches the real database) and
  verifies it comes up and is queryable, timing the whole thing. Run this
  **manually**, periodically (e.g. monthly) - it is deliberately not
  scheduled unattended, since it is meant to be watched the first several
  times to build confidence in it.

All three default to paths under this repo's `backups/` directory, which
is `.gitignore`d - **never commit anything under `backups/`**, it contains
real production data (WAL segments, base backups, session copies).

## What this does and does not give you

- **Daily incremental**: WAL archiving is *continuous*, not literally
  "once a day" - every WAL segment is archived as it's generated, which is
  a stronger guarantee than a once-daily incremental would be. The RPO
  target (<=24h) is comfortably met for the database as long as archiving
  is healthy (`daily_check.ps1` catches it being dead).
- **Weekly full**: `full_backup.ps1`'s `pg_basebackup` run.
- **Restore drill**: `restore_drill.ps1` proves the weekly base backup
  restores to a working, queryable database and times it (RTO). It does
  **not** currently prove point-in-time-to-latest recovery (base backup +
  replaying the separately-archived WAL past it) - that is a further,
  not-yet-scripted step. Re-derive `STAGE_1_RESULTS.md`'s RTO value only
  from an actual timed run of this script, not from this description.
- **`sessions/`**: backed up daily (not via WAL - it isn't a DB table),
  independent of the weekly DB cadence.

## Known gaps

- Nothing is scheduled automatically yet - the `schtasks` commands above
  are examples to run yourself, not already registered.
- No off-host/off-site copy - all of `backups/` lives on the same machine
  as the live database. A disk/machine failure would take out both the
  live data and every backup. Copying `backups/` somewhere else
  (encrypted, access-controlled - `sessions/` backups especially) is a
  separate, not-yet-done step.
- `restore_drill.ps1`'s row-count check is a sanity check, not a
  byte-for-byte consistency proof against a frozen snapshot of production
  at backup time.
