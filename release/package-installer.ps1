param(
    [string]$Version = "1.0.0"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Version = $Version.TrimStart("v")
if ($Version -notmatch '^\d+\.\d+\.\d+([.-][A-Za-z0-9.-]+)?$') {
    throw "Version must look like 1.0.0 or 1.0.0-beta.1."
}

$AppDistPath = Join-Path $ProjectRoot "release-work\dist\ULTRON"
if (-not (Test-Path (Join-Path $AppDistPath "ULTRON.exe"))) {
    throw "The packaged ULTRON app is missing. Build it first with build-installer.ps1."
}
$LicensePath = Join-Path $AppDistPath "licenses"
$OutputPath = Join-Path $ProjectRoot "release-output"

Copy-Item -LiteralPath (Join-Path $ProjectRoot "LICENSE") -Destination (Join-Path $AppDistPath "LICENSE") -Force
Copy-Item -LiteralPath (Join-Path $ProjectRoot "THIRD_PARTY_NOTICES.md") -Destination (Join-Path $AppDistPath "THIRD_PARTY_NOTICES.md") -Force
New-Item -ItemType Directory -Force -Path $LicensePath | Out-Null
Copy-Item -Path (Join-Path $ProjectRoot "LICENSES\*") -Destination $LicensePath -Force

$BuildPython = Join-Path $ProjectRoot "release-work\venv\Scripts\python.exe"
& $BuildPython (Join-Path $PSScriptRoot "generate_licenses.py") $LicensePath
if ($LASTEXITCODE -ne 0) { throw "Could not collect Python dependency license notices." }

$CompilerCandidates = @(
    (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 7\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
)
$Compiler = $CompilerCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Compiler) {
    $CompilerCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($CompilerCommand) { $Compiler = $CompilerCommand.Source }
}
if (-not $Compiler) { throw "Inno Setup 7 or 6 was not found. Install it to compile the Windows installer." }

$env:ULTRON_VERSION = $Version
$env:ULTRON_BUILD_DIR = $AppDistPath
$env:ULTRON_PROJECT_DIR = $ProjectRoot
New-Item -ItemType Directory -Force -Path $OutputPath | Out-Null
& $Compiler (Join-Path $PSScriptRoot "installer.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup could not compile the installer." }

$InstallerPath = Join-Path $OutputPath "ULTRON-Setup-$Version.exe"
if (-not (Test-Path $InstallerPath)) { throw "The expected setup file was not created: $InstallerPath" }
$Installer = Get-Item -LiteralPath $InstallerPath
$Hash = Get-FileHash -LiteralPath $Installer.FullName -Algorithm SHA256
Write-Host "Installer created: $($Installer.FullName)"
Write-Host ("Installer size: {0:N1} MB" -f ($Installer.Length / 1MB))
Write-Host "Installer SHA-256: $($Hash.Hash)"
