param(
    [string]$Version = "1.2.2",
    [switch]$SkipInstaller,
    [switch]$SkipPortable
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Staging = Join-Path $Root "packaging\staging"
$DemoData = Join-Path $Staging "demo_data"
$Release = Join-Path $Root "release"
$AppName = (-join @(0x5730,0x4EA7,0x6210,0x672C,0x7EFC,0x5408,0x53F0,0x8D26,0x7BA1,0x7406,0x7CFB,0x7EDF | ForEach-Object { [char]$_ })) + "V1.2.2"

$PyInstaller = Get-Command pyinstaller -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1
if (-not $PyInstaller) {
    $PyInstaller = Join-Path $Root ".venv\Scripts\pyinstaller.exe"
}
if (-not (Test-Path $PyInstaller)) {
    throw "PyInstaller is missing. Run: python -m pip install -r requirements-build.txt"
}
if (-not (Test-Path (Join-Path $Root "packaging\vendor\node.exe"))) {
    throw "Missing packaging\vendor\node.exe."
}
if (-not (Test-Path (Join-Path $Root "packaging\vendor\node_modules\pdfjs-dist"))) {
    throw "Missing packaging\vendor\node_modules\pdfjs-dist."
}
if (-not (Test-Path (Join-Path $Root "packaging\vendor\poppler\Library\bin\pdftoppm.exe"))) {
    throw "Missing Poppler under packaging\vendor\poppler."
}

Remove-Item $Staging -Recurse -Force -ErrorAction SilentlyContinue
New-Item $DemoData -ItemType Directory -Force | Out-Null
$env:LEDGER_APP_DATA_DIR = $DemoData
try {
    & python (Join-Path $Root "scripts\seed_demo_data.py")
    if ($LASTEXITCODE -ne 0) { throw "Demo data generation failed." }
} finally {
    Remove-Item Env:\LEDGER_APP_DATA_DIR -ErrorAction SilentlyContinue
}

& $PyInstaller --noconfirm --clean (Join-Path $Root "packaging\ledger_app.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

New-Item $Release -ItemType Directory -Force | Out-Null
$AppDist = Join-Path (Join-Path $Root "dist") $AppName
if (-not $SkipPortable) {
    $Portable = Join-Path $Release ($AppName + "_Portable_${Version}_x64.zip")
    Compress-Archive -Path (Join-Path $AppDist "*") -DestinationPath $Portable -Force
}

if (-not $SkipInstaller) {
    $IsccCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    $Iscc = if ($IsccCommand) { $IsccCommand.Source } else { $null }
    if (-not $Iscc) {
        $Iscc = @(
            (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
            (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe")
        ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    }
    if (-not $Iscc) { throw "Inno Setup ISCC.exe is missing. Use -SkipInstaller for an onedir-only build." }
    & $Iscc "/DAppVersion=$Version" "/DSourceDir=$AppDist" "/DOutputDir=$Release" (Join-Path $Root "packaging\installer.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }
}

Get-ChildItem $Release -File | Where-Object { $_.Extension -ne ".sha256" } | ForEach-Object {
    $Hash = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
    "$Hash  $($_.Name)" | Set-Content "$($_.FullName).sha256" -Encoding utf8
}
Write-Host "Build complete: $Release"
