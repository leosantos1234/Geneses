param(
    [string]$DumpPath = ""
)

$ErrorActionPreference = "Stop"
$backupDir = Split-Path -Parent $MyInvocation.MyCommand.Path

if ([string]::IsNullOrWhiteSpace($DumpPath)) {
    $candidateDirs = @(
        $backupDir,
        (Join-Path $env:USERPROFILE "Downloads")
    ) | Where-Object { Test-Path -LiteralPath $_ -PathType Container } | Select-Object -Unique
    $DumpPath = Get-ChildItem -LiteralPath $candidateDirs -Filter "*.dump" -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}

if ([string]::IsNullOrWhiteSpace($DumpPath) -or -not (Test-Path -LiteralPath $DumpPath -PathType Leaf)) {
    throw "Nenhum arquivo .dump encontrado em $backupDir."
}

$dump = Get-Item -LiteralPath $DumpPath
$hash = (Get-FileHash -LiteralPath $dump.FullName -Algorithm SHA256).Hash

Write-Host "Backup: $($dump.FullName)"
Write-Host "Tamanho: $([math]::Round($dump.Length / 1MB, 2)) MB"
Write-Host "Data: $($dump.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))"
Write-Host "SHA256: $hash"
Write-Host "Validando inventario com PostgreSQL 18..."

$containerDump = "/backup/$($dump.Name)"
$dockerArgs = @(
    "run", "--rm",
    "-v", "$backupDir`:/backup:ro",
    "postgres:18-alpine",
    "pg_restore", "--list", $containerDump
)

& docker @dockerArgs | Tee-Object -FilePath (Join-Path $backupDir "$($dump.BaseName).inventory.txt")
if ($LASTEXITCODE -ne 0) {
    throw "pg_restore não conseguiu ler o dump. Código: $LASTEXITCODE"
}

Write-Host "Inventario salvo em: $(Join-Path $backupDir "$($dump.BaseName).inventory.txt")"
