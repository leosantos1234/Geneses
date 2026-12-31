# Revisao automatica de 30 minutos do Render

A rotina replica o fluxo do botao `Baixar log` do Genesis Quant: faz login em `/api/auth/login` e consulta `/api/ui/logs/page` com `hours=0.5`, usando uma janela movel dos ultimos 30 minutos. Ela salva:

- `Robo/ops/reviews/logs_*.log`: recorte bruto retornado pelo Render;
- `Robo/ops/reviews/relatorio_*.md`: resumo de atividade, avanços e pontos de atencao;
- `Robo/ops/reviews/backlog.json`: pendencias deduplicadas com requisito de negocio, requisito tecnico, criterio de aceite, prioridade e ocorrencias;
- `Robo/ops/reviews/ultimo_relatorio.json`: resumo machine-readable da ultima rodada.

## Configuracao

Configure as credenciais usadas para entrar no Genesis Quant no ambiente do Windows, sem colocar a senha em arquivo do repositorio:

```powershell
[Environment]::SetEnvironmentVariable("GENESIS_PANEL_EMAIL", "seu-email", "User")
[Environment]::SetEnvironmentVariable("GENESIS_PANEL_PASSWORD", "sua-senha", "User")
[Environment]::SetEnvironmentVariable("GENESIS_PANEL_API_BASE", "https://genesis-panel-api.onrender.com", "User")
```

Feche e abra o PowerShell depois de configurar as variaveis.

## Testar uma rodada

```powershell
Set-ExecutionPolicy -Scope Process Bypass
& "C:\Users\NPO\Desenvolvimento\genesis\Robo\ops\run_genesis_render_review_30m.ps1"
```

## Instalar a rodada a cada 30 minutos

```powershell
Set-ExecutionPolicy -Scope Process Bypass
& "C:\Users\NPO\Desenvolvimento\genesis\Robo\ops\install_genesis_render_review_task.ps1"
```

A rotina e somente de leitura no painel. Ela nao publica codigo, nao altera configuracao e nao envia ordens.
