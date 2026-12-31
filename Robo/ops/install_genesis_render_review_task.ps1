param(
    [string]$TaskName = "GenesisRenderReview30m",
    [string]$Email = $env:GENESIS_PANEL_EMAIL,
    [string]$Password = $env:GENESIS_PANEL_PASSWORD,
    [string]$ApiBase = $(if ($env:GENESIS_PANEL_API_BASE) { $env:GENESIS_PANEL_API_BASE } else { "https://genesis-panel-api.onrender.com" })
)

$ErrorActionPreference = "Stop"
$Runner = Join-Path $PSScriptRoot "run_genesis_render_review_30m.ps1"
if (-not (Test-Path $Runner)) { throw "Runner nao encontrado: $Runner" }
if (-not $Email) { throw "Defina GENESIS_PANEL_EMAIL ou informe -Email." }
if (-not $Password) { throw "Defina GENESIS_PANEL_PASSWORD ou informe -Password." }

$argument = "-NoProfile -ExecutionPolicy Bypass -File `"$Runner`" -ApiBase `"$ApiBase`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argument
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description "Coleta e triagem dos ultimos 30 minutos do genesis-worker no Render" | Out-Null
Write-Host "Tarefa instalada: $TaskName"
Write-Host "Para executar agora: schtasks /Run /TN `"$TaskName`""
