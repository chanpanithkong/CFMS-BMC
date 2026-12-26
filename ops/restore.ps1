# Puts a backup back into the system. Run it from any folder:
#   powershell -ExecutionPolicy Bypass -File ops\restore.ps1          choose a backup from a list
#   powershell -ExecutionPolicy Bypass -File ops\restore.ps1 -Undo    go back to the data from before the last restore
param([string]$File, [switch]$Undo)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not $Undo -and -not $File) {
    $found = @(docker compose --progress quiet run --rm -T --interactive=false --no-deps restore list | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if (-not $found) { Write-Host 'No backup was found.'; exit 1 }
    for ($i = 0; $i -lt $found.Count; $i++) {
        $when = [datetime]::ParseExact($found[$i].Substring(5, 15), 'yyyyMMdd_HHmmss', $null)
        Write-Host ('{0,3}.  {1:ddd d MMM yyyy, HH:mm}' -f ($i + 1), $when)
    }
    $n = 0
    if (-not [int]::TryParse((Read-Host 'Number of the backup to restore'), [ref]$n) -or $n -lt 1 -or $n -gt $found.Count) { Write-Host 'Nothing was changed.'; exit 1 }
    $File = $found[$n - 1]
}

$what = if ($Undo) { 'go back to the data from before the last restore' } else { "restore $File" }
Write-Host "This will $what. Everything entered after that moment disappears from the system, and nobody can work for a few minutes."
if ((Read-Host 'Type RESTORE to continue') -cne 'RESTORE') { Write-Host 'Nothing was changed.'; exit 1 }

if (-not $Undo) {
    Write-Host 'Saving the present data first...'
    docker compose exec -T pg_backup sh /ops/backup.sh now
    if ($LASTEXITCODE -ne 0) { Write-Host 'The present data could not be saved as a file. It is still kept in the database server for -Undo.' }
}
docker compose --progress quiet stop backend minio pg_backup
$code = 1
try {
    if ($Undo) { docker compose --progress quiet run --rm -T --interactive=false --no-deps restore undo } else { docker compose --progress quiet run --rm -T --no-deps restore restore $File }
    $code = $LASTEXITCODE
} finally {
    docker compose --progress quiet up -d --no-build --no-deps minio backend pg_backup
}
if ($code -ne 0) { Write-Host 'The restore did not finish. Read the message above.'; exit 1 }
Write-Host 'Done. The system is starting and is ready in about a minute. Everybody signs in again, with the password from that time. Check the latest orders before you go on.'
if (-not $Undo) { Write-Host 'To go back: powershell -ExecutionPolicy Bypass -File ops\restore.ps1 -Undo' }
