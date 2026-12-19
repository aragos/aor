import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open, waitForMap} from './browser-support.mjs';
import {assertTextContrast} from './contrast-support.mjs';

const game = await createGame(3);
const [seat, other] = game.links;
const initial = await game.snapshot(seat);
const page = await open(process.env.MAP_WEB_URL + seat.path);
const draft = 'Keep $7 for the bid.\nWatch the wool market.';
const value = () => page.evaluate("document.querySelector('#player-notes').value");
const saved = () => page.wait("document.querySelector('.notes-actions [role=status]')?.textContent === 'Saved'", 'notes saved');

async function press(selector) {
    const point = await page.call(selector => {
        const element = document.querySelector(selector);
        element.scrollIntoView({block: 'nearest'});
        const bounds = element.getBoundingClientRect();
        const x = bounds.x + bounds.width / 2, y = bounds.y + bounds.height / 2;
        if (bounds.height < 44 || !element.contains(document.elementFromPoint(x, y))) return null;
        return {x, y};
    }, selector);
    assert(point, selector + ' is reachable');
    for (const type of ['mousePressed', 'mouseReleased']) {
        await page.send('Input.dispatchMouseEvent', {type, ...point, button: 'left', clickCount: 1});
    }
}

async function openNotes() {
    await press('#tab-notes');
    await page.wait("document.querySelector('.workspace-main #workspace-notes #player-notes')?.checkVisibility()", 'private editor');
    assert.equal(await page.evaluate("document.querySelectorAll('[aria-controls=workspace-notes]').length"), 1, 'Notes has a single home');
    assert(await page.evaluate(`['#workspace-actions', '.table-hand'].every(selector => document.querySelector(selector).checkVisibility()) &&
        !document.querySelector('#workspace-map').checkVisibility()`), 'Notes replaces the map and keeps actions and hand visible');
}

async function editElsewhere(expectedVersion) {
    const response = await fetch(`${process.env.MAP_API_URL}/api/games/${game.created.gameId}/notes`, {
        method: 'POST', headers: {Authorization: 'Bearer ' + seat.token, 'Content-Type': 'application/json'},
        body: JSON.stringify({expectedVersion, text: 'Another tab'}),
    });
    assert(response.ok);
}

try {
    await page.send('Page.bringToFront');
    for (const [width, height, mobile] of [[1280, 900, false], [390, 844, true]]) {
        await page.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile});
        await waitForMap(page, initial);
        await page.fill('#bid', '7');
        await openNotes();
        assert.equal(await value(), mobile ? draft : '', 'Notes load for this seat after reload');
        const text = mobile ? draft + '\nCheck ships.' : draft;
        await page.fill('#player-notes', text);
        await press('#tab-map');
        assert.equal(await page.evaluate("document.querySelector('#player-notes')?.checkVisibility() ?? false"), false);
        await press('#tab-activity');
        const key = mobile ? 'ArrowDown' : 'ArrowRight';
        await page.send('Input.dispatchKeyEvent', {type: 'keyDown', key, code: key});
        await page.send('Input.dispatchKeyEvent', {type: 'keyUp', key, code: key});
        await page.wait(`document.activeElement.id === 'tab-notes' &&
            document.querySelector('#player-notes')?.checkVisibility()`, 'keyboard navigation from Activity to Notes');
        assert.equal(await value(), text, 'Switching workspaces preserves the notes draft');
        await page.evaluate(`const help = document.querySelector('[data-help-topic="unplayed-cards"]');
            help.focus(); help.click()`);
        await page.wait("document.querySelector('.reference-dialog #unplayed-cards')", 'remaining cards');
        await page.evaluate("document.querySelector('.reference-dialog .close-detail').click()");
        await page.wait("document.activeElement === help && !document.querySelector('.reference-dialog')", 'reference focus');
        if (!mobile) {
            await game.send(other, 'bid-capital 3');
            await page.wait(`document.querySelector('.player-summary[data-player="${other.id}"] .player-status')`, 'other bid polled');
            await page.evaluate(`window.noteWrites = 0;
                const send = window.fetch.bind(window);
                window.fetch = async (url, init) => {
                    const response = await send(url, init);
                    if (String(url).endsWith('/notes') && init.method === 'POST' && ++window.noteWrites === 1) throw Error('Lost reply');
                    return response;
                }; true`);
        }
        assert.equal(await value(), text);
        assert.equal(await page.evaluate("document.querySelector('#bid').value"), '7');
        await page.evaluate("document.querySelector('.player-notes').scrollIntoView({block: 'nearest'})");
        await assertTextContrast(page, 'notes', '.player-notes');
        await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, `notes-${width}.png`));
        await press('.notes-actions button');
        await saved();
        if (!mobile) assert.equal(await page.evaluate('window.noteWrites'), 1, 'Lost response reconciled without retry');
        assert.equal((await game.snapshot(seat)).pendingBid, null, 'Saving notes leaves the bid untouched');
        if (!mobile) {
            await page.fill('#player-notes', 'Revised desktop draft');
            await editElsewhere(1);
            await press('.notes-actions button');
            await page.wait("document.querySelector('.notes-conflict pre')?.textContent === 'Another tab'", 'review conflict');
            await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'notes-conflict-desktop.png'));
            await page.fill('#player-notes', draft);
            await press('.notes-conflict button:not(.secondary)');
            await saved();
            await page.reload();
        }
    }

    await page.fill('#player-notes', 'Local draft');
    await editElsewhere(4);
    await press('.notes-actions button');
    await page.wait("document.querySelector('.notes-conflict pre')?.textContent === 'Another tab'", 'read newer notes');
    assert.equal(await value(), 'Local draft', 'Rejected save preserves draft');
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'notes-conflict.png'));
    await press('.notes-conflict button.secondary');
    assert.equal(await value(), 'Another tab');
    await page.fill('#player-notes', '');
    await press('.notes-actions button');
    await saved();
    await press('.bid-action');
    await page.wait("document.querySelector('.pending-submission')", 'live bid accepted with notes open');
    await page.reload();
    await page.wait("document.querySelector('.pending-submission')", 'saved bid after reload');
    await openNotes();
    assert.equal(await value(), '', 'Cleared notes stay empty');
    await page.send('Emulation.setDeviceMetricsOverride', {width: 320, height: 700, deviceScaleFactor: 1, mobile: true});
    await page.evaluate("document.querySelector('#tab-notes').scrollIntoView({block: 'nearest'})");
    await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'notes-320.png'));
    assert.deepEqual(await page.evaluate(`[...document.querySelectorAll('.workspace-tabs, #workspace-notes, .player-notes')]
        .filter(element => element.scrollWidth > element.clientWidth + 1)
        .map(element => [element.id, element.scrollWidth, element.clientWidth])`), [], 'Notes fits narrow phones');

    await page.fill('#player-notes', 'Discard after loss of access');
    assert(await page.evaluate(`document.querySelector('.notes-actions button').getBoundingClientRect().bottom <=
        document.querySelector('#workspace-notes').getBoundingClientRect().bottom`), 'Save fits above phone actions');
    assert(await page.evaluate(`['.notes-actions button', '.bid-action', '#tool-configuration', '#tool-personal'].every(selector => {
        const button = document.querySelector(selector);
        const bounds = button.getBoundingClientRect();
        return button.contains(document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2));
    })`), 'Save, Update bid and both header menus stay reachable together');
    await page.evaluate(`const send = window.fetch.bind(window);
        window.fetch = async (url, init) => String(url).endsWith('/notes')
            ? Response.json({code: 'REGISTRATION_REQUIRED'}, {status: 403}) : send(url, init); true`);
    await press('.notes-actions button');
    await page.wait("!document.querySelector('.game-table') && document.querySelector('[role=alert]')", 'lost authorization clears private work');
} finally {
    page.ws.close();
    await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
}
