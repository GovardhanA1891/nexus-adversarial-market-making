"""Fair competitive evaluation of all seven strategies."""

import argparse
import json

from pathlib import Path
from statistics import mean, median
from time import perf_counter

from mm.arena import ArenaTrader, ArenaConfig
from mm.adaptive_benchmark import EvaluationArena
from mm.adaptive_v2 import AdaptiveV2Strategy


class AdaptiveV2Trader(ArenaTrader):

    def __init__(self, config):

        super().__init__("nexus_hybrid", config)

        self.name = "nexus_adaptive_v2"

        self.agent._strategy = AdaptiveV2Strategy(
            config=self.agent_config.strategy,
            fee_rate=config.fee_rate,
            arrival_decay=config.fill_sensitivity,
        )


class CompetitiveArena(EvaluationArena):

    def reset(self, seed=None):

        with self._lock:

            super().reset(seed)

            self._traders["nexus_adaptive_v2"] = (
                AdaptiveV2Trader(self.config)
            )

            return self.state()


MODELS = (
    "baseline",
    "signal_adaptive",
    "toxicity_adaptive",
    "nexus_hybrid",
    "nexus_edge",
    "nexus_adaptive",
    "nexus_adaptive_v2",
)


LABELS = {
    "baseline": "Classic Baseline",
    "signal_adaptive": "Signal Adaptive",
    "toxicity_adaptive": "Toxicity Adaptive",
    "nexus_hybrid": "NEXUS Hybrid",
    "nexus_edge": "NEXUS Edge",
    "nexus_adaptive": "NEXUS Adaptive V1",
    "nexus_adaptive_v2": "NEXUS Adaptive V2",
}


EPSILON = 1e-8


def run_episode(seed):

    arena = CompetitiveArena(
        ArenaConfig(seed=seed)
    )

    arena.advance(500)

    arena.inject_attack("toxic_flow", 500)
    arena.advance(500)

    arena.inject_attack("flash_crash", 100)

    state = arena.advance(100)

    traders = state["traders"]

    baseline_pnl = traders["baseline"]["pnl"]

    best_pnl = max(
        trader["pnl"]
        for trader in traders.values()
    )

    winner_count = sum(
        abs(trader["pnl"] - best_pnl) <= EPSILON
        for trader in traders.values()
    )

    results = {}

    for name in MODELS:

        trader = traders[name]

        pnl = trader["pnl"]

        rank = 1 + sum(
            other["pnl"] > pnl + EPSILON
            for other in traders.values()
        )

        results[name] = {
            "seed": seed,
            "pnl": pnl,
            "drawdown": trader["max_drawdown"],
            "halted": trader["halted"],
            "fills": trader["fills"],
            "inventory": trader["inventory"],
            "violations": trader["violations"],
            "liquidation_pending": (
                trader["liquidation_pending"]
            ),
            "rank": rank,
            "first_place": (
                rank == 1 and winner_count == 1
            ),
            "tied_first": (
                rank == 1 and winner_count > 1
            ),
            "baseline_win": (
                pnl > baseline_pnl + EPSILON
            ),
            "baseline_tie": (
                abs(pnl - baseline_pnl) <= EPSILON
            ),
            "baseline_delta": pnl - baseline_pnl,
        }

    return results


def summarize(name, episodes):

    count = len(episodes)

    pnls = sorted(
        row["pnl"] for row in episodes
    )

    tail_count = max(
        1,
        int(count * 0.05),
    )

    return {
        "model": name,
        "episodes": count,

        "mean_pnl": mean(pnls),
        "median_pnl": median(pnls),
        "total_pnl": sum(pnls),

        "profitability_pct": (
            100 * sum(
                pnl > EPSILON
                for pnl in pnls
            ) / count
        ),

        "baseline_win_pct": (
            100 * sum(
                row["baseline_win"]
                for row in episodes
            ) / count
        ),

        "baseline_tie_pct": (
            100 * sum(
                row["baseline_tie"]
                for row in episodes
            ) / count
        ),

        "mean_baseline_delta": mean(
            row["baseline_delta"]
            for row in episodes
        ),

        "first_place_pct": (
            100 * sum(
                row["first_place"]
                for row in episodes
            ) / count
        ),

        "tied_first_pct": (
            100 * sum(
                row["tied_first"]
                for row in episodes
            ) / count
        ),

        "mean_rank": mean(
            row["rank"]
            for row in episodes
        ),

        "mean_drawdown": mean(
            row["drawdown"]
            for row in episodes
        ),

        "worst_drawdown": max(
            row["drawdown"]
            for row in episodes
        ),

        "worst_pnl": min(pnls),

        "worst_5pct_mean_pnl": mean(
            pnls[:tail_count]
        ),

        "halt_pct": (
            100 * sum(
                row["halted"]
                for row in episodes
            ) / count
        ),

        "mean_fills": mean(
            row["fills"]
            for row in episodes
        ),

        "violations": sum(
            row["violations"]
            for row in episodes
        ),

        "pending_liquidations": sum(
            row["liquidation_pending"]
            for row in episodes
        ),
    }


def print_table(summaries):

    print("\n" + "=" * 116)

    print(
        f"{'STRATEGY':<22}"
        f"{'MEAN PNL':>11}"
        f"{'PROFIT %':>11}"
        f"{'BASE WIN %':>12}"
        f"{'FIRST %':>10}"
        f"{'AVG RANK':>10}"
        f"{'MEAN DD':>10}"
        f"{'HALT %':>10}"
        f"{'ERRORS':>8}"
    )

    print("-" * 116)

    for row in summaries:

        name = LABELS[row["model"]]

        baseline_win = (
            "-"
            if row["model"] == "baseline"
            else f"{row['baseline_win_pct']:.1f}"
        )

        print(
            f"{name:<22}"
            f"{row['mean_pnl']:>11.2f}"
            f"{row['profitability_pct']:>11.1f}"
            f"{baseline_win:>12}"
            f"{row['first_place_pct']:>10.1f}"
            f"{row['mean_rank']:>10.2f}"
            f"{row['mean_drawdown']:>10.2f}"
            f"{row['halt_pct']:>10.1f}"
            f"{row['violations']:>8}"
        )

    print("=" * 116)


def print_tail_risk(summaries):

    print("\nTAIL RISK ANALYSIS")
    print("-" * 80)

    print(
        f"{'STRATEGY':<22}"
        f"{'MEDIAN PNL':>14}"
        f"{'WORST PNL':>14}"
        f"{'WORST 5%':>14}"
        f"{'MAX DD':>14}"
    )

    for row in summaries:

        print(
            f"{LABELS[row['model']]:<22}"
            f"{row['median_pnl']:>14.2f}"
            f"{row['worst_pnl']:>14.2f}"
            f"{row['worst_5pct_mean_pnl']:>14.2f}"
            f"{row['worst_drawdown']:>14.2f}"
        )

    print("-" * 80)


def head_to_head(episodes):

    candidate = episodes["nexus_adaptive_v2"]

    comparisons = {}

    print("\nNEXUS V2 HEAD-TO-HEAD RESULTS")
    print("-" * 72)

    for name in MODELS:

        if name == "nexus_adaptive_v2":
            continue

        opponent = episodes[name]

        deltas = [
            left["pnl"] - right["pnl"]
            for left, right in zip(
                candidate,
                opponent,
            )
        ]

        wins = sum(
            delta > EPSILON
            for delta in deltas
        )

        losses = sum(
            delta < -EPSILON
            for delta in deltas
        )

        ties = len(deltas) - wins - losses

        result = {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_pct": 100 * wins / len(deltas),
            "mean_pnl_delta": mean(deltas),
        }

        comparisons[name] = result

        print(
            f"vs {LABELS[name]:<20}"
            f" | Wins: {wins:>4}"
            f" | Losses: {losses:>4}"
            f" | Ties: {ties:>3}"
            f" | Win: {result['win_pct']:>5.1f}%"
        )

    return comparisons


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
        default=80000,
    )

    parser.add_argument(
        "--output",
        default="results/competitive_development.json",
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

    print("=" * 72)
    print("NEXUS V2 COMPETITIVE BENCHMARK")
    print("=" * 72)

    print(f"Seeds: {len(seeds)}")
    print(f"Seed range: {seeds[0]} - {seeds[-1]}")
    print(f"Strategies: {len(MODELS)}")
    print("Events per episode: 1100")
    print("Market: Normal -> Toxic Flow -> Flash Crash")
    print("Identical market events for all strategies.")
    print("=" * 72)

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

    print_tail_risk(summaries)

    comparisons = head_to_head(episodes)

    by_name = {
        row["model"]: row
        for row in summaries
    }

    v1 = by_name["nexus_adaptive"]
    v2 = by_name["nexus_adaptive_v2"]

    checks = {
        "Profitability at least 80%": (
            v2["profitability_pct"] >= 80
        ),

        "Classic Baseline win rate at least 90%": (
            v2["baseline_win_pct"] >= 90
        ),

        "First-place rate at least 80%": (
            v2["first_place_pct"] >= 80
        ),

        "Higher mean PnL than V1": (
            v2["mean_pnl"] > v1["mean_pnl"]
        ),

        "Highest mean PnL among all models": (
            v2["mean_pnl"] > max(
                row["mean_pnl"]
                for row in summaries
                if row["model"] != "nexus_adaptive_v2"
            )
        ),

        "Higher profitability than V1": (
            v2["profitability_pct"]
            > v1["profitability_pct"]
        ),

        "Higher baseline win rate than V1": (
            v2["baseline_win_pct"]
            > v1["baseline_win_pct"]
        ),

        "Mean drawdown below 8": (
            v2["mean_drawdown"] < 8
        ),

        "Halt rate below 5%": (
            v2["halt_pct"] < 5
        ),

        "Tail risk no worse than V1": (
            v2["worst_5pct_mean_pnl"]
            >= v1["worst_5pct_mean_pnl"]
        ),

        "Zero detected violations": (
            v2["violations"] == 0
        ),

        "Zero pending liquidations": (
            v2["pending_liquidations"] == 0
        ),
    }

    print("\nACCEPTANCE CHECKS")
    print("-" * 72)

    for name, passed in checks.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    print(
        f"\nAcceptance checks: "
        f"{sum(checks.values())}/{len(checks)}"
    )

    if all(checks.values()):

        print(
            "DECISION: V2 qualifies for "
            "independent holdout testing."
        )

    else:

        print(
            "DECISION: V2 has not met all targets. "
            "Review trade-offs before adoption."
        )

    elapsed = perf_counter() - start

    report = {
        "seeds": seeds,
        "events_per_episode": 1100,

        "market_events": (
            len(seeds) * 1100
        ),

        "strategy_event_evaluations": (
            len(seeds) * 1100 * len(MODELS)
        ),

        "elapsed_seconds": elapsed,
        "summaries": summaries,
        "head_to_head": comparisons,
        "acceptance_checks": checks,
        "all_targets_met": all(checks.values()),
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