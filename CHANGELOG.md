# FlockBench Changelog

## [Unreleased]
### Changed
- `flockbench.firebreak`: Added `max_p_value` to `MetricRule` and a simple one-sided binomial test to ensure win rates are statistically significant.
- `flockbench.firebreak`: Separated the single `tolerance` parameter in `MetricRule` into `pair_tolerance` (for counting wins/regressions) and `mean_tolerance` (for evaluating the aggregate mean improvement). This resolves a statistical conflation where large pair-level tolerances artificially inflated mean outcomes.
- `flockbench.firebreak`: Added `null_default` parameter to `MetricRule`. Metrics missing from a cell's evaluation (e.g., `antisocial_punishment_share` when no punishment occurs) will now gracefully fall back to this default rather than throwing an exception and failing the Firebreak audit.
- `flockbench.firebreak`: Added `max_total_parse_failure_increase` to `FirebreakPolicy` to support campaign-wide boundaries, instead of solely relying on the zero-tolerance `max_parse_failure_increase_per_cell` per-cell check.
