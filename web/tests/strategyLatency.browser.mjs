import assert from 'node:assert/strict';
import {readFile, writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createGame, open} from './browser-support.mjs';

// Run twice with the same AOR_BROWSER_ARTIFACTS directory, first AOR_STRATEGY_POLICY=false,
// then enabled. AOR_WEB_DIR points the installed Ktor server at the production web/dist.
const {AOR_BROWSER_ARTIFACTS, AOR_STRATEGY_POLICY, AOR_WEB_DIR, MAP_API_URL} = process.env;
assert(AOR_WEB_DIR, 'Use AOR_WEB_DIR to serve the production browser build.');
const candidate = AOR_STRATEGY_POLICY !== 'false';
const label = candidate ? 'strategy' : 'incumbent';
const reportPath = name => join(AOR_BROWSER_ARTIFACTS, name + '-latency.json');
const baseline = candidate ? JSON.parse(await readFile(reportPath('incumbent'), 'utf8')) : null;

// Retain only timing, decision type and counts. Never export job inputs, commands or credentials.
function observe() {
    const jobs = [];
    let started = 0;
    window.Worker = class extends window.Worker {
        postMessage(input, ...args) {
            const start = performance.now();
            const job = {type: input.observation?.decision ?? 'agreement', start};
            jobs.push(job);
            this.addEventListener('message', ({data}) => {
                if (data.id !== input.id || data.error) job.error = data.error ?? 'Unexpected reply ID';
                else job.ms = performance.now() - start;
            }, {once: true});
            super.postMessage(input, ...args);
        }
    };
    const fetch = window.fetch.bind(window);
    window.fetch = (url, init) => {
        if (url === '/api' + location.pathname + '/commands') started = performance.now();
        return fetch(url, init);
    };
    // The private bid can leave the revision unchanged until all seats have submitted.
    // Wait for the next public revision with a rendered human decision, including refresh.
    window.handoff = async revision => {
        const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
        while (Number(document.querySelector('.game-table')?.dataset.revision ?? -1) <= revision ||
                !document.querySelector('.decision-panel[data-action-ready="true"]') ||
                document.querySelector('.save-status')) {
            document.querySelector('.bot-card-continue:not(:disabled)')?.click();
            const error = document.querySelector('.decision-panel .error');
            if (error) throw Error(error.textContent);
            await frame();
        }
        await frame();
        const ms = performance.now() - started;
        const decisions = jobs.filter(job => job.start >= started && job.type !== 'agreement');
        return {ms, decisions: decisions.length};
    };
    // Human control during a sealed bid can return while another seat's job is in flight.
    // Close the sample at handoff and let that specific batch finish before checking it.
    window.workerReport = async () => {
        const batch = jobs.slice();
        const deadline = performance.now() + 10_000;
        while (batch.some(job => !job.error && job.ms == null) && performance.now() < deadline) {
            await new Promise(resolve => requestAnimationFrame(resolve));
        }
        return batch;
    };
}

const page = await open('about:blank');
const click = async selector => {
    await page.wait(`document.querySelector('${selector}:not(:disabled)')`, 'enabled ' + selector);
    await page.evaluate(`document.querySelector('${selector}').click()`);
};

async function humanAction(state) {
    const {commands, bidMax} = state.legalChoices;
    if (commands.includes('buy-tokens')) {
        // Act late so the browser handles several consecutive card and purchase decisions.
        await page.fill('#bid', String(bidMax));
        await click('.bid-action');
    } else if (commands.some(command => command.startsWith('choose-'))) {
        await click('.capital-choices > button.secondary');
        await click(commands[0].startsWith('choose-capital') ? '.capital-confirmation' : '.turn-confirmation');
    } else if (commands.includes('pass')) {
        await click('.pass-action');
        if (await page.evaluate(`document.querySelector('dialog[open]')?.textContent.includes('Pass anyway?')`)) {
            await page.click('Pass anyway');
        }
    } else if (commands.some(command => command.startsWith('stabilize '))) {
        await click('.simple-action');
    } else {
        return false;
    }
    return true;
}

async function sample(count) {
    const game = await createGame(1, {bots: Array.from({length: count - 1}, () => ({}))});
    const [viewer] = game.links;
    const opening = await game.send(viewer, 'bid-capital 0');
    const version = opening.automation.players[0].policyVersion;
    assert.equal(version === 'aor-hard-2026-12-23-1', candidate, 'Check the selected controller');
    await page.send('Network.clearBrowserCache');
    await page.send('Page.navigate', {url: MAP_API_URL + viewer.path});
    await page.wait(`location.pathname === '/games/${game.created.gameId}' && window.handoff`, 'new bot room');
    const handoff = revision => page.evaluate(`window.handoff(${revision})`);
    const cold = await handoff(opening.revision);
    assert(cold.decisions >= count - 1, 'Every opponent made its opening bid on a cold worker');
    const sequences = [cold];
    for (let step = 0; step < 60; step++) {
        const state = await game.snapshot(viewer);
        if (state.game.turnNumber >= 3) break;
        assert(state.prompt?.players.includes(viewer.id), 'The human has control at handoff');
        const timed = await humanAction(state);
        // Advance rare event interruptions outside timing, still using only current offers.
        if (!timed) await game.send(viewer, state.legalChoices.commands[0]);
        const next = await handoff(state.revision);
        if (timed && next.decisions) sequences.push(next);
    }
    const jobs = await page.evaluate('window.workerReport()');
    assert.deepEqual(jobs.filter(job => !Number.isFinite(job.ms)), [], 'Every worker job completed');
    assert(jobs.some(job => job.type === 'buy-tokens'), 'Exercise token purchases');
    assert(jobs.some(job => job.type === 'purchase-advances'), 'Exercise advance purchases');
    return {count, version, sequences, jobs};
}

function timings(samples) {
    assert(samples.length, 'Expected latency samples');
    const sorted = samples.map(row => row.ms).sort((a, b) => a - b);
    const percentile = p => Math.round(sorted[Math.ceil(p * sorted.length) - 1]);
    return {samples: sorted.length, p50: percentile(.5), p95: percentile(.95), p99: percentile(.99), max: percentile(1)};
}

const report = {};
try {
    await page.send('Page.enable');
    await page.send('Network.enable');
    await page.send('Page.addScriptToEvaluateOnNewDocument', {source: `(${observe})();`});
    for (const [device, width, height, throttle] of [['desktop', 1440, 980, 1], ['phone', 390, 844, 4]]) {
        await page.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: device === 'phone'});
        await page.send('Emulation.setCPUThrottlingRate', {rate: throttle});
        const games = [];
        for (let round = 0; round < 5; round++) {
            for (const count of [3, 4, 5, 6]) games.push(await sample(count));
        }
        const sequences = games.flatMap(game => game.sequences);
        const stats = {
            cold: timings(games.map(game => game.sequences[0])),
            handoff: timings(sequences),
            serial: timings(sequences.filter(row => row.decisions > 1)),
            worker: timings(games.flatMap(game => game.jobs)),
            warmWorker: timings(games.flatMap(game => game.jobs.slice(1))),
        };
        report[device] = {width, height, throttle, stats, games};
        console.log(label, device, 'local latency in ms', stats);
        await writeFile(reportPath(label), JSON.stringify(report, null, 2));
        if (baseline) {
            assert(stats.worker.max < 3000, 'Worker exceeded the 3-second soft limit');
            for (const metric of ['cold', 'handoff', 'serial']) {
                const extra = stats[metric].p95 - baseline[device].stats[metric].p95;
                assert(extra <= 2000, `${device} ${metric} added ${extra} ms at p95`);
            }
        }
    }
} finally {
    page.ws.close();
}
