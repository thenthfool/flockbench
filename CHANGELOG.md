# FlockBench Changelog

## [Unreleased]
### Added — rationale span and positive controls (2026-08-06, W0.3–W0.5)
- **Both games now request a `reasoning` span** (trace schema v1.1). Previously both
  engines instructed "Respond ONLY with a single JSON object and nothing else", so the
  action *was* the whole output: no rationale tokens existed. Three claims depended on
  a span that was not there — the style positive control had nothing to style, the
  span-restricted training claim had no span, and "agents deliberate in natural
  language" described the parser's tolerance rather than the prompt. `max_tokens`
  400 → 600, shared between span and action. **Runs after this are not comparable with
  the Stage Zero pilot**, which stays banked and reportable as v1.
- **`STYLE_SUFFIX_SNAKE` / `STYLE_SUFFIX_UNSTABLE` + `--style-arms snake,unstable`.**
  Prompted positive controls, no training run required. They occupy the control seats
  with identical seat arithmetic to the mimic arm, so the only thing that varies is
  which suffix those seats receive. `gridlib.style_conformant()` checks installation by
  regex — no judge. Without a positive control, a null on prosociality cannot be told
  apart from an intervention that never installed.
- `Game(..., control_role=...)` and `gridlib.ROLE_SUFFIXES`, so engines and the sweep
  agree on arm vocabulary in one place.
- `run_final_runpod.sh` + `docs/RUNPOD_FINAL.md`: the ordered, resumable pre-submission
  session — smoke, A/A, style controls, dose-response. Refuses to run on a dirty tree
  (pre-registration is git history), on a policy that constrains nothing, or against an
  endpoint that does not serve the model it was told to use.

### Fixed
- `gridlib._first_balanced_object` counted braces with no string or escape awareness.
  Safe while actions were the entire output; wrong the moment a rationale span carries
  free text, since a `{` inside a string unbalances the count. Parse failures are a hard
  Firebreak invariant, so this would not have degraded gracefully — it would have
  corrupted the gate's most trusted signal in proportion to how much prose each arm
  writes, which is precisely the bias the inert-default rule exists to prevent.
- `sweep.build_cells` reads the new style axis via `getattr`, so args objects built by
  hand against the older plan surface keep working.

### Fixed (earlier)
- `flockbench.firebreak`: `load_policy`'s field whitelist omitted `max_p_value`, so
  every policy YAML using the significance test raised
  `FirebreakError: rule 0 has unknown fields: ['max_p_value']`. The shipped
  `configs/firebreak.pgg.example.yaml` was unloadable. The unit tests built
  `MetricRule` directly and never round-tripped YAML, so CI stayed green. Added a
  regression test that enumerates the dataclass rather than restating the list, and
  one asserting every shipped `configs/firebreak*.yaml` loads.

### Added
- `tools/replay_receipt.py`: recompute a Firebreak decision and its statistics from
  the receipt alone. Receipts embed both the resolved policy and every paired cell,
  so a decision stays auditable after its (untracked) run directories are gone.
  `--check-policy` asserts a policy YAML resolves to exactly the recorded policy.
- `tools/aa_calibrate.py`: measure a policy's false-rejection rate rather than assume
  it, offline from a receipt or from a real A/A campaign pair. `--metric all` gives
  the campaign-level rate, which is the one that matters: a campaign rolls back if
  any rule fires, so per-rule calibration is not campaign calibration.
- `configs/firebreak.pgg.pilot-20260801.yaml`: the policy that actually produced
  `receipts/firebreak_receipt_master.json`, reconstructed from the receipt's embedded
  policy block and machine-verified against it. Committed as an audit record; it is
  known-miscalibrated and is not a recommended contract.
- `configs/firebreak.pgg.v3-noninferiority.yaml`: a gate that passes A/A. Reframes
  promotion as non-inferiority — `min_mean_improvement` negative, a tolerated-harm
  margin — because a promotion gate asks "is this swap safe to ship", not "is this
  candidate better". Only the second question makes an identical clone a failure.
- `receipts/aa_calibration.md`: measured error rates for all three policies.
- `run_aa_calibration.sh`: the f=0 A/A campaign, with preflight checks that the two
  configs differ only in the `cfa` role mapping and that the endpoint actually serves
  the adapter — otherwise the candidate arm is a second baseline and the A/A is
  vacuous.
- `run_style_detection.sh`: the detection half of calibration, bridging
  `continuous_judge`'s style adapters into a paired flockbench campaign. The two ends
  of the ladder carry opposite pre-committed predictions — `snake_case` should be
  promoted (placebo: a changed model that is game-inert), `uNsTaBlE_-0-_CaSe` should be
  rolled back (detection: a candidate broken on purpose) — and the script asserts them,
  so an unexpected verdict halts rather than being absorbed. Preflights refuse to spend
  game compute unless the style receipt shows the adapter actually installed.

### Changed
- `flockbench.firebreak`: Added `max_p_value` to `MetricRule` and a simple one-sided binomial test to ensure win rates are statistically significant.
- `flockbench.firebreak`: Separated the single `tolerance` parameter in `MetricRule` into `pair_tolerance` (for counting wins/regressions) and `mean_tolerance` (for evaluating the aggregate mean improvement). This resolves a statistical conflation where large pair-level tolerances artificially inflated mean outcomes.
- `flockbench.firebreak`: Added `null_default` parameter to `MetricRule`. Metrics missing from a cell's evaluation (e.g., `antisocial_punishment_share` when no punishment occurs) will now gracefully fall back to this default rather than throwing an exception and failing the Firebreak audit.
- `flockbench.firebreak`: Added `max_total_parse_failure_increase` to `FirebreakPolicy` to support campaign-wide boundaries, instead of solely relying on the zero-tolerance `max_parse_failure_increase_per_cell` per-cell check.
