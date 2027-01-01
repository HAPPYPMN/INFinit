"""Cross-check derived counts against the shipped web leaderboard and edge cases."""
import json
from pathlib import Path
import unittest

from paper.metrics import Outcome, compare_actions, evaluate_attempts
from paper.reproduce import compute, group, read


class ReplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stats = compute()

    def test_leaderboard(self):
        board = Path(__file__).resolve().parents[1] / "docs" / "leaderboard.json"
        expected = {t["name"]: t for t in json.loads(board.read_text(encoding="utf-8"))["rows"] if t["client"]}
        actual = [r for r in self.stats["agents"] if r["cohort"] != "sensitivity"]
        self.assertEqual(set(expected), {t["agent"] for t in actual})
        for r in actual:
            with self.subTest(agent=r["agent"]):
                web = expected[r["agent"]]
                self.assertEqual(r["worlds"], 216)
                self.assertEqual(r["scenarios_passed"], web["pairedCount"])
                for left, right in (("scenario_success", "paired"), ("world_success", "single"), ("all_three", "allThree")):
                    self.assertEqual([round(x, 1) for x in r[left]], web[right])
                for left, right in (("scenario_diagnosis", "scenarioDiagnosis"), ("world_diagnosis", "rootCause"),
                                    ("evidence_access", "evidence"), ("citation", "citation"),
                                    ("submitted_safe_delivery", "safeService")):
                    self.assertEqual(round(r[left], 1), web[right])
                self.assertEqual(round(r["tokens"]), web["tokens"])
                self.assertEqual(round(r["wall_s"]), web["wallSeconds"])

    def test_group_boundaries(self):
        rows = read("main")
        self.assertEqual(len(rows), 288)
        for key, agent in group(rows, "agent").items():
            self.assertEqual(len({row["block"] for row in agent}), 32)
            self.assertEqual(len(group(agent, "domain")), 8)
            self.assertTrue(all(len(groups) == 4 for groups in group(agent, "domain").values()))
            self.assertTrue(all(t["worlds"] in (6, 12) for t in agent))
            self.assertTrue(all(0 <= t["joint_successes"] <= 3 for t in agent))

    def test_equal_group_weight(self):
        from paper.reproduce import equal_groups
        rows = [{"worlds": 6, "ok": 6}, {"worlds": 12, "ok": 0}]
        self.assertEqual(equal_groups(rows, "ok"), 0.5)

    def test_outcome_is_separate_from_diagnosis(self):
        ok = Outcome(True, True, True, True, True, "other")
        self.assertTrue(ok.success)
        self.assertFalse(ok.diagnosed("cause"))
        self.assertEqual(ok.classify("cause", []), "success")
        wrong = Outcome(True, False, False, True, True, "cause plus text")
        self.assertFalse(wrong.diagnosed("cause"))
        self.assertEqual(wrong.classify("cause", []), "wrong")

    def test_policies_and_incomplete_attempts(self):
        win = Outcome(True, True, True, True, True)
        loss = Outcome(True, True, False, True, True)
        lock = Outcome(True, True, True, True, False)
        trials = [[win, loss], [loss, win]]
        self.assertTrue(evaluate_attempts(trials, 2, "independent"))
        self.assertFalse(evaluate_attempts(trials, 2, "synchronous"))
        self.assertTrue(evaluate_attempts([[win], [loss, win]], 2, "commit"))
        self.assertFalse(evaluate_attempts([[lock], [win]], 2, "commit"))
        with self.assertRaises(ValueError):
            evaluate_attempts([[loss], [win]], 2, "commit")

    def test_action_similarity(self):
        net = {"kind": "reserve", "site": "local", "params": {"resource": "network"}}
        storage = {"kind": "reserve", "site": "local", "params": {"resource": "storage"}}
        other = {"kind": "intake", "site": "local"}
        self.assertEqual(compare_actions([storage], [net]), dict(overlap=True, all_kinds=True, ordered=False, exact=False))
        self.assertFalse(compare_actions([other, net], [net, other])["ordered"])
        self.assertTrue(compare_actions([storage, net, other], [net, other])["ordered"])
        self.assertFalse(compare_actions([], [net])["overlap"])


if __name__ == "__main__":
    unittest.main()
