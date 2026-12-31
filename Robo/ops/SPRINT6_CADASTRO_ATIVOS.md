# Sprint 6 — Cadastro de novos ativos

## Fluxo entregue

O conjunto padrão do Genesis passa a ser: `SOL`, `ETH`, `BTC`, `BNB`, `XRP` e
`AVAX`. A migration cria o que estiver faltando como `DRAFT`; ela não libera
nenhum ativo automaticamente para operação real.

1. `POST /api/ui/strategy-profiles` recebe `BTC`, `ETH` ou `BTCUSDT`.
2. O sistema normaliza para `BTCUSDT`, clona o template padrão do banco e cria uma versão completa em `DRAFT`; o perfil `ACTIVE` anterior continua sendo o utilizado.
3. Os campos individuais podem ser ajustados com `PATCH /api/ui/strategy-profiles/{asset}`. Cada ajuste cria uma nova versão, preservando o histórico.
4. `POST /api/ui/strategy-profiles/{asset}/activate` valida todos os campos, desativa versões anteriores e ativa somente a versão válida.
5. O worker só encontra perfis `ACTIVE` e habilitados; portanto, um ativo novo não pode enviar ordem antes da ativação.

## Regras de segurança operacional

- O template `__DEFAULT__` é mantido no banco e nunca é usado diretamente pelo worker.
- Perfil novo nasce como `DRAFT` e `enabled=false`.
- Campos obrigatórios e limites continuam centralizados em `validate_operational_profile`.
- O perfil ativo por ativo/timeframe/modo permanece versionado.
- Nenhuma credencial de exchange faz parte do cadastro do perfil.

## API de administração

```text
GET   /api/ui/strategy-profiles?asset=SOL&timeframe=5m
POST  /api/ui/strategy-profiles
PATCH /api/ui/strategy-profiles/BTC
POST  /api/ui/strategy-profiles/BTC/activate
```

Exemplo de cadastro:

```json
{
  "asset": "BTC",
  "timeframe": "5m",
  "profile_name": "agressivo",
  "overrides": {"volume_min_ratio": 1.5, "high_volume_exception_ratio": 3.0}
}
```

Antes do uso, aplicar a migration `019_asset_profile_registry.sql` no PostgreSQL.
