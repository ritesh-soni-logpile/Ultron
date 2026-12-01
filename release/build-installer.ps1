param(
    [string]$Version = "1.0.0"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Version = $Version.TrimStart("v")
if ($Version -notmatch '^\d+\.\d+\.\d+([.-][A-Za-z0-9.-]+)?$') {
    throw "Version must look like 1.0.0 or 1.0.0-beta.1."
}

$WorkRoot = Join-Path $ProjectRoot "release-work"
$EnvironmentPath = Join-Path $WorkRoot "venv"
$BuildPython = Join-Path $EnvironmentPath "Scripts\python.exe"
$PackageRoot = Join-Path $WorkRoot "package"
$ModelsPath = Join-Path $PackageRoot "models"
$DistPath = Join-Path $WorkRoot "dist"
$AppDistPath = Join-Path $DistPath "ULTRON"
$LicensePath = Join-Path $AppDistPath "licenses"
$OutputPath = Join-Path $ProjectRoot "release-output"

New-Item -ItemType Directory -Force -Path $WorkRoot, $PackageRoot, $ModelsPath | Out-Null
if (-not (Test-Path $BuildPython)) {
    $PythonCommand = Get-Command python -ErrorAction Stop
    & $PythonCommand.Source -m venv $EnvironmentPath
    if ($LASTEXITCODE -ne 0) { throw "Could not create the isolated release build environment." }
}

& $BuildPython -m pip install --disable-pip-version-check -r (Join-Path $ProjectRoot "requirements-release.txt") -r (Join-Path $PSScriptRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install the pinned release build dependencies." }

& $BuildPython (Join-Path $PSScriptRoot "download_models.py") $ModelsPath
if ($LASTEXITCODE -ne 0) { throw "Could not download the verified Kokoro and Whisper model files." }

if (Test-Path $DistPath) {
    $ResolvedProject = [System.IO.Path]::GetFullPath($ProjectRoot).TrimEnd('\') + '\'
    $ResolvedDist = [System.IO.Path]::GetFullPath($DistPath)
    if (-not $ResolvedDist.StartsWith($ResolvedProject, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to clear a build output outside the project folder: $ResolvedDist"
    }
    if ((Split-Path -Leaf $ResolvedDist) -ne "dist" -or (Split-Path -Leaf (Split-Path -Parent $ResolvedDist)) -ne "release-work") {
        throw "Refusing to clear an unexpected build output path: $ResolvedDist"
    }
    Remove-Item -LiteralPath $DistPath -Recurse -Force
}
$PyInstallerArgs = @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--noconsole",
    "--name", "ULTRON",
    "--workpath", (Join-Path $WorkRoot "pyinstaller-work"),
    "--distpath", $DistPath,
    "--specpath", $WorkRoot,
    "--collect-all", "kokoro_onnx",
    "--collect-all", "onnxruntime",
    "--collect-all", "espeakng_loader",
    "--collect-all", "faster_whisper",
    "--collect-all", "ctranslate2",
    "--collect-all", "av",
    "--collect-all", "sounddevice",
    "--collect-all", "webview",
    "--collect-all", "google.genai",
    "--collect-all", "googleapiclient",
    "--collect-all", "yfinance",
    "--hidden-import", "google.auth.transport.requests",
    "--hidden-import", "google_auth_oauthlib.flow",
    "--add-data", "$(Join-Path $ProjectRoot 'frontend');frontend",
    "--add-data", "$(Join-Path $ProjectRoot 'skills');skills",
    "--add-data", "$ModelsPath;models",
    (Join-Path $ProjectRoot "ultron_launcher.py")
)
& $BuildPython @PyInstallerArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller could not build the ULTRON app." }

# Relocate ctranslate2/*.dll to _internal root to avoid Windows DLL load-order crashes.
$InternalDir = Join-Path $AppDistPath "_internal"
$Ct2Dir = Join-Path $InternalDir "ctranslate2"
if (Test-Path $Ct2Dir) {
    Get-ChildItem -Path $Ct2Dir -Filter "*.dll" | Move-Item -Destination $InternalDir -Force
}

& (Join-Path $PSScriptRoot "package-installer.ps1") -Version $Version

# Also create a standalone portable .zip with .portable marker file.
New-Item -ItemType Directory -Force -Path $OutputPath | Out-Null
$PortableStage = Join-Path $WorkRoot "portable-win64\ULTRON"
if (Test-Path $PortableStage) { Remove-Item -LiteralPath (Split-Path -Parent $PortableStage) -Recurse -Force }
New-Item -ItemType Directory -Force -Path $PortableStage | Out-Null
Copy-Item -Path "$AppDistPath\*" -Destination $PortableStage -Recurse -Force
New-Item -ItemType File -Path (Join-Path $PortableStage ".portable") -Force | Out-Null
$PortableZip = Join-Path $OutputPath "ULTRON-portable-win64-$Version.zip"
if (Test-Path $PortableZip) { Remove-Item -LiteralPath $PortableZip -Force }
Compress-Archive -Path $PortableStage -DestinationPath $PortableZip
Write-Host "Portable archive created: $PortableZip"
