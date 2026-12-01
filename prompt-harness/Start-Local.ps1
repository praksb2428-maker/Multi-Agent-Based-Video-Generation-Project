param([ValidateRange(1,65535)][int]$Port=8766,[switch]$Check)
$ErrorActionPreference='Stop'
$runtime=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $runtime)) {throw 'Existing Python environment not found'}
Push-Location -LiteralPath $PSScriptRoot
try {
if ($Check) {& $runtime -B -X utf8 -W error::ResourceWarning -m unittest discover -s tests -v}
else {& $runtime -B -X utf8 app.py --port $Port}
$result=$LASTEXITCODE
} finally {Pop-Location}
exit $result
