import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';
import {open, createGame, waitForMap} from './browser-support.mjs';
import {assertTextContrast} from './contrast-support.mjs';

export async function checkHosted(page, web, artifacts) {
    const fixture = await createGame(3, {name: 'Trade Routes'});
    const gameId = fixture.created.gameId;
    const snapshot = await fixture.snapshot(fixture.links[0]);
    snapshot.accountId = 'google-player';
    snapshot.game.players[0].name = '@alice';
    const spectator = {...snapshot, viewerId: null, accountId: null, pendingBid: null, submissionVersion: null,
        history: [], legalChoices: {commands: [], bidMin: null, bidMax: null},
        game: {...snapshot.game, hand: [], cardOffers: []}};
    const publicGame = {id: gameId, name: snapshot.name, status: 'ONGOING',
        stage: snapshot.game.stage, players: snapshot.game.players, actionPlayers: [], myMove: false};
    const publicRequests = [];
    const firebase = await readFile(new URL('./firebase-auth.stub.mjs', import.meta.url), 'utf8');
    const failures = [];
    const sessions = [];
    let account = null;
    let emailVerified = true;
    let holdSession = false;
    let releaseSession;
    const registrations = [];
    const creations = [];
    const intercept = async event => {
        const {method, params} = JSON.parse(event.data);
        if (method !== 'Fetch.requestPaused') return;
        try {
            const path = new URL(params.request.url).pathname;
            let body;
            if (path.endsWith('/firebase_auth.js')) body = firebase;
            else if (path === '/api/config') body = JSON.stringify({authMode: 'firebase', firebase: {
                apiKey: 'browser-test-key', projectId: 'browser-test', authDomain: 'browser-test.firebaseapp.com',
            }, pollIntervalMs: 1000, automataVersion: "aor-hard-test"});
            else if (!params.request.headers.Authorization) {
                const url = new URL(params.request.url);
                publicRequests.push(url.pathname + url.search);
                if (path === '/api/games' && url.searchParams.get('scope') === 'public') {
                    body = JSON.stringify({games: url.searchParams.get('status') === 'ongoing' ? [publicGame] : [], nextCursor: null});
                } else if (path === `/api/games/${gameId}`) body = JSON.stringify(spectator);
                else throw new Error(`Unexpected guest request: ${url.pathname + url.search}`);
            } else {
                const token = params.request.headers.Authorization;
                assert(['Bearer firebase-id-token', 'Bearer firebase-verified-token'].includes(token));
                if (path === '/api/me') {
                    sessions.push(token);
                    body = JSON.stringify({id: account?.id ?? 'google-player',
                        emailVerified: emailVerified || token === 'Bearer firebase-verified-token', account});
                    if (holdSession) {holdSession = false; await new Promise(resolve => {releaseSession = resolve;});}
                } else if (path === '/api/players/register') {
                    const registration = JSON.parse(params.request.postData);
                    registrations.push(registration);
                    account = {id: 'google-player', handle: registration.handle, admin: false, mayCreateGames: false};
                    body = JSON.stringify(account);
                } else if (path === '/api/players') {
                    const query = new URL(params.request.url).searchParams.get('q');
                    body = JSON.stringify([{id: 'player-bob', handle: 'bob'}, {id: 'player-carol', handle: 'carol'}]
                        .filter(player => player.handle.includes(query)));
                } else if (path === `/api/games/${gameId}`) body = JSON.stringify(snapshot);
                else if (path === '/api/games' && params.request.method === 'POST') {
                    creations.push(JSON.parse(params.request.postData));
                    body = JSON.stringify({gameId, name: creations.at(-1).name, registered: true, links: []});
                } else if (path === '/api/games') body = JSON.stringify({games: [], nextCursor: null});
                else throw new Error(`Unexpected hosted request: ${path}`);
            }
            await page.send('Fetch.fulfillRequest', {requestId: params.requestId, responseCode: 200,
                responseHeaders: [{name: 'Content-Type', value: path.endsWith('.js') ? 'text/javascript' : 'application/json'}],
                body: Buffer.from(body).toString('base64')});
        } catch (failure) {
            // Navigation may cancel a paused background request before its reply is fulfilled.
            if (/^Invalid InterceptionId\.?$/.test(failure.message)) return;
            failures.push(failure);
            try {
                await page.send('Fetch.failRequest', {requestId: params.requestId, errorReason: 'Failed'});
            } catch (cancelled) {
                if (!/^Invalid InterceptionId\.?$/.test(cancelled.message)) failures.push(cancelled);
            }
        }
    };
    page.ws.addEventListener('message', intercept);
    // Earlier portal checks may have loaded the real Firebase module into the HTTP cache.
    await page.send('Network.setCacheDisabled', {cacheDisabled: true});
    await page.send('Fetch.enable', {patterns: [{urlPattern: '*firebase_auth.js*'}, {urlPattern: '*/api/*'}]});
    try {
        async function check(description, action, path = '/play') {
            account = null;
            emailVerified = true;
            const previousDocument = await page.evaluate('performance.timeOrigin');
            await page.send('Page.navigate', {url: web + path});
            await page.wait(`performance.timeOrigin !== ${previousDocument} && window.firebaseTest`, 'Firebase in the new document');
            if (path.startsWith('/games/')) {
                await page.wait(`document.querySelector('.spectator-table .account-controls button')`, 'Guest table with a sign-in action');
                await page.click('Sign in to play');
                await page.wait(`document.querySelector('.game-sign-in[open]')`, 'Sign-in dialog');
            }
            await page.wait(`document.querySelector('.google-sign-in')?.checkVisibility()`, 'Google sign-in in the new document');
            await action();
            assert.deepEqual(failures, []);
            console.log(`Passed: ${description}`);
        }
        await check('The public lobby leads to a read-only table without signing in', async () => {
            const sessionCount = sessions.length;
            await page.wait(`document.querySelector('.game-directory .game-row')`, 'Public game directory');
            assert.match(await page.evaluate(`document.querySelector('.public-intro').textContent`), /strategy board game for 3–6 players/);
            assert.equal(await page.evaluate(`document.querySelector('option[value="my-move"], .create-registered, #games-tab-admin')`), null);
            await page.screenshot(join(artifacts, 'public-lobby-desktop.png'), 1280, 900);
            await page.screenshot(join(artifacts, 'public-lobby-phone.png'), 390, 844, true);
            assert.equal(await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), true);
            async function filterGames(status) {
                await page.evaluate(`(() => {
                    const filter = document.querySelector('.game-list-filter select');
                    filter.value = '${status}';
                    filter.dispatchEvent(new Event('change', {bubbles: true}));
                })()`);
            }
            await filterGames('finished');
            await page.wait(`document.querySelector('#games-list').textContent.includes('No games match this filter.')`, 'Guest status filter updates the directory');
            await filterGames('ongoing');
            await page.wait(`document.querySelector('.game-directory .game-row')`, 'Return to ongoing games');
            await page.evaluate(`document.querySelector('.public-sign-in-link').click()`);
            await page.wait(`document.activeElement.id === 'sign-in'`, 'The phone sign-in link moves focus to the account section');
            await page.evaluate(`document.querySelector('.game-directory .game-row').click()`);
            await page.wait(`document.querySelector('.spectator-table')`, 'Guest spectator table');
            assert.equal(await page.evaluate('location.pathname'), `/games/${gameId}`);
            assert.equal(await page.evaluate(`document.querySelector('#bid, .table-hand, .command-dock')`), null);
            assert.equal(await page.evaluate(`document.querySelector('.game-sign-in').open`), false);
            await waitForMap(page, spectator);
            await page.screenshot(join(artifacts, 'guest-table-desktop.png'), 1280, 900);
            await page.screenshot(join(artifacts, 'guest-table-phone.png'), 390, 844, true);
            assert.equal(await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), true);
            await page.screenshot(join(artifacts, 'guest-table-narrow.png'), 320, 700, true);
            assert(await page.evaluate(`(() => {
                const label = document.querySelector('#tool-personal .user-name');
                return label.scrollWidth <= label.clientWidth && label.textContent === 'Options';
            })()`), 'Guests have a readable options trigger even on narrow phones');
            await page.evaluate(`document.querySelector('.guest-sign-in').focus()`);
            await page.click('Sign in to play');
            await page.click('Back to game');
            await page.wait(`document.activeElement === document.querySelector('.guest-sign-in')`, 'Closing sign-in restores focus to its trigger');
            assert.equal(sessions.length, sessionCount);
            assert(publicRequests.includes('/api/games?scope=public&status=ongoing'));
            assert(publicRequests.includes(`/api/games/${gameId}`));
            await page.send('Emulation.clearDeviceMetricsOverride');
        }, '/');
        await check('Google button artwork and desktop layout', async () => {
            await page.wait(`document.querySelector('.google-sign-in img').complete`, 'Google button artwork');
            await page.screenshot(join(artifacts, 'hosted-sign-in.png'), 1280, 900);
            assert.equal(await page.evaluate(`document.querySelector('.google-sign-in img').naturalWidth > 0`), true);
            for (const theme of ['dark', 'light']) {
                await page.evaluate(`document.documentElement.dataset.theme = '${theme}'`);
                await assertTextContrast(page, `${theme} sign-in`);
                await page.click('Create account');
                await assertTextContrast(page, `${theme} sign-up`);
                if (theme === 'dark') {
                    await page.screenshot(join(artifacts, 'contrast-dark-sign-up.png'), 1280, 900);
                    await page.screenshot(join(artifacts, 'contrast-dark-sign-up-phone.png'), 390, 844, true);
                    await assertTextContrast(page, 'dark phone sign-up');
                    await page.send('Emulation.clearDeviceMetricsOverride');
                }
                await page.click('Sign in');
            }
        });
        await check('Switching account mode preserves the email and password draft', async () => {
            await page.fill('input[type=email]', 'player@example.com');
            await page.fill('input[type=password]', 'fixture-password');
            await page.click('Create account');

            assert.equal(await page.evaluate(`document.querySelector('input[type=email]').value`), 'player@example.com');
            assert.equal(await page.evaluate(`document.querySelector('input[type=password]').value`), 'fixture-password');
            assert.equal(await page.evaluate(`document.querySelector('input[type=password]').autocomplete`), 'new-password');
            assert.equal(await page.evaluate(`document.querySelector('input[type=password]').minLength`), 12);
            await page.screenshot(join(artifacts, 'hosted-sign-up.png'), 1280, 900);
            await page.screenshot(join(artifacts, 'hosted-sign-up-mobile.png'), 390, 844, true);
            assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true);
            await page.click('Sign in');
            assert.equal(await page.evaluate(`document.querySelector('input[type=password]').autocomplete`), 'current-password');
            assert.equal(await page.evaluate(`document.querySelector('input[type=password]').value`), 'fixture-password');
            await page.send('Emulation.clearDeviceMetricsOverride');
        });
        await check('Password reset works without submitting the sign-in form', async () => {
            await page.fill('input[type=email]', 'player@example.com');

            await page.click('Reset password');

            await page.wait(`document.querySelector('[role=status]')?.textContent.includes('password reset email')`, 'Reset confirmation');
            assert.deepEqual(await page.evaluate(`window.firebaseTest.calls.find(call => call.method === 'sendPasswordResetEmail')`),
                {method: 'sendPasswordResetEmail', email: 'player@example.com'});
            assert.equal(await page.evaluate(`window.firebaseTest.calls.some(call => call.method === 'signInWithEmailAndPassword')`), false);
        });
        await check('Email verification opens registration on returning to the signup tab', async () => {
            emailVerified = false;
            await page.click('Create account');
            await page.fill('input[type=email]', 'player@example.com');
            await page.fill('input[type=password]', 'fixture-password');

            await page.evaluate(`document.querySelector('form').requestSubmit()`);

            await page.wait(`document.querySelector('h1')?.textContent === 'Verify your email'`, 'Account email verification');
            assert.deepEqual(await page.evaluate(`window.firebaseTest.calls.find(call => call.method === 'createUserWithEmailAndPassword')`),
                {method: 'createUserWithEmailAndPassword', email: 'player@example.com', password: 'fixture-password'});
            assert.deepEqual(await page.evaluate(`window.firebaseTest.calls.filter(call => call.method === 'sendEmailVerification')`),
                [{method: 'sendEmailVerification', url: web + '/play'}]);
            await page.evaluate(`window.firebaseTest.rejectContinueUrl = true`);
            await page.click('Resend email');
            await page.wait(`document.querySelector('[role=status]')?.textContent.includes('Verification email sent')`, 'Verification email still sends from alternate domains');
            assert.deepEqual(await page.evaluate(`window.firebaseTest.calls.filter(call => call.method === 'sendEmailVerification').map(call => call.url)`),
                [web + '/play', web + '/play', null]);
            await page.click('I’ve verified my email');
            await page.wait(`document.querySelector('[role=status]')?.textContent.includes('Verification is still pending')`, 'Unverified account can retry');
            await page.evaluate(`window.firebaseTest.setEmailVerified(true); window.dispatchEvent(new FocusEvent('focus'))`);
            await page.wait(`document.querySelector('input[autocomplete=username]')`, 'Player registration without signing back in');
            assert.equal(sessions.at(-1), 'Bearer firebase-verified-token');
            assert.equal(await page.evaluate(`window.firebaseTest.calls.some(call => call.method === 'signInWithEmailAndPassword')`), false);
        });
        await check('Google popup disables concurrent sign-in actions', async () => {
            await page.click('Sign in with Google');
            await page.wait(`window.firebaseTest.popup !== null`, 'Google popup starts without email or password');
            assert.equal(await page.evaluate(`[...document.querySelectorAll('button')].every(button => button.disabled)`), true);
            assert.deepEqual(await page.evaluate(`window.firebaseTest.calls.find(call => call.method === 'signInWithPopup')`), {method: 'signInWithPopup', provider: 'google.com'});
        });
        for (const code of ['auth/popup-closed-by-user', 'auth/cancelled-popup-request']) {
            await check(`${code} allows a quiet retry`, async () => {
                const before = sessions.length;
                await page.click('Sign in with Google');
                await page.evaluate(`window.firebaseTest.finishPopup(${JSON.stringify(code)})`);
                await page.wait(`!document.querySelector('.google-sign-in').disabled`, 'Popup cancellation allows retry');
                assert.equal(await page.evaluate(`document.querySelector('[role=alert]') === null`), true);
                assert.equal(sessions.length, before, 'Cancellation does not request an authenticated session');
            });
        }

        for (const [code, message] of [
            ['auth/popup-blocked', 'Allow popups for this site'],
            ['auth/unauthorized-domain', 'Sign-in is not enabled for this website address'],
            ['auth/operation-not-allowed', 'This sign-in method has not been enabled'],
            ['auth/account-exists-with-different-credential', 'Use your existing method to sign in'],
        ]) {
            await check(`${code} explains how to continue`, async () => {
                await page.click('Sign in with Google');
                await page.evaluate(`window.firebaseTest.finishPopup(${JSON.stringify(code)})`);
                await page.wait(`document.querySelector('[role=alert]')?.textContent.includes(${JSON.stringify(message)})`, code);
                assert.equal(await page.evaluate(`document.querySelector('.google-sign-in').disabled`), false);
            });
        }

        await check('New Google users choose a player identity through the shared session flow', async () => {
            const before = sessions.length;
            await page.click('Create account');
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('input[autocomplete=username]')`, 'Player registration');
            assert.equal(sessions.length, before + 1, 'Firebase ID token opens the server session');
            assert.equal(await page.evaluate(`document.querySelector('input[autocomplete=nickname]')`), null, 'Registration only asks for a handle');
            await page.fill('input[autocomplete=username]', '123-player');
            assert.equal(await page.evaluate(`document.querySelector('input[autocomplete=username]').checkValidity()`),
                false, 'Handles must still start with a letter');
            await page.fill('input[autocomplete=username]', 'New-Player');
            assert.equal(await page.evaluate(`document.querySelector('input[autocomplete=username]').checkValidity()`),
                true, 'Native handle validation accepts uppercase letters');
            await page.click('Register player');
            await page.wait(`document.querySelector('.portal-header .account-controls')?.textContent.includes('@New-Player')`, 'Handle-only registration opens the dashboard');
            assert.deepEqual(registrations, [{handle: 'New-Player'}]);
        });
        const registeredAccount = {id: 'google-player', handle: 'alice', admin: false, mayCreateGames: false};
        await check('Registered Google users see their games', async () => {
            account = registeredAccount;
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('.portal-header .account-controls')`, 'Registered player dashboard');
            assert.equal(await page.evaluate(`document.querySelector('.account-controls').textContent.includes('@alice')`), true);
        });
        await check('Online games allow mixed tables with fixed Hard automated opponents', async () => {
            account = {...registeredAccount, mayCreateGames: true};
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('.create-registered form')`, 'approved game creation');
            await page.evaluate(`document.querySelector('.create-registered').open = true`);
            await page.fill('#game-name', 'Alice, Bob and an automated opponent');
            assert.match(await page.evaluate(`document.querySelector('.automated-opponents').textContent`),
                /experimental.*Latest update: aor-hard-test/);
            assert.equal(await page.evaluate(`document.querySelectorAll('.automated-opponents select').length`), 0);
            assert.equal(await page.evaluate(`document.querySelector('.create-registered form > button').disabled`), true,
                'One registered player cannot start an online game');
            await page.fill('input[type=search]', 'bob');
            await page.wait(`document.querySelector('[aria-label="Matching players"]')?.textContent.includes('@bob')`, 'Bob appears in the directory');
            await page.click('@bob');
            assert.equal(await page.evaluate(`document.querySelector('.create-registered form > button').disabled`), true,
                'Two registered players cannot start an online game');
            await page.click('Add automated opponent');
            assert.equal(await page.evaluate(`document.querySelector('.create-registered form > button').disabled`), false);
            await page.screenshot(join(artifacts, 'hosted-creation-desktop.png'), 1280, 900);
            await page.screenshot(join(artifacts, 'hosted-creation-phone.png'), 390, 844, true);
            assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true,
                'Online creation fits a phone');
            await page.click('Create game');
            await page.wait(`location.pathname === '/games/${gameId}' && document.readyState === 'complete'`, 'hosted creation navigates to the game');
            assert.deepEqual(creations.at(-1).players, ['google-player', 'player-bob']);
            assert.deepEqual(creations.at(-1).bots, [{}]);
            assert.equal(creations.at(-1).name, 'Alice, Bob and an automated opponent');
            await page.send('Emulation.clearDeviceMetricsOverride');
        });
        await check('The header names open game options and personal options with sign out', async () => {
            account = registeredAccount;
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('.game-header #tool-personal[aria-expanded=false] .user-name')?.textContent === '@alice'`, 'Closed account menu');
            assert.equal(await page.evaluate(`document.querySelector('.game-header #tool-configuration .game-name').textContent`), snapshot.name);
            assert.equal(await page.evaluate(`document.querySelector('.account-controls, .table-tools')`), null, 'No duplicate account controls or bottom bar');
            assert.equal(await page.evaluate(`[...document.querySelectorAll('button')].filter(button => button.textContent === 'Sign out').length`), 1);
            assert.equal(await page.evaluate(`document.querySelector('#tool-panel-personal .sign-out').checkVisibility()`), false);
            assert.equal(await page.evaluate(`document.querySelectorAll('.game-table a[href="/play"]').length`), 1,
                'The logo owns game-list navigation');
            assert.equal(await page.evaluate(`document.querySelector('.game-header .games-home').getAttribute('href')`), '/play');
            assert.equal(await page.evaluate(`document.querySelector('.game-header .games-home').getAttribute('aria-label')`), 'My games');
            assert.equal(await page.evaluate(`document.querySelector('.private-seat-link')`), null, 'Hosted games use accounts');
            await page.fill('#bid', '19');
            await page.evaluate(`void (window.retainedGame = document.querySelector('.game-table'))`);
            const sessionCount = sessions.length;
            await page.evaluate(`window.firebaseTest.refresh()`);
            await page.wait(`document.querySelector('#bid')?.value === '19'`, 'Same-account refresh retains the bid');
            await page.wait(`document.querySelector('.game-table') === window.retainedGame`, 'Mounted table survives refreshed credentials');
            for (let attempt = 0; attempt < 50 && sessions.length === sessionCount; attempt++) await new Promise(resolve => setTimeout(resolve, 20));
            assert(sessions.length > sessionCount, 'Refresh actually requested a new session');
            assert.equal(await page.evaluate(`document.querySelector('.game-table') === window.retainedGame && document.querySelector('#bid').value === '19'`), true);
            await waitForMap(page, snapshot);
            async function activate(selector, mobile) {
                const point = await page.call(function (selector) {
                    const button = document.querySelector(selector);
                    button.scrollIntoView({block: 'nearest', behavior: 'instant'});
                    const rect = button.getBoundingClientRect();
                    const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
                    return button.contains(document.elementFromPoint(x, y)) ? {x, y} : null;
                }, selector);
                assert(point, `${selector} is reachable`);
                if (mobile) {
                    await page.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [point]});
                    await page.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
                    // Let the transient touch highlight clear before capturing the open menu.
                    await new Promise(resolve => setTimeout(resolve, 250));
                } else {
                    for (const type of ['mousePressed', 'mouseReleased']) {
                        await page.send('Input.dispatchMouseEvent', {type, ...point, button: 'left', clickCount: 1});
                    }
                }
            }
            async function checkMenus(mobile) {
                const device = mobile ? 'phone' : 'desktop';
                await activate('#tool-configuration', mobile);
                await page.wait(`document.querySelector('#tool-configuration[aria-expanded=true]') &&
                    document.querySelector('#tool-panel-configuration .agreement-preference input')?.checkVisibility() &&
                    !document.querySelector('#tool-panel-personal').checkVisibility()`, 'The game name opens game options');
                await page.viewportScreenshot(join(artifacts, `hosted-game-menu-${device}.png`));
                await activate('#tool-personal', mobile);
                await page.wait(`document.querySelector('#tool-personal[aria-expanded=true]') &&
                    !document.querySelector('#tool-panel-configuration').checkVisibility() &&
                    document.querySelector('#tool-panel-personal .personal-options').checkVisibility() &&
                    document.querySelector('#tool-panel-personal .sign-out').checkVisibility()`, 'The account menu replaces game options');
                assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '19', 'Switching menus keeps the draft');
                await page.viewportScreenshot(join(artifacts, `hosted-personal-menu-${device}.png`));
            }
            await page.screenshot(join(artifacts, 'hosted-game-header.png'), 1280, 900);
            assert(await page.evaluate(`document.querySelector('.game-header').getBoundingClientRect().height <= 68`), 'Desktop game overview remains compact');
            await checkMenus(false);
            await activate('#tool-personal', false);
            await page.screenshot(join(artifacts, 'hosted-game-header-mobile.png'), 390, 844, true);
            assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true, 'Table fits a phone');
            assert.equal(await page.evaluate(`(() => {
                const feedback = document.querySelector('.feedback-entry').getBoundingClientRect();
                const stage = document.querySelector('.header-stage').getBoundingClientRect();
                return stage.right <= feedback.left && stage.top < feedback.bottom && feedback.top < stage.bottom;
            })()`), true, 'The phone header keeps feedback beside the phase');
            await checkMenus(true);
            await activate('#tool-panel-personal .sign-out', true);
            await page.wait(`document.querySelector('.spectator-table .guest-sign-in') && !document.querySelector('#bid, .table-hand, .sign-out')`, 'In-game sign out clears private controls and returns to spectating');
            await page.send('Emulation.clearDeviceMetricsOverride');
        }, `/games/${gameId}`);
        await check('Identity changes clear drafts and ignore older session responses', async () => {
            account = registeredAccount;
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('#bid')`, 'First account table');
            await page.fill('#bid', '23');
            await page.evaluate(`void (window.firstAccountTable = document.querySelector('.game-table'))`);
            holdSession = true;
            await page.evaluate(`window.firebaseTest.refresh()`);
            for (let attempt = 0; attempt < 100 && !releaseSession; attempt++) await new Promise(resolve => setTimeout(resolve, 10));
            assert(releaseSession, 'Hold the first identity session refresh');
            account = {...registeredAccount, id: 'other-player', handle: 'bobby'};
            await page.evaluate(`window.firebaseTest.switchUser('other-player')`);
            await page.wait(`document.querySelector('#tool-personal')?.textContent.includes('@bobby')`, 'Second account table');
            assert.equal(await page.evaluate(`document.querySelector('#bid').value`), '0');
            assert.equal(await page.evaluate(`document.querySelector('.game-table') === window.firstAccountTable`), false);
            releaseSession(); releaseSession = undefined;
            await new Promise(resolve => setTimeout(resolve, 150));
            assert.equal(await page.evaluate(`document.querySelector('#tool-personal').textContent.includes('@bobby') && document.querySelector('#bid').value === '0'`), true, 'An old response cannot restore the former session or draft');
        }, `/games/${gameId}`);
        await check('Google users can sign out', async () => {
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('.account-pending')`, 'Signed-in user');

            await page.click('Sign out');

            await page.wait(`document.querySelector('.google-sign-in')`, 'Sign out returns to sign-in');
            assert.equal(await page.evaluate(`document.querySelector('.account-controls') === null`), true);
        });
        await check('Server email verification remains required for Google users', async () => {
            emailVerified = false;
            await page.evaluate(`window.firebaseTest.setEmailVerified(false)`);
            await page.click('Sign in with Google');
            await page.evaluate(`window.firebaseTest.finishPopup()`);
            await page.wait(`document.querySelector('h1')?.textContent === 'Verify your email'`, 'Server verification requirement');
            assert.equal(await page.evaluate(`document.querySelector('input[autocomplete=username]') === null`), true);
        });
        await check('Email and password sign-in still opens the dashboard', async () => {
            account = registeredAccount;
            await page.fill('input[type=email]', 'player@example.com');
            await page.fill('input[type=password]', 'fixture-password');
            await page.evaluate(`document.querySelector('form').requestSubmit()`);
            await page.wait(`document.querySelector('.portal-header .account-controls')`, 'Email and password sign-in');
            assert.equal(await page.evaluate(`window.firebaseTest.calls.filter(call => call.method === 'signInWithEmailAndPassword').length`), 1);
        });
        await check('Sign-in fits a phone with a usable Google touch target', async () => {
            await page.screenshot(join(artifacts, 'hosted-sign-in-mobile.png'), 390, 844, true);
            assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), true);
            assert.equal(await page.evaluate(`document.querySelector('.google-sign-in').getBoundingClientRect().height >= 44`), true);
        });
    } finally {
        await page.send('Fetch.disable');
        await page.send('Network.setCacheDisabled', {cacheDisabled: false});
        page.ws.removeEventListener('message', intercept);
        await page.send('Emulation.clearDeviceMetricsOverride');
    }
}

if (process.env.AOR_BROWSER_SUITE === 'hosted.browser.mjs') {
    const page = await open('about:blank');
    try {
        await checkHosted(page, process.env.MAP_WEB_URL, process.env.AOR_BROWSER_ARTIFACTS);
    } finally {
        page.ws.close();
        await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
    }
}
