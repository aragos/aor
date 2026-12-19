# How Hard can learn transferable strategy

Pilot and roadmap · 17 December 2026 · Based on local main `a07d0a9b` and completed human-four batches 1–573

**Recommendation.** Use simulations to discover mistakes, then train a shared evaluator on
what alternative moves make possible over the next several phases. Keep the existing Hard
player as the reference and fallback. Give the bot extra thinking time selectively, after
measuring the benefit over the fast evaluator.

**First step.** The [four-player purchase pilot](../scripts/automata_campaign/purchase/README.md)
supersedes the human-four campaign. Its limits are 1,000,000 offline executions and seven days,
whichever comes first. It tests whether a learned strategy beats both
a specific move substitution and a simple general rule on unfamiliar choices. Browser changes,
a larger training run and any release are separate decisions.

**Follow-up, 18 December.** The frozen purchase evaluator gained 3.61 percentage points
of first-place share against Hard across the pilot evaluation and 4.02 points on withheld
deals. The [independent study](../scripts/automata_campaign/purchase/STUDY.md) tests the
same weights at three through six seats and measures the additional benefit of planning.
The pilot alone cannot establish which setups or opponent lineups support a rollout.

The [larger campaign proposal](automata-campaign.md) covers automated discovery, independent
qualification, release decisions and optional playtests on the released game.

**Why start here?** The previous campaign found a preference for Written Record over The Heavens
bundled with an attack preference. A much more useful conclusion would be *when the next discount
is worth more than the next route*. That question recurs with different advances, hands, markets
and amounts of cash. A good player should sometimes reverse the preference. We can test whether it
does, including on choices deliberately excluded from training.

[Evidence](#what-gets-into-the-automata-today) · [Strategy](#the-strategy-we-want-to-learn) ·
[Research](#why-this-approach) · [Training](#the-proposed-learning-loop) ·
[Pilot](#first-experiment-and-spending-limit) · [Runtime](#spending-more-time-during-play) ·
[Evaluation](#what-would-count-as-generalization) · [Decisions](#implementation-order-after-review)

## What gets into the automata today?

**Some generalization already happens.** The previous campaign tested each idea on fresh
deals. Earlier work also produced transferable evaluators that reached players. I found no step in
the previous four-player loop that pooled the consequences of thousands of experiments into a shared
evaluation of new choices. Its winner became a research opponent. Shipping still requires
a separate implementation and qualification decision.

| Path | What carries forward | What the evidence covers |
| --- | --- | --- |
| Released Hard | [Weighted economic features and bounded plans](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/BotPolicy.kt), versioned models, and count or setup-specific adjustments | Purchases and expansion consider up to 32 current options and four further steps. [Purchase planning](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/BotAdvancePlanning.kt) cannot add an advance that only becomes available after a prerequisite. |
| Earlier campaigns | [Four-player expansion weights transferred to other counts](https://github.com/aragos/aor/blob/dbf98efdf024/docs/automata-expansion-transfer.md) and [three- and five-player models shipped](https://github.com/aragos/aor/commit/735ae5bbd2fb). [Market bidding](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/MarketBidPolicy.kt) prices feasible portfolios, reserves and turn order. | The [market study](../scripts/automata_campaign/qualification/README.md) enabled 87 of 248 supported setups. Five-player finalists gained 4.58 percentage points against incumbent rivals yet missed the safety threshold against rivals adopting the strategy. |
| Retired human-four campaign | Authored and automatically proposed alternatives, conditional variants, combinations and successful opponents | One four-player European setup, modified deck, commodity-only opening, immediate Master Art discard, ordinary draw, rebuilt bonus excluded. Many deals test robustness inside this setting. |
| [Generic training](contributing.md#opponent-training) | Population tuning and decision probes | Its [128-configuration matrix](../training/src/main/kotlin/dev/aragos/aor/training/TrainingMatrix.kt) omits the alternate draw and its key. Its blended win/rank objective and default models cannot stand in for the routed Hard comparison. |

### What the previous experiment tells us

The analysis covers the 573 completed batches before human-four-574. The campaign stopped
during batch 583. Agreement handling changed after the reference release, `0a1e33e9`.
Treat the results as leads for the current build.

- **2,264 challengers** reached discovery, including 1,629 combinations. Each faced 48 paired
  deals per lineup against Hard, copies of itself and any retained opponents. Of those, 165
  reached fresh replication at 160 pairs per lineup. **One passed** the campaign's one-sided
  95% lower-bound screen across its lineups. Total cost was 290,400 discovery and 66,240
  replication pairs, or 713,280 terminal games.
- In 108,672 discovery pairs against Hard, 23,123 recorded no change. Of the 85,549 that
  changed, 24,972 (29%) first changed the same capital bid of 3 to 0, 1 or 2. This measures
  first divergences only. Counting programs or games greatly overstates strategic diversity.
- Batch 192's `ChallengerCombine35eed87b3134` replaced Belgrade with Seville when attacking and
  A with N when buying, whenever the alternative was available and Hard chose the original.
  It gained **5.625 percentage points** of first-place share against Hard and against copies.
  Against Hard, 17 pairs improved, 8 worsened and 135 were unchanged. The normal lower bound
  was only +0.52 points. The screen lacks a final independent test after many proposals.
  Neither effect attribution nor strength against people follows from this result.
- Six matching historical games supplied development examples. All three reserved games were
  used once on that finalist. Its forks yielded zero improvements, one loss and two ties.
  The former playtest rule rejects that result. There were no fresh participant games in
  these ledgers. Later batches have no reserved games left. Preserve that separation and
  report the human comparison as unavailable until fresh evidence exists.

**Two prior results change the design.** In the December four-player factorial study, across
14,736 matched primary deals, planning the bid gained 6.69 points over its baseline. Enforcing
expansion follow-through lost 5.00 points alone and the combination lost 0.82. A useful forecast
can become a bad commitment. Replan after each real move. In a November lookahead pilot neither
student passed its validation threshold, producing zero overrides on 127 test worlds. Track
whether the learned policy acts at all and whether its proposed alternatives are any good.

*Audit trail.* Private local evidence stays outside Git. Under `.aor-training/agent-strategy-lab`,
use `human-four-574/study.json` ancestors only. Count `decisions` by phase and pass flag,
`results` by phase, and `playtests` in each `results.sqlite3`. Group discovery receipts for
`HARD` by `first.hard` and `first.selected`. Compare `candidate.winShare` with
`control.winShare` in batch 192. See the frozen `worker/campaign.py` and `OPERATIONS.md` for
selection. Earlier aggregate sources under `.aor-training` are
`four-player-plan-20261206/report/results.md` ([design](https://github.com/aragos/aor/blob/21ed6c7aa70d/scripts/four_player_research/PREREGISTRATION.md))
and `automata-lookahead-distillation-20261119/result.json`. These are historical comparisons
with different controllers. No live performance estimate is implied.

## The strategy we want to learn

At each decision, compare **the expected change in the acting seat's terminal share of first
place** from taking one legal action versus Hard's action, given information available now and
a specified population of opponents. A tie among three winners pays each one third. Keep score,
rank, Chaos, money and intermediate outcomes as diagnostics. A move that raises our score while
giving the leader more can reduce our chance of winning.

Predict consequences at the end of Purchase, after Income, at the next purchase and at game end.
Use these predictions to explain *why* a preference might transfer. Require a controlled test of
the proposed explanation before calling it a finding. A variable correlated with winning may
simply identify seats already ahead.

| Proposed principle | Evidence available at the choice | Where the recommendation should change |
| --- | --- | --- |
| Buy an enabling advance when its benefit is realizable soon | Usable leader discounts, prices after purchase, newly affordable follow-ups, incremental reach, fleet and available tokens | Prefer a route if a profitable crossing is feasible now. Discount its value when access is redundant or expansion cannot be funded. |
| Value liquidity by the best opportunity it preserves | Stabilization exposure, misery step values, cash needed for another advance, hand size and remaining turns | A small expense that crosses a threshold may be costly. A last-turn reserve with no use beyond final cash has different value. |
| Pay for markets by their marginal impact on the race | Contest odds, token opportunity cost, bonus race, rival denied, own and rival commodity payouts | The same market can merit an attack against a leader and be a poor trade if a third seat benefits most. |
| Bid for a flexible portfolio | Cash retained, distribution of order from public bids, viable fallback markets and risk of being preempted | Prefer earlier order if alternatives disappear quickly. Extra tokens help when several independent targets survive. |

These are **hypotheses**. For the first one, [both A and N cost 30 before adjustments](rules.md#101-table).
Written Record adds 10 to leader discounts actually used and unlocks Printed Word. The Heavens
enables a one-sea galley crossing and access to Iceland and West Africa. Account for price floors,
leaders the seat can use, follow-up affordability, and [same-phase abilities versus next-round
category credits](rules.md#55-purchase). If both purchases are affordable, compare order, buying
both, buying just one and stopping. Changing the first command may leave the same final basket.

### What a strategic conclusion would look like

Each campaign report should lead with a decision a person could use, its scope, a counterexample
and the next test. For example, *Does unlocking an immediately affordable second purchase beat
buying access that cannot be used this turn?* Show how many independent opportunities occurred,
how often the recommendation changed, the measured change in completed purchases and eventual
wins, where the effect reversed, and the result on withheld pairs. Link the hypothesis to the
feature or planner change, model digest, budget, qualification and released version, if any.
Use explicit states such as proposed, supported locally, transferred, contradicted and released.
Keep failed predictions so the queue does not rediscover them under different province names.

## Why this approach

| Evidence from other games and learning research | Implication for AoR |
| --- | --- |
| [Expert Iteration](https://arxiv.org/abs/1705.08439) separated expensive planning from learning a fast policy in Hex. [DAgger](https://proceedings.mlr.press/v15/ross11a.html) addressed the shift in positions visited by a learner. | Spend most simulations offline. Teach a compact policy, then sample again on the positions its own choices create. Test the teacher before distilling it. Hex has perfect information. |
| [Catan](https://arxiv.org/abs/2008.07079) studied mixed board and player representations. [Deep Sets](https://arxiv.org/abs/1703.06114) provides a way to share computation over unordered collections. | Score actions with shared features of players, markets and prerequisites. Preserve meaningful turn order, topology and card effects. Test against a simple fitted model. |
| [DORA](https://arxiv.org/abs/2110.02924) searched beyond proposed actions in Diplomacy and found incompatibility with human-derived agents. [Human-regularized Diplomacy](https://arxiv.org/abs/2210.05492) used a human policy prior. | Audit moves missing from Hard's shortlist. Include unfamiliar opponents. Nine related historical games cannot support a reliable human prior. |
| [Population training](https://arxiv.org/abs/1711.00832) addresses overfitting to training partners. A [four-player Big 2 preprint](https://arxiv.org/abs/2605.28863) found current-policy self-play stronger than checkpoint training in its finite-budget experiments. | Compare current self-play and a small diverse population at equal cost. Always evaluate outside the training population. |
| [Pluribus](https://noambrown.com/papers/19-Science-Superhuman.pdf) combined a base strategy and limited online search in multiplayer poker. [ReBeL](https://arxiv.org/abs/2007.13544) gives guarantees in two-player zero-sum games. [Hanabi search](https://arxiv.org/abs/1902.06075) documents hidden-information leakage. | Use bounded refinement and simulate each player from its own information. No equilibrium guarantee carries over to this 3–6 seat game. |
| [Held-out RL environments](https://proceedings.mlr.press/v97/cobbe19a.html) exposed overfitting. [Agarwal et al.](https://arxiv.org/abs/2108.13264) show why uncertainty and performance distributions matter. | Withhold entire combinations, opponents and deals. Report losses as well as averages, plus variability across fits. |

A rules-only expansion of the queue is cheap to inspect but cannot share most evidence. A fresh
end-to-end reinforcement learner would have to rediscover competent play across many rare
decisions before we could diagnose its mistakes. A full hidden-state tree search adds a difficult
belief model and a browser simulator up front. Start with the hybrid below. Keep a simple
handwritten principle and the exact substitutions as controls. If either wins at lower cost, keep it.

## The proposed learning loop

1. **Reproduce the opponent people face.** Pin rules, data, setup routing, server-side offer
   filtering and command replacements, agreement behavior, worker version, assets and seeds.
   Refresh the [arena parity checks](../scripts/automata_campaign/arena_parity/check.py) against
   hosted play and the actual browser selector. Match commands, discussions, chance outcomes and
   final standings across machines. Preserve the old study intact. Start a separate ledger.
2. **Collect decisions with alternatives.** Sample natural positions by phase, epoch, seat,
   setup and rival style before looking at outcomes. Include ordinary cases, missing opportunities,
   single choices and deliberate challenges around scarcity thresholds. Keep a representative
   stream separate from enriched training cases. Record selection probabilities, candidate
   sources and omissions. Deduplicate challengers by the choices they change on a common panel.
   Use human examples and agent-generated ideas to propose a mechanism, an alternative and a
   case that should reverse it. Budget repeated substitutions only as controls or new evidence.
3. **Measure consequences.** At a sampled decision, fork the offline referee. Take Hard's
   action, a plausible alternative, a different plan and a sampled legal outsider where available.
   Compare siblings on matched future randomness with the same continuation policy, then vary
   that policy in a separate comparison. Keep pre-reveal bids simultaneous. Chance requests may
   diverge. Verify marginal distributions and never force identical outcomes on different events.
   Record the difference in final first-place share along with realized purchases, discounts,
   market access, income and misery. Average futures within a deal. Keep losses, ties and zeroes.
4. **Learn across choices.** Fit a regularized, inspectable linear model with selected
   interactions first. Estimate the advantage of each alternative over Hard, set Hard's
   reference advantage to zero and keep it when evidence is weak. Fit on paired differences,
   weighting independent origins equally and accounting for nonuniform alternatives when
   estimating a broader action distribution. Avoid treating the luckiest sampled winner as
   the correct move. Tune the switch threshold on development data. Check calibration by
   predicted advantage, actual switch rate and gains on fresh continuations.
5. **Separate inference from hindsight.** The referee may use a simulated deal's true state
   to generate training outcomes. Proposals, features and choices see only the acting seat's
   information. Multiple future seeds from one prefix still share hidden hands. For a teacher
   that actually chooses a move, average across plausible worlds *before* choosing, or learn
   across naturally sampled deals. Evaluate its choice on independent outcomes. Never train
   imitation of a planner that saw the actual hidden state.
6. **Test, then repeat.** Compare one forced decision, a short plan with replanning, and
   recurring use throughout the game. If the model helps once but hurts repeatedly, collect
   positions reached by the new policy, inspect adverse interactions and refit once with a
   mixture of old and new positions. Freeze each generation. Retain diverse opponents by
   distinct behavior and matchup results, including counters that lose on average. Use public
   behavior to infer opponent style. Keep opponent IDs and simulation seeds out of the policy.

For a second model, share one encoder across all rivals, another across markets and another
across advances. Include relative standings, order, timing, prerequisite edges, reachability,
opportunity costs and action-specific changes. Pool comparable entities and score a variable
list of legal actions with small phase-specific outputs. Predict next-phase outcomes and a
terminal value alongside action advantage. Test each auxiliary prediction by removal. Reuse
[existing purchase projections](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/BotPurchaseProjection.kt)
and audit the [actor encoder](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/RawActorState.kt).
A small neural model earns its complexity only by beating the linear and handwritten versions
on unseen choices at the same budget. Try a map graph model only if errors cluster around
connectivity after accounting for existing reach quotes.

### How the campaign would choose its next experiment

After the pilot, allocate a provisional 50% of development computation to revisiting choices
from ordinary games, 25% to places where independent evaluators disagree or a better action
may be missing, 15% to opponents that expose a weakness and 10% to authored or human leads.
Measure by simulation CPU time. Reserve evaluation capacity separately. Require a proposed
reversal test before a one-off substitution earns a second batch. Prioritize common, costly
errors by opportunity frequency times estimated recoverable first-place share per CPU-hour,
with the exploration allocation protecting rare strategies. Review this allocation after each
fixed block. Retire families with no new behavior or no gain on two fresh development blocks.

For longer plans, compare *policies for the next few decisions*. For example, contrast saving
for a navigation upgrade with spending on nearby markets. At each step the saving policy
rechecks available cash, newly blocked routes and the number of profitable turns left. It
abandons the plan when its prerequisites fail. Test the first move alone, the flexible plan
and rigid follow-through separately. This can find a useful investment whose first move looks
bad if Hard immediately spends the saved cash. Start with plans reconstructed from the current
view. Any future persistent intent would need seat-private ownership, rewind and save semantics.

## First experiment and spending limit

**One offline pilot, capped at 1,000,000 game executions including partial prefixes, branches
and retries.** No rollout into existing games. No live training. First measure a 512-game
sample within the allowance for reachable choices, elapsed time and storage. Run parity separately.
Stop on a
parity mismatch, insufficient opportunity coverage, or an infeasible cost projection. Freeze
the sampling plan and exclusion lists before comparing outcomes.

| Stage | Maximum cost | What we learn |
| --- | ---: | --- |
| A. Separate the original effects | 20,480 deals × 4 arms = 81,920 | In the original setup, run current Hard, A→N alone, Belgrade→Seville alone and both. Rotate seats. Estimate each effect and the interaction (both − purchase − attack + Hard). Include deals without a change. |
| B. Learn a purchase evaluator | 40,960 × (1 prefix + up to 4 actions × 4 futures) = 696,320 | Use one preselected decision per independent deal. Reserve one quarter of deals for tuning. Play each branch to game end with Hard after the first choice. Compare the simple approaches before spending on heavier models. |
| C. Test recurring play | 40,960 fresh deals × 4 arms = 163,840 | Freeze Hard, the literal purchase substitution, a handwritten opportunity rule and one selected learner. Compare whole games, with half the deals from familiar settings and half from withheld settings. |
| Instrumentation, missing receipts and retries | 57,920 | Includes the initial sample. Leave unused capacity unspent. No extending a weak result. |

The handwritten control ranks feasible purchases by the change in affordable follow-ups and
immediately usable routes after reserving stabilization cash. Use the incumbent for ties.
The handwritten weights are fixed before the first training deal. The learner augments those
quotes with hand, timing, rival and opportunity features. Keep both on the same legal candidate set initially.

The current hosted inventory has 60 four-player setups. With parallel returns the printed deck
cannot supply the commodity-only draw-three opening. Across all counts 228 openings are supported.
The historical market study used different rules.

For B, use four seats and both maps. Include the original setup. Hold out all combinations
of the Standard map with draw-three, plus a separately authored rival style and a predeclared
set of other enabling-advance comparisons. Exclude those decision comparisons from fitted
targets and model selection. Include a diagnostic fit excluding A versus N itself. In C,
balance focal seats, vary one withheld dimension at a time where possible, and include a
joint challenge. Split the 20,480 withheld deals equally across setup, rival, choice and joint
tests. For the choice test, run ordinary deals with the intervention enabled only at withheld
choices. Report their frequency and retain zero-change games. Flag sparse comparisons as
inconclusive. Keep an additional untouched bank for any later qualification.

**Decision after C.** Proceed to independent qualification design if the selected policy
changes behavior, improves measured first-place share by at least one percentage point against
Hard on C overall, has a positive estimate on withheld deals and shows no large concentrated
loss. Flag any subgroup estimate below −5 points for investigation. These are spending screens.
Compare directly with the two simple alternatives. Prefer the simpler approach when the learner
adds no credible benefit. If only the named pair helps, label it local. If predictions improve
without better actions, examine omitted options and thresholds. If no approach helps, stop that
family and test flexible market bidding as a positive control against its historical predecessor.
Test opportunity valuation independently even if the literal substitution fails.

Recent closed batches 500–573 completed 48,240 pairs in about 5.47 hours, roughly 8,800 pairs
per hour with shared workers. At that historical rate a million full games would take roughly
57 hours. Actual costs vary with branch length, logging, contention and the number of eligible
positions. The seven-day cap includes the initial measurement. Keep incomplete results explicit.
Record storage, throughput, eligible origins, switches, resumable receipts and independent streams.

## Spending more time during play

**Buy more thinking time for consequential choices.** First compare a larger legal plan search
and the learned scorer independently. Run a two-by-two comparison of current versus expanded
search and current versus learned evaluation on the same fresh deals. This distinguishes gains
from extra calculation, better judgment and their interaction. A forced move gets neither.

| Experimental tier | Fixed work per decision | Proposed warm worker p95 target |
| --- | --- | ---: |
| Reference | Current routed Hard, measured unchanged | Measure first on desktop and phone |
| Fast | Score the current offers once with the compact model | 25 ms |
| Plan | Explore up to 64 distinct legal purchase prefixes, at most three actions deep, including newly unlocked offers and stopping | 150 ms |
| Deliberate | For up to four close actions, compare 8 then 32 shared plausible worlds per action, stopping at the next phase boundary with a learned value estimate | 750 ms |

These targets still need measurement. Spend the larger budget only on close alternatives
with high consequences, such as an irreversible purchase that crosses a cash threshold. Calibrate
the trigger from the gain of deeper over cheaper decisions per millisecond on development deals.
Avoid repeated deep work on every token placement. Measure the complete wait until a human can
act, including serial bot seats, agreements, network, cold loads and retries. Proposed guardrails
are at most **two extra seconds at p95 per uninterrupted bot sequence** versus Hard on each
target device and a separate three-second soft limit on any one job. Measure p99, memory,
download size, cancellations and fallback frequency too. A slower opt-in mode needs its own
evidence and review. If only expensive offline search wins, train the fast model on its judgments
and recheck actual wins.

### Implementation boundaries

- **Plan first.** Extend the actor-safe projection in core with a versioned, bounded way to
  re-quote hypothetical purchases. Reuse authoritative pricing and prerequisite rules. Keep the
  simulator separate from the generic engine and server authority. Explore only reachable
  prefixes and stop at unknown outcomes. Execute one canonical move and refresh real offers.
  Hard's existing [worker](../web/src/ai/botWorker.ts) receives numerical inputs, so a bigger
  time allowance alone cannot unlock this capability.
- **Beliefs later, offline first.** Simulate draws and hidden holdings from public history, own
  hand, remaining counts, deck rules and visible trades. A simple feasible sampler is the control.
  Compare a model conditioned on revealed bids and public play using calibration on synthetic
  reveals. [Decision views](../core/src/commonMain/kotlin/dev/aragos/aor/GameView.kt) omit
  unplayed cards and restrict bid history. Public circulation can include cards in hidden hands.
  Add audited fields only where necessary. Validate conservation and impossible histories.
  If plausible worlds cannot be built safely, keep inference on observed data.
- **Protect information.** Each simulated opponent acts on its own projection and pursues its own
  win share. For identical information and seed, changing actual unseen cards, unopened bids or
  another bot's private cache must leave proposals, budget and choice unchanged. Prevent deeper
  branches from choosing different actions based on facts still hidden from that actor. Preserve
  agreement priority, sealed pre-batch views and randomness supplied by authority. Never send
  real hidden state to the browser. Keep live multi-seat simulation deferred until a synthetic
  state builder and its browser cost pass review.
- **Keep play recoverable.** Use fixed work and seeded tie breaks for normal operation. Stage
  a legal incumbent fallback before deep work. On a soft timeout, revalidate the request before
  using it. Discard canceled or stale work. Fail closed on invalid assets. The current
  [client](../web/src/ai/botWorkerClient.ts) has a 10-second failure timeout and the
  [runner](../web/src/ai/botRunner.ts) a 30-second lease with chained work. Renew or refresh
  before long chained jobs, allowing submission time. Preserve revision, epoch, private version
  and retry checks. Separate immutable weights from all seat-specific data.
- **Version everything affecting choices.** Begin within the 150,000-byte model limit. Benchmark
  a separate digest-checked format up to 1 MiB only if compression loses measured strength.
  Pin the compute tier, feature schema, selector, model and any server adjustments as one tested
  controller for new seats. Keep older assets, saved controllers and recorded history playable.
  Maintain [browser hosting](design.md#automated-seats). A hosted search service would change
  privacy, cost and availability and requires a separate decision.

## What would count as generalization?

Keep three claims separate. Winning more on new deals in one setup supports that setup.
Winning on withheld combinations supports transfer within the tested range. Playing well
against people requires fresh human games. A specialized policy can ship through a narrow
route while its broader hypothesis remains unsupported.

1. **Try to disprove the principle.** Before fitting, name a predicted reversal and the observable
   variable that should cause it. For purchases, group held-out opportunities by whether the
   next purchase becomes affordable and whether newly accessible markets can be funded.
   Compare action effects within those strata. Check the difference between effects directly.
   Remove identity features, then remove the proposed explanatory features. Include a control
   restricted to move names. If names alone explain the gain or the sign never changes as
   predicted, revise the explanation. Keep real effects of unique cards and topology intact.
2. **Test the frozen policy in full games.** Re-enumerate legal configurations from the engine.
   Use the [market protocol](../scripts/automata_campaign/market_bid_qualification.md) as the
   starting point for an independent study. Evaluate four seats first, then transfer the exact
   frozen weights to three, five and six separately before any local refit. Report zero-shot
   and adapted results separately. Include both maps, opening choices, capital orders and the
   common default. Evaluate all-incumbent, all-adopting, mixed historical and unseen counter
   lineups. Keep the rival lineup identical within each pair. A table of identical bots always
   splits one unit of win share, so vary the focal policy between arms even against adopters.
3. **Protect the evaluation.** Group all forks, seats, rematches and continuations of a deal
   in one partition. Reserve untouched setup interactions and entire opponent families for
   transfer. Lock one finalist, fallback, compute budget, weights, roster definitions, primary
   tests, sample sizes and stopping rules before opening final banks. Keep discovery, setup
   qualification and final validation independent. Retire inspected banks. Compare several
   training seeds in development and disclose variability. No retry on fresh seeds after a
   failed final without a new hypothesis and error budget.
4. **Report paired uncertainty.** Balance seats within setup and give setups equal weight
   within count. Keep the deal as the independent unit. Report confidence intervals, harm by
   subgroup, changed-action rates, and the strongest counter. Use deal-level resampling for
   sensitivity and check sparse discordant outcomes explicitly. In batches 544–573, the
   paired standard deviation against Hard was 0.4931 across 5,760 discovery pairs. At that
   variance a single two-sided 5% test with 80% power for a two-point gain needs roughly
   `((1.96 + 0.84) × 0.4931 / 0.02)² ≈ 4,766` independent pairs. A one-point gain needs about
   four times as many. Re-estimate variance before locking the study. Multiple claims, rare
   choices and correlated samples can require more. The pilot cannot certify small gains.
5. **Qualify before integration.** Proposed minimums follow the local precedent. A setup
   needs an estimated gain of at least one point and a simultaneous lower bound above −5
   points. On independent deals, the selected group needs at least +1 point with adjusted
   lower bound above zero against Hard and above −2.5 points against adopters. Require the
   same −2.5 floor for the mixed and unseen rosters. Allocate a combined 5% family error
   budget across setup selection and final claims, including extra rosters and fallbacks.
   Require a positive adjusted lower bound on the withheld transfer comparison before
   advertising generalization. Preserve Hard wherever evidence is incomplete.
6. **Test human play independently.** Use opt-in, fresh games, randomized order and balanced
   seat and setup assignments. Compare the same participant against both versions on different
   deals, blind the version where practical and analyze by participant. Track abandoned starts,
   perceived coherence, predictable exploits, agreement behavior and wait time alongside wins.
   Keep private exports separate and out of model inputs. Require enough participants for
   the intended claim. Until then describe human findings as qualitative.

## Implementation order after review

| Milestone | Owner in the repository | Deliverable and stopping point |
| --- | --- | --- |
| 1. Establish the reference | `scripts/automata_campaign`, arena, server and worker | Version the reusable study logic separately from private inputs, reconcile setup keys, reproduce the routed baseline and measure cost. Stop if the reference differs. |
| 2. Run A–C | Training and campaign tooling | Return the component estimates, counterexamples, transfer results and strongest simple baseline. Review before allocating further compute. |
| 3. Measure planning value | Core projections, shared `ai`, browser worker | Compare speed and strength across budgets. Keep the cheapest effective tier. Build belief search only if uncertainty about future moves still drives consequential errors. |
| 4. Expand scope | Campaign and shared `ai` | Test bid and expansion together with replanning, then card timing and agreement responses. Compare each module alone and jointly. Freeze for count transfer and independent qualification. |
| 5. Integrate a qualified controller | Server, web and release verification | Require [focused checks](contributing.md#checks), production StrictMode with live offers, JVM/JS command parity, privacy tests and representative older saves loading, replaying and continuing. Roll back new-seat routing independently of saved versions. |

**Review after milestones 1–2.** The next review should be able to answer what the policy learned,
where that advice fails, whether it beats the simple alternatives on unfamiliar decisions, and
which remaining mistakes justify more thinking time. A negative result that rules out a mechanism
is useful enough to end that line of work.
