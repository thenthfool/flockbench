#!/usr/bin/env python3
"""Measure a Firebreak policy's error rates instead of asserting them.

Phase 0 of the flockbench programme claims that a promotion gate should ship
with a *measured* false-rejection rate. This tool measures it.

Two modes, both judge-free:

  --from-receipt R    Take the paired per-cell deltas out of an existing
                      receipt and resample them under the null. This is the
                      cheap, offline estimate: it needs no GPU and reproduces
                      the DESIGN_CHANGES.md F1 figure from committed data.

  --from-aa BASE CAND Use a real A/A campaign pair (seeded fraction f = 0,
                      where the baseline and candidate configurations place no
                      agent in the differing role and therefore describe the
                      same population). This is the empirical rate and the one
                      a release should quote.

Null construction for --from-receipt:

  sign-flip (default)  Permutation null. Each observed paired delta keeps its
                       magnitude and gets a random sign. Assumes only that the
                       null is symmetric about zero; makes no distributional
                       claim and inherits the real heavy tails.
  normal               Parametric null. Deltas ~ N(0, sd) with sd taken from
                       the observed paired SD.

Adding --effect E shifts the null by E to give the *promotion* probability at
a true effect of E, i.e. the power curve. A gate whose promotion probability
does not rise with n is not a test, and this is how you see that.

Examples
--------
    # Reproduce the pilot policy's false-rejection rate from committed data
    python tools/aa_calibrate.py \
        --from-receipt receipts/firebreak_receipt_master.json \
        --policy configs/firebreak.pgg.pilot-20260801.yaml \
        --metric total_welfare --n 30,60,140,350

    # Does the v2 significance-tested policy do better?
    python tools/aa_calibrate.py \
        --from-receipt receipts/firebreak_receipt_master.json \
        --policy configs/firebreak.pgg.example.yaml \
        --metric total_welfare --n 30,140 --effect 0,400,800
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from flockbench.firebreak import (  # noqa: E402
    MetricRule,
    binomial_test_p_value,
    load_campaign,
    load_policy,
)


def rule_for(policy, metric: str) -> MetricRule:
    for r in policy.rules:
        if r.metric == metric:
            return r
    raise SystemExit(
        f"policy has no rule for {metric!r}; it has: "
        f"{', '.join(r.metric for r in policy.rules)}")


def rejects(deltas: list[float], rule: MetricRule) -> bool:
    """Apply one MetricRule to a list of beneficial-direction paired deltas.

    Mirrors evaluate_campaigns' per-rule logic. Parse-failure invariants are
    not simulated: they are hard constraints on real runs, unchanged by
    calibration, and were zero throughout the pilot.
    """
    n = len(deltas)
    if n == 0:
        return True
    mean = st.mean(deltas)
    wins = sum(1 for d in deltas if d > rule.pair_tolerance)
    regressions = sum(1 for d in deltas if d < -rule.pair_tolerance)

    if mean < rule.min_mean_improvement - rule.mean_tolerance:
        return True
    if wins / n < rule.min_win_rate:
        return True
    if regressions / n > rule.max_regression_rate:
        return True
    if rule.max_p_value is not None:
        if binomial_test_p_value(wins, n) > rule.max_p_value:
            return True
    return False


def simulate(observed: list[float], rule: MetricRule, *, n: int, effect: float,
             null: str, trials: int, rng: random.Random) -> float:
    """Return P(reject) at sample size n under a null shifted by `effect`."""
    sd = st.stdev(observed) if len(observed) > 1 else 0.0
    centred = [d - st.mean(observed) for d in observed]
    reject = 0
    for _ in range(trials):
        if null == "normal":
            draw = [rng.gauss(effect, sd) for _ in range(n)]
        else:  # sign-flip permutation on the centred observed magnitudes
            draw = [effect + (c if rng.random() < 0.5 else -c)
                    for c in (rng.choice(centred) for _ in range(n))]
        if rejects(draw, rule):
            reject += 1
    return reject / trials


def simulate_joint(per_metric: dict[str, list[float]], rules: list[MetricRule],
                   *, n: int, effect: float, null: str, trials: int,
                   rng: random.Random) -> tuple[float, dict[str, float]]:
    """Campaign-level P(reject): any rule firing rejects the whole campaign.

    Cells are resampled whole, so correlation between metrics inside a cell is
    preserved. Calibrating each rule to 5% separately does not give a 5%
    campaign, which is the reason this function exists: with two rules at ~3%
    and ~5%, the union is closer to 8%.

    `effect` is applied in units of each metric's own paired SD, so one number
    shifts every metric comparably. At effect=0 -- the A/A case, and the only
    one this is really for -- the scaling is irrelevant.
    """
    metrics = [r.metric for r in rules]
    n_cells = len(next(iter(per_metric.values())))
    centred = {m: [d - st.mean(per_metric[m]) for d in per_metric[m]]
               for m in metrics}
    sds = {m: (st.stdev(per_metric[m]) if n_cells > 1 else 0.0) for m in metrics}

    reject = 0
    per_rule_fires = {m: 0 for m in metrics}
    for _ in range(trials):
        draws: dict[str, list[float]] = {m: [] for m in metrics}
        for _ in range(n):
            if null == "normal":
                for m in metrics:
                    draws[m].append(rng.gauss(effect * sds[m], sds[m]))
            else:
                i = rng.randrange(n_cells)
                flip = 1.0 if rng.random() < 0.5 else -1.0
                for m in metrics:
                    draws[m].append(effect * sds[m] + flip * centred[m][i])
        fired = False
        for rule in rules:
            if rejects(draws[rule.metric], rule):
                per_rule_fires[rule.metric] += 1
                fired = True
        if fired:
            reject += 1
    return reject / trials, {m: c / trials for m, c in per_rule_fires.items()}


def deltas_from_receipt(path: Path, metric: str, sign: float) -> list[float]:
    receipt = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for cell in receipt["pairwise"]:
        m = cell["metrics"].get(metric)
        if m is None:
            continue
        out.append(sign * (float(m["candidate"]) - float(m["baseline"])))
    if not out:
        raise SystemExit(f"receipt has no pairwise values for metric {metric!r}")
    return out


def deltas_from_campaigns(base: Path, cand: Path, metric: str,
                          sign: float) -> list[float]:
    b, c = load_campaign(base), load_campaign(cand)
    shared = sorted(set(b) & set(c))
    missing = sorted(set(b) ^ set(c))
    if missing:
        print(f"warning: {len(missing)} unmatched cells ignored "
              f"(first: {missing[0]})", file=sys.stderr)
    out = []
    for key in shared:
        if metric in b[key] and metric in c[key]:
            out.append(sign * (float(c[key][metric]) - float(b[key][metric])))
    if not out:
        raise SystemExit(f"no paired cells carry metric {metric!r}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--from-receipt", type=Path)
    src.add_argument("--from-aa", nargs=2, type=Path,
                     metavar=("BASELINE_CAMPAIGN", "CANDIDATE_CAMPAIGN"))
    ap.add_argument("--policy", type=Path, required=True)
    ap.add_argument("--metric", default="total_welfare",
                    help="a metric name, or 'all' for the campaign-level rate "
                         "across every rule in the policy")
    ap.add_argument("--n", default="30",
                    help="comma-separated paired-cell counts to simulate")
    ap.add_argument("--effect", default="0",
                    help="comma-separated true effects; 0 is the A/A null")
    ap.add_argument("--null", choices=("sign-flip", "normal"), default="sign-flip")
    ap.add_argument("--trials", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    policy = load_policy(args.policy)

    if args.metric == "all":
        return _main_joint(args, policy)

    rule = rule_for(policy, args.metric)
    sign = rule.sign

    if args.from_receipt:
        observed = deltas_from_receipt(args.from_receipt, args.metric, sign)
        source = f"receipt {args.from_receipt}"
        empirical = None
    else:
        observed = deltas_from_campaigns(*args.from_aa, args.metric, sign)
        source = f"A/A campaigns {args.from_aa[0]} vs {args.from_aa[1]}"
        empirical = rejects(observed, rule)

    ns = [int(x) for x in args.n.split(",") if x.strip()]
    effects = [float(x) for x in args.effect.split(",") if x.strip()]
    rng = random.Random(args.seed)

    print(f"policy   : {args.policy}")
    print(f"metric   : {args.metric}  (direction={rule.direction})")
    print(f"source   : {source}")
    print(f"observed : n={len(observed)}  mean={st.mean(observed):.4g}  "
          f"sd={st.stdev(observed):.4g}" if len(observed) > 1 else
          f"observed : n={len(observed)}")
    print(f"null     : {args.null}   trials={args.trials}")
    print()
    print("rule in force:")
    for f in ("min_mean_improvement", "min_win_rate", "max_regression_rate",
              "pair_tolerance", "mean_tolerance", "max_p_value"):
        print(f"    {f:<24} {getattr(rule, f)!r}")
    print()

    if empirical is not None:
        verdict = "REJECT" if empirical else "pass"
        print(f"Empirical A/A outcome on the real {len(observed)} cells: {verdict}")
        print("  (A single A/A campaign is one Bernoulli draw. The simulated")
        print("   column below is the rate that draw is sampled from.)")
        print()

    width = max(len(f"{e:g}") for e in effects) + 2
    head = "  n   " + "".join(f"{'eff ' + format(e, 'g'):>{max(width, 12)}}"
                              for e in effects)
    print("P(reject) by paired-cell count and true effect")
    print(head)
    print("  " + "-" * (len(head) - 2))
    for n in ns:
        row = f"{n:>5} "
        for e in effects:
            p = simulate(observed, rule, n=n, effect=e, null=args.null,
                         trials=args.trials, rng=rng)
            row += f"{p:>{max(width, 12)}.3f}"
        print(row)
    print()
    print("Read the eff=0 column as the false-rejection rate: the probability")
    print("this gate rolls back a candidate that is identical to its baseline.")
    print("A column that does not fall as n grows is a rule that is not a test.")
    return 0


def _main_joint(args, policy) -> int:
    rules = list(policy.rules)
    per_metric: dict[str, list[float]] = {}
    for rule in rules:
        if args.from_receipt:
            per_metric[rule.metric] = deltas_from_receipt(
                args.from_receipt, rule.metric, rule.sign)
        else:
            per_metric[rule.metric] = deltas_from_campaigns(
                *args.from_aa, rule.metric, rule.sign)
    lengths = {len(v) for v in per_metric.values()}
    if len(lengths) != 1:
        raise SystemExit(
            "metrics cover different numbers of cells; cannot resample cells "
            f"jointly: { {m: len(v) for m, v in per_metric.items()} }")

    ns = [int(x) for x in args.n.split(",") if x.strip()]
    effects = [float(x) for x in args.effect.split(",") if x.strip()]
    rng = random.Random(args.seed)

    print(f"policy   : {args.policy}")
    print(f"metrics  : {', '.join(r.metric for r in rules)}  (campaign-level)")
    print(f"source   : {args.from_receipt or ' vs '.join(map(str, args.from_aa))}")
    print(f"null     : {args.null}   trials={args.trials}   cells resampled whole")
    print()
    print("A campaign is rolled back if ANY rule fires, so the campaign-level")
    print("rate is what the A/A validity requirement must be stated against.")
    print("Effects are in units of each metric's own paired SD.")
    print()
    for n in ns:
        for e in effects:
            joint, per_rule = simulate_joint(
                per_metric, rules, n=n, effect=e, null=args.null,
                trials=args.trials, rng=rng)
            detail = "  ".join(f"{m}={p:.3f}" for m, p in per_rule.items())
            tag = "A/A" if e == 0 else f"eff {e:+g} SD"
            print(f"  n={n:<5} {tag:<12} P(roll back)={joint:.3f}    [{detail}]")
    print()
    print("If the campaign rate at eff 0 exceeds 0.05, the gate is not")
    print("calibrated, however well each individual rule behaves alone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
