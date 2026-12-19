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

& $aarohPython -c "import importlib.util, sys; sys.exit(any(importlib.util.find_spec(name) is None for name in ('dotenv','fastapi','httpx','numpy','pint','pydantic','sympy','uvicorn','websockets')))"
if ($LASTEXITCODE -ne 0 -or $aarohInstalledHash -ne $aarohHash) {
    & $aarohPython -m pip install --disable-pip-version-check --timeout 35 -r $aarohRequirements
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Re-run this launcher after restoring connectivity.' }
    & $aarohPython -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'The Python environment contains incompatible dependencies.' }
    Set-Content -LiteralPath $aarohStamp -Value $aarohHash -Encoding ASCII
}

$aarohTemporaryVariables = @()

try {
    $aarohEnvFile = Join-Path $PSScriptRoot '.env'
    if (Test-Path -LiteralPath $aarohEnvFile -PathType Leaf) {
        $aarohConfigNames = @(
            'SARVAM_API_KEY', 'CHAT_PROVIDER', 'CHAT_MODEL', 'GEMINI_API_KEY',
            'GROQ_API_KEY', 'OLLAMA_BASE_URL', 'CHAT_FALLBACK_PROVIDER', 'CHAT_FALLBACK_MODEL',
            'TTS_SPEAKER', 'AAROH_CONTEXT_V1', 'AAROH_RAG_MODE',
            'AAROH_INDIC_ADAPTERS', 'TOKEN_EVAL_MODE',
            'AAROH_ALLOWED_ORIGINS', 'PORT', 'FORWARDED_ALLOW_IPS',
            'AAROH_LATENCY_TRACE', 'AAROH_STT_PCM_BATCH',
            'AAROH_LOCAL_STEM_ROUTING', 'AAROH_KNOWLEDGE_CACHE', 'AAROH_TTS_AUDIO_CACHE'
        )
        # Exchange parsed values over a captured pipe. Interpolation is disabled
        # so characters such as dollars and braces are preserved in credentials.
        $aarohParseEnv = @'
import json
import sys
from dotenv import dotenv_values

try:
    with open(sys.argv[1], encoding="utf-8-sig") as env_file:
        config = dotenv_values(stream=env_file, interpolate=False)
except (OSError, UnicodeError):
    sys.exit(1)

values = {name: config[name] for name in sys.argv[2:] if config.get(name) is not None}
if any(chr(0) in value for value in values.values()):
    sys.exit(1)
print(json.dumps(values))
'@
        $aarohParsedJson = $aarohParseEnv | & $aarohPython -I - $aarohEnvFile @aarohConfigNames
        if ($LASTEXITCODE -ne 0) { throw 'Could not read .env. Save it as a UTF-8 text file.' }
        try {
            $aarohParsed = ConvertFrom-Json -InputObject $aarohParsedJson
        } catch {
            throw 'Could not read the parsed .env configuration.'
        }
        foreach ($aarohSetting in $aarohParsed.PSObject.Properties) {
            if ($null -eq [Environment]::GetEnvironmentVariable($aarohSetting.Name, 'Process')) {
                [Environment]::SetEnvironmentVariable($aarohSetting.Name, $aarohSetting.Value, 'Process')
                $aarohTemporaryVariables += $aarohSetting.Name
            }
        }
        $aarohSetting = $aarohParsed = $aarohParsedJson = $null
    }

    $aarohCredentials = @('SARVAM_API_KEY')
    $aarohProviders = @(([string]$env:CHAT_PROVIDER).Trim(), ([string]$env:CHAT_FALLBACK_PROVIDER).Trim())
    if ($aarohProviders -contains 'gemini') { $aarohCredentials += 'GEMINI_API_KEY' }
    if ($aarohProviders -contains 'groq') { $aarohCredentials += 'GROQ_API_KEY' }
    if (!$NoPrompt) {
        foreach ($aarohName in $aarohCredentials) {
            $aarohCurrent = [Environment]::GetEnvironmentVariable($aarohName, 'Process')
            if ([string]::IsNullOrWhiteSpace($aarohCurrent)) {
                $aarohSecret = Read-Host "Enter $aarohName" -AsSecureString
                try {
                    $aarohValue = ([System.Net.NetworkCredential]::new('', $aarohSecret)).Password
                    if ([string]::IsNullOrWhiteSpace($aarohValue)) { throw "$aarohName is required for voice." }
                    [Environment]::SetEnvironmentVariable($aarohName, $aarohValue, 'Process')
                    $aarohTemporaryVariables += $aarohName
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
    foreach ($aarohName in $aarohTemporaryVariables) {
        [Environment]::SetEnvironmentVariable($aarohName, $null, 'Process')
    }
}
