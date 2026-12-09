#!/usr/bin/env bash
set -euo pipefail
worker_dir="$(cd "$(dirname "$0")" && pwd)"
checkout="$(cd "$worker_dir/../.." && pwd)"
target_dir="${AOR_ARENA_CLASSES:-$checkout/.aor-training/four-player-classes}"
libs="${AOR_SERVER_LIB:-$checkout/server/build/install/server/lib}"
if [[ ! -f "$libs/ai-jvm.jar" && -z "${AOR_SERVER_LIB:-}" ]]; then
    libs="$checkout/../agent-strategy-lab/server/build/install/server/lib"
fi
jdk="${AOR_JDK:-${JAVA_HOME:-}}"
if [[ -z "$jdk" ]]; then
    for candidate in "$HOME"/.gradle/jdks/*21*/zulu*/Contents/Home; do
        if [[ -x "$candidate/bin/java" ]]; then jdk="$candidate"; break; fi
    done
fi
java="${jdk:+$jdk/bin/}java"
javac="${jdk:+$jdk/bin/}javac"
case "${1:-}" in
    build)
        mkdir -p "$target_dir"
        "$javac" --release 21 -cp "$libs/*" -d "$target_dir" "$worker_dir/ReleasedHard.java" \
            "$worker_dir/FourPlayerPlan.java" "$worker_dir/HumanStyleRival.java" "$worker_dir/FourPlayerArena.java"
        ;;
    run)
        exec "$java" -Xms64m -Xmx640m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC \
            -cp "$target_dir:$libs/*" FourPlayerArena \
            "$checkout/web/public/assets/automata/aor-hard-2026-11-30-1/four-player-model.json"
        ;;
    *) echo 'Expected build or run' >&2; exit 2 ;;
esac
