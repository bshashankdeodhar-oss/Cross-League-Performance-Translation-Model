$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$record = Join-Path $root '.pilot/processes.json'
if (-not (Test-Path -LiteralPath $record)) { throw 'No pilot process record found.' }
$processes = Get-Content -LiteralPath $record -Raw | ConvertFrom-Json
foreach ($entry in @(@{ id = $processes.api_pid; expected = 'scripts.pilot' }, @{ id = $processes.frontend_pid; expected = 'node_modules/vite/bin/vite.js' })) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($entry.id)" -ErrorAction SilentlyContinue
    if ($null -eq $process) { continue }
    if (-not $process.CommandLine.Contains($entry.expected)) {
        throw 'Recorded PID no longer belongs to the pilot; refusing to stop an unrelated process.'
    }
    # Windows' venv launcher can own a second Python process running Uvicorn.
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $($entry.id)" -ErrorAction SilentlyContinue
    foreach ($child in $children) {
        if ($child.CommandLine -and $child.CommandLine.Contains($entry.expected)) {
            Stop-Process -Id $child.ProcessId -ErrorAction Stop
        }
    }
    if (Get-Process -Id $entry.id -ErrorAction SilentlyContinue) {
        Stop-Process -Id $entry.id -ErrorAction Stop
    }
}
Write-Output 'Stopped the recorded local pilot processes.'
