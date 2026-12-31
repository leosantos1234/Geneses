BEGIN;

-- Sprint 6: a reusable, database-owned default profile for new assets.
ALTER TABLE strategy_calibration_profiles
    ADD COLUMN IF NOT EXISTS is_template BOOLEAN NOT NULL DEFAULT FALSE;

-- Copy the latest calibrated structure to a non-runnable template.  The
-- template is never selected by the live resolver because its symbol is a
-- sentinel, not a market symbol.
INSERT INTO strategy_calibration_profiles (
    symbol, timeframe, profile_name, version, enabled, parameters,
    effective_from, effective_until, created_by,
    regime, score_min, confirmations_required, volume_min_ratio,
    atr_min_pct, atr_max_pct, ema_fast_period, ema_medium_period,
    ema_long_period, ema_trend_period, support_lookback,
    resistance_lookback, breakout_lookback, stop_atr_multiplier,
    target_rrr, risk_percent, high_volume_exception_enabled,
    high_volume_exception_ratio, status, is_template
)
SELECT '__DEFAULT__', timeframe, profile_name, 1, FALSE, parameters,
       NULL, NULL, 'migration-019',
       regime, score_min, confirmations_required, volume_min_ratio,
       atr_min_pct, atr_max_pct, ema_fast_period, ema_medium_period,
       ema_long_period, ema_trend_period, support_lookback,
       resistance_lookback, breakout_lookback, stop_atr_multiplier,
       target_rrr, risk_percent, high_volume_exception_enabled,
       high_volume_exception_ratio, 'ACTIVE', TRUE
FROM strategy_calibration_profiles source
WHERE source.symbol = 'SOLUSDT'
  AND source.version = (SELECT MAX(version) FROM strategy_calibration_profiles s2
                        WHERE s2.symbol='SOLUSDT' AND s2.timeframe=source.timeframe
                          AND s2.profile_name=source.profile_name)
ON CONFLICT (symbol, timeframe, profile_name, version) DO NOTHING;

-- Pre-create the required asset set as DRAFT profiles. Existing rows are
-- preserved; AVAX (or any future missing core asset) receives the same
-- complete structure and must still be individually validated/activated.
WITH required_assets(symbol) AS (
    VALUES ('SOLUSDT'), ('ETHUSDT'), ('BTCUSDT'),
           ('BNBUSDT'), ('XRPUSDT'), ('AVAXUSDT')
), templates AS (
    SELECT timeframe, profile_name, parameters, regime, score_min,
           confirmations_required, volume_min_ratio, atr_min_pct, atr_max_pct,
           ema_fast_period, ema_medium_period, ema_long_period,
           ema_trend_period, support_lookback, resistance_lookback,
           breakout_lookback, stop_atr_multiplier, target_rrr, risk_percent,
           high_volume_exception_enabled, high_volume_exception_ratio
    FROM strategy_calibration_profiles
    WHERE symbol='__DEFAULT__' AND version=1
)
INSERT INTO strategy_calibration_profiles (
    symbol, timeframe, profile_name, version, enabled, parameters,
    created_by, regime, score_min, confirmations_required, volume_min_ratio,
    atr_min_pct, atr_max_pct, ema_fast_period, ema_medium_period,
    ema_long_period, ema_trend_period, support_lookback,
    resistance_lookback, breakout_lookback, stop_atr_multiplier,
    target_rrr, risk_percent, high_volume_exception_enabled,
    high_volume_exception_ratio, status, is_template
)
SELECT a.symbol, t.timeframe, t.profile_name, 1, FALSE, t.parameters,
       'migration-019', t.regime, t.score_min, t.confirmations_required,
       t.volume_min_ratio, t.atr_min_pct, t.atr_max_pct, t.ema_fast_period,
       t.ema_medium_period, t.ema_long_period, t.ema_trend_period,
       t.support_lookback, t.resistance_lookback, t.breakout_lookback,
       t.stop_atr_multiplier, t.target_rrr, t.risk_percent,
       t.high_volume_exception_enabled, t.high_volume_exception_ratio,
       'DRAFT', FALSE
FROM required_assets a CROSS JOIN templates t
WHERE NOT EXISTS (
    SELECT 1 FROM strategy_calibration_profiles existing
    WHERE existing.symbol=a.symbol AND existing.timeframe=t.timeframe
      AND existing.profile_name=t.profile_name
);

CREATE INDEX IF NOT EXISTS strategy_calibration_profiles_template_idx
    ON strategy_calibration_profiles(is_template, timeframe, profile_name, version DESC);

INSERT INTO genesis_migration_runs(migration_key, source_path, status, details)
VALUES ('asset-profile-registry-v1', 'Robo/ops/migrations/019_asset_profile_registry.sql',
        'completed', '{"default_template":"__DEFAULT__","activation":"fail_closed"}'::jsonb)
ON CONFLICT (migration_key) DO UPDATE
SET completed_at=NOW(), status=EXCLUDED.status, details=EXCLUDED.details;

COMMIT;
