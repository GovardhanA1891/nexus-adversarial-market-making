"""Eight-strategy profit-first competitive benchmark."""

import argparse
import json

from pathlib import Path
from time import perf_counter

from mm.arena import ArenaTrader, ArenaConfig
from mm.fusion_strategy import FusionStrategy
from mm import competitive_benchmark as benchmark


class FusionTrader(ArenaTrader):

    def __init__(self, config):

        super().__init__("nexus_hybrid", config)

        self.name = "nexus_fusion"

        self.agent._strategy = FusionStrategy(
            config=self.agent_config.strategy,
            fee_rate=config.fee_rate,
            arrival_decay=config.fill_sensitivity,
            profit_aggression=1.0,
        )


class FusionArena(benchmark.CompetitiveArena):

    def reset(self, seed=None):

        with self._lock:

            super().reset(seed)

            self._traders["nexus_fusion"] = (
                FusionTrader(self.config)
            )

            return self.state()


MODELS = (
    *benchmark.MODELS,
    "nexus_fusion",
)

LABELS = {
    **benchmark.LABELS,
    "nexus_fusion": "NEXUS Fusion",
}

EPSILON = 1e-8


def run_episode(seed):

    arena = FusionArena(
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


def print_leaderboard(summaries):

    print("\n" + "=" * 120)

    print(
        f"{'STRATEGY':<24}"
        f"{'MEAN PNL':>11}"
        f"{'TOTAL PNL':>13}"
        f"{'PROFIT %':>11}"
        f"{'FIRST %':>10}"
        f"{'AVG RANK':>10}"
        f"{'MEAN DD':>10}"
        f"{'HALT %':>10}"
        f"{'ERRORS':>8}"
    )

    print("-" * 120)

    for row in summaries:

        print(
            f"{LABELS[row['model']]:<24}"
            f"{row['mean_pnl']:>11.2f}"
            f"{row['total_pnl']:>13.2f}"
            f"{row['profitability_pct']:>11.1f}"
            f"{row['first_place_pct']:>10.1f}"
            f"{row['mean_rank']:>10.2f}"
            f"{row['mean_drawdown']:>10.2f}"
            f"{row['halt_pct']:>10.1f}"
            f"{row['violations']:>8}"
        )

    print("=" * 120)


def compare_models(episodes):

    fusion = episodes["nexus_fusion"]

    comparisons = {}

    print("\nFUSION VS ALL COMPETING STRATEGIES")
    print("-" * 90)

    for name in MODELS:

        if name == "nexus_fusion":
            continue

        opponent = episodes[name]

        wins = 0
        losses = 0
        ties = 0

        profit_comparisons = 0
        profit_wins = 0

        loss_comparisons = 0
        smaller_losses = 0

        loss_to_profit = 0
        missed_opportunities = 0

        deltas = []

        for left, right in zip(
            fusion,
            opponent,
            strict=True,
        ):

            if left["seed"] != right["seed"]:
                raise ValueError("Unpaired market seeds")

            a = left["pnl"]
            b = right["pnl"]

            delta = a - b

            deltas.append(delta)

            if delta > EPSILON:
                wins += 1

            elif delta < -EPSILON:
                losses += 1

            else:
                ties += 1

            if a > EPSILON and b > EPSILON:

                profit_comparisons += 1

                if delta > EPSILON:
                    profit_wins += 1

            if a < -EPSILON and b < -EPSILON:

                loss_comparisons += 1

                if delta > EPSILON:
                    smaller_losses += 1

            if a > EPSILON and b < -EPSILON:
                loss_to_profit += 1

            if a < -EPSILON and b > EPSILON:
                missed_opportunities += 1

        count = len(deltas)

        result = {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_pct": 100 * wins / count,
            "mean_profit_advantage": (
                sum(deltas) / count
            ),
            "profit_comparisons": profit_comparisons,
            "higher_profit_count": profit_wins,
            "higher_profit_pct": (
                100 * profit_wins / profit_comparisons
                if profit_comparisons
                else None
            ),
            "loss_comparisons": loss_comparisons,
            "smaller_loss_count": smaller_losses,
            "smaller_loss_pct": (
                100 * smaller_losses / loss_comparisons
                if loss_comparisons
                else None
            ),
            "loss_to_profit": loss_to_profit,
            "missed_opportunities": missed_opportunities,
        }

        comparisons[name] = result

        print(
            f"vs {LABELS[name]:<23}"
            f" | Win: {result['win_pct']:>5.1f}%"
            f" | Mean advantage: "
            f"{result['mean_profit_advantage']:>+8.2f}"
            f" | W/L/T: {wins}/{losses}/{ties}"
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
        default=100000,
    )

    parser.add_argument(
        "--output",
        default="results/fusion_development.json",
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
    print("NEXUS FUSION - MAXIMUM PROFIT COMPETITION")
    print("=" * 72)

    print(f"Seeds: {len(seeds)}")
    print(f"Seed range: {seeds[0]} - {seeds[-1]}")
    print(f"Strategies: {len(MODELS)}")
    print("Events per episode: 1100")
    print("Market: Normal -> Toxic Flow -> Flash Crash")
    print("Primary objective: Maximum mean net PnL")
    print("All strategies receive identical market events.")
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
        benchmark.summarize(
            name,
            episodes[name],
        )
        for name in MODELS
    ]

    summaries.sort(
        key=lambda row: row["mean_pnl"],
        reverse=True,
    )

    print_leaderboard(summaries)

    comparisons = compare_models(episodes)

    print("\nTAIL RISK")
    print("-" * 78)

    for row in summaries:

        print(
            f"{LABELS[row['model']]:<24}"
            f" | Worst PnL: {row['worst_pnl']:>8.2f}"
            f" | Worst 5%: "
            f"{row['worst_5pct_mean_pnl']:>8.2f}"
            f" | Max DD: {row['worst_drawdown']:>8.2f}"
        )

    by_name = {
        row["model"]: row
        for row in summaries
    }

    fusion = by_name["nexus_fusion"]
    v2 = by_name["nexus_adaptive_v2"]

    checks = {
        "Highest mean profit among all models": (
            fusion["mean_pnl"] > max(
                row["mean_pnl"]
                for row in summaries
                if row["model"] != "nexus_fusion"
            )
        ),

        "Higher mean profit than V2": (
            fusion["mean_pnl"] > v2["mean_pnl"]
        ),

        "Zero detected violations": (
            fusion["violations"] == 0
        ),

        "Zero pending liquidations": (
            fusion["pending_liquidations"] == 0
        ),
    }

    diagnostics = {
        "Higher first-place rate than V2": (
            fusion["first_place_pct"]
            > v2["first_place_pct"]
        ),

        "Profitability at least 80%": (
            fusion["profitability_pct"] >= 80
        ),

        "Mean drawdown below 8": (
            fusion["mean_drawdown"] < 8
        ),

        "Halt rate below 5%": (
            fusion["halt_pct"] < 5
        ),

        "Majority wins against every opponent": (
            all(
                row["win_pct"] > 50
                for row in comparisons.values()
            )
        ),
    }

    print("\nPRIMARY ACCEPTANCE CHECKS")
    print("-" * 72)

    for name, passed in checks.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    print("\nSECONDARY PERFORMANCE DIAGNOSTICS")
    print("-" * 72)

    for name, passed in diagnostics.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    eligible = [
        row
        for row in summaries
        if row["violations"] == 0
        and row["pending_liquidations"] == 0
    ]

    winner = eligible[0] if eligible else None

    print("\n" + "=" * 72)

    if winner is not None:

        print(
            "PROFIT LEADER:",
            LABELS[winner["model"]],
        )

        print(
            f"Mean PnL: "
            f"{winner['mean_pnl']:.4f}"
        )

        print(
            f"Total PnL: "
            f"{winner['total_pnl']:.4f}"
        )

    else:

        print("No eligible strategy.")

    if all(checks.values()):

        print(
            "DECISION: Fusion qualifies for "
            "independent holdout testing."
        )

    else:

        print(
            "DECISION: Fusion has not met "
            "primary acceptance criteria."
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
        "fusion_comparisons": comparisons,
        "acceptance_checks": checks,
        "secondary_diagnostics": diagnostics,

        "qualified_for_holdout": (
            all(checks.values())
        ),

        "profit_leader": (
            winner["model"]
            if winner is not None
            else None
        ),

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