# Build the portable Windows desktop app: dist\AI-Reporting-Agent\ + dist\AI-Reporting-Agent-<Version>-win64.zip
# Usage: powershell -ExecutionPolicy Bypass -File desktop/build.ps1 [-Version beta] [-UseActivePython] [-CleanInstall]
# Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI.
param(
    [string]$Version = "beta",
    [switch]$UseActivePython,
    [switch]$CleanInstall
)
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$AppName = "AI-Reporting-Agent"
$DistDir = Join-Path $RepoRoot "dist\$AppName"
$ZipPath = Join-Path $RepoRoot "dist\$AppName-$Version-win64.zip"

function Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Fail([string]$msg) { Write-Host "BUILD FAILED: $msg" -ForegroundColor Red; Pop-Location; exit 1 }
function Check-Native([string]$what) { if ($LASTEXITCODE -ne 0) { Fail "$what (exit $LASTEXITCODE)" } }

Push-Location $RepoRoot  # PyInstaller writes build\ and dist\ relative to the current directory

# --- .gitignore must cover build outputs ---
$gitignore = Join-Path $RepoRoot ".gitignore"
$ignored = @()
if (Test-Path $gitignore) { $ignored = Get-Content $gitignore }
foreach ($entry in @(".venv-desktop/", "build/", "dist")) {
    if (-not (($ignored -contains $entry) -or ($ignored -contains $entry.TrimEnd("/")))) {
        Add-Content -Path $gitignore -Value $entry -Encoding ascii
        Write-Host "Added '$entry' to .gitignore"
    }
}

# --- Python 3.12 ---
Step "Locating Python"
if ($UseActivePython) {
    $Python = (Get-Command python).Source
} else {
    $Python = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $found = & py -3.12 -c "import sys; print(sys.executable)"
        if ($LASTEXITCODE -eq 0) { $Python = $found.Trim() }
    }
    if (-not $Python) {
        $fallback = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
        if (Test-Path $fallback) { $Python = $fallback }
    }
    if (-not $Python) { Fail "Python 3.12 not found (install it or pass -UseActivePython)" }
    $Venv = Join-Path $RepoRoot ".venv-desktop"
    if (-not (Test-Path (Join-Path $Venv "Scripts\python.exe"))) {
        Step "Creating .venv-desktop"
        & $Python -m venv $Venv
        Check-Native "venv creation"
    }
    $Python = Join-Path $Venv "Scripts\python.exe"
}
Write-Host "Python: $Python"
& $Python -m pip install --disable-pip-version-check -q -r (Join-Path $RepoRoot "desktop\requirements-build.txt")
Check-Native "pip install"

# --- inputs ---
$Template = Join-Path $RepoRoot "server\storage\templates\report_template.xlsx"
if (-not (Test-Path $Template)) { Fail "Missing $Template" }

# --- frontend (same-origin API: VITE_API_URL empty) ---
Step "Building frontend"
$env:VITE_API_URL = ""
if ($CleanInstall -or -not (Test-Path (Join-Path $RepoRoot "client\node_modules"))) {
    npm --prefix client ci
    Check-Native "npm ci"
}
npm --prefix client run build
Check-Native "npm run build"

# --- PyInstaller ---
Step "Running PyInstaller"
& $Python -m PyInstaller desktop\ai_reporting.spec --noconfirm --clean
Check-Native "PyInstaller"
$Exe = Join-Path $DistDir "$AppName.exe"
if (-not (Test-Path $Exe)) { Fail "Missing $Exe" }

Copy-Item (Join-Path $RepoRoot "desktop\.env.release") (Join-Path $DistDir ".env") -Force
Copy-Item (Join-Path $RepoRoot "desktop\README-HDSD.txt") (Join-Path $DistDir "README-HDSD.txt") -Force

# --- smoke test (GUI-subsystem exe: wait on the process to get its exit code) ---
Step "Smoke test"
# A storage\ left over from an earlier run would be counted as part of the build ($before) and ship in the zip.
$StaleStorage = Join-Path $DistDir "storage"
if (Test-Path -LiteralPath $StaleStorage) { Remove-Item -LiteralPath $StaleStorage -Recurse -Force }
$before = @(Get-ChildItem -LiteralPath $DistDir -Force | ForEach-Object { $_.Name })
$p = Start-Process -FilePath $Exe -ArgumentList "--smoke-test" -WorkingDirectory $DistDir -PassThru
$null = $p.Handle  # PS 5.1: keep a handle open so ExitCode is readable after exit
if (-not $p.WaitForExit(120000)) {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    $code = "timeout"
} else {
    $code = $p.ExitCode
}
if ($code -ne 0) {
    $log = Join-Path $DistDir "storage\logs\app.log"
    if (Test-Path $log) { Get-Content $log -Tail 60 }
    Fail "smoke test exit code: $code (storage\ left in $DistDir for inspection)"
}
Write-Host "Smoke test passed (exit 0)"

# Drop everything the smoke run created (storage\ db/logs/templates) so the zip ships clean.
Get-ChildItem -LiteralPath $DistDir -Force | Where-Object { $before -notcontains $_.Name } |
    ForEach-Object { Write-Host "Removing smoke-test output: $($_.Name)"; Remove-Item -LiteralPath $_.FullName -Recurse -Force }

# --- zip ---
Step "Compressing $ZipPath"
if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
# Entries written one by one: PS 5.1 Compress-Archive/CreateFromDirectory store "\" separators, which the zip spec forbids.
# Every entry sits under AI-Reporting-Agent/ so the zip extracts into its own folder; dotfiles (.env) included.
$zip = [System.IO.Compression.ZipFile]::Open($ZipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    $baseLen = (Split-Path -Parent $DistDir).Length + 1
    foreach ($file in Get-ChildItem -LiteralPath $DistDir -Recurse -File -Force) {
        $entry = $file.FullName.Substring($baseLen).Replace("\", "/")
        $null = [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $file.FullName, $entry, [System.IO.Compression.CompressionLevel]::Optimal)
    }
} finally { $zip.Dispose() }

$zip = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
try { $names = @($zip.Entries | ForEach-Object { $_.FullName }) } finally { $zip.Dispose() }
if ($names | Where-Object { $_.Contains("\") }) { Fail "zip entries must use / separators" }
foreach ($required in @("$AppName/$AppName.exe", "$AppName/.env", "$AppName/README-HDSD.txt")) {
    if ($names -notcontains $required) { Fail "zip is missing $required" }
}
if (-not ($names | Where-Object { $_.StartsWith("$AppName/_internal/") })) { Fail "zip is missing $AppName/_internal/" }
if ($names | Where-Object { $_.StartsWith("$AppName/storage/") }) { Fail "zip must not contain storage/" }
if ($names | Where-Object { $_.StartsWith("$AppName/_internal/fixtures/") }) { Fail "zip must not contain fixtures/" }

$sizeMb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
Write-Host "OK: $ZipPath ($sizeMb MB)" -ForegroundColor Green
Pop-Location
exit 0
