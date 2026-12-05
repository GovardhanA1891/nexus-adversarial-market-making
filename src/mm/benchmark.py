"""Paired-seed baseline and ablation benchmarking."""

import argparse
import csv
import json
import platform
import sys

from dataclasses import asdict
from pathlib import Path
from statistics import mean, median, pstdev
from time import perf_counter

from mm.agent import AgentConfig
from mm.simulator import (
    MarketSimulator,
    SimulationConfig,
    SCENARIOS,
)


MODELS = {
    "baseline": AgentConfig(
        enable_toxicity=False,
        enable_directional_signals=False,
    ),

    "signal_adaptive": AgentConfig(
        enable_toxicity=False,
        enable_directional_signals=True,
    ),

    "toxicity_adaptive": AgentConfig(
        enable_toxicity=True,
        enable_directional_signals=False,
    ),

    "nexus_hybrid": AgentConfig(
        enable_toxicity=True,
        enable_directional_signals=True,
    ),
}


def summarize(rows):

    summaries = []

    for scenario in SCENARIOS:

        for model in MODELS:

            group = [
                row for row in rows
                if row["scenario"] == scenario
                and row["model"] == model
            ]

            if not group:
                continue

            pnl = [row["pnl"] for row in group]

            baseline_by_seed = {
                row["seed"]: row["pnl"]
                for row in rows
                if row["scenario"] == scenario
                and row["model"] == "baseline"
            }

            paired_deltas = [
                row["pnl"]
                - baseline_by_seed[row["seed"]]
                for row in group
            ]

            summaries.append({
                "scenario": scenario,
                "model": model,
                "episodes": len(group),

                "mean_pnl": mean(pnl),
                "median_pnl": median(pnl),
                "std_pnl": pstdev(pnl),
                "worst_pnl": min(pnl),
                "best_pnl": max(pnl),

                "mean_paired_delta": mean(
                    paired_deltas
                ),

                "paired_win_rate": (
                    sum(
                        delta > 0
                        for delta in paired_deltas
                    ) / len(group)
                ),

                "profitable_rate": (
                    sum(value > 0 for value in pnl)
                    / len(group)
                ),

                "mean_sharpe": mean(
                    r["sharpe"] for r in group
                ),

                "mean_drawdown": mean(
                    r["max_drawdown"] for r in group
                ),

                "worst_drawdown": max(
                    r["max_drawdown"] for r in group
                ),

                "max_inventory": max(
                    r["max_abs_inventory"]
                    for r in group
                ),

                "mean_markout": mean(
                    r["mean_markout"] for r in group
                ),

                "mean_fills": mean(
                    r["fill_count"] for r in group
                ),

                "mean_fees": mean(
                    r["total_fees"] for r in group
                ),

                "median_episode_p50_us": median(
                    r["p50_latency_us"] for r in group
                ),

                "median_episode_p95_us": median(
                    r["p95_latency_us"] for r in group
                ),

                "halt_rate": (
                    sum(r["halted"] for r in group)
                    / len(group)
                ),

                "invariant_violations": sum(
                    r["invariant_violations"]
                    for r in group
                ),
            })

    return summaries


def write_csv(path, rows):

    if not rows:
        return

    with path.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=list(rows[0].keys()),
        )

        writer.writeheader()
        writer.writerows(rows)


def run_benchmark(
    steps=5000,
    seeds=5,
    seed_start=100,
    scenarios=SCENARIOS,
    output_dir="results/development",
):

    if steps < 2 or seeds < 1:
        raise ValueError("Invalid benchmark size")

    scenarios = tuple(scenarios)

    if not scenarios or any(
        scenario not in SCENARIOS
        for scenario in scenarios
    ):
        raise ValueError("Invalid scenarios")

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    rows = []

    total = (
        len(scenarios)
        * len(MODELS)
        * seeds
    )

    completed = 0
    start = perf_counter()

    for scenario in scenarios:

        for seed in range(
            seed_start,
            seed_start + seeds,
        ):

            for model, agent_config in MODELS.items():

                config = SimulationConfig(
                    scenario=scenario,
                    steps=steps,
                    seed=seed,
                )

                result = MarketSimulator(
                    config=config,
                    agent_config=agent_config,
                ).run()

                row = asdict(result)
                row.pop("equity_curve")

                row = {
                    "model": model,
                    **row,
                }

                rows.append(row)

                completed += 1

                print(
                    f"[{completed}/{total}] "
                    f"{scenario:<14} "
                    f"{model:<18} "
                    f"seed={seed} "
                    f"PnL={result.pnl:>9.3f} "
                    f"violations="
                    f"{result.invariant_violations}",
                    flush=True,
                )

    elapsed = perf_counter() - start

    summaries = summarize(rows)

    write_csv(
        output / "episodes.csv",
        rows,
    )

    write_csv(
        output / "summary.csv",
        summaries,
    )

    metadata = {
        "python": sys.version,
        "platform": platform.platform(),
        "processor": platform.processor(),

        "steps_per_episode": steps,
        "seeds_per_scenario": seeds,
        "seed_start": seed_start,
        "seed_end": seed_start + seeds - 1,

        "scenarios": list(scenarios),
        "models": list(MODELS),

        "model_configs": {
            name: asdict(config)
            for name, config in MODELS.items()
        },

        "episodes": len(rows),
        "total_market_steps": len(rows) * steps,

        "elapsed_seconds": elapsed,

        "invariant_violations": sum(
            r["invariant_violations"]
            for r in rows
        ),
    }

    with (
        output / "metadata.json"
    ).open("w", encoding="utf-8") as file:

        json.dump(
            metadata,
            file,
            indent=2,
            allow_nan=False,
        )

    print("\nBENCHMARK SUMMARY")
    print("=" * 100)

    print(
        f"{'Scenario':<15}"
        f"{'Model':<20}"
        f"{'Mean PnL':>12}"
        f"{'vs Base':>12}"
        f"{'Drawdown':>12}"
        f"{'Halt %':>10}"
        f"{'Errors':>9}"
    )

    print("-" * 100)

    for row in summaries:

        print(
            f"{row['scenario']:<15}"
            f"{row['model']:<20}"
            f"{row['mean_pnl']:>12.2f}"
            f"{row['mean_paired_delta']:>12.2f}"
            f"{row['mean_drawdown']:>12.2f}"
            f"{100 * row['halt_rate']:>10.1f}"
            f"{row['invariant_violations']:>9}"
        )

    print("=" * 100)

    print(
        f"Total episodes: {len(rows)}"
    )

    print(
        f"Total market steps: "
        f"{len(rows) * steps:,}"
    )

    print(
        f"Invariant violations: "
        f"{metadata['invariant_violations']}"
    )

    print(
        f"Elapsed time: {elapsed:.2f} seconds"
    )

    print(
        f"Results saved to: {output.resolve()}"
    )

    return summaries


def main():

    parser = argparse.ArgumentParser(
        description="NEXUS-MM benchmark"
    )

    parser.add_argument(
        "--steps",
        type=int,
        default=5000,
    )

    parser.add_argument(
        "--seeds",
        type=int,
        default=5,
    )

    parser.add_argument(
        "--seed-start",
        type=int,
        default=100,
    )

    parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=SCENARIOS,
        default=list(SCENARIOS),
    )

    parser.add_argument(
        "--output",
        default="results/development",
    )

    args = parser.parse_args()

    run_benchmark(
        steps=args.steps,
        seeds=args.seeds,
        seed_start=args.seed_start,
        scenarios=args.scenarios,
        output_dir=args.output,
    )


if __name__ == "__main__":
    main()
