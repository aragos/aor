import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open} from './browser-support.mjs';

// Set the order with ordinary bids, then hand the lease to the real browser worker.
// The second human observes the public replies independently of the creator.
async function cardTable(order) {
    const game = await createGame(2, {bots: [{}, {}], options: {'initial-card': 'commodity-only'}});
    const [creator, observer] = game.links;
    const [first, last] = (await game.snapshot(creator)).automation.players;
    const runnerId = crypto.randomUUID();
    async function post(path, body) {
        const response = await fetch(process.env.MAP_API_URL + '/api/games/' + game.created.gameId + path, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + creator.token},
            body: JSON.stringify(body),
        });
        assert(response.ok, await response.clone().text());
        return response.json();
    }

    await game.send(creator, 'bid-capital 2');
    await game.send(observer, 'bid-capital 1');
    let work = await post('/bots/runner', {runnerId, operation: 'claim', expectedEpoch: 0});
    async function botCommand(command) {
        const job = work.observations[0];
        work = await post('/bots/commands', {runnerId, epoch: work.epoch, expectedRevision: work.revision,
            seat: job.seat, decisionId: job.decisionId, expectedSubmissionVersion: job.submissionVersion,
            operationId: crypto.randomUUID(), command});
    }
    await botCommand('bid-capital 4');
    await botCommand('bid-capital 3');
    for (let choice = 0; choice < 2; choice++) {
        await botCommand(work.observations[0].observation.candidates[0].command);
    }
    for (const human of game.links) {
        const state = await game.snapshot(human);
        await game.send(human, state.legalChoices.commands.find(command => command.startsWith('choose-capital ')));
    }
    await game.send(creator, order === 'human' ? 'buy-tokens 1' : 'buy-tokens 2');
    await game.send(observer, 'buy-tokens 4');
    work = await post('/bots/runner', {runnerId, operation: 'renew', expectedEpoch: work.epoch});
    for (let purchase = 0; purchase < 2; purchase++) {
        const amount = work.observations[0].seat === last.id ? 3 : order === 'human' ? 2 : 1;
        await botCommand('buy-tokens ' + amount);
    }
    const invitation = crypto.randomUUID();
    if (order === 'bot') {
        // A real offer with a known recipient regardless of the randomly dealt commodities.
        await post('/bots/agreements', {runnerId, epoch: work.epoch, expectedRevision: work.revision,
            expectedAgreementVersion: work.agreementVersion, seat: first.id, operationId: invitation,
            operation: 'PROPOSE_PAYOUT', target: creator.id, size: 'MEDIUM'});
    } else if (order === 'review') {
        work = await post('/bots/runner', {runnerId, operation: 'set-phase-pause', expectedEpoch: work.epoch,
            pauseAfterPhase: true});
        const commodity = work.observations[0].observation.candidates.find(move => move.command.includes(' commodity '));
        await botCommand(commodity.command);
        if (!work.paused) await botCommand('pass');
        assert(work.paused, 'The first bot completed a visible card play.');
    }
    if (!work.paused) await post('/bots/runner', {runnerId, operation: 'release', expectedEpoch: work.epoch});
    const start = await game.snapshot(creator);
    assert.equal(start.game.stage, 'PLAY_CARDS');
    assert.equal(start.prompt.players[0], order === 'bot' ? first.id : creator.id);
    const page = await open(process.env.MAP_WEB_URL + creator.path);
    return {page, creator, observer, first, last, invitation, start, post, observe: () => game.snapshot(observer)};
}

for (const order of ['human', 'review']) {
    const {page, observer, last, start, post, observe} = await cardTable(order);
    try {
        await page.wait("document.querySelector('#tab-agreements')", 'the creator can negotiate');
        const operationId = crypto.randomUUID();
        await post('/agreements', {operation: 'PROPOSE_ATTACK', target: observer.id, allies: 1,
            operationId, expectedRevision: start.revision});
        await page.wait(async () => {
            const observed = await observe();
            assert.equal(observed.revision, start.revision, 'The human still has the original card decision.');
            if (order === 'review') assert.equal(observed.automation.pausedAfterPhase, 'PLAY_CARDS');
            const offer = observed.agreements.offers.find(item => item.id === operationId);
            return offer.responses.some(entry => entry.player === last.id && ['JOIN', 'DECLINE'].includes(entry.operation));
        }, 'a later automaton publicly answers before the human plays or passes');
    } finally {
        await fetch(process.env.MAP_CDP_URL + '/json/close/' + page.target.id);
        page.ws.close();
    }
}

const {page, creator, first, invitation, start, observe} = await cardTable('bot');
const incoming = '[data-offer-id="' + invitation + '"]';
const proceed = '.bot-card-continue';
async function reachable(selector, click = false) {
    await page.wait(() => page.call((selector, click) => {
        const button = document.querySelector(selector);
        if (!button?.checkVisibility() || button.disabled) return false;
        button.scrollIntoView({block: 'center', behavior: 'instant'});
        const box = button.getBoundingClientRect();
        if (!button.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))) return false;
        if (click) button.click();
        return true;
    }, selector, click), 'reachable ' + selector);
}
try {
    await page.send('Page.bringToFront');
    await page.send('Emulation.setDeviceMetricsOverride', {width: 1440, height: 980, deviceScaleFactor: 1, mobile: false});
    await reachable(proceed);
    assert.equal(await page.evaluate("document.querySelectorAll('.bot-card-continue').length"), 1);
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'bot-agreement-desktop.png'));
    await reachable('.decision-status .secondary', true);
    await reachable('.agreement-new-offer', true);
    const recipient = '.agreement-fields label:nth-child(2) select';
    await page.fill(recipient, first.id);
    await reachable(incoming + ' .agreement-actions button', true);
    await page.wait(async () => {
        const offer = (await observe()).agreements.offers.find(offer => offer.id === invitation);
        if (offer.responses.length < 2) return false;
        assert.equal(offer.responses[0].operation, 'COUNTER');
        assert.equal(offer.responses[1].player, first.id);
        return ['ACCEPT', 'DECLINE'].includes(offer.responses[1].operation);
    }, 'the leading bot answers the human counteroffer');
    await page.wait(`document.querySelector('${incoming} .agreement-responses')?.children.length === 2`, 'both public replies');
    assert.equal(await page.evaluate(`document.querySelector('${recipient}').value`), first.id, 'The outgoing draft survived.');
    await page.send('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 1, mobile: true});
    await page.wait("document.querySelector('#tab-players')", 'phone table');
    // Race one offer against an older revision. Let the real server reject the write.
    await page.evaluate(`{
        const send = window.fetch;
        window.fetch = (url, init) => {
            if (String(url).endsWith('/agreements') && !String(url).includes('/bots/')) {
                window.fetch = send;
                const request = JSON.parse(init.body);
                return send(url, {...init, body: JSON.stringify({...request, expectedRevision: request.expectedRevision - 1})});
            }
            return send(url, init);
        };
    }`);
    await reachable('.agreement-composer button', true);
    await page.wait("document.querySelector('.decision-panel .error')?.textContent.includes('The game changed')",
        'the stale offer was rejected');
    assert.equal(await page.evaluate(`document.querySelector('${recipient}').value`), first.id, 'The rejected draft survived.');
    await reachable('.agreement-composer button', true);
    await page.wait(async () => {
        const state = await observe();
        assert.equal(state.revision, start.revision, 'The bot has not played or passed during negotiation.');
        const offer = state.agreements.offers.find(offer => offer.proposer === creator.id && offer.target === first.id);
        return offer?.responses.some(reply => reply.player === first.id && ['COUNTER', 'DECLINE'].includes(reply.operation));
    }, 'the leading bot also answers a fresh human offer');
    await page.wait("document.querySelector('.agreement-composer')?.hidden", 'the sent offer clears the draft');
    await reachable(proceed);
    assert(await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'));
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'bot-agreement-phone.png'));
    await reachable(proceed, true);
    await page.wait(async () => (await observe()).revision > start.revision, 'the bot can play after the creator continues');
} finally {
    page.ws.close();
}
