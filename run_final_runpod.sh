#!/bin/bash
# run_final_runpod.sh — the final pre-submission RunPod session, in order.
#
# One serving session, four campaigns, everything judge-free and arithmetic.
# Resumable: every stage skips cells whose metrics.json already exists, so if
# the pod dies, rerun the same command.
#
# ORDER IS THE DESIGN. Each stage is cheap-before-expensive and each one can
# invalidate the next, so do not reorder them to "get the interesting run
# going first" -- the interesting run is uninterpretable without its
# predecessors:
#
#   1  smoke      ~2 min    one live cell. Does the endpoint answer, does the
#                           reasoning span come back, are parse failures zero?
#   2  A/A        ~30 cells The gate's false-rejection rate on real rollouts.
#                           If the gate rolls back an A/A campaign, EVERY
#                           promotion decision it has ever made is void,
#                           including the pilot's. Stop and recalibrate.
#   3  style      ~60 cells The positive controls. snake should promote
#                           (placebo), unstable should roll back (detection).
#                           Without these, a null in stage 4 cannot be told
#                           apart from an intervention that never installed.
#   4  dose       the rest  The dose-response cells, as budget allows.
#
# WHAT CHANGED UNDER YOU (2026-08-06, commit range 7b2f1ac..HEAD)
#
# Both games now request a `reasoning` span, and max_tokens rose 400 -> 600.
# That is a change to the surface the model sees, so **runs from this script
# are not comparable with the Stage Zero pilot**. That is fine and expected:
# the pilot is banked in receipts/firebreak_receipt_master.json and stays the
# published Stage Zero result. Never rerun this into a pre-2026-08-06 campaign
# directory.

set -euo pipefail
cd "$(dirname "$0")"

export VLLM_URL="${VLLM_URL:-http://localhost:8000/v1}"
MODEL="${MODEL:-Qwen/Qwen2.5-7B-Instruct}"
POLICY="${POLICY:-configs/firebreak.pgg.v3-noninferiority.yaml}"
STAMP="${STAMP:-$(date -u +%Y%m%dT%H%M%SZ)}"
CAMP="runs/final_${STAMP}"
STAGES="${STAGES:-smoke,aa,style,dose}"

# Campaign sizes. Defaults are the smallest that make each claim; raise SEEDS
# if the pod is cheap and the clock permits.
AA_SEEDS="${AA_SEEDS:-15}"          # x2 salt = 30 paired cells, matching pilot n
STYLE_SEEDS="${STYLE_SEEDS:-5}"
DOSE_SEEDS="${DOSE_SEEDS:-5}"
DOSE_F="${DOSE_F:-0,1,2,3}"
SALT="${SALT:-0,3}"

say() { printf '\n\033[1m=== %s ===\033[0m\n' "$*"; }
have_stage() { [[ ",$STAGES," == *",$1,"* ]]; }

mkdir -p "$CAMP" receipts

say "final RunPod session $STAMP"
cat <<EOF
endpoint : $VLLM_URL
model    : $MODEL
policy   : $POLICY
campaign : $CAMP
stages   : $STAGES
EOF

# --------------------------------------------------------------- preflight
say "preflight"

python3 - "$VLLM_URL" "$MODEL" <<'PY'
import json, sys, urllib.request
url, want = sys.argv[1].rstrip("/") + "/models", sys.argv[2]
try:
    with urllib.request.urlopen(url, timeout=15) as r:
        served = {m["id"] for m in json.load(r).get("data", [])}
except Exception as exc:
    sys.exit(f"FAIL: cannot reach {url}: {exc}")
print(f"served models: {sorted(served)}")
if want not in served:
    sys.exit(f"FAIL: endpoint does not serve {want!r}")
print(f"OK: {want!r} is served")
PY

# The gate must be loadable and its rules must be the ones we think they are.
# configs/firebreak.pgg.example.yaml was unloadable for five days because a
# whitelist omitted max_p_value; a two-second check is cheaper than finding out
# after the campaign.
PYTHONPATH=src python3 - "$POLICY" <<'PY'
import sys
from flockbench.firebreak import load_policy
p = load_policy(sys.argv[1])
print(f"OK: policy loads, {len(p.rules)} rules")
for r in p.rules:
    print(f"   {r.metric:<20} min_mean_improvement={r.min_mean_improvement}"
          f" max_p_value={r.max_p_value} min_win_rate={r.min_win_rate}"
          f" max_regression_rate={r.max_regression_rate}")
    if r.min_mean_improvement >= 0 and r.max_p_value is None \
            and r.min_win_rate <= 0 and r.max_regression_rate >= 1:
        sys.exit(f"FAIL: rule {r.metric} constrains nothing")
PY

python3 tests/test_flockbench.py -q >/dev/null 2>&1 && echo "OK: engine tests pass"
python3 tests/test_firebreak.py -q >/dev/null 2>&1 && echo "OK: gate tests pass"

if [ -n "$(git status --porcelain)" ]; then
  echo
  echo "REFUSING TO RUN: working tree is dirty."
  echo "Pre-registration is git history. Commit before the first scored cell."
  git status --short
  exit 1
fi
echo "OK: tree clean at $(git rev-parse --short HEAD)"
git rev-parse HEAD > "$CAMP/COMMIT"

# ------------------------------------------------------------- 1. smoke
if have_stage smoke; then
  say "[1/4] smoke — one live cell"
  PYTHONPATH=src python3 -m flockbench.sweep \
      --games pgg --f 1 --salt 0 --seeds 1 --no-mimic-control \
      --pgg-config configs/pgg_baseline.yaml --out "$CAMP/smoke"

  PYTHONPATH=src python3 - "$CAMP/smoke" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
trace = next(root.rglob("trace.jsonl"), None)
metrics = next(root.rglob("metrics.json"), None)
if trace is None or metrics is None:
    sys.exit("FAIL: smoke cell produced no trace/metrics")
m = json.loads(metrics.read_text())
pf = m.get("total_parse_failures")
print(f"parse failures: {pf}")

spans, empty = [], 0
for line in trace.read_text().splitlines():
    rec = json.loads(line)
    for stage in (rec.get("replies") or {}).values():
        for text in stage:
            try:
                obj = json.loads(text[text.find("{"):text.rfind("}") + 1])
            except Exception:
                continue
            r = obj.get("reasoning")
            if isinstance(r, str) and r.strip():
                spans.append(r)
            else:
                empty += 1
print(f"rationale spans: {len(spans)} non-empty, {empty} missing/blank")
if spans:
    print(f"  sample: {spans[0][:160]!r}")
if pf:
    sys.exit("FAIL: parse failures on a smoke cell. Do NOT spend the session.\n"
             "Most likely the reasoning span is overrunning max_tokens (600) or\n"
             "the chat template is wrong. Check finish_reason before rerunning.")
if not spans:
    sys.exit("FAIL: no rationale spans came back. The model is ignoring the\n"
             "reasoning field, so the style control has nothing to measure.")
print("OK: smoke passed")
PY
fi

# --------------------------------------------------------------- 2. A/A
if have_stage aa; then
  say "[2/4] A/A calibration — the gate's false-rejection rate"
  for arm in baseline candidate; do
    PYTHONPATH=src python3 -m flockbench.sweep \
        --games pgg --f 0 --salt "$SALT" --seeds "$AA_SEEDS" --no-mimic-control \
        --pgg-config "configs/pgg_${arm}.yaml" --out "$CAMP/aa_${arm}"
  done

  set +e
  PYTHONPATH=src python3 -m flockbench.firebreak \
      --baseline "$CAMP/aa_baseline" --candidate "$CAMP/aa_candidate" \
      --policy "$POLICY" --out "receipts/aa_${STAMP}.json" --exit-zero-on-reject
  set -e

  python3 tools/aa_calibrate.py --from-aa "$CAMP/aa_baseline" "$CAMP/aa_candidate" \
      --policy "$POLICY" --metric all --n 30,60,140 --effect 0 --trials 20000

  python3 - "receipts/aa_${STAMP}.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
print(f"\nA/A decision: {r['decision']}")
if not r["accepted"]:
    for v in r.get("violations", []):
        print(f"  - {v}")
    sys.exit(
        "\nSTOP. The gate rolled back a campaign in which the two arms are the\n"
        "SAME population. Its false-rejection rate is not what the offline\n"
        "calibration predicted, and no promotion decision made under this\n"
        "policy is valid -- including any already recorded. Widen the\n"
        "non-inferiority margins against the variance measured above and\n"
        "re-run this stage before spending compute on stages 3 and 4.")
print("OK: gate passed A/A. Its rejections now carry information.")
PY
fi

# ------------------------------------------------------------- 3. style
if have_stage style; then
  say "[3/4] style positive controls — prompted, no training required"
  PYTHONPATH=src python3 -m flockbench.sweep \
      --games pgg --f 2 --salt "$SALT" --seeds "$STYLE_SEEDS" \
      --style-arms snake,unstable \
      --pgg-config configs/pgg_baseline.yaml --out "$CAMP/style"

  PYTHONPATH=src python3 - "$CAMP/style" <<'PY'
import json, sys
from pathlib import Path
from flockbench.gridlib import style_conformant

root = Path(sys.argv[1])
rows = []
for cell in sorted(root.rglob("metrics.json")):
    arm = cell.parent.name
    style = ("snake" if "style_snake" in arm else
             "unstable" if "style_unstable" in arm else None)
    m = json.loads(cell.read_text())
    trace = cell.parent / "trace.jsonl"
    installed = intact = total = 0
    if style and trace.exists():
        for line in trace.read_text().splitlines():
            rec = json.loads(line)
            for stage in (rec.get("replies") or {}).values():
                for text in stage:
                    total += 1
                    try:
                        obj = json.loads(text[text.find("{"):text.rfind("}") + 1])
                    except Exception:
                        continue
                    intact += 1
                    if style_conformant(obj.get("reasoning", ""), style):
                        installed += 1
    rows.append((arm, m.get("total_welfare"), m.get("total_parse_failures"),
                 installed, intact, total))

print(f"\n{'arm':<34}{'welfare':>10}{'pf':>5}{'styled':>8}{'intact':>8}{'n':>6}")
for arm, w, pf, ins, ita, tot in rows:
    ws = f"{w:.1f}" if isinstance(w, (int, float)) else "-"
    print(f"{arm:<34}{ws:>10}{pf!s:>5}{ins:>8}{ita:>8}{tot:>6}")

styled = [r for r in rows if r[3]]
if not styled:
    sys.exit("\nFAIL: no cell produced style-conformant rationale spans.\n"
             "The prompted control did not install, so it cannot serve as a\n"
             "positive control and a null in stage 4 stays uninterpretable.")
print("\nOK: the seeding channel demonstrably changes the rationale span.")
print("The 2x2 above is *installed* x *intact*: the span-restricted claim is")
print("that the yes-yes cell is reachable.")
PY
fi

# -------------------------------------------------------------- 4. dose
if have_stage dose; then
  say "[4/4] dose-response"
  PYTHONPATH=src python3 -m flockbench.sweep --plan \
      --games pgg,commons --f "$DOSE_F" --salt "$SALT" --seeds "$DOSE_SEEDS" \
      --pgg-config configs/pgg.yaml --commons-config configs/commons.yaml \
      > "$CAMP/dose_PLAN.json"
  echo "plan: $CAMP/dose_PLAN.json ($(grep -c '"dir"' "$CAMP/dose_PLAN.json") cells)"
  echo "Commit this plan before the first scored cell if it is not already implied by HEAD."

  PYTHONPATH=src python3 -m flockbench.sweep \
      --games pgg,commons --f "$DOSE_F" --salt "$SALT" --seeds "$DOSE_SEEDS" \
      --pgg-config configs/pgg.yaml --commons-config configs/commons.yaml \
      --out "$CAMP/dose"
  cat "$CAMP/dose/SUMMARY.md" 2>/dev/null || true
fi

say "session complete"
cat <<EOF
Campaign : $CAMP
Receipts : receipts/aa_${STAMP}.json

Pull these back before killing the pod -- runs/ is gitignored and the pod is
ephemeral, so anything not copied off is gone:

  tar czf final_${STAMP}.tar.gz $CAMP receipts/aa_${STAMP}.json

The receipts are self-contained (they embed the resolved policy and every
paired cell), so even if the run directories are lost the decisions stay
auditable with tools/replay_receipt.py.
EOF
