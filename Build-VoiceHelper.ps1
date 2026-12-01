$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$speechFolder = Join-Path $env:WINDIR 'Microsoft.NET\assembly\GAC_MSIL\System.Speech'
$speech = (Get-ChildItem -LiteralPath $speechFolder -Recurse -Filter System.Speech.dll | Select-Object -First 1).FullName
$output = Join-Path $PSScriptRoot 'assets\PalmCadenceSpeech.exe'
$source = Join-Path $PSScriptRoot 'SpeechListener.cs'
& $compiler /nologo /target:exe /optimize+ "/reference:$speech" "/out:$output" $source
if ($LASTEXITCODE -ne 0) { throw 'Could not compile the PalmCadence speech helper.' }
