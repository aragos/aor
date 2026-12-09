import assert from 'node:assert/strict';
import {setTimeout as pause} from 'node:timers/promises';
import {createGame, open} from './browser-support.mjs';

// A human holds the first card round open. The other human can see an off-turn bot's
// public negotiation even though the browser runner has no card command to request.
const game = await createGame(2, {bots: [{name: 'Automaton'}]});
const [creator, opponent] = game.links;
const page = await open(process.env.MAP_WEB_URL + creator.path);
const endpoint = process.env.MAP_API_URL + '/api/games/' + game.created.gameId;

async function reachPlayCards() {
    for (let attempt = 0; attempt < 250; attempt++) {
        const state = await game.snapshot(creator);
        if (state.game.stage === 'PLAY_CARDS') return state;
        const human = game.links.find(link => state.prompt?.players.includes(link.id));
        if (!human) {await pause(100); continue;}
        const seat = await game.snapshot(human);
        const choices = seat.legalChoices.commands;
        let command;
        switch (seat.game.stage) {
            case 'BIDDING': command = human === creator ? 'bid-capital 2' : 'bid-capital 1'; break;
            case 'TOKEN_PURCHASE': command = human === creator ? 'buy-tokens -5' : 'buy-tokens 3'; break;
            default: command = choices.includes('pass') ? 'pass' : choices[0];
        }
        assert(command, 'The setup fixture needs a legal human decision.');
        await game.send(human, command);
    }
    assert.fail('The table did not reach ordinary Play Cards.');
}

try {
    const start = await reachPlayCards();
    assert.equal(start.prompt.players[0], creator.id);
    const bot = start.automation.players[0].id;
    const id = crypto.randomUUID();
    const proposal = await fetch(endpoint + '/agreements', {
        method: 'POST',
        headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + creator.token},
        body: JSON.stringify({operation: 'PROPOSE_ATTACK', target: opponent.id, allies: 1,
            operationId: id, expectedRevision: start.revision}),
    });
    assert(proposal.ok, await proposal.clone().text());
    const offer = (await proposal.json()).agreements.offers.find(offer => offer.proposer === creator.id);
    assert(offer);
    let response;
    for (let attempt = 0; attempt < 100; attempt++) {
        const observed = await game.snapshot(opponent);
        assert.equal(observed.revision, start.revision, 'Negotiation leaves the human card decision in place.');
        response = observed.agreements.offers.find(item => item.id === offer.id)?.responses.find(entry => entry.player === bot);
        if (response) break;
        await pause(100);
    }
    assert(['JOIN', 'DECLINE'].includes(response?.operation), 'The browser automaton publicly answers during the human round.');
} finally {
    page.ws.close();
}
