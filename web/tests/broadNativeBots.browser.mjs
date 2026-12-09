import assert from 'node:assert/strict';
import {open} from './browser-support.mjs';

const api = process.env.MAP_API_URL;
const web = process.env.MAP_WEB_URL;
const cdp = process.env.MAP_CDP_URL;
const modelHash = process.env.AOR_TEST_BROAD_MODEL_SHA256;
const playerCount = Number(process.env.AOR_TEST_BROAD_PLAYER_COUNT ?? '6');
const profile = process.env.AOR_TEST_BROAD_PROFILE ?? 'aor-broad-hard-1';
const exact = profile === 'aor-market-control-exact-four-hard-1';
const drawThree = !exact && process.env.AOR_TEST_BROAD_DRAW_THREE !== '0';
const map = exact ? 'standard' : 'european';
const botCount = playerCount - 1;
const adaptiveBidTurn = {
    'aor-six-player-hard-1': 3,
    'aor-playtest-response-hard-6': 3,
    'aor-indulgence-response-hard-6': 3,
    'aor-religion-response-hard-6': 3,
    'aor-initiative-response-hard-4': 3,
    'aor-initiative-response-hard-5': 4,
    'aor-initiative-response-hard-6': 3,
    'aor-market-control-response-hard-3': 3,
    'aor-market-control-response-hard-4': 3,
    'aor-market-control-response-hard-4-v2': 3,
    'aor-market-control-response-hard-4-v3': 3,
    'aor-market-control-response-hard-5': 4,
    'aor-market-control-response-hard-5-v2': 4,
    'aor-market-control-response-hard-6': 3,
    'aor-market-control-response-hard-6-v2': 3,
    'aor-market-control-exact-four-hard-1': 2,
}[profile] ?? 0;
const lowBidScenarios = new Set(['aor-initiative-response-hard-5', 'aor-market-control-response-hard-5',
    'aor-market-control-response-hard-5-v2']);
const humanTokenBid = lowBidScenarios.has(profile) ? 1 : 12;
assert.match(modelHash, /^[a-f0-9]{64}$/);
const page = await open(web);

try {
    await page.send('Page.enable');
    await page.send('Page.addScriptToEvaluateOnNewDocument', {source: `
        const proof = window.broadBotProof = {proposals: [], workerJobs: 0};
        const request = window.fetch;
        window.fetch = async (...args) => {
            const response = await request(...args);
            if (response.ok && String(args[0]).includes('/bots/')) {
                const body = await response.clone().json();
                for (const job of body.observations ?? []) {
                    proof.proposals.push({seat: job.seat, revision: body.revision, proposal: job.proposal,
                        decision: job.observation.decision, configuration: job.observation.configuration,
                        admitted: job.observation.candidates.some(candidate =>
                            candidate.command === job.proposal?.command)});
                }
            }
            return response;
        };
        const OriginalWorker = window.Worker;
        window.Worker = class extends OriginalWorker {
            postMessage(input, ...args) {
                proof.workerJobs++;
                super.postMessage(input, ...args);
            }
        };
    `});

    const result = await fetch(`${api}/api/games`, {method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({name: 'Native Hard variant playtest', players: ['Ada'],
            bots: Array.from({length: botCount}, () => ({difficulty: 'HARD'})),
            options: {map, 'initial-card': exact ? 'no-crusades' : 'no-events',
                'deck-modification': exact ? 'enabled' : 'disabled',
                'immediate-master-art-discard': exact ? 'enabled' : 'disabled',
                'draw-three-keep-two': drawThree ? 'enabled' : 'disabled'}})});
    assert(result.ok, await result.clone().text());
    const game = await result.json();
    await page.send('Page.navigate', {url: web + game.links[0].path});
    if (drawThree) {
        await page.wait(`document.querySelectorAll('[data-hand-card]').length === 3`, 'human opening hand');
        await page.evaluate(`document.querySelector('[data-hand-card]').click()`);
        await page.wait(`document.querySelector('.selected-action-confirmation')`, 'opening return confirmation');
        await page.evaluate(`document.querySelector('.selected-action-confirmation').click()`);
    }
    await page.wait(`document.querySelector('#bid')`, 'capital auction begins');
    await page.wait(`window.broadBotProof.proposals.filter(job => job.decision === 'bid-capital').length >= ${botCount}`,
        'native capital proposals for every automated seat');

    if (adaptiveBidTurn) {
        const [gamePath, fragment] = game.links[0].path.split('#');
        const token = new URLSearchParams(fragment).get('token');
        const headers = {'Content-Type': 'application/json', Authorization: `Bearer ${token}`};
        const snapshotUrl = api + '/api' + gamePath;
        let tested = false;
        const deadline = Date.now() + 120_000;
        while (Date.now() < deadline) {
            const response = await fetch(snapshotUrl, {headers});
            assert(response.ok, await response.clone().text());
            const snapshot = await response.json();
            if (snapshot.game.turnNumber === adaptiveBidTurn && snapshot.game.stage === 'TOKEN_PURCHASE') {
                await page.wait(`new Set(window.broadBotProof.proposals
                    .filter(job => job.decision === 'buy-tokens' && job.revision === ${snapshot.revision})
                    .map(job => job.seat)).size === ${botCount}`, 'native bids after the required revealed rounds');
                tested = true;
                break;
            }
            const choices = snapshot.legalChoices?.commands ?? [];
            if (snapshot.prompt?.players.includes(snapshot.viewerId) && choices.length) {
                const choice = choices.includes('pass') ? 'pass' : choices[0];
                const command = choice === 'bid-capital' ? 'bid-capital 0'
                    : choice === 'buy-tokens' ? `buy-tokens ${Math.min(humanTokenBid, snapshot.legalChoices.bidMax)}`
                    : choice;
                const commandResult = await fetch(snapshotUrl + '/commands', {
                    method: 'POST', headers,
                    body: JSON.stringify({command, expectedRevision: snapshot.revision,
                        expectedSubmissionVersion: snapshot.submissionVersion, operationId: crypto.randomUUID()}),
                });
                assert(commandResult.ok, `Rejected ${command}: ${await commandResult.clone().text()}`);
            } else {
                await new Promise(resolve => setTimeout(resolve, 150));
            }
        }
        assert(tested, 'Played through the required public bid reveals and collected legal proposals');
    }

    const {proposals, workerJobs} = await page.evaluate('window.broadBotProof');
    const opening = proposals.filter(job => job.decision === 'return-card');
    assert.equal(new Set(opening.map(job => job.seat)).size, drawThree ? botCount : 0);
    assert.equal(workerJobs, 0);
    assert(proposals.every(job => job.admitted && job.proposal.profile === profile &&
        job.proposal.assetSha256 === modelHash && job.configuration.playerCount === playerCount &&
        job.configuration.drawThreeKeepTwo === drawThree));
    if (exact) {
        assert(proposals.every(({configuration}) => configuration.map.toLowerCase() === map &&
            configuration.deckModification && configuration.immediateMasterArtDiscard &&
            configuration.initialCard.toLowerCase().replaceAll('_', '-') === 'no-crusades'));
        for (const decision of ['play-cards', 'purchase-advances', 'expand']) {
            assert(proposals.some(proposal => proposal.decision === decision), `Reviewed native ${decision} proposals`);
        }
    }
    console.log(`Verified native Hard proposals in a ${playerCount}-player ${map} game with ${drawThree ? 'draw-three' : 'single-card'} opening.`);
} finally {
    page.ws.close();
    await fetch(`${cdp}/json/close/${page.target.id}`);
}
