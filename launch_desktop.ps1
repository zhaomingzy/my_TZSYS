$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$MainScript = Join-Path $ProjectRoot 'main.py'
$Python = 'D:\PythonDev\python\python\python.exe'

if (-not (Test-Path -LiteralPath $Python)) {
    $PythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $PythonCommand) {
        throw 'python.exe was not found.'
    }
    $Python = $PythonCommand.Source
}

# The application owns a Windows single-instance mutex. Launching again
# activates the existing window instead of terminating unrelated Python work.
Start-Process -FilePath $Python -ArgumentList "`"$MainScript`"" -WorkingDirectory $ProjectRoot
