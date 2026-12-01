$ErrorActionPreference = 'Stop'
$assets = Join-Path $PSScriptRoot 'assets'

function Get-ModelHash([string]$Path) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $stream = [IO.File]::OpenRead($Path)
        try {
            return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-', '')
        } finally {
            $stream.Dispose()
        }
    } finally {
        $hash.Dispose()
    }
}

$models = @(
    @{
        File = 'hand_landmarker.task'
        Url = 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
        Hash = 'FBC2A30080C3C557093B5DDFC334698132EB341044CCEE322CCF8BCF3607CDE1'
    },
    @{
        File = 'ggml-small.en-q5_1.bin'
        Url = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en-q5_1.bin'
        Hash = 'BFDFF4894DCB76BBF647D56263EA2A96645423F1669176F4844A1BF8E478AD30'
    }
)
foreach ($model in $models) {
    $destination = Join-Path $assets $model.File
    if ((Test-Path -LiteralPath $destination) -and
        (Get-ModelHash $destination) -eq $model.Hash) {
        continue
    }
    $temporary = "$destination.download"
    try {
        & curl.exe --fail --location --retry 2 --output $temporary $model.Url
        if ($LASTEXITCODE -ne 0 -or (Get-ModelHash $temporary) -ne $model.Hash) {
            throw "Could not verify $($model.File)."
        }
        Move-Item -LiteralPath $temporary -Destination $destination -Force
    } finally {
        if (Test-Path -LiteralPath $temporary) {
            Remove-Item -LiteralPath $temporary
        }
    }
}
