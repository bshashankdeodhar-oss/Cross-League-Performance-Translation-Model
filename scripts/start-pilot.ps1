$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
$state = Join-Path $root '.pilot'
if (-not (Test-Path -LiteralPath (Join-Path $state 'environment.json'))) {
    throw 'Run .venv/Scripts/python.exe -m scripts.pilot setup first.'
}
foreach ($port in @(8000, 5173)) {
    $probe = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
    try { $probe.Start() } catch { throw "Port $port is already occupied; no existing process was stopped." }
    finally { $probe.Stop() }
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'frontend/dist/index.html'))) {
    throw 'Build the frontend with npm run build in frontend first.'
}
$node = (Get-Command node -ErrorAction Stop).Source
$api = Start-Process -FilePath $python -ArgumentList @('-m', 'scripts.pilot', 'serve') -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $state 'api.out.log') -RedirectStandardError (Join-Path $state 'api.err.log') -PassThru
$frontend = Start-Process -FilePath $node -ArgumentList @('node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', '5173', '--strictPort') -WorkingDirectory (Join-Path $root 'frontend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $state 'frontend.out.log') -RedirectStandardError (Join-Path $state 'frontend.err.log') -PassThru
@{ api_pid = $api.Id; frontend_pid = $frontend.Id } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $state 'processes.json')
$deadline = [DateTime]::UtcNow.AddSeconds(25)
$ready = $false
while ([DateTime]::UtcNow -lt $deadline) {
    try {
        $apiStatus = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2 -UseBasicParsing
        $frontendStatus = Invoke-WebRequest -Uri 'http://127.0.0.1:5173' -TimeoutSec 2 -UseBasicParsing
        if ($apiStatus.StatusCode -eq 200 -and $frontendStatus.StatusCode -eq 200) { $ready = $true; break }
    } catch { Start-Sleep -Milliseconds 250 }
}
if (-not $ready) {
    & (Join-Path $PSScriptRoot 'stop-pilot.ps1')
    throw 'Pilot failed readiness checks; see .pilot/*.err.log. Started pilot processes were stopped.'
}
Write-Output 'Started local pilot: http://127.0.0.1:5173 (API: http://127.0.0.1:8000). Run python -m scripts.pilot smoke to check readiness.'
