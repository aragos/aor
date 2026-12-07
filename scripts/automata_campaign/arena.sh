#!/usr/bin/env bash
set -euo pipefail
source_dir="$(cd "$(dirname "$0")" && pwd)"
checkout="$(cd "$source_dir/../.." && pwd)"
target_dir="${AOR_ARENA_CLASSES:-$checkout/build/automata-campaign/classes}"
libs="${AOR_SERVER_LIB:-$checkout/server/build/install/server/lib}"
if [[ "${1:-}" != classpath && ! -f "$libs/ai-jvm.jar" ]]; then
    echo "Install the server with ./gradlew :server:installDist or set AOR_SERVER_LIB to a pinned distribution." >&2
    exit 2
fi
jdk="${AOR_JDK:-${JAVA_HOME:-}}"
if [[ -z "$jdk" ]]; then
    for candidate in "$HOME"/.gradle/jdks/*21*/zulu*/Contents/Home; do
        if [[ -x "$candidate/bin/java" ]]; then jdk="$candidate"; break; fi
    done
fi
case "${1:-}" in
    build)
        mkdir -p "$target_dir"
        "${jdk:+$jdk/bin/}javac" -proc:none --release 21 -cp "$libs/*" -d "$target_dir" "$source_dir"/arena/*.java
        ;;
    run|inventory)
        parameter="$checkout/web/public/assets/automata"
        if [[ "$1" == inventory ]]; then parameter=inventory; fi
        exec "${jdk:+$jdk/bin/}java" -Xms64m -Xmx640m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC \
            -cp "$target_dir:$libs/*" CampaignArena "$parameter"
        ;;
    classpath) echo "$target_dir:$libs/*" ;;
    *) echo 'Expected build, run, inventory or classpath' >&2; exit 2 ;;
esac
