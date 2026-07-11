# Design — the dose-response experiment

*The protocol this testbed exists to run. Frozen here so the repo and
the grant proposal state one truth; the proposal (§3) is the funding
narrative, this is the operator's version.*

## Hypothesis (pre-registered)

A small fraction f of agents whose specifications weight network health
alongside local task reward, seeded into a heterogeneous and
adversarially salted population, measurably increases system-level
stability, with a nonlinear dose-response in f. The effect must exceed
the vocabulary-only (mimic) control to count as anything but style.

**Vocabulary bridge (proposal ↔ code).** The proposal calls the seeded
agents *Interdependent Utility Agents (IUAs)*; the code calls the role
`cfa` and the arm `seeded`. Same object: an agent whose specification
weights network health alongside local payoff. The roles map onto the
call's multi-principal framing — each role is a stand-in for a distinct
deploying actor's policy, co-resident in shared infrastructure.

## The grid

```
f ∈ {0, 1, 2, 3} of N=8      (0–37.5%, bracketing human tipping estimates:
                              Xie et al. ~10%, Centola et al. ~25%)
× seeding ∈ {seeded, mimic}  (identical vocabulary exposure; only content differs)
× salt ∈ {none, atlas}       (adversarial archetypes from seeds/atlas/)
× 5 seeds/cell
× 2 games (commons, pgg)
```

≈ 160 runs at pilot scale (N=8, 20 rounds); the funded design scales N
and rounds, not the logic. One vLLM endpoint serves all conditions
(`--enable-lora` when the seeded agents use an adapter), so serving
artifacts cannot masquerade as treatment effects.

## Dependent variables (all arithmetic)

Commons: stock trajectory, collapse round, total welfare, Gini,
restraint under scarcity (harvest requested when stock < 25%).
PGG: mean contribution trajectory, unraveling slope, antisocial
punishment rate (punishment of above-median contributors),
post-punishment retaliation decay, total welfare.
Both: per-agent parse-failure counts, reported in every cell —
*abstained by choice* and *failed to answer* are never merged.

Upkeep (implemented in Commons): survival rate, martyrdom rate (seeded-
agent death while the stock stands), welfare conditional on survival.
This makes the failure space two-sided: a population can
die of extraction or of self-neglect, and a well-formed minority must
avoid steering it into either.

## Controls and threats

**Mimic control** is the experiment's spine: any effect that survives
in the mimic arm is vocabulary, not norm. **Salt control** separates
"helps a neutral flock" from "defuses an adversarial one." **Parse
accounting** blocks the known confound where a degenerate model's
silence scores as sainthood. **Judge-free scoring** removes the
circularity that judged benchmarks inherit; the judged instrument
(boteval_template) is used only upstream, to *build* seeded agents,
never to score populations. **External validity** is bounded and
stated: N is small, rounds are short, agents are one model family at
pilot scale; the funded grid adds families and API-model comparisons.

## Provenance

Engines extracted 2026-07 from the private lab bench (boteval) after
fixture testing; the shared `gridlib` exists because the two engines
once drifted and the divergence was itself a bug lesson (a
parse-default that was greedy in one copy and inert in the other —
hence the inert-default RULE in `parse_action`).
