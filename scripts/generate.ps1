$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
$oldGoBin = $env:GOBIN
$oldPath = $env:PATH
try {
    $env:GOBIN = Join-Path $root '.tools/bin'
    New-Item -ItemType Directory -Path $env:GOBIN -Force | Out-Null
    $env:PATH = "$($env:GOBIN);$env:PATH"
    foreach ($generator in @('github.com/bufbuild/buf/cmd/buf@v1.47.2', 'google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.12', 'connectrpc.com/connect/cmd/protoc-gen-connect-go@v1.21.1')) {
        go install $generator
        if ($LASTEXITCODE -ne 0) { throw "Generator install failed: $generator" }
    }
    npm --prefix frontend ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency install failed' }
    buf generate
    if ($LASTEXITCODE -ne 0) { throw 'Protocol generation failed' }
} finally {
    $env:GOBIN = $oldGoBin
    $env:PATH = $oldPath
    Pop-Location
}
