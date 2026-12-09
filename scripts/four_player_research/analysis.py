"""Paired, setup-stratified statistics for the four-player factorial experiment."""
import json
import math
from collections import Counter, defaultdict
from itertools import groupby
from statistics import NormalDist, fmean

ARMS = ("00", "10", "01", "11")
COMPARISONS = ("10-00", "01-00", "11-00")
CONTRASTS = {
    "10-00": (-1, 1, 0, 0), "01-00": (-1, 0, 1, 0), "11-00": (-1, 0, 0, 1),
    "bid_main": (-0.5, 0.5, -0.5, 0.5), "follow_main": (-0.5, -0.5, 0.5, 0.5),
    "interaction": (1, -1, -1, 1), "11-10": (0, -1, 0, 1), "11-01": (0, 0, -1, 1),
}
Z95 = NormalDist().inv_cdf(0.975)
Z_FAMILY = NormalDist().inv_cdf(1 - 0.05 / 3)


def read_deals(db, stage, config, roster):
    rows = db.execute("""SELECT idx, arm, result FROM results
        WHERE stage=? AND config=? AND roster=? ORDER BY idx, arm""", (stage, config, roster))
    for idx, entries in groupby(rows, key=lambda row: row[0]):
        arms = {arm: json.loads(raw) for _, arm, raw in entries}
        if set(arms) == set(ARMS):
            yield idx, [arms[a] for a in ARMS]


def summarize(deals):
    """One observation per independent deal. All 16 setup cells have equal design weight."""
    cell_n = Counter()
    cell_terms = defaultdict(Counter)
    cell_squares = defaultdict(Counter)
    metrics = {key: defaultdict(Counter) for key in
               ("opportunities", "actionChanges", "overrides", "planMetrics")}
    profile_changes = Counter()
    for idx, games in deals:
        cell = idx % 16
        cell_n[cell] += 1
        values = [g["winShare"] for g in games]
        for arm, g in zip(ARMS, games):
            cell_terms[cell][arm] += g["winShare"]
            for key, by_arm in metrics.items():
                by_arm[arm].update({k: v for k,v in g.get(key, {}).items()
                                    if isinstance(v, (int,float))})
            if g.get("commandDigest") != games[0].get("commandDigest"):
                profile_changes[arm] += 1
        for name, weights in CONTRASTS.items():
            value = sum(w*v for w,v in zip(weights,values))
            cell_terms[cell][name] += value
            cell_squares[cell][name] += value**2
    if not cell_n:
        return {"pairs": 0}
    stats = {"pairs": sum(cell_n.values()), "strata": len(cell_n), "countsBySetupCell": cell_n,
             "endpoint": "focal seat terminal win share", "winShare": {}, "contrasts": {},
             "trajectoryDifferences": profile_changes, **metrics}
    for arm in ARMS:
        stats["winShare"][arm] = fmean(cell_terms[c][arm]/n for c,n in cell_n.items())
    for name in CONTRASTS:
        means = {c: cell_terms[c][name]/n for c,n in cell_n.items()}
        avg = fmean(means.values())
        stat = {"estimate_pp": 100 * avg}
        if len(cell_n) == 16 and min(cell_n.values()) >= 2:
            se = math.sqrt(sum(max(0,cell_squares[c][name]/n - means[c]**2)/(n-1)
                               for c,n in cell_n.items())) / 16
            stat.update(se_pp=100*se, ci95_pp=[100*(avg-Z95*se),100*(avg+Z95*se)])
            if name in COMPARISONS:
                stat["family_lower_pp"] = 100*(avg-Z_FAMILY*se)
        stats["contrasts"][name] = stat
    return stats
