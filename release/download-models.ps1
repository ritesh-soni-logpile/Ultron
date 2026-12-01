param(
    [string]$Destination = (Join-Path (Split-Path $PSScriptRoot -Parent) "models")
)

$ErrorActionPreference = "Stop"
$Destination = [System.IO.Path]::GetFullPath($Destination)
New-Item -ItemType Directory -Force -Path $Destination | Out-Null

$ModelFiles = @(
    @{
        Name = "kokoro-v1.0.onnx"
        Url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.onnx"
        Sha256 = "BEB0D1848DEE9A49DA392CC3DF26958D46CFA35D321EDF434F52949153F0DF3A"
    },
    @{
        Name = "voices-v1.0.bin"
        Url = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin"
        Sha256 = "BCA610B8308E8D99F32E6FE4197E7EC01679264EFED0CAC9140FE9C29F1FBF7D"
    }
)

foreach ($ModelFile in $ModelFiles) {
    $Target = Join-Path $Destination $ModelFile.Name
    $IsValid = $false
    if (Test-Path $Target) {
        $IsValid = (Get-FileHash -LiteralPath $Target -Algorithm SHA256).Hash -eq $ModelFile.Sha256
    }
    if ($IsValid) {
        Write-Host "Using verified $($ModelFile.Name)"
        continue
    }

    $Partial = "$Target.download"
    Invoke-WebRequest -Uri $ModelFile.Url -OutFile $Partial -UseBasicParsing
    $DownloadedHash = (Get-FileHash -LiteralPath $Partial -Algorithm SHA256).Hash
    if ($DownloadedHash -ne $ModelFile.Sha256) {
        Remove-Item -LiteralPath $Partial -Force
        throw "SHA-256 check failed for $($ModelFile.Name). The file was not kept."
    }
    Move-Item -LiteralPath $Partial -Destination $Target -Force
    Write-Host "Downloaded and verified $($ModelFile.Name)"
}
