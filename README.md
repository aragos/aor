# Automata research, December 19, 2026

This archive preserves the three ongoing lines of work and their earlier commits.
The [December 9 index](https://github.com/aragos/aor/tree/archive/automata-research-20261209)
covers prior experiments. Private game exports, worker databases and local credentials stay outside Git.

## Ongoing work

| Branch | Snapshot | Contents |
| --- | --- | --- |
| `feat/automata-strategy-plan` | [01c140892fa9](https://github.com/aragos/aor/tree/01c140892fa9c4cec25be4de0b68ff72ea9ea8b7) | Offline purchase study, frozen pilot model, strategy experiments and notifications |
| `feat/human-strategy-campaign` | [541d69a2d82e](https://github.com/aragos/aor/tree/541d69a2d82e69a66d12d4cb2e80320ec2a4c867) | Four-player replay, challenger policies and paired evaluation |
| `feat/parallel-strategy-investigators` | [3ef949c6cc33](https://github.com/aragos/aor/tree/3ef949c6cc33848c5d221847752b5c0efe97cc25) | Strategy lab workers, challenger queue and reporting |

## Restoring a snapshot

Fetch the archive and use the full commit ID from the [branch map](refs.tsv) to create
a new branch in a separate worktree. For example, to inspect the human strategy campaign, run

```sh
git fetch origin archive/automata-research-20261219
git worktree add -b inspect/human-strategy ../aor-human-strategy 541d69a2d82e69a66d12d4cb2e80320ec2a4c867
```

## Other research branches

| Branch | Snapshot |
| --- | --- |
| `feat/campaign-agreement-handoff` | [630d1cbd53b7](https://github.com/aragos/aor/tree/630d1cbd53b7ee3e6b822f22c806018da2a4f924) |
| `feat/campaign-bid-discovery` | [b2bd6ba33048](https://github.com/aragos/aor/tree/b2bd6ba3304826697528cf70026e27953c77e779) |
| `feat/campaign-capability-priority` | [5a5bf9312334](https://github.com/aragos/aor/tree/5a5bf9312334b76868c07cff91291b2160f0521f) |
| `feat/campaign-discovery-backlog` | [851df39b13b0](https://github.com/aragos/aor/tree/851df39b13b03f73e54527a3b4caab9ced69871f) |
| `feat/campaign-report-clarity` | [47e07be57ef0](https://github.com/aragos/aor/tree/47e07be57ef04c3aa6a0d36841211866def6b1e0) |
| `feat/hard-campaign-preparation` | [f8394e79882e](https://github.com/aragos/aor/tree/f8394e79882ee7232d941f0e6e45164f49ad6dae) |
| `feat/human-feedback-campaign` | [62b65b5ef151](https://github.com/aragos/aor/tree/62b65b5ef151af1692357c6696f9558e61efd471) |
| `feat/parallel-discovery-reserve` | [658353bb2b45](https://github.com/aragos/aor/tree/658353bb2b458c74560e70d15efcddc724cd0c10) |
| `feat/strategy-lab-campaign-readiness` | [d9464ca3a9eb](https://github.com/aragos/aor/tree/d9464ca3a9ebf86308678ec5c0cfd8b67191c73b) |
| `feat/strategy-lab-proactive-refill` | [1afa9c23ad5c](https://github.com/aragos/aor/tree/1afa9c23ad5c323921b25a1d7c1e81a3de385322) |
| `feat/training-disk-usage` | [77d1b329e949](https://github.com/aragos/aor/tree/77d1b329e9492dda8fb54e4a4bf3b11485a89689) |
| `research/agent-strategy-lab` | [789af7017401](https://github.com/aragos/aor/tree/789af7017401c92fdfd55720921fe03f4a8e50a5) |
| `research/four-player-plan-factorial` | [21ed6c7aa70d](https://github.com/aragos/aor/tree/21ed6c7aa70d543e9c14c88e5bd12a4414a02908) |

## Release handoffs

Each generated checkout stays detached at its release commit. Its
`scripts/automata_campaign` directory matches the corresponding tools snapshot.

| Release | Campaign tools |
| --- | --- |
| [2077c130cb2c](https://github.com/aragos/aor/tree/2077c130cb2c64eaec7e58d118004b2c9b7ae3f4) | [630d1cbd53b7](https://github.com/aragos/aor/tree/630d1cbd53b7ee3e6b822f22c806018da2a4f924) |
| [0a1e33e93c80](https://github.com/aragos/aor/tree/0a1e33e93c8038c006310d2e11f53eba21dd6b13) | [b748c0b542d8](https://github.com/aragos/aor/tree/b748c0b542d86c782b3d597c882f23029aeef0d4) |
