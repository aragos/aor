import assert from 'node:assert/strict';
import {join} from 'node:path';
import {open} from './browser-support.mjs';

const api = process.env.MAP_API_URL;
const web = process.env.MAP_WEB_URL;
const cdp = process.env.MAP_CDP_URL;
const page = await open(web);
let second;
const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
let gameId, token;
async function state() {
    const response = await fetch(`${api}/api/games/${gameId}`, {headers: {Authorization: `Bearer ${token}`}});
    assert(response.ok, await response.clone().text());
    return response.json();
}
async function waitState(predicate, description) {
    for (let attempt = 0; attempt < 150; attempt++) {
        const snapshot = await state();
        if (predicate(snapshot)) return snapshot;
        await pause(100);
    }
    throw new Error(`Timed out: ${description}`);
}
async function send(command) {
    const snapshot = await state();
    const response = await fetch(`${api}/api/games/${gameId}/commands`, {
        method: 'POST', headers: {'Content-Type': 'application/json', Authorization: `Bearer ${token}`},
        body: JSON.stringify({expectedRevision: snapshot.revision, expectedSubmissionVersion: snapshot.submissionVersion,
            operationId: crypto.randomUUID(), command}),
    });
    assert(response.ok, `Rejected ${command}: ${await response.clone().text()}`);
    return response.json();
}
const click = selector => page.evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);

async function openBotRoom(count, version, options = {}) {
    const response = await fetch(api + '/api/games', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({players: ['Ada'], bots: Array.from({length: count - 1}, () => ({})), options}),
    });
    assert.equal(response.status, 201);
    const created = await response.json();
    gameId = created.gameId;
    const playerPath = created.links[0].path;
    token = new URLSearchParams(playerPath.split('#')[1]).get('token');
    await page.send('Page.navigate', {url: web + playerPath});
    const opening = await waitState(snapshot => snapshot.submitted.length === count - 1,
        'the released ' + count + '-player worker submits the private opening bids');
    assert(opening.automation.players.every(bot => bot.policyVersion === version));
    assert.equal(opening.game.rules.map, options.map === 'european' ? 'EUROPEAN' : 'STANDARD');
}

async function verifyOpeningTokenPurchases(marketBids) {
    await page.evaluate(`window.observeTokenBids = true`);
    await send('bid-capital 40');
    const choosing = await waitState(snapshot => snapshot.legalChoices.commands.includes('choose-capital venice'),
        'the human can assign the first capital');
    assert.equal(choosing.game.stage, 'CAPITAL_CHOICE');
    await send('choose-capital venice');
    const sealed = await waitState(snapshot => snapshot.game.stage === 'TOKEN_PURCHASE' &&
        snapshot.submitted.length === 3, 'all three workers submit their token purchases');
    assert.deepEqual(sealed.game.revealedTokenPurchases, {});
    const revealed = await send('buy-tokens 0');
    const bids = await page.evaluate('window.observedTokenBids');
    assert.equal(Object.values(bids.jobs).some(job => Object.keys(job.responses).length > 0), marketBids,
        'The live setup determines whether workers receive market bid replacements');
    for (const bot of sealed.automation.players) {
        const job = bids.jobs[bot.id];
        const baseline = bids.workers[bot.id];
        assert(job && baseline, 'Capture the real job and worker decision for every automated seat');
        const command = job.responses[baseline] ?? baseline;
        assert(job.candidates.includes(command), 'Every accepted bid belongs to the seat’s legal offers');
        assert.equal(command, 'buy-tokens ' + revealed.game.revealedTokenPurchases[bot.id]);
    }
}

try {
    await page.send('Page.enable');
    await page.send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 980, deviceScaleFactor: 1, mobile: false});
    await page.send('Page.addScriptToEvaluateOnNewDocument', {source: `
        window.botWorkerInputs = [];
        window.observedTokenBids = {jobs: {}, workers: {}};
        window.holdBotComputation = false;
        const originalFetch = window.fetch;
        window.fetch = async (input, init) => {
            const response = await originalFetch(input, init);
            if (window.observeTokenBids && response.ok && String(input).includes('/bots/')) {
                const work = await response.clone().json();
                for (const job of work.observations ?? []) {
                    if (job.observation.decision !== 'buy-tokens') continue;
                    window.observedTokenBids.jobs[job.seat] = {responses: job.commandResponses ?? {},
                        candidates: job.observation.candidates.map(candidate => candidate.command)};
                }
            }
            return response;
        };
        const OriginalWorker = window.Worker;
        window.Worker = class extends OriginalWorker {
            postMessage(input, ...args) {
                window.botWorkerInputs.push(structuredClone(input));
                if (window.observeTokenBids && input.observation?.decision === 'buy-tokens') {
                    this.addEventListener('message', event => {
                        if (event.data.id === input.id)
                            window.observedTokenBids.workers[input.observation.playerId] = event.data.command;
                    }, {once: true});
                }
                if (!window.holdBotComputation) super.postMessage(input, ...args);
            }
        };
    `});
    await page.send('Page.navigate', {url: web + '/play'});
    await page.wait(`document.querySelector('#names')`, 'local creation form');
    await page.fill('#game-name', 'A human and two local opponents');
    await page.fill('#names', 'Ada');
    assert.equal(await page.evaluate(`document.querySelector('.automated-opponents .bot-phase-option')`), null);
    await page.click('Add automated opponent');
    await page.click('Add automated opponent');
    await click('.automated-opponents .bot-phase-option input');
    assert.equal(await page.evaluate(`document.querySelectorAll('.automated-opponents select').length`), 0);
    assert.match(await page.evaluate(`document.querySelector('.automated-opponents').textContent`), /experimental.*Latest update: aor-hard-/);
    assert.equal(await page.evaluate('window.botWorkerInputs.length'), 0, 'Game setup does not load a model');
    await page.evaluate(`document.querySelector('.creation-settings').open = true`);
    await page.click('Friendly game');
    assert.equal(await page.evaluate(`document.querySelector('.automated-opponents').textContent.includes('3 of 6 seats')`), true);
    await page.click('Create game');
    await page.wait(`document.querySelectorAll('.seat-links a').length === 1`, 'only the human receives a private seat link');
    const path = await page.evaluate(`document.querySelector('.seat-links a').getAttribute('href')`);
    gameId = /^\/games\/([^#]+)/.exec(path)[1];
    token = new URLSearchParams(path.split('#')[1]).get('token');
    await page.send('Page.navigate', {url: web + path});
    await page.send('Page.bringToFront');
    await page.wait(`document.querySelector('#bid')`, 'human capital bid');
    await page.fill('#bid', '7');
    await waitState(snapshot => snapshot.submitted.length === 2, 'both client workers submit their sealed bids');
    await page.wait(`document.querySelectorAll('.player-status').length === 2`, 'private submissions appear through ordinary polling');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '7', 'Bot writes and polling preserve the human draft');
    const initial = await state();
    assert.equal(initial.game.players.length, 3);
    assert.deepEqual(initial.automation.players.map(player => player.difficulty), ['HARD', 'HARD']);
    assert.equal(initial.automation.canControl, true);
    assert.equal(initial.automation.pauseAfterPhase, true, "Creation persists phase reviews");
    assert.equal(initial.game.hand.length, initial.game.players[0].handCount, 'The human snapshot contains only the human hand');
    const inputs = await page.evaluate('window.botWorkerInputs');
    assert(inputs.length >= 2, 'Real Kotlin worker chooses moves for both automated seats');
    assert(inputs.every(input => input.observation.playerId !== initial.viewerId));
    assert(inputs.every(input => input.policyVersion === initial.automation.players[0].policyVersion));
    assert(inputs.every(input => Object.keys(input).sort().join(',') === 'difficulty,finish,id,initiative,observation,policyVersion,seed'), 'Workers receive no authorization, other-seat views or transport receipts');

    await click('#tool-configuration');
    await page.click('Pause automated opponents');
    await waitState(snapshot => snapshot.automation.paused, 'pause is durable');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '7', 'Pausing does not clear a valid bid draft');
    await page.wait(`document.querySelector('.bot-activity-shortcut')`, 'Activity shortcut for the pause');
    await click('.tool-close');
    await page.click('View activity');
    await page.evaluate(`document.querySelector('.bot-phase-pause button').scrollIntoView({block: 'nearest'})`);
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'automated-opponents-desktop.png'));
    await page.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await page.wait(`document.querySelector('#tab-players')`, 'phone Players workspace');
    await page.evaluate(`document.querySelector('.bot-phase-pause button').scrollIntoView({block: 'nearest'})`);
    assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true, 'Automated controls fit on a phone');
    assert.equal(await page.evaluate(`(() => {
        const button = document.querySelector('.bot-phase-pause button').getBoundingClientRect();
        return Boolean(document.elementFromPoint(button.x + button.width / 2, button.y + button.height / 2)?.closest('.bot-phase-pause'));
    })()`), true, 'The automation control is reachable after scrolling Activity');
    assert.equal(await page.evaluate(`document.querySelector('.game-name').getBoundingClientRect().right <= document.querySelector('#tool-personal').getBoundingClientRect().left + 1`), true, 'Long game names leave space for the player name');
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'automated-opponents-phone.png'));
    await page.send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 980, deviceScaleFactor: 1, mobile: false});
    await page.wait(`!document.querySelector('#tab-players')`, 'desktop layout returns');
    await page.wait(`document.querySelector('.bot-phase-pause button')?.textContent === 'Resume automated opponents' && !document.querySelector('.bot-phase-pause button').disabled`, 'paused snapshot and control are settled');
    // A direct refresh can lose its result to a newer poll. Retain the paused representation
    // deliberately, then require the ordinary conditional read to reconcile the control change.
    await page.evaluate(`(async () => {
        const originalFetch = window.fetch;
        window.restoreBotSnapshotFetch = () => {window.fetch = originalFetch;};
        const snapshotPath = ${JSON.stringify('/api/games/')} + ${JSON.stringify(gameId)};
        const pausedResponse = await originalFetch(snapshotPath, {headers: {Authorization: ${JSON.stringify(`Bearer ${token}`)}}});
        const pausedBody = await pausedResponse.text();
        if (!JSON.parse(pausedBody).automation.paused) throw new Error('The cached automation snapshot must be paused.');
        window.botMissNextResumeRefresh = true;
        window.botMissedResumeRefreshes = 0;
        window.botConditionalAutomationReads = [];
        window.fetch = async (input, init) => {
            const response = await originalFetch(input, init);
            if (String(input) !== snapshotPath || init?.method === 'POST') return response;
            const conditional = new Headers(init?.headers).has('If-None-Match');
            if (!conditional && window.botMissNextResumeRefresh) {
                window.botMissNextResumeRefresh = false;
                window.botMissedResumeRefreshes++;
                return new Response(pausedBody, {status: 200, headers: pausedResponse.headers});
            }
            if (conditional && window.botMissedResumeRefreshes) {
                window.botConditionalAutomationReads.push({status: response.status,
                    automation: response.ok ? (await response.clone().json()).automation : null});
            }
            return response;
        };
    })()`);
    await page.click('Resume automated opponents');
    await waitState(snapshot => !snapshot.automation.paused, 'explicit resume');
    await page.wait(`window.botMissedResumeRefreshes === 1`, 'resume direct refresh deliberately retains the cached paused snapshot');
    try {
        await page.wait(`window.botConditionalAutomationReads.some(read => read.status === 200 && read.automation?.paused === false)`, 'ordinary conditional polling recovers the resumed automation view');
    } catch (failure) {
        console.log('Resume polling diagnostics', {automation: (await state()).automation,
            reads: await page.evaluate('window.botConditionalAutomationReads'),
            controls: await page.evaluate(`document.querySelector('.bot-controls').textContent`)});
        throw failure;
    }
    await page.wait(`document.querySelector('.bot-controls button')?.textContent === 'Pause automated opponents' && !document.querySelector('.bot-controls button').disabled`, 'resumed UI recovers after the missed direct refresh');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '7', 'Automation polling preserves the prepared human bid');
    await page.evaluate('window.restoreBotSnapshotFetch()');
    await click('#tab-map');

    second = await open(web + path);
    await second.wait(`document.querySelector('.bot-controls')`, 'second StrictMode game mount');
    await second.evaluate(`document.querySelector('#tool-configuration').click()`);
    await second.wait(`document.querySelector('.bot-controls').textContent.includes('another browser tab')`, 'single lease excludes a second tab');
    await second.click('Run automated opponents here');
    await page.send('Page.bringToFront');
    await click('#tool-configuration');
    try {
        await page.wait(`document.querySelector('.bot-controls').textContent.includes('another browser tab') || document.querySelector('.bot-controls').textContent.includes('stopped')`, 'old runner stops after explicit takeover');
    } catch (failure) {
        console.log('Takeover diagnostics', {automation: (await state()).automation,
            original: await page.evaluate(`document.querySelector('.bot-controls').textContent`),
            second: await second.evaluate(`document.querySelector('.bot-controls').textContent`)});
        throw failure;
    }
    await page.wait(`(() => {
        const button = document.querySelector('.bot-controls button');
        if (!button || button.disabled ||
            !['Run automated opponents here', 'Resume automated opponents'].includes(button.textContent)) return false;
        button.click();
        return true;
    })()`, 'reclaim the runner with the currently available control');
    await fetch(`${cdp}/json/close/${second.target.id}`);
    second.ws.close(); second = null;
    await page.send('Page.bringToFront');

    await page.wait(`(() => {
        const toggle = document.querySelector('.bot-phase-option input');
        return toggle?.offsetWidth > 0 && !toggle.disabled &&
            document.querySelector('.bot-controls button')?.textContent === 'Pause automated opponents';
    })()`, 'phase pause is available after the lease transfer');
    assert.equal(await page.evaluate(`document.querySelector('.bot-phase-option input').checked`), true);
    await click('.bot-phase-option input');
    await waitState(snapshot => !snapshot.automation.pauseAfterPhase, 'the creator can disable the creation setting');
    await page.wait(`!document.querySelector('.bot-phase-option input').checked && !document.querySelector('.bot-phase-option input').disabled`, 'the disabled setting appears');
    await click('.bot-phase-option input');
    await waitState(snapshot => snapshot.automation.pauseAfterPhase, 'phase pause setting is durable');
    await page.wait(`document.querySelector('.bot-phase-option input').checked`, 'saved setting appears');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '7', 'Saving the setting preserves the bid draft');
    assert.equal((await state()).automation.paused, false, 'Unrevealed bids do not pause bots');
    await click('.tool-close');
    await click('.bid-action');
    const phasePause = await waitState(snapshot => snapshot.automation.pausedAfterPhase === 'BIDDING', 'capital bids reveal and automation pauses at the phase boundary');
    assert(phasePause.prompt?.players.includes(phasePause.viewerId), 'the human chooses the first capital');
    await page.wait(`document.querySelector('.decision-panel[data-action-ready="true"]')`, 'the human capital choice appears');
    assert.equal(await page.evaluate(`document.querySelector('.bot-phase-pause, .bot-activity-shortcut')`), null,
        'The pause controls are absent while the human has a move');
    const capitalCommand = phasePause.legalChoices.commands.find(command => command.startsWith('choose-capital '));
    assert(capitalCommand);
    await send(capitalCommand);
    const seatPause = await waitState(snapshot => snapshot.automation.pausedAfterPlayer, 'human move resumes automation until the first automated capital choice');
    const capital = seatPause.game.players.find(player => player.id === seatPause.automation.pausedAfterPlayer).capital;
    assert(capital);
    await page.wait(`(() => {
        const label = document.querySelector('.bot-phase-pause .identity-label');
        return label?.querySelector('svg') && label.textContent.toLowerCase() === ${JSON.stringify(capital)};
    })()`, 'the pause identifies the automated seat by its chosen capital and symbol');
    assert.equal(await page.evaluate(`document.querySelector('.bot-phase-pause button').closest('#workspace-activity')?.hidden`), true, 'Resume belongs to the activity workspace');
    await page.wait(`document.querySelector('.bot-activity-shortcut')`, 'Activity shortcut for the pause');
    await page.click('View activity');
    await page.wait(`document.querySelector('#tab-activity')?.getAttribute('aria-selected') === 'true' && !document.querySelector('#workspace-activity').hidden`, 'activity shortcut opens the activity workspace');
    assert.equal(await page.evaluate(`!document.querySelector('.bot-controls button')`), true, 'The phase pause has one Resume action');
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'automated-phase-pause-desktop.png'));
    await page.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await page.wait(`(() => {
        const button = document.querySelector('.bot-phase-pause button:last-child').getBoundingClientRect();
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
            document.elementFromPoint(button.x + button.width / 2, button.y + button.height / 2)?.closest('.bot-phase-pause');
    })()`, 'Resume is visible and reachable on a phone');
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'automated-phase-pause-phone.png'));
    await page.click('Resume automated opponents');
    const nextPause = await waitState(snapshot => snapshot.automation.pausedAfterPlayer &&
        snapshot.automation.pausedAfterPlayer !== seatPause.automation.pausedAfterPlayer, 'Resume reaches the next seat’s pause');
    assert(nextPause.automation.pauseAfterPhase);
    await page.send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 980, deviceScaleFactor: 1, mobile: false});
    await page.wait(`!document.querySelector('#tab-players') && document.querySelector('.decision-panel[data-action-ready="true"]') && !document.querySelector('.bot-phase-pause')`, 'the next human action hides the pause in the activity workspace');
    await click('.bot-phase-option input');
    await waitState(snapshot => !snapshot.automation.pauseAfterPhase, 'creator can restore continuous play');
    await click('#tab-map');
    assert.equal(phasePause.events.filter(event => event.kind === 'BID_CAPITAL').length, 3);
    for (let step = 0; step < 30; step++) {
        const snapshot = await state();
        if (snapshot.game.stage === 'TOKEN_PURCHASE') break;
        if (snapshot.prompt?.players.includes(snapshot.viewerId)) {
            const command = snapshot.legalChoices.commands.find(command => command.startsWith('choose-capital '));
            assert(command, `Human setup decision has a capital command: ${snapshot.prompt.messageId}`);
            await send(command);
        } else await pause(150);
    }
    const tokenStage = await waitState(snapshot => snapshot.game.stage === 'TOKEN_PURCHASE' && snapshot.submitted.length === 2, 'bots navigate capital choices and token purchases');
    await page.wait(`document.querySelector('#bid') && document.querySelector('#purchase-preview')`, 'human token decision');
    await page.fill('#bid', '11');
    await page.wait(`document.querySelector('#purchase-preview').textContent.includes('Cash remaining')`, 'live token quote');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '11');
    const beforeHeld = await page.evaluate('window.botWorkerInputs.length');
    await page.evaluate('window.holdBotComputation = true');
    await send(`buy-tokens ${tokenStage.legalChoices.bidMax}`);
    await page.wait(`window.botWorkerInputs.length > ${beforeHeld}`, 'an actual next bot decision is pending in the worker');
    const rewound = await send('undo');
    assert.equal(rewound.automation.paused, true, 'History rewind revokes local automation');
    const restored = rewound.revision;
    await page.evaluate('window.holdBotComputation = false');
    assert.equal(rewound.automation.pausedAfterPhase, null, 'A rewind pause has no phase label');
    await page.wait(`document.querySelector('.bot-activity-shortcut')`, 'Activity shortcut for the pause');
    await page.click('View activity');
    await page.wait(`document.querySelector('.bot-phase-pause')?.textContent.includes('paused') &&
        document.querySelector('.bot-phase-pause button')?.offsetWidth > 0`, 'history pause can be resumed from Activity');
    assert.equal(await page.evaluate(`!document.querySelector('.bot-controls button')`), true, 'The rewind pause has one Resume action');
    await pause(1200);
    assert.equal((await state()).revision, restored, 'Obsolete worker work cannot recreate undone play');
    await page.click('Resume automated opponents');
    await waitState(snapshot => !snapshot.automation.paused && snapshot.submitted.length === 2, 'resumption computes fresh private submissions');

    await page.evaluate(`document.querySelector('#tool-configuration').click()`);
    await click('.abandon-game');
    await page.wait(`document.querySelector('dialog[open]')?.textContent.includes('ends it immediately')`, 'solo abandonment explains the actual final consequence');
    assert.equal(await page.evaluate(`document.querySelector('dialog[open]').textContent.includes('all automated opponents')`), true);
    await page.click('Agree and abandon game');
    await waitState(snapshot => snapshot.status === 'ABANDONED', 'creator consent includes separate bot agreements');
    await page.wait(`document.querySelector('.bot-controls').textContent.includes('ended')`, 'terminal automation status');
    assert.equal(await page.evaluate(`document.querySelector('.bot-controls button') === null`), true, 'Closed games expose no automation mutation');
    for (const [count, version] of [
        [3, 'aor-hard-2026-12-19-1'],
        [4, 'aor-hard-2026-12-19-1'],
        [5, 'aor-hard-2026-11-30-1'],
        [6, 'aor-hard-2026-12-01-1'],
    ]) {
        await openBotRoom(count, version);
        if (count === 4) await verifyOpeningTokenPurchases(false);
    }
    await openBotRoom(3, 'aor-hard-2026-12-02-1', {map: 'european'});
    await openBotRoom(4, 'aor-hard-2026-12-07-1', {map: 'european', 'deck-modification': 'enabled'});
    await verifyOpeningTokenPurchases(true);
    await openBotRoom(4, 'aor-hard-2026-12-19-1', {map: 'european'});
    await verifyOpeningTokenPurchases(true);
    console.log('Local automated opponents passed: fixed-Hard creation, versioned worker decisions, private bids, draft preservation, single-tab lease/takeover, setup and token flow, pending-worker rewind, explicit resume, phone layout and final abandonment.');
} finally {
    page.ws.close();
    if (second) {second.ws.close(); await fetch(`${cdp}/json/close/${second.target.id}`);}
}
