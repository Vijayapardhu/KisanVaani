$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    $python = (Resolve-Path .venv/Scripts/python.exe).Path
    Push-Location web
    try {
        if (-not (Test-Path node_modules/react-leaflet)) {
            npm ci
            if ($LASTEXITCODE) { throw "npm ci failed" }
        }
        npm run build
        if ($LASTEXITCODE) { throw "Build failed" }
    } finally { Pop-Location }
    & $python scripts/serve_demo.py
    if ($LASTEXITCODE) { throw "DEMO server stopped with an error" }
} finally { Pop-Location }
