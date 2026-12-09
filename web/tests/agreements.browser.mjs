import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open} from './browser-support.mjs';

const web = process.env.MAP_WEB_URL;
const cdp = process.env.MAP_CDP_URL;
const artifacts = process.env.AOR_BROWSER_ARTIFACTS;
const visible = selector => 'document.querySelector(' + JSON.stringify(selector) + ')?.checkVisibility()';
const exists = selector => 'document.querySelector(' + JSON.stringify(selector) + ')';

async function click(page, selector) {
    await page.wait(visible(selector), selector);
    await page.evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
}

async function select(page, label, value) {
    const control = `[...document.querySelectorAll('.agreement-composer label')].find(label =>
        label.firstChild.textContent.trim() === ${JSON.stringify(label)})?.querySelector('select')`;
    await page.wait(`${control}?.checkVisibility()`, label);
    await page.evaluate(`(() => {const select = ${control};
        select.value = ${JSON.stringify(value)};
        if (!select.value) throw new Error('Expected a live agreement option');
        select.dispatchEvent(new Event('change', {bubbles:true}));
    })()`);
}

async function accessibleButton(page, scope, label) {
    const button = `[...document.querySelectorAll(${JSON.stringify(scope + ' button')})]
        .find(button => button.textContent.trim() === ${JSON.stringify(label)} && !button.disabled)`;
    await page.wait(`${button}?.checkVisibility()`, 'visible ' + label);
    const reachable = await page.evaluate(`(() => {
        const button = ${button};
        button.scrollIntoView({block:'center', behavior:'instant'});
        const b = button.getBoundingClientRect();
        return button.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2));
    })()`);
    assert(reachable, label + ' is reachable within the scrolled workspace');
    await page.evaluate(`${button}.click()`);
}

async function playCardsTable() {
    const game = await createGame(4, {options: {'initial-card': 'commodity-only'}});
    assert.equal((await game.snapshot(game.links[0])).agreements.windowId, null);
    for (const [index, link] of game.links.entries()) await game.send(link, 'bid-capital ' + index);
    for (let step = 0; step < 60; step++) {
        const snapshot = await game.snapshot(game.links[0]);
        if (snapshot.game.stage === 'PLAY_CARDS') return {game, initial: snapshot};
        const actor = game.links.find(link => snapshot.prompt?.players.includes(link.id));
        assert(actor, 'Setup has an actor');
        const state = await game.snapshot(actor);
        const offers = state.legalChoices.commands;
        const next = state.game.stage === 'TOKEN_PURCHASE' ? 'buy-tokens 0'
            : offers.find(command => command.startsWith('choose-capital '))
                ?? offers.find(command => command.startsWith('choose-turn-position '))
                ?? offers.find(command => command === 'pass');
        assert(next, 'Fixture can advance through ' + state.game.stage);
        await game.send(actor, next);
    }
    assert.fail('Expected ordinary Play Cards');
}

function commodity(snapshot) {
    const offer = snapshot.game.cardOffers.find(offer => offer.playable && offer.commodities.length > 0);
    assert(offer, 'The commodity-only opening provides a playable commodity');
    return {reference: offer.reference, command: offer.choices.find(choice => choice.command).command};
}

async function visit(link, mobile = false) {
    const page = await open(web + link.path);
    await page.send('Page.bringToFront');
    await page.send('Emulation.setDeviceMetricsOverride', mobile
        ? {width:390, height:844, deviceScaleFactor:1, mobile:true}
        : {width:1440, height:960, deviceScaleFactor:1, mobile:false});
    await page.wait(visible('#tab-agreements'), 'agreements workspace tab');
    return page;
}

async function close(page) {
    page.ws.close();
    await fetch(cdp + '/json/close/' + page.target.id);
}

const {game, initial} = await playCardsTable();
const [first, target, offline, last] = initial.game.turnOrder.map(id => game.links.find(link => link.id === id));
assert.equal(initial.prompt.players[0], first.id);
const pages = [];
try {
    const preference = await visit(offline);
    pages.push(preference);
    await click(preference, '#tool-tab-personal');
    const checkbox = `[...document.querySelectorAll('.personal-options label')]
        .find(label => label.textContent.includes('Always decline agreement offers'))?.querySelector('input')`;
    await preference.wait(`${checkbox}?.checkVisibility()`, 'personal agreement preference');
    await preference.evaluate(`${checkbox}.click()`);
    await preference.wait(`${checkbox}?.checked && !${checkbox}.disabled`, 'saved personal preference');
    await close(pages.pop());

    const actor = await visit(first);
    pages.push(actor);
    const opening = await game.snapshot(first);
    const draft = commodity(opening);
    const handSelector = `[data-hand-card="${draft.reference}"]`;
    await click(actor, handSelector);
    await actor.wait(`${exists(handSelector)}?.getAttribute('aria-pressed') === 'true'`, 'draft selected');
    await click(actor, '#tab-agreements');
    await select(actor, 'Recipient', last.id);
    await select(actor, 'Payout size', 'HIGH');
    await actor.viewportScreenshot(join(artifacts, 'agreements-compose-desktop.png'));
    await accessibleButton(actor, '.agreement-composer', 'Propose agreement');
    await actor.wait(visible('[data-offer-id]'), 'public payout offer');
    const payoutId = await actor.evaluate(`document.querySelector('[data-offer-id]').dataset.offerId`);
    const payoutRow = `[data-offer-id="${payoutId}"]`;

    const volunteer = await visit(last, true);
    pages.push(volunteer);
    await click(volunteer, '#tab-agreements');
    await volunteer.wait(visible(payoutRow), 'public payout shown on phone');
    assert.match(await volunteer.evaluate(`${exists(payoutRow)}.textContent`), /high/i);
    await select(volunteer, 'Proposal', 'ATTACK');
    await select(volunteer, 'Attack target', target.id);
    await accessibleButton(volunteer, '.agreement-composer', 'Propose agreement');
    const attackRow = `[data-offer-id]:not(${payoutRow})`;
    await volunteer.wait(visible(attackRow), 'attack proposal on phone');
    await click(volunteer, attackRow + ' summary');
    await volunteer.wait(`/declined/i.test(${exists(attackRow + ' .agreement-responses')}?.textContent)`,
        'offline seat’s public automatic decline');
    assert(await volunteer.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'),
        'Agreement responses fit the phone viewport');
    await volunteer.viewportScreenshot(join(artifacts, 'agreements-offers-phone.png'));

    await actor.send('Page.bringToFront');
    await accessibleButton(actor, attackRow, 'Join');
    await click(actor, '#tab-map');
    await actor.wait(visible('.agreement-reminders'), 'active player sees their signed joint attack');
    assert.equal(await actor.evaluate(`${exists(handSelector)}.getAttribute('aria-pressed')`), 'true',
        'Other seats’ proposals, polling, navigation and signing preserve the selected card');
    assert.deepEqual((await game.snapshot(first)).history, opening.history, 'Negotiation neither plays nor passes');
    await game.send(first, draft.command);
    await game.send(first, 'pass');
    await game.send(target, 'pass');
    await game.send(offline, 'pass');
    const lastRound = await game.snapshot(last);
    assert.equal(lastRound.prompt.players[0], last.id);
    const played = await game.send(last, commodity(lastRound).command);

    // The final player's first card leaves their round open. They can still agree at this point.
    await volunteer.send('Page.bringToFront');
    await volunteer.wait(`document.querySelector('#tool-tab-commands small')?.textContent.endsWith(' ${played.revision}')`,
        'the final player sees the current card-play revision');
    if (!(await volunteer.evaluate(visible(payoutRow)))) await click(volunteer, '#tab-agreements');
    await accessibleButton(volunteer, payoutRow, 'Agree');
    await volunteer.wait(`/agreed/i.test(${exists(payoutRow + ' header strong')}?.textContent)`, 'signed payout');
    const signed = (await game.snapshot(last)).agreements;
    assert(signed.windowId, 'Ordinary Play Cards window remains open for multi-card rounds');
    assert(signed.offers.every(offer => offer.agreed));
    assert.deepEqual(signed.offers.find(offer => offer.id === payoutId).signatories, [first.id, last.id]);

    await game.send(last, 'pass');
    await volunteer.wait(`${exists('.agreement-history')} && !${exists('.agreement-composer, .agreement-reminders')}
        && !${exists('[data-offer-id] button')}`, 'historical agreements after the phase ends');
    await volunteer.reload();
    await click(volunteer, '#tab-agreements');
    await volunteer.wait(visible('.agreement-history ' + payoutRow), 'public terms survive reload');
    const after = (await game.snapshot(target)).agreements;
    assert.equal(after.windowId, null);
    const publicOffers = offers => offers.map(({operations, ...offer}) => offer);
    assert.deepEqual(publicOffers(after.offers), publicOffers(signed.offers),
        'The attack target sees both full proposals and their responses after phase exit');
    console.log('Passed public agreements, offline auto-decline, live card draft preservation, final rounds, phone controls and history.');
} finally {
    for (const page of pages) await close(page);
}
