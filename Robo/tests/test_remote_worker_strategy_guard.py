"""Regression tests for explicit remote worker strategy selection."""

from types import SimpleNamespace

import render_worker
from render_worker import _strategy_from_state


def test_missing_strategy_never_defaults_to_swing():
    assert _strategy_from_state("AVAX", {"running": True}) is None


def test_supported_strategy_is_normalized():
    assert _strategy_from_state("AVAX", {"running": True, "strategy": "Pullback Trend Following"}) == "PULLBACK_TREND_FOLLOWING"


def test_invalid_strategy_is_rejected():
    assert _strategy_from_state("AVAX", {"running": True, "strategy": "UNKNOWN"}) is None


def test_database_disconnect_retries_without_losing_state(monkeypatch):
    class FakeOperationalError(Exception):
        pass

    calls = iter([
        FakeOperationalError("server closed the connection unexpectedly"),
        [{"asset": "SOL", "strategy": "BREAKOUT", "running": True}],
    ])
    def read_states():
        result = next(calls)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(render_worker.repository, "psycopg", SimpleNamespace(OperationalError=FakeOperationalError))
    monkeypatch.setattr(render_worker.repository, "list_ui_worker_states", read_states)
    monkeypatch.setattr(render_worker.time, "sleep", lambda _seconds: None)

    result = render_worker._list_desired_states({"SOL": {"running": False}})

    assert result["SOL"]["strategy"] == "BREAKOUT"
    assert result["SOL"]["running"] is True


def test_database_outage_keeps_last_known_state(monkeypatch):
    class FakeOperationalError(Exception):
        pass

    monkeypatch.setattr(render_worker.repository, "psycopg", SimpleNamespace(OperationalError=FakeOperationalError))
    monkeypatch.setattr(
        render_worker.repository,
        "list_ui_worker_states",
        lambda: (_ for _ in ()).throw(FakeOperationalError("database unavailable")),
    )
    monkeypatch.setattr(render_worker.time, "sleep", lambda _seconds: None)
    previous = {"SOL": {"strategy": "BREAKOUT", "running": True}}

    assert render_worker._list_desired_states(previous) is previous
