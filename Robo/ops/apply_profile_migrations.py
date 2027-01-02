"""Apply and verify the asset-profile migrations against the configured DB."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg


ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = (
    "017_strategy_calibration_profiles.sql",
    "018_asset_strategy_profile_fields.sql",
    "019_asset_profile_registry.sql",
    "020_breakout_profile_operational_fields.sql",
    "021_breakout_trend_confirmation_gate.sql",
)


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip(chr(34)).strip(chr(39))
        os.environ.setdefault(key.strip(), value)


def main() -> None:
    load_env_file(ROOT / "genesis-worker.env")
    os.environ["GENESIS_DATABASE_BACKEND"] = "postgres"
    url = os.environ.get("GENESIS_DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("GENESIS_DATABASE_URL ausente")

    for name in MIGRATIONS:
        sql = (ROOT / "ops" / "migrations" / name).read_text(encoding="utf-8")
        with psycopg.connect(url) as conn:
            conn.execute("SET lock_timeout = '10s'")
            conn.execute(sql)
            conn.commit()
        print(f"APPLIED {name}")

    with psycopg.connect(url, options="-c default_transaction_read_only=on") as conn:
        migrations = conn.execute("""
            SELECT migration_key, status
            FROM genesis_migration_runs
            WHERE migration_key IN ('strategy-calibration-profile-fields-v2', 'asset-profile-registry-v1', 'breakout-profile-operational-fields-v1', 'breakout-trend-confirmation-gate-v1')
            ORDER BY migration_key
        """).fetchall()
        columns = conn.execute("""
            SELECT COUNT(*)
            FROM information_schema.columns
            WHERE table_name='strategy_calibration_profiles'
              AND column_name IN ('regime','score_min','status','is_template', 'breakout_require_trend_confirmation')
        """).fetchone()[0]
        assets = conn.execute("""
            SELECT symbol, COUNT(*)
            FROM strategy_calibration_profiles
            WHERE symbol IN ('SOLUSDT','ETHUSDT','BTCUSDT','BNBUSDT','XRPUSDT','AVAXUSDT')
            GROUP BY symbol
            ORDER BY symbol
        """).fetchall()
        templates = conn.execute("""
            SELECT COUNT(*)
            FROM strategy_calibration_profiles
            WHERE symbol='__DEFAULT__' AND is_template=TRUE
        """).fetchone()[0]
        print("MIGRATIONS", migrations)
        print("PROFILE_COLUMNS", columns)
        print("CORE_ASSET_ROWS", assets)
        print("DEFAULT_TEMPLATES", templates)


if __name__ == "__main__":
    main()
