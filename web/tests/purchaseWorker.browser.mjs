import assert from 'node:assert/strict';
import {setTimeout as pause} from 'node:timers/promises';
import {createGame, open} from './browser-support.mjs';

// Observe the real worker and accepted commands. Replay each input in the predecessor worker
// only after the handoff, so the comparison does not affect the timed sequence.
function observePurchases() {
    const Worker = window.Worker;
    const fetch = window.fetch.bind(window);
    const offers = new Map();
    const accepted = [];
    let args, choice, coldMillis, started;
    window.Worker = class extends Worker {
        constructor(...options) {
            super(...options);
            args = options;
        }
        postMessage(input) {
            const start = performance.now();
            this.addEventListener('message', ({data}) => {
                if (data.id !== input.id) return;
                const millis = performance.now() - start;
                coldMillis ??= millis;
                if (input.observation?.decision === 'purchase-advances') {
                    choice = {input, raw: data.command, millis};
                }
            }, {once: true});
            super.postMessage(input);
        }
    };
    window.fetch = async (url, init) => {
        const start = performance.now();
        const response = await fetch(url, init);
        if (!response.ok || !String(url).includes('/bots/')) return response;
        if (String(url).endsWith('/commands')) {
            const submission = JSON.parse(init.body);
            const job = offers.get(submission.decisionId);
            if (job) {
                accepted.push({job, submission, ...choice});
                if (started !== undefined) window.purchaseReady = true;
            }
        }
        const work = await response.clone().json();
        for (const job of work.observations ?? []) {
            if (job.observation.decision !== 'purchase-advances') continue;
            if (Object.keys(job.commandResponses ?? {}).length) started ??= start;
            offers.set(job.decisionId, job);
        }
        return response;
    };
    window.purchaseReport = async () => {
        const handoffMillis = performance.now() - started;
        const previous = new Worker(...args);
        const decisions = [];
        try {
            for (const {job, submission, input, raw, millis} of accepted) {
                const baseline = await new Promise((resolve, reject) => {
                    previous.onerror = reject;
                    previous.onmessage = ({data}) => resolve(data.command);
                    previous.postMessage({...input, policyVersion: 'aor-hard-2026-12-02-1'});
                });
                decisions.push({
                    seat: submission.seat, version: input.policyVersion, baseline, raw, millis,
                    timed: 'thinkMillis' in submission,
                    matched: input.seed === job.seed && input.observation.playerId === submission.seat,
                    responses: job.commandResponses ?? {}, command: submission.command,
                    legal: job.observation.candidates.map(candidate => candidate.command),
                });
            }
        } finally {
            previous.terminate();
        }
        return {coldMillis, handoffMillis, decisions};
    };
}

async function playUntilHandoff(game, viewer) {
    for (let step = 0; step < 600; step++) {
        const state = await game.snapshot(viewer);
        if (!state.prompt?.players.includes(viewer.id) || state.submitted.includes(viewer.id)) {
            if (state.game.stage === 'PLAY_CARDS') {
                await page.evaluate("document.querySelector('.bot-card-continue:not(:disabled)')?.click()");
            }
            await pause(75);
            continue;
        }
        // Early buyers often cannot yet afford any advance. Continue to an actual choice.
        if (await page.evaluate('window.purchaseReady')) return state;
        const choices = state.legalChoices.commands;
        // Act last during Purchase to exercise consecutive automated seats.
        const command = state.game.stage === 'BIDDING' ? 'bid-capital 0'
            : state.game.stage === 'TOKEN_PURCHASE' ? `buy-tokens ${state.legalChoices.bidMax}`
            : choices.includes('pass') ? 'pass'
            : choices.includes('stabilize cash') ? 'stabilize cash'
            : choices.includes('stabilize misery') ? 'stabilize misery' : choices[0];
        assert(command, 'A legal human action advances the fixture');
        await game.send(viewer, command);
    }
    assert.fail('The bots did not hand Purchase back to the human.');
}

const page = await open('about:blank');
try {
    await page.send('Page.enable');
    await page.send('Page.addScriptToEvaluateOnNewDocument', {source: `(${observePurchases})();`});
    let alternatives = 0;
    for (const [width, height, mobile] of [[1280, 900, false], [390, 844, true]]) {
        await page.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile});
        for (const count of [3, 4]) {
            const game = await createGame(1, {bots: Array.from({length: count - 1}, () => ({}))});
            const [viewer] = game.links;
            await page.send('Page.navigate', {url: process.env.MAP_WEB_URL + viewer.path});
            const handoff = await playUntilHandoff(game, viewer);
            await page.wait(`document.querySelector('.game-table')?.dataset.revision === '${handoff.revision}'`,
                'human purchase controls at the acknowledged revision');
            const report = await page.evaluate('window.purchaseReport()');
            const seats = new Set(report.decisions.map(row => row.seat));
            assert.deepEqual(seats, new Set(handoff.automation.players.map(bot => bot.id)));
            for (const decision of report.decisions) {
                assert.equal(decision.version, 'aor-hard-2026-12-23-1');
                assert(!decision.timed, 'Ordinary games must not submit timing data.');
                assert(decision.matched, 'The worker receives the same seat and seed as the offered job.');
                assert.equal(decision.raw, decision.baseline);
                assert.equal(decision.command, decision.responses[decision.raw] ?? decision.raw);
                assert(decision.legal.includes(decision.command), 'The response must be offered to this seat.');
                for (const [from, to] of Object.entries(decision.responses)) {
                    assert(decision.legal.includes(from) && decision.legal.includes(to));
                    assert(!from.startsWith('patronize ') && !to.startsWith('patronize '));
                    alternatives++;
                }
            }
            console.log('Purchase worker, milliseconds', {width, count, decisions: report.decisions.length,
                cold: report.coldMillis, maxWorker: Math.max(...report.decisions.map(row => row.millis)),
                firstScoredRequestToDisplayedHandoff: report.handoffMillis});
        }
    }
    assert(0 < alternatives, 'Live offers include scored advance alternatives.');
} finally {
    page.ws.close();
}
