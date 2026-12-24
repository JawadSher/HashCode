#requires -Version 5.1
<#
.SYNOPSIS
Installs HashCode for the current Windows user without administrator rights.

.DESCRIPTION
Host this script over HTTPS at https://YOUR-DOMAIN.com/install.ps1 and run:

    irm https://YOUR-DOMAIN.com/install.ps1 | iex

The script checks Windows architecture, reuses an existing uv or installs it
from its official GitHub release (validating the published SHA-256 checksum),
uses a compatible Python 3.14+ interpreter or installs a private uv-managed
Python 3.14 without changing system Python or its PATH/registry, installs the
published hashcode-cli package into an isolated uv tool environment, adds the
normalized uv tool bin directory to the user and current-process PATH only
when needed, verifies the installed version metadata and the real
`hashcode --version`/`hashcode --help` commands from outside the repository,
and prints usage.

No administrator privileges are required. Existing user configuration under
%APPDATA%\hashcode is never modified or deleted.
#>
[CmdletBinding()]
param(
    [string]$Version = $env:HASHCODE_VERSION,
    [string]$UvVersion = $(if ($env:HASHCODE_UV_VERSION) { $env:HASHCODE_UV_VERSION } else { '0.13.7' }),
    [switch]$SkipPathUpdate
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:DefaultUvVersion = '0.13.7'
$script:HashCodePackageName = 'hashcode-cli'
$script:OfficialPyPiIndex = 'https://pypi.org/simple'
$script:UvReleaseBaseUrl = 'https://github.com/astral-sh/uv/releases/download'
$script:LastCommandExitCode = 0

function Test-IsWindows {
    $isWindowsVariable = Get-Variable -Name IsWindows -ErrorAction SilentlyContinue
    if ($null -ne $isWindowsVariable) {
        return [bool]$isWindowsVariable.Value
    }
    return ([System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT)
}

function Assert-IsWindows {
    if (-not (Test-IsWindows)) {
        throw 'HashCode installer supports Windows only.'
    }
}

function Resolve-PathEntry {
    param([string]$Entry)
    if ($null -eq $Entry) {
        return ''
    }
    $text = $Entry.Trim()
    if ([string]::IsNullOrWhiteSpace($text)) {
        return ''
    }
    if ($text.Length -ge 2 -and $text.StartsWith('"') -and $text.EndsWith('"')) {
        $text = $text.Substring(1, $text.Length - 2).Trim()
    }
    if ([string]::IsNullOrWhiteSpace($text)) {
        return ''
    }
    try {
        $text = [Environment]::ExpandEnvironmentVariables($text)
    } catch {
        # Keep the raw value if it cannot be expanded.
    }
    $text = $text -replace '/', '\'
    try {
        $text = [System.IO.Path]::GetFullPath($text)
    } catch {
        # Keep the trimmed text for malformed legacy PATH entries.
    }
    if ($text.Length -gt 3) {
        $text = $text.TrimEnd('\')
    } elseif ($text.Length -eq 2 -and $text.EndsWith(':')) {
        $text = $text + '\'
    }
    return $text
}

function Get-NormalizedPathEntry {
    param([string]$Entry)
    $resolved = Resolve-PathEntry -Entry $Entry
    if ([string]::IsNullOrWhiteSpace($resolved)) {
        return ''
    }
    return $resolved.ToUpperInvariant()
}

function Test-PathListContains {
    param(
        [string]$PathValue,
        [string]$Entry
    )
    if ([string]::IsNullOrWhiteSpace($Entry)) {
        return $false
    }
    $normalizedEntry = Get-NormalizedPathEntry -Entry $Entry
    if ([string]::IsNullOrWhiteSpace($normalizedEntry)) {
        return $false
    }
    if ([string]::IsNullOrEmpty($PathValue)) {
        return $false
    }
    foreach ($part in ($PathValue -split ';')) {
        if ([string]::IsNullOrWhiteSpace($part)) {
            continue
        }
        if ((Get-NormalizedPathEntry -Entry $part) -eq $normalizedEntry) {
            return $true
        }
    }
    return $false
}

function Merge-PathEntry {
    param(
        [string]$PathValue,
        [string]$Entry
    )
    if ([string]::IsNullOrWhiteSpace($Entry)) {
        throw 'PATH entry cannot be empty.'
    }
    if (Test-PathListContains -PathValue $PathValue -Entry $Entry) {
        return $PathValue
    }
    if ([string]::IsNullOrEmpty($PathValue)) {
        return $Entry
    }
    if ($PathValue.EndsWith(';')) {
        return $PathValue + $Entry
    }
    return $PathValue + ';' + $Entry
}

function Remove-PathListEntry {
    param(
        [string]$PathValue,
        [string]$Entry
    )
    if ([string]::IsNullOrEmpty($PathValue) -or [string]::IsNullOrWhiteSpace($Entry)) {
        return $PathValue
    }
    $normalizedEntry = Get-NormalizedPathEntry -Entry $Entry
    $remaining = @()
    foreach ($part in ($PathValue -split ';')) {
        if ([string]::IsNullOrWhiteSpace($part)) {
            continue
        }
        if ((Get-NormalizedPathEntry -Entry $part) -ne $normalizedEntry) {
            $remaining += $part
        }
    }
    return ($remaining -join ';')
}

function Get-UserProfileDirectory {
    $userProfile = $env:USERPROFILE
    if ([string]::IsNullOrWhiteSpace($userProfile)) {
        $userProfile = [Environment]::GetFolderPath('UserProfile')
    }
    return $userProfile
}

function Get-WindowsArchitecture {
    param(
        [string]$Architecture = $env:PROCESSOR_ARCHITECTURE,
        [string]$NativeArchitecture = $env:PROCESSOR_ARCHITEW6432
    )
    $value = if (-not [string]::IsNullOrWhiteSpace($NativeArchitecture)) {
        $NativeArchitecture
    } else {
        $Architecture
    }
    if ([string]::IsNullOrWhiteSpace($value)) {
        return 'unsupported'
    }
    switch ($value.ToUpperInvariant()) {
        'AMD64' { return 'x64' }
        'X64' { return 'x64' }
        'ARM64' { return 'arm64' }
        default { return 'unsupported' }
    }
}

function Get-UvReleaseAssetName {
    param([string]$Architecture)
    switch ($Architecture) {
        'x64' { return 'uv-x86_64-pc-windows-msvc.zip' }
        'arm64' { return 'uv-aarch64-pc-windows-msvc.zip' }
        default {
            throw "Unsupported Windows architecture '$Architecture'. HashCode supports x64 and ARM64."
        }
    }
}

function Test-CompatiblePythonVersion {
    param([string]$VersionText)
    if ([string]::IsNullOrWhiteSpace($VersionText)) {
        return $false
    }
    $match = [regex]::Match($VersionText, '(\d+)\.(\d+)')
    if (-not $match.Success) {
        return $false
    }
    $major = [int]$match.Groups[1].Value
    $minor = [int]$match.Groups[2].Value
    return ($major -gt 3) -or ($major -eq 3 -and $minor -ge 14)
}

function Test-PythonExecutable {
    param(
        [string]$Executable,
        [string[]]$PrefixArguments = @()
    )
    if ([string]::IsNullOrWhiteSpace($Executable)) {
        return $null
    }
    try {
        $previousErrorActionPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $probeArguments = @($PrefixArguments) + @(
            '-c',
            'import sys; print(sys.executable); print(sys.version_info.major, sys.version_info.minor, sep=chr(46))'
        )
        $output = & $Executable @probeArguments 2>$null
        $probeExitCode = $LASTEXITCODE
        $ErrorActionPreference = $previousErrorActionPreference
        if ($probeExitCode -ne 0) {
            return $null
        }
        $lines = @($output | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ })
        if ($lines.Count -lt 2) {
            return $null
        }
        if (-not (Test-CompatiblePythonVersion -VersionText $lines[$lines.Count - 1])) {
            return $null
        }
        return $lines[0]
    } catch {
        return $null
    } finally {
        if (Get-Variable -Name previousErrorActionPreference -Scope Local -ErrorAction SilentlyContinue) {
            $ErrorActionPreference = $previousErrorActionPreference
        }
    }
}

function Find-CompatiblePython {
    param([string[]]$CandidateCommands = @('py.exe', 'python.exe'))
    foreach ($commandName in $CandidateCommands) {
        $command = Get-Command $commandName -ErrorAction SilentlyContinue
        if ($null -eq $command) {
            continue
        }
        if ($commandName -like 'py*') {
            foreach ($selector in @('-3.14', '-3')) {
                $pythonPath = Test-PythonExecutable -Executable $command.Source -PrefixArguments @($selector)
                if ($pythonPath) {
                    return $pythonPath
                }
            }
        } else {
            $pythonPath = Test-PythonExecutable -Executable $command.Source
            if ($pythonPath) {
                return $pythonPath
            }
        }
    }
    return $null
}

function Find-UvCompatiblePython {
    param(
        [string]$UvPath,
        [string]$Request = '3.14'
    )
    if ([string]::IsNullOrWhiteSpace($UvPath)) {
        return $null
    }
    $pushed = $false
    try {
        try {
            Push-Location ([System.IO.Path]::GetTempPath())
            $pushed = $true
            $output = Invoke-CleanUvCommand -UvPath $UvPath -Arguments @(
                '--no-config', 'python', 'find', '--no-project',
                '--no-python-downloads', $Request
            ) -Capture
        } finally {
            if ($pushed) {
                Pop-Location
            }
        }
        if ($script:LastCommandExitCode -ne 0 -or $null -eq $output) {
            return $null
        }
        foreach ($line in @($output | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ -and $_ -notmatch '^(warning|error):' })) {
            $candidate = Test-PythonExecutable -Executable $line
            if ($candidate) {
                return $candidate
            }
        }
    } catch {
        return $null
    }
    return $null
}

function Install-ManagedPython {
    param(
        [string]$UvPath,
        [string]$Request = '3.14'
    )
    Write-Host "No compatible Python $Request was found. Installing a private uv-managed Python $Request..."
    Invoke-CleanUvCommand -UvPath $UvPath -Arguments @(
        '--no-config', 'python', 'install', $Request, '--no-registry', '--no-bin'
    )
    if ($script:LastCommandExitCode -ne 0) {
        throw "Python $Request installation failed (uv exit code $($script:LastCommandExitCode)). Check network/proxy access and rerun the installer, or install Python $Request from https://www.python.org/downloads/windows/ and retry."
    }
    $pythonPath = Find-UvCompatiblePython -UvPath $UvPath -Request $Request
    if ([string]::IsNullOrWhiteSpace($pythonPath)) {
        throw "uv installed Python $Request but no compatible interpreter could be located."
    }
    return $pythonPath
}

function Invoke-CleanUvCommand {
    param(
        [string]$UvPath,
        [string[]]$Arguments,
        [switch]$Capture
    )
    $saved = @{}
    $scrubbedNames = @(
        'UV_FIND_LINKS',
        'UV_NO_INDEX',
        'UV_NO_SOURCES',
        'UV_CONFIG_FILE'
    )
    foreach ($name in @([Environment]::GetEnvironmentVariables('Process').Keys)) {
        if ($name -notlike 'UV_*') {
            continue
        }
        $upperName = $name.ToUpperInvariant()
        if ($upperName -notlike '*INDEX*' -and $upperName -notin $scrubbedNames) {
            continue
        }
        $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $previousErrorActionPreference = $ErrorActionPreference
    try {
        # Native tools may write progress or warnings to stderr. Capture those
        # lines instead of letting Windows PowerShell 5.1 turn them into
        # terminating errors; callers inspect $script:LastCommandExitCode.
        $ErrorActionPreference = 'Continue'
        $script:LastCommandExitCode = 1
        if ($Capture) {
            $output = & $UvPath @Arguments 2>&1
            $script:LastCommandExitCode = $LASTEXITCODE
            return $output
        }
        & $UvPath @Arguments
        $script:LastCommandExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        foreach ($name in $saved.Keys) {
            [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
        }
    }
}

function Find-UvCommand {
    $command = Get-Command 'uv.exe' -ErrorAction SilentlyContinue
    if ($null -ne $command -and $command.Source) {
        return $command.Source
    }
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($env:UV_INSTALL_DIR)) {
        $candidates += Join-Path $env:UV_INSTALL_DIR 'uv.exe'
    }
    if (-not [string]::IsNullOrWhiteSpace($env:XDG_BIN_HOME)) {
        $candidates += Join-Path $env:XDG_BIN_HOME 'uv.exe'
    }
    $userProfile = Get-UserProfileDirectory
    if (-not [string]::IsNullOrWhiteSpace($userProfile)) {
        $candidates += Join-Path (Join-Path $userProfile '.local\bin') 'uv.exe'
    }
    if (-not [string]::IsNullOrWhiteSpace($env:CARGO_HOME)) {
        $candidates += Join-Path (Join-Path $env:CARGO_HOME 'bin') 'uv.exe'
    }
    foreach ($candidate in $candidates) {
        $resolved = Resolve-PathEntry -Entry $candidate
        if (-not [string]::IsNullOrWhiteSpace($resolved) -and (Test-Path -LiteralPath $resolved -PathType Leaf)) {
            return $resolved
        }
    }
    return $null
}

function Get-NormalizedHashCodeVersion {
    param([string]$VersionText)
    if ([string]::IsNullOrWhiteSpace($VersionText)) {
        return ''
    }
    $normalized = $VersionText.Trim()
    if ($normalized.StartsWith('v') -or $normalized.StartsWith('V')) {
        $normalized = $normalized.Substring(1)
    }
    if ($normalized -notmatch '^[0-9][0-9A-Za-z.+-]{0,63}$') {
        throw "Invalid HashCode version '$VersionText'."
    }
    return $normalized
}

function Convert-WebResponseText {
    param($Content)
    if ($Content -is [byte[]]) {
        return [System.Text.Encoding]::UTF8.GetString($Content)
    }
    if ($null -eq $Content) {
        return ''
    }
    return [string]::Join('', @($Content | ForEach-Object { [string]$_ }))
}

function Get-Sha256Hex {
    param([string]$FilePath)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($FilePath)
        try {
            $hashBytes = $sha.ComputeHash($stream)
            return (($hashBytes | ForEach-Object { $_.ToString('x2') }) -join '')
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
}

function Assert-FileSha256 {
    param(
        [string]$FilePath,
        [string]$ExpectedSha256
    )
    if ([string]::IsNullOrWhiteSpace($ExpectedSha256)) {
        throw 'Published SHA-256 checksum is empty; refusing to continue.'
    }
    $expected = ($ExpectedSha256.Trim() -split '\s+')[0].ToLowerInvariant()
    if ($expected -notmatch '^[0-9a-f]{64}$') {
        throw 'Published SHA-256 checksum is invalid; refusing to continue.'
    }
    $actual = (Get-Sha256Hex -FilePath $FilePath).ToLowerInvariant()
    if ($actual -ne $expected) {
        throw "SHA-256 checksum mismatch for downloaded artifact. Expected $expected, got $actual. Installation aborted."
    }
}

function Assert-UvArchive {
    param([string]$ArchivePath)
    try {
        Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop
    } catch {
        # Windows PowerShell 5.1 may already have the assembly loaded.
    }
    try {
        $archive = [System.IO.Compression.ZipFile]::OpenRead($ArchivePath)
    } catch {
        throw "Downloaded uv archive is not a valid ZIP file: $($_.Exception.Message)"
    }
    try {
        $entries = @($archive.Entries)
        if ($entries.Count -eq 0) {
            throw 'Downloaded uv archive is empty.'
        }
        $hasUv = $false
        foreach ($entry in $entries) {
            $name = [string]$entry.FullName
            if ([string]::IsNullOrWhiteSpace($name)) {
                continue
            }
            $normalized = $name -replace '/', '\'
            if ([System.IO.Path]::IsPathRooted($normalized) -or $normalized -match '(^|\\)\.\.(\\|$)') {
                throw 'Downloaded uv archive contains an unsafe entry path.'
            }
            if ([System.IO.Path]::GetFileName($normalized) -ieq 'uv.exe') {
                $hasUv = $true
            }
        }
        if (-not $hasUv) {
            throw 'Downloaded uv archive does not contain uv.exe.'
        }
    } finally {
        $archive.Dispose()
    }
}

function Install-Uv {
    param(
        [string]$Architecture,
        [string]$RequestedUvVersion = $script:DefaultUvVersion
    )
    if ($RequestedUvVersion -notmatch '^[0-9][0-9A-Za-z.+-]{0,40}$') {
        throw "Invalid uv version '$RequestedUvVersion'."
    }
    $assetName = Get-UvReleaseAssetName -Architecture $Architecture
    $releaseBase = "$($script:UvReleaseBaseUrl)/$RequestedUvVersion"
    $assetUrl = "$releaseBase/$assetName"
    $checksumUrl = "$assetUrl.sha256"
    $tempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ("hashcode-uv-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDirectory -Force | Out-Null
    $temporaryTargets = @()
    try {
        $archivePath = Join-Path $tempDirectory $assetName
        Write-Host "Downloading uv $RequestedUvVersion from official GitHub releases..."
        Invoke-WebRequest -Uri $assetUrl -OutFile $archivePath -UseBasicParsing
        $checksumResponse = Invoke-WebRequest -Uri $checksumUrl -UseBasicParsing
        $expectedChecksum = Convert-WebResponseText -Content $checksumResponse.Content
        Assert-FileSha256 -FilePath $archivePath -ExpectedSha256 $expectedChecksum
        Assert-UvArchive -ArchivePath $archivePath

        $extractDirectory = Join-Path $tempDirectory 'extract'
        Expand-Archive -LiteralPath $archivePath -DestinationPath $extractDirectory -Force
        $uvBinary = Get-ChildItem -LiteralPath $extractDirectory -Filter 'uv.exe' -Recurse -File |
            Select-Object -First 1
        if ($null -eq $uvBinary) {
            throw 'uv.exe was not found in the verified uv archive.'
        }
        $installDirectory = if (-not [string]::IsNullOrWhiteSpace($env:UV_INSTALL_DIR)) {
            $env:UV_INSTALL_DIR
        } else {
            Join-Path (Get-UserProfileDirectory) '.local\bin'
        }
        $installDirectory = Resolve-PathEntry -Entry $installDirectory
        New-Item -ItemType Directory -Path $installDirectory -Force | Out-Null
        $targetUv = Join-Path $installDirectory 'uv.exe'
        $stagedUv = Join-Path $installDirectory ('.uv-' + [Guid]::NewGuid().ToString('N') + '.exe')
        $temporaryTargets += $stagedUv
        Copy-Item -LiteralPath $uvBinary.FullName -Destination $stagedUv -Force
        $versionOutput = Invoke-CleanUvCommand -UvPath $stagedUv -Arguments @('--version') -Capture
        if ($script:LastCommandExitCode -ne 0) {
            throw "Downloaded uv could not be executed (uv --version exit code $($script:LastCommandExitCode))."
        }
        $versionText = (@(
            $versionOutput |
                ForEach-Object { $_.ToString().Trim() } |
                Where-Object { $_ -and $_ -notmatch '^(warning|error):' }
        ) -join ' ').Trim()
        $versionMatch = [regex]::Match($versionText, '^uv\s+(\S+)')
        if (-not $versionMatch.Success) {
            throw "Downloaded uv returned unexpected --version output: '$versionText'."
        }
        $installedUvVersion = $versionMatch.Groups[1].Value
        if ($installedUvVersion -ine $RequestedUvVersion) {
            throw "Downloaded uv version '$installedUvVersion' does not match requested version '$RequestedUvVersion'."
        }
        $uvxBinary = Get-ChildItem -LiteralPath $extractDirectory -Filter 'uvx.exe' -Recurse -File |
            Select-Object -First 1
        $stagedUvx = $null
        $targetUvx = $null
        if ($null -ne $uvxBinary) {
            $targetUvx = Join-Path $installDirectory 'uvx.exe'
            $stagedUvx = Join-Path $installDirectory ('.uvx-' + [Guid]::NewGuid().ToString('N') + '.exe')
            $temporaryTargets += $stagedUvx
            Copy-Item -LiteralPath $uvxBinary.FullName -Destination $stagedUvx -Force
        }
        Move-Item -LiteralPath $stagedUv -Destination $targetUv -Force
        if ($null -ne $stagedUvx) {
            Move-Item -LiteralPath $stagedUvx -Destination $targetUvx -Force
        }
        return $targetUv
    } finally {
        foreach ($temporaryTarget in $temporaryTargets) {
            Remove-Item -LiteralPath $temporaryTarget -Force -ErrorAction SilentlyContinue
        }
        Remove-Item -LiteralPath $tempDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Get-InstalledHashCodeVersion {
    param([string]$UvPath)
    if ([string]::IsNullOrWhiteSpace($UvPath)) {
        throw 'uv path is required to inspect the installed HashCode version.'
    }
    $output = Invoke-CleanUvCommand -UvPath $UvPath -Arguments @(
        '--no-config', 'tool', 'list'
    ) -Capture
    if ($script:LastCommandExitCode -ne 0 -or $null -eq $output) {
        return ''
    }
    foreach ($line in @($output | ForEach-Object { $_.ToString() })) {
        $match = [regex]::Match($line, '^\s*hashcode-cli\s+v?([0-9][^\s(]*)')
        if ($match.Success) {
            return $match.Groups[1].Value.Trim()
        }
    }
    return ''
}

function Install-HashCodeTool {
    param(
        [string]$UvPath,
        [string]$PythonPath,
        [string]$RequestedVersion
    )
    $package = $script:HashCodePackageName
    $normalized = Get-NormalizedHashCodeVersion -VersionText $RequestedVersion
    if (-not [string]::IsNullOrWhiteSpace($normalized)) {
        $package = "$($script:HashCodePackageName)==$normalized"
    }
    $uvArguments = @(
        'tool', 'install', '--force', '--no-config'
    )
    if ([string]::IsNullOrWhiteSpace($RequestedVersion)) {
        $uvArguments += '--upgrade'
    }
    $uvArguments += @(
        '--python', $PythonPath,
        '--default-index', $script:OfficialPyPiIndex,
        $package
    )
    Write-Host "Installing HashCode from the official PyPI index..."
    Invoke-CleanUvCommand -UvPath $UvPath -Arguments $uvArguments
    if ($script:LastCommandExitCode -ne 0) {
        throw "HashCode installation failed (uv exit code $($script:LastCommandExitCode)). Check your network connection, the requested version ($RequestedVersion), and the official PyPI package hashcode-cli."
    }
    $installedVersion = Get-InstalledHashCodeVersion -UvPath $UvPath
    if ([string]::IsNullOrWhiteSpace($installedVersion)) {
        throw 'HashCode installation completed but the installed hashcode-cli version could not be verified with uv.'
    }
    if (
        -not [string]::IsNullOrWhiteSpace($normalized) -and
        $installedVersion -ine $normalized
    ) {
        throw "Installed hashcode-cli version '$installedVersion' does not match requested version '$normalized'."
    }
    return $package
}

function Get-UvToolBinDirectory {
    param([string]$UvPath)
    $reported = $null
    try {
        $output = Invoke-CleanUvCommand -UvPath $UvPath -Arguments @(
            '--no-config', 'tool', 'dir', '--bin'
        ) -Capture
        if ($script:LastCommandExitCode -eq 0 -and $null -ne $output) {
            $line = @(
                $output |
                    ForEach-Object { $_.ToString().Trim() } |
                    Where-Object { $_ -and $_ -notmatch '^(warning|error):' }
            ) | Select-Object -First 1
            if ($line) {
                $reported = Resolve-PathEntry -Entry $line
            }
        }
    } catch {
        # Fall through to uv's environment/configuration defaults.
    }

    $configured = $null
    if (-not [string]::IsNullOrWhiteSpace($env:UV_TOOL_BIN_DIR)) {
        $configured = Resolve-PathEntry -Entry $env:UV_TOOL_BIN_DIR
    }
    if (-not [string]::IsNullOrWhiteSpace($reported)) {
        if (
            -not [string]::IsNullOrWhiteSpace($configured) -and
            (Get-NormalizedPathEntry -Entry $reported) -ne (Get-NormalizedPathEntry -Entry $configured)
        ) {
            throw "uv reported tool bin directory '$reported' but UV_TOOL_BIN_DIR is '$configured'."
        }
        return $reported
    }
    if (-not [string]::IsNullOrWhiteSpace($configured)) {
        return $configured
    }
    if (-not [string]::IsNullOrWhiteSpace($env:XDG_DATA_HOME)) {
        $xdgCandidate = Join-Path $env:XDG_DATA_HOME '..\bin'
        return Resolve-PathEntry -Entry $xdgCandidate
    }
    return Resolve-PathEntry -Entry (Join-Path (Get-UserProfileDirectory) '.local\bin')
}

function Send-EnvironmentChangeBroadcast {
    try {
        if (-not ('HashCodeInstaller.NativeMethods' -as [type])) {
            Add-Type -Namespace HashCodeInstaller -Name NativeMethods -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll", SetLastError = true, CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
public static extern System.IntPtr SendMessageTimeout(
    System.IntPtr hWnd,
    uint Msg,
    System.UIntPtr wParam,
    string lParam,
    uint fuFlags,
    uint uTimeout,
    out System.UIntPtr lpdwResult
);
'@
        }
        $result = [System.UIntPtr]::Zero
        [HashCodeInstaller.NativeMethods]::SendMessageTimeout(
            [IntPtr]0xffff,
            0x001A,
            [System.UIntPtr]::Zero,
            'Environment',
            0x0002,
            5000,
            [ref]$result
        ) | Out-Null
    } catch {
        # Best-effort: new processes still receive the persistent registry PATH.
    }
}

function Get-UserRegistryPathEntry {
    $key = $null
    try {
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $false)
    } catch {
        $key = $null
    }
    if ($null -eq $key) {
        return [pscustomobject]@{
            RawPath = ''
            ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        }
    }
    try {
        $rawPath = ''
        $valueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
        try {
            $rawValue = $key.GetValue(
                'Path',
                $null,
                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames
            )
            if ($null -ne $rawValue) {
                $rawPath = [string]$rawValue
                $valueKind = $key.GetValueKind('Path')
            }
        } catch [System.IO.IOException] {
            $rawPath = ''
        } catch [System.ArgumentException] {
            $rawPath = ''
        } catch [System.InvalidOperationException] {
            $rawPath = ''
        }
        return [pscustomobject]@{
            RawPath = $rawPath
            ValueKind = $valueKind
        }
    } finally {
        $key.Close()
    }
}

function Set-UserRegistryPathEntry {
    param(
        [string]$Value,
        [Microsoft.Win32.RegistryValueKind]$ValueKind = [Microsoft.Win32.RegistryValueKind]::ExpandString
    )
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    if ($null -eq $key) {
        $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
    }
    if ($null -eq $key) {
        throw 'Could not open the current-user Environment registry key.'
    }
    try {
        $key.SetValue('Path', $Value, $ValueKind)
    } finally {
        $key.Close()
    }
    Send-EnvironmentChangeBroadcast
}

function Add-UserPathEntry {
    param([string]$Directory)
    if ([string]::IsNullOrWhiteSpace($Directory)) {
        throw 'PATH entry cannot be empty.'
    }
    $resolvedDirectory = Resolve-PathEntry -Entry $Directory
    if ([string]::IsNullOrWhiteSpace($resolvedDirectory)) {
        throw 'PATH entry cannot be empty.'
    }
    $changed = $false
    $processPath = [Environment]::GetEnvironmentVariable('Path', 'Process')
    if (-not (Test-PathListContains -PathValue $processPath -Entry $resolvedDirectory)) {
        [Environment]::SetEnvironmentVariable(
            'Path',
            (Merge-PathEntry -PathValue $processPath -Entry $resolvedDirectory),
            'Process'
        )
        $changed = $true
    }

    $current = Get-UserRegistryPathEntry
    if (-not (Test-PathListContains -PathValue $current.RawPath -Entry $resolvedDirectory)) {
        $newUserPath = Merge-PathEntry -PathValue $current.RawPath -Entry $resolvedDirectory
        Set-UserRegistryPathEntry -Value $newUserPath -ValueKind $current.ValueKind
        $changed = $true
    }
    return $changed
}

function Invoke-InstalledHashCodeCheck {
    param([string]$ExecutablePath)
    $verificationDirectory = Join-Path ([System.IO.Path]::GetTempPath()) (
        'hashcode-verify-' + [Guid]::NewGuid().ToString('N')
    )
    New-Item -ItemType Directory -Path $verificationDirectory -Force | Out-Null
    $savedEnvironment = @{}
    $clearedNames = @(
        'PYTHONPATH',
        'PYTHONHOME',
        'PYTHONSTARTUP',
        'VIRTUAL_ENV',
        'PYTHONNOUSERSITE'
    )
    foreach ($name in $clearedNames) {
        $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    [Environment]::SetEnvironmentVariable('PYTHONNOUSERSITE', '1', 'Process')
    $previousErrorActionPreference = $ErrorActionPreference
    $pushed = $false
    try {
        try {
            Push-Location $verificationDirectory
            $pushed = $true
            $ErrorActionPreference = 'Continue'
            $versionOutput = @(& $ExecutablePath --version 2>&1)
            $versionExit = $LASTEXITCODE
            if ($versionExit -ne 0) {
                throw "Installed HashCode failed --version verification (exit code $versionExit)."
            }
            $helpOutput = @(& $ExecutablePath --help 2>&1)
            $helpExit = $LASTEXITCODE
            if ($helpExit -ne 0) {
                throw "Installed HashCode failed --help verification (exit code $helpExit)."
            }
        } finally {
            $ErrorActionPreference = $previousErrorActionPreference
            if ($pushed) {
                Pop-Location
            }
        }
    } finally {
        foreach ($name in $clearedNames) {
            $savedValue = $savedEnvironment[$name]
            [Environment]::SetEnvironmentVariable($name, $savedValue, 'Process')
        }
        Remove-Item -LiteralPath $verificationDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
    return [pscustomobject]@{
        VersionOutput = @($versionOutput)
        HelpOutput = @($helpOutput)
    }
}

function Invoke-HashCodeInstall {
    param(
        [string]$RequestedVersion = $Version,
        [string]$RequestedUvVersion = $UvVersion,
        [switch]$SkipUserPathUpdate = $SkipPathUpdate
    )
    $previousProgressPreference = $ProgressPreference
    $ProgressPreference = 'SilentlyContinue'
    try {
        Assert-IsWindows
        $architecture = Get-WindowsArchitecture
        if ($architecture -notin @('x64', 'arm64')) {
            throw "Unsupported Windows architecture. HashCode supports x64 and ARM64 only."
        }

        $uvPath = Find-UvCommand
        if ([string]::IsNullOrWhiteSpace($uvPath)) {
            $uvPath = Install-Uv -Architecture $architecture -RequestedUvVersion $RequestedUvVersion
        } else {
            Write-Host "Using existing uv at $uvPath"
            try {
                $existingUvOutput = Invoke-CleanUvCommand -UvPath $uvPath -Arguments @('--version') -Capture
                if ($script:LastCommandExitCode -ne 0) {
                    throw "uv --version exited with code $($script:LastCommandExitCode)."
                }
                $existingUvText = (@(
                    $existingUvOutput |
                        ForEach-Object { $_.ToString().Trim() } |
                        Where-Object { $_ -and $_ -notmatch '^(warning|error):' }
                ) -join ' ').Trim()
                if ($existingUvText -notmatch '^uv\s+\S+') {
                    throw "uv --version returned unexpected output: '$existingUvText'."
                }
            } catch {
                throw "Existing uv at '$uvPath' could not be executed or verified: $($_.Exception.Message)"
            }
        }

        $pythonPath = Find-CompatiblePython
        if ([string]::IsNullOrWhiteSpace($pythonPath)) {
            $pythonPath = Find-UvCompatiblePython -UvPath $uvPath -Request '3.14'
        }
        if ([string]::IsNullOrWhiteSpace($pythonPath)) {
            $pythonPath = Install-ManagedPython -UvPath $uvPath -Request '3.14'
        }
        $verifiedPython = Test-PythonExecutable -Executable $pythonPath
        if ([string]::IsNullOrWhiteSpace($verifiedPython)) {
            throw "Selected Python '$pythonPath' is not a compatible Python 3.14+ interpreter."
        }
        $pythonPath = $verifiedPython
        Write-Host "Using compatible Python at $pythonPath"

        Install-HashCodeTool -UvPath $uvPath -PythonPath $pythonPath -RequestedVersion $RequestedVersion | Out-Null
        $installedVersion = Get-InstalledHashCodeVersion -UvPath $uvPath
        if ([string]::IsNullOrWhiteSpace($installedVersion)) {
            throw 'HashCode installation completed but the installed hashcode-cli version could not be verified.'
        }
        $requestedVersionNormalized = Get-NormalizedHashCodeVersion -VersionText $RequestedVersion
        if (
            -not [string]::IsNullOrWhiteSpace($requestedVersionNormalized) -and
            $installedVersion -ine $requestedVersionNormalized
        ) {
            throw "Installed HashCode version '$installedVersion' does not match requested version '$requestedVersionNormalized'."
        }

        $binDirectory = Get-UvToolBinDirectory -UvPath $uvPath
        if ([string]::IsNullOrWhiteSpace($binDirectory)) {
            throw 'Could not determine the uv tool executable directory.'
        }
        if (-not $SkipUserPathUpdate) {
            $pathChanged = Add-UserPathEntry -Directory $binDirectory
            $env:Path = Merge-PathEntry -PathValue $env:Path -Entry $binDirectory
            if ($pathChanged) {
                Write-Host "Added $binDirectory to the user PATH and current process. Open a new terminal to refresh other windows."
            } else {
                Write-Host "Tool directory is already on user and current-process PATH: $binDirectory"
            }
        }

        $hashcodeExe = Join-Path $binDirectory 'hashcode.exe'
        if (-not (Test-Path -LiteralPath $hashcodeExe -PathType Leaf)) {
            throw "HashCode executable was not found at $hashcodeExe after installation."
        }
        $verification = Invoke-InstalledHashCodeCheck -ExecutablePath $hashcodeExe
        $versionOutput = @($verification.VersionOutput)
        $helpOutput = @($verification.HelpOutput)

        $verifiedLines = @($versionOutput | ForEach-Object { $_.ToString().Trim() } | Where-Object { $_ })
        $verifiedVersion = $verifiedLines | Select-Object -First 1
        $versionMatch = [regex]::Match([string]$verifiedVersion, '^hashcode\s+(\S+)$')
        if (-not $versionMatch.Success) {
            throw "Installed HashCode returned an unexpected version string: '$verifiedVersion'."
        }
        $reportedVersion = $versionMatch.Groups[1].Value
        if ($reportedVersion -ine $installedVersion) {
            throw "Installed HashCode reported version '$reportedVersion' but package metadata reports '$installedVersion'."
        }
        $helpText = [string]::Join("`n", @($helpOutput | ForEach-Object { $_.ToString() }))
        foreach ($expectedCommand in @('setup', 'update', 'uninstall')) {
            if ($helpText -notmatch ("(?im)^\s*" + [regex]::Escape($expectedCommand) + '\b')) {
                throw "Installed HashCode help output is missing the '$expectedCommand' command."
            }
        }
        Write-Host ''
        Write-Host "HashCode installed successfully: $verifiedVersion" -ForegroundColor Green
        Write-Host "Executable: $hashcodeExe"
        Write-Host ''
        Write-Host 'Next steps:'
        Write-Host '  1. Open a new terminal (or use the current one) so PATH is refreshed.'
        Write-Host '  2. Run: hashcode setup'
        Write-Host '  3. Change to a project directory and run: hashcode'
        Write-Host ''
        Write-Host 'Useful commands: hashcode --version | hashcode --help | hashcode update | hashcode uninstall'
        return 0
    } finally {
        $ProgressPreference = $previousProgressPreference
    }
}

if (-not $env:HASHCODE_INSTALLER_LIBRARY) {
    $installerFailure = $null
    try {
        Invoke-HashCodeInstall | Out-Null
    } catch {
        $installerFailure = $_.Exception.Message
    }
    if ($PSCommandPath) {
        # Invoked as a script file (for example: powershell -File install.ps1):
        # report the failure and return a non-zero process exit code.
        if ($null -ne $installerFailure) {
            Write-Host ''
            Write-Host ("HashCode installation failed: " + $installerFailure) -ForegroundColor Red
            exit 1
        }
        exit 0
    }
    # Invoked through `irm ... | iex` inside the user's PowerShell session.
    # Do not call `exit` here: that would close the user's terminal window.
    if ($null -ne $installerFailure) {
        throw ("HashCode installation failed: " + $installerFailure)
    }
}
