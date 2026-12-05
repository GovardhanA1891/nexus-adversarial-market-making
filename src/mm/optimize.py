"""Profit-oriented strategy configuration search."""

from dataclasses import replace
from statistics import mean
from time import perf_counter
import json
from pathlib import Path

from mm.arena import TradingArena, ArenaConfig
from mm.strategy import StrategyConfig, MarketMakingStrategy


CANDIDATES = {
    "current": {},

    "balanced": {
        "toxicity_multiplier": 1.25,
        "toxicity_quadratic": 1.0,
        "toxicity_size_penalty": 0.45,
        "momentum_weight": 0.25,
        "flow_weight": 0.15,
    },

    "profit_aggressive": {
        "toxicity_multiplier": 0.85,
        "toxicity_quadratic": 0.75,
        "toxicity_size_penalty": 0.30,
        "momentum_weight": 0.15,
        "flow_weight": 0.10,
    },

    "inventory_controlled": {
        "toxicity_multiplier": 1.25,
        "toxicity_quadratic": 1.0,
        "toxicity_size_penalty": 0.40,
        "momentum_weight": 0.15,
        "flow_weight": 0.10,
        "risk_aversion": 0.20,
        "inventory_size_penalty": 0.90,
    },

    "weak_directional": {
        "momentum_weight": 0.10,
        "flow_weight": 0.05,
        "toxicity_size_penalty": 0.40,
        "toxicity_multiplier": 1.25,
        "toxicity_quadratic": 1.0,
    },

    "spread_capture": {
        "arrival_sensitivity": 10.0,
        "toxicity_multiplier": 1.0,
        "toxicity_quadratic": 1.0,
        "toxicity_size_penalty": 0.35,
        "momentum_weight": 0.10,
        "flow_weight": 0.05,
    },

    "tight_quotes": {
        "arrival_sensitivity": 20.0,
        "toxicity_multiplier": 1.25,
        "toxicity_quadratic": 1.0,
        "toxicity_size_penalty": 0.35,
        "momentum_weight": 0.10,
        "flow_weight": 0.05,
    },
}


def configure_hybrid(arena, changes):
    trader = arena._traders["nexus_hybrid"]
    agent = trader.agent

    for attribute in ("strategy", "_strategy"):
        strategy = getattr(agent, attribute, None)

        if isinstance(strategy, MarketMakingStrategy):
            config = replace(strategy.config, **changes)

            setattr(
                agent,
                attribute,
                MarketMakingStrategy(config),
            )
            return

    raise RuntimeError(
        "Cannot locate the agent strategy attribute."
    )


def run_episode(seed, changes):
    arena = TradingArena(ArenaConfig(seed=seed))

    configure_hybrid(arena, changes)

    arena.advance(500)

    arena.inject_attack("toxic_flow", 500)
    arena.advance(500)

    arena.inject_attack("flash_crash", 100)
    state = arena.advance(100)

    hybrid = state["traders"]["nexus_hybrid"]
    baseline = state["traders"]["baseline"]

    return {
        "seed": seed,
        "pnl": hybrid["pnl"],
        "drawdown": hybrid["max_drawdown"],
        "halted": hybrid["halted"],
        "fills": hybrid["fills"],
        "inventory": hybrid["inventory"],
        "violations": hybrid["violations"],
        "baseline_pnl": baseline["pnl"],
        "baseline_drawdown": baseline["max_drawdown"],
    }


def evaluate(name, changes, seeds):
    rows = []

    for index, seed in enumerate(seeds, start=1):
        rows.append(run_episode(seed, changes))

        if index % 10 == 0:
            print(
                f"{name}: {index}/{len(seeds)}",
                flush=True,
            )

    count = len(rows)

    return {
        "name": name,
        "parameters": changes,
        "episodes": count,
        "mean_pnl": mean(r["pnl"] for r in rows),
        "total_pnl": sum(r["pnl"] for r in rows),
        "profitability_pct": 100 * sum(
            r["pnl"] > 0 for r in rows
        ) / count,
        "mean_drawdown": mean(
            r["drawdown"] for r in rows
        ),
        "worst_drawdown": max(
            r["drawdown"] for r in rows
        ),
        "worst_pnl": min(r["pnl"] for r in rows),
        "mean_fills": mean(r["fills"] for r in rows),
        "halt_pct": 100 * sum(
            r["halted"] for r in rows
        ) / count,
        "baseline_win_pct": 100 * sum(
            r["pnl"] > r["baseline_pnl"]
            for r in rows
        ) / count,
        "mean_baseline_pnl": mean(
            r["baseline_pnl"] for r in rows
        ),
        "violations": sum(
            r["violations"] for r in rows
        ),
        "episode_results": rows,
    }


def print_table(results):
    print("\n" + "=" * 100)

    print(
        f"{'Strategy':<23}"
        f"{'Mean PnL':>12}"
        f"{'Profit %':>12}"
        f"{'Mean DD':>12}"
        f"{'Halt %':>12}"
        f"{'Win %':>12}"
        f"{'Errors':>10}"
    )

    print("-" * 100)

    for r in results:
        print(
            f"{r['name']:<23}"
            f"{r['mean_pnl']:>12.2f}"
            f"{r['profitability_pct']:>12.1f}"
            f"{r['mean_drawdown']:>12.2f}"
            f"{r['halt_pct']:>12.1f}"
            f"{r['baseline_win_pct']:>12.1f}"
            f"{r['violations']:>10}"
        )

    print("=" * 100)


def main():
    start = perf_counter()

    # Development seeds only.
    # Previously inspected dashboard seeds are excluded.
    seeds = list(range(30000, 30030))

    results = []

    print("NEXUS-MM PROFIT OPTIMIZATION")
    print(f"Configurations: {len(CANDIDATES)}")
    print(f"Seeds per configuration: {len(seeds)}")
    print("Events per episode: 1100")
    print("Risk limits remain unchanged.\n")

    for name, changes in CANDIDATES.items():
        print(f"\nEvaluating {name}...", flush=True)

        result = evaluate(name, changes, seeds)
        results.append(result)

    current = next(
        r for r in results if r["name"] == "current"
    )

    # Reject candidates with detected violations
    # or worse average drawdown / halt frequency.
    eligible = [
        r for r in results
        if r["violations"] == 0
        and r["mean_drawdown"] <= current["mean_drawdown"]
        and r["halt_pct"] <= current["halt_pct"]
    ]

    ranked = sorted(
        results,
        key=lambda r: r["mean_pnl"],
        reverse=True,
    )

    print_table(ranked)

    best = max(
        eligible,
        key=lambda r: r["mean_pnl"],
        default=None,
    )

    if best is None:
        print("\nNo eligible candidate found.")
    else:
        print("\nBEST RISK-ELIGIBLE CANDIDATE:")
        print(best["name"])
        print(
            json.dumps(best["parameters"], indent=4)
        )

        print(
            "Mean PnL improvement:",
            round(
                best["mean_pnl"] - current["mean_pnl"],
                4,
            ),
        )

    output = {
        "development_seeds": seeds,
        "results": ranked,
        "selected_candidate": (
            best["name"] if best else None
        ),
        "elapsed_seconds": perf_counter() - start,
    }

    path = Path("results/profit_optimization.json")
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(
        json.dumps(output, indent=2),
        encoding="utf-8",
    )

    print(f"\nSaved: {path}")
    print(
        f"Elapsed: {output['elapsed_seconds']:.2f}s"
    )


if __name__ == "__main__":
    main()