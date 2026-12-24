import assert from 'node:assert/strict';
import {join} from 'node:path';
import {open} from './browser-support.mjs';
import {checkFinished} from './table.browser.mjs';

const web = process.env.MAP_WEB_URL;
const page = await open('about:blank');
const click = selector => page.evaluate(`document.querySelector('${selector}').click()`);
const consent = '.playtest-consent input';
const survey = 'dialog[open] .playtest-results';
const capture = name => page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, name + '.png'));

// Exercise the real API and bots. Distinguish a rejected survey from a lost creation response.
function observePlaytest() {
    const send = window.fetch.bind(window);
    window.thinkTimes = [];
    window.answers = [];
    window.polls = 0;
    window.fetch = async (input, options) => {
        const path = String(input);
        if (path.endsWith('/playtest')) {
            window.answers.push(JSON.parse(options.body));
            if (window.rejectSurvey && window.answers.length === 1) {
                return Response.json({code: 'STORAGE_UNAVAILABLE'}, {status: 503});
            }
        }
        if (path.endsWith('/bots/commands')) {
            const {seat, thinkMillis} = JSON.parse(options.body);
            window.thinkTimes.push({seat, thinkMillis});
        }
        const response = await send(input, options);
        if (options?.headers?.['If-None-Match']) window.polls++;
        if (!response.ok) return response;
        if (path.endsWith('/playtest/rematch') && !window.nextGame) {
            window.nextGame = (await response.json()).gameId;
            throw new TypeError('Offline');
        }
        if (path.endsWith('/playtests/eligibility')) window.eligible = (await response.clone().json()).eligible;
        return response;
    };
}

async function viewport(mobile) {
    await page.send('Emulation.setDeviceMetricsOverride', {
        width: mobile ? 390 : 1440, height: mobile ? 844 : 980, deviceScaleFactor: 1, mobile,
    });
}

// Check the actual hit target after scrolling, including inside the results dialog.
async function reachable(selector, label) {
    assert(await page.call(async (selector, label) => {
        const target = [...document.querySelectorAll(selector)].find(node => !label || node.textContent === label);
        if (!target || target.disabled) return false;
        target.scrollIntoView({block: 'center'});
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const box = target.getBoundingClientRect();
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
            target.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
    }, selector, label), `Reachable ${label ?? selector} without horizontal scrolling`);
}

async function expectOptIn() {
    await page.wait(`document.querySelector('${consent}')`, 'server authorizes this setup');
    assert.equal(await page.evaluate(`document.querySelector('${consent}').checked`), false,
        'Consent must be explicit for this setup');
}

async function prepareLocal(name) {
    await page.wait(`document.querySelector('#names')`, 'local creation');
    await page.fill('#game-name', name);
    await page.fill('#names', 'Ada');
    await page.click('Add automated opponent');
    await page.click('Add automated opponent');
    await expectOptIn();
}

async function enterGame() {
    await page.click('Create game');
    await page.wait(`document.querySelectorAll('.seat-links a').length === 1`, 'one human link');
    const url = await page.evaluate(`document.querySelector('.seat-links a').href`);
    await page.send('Page.navigate', {url});
    return opening();
}

async function opening() {
    await page.wait(`document.querySelector('#bid') && document.querySelectorAll('.player-status').length === 2`,
        'both real workers have bid');
    const samples = await page.evaluate('window.thinkTimes');
    const state = await page.snapshot();
    assert.deepEqual(new Set(samples.map(sample => sample.seat)), new Set(state.submitted),
        'Both automated bids report computation time');
    assert(samples.every(({thinkMillis: ms}) => Number.isInteger(ms) && ms >= 0 && ms <= 60000));
    assert(state.playtest && state.playtest.version == null, 'Enrolled but still blind');
    assert(state.automation.players.every(bot => bot.policyVersion === 'hard'),
        'The participant snapshot masks both assigned controller versions');
    assert.doesNotMatch(await page.evaluate('document.body.innerText'), /aor-hard-|earlier purchase policy|December 19 purchase policy/i);
    return state;
}

async function abandon() {
    await click('#tool-configuration');
    await click('.abandon-game');
    await page.wait(`document.querySelector('dialog[open]')?.textContent.includes('ends it immediately')`,
        'solo game can be ended');
    await page.click('Agree and abandon game');
    await page.wait(`document.querySelector('${survey}')`, 'survey before reveal');
    assert.equal(await page.evaluate(`document.querySelectorAll('${survey}').length`), 1);
    assert.doesNotMatch(await page.evaluate('document.body.innerText'), /You played against/);
    assert.equal((await page.snapshot()).playtest.version ?? null, null);
}

async function reviewWorkspace(workspace, comment, screenshot) {
    await click('.final-scores-dialog .close-detail');
    // Abandoning from Game options leaves the menu open behind the survey.
    await page.evaluate("document.querySelector('#tool-panel-configuration .tool-close')?.click()");
    await reachable(`#tab-${workspace}`);
    await click(`#tab-${workspace}`);
    await page.wait(`document.querySelector('#workspace-${workspace}')?.checkVisibility()`, workspace);
    if (workspace === 'notes') {
        await page.wait("document.querySelector('#player-notes')", 'notes ready');
        await page.fill('#player-notes', 'Private draft');
    }
    await reachable('.game-header button', 'Automata feedback');
    await capture(screenshot);
    await page.evaluate(`[...document.querySelectorAll('.game-header button')]
        .find(button => button.textContent === 'Automata feedback').focus()`);
    await page.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'Enter', code: 'Enter', text: '\r', windowsVirtualKeyCode: 13});
    await page.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13});
    await page.wait(`document.querySelector('${survey} textarea')`, 'direct return to the survey');
    assert.equal(await page.evaluate("document.querySelector('.final-scores')"), null);
    assert.equal(await page.evaluate(`document.querySelector('${survey} textarea').value`), comment);
    assert.equal(await page.evaluate(`document.querySelector('${survey} input:checked').value`), '3');
    await reachable('dialog[open] button', 'Submit feedback');
    await click('.final-scores-dialog .close-detail');
    await page.wait("document.activeElement.textContent === 'Automata feedback'", 'return focus to survey button');
    assert(await page.evaluate(`document.querySelector('#workspace-${workspace}').checkVisibility()`));
    if (workspace === 'notes') {
        assert.equal(await page.evaluate("document.querySelector('#player-notes').value"), 'Private draft');
        await page.fill('#player-notes', '');
    }
}

async function answerSurvey() {
    const comment = 'Venice kept overbidding.';
    await click(`${survey} input[value="3"]`);
    await page.fill(`${survey} textarea`, comment);
    await reviewWorkspace('activity', comment, 'playtest-activity-desktop');
    await page.click('Automata feedback');
    await page.evaluate('window.rejectSurvey = true; window.polls = 0;');
    await reachable('dialog[open] button', 'Submit feedback');
    await capture('playtest-survey-desktop');
    await page.click('Submit feedback');
    await page.wait(`document.querySelector('${survey} [role=alert]') && window.polls > 0`, 'retry after polling');
    assert.equal(await page.evaluate(`document.querySelector('${survey} textarea').value`), comment);
    assert.equal(await page.evaluate(`document.querySelector('${survey} input:checked').value`), '3');
    await page.click('Submit feedback');
    const version = await reveal();
    const answers = await page.evaluate('window.answers');
    assert.equal(answers.length, 2, 'one request for each explicit attempt');
    assert.equal(answers[1].difficulty, 3);
    assert.equal(answers[1].comment, comment);
    return version;
}

async function reveal() {
    await page.wait(`document.querySelector('dialog[open]')?.textContent.includes('You played against')`, 'reveal');
    const {playtest} = await page.snapshot();
    assert(['INCUMBENT', 'IMPROVED'].includes(playtest.version));
    const label = playtest.version === 'INCUMBENT' ? 'earlier' : 'December 19';
    assert.match(await page.evaluate('document.body.innerText'), new RegExp(`You played against Hard with the ${label} purchase policy`));
    assert.equal(await page.evaluate(`document.querySelector('${survey} textarea')`), null);
    assert.doesNotMatch(await page.evaluate("document.querySelector('.result-controls').textContent"), /Automata feedback/);
    return playtest.version;
}

async function checkPair() {
    await viewport(false);
    await prepareLocal('Playtest');
    await click(consent);
    await click('.creation-settings summary');
    await page.click('European map');
    await page.wait(`window.eligible === false && !document.querySelector('${consent}')`,
        'ineligible European map');
    await page.click('Original map');
    await expectOptIn();
    await click(consent);
    await page.fill('#names', 'Ada\nHugo');
    await page.wait(`!document.querySelector('${consent}')`, 'no unilateral consent for other humans');
    await page.fill('#names', 'Ada');
    await expectOptIn();
    await reachable(consent);
    await click(consent);
    await capture('playtest-consent-desktop');
    const first = await enterGame();
    await abandon();
    const version = await answerSurvey();
    await page.reload();
    assert.equal(await reveal(), version, 'Reload restores the reveal');
    await viewport(true);
    await reachable('dialog[open] button', 'Play the other version');
    await capture('playtest-rematch-phone');
    // Lose a real creation response. Retrying must re-open the same fresh game.
    await page.click('Play the other version');
    await page.wait(`document.querySelector('${survey} [role=alert]') && window.nextGame`, 'retry rematch');
    const next = await page.evaluate('window.nextGame');
    await page.click('Play the other version');
    const second = await opening();
    assert.equal(second.gameId, next);
    assert.notEqual(second.gameId, first.gameId);
    assert.deepEqual(second.game.ruleOptions, first.game.ruleOptions);
    await abandon();
    await reachable('dialog[open] button', 'Skip');
    await capture('playtest-survey-phone');
    await page.click('Skip');
    assert.notEqual(await reveal(), version, 'Rematch switches opponents even when the survey is skipped');
    return first;
}

async function checkScoreDialog(first) {
    // Present a completed table using the same synthetic scores as the results suite.
    await checkFinished(page, web, first);
    await click('.final-scores-toggle');
    await page.wait(`document.querySelector('${survey} textarea')`, 'survey below final scores');
    await page.fill('#playtest-comment', 'A draft');
    await click(`${survey} input[value="3"]`);
    await click('#result-tab-statistics');
    await reviewWorkspace('activity', 'A draft', 'playtest-activity-phone');
    await click('.final-scores-toggle');
    await reviewWorkspace('notes', 'A draft', 'playtest-notes-phone');
    await click('.final-scores-toggle');
    await page.wait(`document.querySelector('#playtest-comment')?.value === 'A draft'`,
        'Results tabs and dismissal retain the draft');
    await reachable('dialog[open] button', 'Skip');
    await capture('playtest-final-phone');
}

async function checkWithdrawal() {
    await page.send('Page.navigate', {url: web + '/play'});
    await prepareLocal('Withdrawal');
    await click(consent);
    await enterGame();
    await page.fill('#bid', '7');
    await click('#tool-configuration');
    await click('.playtest-withdraw summary');
    await reachable('button', 'Confirm withdrawal');
    await page.click('Confirm withdrawal');
    await page.wait(`!document.querySelector('.playtest-withdraw')`, 'withdrawal is reflected in the active game');
    assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '7', 'Withdrawal preserves a bid draft');
    await page.reload();
    await page.wait(`document.querySelector('#bid')`, 'game still playable');
    assert.equal((await page.snapshot()).playtest ?? null, null);
}

async function checkRegisteredCreation() {
    // Synthetic account and dashboard. Eligibility still goes to the real server.
    await page.send('Page.navigate', {url: web + '/tests/portal-harness.html'});
    await page.wait(`document.querySelector('.create-registered > summary')`, 'registered creator');
    await click('.create-registered > summary');
    await page.fill('#game-name', 'Registered opt-in');
    for (let i = 0; i < 3; i++) await page.click('Add automated opponent');
    await expectOptIn();
    await reachable(consent);
    await click(consent);
    await capture('playtest-consent-phone');
    await page.click('Create game');
    await page.wait(`document.querySelector('.create-registered [role=alert]')`, 'creation error');
    assert.equal(await page.evaluate(`window.portalRequests.find(request => request.path === '/api/games').body.playtest`), true);
    assert.equal(await page.evaluate(`document.querySelector('${consent}').checked`), true,
        'A rejected creation preserves consent for the same setup');
}

try {
    await page.send('Page.enable');
    await page.send('Page.addScriptToEvaluateOnNewDocument', {source: `(${observePlaytest})();`});
    await page.send('Page.navigate', {url: web + '/play'});
    const first = await checkPair();
    await checkScoreDialog(first);
    await checkWithdrawal();
    await checkRegisteredCreation();
    console.log('Passed: opt-in, eligible setups, blind play, survey retry, durable reveal, rematch, skip and withdrawal.');
} catch (failure) {
    console.log(await page.evaluate(`({text: document.body.innerText.slice(-550), samples: window.thinkTimes})`));
    throw failure;
} finally {
    page.ws.close();
    await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
}
