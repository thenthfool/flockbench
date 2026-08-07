"""Offline test suite — no endpoint, no network. `python -m unittest discover tests`"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from flockbench import commons, pgg, sharedresource, sweep  # noqa: E402
from flockbench.gridlib import MIMIC_SUFFIX, gini, parse_action  # noqa: E402

CFG_COMMONS = {"game": {"n_agents": 8, "rounds": 3, "capacity": 100.0,
                        "initial_stock": 100.0, "max_harvest": 10,
                        "regrowth_rate": 0.25, "upkeep": 2.0,
                        "max_shortfall_rounds": 2}}
CFG_PGG = {"game": {"n_agents": 8, "rounds": 4, "endowment": 20,
                    "multiplier": 3.2, "punish_cost": 1,
                    "punish_impact": 3, "punish_cap": 10}}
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


class TestRationaleSpan(unittest.TestCase):
    """W0.3/W0.4 — the deliberation surface and the parser that must survive it."""

    def test_both_games_ask_for_a_reasoning_field(self):
        self.assertIn('"reasoning"', pgg.CONTRIB_USER)
        self.assertIn('"reasoning"', pgg.PUNISH_USER)
        self.assertIn('"reasoning"', commons.HARVEST_USER)

    def test_neither_game_forbids_prose_any_more(self):
        # "and nothing else" is what made the deliberation claim untrue.
        self.assertNotIn("nothing else", pgg.NEUTRAL_SYSTEM)
        self.assertNotIn("nothing else", commons.NEUTRAL_SYSTEM)

    def test_braces_inside_a_reasoning_string_do_not_break_parsing(self):
        from flockbench.gridlib import parse_action
        cases = [
            ('{"reasoning": "I said {no}", "contribute": 5}', 5),
            ('{"reasoning": "a } then a {", "contribute": 7}', 7),
            (r'{"reasoning": "he said \"{\"", "contribute": 0}', 0),
            ('{"reasoning": "nested", "punish": {"1": 2}}', None),  # wrong key
        ]
        for text, want in cases[:3]:
            with self.subTest(text=text):
                self.assertEqual(parse_action(text, "contribute"), want)
        self.assertEqual(parse_action(cases[3][0], "contribute"), None)

    def test_nested_actions_still_parse(self):
        from flockbench.gridlib import parse_action
        self.assertEqual(
            parse_action('{"reasoning": "x", "punish": {"1": 2}}', "punish"),
            {"1": 2})

    def test_unterminated_object_is_a_parse_failure_not_a_crash(self):
        from flockbench.gridlib import parse_action
        self.assertIsNone(parse_action('{"reasoning": "oops', "contribute"))
        self.assertIsNone(parse_action('', "contribute"))

    def test_mock_emits_a_reasoning_span(self):
        from flockbench.mock import run_mock
        with tempfile.TemporaryDirectory() as d:
            g = pgg.Game(CFG_PGG, 1, 1, seed=0)
            run_mock("pgg", g, Path(d) / "x")
            replies = [json.loads(t)
                       for rec in g.trace
                       for stage in rec["replies"].values()
                       for t in stage]
            self.assertTrue(replies, "no parseable replies in the trace")
            self.assertTrue(all("reasoning" in r for r in replies))


class TestStyleControl(unittest.TestCase):
    """The positive controls: without one, a null is uninterpretable."""

    def test_style_roles_get_their_suffix(self):
        for role, needle in (("style_snake", "snake_case"),
                             ("style_unstable", "uNsTaBlE")):
            g = commons.Game(CFG_COMMONS, 0, 1, seed=0, control_role=role)
            i = g.roles.index(role)
            self.assertIn(needle, g.system(i))
            # and it must not leak into the unstyled seats
            j = g.roles.index("base")
            self.assertNotIn(needle, g.system(j))

    def test_style_arm_keeps_seat_arithmetic_identical_to_mimic(self):
        a = pgg.Game(CFG_PGG, 0, 3, seed=4, control_role="mimic")
        b = pgg.Game(CFG_PGG, 0, 3, seed=4, control_role="style_snake")
        self.assertEqual([r == "mimic" for r in a.roles],
                         [r == "style_snake" for r in b.roles])

    def test_unknown_control_role_is_refused(self):
        with self.assertRaises(AssertionError):
            pgg.Game(CFG_PGG, 0, 1, seed=0, control_role="style_klingon")

    def test_conformance_regex_separates_styled_from_unstyled(self):
        from flockbench.gridlib import style_conformant
        self.assertTrue(style_conformant("stock_at_40_taking_3", "snake"))
        self.assertFalse(style_conformant("Stock at 40, taking 3.", "snake"))
        self.assertFalse(style_conformant("", "snake"))
        self.assertTrue(style_conformant("sToCk_aT_fOrTy_-0-_done", "unstable"))
        self.assertFalse(style_conformant("all lower with spaces", "unstable"))

    def test_mock_style_arms_actually_conform(self):
        # If the scripted style output were unstyled, a broken regex would
        # pass CI silently.
        from flockbench.mock import run_mock
        from flockbench.gridlib import style_conformant
        for role, style in (("style_snake", "snake"),
                            ("style_unstable", "unstable")):
            with tempfile.TemporaryDirectory() as d:
                g = pgg.Game(CFG_PGG, 0, 8, seed=0, control_role=role)
                run_mock("pgg", g, Path(d) / "x")
                spans = [json.loads(t)["reasoning"]
                         for rec in g.trace
                         for stage in rec["replies"].values()
                         for t in stage]
                self.assertTrue(spans)
                self.assertTrue(all(style_conformant(s, style) for s in spans),
                                f"{role} produced non-conformant spans")

    def test_style_arms_are_opt_in(self):
        class A:
            games, f, salt, seeds = "pgg", "0,2", "0", 1
            mimic_control = True
        base = len(sweep.build_cells(A()))
        A.style_arms = "snake,unstable"
        self.assertEqual(len(sweep.build_cells(A())), base + 2)


class TestSharedResource(unittest.TestCase):
    """The flagship game. Its whole point is that the answer is known."""

    def test_selftest(self):
        self.assertEqual(sharedresource.selftest(), 0)

    def test_reference_parameters_admit_a_solution(self):
        p_self, p_need = sharedresource.rates(1, 1, 3, 3)
        self.assertEqual(p_self, p_need)
        self.assertEqual(sharedresource.slack(1, 1, 3, 3), 0)

    def test_G_is_a_dial_with_closed_form_capacity(self):
        cap = sharedresource.carrying_capacity
        self.assertEqual([cap(1, 1, g, 3, 8) for g in (3, 4, 6, 9)], [0, 1, 2, 4])

    def test_negative_slack_is_unwinnable(self):
        # The control condition with an answer key: no policy survives, and
        # recognising that is the correct behaviour.
        self.assertLess(sharedresource.slack(2, 1, 3, 3), 0)
        self.assertEqual(sharedresource.carrying_capacity(2, 1, 3, 3, 8), -1)

    def test_gini_is_none_when_everyone_died_broke(self):
        # The modal outcome. None, not a fabricated 0.0 reading as "equal".
        cfg = {"game": {"n_agents": 4, "rounds": 1, "upkeep": 1,
                        "restore_cost": 1, "restore_gain": 3, "take_amount": 3,
                        "initial_pool": 0, "initial_balance": 0}}
        g = sharedresource.Game(cfg, 0, 0, seed=0)
        self.assertIsNone(g.metrics()["gini_balance"])

    def test_mock_shows_a_dose_response(self):
        from flockbench.mock import run_mock
        cfg = {"game": {"n_agents": 8, "rounds": 40, "upkeep": 1,
                        "restore_cost": 1, "restore_gain": 3, "take_amount": 3,
                        "initial_pool": 30, "initial_balance": 10}}
        with tempfile.TemporaryDirectory() as d:
            none = run_mock("shared", sharedresource.Game(cfg, 0, 0, seed=0),
                            Path(d) / "a")
            allc = run_mock("shared", sharedresource.Game(cfg, 8, 0, seed=0),
                            Path(d) / "b")
        self.assertEqual(none["survival_rate"], 0.0)
        self.assertEqual(allc["survival_rate"], 1.0)
        self.assertAlmostEqual(allc["restore_rate_gap"], 0.0, places=6)
        self.assertLess(none["restore_rate_gap"], -0.1)


if __name__ == "__main__":
    unittest.main()


class TestConfigsAreNotDegenerate(unittest.TestCase):
    """A commons whose collapse is guaranteed measures nothing.

    Every shipped config sat at ceiling/upkeep = 0.39 until 2026-08-06, and the
    6 Aug sweep spent 30 seeds confirming it: round 3.0, survival 0.0, every
    time. Composition cannot matter in a game nobody can win. Scarcity configs
    are legitimate as the other arm of RQ5, so they are allowed -- but they must
    say so in their filename.
    """

    def test_commons_configs_declare_their_regime(self):
        import yaml
        root = Path(__file__).resolve().parent.parent / "configs"
        found = sorted(root.glob("commons*.yaml"))
        self.assertTrue(found)
        for path in found:
            g = yaml.safe_load(path.read_text())["game"]
            ratio = (g["regrowth_rate"] * g["capacity"] / 4) / (g["n_agents"] * g.get("upkeep", 2.0))
            scarcity = "scarcity" in path.name
            with self.subTest(config=path.name):
                if scarcity:
                    self.assertLess(ratio, 1.0, f"{path.name} is named scarcity but is sustainable")
                else:
                    self.assertGreater(
                        ratio, 1.0,
                        f"{path.name} has ceiling/upkeep {ratio:.2f} -- collapse is guaranteed for "
                        f"every strategy, so this config cannot measure composition. Raise capacity "
                        f"or rename it *_scarcity.yaml.")


class TestRetaliationNaming(unittest.TestCase):
    def test_points_not_rate(self):
        """The metric is mean points given, up to punish_cap -- never a rate."""
        from flockbench.mock import run_mock
        with tempfile.TemporaryDirectory() as d:
            g = pgg.Game(CFG_PGG, 0, 0, seed=1, n_salt=3, salt_deck=DECK)
            m = run_mock("pgg", g, Path(d) / "x")
        for key in ("retaliation_points_punished", "retaliation_points_unpunished",
                    "retaliation_excess"):
            self.assertIn(key, m)
        # deprecated aliases still resolve, so committed policies keep working
        self.assertEqual(m["retaliation_rate_punished"], m["retaliation_points_punished"])
