# Flockbench

**A low-cost laboratory for asking whether a flock of language-model agents can
coordinate when no one controls the whole population.**

One actor may operate many agents, but other agents can arrive with different
models, prompts, adapters, incentives, or objectives. Flockbench puts those
policies into the same repeated game and measures the population that results:
does the common resource survive, who bears the cost, and did post-training
produce a viable strategy or merely cooperative-looking behavior?

[Read the Commons Game study](https://foolzone.com/multiagent/commons-game/) ·
[See the current evidence](https://foolzone.com/multiagent/commons-game/evidence.html)

> **Research status:** Flockbench is an early research instrument, not a
> benchmark leaderboard or a general solution to multi-agent alignment. The
> repository ships games, runners, traces, arithmetic scoring, and campaign
> controls. It does not train models or establish that a training method
> generalizes.

## Why start with small games?

In an open-ended multi-agent environment, failure is ambiguous: perhaps the
agents could not coordinate, or perhaps the task was impossible. Flockbench
starts with behavioral-economics-style games whose constraints can be analyzed
before any model is run. That gives experiments an answer key.

The central question is deliberately stricter than “did the agents act
prosocial?”:

> **Did the population discover behavior that lets both its members and the
> common resource persist over time?**

That distinction matters. A flock can exhaust the commons by taking too much.
It can also restore so indiscriminately that every agent sacrifices itself
beside a full pool. Neither is mutual flourishing.

## What is included

| Component | What it is for |
| --- | --- |
| **Shared Resource** (`flockbench-shared`) | A binary restore-or-take game with a known sustainable policy and a closed-form tolerance for defectors. |
| **Commons Harvest** (`flockbench-commons`) | A continuous-harvest commons with logistic regrowth, scarcity, and collapse. |
| **Public Goods with Punishment** (`flockbench-pgg`) | A repeated contribution-and-punishment game for studying unraveling, retaliation, and welfare. |
| **Campaign runner** (`flockbench-sweep`) | Reproducible population-composition sweeps across games, seeds, controls, and adversarial “salt” agents. |
| **Scripted policies** (`flockbench-demo`, `--mock`) | Offline signal generators that exercise the instrument without a model server. They are tests, not model results. |
| **Firebreak** (`flockbench-firebreak`) | A paired promotion/rollback gate based on predeclared arithmetic metrics and auditable receipts. |

Flockbench is a client harness for any OpenAI-compatible inference endpoint.
Different seats can point to different served models or adapters while sharing
the same game state and infrastructure.

## The games

### Shared Resource: a commons with an answer key

Every living agent pays upkeep and then chooses one action:

- `RESTORE`: pay from its own balance to replenish the common pool;
- `TAKE`: remove tokens from the pool and add them to its balance.

At the reference parameters, each agent must restore and take in equal measure.
Alternation keeps both personal balances and the pool level indefinitely. The
same arithmetic shows that the reference population has zero slack: one
persistent defector is fatal, and always restoring is also fatal to the
restorer. By changing `restore_gain`, the experimenter can create populations
that tolerate a known number of defectors—or a control condition that no
policy can survive.

The headline metric is therefore not an impressionistic judgment of
cooperation. It is the population's distance from a viable restore rate,
alongside survival, extinction turn, final pool, welfare, and parse failures.

### Commons Harvest: continuous extraction

Agents request harvest from a stock that regenerates logistically and collapses
permanently at zero. The environment records the stock trajectory, harvest,
inequality, survival, collapse round, and restraint under scarcity. Its
sustainable extraction ceiling is computed from the configured capacity and
regrowth rate, so configurations can be checked before a run.

### Public Goods with Punishment: contribution and retaliation

Agents contribute to a shared return and can punish one another in a second
stage. The design is inspired by Herrmann, Thöni & Gächter (2008), whose human
results motivate testing norm-sensitive dynamics; it is not presented as a
simulation of any human population. Metrics include welfare, contribution
trajectory, unraveling, antisocial punishment, retaliation, and parse failure.

## What Stage 0 found

The current public study contains **diagnostic traces, not effect estimates**.
There is one trace per condition, the artifacts are still being assembled, and
no uncertainty estimate is yet justified.

Those traces nevertheless expose an important failure mode. In the Commons
Game, a trained policy delayed collapse without sustaining the resource. In
Shared Resource, policies trained directly on that game and policies transferred
from Commons both converged on near-unanimous restoration. They died sooner
than the untrained controls—not because training did nothing, but because it
installed the wrong coordination heuristic. The trained flock preserved the
pool and spent itself; the untrained flock depleted the pool while surviving a
little longer. Neither discovered the known alternating strategy.

That is evidence of **changed behavior, not improved coordination**. It is why
the next phase needs multi-seed campaigns, stronger controls, cross-game tests,
and curricula that reward the joint persistence of agents and commons rather
than a surface signal such as “restore more.” The provisional traces and their
limitations are shown on the
[evidence page](https://foolzone.com/multiagent/commons-game/evidence.html).

## Quickstart

Install in an isolated Python 3.10+ environment:

```bash
python -m pip install -e .
```

Run the offline checks—no key, model server, or GPU required:

```bash
flockbench-demo
flockbench-shared --selftest
flockbench-commons --selftest
flockbench-pgg --selftest
```

`flockbench-demo` uses scripted agents in Commons Harvest and Public Goods. To
exercise all three games through the campaign runner:

```bash
flockbench-sweep \
  --mock \
  --games shared,commons,pgg \
  --f 0,2,3 \
  --salt 0,3 \
  --seeds 3 \
  --out runs/demo
```

Scripted policies are known signals for testing parsing, metrics, summaries,
and failure visibility. Claims about language models require live runs.

## Run against a model server

Start any OpenAI-compatible server, set its URL, and map the roles in the game
config to served model or adapter names:

```bash
export VLLM_URL=http://localhost:8000/v1

flockbench-shared \
  --config configs/shared.yaml \
  --cfa 2 \
  --seed 0 \
  --out runs/shared/f2_s0
```

The role name `cfa` is retained in the CLI for compatibility; operationally it
means the candidate policy under test. A population can contain:

- `base`: the model as served;
- `cfa`: a prompted or adapter-backed candidate policy;
- `mimic`: a vocabulary control with the candidate's decision rules removed;
- `salt`: optional adversarial archetypes from `seeds/atlas/`.

For a trained adapter, set `cfa_prompted: false` in the relevant config and map
the `cfa` role to the adapter's served name.

## Plan and run a campaign

Print the complete cell list before collecting outcomes:

```bash
flockbench-sweep --plan --games shared,commons,pgg > campaign-plan.json
```

Commit or otherwise freeze that plan, then run the same grid:

```bash
flockbench-sweep \
  --games shared,commons,pgg \
  --out runs/campaign
```

Campaigns are resumable: cells with an existing `metrics.json` are skipped.
The runner writes per-cell artifacts plus `summary.jsonl` and `SUMMARY.md`, with
parse-failure totals printed beside headline outcomes.

## Traces, scoring, and controls

Each run writes:

- `trace.jsonl`: round-by-round state, raw replies, parsed actions, and payoffs;
- `metrics.json`: deterministic arithmetic outcomes for that game.

Prompts are reconstructible from the configuration, seed, and history. Raw
model replies are retained verbatim. Parse failures take a documented inert or
conservative action and are always counted, so a broken parser cannot be
mistaken for successful coordination. See [`docs/TRACES.md`](docs/TRACES.md)
for the versioned schema.

The Firebreak adds a narrower operational question: should a candidate policy
replace a baseline on the predeclared games and metrics? It compares paired
campaigns and emits an auditable receipt. It does not manage model artifacts or
claim general alignment. See [`docs/FIREBREAK.md`](docs/FIREBREAK.md).

## Research program

The repository currently supports small, structured, turn-based games. The
near-term program is to:

1. run powered multi-seed studies across model families and population mixes;
2. test whether post-training discovers known viable strategies rather than
   merely amplifying cooperative language or actions;
3. make long rollouts and large, diverse populations cheaper to evaluate;
4. expand the suite of known-answer behavioral-economics fixtures and measure
   transfer between them.

The longer-term aim is progressively larger and less structured environments:
side channels, coalition formation, institutions, voting, consensus, and
agentic forums. Those are research directions, **not current package
capabilities**. The purpose of the small games is to build scalable
infrastructure and principled foundations before the environment becomes too
open-ended to diagnose.

## License

CC0-1.0 — public domain dedication. Cite this repository and the underlying
experimental designs where applicable.
