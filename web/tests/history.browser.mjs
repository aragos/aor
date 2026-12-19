import assert from 'node:assert/strict';
import {join} from 'node:path';
import {createGame, open} from './browser-support.mjs';

const game = await createGame(3, {undoPolicy:'friendly-turn'});
for (const [index, link] of game.links.entries()) await game.send(link, `bid-capital ${3-index}`);
for (let step=0; step<100; step++) {
    const state=await game.snapshot(game.links[0]);
    if (state.game.stage==='EXPANSION') break;
    const actor=game.links.find(link=>state.prompt?.players.includes(link.id));
    assert(actor,'Fixture must expose an actor');
    const current=await game.snapshot(actor);
    const choices=current.legalChoices.commands;
    const command=current.game.stage==='TOKEN_PURCHASE' ? `buy-tokens ${8+game.links.indexOf(actor)}`
        : choices.includes('upgrade-ships') ? 'upgrade-ships'
        : choices.includes('stabilize cash') ? 'stabilize cash'
        : choices.includes('pass') ? 'pass' : choices[0];
    await game.send(actor, command);
}
const before=await game.snapshot(game.links[0]);
const actor=game.links.find(link=>link.id===before.game.activity.actor);
const oneToken=state=>state.game.expansionOffers.filter(offer=>offer.primaryAction==='PLACE' &&
    ((offer.requiredTokens===1 && !offer.blockers.length) || offer.partialPlacements.some(choice=>choice.tokens===1)));
const target=oneToken(before)[0].destination;
const initial = await game.send(actor, `place 1 ${target}`);
const page=await open(process.env.MAP_WEB_URL+actor.path);
try {
    await page.wait(`document.querySelector('.undo-action:not([disabled])')`,'live undo available');
    assert(initial.history.includes(`${actor.id}: place 1 ${target}`));
    await page.click('Undo');
    await page.wait(`document.querySelector('.game-table')?.dataset.revision === '${initial.revision + 1}'`, 'undo committed');
    const undone = await game.snapshot(actor);
    assert(undone.history.at(-1).includes(`by ${actor.id}: undo `), 'The hidden command history retains the undo audit');
    assert.equal(undone.game.board.some(province => province.id === target), false);
    assert.equal(await page.evaluate(`document.querySelector('.province-inspector')`),null,'Undo clears old map context');
    const placed=await game.send(actor,`place 1 ${target}`);
    await page.wait(`document.querySelector('.game-table')?.dataset.revision === '${placed.revision}'`,'placement polling');
    await page.evaluate(`document.querySelector('#tool-configuration').click()`);
    await page.wait(`document.querySelector('.table-configuration').checkVisibility()`, 'Game options open');
    assert.equal(await page.evaluate(`document.querySelector('.command-dock, #history-identifiers, .history-editor, #command, .tool-panel pre')`),
        null, 'Even games with editable history have no text commands or raw log');
    const policy = '.table-configuration [data-help-topic="undo-friendly-turn"]';
    await page.evaluate(`document.querySelector('${policy}').focus(); document.activeElement.click()`);
    await page.wait(`document.querySelector('#undo-friendly-turn')`, 'Current policy opens from Game options');
    assert.doesNotMatch(await page.evaluate(`document.querySelector('#history').textContent`), /@entry|Edit game history|Commands/);
    await page.evaluate(`document.querySelector('.reference-dialog .close-detail').click()`);
    await page.wait(`document.activeElement.matches('${policy}')`, 'Help returns focus to the game menu');
    await page.screenshot(join(process.env.AOR_BROWSER_ARTIFACTS,'history-policy.png'),1280);
    console.log('Passed: live undo and audit, polling, policy help and no text command controls.');
} finally {
    page.ws.close();
    await fetch(`${process.env.MAP_CDP_URL}/json/close/${page.target.id}`);
}
