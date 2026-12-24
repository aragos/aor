# A larger campaign for Hard

Next campaign design · 20 December 2026 · [Offline runner and recovery](../scripts/automata_campaign/strategy/README.md)

**Learn across tables and qualify each table size separately.** The campaign estimates
how an action changes the acting seat’s chance of winning. It starts with purchases,
then connects token bids to the cash and markets available in Purchase and Expansion.
It diagnoses where a strategy loses ground, changes which decisions it studies next
and tests the resulting policies in complete games. A successful campaign produces
one offline proposal with a controller or a Hard fallback for each supported setup.

The campaign frozen on 18 December tests commodity timing during card play. Leave its
workers, ledger and models unchanged. The next campaign adds Black Death and leaders
on fresh deals. It keeps the [purchase study](../scripts/automata_campaign/purchase/STUDY.md)
as its reference. See the [strategy plan](automata-strategy-plan.md) for the research basis.

The runner implements the offline experiments, automated qualification and review package.
The [schedule](../scripts/automata_campaign/strategy/program.py) uses bounded blocks and measured
CPU time to prioritize follow-ups.
New production controllers, browser performance validation and volunteer assignment remain
separate work. The next campaign requires a separate launch decision.

## What the evidence warrants

The earlier campaign tried 2,264 challengers. One passed its preliminary screen. The
[purchase pilot](../scripts/automata_campaign/purchase/README.md) learned one set of weights
across offers. Over 40,960 four-player evaluation deals it gained **3.61 percentage points**
of first-place share over Hard, including **4.02 points** on withheld deals. The fixed
purchase substitution gained 0.42 points overall. Tied winners split one win.

The completed planning comparison used 9,600 fresh deals, 160 per four-player setup. These
are exploratory results with nominal paired 95% intervals, in percentage points.

| Comparison | Gain | Interval |
| --- | ---: | ---: |
| Fast learner over Hard | +2.45 | +1.31 to +3.60 |
| Economic planner over Hard | −4.27 | −5.32 to −3.21 |
| Learned planner over Hard | +5.73 | +4.57 to +6.89 |
| Learned planner over fast learner | +3.28 | +2.36 to +4.20 |

The learned planner had a positive point estimate against Hard in 54 of 60 setups and
against the fast learner in 47. These descriptive counts give no individual setup a pass.
The economic planner changed the scoring rule as well as the amount of search.

The subsequent [purchase screen](../scripts/automata_campaign/purchase/STUDY.md) compared
the frozen four-player fast learner with Hard on 164,160 matched deals, 720 per setup.
The table covers all 228 setups before selection. Changes in first-place share are in
percentage points. Chaos eliminates the player.

| Players | Change in first-place share | Chaos with Hard | Chaos with learner | Setups losing ground |
| ---: | ---: | ---: | ---: | ---: |
| 3 | +3.40 | 8.26% | 4.91% | 3 of 64 |
| 4 | +4.02 | 15.43% | 19.85% | 2 of 60 |
| 5 | −1.13 | 20.76% | 23.84% | 38 of 56 |
| 6 | −7.75 | 27.90% | 53.10% | 48 of 48 |

At six players, deals where only one version entered Chaos contributed −5.49 points.
Deals where both survived contributed −2.26. The reversal also appeared on the 48
setup combinations common to every player count. The screen identifies where losses
occurred. It cannot tell us how many wins preventing Chaos would recover, predict
performance against people or qualify the deeper planner.

Replay suggested two different survival problems. In 104 selected five- and six-player losses
where Hard earned first-place credit and the learner entered Chaos, eight fatal purchases
overrode a safe move. In 91 cases the last blow came during card play. In a separate
sample of 20 six-player deals chosen without looking at outcomes, the learner had
recovered 0.8 misery spaces by turn seven, compared with 2.0 for Hard. These observations
motivate separate tests for immediate elimination, delayed recovery and economic losses.

**What did the learner generalize?** On the pilot’s single-choice tuning set a model
using command names alone gained 0.66 points, compared with 0.56 for the shared features.
Only the latter played the main whole-game evaluation. The proposed comparison between
affordable follow-ups and unfunded routes had zero eligible examples. Neither the coefficients
nor the wins establish the explanation. The campaign compares both policies in full games.
If relevant choices remain absent, the mechanism stays unverified.

## Spending limit

Start with **1.2 million executions**. If at least one player count clears purchase development,
proceed automatically up to **12 million executions or 14 elapsed days**, whichever
comes first. This is about 14 times the completed pilot. The clock starts at the new campaign’s
first dispatch. Unused capacity can expire. No automatic extensions.

| Block | Maximum executions | What earns the next investment |
| --- | ---: | --- |
| Purchase replication and explanation | 1,200,000 | Recheck the original advantage, diagnose losses and test new purchases at each player count. |
| Token bids and flexible expansion | 3,000,000 | Test the value of the next token, initiative, purchase cash and fallback markets together. |
| Card play | 2,000,000 | Test Black Death targets, leader use and protection, and commodity timing separately and together. |
| Refit, challenge and combine | 1,800,000 | Select one affordable controller after testing the parts separately and together. |
| Independent qualification | 3,000,000 | Test the exact controller that could ship, including its fallback and compute limit. |
| Interruptions and retries | 1,000,000 | Preserve incomplete attempts and rerun missing receipts only. |

Each full game costs one execution. Reserve both executions before dispatching a matched
training pair. Also meter CPU time, memory, disk and completed comparisons per hour.
On eight local and ten Callisto workers the original four-arm planning block ran
at about 81,000 games/hour. At that rate 12 million takes about 6.2 days. At 40,000/hour it
takes 12.5 days. Six seats, heavier policies and outages change throughput. Development
cannot spend the qualification reserve. An incomplete test cannot qualify.

## Purchase development

1. Reproduce the released Hard routes on each participating machine and in the production
   browser selector. Pin the rules, offers, discussion handling, assets and versions.
   Recheck the setup inventory.
   Use new deals independent of every prior study. Reproduce any discrepancy before fitting.
2. Freeze the original Hard, fast learner and learned planner. Play all three on each of
   19,200 fresh four-seat deals, 320 per setup with equal focal seat rotation. Use the same
   rivals within a deal. This costs 57,600 games. Repeat unchanged at three, five and six
   seats for 120 deals per setup, another 60,480 games at the current inventory.
3. Assess replication separately at each player count. Require a gain of at least one point
   over Hard and a positive one-sided lower bound. The original learned planner must
   also clear that rule against the fast learner. Divide the 5% error allowance among
   the three replication comparisons at each count. Record negative results and continue
   through the controls and two learning rounds even if the original policies fail to transfer.
4. Compare the original fast learner with a version that rejects immediately fatal overrides.
   Compare that guarded policy with extra planning when the player is within five misery
   spaces of Chaos after any forced stabilization debt, before optional relief. Retain the
   command-name control, simple rule, basket scorer and
   [planner comparisons](../scripts/automata_campaign/arena/PurchasePlanner.java).
   The planner sums purchase benefits relative to stopping, which can count a benefit
   twice. Test shorter search and a version that ignores newly unlocked offers.
5. Use up to 24,000 paired deals per player count in each of two training rounds. Each pair
   tests one purchase intervention when a suitable choice arises. The first round samples
   Hard’s play. The second samples positions reached by a fitted challenger, falling back
   to the guarded policy if no fit changed play. Measure repeated use on fresh deals
   after each round. Keep the original policy frozen as a benchmark. New controllers
   need their own independent evaluation.
6. On fresh games, test removing the survival and economy features separately while
   keeping other weights and thresholds fixed. Compare the new policy and the strongest
   eligible control against Hard. Require at least one percentage point of improvement
   and a positive adjusted lower bound. Stop if no count clears this test. Otherwise
   continue developing the other decisions, keeping Hard purchases wherever no challenger
   earned the change.

## How automatic diagnosis changes the next experiment

The [analysis](../scripts/automata_campaign/strategy/diagnosis.py) uses compact observations
recorded during the games. It can examine every matched comparison without spending another
execution on a replay. The referee keeps outcome data separate from the information
available to a player choosing a move.

- **Locate the loss.** Compare first-place share, Chaos risk and the choices that actually
  changed by player count. Where possible, repeat the comparison on configurations common
  to all counts. Separate games where both policies survive, only one enters Chaos or
  both enter Chaos. Divide each group’s net first-place change by the total number of
  paired deals at that count so the contributions add up to the observed change.
- **Check the sequence.** Distinguish an immediately fatal purchase from elimination during
  stabilization, card play or final card play. Compare misery added by cards, recovery,
  paid relief, defensive advances, cash and board markers through turn seven. Report how
  many pairs still had both players active then and use only those pairs for that comparison.
  Exposure and recovery can both change after a purchase.
  A last blow during card play alone says little about which earlier decision was responsible.
- **Choose what to sample.** The [purchase experiments](../scripts/automata_campaign/strategy/purchases.py)
  use the fast learner’s comparison with Hard in the controls to guide round one and
  the chosen challenger’s comparison with Hard to guide round two. An immediately fatal
  override, excess Chaos risk or losses from one-sided eliminations direct extra examples
  toward danger. Otherwise, evidence of a loss overall or when both survive directs
  samples toward income, market access or Holy Indulgence.
  The [sampling plan](../scripts/automata_campaign/strategy/design.py) assigns half of
  the attempts at that count to the priority, a quarter to late
  play and a quarter to ordinary decisions. Without a signal, half target ordinary play
  and a quarter each target late and dangerous decisions. Some attempts find no eligible
  choice. Evaluation uses the natural frequency of these situations, including games
  where the challenger never changes a move.
- **Test the explanation.** Measure controlled changes on new deals, including a version
  that keeps the other learned decisions and restores only Hard’s purchases. A useful
  policy can survive a failed explanation. Treat the diagnostic patterns as exploratory.
  Independent screening and final outcomes cannot alter the candidate or train a new
  policy during the run. The nominal paired 95% intervals in these reports help choose
  experiments. Qualification uses separate adjusted bounds.

## What the system can discover

Each phase has an adapter that enumerates legal alternatives and projects visible
consequences. The [purchase adapter](../scripts/automata_campaign/arena/StrategyPurchase.java)
can use the distance to Chaos after stabilization and affordable relief, exposure to
misery events, and the remaining turns in which an investment might pay. For example,
owning Holy Indulgence instead of lacking it changes the nominal token balance by six
at an all-active four-player table and ten at six, before token limits and cash
substitutions. A fixed value for the advance misses that difference.

The system can discover relationships among quantities it can observe. Adding an
unrepresented concept or legal option takes engineering. The following questions guide
further experiments. Holding out entire markets, regions or commodities would require
additional tests beyond the current setup and opponent checks.

| Question | Expected reversal | Test that could disprove it |
| --- | --- | --- |
| Is another token worth buying? | An extra token completes a valuable fallback market, but can also cost initiative or the cash for a critical advance. | Vary the bid with sealed rival choices intact. Compare markets actually won, the purchase lost and eventual wins. Hold out market groups. |
| Should a player follow its planned expansion? | Reconsider when a rival takes a target or changes the cost of an attack. | Compare unchanged play, bid alone, replanning alone and both on the same purchase policy. Include rigid follow-through as a control. |
| When should a commodity pay out? | A modest payout can fund an advance now. A larger one may help the leader more or come too late. | Compare playing versus holding under identical public quotes. Vary funding shortfalls, rival exposure and remaining turns. Withhold entire commodities. |
| Which market deserves an attack? | Denying the leader can help until it mostly benefits a third seat. | Compare peaceful completion, attack and the incumbent. Hold out regions. Measure who gains the market and the terminal result. |

Start with the [existing bid forecast](../ai/src/commonMain/kotlin/dev/aragos/aor/ai/MarketBidPolicy.kt)
and [handwritten controls](../scripts/automata_campaign/ongoing/OPERATIONS.md). Score attacks
inside the expansion budget. Preserve commitments and postpone changing negotiations until
there is an independent way to test counterpart responses and human expectations.

## Card play

The [arena](../scripts/automata_campaign/arena/StrategyArena.java) honors agreements first.
Each experiment compares the acting seat’s choice with another offered play in the same
family or a legal pass. Passing ends this card window. A mandatory final play cannot
be deferred. An unrelated event stays with Hard. When Hard passes, several policies
may propose a play. Compare each predicted gain over that same pass after subtracting
its tuned threshold. Take the largest positive margin, then reconsider after the actual
play. Exact ties use the fixed family and command order.

- **[Black Death](../scripts/automata_campaign/arena/StrategyEvents.java).** Should we
  hold the card, spare our own markets or take a loss to hit the leading rival? Hard’s
  existing model files omit the two area-loss weights. The experiment uses the engine’s
  loss quotes for each legal area, including separate counts for the highest-scoring
  active rivals. Reports count a self-hit as avoidable when another area reduces own
  marker or square-token losses without increasing either and costs **each** active
  rival at least as many of each. Geography, replacement choices and future income
  can still make two areas strategically different. This measure imposes no veto.
- **[Leaders](../scripts/automata_campaign/arena/StrategyLeaders.java).** Should we take
  the display slot now, hold for a purchase, or pay to discourage Patronage? The
  reference four- and five-seat models enable leader timing. Three and six seats
  rely on nominal credits. Compare available leaders, including the existing bounded
  protection offers. Flag an ordinary play as unfunded when the leader offers credit
  on an unowned advance, pays no immediate rebate and offers no saving on an affordable
  purchase that avoids Chaos. This uses post-play cash before stabilization.
  A later card can still fund the purchase. Track actual protection paid separately
  from potential rival savings. Final plays retain rebates and protection costs
  without assuming another purchase phase.

In a diagnostic sample of the pinned Hard reference (all seats, Standard map, default
options, seeds 92017–92024 at each of three through six players), 48 of 59 Black
Death plays hit the acting seat. Eight met the per-rival avoidability test. Of 570
ordinary leader plays, 143 were unfunded at play time. At three and six players,
Hard paid protection on none of 94 exposed leaders. At four and five it paid on
32 of 137. These 32 games identify choices worth testing. They cannot establish
a win-rate effect or estimate the frequency in hosted games.

Read these counts alongside the number of plays and paired first-place outcomes. A
policy that never plays Black Death can avoid all self-hits and still lose more games.
Development and independent qualification use the same win and safety criteria as
the other decisions.

## The unattended loop

Run fixed development blocks of at most 200,000 executions. Include three through six
seats in purchases, bids, expansion and card play. Exclude the Standard map
with draw-three from fitting and tuning. Keep the counter opponent for final testing.

1. **Sample one decision per deal.** Reuse the opening, focal seat, rivals and seed.
   Change one legal move and resume the same policy. Subsequent choices and draws can
   diverge. Keep deals with no eligible decision in the denominator. Split by deal so
   the two outcomes always stay together.
2. **Fit and compare three models.** The [trainer](../scripts/automata_campaign/strategy/fit.py)
   estimates the change in first-place share. Compare shared weights, shared weights with
   regularized adjustments at each player count, and independently fitted weights for
   each count. A constant bonus for player count cancels when comparing two offers.
   Instead, allow the value of an action feature to vary with player count. Tune when
   to override the current policy separately for each count, with the option to abstain.
   Average the weights from three deterministic bootstrap fits before tuning.
3. **Seek a counterexample.** Find a split in the training errors that might reverse
   the preferred action. Check it on reserved deals, record counterexamples and measure
   the effect of refitting without the selected feature. The same deal never chooses
   and independently verifies its own explanation.
4. **Challenge recurring play.** Test the policies in whole games, including positions
   they create. Compare bidding and expansion separately and together. Test each card family and
   their combination on the resulting policy. Train a rival response against a table of candidate
   copies. Compare the combined policy with versions that remove one component at a time.
5. **Decide separately for each count.** Use completed development comparisons to choose
   components and confirm the combination on fresh games. Keep the existing Hard policy
   for unsupported counts. Neither a pooled gain nor a successful table size can qualify
   another count.

The runner gives bids, expansion and each card family one to three training rounds.
It prioritizes revisits by the sum of positive lower bounds across player counts per
worker CPU second. Two consecutive misses retire a family. Each card round allows
50,000 paired training deals and 100,000 executions for repeated play. This leaves
200,000 executions for the joint card comparison within the original budget.

The runner saves the decisions and reports for completed blocks. The ledger, synthetic
seeds and frozen code preserve the underlying comparisons across restarts. Review the
explanation, playing strength and readiness for release as separate judgments.

The loop draws on [expert iteration](https://arxiv.org/abs/1705.08439) for teaching a cheap
policy from a stronger planner and [DAgger](https://proceedings.mlr.press/v15/ross11a.html)
for revisiting the states a learner creates. [CoinRun](https://proceedings.mlr.press/v97/cobbe19a.html)
found overfitting even with large training sets. [No-press Diplomacy](https://arxiv.org/abs/2110.02924)
found evidence of incompatibility between independently trained populations. These motivate
tests in AoR. They do not predict the size of any improvement here.

## From a result to a released opponent

**Prepare the offline controller before qualification.** Freeze weights, setup routing
and a deterministic compute limit. Compare the fast scorer, a version that spends extra
computation near Chaos and the full planner. Choose the cheapest tier retaining
the measured benefit. The current tree spans up to three purchases and 64 prefixes. Reconsider
after every move. If the browser cannot afford that work, train a cheaper policy on its
decisions and evaluate the cheaper policy from scratch.

The original browser benchmark matched all 1,064 synthetic purchase choices in each mode
on prepared inputs. Generating the tree happened on the JVM. Before releasing a new policy,
repeat the parity checks and measure actual end-to-end waits on desktop
and mobile, including cold start and several bots acting in sequence. Use the
[proposed runtime limits](automata-strategy-plan.md#spending-more-time-during-play) of two
extra seconds at the 95th percentile until a human can act and a three-second soft limit
per job. Preserve a legal fallback. Require parity on offers, decisions and discussions,
privacy checks, compatible old saves and a way to reverse routing for new games.

**Qualify one candidate.** Freeze the controller, lower-cost comparison, setup inventory,
rosters, test sizes and stopping rules before opening independent banks. If Hard changes,
verify behavioral equivalence or start a new comparison. Use fresh deals for the screen
and separate fresh deals for the selected setups. No final results feed back into this cycle.

| Test | Design at the current 228 setups |
| --- | --- |
| Setup screen | 1,800 matched pairs per setup against the routed incumbent. Require a gain of at least one point and an adjusted lower bound above −5 points. Report the full inventory before selection. |
| Independent final | Freeze selected setups. For each count and roster, round 60,000 deals up to equal representation of each selected setup and seat. Change only the focal policy between arms. Compare against incumbents, adopters, a mixed field and an unseen counter. |
| Additional compute | On the incumbent deals include a third arm using the cheaper version if claiming a benefit from more computation. Require a positive adjusted gain over it. |
| Playing strength | For each count require at least +1 point with a positive lower bound against Hard and bounds above −2.5 points in each other lineup. Require a positive bound on the selected Standard draw-three setups for a transfer claim. |
| Elimination risk | In each of the four lineups at that count, the adjusted upper bound on the candidate’s Chaos rate minus Hard’s must be strictly below +2.5 percentage points. Failure in any lineup keeps that count on Hard, even with a strong win result. |

The [qualification rules](../scripts/automata_campaign/strategy/evidence.py) use one-sided
simultaneous bounds. Reserve 0.025 divided by 228 for setup checks and 0.025 divided by
40 for the 24 final win tests and 16 elimination tests. Unused allocations stay unused.
Estimate paired win variance within seat and setup. For sparse win outcomes, a conservative
stratified bootstrap check can veto a pass. Zero win variance is inconclusive. For Chaos,
bound the rates of candidate-only and Hard-only elimination separately, spending half
the test allowance on each direction. Subtract the lower bound for Hard alone from
the upper bound for the candidate alone. This accounts for uncertainty even if neither
policy was eliminated in the sample.

At the current setup counts, screening costs 820,800 executions. The four paired rosters
and optional cheaper arm cost at most 2,167,245 more with rounding. Recalculate the cap and
power if the inventory changes. A selected subset supports a correspondingly limited claim.

**Human decisions.** Review the budget and scope once before launch. Interrupt only for a
broken invariant, a new capability requiring design, a failed checkpoint or a resource limit.
If the policy qualifies, the runner prepares an offline specification with the controller,
setup routing and evidence. Browser integration, regressions, measured latency, rollback
instructions and a release decision remain separate. Keep the ledger, manifest, restart
behavior and disjoint seeds for each run. Use the
[campaign coordinator](../scripts/automata_campaign/strategy/campaign.py) in a new directory.
Never repurpose the active study.

## Where people add value

**Now, optional discovery.** Recruit 6–10 players for two fresh games each on the released
site. Give them the [short playtest brief](automata-playtest.md). Assign one person against
three Hard seats on a common legal configuration, alternating which game comes first.
Use one ordinary game and one in which the player deliberately probes a weakness. For
larger-table follow-ups, repeat the pair with four or five Hard opponents and ask
participants to describe any predictable exposure to Chaos. If capacity is scarce, a few
concrete examples suffice to propose tests. More simulations need no volunteers.

The [feedback tool](design.md#player-feedback) attaches a seat-visible log and revision.
Use explicit opt-in. Record starts, completions, abandonments and no-issue reports. An
authorized reviewer can associate a report with the setup and recorded policy version.
Extract a testable pattern and reproduce it in synthetic games. Keep raw reports, personal
information and private histories outside the training pipeline and off the compute host.

**Later, independent validation.** The [released game](design.md#automated-seats) selects
Hard by setup and records the controller for each seat. Players cannot choose two Hard builds
today. Add opt-in assignment for new games on a release containing both verified versions.
Randomize which version each participant faces first. Keep the setup comparable, rotate
seats, use distinct deals and conceal the label where practical. Record the build, policy
and any interventions. Keep existing games on their stored controllers.

Reserve fresh volunteers for this comparison. Analyze paired results by participant, track
dropouts, and report exploitation, coherence, agreement handling and waits alongside wins.
Use the first cohort to estimate variability and size a later strength test. A dozen games
can expose a repeatable mistake. They cannot settle a one- or two-point win-rate difference.
If a second controller cannot be assigned, use released games for diagnosis only.
