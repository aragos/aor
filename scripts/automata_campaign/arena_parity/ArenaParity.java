import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import dev.aragos.aor.*;
import dev.aragos.aor.ai.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.lang.reflect.Method;
import java.util.*;
import java.util.stream.IntStream;

/** Checks the frozen research selector against hosted packets and the separately compiled planner. */
public final class ArenaParity {
    private static final String LEASE = "f44cf1ae-b9ff-4a88-91ca-e42fd5f615c0";
    private static Method responses;
    private static Object planner;
    private static final String MARKET_VERSION = "aor-hard-2026-12-07-1";
    private static Object gate;
    private static Method controllerVersion;
    private static Method includes;
    private static final Set<Integer> marketedCounts = new HashSet<>();
    private static final Map<Integer,ReleasedHard> policies = new HashMap<>();

    public static void main(String[] args) throws Exception {
        var jar = Path.of(args[1]).toUri().toURL();
        // Only the two candidate implementation classes use the new build. The observation,
        // authoritative state, per-count selectors and server packet builder stay in the frozen loader.
        var candidate = new URLClassLoader(new URL[]{jar}, ArenaParity.class.getClassLoader()) {
            protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
                if (name.startsWith("dev.aragos.aor.ai.MarketBidPolicy") ||
                    name.startsWith("dev.aragos.aor.ai.BotEconomicProjection")) {
                    var type = findLoadedClass(name);
                    if (type == null) type = findClass(name);
                    if (resolve) resolveClass(type);
                    return type;
                }
                return super.loadClass(name, resolve);
            }
        };
        var type = candidate.loadClass("dev.aragos.aor.ai.MarketBidPolicy");
        planner = type.getField("INSTANCE").get(null);
        responses = type.getMethod("responses", BotObservation.class, GameView.class);
        try {
            var routing = Class.forName("dev.aragos.aor.MarketBidQualification");
            gate = routing.getField("INSTANCE").get(null);
            controllerVersion = routing.getMethod("controllerVersion",int.class,RuleOptions.class);
            includes = routing.getMethod("includes",GameState.class);
            for (int count=3; count<=6; count++) for (var map : MapRule.values())
                for (boolean draw : List.of(false,true)) for (boolean deck : List.of(false,true))
                    for (var initial : InitialCardRule.values()) for (boolean discard : List.of(false,true)) {
                        var options = new RuleOptions(deck,initial,discard,map,draw);
                        if (options.supportsInitialDeal(count, true) && MARKET_VERSION.equals(controllerVersion.invoke(gate,count,options)))
                            marketedCounts.add(count);
                    }
        } catch (ClassNotFoundException legacyServer) { /* The historical release predates routing. */ }
        for (int count=3; count<=6; count++) {
            if (!BotModelKt.hardAutomataVersion(count).equals(ReleasedHard.model(count).version()))
                throw new IllegalStateException("Release identity mismatch for " + count);
            policies.put(count, new ReleasedHard(count, Path.of(args[0])));
        }
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            var input = (ObjectNode) CampaignArena.JSON.readTree(line);
            if (input.has("replay")) replay(input); else opening(input);
        }
    }

    @SuppressWarnings("unchecked")
    private static Map<String,String> production(ReleasedHard.Decision work) throws Exception {
        return (Map<String,String>)responses.invoke(planner, work.observation(), work.view());
    }

    private static int[] checkBids(ReleasedHard.Decision work) throws Exception {
        if (!work.observation().getDecision().equals("buy-tokens")) return new int[]{0,0};
        var actual = production(work);
        var expected = new TreeMap<String,String>();
        int count=0;
        for (var bid : work.observation().getCandidates()) {
            String source = bid.getCommand();
            String chosen = new FourPlayerPlan("bold", true, false).choose(work.view(), work.observation(), source);
            if (!chosen.equals(source)) expected.put(source, chosen);
            count++;
        }
        if (!actual.equals(expected))
            throw new IllegalStateException("Planner differs for " + work.observation().getPlayerId() +
                " turn " + work.view().getTurnNumber() + ": expected=" + expected + " actual=" + actual);
        return new int[]{count, expected.size()};
    }

    private static void emit(int count, long seed, int choiceSeed, ReleasedHard.Decision work,
                             Object job, int[] comparisons, String expected, String active) throws Exception {
        var row = CampaignArena.JSON.createObjectNode();
        row.put("count",count).put("seed",seed).put("choiceSeed",choiceSeed).put("command",expected).put("active",active);
        row.put("candidateCommands",comparisons[0]).put("changedMappings",comparisons[1]);
        row.set("job", CampaignArena.JSON.valueToTree(job));
        System.out.println(row);
    }

    private static GameHeader header(int count) {
        var players = IntStream.rangeClosed(1,count).mapToObj(i -> new Player(new PlayerId("p"+i),"Seat "+i)).toList();
        return new GameHeader(players,players.getFirst().getId(),GameKt.RULES_VERSION,GameKt.DATA_VERSION,1,1,1,true);
    }

    /** Compare both the stored legacy identity and the release's creation/version routing. A stored
     * market controller is also exercised after effective setup changes to an unqualified cell. */
    private static String verifyHosted(StoredGame shell, GameState state, PlayerId actor, int policySeed,
                                       int count, long seed) throws Exception {
        var legacy = ReleasedHard.model(count).version();
        var active = gate == null ? legacy : (String)controllerVersion.invoke(gate,count,state.getRules());
        boolean enabled = gate != null && (boolean)includes.invoke(gate,state);
        boolean surplus = ReleasedHard.hasSurplusPolicy() && ReleasedHard.surplusScope(count, state.getRules()) && state.getRebuiltMarkerBonus() == RebuiltMarkerBonus.EXCLUDE;
        if (enabled != active.equals(MARKET_VERSION) || !enabled && !active.equals(surplus ? ReleasedHard.SURPLUS_VERSION : legacy))
            throw new IllegalStateException("Unknown or inconsistent creation and decision routing: " + active);
        var versions = new LinkedHashSet<>(List.of(legacy,active));
        if (marketedCounts.contains(count)) versions.add(MARKET_VERSION);
        if (count == 6 && ReleasedHard.hasSurplusPolicy()) versions.add(ReleasedHard.SURPLUS_VERSION);
        for (String version : versions) {
            var bot = new AutomatedPlayer(BotDifficulty.HARD,version,policySeed);
            var projected = shell.copy(shell.getFileVersion(),shell.getId(),state.getHeader(),shell.getCredentials(),shell.getRevisions(),
                shell.getName(),Map.of(),Map.of(),Map.of(),Map.of(),Map.of(),Map.of(),Map.of(),shell.getAgreements(),shell.getMemberships(),
                shell.getCreatedAt(),shell.getInitialStatus(),shell.getBaseRevision(),shell.getPreviousArchive(),Map.of(actor,bot),
                new BotRunnerState(1,false,LEASE,Long.MAX_VALUE,List.of(),false,null,null));
            projected.rememberValidatedState$dev_aragos_aor_server(state);
            var hosted = BotAutomation.INSTANCE.work$dev_aragos_aor_server(projected,0L).getObservations().getFirst();
            var work = policies.get(count).decide(state,actor,hosted.getSeed());
            boolean useMarket = enabled && version.equals(MARKET_VERSION) && work.observation().getDecision().equals("buy-tokens");
            var expectedReplies = useMarket ? production(work) : surplus && version.equals(ReleasedHard.SURPLUS_VERSION)
                ? ReleasedHard.surplusResponses(work) : work.responses();
            var command = useMarket || surplus && version.equals(ReleasedHard.SURPLUS_VERSION)
                ? expectedReplies.getOrDefault(work.command(),work.command()) : work.command();
            if (!hosted.getPolicyVersion().equals(version) || !hosted.getSeat().equals(actor)
                || !hosted.getObservation().equals(work.observation()) || !Objects.equals(hosted.getInitiative(),work.initiative())
                || !Objects.equals(hosted.getFinish(),work.finish())
                || !Optional.ofNullable(hosted.getCommandResponses()).orElse(Map.of()).equals(expectedReplies))
                throw new IllegalStateException("Hosted packet differs for " + version + " at " + count + "/" + seed);
            emit(count,seed,hosted.getSeed(),work,hosted,checkBids(work),command,active);
        }
        return active;
    }

    /** Exercise every supported opening through the actual server's start, sealed capital/return
     * submissions and first complete token decision. Policy access stays within the actor's work. */
    private static void opening(ObjectNode input) throws Exception {
        int count = input.required("count").intValue();
        long seed = input.required("seed").longValue();
        var random = new Random(seed);
        var driver = new GameDriver(new SetupRandom() {
            public List<String> shuffle(List<String> cards) {
                var shuffled = new ArrayList<>(cards); Collections.shuffle(shuffled,random); return shuffled;
            }
            public List<DieRoll> roll(int n) {
                return IntStream.range(0,n).mapToObj(i -> new DieRoll(1+random.nextInt(6))).toList();
            }
        });
        var initial = Arrays.stream(InitialCardRule.values())
            .filter(v -> v.getCommandValue().equals(input.required("initialCard").asText())).findFirst().orElseThrow();
        var options = new RuleOptions(input.required("deckModification").booleanValue(),initial,
            input.required("immediateMasterArtDiscard").booleanValue(),
            MapRule.valueOf(input.required("map").asText().toUpperCase(Locale.ROOT)),input.required("drawThree").booleanValue());
        var game = driver.create(new UUID(0,seed).toString(),header(count),Map.of(),options,UndoPolicy.LINEAR_GAME);
        for (int step=0; step<128; step++) {
            var state = game.state();
            var prompt = state.prompts().getFirst();
            var actors = switch (prompt) {
                case Prompt.SinglePlayer p -> List.of(p.getPlayer());
                case Prompt.MultiPlayer p -> p.getBatchesActions() ? p.getPlayers() : List.of(p.getPlayers().getFirst());
                default -> throw new IllegalStateException("Server left an unresolved chance request");
            };
            if (!state.getRules().equals(options)) throw new IllegalStateException("Hosted effective rules differ");
            if (prompt instanceof Prompt.MultiPlayer p && p.getChoice().equals("buy-tokens")) {
                if (actors.size()!=count) throw new IllegalStateException("Incomplete opening sealed bid");
                String active = "";
                for (var actor : actors) {
                    int i=state.getPlayerIds().indexOf(actor);
                    active=verifyHosted(game,state,actor,(int)(seed ^ seed>>>32) ^ (step*65537+i*8191),count,seed);
                }
                input.put("activeVersion",active);
                System.out.println(CampaignArena.JSON.writeValueAsString(Map.of("opening",input)));
                return;
            }
            var choices = new LinkedHashMap<PlayerId,String>();
            for (var actor : actors) {
                int i = state.getPlayerIds().indexOf(actor);
                choices.put(actor, policies.get(count).decide(state,actor,(int)(seed ^ seed>>>32) ^ (step*65537+i*8191)).command());
            }
            for (var choice : choices.entrySet()) game=driver.submit(game,choice.getKey(),choice.getValue());
        }
        throw new IllegalStateException("Opening did not reach the first token decision");
    }

    private static AgreementSession agreementSession(int count, long seed) {
        return new AgreementSession(new AgreementSession.Observer() {
            void emit(String kind, BotAgreementSeat work, Object expected) {
                var row = CampaignArena.JSON.createObjectNode();
                row.put("kind", kind).put("count", count).put("seed", seed);
                row.set("work", CampaignArena.JSON.valueToTree(work));
                row.set("expected", CampaignArena.JSON.valueToTree(expected));
                System.out.println(row);
            }

            public void onNegotiation(BotAgreementSeat work, AgreementRequest chosen) {
                emit("negotiation", work, chosen == null ? null : CampaignArena.terms(chosen));
            }

            public void onPromisedPlay(BotAgreementSeat work, String command) {
                emit("promised", work, command);
            }
        });
    }

    private static GameState apply(GameState before, String line, AgreementSession agreements) {
        var entry = TextCodec.INSTANCE.parse(line);
        var after = before.step(entry);
        if (entry instanceof Entry.Action action) agreements.record(before, action, after);
        return after;
    }

    private static void replay(ObjectNode record) throws Exception {
        int count = record.required("count").intValue();
        long seed = record.required("seed").longValue();
        var header = header(count);
        var players = header.getPlayers();
        var state = TextCodecKt.replay(header,List.of());
        var shell = new GameDriver().create(new UUID(0,seed).toString(),header,Map.of(),new RuleOptions(),UndoPolicy.LINEAR_GAME);
        var entries = record.required("replay").elements();
        var agreements = agreementSession(count, seed);
        var digest = MessageDigest.getInstance("SHA-256");
        int checked = 0;
        for (var batch : record.required("batches")) {
            while (!digest(digest).equals(batch.required("preDigest").asText())) {
                String line = entries.next().asText();
                state = apply(state, line, agreements);
                digest.update((line+"\n").getBytes(StandardCharsets.UTF_8));
            }
            int step = batch.required("step").intValue();
            agreements.prepare(state, step);
            if (!agreements.getDiscussionDigest().equals(batch.required("discussionDigest").asText()))
                throw new IllegalStateException("Public discussion diverged on replay at step " + step);
            for (var move : batch.required("moves")) {
                int i = move.required("seat").intValue();
                var actor = players.get(i).getId();
                var promised = agreements.promisedPlay(actor);
                if (!Objects.equals(promised, move.path("promised").textValue())
                    || promised != null && !promised.equals(move.required("selected").asText()))
                    throw new IllegalStateException("Promised card play differs at step " + step);
                int choiceSeed = (int)(seed ^ seed >>> 32) ^ (step * 65537 + i * 8191);
                var research = policies.get(count).decide(state,actor,choiceSeed);
                if (!research.command().equals(move.required("hard").asText()))
                    throw new IllegalStateException("Frozen-arena baseline differs on replay");
                verifyHosted(shell,state,actor,choiceSeed,count,seed);
                checked++;
            }
        }
        while (entries.hasNext()) {
            String line = entries.next().asText();
            state = apply(state, line, agreements);
            digest.update((line+"\n").getBytes(StandardCharsets.UTF_8));
        }
        if (state.getStage()!=Stage.FINISHED || !digest(digest).equals(record.required("commandDigest").asText())
            || checked != record.required("steps").intValue()) throw new IllegalStateException("Incomplete trace replay");
        if (!agreements.getDiscussionDigest().equals(record.required("discussionDigest").asText())
            || !record.required("agreementCounts").equals(CampaignArena.JSON.valueToTree(agreements.getCounts())))
            throw new IllegalStateException("Terminal negotiation evidence differs on replay");
        var physicalCards = new ArrayList<String>(state.getDeck());
        physicalCards.addAll(state.getDeckHistory().getDiscarded());
        physicalCards.addAll(state.getDeckHistory().getRemoved());
        for (var p : players) {
            var id = p.getId(); var owner = state.playerState(id);
            if (owner.getStockTokens() + owner.getPoolTokens() + state.getBoard().tokenCount(id) != 36)
                throw new IllegalStateException("Terminal physical tokens differ for " + id);
            owner.getHand().forEach(c -> physicalCards.add(c.getDefinition().getId()));
        }
        for (var epoch : Epoch.values()) if (epoch.ordinal() > state.getCurrentEpoch().ordinal())
            physicalCards.addAll(state.getRules().cardsForEpoch(epoch));
        if (physicalCards.size()!=64 || new HashSet<>(physicalCards).size()!=64)
            throw new IllegalStateException("Terminal card inventory differs: " + physicalCards);
        System.out.println(CampaignArena.JSON.writeValueAsString(Map.of("terminal",seed,"count",count,"checked",checked,
            "digest",digest(digest),"cards",physicalCards.size(),"piecesPerSeat",36)));
    }

    private static String digest(MessageDigest input) throws Exception {
        return HexFormat.of().formatHex(((MessageDigest)input.clone()).digest());
    }
}
