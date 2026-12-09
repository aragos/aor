// Consumes the JSON packet emitted by FinishQuote.java and emits a short parity receipt.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {hardCheckpoint} from '../../../web/src/ai/hardCheckpoints.ts';

const [packetFile, jsFile] = process.argv.slice(2);
const packet = JSON.parse(readFileSync(packetFile, 'utf8'));
const model = hardCheckpoint('aor-hard-2026-12-02-1', 4);
const modelBytes = readFileSync(resolve('web/public', '.' + model.url));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
assert.equal(sha256(modelBytes), model.sha256);
const {HardBotSelector} = await import(pathToFileURL(resolve(jsFile)));
const selector = new HardBotSelector(modelBytes.toString('utf8'), 4, model.market);
const choice = selector.choose(JSON.stringify(packet.observation), null, JSON.stringify(packet.finish), packet.seed);
assert.equal(choice, packet.command);
assert.equal(choice, 'buy-advance Z');
console.log(JSON.stringify({fixture: 'synthetic actor with 25 advances and $1000 on Purchase',
    quote: packet.finish, jvm: packet.command, js: choice, modelSha256: model.sha256,
    packetSha256: sha256(readFileSync(packetFile))}, null, 2));
