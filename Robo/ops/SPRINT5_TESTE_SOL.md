# Sprint 5 — Testes com SOL

## Objetivo

Usar `SOLUSDT` como referência para demonstrar que o mesmo perfil de
calibração acompanha o ciclo desde a análise até o executor de breakout, sem
permitir ordem real quando o perfil não é válido.

## Comparação antes/depois

| Ponto | Antes do Sprint 5 | Depois do Sprint 5 |
|---|---|---|
| Identidade da configuração | Não havia um identificador único no ciclo completo. | Cada ciclo registra `asset`, `timeframe`, `profile_version` e `config_hash`. |
| Indicadores e breakout | Podiam usar parâmetros legados/fixos em etapas diferentes. | O snapshot do perfil é passado aos indicadores, níveis, volatilidade, filtros e breakout. |
| Perfil ausente/inválido | O caminho podia continuar até etapas posteriores. | Resolver o perfil falha fechado; o executor registra bloqueio e não envia ordem. |
| Rastreamento | Comparação dependia de leitura manual dos logs. | `[EXECUTION_PATH]` e `[STRATEGY_PROFILE_CONTEXT]` permitem comparar ciclos pelo hash. |

## Critérios verificados

- SOL usa um perfil `ACTIVE`, habilitado e com todos os campos operacionais.
- A identidade do perfil é carregada para o DataFrame e para a telemetria do ciclo.
- `EMA50` e `EMA200` não são mais sobrescritas por períodos fixos quando existe perfil.
- O executor breakout revalida o perfil antes de qualquer caminho de ordem.
- Ausência de perfil no caminho live gera `StrategyProfileConfigurationError`.
- Os testes não acessam corretora e não enviam ordens.

## Execução

```powershell
python -m pytest Robo/tests/test_sprint5_sol_profile_contract.py -q
```

Este é um teste de contrato offline. A comparação live só deve ser feita após
a migração de perfil estar aplicada no banco e o perfil do SOL estar `ACTIVE`.
Os ciclos podem ser agrupados por `asset + timeframe + profile_version +
config_hash` para comparar o comportamento antes/depois de uma alteração.
