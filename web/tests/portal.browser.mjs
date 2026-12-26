import assert from 'node:assert/strict';
import {join} from 'node:path';
import {open} from './browser-support.mjs';
import {assertTextContrast} from './contrast-support.mjs';

export async function checkPortal(page, web) {
    await page.send('Page.navigate', {url: web + '/tests/portal-harness.html'});
    await page.wait(`document.querySelector('.portal') && document.querySelectorAll('.game-directory > li').length === 2`, 'own ongoing games');
    const rows = await page.evaluate(`[...document.querySelectorAll('.game-directory > li')].map(item => ({
        tag: item.firstElementChild.tagName, children: item.children.length,
        href: item.firstElementChild.getAttribute('href'), buttons: item.querySelectorAll('button').length,
        text: item.textContent, background: getComputedStyle(item.firstElementChild).backgroundColor,
    }))`);
    assert(rows.every(row => row.tag === 'A' && row.children === 1 && row.buttons === 0), 'Each game is one native link covering its row');
    assert.match(rows[0].text, /Friday Renaissance/);
    assert.match(rows[1].text, /Mediterranean traders/);
    assert(rows.every(row => row.href.startsWith('/games/') && row.text.includes('@alice') && !row.text.includes('00000000') && !row.text.includes('Created')), 'Rows show handles and state without IDs or dates');
    assert.notEqual(rows[0].background, rows[1].background, 'Awaiting and waiting rows have different backgrounds');
    const players = await page.evaluate(`[...document.querySelectorAll('.game-row')].map(row =>
        [...row.querySelectorAll('.game-row-player')].map(player => ({
            name: player.childNodes[0].textContent,
            acting: player.classList.contains('needs-action'),
            accessibleStatus: player.querySelector('.sr-only')?.textContent,
            weight: getComputedStyle(player).fontWeight,
        })))`);
    assert.deepEqual(players.map(row => row.filter(player => player.acting).map(player => player.name)),
        [['@alice', '@carol'], ['@bob']], 'Each row highlights all required players, including another player’s turn');
    assert(players.flat().filter(player => player.acting).every(player => player.accessibleStatus.includes('Action required') && Number(player.weight) >= 700),
        'Acting players have a visible emphasis and an accessible status');
    await page.evaluate(`document.querySelector('.game-row').focus()`);
    assert.equal(await page.evaluate(`document.activeElement === document.querySelector('.game-row')`), true, 'Game rows accept keyboard focus');
    await page.wait(`document.querySelector('link[rel=icon]')`, 'Game list favicon');
    const readyIcon = await page.evaluate(`document.querySelector('link[rel=icon]').href`);
    const iconSvg = await fetch(readyIcon).then(response=>response.text());
    assert(iconSvg.includes('#205c4b'), 'Any awaiting game colors the game-list favicon');
    assert.equal(await page.evaluate(`document.querySelectorAll('.games-panel .choice-buttons').length`), 0, 'Filters do not compete with game tabs');
    await page.evaluate(`document.querySelector('.game-list-filter select').value='my-move'; document.querySelector('.game-list-filter select').dispatchEvent(new Event('change', {bubbles:true}))`);
    await page.wait(`document.querySelectorAll('.game-directory > li').length === 1`, 'my move game filter');
    await page.reload();
    await page.wait(`document.querySelectorAll('.game-directory > li').length === 1 && document.querySelector('.game-list-filter select')?.value === 'my-move'`, 'persisted game filter');
    await page.evaluate(`document.querySelector('.game-list-filter select').value='finished'; document.querySelector('.game-list-filter select').dispatchEvent(new Event('change', {bubbles:true}))`);
    await page.wait(`document.querySelector('.game-directory').textContent.includes('Finished')`, 'finished games');
    assert.equal(await page.evaluate(`document.querySelector('link[rel=icon]').href`), readyIcon, 'Finished filter does not hide a turn in another game');
    assert.equal(await page.evaluate(`document.querySelectorAll('.game-row-player.needs-action').length`), 0, 'Finished games highlight no players');
    await page.evaluate(`document.querySelector('.create-registered > summary').click()`);
    await page.fill('input[type=search]', 'bo');
    await page.wait(`document.querySelector('[aria-label="Matching players"]')?.textContent.includes('@bob')`, 'registered player directory search');
    assert.equal(await page.evaluate(`document.querySelector('[aria-label="Matching players"]').textContent.includes('uid-bob')`), false, 'Search results omit UIDs');
    await page.click('@bob');
    assert.equal(await page.evaluate(`document.querySelector('.create-registered .player-directory').textContent.includes('@bob')`), true, 'Selected players show unique handles');
    assert.equal(await page.evaluate(`document.querySelector('.create-registered .player-directory').textContent.includes('uid-')`), false, 'Selected players omit UIDs');
    await page.fill('input[type=search]', 'ca');
    await page.wait(`document.querySelector('[aria-label="Matching players"]')?.textContent.includes('@carol')`, 'third registered participant');
    await page.click('Add');
    assert.equal(await page.evaluate(`[...document.querySelectorAll('button')].find(button=>button.textContent==='Create game').disabled`), false);
    assert.equal(await page.evaluate(`document.querySelectorAll('.create-registered select').length`), 0, 'Creation options use visible buttons');
    await page.click('Add automated opponent');
    assert.match(await page.evaluate(`document.querySelector('.automated-opponents').textContent`), /experimental.*4 of 6 seats/);

    for (const theme of ['dark', 'light']) {
        await page.evaluate(`document.documentElement.dataset.theme = '${theme}'`);
        await assertTextContrast(page, `${theme} portal and player selection`);
        if (theme === 'dark') {
            await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'contrast-dark-portal.png'), 1280, 900);
            await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'contrast-dark-portal-phone.png'), 390, 844, true);
            await assertTextContrast(page, 'dark phone portal');
            await page.send('Emulation.clearDeviceMetricsOverride');
        }
    }
    await page.click('Other games');
    await page.wait(`document.querySelector('.game-directory').textContent.includes('Eastern trade routes')`, 'public game directory');
    assert.equal(await page.evaluate(`document.querySelector('.game-directory').textContent.includes('@alice')`), false, 'Other games excludes memberships');
    assert.equal(await page.evaluate(`document.querySelector('.game-list-filter select').value`), 'ongoing', 'Other games starts with its own filter');
    assert.equal(await page.evaluate(`document.querySelector('.game-list-filter option[value="my-move"]')`), null, 'Spectators have no My move filter');
    assert.equal(await page.evaluate(`document.querySelectorAll('.game-directory a.game-row').length`), 2, 'Other games open as spectator links');
    assert.equal(await page.evaluate(`document.querySelector('link[rel=icon]').href`), readyIcon, 'Spectating directory retains own-game turn indicator');
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'aor-other-games-desktop.png'), 1280, 900);
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'aor-other-games-phone.png'), 390, 844, true);
    assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true, 'Spectator directory fits a phone');
    await page.send('Emulation.clearDeviceMetricsOverride');
    await page.evaluate(`document.getElementById('games-tab-other').focus()`);
    await page.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'ArrowLeft', code: 'ArrowLeft'});
    await page.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'ArrowLeft', code: 'ArrowLeft'});
    await page.wait(`document.getElementById('games-tab-mine').getAttribute('aria-selected') === 'true' && document.querySelector('.game-directory').textContent.includes('Spring campaign')`, 'keyboard tab returns to saved own filter');
    await page.click('Administration');
    await page.evaluate(`document.querySelector('.game-list-filter select').value='all'; document.querySelector('.game-list-filter select').dispatchEvent(new Event('change', {bubbles:true}))`);
    await page.wait(`document.querySelectorAll('.admin-game').length === 6`, 'administrator list of every game');
    await checkLogExport(page);
    await page.evaluate(`document.querySelector('.admin-game > summary').click()`);
    await page.click('Abandon game');
    await page.wait(`window.portalRequests.some(request=>request.path.endsWith('/status') && request.body.action==='abandon' && request.body.expectedRevision===4)`, 'revision checked lifecycle action');
    await page.evaluate(`[...document.querySelectorAll('details > summary')].find(summary=>summary.textContent==='Player creation permissions').click()`);
    await page.wait(`document.querySelectorAll('.player-directory button').length >= 4`, 'administrator player directory');
    assert.equal(await page.evaluate(`[...document.querySelectorAll('.player-directory')].some(directory=>directory.textContent.includes('uid-'))`), false, 'Player directories omit UIDs for administrators');
    await page.click('Allow creation');
    await page.wait(`window.portalRequests.some(request=>request.path==='/api/admin/players/uid-bob/creation' && request.body.allowed===true)`, 'creator approval uses the selected identity');
    await page.send('Emulation.setDeviceMetricsOverride', {width:390, height:844, deviceScaleFactor:1, mobile:true});
    assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true, 'Portal fits a phone');
    await page.evaluate(`window.portalHasTurn=false; document.dispatchEvent(new Event('visibilitychange')); localStorage.removeItem('aor.setting.game-filter')`);
    await page.wait(`document.querySelector('link[rel=icon]').href !== ${JSON.stringify(readyIcon)}`, 'Game list becomes grayscale without awaiting games');
    await page.fill('#game-name', 'Friday with friends');
    await page.click('Create game');
    await page.wait(`window.portalRequests.some(request => request.path === '/api/games' && request.body?.name === 'Friday with friends')`, 'registered creation submits chosen name');
    await page.wait(`document.querySelector('.create-registered [role=alert]')`, 'creation failure surfaced');
    assert.equal(await page.evaluate(`window.portalRequests.find(request => request.path === '/api/games' && request.body?.name === 'Friday with friends').body.bots.length`), 1, 'Registered creation sends one Hard automated seat without difficulty options');
    assert.equal(await page.evaluate(`document.querySelectorAll('.automated-seat').length`), 1, 'Failed creation preserves selected opponents');

    assert.equal(await page.evaluate(`document.querySelector('#game-name').value`), 'Friday with friends', 'Failed registered creation preserves the game name');
    await page.send('Emulation.clearDeviceMetricsOverride');
    await checkFeedbackInbox(page);
    await page.send('Page.navigate', {url: web + '/tests/portal-harness.html?admin=false&feedback=1'});
    await page.wait(`document.querySelector('.portal')`, 'regular registered player directory');
    assert.equal(await page.evaluate(`document.querySelectorAll('.game-list-tabs [role=tab]').length`), 2, 'Every registered player has Own games and Other games tabs');
    assert.equal(await page.evaluate(`document.getElementById('games-tab-admin')`), null, 'Administrative controls are separate from spectator access');
    assert.equal(await page.evaluate("document.querySelector('.log-export')"), null);
    assert.equal(await page.evaluate("document.querySelector('.feedback-inbox-link, .feedback-inbox')"), null);
    assert.equal(await page.evaluate("window.portalRequests.some(r => r.path.startsWith('/api/admin/feedback'))"), false);
    await page.click('Other games');
    await page.wait(`document.querySelector('.game-directory').textContent.includes('Eastern trade routes')`, 'regular players can browse public games');
    console.log('Passed: spectator directory, unique player handles, independent turn favicon, creation, filters, administration, lifecycle and approvals.');
}

async function checkLogExport(page) {
    const from = '.log-export input[name=createdFrom]';
    const through = '.log-export input[name=createdThrough]';
    const submit = '.log-export button[type=submit]';
    const queries = () => page.evaluate(`window.portalRequests.filter(r => r.path.startsWith('/api/admin/logs'))
        .map(r => Object.fromEntries(new URL(r.path, location.origin).searchParams))`);
    await page.call(() => {
        window.logDownloads = [];
        window.portalLogGate = new Promise(resolve => {window.releaseLogPage = resolve;});
        window.originalAnchorClick = HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click = async function () {
            const bundle = await fetch(this.href).then(response => response.json());
            window.logDownloads.push({name: this.download, ...bundle});
        };
    });
    await page.fill(from, '2026-12-23');
    await page.fill(through, '2026-12-22');
    await page.wait(`document.querySelector('.log-export [role=alert]') && document.querySelector('${submit}').disabled`,
        'Reversed export dates block the download');
    assert.deepEqual(await queries(), []);

    await page.fill(through, '2026-12-26');
    await page.wait(`!document.querySelector('${submit}').disabled`, 'Corrected export dates');
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'log-export-desktop.png'), 1280, 900);
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'log-export-phone.png'), 390, 844, true);
    assert.equal(await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), true, 'Log export fits a phone');
    await assertTextContrast(page, 'Phone log export', '.log-export');
    await page.send('Emulation.clearDeviceMetricsOverride');
    await page.click('Export command logs');
    await page.wait(`document.querySelector('${submit}').disabled`, 'Export button disabled while waiting for a page');
    assert.deepEqual(await page.evaluate(`[...document.querySelectorAll('.log-export input')].map(field => field.value)`),
        ['2026-12-23', '2026-12-26']);
    await page.evaluate('window.releaseLogPage()');
    await page.wait('window.logDownloads.length === 1', 'Date-filtered game log bundle');
    const bundle = await page.evaluate('window.logDownloads[0]');
    const dates = {limit: '20', createdFrom: '2026-12-23', createdThrough: '2026-12-26'};
    assert.equal(bundle.name, 'aor-game-logs.json');
    assert.deepEqual(bundle.games.map(game => game.createdAt), [Date.UTC(2026, 11, 23), Date.UTC(2026, 11, 26)]);
    assert.deepEqual(bundle.games[1].bots, {p2: {difficulty: 'HARD', policyVersion: 'aor-hard-2026-12-19-1'}});
    assert.deepEqual(await queries(), [dates, {...dates, after: bundle.games[0].id}], 'Both dates follow the cursor');

    await page.fill(from, '');
    await page.fill(through, '2026-12-22');
    await page.click('Export command logs');
    await page.wait(`document.querySelector('.log-export [role=status]')?.textContent.includes('No games match')`,
        'No matches explained without downloading an empty file');
    assert.deepEqual((await queries()).at(-1), {limit: '20', createdThrough: '2026-12-22'});
    assert.equal(await page.evaluate('window.logDownloads.length'), 1);
    await page.click('Clear dates');
    await page.click('Export all command logs');
    await page.wait('window.logDownloads.length === 2', 'All games after clearing dates');
    assert.deepEqual((await queries()).slice(3), [{limit: '20'}, ...bundle.games.map(game => ({limit: '20', after: game.id}))]);
    assert.equal(await page.evaluate('window.logDownloads[1].games.length'), 3);
    await page.call(() => {HTMLAnchorElement.prototype.click = window.originalAnchorClick;});
}

async function checkFeedbackInbox(page) {
    await page.wait("document.querySelector('.feedback-inbox-link strong')?.textContent === '1'", 'Shared waiting badge');
    await page.evaluate("document.querySelector('.feedback-inbox-link').click()");
    await page.wait("document.querySelector('.feedback-image') && document.querySelector('.feedback-log pre')?.textContent === 'visible game entry'", 'Attached image and game log');
    await page.evaluate(`window.feedbackDownloads = []; HTMLAnchorElement.prototype.click = function () {
        window.feedbackDownloads.push({name: this.download, url: this.href});
    };`);
    await page.click('Download ZIP');
    await page.wait("window.feedbackDownloads?.[0]?.name === 'feedback-report-0.zip'", 'Report ZIP');
    assert.equal(await page.evaluate("window.feedbackDownloads[0].url.startsWith('blob:')"), true);
    assert.equal(await page.evaluate("window.portalRequests.some(r => r.path.endsWith('/review'))"), false);
    await page.click('Mark reviewed');
    await page.wait("document.querySelector('.feedback-list')?.textContent.includes('No reports are awaiting review') && document.querySelector('.feedback-queue-bar').textContent.includes('0 awaiting review')", 'Shared queue clears only after review');
    await page.evaluate("const select=document.querySelector('.feedback-queue-bar select'); select.value='all'; select.dispatchEvent(new Event('change', {bubbles:true}))");
    await page.wait("document.querySelectorAll('.feedback-row').length === 20 && document.querySelector('.feedback-detail .button-row')?.textContent.includes('Reviewed')", 'Reviewed feedback remains available');
    await page.click('Next page');
    await page.wait("document.querySelector('.feedback-message')?.textContent === 'Milan placement preview 20'", 'Older feedback page');
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'feedback-inbox-phone.png'), 390, 844, true);
    assert.equal(await page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), true);
    await page.send('Emulation.clearDeviceMetricsOverride');
    await page.click('Previous page');
    await page.wait("document.querySelector('.feedback-image')", 'Back to first feedback page');
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS, 'feedback-inbox-desktop.png'), 1280, 900);
}

if (process.env.AOR_BROWSER_SUITE === 'portal.browser.mjs') {
    const page = await open('about:blank');
    try {await checkPortal(page, process.env.MAP_WEB_URL);}
    finally {
        page.ws.close();
        await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
    }
}
