# Optional offline replay cache. FSDD contributors, CC BY-SA 4.0.
# https://github.com/Jakobovski/free-spoken-digit-dataset
$ErrorActionPreference = 'Stop'
$revision = '26eb9aaf76e81b692f806f9140c2d2777410d7a1'
foreach ($speaker in 'jackson','nicolas','theo','george') {
 foreach ($digit in 2,5,7) {
  $index = if ($speaker -in 'theo','george') { 2 } else { 12 }
  $name = "${digit}_${speaker}_${index}.wav"
  $dest = Join-Path $PSScriptRoot $name
  if (Test-Path -LiteralPath $dest) { continue }
  $url = "https://raw.githubusercontent.com/Jakobovski/free-spoken-digit-dataset/$revision/recordings/$name"
  $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 20
  [byte[]]$bytes = $response.Content
  if ($bytes.Length -gt 64000 -or [Text.Encoding]::ASCII.GetString($bytes,0,4) -ne 'RIFF') {throw "Invalid WAV $name"}
  [IO.File]::WriteAllBytes($dest,$bytes)
 }
}
