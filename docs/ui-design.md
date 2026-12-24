# UI contributor guide

Objects carry inspection/choices; authoritative consequences sit beside confirmation. The server owns
legality/quotes; [rules](rules.md) owns mechanics and [map design](map-design.md) spatial rendering.

## Find the implementation

Paths are relative to [web/src](../web/src/).

| Concern | Files |
| --- | --- |
| Layout | `GameTable.tsx`, `TableMenu.tsx`, `TablePanels.tsx`, `app.css` |
| Decision identity / drafts | `decision.ts`, `decisionOffers.ts`, `DecisionControls.tsx` |
| Selection / commitment | `ObjectDecisions.tsx`, `DecisionActions.tsx`, `GameActions.tsx` |
| Object details / reference | `Hand.tsx`, `AdvanceInspection.tsx`, `CardInspectionDialog.tsx`, `ReferencePopup.tsx` |
| Effects / prices | `CardPlayEffects.tsx`, `MiseryPreview.tsx`, `AdvancePrice.tsx` |
| History / plans / consent | `Activity.tsx`, `RewindReview.tsx`, `ActivityPlanner.tsx`, `Abandonment.tsx` |
| Auth / polling / requests | `HostedApp.tsx`, `api.ts`, `polling.ts`, `favicon.ts` |
| Feedback form, screen selection and administrator inbox | `PlayerFeedback.tsx`, `FeedbackCrop.tsx`, `FeedbackInbox.tsx` |
| Identity / text / preferences | `IdentityLabel.tsx`, `messages.ts`, `labels.ts`, `preferences.ts` |

## Interaction contracts

- Render projected costs, destinations, limits, blockers and endpoints; never parse messages or
  recompute legality. Prepare defaults/sole choices, but commit explicitly. Keep inspection,
  eligibility, selection and commitment separate; references restore focus and preserve work.
  Load reference content inside the dialog so first lookup cannot change page scrolling. Cathedral
  details track public owner/non-owner usage pairs, refreshing with updates/history and resetting each
  game turn. Objects own details; Help owns lookup, variants and app behavior. Avoid duplicate inspectors.
- Beside the action, show actor, question, resources and one waiting status. Open its workspace once
  per decision. Interruptions name responder/resumed activity; Cathedral names the province.
  Keep confirmation reachable while review scrolls and retain map/hand space on phones. Phone actions
  collapse without losing drafts; polling/navigation preserve collapse, new decisions/selections reopen.
  The phone rail ends at the workspace; full-width actions keep title/Undo above status. Player
  summaries show current score (advance points + cash − misery; no numeric
  score for Chaos) and order box; reference owns the full box mapping.
- Preview deterministic prices/discounts, cash/misery endpoints, shipping changes and limiting resources
  inline at consistent body size. Distinguish forecasts/conditions/unknown dice. Blockers explain causes
  without hiding legal alternatives. Purchase/Pass name their continuation; explain marker opportunities
  before Expansion Pass. Copy describes current behavior.
- Retain capital silhouettes with every capital name, including previews/reference/receipts; use handles
  before assignment. `CapitalLabel`/`LabelMessage` keep text baselines aligned and symbols centered.
  Preserve text/numbers alongside color, green→amber/red→Chaos misery order and dice colors.
- Keep the hand available; clicks prepare/toggle, dragging never selects/submits. Commodity inspection
  highlights provinces without replacing drafts. Track popups follow public updates/retain positions;
  shared commodity cards switch within one payout popup. Projected live warnings explain voided cards
  and legal no-target plays that consume a card without effect.
- Float zoom and help inside the map when space allows. Keep keyboard and gesture controls
  available. The desktop expand control gives the map and hand the full width and hides the action pane
  until the map is minimized or another workspace opens. Preserve action drafts through the toggle.
  No parallel map panel. Public remaining-card lookup lists introduced cards not publicly played or
  discarded (including hidden hands/losses); recurring cards reset next shuffle, squares stay excluded.
  The header's remaining-card text opens this lookup; entries open existing card/payout details and
  return without changing drafts. Keep draw-pile size separate and forecasts distinct from payouts.
- Keep grouped action buttons equally tall when labels wrap; place help beside the button with a
  separate hit target outside its border.
- Patronage commits directly from the exposed leader beside its protection cost and projected cash
  balances. Keep one claim action per leader, including while preparing a plan.
- Human seats open **Send feedback** from the clipboard and pencil in the header. The form preserves the
  current game action. On phones the form opens as a bottom sheet. Hide the form and backdrop
  while capturing the table and selecting an area. Players can drag to select an
  image, or move the selection with arrow keys and resize it with Shift and arrow keys. Preview,
  replace or remove the crop before sending. [Player feedback](design.md#player-feedback) owns the log contract.
- In the top bar, the game name opens Game options and the player name opens Personal options.
  The latter includes Sign out for signed-in accounts or the private link for local seats.
  Menus open below the header, scroll independently and preserve drafts. Reselecting the name,
  clicking outside, Escape or Close dismisses the menu. The table has no command log or text
  command entry.
  Personal card-buy permission applies only to a live, owned, legal Urban Ascendancy purchase.
- Human seats use the **Notes** workspace after Activity, with a notebook icon on phones.
  Switching workspaces, inspecting references and playing
  preserve drafts. **Save notes** stores the text for [this seat and game](design.md#private-notes).
  If a newer version exists, keep the draft available while the player reviews the saved text.
  Hide the editor in feedback screen captures.
- Support keyboard/touch, visible focus, reduced motion and phone widths. Name finite-choice questions;
  roving focus lets Tab reach confirmation. Localize ordinary text, never canonical syntax. Preferences
  use browser storage with an in-memory fallback. Tapping expanded player details closes them.

## Panel edge controls

Use [PanelEdgeToggle](../web/src/PanelEdgeToggle.tsx) for in-place resizing. Look at the right side
of the panel for its control. Attach the face to the border that moves, follow the panel’s fill and
border, and point the arrow in the direction of the next move. The face is smaller than its hit area.
If the tab must sit inside the panel, float it just inside the border with a short connector and reserve
a separate 44 × 44 px touch area. Keep nearby controls and scroll surfaces outside that target.

Use a native button with accessible expanded state, a target ID, visible focus, and an action label
shown on hover or keyboard focus. Keep the control in the same relative place across states. Move
neighboring chrome away from the hit area before increasing the panel’s reserved space.

| Panel | Moving edge and retained context |
| --- | --- |
| Desktop players | Bottom edge, at the right corner. Minimize to capital/handle and turn or submission status. Keep individual player details available. |
| Desktop map | Right edge. Expand the map and hand to full width, temporarily hiding actions and the Activity pin. Restore the split and its draft. |
| Hand | Top edge. Start with details on desktop and titles on phones. Keep card selection in both modes, and scroll the title row when necessary. On phones, the floating face and hit area sit inside the right end of the tray. |
| Phone actions | Top edge. Keep the title and Undo available when minimized. Polling and workspace changes preserve the choice, and new decisions or selections reopen it. |

Keep workspace and tool navigation on their tabs, Activity placement on its pin, dismissal on Close,
magnification on the map, and feedback in its dialog. Use the panel edge pattern for layout changes that preserve the
panel’s identity, drafts, and selection. Verify neighboring hit targets in both states.

## Draft and result lifetimes

Scope work by game, viewer and `activity.decisionEntry`, separately from revision. Polling, readiness,
navigation, gestures and inspection preserve valid drafts. Replacement decisions/history edits clear
obsolete state even when prompt/actor repeats. Successful placement clears province/amount; Pass/card
play closes action context. Rejection retains correctable input; stale writes refresh without resubmit.

Same-account credential refresh preserves table/viewport/inspectors/editors. Sign-out, identity change
or lost authorization clears private work; superseded responses cannot restore it. Bound auth/fetch/body
to 15 seconds. Uncertain writes release UI and reconcile an authorized snapshot without replaying.
Distinguish local drafts, saved submissions and committed actions via owner receipts; withdrawal keeps
only an unsaved local amount.

Activity is one bounded workspace log or labeled left pin on wide screens. Preserve entry-time names,
causes, dice and endpoints. Province references open the map without changing
drafts; their text-sized commodities follow outside the link. Group related committed actions and
outcomes, revealed bids, and paired market rolls (including their draw rewards), preserving each
entry's facts and audience. Keep independent automatic causes and phase milestones distinct. Put
consequences below their cause, with each player's resource and order changes together. Only one's own
submitted competition can open its result notice; expansion notices expire with expansion. Final
results can dismiss/reopen, preserving inspection. Scores rank numeric totals descending, with Chaos
last. The Statistics tab charts public score, advance count, cash and misery at the start of each
turn and at completion, with an exact-value table.

Favicon action status works independently of rendering. Hidden tabs poll every five seconds for two
minutes after engagement/change, then every 30 seconds; unchanged responses do not extend activity.
The list checks all owned games regardless of filtering/paging. Keep one read/timer; refresh on visibility,
resume and reconnect.

## Automata playtesting

Offer **Help improve the automata** only for a solo game whose setup the server confirms.
Consent is per game. Changing the setup clears the checkbox. Game options lets the participant
leave the comparison without changing opponents. Keep the version out of the table during play.

After completion or abandonment, **Automata feedback** in the header reopens the survey directly
from any workspace, including Activity and Notes. Keep the participant’s draft across polling and
closing and reopening results. Reveal the version after a rating or an explicit skip. **Play the other
version** opts in to one rematch with the same settings and a fresh deal. Keep survey answers out
of public views and screen captures. See [Playtest](../web/src/Playtest.tsx).

## Review sensitive operations

Each offer in Agreements has a card headed by its proposer and recipient or attack target.
List offers awaiting the viewer’s reply first. Keep each offer’s terms, reply controls and
expandable public replies together. Show offered and return
payouts side by side when space permits. The recipient quotes a return payout and the proposer
accepts or declines. A separate **New offer** disclosure holds the proposal form.
The Agreements tab shows an amber dot when you can reply and a blue dot when you are waiting
on another seat. The dot sits beside the title (beside the icon on phones), with a short text
label for each state. Selection uses the standard tab styling. The game favicon keeps the
shield and money bag, with an amber shield whenever an offer needs your reply. When you are
waiting on others, it shows your ordinary turn status. Your reply takes priority when several
offers are open. The same cues apply to a joint attack until it reaches quorum or too few
volunteers remain. Players can keep playing cards while waiting.
Keep the discussion readable for spectators and after the phase.
Show proposal and response controls only to eligible seats during ordinary Play Cards. Inspecting
an invitation or receiving a response preserves the current card choice. In Game options, players
can enable **Always decline agreement offers** for their seat in this game.

When a bot would play ahead of a human, the creator can open **View agreements** or select
**Let opponents play** in the decision panel. Keep the latter available in Agreements and
enable it once the bots have considered the displayed discussion. Continuing does not answer
offers or pass the human’s turn.
[Table agreements](design.md#table-agreements) owns timing, payout bands and the meaning of consent.

Plans distinguish drafts, saved review and explicit offline authority. Help lives on planning actions.
Offer new plans while waiting; preserve open drafts through public updates/turn arrival, refreshing
quotes without discarding choices. Saved plans stay reviewable/executable on the owner's turn. Show consequences, assumptions and cancellation; saving never executes,
draws/changed consequences pause, editing confirms disarm. [Architecture](design.md#private-plans) owns execution.
Card purchases offer one Buy/Pass choice while waiting, scheduling it directly with cancellation;
on the player's turn, ordinary Buy/Pass actions commit directly. Existing plans that include discards
remain reviewable through the full planner. Renaissance decisions allow scheduling card purchases;
they delay execution without disabling Renaissance. **Keep turn order** passes on the current swap
offer. **Pass for the rest of this turn** also declines the player's later offers that turn.
Scheduled card choices say **on my turn** and stay beside their timing explanation during that window.
Skipped ships and declined misery relief remain visible in the plan. **Remove from here** reopens
that choice and clears later draft steps. Active drafts offer an explicit Save and execute action.

Undo first withdraws unrevealed submissions. Friendly game undoes your latest action immediately
when it stays in the current turn and phase and leaves random outcomes and submissions intact.
Confirm sensitive one-step undos. The arrow beside Undo opens the server-offered checkpoints. **Rewind to here**
confirms the selected checkpoint. Stale offers require a fresh selection and confirmation. Prior
revisions are read-only. Help covers restored draws, fresh rolls, retained knowledge, and the absence
of redo. Policy conversion refreshes capabilities while preserving valid
drafts. Rewinds across turn or phase boundaries clear drafts. Same-phase undo preserves other players’
planning drafts.
[Architecture](design.md#history-and-undo) owns scopes.

Abandonment lives in collapsed Game options with one consent section. Proposing agrees; all seats must
agree. Label the final response **Agree and abandon game**, explaining no winner. Nonfinal responses
preserve drafts; closure removes mutations but retains permitted inspection.

## Game-table review gate

Check the changed flow and one neighbor at desktop/phone widths:

1. Remove duplicate homes, headings, controls and copy before shrinking text; each element helps choose,
   explain or find data.
2. Prepare a choice: question/count, capital symbols, authoritative consequences/limits beside confirmation.
3. Open reference/return: restored focus, preserved draft, no second inspector.
4. Separately commit, reject and poll with live offers: successful cleanup, correctable-input preservation
   and polling preservation. Check unwanted duplicates as well as positive assertions.
5. Inspect rendered clarity, reachable confirmation, targets, references and scrolling; DOM existence
   or unreviewed screenshots alone are insufficient.

Run affected [browser fixtures](../web/tests/) via [contributing](contributing.md#checks). Separate human
observations from automated evidence; physical-device/accessibility gaps stay in [follow-ups](follow-ups.md).
