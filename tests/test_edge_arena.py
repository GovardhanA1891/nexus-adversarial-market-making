"""Integration tests for the five-strategy arena."""

import pytest

from mm.arena import TradingArena as OriginalArena
from mm.benchmark import MODELS
from mm.edge_arena import ArenaConfig, TradingArena


EXPECTED_MODELS = {
    "baseline",
    "signal_adaptive",
    "toxicity_adaptive",
    "nexus_hybrid",
    "nexus_edge",
}


def run_experiment(arena):
    arena.advance(500)

    arena.inject_attack("toxic_flow", 500)
    arena.advance(500)

    arena.inject_attack("flash_crash", 100)

    return arena.advance(100)


def test_five_strategies():
    arena = TradingArena()

    assert set(arena.state()["traders"]) == EXPECTED_MODELS
    assert len(MODELS) == 4


def test_original_arena_preserved():
    arena = OriginalArena()

    assert len(arena.state()["traders"]) == 4


def test_initial_portfolios():
    arena = TradingArena()

    for trader in arena.state()["traders"].values():
        assert trader["inventory"] == 0
        assert trader["pnl"] == 0
        assert trader["cash"] == 10000
        assert trader["quote"] is None


@pytest.mark.parametrize("seed", [42, 123, 777, 2027, 9999])
def test_adversarial_experiment(seed):
    arena = TradingArena(ArenaConfig(seed=seed))

    state = run_experiment(arena)

    assert state["step"] == 1100
    assert state["total_violations"] == 0

    for trader in state["traders"].values():
        assert abs(trader["inventory"]) <= 10 + 1e-9

        if trader["halted"]:
            assert trader["quote"] is None


def test_leaderboard_sorted():
    arena = TradingArena()

    state = arena.advance(100)

    profits = [
        row["pnl"]
        for row in state["leaderboard"]
    ]

    assert profits == sorted(profits, reverse=True)


def test_deterministic_replay():
    first = TradingArena(ArenaConfig(seed=42))
    second = TradingArena(ArenaConfig(seed=42))

    first_state = run_experiment(first)
    second_state = run_experiment(second)

    assert first_state == second_state


def test_existing_strategy_results_preserved():
    original = OriginalArena(ArenaConfig(seed=42))
    extended = TradingArena(ArenaConfig(seed=42))

    old_state = run_experiment(original)
    new_state = run_experiment(extended)

    for name in MODELS:
        assert (
            old_state["traders"][name]
            == new_state["traders"][name]
        )


def test_emergency_stop_all_strategies():
    arena = TradingArena()

    arena.advance(500)

    state = arena.emergency_stop()

    assert state["stopped"]
    assert state["total_violations"] == 0

    for trader in state["traders"].values():
        assert trader["inventory"] == 0
        assert trader["quote"] is None
        assert trader["halted"]
        assert not trader["liquidation_pending"]


def test_emergency_stop_idempotent():
    arena = TradingArena()

    arena.advance(100)

    first = arena.emergency_stop()
    second = arena.emergency_stop()

    assert first == second


def test_no_advance_after_stop():
    arena = TradingArena()

    arena.advance(100)
    arena.emergency_stop()

    state = arena.advance(100)

    assert state["step"] == 100
    assert state["stopped"]


def test_reset_restores_all_strategies():
    arena = TradingArena()

    arena.advance(100)
    arena.emergency_stop()

    state = arena.reset(seed=777)

    assert state["seed"] == 777
    assert state["step"] == 0
    assert not state["stopped"]

    assert set(state["traders"]) == EXPECTED_MODELS

    for trader in state["traders"].values():
        assert trader["inventory"] == 0
        assert trader["pnl"] == 0
        assert not trader["halted"]


@pytest.mark.parametrize("count", [0, -1, 501, True])
def test_invalid_step_count(count):
    arena = TradingArena()

    with pytest.raises(ValueError):
        arena.advance(count)


def test_invalid_attack():
    arena = TradingArena()

    with pytest.raises(ValueError):
        arena.inject_attack("unknown_attack")