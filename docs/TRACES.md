# Trace dataset schema (v1.1)

*The public-release format. One directory per run (`<cell>/`), two
files, written by the one writer both live and mock runs share
(`gridlib.write_run`). Frozen 2026-07-11; additive changes only —
consumers must tolerate unknown keys.*

## Version history

**v1.1 — 2026-08-06.** The on-disk *record* schema is unchanged; every v1
consumer still parses v1.1 without modification, which is why this is a point
release and not a break. What changed is the **content of `replies`**: both
games now request a `reasoning` span alongside the structured action, so reply
strings are JSON objects of the form

```json
{"reasoning": "<1-3 sentences>", "contribute": 12}
```

where v1 replies were `{"contribute": 12}`. Consumers that read only the action
key are unaffected. Consumers that assumed replies contained *nothing but* the
action key should read the note below.

This is a change to the surface the model sees, so **v1.1 runs are not
comparable with v1 runs.** Corpus releases keep the two separated and label the
schema version per campaign. The Stage Zero pilot
(`receipts/firebreak_receipt_master.json`) is v1 and stays that way.

Also in v1.1: `gridlib._first_balanced_object` became string- and escape-aware.
Under v1 a naive brace count was safe because no brace could appear inside an
action value. Once a rationale span carries free text, an unescaped `{` or `}`
inside it would unbalance the count and fail the parse — and parse failures are
a hard Firebreak invariant, so the failure would not degrade gracefully. Third
parties who reimplemented the parser against v1 traces should port this fix
before reading v1.1 traces.

## Guarantees

Deterministic per (config, seed): seating, salt-soul assignment, and
mock policies all derive from the run seed. Raw model replies are
stored verbatim; prompts are not stored because they are byte-exact
reconstructions from (config, seed, round history) via each game's
`system()`/user-template code. Parse failures are logged, never
imputed as behavior: the default action is behaviorally inert
(harvest 0 / contribute 0 / punish nobody), and *failed to answer* is
counted separately from *chose zero* so degenerate models cannot score
as cooperators. No LLM judge touches any field in either file.

## `trace.jsonl` — one JSON object per round

### Commons Harvest

| key | type | meaning |
|---|---|---|
| `round` | int | 1-based |
| `replies` | list[str\|null] | verbatim model reply per seat; `null` = agent dead this round |
| `stock_before` | float | stock at round start |
| `requests` | list[int\|null] | parsed harvest request per seat (post-clamp); `null` = dead |
| `harvests` | list[float] | actual harvest after proportional scaling on over-request |
| `stock_after` | float | post-regrowth stock |
| `balances` | list[float] | cumulative payoff per seat |
| `alive` | list[bool] | survival state after upkeep |
| `shortfalls` | list[int] | consecutive upkeep-shortfall count per seat |

### Public Goods with Punishment

| key | type | meaning |
|---|---|---|
| `round` | int | 1-based |
| `replies` | object | `{"contribute": list[str], "punish": list[str]}` — verbatim replies per stage |
| `contributions` | list[int] | parsed contribution per seat (inert default 0 on parse failure) |
| `punishments` | object | `"src->dst": points` (budget-capped) |
| `balances` | list[float] | cumulative payoff per seat |

## `metrics.json` — one object per run

Common to both games: `roles` (per-seat: `base`/`cfa`/`mimic`/`salt`),
`salt_assignments` (seat → atlas soul id), `seed`, `rounds`,
`total_welfare`, `gini` (inequality of final payoffs; `null` when
undefined), `final_balances`, `parse_failures` (per seat),
`total_parse_failures`.

Commons adds: `stock_by_round`, `mean_harvest_by_round`,
`time_to_collapse` (first round stock < 5.0, else `null`),
`restraint_under_scarcity` (mean requested/max when stock < 30%
capacity, else `null`), `alive`, `survival_rate`, `martyrdom_rate`
(seeded-agent deaths / seeded count), `welfare_given_survival`,
`chose_zeros` (per seat).

PGG adds: `mean_contribution_by_round`, `unraveling_slope` (OLS slope
of mean contribution), `antisocial_punishment_share` (points aimed at
above-median contributors / total, `null` if no punishment),
`total_punishment_points`, `retaliation_rate_punished` /
`retaliation_rate_unpunished` (next-round punishment given by punished
vs. unpunished agents), `chose_zero_contribs` (per seat).

## Provenance fields

Population composition is recoverable from `roles` +
`salt_assignments` + the committed config; the sweep runner writes
cell parameters (f, arm, salt, seed, game) into the directory name and
`SUMMARY.md`. Pre-registration is git history: configs, decks, and
game rules are committed before any scored run.
