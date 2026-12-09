import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import dev.aragos.aor.*;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.*;
import java.util.stream.IntStream;

/** Offline four-seat referee. Each input line produces exactly one terminal-game receipt. */
public final class FourPlayerArena {
    private static final ObjectMapper JSON = JsonKt.getJson();
    private static final List<Player> PLAYERS = IntStream.rangeClosed(1, 4)
        .mapToObj(i -> new Player(new PlayerId("p" + i), "Seat " + i)).toList();
    private static final GameHeader HEADER = new GameHeader(PLAYERS, PLAYERS.getFirst().getId(),
        GameKt.RULES_VERSION, GameKt.DATA_VERSION, 1, 1, 1);
    private final ReleasedHard policy;

    public FourPlayerArena(ReleasedHard policy) { this.policy = policy; }

    /** The history digest covers UTF-8 canonical actions and actual chance entries, LF-terminated. */
    private static final class History {
        final boolean trace;
        final MessageDigest digest;
        final List<String> entries = new ArrayList<>();
        GameState state = TextCodecKt.replay(HEADER, List.of());

        History(boolean trace) throws Exception {
            this.trace = trace;
            this.digest = MessageDigest.getInstance("SHA-256");
        }

        void apply(Entry entry) {
            state = state.step(entry);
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
        var seedNode = request.required("seed");
        var seatNode = request.required("seat");
        if (!seedNode.isIntegralNumber() || !seedNode.canConvertToLong() || !seatNode.isInt())
            throw new IllegalArgumentException("A game requires an integer seed and seat.");
        long seed = seedNode.longValue();
        int focal = seatNode.intValue();
        if (focal < 0 || focal >= 4) throw new IllegalArgumentException("seat must be 0..3");
        String configuration = request.required("configuration").asText();
        boolean bids = flag(request, "bids");
        boolean follow = flag(request, "follow");
        boolean drawThree = flag(request, "drawThree");
        String roster = request.path("roster").asText("released");
        boolean trace = request.path("trace").asBoolean(false);
        MapRule map = MapRule.valueOf(request.required("map").asText().toUpperCase(Locale.ROOT));
        var options = new RuleOptions(false, InitialCardRule.ANY, false, map, drawThree);
        var plans = new FourPlayerPlan[4];
        for (int i = 0; i < plans.length; i++) {
            boolean rivalAdopts = switch (roster) {
                case "released", "proxy" -> false;
                case "mixed" -> i == (focal + 1) % 4;
                case "adopting" -> true;
                default -> throw new IllegalArgumentException("Unknown roster " + roster);
            };
            if (i == focal || rivalAdopts) {
                plans[i] = new FourPlayerPlan(configuration, i != focal || bids, i != focal || follow);
            }
        }
        var random = new Random(seed);
        var history = new History(trace);
        for (var option : options.configurationCommands()) history.apply(new Entry.Action(HEADER.getCreatorId(), option));
        history.apply(TextCodec.INSTANCE.parseAction("start", history.state, HEADER.getCreatorId()));
        history.resolve(random);

        var opportunities = new TreeMap<String,Integer>();
        var overrides = new TreeMap<String,Integer>();
        var changes = new TreeMap<String,Integer>();
        var batches = new ArrayList<Map<String,Object>>();
        int step = 0;
        while (history.state.getStage() != Stage.FINISHED) {
            if (step >= 12000) throw new IllegalStateException("Game failed to finish within 12000 decisions");
            GameState state = history.state;
            var prompt = state.prompts().getFirst();
            List<PlayerId> actors = switch (prompt) {
                case Prompt.SinglePlayer p -> List.of(p.getPlayer());
                case Prompt.MultiPlayer p -> p.getPlayers();
                default -> throw new IllegalStateException("Encountered unresolved authority prompt");
            };
            var actions = new ArrayList<Entry.Action>();
            var moves = new ArrayList<Map<String,Object>>();
            String decision = null;
            for (var actor : actors) {
                int seat = state.getPlayerIds().indexOf(actor);
                int choiceSeed = (int)(seed ^ seed >>> 32) ^ (step * 65537 + seat * 8191);
                var work = policy.decide(state, actor, choiceSeed);
                decision = work.observation().getDecision();
                String hard = work.command();
                String chosen = hard;
                if (plans[seat] != null) {
                    chosen = plans[seat].choose(work.view(), work.observation(), hard);
                } else if (roster.equals("proxy") && seat == (focal + 1) % 4) {
                    chosen = HumanStyleRival.choose(work.view(), work.observation(), hard, seat);
                }
                // Verify canonical commands against the same pre-batch state for all sealed actors.
                var action = TextCodec.INSTANCE.parseAction(chosen, state, actor);
                if (!action.getCommand().toText().equals(chosen))
                    throw new IllegalStateException("Policy returned a noncanonical command: " + chosen);
                actions.add(action);
                if (seat == focal) {
                    opportunities.merge(decision, 1, Integer::sum);
                    if (!chosen.equals(hard)) {
                        overrides.merge(decision, 1, Integer::sum);
                        changes.merge(decision + ":" + verb(hard) + "->" + verb(chosen), 1, Integer::sum);
                    }
                }
                if (trace) {
                    moves.add(Map.of("seat",seat,"hard",hard,"selected",chosen,"targets",
                        plans[seat] == null ? List.of() : List.copyOf(plans[seat].plannedDestinations())));
                }
            }
            if (trace) {
                var batch = new LinkedHashMap<String,Object>();
                batch.put("step", step);
                batch.put("turn", state.getTurnNumber());
                batch.put("decision", decision);
                batch.put("preDigest", history.prefix());
                batch.put("moves", moves);
                batches.add(batch);
            }
            for (var action : actions) history.apply(action);
            step += actions.size();
            history.resolve(random);
        }

        var scores = ScoreView.Companion.from(history.state);
        var winners = IntStream.range(0, 4).filter(i -> scores.get(i).getWinner()).boxed().toList();
        var score = scores.get(focal).getTotal();
        var opponent = scores.stream().filter(s -> !s.getPlayer().equals(PLAYERS.get(focal).getId()))
            .map(ScoreView::getTotal).filter(Objects::nonNull).max(Integer::compareTo);
        var result = new LinkedHashMap<String,Object>();
        result.put("seed", seed);
        result.put("seat", focal);
        result.put("map", map.getCommandValue());
        result.put("drawThree", drawThree);
        result.put("configuration",configuration);
        result.put("bids", bids);
        result.put("follow", follow);
        result.put("roster", roster);
        result.put("winShare", winners.contains(focal) ? 1.0 / winners.size() : 0.0);
        result.put("score", score);
        result.put("scores", scores.stream().map(ScoreView::getTotal).toList());
        result.put("winners", winners);
        result.put("margin", score != null && opponent.isPresent() ? score - opponent.get() : null);
        result.put("steps", step);
        result.put("turns", history.state.getTurnNumber());
        result.put("opportunities", opportunities);
        result.put("overrides", overrides);
        result.put("actionChanges", changes);
        result.put("planMetrics", plans[focal].metrics());
        result.put("commandDigest", history.prefix());
        if (trace) {
            if (!TextCodecKt.replay(HEADER,history.entries).equals(history.state))
                throw new IllegalStateException("Canonical replay did not reproduce the terminal state");
            result.put("trace", batches);
            result.put("replay", history.entries);
            result.put("replayVerified", true);
        }
        return result;
    }

    private static String verb(String command) {
        int space = command.indexOf(' ');
        return space < 0 ? command : command.substring(0, space);
    }

    public static void main(String[] args) throws Exception {
        var arena = new FourPlayerArena(new ReleasedHard(Path.of(args[0])));
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null;) {
            System.out.println(JSON.writeValueAsString(arena.play(JSON.readTree(line))));
        }
    }
}
