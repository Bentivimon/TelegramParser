# Z1-BACKUP: daily health check + sessions/ copy.
#
# The Postgres data itself is continuously protected by WAL archiving
# (configured in docker-compose.yml's postgres service) between weekly
# full_backup.ps1 runs - this script's job is NOT to re-back-up the whole
# database daily. It:
#   (a) sanity-checks that WAL archiving is actually still happening
#       (catches it being silently broken, e.g. after a docker-compose.yml
#       change that didn't take effect, or a full wal_archive/ disk), and
#   (b) backs up sessions/ daily, independent of the weekly full-backup
#       cadence, to meet the checklist's RPO <=24h for that file
#       specifically (it is not a DB table, so WAL archiving does not
#       cover it).
#
# NOT scheduled automatically - register this yourself via Windows Task
# Scheduler (see backup/README.md) or run it manually.

param(
    [string]$RepoRoot = (Resolve-Path "$PSScriptRoot\.."),
    [int]$KeepDailySessions = 14
)

$ErrorActionPreference = "Stop"
$ts = Get-Date -Format "yyyy-MM-dd_HHmmss"
$backupsRoot = Join-Path $RepoRoot "backups"
$walDir = Join-Path $backupsRoot "wal_archive"
$sessionsDir = Join-Path $backupsRoot "sessions_daily\$ts"

Write-Host "=== Z1-BACKUP daily check: $ts ===" -ForegroundColor Cyan

# 1. WAL archiving health. Low-traffic days may genuinely produce zero new
#    WAL segments - that is not necessarily broken, just quiet. This is
#    meant to catch archiving being completely dead (e.g. permission
#    error, full disk), not to flag light write volume as a failure.
if (Test-Path $walDir) {
    $recent = Get-ChildItem $walDir -File | Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-24) }
    if ($recent.Count -gt 0) {
        Write-Host "[OK] WAL archive has $($recent.Count) segment(s) from the last 24h."
    } else {
        Write-Host "[WARN] No WAL segments archived in the last 24h - could be low traffic, or archiving could be broken. Check 'docker logs telegram_parser_db' for archive_command errors, and that backups/wal_archive/ is actually mounted (docker-compose.yml)." -ForegroundColor Yellow
    }
} else {
    Write-Host "[WARN] $walDir does not exist yet. Has the postgres container been recreated since docker-compose.yml was updated with the WAL archiving config? ('docker compose up -d postgres' after the config change - this needs a container recreate, not just a restart.)" -ForegroundColor Yellow
}

# 2. sessions/ daily copy.
Write-Host "Copying sessions/ to $sessionsDir ..."
New-Item -ItemType Directory -Force -Path (Split-Path $sessionsDir) | Out-Null
robocopy (Join-Path $RepoRoot "sessions") $sessionsDir /E /NFL /NDL /NJH /NJS /NP | Out-Null

# 3. prune old daily sessions copies.
$cutoff = (Get-Date).AddDays(-$KeepDailySessions)
$dailyRoot = Join-Path $backupsRoot "sessions_daily"
if (Test-Path $dailyRoot) {
    Get-ChildItem $dailyRoot -Directory | Where-Object { $_.CreationTime -lt $cutoff } | ForEach-Object {
        Remove-Item $_.FullName -Recurse -Force
    }
}

Write-Host "Done." -ForegroundColor Green
