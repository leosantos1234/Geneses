BEGIN;

-- Sprint 2: contrato explícito de configuração por ativo/timeframe/regime.
-- A coluna parameters permanece durante a migração para compatibilidade com
-- o resolver atual. O Sprint 3 fará os consumidores usarem estas colunas como
-- fonte única.

ALTER TABLE strategy_calibration_profiles
    ADD COLUMN IF NOT EXISTS regime SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS score_min NUMERIC(10, 4),
    ADD COLUMN IF NOT EXISTS confirmations_required INTEGER,
    ADD COLUMN IF NOT EXISTS volume_min_ratio NUMERIC(12, 6),
    ADD COLUMN IF NOT EXISTS atr_min_pct NUMERIC(12, 8),
    ADD COLUMN IF NOT EXISTS atr_max_pct NUMERIC(12, 8),
    ADD COLUMN IF NOT EXISTS ema_fast_period INTEGER,
    ADD COLUMN IF NOT EXISTS ema_medium_period INTEGER,
    ADD COLUMN IF NOT EXISTS ema_long_period INTEGER,
    ADD COLUMN IF NOT EXISTS ema_trend_period INTEGER,
    ADD COLUMN IF NOT EXISTS support_lookback INTEGER,
    ADD COLUMN IF NOT EXISTS resistance_lookback INTEGER,
    ADD COLUMN IF NOT EXISTS breakout_lookback INTEGER,
    ADD COLUMN IF NOT EXISTS stop_atr_multiplier NUMERIC(12, 6),
    ADD COLUMN IF NOT EXISTS target_rrr NUMERIC(12, 6),
    ADD COLUMN IF NOT EXISTS risk_percent NUMERIC(12, 8),
    ADD COLUMN IF NOT EXISTS high_volume_exception_enabled BOOLEAN,
    ADD COLUMN IF NOT EXISTS high_volume_exception_ratio NUMERIC(12, 6),
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'NEEDS_CALIBRATION';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'strategy_calibration_profiles_regime_ck'
    ) THEN
        ALTER TABLE strategy_calibration_profiles
            ADD CONSTRAINT strategy_calibration_profiles_regime_ck
            CHECK (regime BETWEEN 0 AND 4);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'strategy_calibration_profiles_status_ck'
    ) THEN
        ALTER TABLE strategy_calibration_profiles
            ADD CONSTRAINT strategy_calibration_profiles_status_ck
            CHECK (status IN ('DRAFT', 'NEEDS_CALIBRATION', 'ACTIVE', 'INACTIVE', 'RETIRED'));
    END IF;
END $$;

-- Preenche os campos que já possuem equivalência direta no JSON legado.
UPDATE strategy_calibration_profiles
SET
    score_min = COALESCE(
        score_min,
        CASE profile_name
            WHEN 'agressivo' THEN (parameters ->> 'min_score_breakout_agressivo')::NUMERIC
            WHEN 'moderado' THEN (parameters ->> 'min_score_breakout_moderado')::NUMERIC
            WHEN 'conservador' THEN (parameters ->> 'min_score_breakout_conservador')::NUMERIC
        END
    ),
    confirmations_required = COALESCE(
        confirmations_required,
        (parameters ->> 'filtro_breakout_min_confirmacoes')::INTEGER
    ),
    volume_min_ratio = COALESCE(
        volume_min_ratio,
        (parameters ->> 'breakout_min_volume_ratio')::NUMERIC
    ),
    ema_fast_period = COALESCE(ema_fast_period, (parameters ->> 'ema_curta')::INTEGER),
    ema_medium_period = COALESCE(ema_medium_period, (parameters ->> 'ema_media')::INTEGER),
    ema_long_period = COALESCE(ema_long_period, (parameters ->> 'ema_longa')::INTEGER),
    ema_trend_period = COALESCE(ema_trend_period, (parameters ->> 'ema_trend')::INTEGER),
    support_lookback = COALESCE(support_lookback, (parameters ->> 'sr_lookback')::INTEGER),
    resistance_lookback = COALESCE(resistance_lookback, (parameters ->> 'sr_lookback')::INTEGER),
    breakout_lookback = COALESCE(breakout_lookback, (parameters ->> 'breakout_level_lookback')::INTEGER),
    high_volume_exception_ratio = COALESCE(
        high_volume_exception_ratio,
        (parameters ->> 'breakout_high_volume_exception_ratio')::NUMERIC
    );

-- Valores estruturais comuns ficam explícitos, mas os perfis continuam
-- NEEDS_CALIBRATION até que ATR, risco, stop/alvo e exceções sejam calibrados
-- individualmente para cada ativo.
UPDATE strategy_calibration_profiles
SET
    atr_min_pct = COALESCE(atr_min_pct, 0),
    atr_max_pct = COALESCE(atr_max_pct, 0),
    stop_atr_multiplier = COALESCE(stop_atr_multiplier, 1.0),
    target_rrr = COALESCE(target_rrr, 2.2),
    risk_percent = COALESCE(risk_percent, 0.004),
    high_volume_exception_enabled = COALESCE(high_volume_exception_enabled, FALSE),
    high_volume_exception_ratio = COALESCE(high_volume_exception_ratio, 3.0),
    status = CASE
        WHEN status = 'ACTIVE' AND enabled = FALSE THEN 'INACTIVE'
        WHEN enabled = FALSE THEN 'INACTIVE'
        ELSE 'NEEDS_CALIBRATION'
    END;

ALTER TABLE strategy_calibration_profiles
    ALTER COLUMN score_min SET NOT NULL,
    ALTER COLUMN confirmations_required SET NOT NULL,
    ALTER COLUMN volume_min_ratio SET NOT NULL,
    ALTER COLUMN atr_min_pct SET NOT NULL,
    ALTER COLUMN atr_max_pct SET NOT NULL,
    ALTER COLUMN ema_fast_period SET NOT NULL,
    ALTER COLUMN ema_medium_period SET NOT NULL,
    ALTER COLUMN ema_long_period SET NOT NULL,
    ALTER COLUMN ema_trend_period SET NOT NULL,
    ALTER COLUMN support_lookback SET NOT NULL,
    ALTER COLUMN resistance_lookback SET NOT NULL,
    ALTER COLUMN breakout_lookback SET NOT NULL,
    ALTER COLUMN stop_atr_multiplier SET NOT NULL,
    ALTER COLUMN target_rrr SET NOT NULL,
    ALTER COLUMN risk_percent SET NOT NULL,
    ALTER COLUMN high_volume_exception_enabled SET NOT NULL,
    ALTER COLUMN high_volume_exception_ratio SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'strategy_calibration_profiles_values_ck'
    ) THEN
        ALTER TABLE strategy_calibration_profiles
            ADD CONSTRAINT strategy_calibration_profiles_values_ck CHECK (
                score_min >= 0
                AND confirmations_required >= 0
                AND volume_min_ratio >= 0
                AND atr_min_pct >= 0
                AND atr_max_pct >= 0
                AND ema_fast_period > 0
                AND ema_medium_period > 0
                AND ema_long_period > 0
                AND ema_trend_period > 0
                AND support_lookback > 0
                AND resistance_lookback > 0
                AND breakout_lookback > 0
                AND stop_atr_multiplier > 0
                AND target_rrr > 0
                AND risk_percent > 0
                AND high_volume_exception_ratio >= 0
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS strategy_calibration_profiles_runtime_idx
    ON strategy_calibration_profiles(symbol, timeframe, regime, status, enabled, version DESC);

INSERT INTO genesis_migration_runs(migration_key, source_path, status, details)
VALUES (
    'strategy-calibration-profile-fields-v2',
    'Robo/ops/migrations/018_asset_strategy_profile_fields.sql',
    'completed',
    '{"additive":true,"runtime_consumers_migrated":false,"requires_asset_calibration":true}'::jsonb
)
ON CONFLICT (migration_key) DO UPDATE
SET completed_at = NOW(), status = EXCLUDED.status, details = EXCLUDED.details;

COMMIT;
