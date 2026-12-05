"""Paired evaluation of Hybrid, Edge and Adaptive strategies."""

import argparse
import json

from pathlib import Path
from statistics import mean
from time import perf_counter

from mm.edge_arena import TradingArena, ArenaConfig
from mm.arena import ArenaTrader
from mm.adaptive_strategy import AdaptiveStrategy


class AdaptiveTrader(ArenaTrader):

    def __init__(self, config):
        super().__init__("nexus_hybrid", config)

        self.name = "nexus_adaptive"

        self.agent._strategy = AdaptiveStrategy(
            config=self.agent_config.strategy,
            fee_rate=config.fee_rate,
            arrival_decay=config.fill_sensitivity,
        )


class EvaluationArena(TradingArena):

    def reset(self, seed=None):
        with self._lock:
            super().reset(seed)

            self._traders["nexus_adaptive"] = (
                AdaptiveTrader(self.config)
            )

            return self.state()


MODELS = (
    "baseline",
    "signal_adaptive",
    "toxicity_adaptive",
    "nexus_hybrid",
    "nexus_edge",
    "nexus_adaptive",
)


def run_episode(seed):
    arena = EvaluationArena(
        ArenaConfig(seed=seed)
    )

    arena.advance(500)

    arena.inject_attack("toxic_flow", 500)
    arena.advance(500)

    arena.inject_attack("flash_crash", 100)

    state = arena.advance(100)

    results = {}

    for name in MODELS:
        trader = state["traders"][name]

        results[name] = {
            "seed": seed,
            "pnl": trader["pnl"],
            "drawdown": trader["max_drawdown"],
            "halted": trader["halted"],
            "fills": trader["fills"],
            "inventory": trader["inventory"],
            "violations": trader["violations"],
            "liquidation_pending": (
                trader["liquidation_pending"]
            ),
        }

    return results


def summarize(name, episodes):

    count = len(episodes)

    return {
        "model": name,
        "episodes": count,
        "mean_pnl": mean(
            row["pnl"] for row in episodes
        ),
        "total_pnl": sum(
            row["pnl"] for row in episodes
        ),
        "profitability_pct": (
            100 * sum(
                row["pnl"] > 0
                for row in episodes
            ) / count
        ),
        "mean_drawdown": mean(
            row["drawdown"] for row in episodes
        ),
        "worst_drawdown": max(
            row["drawdown"] for row in episodes
        ),
        "worst_pnl": min(
            row["pnl"] for row in episodes
        ),
        "halt_pct": (
            100 * sum(
                row["halted"] for row in episodes
            ) / count
        ),
        "mean_fills": mean(
            row["fills"] for row in episodes
        ),
        "violations": sum(
            row["violations"] for row in episodes
        ),
        "pending_liquidations": sum(
            row["liquidation_pending"]
            for row in episodes
        ),
    }


def print_table(summaries):

    print("\n" + "=" * 105)

    print(
        f"{'STRATEGY':<22}"
        f"{'MEAN PNL':>12}"
        f"{'PROFIT %':>12}"
        f"{'MEAN DD':>12}"
        f"{'HALT %':>12}"
        f"{'FILLS':>12}"
        f"{'ERRORS':>12}"
    )

    print("-" * 105)

    for row in summaries:

        print(
            f"{row['model']:<22}"
            f"{row['mean_pnl']:>12.2f}"
            f"{row['profitability_pct']:>12.1f}"
            f"{row['mean_drawdown']:>12.2f}"
            f"{row['halt_pct']:>12.1f}"
            f"{row['mean_fills']:>12.1f}"
            f"{row['violations']:>12}"
        )

    print("=" * 105)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--seeds",
        type=int,
        default=100,
    )

    parser.add_argument(
        "--seed-start",
        type=int,
        default=60000,
    )

    parser.add_argument(
        "--output",
        default="results/adaptive_development.json",
    )

    args = parser.parse_args()

    if args.seeds < 1:
        parser.error("--seeds must be positive")

    seeds = list(range(
        args.seed_start,
        args.seed_start + args.seeds,
    ))

    episodes = {
        name: []
        for name in MODELS
    }

    start = perf_counter()

    print("=" * 64)
    print("NEXUS ADAPTIVE STRATEGY EVALUATION")
    print("=" * 64)

    print(f"Seeds: {args.seeds}")
    print(f"Seed range: {seeds[0]} - {seeds[-1]}")
    print(f"Strategies: {len(MODELS)}")
    print("Events per episode: 1100")
    print("Market: Normal -> Toxic Flow -> Flash Crash")
    print("All strategies receive identical market events.")
    print("=" * 64)

    for index, seed in enumerate(seeds, 1):

        result = run_episode(seed)

        for name in MODELS:
            episodes[name].append(result[name])

        if index % 10 == 0 or index == len(seeds):

            elapsed = perf_counter() - start

            print(
                f"Completed {index}/{len(seeds)}"
                f" | Elapsed: {elapsed:.2f}s",
                flush=True,
            )

    summaries = [
        summarize(name, episodes[name])
        for name in MODELS
    ]

    summaries.sort(
        key=lambda row: row["mean_pnl"],
        reverse=True,
    )

    print_table(summaries)

    by_name = {
        row["model"]: row
        for row in summaries
    }

    adaptive = by_name["nexus_adaptive"]
    edge = by_name["nexus_edge"]
    hybrid = by_name["nexus_hybrid"]

    print("\nADAPTIVE VS EDGE")
    print("-" * 64)

    print(
        "Mean PnL improvement: "
        f"{adaptive['mean_pnl'] - edge['mean_pnl']:+.4f}"
    )

    print(
        "Profitability improvement: "
        f"{adaptive['profitability_pct'] - edge['profitability_pct']:+.2f}"
        " percentage points"
    )

    print(
        "Mean drawdown reduction: "
        f"{edge['mean_drawdown'] - adaptive['mean_drawdown']:+.4f}"
    )

    print(
        "Halt rate reduction: "
        f"{edge['halt_pct'] - adaptive['halt_pct']:+.2f}"
        " percentage points"
    )

    print("\nACCEPTANCE CHECKS")
    print("-" * 64)

    checks = {
        "Higher mean profit than Edge": (
            adaptive["mean_pnl"] > edge["mean_pnl"]
        ),
        "Higher profitability than Edge": (
            adaptive["profitability_pct"]
            > edge["profitability_pct"]
        ),
        "Profitability at least 70%": (
            adaptive["profitability_pct"] >= 70
        ),
        "Mean drawdown below 12": (
            adaptive["mean_drawdown"] < 12
        ),
        "Halt rate below 10%": (
            adaptive["halt_pct"] < 10
        ),
        "Lower halt rate than Edge": (
            adaptive["halt_pct"] < edge["halt_pct"]
        ),
        "Higher mean profit than Hybrid": (
            adaptive["mean_pnl"] > hybrid["mean_pnl"]
        ),
        "Zero detected violations": (
            adaptive["violations"] == 0
        ),
        "Zero pending liquidations": (
            adaptive["pending_liquidations"] == 0
        ),
    }

    for name, passed in checks.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    passed_count = sum(checks.values())

    print(
        f"\nAcceptance checks: "
        f"{passed_count}/{len(checks)}"
    )

    accepted = all(checks.values())

    if accepted:
        print(
            "DECISION: Candidate qualifies "
            "for independent holdout testing."
        )
    else:
        print(
            "DECISION: Keep existing strategies. "
            "Candidate has not met all targets."
        )

    elapsed = perf_counter() - start

    report = {
        "seeds": seeds,
        "events_per_episode": 1100,
        "market_events": len(seeds) * 1100,
        "strategy_event_evaluations": (
            len(seeds) * 1100 * len(MODELS)
        ),
        "elapsed_seconds": elapsed,
        "summaries": summaries,
        "acceptance_checks": checks,
        "qualified_for_holdout": accepted,
        "episodes": episodes,
    }

    output = Path(args.output)

    output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output.write_text(
        json.dumps(
            report,
            indent=2,
            allow_nan=False,
        ),
        encoding="utf-8",
    )

    print(f"\nElapsed: {elapsed:.2f}s")
    print(f"Results saved: {output}")


if __name__ == "__main__":
    main()