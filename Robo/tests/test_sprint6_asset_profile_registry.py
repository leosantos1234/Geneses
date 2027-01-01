from pathlib import Path

from utils.asset_profile_registry import normalize_asset
from ui_backend.worker_manager import CORE_ASSETS
from utils.strategy_profiles import validate_operational_profile


ROOT = Path(__file__).parents[1]


def test_asset_registration_normalizes_common_symbols():
    assert normalize_asset("BTC") == "BTCUSDT"
    assert normalize_asset("eth/usdt") == "ETHUSDT"


def test_asset_registration_rejects_non_usdt_symbols():
    try:
        normalize_asset("SOLUSD")
    except ValueError as exc:
        assert "Ativo inválido" in str(exc)
    else:
        raise AssertionError("symbol sem USDT deveria ser rejeitado")


def test_activation_contract_remains_fail_closed():
    profile = {"version": 1, "status": "DRAFT", "enabled": False}
    try:
        validate_operational_profile(profile)
    except Exception as exc:
        assert "PROFILE_FIELDS_MISSING" in str(exc)
    else:
        raise AssertionError("perfil incompleto não pode ser aceito")


def test_sprint6_migration_has_template_and_activation_contract():
    migration = (ROOT / "ops" / "migrations" / "019_asset_profile_registry.sql").read_text(encoding="utf-8")
    assert "__DEFAULT__" in migration
    assert "is_template" in migration
    assert "status, is_template" in migration


def test_live_resolver_uses_only_active_enabled_profiles():
    source = (ROOT / "utils" / "strategy_profiles.py").read_text(encoding="utf-8")
    assert "AND status='ACTIVE' AND enabled=TRUE" in source


def test_breakout_operational_migration_centralizes_remaining_knobs():
    migration = (ROOT / "ops" / "migrations" / "020_breakout_profile_operational_fields.sql").read_text(encoding="utf-8")
    for field in ("breakout_margin", "volume_lookback", "delta_min_breakout", "confirmation_factor_atr", "entry_timeout_seconds", "score_weight_breakout"):
        assert f"ADD COLUMN IF NOT EXISTS {field}" in migration
    source = (ROOT / "utils" / "strategy_profiles.py").read_text(encoding="utf-8")
    assert '"breakout_margin"' in source
    assert '"entry_timeout_seconds"' in source


def test_core_asset_set_is_exactly_the_requested_set():
    assert set(CORE_ASSETS) == {"SOL", "ETH", "BTC", "BNB", "XRP", "AVAX"}


def test_migration_seeds_all_core_assets_as_drafts_when_missing():
    migration = (ROOT / "ops" / "migrations" / "019_asset_profile_registry.sql").read_text(encoding="utf-8")
    for symbol in ("SOLUSDT", "ETHUSDT", "BTCUSDT", "BNBUSDT", "XRPUSDT", "AVAXUSDT"):
        assert f"('{symbol}')" in migration
    assert "'DRAFT', FALSE" in migration

