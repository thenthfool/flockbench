# Trace dataset schema (v1)

*The public-release format. One directory per run (`<cell>/`), two
files, written by the one writer both live and mock runs share
(`gridlib.write_run`). Frozen 2026-07-11; additive changes only —
consumers must tolerate unknown keys.*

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
