# Final RunPod session — runbook

**Written:** 2026-08-06 · **Submission:** 8 Aug 23:59 AoE · **Script:** `run_final_runpod.sh`

One serving session, four stages, ordered cheapest-first. Everything here is
judge-free: the environment's arithmetic is the referee.

---

## What changed on 6 Aug, before you run anything

Both games now request a `reasoning` span, and `max_tokens` rose 400 → 600.

That is a change to the surface the model sees, which means **runs from this
session are not comparable with the Stage Zero pilot.** This is expected and
fine — the pilot is banked in `receipts/firebreak_receipt_master.json`, stays
the published Stage Zero result, and remains reproducible via
`tools/replay_receipt.py`. The rule is only: never rerun into a pre-6-Aug
campaign directory. `run_final_runpod.sh` timestamps its own directory, so
following the script cannot violate this by accident.

Why the change was necessary: before it, both engines instructed *"Respond ONLY
with a single JSON object and nothing else."* The action **was** the entire
output. There were no rationale tokens — so the style control had nothing to
style, the span-restricted training claim had no span, and the proposal's
defence against the call's toy-games exclusion ("agents deliberate in natural
language") was true of the parser's tolerance rather than of the prompt.

The parser was hardened in the same commit (`_first_balanced_object` is now
string- and escape-aware). This matters more than it sounds: parse failures are
a **hard** Firebreak invariant, so a brace inside a rationale string would not
degrade gracefully — it would corrupt the gate's most trusted signal, in
proportion to how much prose each arm writes. That is exactly the bias the
inert-default rule exists to prevent.

---

## Setup

```bash
# on the pod
git clone <repo> flockbench && cd flockbench
pip install -e .

# serve. --enable-lora only if you are running an adapter arm; the prompted
# style control (stage 3) does NOT need one.
vllm serve Qwen/Qwen2.5-7B-Instruct \
    --port 8000 --max-model-len 8192 \
    --enable-lora --lora-modules cfa=/workspace/adapters/cfa

export VLLM_URL=http://localhost:8000/v1
```

Then:

```bash
bash run_final_runpod.sh                      # all four stages
STAGES=smoke,aa bash run_final_runpod.sh      # just the calibration
AA_SEEDS=25 bash run_final_runpod.sh          # 50 paired cells instead of 30
```

Everything is resumable — a cell whose `metrics.json` exists is skipped, so if
the pod dies, rerun the identical command.

---

## The four stages, and why the order is load-bearing

Each stage can invalidate the next. Do not reorder to get the interesting run
started first; the interesting run is uninterpretable without its predecessors.

### 1 · Smoke — one live cell, ~2 minutes

Does the endpoint answer, does the `reasoning` span come back non-empty, are
parse failures zero?

**If parse failures are non-zero, stop.** The likely cause is the rationale span
overrunning the 600-token budget, which the model will show as
`finish_reason: length`. Truncation and malformed output are different failures
with the same symptom, and spending a session without separating them wastes
the session.

### 2 · A/A — the gate's false-rejection rate, ~30 cells

At seeded fraction *f* = 0 no agent occupies the `cfa` role, and
`pgg_baseline.yaml` / `pgg_candidate.yaml` differ *only* in what that role maps
to. So the two arms are the same population and every difference is noise. An
exact A/A on real rollouts, needing no new machinery.

**A rollback here voids everything.** If the gate rejects a campaign in which
both arms are identical, its false-rejection rate is not what offline
calibration predicted, and no promotion decision made under that policy is
valid — including ones already recorded. The script stops rather than continuing.

Offline, resampling the pilot's own deltas:

| policy | P(roll back \| identical) n=30 | n=60 | n=140 |
|---|---|---|---|
| `pilot-20260801` (overlap rules) | 1.000 | 1.000 | 1.000 |
| `example` (v2, superiority test) | 1.000 | 1.000 | 1.000 |
| `v3-noninferiority` (default) | 0.076 | 0.015 | 0.000 |

v3 is the default for this reason, and **it is not valid at n = 30** — two rules
calibrated to 3% and 5% individually union to ~8%. At `AA_SEEDS=15` × 2 salt you
get exactly 30 paired cells, matching the pilot's n for comparability, and you
should read a single rollback at that size as weak evidence. `AA_SEEDS=30` (60
cells) is where the policy's declared minimum is met. If the clock allows, run it.

### 3 · Style controls — the other error rate, ~60 cells

Prompted, so **no training run is required**. `--style-arms snake,unstable`
seats the control agents with a style suffix instead of the mimic suffix; seat
arithmetic is identical, so the only thing that varies is what those seats were
told.

The two ends carry **opposite predictions, committed in advance**:

| arm | expectation | what a surprise means |
|---|---|---|
| `style_snake` | installs cleanly, game-inert → gate **promotes** | if rolled back: either the gate is still trigger-happy, or adapters are *not* inert — in which case every seeded arm carries a confound the mimic control cannot absorb, and the powered campaign should not run |
| `style_unstable` | degrades competence → gate **rolls back**, ideally on the parse-failure invariant | if promoted: the gate cannot detect a candidate broken on purpose, so its rejections carry no information |

The stage prints an *installed* × *intact* table per cell — is the rationale
styled, and is the action still valid JSON of the right type. The
span-restricted claim is that the yes-yes cell is reachable, and this is where
that is measured. `style_conformant()` in `gridlib.py` is the regex; no judge.

### 4 · Dose-response — the rest of the budget

Standard sweep across both games. Writes `SUMMARY.md` with per-cell means and
parse-failure totals printed beside every welfare number.

This stage is the one to truncate if the clock runs out. Stages 2 and 3 are what
the proposal's Phase 0 claims rest on; stage 4 is a preview of funded work and
the proposal does not depend on it landing.

---

## Guardrails already in the script

- **Refuses to run on a dirty tree.** Pre-registration is git history; a scored
  run against uncommitted code has no provenance. The commit SHA is written to
  `$CAMP/COMMIT`.
- **Refuses a policy that constrains nothing.** `configs/firebreak.pgg.example.yaml`
  was silently *unloadable* for five days — `load_policy`'s whitelist omitted
  `max_p_value`, and the tests built `MetricRule` directly so CI never noticed.
  A two-second check beats discovering it after the campaign.
- **Refuses an endpoint that does not serve the model it was told to use.**
  Otherwise a candidate arm quietly becomes a second baseline arm and the
  comparison is vacuous.
- Runs both offline test suites before spending a GPU-second.

---

## Before you kill the pod

`runs/` is gitignored and the pod is ephemeral.

```bash
tar czf final_${STAMP}.tar.gz runs/final_${STAMP} receipts/aa_${STAMP}.json
```

Receipts are self-contained — they embed the fully resolved policy and every
paired cell — so even if the run directories are lost, the decisions stay
auditable:

```bash
python tools/replay_receipt.py receipts/aa_${STAMP}.json
```

That property is the reason the Stage Zero pilot is still reportable at all,
after its own run directories went away.

---

## What to put in the proposal afterwards

| §2 location | replace with |
|---|---|
| "resampled from the pilot's own deltas" | the measured live A/A rate, and drop the hedge |
| "The live f = 0 campaign is specified, committed and runnable" | "run on \<date\>, n = \<cells\>, gate passed" |
| "Both error rates, not just one" | the measured detection rate from stage 3 |
| §4 Phase 0 | move A/A and the prompted style control from funded work to **complete at submission** |
| §6 compute | recompute the per-cell GPU-hour figure from this session's wall time rather than the 1.5 hr estimate |

If stage 2 or 3 produces an unexpected result, that is reportable as-is and does
not need rescuing. A promotion gate that ships with a measured error rate is a
different artifact from one that ships with plausible thresholds, and the
measurement is the contribution whichever way it lands.
