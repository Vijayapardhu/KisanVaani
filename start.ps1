# Install dependencies and run the isolated DEMO without creating a local .env.
param([switch]$SkipTests, [switch]$NoStart)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
    if (!(Test-Path $python)) {
        python -m venv .venv
        if ($LASTEXITCODE) { throw "Virtual environment creation failed" }
    }
    & $python -m pip install -r backend/requirements-dev.txt -r eval/requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
    npm.cmd --prefix web ci
    if ($LASTEXITCODE) { throw "npm ci failed" }
    & ./web/node_modules/.bin/tsc.cmd --project web --noEmit
    if ($LASTEXITCODE) { throw "TypeScript check failed" }
    if (!$SkipTests) {
        & $python -m pytest backend -q
        if ($LASTEXITCODE) { throw "Backend tests failed" }
    }
    if ($NoStart) {
        npm.cmd --prefix web run build
        if ($LASTEXITCODE) { throw "Web build failed" }
    } else {
        & ./scripts/demo.ps1
    }
} finally { Pop-Location }
