"""Audit both fresh finish-planner matches and pin the local preview package."""

import argparse
from pathlib import Path
import shutil

from capital_geography_preview_export import canonical, check, digest, worlds
from initiative_campaign import interval, read, sha
from weighted_opening_campaign import selection_context


BASE = "09fffe9479450b5e9b2bd9cd741f09fb1da79acf820d5e2f5b5907d64514b0e8"
CASES = ("mixed", "known-16")
WORLDS = 1024


def planner_definition(path):
    return path.read_text().split("/** An exact same-phase", 1)[1].split(
        "/** Let the usual policy", 1)[0].rstrip()


def export(lab, previous, prior, output, training_source):
    proof = read(lab / "result.json")
    check(proof["passed"] and proof["selected"] in ("margin-0", "margin-100", "margin-250"),
          "Only the prospectively selected, freshly qualified finish plan may be exported.")
    base = prior / "manifest.json"
    check(sha(base) == BASE, "The finish planner must extend the exact current preview.")
    solver = Path("server/src/main/kotlin/dev/aragos/aor/FinalAdvancePlan.kt")
    check(planner_definition(solver) == planner_definition(training_source),
          "The preview must use the same complete planner logic tested in offline games.")
    for jar in ("core-jvm.jar", "ai-jvm.jar"):
        check(sha(prior.parent / "runtime/lib" / jar) == sha(lab / "lib" / jar),
              "The reference preview's engine and model inference bytes must match the study.")
    anchor = read(previous / "automata-weighted-opening-with-pressure-20261119/plan.json")
    latest = previous / "automata-capital-evolved-targeting-20261119/result.json"
    target = read(latest)
    frozen = read(lab / "plan.json")
    check(frozen["referenceSha256"] == sha(latest) and frozen["fresh"] == WORLDS,
          "The original finishing study must start from the qualified retargeting setting.")
    selection = proof["selected"]
    spec = frozen["policies"][selection]
    native = sha(lab / "lib/training.jar")
    bank_union, comparisons = set(), {}
    for case in CASES:
        stage = lab / f"final-advance-fresh-{case}"
        method = stage / "method.json"
        declared = read(method)
        style, setting, _ = selection_context(anchor, case, WORLDS, True)
        bank = declared["banks"][style]
        arms = ("control", selection)
        check(len(bank) == len(set(bank)) == WORLDS and bank_union.isdisjoint(bank),
              "The two finishing matchups must have complete disjoint world banks.")
        bank_union.update(bank)
        check(declared["configs"] == {selection: anchor["baseline"]} and
              declared["baseline"] == anchor["baseline"] and
              declared["leadingRivalRetargetingVariants"] == dict.fromkeys(arms, target["configuration"]) and
              declared["initiativeLineup"] == setting["lineup"] and
              declared["finalAdvanceVariants"] == {selection: spec} and
              declared["secondCapitalGeographyVariants"] == list(arms) and
              declared["runtime"]["training.jar"] == native,
              "The finishing decision must be the only intervention in each frozen match.")
        reference, before = worlds(stage, "control", bank, style, sha(method),
                                   "second-capital-geography-1", WORLDS)
        planned, after = worlds(stage, selection, bank, style, sha(method),
                                "second-capital-geography-1", WORLDS)
        values = []
        for index, seed in enumerate(bank):
            a, b = reference[index], planned[index]
            check(a["seed"] == b["seed"] == seed and a["seat"] == b["seat"] and
                  a["diagnostics"]["CANDIDATE"]["openingBid"] ==
                  b["diagnostics"]["CANDIDATE"]["openingBid"],
                  "An endgame plan must retain every matched setup and sealed opening.")
            seat = a["seat"]
            values.append({"seed": seed, "control": a["roles"]["CANDIDATE"]["wins"][seat],
                           "candidate": b["roles"]["CANDIDATE"]["wins"][seat]})
        effect = interval([row["candidate"] - row["control"] for row in values])
        check(effect == proof["outcomes"][case]["winEffect"],
              "Independent audit must reproduce each reported paired winner effect.")
        comparisons[case] = {"worlds": values, "evidenceSha256": digest(before | after)}
    output.mkdir()
    shutil.copytree(prior, output / "evolved-preview")
    certificate = output / "qualification.json"
    certificate.write_bytes(canonical({
        "kind": "final-advance-qualification-1", "basePreviewSha256": BASE,
        "solverSha256": sha(solver), "nativeJarSha256": native, "margin": spec["margin"],
        "comparisons": comparisons,
    }))
    manifest = output / "manifest.json"
    manifest.write_bytes(canonical({
        "kind": "coordinated-final-advance-preview-1", "schemaVersion": 1,
        "basePreview": {"path": "evolved-preview/manifest.json", "sha256": BASE},
        "qualification": {"path": "qualification.json", "sha256": sha(certificate)},
    }))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("lab", "previous", "prior", "output", "training-source"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    print(export(args.lab.resolve(), args.previous.resolve(), args.prior.resolve(),
                 args.output.resolve(), args.training_source.resolve()))
