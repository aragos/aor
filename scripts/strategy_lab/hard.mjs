import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {createInterface} from 'node:readline';
import {hardCheckpoint} from '../../web/src/ai/hardCheckpoints.ts';
import {HardBotSelector} from '../../ai/build/dist/js/productionLibrary/aor-ai.mjs';

const selectors = new Map();
for await (const line of createInterface({input: process.stdin})) {
    try {
        const job = JSON.parse(line);
        const count = job.observation.configuration.playerCount;
        const asset = hardCheckpoint(job.policyVersion, count);
        let selector = selectors.get(asset.sha256);
        if (!selector) {
            const bytes = await readFile(new URL('../../web/public' + asset.url, import.meta.url));
            if (createHash('sha256').update(bytes).digest('hex') !== asset.sha256) {
                throw new Error('The released Hard asset differs from its pinned digest.');
            }
            selector = new HardBotSelector(bytes.toString('utf8'), count, asset.market);
            selectors.set(asset.sha256, selector);
        }
        const command = selector.choose(JSON.stringify(job.observation),
            job.initiative && JSON.stringify(job.initiative),
            job.finish && JSON.stringify(job.finish), job.seed);
        console.log(JSON.stringify({command: job.commandResponses?.[command] ?? command, sha256: asset.sha256}));
    } catch (error) {
        console.log(JSON.stringify({error: String(error)}));
    }
}
