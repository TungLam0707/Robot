param(
    [Parameter(Position = 0, Mandatory = $true)]
    [ValidateSet("start", "stop", "restart", "status")]
    [string]$Action,

    [Parameter(Position = 1)]
    [string]$Target = "all"
)

$ErrorActionPreference = "Stop"

$ManagerRoot = $PSScriptRoot
$CliScript = Join-Path $ManagerRoot "cli.py"

if (-not (Test-Path -LiteralPath $CliScript)) {
    Write-Host "ERROR: Cannot find cli.py in $ManagerRoot" -ForegroundColor Red
    exit 2
}

$PythonLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue

if (-not $PythonLauncher) {
    Write-Host "ERROR: Python Launcher (py.exe) is not installed." -ForegroundColor Red
    exit 2
}

& $PythonLauncher.Source -3.12 $CliScript $Action $Target

exit $LASTEXITCODE