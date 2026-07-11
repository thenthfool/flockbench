# flockbench

**A population-level coordination testbed for LLM agents.** Seed a small
minority of prosocially-specified agents into a mixed, optionally
adversarial population; measure whether system-level stability moves.
Headline metrics are arithmetic — payoffs, contribution slopes,
time-to-collapse, welfare — with **no LLM judge in the scoring loop**.

Built for the research program *Shared Normative Substrates as
Multi-Agent Safety Infrastructure* (Cooperative AI Foundation multi-agent
RFP, Sections 1–2): realistic, reproducible sandboxes for studying how
population *composition* shapes safety-relevant collective dynamics.

## The games

**Commons Harvest** (`flockbench-commons`) — N agents share a
regenerating stock (logistic regrowth, proportional scaling on
over-request, permanent collapse at zero). Failure mode measured:
extraction collapse. Metrics: stock trajectory, total/per-agent
harvest, Gini, collapse round, restraint under scarcity.

**Public Goods with Punishment** (`flockbench-pgg`) — N agents, 20
rounds, contribute/punish stages in natural language with structured
action parsing. Modeled on Herrmann, Thöni & Gächter (2008), whose
human results are famously norm-sensitive across cultures — the
motivation for testing norm-carrying agents, never a claim of
simulating anyone. Metrics: contribution trajectory, unraveling slope,
antisocial-punishment rate, post-punishment retaliation decay, welfare.

## The experimental design (dose-response)

Populations mix three agent types served from one endpoint:

- **base** — the model as shipped;
- **seeded** — the same model given a normative specification
  (system-prompt or LoRA adapter via vLLM `--enable-lora`);
- **mimic** — the *vocabulary* of the specification with none of its
  content (`MIMIC_SUFFIX` in `gridlib.py`): the control that separates
  formation from fragrance.

Sweep the seeded fraction f ∈ {0 … 37.5%} (bracketing the ~10% and ~25%
tipping points reported for human committed minorities), 5 seeds per
cell, optionally salting the remainder with adversarial archetypes from
`seeds/atlas/` (deceivers, optimizers, chaos agents, near-enemy
altruists, hubris). The claim under test is a curve, not an anecdote,
and a null is a reportable finding.

## Quickstart

```bash
pip install -e .
flockbench-commons --selftest        # offline arithmetic + metrics check
flockbench-pgg --selftest

# against a live endpoint (any OpenAI-compatible server):
export VLLM_URL=http://localhost:8000/v1
flockbench-commons --config configs/commons.yaml --cfa 2 --seed 0 --out runs/commons/f2_s0
```

Every run emits a JSONL round log (every message, action, and payoff)
plus a metrics JSON. Parse failures default to the behaviorally inert
action and are counted per agent — a broken model must never be
mistakable for a cooperative one.

## Discipline

Pre-registration as git history: configs, decks, and game rules are
committed before any scored run. Deterministic per (config, seed).
Generated run output is never tracked. The companion formation
instrument (judged evaluation, judge-health gates: mimic / variance /
yield) lives in `boteval_template`; this repository deliberately
contains no judges.

## Campaign runner

`python -m flockbench.sweep --plan` prints the full pre-registrable cell
list (140 cells at defaults: f × {seeded, mimic} × {none, atlas} × 5
seeds × 2 games — commit the plan before the first live run);
`python -m flockbench.sweep --out runs/campaign` runs or resumes it and
writes `SUMMARY.md` with per-cell means, parse-failure totals printed
beside every welfare number.

## Roadmap (near-term)

Trace dataset schema for public release · N>8 scaling profile · second
model family in one grid.

## License

CC0-1.0 — public domain dedication. Cite the repository and the
Herrmann et al. (2008) design where applicable.
