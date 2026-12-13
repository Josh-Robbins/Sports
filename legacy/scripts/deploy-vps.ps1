param(
    [string]$SshHost = "servercheap-vps",
    [string]$RemoteDir = "/home/dev/apps/official-cbb",
    [string]$Domain = "ncaa.covalentdesigns.com",
    [int]$Season = 2026,
    [int]$NcaaSeasonYear = 2025,
    [switch]$SkipWarmup
)

$ErrorActionPreference = "Stop"

function Invoke-Step {
    param(
        [string]$Message,
        [scriptblock]$Action
    )

    Write-Host ""
    Write-Host "==> $Message"
    & $Action
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$timestamp = Get-Date -Format "yyyyMMddHHmmss"
$archivePath = Join-Path $env:TEMP "official-cbb-$timestamp.tar.gz"
$remoteArchive = "$RemoteDir.tar.gz"
$volumeName = "official-cbb_official-cbb-data"

$archiveItems = @(
    ".dockerignore",
    ".env.example",
    "Dockerfile",
    "README.md",
    "compose.prod.yaml",
    "pyproject.toml",
    "uv.lock",
    "src",
    "frontend/public",
    "frontend/scripts",
    "frontend/src",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/tsconfig.json",
    "frontend/tsconfig.node.json",
    "frontend/vite.config.ts"
)

try {
    Invoke-Step "Creating deployment archive" {
        Push-Location $repoRoot
        try {
            if (Test-Path $archivePath) {
                Remove-Item $archivePath -Force
            }
            & tar.exe -czf $archivePath @archiveItems
        }
        finally {
            Pop-Location
        }
    }

    Invoke-Step "Uploading archive to $SshHost" {
        & scp $archivePath "${SshHost}:${remoteArchive}"
    }

    Invoke-Step "Refreshing remote app directory" {
        & ssh $SshHost "rm -rf '$RemoteDir' && mkdir -p '$RemoteDir' && tar -xzf '$remoteArchive' -C '$RemoteDir' && rm '$remoteArchive'"
    }

    Invoke-Step "Preparing the persistent Docker volume for the non-root app user" {
        & ssh $SshHost "docker volume create '$volumeName' >/dev/null && docker run --rm -v '${volumeName}:/data' alpine:3.22 sh -c 'chown -R 10001:10001 /data' >/dev/null"
    }

    Invoke-Step "Deploying the hardened production stack" {
        & ssh $SshHost "cd '$RemoteDir' && docker compose -f compose.prod.yaml up --build -d"
    }

    Invoke-Step "Verifying remote container status" {
        & ssh $SshHost "cd '$RemoteDir' && docker compose -f compose.prod.yaml ps"
    }

    Invoke-Step "Checking public health endpoint" {
        & curl.exe -fsS "https://$Domain/healthz"
        Write-Host ""
    }

    if (-not $SkipWarmup) {
        Invoke-Step "Seeding shared source watches" {
            & curl.exe -fsS -X POST "https://$Domain/watches/seed-year-round"
            Write-Host ""
        }

        $syncPayload = @{
            season = $Season
            ncaa_season_year = $NcaaSeasonYear
        } | ConvertTo-Json -Compress

        Invoke-Step "Syncing tournament data for season $Season" {
            $syncPayload | & curl.exe -fsS -X POST "https://$Domain/tournaments/sync" -H "Content-Type: application/json" --data-binary "@-"
            Write-Host ""
        }

        $watchPayload = @{ limit = 10 } | ConvertTo-Json -Compress

        Invoke-Step "Running due watches once for a warm cache" {
            $watchPayload | & curl.exe -fsS -X POST "https://$Domain/watches/run-due" -H "Content-Type: application/json" --data-binary "@-"
            Write-Host ""
        }
    }

    Invoke-Step "Checking routed dashboard redirect" {
        & curl.exe -fsSI "https://$Domain/"
    }

    Invoke-Step "Checking stream health" {
        & curl.exe -fsS "https://$Domain/stream-health"
        Write-Host ""
    }

    Invoke-Step "Checking client state" {
        & curl.exe -fsS "https://$Domain/client-state"
        Write-Host ""
    }
}
finally {
    if (Test-Path $archivePath) {
        Remove-Item $archivePath -Force
    }
}
