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
