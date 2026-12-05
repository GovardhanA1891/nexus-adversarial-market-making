# Problem 3 – Adversarial Market-Making Agent

**Project:** NEXUS-MM — Adversarial Market-Making & Adaptive Risk Engine

**Candidate Name:** Attada Govardhan

**Institution & Roll Identifier:** Vellore Institute of Technology (VIT) – Andhra Pradesh | 23BCE7392

**Degree:** B.Tech CSE (AI & ML), 2027

**GitHub Repository Link:** https://github.com/GovardhanA1891/nexus-adversarial-market-making

**Target Commit Hash:** ef90b19 (engineering revision; final frozen submission SHA supplied to the coordinator)

## 1. Problem Definition

Market makers earn spreads by continuously quoting buy and sell prices. Informed counterparties exploit stale quotes, inventory exposure, and delayed responses to changing market conditions. NEXUS-MM addresses these challenges through adaptive quoting, online toxicity estimation, inventory management, and independent execution safeguards.

The objective is sustainable simulated profitability under adversarial conditions.

## 2. Solution Approach with Use Case

1. Initialize a deterministic market and independent strategy portfolios.
2. Extract microprice, order-flow imbalance, momentum, and volatility.
3. Estimate toxicity from signed trade flow, volatility shocks, and matured fee-adjusted markouts.
4. Generate inventory-aware quotes and optimize expected trading utility.
5. Validate prices, quantities, exposure, and drawdown before execution.
6. Update portfolios, compare strategies, and liquidate when safety thresholds trigger.

Eight strategies compete against identical synthetic market events. NEXUS Fusion combines regime-aware protection with constrained expected-profit optimization.

## 3. User Interface Design

A browser-based dashboard provides an eight-strategy leaderboard, market visualization, equity curves, inventory monitoring, toxicity indicators, decision explanations, and execution history.

Users can inject toxic flow, volatility shocks, liquidity droughts, directional trends, and flash crashes. Deterministic resets, experiment export, and emergency liquidation support reproducible demonstrations.

## 4. System Architecture & Technical Approach

Pipeline: Market Generator → Order Book → Signal Engine → Toxicity Detector → Strategy → Risk Manager → Execution Engine → Portfolio and Metrics.

The reservation price adapts the Avellaneda–Stoikov framework:

r = fair_price + signal_shift − inventory × risk_aversion × volatility² × horizon.

The base half-spread combines inventory risk and logarithmic arrival sensitivity.

Fusion evaluates candidate quote distances and quantities using:

Expected utility = fill_probability × (spread revenue − fees − adverse-selection cost − inventory penalty).

Fill probability is approximated using exponential distance decay. Fast/slow volatility estimates, asymmetric risk smoothing, and recovery hysteresis govern adaptive operating modes.

Python dataclasses, bounded deques, Decimal accounting, and reentrant locks provide modularity, bounded history retention, accounting precision, and synchronized state transitions. Runtime dependencies are standard-library only.

## 5. Invariants, Concurrency & Edge Conditions

Independent risk validation enforces uncrossed passive quotes, maximum absolute inventory of 10, order quantity of 1, order notional of 500, and valid tick increments.

Atomic execution updates prevent stale-order fills and excess partial fills. Monotonic timestamps and delayed markouts prevent premature observations.

Emergency stops cancel quotes and liquidate simulated positions. The drawdown threshold of 25 triggers protection but cannot guarantee a maximum loss during discontinuous price movements.

214 automated tests cover numerical validation, zero liquidity, invalid inputs, concurrency, deterministic replay, adversarial scenarios, liquidation, and repeated emergency stops.

## 6. Empirical Benchmarks & Performance Metrics

Environment: AMD Ryzen 7 5800H, 15.34 GB reported RAM, Windows, Python 3.13.14, and Docker Linux.

Initial simulated capital: 10,000; initial price: 100; execution fee: 0.01%; markout horizon: five events.

Independent holdout: 500 seeds (110000–110499), eight strategies, 550,000 market events, and 4.4 million strategy-event evaluations.

| Metric | Fusion | Baseline |
|---|---:|---:|
| Mean PnL | +5.20 | −7.67 |
| Profitable episodes | 98.0% | 33.4% |
| Mean maximum drawdown | 1.82 | 21.38 |
| Halt rate | 0% | 36.8% |

Fusion achieved the highest aggregate holdout PnL (+2599.10), winning 74% of paired baseline comparisons.

Separate eight-scenario robustness testing produced 143/160 profitable Fusion episodes, mean terminal PnL +8.82, and mean maximum drawdown 3.58. Hybrid achieved higher mean profit (+15.59).

Both evaluations recorded zero detected invariant violations. Robustness testing closed all terminal positions.

Windows: 214 tests passed in 14.49 seconds.
Docker: 214 tests passed in 16.06 seconds.

## 7. Trade-Off Analysis & Scalability Limits

Fusion sacrifices some peak profitability for lower exposure and consistent performance. Synthetic fills omit realistic queue positioning and market impact; live exchange integration remains unverified.

At 10× scale, candidate optimization, Decimal arithmetic, serialized arena processing, and dashboard serialization are expected bottlenecks.

Proposed remediation: parallel independent episodes, profiled native optimization, fixed-point accounting, and incremental state transmission.

## 8. AI Assistance Audit Log

ChatGPT was used for implementation, debugging, testing, and documentation. Claude was consulted during preliminary exploration; its proposed implementation was not adopted.

An earlier AI-generated halt mechanism cancelled quotes without closing inventory. A regime-shift experiment recorded drawdown of 53.99 despite a halt threshold of 25.

Diagnosis identified residual directional exposure after cancellation. The fix introduced atomic cancellation and liquidation at the next observable market snapshot, followed by regression and concurrency tests.

The corrected experiment reduced drawdown to approximately 25.70 and eliminated residual inventory.