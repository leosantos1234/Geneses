# Sprint 1 — Inventário de parâmetros

Data do levantamento: 2026-12-31

## Resumo

- Foram encontrados **15 arquivos de ambiente** em `Robo/`.
- Foram encontrados **139 arquivos Python** que leem configuração por `os.getenv()`, `os.environ.get()` ou `environ.get()`.
- Já existe uma tabela de perfis: `strategy_calibration_profiles`.
- A tabela atualmente cobre apenas parte da calibração da estratégia e não substitui todos os parâmetros usados na execução.
- Existem perfis históricos separados (`.env-sol`, `.env-btc`, `.env-eth`, `.env-bnb`, `.env-xrp`), mas eles ainda não são a fonte única do worker no Render.

## Fonte atual por tipo

| Fonte | Uso atual | Classificação |
|---|---|---|
| `.env-*` | Parâmetros, credenciais, flags e integrações | Misturado: global e específico por ativo |
| `strategy_calibration_profiles` | Calibração parcial por símbolo/timeframe/modo | Específico por ativo |
| Código Python | Defaults e regras espalhadas | Global ou difícil de identificar |
| Render Environment | Variáveis do worker em produção | Global para o serviço |

## Parâmetros já previstos no perfil do banco

Arquivo de referência: `Robo/utils/strategy_profiles.py` e migration `Robo/ops/migrations/017_strategy_calibration_profiles.sql`.

Campos de calibração atuais:

- `modo_validacao`
- `min_score_breakout_agressivo`
- `min_score_breakout_moderado`
- `min_score_breakout_conservador`
- `filtro_breakout_min_confirmacoes`
- `breakout_min_volume_ratio`
- `ema_curta`
- `ema_media`
- `ema_longa`
- `ema_trend`
- `sr_lookback`
- `breakout_level_lookback`
- `breakout_impulse_reset_min_bars`
- `breakout_impulse_atr_mult`
- `breakout_impulse_body_min`

A migration cria perfis baseline para `BTCUSDT`, `ETHUSDT`, `BNBUSDT`, `XRPUSDT` e `SOLUSDT`, no timeframe `5m`, para os modos agressivo, moderado e conservador.

## Parâmetros específicos de breakout ainda fora do perfil

Estes parâmetros aparecem no código ou nos `.env-*`, mas ainda não fazem parte do perfil completo por ativo:

- níveis e corpo: `THRESHOLD_CORPO_PCT_ROMPIMENTO`, `BREAKOUT_ENTRY_OFFSET`, `BREAKOUT_LEVEL_LOOKBACK`;
- volume: `THRESHOLD_VOLUME_FORTE`, `BREAKOUT_MIN_VOLUME_RATIO`, `BREAKOUT_HIGH_VOLUME_EXCEPTION_RATIO`;
- ATR e volatilidade: `THRESHOLD_ATR_MIN`, `THRESHOLD_ATR_MAX`, `BREAKOUT_MIN_ATR_PCT`, `ATR_MIN`, `ATR_MULT`, `ATR_MIN_LOCAL`, `MIN_DIST_ATR_MULT`;
- tendência: `BREAKOUT_MIN_EMA_SLOPE_FAST`, `BREAKOUT_MIN_EMA_SLOPE_SLOW`, `ENTRY_REQUIRE_EMA_ALIGN`;
- risco e saída: `RRR`, `RRR_VOL_BAIXA`, `RRR_VOL_ALTA`, `RISCO_PERCENTUAL`, `TRAILING_ATR_MULT`, `TRAILING_ATR_MONITOR_MULT`, `TESE_ATR_MULT`;
- proteção operacional: `BREAKOUT_IMUNIDADE_CANDLES`, `BREAKOUT_STRONG_SIGNAL_BYPASS_PULLBACK`, `BREAKOUT_ONLY`, `BREAKOUT_SHADOW_ENABLED`.

## Parâmetros globais que não devem ir para o perfil do ativo

Estes devem permanecer como configuração geral ou segredo do serviço:

- credenciais: `BYBIT_API_KEY`, `BYBIT_API_SECRET`, `OKX_API_KEY`, `OKX_API_SECRET`, `OKX_API_PASSPHRASE`, `OPENAI_API_KEY`, `NEWS_API_KEY`;
- autorização: `ENABLE_LIVE_TRADING`, `ALLOW_EXCHANGE_WRITE`, `GENESIS_LIVE_EXECUTION_AUTHORIZATION`, `BYBIT_TESTNET`, `OKX_READ_ONLY`;
- infraestrutura: `GENESIS_DATABASE_URL`, `GENESIS_DATABASE_BACKEND`, `ACTIVE_EXCHANGE`, `INTERVAL`, `TF_LIMIT`;
- observabilidade e resiliência: variáveis `GENESIS_*`, `LOG_*`, `*_TIMEOUT*`, `*_RETRIES*`, `*_BACKOFF*`;
- notificações e painel: `TELEGRAM_*`, `GENESIS_PANEL_URL`, `UI_API_*`, `CORS_*`.

## Pontos principais que ainda usam `os.getenv()`

### Worker e fluxo principal

- `Robo/trading_bot_geneses.py`
- `Robo/estrategia_entrada/estrategia_breakout_filtros.py`
- `Robo/utils/strategy_profiles.py`
- `Robo/utils/config_validacao.py`
- `Robo/regime/entry_profile.py`
- `Robo/regime/regime_configurator.py`
- `Robo/regime/regime_detector.py`

### Indicadores e entrada

- `Robo/indicadores.py`
- `Robo/utils/indicadores.py`
- `Robo/estrategia_entrada/entrada_mercado.py`
- `Robo/estrategia_entrada/score_dinamico.py`
- `Robo/utils/logica_stop_take_adaptativo.py`
- `Robo/utils/risk_guard.py`

### Estratégias adicionais

- `Robo/estrategia_entrada/estrategia_mean_reversion.py`
- `Robo/estrategia_entrada/estrategia_market_making_lateral.py`
- `Robo/estrategia_entrada/pullback_trend_following/`
- `Robo/estrategia_entrada/swing_trend_following/`
- `Robo/estrategias/early_trend/`
- `Robo/estrategias/mean_reversion/`

### Integrações e execução

- `Robo/exchange/okx_client.py`
- `Robo/exchange/write_guard.py`
- `Robo/exchange_config.py`
- `Robo/analise_sentimento.py`
- `Robo/api_handlers/market_data.py`
- `Robo/genesis_runtime.py`
- `Robo/render_worker.py`
- `Robo/ui_backend/worker_manager.py`

O levantamento completo de ocorrências deve ser tratado como backlog de migração, porque há também scripts antigos, testes e backtests que usam `.env` de forma legítima e não precisam necessariamente migrar para o perfil operacional.

## Diagnóstico do Sprint 1

### O que já está correto

- O sistema já possui resolução por `symbol`, `timeframe` e `profile_name`.
- O perfil tem versão, hash, validade temporal e origem.
- O perfil é anexado aos DataFrames do fluxo principal.
- Credenciais e autorização de corretora não estão na tabela de calibração.

### Gaps identificados

1. O perfil do banco não contém todos os parâmetros específicos usados pelo breakout.
2. O executor live ainda possui pontos que consultam diretamente o `.env`.
3. O `.env` continua sendo fallback para parâmetros que deveriam ser obrigatórios no perfil.
4. Não há validação única exigindo que um novo ativo tenha todos os campos de calibração.
5. Os perfis `.env-*` históricos não estão formalmente vinculados a uma versão de perfil no banco.
6. Não existe ainda um relatório automático de cobertura: parâmetro usado no código versus parâmetro armazenado no banco.

## Conclusão

O projeto já tem a fundação para configuração por ativo, mas ainda não está no modelo desejado de “cadastrar o ativo e regular tudo no banco”. O próximo sprint deve ampliar o contrato da tabela e criar a validação de perfil completo antes de migrar os consumidores.

## Backlog derivado

- **P1:** definir o catálogo oficial de parâmetros operacionais por estratégia;
- **P1:** ampliar `strategy_calibration_profiles` para cobrir breakout, risco e saída;
- **P1:** impedir ativação de ativo com perfil incompleto;
- **P2:** migrar executor live para receber o perfil explicitamente;
- **P2:** registrar `profile_version` e `config_hash` em cada decisão;
- **P3:** manter `.env-*` apenas como fonte de migração/backtest local;
- **P3:** criar tela ou comando de cadastro/validação de novo ativo.
