import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import dev.aragos.aor.Entry;
import dev.aragos.aor.GameHeader;
import dev.aragos.aor.GameState;
import dev.aragos.aor.Player;
import dev.aragos.aor.PlayerId;
import dev.aragos.aor.TextCodec;
import dev.aragos.aor.ai.BotCandidate;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.BiFunction;

/** Full games and one-decision continuations share the shipped arena's referee and Hard routing. */
public final class HumanArena {
    private final Path assets;
    private final ReleasedHard released;
    private final CampaignArena standard;
    private final BufferedReader input = new BufferedReader(new InputStreamReader(System.in));

    HumanArena(Path assets) throws Exception {
        this.assets = assets;
        released = new ReleasedHard(4, assets);
        standard = new CampaignArena(4, assets);
    }

    private static GameHeader header(JsonNode node) {
        var players = new ArrayList<Player>();
        node.required("players").forEach(p -> players.add(new Player(
                new PlayerId(p.required("id").asText()), p.required("name").asText())));
        return new GameHeader(players, new PlayerId(node.required("creatorId").asText()),
                node.required("rulesVersion").asText(), node.required("dataVersion").asText(),
                node.path("drawRenaissanceFromTurn").asInt(1), optionalTurn(node, "darkCaravanFromTurn"),
                optionalTurn(node, "automaticChaosOrderFromTurn"), node.path("parallelOpeningReturns").asBoolean(false));
    }

    private static Integer optionalTurn(JsonNode header, String key) {
        return header.hasNonNull(key) ? header.get(key).intValue() : null;
    }

    private static Map<String, Object> terminal(Map<String, Object> result) {
        if (!"FINISHED".equals(result.get("stage")) || !Boolean.TRUE.equals(result.get("physicalInventoryVerified")))
            throw new IllegalStateException("A receipt requires a verified terminal game");
        var summary = new LinkedHashMap<String, Object>();
        for (var key : List.of("initialDealDigest", "winShare", "scores", "commandDigest", "discussionDigest",
                "turns", "policyVersion", "capitalOrder", "firstTurnOrder")) summary.put(key, result.get(key));
        return summary;
    }

    /** Built-ins stay frozen across series. New mechanisms are independent classes in the study. */
    private record Policy(String name, BiFunction<ReleasedHard.Decision, String, String> rule) {
        static Policy load(String name) throws ReflectiveOperationException {
            if (name.startsWith("Challenger")) {
                var type = Class.forName(name).asSubclass(ChallengerPolicy.class);
                return new Policy(name, type.getConstructor().newInstance());
            }
            return new Policy(name, HumanStrategy.valueOf(name)::choose);
        }

        String choose(ReleasedHard.Decision work, String hard) {
            String command = rule.apply(work, hard);
            if (!command.equals(hard) && work.observation().getCandidates().stream()
                    .noneMatch(choice -> choice.getCommand().equals(command)))
                throw new IllegalStateException("A challenger must select an offered command");
            return command;
        }
    }

    private static Map<String, Object> pair(CampaignArena arena, ObjectNode params,
            Policy candidate, Policy rival) throws Exception {
        int focal = params.required("seat").intValue();
        var first = new LinkedHashMap<String, Object>();
        var arms = new LinkedHashMap<String, Object>();
        for (boolean challenge : List.of(false, true)) {
            var result = arena.play(params, (seat, work, hard) -> {
                String selected = seat == focal ? (challenge ? candidate.choose(work, hard) : hard)
                        : rival.choose(work, hard);
                if (seat == focal && !selected.equals(hard) && first.isEmpty()) {
                    first.put("hard", hard);
                    first.put("selected", selected);
                    first.put("turn", work.view().getTurnNumber());
                }
                return selected;
            });
            arms.put(challenge ? "candidate" : "control", terminal(result));
        }
        arms.put("first", first);
        return arms;
    }

    private record Position(int cursor, int seat, String recorded, String hard, String candidate,
                            boolean human) {}

    // Choose the first disagreement at a human seat, falling back to a bot seat in that game.
    // The historical move is used to evaluate the choices only after the policy has returned.
    private Map<String, Object> replay(JsonNode request, ObjectNode params, Policy candidate) throws Exception {
        var log = request.required("log");
        var header = header(log.required("header"));
        var arena = new CampaignArena(header, assets);
        var lines = new ArrayList<String>();
        log.required("entries").forEach(line -> lines.add(line.asText()));
        GameState state = arena.replayStart();
        var humans = new HashSet<String>();
        log.required("humans").forEach(id -> humans.add(id.textValue()));
        int humanChanged = 0, agreedBefore = 0, agreedAfter = 0, changed = 0;
        Position example = null;
        for (int cursor = 0; cursor < lines.size(); cursor++) {
            var entry = TextCodec.INSTANCE.parse(lines.get(cursor));
            if (entry instanceof Entry.Action action && relevant(candidate, action.getCommand().toText(), state)) {
                int seat = state.getPlayerIds().indexOf(action.getActor());
                var work = released.decide(state, action.getActor(), cursor);
                String hard = work.command();
                if (work.observation().getDecision().equals("buy-tokens") && request.required("market").asBoolean())
                    hard = new FourPlayerPlan("bold", true, false).choose(work.view(), work.observation(), hard);
                String alternative = candidate.choose(work, hard);
                if (!alternative.equals(hard)) {
                    changed++;
                    String recorded = action.getCommand().toText();
                    boolean human = humans.contains(action.getActor().getValue());
                    if (human) {
                        humanChanged++;
                        if (recorded.equals(hard)) agreedBefore++;
                        if (recorded.equals(alternative)) agreedAfter++;
                    }
                    if (example == null || (human && !example.human()))
                        example = new Position(cursor, seat, recorded, hard, alternative, human);
                }
            }
            state = state.step(entry);
        }
        var result = new LinkedHashMap<String, Object>();
        result.put("changed", changed);
        result.put("humanChanged", humanChanged);
        result.put("humanMatchesHard", agreedBefore);
        result.put("humanMatchesCandidate", agreedAfter);
        if (example == null) return result;
        var position = example;
        result.put("position", position);
        params.put("seat", position.seat());
        var continuations = new LinkedHashMap<String, Object>();
        for (var command : List.of(position.hard(), position.candidate(), position.recorded())) {
            if (continuations.containsKey(command)) continue;
            var prefix = new ArrayList<>(lines.subList(0, position.cursor()));
            var actor = ((Entry.Action) TextCodec.INSTANCE.parse(lines.get(position.cursor()))).getActor();
            prefix.add(actor.getValue() + ": " + command);
            var game = arena.play(params, null, prefix);
            continuations.put(command, terminal(game));
        }
        result.put("continuations", continuations);
        return result;
    }

    private static boolean relevant(Policy policy, String command, GameState state) {
        if (policy.name().startsWith("Challenger")) return !command.startsWith("set-option ") && !command.equals("start");
        return switch (HumanStrategy.valueOf(policy.name())) {
            case CAPITAL -> command.startsWith("bid-capital ") || command.startsWith("choose-capital ");
            case OPENING_ORDER -> Integer.valueOf(1).equals(state.getTurnNumber()) && command.startsWith("buy-tokens ");
            case BLACK_DEATH, LEADER -> state.getStage() == dev.aragos.aor.Stage.PLAY_CARDS;
            case COMMODITY -> state.getStage() == dev.aragos.aor.Stage.PLAY_CARDS ||
                    state.getStage() == dev.aragos.aor.Stage.EXPANSION;
            case HARD -> false;
        };
    }

    private String humanChoice(ReleasedHard.Decision work) {
        try {
            var commands = work.observation().getCandidates().stream().map(BotCandidate::getCommand).toList();
            System.out.println(CampaignArena.JSON.writeValueAsString(Map.of(
                    "view", work.view(), "choices", commands)));
            String line = input.readLine();
            if (line == null || !commands.contains(line)) throw new IllegalArgumentException("Select an offered action");
            return line;
        } catch (java.io.IOException error) {
            throw new IllegalStateException("Human console disconnected", error);
        }
    }

    private Object run(JsonNode req) throws Exception {
        var params = (ObjectNode) ResearchPair.parameters(req);
        params.put("trace", false);
        var strategy = Policy.load(req.required("strategy").asText());
        return switch (req.required("mode").asText()) {
            case "replay" -> replay(req, params, strategy);
            case "pair" -> pair(standard, params, strategy, Policy.load(req.required("rival").asText()));
            case "human" -> terminal(standard.play(params, (seat, work, hard) ->
                    seat == params.required("seat").asInt() ? humanChoice(work) : strategy.choose(work, hard)));
            default -> throw new IllegalArgumentException("Unknown campaign game mode");
        };
    }

    public static void main(String[] args) throws Exception {
        var runner = new HumanArena(Path.of(args[0]));
        for (String line; (line = runner.input.readLine()) != null;)
            System.out.println(CampaignArena.JSON.writeValueAsString(runner.run(CampaignArena.JSON.readTree(line))));
    }
}
