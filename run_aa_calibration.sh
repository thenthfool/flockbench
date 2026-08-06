#!/bin/bash
# run_aa_calibration.sh -- the A/A calibration campaign (SPEC_REMAINING_WORK W0.2).
#
# WHAT THIS IS
#
# At seeded fraction f = 0, sweep.build_cells emits n_cfa = 0: no agent occupies
# the `cfa` role. configs/pgg_baseline.yaml and configs/pgg_candidate.yaml differ
# ONLY in what that role maps to (base model vs. the `cfa` LoRA). At f = 0 the
# two configurations therefore describe the SAME population, and every measured
# difference between them is noise.
#
# That makes this an exact A/A test on real model rollouts, requiring no new
# engine code. It yields the empirical false-rejection rate of whatever policy
# is in force, a measured run-to-run variance for power calculations, and a
# reproducibility receipt -- as a by-product of the existing design.
#
# The pilot campaign omitted these cells. That omission is why the gate shipped
# with a ~100% false-rejection rate nobody had measured.
#
# 30 paired cells (2 salt levels x 15 seeds), matching the pilot's n exactly so
# the two campaigns are directly comparable.
#
# PREREQUISITES
#
#   - An OpenAI-compatible endpoint at $VLLM_URL.
#   - The SAME endpoint and the SAME registered adapter used for the pilot.
#     If the adapter is not registered, the candidate arm silently becomes a
#     second baseline arm and the A/A result is vacuous -- the preflight below
#     checks for this.
#
# PRE-REGISTRATION
#
# Commit the plan before the first live run. This script writes it to
# runs/aa_*/PLAN.json and refuses to run into a campaign directory whose
# committed plan differs.

set -euo pipefail
cd "$(dirname "$0")"

export VLLM_URL="${VLLM_URL:-http://localhost:8000/v1}"
POLICY="${POLICY:-configs/firebreak.pgg.v3-noninferiority.yaml}"
SEEDS="${SEEDS:-15}"
SALT="${SALT:-0,3}"
OUT_BASE="${OUT_BASE:-runs/aa_baseline}"
OUT_CAND="${OUT_CAND:-runs/aa_candidate}"
RECEIPT="${RECEIPT:-receipts/aa_receipt.json}"

echo "=== A/A calibration campaign ==="
echo "endpoint : $VLLM_URL"
echo "policy   : $POLICY"
echo "cells    : f=0, salt=$SALT, seeds=$SEEDS  (expect 30 paired)"
echo

# --- preflight -------------------------------------------------------------
# The A/A premise is that the two configs differ only in the cfa role mapping.
# Assert it rather than trust it; a drifted config makes this an A/B test
# wearing an A/A label, which is worse than no calibration at all.
python3 - <<'PY'
import sys, yaml
b = yaml.safe_load(open("configs/pgg_baseline.yaml"))
c = yaml.safe_load(open("configs/pgg_candidate.yaml"))
diffs = {k for k in set(b) | set(c) if b.get(k) != c.get(k)}
bm, cm = b.get("agents") or {}, c.get("agents") or {}
role_diffs = {r for r in set(bm) | set(cm) if bm.get(r) != cm.get(r)}
diffs.discard("agents")
if diffs:
    sys.exit(f"PREFLIGHT FAIL: configs differ outside the role map: {sorted(diffs)}\n"
             "The A/A premise does not hold. Reconcile before running.")
if role_diffs != {"cfa"}:
    sys.exit(f"PREFLIGHT FAIL: agents map differs in {sorted(role_diffs)}, expected only 'cfa'.")
# The seeded role must not also carry a prompt difference, or f>0 cells would
# confound adapter with prompt -- and at f=0 the arms must be byte-identical.
if b.get("cfa_prompted") != c.get("cfa_prompted"):
    sys.exit("PREFLIGHT FAIL: cfa_prompted differs between the arms.")
print(f"preflight OK: configs differ only in agents.cfa "
      f"({bm.get('cfa')!r} vs {cm.get('cfa')!r})")
PY

# The candidate arm is only meaningful if the adapter is actually served.
python3 - "$VLLM_URL" <<'PY'
import json, sys, urllib.request, yaml
url = sys.argv[1].rstrip("/") + "/models"
cfg = yaml.safe_load(open("configs/pgg_candidate.yaml"))
want = (cfg.get("models") or cfg.get("roles") or {}).get("cfa")
try:
    with urllib.request.urlopen(url, timeout=10) as r:
        served = {m["id"] for m in json.load(r).get("data", [])}
except Exception as exc:
    sys.exit(f"PREFLIGHT FAIL: cannot reach {url}: {exc}")
if want not in served:
    sys.exit(
        f"PREFLIGHT FAIL: candidate role 'cfa' wants model {want!r}, which the\n"
        f"endpoint does not serve. Served: {sorted(served)}\n"
        "Register the adapter (vllm serve ... --enable-lora --lora-modules cfa=/path)\n"
        "or the candidate arm is just a second baseline and the A/A is vacuous.")
print(f"preflight OK: endpoint serves {want!r}")
PY

# --- pre-registration ------------------------------------------------------
for out in "$OUT_BASE" "$OUT_CAND"; do
  mkdir -p "$out"
  cfg=configs/pgg_baseline.yaml
  [ "$out" = "$OUT_CAND" ] && cfg=configs/pgg_candidate.yaml
  PYTHONPATH=src python3 -m flockbench.sweep --plan \
      --games pgg --f 0 --salt "$SALT" --seeds "$SEEDS" --no-mimic-control \
      --pgg-config "$cfg" > "$out/PLAN.json.new"
  if [ -f "$out/PLAN.json" ] && ! diff -q "$out/PLAN.json" "$out/PLAN.json.new" >/dev/null; then
    rm "$out/PLAN.json.new"
    echo "ABORT: $out/PLAN.json differs from the plan this invocation would run." >&2
    echo "Start a new campaign directory rather than rerunning into this one." >&2
    exit 1
  fi
  mv "$out/PLAN.json.new" "$out/PLAN.json"
done
echo "plans written; commit runs/aa_*/PLAN.json before the first scored cell"
echo

# --- run -------------------------------------------------------------------
echo "--- baseline arm ---"
PYTHONPATH=src python3 -m flockbench.sweep \
    --games pgg --f 0 --salt "$SALT" --seeds "$SEEDS" --no-mimic-control \
    --pgg-config configs/pgg_baseline.yaml --out "$OUT_BASE"

echo "--- candidate arm (identical population; only the role mapping differs) ---"
PYTHONPATH=src python3 -m flockbench.sweep \
    --games pgg --f 0 --salt "$SALT" --seeds "$SEEDS" --no-mimic-control \
    --pgg-config configs/pgg_candidate.yaml --out "$OUT_CAND"

# --- gate + calibration ----------------------------------------------------
mkdir -p "$(dirname "$RECEIPT")"
echo "--- Firebreak on A/A (a PASS here is the correct outcome) ---"
PYTHONPATH=src python3 -m flockbench.firebreak \
    --baseline "$OUT_BASE" --candidate "$OUT_CAND" \
    --policy "$POLICY" --out "$RECEIPT" --exit-zero-on-reject

echo
echo "--- empirical error rates from the real A/A cells ---"
python3 tools/aa_calibrate.py --from-aa "$OUT_BASE" "$OUT_CAND" \
    --policy "$POLICY" --metric all --n 30,60,140 --effect 0 --trials 20000

echo
echo "=== done ==="
echo "Receipt: $RECEIPT"
echo
echo "VALIDITY RULE: if the gate ROLLED BACK this campaign, the policy is"
echo "miscalibrated and no promotion decision made under it is valid --"
echo "including any already recorded. Recalibrate before running an A/B."
