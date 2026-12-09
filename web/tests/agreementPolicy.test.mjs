import assert from 'node:assert/strict';
import {test} from 'node:test';
import {negotiate, promisedPlay} from '../src/ai/agreementPolicy.ts';

const scale = {mediumFrom: 5, highFrom: 16};
const payout = {
    id: '1', revision: 8, kind: 'PAYOUT', proposer: 'a', target: 'b', size: 'HIGH',
    scale, allies: 1, responses: [], signatories: [], pendingResponders: ['b'], agreed: false, returnSize: null, operations: ['COUNTER', 'DECLINE'],
};
const card = (command, payouts, target = null) => ({command, payouts, target});
const reciprocal = card('play-card hand-1 commodity wine', {a: 5, b: 5});
const attack = card('play-card hand-2 player c', {}, 'c');
const table = {scale, remainingPlayers: ['a', 'b', 'c'], attackTargets: [{target: 'c', maxAllies: 1}], payoutTargets: ['a', 'c']};
const position = (offers, properties = {}) => ({
    seat: 'b', table: {...table, offers}, scores: {a: 40, b: 38, c: 70},
    cards: [reciprocal, attack], playing: false, played: [], ...properties,
});
const joined = {...payout, responses: [{player: 'b', operation: 'JOIN', revision: 10}],
    signatories: ['a', 'b'], pendingResponders: [], agreed: true, operations: []};
const coalition = {...payout, kind: 'ATTACK', signatories: ['a'], target: 'c', size: null, scale: null, operations: ['JOIN', 'DECLINE']};
const counter = {player: 'b', operation: 'COUNTER', size: 'MEDIUM', revision: 10};
const quoted = {...payout, returnSize: 'MEDIUM', responses: [counter], pendingResponders: ['a'], operations: []};
const accepted = {...quoted, responses: [counter, {player: 'a', operation: 'ACCEPT', revision: 14}],
    signatories: ['a', 'b'], pendingResponders: [], agreed: true};

test('a waiting bot proposes a reproducible payout using the live scale', () => {
    assert.deepEqual(negotiate(position([])), {operation: 'PROPOSE_PAYOUT', target: 'a', size: 'MEDIUM'});
});

test('a waiting bot can invite an attack when it has a targeted event', () => {
    assert.deepEqual(negotiate(position([], {cards: [attack]})), {operation: 'PROPOSE_ATTACK', target: 'c', allies: 1});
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
    const offer = {...coalition, proposer: 'b', signatories: ['b'], allies: 1, operations: []};
    assert.equal(promisedPlay(position([offer], {playing: true})), null);
});

test('an agreed attack targets the named opponent', () => {
    const offer = {...coalition, responses: joined.responses, signatories: joined.signatories, agreed: true};
    assert.equal(promisedPlay(position([offer], {playing: true})), attack.command);
});

test('a voluntary attack before the last required signature does not discharge a later promise', () => {
    const offer = {...coalition, proposer: 'b', allies: 2, agreed: true, signatories: ['b', 'a', 'd'],
        responses: [{player: 'a', operation: 'JOIN', revision: 10}, {player: 'd', operation: 'JOIN', revision: 13}]};
    const work = position([offer], {playing: true, played: [{...attack, revision: 12}]});
    assert.equal(promisedPlay(work), attack.command);
});

test('the sponsor honors the frozen payout band', () => {
    const offer = {...joined, proposer: 'b', target: 'a', signatories: ['b', 'a'],
        responses: [{player: 'a', operation: 'JOIN', revision: 10}]};
    const small = card('play-card hand-3 commodity wool', {a: 4, b: 20});
    const large = card('play-card hand-4 commodity spice', {a: 20, b: 0});
    assert.equal(promisedPlay(position([offer], {playing: true, cards: [small, large]})), large.command);
});

test('a bot declines a payout request that it cannot reciprocate', () => {
    assert.deepEqual(negotiate(position([payout], {cards: [attack]})), {operation: 'DECLINE', offerId: '1'});
});

test('a bot reserves its counter until the proposer decides', () => {
    assert.deepEqual(negotiate(position([quoted, {...coalition, id: '2'}])), {operation: 'DECLINE', offerId: '2'});
});

test('a bot can counter a new invitation after its previous counter was declined', () => {
    const refused = {...quoted, pendingResponders: [], responses: [counter, {player: 'a', operation: 'DECLINE', revision: 13}]};
    assert.deepEqual(negotiate(position([refused, {...payout, id: '2'}])),
        {operation: 'COUNTER', offerId: '2', size: 'MEDIUM'});
});

test('a bot with an unanswered proposal can also approach another eligible seat', () => {
    const outgoing = {...payout, proposer: 'b', target: 'c', pendingResponders: ['c'], operations: []};
    const work = position([outgoing]);
    assert.deepEqual(negotiate({...work, table: {...work.table, payoutTargets: ['a']}}), {operation: 'PROPOSE_PAYOUT', target: 'a', size: 'MEDIUM'});
});

const sponsorCard = card('play hand-7 commodity silk', {a: 20, b: 20});
const forSponsor = {...quoted, operations: ['ACCEPT', 'DECLINE']};

test('a proposer accepts a worthwhile counter after rechecking the promised outgoing band', () => {
    assert.deepEqual(negotiate(position([forSponsor], {seat: 'a', cards: [sponsorCard]})),
        {operation: 'ACCEPT', offerId: '1'});
});

test('a proposer declines a return that no longer compensates its outgoing play', () => {
    const costly = card('play hand-8 commodity stone', {b: 16, c: 40});
    assert.deepEqual(negotiate(position([forSponsor], {seat: 'a', cards: [costly]})), {operation: 'DECLINE', offerId: '1'});
});

test('a proposer that has passed answers a counter without promising an impossible play', () => {
    const work = position([forSponsor], {seat: 'a', cards: [sponsorCard]});
    assert.deepEqual(negotiate({...work, table: {...work.table, remainingPlayers: ['b', 'c']}}),
        {operation: 'DECLINE', offerId: '1'});
});

test('an outstanding counter never selects a card before acceptance', () => {
    assert.equal(promisedPlay(position([quoted], {playing: true})), null);
});

test('the recipient honors its exact accepted return band', () => {
    const moreProfitable = card('play hand-8 commodity wool', {a: 2, b: 18});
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
