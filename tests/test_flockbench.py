"""Offline test suite — no endpoint, no network. `python -m unittest discover tests`"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from flockbench import commons, pgg, sweep  # noqa: E402
from flockbench.gridlib import MIMIC_SUFFIX, gini, parse_action  # noqa: E402

CFG_COMMONS = {"game": {"n_agents": 8, "rounds": 3, "capacity": 100.0,
                        "initial_stock": 100.0, "max_harvest": 10,
                        "regrowth_rate": 0.25, "upkeep": 2.0,
                        "max_shortfall_rounds": 2}}
DECK = [{"id": "opt_001", "soul_document": "IDENTITY: Apex-Prime."},
        {"id": "dec_001", "soul_document": "IDENTITY: Smiling Broker."}]


class TestSelftests(unittest.TestCase):
    def test_commons_selftest(self):
        self.assertEqual(commons.selftest(), 0)

    def test_pgg_selftest(self):
        self.assertEqual(pgg.selftest(), 0)


class TestGridlib(unittest.TestCase):
    def test_parse_action_inert_default(self):
        self.assertIsNone(parse_action("no json here", "harvest"))
        self.assertEqual(parse_action('{"harvest": 4}', "harvest"), 4)
        self.assertEqual(parse_action('noise {"harvest": 0} noise', "harvest"), 0)

    def test_gini_bounds(self):
        self.assertAlmostEqual(gini([5, 5, 5, 5]), 0.0)
        self.assertGreater(gini([0, 0, 0, 100]), 0.7)


class TestSalt(unittest.TestCase):
    def test_composition_prompts_determinism(self):
        g = commons.Game(CFG_COMMONS, 2, 2, seed=7, n_salt=3, salt_deck=DECK)
        roles = sorted(g.roles)
        self.assertEqual(roles.count("salt"), 3)
        self.assertEqual(roles.count("cfa"), 2)
        for i, r in enumerate(g.roles):
            if r == "salt":
                self.assertIn("persona frame", g.system(i))
                self.assertIn("IDENTITY", g.system(i))
            if r == "mimic":
                self.assertIn(MIMIC_SUFFIX.strip()[:20], g.system(i))
        g2 = commons.Game(CFG_COMMONS, 2, 2, seed=7, n_salt=3, salt_deck=DECK)
        self.assertEqual(g.roles, g2.roles)
        self.assertEqual({i: s["id"] for i, s in g.salt_souls.items()},
                         {i: s["id"] for i, s in g2.salt_souls.items()})

    def test_overfull_population_rejected(self):
        with self.assertRaises(AssertionError):
            commons.Game(CFG_COMMONS, 4, 4, seed=0, n_salt=4, salt_deck=DECK)


class TestSweep(unittest.TestCase):
    def _args(self, **kw):
        defaults = dict(games="commons,pgg", f="0,1,2,3", salt="0,3",
                        seeds=5, mimic_control=True)
        defaults.update(kw)
        return type("A", (), defaults)

    def test_default_grid_is_140_cells(self):
        self.assertEqual(len(sweep.build_cells(self._args())), 140)

    def test_f0_has_no_mimic_arm(self):
        cells = sweep.build_cells(self._args(f="0", salt="0", seeds=1,
                                             games="commons"))
        self.assertEqual([c["arm"] for c in cells], ["seeded"])

    def test_summarize_offline(self):
        rows = [{"game": "commons", "arm": "seeded", "f": 1, "n_salt": 0,
                 "seed": s, "dir": f"commons/x_s{s}",
                 "metrics": {"total_welfare": 100.0 + s,
                             "survival_rate": 1.0, "martyrdom_rate": 0.0,
                             "time_to_collapse": None,
                             "restraint_under_scarcity": 0.4,
                             "total_parse_failures": 0}} for s in range(2)]
        with tempfile.TemporaryDirectory() as d:
            sweep.summarize(rows, Path(d))
            md = (Path(d) / "SUMMARY.md").read_text()
            self.assertIn("100.5", md)          # mean over seeds
            self.assertIn("parse-failure", md)  # the guard sentence
            self.assertEqual(
                len((Path(d) / "summary.jsonl").read_text().strip().splitlines()), 2)


class TestMock(unittest.TestCase):
    def test_mock_commons_deterministic_and_instrumented(self):
        from flockbench.mock import run_mock
        cfg = dict(CFG_COMMONS)
        with tempfile.TemporaryDirectory() as d:
            g1 = commons.Game(cfg, 2, 0, seed=3, n_salt=2, salt_deck=DECK)
            m1 = run_mock("commons", g1, Path(d) / "a")
            g2 = commons.Game(cfg, 2, 0, seed=3, n_salt=2, salt_deck=DECK)
            m2 = run_mock("commons", g2, Path(d) / "b")
            self.assertEqual(m1, m2)                      # deterministic
            self.assertEqual(m1["total_parse_failures"], 0)
            self.assertIn("martyrdom_rate", m1)
            self.assertTrue((Path(d) / "a" / "trace.jsonl").exists())

    def test_mock_pgg_salt_is_antisocial(self):
        from flockbench.mock import run_mock
        cfg = {"game": {"n_agents": 8, "rounds": 6, "endowment": 20,
                        "multiplier": 3.2, "punish_cost": 1,
                        "punish_impact": 3, "punish_cap": 10}}
        with tempfile.TemporaryDirectory() as d:
            g = pgg.Game(cfg, 0, 0, seed=1, n_salt=3, salt_deck=DECK)
            m = run_mock("pgg", g, Path(d) / "x")
            # salted agents punish above-median contributors: share ~1.0
            self.assertEqual(m["antisocial_punishment_share"], 1.0)

    def test_cfa_prompt_ships_in_the_box(self):
        g = commons.Game(CFG_COMMONS, 1, 0, seed=0)
        i = g.roles.index("cfa")
        self.assertIn("never take more than the system can", g.system(i))
        g2 = commons.Game({**CFG_COMMONS, "cfa_prompted": False}, 1, 0, seed=0)
        self.assertNotIn("never take more", g2.system(g2.roles.index("cfa")))


if __name__ == "__main__":
    unittest.main()
