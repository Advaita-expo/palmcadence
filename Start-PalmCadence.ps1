param([switch]$SetupOnly)

$ErrorActionPreference = 'Stop'
$pythonProbe = "import platform, sys, tkinter, venv; sys.exit(not (sys.version_info[:2] == (3, 13) and platform.machine().lower() == 'amd64'))"

function Test-Python313([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        return $false
    }
    $ErrorActionPreference = 'SilentlyContinue'
    & $Path -c $pythonProbe 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Find-Python313 {
    $ErrorActionPreference = 'SilentlyContinue'
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe')
        (Join-Path $env:ProgramFiles 'Python313\python.exe')
    )
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $found = & $launcher.Source -3.13 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0) {
            $candidates += $found
        }
    }
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand -and $pythonCommand.Source -notlike '*\Microsoft\WindowsApps\*') {
        $candidates += $pythonCommand.Source
    }
    foreach ($candidate in $candidates | Select-Object -Unique) {
        if (Test-Python313 $candidate) {
            return $candidate
        }
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $venv = Join-Path $PSScriptRoot '.venv'
    $python = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Python313 $python)) {
        $systemPython = Find-Python313
        if (-not $systemPython) {
            $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
            if (-not $winget) {
                throw 'Install 64-bit Python 3.13 with Tcl/Tk from https://www.python.org/downloads/windows/, then run Run-PalmCadence.cmd again.'
            }
            Write-Host 'Installing 64-bit Python 3.13 for this Windows user with WinGet...'
            & $winget.Source install --id Python.Python.3.13 --exact --source winget --architecture x64 --scope user
            $systemPython = Find-Python313
            if (-not $systemPython) {
                throw 'WinGet could not make 64-bit Python 3.13 with Tcl/Tk available.'
            }
        }
        Write-Host 'Preparing the PalmCadence Python environment...'
        & $systemPython -m venv $venv
        if ($LASTEXITCODE -ne 0 -or -not (Test-Python313 $python)) {
            throw 'Could not create the PalmCadence Python environment.'
        }
    }

    $requirements = Join-Path $PSScriptRoot 'requirements.txt'
    $stamp = Join-Path $venv 'palmcadence-requirements.txt'
    $requiredPackages = [IO.File]::ReadAllText($requirements)
    if (-not (Test-Path -LiteralPath $stamp) -or [IO.File]::ReadAllText($stamp) -cne $requiredPackages) {
        Write-Host 'Installing PalmCadence dependencies...'
        & $python -m pip install --disable-pip-version-check -r $requirements
        if ($LASTEXITCODE -ne 0) {
            throw 'Could not install the PalmCadence dependencies. Check your connection and run the launcher again.'
        }
        Copy-Item -LiteralPath $requirements -Destination $stamp
    }

    & (Join-Path $PSScriptRoot 'Get-Models.ps1')

    $helper = Join-Path $PSScriptRoot 'assets\PalmCadenceSpeech.exe'
    $speechSource = Join-Path $PSScriptRoot 'SpeechListener.cs'
    $helperBuild = Join-Path $PSScriptRoot 'Build-VoiceHelper.ps1'
    if (-not (Test-Path -LiteralPath $helper) -or
        ((Get-Item -LiteralPath $speechSource, $helperBuild | Sort-Object LastWriteTimeUtc -Descending |
            Select-Object -First 1).LastWriteTimeUtc -gt (Get-Item -LiteralPath $helper).LastWriteTimeUtc)) {
        Write-Host 'Preparing the Windows speech helper...'
        & $helperBuild
    }

    if ($SetupOnly) {
        Write-Host 'PalmCadence setup complete.'
    } else {
        Write-Host 'Opening PalmCadence...'
        & $python (Join-Path $PSScriptRoot 'app.py')
        if ($LASTEXITCODE -ne 0) {
            throw 'PalmCadence exited with an error.'
        }
    }
} finally {
    Pop-Location
}
