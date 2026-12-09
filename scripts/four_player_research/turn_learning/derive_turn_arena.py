"""Apply the turn-level overlay to an exact, externally frozen baseline."""
from hashlib import sha256
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
source = (here.parent / "FourPlayerArena.java").read_bytes()
expected = "f898ebeb97f04ac50e067bcdc8e8919f8d3f5802d50080669d274919b460bbe0"
if sha256(source).hexdigest() != expected:
    raise SystemExit("The frozen four-player arena changed; review its turn overlay.")
text = source.decode().replace("FourPlayerArena", "TurnArena")


def substitute(old, new):
    global text
    if text.count(old) != 1:
        raise SystemExit("The frozen arena hook is missing or ambiguous")
    text = text.replace(old, new)


substitute("var plans = new FourPlayerPlan[4];",
           "var plans = new FourPlayerPlan[4];\n        var turns = new TurnPolicy(request, configuration, bids, follow);")
substitute("if (i == focal || rivalAdopts) {", "if (i != focal && rivalAdopts) {")
substitute("if (plans[seat] != null) {", """if (seat == focal) {
                    if (decision.equals("buy-tokens")) {
                        turns.begin(work.view(), work.observation(), hard);
                        if (turns.isObservedBid()) turns.recordPrefix(history.prefix());
                    }
                    chosen = turns.choose(work.view(), work.observation(), hard);
                } else if (plans[seat] != null) {""")
substitute("plans[seat] == null ? List.of() : List.copyOf(plans[seat].plannedDestinations())",
           "seat == focal ? turns.destinations() : plans[seat] == null ? List.of() : List.copyOf(plans[seat].plannedDestinations())")
substitute('result.put("planMetrics", plans[focal].metrics());','turns.writeReceipt(result);')
Path(sys.argv[1]).write_text(text)
