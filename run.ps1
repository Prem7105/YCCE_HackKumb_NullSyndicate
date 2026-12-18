param(
    [switch]$NoPrompt,
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$aarohPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$aarohRequirements = Join-Path $PSScriptRoot 'requirements.txt'
$aarohStamp = Join-Path $PSScriptRoot '.venv\aaroh-requirements.sha256'

if (!(Test-Path -LiteralPath $aarohPython)) {
    if (!(Get-Command py -ErrorAction SilentlyContinue)) {
        throw 'Install Python 3.11 with the Windows Python launcher.'
    }
    py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python 3.11 environment.' }
}

& $aarohPython -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11))'
if ($LASTEXITCODE -ne 0) { throw 'Aaroh requires a .venv created with Python 3.11.' }

$aarohHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $aarohRequirements).Hash
$aarohInstalledHash = if (Test-Path -LiteralPath $aarohStamp) {
    (Get-Content -LiteralPath $aarohStamp -Raw).Trim()
} else { '' }

& $aarohPython -c "import importlib.util, sys; sys.exit(any(importlib.util.find_spec(name) is None for name in ('fastapi','httpx','numpy','pint','pydantic','sympy','uvicorn','websockets')))"
if ($LASTEXITCODE -ne 0 -or $aarohInstalledHash -ne $aarohHash) {
    & $aarohPython -m pip install --disable-pip-version-check --timeout 35 -r $aarohRequirements
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Re-run this launcher after restoring connectivity.' }
    & $aarohPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'The Python environment contains incompatible dependencies.' }
    Set-Content -LiteralPath $aarohStamp -Value $aarohHash -Encoding ASCII
}

$aarohCredentials = @('SARVAM_API_KEY')
$aarohProviders = @($env:CHAT_PROVIDER, $env:CHAT_FALLBACK_PROVIDER)
if ($aarohProviders -contains 'gemini') { $aarohCredentials += 'GEMINI_API_KEY' }
if ($aarohProviders -contains 'groq') { $aarohCredentials += 'GROQ_API_KEY' }
$aarohPrompted = @()

try {
    if (!$NoPrompt) {
        foreach ($aarohName in $aarohCredentials) {
            $aarohCurrent = [Environment]::GetEnvironmentVariable($aarohName, 'Process')
            if ([string]::IsNullOrWhiteSpace($aarohCurrent)) {
                $aarohSecret = Read-Host "Enter $aarohName" -AsSecureString
                try {
                    $aarohValue = ([System.Net.NetworkCredential]::new('', $aarohSecret)).Password
                    if ([string]::IsNullOrWhiteSpace($aarohValue)) { throw "$aarohName is required for voice." }
                    [Environment]::SetEnvironmentVariable($aarohName, $aarohValue, 'Process')
                    $aarohPrompted += $aarohName
                } finally {
                    $aarohSecret.Dispose()
                    $aarohValue = $null
                }
            }
        }
    }
    $aarohOptions = @(
        '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1', '--port', "$Port",
        '--ws', 'websockets', '--ws-max-size', '32768', '--ws-max-queue', '32',
        '--ws-ping-interval', '20', '--ws-ping-timeout', '10'
    )
    & $aarohPython @aarohOptions
    if ($LASTEXITCODE -ne 0) { throw 'Uvicorn exited with an error.' }
} finally {
    foreach ($aarohName in $aarohPrompted) {
        [Environment]::SetEnvironmentVariable($aarohName, $null, 'Process')
    }
}
