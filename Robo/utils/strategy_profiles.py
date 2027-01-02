"""Versioned, asset-specific calibration profiles.

Security and exchange authorization are deliberately excluded.  This module
only resolves strategy calibration values and returns an immutable snapshot
for one worker run.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from functools import lru_cache
from typing import Any

from genesis_runtime import connect_operational_database


CALIBRATION_FIELDS = (
    "modo_validacao", "min_score_breakout_agressivo",
    "min_score_breakout_moderado", "min_score_breakout_conservador",
    "filtro_breakout_min_confirmacoes", "breakout_min_volume_ratio",
    "ema_curta", "ema_media", "ema_longa", "ema_trend", "sr_lookback",
    "breakout_level_lookback", "breakout_impulse_reset_min_bars",
    "breakout_impulse_atr_mult", "breakout_impulse_body_min",
)

# These fields are the activation contract introduced by Sprint 2.  A profile
# may be stored as a draft, but it cannot be consumed by the live worker until
# every field is present and valid and the row is explicitly ACTIVE.
OPERATIONAL_PROFILE_FIELDS = (
    "regime", "score_min", "confirmations_required", "volume_min_ratio",
    "atr_min_pct", "atr_max_pct", "ema_fast_period", "ema_medium_period",
    "ema_long_period", "ema_trend_period", "support_lookback",
    "resistance_lookback", "breakout_lookback", "stop_atr_multiplier",
    "target_rrr", "risk_percent", "high_volume_exception_enabled",
    "high_volume_exception_ratio",
    "breakout_margin", "volume_lookback", "delta_min_breakout",
    "confirmation_factor_atr", "entry_timeout_seconds",
    "entry_poll_interval_seconds", "trend_min_atr_pct",
    "trend_min_ema_slope_fast", "trend_min_ema_slope_slow",
    "rsi_extreme_sell_block", "rsi_buy_reversal_max",
    "rsi_buy_reversal_min_rise", "respiro_lookback", "respiro_weight",
    "respiro_score_min_aggressive", "respiro_score_min_moderate",
    "respiro_score_min_conservative", "score_weight_volume",
    "score_weight_rsi", "score_weight_sma", "score_weight_breakout",
    "score_weight_ema", "score_weight_momentum", "score_weight_volume_average",
    "score_weight_bollinger", "score_weight_atr", "score_weight_sentiment",
    "score_weight_respiro", "breakout_body_threshold",
    "strong_volume_threshold", "bollinger_buy_threshold",
    "bollinger_sell_threshold", "breakout_require_trend_confirmation",
)


class StrategyProfileConfigurationError(RuntimeError):
    """Raised when a live worker has no safe, active profile to use."""

_ENV_MAP = {
    "modo_validacao": ("MODO_VALIDACAO", "agressivo", str),
    "min_score_breakout_agressivo": ("MIN_SCORE_BREAKOUT_AGRESSIVO", 1, int),
    "min_score_breakout_moderado": ("MIN_SCORE_BREAKOUT_MODERADO", 2, int),
    "min_score_breakout_conservador": ("MIN_SCORE_BREAKOUT_CONSERVADOR", 3, int),
    "filtro_breakout_min_confirmacoes": ("FILTRO_BREAKOUT_MIN_CONFIRMACOES", 2, int),
    "breakout_min_volume_ratio": ("BREAKOUT_MIN_VOLUME_RATIO", 1.0, float),
    "ema_curta": ("EMA_CURTA", 20, int),
    "ema_media": ("EMA_MEDIA", 50, int),
    "ema_longa": ("EMA_LONGA", 200, int),
    "ema_trend": ("EMA_TREND", 200, int),
    "sr_lookback": ("SR_LOOKBACK", 14, int),
    "breakout_level_lookback": ("BREAKOUT_LEVEL_LOOKBACK", 5, int),
    "breakout_impulse_reset_min_bars": ("BREAKOUT_IMPULSE_RESET_MIN_BARS", 0, int),
    "breakout_impulse_atr_mult": ("BREAKOUT_IMPULSE_ATR_MULT", 1.5, float),
    "breakout_impulse_body_min": ("BREAKOUT_IMPULSE_BODY_MIN", 0.55, float),
}


def _env_snapshot() -> dict[str, Any]:
    values: dict[str, Any] = {}
    for field, (env_name, default, caster) in _ENV_MAP.items():
        raw = os.getenv(env_name)
        try:
            values[field] = caster(default if raw in (None, "") else raw)
        except (TypeError, ValueError):
            values[field] = default
    return values


def _validate(values: dict[str, Any]) -> dict[str, Any]:
    result = dict(values)
    if result["modo_validacao"] not in {"agressivo", "moderado", "conservador"}:
        raise ValueError("modo_validacao invalido")
    for field in ("min_score_breakout_agressivo", "min_score_breakout_moderado",
                  "min_score_breakout_conservador", "filtro_breakout_min_confirmacoes",
                  "ema_curta", "ema_media", "ema_longa", "ema_trend", "sr_lookback",
                  "breakout_level_lookback"):
        if int(result[field]) < 1:
            raise ValueError(f"{field} deve ser >= 1")
    if float(result["breakout_min_volume_ratio"]) < 0:
        raise ValueError("breakout_min_volume_ratio deve ser >= 0")
    if int(result["breakout_impulse_reset_min_bars"]) < 0:
        raise ValueError("breakout_impulse_reset_min_bars deve ser >= 0")
    if float(result["breakout_impulse_atr_mult"]) <= 0 or float(result["breakout_impulse_body_min"]) < 0:
        raise ValueError("parametros de impulso invalidos")
    return result


def _with_identity(values: dict[str, Any], *, source: str, version: str) -> dict[str, Any]:
    clean = _validate({field: values[field] for field in CALIBRATION_FIELDS})
    canonical = json.dumps(clean, sort_keys=True, separators=(",", ":"))
    clean.update({"source": source, "version": version,
                  "config_hash": hashlib.sha256(canonical.encode()).hexdigest()})
    return clean


def _set_runtime_identity(profile: dict[str, Any], *, asset: str, timeframe: str) -> dict[str, Any]:
    """Attach the execution identity and hash the complete resolved snapshot."""
    profile["asset"] = str(asset).upper()
    profile["timeframe"] = str(timeframe)
    profile["profile_version"] = str(profile.get("version"))
    canonical_values = {
        key: value
        for key, value in profile.items()
        if key not in {"config_hash", "source", "asset", "timeframe", "profile_version"}
    }
    canonical = json.dumps(canonical_values, sort_keys=True, separators=(",", ":"), default=str)
    profile["config_hash"] = hashlib.sha256(canonical.encode()).hexdigest()
    return profile


def validate_operational_profile(
    profile: dict[str, Any],
    *,
    require_active: bool = True,
) -> dict[str, Any]:
    """Validate the activation contract and return the same profile.

    This function deliberately fails closed.  Missing values, a non-ACTIVE
    status, or values outside the database contract are never replaced by
    environment defaults for live execution.
    """
    missing = [field for field in OPERATIONAL_PROFILE_FIELDS if profile.get(field) is None]
    if missing:
        raise StrategyProfileConfigurationError(
            "PROFILE_FIELDS_MISSING:" + ",".join(missing)
        )

    if not profile.get("version") or str(profile["version"]).strip().lower() in {"env", "none"}:
        raise StrategyProfileConfigurationError("PROFILE_VERSION_MISSING")
    try:
        if int(profile["version"]) < 1:
            raise ValueError
    except (TypeError, ValueError):
        raise StrategyProfileConfigurationError("PROFILE_VERSION_INVALID") from None

    if require_active:
        status = str(profile.get("status", "")).strip().upper()
        if status != "ACTIVE":
            raise StrategyProfileConfigurationError(f"PROFILE_STATUS_NOT_ACTIVE:{status or 'MISSING'}")
        if profile.get("enabled") is not True:
            raise StrategyProfileConfigurationError("PROFILE_DISABLED")

    def _number(name: str) -> float:
        try:
            value = float(profile[name])
        except (TypeError, ValueError):
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_INVALID:{name}") from None
        if value != value or value in (float("inf"), float("-inf")):
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_INVALID:{name}")
        return value

    regime = _number("regime")
    if regime < 0 or regime > 4 or regime != int(regime):
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:regime")
    if _number("score_min") < 0:
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:score_min")
    if _number("confirmations_required") < 0:
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:confirmations_required")
    if _number("volume_min_ratio") < 0:
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:volume_min_ratio")

    atr_min = _number("atr_min_pct")
    atr_max = _number("atr_max_pct")
    if atr_min < 0 or atr_max < 0 or (atr_max > 0 and atr_max < atr_min):
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:atr_range")

    for field in (
        "ema_fast_period", "ema_medium_period", "ema_long_period",
        "ema_trend_period", "support_lookback", "resistance_lookback",
        "breakout_lookback",
    ):
        value = _number(field)
        if value < 1 or value != int(value):
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_OUT_OF_RANGE:{field}")

    for field in ("stop_atr_multiplier", "target_rrr"):
        if _number(field) <= 0:
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_OUT_OF_RANGE:{field}")
    risk = _number("risk_percent")
    if risk <= 0 or risk > 1:
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:risk_percent")
    if not isinstance(profile["high_volume_exception_enabled"], (bool, int)):
        raise StrategyProfileConfigurationError("PROFILE_VALUE_INVALID:high_volume_exception_enabled")
    if not isinstance(profile["breakout_require_trend_confirmation"], (bool, int)):
        raise StrategyProfileConfigurationError("PROFILE_VALUE_INVALID:breakout_require_trend_confirmation")
    if _number("high_volume_exception_ratio") < 0:
        raise StrategyProfileConfigurationError("PROFILE_VALUE_OUT_OF_RANGE:high_volume_exception_ratio")
    for field in (
        "breakout_margin", "delta_min_breakout", "confirmation_factor_atr",
        "trend_min_atr_pct", "trend_min_ema_slope_fast", "trend_min_ema_slope_slow",
        "rsi_extreme_sell_block", "rsi_buy_reversal_max",
        "rsi_buy_reversal_min_rise", "respiro_weight",
        "respiro_score_min_aggressive", "respiro_score_min_moderate",
        "respiro_score_min_conservative", "score_weight_volume",
        "score_weight_rsi", "score_weight_sma", "score_weight_breakout",
        "score_weight_ema", "score_weight_momentum", "score_weight_volume_average",
        "score_weight_bollinger", "score_weight_atr", "score_weight_sentiment",
        "score_weight_respiro", "breakout_body_threshold",
        "strong_volume_threshold", "bollinger_buy_threshold",
        "bollinger_sell_threshold",
    ):
        if _number(field) < 0:
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_OUT_OF_RANGE:{field}")
    for field in ("volume_lookback", "entry_timeout_seconds", "entry_poll_interval_seconds", "respiro_lookback"):
        value = _number(field)
        if value < 1 or value != int(value):
            raise StrategyProfileConfigurationError(f"PROFILE_VALUE_OUT_OF_RANGE:{field}")
    return profile


@lru_cache(maxsize=32)
def _load_database_profile(symbol: str, timeframe: str, profile_name: str) -> dict[str, Any] | None:
    try:
        with connect_operational_database(read_only=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT version, status, enabled, regime, score_min,
                              confirmations_required, volume_min_ratio,
                              atr_min_pct, atr_max_pct, ema_fast_period,
                              ema_medium_period, ema_long_period, ema_trend_period,
                              support_lookback, resistance_lookback,
                              breakout_lookback, stop_atr_multiplier, target_rrr,
                              risk_percent, high_volume_exception_enabled,
                              high_volume_exception_ratio, breakout_margin,
                              volume_lookback, delta_min_breakout,
                              confirmation_factor_atr, entry_timeout_seconds,
                              entry_poll_interval_seconds, trend_min_atr_pct,
                              trend_min_ema_slope_fast, trend_min_ema_slope_slow,
                              rsi_extreme_sell_block, rsi_buy_reversal_max,
                              rsi_buy_reversal_min_rise, respiro_lookback,
                              respiro_weight, respiro_score_min_aggressive,
                              respiro_score_min_moderate, respiro_score_min_conservative,
                              score_weight_volume, score_weight_rsi, score_weight_sma,
                              score_weight_breakout, score_weight_ema,
                              score_weight_momentum, score_weight_volume_average,
                              score_weight_bollinger, score_weight_atr,
                              score_weight_sentiment, score_weight_respiro,
                              breakout_body_threshold, strong_volume_threshold,
                              bollinger_buy_threshold, bollinger_sell_threshold,
                              breakout_require_trend_confirmation,
                              parameters
                       FROM strategy_calibration_profiles
                       WHERE symbol=%s AND timeframe=%s AND profile_name=%s
                         AND status='ACTIVE' AND enabled=TRUE
                         AND (effective_from IS NULL OR effective_from <= NOW())
                         AND (effective_until IS NULL OR effective_until > NOW())
                       ORDER BY version DESC LIMIT 1""",
                    (symbol, timeframe, profile_name),
                )
                row = cur.fetchone()
        if not row:
            return None
        parameters_index = 3 + len(OPERATIONAL_PROFILE_FIELDS)
        parameters = row[parameters_index] if isinstance(row[parameters_index], dict) else json.loads(row[parameters_index])
        profile = _with_identity(parameters, source="DATABASE", version=str(row[0]))
        explicit_fields = dict(zip(OPERATIONAL_PROFILE_FIELDS, row[3:parameters_index]))
        profile.update(explicit_fields)
        profile.update({"status": row[1], "enabled": row[2]})
        _set_runtime_identity(profile, asset=symbol, timeframe=timeframe)
        return validate_operational_profile(profile)
    except StrategyProfileConfigurationError:
        raise
    except Exception as exc:
        logging.error(
            "[STRATEGY_PROFILE_BLOCKED] ativo=%s timeframe=%s motivo=PROFILE_LOAD_ERROR detalhe=%s",
            symbol, timeframe, str(exc).splitlines()[0][:240],
        )
        return None


def resolve_strategy_profile(
    symbol: str | None,
    timeframe: str = "5m",
    *,
    allow_env_fallback: bool = False,
) -> dict[str, Any]:
    """Resolve one immutable calibration snapshot; never reads live flags."""
    normalized_symbol = str(symbol or os.getenv("SYMBOL", "UNKNOWN")).upper()
    profile_name = str(os.getenv("MODO_VALIDACAO", "agressivo")).strip().lower()
    db_profile = _load_database_profile(normalized_symbol, str(timeframe), profile_name)
    if db_profile is not None:
        return db_profile
    if allow_env_fallback:
        return _set_runtime_identity(
            _with_identity(_env_snapshot(), source="ENV_FALLBACK", version="env"),
            asset=normalized_symbol,
            timeframe=str(timeframe),
        )
    logging.error(
        "[STRATEGY_PROFILE_BLOCKED] ativo=%s timeframe=%s modo=%s motivo=PROFILE_NOT_FOUND_OR_INVALID",
        normalized_symbol, timeframe, profile_name,
    )
    raise StrategyProfileConfigurationError(
        f"PROFILE_NOT_FOUND_OR_INVALID:{normalized_symbol}:{timeframe}:{profile_name}"
    )


def attach_strategy_profile(df: Any, profile: dict[str, Any]) -> Any:
    """Attach a copy-free snapshot to a pandas DataFrame for downstream calls."""
    if hasattr(df, "attrs"):
        df.attrs["strategy_profile"] = dict(profile)
    return df
