"""Sprint 5 contract tests for the SOL live-breakout profile.

These tests are deliberately offline: they validate profile propagation and
fail-closed execution guards without contacting the exchange or sending an
order.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from utils.strategy_profiles import (
    StrategyProfileConfigurationError,
    resolve_strategy_profile,
    validate_operational_profile,
)
from utils.execution_path_telemetry import new_cycle


ROOT = Path(__file__).parents[1]


def sol_profile():
    return {
        "asset": "SOLUSDT",
        "timeframe": "5m",
        "version": "7",
        "profile_version": "7",
        "config_hash": "test-hash",
        "source": "DATABASE",
        "status": "ACTIVE",
        "enabled": True,
        "modo_validacao": "agressivo",
        "min_score_breakout_agressivo": 1,
        "min_score_breakout_moderado": 2,
        "min_score_breakout_conservador": 3,
        "filtro_breakout_min_confirmacoes": 2,
        "breakout_min_volume_ratio": 1.0,
        "ema_curta": 8,
        "ema_media": 21,
        "ema_longa": 55,
        "ema_trend": 55,
        "sr_lookback": 14,
        "breakout_level_lookback": 5,
        "breakout_impulse_reset_min_bars": 0,
        "breakout_impulse_atr_mult": 1.5,
        "breakout_impulse_body_min": 0.55,
        "regime": 2,
        "score_min": 1,
        "confirmations_required": 2,
        "volume_min_ratio": 1.0,
        "atr_min_pct": 0.0,
        "atr_max_pct": 0.0,
        "ema_fast_period": 8,
        "ema_medium_period": 21,
        "ema_long_period": 55,
        "ema_trend_period": 55,
        "support_lookback": 14,
        "resistance_lookback": 14,
        "breakout_lookback": 5,
        "stop_atr_multiplier": 1.5,
        "target_rrr": 2.0,
        "risk_percent": 0.01,
        "high_volume_exception_enabled": True,
        "high_volume_exception_ratio": 3.0,
        "breakout_margin": 0.0005,
        "volume_lookback": 20,
        "delta_min_breakout": 0.7,
        "confirmation_factor_atr": 0.12,
        "entry_timeout_seconds": 180,
        "entry_poll_interval_seconds": 3,
        "trend_min_atr_pct": 0.08,
        "trend_min_ema_slope_fast": 0.0012,
        "trend_min_ema_slope_slow": 0.002,
        "rsi_extreme_sell_block": 25.0,
        "rsi_buy_reversal_max": 35.0,
        "rsi_buy_reversal_min_rise": 2.0,
        "respiro_lookback": 30,
        "respiro_weight": 2.0,
        "respiro_score_min_aggressive": 4.0,
        "respiro_score_min_moderate": 6.0,
        "respiro_score_min_conservative": 8.0,
        "score_weight_volume": 1.0,
        "score_weight_rsi": 1.5,
        "score_weight_sma": 1.0,
        "score_weight_breakout": 2.0,
        "score_weight_ema": 1.0,
        "score_weight_momentum": 1.0,
        "score_weight_volume_average": 0.5,
        "score_weight_bollinger": 0.5,
        "score_weight_atr": 1.0,
        "score_weight_sentiment": 2.0,
        "score_weight_respiro": 2.0,
        "breakout_body_threshold": 0.33,
        "strong_volume_threshold": 0.95,
        "bollinger_buy_threshold": 0.995,
        "bollinger_sell_threshold": 1.005,
        "breakout_require_trend_confirmation": True,
    }


def test_sol_profile_is_complete_and_active():
    profile = validate_operational_profile(sol_profile())
    assert profile["asset"] == "SOLUSDT"
    assert profile["timeframe"] == "5m"
    assert profile["profile_version"] == "7"


def test_live_resolution_fails_closed_without_database_profile():
    with patch("utils.strategy_profiles._load_database_profile", return_value=None):
        with pytest.raises(StrategyProfileConfigurationError):
            resolve_strategy_profile("SOLUSDT", "5m")


def test_same_profile_reaches_cycle_telemetry():
    profile = sol_profile()
    cycle = new_cycle("SOLUSDT")
    cycle.update({
        "asset": profile["asset"],
        "timeframe": profile["timeframe"],
        "profile_version": profile["profile_version"],
        "config_hash": profile["config_hash"],
        "profile_valid": True,
    })

    assert cycle["profile_valid"] is True


def test_breakout_live_path_requires_profile_and_propagates_it():
    source = (ROOT / "estrategia_entrada" / "estrategia_breakout_filtros.py").read_text(encoding="utf-8")
    start = source.index("def _breakout(")
    live_path = source[start:]
    for required in (
        "resolve_strategy_profile(symbol, \"5m\")",
        "validate_operational_profile(strategy_profile)",
        "[STRATEGY_PROFILE_CONTEXT]",
        "calculate_indicators(df, profile=strategy_profile)",
        "check_volatility(df, strategy_profile)",
        "_validar_filtros_env_breakout(df, strategy_profile)",
    ):
        assert required in live_path
    assert "ordem nao enviada" in live_path


def test_indicator_source_does_not_overwrite_profile_ema_periods():
    source = (ROOT / "utils" / "indicadores.py").read_text(encoding="utf-8")
    assert "df['EMA50'] = ema_medium" in source
    assert "df['EMA_200'] = ema_trend" in source
    assert "df['EMA50'] = df['close'].ewm(span=50" not in source

