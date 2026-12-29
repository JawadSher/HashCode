# Pinned Bun runtime bootstrap for HashCode OpenTUI development and tests.
# Usage: powershell -ExecutionPolicy Bypass -File ui/scripts/ensure-bun.ps1
# Prints the absolute path to the verified bun.exe on success.
param(
    [switch]$Force,
    [switch]$Diagnostics
)

$ErrorActionPreference = "Stop"
$Version = "1.5.0"

$architecture = [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture.ToString()
$assets = @{
    "X64" = @{
        File = "bun-windows-x64.zip"
        Sha256 = "a0d14cdac6a3b97cb232fa0786fd371f2634241067e3e6b7f0ed73dcb3054511"
    }
    "Arm64" = @{
        File = "bun-windows-aarch64.zip"
        Sha256 = "57487677cf4310a3770b6eab8758611cb267a40b50df5f13eefd0bcdff2e42c5"
    }
}
if (-not $assets.ContainsKey($architecture)) {
    throw "Unsupported Windows architecture '$architecture'. Pinned Bun $Version assets are defined for X64 and Arm64."
}
$asset = $assets[$architecture]
if ($Diagnostics) {
    Write-Host "Bun process architecture: $architecture"
    Write-Host "Bun release asset: $($asset.File)"
    Write-Host "Bun expected SHA256: $($asset.Sha256)"
}

$root = if ($env:HASHCODE_BUN_HOME) {
    $env:HASHCODE_BUN_HOME
} else {
    Join-Path $env:LOCALAPPDATA "hashcode-dev-tools"
}
$installDir = Join-Path $root "bun-$Version"
$bunExe = Join-Path $installDir "bun.exe"

if (-not $Force -and (Test-Path $bunExe)) {
    $existingVersion = (& $bunExe --version).Trim()
    if ($existingVersion -eq $Version) {
        Write-Output $bunExe
        exit 0
    }
    throw "Existing Bun at $bunExe reported '$existingVersion', expected pinned version '$Version'. Re-run with -Force to replace it."
}

$tempZip = Join-Path ([System.IO.Path]::GetTempPath()) "bun-$Version-$architecture-$([guid]::NewGuid().ToString('N')).zip"
$url = "https://github.com/oven-sh/bun/releases/download/bun-v$Version/$($asset.File)"
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
try {
    Invoke-WebRequest -Uri $url -OutFile $tempZip -UseBasicParsing
    $actualHash = (Get-FileHash -Algorithm SHA256 -Path $tempZip).Hash.ToLowerInvariant()
    if ($Diagnostics) {
        Write-Host "Bun downloaded SHA256: $actualHash"
    }
    if ($actualHash -ne $asset.Sha256) {
        throw "SHA256 mismatch for $url (expected $($asset.Sha256), got $actualHash)."
    }
    if ($Diagnostics) {
        Write-Host "Bun archive checksum: verified"
    }
    Expand-Archive -Path $tempZip -DestinationPath $installDir -Force
    $found = Get-ChildItem -Path $installDir -Recurse -Filter bun.exe | Select-Object -First 1
    if (-not $found) {
        throw "bun.exe was not found in the downloaded archive."
    }
    if ($found.FullName -ne $bunExe) {
        Copy-Item -Path $found.FullName -Destination $bunExe -Force
    }
} finally {
    if (Test-Path $tempZip) {
        Remove-Item -Path $tempZip -Force -ErrorAction SilentlyContinue
    }
}

$installedVersion = (& $bunExe --version).Trim()
if ($installedVersion -ne $Version) {
    throw "Installed Bun reported '$installedVersion', expected '$Version'."
}
Write-Output $bunExe
