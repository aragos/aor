// Run from the research checkout. Inputs are the installed release server lib, the Kotlin/JS
// production aor-ai.mjs and the evidence directory. No live service or game is contacted.
import assert from 'node:assert/strict';
import {spawn, execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, renameSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {basename, dirname, join, resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {hardCheckpoint} from '../../web/src/ai/hardCheckpoints.ts';

const [lib, moduleFile, output] = process.argv.slice(2).map(p => resolve(p));
const directory = dirname(fileURLToPath(import.meta.url));
const checkout = resolve(directory, '../..');
const version = 'aor-hard-2026-12-02-1';
const release = hardCheckpoint(version, 4);
const asset = join(checkout, 'web/public', release.url);
const digest = file => createHash('sha256').update(readFileSync(file)).digest('hex');
assert.equal(digest(asset), release.sha256);
const {HardBotSelector} = await import(pathToFileURL(moduleFile));
const selector = new HardBotSelector(readFileSync(asset, 'utf8'), 4, release.market);
const classes = mkdtempSync(join(tmpdir(), 'aor-parity-'));
mkdirSync(output, {recursive: true});
execFileSync('javac', ['-proc:none', '-cp', join(lib, '*'), '-d', classes,
    join(directory, 'ReleasedHard.java'), join(directory, 'ParityFixtures.java')], {stdio: 'inherit'});
const authority = spawn('java', ['-Xmx512m', '-XX:ActiveProcessorCount=2',
    '-cp', classes + ':' + join(lib, '*'), 'ParityFixtures', asset], {stdio: ['ignore', 'pipe', 'inherit']});
const exit = new Promise(resolve => authority.on('close', resolve));
const summary = {policyVersion: version, modelSha256: release.sha256,
    commit: execFileSync('git', ['rev-parse', 'HEAD'], {cwd: checkout, encoding: 'utf8'}).trim(),
    sha256: {}, fixtures: {}, byDecision: {}, decisions: 0, mismatches: 0, resolvedAttackChanges: 0,
    jobsWithAttackResponses: 0, jobsWithFilteredPatronage: 0, jobsWithPaidPatronage: 0,
    initiativeQuotes: 0, finishQuotes: 0};
for (const file of [moduleFile, join(lib, 'ai-jvm.jar'), join(lib, 'core-jvm.jar'),
    join(lib, 'server-1.0.0.jar'), join(directory, 'ReleasedHard.java'), join(directory, 'ParityFixtures.java'),
    fileURLToPath(import.meta.url)]) summary.sha256[basename(file)] = digest(file);
const transcript = createHash('sha256');
try {
    for await (const line of createInterface({input: authority.stdout})) {
        const data = JSON.parse(line);
        if (data.finished) {
            summary.fixtures[data.finished].finished = true;
            assert.equal(summary.fixtures[data.finished].decisions, data.steps);
            continue;
        }
        const {job, map, step, dealSeed, command} = data;
        assert.equal(job.policyVersion, version);
        assert.equal(job.observation.configuration.playerCount, 4);
        const raw = selector.choose(JSON.stringify(job.observation), job.initiative && JSON.stringify(job.initiative),
            job.finish && JSON.stringify(job.finish), job.seed);
        const actual = job.commandResponses?.[raw] ?? raw;  // botWorkerClient.ts resolves these after policy selection.
        transcript.update(JSON.stringify([map, step, job.seed, command, raw, actual]) + '\n');
        if (command !== actual) summary.mismatches++;
        assert.equal(actual, command, `Release / research choice disagreement at ${map} / ${step}`);
        summary.decisions++;
        const group = summary.fixtures[map] ??= {dealSeed, decisions: 0, finished: false};
        group.decisions++;
        const decision = job.observation.decision;
        summary.byDecision[decision] = (summary.byDecision[decision] ?? 0) + 1;
        summary.initiativeQuotes += Number(Boolean(job.initiative));
        summary.finishQuotes += Number(Boolean(job.finish));
        summary.jobsWithAttackResponses += Number(Boolean(job.commandResponses));
        summary.resolvedAttackChanges += Number(raw !== actual);
        summary.jobsWithPaidPatronage += Number(data.paidOffers > 0);
        summary.jobsWithFilteredPatronage += Number(data.filteredPaidOffers > 0);
    }
    assert.equal(await exit, 0, 'Release fixture generator failed');
    for (const map of ['STANDARD', 'EUROPEAN']) assert(summary.fixtures[map]?.finished);
    assert(summary.initiativeQuotes > 0 && summary.jobsWithAttackResponses > 0);
    summary.decisionDigest = transcript.digest('hex');
    writeFileSync(join(output, 'parity-summary.pending'), JSON.stringify(summary, null, 2) + '\n');
    renameSync(join(output, 'parity-summary.pending'), join(output, 'parity-summary.json'));
    process.stdout.write(JSON.stringify(summary) + '\n');
} finally {
    if (authority.exitCode === null) authority.kill();
}
