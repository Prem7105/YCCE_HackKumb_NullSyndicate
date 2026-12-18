$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (!(Test-Path .venv/Scripts/python.exe)) {
    py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Install Python 3.11 or adjust py version" }
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Installation failed. Retry pip install -r requirements.txt inside .venv" }
}
if (!$env:SARVAM_API_KEY) {
    $secret = Read-Host "Sarvam API key" -AsSecureString
    $env:SARVAM_API_KEY = (New-Object System.Net.NetworkCredential("", $secret)).Password
}
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
