"""Integration and safety tests for the final eight-strategy arena."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from mm.arena import ArenaConfig
from mm.fusion_benchmark import FusionArena, MODELS


@pytest.fixture
def arena():
    return FusionArena(ArenaConfig(seed=42))


def assert_safe_state(state):
    assert state["total_violations"] == 0

    for trader in state["traders"].values():
        assert abs(trader["inventory"]) <= 10.0 + 1e-8
        assert trader["violations"] == 0


def assert_stopped_state(state):
    assert state["stopped"] is True

    assert_safe_state(state)

    for trader in state["traders"].values():
        assert trader["halted"] is True
        assert trader["inventory"] == pytest.approx(0.0)
        assert trader["quote"] is None
        assert not trader["liquidation_pending"]


def test_all_eight_strategies_loaded(arena):
    state = arena.state()

    assert len(state["traders"]) == 8
    assert set(state["traders"]) == set(MODELS)
    assert "nexus_fusion" in state["traders"]
    assert state["simulation_only"] is True


def test_initial_state(arena):
    state = arena.state()

    assert state["step"] == 0
    assert state["seed"] == 42
    assert state["stopped"] is False

    for trader in state["traders"].values():
        assert trader["inventory"] == 0
        assert trader["pnl"] == pytest.approx(0.0)
        assert trader["equity"] == pytest.approx(10000.0)
        assert not trader["halted"]


def test_normal_market_execution(arena):
    state = arena.advance(100)

    assert state["step"] == 100
    assert_safe_state(state)


@pytest.mark.parametrize(
    "attack",
    [
        "normal",
        "toxic_flow",
        "volatility_shock",
        "liquidity_drought",
        "uptrend",
        "downtrend",
        "flash_crash",
    ],
)
def test_supported_market_attacks(arena, attack):
    arena.advance(30)
    arena.inject_attack(attack, 50)

    state = arena.advance(50)

    assert state["step"] == 80
    assert_safe_state(state)


def test_attack_expiration(arena):
    arena.inject_attack("toxic_flow", 10)

    state = arena.advance(5)

    assert state["attack"] == "toxic_flow"
    assert state["attack_remaining"] == 5

    state = arena.advance(5)

    assert state["attack"] == "normal"
    assert state["attack_remaining"] == 0


def test_invalid_attack_rejected(arena):
    with pytest.raises(ValueError):
        arena.inject_attack("unknown_attack", 10)

    assert arena.state()["step"] == 0


@pytest.mark.parametrize(
    "duration",
    [0, -1, 10001],
)
def test_invalid_attack_duration(arena, duration):
    with pytest.raises(ValueError):
        arena.inject_attack("toxic_flow", duration)


@pytest.mark.parametrize(
    "count",
    [0, -1, 501],
)
def test_invalid_step_count(arena, count):
    with pytest.raises(ValueError):
        arena.advance(count)

    assert arena.state()["step"] == 0


def test_emergency_stop_flattens_all_strategies(arena):
    arena.advance(200)
    arena.inject_attack("toxic_flow", 100)
    arena.advance(100)

    state = arena.emergency_stop()

    assert_stopped_state(state)


def test_emergency_stop_is_idempotent(arena):
    arena.advance(100)

    first = arena.emergency_stop()
    second = arena.emergency_stop()

    assert_stopped_state(first)
    assert_stopped_state(second)

    for name in MODELS:
        assert second["traders"][name]["cash"] == pytest.approx(
            first["traders"][name]["cash"]
        )

        assert (
            second["traders"][name]["fills"]
            == first["traders"][name]["fills"]
        )


def test_stopped_arena_cannot_advance(arena):
    arena.advance(50)

    stopped = arena.emergency_stop()
    later = arena.advance(100)

    assert later["step"] == stopped["step"]
    assert_stopped_state(later)


def test_stopped_arena_rejects_attacks(arena):
    arena.emergency_stop()

    with pytest.raises(RuntimeError):
        arena.inject_attack("toxic_flow", 50)


def test_reset_restores_initial_state(arena):
    arena.advance(100)
    arena.emergency_stop()

    state = arena.reset(123)

    assert state["seed"] == 123
    assert state["step"] == 0
    assert state["stopped"] is False
    assert len(state["traders"]) == 8

    for trader in state["traders"].values():
        assert trader["inventory"] == 0
        assert trader["pnl"] == pytest.approx(0.0)
        assert not trader["halted"]


def run_full_experiment(arena):
    arena.advance(500)

    arena.inject_attack("toxic_flow", 500)
    arena.advance(500)

    arena.inject_attack("flash_crash", 100)

    return arena.advance(100)


def test_full_adversarial_experiment(arena):
    state = run_full_experiment(arena)

    assert state["step"] == 1100
    assert len(state["leaderboard"]) == 8

    assert_safe_state(state)

    stopped = arena.emergency_stop()

    assert_stopped_state(stopped)


def test_deterministic_seed_reproducibility():
    first = FusionArena(ArenaConfig(seed=9999))
    second = FusionArena(ArenaConfig(seed=9999))

    state_a = run_full_experiment(first)
    state_b = run_full_experiment(second)

    assert state_a["mid"] == pytest.approx(
        state_b["mid"]
    )

    for name in MODELS:
        a = state_a["traders"][name]
        b = state_b["traders"][name]

        for key in (
            "pnl",
            "cash",
            "inventory",
            "equity",
            "fees",
            "max_drawdown",
        ):
            assert a[key] == pytest.approx(
                b[key],
                abs=1e-10,
            )

        assert a["fills"] == b["fills"]
        assert a["halted"] == b["halted"]

    assert_safe_state(state_a)
    assert_safe_state(state_b)


def test_leaderboard_sorted_by_profit(arena):
    state = arena.advance(100)

    profits = [
        row["pnl"]
        for row in state["leaderboard"]
    ]

    assert profits == sorted(
        profits,
        reverse=True,
    )


def test_concurrent_market_advancement(arena):
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(arena.advance, 25)
            for _ in range(4)
        ]

        for future in futures:
            future.result()

    state = arena.state()

    assert state["step"] == 100
    assert_safe_state(state)


def test_concurrent_emergency_stop(arena):
    arena.advance(100)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(arena.emergency_stop)
            for _ in range(4)
        ]

        for future in futures:
            assert_stopped_state(future.result())

    assert_stopped_state(arena.state())


def test_concurrent_step_and_stop(arena):
    arena.advance(50)

    with ThreadPoolExecutor(max_workers=2) as pool:
        advance_future = pool.submit(arena.advance, 50)
        stop_future = pool.submit(arena.emergency_stop)

        advance_future.result()
        stop_future.result()

    state = arena.state()

    assert 50 <= state["step"] <= 100
    assert_stopped_state(state)