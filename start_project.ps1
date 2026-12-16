param(
    [switch]$InstallFrontend
)

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendRoot = Join-Path $projectRoot 'backend'
$frontendRoot = Join-Path $projectRoot 'frontend'

if ($InstallFrontend) {
    Push-Location $frontendRoot
    npm ci
    Pop-Location
}

Write-Host 'Starting AI Safety Camera backend at http://127.0.0.1:8001 ...'
Start-Process -WorkingDirectory $backendRoot -FilePath 'python' -ArgumentList '-m','uvicorn','app.main:app','--reload','--port','8001'

Write-Host 'Starting AI Safety Camera frontend at http://127.0.0.1:5173 ...'
Start-Process -WorkingDirectory $frontendRoot -FilePath 'cmd.exe' -ArgumentList '/c','npm','run','dev','--','--host','127.0.0.1'

Write-Host 'Open http://127.0.0.1:5173 in a browser. Stop the two terminal processes when finished.'
