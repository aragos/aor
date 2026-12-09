import assert from 'node:assert/strict';
import {join} from 'node:path';
import {open, waitForMap} from './browser-support.mjs';

const api = process.env.MAP_API_URL;
const web = process.env.MAP_WEB_URL;
const artifacts = process.env.AOR_BROWSER_ARTIFACTS;
const page = await open(web + '/play');
try {
    await page.wait(`document.querySelector('#names')`, 'creation form');
    await page.evaluate(`localStorage.setItem('aor.setting.variants', JSON.stringify({
        'deck-modification':'enabled', 'initial-card':'no-events',
        'immediate-master-art-discard':'disabled', 'map':'european'}))`);
    await page.reload();
    await page.wait(`document.querySelector('#variant-draw-three-keep-two')`, 'new variant');
    await page.evaluate(`document.querySelector('.creation-settings > summary').click()`);
    assert.equal(await page.evaluate(`document.querySelector('#variant-initial-card [aria-pressed=true]').textContent`), 'No events in the initial deal');
    assert.equal(await page.evaluate(`document.querySelector('#variant-map [aria-pressed=true]').textContent`), 'European map');
    assert.equal(await page.evaluate(`document.querySelector('#variant-draw-three-keep-two [aria-pressed=true]').textContent`), 'Disabled');
    await page.evaluate(`document.querySelector('#variant-draw-three-keep-two button:last-child').click()`);
    await page.fill('#game-name', 'Opening choice');
    await page.click('Create game');
    await page.wait(`document.querySelectorAll('.seat-links a').length === 3`, 'created seats');
    const links = await page.evaluate(`[...document.querySelectorAll('.seat-links a')].map(a => ({path:a.getAttribute('href'), token:new URLSearchParams(a.hash.slice(1)).get('token')}))`);
    const id = links[0].path.split('/')[2].split('#')[0];
    const snapshot = link => fetch(`${api}/api/games/${id}`, {headers:{Authorization:`Bearer ${link.token}`}}).then(r => r.json());
    const send = async (link, command, reviewed) => {
        const state = reviewed ?? await snapshot(link);
        const response = await fetch(`${api}/api/games/${id}/commands`, {method:'POST',
            headers:{'Content-Type':'application/json', Authorization:`Bearer ${link.token}`},
            body:JSON.stringify({expectedRevision:state.revision, expectedSubmissionVersion:state.submissionVersion, command})});
        assert(response.ok, await response.clone().text());
        return response.json();
    };
    await page.send('Page.navigate', {url:web + links[0].path});
    const [opening, second, third] = await Promise.all(links.map(snapshot));
    assert.equal(opening.game.stage, 'SETUP_RETURN');
    assert(opening.game.hand.every(card => card.definition.kind !== 'event'));
    for (const state of [opening, second, third]) {
        assert.equal(state.game.hand.length, 3);
        assert.deepEqual(state.prompt.players, ['p1','p2','p3']);
    }
    await page.wait(`document.querySelectorAll('[data-hand-card]').length === 3`, 'three opening cards');
    await waitForMap(page, opening);
    const reference = opening.game.hand[0].reference;
    await page.evaluate(`document.querySelector('[data-hand-card="${reference}"]').click()`);
    await page.wait(`document.querySelector('.selected-action-confirmation')`, 'separate return confirmation');
    assert.equal((await snapshot(links[0])).revision, opening.revision, 'Selection never commits');
    assert.equal(await page.evaluate(`document.querySelectorAll('.action-buttons button').length`), 0, 'The hand is the sole card selection surface');
    assert.match(await page.evaluate(`document.querySelector('.opening-keep-review').textContent`), /Keep:/);
    await page.evaluate(`document.querySelector('[data-help-topic="unplayed-cards"]').focus(); document.querySelector('[data-help-topic="unplayed-cards"]').click()`);
    await page.wait(`document.querySelector('.reference-popup')`, 'reference dialog');
    await page.evaluate(`document.querySelector('.reference-popup .close-detail').click()`);
    await page.wait(`!document.querySelector('.reference-popup')`, 'reference closed');
    assert.equal(await page.evaluate(`document.activeElement?.getAttribute('data-help-topic')`), 'unplayed-cards');
    assert.equal(await page.evaluate(`document.querySelector('[data-hand-card="${reference}"]').getAttribute('aria-pressed')`), 'true');
    await page.screenshot(join(artifacts, 'opening-desktop.png'), 1280, 900);
    await page.screenshot(join(artifacts, 'opening-phone.png'), 390, 844, true);
    await page.evaluate(`document.querySelector('.selected-action-confirmation').scrollIntoView({block:'nearest'})`);
    assert(await page.evaluate(`(() => {const r = document.querySelector('.selected-action-confirmation').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight;})()`), 'Phone confirmation is reachable');
    // Exercise a real request rejection without changing the live offers or accepted state.
    await page.evaluate(`window.openingFetch = window.fetch; window.openingPolls = 0;
        window.rejectOpening = true;
        window.fetch = async (...args) => {
            const [url, init] = args;
            if (String(url).includes('/commands') && init?.method === 'POST' && window.rejectOpening) {
                window.rejectOpening = false;
                return new Response(JSON.stringify({code:'INVALID_CARD_RETURN'}), {status:422, headers:{'Content-Type':'application/json'}});
            }
            if (String(url).includes('/api/games/') && (!init?.method || init.method === 'GET')) window.openingPolls++;
            return window.openingFetch(...args);
        }`);
    await page.evaluate(`document.querySelector('.selected-action-confirmation').click()`);
    await page.wait(`document.querySelector('.error')`, 'correctable rejection');
    assert.equal((await snapshot(links[0])).revision, opening.revision);
    assert.equal(await page.evaluate(`document.querySelector('[data-hand-card="${reference}"]').getAttribute('aria-pressed')`), 'true', 'Rejection preserves selection');
    await page.evaluate(`window.dispatchEvent(new Event('pageshow'))`);
    await page.wait(`window.openingPolls > 0`, 'live polling');
    assert.equal(await page.evaluate(`document.querySelector('[data-hand-card="${reference}"]').getAttribute('aria-pressed')`), 'true', 'Polling preserves selection');
    // Carol can return a card while Alice's selection is still open.
    const carol = await send(links[2], `return-card ${third.game.hand[0].reference}`, third);
    await page.evaluate(`window.dispatchEvent(new Event('pageshow'))`);
    await page.wait(`document.querySelector('#tool-tab-commands small')?.textContent.endsWith(' ${carol.revision}')`, 'poll after another return');
    assert.equal(await page.evaluate(`document.querySelector('[data-hand-card="${reference}"]').getAttribute('aria-pressed')`), 'true');
    await page.evaluate(`document.querySelector('.selected-action-confirmation').click()`);
    await page.wait(`document.querySelectorAll('[data-hand-card]').length === 2 && !document.querySelector('.selected-action-confirmation')`, 'kept hand and selection cleanup');
    const returned = await snapshot(links[0]);
    const observer = await snapshot(links[1]);
    assert(observer.history.includes('p1: return-card <hidden>'));
    assert.equal(observer.events.find(event => event.kind === 'RETURN_CARD').card, null);
    await page.reload();
    await page.wait(`document.querySelectorAll('[data-hand-card]').length === 2`, 'retained hand after reload');
    assert.equal((await snapshot(links[0])).revision, returned.revision);
    assert.equal(returned.game.stage, 'SETUP_RETURN');
    assert.equal(observer.game.hand.length, 3, 'Bob is still choosing cards');
    await page.wait(`document.querySelector('#bid')`, 'immediate capital bid');
    assert.match(await page.evaluate(`document.querySelector('.decision-status').textContent`), /Your move/i);
    await page.fill('#bid', '7');
    await page.screenshot(join(artifacts, 'opening-capital-bid-desktop.png'), 1280, 900);
    await page.screenshot(join(artifacts, 'opening-capital-bid-phone.png'), 390, 844, true);
    await page.evaluate(`document.querySelector('.bid-action').scrollIntoView({block:'nearest'})`);
    assert(await page.evaluate(`(() => {const r = document.querySelector('.bid-action').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight;})()`), 'Phone bid submission is reachable');
    await page.evaluate(`document.querySelector('.bid-action').click()`);
    await page.wait(`document.querySelector('.pending-submission')?.textContent.includes('$7') &&
        document.querySelector('.decision-status.is-waiting')`, 'wait only after submitting the bid');
    assert.equal((await snapshot(links[1])).pendingBid, null, 'Alice’s bid amount is private');
    await page.fill('#bid', '8');
    const bob = await send(links[1], `return-card ${second.game.hand[0].reference}`, second);
    assert.equal(bob.game.stage, 'BIDDING');
    await page.evaluate(`window.dispatchEvent(new Event('pageshow'))`);
    await page.wait(`document.querySelector('.waiting-players')?.textContent.includes('Carol')`, 'wait for both remaining bids');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '8', 'Bid draft survives the last return');
    assert.equal((await snapshot(links[0])).pendingBid, 7);
    await send(links[1], 'bid-capital 4');
    const reveal = await send(links[2], 'bid-capital 2');
    assert.deepEqual(reveal.game.revealedBids, {p1:7,p2:4,p3:2});
    await page.wait(`document.querySelector('.capital-choices') && !document.querySelector('#bid')`, 'revealed bids and capital selection');

    const rejected = await fetch(`${api}/api/games`, {method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({players:['A','B','C','D','E','F'],options:{'draw-three-keep-two':'enabled','initial-card':'commodity-only'}})});
    assert.equal(rejected.status, 422);
    assert.equal((await rejected.json()).code, 'INSUFFICIENT_INITIAL_CARDS');
    console.log('Passed: preserved filters, five-option creation, parallel private opening choices, desktop/phone confirmation, reference/focus, rejection/polling preservation, commit cleanup, reload, immediate sealed bidding, draft preservation through the last return, and insufficient-deck guard.');
} finally {
    page.ws.close();
    await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
}
