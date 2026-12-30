"""Render dispatcher for the panel's remote asset controls."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ui_backend import repository
from banco_trade.db_trades import inicializar_banco
from exchange.factory import active_exchange_name, create_exchange_client

ROOT = Path(__file__).resolve().parent
children: dict[str, subprocess.Popen] = {}
child_started_at: dict[str, float] = {}
restart_counts: dict[str, int] = {}
_DB_RETRY_DELAYS = (1, 2, 4, 8, 16)

SUPPORTED_STRATEGIES = {
    "BREAKOUT",
    "SWING_TREND_FOLLOWING",
    "EARLY_TREND",
    "PULLBACK_TREND_FOLLOWING",
    "MEAN_REVERSION",
    "MARKET_MAKING_LATERAL",
}

# Perfil aprovado no backtest do SOL (748,69% no período completo).
# Os parâmetros continuam sendo sobrescritos pelo ambiente quando necessário,
# mas o worker remoto aplica este perfil somente ao processo SOLUSDT.
PULLBACK_ASSET_PROFILES = {
    "SOLUSDT": {
        "PULLBACK_STOP_ATR": "2.0",
        "PULLBACK_TARGET_ATR": "3.5",
        "PULLBACK_TRAILING_ATR": "2.0",
        "PULLBACK_VOLUME_MIN_RATIO": "0.8",
        "PULLBACK_COOLDOWN_CANDLES": "3",
        "PULLBACK_COST_PER_TRADE": "0.00095",
        "PULLBACK_ENTRY_TIMEFRAME": "1h",
    },
}


def _assets() -> list[str]:
    return [item.strip().upper() for item in os.getenv("GENESIS_ASSET_LIST", "BTC,ETH,BNB,SOL,XRP,AVAX").split(",") if item.strip()]


def _validate_live_instruments(assets: list[str]) -> set[str]:
    """Validate exchange contracts before allowing live children to start.

    This is a read-only public-instruments check. It deliberately does not
    place, amend, cancel, or transfer any order/funds.
    """
    if active_exchange_name() != "okx":
        print("preflight instrumentos ignorado: exchange != okx", flush=True)
        return set(assets)

    client = create_exchange_client()
    valid: set[str] = set()
    for asset in assets:
        symbol = f"{asset}USDT"
        try:
            rows = client.get_instruments_info(category="linear", symbol=symbol).get("result", {}).get("list", [])
            info = rows[0] if rows else None
            lot = (info or {}).get("lotSizeFilter") or {}
            state = str((info or {}).get("state") or "").lower()
            qty_step = lot.get("qtyStep")
            min_qty = lot.get("minOrderQty")
            if not info or state != "live" or not qty_step or not min_qty:
                print(
                    f"preflight bloqueado asset={asset} symbol={symbol} "
                    f"state={state or 'missing'} qtyStep={qty_step or 'missing'} "
                    f"minQty={min_qty or 'missing'}",
                    flush=True,
                )
                continue
            Decimal(str(qty_step))
            Decimal(str(min_qty))
            valid.add(asset)
            print(
                f"preflight OK asset={asset} symbol={symbol} state={state} "
                f"ctVal={info.get('contractSize')} lotSz={qty_step} minSz={min_qty}",
                flush=True,
            )
        except (InvalidOperation, TypeError, ValueError, RuntimeError) as exc:
            print(
                f"preflight bloqueado asset={asset} symbol={symbol} "
                f"motivo={type(exc).__name__}",
                flush=True,
            )
    return valid


def _stop(asset: str) -> None:
    process = children.pop(asset, None)
    child_started_at.pop(asset, None)
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def _start(asset: str, strategy: str) -> None:
    existing = children.get(asset)
    if existing is not None:
        if existing.poll() is None:
            return
        # O filho pode ter terminado entre duas iterações. Registre-o antes
        # de substituí-lo, senão o motivo da queda fica perdido.
        _log_child_exit(asset, existing)
        children.pop(asset, None)
    env = os.environ.copy()
    env["ATIVOS"] = f"{asset}USDT"
    env["GENESIS_STRATEGY_SELECTION"] = strategy
    env["ROBO_ENV_FILE"] = ""
    profile = PULLBACK_ASSET_PROFILES.get(f"{asset}USDT" if not asset.endswith("USDT") else asset)
    if profile and strategy == "PULLBACK_TREND_FOLLOWING":
        env.update(profile)
        print(
            f"perfil pullback aplicado asset={asset} "
            f"stop={profile['PULLBACK_STOP_ATR']} "
            f"target={profile['PULLBACK_TARGET_ATR']} "
            f"trail={profile['PULLBACK_TRAILING_ATR']}",
            flush=True,
        )
    # Garante que cada print do processo filho apareça imediatamente no Render.
    env["PYTHONUNBUFFERED"] = "1"
    started_at = time.monotonic()
    children[asset] = subprocess.Popen(
        [sys.executable, str(ROOT / "trading_bot_geneses.py")],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    threading.Thread(target=_forward_child_output, args=(asset, strategy, children[asset]), daemon=True).start()
    child_started_at[asset] = started_at
    restart_counts[asset] = restart_counts.get(asset, 0) + 1
    print(
        f"worker iniciado asset={asset} strategy={strategy} "
        f"pid={children[asset].pid} tentativa={restart_counts[asset]}",
        flush=True,
    )


def _strategy_from_state(asset: str, state: dict) -> str | None:
    """Use only an explicitly persisted, supported strategy."""
    raw_strategy = str(state.get("strategy") or "").strip().upper().replace(" ", "_")
    if not raw_strategy:
        print(f"worker não iniciado asset={asset} motivo=STRATEGY_NOT_CONFIGURED", flush=True)
        return None
    if raw_strategy not in SUPPORTED_STRATEGIES:
        print(f"worker não iniciado asset={asset} motivo=STRATEGY_INVALID strategy={raw_strategy}", flush=True)
        return None
    return raw_strategy


def _forward_child_output(asset: str, strategy: str, process: subprocess.Popen) -> None:
    """Mirror child stdout/stderr to Render and the Dashboard log store."""
    stream = process.stdout
    if stream is None:
        return
    try:
        for line in stream:
            message = line.rstrip("\r\n")
            if not message:
                continue
            print(f"[{asset}] {message}", flush=True)
            level = "ERROR" if any(token in message.upper() for token in ("ERROR", "TRACEBACK", "EXCEPTION")) else "WARNING" if "WARNING" in message.upper() else "INFO"
            try:
                repository.append_ui_log(asset=asset, strategy=strategy, message=message, level=level)
            except Exception as exc:
                print(f"[LOG_PERSISTENCE] asset={asset} error={type(exc).__name__}", flush=True)
    finally:
        stream.close()


def _log_child_exit(asset: str, process: subprocess.Popen) -> None:
    returncode = process.returncode
    uptime = time.monotonic() - child_started_at.pop(asset, time.monotonic())
    if returncode is None:
        detail = "returncode=desconhecido"
    elif returncode < 0:
        detail = f"returncode={returncode} sinal={-returncode}"
    else:
        detail = f"returncode={returncode}"
    print(
        f"worker encerrado asset={asset} pid={process.pid} {detail} "
        f"uptime_seconds={uptime:.1f}",
        flush=True,
    )


def _shutdown(_signum, _frame) -> None:
    for asset in list(children):
        _stop(asset)
    raise SystemExit(0)


def _list_desired_states(last_known: dict[str, dict]) -> dict[str, dict]:
    """Read worker state without killing the dispatcher on a transient DB outage.

    Render/PostgreSQL can briefly close an existing connection during a restart
    or failover.  The previous implementation let psycopg.OperationalError
    escape from the main loop, which terminated the whole service.  During a
    short outage we keep the last state instead of interpreting an unavailable
    database as an instruction to stop or start assets.
    """
    operational_error = getattr(getattr(repository, "psycopg", None), "OperationalError", None)
    last_error: Exception | None = None
    for attempt, delay in enumerate(_DB_RETRY_DELAYS, start=1):
        try:
            rows = repository.list_ui_worker_states()
            return {row["asset"]: row for row in rows}
        except Exception as exc:
            if operational_error is not None and not isinstance(exc, operational_error):
                raise
            if operational_error is None:
                raise
            last_error = exc
            if attempt < len(_DB_RETRY_DELAYS):
                print(
                    f"banco indisponivel; reconexao em {delay}s "
                    f"tentativa={attempt}/{len(_DB_RETRY_DELAYS)} "
                    f"erro={type(exc).__name__}",
                    flush=True,
                )
                time.sleep(delay)
    print(
        "banco ainda indisponivel; mantendo ultimo estado conhecido "
        f"erro={type(last_error).__name__ if last_error else 'desconhecido'}",
        flush=True,
    )
    return last_known


def main() -> None:
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    inicializar_banco()
    print("Schema operacional PostgreSQL verificado antes dos ativos", flush=True)
    repository.ensure_ui_worker_states_table()
    configured_assets = _assets()
    validated_assets = _validate_live_instruments(configured_assets)
    print(
        f"Render worker dispatcher ativo; assets={','.join(configured_assets)} "
        f"validos={','.join(sorted(validated_assets)) or 'nenhum'}",
        flush=True,
    )
    desired: dict[str, dict] = {}
    while True:
        desired = _list_desired_states(desired)
        for asset in configured_assets:
            if asset not in validated_assets:
                _stop(asset)
                continue
            state = desired.get(asset, {})
            if state.get("running"):
                strategy = _strategy_from_state(asset, state)
                if strategy is not None:
                    _start(asset, strategy)
                else:
                    _stop(asset)
            else:
                _stop(asset)
        for asset, process in list(children.items()):
            if process.poll() is not None:
                _log_child_exit(asset, process)
                children.pop(asset, None)
        time.sleep(5)


if __name__ == "__main__":
    main()
