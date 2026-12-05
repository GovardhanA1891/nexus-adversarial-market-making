"use strict";

const $ = id => document.getElementById(id);

const FLAGSHIP = "nexus_fusion";

const MODEL_NAMES = {
    baseline: "Classic Baseline",
    signal_adaptive: "Signal Adaptive",
    toxicity_adaptive: "Toxicity Adaptive",
    nexus_hybrid: "NEXUS Hybrid",
    nexus_edge: "NEXUS Edge",
    nexus_adaptive: "NEXUS Adaptive V1",
    nexus_adaptive_v2: "NEXUS Adaptive V2",
    nexus_fusion: "NEXUS Fusion"
};

const MODEL_COLORS = {
    baseline: "#94a3b8",
    signal_adaptive: "#38bdf8",
    toxicity_adaptive: "#a78bfa",
    nexus_hybrid: "#818cf8",
    nexus_edge: "#fbbf24",
    nexus_adaptive: "#fb923c",
    nexus_adaptive_v2: "#f472b6",
    nexus_fusion: "#2dd4a0"
};

const EXPERIMENT_STAGES = [
    {
        attack: "normal",
        label: "Normal Market",
        steps: 500
    },
    {
        attack: "toxic_flow",
        label: "Toxic Order Flow",
        steps: 500
    },
    {
        attack: "flash_crash",
        label: "Flash Crash",
        steps: 100
    }
];

let state = null;
let connected = false;
let busy = false;
let running = false;
let experimentActive = false;
let stopRequested = false;
let attackPending = false;
let generation = 0;
let timer = null;
let timelineSignature = null;

const sleep = ms =>
    new Promise(resolve => setTimeout(resolve, ms));

/* FORMATTING */

function number(value, digits = 2) {
    return Number.isFinite(value)
        ? value.toFixed(digits)
        : "--";
}

function money(value) {
    return Number.isFinite(value)
        ? `${value < 0 ? "-" : ""}$${Math.abs(value).toFixed(2)}`
        : "--";
}

function signed(value) {
    return Number.isFinite(value)
        ? `${value >= 0 ? "+" : "-"}$${Math.abs(value).toFixed(2)}`
        : "--";
}

function readable(value) {
    return String(value ?? "--")
        .replaceAll("_", " ")
        .toUpperCase();
}

function modelName(model) {
    return MODEL_NAMES[model] || model;
}

function text(id, value) {
    const element = $(id);

    if (!element) return;

    const next = String(value ?? "--");

    if (element.textContent !== next) {
        element.textContent = next;
    }
}

function textMany(ids, value) {
    ids.forEach(id => text(id, value));
}

function tone(id, value) {
    const element = $(id);

    if (!element) return;

    element.classList.toggle("positive", value > 0);
    element.classList.toggle("negative", value < 0);
    element.classList.toggle("neutral", value === 0);
}

function badge(id, value, className = "") {
    const element = $(id);

    if (!element) return;

    text(id, value);

    element.className =
        `status-badge ${className}`.trim();
}

function showError(message) {
    text("error-banner", message);

    if ($("error-banner")) {
        $("error-banner").hidden = false;
    }
}

function clearError() {
    if ($("error-banner")) {
        $("error-banner").hidden = true;
    }
}

function disable(id, value) {
    const element = $(id);

    if (element) {
        element.disabled = Boolean(value);
    }
}

/* API COMMUNICATION */

async function api(path, body) {
    const controller = new AbortController();

    const timeout = setTimeout(
        () => controller.abort(),
        15000
    );

    const options = {
        cache: "no-store",
        signal: controller.signal
    };

    if (body !== undefined) {
        options.method = "POST";

        options.headers = {
            "Content-Type": "application/json"
        };

        options.body = JSON.stringify(body);
    }

    try {
        const response = await fetch(path, options);

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.error || `HTTP ${response.status}`
            );
        }

        return result;

    } finally {
        clearTimeout(timeout);
    }
}

function validateState(data) {
    if (
        !data ||
        data.simulation_only !== true ||
        !data.traders ||
        !Array.isArray(data.leaderboard)
    ) {
        throw new Error("Invalid arena state.");
    }

    for (const model of Object.keys(MODEL_NAMES)) {
        if (!data.traders[model]) {
            throw new Error(
                `Missing strategy: ${model}. ` +
                "Restart the latest backend."
            );
        }
    }
}

/* CONTROL STATE */

function updateControls() {
    const stopped = Boolean(state?.stopped);

    const unavailable =
        !connected || stopped || stopRequested;

    const active =
        running || experimentActive;

    const locked =
        unavailable ||
        active ||
        busy ||
        attackPending;

    disable("start-btn", locked);
    disable("run-500-btn", locked);
    disable("experiment-btn", locked);
    disable("step-btn", locked);

    disable(
        "pause-btn",
        !active && !attackPending
    );

    disable(
        "reset-btn",
        !connected ||
        active ||
        busy ||
        stopRequested ||
        attackPending
    );

    disable(
        "stop-btn",
        !connected || stopped || stopRequested
    );

    disable(
        "seed-input",
        active || busy || stopRequested || attackPending
    );

    disable(
        "attack-duration",
        experimentActive || stopRequested || attackPending
    );

    disable("speed-select", experimentActive);
    disable("export-btn", !state);

    document.querySelectorAll(".attack-card")
        .forEach(card => {
            card.disabled =
                unavailable ||
                experimentActive ||
                attackPending ||
                (busy && !running);
        });

    if (!connected) {
        badge("arena-status", "OFFLINE", "offline");

    } else if (stopped) {
        badge("arena-status", "STOPPED", "stopped");

    } else if (stopRequested) {
        badge("arena-status", "STOPPING", "warning");

    } else if (experimentActive) {
        badge("arena-status", "EXPERIMENT", "running");

    } else if (attackPending) {
        badge("arena-status", "APPLYING ATTACK", "warning");

    } else if (running) {
        badge("arena-status", "RUNNING", "running");

    } else if (busy) {
        badge("arena-status", "PROCESSING", "warning");

    } else {
        badge("arena-status", "READY");
    }
}

function pause() {
    generation += 1;

    running = false;
    experimentActive = false;

    if (timer !== null) {
        clearTimeout(timer);
        timer = null;
    }

    updateControls();
}

function pauseByUser() {
    const wasExperiment = experimentActive;

    pause();

    if (wasExperiment) {
        text(
            "experiment-status",
            "Experiment interrupted."
        );

        text(
            "experiment-result",
            "Partial results remain available. " +
            "An in-flight event batch may finish before pausing."
        );
    }
}

async function waitUntilIdle() {
    while (busy) {
        await sleep(25);
    }
}

async function command(path, body) {
    if (busy) return false;

    busy = true;

    updateControls();

    try {
        clearError();

        const nextState = await api(path, body);

        validateState(nextState);

        state = nextState;
        connected = true;

        badge(
            "connection-status",
            "Connected",
            "online"
        );

        render(state);

        if (state.stopped) {
            pause();
        }

        return true;

    } catch (error) {
        pause();

        connected = false;

        badge(
            "connection-status",
            "Disconnected",
            "offline"
        );

        showError(
            `${error.message}. Refresh the page ` +
            "to reconnect and inspect the actual server state."
        );

        return false;

    } finally {
        busy = false;
        updateControls();
    }
}

/* CONTINUOUS SIMULATION */

async function tick(token) {
    if (
        !running ||
        token !== generation ||
        stopRequested
    ) {
        return;
    }

    if (!busy) {
        const count = Number($("speed-select").value);

        if (
            !Number.isInteger(count) ||
            count < 1 ||
            count > 500
        ) {
            pause();
            showError("Invalid simulation speed.");
            return;
        }

        const success = await command(
            "/api/step",
            { count }
        );

        if (!success) {
            pause();
            return;
        }
    }

    if (
        running &&
        token === generation &&
        !stopRequested
    ) {
        timer = setTimeout(
            () => tick(token),
            350
        );
    }
}

function start() {
    if (
        running ||
        experimentActive ||
        busy ||
        attackPending ||
        state?.stopped ||
        !connected ||
        stopRequested
    ) {
        return;
    }

    running = true;

    const token = ++generation;

    updateControls();

    tick(token);
}

/* RESET */

function readSeed() {
    const raw = $("seed-input").value.trim();

    const seed = Number(raw);

    if (!raw || !Number.isSafeInteger(seed)) {
        throw new Error(
            "Enter a valid integer market seed."
        );
    }

    return seed;
}

function highlightStage(
    activeIndex = -1,
    completedCount = 0
) {
    document.querySelectorAll(".experiment-stage")
        .forEach((element, index) => {
            element.classList.toggle(
                "active",
                index === activeIndex
            );

            element.classList.toggle(
                "completed",
                index < completedCount
            );
        });
}

function clearExperiment() {
    $("experiment-progress").max = 1100;
    $("experiment-progress").value = 0;

    text(
        "experiment-status",
        "Ready to begin an experiment."
    );

    text(
        "experiment-result",
        "Experiment results will appear here."
    );

    highlightStage();
}

async function reset() {
    if (
        busy ||
        stopRequested ||
        attackPending ||
        !connected
    ) {
        return;
    }

    pause();

    let seed;

    try {
        seed = readSeed();

    } catch (error) {
        showError(error.message);
        return;
    }

    const success = await command(
        "/api/reset",
        { seed }
    );

    if (success) {
        clearExperiment();
    }
}

/* EMERGENCY STOP */

async function emergencyStop() {
    if (
        stopRequested ||
        state?.stopped ||
        !connected
    ) {
        return;
    }

    stopRequested = true;

    pause();
    updateControls();

    try {
        await waitUntilIdle();

        const success = await command(
            "/api/stop",
            {}
        );

        if (!success) return;

        const traders = Object.values(state.traders);

        const flat = traders.every(
            trader => Math.abs(trader.inventory) < 1e-9
        );

        const cancelled = traders.every(
            trader => !trader.quote
        );

        const halted = traders.every(
            trader => trader.halted
        );

        const noPending = traders.every(
            trader => !trader.liquidation_pending
        );

        text(
            "experiment-status",
            "Emergency stop activated."
        );

        if (
            state.stopped &&
            flat &&
            cancelled &&
            halted &&
            noPending
        ) {
            text(
                "experiment-result",
                "All eight strategies halted.\n" +
                "All simulated positions closed.\n" +
                "All active quotes cancelled.\n" +
                "No pending liquidations.\n" +
                `Detected invariant violations: ${state.total_violations}\n\n` +
                "Reset to start a new session."
            );

        } else {
            text(
                "experiment-result",
                "Stop response received. Inspect the " +
                "inventory, quote and liquidation checks."
            );
        }

    } finally {
        stopRequested = false;
        updateControls();
    }
}

/* INTERACTIVE ATTACKS */

async function injectAttack(attack) {
    if (
        attackPending ||
        experimentActive ||
        stopRequested ||
        state?.stopped ||
        !connected
    ) {
        return;
    }

    const duration = Number(
        $("attack-duration").value
    );

    if (
        !Number.isInteger(duration) ||
        duration < 1 ||
        duration > 10000
    ) {
        showError(
            "Attack duration must be 1-10000 events."
        );

        return;
    }

    attackPending = true;

    const wasRunning = running;

    pause();

    const token = generation;

    let resume = false;

    try {
        await waitUntilIdle();

        if (
            token !== generation ||
            stopRequested ||
            state?.stopped
        ) {
            return;
        }

        const success = await command(
            "/api/attack",
            { attack, duration }
        );

        resume =
            success &&
            wasRunning &&
            token === generation &&
            !stopRequested &&
            !state?.stopped;

    } finally {
        attackPending = false;
        updateControls();

        if (resume) {
            start();
        }
    }
}

/* AUTOMATIC EXPERIMENTS */

function experimentValid(token) {
    return (
        experimentActive &&
        token === generation &&
        !stopRequested &&
        !state?.stopped &&
        connected
    );
}

function showExperimentResults(title) {
    const fusion = state.traders[FLAGSHIP];

    const baseline = state.traders.baseline;

    const hybrid = state.traders.nexus_hybrid;

    const winner = state.leaderboard[0];

    const rank = state.leaderboard.findIndex(
        entry => entry.model === FLAGSHIP
    ) + 1;

    const lines = [
        `${title} completed.`,
        "",
        `Market events: ${state.step.toLocaleString()}`,
        `Strategies evaluated: ${Object.keys(state.traders).length}`,
        `Market seed: ${state.seed}`,
        "",
        `Top strategy: ${modelName(winner.model)}`,
        `Top strategy PnL: ${signed(winner.pnl)}`,
        "",
        "FLAGSHIP PERFORMANCE",
        `NEXUS Fusion rank: ${rank}/${state.leaderboard.length}`,
        `Fusion PnL: ${signed(fusion.pnl)}`,
        `Fusion maximum drawdown: ${money(fusion.max_drawdown)}`,
        `Fusion fills: ${fusion.fills}`,
        `Fusion inventory: ${number(fusion.inventory, 3)}`,
        `Fusion status: ${fusion.halted ? "HALTED" : "ACTIVE"}`,
        "",
        "ALL STRATEGIES"
    ];

    state.leaderboard.forEach((entry, index) => {
        lines.push(
            `${index + 1}. ${modelName(entry.model)}: ` +
            `${signed(entry.pnl)} | ` +
            `DD ${money(entry.drawdown)}`
        );
    });

    lines.push(
        "",
        "HEAD-TO-HEAD",
        `Fusion vs Baseline: ${signed(fusion.pnl - baseline.pnl)}`,
        `Fusion vs Hybrid: ${signed(fusion.pnl - hybrid.pnl)}`,
        "",
        `Detected invariant violations: ${state.total_violations}`,
        "",
        "PnL is marked to the current simulated mid-price.",
        "Positions may remain open until emergency stop.",
        "This is one seeded synthetic experiment.",
        "Profits and tournament rankings are not guaranteed."
    );

    text(
        "experiment-result",
        lines.join("\n")
    );
}

async function runExperiment(full) {
    if (
        busy ||
        running ||
        experimentActive ||
        attackPending ||
        stopRequested ||
        !connected ||
        state?.stopped
    ) {
        return;
    }

    let seed;

    try {
        seed = readSeed();

    } catch (error) {
        showError(error.message);
        return;
    }

    pause();

    experimentActive = true;

    const token = ++generation;

    const stages = full
        ? EXPERIMENT_STAGES
        : [EXPERIMENT_STAGES[0]];

    const total = stages.reduce(
        (sum, stage) => sum + stage.steps,
        0
    );

    let completed = 0;
    let finished = false;

    $("experiment-progress").max = total;
    $("experiment-progress").value = 0;

    text(
        "experiment-status",
        "Preparing a fresh market session..."
    );

    text(
        "experiment-result",
        "All eight strategies receive identical " +
        "synthetic market events."
    );

    highlightStage();
    updateControls();

    try {
        const resetSuccess = await command(
            "/api/reset",
            { seed }
        );

        if (
            !resetSuccess ||
            !experimentValid(token)
        ) {
            return;
        }

        for (let i = 0; i < stages.length; i++) {
            if (!experimentValid(token)) return;

            const stage = stages[i];

            highlightStage(i, i);

            text(
                "experiment-status",
                `Stage ${i + 1}/${stages.length}: ` +
                stage.label
            );

            const attackSuccess = await command(
                "/api/attack",
                {
                    attack: stage.attack,
                    duration: stage.steps
                }
            );

            if (
                !attackSuccess ||
                !experimentValid(token)
            ) {
                return;
            }

            let remaining = stage.steps;

            while (remaining > 0) {
                if (!experimentValid(token)) return;

                const count = Math.min(25, remaining);

                const before = state.step;

                const success = await command(
                    "/api/step",
                    { count }
                );

                if (!success) return;

                const advanced = state.step - before;

                if (advanced !== count) {
                    throw new Error(
                        "Unexpected market event count."
                    );
                }

                remaining -= advanced;
                completed += advanced;

                $("experiment-progress").value =
                    completed;

                if (!experimentValid(token)) return;

                text(
                    "experiment-status",
                    `Stage ${i + 1}/${stages.length}: ` +
                    `${stage.label} - ` +
                    `${completed}/${total} events ` +
                    `(${Math.round(completed / total * 100)}%)`
                );

                await sleep(100);
            }

            highlightStage(-1, i + 1);
        }

        if (!experimentValid(token)) return;

        finished = true;

        highlightStage(-1, stages.length);

        text(
            "experiment-status",
            `Completed - ${total} events. Simulation paused.`
        );

        showExperimentResults(
            full
                ? "Full adversarial experiment"
                : "Normal market experiment"
        );

    } catch (error) {
        showError(error.message);

        if (token === generation) {
            text(
                "experiment-status",
                "Experiment failed."
            );
        }

    } finally {
        if (token === generation) {
            experimentActive = false;

            if (!finished) {
                text(
                    "experiment-status",
                    "Experiment incomplete."
                );
            }

            updateControls();
        }
    }
}

/* DASHBOARD RENDERING */

function render(data) {
    const fusion = data.traders[FLAGSHIP];

    const baseline = data.traders.baseline;

    const market = data.market;

    const quote = fusion.quote;

    text("market-price", money(data.mid));

    text(
        "market-spread",
        `Last observed spread: ${
            market
                ? number(market.ask - market.bid, 4)
                : "--"
        }`
    );

    // Support legacy and final HTML element IDs.

    textMany(
        ["fusion-pnl", "hybrid-pnl"],
        signed(fusion.pnl)
    );

    tone("fusion-pnl", fusion.pnl);
    tone("hybrid-pnl", fusion.pnl);

    textMany(
        ["fusion-equity", "hybrid-equity"],
        money(fusion.equity)
    );

    textMany(
        ["fusion-inventory", "hybrid-inventory"],
        number(fusion.inventory, 3)
    );

    text(
        "market-steps",
        data.step.toLocaleString()
    );

    text("active-seed", `Seed: ${data.seed}`);
    text("session-seed", data.seed);

    text(
        "total-violations",
        data.total_violations
    );

    tone(
        "total-violations",
        data.total_violations === 0 ? 1 : -1
    );

    text("market-ask", money(market?.ask));
    text("market-bid", money(market?.bid));

    text(
        "market-ask-size",
        number(market?.ask_size, 3)
    );

    text(
        "market-bid-size",
        number(market?.bid_size, 3)
    );

    text(
        "quote-ask",
        quote?.ask_quantity > 0
            ? money(quote.ask)
            : "--"
    );

    text(
        "quote-bid",
        quote?.bid_quantity > 0
            ? money(quote.bid)
            : "--"
    );

    text(
        "quote-ask-size",
        number(quote?.ask_quantity, 3)
    );

    text(
        "quote-bid-size",
        number(quote?.bid_quantity, 3)
    );

    text("cash-balance", money(fusion.cash));
    text("total-fees", money(fusion.fees));
    text("fill-count", fusion.fills);

    text("active-attack", readable(data.attack));

    text(
        "attack-remaining",
        data.attack_remaining
    );

    badge(
        "market-regime",
        readable(data.attack),
        data.attack === "normal"
            ? "active"
            : "warning"
    );

    document.querySelectorAll(".attack-card")
        .forEach(card => {
            card.classList.toggle(
                "active",
                card.dataset.attack === data.attack
            );
        });

    const delta = fusion.pnl - baseline.pnl;

    textMany(
        ["baseline-delta", "fusion-baseline-delta"],
        signed(delta)
    );

    tone("baseline-delta", delta);
    tone("fusion-baseline-delta", delta);

    textMany(
        ["fusion-drawdown", "hybrid-drawdown"],
        money(fusion.max_drawdown)
    );

    const rank = data.leaderboard.findIndex(
        entry => entry.model === FLAGSHIP
    ) + 1;

    text(
        "fusion-rank",
        `${rank}/${data.leaderboard.length}`
    );

    text(
        "strategy-count",
        Object.keys(data.traders).length
    );

    renderLeaderboard(data);
    renderDecision(fusion);
    renderToxicity(fusion);
    renderInvariants(data);
    renderTrades(fusion);
    renderTimeline(data);
    renderCharts(data);

    updateControls();
}

/* LEADERBOARD */

function addCell(row, value, className = "") {
    const cell = document.createElement("td");

    cell.textContent = String(value ?? "--");

    if (className) {
        cell.className = className;
    }

    row.appendChild(cell);

    return cell;
}

function renderLeaderboard(data) {
    const body = $("leaderboard-body");

    if (!body) return;

    const fragment =
        document.createDocumentFragment();

    data.leaderboard.forEach((entry, index) => {
        const trader = data.traders[entry.model];

        const row = document.createElement("tr");

        if (entry.model === FLAGSHIP) {
            row.className = "fusion-row flagship-row";

        } else if (entry.model === "nexus_hybrid") {
            row.className = "hybrid-row";
        }

        addCell(row, index + 1);

        const name = addCell(
            row,
            modelName(entry.model),
            "model-name"
        );

        name.style.color =
            MODEL_COLORS[entry.model] || "#94a3b8";

        addCell(
            row,
            signed(entry.pnl),
            entry.pnl > 0
                ? "positive"
                : entry.pnl < 0
                    ? "negative"
                    : "neutral"
        );

        addCell(
            row,
            money(entry.drawdown)
        );

        addCell(
            row,
            number(trader.inventory, 3)
        );

        addCell(row, trader.fills);

        addCell(
            row,
            entry.halted ? "HALTED" : "ACTIVE",
            entry.halted ? "negative" : "positive"
        );

        fragment.appendChild(row);
    });

    body.replaceChildren(fragment);
}

/* DECISION INSPECTOR */

function renderDecision(trader) {
    const explanation = trader.explanation || {};

    const intent = trader.intent || {};

    const signals = trader.signals || {};

    const mode = trader.halted
        ? "HALTED"
        : explanation.mode || "READY";

    badge(
        "decision-mode",
        readable(mode),
        mode.toLowerCase()
    );

    const reason =
        explanation.reason ||
        trader.halt_reason ||
        "Waiting for market observations.";

    text("decision-reason", reason);

    text(
        "reservation-price",
        money(intent.reservation_price)
    );

    text(
        "half-spread",
        number(intent.half_spread, 4)
    );

    text(
        "inventory-shift",
        number(intent.inventory_shift, 4)
    );

    text(
        "signal-shift",
        number(intent.signal_shift, 4)
    );

    text(
        "volatility-value",
        number(signals.volatility, 4)
    );

    text(
        "ofi-value",
        number(signals.smoothed_ofi, 4)
    );

    // Optional telemetry: display only when provided
    // by the actual backend.

    text(
        "fusion-mode",
        trader.halted
            ? "HALTED"
            : trader.strategy_mode || "--"
    );

    text(
        "fusion-risk-score",
        number(trader.risk_score, 4)
    );

    text(
        "expected-bid-profit",
        number(trader.expected_bid_profit, 6)
    );

    text(
        "expected-ask-profit",
        number(trader.expected_ask_profit, 6)
    );
}

/* TOXICITY MONITOR */

function progress(scoreId, progressId, value) {
    const valid = Number.isFinite(value);

    const bounded = valid
        ? Math.max(0, Math.min(1, value))
        : 0;

    text(
        scoreId,
        valid
            ? `${(bounded * 100).toFixed(1)}%`
            : "--"
    );

    const element = $(progressId);

    if (element) {
        element.value = bounded;
    }
}

function renderToxicity(trader) {
    const toxicity = trader.toxicity || {};

    progress(
        "toxicity-score",
        "toxicity-progress",
        toxicity.score
    );

    progress(
        "flow-score",
        "flow-progress",
        toxicity.flow_score
    );

    progress(
        "shock-score",
        "shock-progress",
        toxicity.shock_score
    );

    progress(
        "markout-score",
        "markout-progress",
        toxicity.markout_score
    );
}

/* SAFETY MONITOR */

function check(id, passed, pending = false) {
    const element = $(id);

    if (!element) return;

    const status = pending
        ? "PENDING"
        : passed ? "PASS" : "FAIL";

    text(id, status);

    element.classList.toggle(
        "pass",
        passed && !pending
    );

    element.classList.toggle(
        "fail",
        !passed && !pending
    );

    element.classList.toggle(
        "pending",
        pending
    );
}

function renderInvariants(data) {
    const traders = Object.values(data.traders);

    check(
        "check-inventory",
        traders.every(trader =>
            Number.isFinite(trader.inventory) &&
            Math.abs(trader.inventory) <= 10 + 1e-9
        )
    );

    check(
        "check-quotes",
        traders.every(trader => {
            const quote = trader.quote;

            if (!quote) return true;

            return (
                Number.isFinite(quote.bid) &&
                Number.isFinite(quote.ask) &&
                Number.isFinite(quote.bid_quantity) &&
                Number.isFinite(quote.ask_quantity) &&
                quote.bid > 0 &&
                quote.ask > quote.bid &&
                quote.bid_quantity >= 0 &&
                quote.ask_quantity >= 0 &&
                quote.bid_quantity <= 1 + 1e-9 &&
                quote.ask_quantity <= 1 + 1e-9
            );
        })
    );

    check(
        "check-halt",
        traders.every(
            trader => !trader.halted || !trader.quote
        )
    );

    check(
        "check-violations",
        data.total_violations === 0
    );

    const pending = traders.some(
        trader => trader.liquidation_pending
    );

    const liquidationFailure = traders.some(
        trader =>
            trader.halted &&
            Math.abs(trader.inventory) >= 1e-9 &&
            !trader.liquidation_pending
    );

    check(
        "check-liquidations",
        !liquidationFailure && !pending,
        pending && !liquidationFailure
    );

    text(
        "liquidation-count",
        traders.reduce(
            (sum, trader) =>
                sum + (trader.liquidations || 0),
            0
        )
    );
}

/* TRADE HISTORY */

function renderTrades(trader) {
    const body = $("trades-body");

    if (!body) return;

    const fragment =
        document.createDocumentFragment();

    const trades = [
        ...(trader.recent_trades || [])
    ].reverse();

    if (!trades.length) {
        const row = document.createElement("tr");

        const cell = addCell(
            row,
            "No Fusion executions yet."
        );

        cell.colSpan = 6;

        fragment.appendChild(row);

    } else {
        trades.forEach(trade => {
            const row = document.createElement("tr");

            addCell(row, trade.timestamp);

            addCell(
                row,
                readable(trade.side),
                trade.side === "buy"
                    ? "buy"
                    : "sell"
            );

            addCell(row, money(trade.price));

            addCell(
                row,
                number(trade.quantity, 3)
            );

            addCell(row, money(trade.fee));

            addCell(
                row,
                readable(trade.kind)
            );

            fragment.appendChild(row);
        });
    }

    body.replaceChildren(fragment);
}

/* ATTACK TIMELINE */

function renderTimeline(data) {
    const container = $("attack-timeline");

    if (!container) return;

    const attacks = [
        ...(data.attack_log || [])
    ].reverse().slice(0, 30);

    const signature = JSON.stringify(attacks);

    if (signature === timelineSignature) return;

    timelineSignature = signature;

    const fragment =
        document.createDocumentFragment();

    if (!attacks.length) {
        const message = document.createElement("p");

        message.textContent =
            "No attacks injected yet.";

        message.className = "neutral";

        fragment.appendChild(message);

    } else {
        attacks.forEach(event => {
            const item = document.createElement("div");

            item.className = "timeline-item";

            const title = document.createElement("strong");

            title.textContent =
                readable(event.attack);

            const details = document.createElement("span");

            details.textContent =
                `Event ${event.step} | ` +
                `${event.duration} steps`;

            item.append(title, details);

            fragment.appendChild(item);
        });
    }

    container.replaceChildren(fragment);
}

/* CANVAS CHARTS */

function prepareCanvas(id) {
    const canvas = $(id);

    if (!canvas) return null;

    const rect = canvas.getBoundingClientRect();

    const width = Math.max(1, rect.width);

    const height = Math.max(1, rect.height);

    const ratio = window.devicePixelRatio || 1;

    const pixelWidth = Math.round(width * ratio);

    const pixelHeight = Math.round(height * ratio);

    if (canvas.width !== pixelWidth) {
        canvas.width = pixelWidth;
    }

    if (canvas.height !== pixelHeight) {
        canvas.height = pixelHeight;
    }

    const ctx = canvas.getContext("2d");

    if (!ctx) return null;

    ctx.setTransform(
        ratio, 0, 0, ratio, 0, 0
    );

    ctx.clearRect(0, 0, width, height);

    return { ctx, width, height };
}

function drawChart(id, series, markers = []) {
    const canvas = prepareCanvas(id);

    if (!canvas) return;

    const { ctx, width, height } = canvas;

    const allPoints = series.flatMap(
        line => line.points
    ).filter(point =>
        Number.isFinite(point.x) &&
        Number.isFinite(point.y)
    );

    if (!allPoints.length) {
        ctx.fillStyle = "#94a3b8";

        ctx.font = "13px sans-serif";

        ctx.textAlign = "center";

        ctx.fillText(
            "Run a simulation to collect market data",
            width / 2,
            height / 2
        );

        return;
    }

    const values = allPoints
        .concat(markers)
        .map(point => point.y)
        .filter(Number.isFinite);

    const left = 78;

    const right = Math.max(
        left + 1,
        width - 20
    );

    const top = 18;

    const bottom = Math.max(
        top + 1,
        height - 32
    );

    let minY = Math.min(...values);

    let maxY = Math.max(...values);

    const padding = Math.max(
        (maxY - minY) * 0.12,
        0.01
    );

    minY -= padding;
    maxY += padding;

    const xValues = allPoints.map(
        point => point.x
    );

    const minX = Math.min(...xValues);

    const maxX = Math.max(
        minX + 1,
        ...xValues
    );

    const x = value =>
        left +
        (value - minX) /
        (maxX - minX) *
        (right - left);

    const y = value =>
        bottom -
        (value - minY) /
        (maxY - minY) *
        (bottom - top);

    ctx.font = "11px sans-serif";

    for (let i = 0; i <= 4; i++) {
        const value =
            minY + (maxY - minY) * i / 4;

        const position = y(value);

        ctx.strokeStyle = "#243247";

        ctx.lineWidth = 1;

        ctx.beginPath();

        ctx.moveTo(left, position);

        ctx.lineTo(right, position);

        ctx.stroke();

        ctx.fillStyle = "#94a3b8";

        ctx.textAlign = "right";

        ctx.fillText(
            value.toFixed(2),
            left - 8,
            position + 4
        );
    }

    for (let i = 0; i <= 4; i++) {
        const value =
            minX + (maxX - minX) * i / 4;

        ctx.fillStyle = "#94a3b8";

        ctx.textAlign = "center";

        ctx.fillText(
            Math.round(value),
            x(value),
            bottom + 18
        );
    }

    ctx.save();

    ctx.beginPath();

    ctx.rect(
        left,
        top,
        right - left,
        bottom - top
    );

    ctx.clip();

    // Draw the flagship last so its curve remains visible.

    const orderedSeries = [...series].sort(
        (a, b) =>
            Number(Boolean(a.flagship)) -
            Number(Boolean(b.flagship))
    );

    orderedSeries.forEach(line => {
        const points = line.points.filter(
            point =>
                Number.isFinite(point.x) &&
                Number.isFinite(point.y)
        );

        if (!points.length) return;

        ctx.strokeStyle = line.color;

        ctx.fillStyle = line.color;

        ctx.lineWidth = line.flagship
            ? 2.8
            : 1.5;

        ctx.globalAlpha = line.flagship
            ? 1
            : 0.85;

        ctx.lineJoin = "round";

        ctx.lineCap = "round";

        ctx.beginPath();

        points.forEach((point, index) => {
            if (index === 0) {
                ctx.moveTo(
                    x(point.x),
                    y(point.y)
                );

            } else {
                ctx.lineTo(
                    x(point.x),
                    y(point.y)
                );
            }
        });

        ctx.stroke();

        if (points.length === 1) {
            const point = points[0];

            ctx.beginPath();

            ctx.arc(
                x(point.x),
                y(point.y),
                3,
                0,
                Math.PI * 2
            );

            ctx.fill();
        }
    });

    ctx.globalAlpha = 1;

    markers.forEach(marker => {
        if (
            !Number.isFinite(marker.x) ||
            !Number.isFinite(marker.y)
        ) {
            return;
        }

        ctx.fillStyle = marker.color;

        ctx.beginPath();

        ctx.arc(
            x(marker.x),
            y(marker.y),
            3,
            0,
            Math.PI * 2
        );

        ctx.fill();
    });

    ctx.restore();
}

function renderCharts(data) {
    const history = data.history || [];

    const marketPoints = history.map(event => ({
        x: event.step,
        y: event.mid
    }));

    const markers = [];

    history.forEach(event => {
        const fill = event.fills?.[FLAGSHIP];

        if (fill && Number.isFinite(fill.price)) {
            markers.push({
                x: event.step,
                y: fill.price,
                color: fill.side === "buy"
                    ? "#2dd4a0"
                    : "#fb6476"
            });
        }
    });

    drawChart(
        "market-chart",
        [{
            color: "#38bdf8",
            points: marketPoints
        }],
        markers
    );

    text(
        "chart-range",
        history.length
            ? `Observed events ${history[0].step}-` +
              `${history.at(-1).step}`
            : "Waiting for market data"
    );

    const equitySeries = Object.entries(data.traders)
        .map(([model, trader]) => {
            const values =
                trader.equity_history || [];

            const finalIndex =
                data.step + (data.stopped ? 1 : 0);

            const firstIndex = Math.max(
                0,
                finalIndex - values.length + 1
            );

            return {
                model,

                flagship: model === FLAGSHIP,

                color:
                    MODEL_COLORS[model] || "#94a3b8",

                points: values.map(
                    (value, index) => ({
                        x: firstIndex + index,
                        y: value
                    })
                ).filter(
                    point => Number.isFinite(point.y)
                )
            };
        });

    drawChart(
        "equity-chart",
        equitySeries
    );
}

/* SESSION EXPORT */

function exportSession() {
    if (!state) {
        showError("No session data available.");
        return;
    }

    const payload = {
        exported_at: new Date().toISOString(),

        engine: "NEXUS-MM",

        flagship: FLAGSHIP,

        simulation_only: true,

        strategy_count:
            Object.keys(state.traders).length,

        strategy_names: MODEL_NAMES,

        session: state
    };

    const blob = new Blob(
        [JSON.stringify(payload, null, 2)],
        { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");

    link.href = url;

    link.download =
        `nexus-mm-seed-${state.seed}-` +
        `step-${state.step}.json`;

    document.body.appendChild(link);

    link.click();

    link.remove();

    setTimeout(
        () => URL.revokeObjectURL(url),
        1000
    );
}

/* EVENT BINDINGS */

function bind(id, callback) {
    const element = $(id);

    if (element) {
        element.addEventListener(
            "click",
            callback
        );
    }
}

function bindControls() {
    bind("start-btn", start);

    bind(
        "run-500-btn",
        () => runExperiment(false)
    );

    bind(
        "experiment-btn",
        () => runExperiment(true)
    );

    bind("pause-btn", pauseByUser);

    bind(
        "step-btn",
        () => {
            if (
                !busy &&
                !running &&
                !experimentActive &&
                !attackPending &&
                !stopRequested &&
                connected &&
                !state?.stopped
            ) {
                command(
                    "/api/step",
                    { count: 1 }
                );
            }
        }
    );

    bind("reset-btn", reset);

    bind("stop-btn", emergencyStop);

    bind("export-btn", exportSession);

    document.querySelectorAll(".attack-card")
        .forEach(card => {
            card.addEventListener(
                "click",
                () => injectAttack(card.dataset.attack)
            );
        });

    let resizeTimer = null;

    window.addEventListener("resize", () => {
        clearTimeout(resizeTimer);

        resizeTimer = setTimeout(() => {
            if (state) {
                renderCharts(state);
            }
        }, 100);
    });
}

/* INITIALIZATION */

async function initialize() {
    bindControls();

    updateControls();

    try {
        const initialState = await api("/api/state");

        validateState(initialState);

        state = initialState;

        connected = true;

        $("seed-input").value = state.seed;

        badge(
            "connection-status",
            "Connected",
            "online"
        );

        clearError();

        render(state);

    } catch (error) {
        connected = false;

        badge(
            "connection-status",
            "Disconnected",
            "offline"
        );

        showError(
            `Cannot connect to the arena: ${error.message}`
        );

    } finally {
        updateControls();
    }
}

initialize();