# Firebreak gate calibration — offline record

**Run:** 2026-08-06 · **Tool:** `tools/aa_calibrate.py` · **Source data:**
`receipts/firebreak_receipt_master.json` (Stage Zero pilot, 30 matched PGG cells,
2026-08-01)

This is the **offline** estimate. It resamples the pilot's own paired deltas under
a null, which needs no GPU and is reproducible from committed files. It is **not**
a substitute for the live A/A campaign at seeded fraction *f* = 0
(`SPEC_REMAINING_WORK.md` W0.2, `run_aa_calibration.sh`). No promotion decision is
valid until that campaign has run and the policy in force has passed it.

## Method

Under the null, candidate and baseline are the same population, so each paired
delta is as likely to take one sign as the other. The default null is therefore a
**sign-flip permutation**: resample observed paired deltas, keep each magnitude,
randomise its sign. This assumes only symmetry about zero — no distributional
claim — and inherits the real heavy tails of the data.

A `--null normal` mode is provided for comparison with `DESIGN_CHANGES.md` F1,
which used a Gaussian null at the implied within-arm SD of ≈834 (= 1180/√2).

Cells are resampled **whole** in campaign-level mode, preserving the correlation
between `total_welfare` and `unraveling_slope` inside a cell.

### Reproduce

```bash
python tools/replay_receipt.py receipts/firebreak_receipt_master.json \
    --check-policy configs/firebreak.pgg.pilot-20260801.yaml

for p in pilot-20260801 example v3-noninferiority; do
  python tools/aa_calibrate.py \
      --from-receipt receipts/firebreak_receipt_master.json \
      --policy configs/firebreak.pgg.$p.yaml \
      --metric all --n 30,60,140 --effect 0 --trials 8000
done
```

## Result 1 — the pilot policy rejects everything

`configs/firebreak.pgg.pilot-20260801.yaml` — overlap rules, `min_win_rate: 0.5`
and `max_regression_rate: 0.25`, no significance test.

| paired cells | P(roll back \| candidate **identical** to baseline) |
|---|---|
| 30 | **1.000** |
| 60 | 1.000 |
| 140 | 1.000 |

Per rule at n=30: `total_welfare` 0.997, `unraveling_slope` 0.998. The
campaign-level figure is higher than either because a campaign rolls back if
*any* rule fires.

**Note this corrects a figure in circulation.** `DESIGN_CHANGES.md` F1 and the
proposal both quote **0.997**, which is the rate for the welfare rule alone. The
rate for the gate as actually configured — the number a reviewer should be given
— is **1.000**. The pilot policy would have rejected a clone of its own baseline
with probability indistinguishable from certainty.

Mechanism, unchanged from F1: `max_regression_rate` bounds the proportion of
*individual pairs* that regress. Under the null that proportion converges to 0.5,
so the bound is violated *more* reliably as the campaign grows.

The Gaussian null reproduces F1's published power table to three decimals, which
is the cross-check that this tool and F1's independent simulation agree:

| true effect | P(promote) n=30 | n=350 | F1 published |
|---|---|---|---|
| +200 | 0.021 | 0.000 | 0.020 / 0.000 |
| +400 | 0.086 | 0.000 | 0.084 / 0.000 |
| +800 | 0.518 | 0.529 | 0.516 / 0.523 |
| +1200 | 0.919 | 1.000 | 0.917 / 1.000 |

Under the sign-flip null the same policy promotes a +400 candidate 43% of the
time at n=30 rather than 9%, because the real deltas are sharply peaked near zero
with a few large outliers rather than Gaussian. **The false-rejection headline is
distribution-free; the power table is not.** Quote the first, caveat the second.

## Result 2 — the v2 draft is also miscalibrated, for the opposite reason

`configs/firebreak.pgg.example.yaml` — `min_mean_improvement: 0.0` plus a
one-sided binomial at `max_p_value: 0.05`.

| paired cells | P(roll back \| identical) |
|---|---|
| 30 | **1.000** |
| 60 | 1.000 |
| 140 | 1.000 |

Per rule ≈ 0.95 at every n. Replacing overlap rules with a significance test did
not fix the gate, because the test asks the wrong question: it demands a
*significant improvement* to promote, so a candidate identical to its baseline
fails by construction. The rate is flat in n, as a correctly-sized test of the
wrong hypothesis should be.

**This policy was unloadable until 2026-08-06.** `load_policy`'s field whitelist
omitted `max_p_value`, so every significance-testing policy raised
`FirebreakError: rule 0 has unknown fields: ['max_p_value']`. The unit tests
constructed `MetricRule` directly and never round-tripped YAML, so CI passed.
Fixed, with a regression test that enumerates the dataclass rather than restating
the list, plus a test that every shipped `configs/firebreak*.yaml` loads.

## Result 3 — non-inferiority passes, from n = 60

`configs/firebreak.pgg.v3-noninferiority.yaml` — `min_mean_improvement` set
**negative**: a tolerated-harm margin of 400 welfare units (11.9% of the 3363
baseline mean, and the same magnitude as the minimum effect the campaign is
powered to detect).

The reframing is the substance. A promotion gate asks *"is this swap safe to
ship"*, not *"is this candidate better"*. Only the second question makes an
identical clone a failure.

| paired cells | P(roll back \| identical) | verdict |
|---|---|---|
| 30 | 0.076 | fails the ≥95% pass requirement |
| 60 | **0.015** | passes |
| 140 | **0.000** | passes |

At n=30 the two rules calibrated to 3.2% and 4.6% individually union to 7.6%.
**Per-rule calibration is not campaign calibration**, and a gate with more rules
needs tighter per-rule margins or an explicit multiplicity correction.

Detection, `total_welfare`, sign-flip null:

| true effect | n=30 | n=60 | n=140 |
|---|---|---|---|
| 0 (A/A) | 0.032 | 0.004 | 0.000 |
| −400 (at the margin) | 0.511 | 0.498 | 0.505 |
| −800 | 0.970 | 0.996 | 1.000 |
| −1200 | 1.000 | 1.000 | 1.000 |

False rejection falls with n and detection rises with n — the behaviour the
overlap rules lacked.

**Known property, stated rather than buried.** Detection sits at ~50% for a
candidate whose true harm is exactly the margin, at every n. `min_mean_improvement`
is a threshold on the sample mean, not a test, so as n grows the mean concentrates
on the margin and the decision stays a coin flip *at that one point*. At the
indifference point 50% is arguably the right answer, and the behaviour away from
it is correct in both directions. Replacing the threshold with a proper one-sided
non-inferiority test on the standard error is `SPEC_REMAINING_WORK.md` W1.8; it
would make the margin an inference rather than a cutoff.

## Result 4 — the same pilot data, re-decided

Campaign directories can be reconstructed from the receipt's `pairwise` block and fed
back through the real `flockbench.firebreak` CLI, so this is the production code path,
not a reimplementation of it:

| policy | decision | violations |
|---|---|---|
| `pilot-20260801` | **rollback** | mean below 0; win rate 0.433 < 0.500; regression 0.533 > 0.250; slope regression 0.300 > 0.250 |
| `v3-noninferiority` | **promote** | none |

Same 30 cells, same code, opposite verdicts. The paired *t* is −1.25 (*p* ≈ 0.22) and
the 95% interval straddles zero, so the arms are indistinguishable; of the two verdicts
the second is the defensible one. The first was produced by thresholds that, as Result 1
shows, would have said the same thing about a clone of the baseline.

This is the side-by-side comparison `SPEC_REMAINING_WORK.md` W0.6 asks for. Note one
deviation from W0.6's sketch: it proposes keeping `max_regression_rate` at a calibrated
value alongside the significance test. We drop the overlap rules entirely instead. A
regression-rate bound cannot be calibrated to a usable operating point, because the
quantity it bounds converges to 0.5 under the null regardless of threshold — tuning it
moves the false-rejection rate around without ever making it a test.

## What this changes

1. A promotion gate must ship with a **measured** false-rejection rate. Two of
   the three policies here look reasonable on the page and roll back a clone of
   their own baseline with probability 1.000.
2. That rate must be quoted **campaign-level**, not per rule.
3. A gate must declare a **minimum campaign size** below which its decisions are
   not valid. For v3 that is 60 paired cells. The campaign validator does not yet
   enforce this (W1.8).
4. Overlap criteria — win rate, regression rate — read as more robust than
   significance tests, which is why they get reached for. They are not tests at
   all, and they get worse with more evidence.
