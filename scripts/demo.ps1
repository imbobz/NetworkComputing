param(
    [ValidateSet('round_robin', 'resource_aware', 'static')]
    [string]$Scheduler = 'resource_aware',
    [int]$ManagerPort = 8000,
    [int]$WorkerAPort = 8001,
    [int]$WorkerBPort = 8002
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonExecutable = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExecutable)) {
    throw 'Create .venv and install the project first; see README.md.'
}
$selectedPorts = @($ManagerPort, $WorkerAPort, $WorkerBPort)
if (($selectedPorts | Select-Object -Unique).Count -ne 3) {
    throw 'Manager and worker ports must be distinct.'
}
foreach ($selectedPort in $selectedPorts) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $selectedPort)
    try { $listener.Start() }
    catch { throw "Port $selectedPort is already occupied. Stop that service or choose another port." }
    finally { $listener.Stop() }
}

$logDirectory = Join-Path $projectRoot 'benchmarks\results\demo'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$startedProcesses = [System.Collections.Generic.List[System.Diagnostics.Process]]::new()
$managerUrl = "http://127.0.0.1:$ManagerPort"
try {
    $managerArguments = @('-m', 'manager.main', '--port', "$ManagerPort", '--scheduler', $Scheduler)
    if ($Scheduler -eq 'static') { $managerArguments += @('--static-worker', 'worker_a') }
    $managerProcess = Start-Process -FilePath $pythonExecutable -ArgumentList $managerArguments -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDirectory 'manager.log') -RedirectStandardError (Join-Path $logDirectory 'manager.err.log')
    $startedProcesses.Add($managerProcess)
    foreach ($workerSpec in @(@('worker_a', $WorkerAPort, 80), @('worker_b', $WorkerBPort, 240))) {
        $workerArguments = @('-m', 'worker.main', '--worker-id', $workerSpec[0], '--port', "$($workerSpec[1])", '--manager', $managerUrl, '--backend', 'simulated', '--simulated-delay-ms', "$($workerSpec[2])")
        $workerProcess = Start-Process -FilePath $pythonExecutable -ArgumentList $workerArguments -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDirectory "$($workerSpec[0]).log") -RedirectStandardError (Join-Path $logDirectory "$($workerSpec[0]).err.log")
        $startedProcesses.Add($workerProcess)
    }
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if (@($startedProcesses | Where-Object { $_.HasExited }).Count -gt 0) {
            throw "A service exited during startup. See $logDirectory."
        }
        try {
            $fleet = Invoke-RestMethod -Uri "$managerUrl/workers" -TimeoutSec 1
            if (@($fleet.workers | Where-Object { $_.online }).Count -eq 2) { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw "Workers did not register. See $logDirectory." }
    Write-Host "Dashboard: $managerUrl"
    Write-Host 'Two SIMULATED workers are ready. Upload an image to exercise scheduling.'
    Write-Host 'Press Ctrl+C to stop the demo.'
    $reportedExits = [System.Collections.Generic.HashSet[int]]::new()
    while ($true) {
        Start-Sleep -Seconds 1
        if ($managerProcess.HasExited) { throw "The manager exited. See $logDirectory." }
        foreach ($serviceProcess in $startedProcesses) {
            if ($serviceProcess.HasExited -and $reportedExits.Add($serviceProcess.Id)) {
                Write-Warning "Worker process $($serviceProcess.Id) stopped. Surviving workers remain available. See $logDirectory."
            }
        }
    }
} finally {
    foreach ($startedProcess in $startedProcesses) {
        if (-not $startedProcess.HasExited) {
            # Windows venv launchers may have a child interpreter. Stop that tree too.
            & taskkill.exe /PID $startedProcess.Id /T /F 2>$null | Out-Null
        }
    }
}
