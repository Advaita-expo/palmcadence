$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Run Run-PalmCadence.cmd to prepare the Python environment.'
}
& $python -u (Join-Path $PSScriptRoot 'download_models.py')
if ($LASTEXITCODE -ne 0) {
    throw 'PalmCadence model setup could not finish. Run the launcher again to retry.'
}
