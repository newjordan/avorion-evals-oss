"""Exercise the public CLI and adapters without a game or external service."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from avorion_eval import adapters, benchmark, decisions
from avorion_eval.__main__ import main


class BenchmarkTests(unittest.TestCase):
    def test_schedule_and_bad_seeds(self):
        self.assertEqual(benchmark.schedule(0), benchmark.schedule(0))
        self.assertNotEqual(benchmark.schedule(0)[1], benchmark.schedule(1)[1])
        for seed in (True, -1, 2**32, "123", 1.5):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                benchmark.schedule(seed)

    def test_bad_json_is_invalid_but_incorrect_action_is_a_failure(self):
        case = decisions.cases(7)[0]
        for raw in ('{"action":"a","action":"b"}', '{"a":{"n":0,"n":1}}',
                    '{"a":NaN}', '{"a":1e999}', b'{"a":"\xff"}', '[]', 'null',
                    'answer: {}', '{} {}', '{"a":"\\ud800"}', '{}'.encode("utf-16")):
            with self.subTest(raw=raw):
                action, status, _ = benchmark.score(case, raw)
                self.assertIsNone(action)
                self.assertEqual(status, "invalid")
        self.assertEqual(benchmark.score(case, '{"action":"unknown"}')[1], "fail")

    def test_regrade_rejects_tampering(self):
        saved = benchmark.run(8, "reference", decisions.reference)
        self.assertEqual(benchmark.verify(saved)["passed"], len(saved["results"]))
        edits = {
            "hash": lambda r: r.update(suite_sha256="0" * 64),
            "version": lambda r: r.update(version="unknown"),
            "missing row": lambda r: r["results"].pop(),
            "reordered": lambda r: r["results"].reverse(),
            "case": lambda r: r["results"][0]["case"].update(observation={}),
            "action": lambda r: r["results"][0].update(action={"action": "unknown"}),
            "status": lambda r: r["results"][0].update(status="fail"),
            "reason": lambda r: r["results"][0].update(reason="unverified"),
            "duration": lambda r: r["results"][0].update(elapsed_ms=-1),
            "counts": lambda r: r["counts"].update(passed=0),
        }
        for name, edit in edits.items():
            with self.subTest(name=name):
                copy = deepcopy(saved)
                edit(copy)
                with self.assertRaises(ValueError):
                    benchmark.verify(copy)

    def test_agent_cannot_mutate_the_schedule(self):
        def mutate(case):
            action = decisions.reference(case)
            case["observation"].clear()
            return action

        saved = benchmark.run(7, "mutating agent", mutate)
        self.assertEqual(benchmark.verify(saved)["passed"], len(saved["results"]))


class AdapterTests(unittest.TestCase):
    def test_command_reads_one_case_without_api_key(self):
        program = (
            "import json, os, sys\n"
            "case = json.loads(sys.stdin.readline())\n"
            "assert sys.stdin.read() == ''\n"
            "assert 'AVORION_EVAL_API_KEY' not in os.environ\n"
            "print(json.dumps({'action':'mine', 'target':case['rock']}))"
        )
        command = shlex.join([sys.executable, "-I", "-c", program])
        with patch.dict(os.environ, AVORION_EVAL_API_KEY="test-only"):
            call = adapters.command_agent(command, 5)
            self.assertEqual(json.loads(call({"rock": "R4"})), {"action": "mine", "target": "R4"})

    def test_command_errors(self):
        for program, reason in [("raise SystemExit(7)", "code 7"),
                                ("print('x' * 1048577)", "exceeded"),
                                ("import time; time.sleep(5)", "timed out")]:
            with self.subTest(reason=reason):
                command = shlex.join([sys.executable, "-I", "-c", program])
                call = adapters.command_agent(command, 0.1 if reason == "timed out" else 5)
                with self.assertRaisesRegex(adapters.AgentError, reason):
                    call({})

    def test_bad_base_urls_rejected_before_io(self):
        for url in ("ftp://localhost", "http://example.invalid/v1", "https://user@localhost",
                    "https://localhost?x=3", "https://localhost/v1#query"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                adapters.chat_client(url, "test", 5, 32)


class MockChat(BaseHTTPRequestHandler):
    """Serve a predictable mixture of model errors, provider errors and passes."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, self.headers.get("Authorization"), request))
        index = len(self.server.requests)
        case = json.loads(request["messages"][1]["content"])
        answer = json.dumps(decisions.reference(case))
        replies = {1: "bad JSON", 2: '{"action":"unknown"}'}
        choice = {"message": {"content": replies.get(index, answer)},
                  "finish_reason": "length" if index == 3 else "stop"}
        data = {"choices": [choice]}
        if index == 4:
            data = {"choices": []}
        elif index == 5:
            data = {"detail": "private upstream diagnostic"}
        body = json.dumps(data).encode()
        self.send_response(503 if index == 5 else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, *args, expected=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(code, expected, err.getvalue())
        return out.getvalue(), err.getvalue()

    def baseline(self, name, seed=7):
        path = self.root / f"{name}-{seed}"
        out, _ = self.cli("run", "--baseline", name, "--seed", seed, "--out", path)
        self.assertEqual(json.loads(out)["agent"], "baseline/" + name)
        return path / "results.json"

    def test_round_trip_pair_and_reject_mismatched_seed(self):
        cases = [json.loads(line) for line in self.cli("cases", "--seed", 7)[0].splitlines()]
        self.assertEqual(cases, decisions.cases(7))
        left, right = self.baseline("reference"), self.baseline("idle")
        out, _ = self.cli("verify", left)
        self.assertTrue(json.loads(out)["consistent"])
        self.assertEqual(json.loads(out)["counts"]["passed"], len(cases))
        self.assertTrue(left.with_name("report.html").is_file())
        out, _ = self.cli("compare", left, right)
        pairs = json.loads(out)["paired_cases"]
        self.assertFalse(pairs["right_only"] or pairs["neither"])
        self.assertCountEqual(pairs["both_pass"] + pairs["left_only"], [c["id"] for c in cases])
        _, err = self.cli("compare", left, self.baseline("idle", 13), expected=2)
        self.assertIn("different schedules", err)

    def test_multiple_seeds_preserve_order_and_pair_by_case(self):
        left, right = self.root / "left", self.root / "right"
        for path, agent in ((left, "reference"), (right, "idle")):
            self.cli("run", "--baseline", agent, "--seeds", 9, 7, 2, "--out", path)
            self.cli("verify", path / "results.json")
        saved = json.loads((left / "results.json").read_text())
        self.assertEqual(saved["counts"]["passed"], 36)
        self.assertEqual(saved["seed"], [9, 7, 2])
        self.assertTrue(saved["results"][0]["case"]["id"].startswith("9/"))
        self.assertIn("3 seeds", (left / "report.html").read_text())
        paired, _ = self.cli("compare", left / "results.json", right / "results.json")
        ids = sum(json.loads(paired)["paired_cases"].values(), [])
        self.assertEqual(len(set(ids)), 36)
        self.cli("cases", "--seeds", 9, 9, expected=2)
        self.cli("cases", "--seeds", 2, -1, expected=2)
        self.assertEqual(self.cli("cases", "--seeds", 7), self.cli("cases", "--seed", 7))

    def test_refuse_overwrite_and_invalid_config(self):
        saved = self.baseline("idle")
        before = saved.read_bytes()
        self.cli("run", "--baseline", "reference", "--out", saved.parent, expected=2)
        self.assertEqual(saved.read_bytes(), before)
        target = self.root / "unused"
        for args in (("--model", "test"), ("--baseline", "idle", "--timeout", "nan"),
                     ("--baseline", "reference", "--seed", "-1")):
            self.cli("run", *args, "--out", target, expected=2)
            self.assertFalse(target.exists())

    def test_loopback_chat_preserves_coverage_and_does_not_retry(self):
        server = HTTPServer(("127.0.0.1", 0), MockChat)
        self.addCleanup(server.server_close)
        server.requests = []
        worker = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/v1/"
        target = self.root / "chat"
        env = {"AVORION_EVAL_API_KEY": "fake-loopback-key", "no_proxy": "*"}
        with patch.dict(os.environ, env, clear=True):
            out, _ = self.cli("run", "--model", "stub", "--base-url", url, "--seed", 7,
                              "--max-tokens", 128, "--timeout", 5, "--out", target, expected=2)
        cases = decisions.cases(7)
        self.assertEqual(len(server.requests), len(cases))
        for (path, auth, payload), case in zip(server.requests, cases, strict=True):
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(auth, "Bearer fake-loopback-key")
            self.assertEqual(payload["model"], "stub")
            self.assertEqual(payload["temperature"], 0)
            self.assertEqual(payload["max_tokens"], 128)
            self.assertEqual(payload["messages"][0], {"role": "system", "content": benchmark.PROMPT})
            self.assertEqual(json.loads(payload["messages"][1]["content"]), case)

        expected = dict(total=len(cases), passed=len(cases) - 5, failed=1, invalid=1, errors=3)
        self.assertEqual(json.loads(out)["counts"], expected)
        saved = target / "results.json"
        checked, _ = self.cli("verify", saved)
        self.assertEqual(json.loads(checked)["counts"], expected)
        _, err = self.cli("compare", saved, self.baseline("idle"), expected=2)
        self.assertIn("provider errors", err)
        for path in (saved, target / "report.html"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("fake-loopback-key", text)
            self.assertNotIn("private upstream diagnostic", text)
