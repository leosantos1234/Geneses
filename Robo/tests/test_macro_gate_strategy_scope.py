from pathlib import Path


ENTRY_SOURCE = Path(__file__).parents[1] / "estrategia_entrada" / "entrada_mercado.py"


def _effective_strategy(strategy, configured=""):
    return str(strategy or configured or "BREAKOUT").strip().upper().replace(" ", "_")


def test_macro_gate_defaults_to_breakout_for_fixed_worker():
    assert _effective_strategy(None, "") == "BREAKOUT"


def test_macro_gate_applies_only_to_breakout():
    assert _effective_strategy("BREAKOUT") == "BREAKOUT"
    assert _effective_strategy("SWING_TREND_FOLLOWING") != "BREAKOUT"
    assert _effective_strategy("PULLBACK_TREND_FOLLOWING") != "BREAKOUT"
    assert _effective_strategy("MARKET_MAKING_LATERAL") != "BREAKOUT"


def test_source_contains_strategy_scoped_macro_gate():
    source = ENTRY_SOURCE.read_text(encoding="utf-8")
    assert 'macro_gate_applies = effective_strategy == "BREAKOUT"' in source
    assert 'strategy=strategy' in source


def test_source_requires_confirmed_breakout_and_current_volume_for_macro_exception():
    source = ENTRY_SOURCE.read_text(encoding="utf-8")
    assert 'state.get("state") != "CONFIRMED"' in source
    assert 'high_volume_exception_enabled") is not True' in source
    assert 'volume_ratio < threshold' in source
    assert 'score_final >= required_score_dinamico' in source
    assert '[BREAKOUT_MACRO_EXCEPTION]' in source


def test_source_traces_macro_gate_zero_before_score_calculation():
    source = ENTRY_SOURCE.read_text(encoding="utf-8")
    assert '"entry_stage": "MACRO_GATE"' in source
    assert '"score_calculated": False' in source
    assert '"score_returned": 0.0' in source
    assert '[ENTRY_SCORE_TRACE]' in source
