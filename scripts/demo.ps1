$ErrorActionPreference="Stop"
Set-Location (Split-Path $PSScriptRoot)
$python=(Resolve-Path .venv/Scripts/python.exe).Path
function New-DemoValue { & $python -c "import secrets;print(secrets.token_hex(24))" }
$env:DEMO_MODE="1"
$env:SCHEME_REFRESH="0"
$env:WEB_ORIGIN="http://127.0.0.1:8086"
$env:JWT_SECRET=New-DemoValue
$env:REFRESH_TOKEN_SECRET=New-DemoValue
$env:DATABASE_PATH=Join-Path $env:TEMP ("kv-demo-"+[guid]::NewGuid()+".db")
$password=New-DemoValue
foreach ($role in "ADMIN","DAO","MAO","VAA","FARMER","INSURER_ASSESSOR") {
    Set-Item -Path "Env:$($role)_PASSWORD" -Value $password
}
Push-Location web
npm ci
if ($LASTEXITCODE) {throw "npm ci failed"}
npm run build
if ($LASTEXITCODE) {throw "Build failed"}
Pop-Location
Set-Location backend
& $python seed_demo.py
if ($LASTEXITCODE) {throw "Seed failed"}
Write-Host "DEMO http://127.0.0.1:8086/portal/  Password $password"
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8086
