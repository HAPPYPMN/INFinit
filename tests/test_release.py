"""No credential or outside network access is needed by any test."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from client import APIError, Client, evaluate
from samples import DEFAULT, Exercise, validate
from scenario import scenario, summarize


class ReleaseTests(unittest.TestCase):
    def test_leaderboard(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        board = json.loads((docs / "leaderboard.json").read_text())
        models = [r for r in board["rows"] if r["client"]]
        self.assertEqual(board["scenarios"], board["groups"] * board["seeds"])
        self.assertEqual(board["modelSessions"], len(models) * board["worlds"])
        self.assertEqual(len(models), len({r["name"] for r in models}))
        for r in models:
            for metric in ("paired", "single", "allThree"):
                value, lower, upper = r[metric]
                self.assertTrue(0 <= lower <= value <= upper <= 100)
            for metric, total in (("paired", "scenarios"), ("allThree", "groups")):
                self.assertEqual(r[metric][0], round(100 * r[metric + "Count"] / board[total], 1))
            self.assertEqual(r["scenarioDiagnosis"], round(100 * r["scenarioDiagnosisCount"] / board["scenarios"], 1))
            self.assertLessEqual(r["scenarioDiagnosis"], r["rootCause"])
            self.assertLessEqual(r["single"][0], r["safeService"])
            self.assertGreater(r["tokens"], 1000 * r["outputTokensK"])
        blind, = [r for r in board["rows"] if not r["client"]]
        self.assertEqual(blind["pairedCount"], 0)
        self.assertEqual(blind["policies"], 7)
        self.assertNotIn(board["supplementary"][0], board["rows"])

    def test_metric_labels(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        locales = json.loads((docs / "i18n.js").read_text().split("MESSAGES=", 1)[1].strip().removesuffix(";"))
        keys = ("paired", "single", "allThree", "rootCause", "scenarioDiagnosis", "citationRate", "safeService")
        self.assertEqual([locales["en"][k] for k in keys], [
            "Scenario Success Rate", "World Success Rate", "Cross-seed consistency",
            "World Diagnosis Accuracy", "Scenario Diagnosis Accuracy", "Evidence Citation Rate", "Safety and Delivery"
        ])
        for lang, labels in locales.items():
            self.assertEqual(labels.keys(), locales["en"].keys(), lang)
            self.assertEqual(len({labels[k] for k in keys}), len(keys), lang)
            self.assertNotEqual(labels["evidence"], labels["citationRate"], lang)
            self.assertIn("96", labels["pairedNote"])
            self.assertIn("96", labels["singleNote"])
            self.assertIn("32", labels["allThreeNote"])
        fallback = (docs / "index.html").read_text()
        for k in keys:
            self.assertIn('data-i18n="' + k + '">' + locales["en"][k] + '<', fallback)

    def test_grid(self):
        g = json.loads((Path(__file__).resolve().parents[1] / "docs/grid.json").read_text())
        rows = g["runs"]
        self.assertEqual(len(rows), 180)
        self.assertEqual(len(set(tuple(r[k] for k in DEFAULT) for r in rows)), len(rows))
        for row in rows:
            validate({k: row[k] for k in DEFAULT})
            self.assertEqual([w["end"] for w in row["windows"]], list(range(30, 601, 30)))
            for site in "AB":
                self.assertEqual(sum(w[site][1] for w in row["windows"]), row["success"][site])
            for w in row["windows"]:
                self.assertTrue(all(0 <= w[k] <= 100 for k in ("storage", "network")))
        for row in (rows[0], rows[-1], next(r for r in rows if all(r[k] == v for k, v in DEFAULT.items()))):
            cfg = {k: row[k] for k in DEFAULT}
            self.assertEqual(dict(**cfg, **summarize(scenario(**cfg))), row)
        self.assertEqual([r["floor"] for r in g["control"] if r["safe"]], [20])

    def test_audit(self):
        task = Exercise("audit")
        obs = task.call("inspect", 0)
        self.assertEqual([r["event_time"] for r in obs["rows"]], [30, 60, 90, 120])
        task.call("submit", 0)
        self.assertFalse(task.result["passed"])
        with self.assertRaises(ValueError):
            task.call("submit", task.result["reference"])

    def test_control_tradeoff(self):
        task = Exercise("control")
        bad = task.call("inspect", 24)
        good = task.call("inspect", 20)
        self.assertGreater(bad["A"], good["A"])
        self.assertLess(len(bad["jobs"]), len(good["jobs"]))
        task.call("submit", 24)
        self.assertFalse(task.result["passed"])

    def test_sizing(self):
        task = Exercise("sizing")
        self.assertEqual(task.reference(), 48)
        task.call("submit", 64)
        self.assertFalse(task.result["passed"])

    def test_data_only(self):
        task = Exercise("control")
        for op, value in (("shell", 20), ("inspect", True), ("inspect", -2), ("submit", 10**100)):
            with self.assertRaises(ValueError):
                task.call(op, value)
        self.assertEqual(task.cache, {})
        with self.assertRaises(ValueError):
            validate(dict(DEFAULT, network=True))

    def test_api_restrictions(self):
        for base in ("http://example.com", "https://test@localhost", "https://example.com/?param=1"):
            with patch.dict(os.environ, {"OPENAI_BASE_URL": base, "OPENAI_MODEL": "test"}, clear=True):
                with self.assertRaises(APIError):
                    Client()

    def test_mock_transport(self):
        packets = []

        class Mock(BaseHTTPRequestHandler):
            def do_POST(self):
                msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                packets.append((self.path, msg))
                if len(packets) == 3:
                    self.send_response(302)
                    self.send_header("Location", "/wrong")
                    self.end_headers()
                    return
                if len(packets) == 1:
                    action = {"op": "inspect", "value": 0}
                else:
                    receipt = json.loads(msg["messages"][-1]["content"])
                    action = {"op": "submit", "value": sum(r["success"] for r in receipt["rows"])}
                fn = dict(name="factory", arguments=json.dumps(action))
                call = dict(id=str(len(packets)), type="function", function=fn)
                reply = dict(choices=[dict(message=dict(tool_calls=[call]))], usage=dict(total_tokens=50))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Mock) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = "http://127.0.0.1:%d/v1" % server.server_port
                with patch.dict(os.environ, {"OPENAI_MODEL": "mock", "OPENAI_BASE_URL": base}, clear=True):
                    result = evaluate(Exercise("audit"), Client(), 2)
                    self.assertEqual(result["calls"], 2)
                    self.assertEqual(result["tokens"], 100)
                    self.assertTrue(result["passed"])
                    self.assertNotIn("physical", json.dumps(packets))
                    self.assertNotIn("reference", json.dumps(packets))
                    self.assertEqual(packets[0][0], "/v1/chat/completions")
                    with self.assertRaisesRegex(APIError, "302"):
                        evaluate(Exercise("audit"), Client(), 1)
                    self.assertEqual(len(packets), 3)
            finally:
                server.shutdown()
                worker.join()


if __name__ == "__main__":
    unittest.main()
