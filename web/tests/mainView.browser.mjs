import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open} from './browser-support.mjs';

export async function checkMainView(page) {
    await page.wait(`document.querySelector('#bid')`, 'Initial capital bidding');
    for (const [width, height, mobile] of [[1280, 900, false], [390, 844, true], [320, 640, true]]) {
        await page.send('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile});
        await page.wait(`document.querySelector('.game-table').getBoundingClientRect().right <= innerWidth`, 'Table reflows');
        await page.wait(`document.querySelector('.workspace-tabs').getAttribute('aria-orientation') === '${mobile ? 'vertical' : 'horizontal'}'`, 'Workspace navigation reflows');
        assert.deepEqual(await page.evaluate(`[...document.querySelectorAll('.workspace-tabs button')].map(button => button.getAttribute('aria-label'))`),
            ['Map', 'Commodities', 'Advances', 'Activity', 'Notes', ...(mobile ? ['Players'] : [])]);
        assert.equal(await page.evaluate(`document.querySelector('.workspace-tabs').getAttribute('aria-orientation')`), mobile ? 'vertical' : 'horizontal');
        assert.equal(await page.evaluate(`(() => {
            const tabs=[...document.querySelectorAll('.workspace-tabs button')];
            return tabs.every((tab,index)=>{
                const icon=tab.querySelector('svg[aria-hidden="true"]');
                const rect=tab.getBoundingClientRect();
                return icon?.getBoundingClientRect().width>0 && rect.left>=0 && rect.right<=innerWidth &&
                    (index===0 || (${mobile}
                        ? tabs[index-1].getBoundingClientRect().bottom<=rect.top
                        : tabs[index-1].getBoundingClientRect().right<=rect.left));
            });
        })()`), true, 'Workspace icons fit without overlapping in their horizontal or vertical rail');
        await page.evaluate(`document.querySelector('#tab-markets').click()`);
        await page.wait(`document.querySelector('.market-tile')?.checkVisibility()`, 'Commodities populate during bidding');
        const initial = await page.snapshot();
        assert(initial.game.commodityPayouts.length > 0);
        assert.equal(await page.evaluate(`document.querySelectorAll('.market-tile').length`), initial.game.commodityPayouts.length);
        assert.equal(await page.evaluate(`document.querySelectorAll('.market-tile .owner-payout').length`), 0, 'Setup has no premature payout forecasts');
        assert.equal(await page.evaluate(`document.querySelector('.table-effects')`), null, 'Turn information has no bottom disclosure');
        assert.equal(await page.evaluate(`document.querySelector('.table-tools')`), null, 'There is no bottom tools bar');
        assert.deepEqual(await page.evaluate(`[...document.querySelectorAll('.game-header .tool-trigger')].map(button => button.textContent)`),
            [initial.name, initial.game.players.find(player => player.id === initial.viewerId).name],
            'The game and player names open the header menus');
        assert.equal(await page.evaluate(`document.querySelector('.tool-panel :is(pre, textarea, form, [role=tab]), #command, .history-editor')`), null,
            'The menus have no command entry, command log, or history editor');
        const header = await page.evaluate(`(() => {
            const bar = document.querySelector('.game-header');
            const center = selector => {
                const rect = bar.querySelector(selector).getBoundingClientRect();
                return rect.top + rect.height / 2;
            };
            const phases = bar.querySelector('.phase-timeline');
            return {
                height: bar.getBoundingClientRect().height,
                centers: ['.app-logo', '.game-name', '.user-name'].map(center),
                progressCenters: ['.epoch-progress', '.phase-timeline [aria-current]', '.feedback-entry'].map(center),
                phasesFit: phases.scrollWidth <= phases.clientWidth + 1,
            };
        })()`);
        assert(Math.max(...header.centers) - Math.min(...header.centers) <= 1,
            `Logo and names share a vertical center at ${width}px`);
        assert(header.height <= (mobile ? 96 : 52), `Header fits ${mobile ? 'two rows' : 'one row'} at ${width}px`);
        if (width >= 390) {
            assert(Math.max(...header.progressCenters) - Math.min(...header.progressCenters) <= 1,
                `Card count, phase and feedback share one row at ${width}px`);
        }
        assert(header.phasesFit, `Phase labels are fully visible at ${width}px`);
        for (const selector of ['#tool-configuration', '#tool-personal']) {
            assert.equal(await page.evaluate(`(() => {
                const summary=document.querySelector('${selector}');
                const rect=summary.getBoundingClientRect();
                const hit=document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2);
                return rect.top>=0 && rect.bottom<=innerHeight && rect.width>=44 && rect.height>=44 && summary.contains(hit);
            })()`), true, 'Both name menus remain reachable');
        }
        await page.evaluate(`document.querySelector('#tool-configuration').click()`);
        await page.wait(`document.querySelector('#tool-configuration').getAttribute('aria-expanded') === 'true'`, 'Game options opens');
        assert.equal(await page.evaluate(`document.querySelectorAll('.table-configuration a').length`), 0,
            'In-game options contain settings without navigation links');
        assert.deepEqual(await page.evaluate(`[...document.querySelectorAll('.table-configuration button:not(.help-link)')].map(button => button.className)`),
            ['secondary abandon-game'], 'Abandonment is the only action button in this table’s options');
        assert.equal(await page.evaluate(`document.documentElement.scrollWidth <= innerWidth`), true);
        if (process.env.AOR_BROWSER_ARTIFACTS) await page.viewportScreenshot(join(process.env.AOR_BROWSER_ARTIFACTS, `aor-main-view-${width}.png`));
        await page.evaluate(`document.querySelector('.tool-close').click(); document.querySelector('#tab-map').click()`);
    }
    for (const width of [701, 860, 1024, 1280]) {
        await page.send('Emulation.setDeviceMetricsOverride', {width, height: 900, deviceScaleFactor: 1, mobile: false});
        await page.wait("!document.querySelector('#tab-players')", 'horizontal workspaces');
        const icons = await page.evaluate(`(() => {
            const feedback = document.querySelector('.feedback-entry');
            const personal = document.querySelector('#tool-personal');
            const target = feedback.getBoundingClientRect();
            // Compare the artwork in screen pixels, excluding each button's padding.
            const bounds = button => {
                const svg = button.querySelector('svg');
                const {x, y, width, height} = svg.getBBox();
                const transform = svg.getScreenCTM();
                const start = new DOMPoint(x, y).matrixTransform(transform);
                const end = new DOMPoint(x + width, y + height).matrixTransform(transform);
                return {left: start.x, top: start.y, right: end.x, bottom: end.y};
            };
            return {feedback: bounds(feedback), player: bounds(personal),
                separate: target.width >= 44 && target.height >= 44 && target.right <= personal.getBoundingClientRect().left};
        })()`);
        assert(icons.separate && icons.player.left - icons.feedback.right <= 12,
            `Feedback sits beside the player icon with a separate click target at ${width}px`);
        assert(['top', 'bottom'].every(edge => Math.abs(icons.player[edge] - icons.feedback[edge]) < .5),
            `Feedback and player icons align at both edges at ${width}px`);
        assert(await page.evaluate(`document.fonts.ready.then(() => new Promise(resolve => requestAnimationFrame(() => {
            const tabs = document.querySelector('.workspace-tabs');
            resolve(tabs.scrollWidth <= tabs.clientWidth + 1);
        })))`), `Workspace tabs fit without scrolling at ${width}px`);
    }
    await page.evaluate(`document.querySelector('#tab-map').focus()`);
    await page.send('Input.dispatchKeyEvent', {type: 'keyDown', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39});
    await page.send('Input.dispatchKeyEvent', {type: 'keyUp', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39});
    await page.wait(`document.activeElement.id==='tab-markets' && document.activeElement.getAttribute('aria-selected')==='true'`, 'Named icon tabs retain keyboard navigation');
    await page.evaluate(`document.querySelector('#tab-map').click()`);
    console.log('Passed: accessible desktop tabs and phone icon rail with Players, setup commodities, link-free options and reachable game tools.');
}

if (process.argv[1]?.endsWith('/mainView.browser.mjs')) {
    const game = await createGame(6, {name: 'Friday Night Renaissance',
        players: ['Alessandra', 'Bruno', 'Clara', 'Dario', 'Eva', 'Farid']});
    const page = await open(process.env.MAP_WEB_URL + game.links[0].path);
    try {
        await checkMainView(page);
    } finally {
        page.ws.close();
        await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
    }
}
