"""Controlled registration and activation of asset-specific strategy profiles."""
from __future__ import annotations

import json
import re
from typing import Any

from genesis_runtime import database_backend, database_path, database_url
from utils.strategy_profiles import (
    CALIBRATION_FIELDS,
    OPERATIONAL_PROFILE_FIELDS,
    StrategyProfileConfigurationError,
    _set_runtime_identity,
    validate_operational_profile,
)

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover
    psycopg = None
    dict_row = None


ASSET_RE = re.compile(r"^[A-Z0-9]{2,20}USDT$")
PROFILE_NAMES = {"agressivo", "moderado", "conservador"}
PROFILE_COLUMNS = OPERATIONAL_PROFILE_FIELDS


def normalize_asset(asset: str) -> str:
    raw = str(asset or "").strip().upper()
    if "/" in raw:
        base, quote = [part.strip() for part in raw.split("/", 1)]
        if quote != "USDT":
            raise ValueError("Ativo inválido. A cotação deve ser USDT.")
        value = f"{base}USDT"
    elif raw.endswith("USDT"):
        value = raw
    elif raw.endswith("USD"):
        raise ValueError("Ativo inválido. Use a cotação USDT.")
    else:
        value = f"{raw}USDT"
    if not ASSET_RE.fullmatch(value):
        raise ValueError("Ativo inválido. Use o formato BTCUSDT, ETHUSDT ou SOLUSDT.")
    return value


def _conn():
    if database_backend() == "postgres":
        if psycopg is None:
            raise RuntimeError("Instale psycopg para usar PostgreSQL")
        return psycopg.connect(database_url(), row_factory=dict_row)
    import sqlite3
    conn = sqlite3.connect(database_path(), timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _execute(conn, query: str, args=()):
    if database_backend() == "postgres" or conn.__class__.__module__.startswith("psycopg"):
        query = query.replace("?", "%s")
    return conn.execute(query, args)


def _row_dict(row: Any) -> dict[str, Any]:
    return dict(row) if row else {}


def _profile_values(row: dict[str, Any]) -> dict[str, Any]:
    values = {field: row.get(field) for field in PROFILE_COLUMNS}
    parameters = row.get("parameters") or {}
    if isinstance(parameters, str):
        parameters = json.loads(parameters)
    values.update({field: parameters.get(field) for field in CALIBRATION_FIELDS if parameters.get(field) is not None})
    return values


def _parameters(values: dict[str, Any]) -> dict[str, Any]:
    return {field: values[field] for field in CALIBRATION_FIELDS if values.get(field) is not None}


def _select_template(conn, timeframe: str, profile_name: str) -> dict[str, Any]:
    row = _execute(
        conn,
        """SELECT * FROM strategy_calibration_profiles
           WHERE symbol = '__DEFAULT__' AND timeframe = ? AND profile_name = ?
           ORDER BY version DESC LIMIT 1""",
        [timeframe, profile_name],
    ).fetchone()
    if not row:
        row = _execute(
            conn,
            """SELECT * FROM strategy_calibration_profiles
               WHERE timeframe = ? AND profile_name = ?
               ORDER BY CASE WHEN symbol = 'SOLUSDT' THEN 0 ELSE 1 END, version DESC
               LIMIT 1""",
            [timeframe, profile_name],
        ).fetchone()
    if not row:
        raise ValueError(f"Perfil padrão não encontrado para {timeframe}/{profile_name}")
    return _row_dict(row)


def _validate_draft(values: dict[str, Any], *, version: int, asset: str, timeframe: str) -> dict[str, Any]:
    profile = dict(values)
    profile.update({"version": version, "status": "DRAFT", "enabled": False})
    profile = _set_runtime_identity(profile, asset=asset, timeframe=timeframe)
    return validate_operational_profile(profile, require_active=False)


def register_asset_profile(
    asset: str,
    *,
    timeframe: str = "5m",
    profile_name: str = "agressivo",
    overrides: dict[str, Any] | None = None,
    created_by: str = "ui",
) -> dict[str, Any]:
    """Create a complete DRAFT from the default template; never activates it."""
    symbol = normalize_asset(asset)
    profile_name = str(profile_name).strip().lower()
    if profile_name not in PROFILE_NAMES:
        raise ValueError("profile_name inválido")
    conn = _conn()
    try:
        existing = _execute(
            conn,
            "SELECT profile_id FROM strategy_calibration_profiles WHERE symbol=? AND timeframe=? AND profile_name=? LIMIT 1",
            [symbol, timeframe, profile_name],
        ).fetchone()
        if existing:
            raise ValueError(f"Já existe perfil cadastrado para {symbol}/{timeframe}/{profile_name}")
        template = _select_template(conn, timeframe, profile_name)
        values = _profile_values(template)
        values.update(overrides or {})
        profile = _validate_draft(values, version=1, asset=symbol, timeframe=timeframe)
        columns = ["symbol", "timeframe", "profile_name", "version", "enabled", "parameters", "created_by"] + list(PROFILE_COLUMNS) + ["status"]
        row_values = [symbol, timeframe, profile_name, 1, False, json.dumps(_parameters(profile)), created_by]
        row_values += [profile[field] for field in PROFILE_COLUMNS] + ["DRAFT"]
        placeholders = ", ".join(["?"] * len(columns))
        _execute(conn, f"INSERT INTO strategy_calibration_profiles ({', '.join(columns)}) VALUES ({placeholders})", row_values)
        conn.commit()
        return profile
    finally:
        conn.close()


def update_asset_profile(
    asset: str,
    *,
    overrides: dict[str, Any],
    timeframe: str = "5m",
    profile_name: str = "agressivo",
    created_by: str = "ui",
) -> dict[str, Any]:
    """Create the next immutable DRAFT version with per-asset adjustments."""
    symbol = normalize_asset(asset)
    profile_name = str(profile_name).strip().lower()
    conn = _conn()
    try:
        row = _execute(
            conn,
            """SELECT * FROM strategy_calibration_profiles
               WHERE symbol=? AND timeframe=? AND profile_name=?
               ORDER BY version DESC LIMIT 1""",
            [symbol, timeframe, profile_name],
        ).fetchone()
        if not row:
            raise ValueError(f"Perfil não cadastrado para {symbol}/{timeframe}/{profile_name}")
        current = _row_dict(row)
        version = int(current["version"]) + 1
        values = _profile_values(current)
        values.update(overrides)
        profile = _validate_draft(values, version=version, asset=symbol, timeframe=timeframe)
        columns = ["symbol", "timeframe", "profile_name", "version", "enabled", "parameters", "created_by"] + list(PROFILE_COLUMNS) + ["status"]
        row_values = [symbol, timeframe, profile_name, version, False, json.dumps(_parameters(profile)), created_by]
        row_values += [profile[field] for field in PROFILE_COLUMNS] + ["DRAFT"]
        placeholders = ", ".join(["?"] * len(columns))
        _execute(conn, f"INSERT INTO strategy_calibration_profiles ({', '.join(columns)}) VALUES ({placeholders})", row_values)
        conn.commit()
        return profile
    finally:
        conn.close()


def activate_asset_profile(asset: str, *, version: int | None = None, timeframe: str = "5m", profile_name: str = "agressivo") -> dict[str, Any]:
    """Validate and activate exactly one version for an asset."""
    symbol = normalize_asset(asset)
    conn = _conn()
    try:
        query = """SELECT * FROM strategy_calibration_profiles
                  WHERE symbol=? AND timeframe=? AND profile_name=?"""
        args: list[Any] = [symbol, timeframe, profile_name]
        if version is not None:
            query += " AND version=?"
            args.append(int(version))
        query += " ORDER BY version DESC LIMIT 1"
        row = _execute(conn, query, args).fetchone()
        if not row:
            raise ValueError(f"Perfil não encontrado para {symbol}/{timeframe}/{profile_name}")
        current = _row_dict(row)
        values = _profile_values(current)
        profile = _set_runtime_identity({**values, "version": current["version"]}, asset=symbol, timeframe=timeframe)
        profile.update({"status": "ACTIVE", "enabled": True})
        validate_operational_profile(profile)
        _execute(conn, """UPDATE strategy_calibration_profiles
                         SET status='INACTIVE', enabled=FALSE
                         WHERE symbol=? AND timeframe=? AND profile_name=?""", [symbol, timeframe, profile_name])
        _execute(conn, """UPDATE strategy_calibration_profiles
                         SET status='ACTIVE', enabled=TRUE
                         WHERE profile_id=?""", [current["profile_id"]])
        conn.commit()
        return profile
    except StrategyProfileConfigurationError:
        conn.rollback()
        raise
    finally:
        conn.close()


def list_asset_profiles(*, asset: str | None = None, timeframe: str = "5m") -> list[dict[str, Any]]:
    conn = _conn()
    try:
        if asset:
            rows = _execute(conn, "SELECT * FROM strategy_calibration_profiles WHERE symbol=? AND timeframe=? ORDER BY symbol, profile_name, version DESC", [normalize_asset(asset), timeframe]).fetchall()
        else:
            rows = _execute(conn, "SELECT * FROM strategy_calibration_profiles WHERE symbol <> '__DEFAULT__' AND timeframe=? ORDER BY symbol, profile_name, version DESC", [timeframe]).fetchall()
        return [_row_dict(row) for row in rows]
    finally:
        conn.close()
