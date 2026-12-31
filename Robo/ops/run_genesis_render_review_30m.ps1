param(
    [string]$Email = $env:GENESIS_PANEL_EMAIL,
    [string]$Password = $env:GENESIS_PANEL_PASSWORD,
    [string]$ApiBase = $(if ($env:GENESIS_PANEL_API_BASE) { $env:GENESIS_PANEL_API_BASE } else { "https://genesis-panel-api.onrender.com" }),
    [string]$PythonExe = "python"
)

$ErrorActionPreference = "Stop"
$OpsRoot = $PSScriptRoot
Set-Location (Split-Path -Parent $OpsRoot)

if (-not $Email) { throw "Defina GENESIS_PANEL_EMAIL ou informe -Email." }
if (-not $Password) { throw "Defina GENESIS_PANEL_PASSWORD ou informe -Password." }

& $PythonExe "$OpsRoot\genesis_render_review_30m.py" `
    --email $Email `
    --password $Password `
    --api-base $ApiBase `
    --window-minutes 30 `
    --output-dir "$OpsRoot\reviews"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
