BEGIN;

-- Sprint 8: lateral-regime protection for the directional BREAKOUT strategy.
-- The field is profile-owned so each asset can explicitly opt out after a
-- validated calibration study.  It does not affect other strategies.
ALTER TABLE strategy_calibration_profiles
    ADD COLUMN IF NOT EXISTS breakout_require_trend_confirmation BOOLEAN
        NOT NULL DEFAULT TRUE;

UPDATE strategy_calibration_profiles
SET breakout_require_trend_confirmation = COALESCE(
    breakout_require_trend_confirmation, TRUE
);

INSERT INTO genesis_migration_runs(migration_key, source_path, status, details)
VALUES (
    'breakout-trend-confirmation-gate-v1',
    'Robo/ops/migrations/021_breakout_trend_confirmation_gate.sql',
    'completed',
    '{"strategy":"BREAKOUT","default":true,"other_strategies_affected":false}'::jsonb
)
ON CONFLICT (migration_key) DO UPDATE
SET completed_at = NOW(), status = EXCLUDED.status, details = EXCLUDED.details;

COMMIT;
