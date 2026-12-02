# Z1-BACKUP: restore drill.
#
# Spins up a throwaway, isolated Postgres container (different
# name/port/volume - never touches the real telegram_parser_db or
# pg_data volume), restores the most recent weekly base backup into it,
# and verifies it comes up and is queryable. Times the whole thing (this
# run's RTO measurement). Tears the throwaway container/volume down
# afterwards either way (success or failure), so repeated runs don't
# accumulate leftovers.
#
# This is what actually proves "can we get a working database back from
# a backup file" - a restore drill that only checks the backup file
# exists and is non-empty is not a restore drill.
#
# NOTE / scope: this restores to the backup's OWN point in time (using
# the WAL bundled with it via pg_basebackup -Xs), NOT replayed forward
# using the continuously-archived WAL in backups/wal_archive/. True
# point-in-time-to-latest recovery (base backup + replaying archived WAL
# past it) is a further, not-yet-scripted step - see full_backup.ps1's
# header comment. What this script proves is narrower but still real:
# the weekly full backup, on its own, restores to a working database.

param(
    [string]$RepoRoot = (Resolve-Path "$PSScriptRoot\.."),
    [string]$BaseBackupDir,
    [string]$TestContainerName = "telegram_parser_restore_drill",
    [int]$TestPort = 5434
)

$ErrorActionPreference = "Stop"
$backupsRoot = Join-Path $RepoRoot "backups"

if (-not $BaseBackupDir) {
    $latest = Get-ChildItem (Join-Path $backupsRoot "base") -Directory -ErrorAction SilentlyContinue |
        Sort-Object CreationTime -Descending | Select-Object -First 1
    if (-not $latest) { throw "No base backup found under $backupsRoot\base - run full_backup.ps1 first." }
    $BaseBackupDir = $latest.FullName
}
Write-Host "Restoring from: $BaseBackupDir" -ForegroundColor Cyan
$started = Get-Date

# 0. Clean up any leftovers from a previous (e.g. failed) drill run.
# try/catch, not just 2>$null: on PowerShell 7.4+,
# $PSNativeCommandUseErrorActionPreference defaults to $true, so a native
# command's non-zero exit code becomes a terminating error under
# $ErrorActionPreference = "Stop" above REGARDLESS of stream redirection -
# "docker rm" on a container that doesn't exist yet (first run) would
# otherwise abort the whole script right here.
try { docker rm -f $TestContainerName *>$null } catch {}
try { docker volume rm "${TestContainerName}_data" *>$null } catch {}

try {
    Write-Host "[1/5] Creating a fresh volume and extracting the base backup into it..."
    docker volume create "${TestContainerName}_data" | Out-Null
    # pg_basebackup -Ft -Xs produces base.tar.gz (the data directory) AND
    # pg_wal.tar.gz (the WAL streamed during the backup, needed for the
    # backup to be self-consistent) as two separate files - both must be
    # extracted, the second one into pg_wal/ specifically.
    docker run --rm `
        -v "${TestContainerName}_data:/var/lib/postgresql/data" `
        -v "${BaseBackupDir}:/backup_in:ro" `
        postgres:15 `
        bash -c "tar -xzf /backup_in/base.tar.gz -C /var/lib/postgresql/data && mkdir -p /var/lib/postgresql/data/pg_wal && tar -xzf /backup_in/pg_wal.tar.gz -C /var/lib/postgresql/data/pg_wal && chown -R postgres:postgres /var/lib/postgresql/data && chmod 700 /var/lib/postgresql/data"
    if ($LASTEXITCODE -ne 0) { throw "Extracting base backup into the fresh volume failed (exit $LASTEXITCODE)" }

    Write-Host "[2/5] Starting the throwaway Postgres container on port $TestPort..."
    docker run -d --name $TestContainerName `
        -e POSTGRES_PASSWORD=1234qwerty `
        -p "${TestPort}:5432" `
        -v "${TestContainerName}_data:/var/lib/postgresql/data" `
        postgres:15 | Out-Null

    Write-Host "[3/5] Waiting for it to become ready..."
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        # Same try/catch reason as the cleanup above: pg_isready returning
        # non-zero (the expected, normal state on every iteration before
        # Postgres is ready) must not itself abort the script - only
        # $LASTEXITCODE below decides when to stop polling.
        try { docker exec $TestContainerName pg_isready -U postgres *>$null } catch {}
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    }
    if (-not $ready) {
        Write-Host "[FAIL] Restored instance did not become ready in time. Last 50 log lines:" -ForegroundColor Red
        docker logs $TestContainerName --tail 50
        throw "Restore drill failed: instance never became ready"
    }

    Write-Host "[4/5] Verifying data is queryable..."
    # Piped via stdin, not `psql -c "..."` as an argv - on Windows, embedded
    # double-quoted identifiers ("Comments") in a native exe's command-line
    # argument get silently stripped by Windows' own argv parsing (not
    # PowerShell's), which then makes Postgres fold the identifier to
    # lowercase (relation "comments" does not exist) - see
    # docs/manual_test_plan.md's "Windows / PowerShell equivalents" section
    # for the same bug, hit and fixed there first.
    $countOutput = @'
SELECT count(*) FROM "Comments";
'@ | docker exec -i $TestContainerName psql -U postgres -d telegram -t
    $count = if ($countOutput) { ($countOutput -join "").Trim() } else { "" }
    Write-Host "  Comments row count in restored instance: $count"
    if (-not $count -or $count -eq "0") {
        Write-Host "[WARN] Row count is empty or zero - restore may not have worked as expected. Investigate before trusting this backup." -ForegroundColor Yellow
    }

    $elapsed = (Get-Date) - $started
    Write-Host "[5/5] Done." -ForegroundColor Green
    Write-Host ""
    Write-Host "=== Restore drill result ===" -ForegroundColor Green
    Write-Host "Backup used:    $BaseBackupDir"
    Write-Host "Row count seen: $count"
    Write-Host "Time elapsed:   $($elapsed.ToString())  <- this run's RTO measurement"
    Write-Host ""
    Write-Host "Compare the row count above by hand against production at the time" -ForegroundColor Yellow
    Write-Host "the backup was taken, if you want to confirm exact consistency" -ForegroundColor Yellow
    Write-Host "rather than just 'it restores and is queryable'." -ForegroundColor Yellow
}
finally {
    Write-Host "Tearing down the throwaway container/volume..."
    try { docker rm -f $TestContainerName *>$null } catch {}
    try { docker volume rm "${TestContainerName}_data" *>$null } catch {}
}
