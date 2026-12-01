# Z1-BACKUP: weekly full backup.
#
# Takes a physical base backup via pg_basebackup (-Ft -z -Xs: tar format,
# gzip-compressed, with the WAL generated during the backup itself
# streamed alongside it so the backup is self-consistent on its own).
# This pairs with the continuous WAL archiving configured in
# docker-compose.yml's postgres service (archive_mode/archive_command) -
# together they are meant to give point-in-time recovery between weekly
# full backups, not just a snapshot. restore_drill.ps1 currently only
# exercises restoring a base backup on its own (see that script's NOTE at
# the end) - replaying the separately-archived WAL forward from a base
# backup to a later point in time is not yet scripted.
#
# Also copies sessions/ (the Telethon auth session - not a DB table, so
# pg_basebackup does not cover it; see docs/backup_recovery.md for why
# this must be treated like a secret, same access control as the live
# session, not a general-purpose backup bucket).
#
# NOT scheduled automatically - register this yourself via Windows Task
# Scheduler (see backup/README.md) or run it manually. Never run against
# a database you have not already backed up some other way the first
# time you try this - the usual review-then-run posture.

param(
    [string]$RepoRoot = (Resolve-Path "$PSScriptRoot\.."),
    [string]$ContainerName = "telegram_parser_db",
    [int]$KeepWeeks = 4
)

$ErrorActionPreference = "Stop"
$ts = Get-Date -Format "yyyy-MM-dd_HHmmss"
$backupsRoot = Join-Path $RepoRoot "backups"
$baseDir = Join-Path $backupsRoot "base\$ts"
$sessionsDir = Join-Path $backupsRoot "sessions\$ts"

Write-Host "=== Z1-BACKUP full backup: $ts ===" -ForegroundColor Cyan

# 1. Physical base backup. Written inside the container first, then
#    `docker cp`'d out - this avoids piping binary tar/gzip data through
#    PowerShell's text pipeline, which corrupts it (the same class of
#    problem we hit with pg_dump output earlier this session, worse for
#    binary data).
$containerTmp = "/tmp/basebackup_$ts"
Write-Host "[1/4] Running pg_basebackup inside $ContainerName..."
docker exec $ContainerName pg_basebackup -D $containerTmp -Ft -z -Xs -U postgres
if ($LASTEXITCODE -ne 0) { throw "pg_basebackup failed (exit $LASTEXITCODE)" }

Write-Host "[2/4] Copying base backup out of the container to $baseDir ..."
New-Item -ItemType Directory -Force -Path (Split-Path $baseDir) | Out-Null
docker cp "${ContainerName}:$containerTmp" $baseDir
docker exec $ContainerName rm -rf $containerTmp

Write-Host "[3/4] Copying sessions/ to $sessionsDir ..."
New-Item -ItemType Directory -Force -Path (Split-Path $sessionsDir) | Out-Null
robocopy (Join-Path $RepoRoot "sessions") $sessionsDir /E /NFL /NDL /NJH /NJS /NP | Out-Null

Write-Host "[4/4] Pruning backups older than $KeepWeeks weeks..."
$cutoff = (Get-Date).AddDays(-7 * $KeepWeeks)
foreach ($sub in @("base", "sessions")) {
    $root = Join-Path $backupsRoot $sub
    if (Test-Path $root) {
        Get-ChildItem $root -Directory | Where-Object { $_.CreationTime -lt $cutoff } | ForEach-Object {
            Write-Host "  pruning $($_.FullName)"
            Remove-Item $_.FullName -Recurse -Force
        }
    }
}

# WAL segments older than the OLDEST remaining base backup are no longer
# needed (nothing left to replay them against).
$oldestBase = Get-ChildItem (Join-Path $backupsRoot "base") -Directory -ErrorAction SilentlyContinue |
    Sort-Object CreationTime | Select-Object -First 1
if ($oldestBase) {
    $walDir = Join-Path $backupsRoot "wal_archive"
    if (Test-Path $walDir) {
        $pruned = Get-ChildItem $walDir -File | Where-Object { $_.CreationTime -lt $oldestBase.CreationTime }
        $pruned | Remove-Item -Force
        if ($pruned) { Write-Host "  pruned $($pruned.Count) WAL segment(s) older than $($oldestBase.Name)" }
    }
}

Write-Host "Done." -ForegroundColor Green
Write-Host "Base backup: $baseDir"
Write-Host "Sessions copy: $sessionsDir"
