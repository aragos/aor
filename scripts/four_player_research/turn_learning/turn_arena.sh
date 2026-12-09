#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
base="$(cd "$here/.." && pwd)"
checkout="$(cd "$base/../.." && pwd)"
build="${AOR_TURN_BUILD:-$checkout/.aor-training/turn-learning-build}"
libs="${AOR_SERVER_LIB:-$checkout/../../../.worktrees/release-qualified-automata/server/build/install/server/lib}"
if [[ ! -f "$libs/ai-jvm.jar" ]]; then
    echo 'Set AOR_SERVER_LIB to the released four-player core/AI/server distribution.' >&2
    exit 1
fi
jdk="${AOR_JDK:-${JAVA_HOME:-}}"
if [[ -z "$jdk" ]]; then
    for candidate in "$HOME"/.gradle/jdks/*21*/zulu*/Contents/Home; do
        if [[ -x "$candidate/bin/java" ]]; then jdk="$candidate"; break; fi
    done
fi
case "${1:-}" in
    build)
        mkdir -p "$build/classes"
        python3 "$here/derive_turn_arena.py" "$build/TurnArena.java"
        "${jdk:+$jdk/bin/}javac" --release 21 -cp "$libs/*" -d "$build/classes" \
            "$base/ReleasedHard.java" "$base/FourPlayerPlan.java" "$base/HumanStyleRival.java" \
            "$here/TurnPolicy.java" "$build/TurnArena.java"
        ;;
    run)
        exec "${jdk:+$jdk/bin/}java" -Xms64m -Xmx640m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC \
            -cp "$build/classes:$libs/*" TurnArena \
            "$checkout/web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
        ;;
    *) echo 'Expected build or run' >&2; exit 2 ;;
esac
