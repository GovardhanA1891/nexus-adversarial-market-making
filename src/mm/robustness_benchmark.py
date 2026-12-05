"""Multi-regime robustness evaluation of frozen strategies."""

import argparse
import json
import random

from pathlib import Path
from statistics import mean
from time import perf_counter

from mm.arena import ArenaConfig
from mm.fusion_benchmark import FusionArena, MODELS, LABELS


EPSILON = 1e-8

SCENARIOS = (
    "normal",
    "toxic_flow",
    "volatility_shock",
    "liquidity_drought",
    "uptrend",
    "downtrend",
    "flash_crash",
    "mixed_regimes",
)


def build_schedule(scenario, seed):

    if scenario == "normal":
        return [("normal", 1100)]

    if scenario == "mixed_regimes":

        rng = random.Random(seed + 987654)

        attacks = [
            "toxic_flow",
            "volatility_shock",
            "liquidity_drought",
            "uptrend",
            "downtrend",
            "flash_crash",
        ]

        rng.shuffle(attacks)

        return (
            [("normal", 200)]
            + [(attack, 125) for attack in attacks]
            + [("normal", 150)]
        )

    return [
        ("normal", 300),
        (scenario, 500),
        ("normal", 300),
    ]


def advance_market(arena, count):

    while count > 0:

        batch = min(count, 500)

        arena.advance(batch)

        count -= batch


def run_episode(scenario, seed):

    arena = FusionArena(
        ArenaConfig(seed=seed)
    )

    schedule = build_schedule(
        scenario,
        seed,
    )

    for attack, duration in schedule:

        arena.inject_attack(
            attack,
            duration,
        )

        advance_market(
            arena,
            duration,
        )

    before = arena.state()

    # Close every remaining position using the arena's
    # existing synthetic liquidation mechanism.
    after = arena.emergency_stop()

    final_traders = after["traders"]
    initial_traders = before["traders"]

    baseline_pnl = (
        final_traders["baseline"]["pnl"]
    )

    best_pnl = max(
        trader["pnl"]
        for trader in final_traders.values()
    )

    winner_count = sum(
        abs(trader["pnl"] - best_pnl) <= EPSILON
        for trader in final_traders.values()
    )

    results = {}

    for name in MODELS:

        pre = initial_traders[name]
        post = final_traders[name]

        pnl = post["pnl"]

        rank = 1 + sum(
            trader["pnl"] > pnl + EPSILON
            for trader in final_traders.values()
        )

        flat = (
            abs(post["inventory"]) <= EPSILON
        )

        cancelled = post["quote"] is None

        violations = post["violations"]

        if not flat:
            violations += 1

        if not cancelled:
            violations += 1

        results[name] = {
            "scenario": scenario,
            "seed": seed,
            "schedule": schedule,

            "mark_to_market_pnl": pre["pnl"],
            "pnl": pnl,

            "terminal_liquidation_cost": (
                pre["pnl"] - pnl
            ),

            "terminal_inventory_before": (
                pre["inventory"]
            ),

            "final_inventory": post["inventory"],

            "drawdown": post["max_drawdown"],

            # Exclude intentional terminal shutdown
            # from the risk-triggered halt rate.
            "halted": pre["halted"],

            "fills": pre["fills"],

            "fees": post["fees"],

            "violations": violations,

            "liquidation_pending": (
                post["liquidation_pending"]
            ),

            "flat": flat,
            "quotes_cancelled": cancelled,

            "rank": rank,

            "first_place": (
                rank == 1 and winner_count == 1
            ),

            "baseline_win": (
                pnl > baseline_pnl + EPSILON
            ),

            "baseline_delta": (
                pnl - baseline_pnl
            ),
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
        "total_pnl": sum(pnls),

        "profitability_pct": (
            100 * sum(
                pnl > EPSILON
                for pnl in pnls
            ) / count
        ),

        "first_place_pct": (
            100 * sum(
                row["first_place"]
                for row in episodes
            ) / count
        ),

        "baseline_win_pct": (
            100 * sum(
                row["baseline_win"]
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

        "zero_fill_episodes": sum(
            row["fills"] == 0
            for row in episodes
        ),

        "mean_terminal_cost": mean(
            row["terminal_liquidation_cost"]
            for row in episodes
        ),

        "mean_fees": mean(
            row["fees"]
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

        "non_flat_episodes": sum(
            not row["flat"]
            for row in episodes
        ),

        "uncancelled_quote_episodes": sum(
            not row["quotes_cancelled"]
            for row in episodes
        ),
    }


def print_table(summaries):

    print("-" * 116)

    print(
        f"{'STRATEGY':<24}"
        f"{'MEAN PNL':>11}"
        f"{'PROFIT %':>11}"
        f"{'FIRST %':>10}"
        f"{'MEAN DD':>10}"
        f"{'HALT %':>10}"
        f"{'FILLS':>10}"
        f"{'COST':>10}"
        f"{'ERRORS':>8}"
    )

    print("-" * 116)

    for row in summaries:

        print(
            f"{LABELS[row['model']]:<24}"
            f"{row['mean_pnl']:>11.2f}"
            f"{row['profitability_pct']:>11.1f}"
            f"{row['first_place_pct']:>10.1f}"
            f"{row['mean_drawdown']:>10.2f}"
            f"{row['halt_pct']:>10.1f}"
            f"{row['mean_fills']:>10.1f}"
            f"{row['mean_terminal_cost']:>10.4f}"
            f"{row['violations']:>8}"
        )

    print("-" * 116)


def rank_summaries(episodes):

    summaries = [
        summarize(name, episodes[name])
        for name in MODELS
    ]

    return sorted(
        summaries,
        key=lambda row: row["mean_pnl"],
        reverse=True,
    )


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--seeds",
        type=int,
        default=20,
    )

    parser.add_argument(
        "--seed-start",
        type=int,
        default=120000,
    )

    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=SCENARIOS,
        default=list(SCENARIOS),
    )

    parser.add_argument(
        "--output",
        default="results/robustness_final.json",
    )

    args = parser.parse_args()

    if args.seeds < 1:
        parser.error("--seeds must be positive")

    if len(set(args.scenarios)) != len(args.scenarios):
        parser.error("Duplicate scenarios")

    started = perf_counter()

    all_episodes = {
        name: []
        for name in MODELS
    }

    scenario_reports = {}

    total_episodes = (
        len(args.scenarios) * args.seeds
    )

    completed = 0

    print("=" * 80)
    print("NEXUS-MM FINAL ROBUSTNESS VALIDATION")
    print("=" * 80)

    print(f"Scenarios: {len(args.scenarios)}")
    print(f"Seeds per scenario: {args.seeds}")
    print(f"Strategies: {len(MODELS)}")
    print(f"Market episodes: {total_episodes}")
    print("Terminal liquidation: ENABLED")
    print("Strategy optimization: DISABLED")
    print("All positions closed at episode end.")

    for scenario in args.scenarios:

        episodes = {
            name: []
            for name in MODELS
        }

        scenario_index = SCENARIOS.index(
            scenario
        )

        seed_start = (
            args.seed_start
            + scenario_index * 100000
        )

        print(
            f"\nSCENARIO: {scenario.upper()}",
            flush=True,
        )

        for offset in range(args.seeds):

            seed = seed_start + offset

            result = run_episode(
                scenario,
                seed,
            )

            for name in MODELS:

                episodes[name].append(
                    result[name]
                )

                all_episodes[name].append(
                    result[name]
                )

            completed += 1

            if (
                completed % 10 == 0
                or completed == total_episodes
            ):

                elapsed = (
                    perf_counter() - started
                )

                print(
                    f"Completed "
                    f"{completed}/{total_episodes}"
                    f" | {elapsed:.2f}s",
                    flush=True,
                )

        summaries = rank_summaries(
            episodes
        )

        print_table(summaries)

        scenario_reports[scenario] = {
            "seed_start": seed_start,
            "summaries": summaries,
        }

    overall = rank_summaries(
        all_episodes
    )

    print("\nOVERALL ROBUSTNESS LEADERBOARD")

    print_table(overall)

    fusion = next(
        row
        for row in overall
        if row["model"] == "nexus_fusion"
    )

    print("\nFUSION PERFORMANCE BY SCENARIO")
    print("-" * 85)

    for scenario, report in (
        scenario_reports.items()
    ):

        rows = report["summaries"]

        rank = next(
            index
            for index, row in enumerate(rows, 1)
            if row["model"] == "nexus_fusion"
        )

        row = rows[rank - 1]

        print(
            f"{scenario:<22}"
            f" | Rank: {rank}"
            f" | PnL: {row['mean_pnl']:>+8.2f}"
            f" | Profit: "
            f"{row['profitability_pct']:>5.1f}%"
            f" | DD: {row['mean_drawdown']:>6.2f}"
        )

    print("\nFUSION HEAD-TO-HEAD")

    comparisons = {}

    for name in MODELS:

        if name == "nexus_fusion":
            continue

        deltas = []

        for left, right in zip(
            all_episodes["nexus_fusion"],
            all_episodes[name],
            strict=True,
        ):

            if (
                left["seed"] != right["seed"]
                or left["scenario"] != right["scenario"]
            ):
                raise ValueError(
                    "Unpaired benchmark episodes"
                )

            deltas.append(
                left["pnl"] - right["pnl"]
            )

        wins = sum(
            delta > EPSILON
            for delta in deltas
        )

        losses = sum(
            delta < -EPSILON
            for delta in deltas
        )

        ties = len(deltas) - wins - losses

        comparisons[name] = {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_pct": (
                100 * wins / len(deltas)
            ),
            "mean_delta": mean(deltas),
        }

        print(
            f"vs {LABELS[name]:<24}"
            f" | Wins: {wins}/{len(deltas)}"
            f" | Mean delta: {mean(deltas):>+8.2f}"
        )

    safety_checks = {
        "Zero detected violations across all models": (
            all(
                row["violations"] == 0
                for row in overall
            )
        ),

        "All terminal positions flat": (
            all(
                row["non_flat_episodes"] == 0
                for row in overall
            )
        ),

        "All terminal quotes cancelled": (
            all(
                row["uncancelled_quote_episodes"] == 0
                for row in overall
            )
        ),

        "Zero pending liquidations": (
            all(
                row["pending_liquidations"] == 0
                for row in overall
            )
        ),
    }

    diagnostics = {
        "Fusion positive mean terminal PnL": (
            fusion["mean_pnl"] > 0
        ),

        "Fusion highest overall mean PnL": (
            overall[0]["model"] == "nexus_fusion"
        ),

        "Fusion traded in every episode": (
            fusion["zero_fill_episodes"] == 0
        ),

        "Fusion profitability at least 80%": (
            fusion["profitability_pct"] >= 80
        ),

        "Fusion halt rate below 5%": (
            fusion["halt_pct"] < 5
        ),
    }

    print("\nMANDATORY SAFETY CHECKS")

    for name, passed in safety_checks.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    print("\nPERFORMANCE DIAGNOSTICS")

    for name, passed in diagnostics.items():

        status = "PASS" if passed else "FAIL"

        print(f"[{status}] {name}")

    elapsed = perf_counter() - started

    report = {
        "scenarios": args.scenarios,
        "seeds_per_scenario": args.seeds,
        "market_episodes": total_episodes,

        "market_events": (
            total_episodes * 1100
        ),

        "strategy_event_evaluations": (
            total_episodes * 1100 * len(MODELS)
        ),

        "terminal_liquidation": True,

        "terminal_liquidation_assumption": (
            "Synthetic executable BBO with sufficient "
            "depth and standard execution fees."
        ),

        "elapsed_seconds": elapsed,
        "summaries": overall,
        "scenario_reports": scenario_reports,
        "fusion_comparisons": comparisons,
        "safety_checks": safety_checks,
        "performance_diagnostics": diagnostics,
        "episodes": all_episodes,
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

    print("\n" + "=" * 80)

    print(
        "OVERALL PROFIT LEADER:",
        LABELS[overall[0]["model"]],
    )

    print(
        f"Fusion worst PnL: "
        f"{fusion['worst_pnl']:.4f}"
    )

    print(
        f"Fusion worst 5% mean PnL: "
        f"{fusion['worst_5pct_mean_pnl']:.4f}"
    )

    print(
        f"Safety checks passed: "
        f"{sum(safety_checks.values())}"
        f"/{len(safety_checks)}"
    )

    print(f"Elapsed: {elapsed:.2f}s")
    print(f"Results saved: {output}")

    return 0 if all(safety_checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())