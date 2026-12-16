import assert from 'node:assert/strict';
import {test} from 'node:test';
import {negotiateAgreement, promisedAgreementPlay} from '../../ai/build/dist/js/productionLibrary/aor-ai.mjs';

const negotiate = work => JSON.parse(negotiateAgreement(JSON.stringify(work)));
const promisedPlay = work => promisedAgreementPlay(JSON.stringify(work));

const scale = {mediumFrom: 5, highFrom: 16};
const payout = {
    id: '1', windowId: '1/0', turn: 1, revision: 8, kind: 'PAYOUT', proposer: 'p1', target: 'p2', size: 'HIGH',
    scale, allies: 1, responses: [], signatories: [], pendingResponders: ['p2'], agreed: false, returnSize: null, operations: ['COUNTER', 'DECLINE'],
};
const card = (command, payouts, target = null) => ({command, payouts, target});
const reciprocal = card('play hand-1 commodity wine', {p1: 5, p2: 5});
const attack = card('play hand-2 player p3', {}, 'p3');
const table = {windowId: '1/0', turn: 1, alwaysDecline: false, scale, remainingPlayers: ['p1', 'p2', 'p3'], attackTargets: [{target: 'p3', maxAllies: 1}], payoutTargets: ['p1', 'p3']};
const position = (offers, properties = {}) => ({
    seat: 'p2', table: {...table, offers}, scores: {p1: 40, p2: 38, p3: 70},
    cards: [reciprocal, attack], playing: false, played: [], ...properties,
});
const joined = {...payout, responses: [{player: 'p2', operation: 'JOIN', revision: 10}],
    signatories: ['p1', 'p2'], pendingResponders: [], agreed: true, operations: []};
const coalition = {...payout, kind: 'ATTACK', signatories: ['p1'], target: 'p3', size: null, scale: null, operations: ['JOIN', 'DECLINE']};
const counter = {player: 'p2', operation: 'COUNTER', size: 'MEDIUM', revision: 10};
const quoted = {...payout, returnSize: 'MEDIUM', responses: [counter], pendingResponders: ['p1'], operations: []};
const accepted = {...quoted, responses: [counter, {player: 'p1', operation: 'ACCEPT', revision: 14}],
    signatories: ['p1', 'p2'], pendingResponders: [], agreed: true};

test('a waiting bot proposes a reproducible payout using the live scale', () => {
    assert.deepEqual(negotiate(position([])), {operation: 'PROPOSE_PAYOUT', target: 'p1', size: 'MEDIUM'});
});

test('a waiting bot can invite an attack when it has a targeted event', () => {
    assert.deepEqual(negotiate(position([], {cards: [attack]})), {operation: 'PROPOSE_ATTACK', target: 'p3', allies: 1});
});

test('a waiting bot quotes its own return on the frozen payout scale', () => {
    const work = position([payout]);
    const differentLiveScale = {...work.table, scale: {mediumFrom: 12, highFrom: 20}};
    assert.deepEqual(negotiate({...work, table: differentLiveScale}), {operation: 'COUNTER', offerId: '1', size: 'MEDIUM'});
});

test('a bot declines an attack it cannot legally direct at the target', () => {
    assert.deepEqual(negotiate(position([coalition], {cards: [reciprocal]})), {operation: 'DECLINE', offerId: '1'});
});

test('a bot declines a second invitation while its first promise is outstanding', () => {
    assert.deepEqual(negotiate(position([joined, {...coalition, id: '2'}])), {operation: 'DECLINE', offerId: '2'});
});

test('meeting quorum prioritizes the promised card on its ordinary card decision', () => {
    assert.equal(promisedPlay(position([joined], {playing: true})), reciprocal.command);
});

test('a card played before signing does not satisfy the bot promise', () => {
    assert.equal(promisedPlay(position([joined], {playing: true, played: [{...reciprocal, revision: 10}]})), reciprocal.command);
});

test('a restarted bot reconstructs its previous contribution from public card history', () => {
    assert.equal(promisedPlay(position([joined], {playing: true, played: [{...reciprocal, revision: 11}]})), null);
});

test('a coalition below quorum does not direct a bot attack', () => {
    const offer = {...coalition, proposer: 'p2', signatories: ['p2'], allies: 1, operations: []};
    assert.equal(promisedPlay(position([offer], {playing: true})), null);
});

test('an agreed attack targets the named opponent', () => {
    const offer = {...coalition, responses: joined.responses, signatories: joined.signatories, agreed: true};
    assert.equal(promisedPlay(position([offer], {playing: true})), attack.command);
});

test('a voluntary attack before the last required signature does not discharge a later promise', () => {
    const offer = {...coalition, proposer: 'p2', allies: 2, agreed: true, signatories: ['p2', 'p1', 'p4'],
        responses: [{player: 'p1', operation: 'JOIN', revision: 10}, {player: 'p4', operation: 'JOIN', revision: 13}]};
    const work = position([offer], {playing: true, played: [{...attack, revision: 12}]});
    assert.equal(promisedPlay(work), attack.command);
});

test('the sponsor honors the frozen payout band', () => {
    const offer = {...joined, proposer: 'p2', target: 'p1', signatories: ['p2', 'p1'],
        responses: [{player: 'p1', operation: 'JOIN', revision: 10}]};
    const small = card('play hand-3 commodity wool', {p1: 4, p2: 20});
    const large = card('play hand-4 commodity spice', {p1: 20, p2: 0});
    assert.equal(promisedPlay(position([offer], {playing: true, cards: [small, large]})), large.command);
});

test('a bot declines a payout request that it cannot reciprocate', () => {
    assert.deepEqual(negotiate(position([payout], {cards: [attack]})), {operation: 'DECLINE', offerId: '1'});
});

test('a bot reserves its counter until the proposer decides', () => {
    assert.deepEqual(negotiate(position([quoted, {...coalition, id: '2'}])), {operation: 'DECLINE', offerId: '2'});
});

test('a bot can counter a new invitation after its previous counter was declined', () => {
    const refused = {...quoted, pendingResponders: [], responses: [counter, {player: 'p1', operation: 'DECLINE', revision: 13}]};
    assert.deepEqual(negotiate(position([refused, {...payout, id: '2'}])),
        {operation: 'COUNTER', offerId: '2', size: 'MEDIUM'});
});

test('a bot with an unanswered proposal can also approach another eligible seat', () => {
    const outgoing = {...payout, proposer: 'p2', target: 'p3', pendingResponders: ['p3'], operations: []};
    const work = position([outgoing]);
    assert.deepEqual(negotiate({...work, table: {...work.table, payoutTargets: ['p1']}}), {operation: 'PROPOSE_PAYOUT', target: 'p1', size: 'MEDIUM'});
});

const sponsorCard = card('play hand-7 commodity silk', {p1: 20, p2: 20});
const forSponsor = {...quoted, operations: ['ACCEPT', 'DECLINE']};

test('a proposer accepts a worthwhile counter after rechecking the promised outgoing band', () => {
    assert.deepEqual(negotiate(position([forSponsor], {seat: 'p1', cards: [sponsorCard]})),
        {operation: 'ACCEPT', offerId: '1'});
});

test('a proposer declines a return that no longer compensates its outgoing play', () => {
    const costly = card('play hand-8 commodity stone', {p2: 16, p3: 40});
    assert.deepEqual(negotiate(position([forSponsor], {seat: 'p1', cards: [costly]})), {operation: 'DECLINE', offerId: '1'});
});

test('a proposer that has passed answers a counter without promising an impossible play', () => {
    const work = position([forSponsor], {seat: 'p1', cards: [sponsorCard]});
    assert.deepEqual(negotiate({...work, table: {...work.table, remainingPlayers: ['p2', 'p3']}}),
        {operation: 'DECLINE', offerId: '1'});
});

test('an outstanding counter never selects a card before acceptance', () => {
    assert.equal(promisedPlay(position([quoted], {playing: true})), null);
});

test('the recipient honors its exact accepted return band', () => {
    const moreProfitable = card('play hand-8 commodity wool', {p1: 2, p2: 18});
    assert.equal(promisedPlay(position([accepted], {cards: [moreProfitable, reciprocal], playing: true})), reciprocal.command);
});

test('a play before sponsor acceptance does not discharge the return promise', () => {
    const earlier = {...reciprocal, revision: 13};
    assert.equal(promisedPlay(position([accepted], {playing: true, played: [earlier]})), reciprocal.command);
});

test('a recipient recognizes its promised play after final acceptance on reload', () => {
    const later = {...reciprocal, revision: 15};
    assert.equal(promisedPlay(position([accepted], {playing: true, played: [later]})), null);
});

test('a bot declines an offer whose frozen scale has no payouts in the quoted band', () => {
    const impossible = {...payout, size: 'MEDIUM', scale: {mediumFrom: 5, highFrom: 5}};
    assert.deepEqual(negotiate(position([impossible])), {operation: 'DECLINE', offerId: '1'});
});

test('a bot declines a coalition that no longer has enough eligible volunteers', () => {
    const impossible = {...coalition, allies: 2, pendingResponders: []};
    assert.deepEqual(negotiate(position([impossible])), {operation: 'DECLINE', offerId: '1'});
});

test('a bot declines an empty high band even when its legacy threshold is positive', () => {
    const frozen = {mediumFrom: 5, highFrom: 6, ranges: {MEDIUM: {min: 5, max: 5}}};
    assert.deepEqual(negotiate(position([{...payout, scale: frozen}])), {operation: 'DECLINE', offerId: '1'});
});

test('a bot skips a newly profitable card outside the frozen return range', () => {
    const frozen = {...scale, ranges: {MEDIUM: {min: 5, max: 5}, HIGH: {min: 16, max: 20}}};
    const outside = card('play hand-8 commodity wool', {p1: 8, p2: 18});
    const work = position([{...accepted, scale: frozen}], {cards: [outside, reciprocal], playing: true});
    assert.equal(promisedPlay(work), reciprocal.command);
});
