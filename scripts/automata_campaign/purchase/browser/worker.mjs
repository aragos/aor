import {HardBotSelector} from './aor-ai.mjs';

// Benchmark-only counterparts to PurchasePilot.Model and PurchasePlanner.choose(Tree, Model).
// All legality, refreshed quotes and feature projection are computed separately on the JVM.
const selectors = new Map();
const stop = {features: {pass: 1}};
let weights;
let threshold;

function gain(option, baseline) {
    let sum = 0;
    for (const [key, weight] of weights) {
        sum += weight * ((option.features[key] ?? 0) - (baseline.features[key] ?? 0));
    }
    if (!Number.isFinite(sum)) throw new Error('Non-finite purchase gain');
    return sum;
}

function fast(options, hard) {
    if (options[0].command !== hard) throw new Error('Mismatched fast baseline');
    let best = threshold;
    let command = hard;
    for (let i = 1; i < options.length; i++) {
        const value = gain(options[i], options[0]);
        if (value > best) {
            best = value;
            command = options[i].command;
        }
    }
    return command;
}

function expand(nodes, hard, learned) {
    const first = [];
    const values = [];
    let incumbent = -Infinity;
    let best = -Infinity;
    let command = hard;
    for (const {parent, option, value} of nodes) {
        const root = parent < 0 ? option.command : first[parent];
        const delta = learned ? gain(option, stop) : value;
        const total = parent < 0 ? delta : values[parent] + delta;
        first.push(root);
        values.push(total);
        if (root === hard) incumbent = Math.max(incumbent, total);
        else if (total > best) {
            best = total;
            command = root;
        }
    }
    if (!Number.isFinite(incumbent)) throw new Error('Missing incumbent prefix');
    return best > incumbent + (learned ? threshold : 0) ? command : hard;
}

self.onmessage = ({data}) => {
    if (data.model) {
        threshold = data.model.threshold;
        weights = Object.keys(data.model.weights).sort().map(key => [key, data.model.weights[key]]);
        for (const {version, asset, market} of data.checkpoints) {
            selectors.set(version, new HardBotSelector(asset, 4, market));
        }
        return self.postMessage({ready: true});
    }
    const {mode, job, options, nodes, echo, repeats} = data;
    if (echo) return self.postMessage({echo: true});
    const started = performance.now();
    const hard = selectors.get(job.policyVersion).choose(JSON.stringify(job.observation), null,
        job.finish == null ? null : JSON.stringify(job.finish), job.seed);
    const score = () => mode === 'hard' ? hard : mode === 'fast' ? fast(options, hard)
        : expand(nodes, hard, mode === 'combined');
    const command = score();
    const computeMs = performance.now() - started;
    if (!repeats) return self.postMessage({hard, command, computeMs});
    // Batch the scorer separately from single-job timings to reduce timer quantization.
    const before = performance.now();
    for (let i = 0; i < repeats; i++) {
        if (score() !== command) throw new Error('Nondeterministic scorer');
    }
    self.postMessage({hard, command, scoreUs: (performance.now() - before) * 1000 / repeats});
};
