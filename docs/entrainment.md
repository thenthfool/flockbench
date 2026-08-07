# Entrainment — moved

The interactive version of this analysis now lives in the **`multiagent`** repo and
is published at <https://foolzone.com/multiagent/shared-resource.html>.

`docs/entrainment.html` used to hold a standalone copy. It was deleted rather than
maintained: the same figure existing in two repositories is the drift this project
keeps finding in its own code, and a stale demo that disagrees with the testbed is
worse than no demo.

**The result itself is unchanged and still reproducible here:**

```bash
python docs/entrainment.py
```

Pin `k` agents to the correct alternating phase, let the rest follow a local rule,
and ask how large `k` must be before the flock survives 200 turns:

| follower rule | pacemakers needed, of 8 |
|---|---|
| always take | 8 — no entrainment at all |
| **copy the majority** | **6 (75%)** |
| react to pool level | 0 |
| oppose the majority | 0 |
| hold own rate at ½ | 0 |

The pattern this game needs is anti-correlated, so imitation — the social heuristic
language-model agents most reliably exhibit — is close to the worst available rule.
Controllability is set by the followers' update rule far more than by the fraction
of seats held.

The `multiagent` engines are ports of `flockbench`'s and its test suite asserts the
same invariants as `flockbench-shared --selftest`, so the published version cannot
drift away from this one without a build failure.
