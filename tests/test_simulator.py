"""End-to-end simulation and reproducibility tests."""

from dataclasses import asdict
from math import isfinite

import pytest

from mm.agent import AgentConfig, MarketMakingAgent
from mm.risk import RiskConfig

from mm.simulator import (
    SCENARIOS,
    MarketSimulator,
    SimulationConfig,
    SyntheticMarket,
)

from mm.types import (
    MarketSnapshot,
    PortfolioState,
)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_scenario_invariants(scenario):

    result = MarketSimulator(
        SimulationConfig(
            scenario=scenario,
            steps=1000,
            seed=9876,
        )
    ).run()

    assert result.invariant_violations == 0

    assert result.max_abs_inventory <= 10 + 1e-9

    assert result.fill_count == (
        result.buy_count + result.sell_count
    )

    assert result.total_fees >= 0
    assert result.max_drawdown >= 0

    assert 0 <= result.mean_toxicity <= 1

    assert isfinite(result.pnl)
    assert isfinite(result.sharpe)

    assert len(result.equity_curve) == 1001

    assert result.final_equity == pytest.approx(
        10000 + result.pnl
    )

    assert result.gross_pnl == pytest.approx(
        result.pnl + result.total_fees
    )

    if result.halted and not result.liquidation_pending:
        assert result.final_inventory == 0


def test_seeded_market_is_reproducible():

    config = SimulationConfig(
        scenario="adversarial",
        steps=100,
        seed=12345,
    )

    first = list(
        SyntheticMarket(config).events()
    )

    second = list(
        SyntheticMarket(config).events()
    )

    assert first == second


def test_different_seeds_generate_different_paths():

    first = list(
        SyntheticMarket(
            SimulationConfig(
                steps=100,
                seed=100,
            )
        ).events()
    )

    second = list(
        SyntheticMarket(
            SimulationConfig(
                steps=100,
                seed=101,
            )
        ).events()
    )

    assert first != second


def test_simulation_reproducibility():

    config = SimulationConfig(
        scenario="adversarial",
        steps=1000,
        seed=12345,
    )

    first = asdict(
        MarketSimulator(config).run()
    )

    second = asdict(
        MarketSimulator(config).run()
    )

    # Wall-clock timing is intentionally excluded.
    for key in (
        "mean_latency_us",
        "p50_latency_us",
        "p95_latency_us",
        "p99_latency_us",
    ):
        first.pop(key)
        second.pop(key)

    assert first == second


def test_emergency_liquidation_regression():

    config = SimulationConfig(
        scenario="adversarial",
        steps=5000,
        seed=42,
    )

    agent_config = AgentConfig(
        risk=RiskConfig(max_drawdown=0.01)
    )

    result = MarketSimulator(
        config,
        agent_config,
    ).run()

    assert result.halted
    assert result.halt_reason

    assert result.liquidation_count >= 1

    assert result.final_inventory == 0
    assert not result.liquidation_pending

    assert result.invariant_violations == 0


def test_agent_emergency_stop_is_sticky():

    agent = MarketMakingAgent()

    portfolio = PortfolioState(10000, 0)

    first = agent.on_market(
        MarketSnapshot(
            0, 99.95, 100.05, 20, 20
        ),
        portfolio,
    )

    assert first.quote is not None
    assert not first.halted

    agent.emergency_stop("Regression test")

    for i in range(1, 20):

        decision = agent.on_market(
            MarketSnapshot(
                i, 99.95, 100.05, 20, 20
            ),
            portfolio,
        )

        assert decision.halted
        assert decision.quote is None


@pytest.mark.parametrize(
    "scenario",
    ["unknown", "", "invalid"],
)
def test_invalid_scenario(scenario):

    with pytest.raises(ValueError):
        SimulationConfig(scenario=scenario)


@pytest.mark.parametrize(
    "steps",
    [0, 1, -1],
)
def test_invalid_simulation_steps(steps):

    with pytest.raises(ValueError):
        SimulationConfig(steps=steps)