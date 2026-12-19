# Offline purchase worker benchmark

Use the purchase study checkout, installed server libraries, production Kotlin/JS, and the
[verified openings](../baseline.py). Set `AOR_JDK` to a JDK 21 home and `MODEL` to the pilot's
frozen `model.json`. Node 26 must resolve Playwright. Use installed Chrome or set `CHROME_BIN`. Set `NODE_PATH`
to its `node_modules` directory if necessary. From the repository root run

```sh
set -eu
arena=scripts/automata_campaign/arena.sh
src=scripts/automata_campaign/purchase/browser
out=build/purchase-browser
export AOR_ARENA_CLASSES="$PWD/$out/classes"
"$arena" build
classpath=$("$arena" classpath)
"$AOR_JDK/bin/javac" -proc:none --release 21 -cp "$classpath" -d "$AOR_ARENA_CLASSES" "$src/PurchaseFixtures.java"
"$AOR_JDK/bin/java" -Xmx640m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC -cp "$classpath" \
  PurchaseFixtures "$MODEL" build/purchase-baseline/public-parity.json > "$out/fixtures.jsonl"
node "$src/benchmark.mjs" "$MODEL" "$out/fixtures.jsonl" > "$out/report.json"
```

Four warm-up deals precede one synthetic game per four-player setup. The focal seat rotates.
Seeds span `0x425257000000` through `0x42525700003f`. Each game follows released Hard. The
referee samples every eligible purchase decision by that seat. A dedicated Chromium worker runs
the production Hard selector and independently scores each precomputed set of alternatives.
Every returned Hard, fast, plan and combined command must match the Java reference. The browser
receives only the projected inputs for each call. Playwright intercepts requests in memory.

Read the report as nearest-rank percentiles across decisions, with four separate measurements.

- JVM projection milliseconds cover either root features or the full tree including plan previews.
  Both start from an already projected Hard decision. Fast runs first, so caches may favor the tree.
- `bytes` estimates the UTF-8 JSON input per worker message. Both expanded modes use the same tree.
  `echoMs` measures structured cloning and scheduling with an acknowledgement.
- `computeMs` includes serializing the observation, the production Hard selector and the additional
  scorer. `roundTripMs` also includes dispatch and the reply. Short calls can round to zero.
- `scoreUs` isolates the additional scorer, averaged over 64 repetitions per input in a separate
  call. Plan sums precomputed economic values. Combined uses the learned pass-relative increments.

These samples exclude cold startup, HTTP, persistence, UI, chained decisions and mobile hardware.
They measure neither live play latency nor strength. The JVM does all feature construction and
search expansion. Any move of that work to a browser requires separate measurement.
