"""Standalone report checks with no browser or model dependency."""

from html.parser import HTMLParser
import unittest

from avorion_eval.report import render


def sample():
    return {
        "schema": "avorion-decisions-v1",
        "agent": "Local policy",
        "seed": 117,
        "suite_sha256": "a" * 64,
        "counts": {"total": 4, "passed": 1, "failed": 1, "invalid": 1, "errors": 1},
        "results": [
            {
                "case": {
                    "id": f"case-{i}",
                    "task": "economy" if i < 2 else "first_ship",
                    "observation": {"credits": 244, "cargo": [12, 10, 2]},
                    "instruction": "Choose one command.",
                    "action_schema": '{"action":"mine","target":<rock ID>}',
                },
                "status": status,
                "reason": reason,
                "action": {"action": "idle"} if i < 2 else None,
                "elapsed_ms": (i + 1) * 750.25,
            }
            for i, (status, reason) in enumerate([
                ("pass", "Goal reached"),
                ("fail", "Target outside mining range"),
                ("invalid", "Malformed JSON"),
                ("error", "Connection refused"),
            ])
        ],
    }


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


class ReportTests(unittest.TestCase):
    def test_all_outcomes_and_breakdown(self):
        result = sample()
        html = render(result)
        self.assertEqual(html, render(result))
        self.assertEqual(html.count("<details "), 4)
        self.assertIn("<td>1</td><td>1</td><td>0</td><td>0</td>", html)
        self.assertIn("<td>0</td><td>0</td><td>1</td><td>1</td>", html)
        self.assertIn("Invalid reply", html)
        self.assertIn("Provider error", html)
        self.assertIn("Incomplete run", html)
        self.assertIn("Choose one command.", html)
        self.assertIn("&lt;rock ID&gt;", html)
        self.assertIn("idle", html)
        self.assertIn("244", html)
        self.assertIn("Connection refused", html)
        self.assertIn('type="checkbox"', html)

    def test_untrusted_text_is_only_text(self):
        result = sample()
        markup = '</pre><script>alert(1)</script><img src="example"> & \' "'
        result.update(agent=markup, suite_sha256=markup, seed=markup, schema=markup)
        row = result["results"][0]
        row.update(action={markup: markup}, reason=markup)
        row["case"].update(instruction=markup, observation={markup: markup},
                           id=markup, task=markup, action_schema=markup)
        parser = Tags()
        html = render(result)
        parser.feed(html)
        self.assertNotIn("script", parser.tags)
        self.assertNotIn("img", parser.tags)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("default-src 'none'", html)

    def test_consistency_and_unknown_status(self):
        result = sample()
        result["counts"]["passed"] = 4
        with self.assertRaises(ValueError):
            render(result)
        result["results"][0]["status"] = 'other" onclick="unsafe'
        with self.assertRaises(ValueError):
            render(result)

    def test_empty_run(self):
        result = sample()
        result["results"] = []
        result["counts"] = dict.fromkeys(result["counts"], 0)
        html = render(result)
        self.assertIn("No decisions recorded", html)
        self.assertNotIn('type="checkbox"', html)
