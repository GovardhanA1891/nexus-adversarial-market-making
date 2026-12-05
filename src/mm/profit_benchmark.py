"""Expected-edge strategy development benchmark."""

import argparse
import json

from pathlib import Path
from time import perf_counter

import mm.optimize as optimizer

from mm.profit_strategy import ProfitAwareStrategy


original_configure = optimizer.configure_hybrid


CANDIDATES = {

    "current": None,

    "edge_balanced": {
        "adverse_weight": 1.0,
        "inventory_weight": 0.10,
    },

    "edge_protective": {
        "adverse_weight": 2.0,
        "inventory_weight": 0.20,
    },

    "edge_profit": {
        "adverse_weight": 0.50,
        "inventory_weight": 0.10,
    },

    "edge_inventory": {
        "adverse_weight": 1.0,
        "inventory_weight": 0.50,
    },

    "edge_conservative": {
        "adverse_weight": 3.0,
        "inventory_weight": 0.30,
    },
}


def configure_candidate(arena, changes):

    if changes is None:

        original_configure(arena, {})

        return

    trader = arena._traders["nexus_hybrid"]

    agent = trader.agent

    agent._strategy = ProfitAwareStrategy(
        config=agent.config.strategy,
        fee_rate=arena.config.fee_rate,
        **changes,
    )


def smoke_test():

    print("=" * 70)
    print("NEXUS-MM EXPECTED-EDGE SMOKE TEST")
    print("=" * 70)

    optimizer.configure_hybrid = configure_candidate

    try:

        result = optimizer.run_episode(
            30000,
            CANDIDATES["edge_balanced"],
        )

    finally:

        optimizer.configure_hybrid = original_configure

    print(
        json.dumps(
            result,
            indent=4,
        )
    )

    if result["violations"] != 0:

        raise RuntimeError(
            "Smoke test detected invariant violations"
        )

    print("\nSMOKE TEST PASSED")


def run_benchmark():

    start = perf_counter()

    seeds = list(
        range(30000, 30030)
    )

    results = []

    print("=" * 70)
    print("NEXUS-MM EXPECTED-EDGE OPTIMIZATION")
    print("=" * 70)

    print(
        "Configurations:",
        len(CANDIDATES),
    )

    print(
        "Development seeds:",
        len(seeds),
    )

    print("Events per episode: 1100")
    print("Risk limits unchanged.\n")

    optimizer.configure_hybrid = configure_candidate

    try:

        for name, changes in CANDIDATES.items():

            print(
                f"\nEvaluating {name}...",
                flush=True,
            )

            result = optimizer.evaluate(
                name,
                changes,
                seeds,
            )

            results.append(result)

    finally:

        optimizer.configure_hybrid = original_configure

    current = next(
        r for r in results
        if r["name"] == "current"
    )

    ranked = sorted(
        results,
        key=lambda r: r["mean_pnl"],
        reverse=True,
    )

    optimizer.print_table(ranked)

    eligible = [

        r for r in results

        if r["violations"] == 0

        and r["mean_drawdown"]
        <= current["mean_drawdown"]

        and r["halt_pct"]
        <= current["halt_pct"]
    ]

    best = max(
        eligible,
        key=lambda r: r["mean_pnl"],
        default=None,
    )

    print("\n" + "=" * 70)
    print("OPTIMIZATION RESULT")
    print("=" * 70)

    if best is None:

        print("No eligible candidate found.")

    else:

        print(
            "Selected candidate:",
            best["name"],
        )

        print(
            "Parameters:",
            json.dumps(
                best["parameters"],
                indent=4,
            ),
        )

        improvement = (
            best["mean_pnl"]
            - current["mean_pnl"]
        )

        print(
            f"Current mean PnL: "
            f"{current['mean_pnl']:.4f}"
        )

        print(
            f"Selected mean PnL: "
            f"{best['mean_pnl']:.4f}"
        )

        print(
            f"Mean PnL improvement: "
            f"{improvement:.4f}"
        )

        print(
            f"Profitability rate: "
            f"{best['profitability_pct']:.2f}%"
        )

        print(
            f"Average drawdown: "
            f"{best['mean_drawdown']:.4f}"
        )

        print(
            f"Baseline win rate: "
            f"{best['baseline_win_pct']:.2f}%"
        )

        print(
            f"Detected violations: "
            f"{best['violations']}"
        )

        if best["name"] == "current":

            print(
                "\nCurrent strategy retained."
            )

        else:

            print(
                "\nImproved development candidate found."
            )

            print(
                "Independent holdout validation required."
            )

    output = {

        "development_seeds": seeds,

        "results": ranked,

        "selected_candidate": (
            best["name"]
            if best is not None
            else None
        ),

        "elapsed_seconds": (
            perf_counter() - start
        ),
    }

    path = Path(
        "results/expected_edge_optimization.json"
    )

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        json.dumps(
            output,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"\nSaved: {path}")

    print(
        f"Elapsed: "
        f"{output['elapsed_seconds']:.2f}s"
    )


def main():

    parser = argparse.ArgumentParser(
        description=(
            "NEXUS-MM expected-edge optimization"
        )
    )

    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run one integration smoke test",
    )

    args = parser.parse_args()

    if args.smoke:

        smoke_test()

    else:

        run_benchmark()


if __name__ == "__main__":

    main()