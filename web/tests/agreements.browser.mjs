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

async function select(page, label, value, scope = '.agreement-composer') {
    await page.wait(() => page.call((selector, caption, option) => {
        const form = document.querySelector(selector);
        if (!form) return false;
        const field = [...form.querySelectorAll('label')].find(label => label.firstChild.textContent.trim() === caption);
        const control = field?.querySelector('select');
        if (!control?.checkVisibility()) return false;
        control.value = option;
        if (!control.value) throw new Error('Expected a live agreement option');
        control.dispatchEvent(new Event('change', {bubbles:true}));
        return true;
    }, scope, label, value), label);
}

async function accessibleButton(page, scope, label) {
    await page.wait(() => page.call((selector, caption) => {
        const form = document.querySelector(selector);
        if (!form) return false;
        const button = [...form.querySelectorAll('button')].find(button => button.textContent.trim() === caption && !button.disabled);
        if (!button?.checkVisibility()) return false;
        button.scrollIntoView({block:'center', behavior:'instant'});
        const b = button.getBoundingClientRect();
        if (!button.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2))) {
            throw new Error(caption + ' is obscured in the scrolled workspace');
        }
        button.click();
        return true;
    }, scope, label), 'visible ' + label);
}

async function submitProposal(page, kind, target) {
    const before = await page.evaluate("document.querySelectorAll('[data-offer-id]').length");
    await accessibleButton(page, '.agreement-composer', 'Send offer');
    await page.wait(`document.querySelectorAll('[data-offer-id]').length === ${before + 1}`, 'public proposal posted');
    await page.wait(`!${visible('.agreement-composer')}`, 'new offer form folds away after posting');
    const state = await page.snapshot();
    const offer = state.agreements.offers.find(offer =>
        offer.proposer === state.viewerId && offer.kind === kind && offer.target === target);
    assert(offer, 'The public proposal has the requested recipient or target');
    return offer.id;
}

const offerRow = id => `[data-offer-id="${id}"]`;
const iconHref = "document.querySelector('link[rel=icon]').href";

async function checkAttention(page, state, label) {
    const tab = exists('#tab-agreements');
    await page.wait(`${tab}?.getAttribute('aria-label') === ${JSON.stringify('Agreements' + (label ? ' · ' + label : ''))}`,
        label || 'Agreement tab cleared');
    const badge = '#tab-agreements .agreement-tab-status';
    assert.equal(await page.evaluate(`${tab}.getAttribute('data-agreement-attention')`), state);
    assert.equal(await page.evaluate(visible(badge)), state ? true : undefined);
    assert.equal(await page.evaluate(`getComputedStyle(${tab}, '::after').content !== 'none'`), Boolean(state),
        'The status dot appears only while the seat has an open negotiation');
}

async function tabAppearance(page, selector) {
    return page.evaluate(`(() => {
        const style = getComputedStyle(${exists(selector)});
        return [style.backgroundColor, style.color, style.borderBottom, style.borderLeft];
    })()`);
}

async function openMarkedTab(page) {
    const selected = await tabAppearance(page, '.workspace-tabs [aria-selected=true]');
    const unselected = await tabAppearance(page, '.workspace-tabs [aria-selected=false]:not(#tab-agreements)');
    assert.deepEqual(await tabAppearance(page, '#tab-agreements'), unselected, 'A marked tab still looks unselected');
    await click(page, '#tab-agreements');
    await page.wait(`${exists('#tab-agreements')}.getAttribute('aria-selected') === 'true'`, 'Agreements tab selected');
    assert.deepEqual(await tabAppearance(page, '#tab-agreements'), selected, 'A marked tab uses the usual selection styling');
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
    const idleIcon = await preference.evaluate(iconHref);
    await click(preference, '#tool-personal');
    await preference.wait(visible('#tool-panel-personal .personal-options'), 'Personal options open');
    assert.doesNotMatch(await preference.evaluate(`${exists('#tool-panel-personal')}.textContent`),
        /Always decline agreement offers/, 'Personal options omit the game-specific preference');
    await click(preference, '#tool-configuration');
    const checkbox = exists('#tool-panel-configuration .table-configuration .agreement-preference input[type=checkbox]');
    await preference.wait(`${checkbox}?.checkVisibility()`, 'Agreement preference in Game options');
    assert.equal(await preference.evaluate(`document.querySelectorAll('.agreement-preference').length`), 1);
    assert.equal(await preference.evaluate(`${checkbox}.labels[0].textContent.trim()`), 'Always decline agreement offers');
    await preference.evaluate(`${checkbox}.click()`);
    await preference.wait(`${checkbox}?.checked && !${checkbox}.disabled`, 'Saved agreement preference for this game');
    await close(pages.pop());

    const actor = await visit(first);
    pages.push(actor);
    const readyIcon = await actor.evaluate(iconHref);
    const opening = await game.snapshot(first);
    const draft = commodity(opening);
    const handSelector = `[data-hand-card="${draft.reference}"]`;
    await click(actor, handSelector);
    await actor.wait(`${exists(handSelector)}?.getAttribute('aria-pressed') === 'true'`, 'draft selected');
    await click(actor, '#tab-agreements');
    await click(actor, '.agreement-new-offer');
    await select(actor, 'Recipient', last.id);
    // Paris pays $1 and the other three capitals tie at $5, leaving the high band empty.
    const openingBands = ['Low · $1', 'Medium · $5', 'High · no payout in band'];
    assert.deepEqual(await actor.evaluate(`[...document.querySelectorAll('.agreement-composer select:last-of-type option')]
        .filter(option => ['LOW', 'MEDIUM', 'HIGH'].includes(option.value)).map(option => option.textContent)`),
        openingBands);
    await select(actor, 'Payout size', 'HIGH');
    await actor.viewportScreenshot(join(artifacts, 'agreements-compose-desktop.png'));
    const payoutId = await submitProposal(actor, 'PAYOUT', last.id);
    const payoutRow = offerRow(payoutId);
    await checkAttention(actor, 'pending', 'Awaiting a reply on 1 offer');
    assert.equal(await actor.evaluate(iconHref), readyIcon, 'The active sender can keep playing while waiting');

    await click(actor, '.agreement-new-offer');
    await select(actor, 'Recipient', target.id);
    await select(actor, 'Payout size', 'LOW');
    const rejectedId = await submitProposal(actor, 'PAYOUT', target.id);
    const rejectedRow = offerRow(rejectedId);
    await click(actor, '.agreement-new-offer');
    await select(actor, 'Recipient', offline.id);
    await submitProposal(actor, 'PAYOUT', offline.id);
    const allOffers = (await game.snapshot(first)).agreements;
    assert.deepEqual(allOffers.offers.map(offer => offer.target).sort(), [target.id, last.id, offline.id].sort(),
        'One player can approach every other seat in the same phase');
    assert.equal(allOffers.payoutTargets.length, 0);
    assert.deepEqual(allOffers.offers.find(offer => offer.target === offline.id).responses.map(reply => reply.operation),
        ['DECLINE'], 'The offline player automatically declines the personal payout offer');
    await checkAttention(actor, 'pending', 'Awaiting replies on 2 offers');
    await click(actor, '#tab-map');
    await actor.viewportScreenshot(join(artifacts, 'agreements-waiting-map-desktop.png'));

    const targetPage = await visit(target);
    pages.push(targetPage);
    await checkAttention(targetPage, 'reply', '1 offer needs your reply');
    const replyIcon = await targetPage.evaluate(iconHref);
    assert.match(await fetch(replyIcon).then(response => response.text()), /#b45309/, 'A reply uses the amber shield');
    await openMarkedTab(targetPage);
    await select(targetPage, 'Return payout', 'HIGH', rejectedRow);
    await accessibleButton(targetPage, rejectedRow, 'Send counteroffer');
    await targetPage.wait(`${exists(rejectedRow + ' header strong')}?.textContent === 'Counteroffer'`, 'pending counteroffer');
    await checkAttention(targetPage, 'pending', 'Awaiting a reply on 1 offer');
    assert.equal(await targetPage.evaluate(iconHref), idleIcon, 'The counteroffer sender returns to idle while waiting');
    await actor.wait(`document.hidden && ${iconHref} === ${JSON.stringify(replyIcon)}`,
        'a counteroffer changes the sender’s background favicon');
    const waiting = (await game.snapshot(offline)).agreements.offers.find(offer => offer.id === rejectedId);
    assert.equal(waiting.returnSize, 'HIGH', 'An uninvolved seat sees the return offer');
    assert.equal(waiting.agreed, false, 'The recipient alone cannot agree on both players’ terms');
    await click(targetPage, '.agreement-new-offer');
    await select(targetPage, 'Recipient', last.id);
    const otherTrade = offerRow(await submitProposal(targetPage, 'PAYOUT', last.id));

    await actor.send('Page.bringToFront');
    await checkAttention(actor, 'reply', '1 offer needs your reply · Awaiting a reply on 1 offer');
    await click(actor, '#tab-agreements');
    await accessibleButton(actor, rejectedRow, 'Decline');
    await actor.wait(`!${exists(rejectedRow + ' button')}`, 'a declined counter has no further responses');
    const rejected = (await game.snapshot(target)).agreements.offers.find(offer => offer.id === rejectedId);
    assert.deepEqual(rejected.responses.map(reply => [reply.player, reply.operation]), [
        [target.id, 'COUNTER'], [first.id, 'DECLINE'],
    ]);
    assert.equal(rejected.agreed, false);
    await checkAttention(actor, 'pending', 'Awaiting a reply on 1 offer');
    assert.equal(await actor.evaluate(iconHref), readyIcon, 'Answering the counter restores the active turn icon');
    await close(pages.pop());

    const volunteer = await visit(last, true);
    pages.push(volunteer);
    await checkAttention(volunteer, 'reply', '2 offers need your reply');
    assert.equal(await volunteer.evaluate(`${exists('#tab-agreements small')}.textContent`), 'Reply');
    await openMarkedTab(volunteer);
    await volunteer.wait(visible(payoutRow), 'public payout shown on phone');
    assert.match(await volunteer.evaluate(`${exists(payoutRow)}.textContent`), /high/i);
    assert.deepEqual(await volunteer.evaluate(`[...${exists(payoutRow + ' select')}.options].map(option => option.textContent)`),
        openingBands, 'Return choices use the frozen offer ranges');
    await select(volunteer, 'Return payout', 'LOW', payoutRow);
    const trades = await volunteer.evaluate(`[...document.querySelectorAll('.agreement-offer')].slice(0, 2).map(card => {
        const title = document.getElementById(card.getAttribute('aria-labelledby'));
        const group = card.querySelector('[role=group]');
        return {title: title.textContent, labelled: card.contains(title) && group?.getAttribute('aria-labelledby') === title.id,
            band: group?.querySelector('select')?.value};
    })`);
    assert(trades.every(trade => trade.labelled), 'Each set of reply controls is named for its own offer');
    assert.notEqual(trades[0].title, trades[1].title, 'The two pending trades name different proposers');
    assert.deepEqual(trades.map(trade => trade.band), ['MEDIUM', 'LOW'], 'Return drafts belong to their individual offers');
    const buttonTops = await volunteer.evaluate(`[...document.querySelectorAll(${JSON.stringify(payoutRow + ' button')})]
        .map(button => button.getBoundingClientRect().top)`);
    assert.equal(buttonTops[0], buttonTops[1], 'The counteroffer and decline buttons stay together on a phone');
    await volunteer.viewportScreenshot(join(artifacts, 'agreements-two-trades-phone.png'));
    await accessibleButton(volunteer, otherTrade, 'Decline');
    await checkAttention(volunteer, 'reply', '1 offer needs your reply');
    assert.equal(await volunteer.evaluate(`${exists(payoutRow + ' select')}.value`), 'LOW',
        'Declining one offer leaves the other offer and its drafted return intact');
    await click(volunteer, '.agreement-new-offer');
    await select(volunteer, 'Proposal', 'ATTACK');
    await select(volunteer, 'Attack target', target.id);
    const attackRow = offerRow(await submitProposal(volunteer, 'ATTACK', target.id));
    await checkAttention(volunteer, 'reply', '1 offer needs your reply · Awaiting a reply on 1 offer');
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

    // The last actor still has the rest of their card round. The sponsor has already passed.
    await volunteer.send('Page.bringToFront');
    await volunteer.wait(`document.querySelector('.game-table')?.dataset.revision === '${played.revision}'`,
        'the final player sees the current card-play revision');
    if (!(await volunteer.evaluate(visible(payoutRow)))) await click(volunteer, '#tab-agreements');
    assert.equal(await volunteer.evaluate(`${exists(payoutRow + ' select')}.value`), 'LOW',
        'The phone counteroffer draft survives other public offers, polling and ordinary card play');
    await select(volunteer, 'Return payout', 'MEDIUM', payoutRow);
    await accessibleButton(volunteer, payoutRow, 'Send counteroffer');
    await volunteer.wait(`${exists(payoutRow + ' header strong')}?.textContent === 'Counteroffer'`, 'second counteroffer');
    await checkAttention(volunteer, 'pending', 'Awaiting a reply on 1 offer');
    assert.equal(await volunteer.evaluate(iconHref), readyIcon, 'The final player has their normal turn icon while waiting');
    await actor.send('Page.bringToFront');
    await click(actor, '#tab-agreements');
    await actor.wait(`${exists(payoutRow + ' header strong')}?.textContent === 'Counteroffer'`, 'sender reviews both bands');
    const terms = await actor.evaluate(`${exists(payoutRow)}.innerText`);
    assert(terms.includes(openingBands[2]));
    assert(terms.includes(openingBands[1]));
    await actor.evaluate(`${exists(payoutRow)}.scrollIntoView({block:'center'})`);
    await actor.viewportScreenshot(join(artifacts, 'agreements-review-counter-desktop.png'));
    await accessibleButton(actor, payoutRow, 'Accept trade');
    await actor.wait(`${exists(payoutRow + ' header strong')}?.textContent === 'Agreed'`, 'sender accepted both terms');
    await checkAttention(actor, null, '');
    assert.equal(await actor.evaluate(iconHref), idleIcon, 'The passed sender returns to idle');
    const signed = (await game.snapshot(last)).agreements;
    assert(signed.windowId, 'The ordinary Play Cards window remains open throughout the final round');
    const trade = signed.offers.find(offer => offer.id === payoutId);
    assert.deepEqual([trade.size, trade.returnSize, trade.agreed], ['HIGH', 'MEDIUM', true]);
    assert.deepEqual(trade.responses.map(reply => [reply.player, reply.operation]), [
        [last.id, 'COUNTER'], [first.id, 'ACCEPT'],
    ]);
    assert.deepEqual(trade.signatories.slice().sort(), [first.id, last.id].sort());
    await volunteer.send('Page.bringToFront');
    await checkAttention(volunteer, null, '');
    assert.equal(await volunteer.evaluate(iconHref), readyIcon, 'The active player returns to their regular turn favicon');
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
    console.log('Passed multi-recipient payout trades, public counteroffers, acceptance and decline, offline auto-decline, live card drafts, final rounds and phone controls.');
} finally {
    for (const page of pages) await close(page);
}
