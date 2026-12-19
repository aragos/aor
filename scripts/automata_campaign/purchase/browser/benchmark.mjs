import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync, readdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {join} from 'node:path';
import {hardCheckpoint} from '../../../../web/src/ai/hardCheckpoints.ts';

// Resolve an existing Playwright installation, optionally from NODE_PATH.
const {chromium} = createRequire(import.meta.url)('playwright');
const [modelPath, fixturesPath] = process.argv.slice(2);
const modelBytes = readFileSync(modelPath);
const {weights, threshold} = JSON.parse(modelBytes);
const fixtures = readFileSync(fixturesPath, 'utf8');
const hash = value => createHash('sha256').update(value).digest('hex');
const checkpoints = ['aor-hard-2026-12-02-1', 'aor-hard-2026-12-07-1'].map(version => {
    const {url, sha256, market} = hardCheckpoint(version, 4);
    const asset = readFileSync(join('web/public', url), 'utf8');
    assert.equal(hash(asset), sha256, 'Unexpected released model');
    return {version, market, asset, sha256};
});

function percentiles(values) {
    assert.ok(values.length > 0 && values.every(Number.isFinite), 'Expected finite observations');
    const ordered = values.toSorted((a, b) => a - b);
    return Object.fromEntries([50, 95, 99].map(p => [
        'p' + p, +ordered[Math.ceil(p * ordered.length / 100) - 1].toFixed(5),
    ]));
}

async function measure(init) {
    const rows = (await (await fetch('/positions')).text()).trim().split('\n').map(JSON.parse);
    const worker = new Worker('/worker.mjs', {type: 'module'});
    function send(packet) {
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => reject(new Error('Worker timed out')), 10000);
            worker.onerror = event => {
                clearTimeout(timer);
                reject(new Error(event.message + ' at ' + event.filename + ' line ' + event.lineno));
            };
            worker.onmessage = event => {
                const duration = performance.now() - start;
                clearTimeout(timer);
                resolve({...event.data, duration});
            };
            const start = performance.now();
            worker.postMessage(packet);
        });
    }

    const modes = ['hard', 'fast', 'plan', 'combined'];
    const samples = [];
    const encoder = new TextEncoder();
    try {
        await send(init);
        for (const [i, row] of rows.entries()) {
            const {game, job, options, nodes, expected, fastProjectionMs, treeProjectionMs} = row;
            const sample = {game, options: options.length, nodes: nodes.length,
                fastProjectionMs, treeProjectionMs, results: {}};
            // Rotate order to distribute warm caches and GC pauses across policies.
            for (let offset = 0; offset < modes.length; offset++) {
                const mode = modes[(i + offset) % modes.length];
                const packet = {mode, job};
                if (mode === 'fast') packet.options = options;
                if (mode === 'plan' || mode === 'combined') packet.nodes = nodes;
                const echo = await send({...packet, echo: true});
                const reply = await send(packet);
                const batch = mode === 'hard' ? reply : await send({...packet, repeats: 64});
                if (!echo.echo || [reply, batch].some(r =>
                    r.command !== expected[mode] || r.hard !== expected.hard)) {
                    throw new Error('Selector mismatch on ' + mode + ' at root ' + i);
                }
                sample.results[mode] = {
                    command: reply.command, bytes: encoder.encode(JSON.stringify(packet)).length,
                    echoMs: echo.duration, computeMs: reply.computeMs,
                    roundTripMs: reply.duration, scoreUs: batch.scoreUs,
                };
            }
            if (game >= 4) samples.push(sample);
        }
    } finally {
        worker.terminate();
    }
    return {samples, warmup: rows.length - samples.length};
}

const library = 'ai/build/dist/js/productionLibrary';
const modules = new Map([['/worker.mjs', readFileSync(new URL('./worker.mjs', import.meta.url))]]);
for (const name of readdirSync(library).filter(name => name.endsWith('.mjs'))) {
    modules.set('/' + name, readFileSync(join(library, name)));
}
const browser = await chromium.launch({channel: 'chrome', headless: true, chromiumSandbox: true,
    executablePath: process.env.CHROME_BIN});
try {
    const page = await browser.newPage();
    // All requests are fulfilled in memory, including imports from the dedicated worker.
    await page.context().route('**/*', route => {
        const {pathname} = new URL(route.request().url());
        if (pathname === '/') return route.fulfill({contentType: 'text/html', body: '<!doctype html>'});
        if (pathname === '/positions') return route.fulfill({contentType: 'text/plain', body: fixtures});
        if (modules.has(pathname)) {
            return route.fulfill({contentType: 'text/javascript', body: modules.get(pathname)});
        }
        return route.abort();
    });
    await page.goto('https://purchase.invalid/');
    const {samples, warmup} = await page.evaluate(measure, {model: {weights, threshold}, checkpoints});
    const games = new Set(samples.map(row => row.game)).size;
    assert.equal(games, 60, 'Expected eligible purchase decisions in every setup');
    const modes = {};
    for (const mode of Object.keys(samples[0].results)) {
        const rows = samples.map(row => row.results[mode]);
        const switches = rows.filter((r, i) => r.command !== samples[i].results.hard.command).length;
        const summary = {switches};
        for (const key of ['bytes', 'echoMs', 'computeMs', 'roundTripMs', 'scoreUs']) {
            if (rows[0][key] != null) summary[key] = percentiles(rows.map(r => r[key]));
        }
        modes[mode] = summary;
    }
    const inputs = {};
    for (const key of ['options', 'nodes', 'fastProjectionMs', 'treeProjectionMs']) {
        inputs[key] = percentiles(samples.map(row => row[key]));
    }
    console.log(JSON.stringify({
        chromium: browser.version(), host: process.platform + '-' + process.arch,
        modelSha256: hash(modelBytes), checkpointSha256: checkpoints.map(c => c.sha256),
        moduleSha256: Object.fromEntries([...modules].map(([name, bytes]) => [name, hash(bytes)])),
        modelBytes: Buffer.byteLength(JSON.stringify({weights, threshold})),
        fixturesSha256: hash(fixtures), commandSha256: hash(JSON.stringify(samples.map(
            row => Object.values(row.results).map(result => result.command)))),
        games, warmup, roots: samples.length, mismatches: 0, inputs, modes,
    }, null, 2));
} finally {
    await browser.close();
}
