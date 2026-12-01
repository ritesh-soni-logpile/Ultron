param(
    [string]$Repo = "ritesh-soni-logpile/Ultron",
    [string]$Version = "1.0.0",
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA "Programs\ULTRON")
)

$ErrorActionPreference = "Stop"
$ZipName = "ULTRON-portable-win64-$Version.zip"
$Url = "https://github.com/$Repo/releases/download/v$Version/$ZipName"
$TempZip = Join-Path $env:TEMP $ZipName

Write-Host "Downloading ULTRON $Version..."
Invoke-WebRequest -Uri $Url -OutFile $TempZip -UseBasicParsing

$Parent = Split-Path -Parent $InstallDir
if (Test-Path $InstallDir) { Remove-Item -LiteralPath $InstallDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Parent | Out-Null
Expand-Archive -Path $TempZip -DestinationPath $Parent -Force
Remove-Item -LiteralPath $TempZip -Force

# Remove .portable marker so installed mode stores user data in %LOCALAPPDATA%\ULTRON
$PortableMarker = Join-Path $InstallDir ".portable"
if (Test-Path $PortableMarker) { Remove-Item -LiteralPath $PortableMarker -Force }

$ExePath = Join-Path $InstallDir "ULTRON.exe"
$Shell = New-Object -ComObject WScript.Shell
$StartMenu = [Environment]::GetFolderPath("Programs")
$Shortcut = $Shell.CreateShortcut((Join-Path $StartMenu "ULTRON.lnk"))
$Shortcut.TargetPath = $ExePath
$Shortcut.WorkingDirectory = $InstallDir
$Shortcut.Save()

Write-Host "ULTRON installed to $InstallDir"
Write-Host "Launch ULTRON from the Start Menu or run: $ExePath"
