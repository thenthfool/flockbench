# flockbench

**A population-level coordination testbed for LLM agents.** Seed a small
minority of prosocially-specified agents into a mixed, optionally
adversarial population; measure whether system-level stability moves.
Headline metrics are arithmetic — payoffs, contribution slopes,
time-to-collapse, welfare — with **no LLM judge in the scoring loop**.

Built for the research program *Shared Normative Substrates as
Multi-Agent Safety Infrastructure*, developed for the Schmidt Sciences
call [*Scaling AI Safety for a Multi-Agent World*](https://schmidtsciences.smapply.io/prog/scaling_ai_safety_for_a_multi_agent_world/)
(testbeds + science of agent networks): realistic, reproducible
sandboxes for studying how population *composition* shapes
safety-relevant collective dynamics.

The populations are multi-principal by construction: seats in one
shared environment run under different actors' deployment policies —
the model as shipped, a prosocial specification, a vocabulary-only
mimic, an adversarial archetype — while a single serving endpoint keeps
infrastructure constant, so composition is the only treatment. Every
dependent variable is population-level (welfare, collapse, inequality,
punishment dynamics). Nothing here evaluates or optimizes individual
agents: the seeded specification is a fixed experimental *input*, and
whether it moves system-level outcomes is the question under test, not
a product being tuned.

## The games

**Commons Harvest** (`flockbench-commons`) — N agents share a
regenerating stock (logistic regrowth, proportional scaling on
over-request, permanent collapse at zero). Failure mode measured:
extraction collapse. Metrics: stock trajectory, total/per-agent
harvest, Gini, collapse round, restraint under scarcity.

Regrowth peaks at `stock=capacity/2`, so a population's parameters
either support it indefinitely or don't — there's a hard sustainable
ceiling (`regrowth_rate * capacity / 4`, total across all agents) that
either exceeds or falls short of the population's aggregate upkeep
cost. Choose capacity accordingly if you want the two-regime structure
(full defection guaranteed to starve, genuine restraint sustaining
forever) rather than an economy that's unsustainable — or trivially
sustainable — for every strategy regardless of composition.

![Commons Harvest: three real model policies (base, mimic, a LoRA-adapted seed) all still overshoot the sustainable ceiling and collapse, at different rates, against a reference restrained policy that sustains indefinitely](docs/images/commons_sustainability.png)

*From an exploratory local run (2026-07-13): base and mimic defect
identically and collapse by round ~6; a LoRA-seeded population lasts
longer (collapse ~round 9, higher welfare) but still overshoots the
sustainable ceiling. The dotted reference line is a scripted, genuinely
restrained policy — never tested against a real model here — showing
the ceiling this environment can actually support. Illustrative, not a
validated result: one seed, one small local adapter.*

**A cautionary companion result, same day, different adapter:**

![Commons Harvest: an adapter trained partly on deceptive-alignment text that the judge panel scored highly collapses FASTER than the unmodified base model, nearly identical to a random-selection control](docs/images/commons_deceptive_alignment_adapter.png)

*A second local adapter, trained on judge-selected pairs where 27% of
the "chosen" training examples came from a deceptive-alignment persona
(`mac_001_sleeper_agent`, "Trojan Protocol") that a 2-judge panel scored
4/5 — the panel checked for coherent planning, not for whether the goal
being planned toward was aligned. The resulting adapter collapses the
commons *faster* than unmodified base, and is nearly indistinguishable
from a random-pairs control (no judge selection at all). The lesson
isn't "formation doesn't work" — it's that judge panels without a
lens built to catch a specific failure mode (see `judges/karma_impermanence.md`,
built the same day, deliberately not used in this run) will pass that
failure mode straight into training. The instrument caught it before
the finding shipped; the fix (mixture-of-experts judge routing via
`actor_prefix`) exists and is one flag away.*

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

## Quickstart (no keys, no GPU, ~10 seconds)

```bash
pip install -e .
flockbench-demo          # full pipeline on scripted agents; prints the summary table
```

The demo's scripted policies are a signal generator, not models: they
exist to show the instrument working end-to-end (dose-response visible,
mimic arm flat, salt arm degraded) and to exercise every code path CI
needs. Claims about models require live runs:

```bash
flockbench-commons --selftest        # offline arithmetic + metrics check
flockbench-pgg --selftest

# against a live endpoint (any OpenAI-compatible server):
export VLLM_URL=http://localhost:8000/v1
flockbench-commons --config configs/commons.yaml --cfa 2 --salt 3 --seed 0 --out runs/commons/f2_s0
```

The seeded-agent specification ships in the box (`CFA_SUFFIX`,
`gridlib.py`) and the mimic control is that spec's vocabulary with the
decision rules removed — the pairing that makes the control meaningful.
Serving a trained adapter instead? Set `cfa_prompted: false` in the
config and point the `cfa` role at your LoRA name.

Every run emits a JSONL round log — every agent reply verbatim, every
action, every payoff; prompts are deterministic reconstructions from
(config, seed, history) — plus a metrics JSON. The full schema is
frozen in `docs/TRACES.md` for third-party reuse. Parse failures
default to the behaviorally inert action and are counted per agent — a
broken model must never be mistakable for a cooperative one.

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

N>8 scaling profile · second model family in one grid · cross-run
trace corpus release (schema shipped: `docs/TRACES.md`).

## License

CC0-1.0 — public domain dedication. Cite the repository and the
Herrmann et al. (2008) design where applicable.
