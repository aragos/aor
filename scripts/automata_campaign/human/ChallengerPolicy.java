import java.util.function.BiFunction;

/** A stateless seat policy. Return the baseline command or select another offered action. */
public interface ChallengerPolicy extends BiFunction<ReleasedHard.Decision, String, String> {}
