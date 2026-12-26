# Makes this installation safe to use. Run it once, and again when the address of this computer changed:
#   powershell -ExecutionPolicy Bypass -File ops\setup.ps1
# It writes .env with random secrets (existing ones stay), makes the https certificate and restarts the system.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$envFile = if ($env:COMPOSE_ENV_FILES) { $env:COMPOSE_ENV_FILES } else { Join-Path (Get-Location) '.env' }
$utf8 = New-Object System.Text.UTF8Encoding($false)

function New-Secret {
    $signs = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $byte = New-Object byte[] 1
    $text = New-Object Text.StringBuilder
    while ($text.Length -lt 48) {
        $rng.GetBytes($byte)
        if ($byte[0] -lt 228) { [void]$text.Append($signs[$byte[0] % 57]) }   # 228 = 4 x 57, so every sign is equally likely
    }
    $text.ToString()
}
function Test-Ok([string]$what) { if ($LASTEXITCODE -ne 0) { Write-Host "Stopped: $what"; exit 1 } }

$published = 'cfms_secret', 'minioadmin123', 'change_me_postgres_password', 'change_me_minio_password'
if (Test-Path $envFile) { $lines = @([IO.File]::ReadAllLines($envFile)) } else { $lines = @('# Secrets of this installation. Keep a copy in a safe place, never in git.') }
$made = @()
foreach ($name in 'POSTGRES_PASSWORD', 'MINIO_ROOT_PASSWORD', 'JWT_SECRET_KEY', 'MESSAGING_SECRET_KEY') {
    $line = $lines | Where-Object { $_ -match "^$name=" } | Select-Object -Last 1
    $value = if ($line) { $line.Substring($name.Length + 1).Trim().Trim('"') } else { '' }
    if ($value -and $published -notcontains $value -and $value -notmatch '^(cfms-bmc-enterprise-jwt|replace-with-)') { continue }
    # Message keys that were saved with an earlier JWT_SECRET_KEY could not be read any more
    if ($name -eq 'MESSAGING_SECRET_KEY' -and $made -notcontains 'JWT_SECRET_KEY') { continue }
    $lines = @($lines | Where-Object { $_ -notmatch "^$name=" }) + "$name=$(New-Secret)"
    $made += $name
}
if ($made) {
    # The database keeps its password inside, so it changes first. Without a running database the new one is set at its first start.
    if ($made -contains 'POSTGRES_PASSWORD' -or $made -contains 'JWT_SECRET_KEY') {
        $env:POSTGRES_PASSWORD = 'not-used-here'; $env:MINIO_ROOT_PASSWORD = 'not-used-here'; $env:JWT_SECRET_KEY = 'not-used-here'
        $running = docker compose ps -q postgres
        $volume = docker volume ls -q --filter "name=^$(((docker compose config --format json | Out-String) | ConvertFrom-Json).volumes.pg_data.name)$"
        if ($volume -and -not $running) { Write-Host 'Start the database first: docker start cfms_postgres'; exit 1 }
        if ($running) {
            # Nobody stays signed in from before, and PINs that were made with the old key are gone
            if ($made -contains 'JWT_SECRET_KEY') {
                'update auth_sessions set revoked_at = now() where revoked_at is null; delete from pin_devices; delete from user_pins;' | docker compose exec -T postgres sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
                Test-Ok 'the earlier sessions could not be ended. Nothing else was changed.'
            }
            if ($made -contains 'POSTGRES_PASSWORD') {
                $new = ($lines | Where-Object { $_ -match '^POSTGRES_PASSWORD=' }).Substring(18)
                "\set ON_ERROR_STOP 1`nalter role :""u"" password '$new';" | docker compose exec -T postgres sh -c 'psql -q -v u="$POSTGRES_USER" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
                Test-Ok 'the database password could not be changed.'
            }
        }
        Remove-Item Env:POSTGRES_PASSWORD, Env:MINIO_ROOT_PASSWORD, Env:JWT_SECRET_KEY
    }
    [IO.File]::WriteAllLines($envFile, [string[]]$lines, $utf8)
    Write-Host "New secrets saved in ${envFile}: $($made -join ', ')"
}

# Another program may use the usual https port. The choice is kept, so the address of the tablets stays the same.
if (-not $env:HTTPS_PORT -and -not (@([IO.File]::ReadAllLines($envFile)) -match '^HTTPS_PORT=')) {
    $used = @(Get-NetTCPConnection -State Listen | ForEach-Object { $_.LocalPort })
    $port = 8443
    while ($used -contains $port) { $port++ }
    [IO.File]::AppendAllText($envFile, "HTTPS_PORT=$port`r`n", $utf8)
}

docker compose --progress quiet build backend frontend
Test-Ok 'the build failed.'
docker compose --progress quiet build frontoffice
Test-Ok 'the build failed.'

# The addresses under which tablets reach this computer. Virtual networks of Docker and WSL are left out.
$addresses = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.InterfaceAlias -notmatch 'vEthernet|WSL|Loopback|VirtualBox|VMware' -and $_.AddressState -eq 'Preferred' -and
    $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)' } | ForEach-Object { $_.IPAddress })
$computer = $env:COMPUTERNAME.ToLower()
$certs = if ($env:CERT_FOLDER) { $env:CERT_FOLDER } else { Join-Path (Get-Location) 'nginx\certs' }
[void](New-Item -ItemType Directory -Force $certs)
docker compose --progress quiet run --rm -T --interactive=false --no-deps -v "${certs}:/certs" backend python -m app.make_certificate /certs $computer "$computer.local" @addresses
Test-Ok 'the certificate could not be made.'

docker compose --progress quiet up -d
Test-Ok 'the system did not start. See: docker compose ps'
docker compose --progress quiet restart nginx
$http = (docker compose port nginx 80).Split(':')[-1]; $https = (docker compose port nginx 443).Split(':')[-1]
Write-Host "`nReady.`n  On this computer: http://localhost:$http"
foreach ($a in $addresses) { Write-Host "  On tablets and phones: https://${a}:$https/frontoffice   (certificate: https://${a}:$https/cafe-certificate.crt)" }
Write-Host "  First administrator password: docker compose exec backend python -m app.set_password admin"
