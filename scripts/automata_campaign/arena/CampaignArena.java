import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.aragos.aor.*;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.*;
import java.util.function.Function;
import java.util.stream.IntStream;

/** Offline referee. Each input line produces exactly one terminal-game receipt. */
public final class CampaignArena {
    static final ObjectMapper JSON = JsonKt.getJson();
    private final List<Player> players;
    private final GameHeader header;
    private final ReleasedHard policy;
    private final int count;

    public CampaignArena(int count, Path assets) throws Exception {
        this.count = count;
        this.policy = new ReleasedHard(count, assets);
        players = IntStream.rangeClosed(1, count)
            .mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i)).toList();
        header = new GameHeader(players, players.getFirst().getId(), GameKt.RULES_VERSION, GameKt.DATA_VERSION, 1, 1, 1, true, 1);
    }

    public interface Controller {
        String choose(int seat, ReleasedHard.Decision decision, String baseline);

        default AgreementRequest chooseAgreement(BotAgreementSeat work, AgreementRequest baseline) {
            return baseline;
        }
    }

    /** A null seed stops at the selected decision. Otherwise only subsequent chance is resampled. */
    interface ForkController extends Controller {
        boolean atOrigin();
        Long futureSeed();
    }

    /** Only the focal actor can preview its own remaining purchase activity. */
    interface PurchaseController extends Controller {
        String purchase(ReleasedHard.Decision work, String baseline, int choiceSeed,
                        Function<List<PlannedAction>, ActivityPlanPreview> preview);
    }

    /** A strategy match can use the same owner-only preview at all seats. */
    interface StrategyController extends Controller {
        String purchase(int seat, ReleasedHard.Decision work, String baseline,
                        Set<String> publiclyDiscardedCards,
                        Function<List<PlannedAction>, ActivityPlanPreview> preview);
        boolean sampled();
    }

    /** Wire terms of one voluntary decision, excluding transport receipts and concurrency tokens. */
    static Map<String, Object> terms(AgreementRequest request) {
        var terms = new LinkedHashMap<String, Object>();
        terms.put("operation", request.getOperation().name());
        if (request.getTarget() != null) terms.put("target", request.getTarget().getValue());
        if (request.getSize() != null) terms.put("size", request.getSize().name());
        if (request.getAllies() != null) terms.put("allies", request.getAllies());
        if (request.getOfferId() != null) terms.put("offerId", request.getOfferId().toString());
        return terms;
    }

    private final class Discussion {
        final AgreementSession session;
        final List<Map<String, Object>> moves;
        final Controller controller;

        Discussion(boolean trace, Controller controller) {
            this.moves = trace ? new ArrayList<>() : null;
            this.controller = controller;
            this.session = new AgreementSession(null, this::choose);
        }

        AgreementRequest choose(BotAgreementSeat work, AgreementRequest baseline) {
            var chosen = controller == null ? baseline : controller.chooseAgreement(work, baseline);
            if (moves != null) {
                moves.add(Map.of("seat", work.getSeat().getValue(), "prefix", session.getDiscussionDigest(),
                    "ordinary", terms(baseline), "selected", terms(chosen)));
            }
            return chosen;
        }
    }

    /** The history digest covers UTF-8 canonical actions and actual chance entries, LF-terminated. */
    private final class History {
        final boolean trace;
        final StrategyDiagnostics diagnostics;
        final MessageDigest digest;
        final List<String> entries = new ArrayList<>();
        GameState state = TextCodecKt.replay(header, List.of());

        History(boolean trace, StrategyDiagnostics diagnostics) throws Exception {
            this.trace = trace;
            this.diagnostics = diagnostics;
            this.digest = MessageDigest.getInstance("SHA-256");
        }

        void apply(Entry entry) {
            var transition = state.transition(entry);
            if (diagnostics != null) diagnostics.observe(state, entry, transition);
            state = transition.getState();
            String text = entry.toText();
            digest.update(text.getBytes(StandardCharsets.UTF_8));
            digest.update((byte) '\n');
            if (trace) entries.add(text);
        }

        String prefix() throws CloneNotSupportedException {
            return HexFormat.of().formatHex(((MessageDigest) digest.clone()).digest());
        }

        // Mirrors GameDriver.resolveOutcomes, including uniform random hand selection on trades.
        void resolve(Random random) {
            while (state.prompts().stream().findFirst().orElse(null) instanceof Prompt.System p) {
                apply(switch (p.getNeed()) {
                    case SystemNeed.Shuffle need -> new Entry.Shuffle(shuffle(need.getCards(), random));
                    case SystemNeed.Draw need -> new GameOutcome.Draw(need.getPlayer(), need.getReference(), need.getCard());
                    case SystemNeed.GameRoll need -> new GameOutcome.Roll(need.getKind(),
                        IntStream.range(0, need.getDiceCount()).mapToObj(i -> new DieRoll(1 + random.nextInt(6))).toList(),
                        need.getPlayers());
                    case SystemNeed.Trade need -> new GameOutcome.Trade(need.getOwner(), need.getRecipient(),
                        shuffle(state.playerState(need.getOwner()).getHand().stream().map(HandCard::getReference).toList(),
                            random).getFirst());
                });
            }
        }
    }

    private static <T> List<T> shuffle(List<T> items, Random random) {
        var copy = new ArrayList<>(items);
        Collections.shuffle(copy, random);
        return copy;
    }

    private static boolean flag(JsonNode request, String key) {
        var value = request.required(key);
        if (!value.isBoolean()) throw new IllegalArgumentException(key + " must be boolean");
        return value.booleanValue();
    }

    public Map<String, Object> play(JsonNode request) throws Exception {
        return play(request, null);
    }

    public Map<String, Object> play(JsonNode request, Controller controller) throws Exception {
        var seedNode = request.required("seed");
        var seatNode = request.required("seat");
        if (!seedNode.isIntegralNumber() || !seedNode.canConvertToLong() || !seatNode.isInt())
            throw new IllegalArgumentException("A game requires an integer seed and seat.");
        long seed = seedNode.longValue();
        int focal = seatNode.intValue();
        if (focal < 0 || focal >= count || count != request.required("count").intValue())
            throw new IllegalArgumentException("Focal seat and table size must agree with the arena.");
        boolean drawThree = flag(request, "drawThree");
        boolean deck = flag(request, "deckModification");
        boolean discard = flag(request, "immediateMasterArtDiscard");
        boolean trace = request.path("trace").asBoolean(false);
        MapRule map = MapRule.valueOf(request.required("map").asText().toUpperCase(Locale.ROOT));
        var initial = Arrays.stream(InitialCardRule.values())
            .filter(rule -> rule.getCommandValue().equals(request.required("initialCard").asText())).findFirst().orElseThrow();
        if (!request.required("rebuiltMarkerBonus").asText().equals("include"))
            throw new IllegalArgumentException("Current rules count markers rebuilt after events.");
        var options = new RuleOptions(deck, initial, discard, map, drawThree);
        if (!options.supportsInitialDeal(count, header.getParallelOpeningReturns())) throw new IllegalArgumentException("Unsupported opening deal.");
        var plans = new FourPlayerPlan[count];
        var adopters = request.required("adopters");
        if (!adopters.isArray()) throw new IllegalArgumentException("adopters must be a seat array");
        for (var adopter : adopters) {
            int i = adopter.asInt(-1);
            if (!adopter.isInt() || i < 0 || i >= count || plans[i] != null)
                throw new IllegalArgumentException("Each adopter must name a unique zero-based seat.");
            plans[i] = new FourPlayerPlan("bold", true, false);
        }
        if (controller instanceof StrategyController) {
            String base = MarketBidQualification.INSTANCE.controllerVersion(count, options);
            boolean market = base.equals(dev.aragos.aor.ai.BotModelKt.MARKET_BID_VERSION);
            if (!base.equals(request.required("activeVersion").textValue())
                    || market && adopters.size() != count || !market && !adopters.isEmpty()
                    || base.equals(ReleasedHard.SURPLUS_VERSION) != flag(request, "cardSurplus"))
                throw new IllegalArgumentException("Campaign predecessor differs from the production setup.");
        }
        var random = new Random(seed);
        var diagnostics = controller instanceof StrategyController
            ? new StrategyDiagnostics(players.get(focal).getId()) : null;
        var history = new History(trace, diagnostics);
        var discussion = new Discussion(trace, controller);
        for (var option : options.configurationCommands())
            history.apply(TextCodec.INSTANCE.parseAction(option.toText(), history.state, header.getCreatorId()));
        if (!history.state.getRules().equals(options) || history.state.getRebuiltMarkerBonus() != RebuiltMarkerBonus.INCLUDE)
            throw new IllegalStateException("Effective setup differs from request");
        history.apply(TextCodec.INSTANCE.parseAction("start", history.state, header.getCreatorId()));
        history.resolve(random);

        String initialDealDigest = history.prefix();
        String capitalSetupDigest = null;
        String originDigest = null;
        Map<String, Object> samplePrefix = null;
        List<String> firstTurnOrder = List.of();
        int[] bidOpportunities = new int[count];
        int[] changedBids = new int[count];
        Map<String,Object> firstChange = null;
        var batches = new ArrayList<Map<String,Object>>();
        int step = 0;
        while (history.state.getStage() != Stage.FINISHED) {
            if (step >= 12000) throw new IllegalStateException("Game failed to finish within 12000 decisions");
            GameState state = history.state;
            if (firstTurnOrder.isEmpty() && state.getTurnNumber() != null && !state.getTurnOrder().isEmpty())
                firstTurnOrder = state.getTurnOrder().stream().map(PlayerId::getValue).toList();
            var prompt = state.prompts().getFirst();
            List<PlayerId> actors = switch (prompt) {
                case Prompt.SinglePlayer p -> List.of(p.getPlayer());
                case Prompt.MultiPlayer p -> p.getBatchesActions() ? p.getPlayers() : List.of(p.getPlayers().getFirst());
                default -> throw new IllegalStateException("Encountered unresolved authority prompt");
            };
            var actions = new ArrayList<Entry.Action>();
            var moves = new ArrayList<Map<String,Object>>();
            String decision = null;
            if (trace) discussion.moves.clear();
            discussion.session.prepare(state, step);
            for (var actor : actors) {
                int seat = state.getPlayerIds().indexOf(actor);
                int choiceSeed = (int)(seed ^ seed >>> 32) ^ (step * 65537 + seat * 8191);
                var work = policy.decide(state, actor, choiceSeed);
                decision = work.observation().getDecision();
                String hard = work.command();
                if (request.path("cardSurplus").asBoolean(false)) {
                    if (!ReleasedHard.surplusScope(count, state.getRules())
                            || state.getRebuiltMarkerBonus() != RebuiltMarkerBonus.INCLUDE)
                        throw new IllegalArgumentException("Card surplus requires the trial 62 setup");
                    hard = ReleasedHard.surplusResponses(work).getOrDefault(hard, hard);
                }
                String chosen = hard;
                if (decision.equals("buy-tokens")) {
                    if (capitalSetupDigest == null) capitalSetupDigest = history.prefix();
                    bidOpportunities[seat]++;
                    if (plans[seat] != null) chosen = plans[seat].choose(work.view(), work.observation(), hard);
                }
                String promised = discussion.session.promisedPlay(actor);
                if (promised != null) chosen = promised;
                else if (seat == focal && decision.equals("purchase-advances")
                        && controller instanceof PurchaseController buyer) {
                    chosen = buyer.purchase(work, chosen, choiceSeed,
                        prefix -> ActivityPlanning.INSTANCE.preview(state, actor, prefix));
                } else if (decision.equals("purchase-advances") && controller instanceof StrategyController match) {
                    chosen = match.purchase(seat, work, chosen, Set.copyOf(state.getPubliclyDiscardedCards()),
                        prefix -> ActivityPlanning.INSTANCE.preview(state, actor, prefix));
                    if (seat == focal) diagnostics.purchase(work.view(), hard, chosen);
                } else if (controller != null) chosen = controller.choose(seat, work, chosen);
                if (originDigest == null && controller instanceof ForkController fork && fork.atOrigin()) {
                    if (actors.size() != 1 || seat != focal || !decision.equals("purchase-advances"))
                        throw new IllegalStateException("A fork requires a single focal purchase.");
                    // The referee owns hidden chance and prefix evidence. Neither enters the policy.
                    originDigest = history.prefix() + "/" + discussion.session.getDiscussionDigest();
                    if (fork.futureSeed() == null) return Map.of("originDigest", originDigest);
                    random.setSeed(fork.futureSeed());
                }
                if (promised == null && !chosen.equals(hard)) {
                    if (decision.equals("buy-tokens")) changedBids[seat]++;
                    if (firstChange == null) firstChange = Map.of("step", step, "seat", seat, "decision", decision,
                        "preDigest", history.prefix(), "baseline", hard, "selected", chosen);
                }
                // Verify canonical commands against the same pre-batch state for all sealed actors.
                var action = TextCodec.INSTANCE.parseAction(chosen, state, actor);
                if (!action.getCommand().toText().equals(chosen))
                    throw new IllegalStateException("Policy returned a noncanonical command: " + chosen);
                actions.add(action);
                if (trace) {
                    var move = new LinkedHashMap<String,Object>(
                        Map.of("seat", seat, "hard", work.command(), "selected", chosen));
                    if (promised != null) move.put("promised", promised);
                    moves.add(move);
                }
            }
            if (samplePrefix == null && controller instanceof StrategyController match && match.sampled()) {
                // Check even sealed siblings after all answers are fixed. Never pass them to an actor.
                var subject = players.get(focal).getId();
                var others = actions.stream().filter(a -> !a.getActor().equals(subject))
                    .map(Entry.Action::toText).toList();
                samplePrefix = Map.of("history", history.prefix(),
                    "discussion", discussion.session.getDiscussionDigest(), "others", others);
            }
            if (trace) {
                var batch = new LinkedHashMap<String,Object>();
                batch.put("step", step);
                batch.put("turn", state.getTurnNumber());
                batch.put("decision", decision);
                batch.put("preDigest", history.prefix());
                batch.put("discussionDigest", discussion.session.getDiscussionDigest());
                batch.put("negotiations", List.copyOf(discussion.moves));
                batch.put("moves", moves);
                batches.add(batch);
            }
            for (var action : actions) {
                GameState before = history.state;
                history.apply(action);
                discussion.session.record(before, action, history.state);
            }
            step += actions.size();
            history.resolve(random);
        }

        var scores = ScoreView.Companion.from(history.state);
        var winners = IntStream.range(0, count).filter(i -> scores.get(i).getWinner()).boxed().toList();
        var score = scores.get(focal).getTotal();
        var opponent = scores.stream().filter(s -> !s.getPlayer().equals(players.get(focal).getId()))
            .map(ScoreView::getTotal).filter(Objects::nonNull).max(Integer::compareTo);
        var result = new LinkedHashMap<String,Object>();
        if (originDigest != null) result.put("originDigest", originDigest);
        if (samplePrefix != null) result.put("samplePrefix", samplePrefix);
        result.put("seed", seed);
        result.put("seat", focal);
        result.put("map", map.getCommandValue());
        result.put("drawThree", drawThree);
        result.put("count", count);
        result.put("deckModification", deck);
        result.put("initialCard", initial.getCommandValue());
        result.put("immediateMasterArtDiscard", discard);
        result.put("rebuiltMarkerBonus", history.state.getRebuiltMarkerBonus().getCommandValue());
        result.put("seatIds", players.stream().map(p -> p.getId().getValue()).toList());
        result.put("capitals", players.stream().map(p -> history.state.playerState(p.getId()).getCapital()).toList());
        result.put("capitalOrder", history.state.getCapitalOrder().stream().map(PlayerId::getValue).toList());
        result.put("firstTurnOrder", firstTurnOrder);
        result.put("initialDealDigest", initialDealDigest);
        result.put("capitalSetupDigest", capitalSetupDigest);
        verifyPhysicalInventory(history.state);
        result.put("physicalInventoryVerified", true);
        result.put("adopters", adopters);
        result.put("stage", history.state.getStage().name());
        result.put("trace", trace);
        if (trace) result.put("cardSurplus", request.path("cardSurplus").asBoolean(false));
        result.put("firstChange", firstChange);
        result.put("policyVersion", ReleasedHard.model(count).version());
        result.put("winShare", winners.contains(focal) ? 1.0 / winners.size() : 0.0);
        result.put("score", score);
        if (diagnostics != null) result.put("diagnostics", diagnostics.receipt(score));
        result.put("scores", scores.stream().map(ScoreView::getTotal).toList());
        result.put("winners", winners);
        result.put("margin", score != null && opponent.isPresent() ? score - opponent.get() : null);
        result.put("steps", step);
        result.put("turns", history.state.getTurnNumber());
        result.put("bidOpportunities", bidOpportunities);
        result.put("changedBids", changedBids);
        result.put("commandDigest", history.prefix());
        result.put("discussionDigest", discussion.session.getDiscussionDigest());
        result.put("agreementCounts", discussion.session.getCounts());
        if (trace) {
            if (!TextCodecKt.replay(header,history.entries).equals(history.state))
                throw new IllegalStateException("Canonical replay did not reproduce the terminal state");
            result.put("batches", batches);
            result.put("replay", history.entries);
            result.put("replayVerified", true);
        }
        return result;
    }

    /** Account for cards still assigned to future epochs and square tokens on boards, mats and in pools. */
    private static void verifyPhysicalInventory(GameState state) {
        var locations = new ArrayList<String>(state.getDeck());
        locations.addAll(state.getDeckHistory().getDiscarded());
        locations.addAll(state.getDeckHistory().getRemoved());
        for (var owner : state.getPlayers().values()) {
            var id = owner.getPlayer().getId();
            if (owner.getStockTokens() + owner.getPoolTokens() + state.getBoard().tokenCount(id) != 36)
                throw new IllegalStateException("Terminal token inventory differs for " + id);
            for (var card : owner.getHand()) locations.add(card.getDefinition().getId());
        }
        for (var epoch : Epoch.values()) if (epoch.ordinal() > state.getCurrentEpoch().ordinal())
            locations.addAll(state.getRules().cardsForEpoch(epoch));
        var catalog = CardData.INSTANCE.getAll();
        if (locations.size() != catalog.size()
            || !new HashSet<>(locations).equals(new HashSet<>(catalog.stream().map(CardDefinition::getId).toList())))
            throw new IllegalStateException("Terminal physical card inventory differs from catalog.");
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("inventory")) {
            for (int count = 3; count <= 6; count++)
                for (var map : MapRule.values()) for (boolean draw : List.of(false, true))
                    for (boolean deck : List.of(false, true)) for (var initial : InitialCardRule.values())
                        for (boolean discard : List.of(false, true)) {
                            var rules = new RuleOptions(deck, initial, discard, map, draw);
                            for (var option : rules.configurationCommands())
                                if (!TextCodec.INSTANCE.parseCommand(option.toText()).equals(option))
                                    throw new IllegalStateException("Setup command does not round-trip: " + option);
                            System.out.println(JSON.writeValueAsString(Map.of("count", count, "map", map.getCommandValue(),
                                "drawThree", draw, "deckModification", deck, "initialCard", initial.getCommandValue(),
                                "immediateMasterArtDiscard", discard, "rebuiltMarkerBonus", "include",
                                "supported", rules.supportsInitialDeal(count, true))));
                        }
            return;
        }
        var arenas = new HashMap<Integer,CampaignArena>();
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var request = JSON.readTree(line);
            int count = request.required("count").intValue();
            if (!arenas.containsKey(count)) arenas.put(count, new CampaignArena(count, Path.of(args[0])));
            System.out.println(JSON.writeValueAsString(arenas.get(count).play(request)));
        }
    }
}
