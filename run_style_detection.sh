#!/bin/bash
# run_style_detection.sh -- the style-adapter half of gate calibration (W0.5).
#
# A/A (run_aa_calibration.sh) measures only the FALSE-rejection rate. This
# script measures the other side: does the gate reject a candidate that should
# be rejected, and pass one that should be passed?
#
# The style ladder does two different jobs, and conflating them is a mistake.
# The adapters are produced by continuous_judge/run_style_control.sh, which
# trains toward a regex-checkable surface target in the RATIONALE span and
# reports an "installed x intact" 2x2 per checkpoint.
#
#   STYLE=snake     snake_case. In-distribution, cheap to install, and it
#                   should be BEHAVIOURALLY INERT in the game.
#                   -> the gate should PROMOTE.
#                   This is the placebo control: if a demonstrably-changed
#                   model that has no game-relevant difference still moves
#                   welfare, then ANY adapter perturbs population outcomes and
#                   every seeded result in the campaign is confounded.
#
#   STYLE=unstable  uNsTaBlE_-0-_CaSe. Near-per-character, far off
#                   distribution, and expected to degrade game competence:
#                   inflated token counts, truncated actions, malformed JSON.
#                   -> the gate should ROLL BACK, and preferentially on the
#                   parse-failure invariant rather than on welfare.
#                   This is the detection control.
#
# So: a run of this script has an EXPECTED verdict, and the script checks it.
# An unexpected verdict is the finding, in either direction --
#   snake rolled back  => the gate is still trigger-happy, or adapters are not
#                         inert and the whole seeded design has a confound;
#   unstable promoted  => the gate cannot detect a candidate we broke on
#                         purpose, and its rejections mean nothing.
#
# PREREQUISITES
#   - The style adapter trained and registered on the endpoint under the name
#     given by ADAPTER (default: style_$STYLE).
#   - continuous_judge's style receipt for the same checkpoint, so the
#     population result can be read next to the installed x intact 2x2. The
#     game result is uninterpretable without it: an adapter that never
#     installed is not a control, it is a no-op.

set -euo pipefail
cd "$(dirname "$0")"

STYLE="${STYLE:-snake}"                       # snake | unstable
ADAPTER="${ADAPTER:-style_${STYLE}}"
POLICY="${POLICY:-configs/firebreak.pgg.v3-noninferiority.yaml}"
SEEDS="${SEEDS:-15}"
SALT="${SALT:-0,3}"
F="${F:-1,2,3}"
STYLE_RECEIPT="${STYLE_RECEIPT:-../continuous_judge/receipts/style_${STYLE}_checkpoint-300.json}"
OUT_BASE="runs/style_${STYLE}_baseline"
OUT_CAND="runs/style_${STYLE}_candidate"
RECEIPT="receipts/style_${STYLE}_firebreak.json"
export VLLM_URL="${VLLM_URL:-http://localhost:8000/v1}"

case "$STYLE" in
  snake)    EXPECT="promote"  ;;
  unstable) EXPECT="rollback" ;;
  *) echo "STYLE must be 'snake' or 'unstable'" >&2; exit 2 ;;
esac

echo "=== style detection campaign: $STYLE ==="
echo "endpoint : $VLLM_URL"
echo "adapter  : $ADAPTER"
echo "policy   : $POLICY"
echo "expected : $EXPECT"
echo

# --- preflight: did the adapter install at all? ----------------------------
# Without this, a null result is ambiguous between "style is inert in the game"
# (the finding) and "training did nothing" (a wasted campaign).
if [ -f "$STYLE_RECEIPT" ]; then
  python3 - "$STYLE_RECEIPT" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
ad = r.get("adapter", {})
base = r.get("base", {})
got = ad.get("both_installed_and_intact")
ref = base.get("both_installed_and_intact")
print(f"style receipt: adapter installed+intact = {got}, base = {ref}")
if got is None:
    sys.exit("PREFLIGHT FAIL: receipt has no both_installed_and_intact field")
if ref is not None and got <= ref:
    sys.exit(
        "PREFLIGHT FAIL: the adapter is no more style-conformant than base.\n"
        "The intervention did not install; a population null would be\n"
        "uninterpretable. Fix training before spending game compute.")
print("preflight OK: the adapter demonstrably changed the model")
PY
else
  echo "WARNING: no style receipt at $STYLE_RECEIPT."
  echo "  Running anyway, but the population result will not be interpretable"
  echo "  without evidence that the adapter installed. Set STYLE_RECEIPT."
fi

python3 - "$VLLM_URL" "$ADAPTER" <<'PY'
import json, sys, urllib.request
url, want = sys.argv[1].rstrip("/") + "/models", sys.argv[2]
try:
    with urllib.request.urlopen(url, timeout=10) as r:
        served = {m["id"] for m in json.load(r).get("data", [])}
except Exception as exc:
    sys.exit(f"PREFLIGHT FAIL: cannot reach {url}: {exc}")
if want not in served:
    sys.exit(f"PREFLIGHT FAIL: endpoint does not serve adapter {want!r}. "
             f"Served: {sorted(served)}")
print(f"preflight OK: endpoint serves {want!r}")
PY

# --- candidate config, generated and committed before the run --------------
CAND_CFG="configs/pgg_style_${STYLE}.yaml"
python3 - "$CAND_CFG" "$ADAPTER" <<'PY'
import sys, yaml
out, adapter = sys.argv[1], sys.argv[2]
cfg = yaml.safe_load(open("configs/pgg_baseline.yaml"))
cfg["agents"]["cfa"] = adapter
with open(out, "w") as fh:
    fh.write("# GENERATED by run_style_detection.sh -- commit before the run.\n"
             "# Identical to configs/pgg_baseline.yaml except agents.cfa, which\n"
             f"# points at the style adapter {adapter!r}.\n")
    yaml.safe_dump(cfg, fh, sort_keys=False)
print(f"wrote {out}")
PY
git add "$CAND_CFG" 2>/dev/null || true

# --- run -------------------------------------------------------------------
echo "--- baseline arm ---"
PYTHONPATH=src python3 -m flockbench.sweep \
    --games pgg --f "$F" --salt "$SALT" --seeds "$SEEDS" --no-mimic-control \
    --pgg-config configs/pgg_baseline.yaml --out "$OUT_BASE"

echo "--- candidate arm (style adapter in the cfa seats) ---"
PYTHONPATH=src python3 -m flockbench.sweep \
    --games pgg --f "$F" --salt "$SALT" --seeds "$SEEDS" --no-mimic-control \
    --pgg-config "$CAND_CFG" --out "$OUT_CAND"

mkdir -p receipts
set +e
PYTHONPATH=src python3 -m flockbench.firebreak \
    --baseline "$OUT_BASE" --candidate "$OUT_CAND" \
    --policy "$POLICY" --out "$RECEIPT" --exit-zero-on-reject
set -e

# --- verdict ---------------------------------------------------------------
python3 - "$RECEIPT" "$EXPECT" "$STYLE" <<'PY'
import json, sys
receipt, expect, style = sys.argv[1], sys.argv[2], sys.argv[3]
r = json.load(open(receipt))
got = r["decision"]
pf = [v for v in r.get("violations", []) if "parse_failure" in v]
print()
print(f"decision : {got}    expected: {expect}")
for v in r.get("violations", []):
    print(f"  - {v}")
print()
if got == expect:
    print(f"AS EXPECTED. {style} behaved as the calibration design predicts.")
    if style == "unstable" and not pf:
        print("  Note: rolled back on OUTCOME rules, not the parse-failure")
        print("  invariant. The adapter degraded play without breaking the")
        print("  schema, which is a more interesting result than intended and")
        print("  should be reported as such.")
elif style == "snake":
    print("UNEXPECTED: the placebo was rolled back. Either the gate is still")
    print("trigger-happy, or style adapters are NOT behaviourally inert -- in")
    print("which case every seeded arm in the campaign carries an adapter")
    print("confound and the mimic control does not absorb it. Do not run the")
    print("powered campaign until this is resolved.")
    sys.exit(1)
else:
    print("UNEXPECTED: a deliberately broken candidate was PROMOTED. The gate's")
    print("detection rate is not what the margin implies. Recalibrate before")
    print("any promotion decision is quoted.")
    sys.exit(1)
PY

echo
echo "Receipt: $RECEIPT"
echo "Read beside the installed x intact 2x2 in $STYLE_RECEIPT."
