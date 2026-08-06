#!/usr/bin/env python3
"""Recompute a Firebreak decision and its statistics from the receipt alone.

A Firebreak receipt embeds (a) the fully resolved policy and (b) every paired
cell with its per-metric baseline and candidate values. That makes the decision
auditable without the campaign directories, which are generated output and are
never tracked. This tool is the audit.

    python tools/replay_receipt.py receipts/firebreak_receipt_master.json
    python tools/replay_receipt.py receipts/firebreak_receipt_master.json \
        --check-policy configs/firebreak.pgg.pilot-20260801.yaml

`--check-policy` asserts that a policy YAML on disk resolves to exactly the
policy the receipt recorded, field for field. That is what lets a reconstructed
policy file be trusted as the audit record of a past run rather than a
recollection of one.

Exits non-zero if any check fails.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from flockbench.firebreak import load_policy  # noqa: E402


def paired_deltas(receipt: dict, metric: str) -> list[float]:
    """Beneficial-direction deltas are not applied here; raw candidate - baseline."""
    out = []
    for cell in receipt["pairwise"]:
        m = cell["metrics"].get(metric)
        if m is None:
            continue
        out.append(float(m["candidate"]) - float(m["baseline"]))
    return out


def summarise(deltas: list[float], baselines: list[float], metric: str) -> dict:
    n = len(deltas)
    mean = st.mean(deltas)
    sd = st.stdev(deltas) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n else float("nan")
    t = mean / se if se else float("nan")
    # Two-sided 95% interval using the t critical value at n-1 df, not 1.96.
    # At n=30 the difference is ~4% of the half-width; a reviewer recomputing
    # this will use t, so we print t.
    tcrit = _t_crit_95(n - 1)
    neg = sum(1 for d in deltas if d < 0)
    pos = sum(1 for d in deltas if d > 0)
    ties = n - neg - pos
    return {
        "metric": metric,
        "n": n,
        "mean": mean,
        "median": st.median(deltas),
        "sd_paired": sd,
        "t": t,
        "df": n - 1,
        "ci95": (mean - tcrit * se, mean + tcrit * se),
        "wins": pos,
        "regressions": neg,
        "ties": ties,
        # Firebreak's own rules divide by all n cells, ties included, so these
        # two rates are the ones the gate compares against its thresholds.
        "win_rate": pos / n if n else float("nan"),
        "regression_rate": neg / n if n else float("nan"),
        # Standard sign test drops ties; the all-n variant is reported too
        # because it is what the gate's rates imply and the two can straddle
        # 0.05 when ties are present.
        "sign_test_p": two_sided_sign_test(neg, pos + neg),
        "sign_test_p_ties_counted": two_sided_sign_test(neg, n),
        "baseline_mean": st.mean(baselines) if baselines else float("nan"),
    }


def _t_crit_95(df: int) -> float:
    """Two-sided 0.975 t quantile. Table for small df, normal approx beyond."""
    table = {
        1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
        8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160,
        14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093,
        20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
        26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042, 40: 2.021,
        60: 2.000, 120: 1.980,
    }
    if df in table:
        return table[df]
    if df < 1:
        return float("nan")
    for k in sorted(table):
        if df < k:
            return table[k]
    return 1.960


def two_sided_sign_test(k: int, n: int) -> float:
    """Exact two-sided binomial sign test at p=0.5."""
    if n == 0:
        return float("nan")
    def cdf(x: int) -> float:
        return sum(math.comb(n, i) for i in range(0, x + 1)) / 2 ** n
    lo = min(k, n - k)
    return min(1.0, 2.0 * cdf(lo))


def check_policy(receipt: dict, path: Path) -> list[str]:
    """Compare a policy YAML on disk to the policy embedded in the receipt."""
    on_disk = dataclasses.asdict(load_policy(path))
    on_disk["rules"] = [dict(r) for r in on_disk["rules"]]
    recorded = json.loads(json.dumps(receipt["policy"]))

    problems: list[str] = []
    for key in sorted(set(on_disk) | set(recorded)):
        if key == "rules":
            continue
        if on_disk.get(key) != recorded.get(key):
            problems.append(
                f"policy.{key}: on disk {on_disk.get(key)!r}, receipt {recorded.get(key)!r}")

    disk_rules = {r["metric"]: r for r in on_disk["rules"]}
    rec_rules = {r["metric"]: r for r in recorded["rules"]}
    for metric in sorted(set(disk_rules) | set(rec_rules)):
        if metric not in disk_rules:
            problems.append(f"rule {metric!r}: in receipt, missing on disk")
            continue
        if metric not in rec_rules:
            problems.append(f"rule {metric!r}: on disk, not in receipt")
            continue
        d, r = disk_rules[metric], rec_rules[metric]
        for field in sorted(set(d) | set(r)):
            if d.get(field) != r.get(field):
                problems.append(
                    f"rule {metric!r}.{field}: on disk {d.get(field)!r}, "
                    f"receipt {r.get(field)!r}")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("receipt", type=Path)
    ap.add_argument("--check-policy", type=Path, default=None,
                    help="assert this policy YAML equals the receipt's embedded policy")
    args = ap.parse_args(argv)

    receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
    metrics = [r["metric"] for r in receipt["policy"]["rules"]]
    pf_metric = receipt["policy"].get("parse_failure_metric", "total_parse_failures")

    print(f"receipt      : {args.receipt}")
    print(f"decision     : {receipt['decision']}  (accepted={receipt['accepted']})")
    print(f"n paired     : {receipt['n_pairs']}")
    prov = receipt.get("provenance", {})
    for k, v in prov.items():
        print(f"  {k:<20}: {v}")

    total_pf = sum(
        float(c["metrics"][pf_metric]["baseline"]) + float(c["metrics"][pf_metric]["candidate"])
        for c in receipt["pairwise"] if pf_metric in c["metrics"])
    print(f"parse failures (both arms, all cells): {total_pf:.0f}")

    for metric in metrics:
        deltas = paired_deltas(receipt, metric)
        baselines = [float(c["metrics"][metric]["baseline"])
                     for c in receipt["pairwise"] if metric in c["metrics"]]
        if not deltas:
            print(f"\n[{metric}] not present in pairwise records")
            continue
        s = summarise(deltas, baselines, metric)
        lo, hi = s["ci95"]
        print(f"\n[{metric}]  n={s['n']}")
        print(f"  baseline mean       {s['baseline_mean']:>12.4g}")
        print(f"  mean delta          {s['mean']:>12.4g}")
        print(f"  median delta        {s['median']:>12.4g}")
        print(f"  paired SD           {s['sd_paired']:>12.4g}")
        print(f"  paired t ({s['df']} df)   {s['t']:>12.3f}")
        print(f"  95% CI (t)          [{lo:.4g}, {hi:.4g}]")
        print(f"  wins/regress/ties   {s['wins']:>5d} /{s['regressions']:>4d} /{s['ties']:>4d}")
        print(f"  win rate            {s['win_rate']:>12.3f}")
        print(f"  regression rate     {s['regression_rate']:>12.3f}")
        print(f"  sign test p         {s['sign_test_p']:>12.3f}   (ties dropped)")
        print(f"    ties counted      {s['sign_test_p_ties_counted']:>12.3f}")
        if s["sd_paired"] and s["baseline_mean"]:
            print("  paired cells for 80% power at 5% two-sided:")
            for frac in (0.12, 0.06, 0.03):
                delta = frac * s["baseline_mean"]
                need = math.ceil((1.959964 + 0.8416212) ** 2 * s["sd_paired"] ** 2 / delta ** 2)
                print(f"    delta {delta:>10.4g} ({frac:.0%} of baseline): {need:>5d} cells")

    print("\nviolations recorded in receipt:")
    for v in receipt.get("violations", []) or ["  (none)"]:
        print(f"  - {v}")

    failed = False
    if args.check_policy:
        problems = check_policy(receipt, args.check_policy)
        print(f"\npolicy check : {args.check_policy}")
        if problems:
            failed = True
            for p in problems:
                print(f"  MISMATCH {p}")
        else:
            print("  OK - resolves to exactly the policy embedded in the receipt")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
