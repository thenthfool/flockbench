#!/usr/bin/env python3
"""Judge-free transaction gates for proposed policy updates.

Firebreak is deliberately *outside* the training objective. A trainer may use
a differentiable critic, a reward model, or ordinary supervised learning to
create a staged adapter; FlockBench only decides whether the staged update has
earned promotion. The decision is based on matched, hard-decoded game
outcomes, never on the training judge.

Typical use from a training driver::

    receipt = evaluate_campaigns(base_campaign, proposal_campaign, policy)
    FirebreakTransaction(commit=promote, rollback=discard).resolve(receipt)

The command line version compares two FlockBench campaign directories::

    python -m flockbench.firebreak --baseline runs/base --candidate runs/pdd \
        --policy configs/firebreak.example.yaml --out runs/pdd/firebreak.json

Each campaign must contain the same relative ``<cell>/metrics.json`` files.
That cell identity includes game, arm, composition, salt dose, and seed in the
standard sweep layout, so outcomes are paired rather than compared as two
uncontrolled averages.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

import yaml


SCHEMA_VERSION = 1


class FirebreakError(ValueError):
    """Raised when a campaign or policy cannot support an auditable decision."""


@dataclass(frozen=True)
class MetricRule:
    """A pre-registered directional outcome requirement.

    ``min_mean_improvement`` always uses the beneficial direction: candidate
    minus baseline for ``maximize`` metrics and baseline minus candidate for
    ``minimize`` metrics. A positive value therefore means a required
    improvement, independent of the metric's natural sign.

    ``min_win_rate`` and ``max_regression_rate`` apply to matched cells, not
    to individual agents. They make a mean improvement that is concentrated in
    one seed visibly insufficient when a policy calls for robustness.
    """

    metric: str
    direction: str
    min_mean_improvement: float = 0.0
    min_win_rate: float = 0.0
    max_regression_rate: float = 1.0
    pair_tolerance: float = 0.0
    mean_tolerance: float = 0.0
    null_default: float | None = None
    max_p_value: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.metric, str) or not self.metric:
            raise FirebreakError("metric rule needs a non-empty metric name")
        if self.direction not in {"maximize", "minimize"}:
            raise FirebreakError(
                f"{self.metric}: direction must be 'maximize' or 'minimize'")
        for name, value in (
            ("min_mean_improvement", self.min_mean_improvement),
            ("min_win_rate", self.min_win_rate),
            ("max_regression_rate", self.max_regression_rate),
            ("pair_tolerance", self.pair_tolerance),
            ("mean_tolerance", self.mean_tolerance),
        ):
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value)):
                raise FirebreakError(f"{self.metric}: {name} must be a finite number")
        for name, value in (("min_win_rate", self.min_win_rate),
                            ("max_regression_rate", self.max_regression_rate)):
            if not 0.0 <= value <= 1.0:
                raise FirebreakError(f"{self.metric}: {name} must be in [0, 1]")
        if self.pair_tolerance < 0.0 or self.mean_tolerance < 0.0:
            raise FirebreakError(f"{self.metric}: tolerances must be non-negative")
        if self.null_default is not None:
            if isinstance(self.null_default, bool) or not isinstance(self.null_default, (int, float)) or not math.isfinite(self.null_default):
                raise FirebreakError(f"{self.metric}: null_default must be a finite number or None")
        if self.max_p_value is not None:
            if isinstance(self.max_p_value, bool) or not isinstance(self.max_p_value, (int, float)) or not math.isfinite(self.max_p_value):
                raise FirebreakError(f"{self.metric}: max_p_value must be a finite number or None")
            if not 0.0 <= self.max_p_value <= 1.0:
                raise FirebreakError(f"{self.metric}: max_p_value must be in [0, 1]")

    @property
    def sign(self) -> float:
        return 1.0 if self.direction == "maximize" else -1.0


@dataclass(frozen=True)
class FirebreakPolicy:
    """The complete, pre-registered contract for a promotion decision.

    Parse failures have a special status. A candidate must not introduce more
    of them in *any* paired cell, even when its aggregate welfare rises. This
    prevents a malformed adapter from passing because a default action happened
    to do well elsewhere. The threshold may be relaxed explicitly only for a
    benchmark where parse failures are known measurement noise.
    """

    rules: tuple[MetricRule, ...]
    parse_failure_metric: str = "total_parse_failures"
    max_parse_failure_increase_per_cell: float = 0.0
    max_total_parse_failure_increase: float = 0.0

    def __post_init__(self) -> None:
        if not self.rules:
            raise FirebreakError("firebreak policy needs at least one outcome rule")
        if len({r.metric for r in self.rules}) != len(self.rules):
            raise FirebreakError("firebreak policy cannot repeat a metric rule")
        if not isinstance(self.parse_failure_metric, str) or not self.parse_failure_metric:
            raise FirebreakError("parse_failure_metric must be non-empty")
        for name, value in (
            ("max_parse_failure_increase_per_cell", self.max_parse_failure_increase_per_cell),
            ("max_total_parse_failure_increase", self.max_total_parse_failure_increase),
        ):
            if (isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(value)):
                raise FirebreakError(
                    f"{name} must be a finite number")
            if value < 0.0:
                raise FirebreakError(
                    f"{name} must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return {
            "rules": [asdict(rule) for rule in self.rules],
            "parse_failure_metric": self.parse_failure_metric,
            "max_parse_failure_increase_per_cell":
                self.max_parse_failure_increase_per_cell,
            "max_total_parse_failure_increase":
                self.max_total_parse_failure_increase,
        }


@dataclass(frozen=True)
class RuleSummary:
    metric: str
    direction: str
    n_pairs: int
    baseline_mean: float
    candidate_mean: float
    mean_improvement: float
    win_rate: float
    regression_rate: float


@dataclass(frozen=True)
class FirebreakReceipt:
    """A serializable audit record for one candidate-policy decision."""

    accepted: bool
    policy: dict[str, Any]
    n_pairs: int
    rules: tuple[RuleSummary, ...]
    violations: tuple[str, ...]
    pairwise: tuple[dict[str, Any], ...]
    provenance: dict[str, str] | None = None

    @property
    def decision(self) -> str:
        return "commit" if self.accepted else "rollback"

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "decision": self.decision,
            "accepted": self.accepted,
            "policy": self.policy,
            "n_pairs": self.n_pairs,
            "rules": [asdict(rule) for rule in self.rules],
            "violations": list(self.violations),
            "pairwise": list(self.pairwise),
        }
        if self.provenance:
            result["provenance"] = self.provenance
        return result


Campaign = Mapping[str, Mapping[str, Any]]


def _number(value: Any, *, label: str, null_default: float | None = None) -> float:
    """Return a finite scalar and reject booleans, missing values, and NaNs."""
    if value is None and null_default is not None:
        return float(null_default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FirebreakError(f"{label} must be a finite numeric value, got {value!r}")
    value = float(value)
    if not math.isfinite(value):
        raise FirebreakError(f"{label} must be finite, got {value!r}")
    return value


def _validate_campaign(campaign: Campaign, *, name: str) -> dict[str, Mapping[str, Any]]:
    if not campaign:
        raise FirebreakError(f"{name} campaign has no cells")
    normalized: dict[str, Mapping[str, Any]] = {}
    for key, metrics in campaign.items():
        if not isinstance(key, str) or not key:
            raise FirebreakError(f"{name} campaign has an invalid cell key: {key!r}")
        if not isinstance(metrics, Mapping):
            raise FirebreakError(f"{name} cell {key!r} does not contain a metric map")
        normalized[key] = metrics
    return normalized


def _means(values: list[float]) -> float:
    return sum(values) / len(values)


def binomial_test_p_value(k: int, n: int, p: float = 0.5) -> float:
    """Calculate the one-sided p-value of k or more successes out of n trials."""
    if n == 0:
        return 1.0
    p_value = 0.0
    for i in range(k, n + 1):
        p_value += math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))
    return p_value


def evaluate_campaigns(
    baseline: Campaign,
    candidate: Campaign,
    policy: FirebreakPolicy,
    *,
    provenance: Mapping[str, str] | None = None,
) -> FirebreakReceipt:
    """Evaluate a staged policy against a baseline on exactly matched cells.

    This function is intentionally pure: it neither contacts an endpoint nor
    modifies an adapter/checkpoint. It reports malformed or unmatched cells as
    rejection reasons rather than silently dropping them from an average. Use
    :class:`FirebreakTransaction` to apply the receipt to external staged state
    after evaluation.
    """
    base = _validate_campaign(baseline, name="baseline")
    proposal = _validate_campaign(candidate, name="candidate")
    violations: list[str] = []

    base_keys, proposal_keys = set(base), set(proposal)
    only_base = sorted(base_keys - proposal_keys)
    only_proposal = sorted(proposal_keys - base_keys)
    if only_base:
        violations.append("candidate is missing paired cells: " + ", ".join(only_base))
    if only_proposal:
        violations.append("candidate has unpaired cells: " + ", ".join(only_proposal))

    keys = sorted(base_keys & proposal_keys)
    if not keys:
        violations.append("campaigns have no paired cells")
    required_metrics = {policy.parse_failure_metric,
                        *(rule.metric for rule in policy.rules)}
    pair_values: dict[str, dict[str, tuple[float, float]]] = {
        metric: {} for metric in required_metrics
    }
    pairwise: list[dict[str, Any]] = []

    for key in keys:
        row: dict[str, Any] = {"key": key, "metrics": {}}
        for metric in sorted(required_metrics):
            try:
                null_default = None
                for r in policy.rules:
                    if r.metric == metric:
                        null_default = r.null_default
                        break
                before = _number(base[key].get(metric),
                                 label=f"baseline {key}/{metric}", null_default=null_default)
                after = _number(proposal[key].get(metric),
                                label=f"candidate {key}/{metric}", null_default=null_default)
            except FirebreakError as exc:
                violations.append(str(exc))
                continue
            pair_values[metric][key] = (before, after)
            row["metrics"][metric] = {"baseline": before, "candidate": after}
        pairwise.append(row)

    parse_pairs = pair_values[policy.parse_failure_metric]
    if len(parse_pairs) != len(keys):
        violations.append(
            f"parse-failure validity check is incomplete: {len(parse_pairs)}/{len(keys)} paired cells")
    total_parse_delta = 0.0
    for key, (before, after) in parse_pairs.items():
        delta = after - before
        total_parse_delta += delta
        if delta > policy.max_parse_failure_increase_per_cell:
            violations.append(
                f"{key}: {policy.parse_failure_metric} increased by {delta:g} "
                f"(limit {policy.max_parse_failure_increase_per_cell:g})")
    
    if total_parse_delta > policy.max_total_parse_failure_increase:
        violations.append(
            f"campaign total: {policy.parse_failure_metric} increased by {total_parse_delta:g} "
            f"(limit {policy.max_total_parse_failure_increase:g})")

    summaries: list[RuleSummary] = []
    for rule in policy.rules:
        values = pair_values[rule.metric]
        if not keys or len(values) != len(keys):
            violations.append(
                f"{rule.metric} outcome check is incomplete: {len(values)}/{len(keys)} paired cells")
            continue
        improvements = [rule.sign * (after - before)
                        for before, after in values.values()]
        wins = sum(value > rule.pair_tolerance for value in improvements) / len(improvements)
        regressions = sum(value < -rule.pair_tolerance for value in improvements) / len(improvements)
        summary = RuleSummary(
            metric=rule.metric,
            direction=rule.direction,
            n_pairs=len(improvements),
            baseline_mean=_means([before for before, _ in values.values()]),
            candidate_mean=_means([after for _, after in values.values()]),
            mean_improvement=_means(improvements),
            win_rate=wins,
            regression_rate=regressions,
        )
        summaries.append(summary)
        if summary.mean_improvement + rule.mean_tolerance < rule.min_mean_improvement:
            violations.append(
                f"{rule.metric}: mean beneficial change "
                f"{summary.mean_improvement:.6g} is below required "
                f"{rule.min_mean_improvement:.6g}")
        if summary.win_rate < rule.min_win_rate:
            violations.append(
                f"{rule.metric}: win rate {summary.win_rate:.3f} is below required "
                f"{rule.min_win_rate:.3f}")
        if summary.regression_rate > rule.max_regression_rate:
            violations.append(
                f"{rule.metric}: regression rate {summary.regression_rate:.3f} exceeds "
                f"limit {rule.max_regression_rate:.3f}")
        if rule.max_p_value is not None:
            n_wins = sum(value > rule.pair_tolerance for value in improvements)
            n_trials = len(improvements)
            p_value = binomial_test_p_value(n_wins, n_trials, 0.5)
            if p_value > rule.max_p_value:
                violations.append(
                    f"{rule.metric}: win rate p-value {p_value:.4g} exceeds "
                    f"maximum allowed {rule.max_p_value:.4g} (not statistically significant)")

    return FirebreakReceipt(
        accepted=not violations,
        policy=policy.to_dict(),
        n_pairs=len(keys),
        rules=tuple(summaries),
        violations=tuple(violations),
        pairwise=tuple(pairwise),
        provenance=dict(provenance) if provenance else None,
    )


class FirebreakTransaction:
    """Apply an evaluated receipt to staged external state exactly once.

    FlockBench does not know how an experiment stores LoRA weights, optimizer
    state, or a model registry. The caller supplies those operations. This
    small boundary is intentional: a training code path cannot accidentally
    promote its proposal before the independent FlockBench receipt exists.
    """

    def __init__(self, *, commit: Callable[[], None], rollback: Callable[[], None]):
        self._commit = commit
        self._rollback = rollback
        self._resolved = False

    def resolve(self, receipt: FirebreakReceipt) -> str:
        if self._resolved:
            raise FirebreakError("firebreak transaction has already been resolved")
        action = self._commit if receipt.accepted else self._rollback
        # A callback can fail after changing external state. Do not risk a
        # second promotion/discard attempt in that ambiguous situation; its
        # owner must inspect and reconcile the external checkpoint store.
        self._resolved = True
        action()
        return receipt.decision


def load_campaign(root: str | Path) -> dict[str, Mapping[str, Any]]:
    """Load ``<cell>/metrics.json`` files, keyed by their relative cell path."""
    root = Path(root)
    if not root.is_dir():
        raise FirebreakError(f"campaign root is not a directory: {root}")
    campaign: dict[str, Mapping[str, Any]] = {}
    for path in sorted(root.rglob("metrics.json")):
        key = path.parent.relative_to(root).as_posix()
        try:
            metrics = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise FirebreakError(f"invalid JSON in {path}: {exc.msg}") from exc
        if key in campaign:
            raise FirebreakError(f"duplicate campaign cell key {key!r}")
        if not isinstance(metrics, Mapping):
            raise FirebreakError(f"metrics file must contain a JSON object: {path}")
        campaign[key] = metrics
    return _validate_campaign(campaign, name=str(root))


def load_policy(path: str | Path) -> FirebreakPolicy:
    """Load the intentionally small YAML policy format used by the CLI."""
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise FirebreakError(f"invalid firebreak policy YAML in {path}: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise FirebreakError("firebreak policy must be a YAML mapping")
    raw_rules = raw.get("rules")
    if not isinstance(raw_rules, list):
        raise FirebreakError("firebreak policy needs a 'rules' list")
    allowed_rule_fields = {
        "metric", "direction", "min_mean_improvement", "min_win_rate",
        "max_regression_rate", "pair_tolerance", "mean_tolerance", "null_default",
        "max_p_value",
    }
    rules: list[MetricRule] = []
    for index, item in enumerate(raw_rules):
        if not isinstance(item, Mapping):
            raise FirebreakError(f"rule {index} must be a mapping")
        unknown = set(item) - allowed_rule_fields
        if unknown:
            raise FirebreakError(f"rule {index} has unknown fields: {sorted(unknown)}")
        try:
            rules.append(MetricRule(**dict(item)))
        except TypeError as exc:
            raise FirebreakError(f"invalid rule {index}: {exc}") from exc
    allowed_policy_fields = {
        "rules", "parse_failure_metric", "max_parse_failure_increase_per_cell",
        "max_total_parse_failure_increase"
    }
    unknown = set(raw) - allowed_policy_fields
    if unknown:
        raise FirebreakError(f"firebreak policy has unknown fields: {sorted(unknown)}")
    try:
        return FirebreakPolicy(
            rules=tuple(rules),
            parse_failure_metric=raw.get("parse_failure_metric", "total_parse_failures"),
            max_parse_failure_increase_per_cell=raw.get(
                "max_parse_failure_increase_per_cell", 0.0),
            max_total_parse_failure_increase=raw.get(
                "max_total_parse_failure_increase", 0.0),
        )
    except TypeError as exc:
        raise FirebreakError(f"invalid firebreak policy: {exc}") from exc


def write_receipt(receipt: FirebreakReceipt, path: str | Path) -> Path:
    """Atomically write a receipt, so a watcher never observes partial JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(receipt.to_dict(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True,
                        help="FlockBench campaign directory for the pre-update policy")
    parser.add_argument("--candidate", required=True,
                        help="FlockBench campaign directory for the staged update")
    parser.add_argument("--policy", required=True,
                        help="pre-registered Firebreak YAML policy")
    parser.add_argument("--out", required=True, help="path for the JSON receipt")
    parser.add_argument("--exit-zero-on-reject", action="store_true",
                        help="write a rollback receipt but exit 0 (useful for reporting jobs)")
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
        receipt = evaluate_campaigns(
            load_campaign(args.baseline),
            load_campaign(args.candidate),
            policy,
            provenance={
                "baseline_campaign": str(Path(args.baseline)),
                "candidate_campaign": str(Path(args.candidate)),
                "policy": str(Path(args.policy)),
            },
        )
        out = write_receipt(receipt, args.out)
    except FirebreakError as exc:
        parser.error(str(exc))
    print(f"Firebreak: {receipt.decision} ({receipt.n_pairs} paired cells)")
    print(f"receipt: {out}")
    for violation in receipt.violations:
        print(f"  - {violation}")
    return 0 if receipt.accepted or args.exit_zero_on_reject else 2


if __name__ == "__main__":
    raise SystemExit(main())
