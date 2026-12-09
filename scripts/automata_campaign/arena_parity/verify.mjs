import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync, writeFileSync} from 'node:fs';
import {join, resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {pathToFileURL} from 'node:url';

const [modulePath, assets, destination, registry] = process.argv.slice(2);
const {hardCheckpoint} = await import(pathToFileURL(resolve(registry)));
const {HardBotSelector,negotiateAgreement,promisedAgreementPlay} = await import(pathToFileURL(resolve(modulePath)));
const versions = {3:'aor-hard-2026-12-02-1',4:'aor-hard-2026-12-02-1',5:'aor-hard-2026-11-30-1',6:'aor-hard-2026-12-01-1'};
const selectors = new Map();
function selector(count,version) {
    const key = JSON.stringify([count,version]);
    if (!selectors.has(key)) {
        const asset = hardCheckpoint(version,count);
        const model = readFileSync(join(assets, asset.url));
        assert.equal(createHash('sha256').update(model).digest('hex'),asset.sha256);
        selectors.set(key,new HardBotSelector(model.toString(),count,asset.market));
    }
    return selectors.get(key);
}
const summary = {byCount:{},byVersion:{},terminals:[],openings:[],events:{},mismatches:0};
const digest = createHash('sha256');
for await (const line of createInterface({input:process.stdin})) {
    const data = JSON.parse(line);
    if (data.terminal) { summary.terminals.push(data); continue; }
    if (data.opening) { summary.openings.push(data.opening); continue; }
    const {job,count,choiceSeed,seed,command} = data;
    const row = summary.byCount[count] ??= {decisions:0,hostedDecisions:0,allLegalBidCommands:0,
        changedMappings:0,replyOverrides:0,negotiationDecisions:0,agreementWrites:0,promisedPlays:0};
    if (data.kind) {
        const work = JSON.stringify(data.work);
        let choice;
        if (data.kind === 'negotiation') {
            const raw = negotiateAgreement(work);
            choice = raw == null ? null : JSON.parse(raw);
            row.negotiationDecisions++;
            row.agreementWrites += Number(choice != null);
        } else {
            assert.equal(data.kind,'promised');
            choice = promisedAgreementPlay(work) ?? null;
            row.promisedPlays += Number(choice != null);
        }
        assert.deepEqual(choice,data.expected,`Agreement decision differs at ${count}/${seed} for ${data.work.seat}`);
        digest.update(JSON.stringify([count,seed,data.work.seat,data.kind,choice])+'\n');
        continue;
    }
    assert.equal(job.observation.configuration.playerCount,count);
    const version = job.policyVersion ?? versions[count];
    const raw = selector(count,version).choose(JSON.stringify(job.observation),job.initiative && JSON.stringify(job.initiative),
        job.finish && JSON.stringify(job.finish), choiceSeed);
    const selected = job.commandResponses?.[raw] ?? raw;
    assert.equal(selected,command,`JS choice differs at count ${count}, deal ${seed}, seed ${choiceSeed}`);
    digest.update(JSON.stringify([count,version,data.active,seed,choiceSeed,raw,selected])+'\n');
    const identity = summary.byVersion[count + '/' + version] ??= {hosted:0,active:0,retained:0,responseChanges:0};
    identity.hosted += Number(!!job.seat); identity.active += Number(data.active === version);
    identity.retained += Number(data.active !== version); identity.responseChanges += Number(raw !== selected);
    row.decisions++; row.hostedDecisions += Number(!!job.seat);
    row.allLegalBidCommands += data.candidateCommands; row.changedMappings += data.changedMappings;
    row.replyOverrides += Number(raw !== selected);
    summary.events[job.observation.decision] = (summary.events[job.observation.decision] ?? 0)+1;
}
summary.sha256 = digest.digest('hex');
writeFileSync(destination,JSON.stringify(summary,null,2)+'\n');
