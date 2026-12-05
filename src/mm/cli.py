"""Command-line interface for the NEXUS-MM engine."""

from __future__ import annotations

import argparse
import json

from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from mm.benchmark import MODELS
from mm.simulator import (
    SCENARIOS,
    MarketSimulator,
    SimulationConfig,
)


def print_banner() -> None:
    print()
    print("=" * 76)
    print("                         NEXUS-MM")
    print("          Adaptive Adversarial Market-Making Engine")
    print("                 Yubi Engineering Challenge")
    print("=" * 76)


def print_result(result, model: str) -> None:

    print()
    print("-" * 76)
    print(f"Scenario : {result.scenario}")
    print(f"Model    : {model}")
    print(f"Seed     : {result.seed}")
    print(f"Steps    : {result.steps:,}")
    print("-" * 76)

    metrics = [
        ("Net PnL", f"{result.pnl:+,.4f}"),
        ("Gross PnL", f"{result.gross_pnl:+,.4f}"),
        ("Final equity", f"{result.final_equity:,.4f}"),
        ("Episode Sharpe", f"{result.sharpe:.4f}"),
        ("Maximum drawdown", f"{result.max_drawdown:.4f}"),
        ("Maximum inventory", f"{result.max_abs_inventory:.4f}"),
        ("Final inventory", f"{result.final_inventory:.4f}"),
        ("Total fills", f"{result.fill_count:,}"),
        ("Buy fills", f"{result.buy_count:,}"),
        ("Sell fills", f"{result.sell_count:,}"),
        ("Total fees", f"{result.total_fees:.4f}"),
        ("Mean markout", f"{result.mean_markout:+.6f}"),
        ("Mean toxicity", f"{result.mean_toxicity:.4f}"),
        ("Mean latency", f"{result.mean_latency_us:.2f} us"),
        ("P50 latency", f"{result.p50_latency_us:.2f} us"),
        ("P95 latency", f"{result.p95_latency_us:.2f} us"),
        ("P99 latency", f"{result.p99_latency_us:.2f} us"),
        ("Risk halt", "YES" if result.halted else "NO"),
        ("Liquidations", str(result.liquidation_count)),
        (
            "Liquidation pending",
            "YES" if result.liquidation_pending else "NO",
        ),
        ("Invariant violations", str(result.invariant_violations)),
    ]

    for name, value in metrics:
        print(f"{name:<26} : {value:>20}")

    if result.halted:
        print(f"Halt reason                : {result.halt_reason}")

    print("-" * 76)

    if result.invariant_violations == 0:
        print("VALIDATION: No invariant violations detected.")
    else:
        print("VALIDATION: Invariant violations detected!")

    if result.liquidation_pending:
        print("WARNING: Emergency liquidation remains pending.")


def run_episode(
    scenario: str,
    model: str,
    steps: int,
    seed: int,
):
    config = SimulationConfig(
        scenario=scenario,
        steps=steps,
        seed=seed,
    )

    return MarketSimulator(
        config=config,
        agent_config=MODELS[model],
    ).run()


def result_to_dict(result, model: str) -> dict:

    data = asdict(result)

    # Keep exported results compact.
    data.pop("equity_curve", None)

    return {
        "model": model,
        **data,
    }


def print_summary(rows: list[dict]) -> None:

    print()
    print("=" * 88)
    print("SIMULATION SUMMARY")
    print("=" * 88)

    print(
        f"{'Scenario':<15}"
        f"{'Model':<20}"
        f"{'Net PnL':>12}"
        f"{'Drawdown':>12}"
        f"{'Halted':>10}"
        f"{'Errors':>9}"
    )

    print("-" * 88)

    for row in rows:

        halted = "YES" if row["halted"] else "NO"

        print(
            f"{row['scenario']:<15}"
            f"{row['model']:<20}"
            f"{row['pnl']:>+12.2f}"
            f"{row['max_drawdown']:>12.2f}"
            f"{halted:>10}"
            f"{row['invariant_violations']:>9}"
        )

    print("-" * 88)

    total_steps = sum(row["steps"] for row in rows)

    total_errors = sum(
        row["invariant_violations"]
        for row in rows
    )

    profitable = sum(
        row["pnl"] > 0
        for row in rows
    )

    pending = sum(
        row["liquidation_pending"]
        for row in rows
    )

    print(f"Episodes              : {len(rows):,}")
    print(f"Total simulated steps : {total_steps:,}")
    print(f"Profitable episodes   : {profitable}/{len(rows)}")
    print(f"Invariant violations  : {total_errors}")
    print(f"Pending liquidations  : {pending}")

    print("=" * 88)


def export_results(
    rows: list[dict],
    destination: str,
    elapsed_seconds: float,
) -> None:

    path = Path(destination)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    payload = {
        "engine": "NEXUS-MM",
        "version": "1.0.0",
        "simulation_only": True,
        "episodes": len(rows),
        "elapsed_seconds": elapsed_seconds,
        "results": rows,
    }

    with path.open(
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            payload,
            file,
            indent=2,
            allow_nan=False,
        )

    print(f"\nResults exported to: {path}")


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="nexus-mm",
        description=(
            "Adaptive adversarial market-making "
            "simulation and evaluation engine."
        ),
    )

    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default="adversarial",
        help="Market scenario (default: adversarial).",
    )

    parser.add_argument(
        "--model",
        choices=tuple(MODELS),
        default="nexus_hybrid",
        help="Market-making model.",
    )

    parser.add_argument(
        "--steps",
        type=int,
        default=5000,
        help="Simulation steps per episode.",
    )

    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed.",
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="Run all seven market scenarios.",
    )

    parser.add_argument(
        "--compare",
        action="store_true",
        help="Compare all four market-making models.",
    )

    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run all seven scenarios with all four models.",
    )

    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Optional JSON result export path.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.steps < 2:
        parser.error("--steps must be at least 2")

    print_banner()

    print("Mode: Synthetic market simulation")
    print("No real orders are submitted.")

    scenarios = (
        SCENARIOS
        if args.all or args.demo
        else (args.scenario,)
    )

    models = (
        tuple(MODELS)
        if args.compare or args.demo
        else (args.model,)
    )

    rows = []

    started = perf_counter()

    for scenario in scenarios:

        for model in models:

            result = run_episode(
                scenario=scenario,
                model=model,
                steps=args.steps,
                seed=args.seed,
            )

            rows.append(
                result_to_dict(result, model)
            )

            if len(scenarios) * len(models) == 1:

                print_result(result, model)

            else:

                print(
                    f"[{len(rows):02d}/"
                    f"{len(scenarios) * len(models):02d}] "
                    f"{scenario:<15} "
                    f"{model:<20} "
                    f"PnL={result.pnl:+.2f}"
                )

    elapsed_seconds = perf_counter() - started

    print_summary(rows)

    print(
        f"Elapsed time: {elapsed_seconds:.2f} seconds"
    )

    if args.output:

        export_results(
            rows,
            args.output,
            elapsed_seconds,
        )

    print()
    print(
        "Disclaimer: Synthetic simulation results "
        "do not guarantee real-world profitability."
    )

    has_violations = any(
        row["invariant_violations"] > 0
        for row in rows
    )

    has_pending_liquidation = any(
        row["liquidation_pending"]
        for row in rows
    )

    return 1 if (
        has_violations or has_pending_liquidation
    ) else 0


if __name__ == "__main__":
    raise SystemExit(main())