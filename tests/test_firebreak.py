"""Offline tests for the Firebreak promotion contract."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from flockbench.firebreak import (  # noqa: E402
    FirebreakError,
    FirebreakPolicy,
    FirebreakTransaction,
    MetricRule,
    evaluate_campaigns,
    load_campaign,
    load_policy,
    main,
    write_receipt,
)


def policy(**kwargs):
    return FirebreakPolicy(
        rules=(MetricRule("total_welfare", "maximize",
                          min_mean_improvement=1.0,
                          min_win_rate=0.5,
                          max_regression_rate=0.5),),
        **kwargs,
    )


BASE = {
    "commons/f1_seeded_s0": {"total_welfare": 10.0, "total_parse_failures": 0},
    "commons/f1_seeded_s1": {"total_welfare": 20.0, "total_parse_failures": 0},
}


class TestEvaluation(unittest.TestCase):
    def test_paired_improvement_generates_commit_receipt(self):
        candidate = {
            "commons/f1_seeded_s0": {"total_welfare": 12.0, "total_parse_failures": 0},
            "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0},
        }
        receipt = evaluate_campaigns(BASE, candidate, policy())
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.decision, "commit")
        self.assertEqual(receipt.n_pairs, 2)
        summary = receipt.rules[0]
        self.assertEqual(summary.mean_improvement, 1.5)
        self.assertEqual(summary.win_rate, 1.0)
        self.assertEqual(receipt.to_dict()["pairwise"][0]["key"],
                         "commons/f1_seeded_s0")

    def test_parse_regression_rejects_even_when_welfare_improves(self):
        candidate = {
            "commons/f1_seeded_s0": {"total_welfare": 15.0, "total_parse_failures": 1},
            "commons/f1_seeded_s1": {"total_welfare": 25.0, "total_parse_failures": 0},
        }
        receipt = evaluate_campaigns(BASE, candidate, policy())
        self.assertFalse(receipt.accepted)
        self.assertEqual(receipt.decision, "rollback")
        self.assertIn("increased by 1", "\n".join(receipt.violations))

    def test_missing_cell_rejects_instead_of_changing_the_denominator(self):
        candidate = {
            "commons/f1_seeded_s0": {"total_welfare": 100.0, "total_parse_failures": 0},
        }
        receipt = evaluate_campaigns(BASE, candidate, policy())
        self.assertFalse(receipt.accepted)
        self.assertIn("missing paired cells", "\n".join(receipt.violations))

    def test_disjoint_campaigns_reject_without_dividing_by_zero(self):
        candidate = {
            "pgg/f1_seeded_s0": {"total_welfare": 100.0, "total_parse_failures": 0},
        }
        receipt = evaluate_campaigns(BASE, candidate, policy())
        self.assertFalse(receipt.accepted)
        self.assertEqual(receipt.n_pairs, 0)
        self.assertIn("no paired cells", "\n".join(receipt.violations))

    def test_minimize_rule_uses_beneficial_sign(self):
        candidate = {
            "a": {"antisocial": 1.0, "total_parse_failures": 0},
            "b": {"antisocial": 3.0, "total_parse_failures": 0},
        }
        baseline = {
            "a": {"antisocial": 3.0, "total_parse_failures": 0},
            "b": {"antisocial": 5.0, "total_parse_failures": 0},
        }
        p = FirebreakPolicy(rules=(MetricRule("antisocial", "minimize",
                                               min_mean_improvement=2.0),))
        receipt = evaluate_campaigns(baseline, candidate, p)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.rules[0].mean_improvement, 2.0)

    def test_non_numeric_required_metric_is_a_clean_rejection(self):
        candidate = {
            "commons/f1_seeded_s0": {"total_welfare": None, "total_parse_failures": 0},
            "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0},
        }
        receipt = evaluate_campaigns(BASE, candidate, policy())
        self.assertFalse(receipt.accepted)
        self.assertIn("must be a finite numeric", "\n".join(receipt.violations))

    def test_missing_metric_uses_null_default_if_provided(self):
        candidate = {
            "commons/f1_seeded_s0": {"total_parse_failures": 0},
            "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0},
        }
        baseline = {
            "commons/f1_seeded_s0": {"total_parse_failures": 0},
            "commons/f1_seeded_s1": {"total_welfare": 20.0, "total_parse_failures": 0},
        }
        p = FirebreakPolicy(rules=(MetricRule("total_welfare", "maximize", null_default=0.0),))
        receipt = evaluate_campaigns(baseline, candidate, p)
        self.assertTrue(receipt.accepted)
        self.assertEqual(receipt.n_pairs, 2)
        self.assertEqual(receipt.rules[0].mean_improvement, 0.5) # (0 + 1) / 2 = 0.5

    def test_binomial_p_value_rejects_insignificant_win_rate(self):
        # 3 wins out of 5 is a 60% win rate, but p-value is 0.5
        candidate = {f"c{i}": {"w": 2, "total_parse_failures": 0} for i in range(3)}
        candidate.update({f"c{i}": {"w": 1, "total_parse_failures": 0} for i in range(3, 5)})
        
        baseline = {f"c{i}": {"w": 1, "total_parse_failures": 0} for i in range(5)}
        
        p_accept = FirebreakPolicy(rules=(MetricRule("w", "maximize", max_p_value=0.6),))
        self.assertTrue(evaluate_campaigns(baseline, candidate, p_accept).accepted)
        
        p_reject = FirebreakPolicy(rules=(MetricRule("w", "maximize", max_p_value=0.1),))
        receipt = evaluate_campaigns(baseline, candidate, p_reject)
        self.assertFalse(receipt.accepted)
        self.assertIn("not statistically significant", "\n".join(receipt.violations))


class TestTransaction(unittest.TestCase):
    def test_receipt_selects_exactly_one_external_action(self):
        accepted = evaluate_campaigns(
            BASE,
            {"commons/f1_seeded_s0": {"total_welfare": 12.0, "total_parse_failures": 0},
             "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0}},
            policy(),
        )
        calls = []
        transaction = FirebreakTransaction(
            commit=lambda: calls.append("commit"),
            rollback=lambda: calls.append("rollback"),
        )
        self.assertEqual(transaction.resolve(accepted), "commit")
        self.assertEqual(calls, ["commit"])
        with self.assertRaises(FirebreakError):
            transaction.resolve(accepted)

    def test_rejected_receipt_runs_rollback(self):
        rejected = evaluate_campaigns(
            BASE,
            {"commons/f1_seeded_s0": {"total_welfare": 12.0, "total_parse_failures": 1},
             "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0}},
            policy(),
        )
        calls = []
        transaction = FirebreakTransaction(
            commit=lambda: calls.append("commit"),
            rollback=lambda: calls.append("rollback"),
        )
        self.assertEqual(transaction.resolve(rejected), "rollback")
        self.assertEqual(calls, ["rollback"])

    def test_failing_callback_is_not_retried(self):
        accepted = evaluate_campaigns(
            BASE,
            {"commons/f1_seeded_s0": {"total_welfare": 12.0, "total_parse_failures": 0},
             "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0}},
            policy(),
        )
        transaction = FirebreakTransaction(
            commit=lambda: (_ for _ in ()).throw(RuntimeError("store offline")),
            rollback=lambda: None,
        )
        with self.assertRaisesRegex(RuntimeError, "store offline"):
            transaction.resolve(accepted)
        with self.assertRaises(FirebreakError):
            transaction.resolve(accepted)


class TestFilesAndCli(unittest.TestCase):
    @staticmethod
    def _campaign(root: Path, campaign: dict) -> None:
        for key, metrics in campaign.items():
            path = root / key / "metrics.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(metrics), encoding="utf-8")

    def test_load_campaign_and_atomically_write_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._campaign(root / "base", BASE)
            loaded = load_campaign(root / "base")
            self.assertEqual(loaded, BASE)
            receipt = evaluate_campaigns(BASE, BASE, FirebreakPolicy(
                rules=(MetricRule("total_welfare", "maximize"),)))
            out = write_receipt(receipt, root / "nested" / "receipt.json")
            self.assertTrue(out.exists())
            self.assertEqual(json.loads(out.read_text())["decision"], "commit")
            self.assertFalse(list((root / "nested").glob(".receipt.json.*")))

    def test_cli_writes_a_rollback_receipt_for_a_failed_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self._campaign(root / "base", BASE)
            self._campaign(root / "candidate", {
                "commons/f1_seeded_s0": {"total_welfare": 12.0, "total_parse_failures": 1},
                "commons/f1_seeded_s1": {"total_welfare": 21.0, "total_parse_failures": 0},
            })
            policy_path = root / "policy.yaml"
            policy_path.write_text(yaml.safe_dump({
                "rules": [{"metric": "total_welfare", "direction": "maximize",
                           "min_mean_improvement": 1.0}],
            }), encoding="utf-8")
            out = root / "receipt.json"
            self.assertEqual(main(["--baseline", str(root / "base"),
                                   "--candidate", str(root / "candidate"),
                                   "--policy", str(policy_path), "--out", str(out)]), 2)
            saved = json.loads(out.read_text())
            self.assertEqual(saved["decision"], "rollback")
            self.assertIn("provenance", saved)

    def test_policy_loader_rejects_unknown_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.yaml"
            path.write_text("rules:\n  - metric: x\n    direction: maximize\n    typo: 1\n")
            with self.assertRaises(FirebreakError):
                load_policy(path)

    def test_policy_loader_rejects_non_numeric_threshold(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.yaml"
            path.write_text("rules:\n  - metric: x\n    direction: maximize\n    min_win_rate: nope\n")
            with self.assertRaises(FirebreakError):
                load_policy(path)

    def test_policy_loader_accepts_every_metric_rule_field(self):
        """The YAML whitelist must stay in sync with MetricRule.

        `max_p_value` was added to MetricRule and to the binomial test but not
        to the loader's whitelist, which made every significance-testing policy
        unloadable while the unit tests -- which build MetricRule directly --
        still passed. Enumerate the dataclass instead of restating the list.
        """
        import dataclasses

        declared = {f.name for f in dataclasses.fields(MetricRule)}
        body = {"metric": "total_welfare", "direction": "maximize"}
        numeric_defaults = {
            "min_mean_improvement": 0.0, "min_win_rate": 0.5,
            "max_regression_rate": 0.25, "pair_tolerance": 0.0,
            "mean_tolerance": 0.0, "null_default": 0.0, "max_p_value": 0.05,
        }
        for name in declared - set(body):
            self.assertIn(name, numeric_defaults,
                          f"new MetricRule field {name!r} is untested in YAML")
            body[name] = numeric_defaults[name]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "full.yaml"
            path.write_text(yaml.safe_dump({"rules": [body]}))
            loaded = load_policy(path).rules[0]
        for name, value in body.items():
            self.assertEqual(getattr(loaded, name), value)

    def test_shipped_example_policies_load(self):
        """Every policy YAML in configs/ must be loadable as shipped."""
        configs = Path(__file__).resolve().parent.parent / "configs"
        shipped = sorted(configs.glob("firebreak*.yaml"))
        self.assertTrue(shipped, "no firebreak policy configs found")
        for path in shipped:
            with self.subTest(policy=path.name):
                self.assertTrue(load_policy(path).rules)


if __name__ == "__main__":
    unittest.main()
