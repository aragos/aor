import assert from 'node:assert/strict';
import {test} from 'node:test';
import {startBotRunner} from '../src/ai/botRunner.ts';

const settle = async () => {for (let turn = 0; turn < 30; turn++) await Promise.resolve();};
const job = seat => ({seat, difficulty: 'HARD', seed: 7, decisionId: `decision-${seat}`, submissionVersion: null, observation: {playerId: seat}});
const work = (observations = [], extra = {}) => ({revision: 2, epoch: 3, leaseUntil: Date.now() + 30000, paused: false, observations, operationReceipts: [], ...extra});
const failure = code => Object.assign(new Error(code), {code});
function deferred() {
    let resolve;
    const promise = new Promise(complete => {resolve = complete;});
    return {promise, resolve};
}
function fixture(context, overrides = {}) {
    context.mock.timers.enable({apis: ['setTimeout', 'Date']});
    const states = [], submitted = [], leases = [];
    let nextId = 0;
    const dependencies = {
        runner: async operation => {leases.push(operation); return work();},
        work: async () => work(),
        submit: async (state, decision, command, operationId, signal, thinkMillis) => {
            submitted.push({state, decision, command, operationId, thinkMillis});
            return work();
        },
        think: async decision => `answer ${decision.seat}`,
        changed: async () => {}, suspended: () => false,
        status: state => states.push(state), uuid: () => `operation-${++nextId}`,
        ...overrides,
    };
    const runner = startBotRunner(3, dependencies);
    context.after(async () => {runner.stop(); await runner.done;});
    return {runner, states, submitted, leases};
}

test('ordinary games submit no worker timings', async context => {
    const {submitted} = fixture(context, {runner: async () => work([job('p2')])});
    await settle();

    assert.equal(submitted[0].thinkMillis, undefined);
});

test('playtests time only the completed decision, excluding negotiations', async context => {
    let elapsed = 0;
    const {submitted} = fixture(context, {
        runner: async () => work([job('p2')], {agreementSeats: [{seat: 'p2'}]}),
        playtestClock: () => elapsed,
        negotiate: async () => {elapsed += 40; return null;},
        think: async () => {elapsed += 2.75; return 'pass';},
    });
    await settle();

    assert.equal(submitted[0].thinkMillis, 3);
});

test('playtest worker timing stays within the wire limit after a suspended tab resumes', async context => {
    let elapsed = 0;
    const {submitted} = fixture(context, {
        runner: async () => work([job('p2')]),
        playtestClock: () => elapsed,
        think: async () => {elapsed += 65_000; return 'pass';},
    });
    await settle();

    assert.equal(submitted[0].thinkMillis, 60_000);
});

test('one runner computes and submits multiple bot seats serially', async context => {
    const order = [];
    let computations = 0;
    const first = job('p2'), second = job('p3');
    const {submitted} = fixture(context, {
        runner: async () => work([first, second]),
        think: async decision => {
            assert.equal(++computations, 1);
            order.push(decision.seat);
            await Promise.resolve(); --computations;
            return `answer ${decision.seat}`;
        },
        submit: async (state, decision, command) => {
            submitted.push({decision, command});
            return work(decision.seat === 'p2' ? [second] : [], {revision: state.revision + 1});
        },
    });
    await settle();

    assert.deepEqual(order, ['p2', 'p3']);
    assert.deepEqual(submitted.map(entry => entry.command), ['answer p2', 'answer p3']);
});

test('a stopped StrictMode instance cannot publish or submit a late lease response', async context => {
    const pending = deferred();
    const {runner, states, submitted} = fixture(context, {runner: () => pending.promise});

    runner.stop();
    pending.resolve(work([job('p2')]));
    await runner.done;

    assert.deepEqual(states, ['starting']);
    assert.equal(submitted.length, 0);
});

test('human mutations discard a decision computed while the human is busy', async context => {
    const pending = deferred();
    let busy = false;
    const {submitted, runner} = fixture(context, {
        runner: async () => work([job('p2')]), think: () => pending.promise,
        suspended: () => busy,
    });
    await settle();
    busy = true;
    pending.resolve('old answer');
    await settle();

    assert.equal(submitted.length, 0);
    runner.stop();
});

test('a canceled worker result never becomes a command', async context => {
    const pending = deferred();
    const {runner, submitted} = fixture(context, {
        runner: async () => work([job('p2')]), think: () => pending.promise,
    });
    await settle();
    runner.stop();
    pending.resolve('obsolete command');
    await runner.done;

    assert.equal(submitted.length, 0);
});

test('a lost response reconciles the operation receipt without resubmitting', async context => {
    let submissions = 0;
    const {states} = fixture(context, {
        runner: async () => work([job('p2')]),
        submit: async () => {submissions++; throw failure('OUTCOME_UNKNOWN');},
        work: async () => work([], {operationReceipts: ['operation-1']}),
    });
    await settle();

    assert.equal(submissions, 1);
    assert.equal(states.at(-1), 'waiting');
});

test('an unconfirmed operation stops for explicit resumption', async context => {
    let submissions = 0;
    const {runner, states} = fixture(context, {
        runner: async () => work([job('p2')]),
        submit: async () => {submissions++; throw failure('OUTCOME_UNKNOWN');},
        work: async () => work([job('p2')]),
    });
    await runner.done;

    assert.equal(submissions, 1);
    assert.equal(states.at(-1), 'uncertain');
});

test('a stale command obtains a fresh observation before computing again', async context => {
    const old = job('p2'), fresh = {...job('p2'), decisionId: 'replacement'};
    const decisions = [];
    let submissions = 0;
    fixture(context, {
        runner: async () => work([old]),
        work: async () => work([fresh], {revision: 8}),
        think: async decision => {decisions.push(decision.decisionId); return decision.decisionId;},
        submit: async state => {
            if (++submissions === 1) throw failure('STALE_REVISION');
            assert.equal(state.revision, 8);
            return work();
        },
    });
    await settle();

    assert.deepEqual(decisions, ['decision-p2', 'replacement']);
    assert.equal(submissions, 2);
});

test('a history-paused response stops the runner without thinking', async context => {
    let thoughts = 0;
    const {runner, states} = fixture(context, {
        runner: async () => work([job('p2')], {paused: true, epoch: 4}),
        think: async () => {thoughts++; return 'pass';},
    });
    await runner.done;

    assert.equal(thoughts, 0);
    assert.equal(states.at(-1), 'paused');
});

test('a competing tab uses bounded lease retries', async context => {
    let claims = 0;
    const {states} = fixture(context, {
        runner: async () => {claims++; throw failure('BOT_RUNNER_BUSY');},
    });
    await settle();
    context.mock.timers.tick(9999);
    await settle();
    assert.equal(claims, 1);

    context.mock.timers.tick(1);
    await settle();

    assert.equal(claims, 2);
    assert.equal(states.at(-1), 'other');
});

test('an idle runner renews its lease before it expires', async context => {
    const {leases} = fixture(context);
    await settle();
    context.mock.timers.tick(20000);
    await settle();

    assert.deepEqual(leases, ['claim', 'renew']);
});

test('a suspended browser reclaims an expired lease before asking for another decision', async context => {
    const operations = [];
    let reads = 0;
    fixture(context, {
        runner: async operation => {operations.push(operation); return work();},
        work: async () => {if (++reads === 1) throw failure('BOT_RUNNER_EXPIRED'); return work();},
    });
    await settle();
    context.mock.timers.tick(2000);
    await settle();

    assert.deepEqual(operations, ['claim', 'claim']);
});

test('a failed table refresh does not retry an already acknowledged command', async context => {
    let submissions = 0;
    const {states} = fixture(context, {
        runner: async () => work([job('p2')]),
        submit: async () => {submissions++; return work();},
        changed: async () => {throw failure('NETWORK');},
    });
    await settle();

    assert.equal(submissions, 1);
    assert.equal(states.at(-1), 'waiting');
});

test('consecutive bot moves coalesce snapshots and flush at a pause', async context => {
    const first = job('p2');
    const refreshedAt = [];
    let submitted = 0;
    const third = deferred();
    const {runner} = fixture(context, {
        runner: async () => work([first]),
        submit: async () => {
            submitted++;
            if (submitted === 3) await third.promise;
            return submitted === 4 ? work([], {paused: true}) : work([first]);
        },
        changed: async () => {refreshedAt.push(submitted);},
    });

    await settle();
    assert.equal(submitted, 3);
    assert.deepEqual(refreshedAt, [1]);

    context.mock.timers.tick(1000);
    third.resolve();
    await runner.done;

    assert.deepEqual(refreshedAt, [1, 3, 4]);
});

test('an automated burst refreshes immediately when it hands off to a human', async context => {
    const first = job('p2');
    const refreshedAt = [];
    let submitted = 0;
    const {states} = fixture(context, {
        runner: async () => work([first]),
        submit: async () => work(++submitted === 1 ? [first] : []),
        changed: async () => {refreshedAt.push(submitted);},
    });

    await settle();

    assert.deepEqual(refreshedAt, [1, 2]);
    assert.equal(states.at(-1), 'waiting');
});

test('off-turn agreement response reconciles its durable receipt without another vote', async context => {
    const seat = {seat: 'p3', playing: false};
    const initial = work([], {agreementSeats: [seat], agreementVersion: 2});
    let submits = 0;
    const {states} = fixture(context, {
        runner: async () => initial,
        negotiate: async input => input === seat ? {operation: 'JOIN', offerId: 'offer'} : null,
        submitAgreement: async (current, player, action) => {
            assert.equal(current.agreementVersion, 2);
            assert.equal(player, 'p3');
            assert.deepEqual(action, {operation: 'JOIN', offerId: 'offer'});
            submits++;
            throw failure('OUTCOME_UNKNOWN');
        },
        work: async () => work([], {operationReceipts: ['operation-1']}),
    });
    await settle();
    assert.equal(submits, 1);
    assert.equal(states.at(-1), 'waiting');
});
