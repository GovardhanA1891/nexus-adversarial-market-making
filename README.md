# NEXUS-MM

### Adversarial Market-Making & Adaptive Risk Engine

A quantitative market-making system designed to capture
trading opportunities while controlling inventory exposure,
adverse selection, toxic order flow, and market regime risk.

![Python](https://img.shields.io/badge/Python-3.13-blue)
![Tests](https://img.shields.io/badge/Tests-214%20Passed-brightgreen)
![Docker](https://img.shields.io/badge/Docker-Verified-blue)
![Strategies](https://img.shields.io/badge/Strategies-8-purple)
![Holdout](https://img.shields.io/badge/Holdout-500%20Seeds-orange)
![Runtime](https://img.shields.io/badge/Runtime-Standard%20Library-success)

> Research and simulation software. All reported trading
> results are synthetic and do not establish real-world
> profitability.

---

## 1. Project Overview

Market makers continuously provide buy and sell quotes to
capture spreads and supply liquidity.

However, aggressive or informed counterparties can exploit
stale quotes, directional exposure, and delayed responses
to changing market conditions.

NEXUS-MM addresses these challenges through:

- Adaptive bid and ask generation.
- Inventory-aware reservation pricing.
- Order-flow imbalance and microprice signals.
- Online volatility estimation.
- Fee-adjusted adverse-selection detection.
- Expected-profit quote optimization.
- Market regime detection.
- Dynamic position sizing.
- Drawdown-triggered emergency liquidation.
- Deterministic adversarial market simulation.

The system includes eight competing strategies and an
interactive browser-based trading arena.

The final flagship strategy is **NEXUS Fusion**.

---

## 2. Key Results

| Metric | Verified result |
|---|---:|
| Automated tests | 214 passed |
| Windows test execution | 14.49 seconds |
| Docker test execution | 16.02 seconds |
| Competing strategies | 8 |
| Independent Fusion holdout seeds | 500 |
| Profitable Fusion holdout episodes | 490/500 |
| Holdout profitability rate | 98.0% |
| Mean Fusion holdout PnL | +5.1982 |
| Aggregate Fusion holdout PnL | +2599.10 |
| Mean maximum drawdown | 1.82 |
| Fusion holdout emergency halts | 0 |
| Holdout strategy-event evaluations | 4,400,000 |
| Detected holdout invariant violations | 0 |

NEXUS Fusion achieved the highest aggregate PnL among the
eight internal strategies in the final adversarial holdout.

It did not achieve the highest individual episode
first-place rate.

Results are expressed in simulated monetary units.

---

## 3. Quick Start

### Prerequisites

- Python 3.13 recommended.
- Python 3.12 or 3.13 supported.
- Git.
- Docker Desktop (optional).
- A modern web browser for the interactive dashboard.

The trading engine and HTTP server use the Python standard
library. External Python dependencies are used for testing.

### Clone the repository

```bash
git clone https://github.com/GovardhanA1891/nexus-adversarial-market-making.git
cd nexus-adversarial-market-making
```

### Windows PowerShell

```powershell
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
$env:PYTHONPATH = "src"
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
export PYTHONPATH=src
```

### One-command flagship demonstration

After environment setup:

```bash
python -m mm.fusion_benchmark --seeds 1 --seed-start 9999 --output results/fusion_demo.json
```

This executes all eight strategies against the same
deterministic adversarial market sequence.

The experiment consists of:

1. Normal market: 500 events.
2. Toxic order flow: 500 events.
3. Flash-crash conditions: 100 events.

Total: 1,100 market events and 8,800 strategy-event
evaluations.

The selected demonstration seed is intended for
reproducibility, not as an unbiased performance estimate.

The verified Docker execution completed in approximately
1.52 seconds on the development machine.

---

## 4. Interactive Trading Dashboard

Launch the local dashboard:

```bash
python -m mm.server --host 127.0.0.1 --port 8000 --seed 9999
```

Open:

http://127.0.0.1:8000

### Dashboard capabilities

- Eight-strategy live leaderboard.
- Real-time simulated market visualization.
- Strategy equity and PnL comparison.
- Inventory and drawdown monitoring.
- Toxicity component visualization.
- Market attack injection.
- Strategy decision inspection.
- Recent simulated execution history.
- Deterministic seed-based reset.
- Full adversarial experiment execution.
- Emergency stop and position liquidation.
- JSON experiment export.

### Market attack laboratory

| Attack | Purpose |
|---|---|
| Normal market | Establish ordinary trading behavior |
| Toxic flow | Introduce informed counterparties |
| Volatility shock | Increase price uncertainty |
| Liquidity drought | Reduce available liquidity |
| Uptrend | Stress short inventory exposure |
| Downtrend | Stress long inventory exposure |
| Flash crash | Introduce an abrupt price decline |

The dashboard operates entirely on a synthetic market.

It does not connect to a real exchange or submit real
financial orders.

---

## 5. Docker Deployment

### One-command execution

With GNU Make and Docker, run **make run**.

On Windows PowerShell, use the Docker build and flagship demonstration commands below.

| Verified metric | Result |
|---|---:|
| Build and demo with existing cache | 13.84 seconds |
| Required execution limit | 180 seconds |
| Final Docker tests | 214 passed |
| Docker test duration | 16.02 seconds |
| Fusion demo duration | 1.52 seconds |
| Acceptance checks | 9/9 passed |
| Detected invariant violations | 0 |
| Pending liquidations | 0 |

Cold-build timing and direct GNU Make execution remain unverified.

### Individual Docker commands


Build the image:

```bash
docker build -t nexus-mm:1.0.0 .
```

Run the original four-strategy, seven-scenario CLI demo:

```bash
docker run --rm nexus-mm:1.0.0
```

Run the final eight-strategy flagship demonstration:

```bash
docker run --rm --entrypoint python nexus-mm:1.0.0 -m mm.fusion_benchmark --seeds 1 --seed-start 9999 --output results/fusion_demo.json
```

Run the complete test suite:

```bash
docker run --rm --entrypoint python nexus-mm:1.0.0 -m pytest -q
```

Run the interactive dashboard:

```bash
docker run --rm -p 127.0.0.1:8000:8000 --entrypoint python nexus-mm:1.0.0 -m mm.server --host 0.0.0.0 --port 8000 --seed 9999
```

Open:

http://127.0.0.1:8000

The container runs as a non-root user.

Python dependencies are version-pinned in requirements.lock.

The Docker base image is pinned by both Python version and SHA-256 digest.

Files generated inside a disposable container are removed
when the container exits unless persistent storage is
configured.

---

## 6. System Architecture

```mermaid
flowchart TD
    A[Synthetic Market Generator] --> B[Market Snapshot]
    B --> C[Order Book Features]
    C --> D[Online Signal Engine]
    B --> E[Toxicity Detector]
    F[Observed Trades] --> E
    G[Matured Fill Markouts] --> E

    D --> H[Adaptive Strategy Engine]
    E --> H
    I[Portfolio State] --> H

    H --> J[Quote Intent]
    J --> K[Risk Manager]
    K --> L{Quote Accepted?}

    L -->|Yes| M[Execution Engine]
    L -->|No| N[Cancel or Suppress Quotes]

    M --> O[Simulated Fills]
    O --> I
    O --> G

    I --> P[Drawdown Monitor]
    P --> Q[Emergency Stop]
    Q --> M

    M --> R[Metrics and Benchmarking]
    R --> S[HTTP API]
    S --> T[Interactive Dashboard]
```

### Architectural principles

- Separate market observations from execution outcomes.
- Prevent future market information from entering quotes.
- Apply independent risk validation after strategy decisions.
- Use deterministic market generation for reproducibility.
- Maintain independent portfolio state for every strategy.
- Serialize shared mutable state with reentrant locks.
- Keep the runtime independent of external market services.
- Preserve benchmark evidence for inspection.

---

## 7. Mathematical Foundation

### 7.1 Mid-price

For best bid b and best ask a:

$$
m_t = \frac{b_t+a_t}{2}
$$

### 7.2 Microprice

Using bid quantity Qb and ask quantity Qa:

$$
\mu_t =
\frac{a_tQ_b+b_tQ_a}{Q_b+Q_a}
$$

The microprice incorporates top-of-book liquidity imbalance.

When both quantities are zero, the engine falls back to
the ordinary mid-price.

### 7.3 Order-book imbalance

$$
I_t =
\frac{Q_b-Q_a}{Q_b+Q_a}
$$

The implementation handles zero liquidity and normalizes
quantities to reduce numerical instability.

### 7.4 Online volatility estimation

The signal engine uses exponentially weighted squared
price changes:

$$
v_t =
(1-\alpha)v_{t-1}
+\alpha(\Delta m_t)^2
$$

$$
\sigma_t =
\max(\sigma_{\min},\sqrt{v_t})
$$

This provides an online volatility estimate without
requiring an offline training dataset.

### 7.5 Inventory-aware reservation price

The core strategy is inspired by the Avellaneda-Stoikov
market-making framework.

$$
r_t =
f_t+s_t-q_t\gamma\sigma_t^2\tau
$$

Where:

- f is the estimated fair price.
- s is the bounded directional signal adjustment.
- q is current inventory.
- gamma is risk aversion.
- sigma is estimated volatility.
- tau is the configured risk horizon.

The implementation adds bounded inventory adjustments
and toxicity-dependent inventory protection.

### 7.6 Base quote spread

$$
h_t =
\frac{\gamma\sigma_t^2\tau}{2}
+
\frac{1}{\gamma}
\ln\left(1+\frac{\gamma}{k}\right)
$$

Where k represents arrival sensitivity.

The initial quote prices are:

$$
p_b=r_t-h_t
$$

$$
p_a=r_t+h_t
$$

Adaptive strategies subsequently modify quote distances,
quantities, and inventory exposure.

The risk manager enforces the final executable limits.

### 7.7 Toxicity estimation

The toxicity detector combines:

- Persistent signed order flow.
- Transient and persistent volatility shocks.
- Adverse fill frequency.
- Adverse fill severity.
- Fee-adjusted future markouts.

The composite score is represented by:

$$
T_t =
w_fF_t+w_sS_t+w_mM_t
$$

The score is bounded between zero and one.

A fee-adjusted markout is calculated only after the
configured observation horizon has elapsed:

$$
M =
d(m_{future}-p_{fill})
-
\frac{fee}{quantity}
$$

Here d is +1 for a buy and -1 for a sell.

The toxicity score is a heuristic risk indicator, not a
calibrated probability of informed trading.

### 7.8 Expected-profit optimization

NEXUS Fusion evaluates candidate quote distances and
quantities using an approximate objective:

$$
J(d,x)=
P_{fill}(d)
\left[
x(E_{edge}-C_{fee}-C_{adverse})
-
C_{inventory}
\right]
$$

The approximate arrival model is:

$$
P_{fill}(d)=e^{-kd}
$$

The inventory penalty depends on the change in squared
inventory exposure.

Candidate quotes are evaluated subject to:

- Passive pricing constraints.
- Maximum inventory.
- Maximum order quantity.
- Toxicity protection.
- Inventory-reducing restrictions.
- Adaptive position sizing.

Quotes with non-positive estimated utility may be
suppressed.

This objective is a computational heuristic rather than
an exact exchange fill probability or guaranteed
expected return.

---

## 8. Eight Competitive Strategies

| Strategy | Main behavior |
|---|---|
| Baseline | Inventory-aware market making |
| Signal Adaptive | Directional signal adjustments |
| Toxicity Adaptive | Toxicity-sensitive quoting |
| NEXUS Hybrid | Combined signals and toxicity protection |
| NEXUS Edge | Expected-profit quote optimization |
| NEXUS Adaptive | Dynamic risk-based strategy blending |
| NEXUS Adaptive V2 | Regime-aware protection and recovery |
| NEXUS Fusion | Regime protection with constrained profit optimization |

All strategies operate on shared market events while
maintaining separate execution and portfolio state.

The baseline also uses online volatility estimation and
the common risk management infrastructure.

This comparison isolates the incremental behavior of
the adaptive strategy components.

---

## 9. NEXUS Fusion

NEXUS Fusion combines the strongest risk-control
mechanisms developed during iterative experimentation
with constrained expected-profit optimization.

### Adaptive operating modes

| Mode | Behavior |
|---|---|
| WARMUP | Collect observations with reduced exposure |
| CAPTURE | Seek spread capture in calmer conditions |
| BALANCED | Optimize quotes with moderate risk controls |
| DEFENSE | Restrict activity and reduce inventory |
| RECOVERY | Gradually resume controlled trading |

### Regime detection

The adaptive controller considers:

- Fast and slow volatility estimates.
- Volatility shock ratios.
- Order-flow imbalance.
- Toxicity.
- Current inventory.
- Equity drawdown.
- Previously accumulated profits.

Risk estimates increase faster during deteriorating
conditions and decay more slowly during recovery.

Recovery requires sustained safer observations to
reduce rapid switching between defensive and aggressive
behavior.

### Design objective

The flagship strategy prioritizes repeatable adversarial
performance and capital preservation rather than
maximizing every individual episode's profit.

---

## 10. Safety and Correctness

### Core invariants

The system checks the following conditions:

- Market prices and quantities are finite.
- Market snapshots are valid and uncrossed.
- Accepted quotes remain uncrossed.
- Executable quotes respect passive pricing constraints.
- Order quantities remain within configured limits.
- Inventory remains within configured exposure limits.
- Order notional respects configured bounds.
- Stale order identifiers cannot generate new fills.
- Partial fills cannot exceed available order quantity.
- Fill accounting updates are atomic.
- Event timestamps do not move backwards.
- Markouts cannot be observed before their fill.
- Halted strategies cannot continue ordinary quoting.

### Default risk configuration

| Parameter | Default |
|---|---:|
| Initial simulated cash | 10,000 |
| Maximum absolute inventory | 10 |
| Maximum order quantity | 1 |
| Maximum order notional | 500 |
| Drawdown halt threshold | 25 |
| Price tick | 0.01 |
| Quantity step | 0.001 |
| Execution fee rate | 0.01% |

### Emergency stop

The emergency stop:

1. Halts strategy activity.
2. Cancels active quotes.
3. Liquidates remaining simulated inventory.
4. Prevents further ordinary market advancement.
5. Preserves final execution and portfolio statistics.

Repeated emergency stop requests are idempotent.

A drawdown threshold is a halt trigger, not a guaranteed
maximum loss. Discrete price jumps and liquidation costs
can cause realized drawdown to exceed the threshold.

Liquidation assumes sufficient simulated liquidity at
the modeled execution price.

---

## 11. Final Independent Holdout

### Experimental protocol

- Seeds: 110000 through 110499.
- Independent holdout episodes: 500.
- Strategies: 8.
- Events per market episode: 1,100.
- Total market events: 550,000.
- Total strategy-event evaluations: 4,400,000.
- Initial simulated cash per strategy: 10,000.
- Identical market events across competing strategies.
- Execution fees included.
- Holdout parameters selected before this evaluation.

### Results

| Strategy | Mean PnL | Profitable | Mean Max DD | Halt Rate |
|---|---:|---:|---:|---:|
| NEXUS Fusion | +5.20 | 98.0% | 1.82 | 0.0% |
| NEXUS Adaptive V2 | +4.71 | 93.8% | 2.22 | 0.0% |
| NEXUS Adaptive | +4.22 | 59.0% | 9.55 | 5.0% |
| NEXUS Edge | +3.48 | 55.6% | 16.64 | 24.4% |
| Toxicity Adaptive | +2.29 | 56.8% | 11.19 | 7.2% |
| NEXUS Hybrid | +1.76 | 53.2% | 10.61 | 4.6% |
| Baseline | -7.67 | 33.4% | 21.38 | 36.8% |
| Signal Adaptive | -9.58 | 27.8% | 21.28 | 35.4% |

### Fusion versus baseline

| Metric | Result |
|---|---:|
| Paired episodes won | 370/500 |
| Head-to-head win rate | 74.0% |
| Mean paired PnL improvement | +12.87 |
| Fusion profitable episodes | 490/500 |
| Fusion individual first-place rate | 11.8% |
| Fusion worst episode PnL | -5.80 |
| Fusion worst observed maximum drawdown | 13.26 |
| Detected invariant violations | 0 |

Fusion achieved the highest aggregate profit in this
specific adversarial holdout.

The Edge strategy achieved a higher individual
first-place rate but exhibited greater drawdown and
more frequent halts.

### Reproduce the final holdout

```bash
python -m mm.fusion_benchmark --seeds 500 --seed-start 110000 --output results/fusion_holdout_reproduced.json
```

Observed execution time: approximately 488.76 seconds.

Original evidence:

[Final Fusion holdout](results/fusion_holdout.json)

---

## 12. Independent Robustness Evaluation

A separate evaluation tested eight market scenarios
using 20 independent seeds per scenario.

### Evaluation scale

- Market episodes: 160.
- Strategy episodes: 1,280.
- Market events: 176,000.
- Strategy-event evaluations: 1,408,000.
- Terminal liquidation included.

### Fusion scenario results

| Scenario | Mean PnL | Profitable | Mean Max DD |
|---|---:|---:|---:|
| Normal | +11.37 | 100% | 1.01 |
| Toxic flow | +6.11 | 100% | 1.43 |
| Volatility shock | +5.80 | 100% | 2.10 |
| Liquidity drought | +6.17 | 100% | 1.43 |
| Uptrend | +18.45 | 90% | 3.81 |
| Downtrend | +19.44 | 100% | 2.79 |
| Flash crash | +0.48 | 45% | 10.24 |
| Mixed regimes | +2.73 | 80% | 5.85 |

### Aggregate Fusion robustness results

| Metric | Result |
|---|---:|
| Mean terminal PnL | +8.82 |
| Profitable episodes | 143/160 |
| Profitability rate | 89.4% |
| Mean maximum drawdown | 3.58 |
| Emergency halts | 2/160 |
| Detected invariant violations | 0 |
| Terminal positions closed | All |
| Terminal active quotes cancelled | All |
| Pending terminal liquidations | 0 |

Fusion recorded the highest profitability rate and the
lowest mean maximum drawdown among the eight strategies
in this robustness evaluation.

It did not achieve the highest mean PnL.

NEXUS Hybrid achieved the highest robustness mean PnL
of approximately +15.59.

Fusion also experienced losing episodes, including a
worst terminal PnL of approximately -27.18.

These findings demonstrate a measurable trade-off
between profit maximization and risk consistency.

### Reproduce robustness evaluation

```bash
python -m mm.robustness_benchmark --seeds 20 --seed-start 120000 --output results/robustness_reproduced.json
```

Observed execution time: approximately 161.19 seconds.

Original evidence:

[Final robustness evaluation](results/robustness_final.json)

---

## 13. Earlier Core Engine Evaluation

Before the final eight-strategy arena was developed,
the original four-strategy engine was evaluated across
seven synthetic market scenarios.

These experiments included:

- Development evaluation.
- Independent holdout evaluation.
- Long-duration stress testing.

Combined scale:

| Metric | Result |
|---|---:|
| Strategy episodes | 712 |
| Strategy-event evaluations | 4,700,000 |
| Detected invariant violations | 0 |

The original NEXUS Hybrid strategy achieved an 80%
profitable episode rate in its independent holdout.

In the adversarial scenario, its mean loss was
approximately 80.3% lower than the original baseline.

These earlier experiments used a separate simulator
and should not be treated as final Fusion benchmarks.

---

## 14. Automated Testing

Run all tests:

```bash
python -m pytest -q
```

Run the final arena integration tests:

```bash
python -m pytest tests/test_arena.py -v
```

### Verified test suite

| Test category | Count |
|---|---:|
| Core engine tests | 152 |
| Edge arena tests | 20 |
| Server regression tests | 13 |
| Final arena integration tests | 29 |
| Total | 214 |

### Coverage areas

- Market data validation.
- Order-book feature calculations.
- Online signal estimation.
- Toxicity detection.
- Quote generation.
- Risk enforcement.
- Execution accounting.
- Partial fills and stale orders.
- Property-based testing.
- Concurrent state updates.
- Emergency liquidation.
- Deterministic reproducibility.
- Attack handling.
- Invalid input rejection.
- Arena reset behavior.
- Leaderboard ordering.
- Concurrent advancement and emergency stop.
- Server startup URL validation.

### Verified environments

| Environment | Result |
|---|---|
| Windows, Python 3.13.14 | 214 passed in 14.49s |
| Docker Linux, Python 3.13.14 | 214 passed in 16.02s |

Passing tests establish behavior under the tested
conditions, not a proof of correctness for every
possible market sequence.

---

## 15. Local HTTP API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/health | Service health and strategy metadata |
| GET | /api/state | Current arena state |
| POST | /api/step | Advance market events |
| POST | /api/attack | Inject a market attack |
| POST | /api/reset | Reset the arena |
| POST | /api/stop | Emergency stop |

Example request body for /api/step:

```json
{
  "count": 100
}
```

Example request body for /api/attack:

```json
{
  "attack": "toxic_flow",
  "duration": 500
}
```

Example request body for /api/reset:

```json
{
  "seed": 9999
}
```

The server includes:

- JSON request validation.
- Request body size limits.
- Connection timeouts.
- Static file allowlisting.
- Content Security Policy.
- Frame embedding restrictions.
- Content-type protection.

The server is designed for local, single-session
experimentation.

It does not implement production authentication,
authorization, or multi-tenant isolation.

---

## 16. Repository Structure

```text
nexus-adversarial-market-making/
|
|-- src/
|   `-- mm/
|       |-- types.py
|       |-- book.py
|       |-- signals.py
|       |-- toxicity.py
|       |-- strategy.py
|       |-- risk.py
|       |-- agent.py
|       |-- execution.py
|       |-- simulator.py
|       |-- benchmark.py
|       |-- cli.py
|       |
|       |-- arena.py
|       |-- edge_arena.py
|       |-- profit_strategy.py
|       |-- adaptive_strategy.py
|       |-- adaptive_v2.py
|       |-- fusion_strategy.py
|       |
|       |-- optimize.py
|       |-- profit_benchmark.py
|       |-- adaptive_benchmark.py
|       |-- competitive_benchmark.py
|       |-- fusion_benchmark.py
|       |-- robustness_benchmark.py
|       |
|       |-- server.py
|       `-- web/
|           |-- index.html
|           |-- style.css
|           `-- app.js
|
|-- tests/
|-- results/
|-- Dockerfile
|-- Makefile
|-- requirements.txt
|-- requirements.lock
|-- pyproject.toml
|-- README.md
`-- SUBMISSION.md
```

The tree highlights the principal implementation files
and is not an exhaustive listing.

---

## 17. Engineering Decisions

### Numerical correctness

Decimal-based execution accounting is used to reduce
binary floating-point accumulation errors in financial
state updates.

Signal calculations and strategy optimization use
floating-point arithmetic for computational efficiency.

### Concurrency

Reentrant locks protect shared mutable state in the
market arena, execution engine, order book, signal
processing, toxicity detection, and agent lifecycle.

The arena serializes market advancement and emergency
stop operations.

### Reproducibility

Seeded market generation, fixed experiment protocols,
version-pinned Python dependencies, and Docker execution
support reproducible evaluation.

Execution timing can vary between machines.

### Risk-first architecture

Strategy-generated quote intentions do not directly
become executable orders.

Independent risk validation provides an additional
boundary between strategy decisions and execution.

---

## 18. AI Assistance and Engineering Audit

AI-assisted development was used during implementation,
testing, debugging, and documentation.

One identified flaw in the earlier implementation was
that a drawdown-triggered halt cancelled quotes but
retained existing inventory.

This allowed portfolio losses to continue after trading
activity had stopped.

A development experiment produced a drawdown of
approximately 53.99 despite a configured halt threshold
of 25.

The correction introduced atomic cancellation and
inventory liquidation using the next observable market
snapshot.

Additional tests were introduced for liquidation,
idempotency, stale orders, concurrent fills, and
emergency stop behavior.

The correction reduces residual exposure but cannot
guarantee that losses remain below the configured
threshold during abrupt market jumps.

AI-generated suggestions were evaluated using executed
tests and empirical benchmarks rather than accepted
solely on their stated performance.

---

## 19. Performance and Scalability

### Development environment

- HP Victus 15.
- AMD Ryzen 7 5800H processor.
- Approximately 15.34 GB reported system memory.
- Windows development environment.
- Python 3.13.14.
- Docker Linux environment.

Earlier core-engine holdout experiments observed median
episode-level p95 decision latencies of approximately
53.3 to 56.7 microseconds across scenarios.

These latency measurements apply to the earlier core
engine, not the complete Fusion optimization pipeline
or browser dashboard.

### Scaling considerations

At substantially higher event volumes, expected
bottlenecks include:

- Candidate quote optimization.
- Python object allocation.
- Decimal accounting overhead.
- Serialized arena execution.
- Benchmark result serialization.
- Dashboard state transfer.

Potential improvements include:

- Profiling before optimization.
- Parallel independent benchmark episodes.
- Fixed-point integer accounting.
- More efficient candidate search.
- Incremental dashboard state updates.
- Bounded event retention.
- Native extensions for measured computational hotspots.

These are proposed improvements, not implemented
performance claims.

---

## 20. Limitations

NEXUS-MM is a research-oriented synthetic trading
environment.

Current limitations include:

- No verified live exchange integration.
- No official external tournament evaluation.
- No realistic exchange queue-position model.
- No full market-impact model.
- Simplified top-of-book liquidity representation.
- Simplified execution and liquidation assumptions.
- Heuristic rather than calibrated fill probabilities.
- No guarantee of profitability in unseen real markets.
- No production authentication for the local dashboard.
- Finite test and benchmark coverage.
- Potential sensitivity to simulator assumptions.

The original simulator and final arena use separate
market generation implementations.

Final adversarial holdout PnL is marked to market,
whereas the robustness evaluation includes terminal
liquidation.

Results from these different protocols should not be
compared without accounting for their assumptions.

---

## 21. References

- Avellaneda, M. and Stoikov, S. (2008).
  High-frequency trading in a limit order book.
  Quantitative Finance, 8(3), 217-224.

- Cont, R., Kukanov, A. and Stoikov, S. (2014).
  The Price Impact of Order Book Events.
  Journal of Financial Econometrics, 12(1), 47-88.

The implementation adapts concepts from quantitative
market-making literature and introduces heuristic
toxicity protection, regime control, and constrained
quote optimization.

It is not an exact implementation of every assumption
in the referenced mathematical models.

---

## 22. Author

**Attada Govardhan**

B.Tech Computer Science and Engineering (AI & ML)

Vellore Institute of Technology (VIT) - Andhra Pradesh

Graduation: 2027

GitHub: [GovardhanA1891](https://github.com/GovardhanA1891)

### Project Focus

Quantitative Finance | Financial Engineering |
Algorithmic Trading | Adaptive Risk Management |
Concurrent Systems | Adversarial Simulation

---

NEXUS-MM: Adaptive market making under uncertainty.
