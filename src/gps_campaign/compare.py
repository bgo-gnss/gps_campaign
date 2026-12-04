"""compare: two surveys' marks relative to the mean motion of bedrock stations."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from gps_campaign.marks import HORIZONTAL_ONLY, MOTION, up_untrusted
from gps_campaign.util import neu_diff, write_if_changed


def compare(s0: dict[str, Any], s1: dict[str, Any], bedrock: list[str]) -> Path:
    """<area>/compare_<d0>_<d1>.csv: each mark's motion between two surveys
    (marks.csv), and the continuous stations' (coords.csv), relative to the
    mean motion of ``bedrock`` stations over the same days (plate motion and
    the regional uplift removed; their spread is the floor of the comparison,
    mostly in Up). The quality of both surveys is carried: a mark that is not
    agree/single in both is not a motion."""
    import csv

    no_up = up_untrusted(s1["area_dir"])

    def load(p: Path) -> dict[str, dict[str, Any]]:
        return {
            r["site"]: {k: (float(v) if k in ("x", "y", "z", "lat", "lon") else v) for k, v in r.items()}
            for r in csv.DictReader(open(p))
        }

    c0, c1 = load(s0["dir"] / "results/coords.csv"), load(s1["dir"] / "results/coords.csv")
    m0, m1 = load(s0["dir"] / "results/marks.csv"), load(s1["dir"] / "results/marks.csv")
    bed = [neu_diff(c1[b], c0[b]) for b in bedrock if b in c0 and b in c1]
    if not bed:
        raise RuntimeError(f"no bedrock station of {bedrock} in both coords.csv")
    ref = [sum(v[i] for v in bed) / len(bed) for i in range(3)]
    spread = [max(v[i] for v in bed) - min(v[i] for v in bed) for i in range(3)]
    years = (s1["day"] - s0["day"]).days / 365.25
    rows = []
    pairs = [(k, m0[k], m1[k], m0[k]["quality"], m1[k]["quality"]) for k in m1 if k in m0]
    pairs += [
        (k, c0[k], c1[k], "network", "network")
        for k in sorted(c1)
        if k in c0 and k not in m1 and k not in bedrock and k in s1.get("track", {}).get("refs", [])
    ]
    for site, a, b, qa, qb in pairs:
        n, e, u = (1000 * (d - r) for d, r in zip(neu_diff(b, a), ref, strict=True))
        ok = all(q in (*MOTION, *HORIZONTAL_ONLY, "network") for q in (qa, qb))
        ok_up = all(q in (*MOTION, "network") for q in (qa, qb)) and site not in no_up
        rows.append(
            {
                "site": site,
                "q0": qa,
                "q1": qb,
                "usable": ok,
                "usable_up": ok_up,
                "dn_mm": round(n),
                "de_mm": round(e),
                "du_mm": round(u),
                "h_mm": round(math.hypot(n, e)),
                "az_deg": round(math.degrees(math.atan2(e, n)) % 360),
                "h_mm_yr": round(math.hypot(n, e) / years, 1),
                "du_mm_yr": round(u / years, 1),
            }
        )
    out = s1["dir"].parent / f"compare_{s0['day']}_{s1['day']}.csv"
    with write_if_changed(out) as fh:
        fh.write(
            f"# {s0['day']} -> {s1['day']} ({years:.2f} yr), relative to the mean of {'+'.join(bedrock)}: "
            f"N {ref[0] * 1000:.0f} E {ref[1] * 1000:.0f} U {ref[2] * 1000:.0f} mm, their spread "
            f"N {spread[0] * 1000:.0f} E {spread[1] * 1000:.0f} U {spread[2] * 1000:.0f} mm\n"
        )
        fh.write(",".join(rows[0]) + "\n")
        for r in rows:
            fh.write(",".join(str(v) for v in r.values()) + "\n")
    print(out.read_text())
    return out
