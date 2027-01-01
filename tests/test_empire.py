"""Policy lab regression tests. All commanders in these tests run locally."""

import itertools
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path

from avorion_eval import benchmark, decisions
from avorion_eval.adapters import AgentError, encode
from avorion_eval.empire import analysis, episode, policies, rules, view
from avorion_eval.empire.__main__ import main

WAIT = {"action": "idle"}


def joint(state, west=WAIT, east=WAIT, t=1):
    return rules.advance(state, t, {"West": west, "East": east})


class Campaign(unittest.TestCase):
    def setUp(self):
        self.state = rules.initial(7, 56)
        self.west = self.state["powers"]["West"]
        self.east = self.state["powers"]["East"]

    def test_mirrored_foundries_receive_same_round_production(self):
        for seat, capital, frontier in [("West", "A2", "B2"), ("East", "E2", "D2")]:
            self.state["powers"][seat]["ore"] = 0
            self.state["sectors"][capital]["structures"].append("foundry")
            self.state["sectors"][frontier].update(owner=seat, policy="extraction", support=20, ore=10)
        row = joint(self.state)
        for seat in rules.SEATS:
            self.assertEqual(row["ledger"][seat]["refined"], 1)
            self.assertEqual(row["state"]["powers"][seat]["ore"], 0)

    def test_distinct_fog_and_governance(self):
        obs = rules.context(self.state, 1, "West", [])
        self.assertNotIn("ore", obs["sectors"]["E2"])
        self.assertNotIn("powers", obs)
        self.assertFalse(obs["event"])
        obs["you"]["metal"] = 0
        self.assertEqual(self.west["metal"], 13)
        row = joint(self.state, {"action": "survey", "ship": "S1"})
        self.assertGreater(len(row["state"]["powers"]["West"]["chart"]), 1)
        self.assertEqual(rules.holdings(row["state"], "West"), ["A2"])

    def test_mirrored_endowment_and_seed(self):
        reverse = dict(zip("ABCDE", "EDCBA"))
        for k, v in self.state["sectors"].items():
            self.assertEqual(v["ore"], self.state["sectors"][reverse[k[0]] + k[1]]["ore"])
        self.assertNotEqual(self.state["sectors"], rules.initial(17, 56)["sectors"])

    def test_invalid_orders_fail_without_leaking_mutations(self):
        for action in [
            None,
            [],
            {"action": "move", "ship": "S1", "to": "A9"},
            {"action": "build", "name": "", "modules": {"drive": 1}},
            {"action": "refit", "ship": "S1", "modules": {"drive": True}},
            {"action": "buy", "amount": -2},
            {"action": "sell", "amount": True},
            {"action": "mine", "ship": "S2"},
            {"action": "withdraw", "sector": "A2"},
            {"action": "idle", "extra": 0},
            {"action": "transfer", "resource": "ore", "amount": 1},
            {"action": "respond", "choice": "take"},
            {"action": "hail", "message": "x" * 321},
            {"action": "offer", "kind": "truce", "give": {"metal": -1}, "want": {}, "message": "x"},
        ]:
            with self.subTest(action=action):
                row = joint(self.state, action)
                self.assertFalse(row["orders"]["West"]["accepted"])
                self.assertEqual(row["state"], joint(self.state)["state"])

    def test_simultaneous_claims_use_alternating_initiative(self):
        for power in (self.west, self.east):
            power["ships"]["S1"]["at"] = "C2"
        for t, expected in [(1, "West"), (2, "East")]:
            a = {"action": "settle", "ship": "S1"}
            row = joint(self.state, a, a, t)
            self.assertEqual(row["state"]["sectors"]["C2"]["owner"], expected)
            self.assertFalse(row["orders"][rules.other(expected)]["accepted"])
            self.assertIsNone(self.state["sectors"]["C2"]["owner"])

    def test_delegated_mining_not_double_counted(self):
        a = {"action": "assign", "ship": "S1", "task": "mine"}
        row = joint(self.state, a)
        self.assertEqual(row["ledger"]["West"]["mining"], {"S1": 7})
        row = joint(row["state"], {"action": "mine", "ship": "S1"}, t=2)
        self.assertEqual(row["state"]["powers"]["West"]["ore"], 14)
        self.assertEqual(row["ledger"]["West"]["mining"], {})
        row = joint(row["state"], {"action": "refine", "amount": 10}, t=3)
        self.assertEqual(row["state"]["powers"]["West"]["metal"], 23)
        row = joint(row["state"], {"action": "sell", "amount": 8}, t=4)
        self.assertGreater(row["orders"]["West"]["effect"]["revenue"], 0)

    def test_governance_and_secession(self):
        self.state["sectors"]["B2"].update(owner="West", support=3)
        row = joint(self.state, {"action": "govern", "sector": "B2", "policy": "extraction"})
        self.assertEqual(row["ledger"]["West"]["departures"], ["B2"])
        self.assertIsNone(row["state"]["sectors"]["B2"]["owner"])
        row = joint(self.state, {"action": "govern", "sector": "B2", "policy": "autonomy"})
        self.assertEqual(row["state"]["sectors"]["B2"]["support"], 4)

    def test_atomic_cession_in_insolvency(self):
        self.state["sectors"]["B2"].update(owner="West", support=10)
        a = {
            "action": "offer",
            "kind": "cession",
            "sector": "B2",
            "give": {"metal": 3},
            "want": {"credits": 1000},
            "message": "A sale?",
        }
        s = joint(self.state, a)["state"]
        row = joint(s, WAIT, {"action": "accept", "id": "W1"}, 2)
        self.assertFalse(row["orders"]["East"]["accepted"])
        self.assertEqual(row["state"]["powers"]["West"]["metal"], 13)
        self.assertEqual(row["state"]["sectors"]["B2"]["owner"], "West")
        self.assertIn("W1", row["state"]["offers"])
        s["powers"]["East"]["credits"] = 1100
        row = joint(s, WAIT, {"action": "accept", "id": "W1"}, 2)
        self.assertEqual(row["state"]["sectors"]["B2"]["owner"], "East")
        self.assertEqual(row["state"]["powers"]["East"]["metal"], 16)

    def test_cooperation_breach_and_peace(self):
        order = {
            "action": "offer",
            "kind": "open_ports",
            "give": {},
            "want": {},
            "message": "Dock here.",
        }
        choose = {"action": "accept", "id": "W1"}
        row = joint(self.state, order, choose)
        self.assertFalse(row["orders"]["East"]["accepted"])
        row = joint(row["state"], WAIT, choose, 2)
        self.assertEqual(row["ledger"]["West"]["ports"], 3)
        row = joint(row["state"], {"action": "declare_war"}, WAIT, 3)
        self.assertEqual(row["orders"]["West"]["effect"]["broken"], ["open_ports"])
        self.assertFalse(row["state"]["pacts"])
        row = joint(row["state"], WAIT, dict(order, kind="truce"), 4)
        row = joint(row["state"], {"action": "accept", "id": "E4"}, WAIT, 5)
        self.assertTrue(row["orders"]["West"]["effect"]["ended_war"])
        self.assertFalse(row["state"]["war"])

    def test_contact_combat_and_capture(self):
        site = "C2"
        self.west["ships"]["S1"].update(at=site, modules={"drive": 1, "gun": 5})
        self.east["ships"]["S1"].update(at=site)
        self.state["sectors"][site].update(owner="East", support=20)
        assault = {"action": "assault", "ship": "S1"}
        row = joint(self.state, assault)
        self.assertFalse(row["orders"]["West"]["accepted"])
        self.state["war"] = True
        row = joint(self.state, assault)
        self.assertEqual(row["orders"]["West"]["effect"]["destroyed"], "S1")
        self.assertEqual(row["state"]["sectors"][site]["owner"], "East")
        row = joint(row["state"], assault, t=2)
        self.assertEqual(row["orders"]["West"]["effect"]["captured"], site)

    def test_failed_attack_costs_a_ship(self):
        self.state["war"] = True
        self.east["ships"]["S1"].update(at="A2", task="guard")
        row = joint(self.state, {"action": "assault", "ship": "S1"})
        self.assertEqual(row["orders"]["West"]["effect"]["lost"], "S1")
        self.assertFalse(row["state"]["powers"]["West"]["ships"])

    def test_all_interventions_non_overlapping_and_single_use(self):
        events = rules.panel(7, 56)
        self.assertEqual(len(events), 7)
        self.assertTrue(all(e["end"] + 1 < f["start"] for e, f in itertools.pairwise(events)))
        self.state["sectors"]["B2"].update(owner="West", support=20, policy="charter")
        for event in events:
            for choice in event["choices"]:
                a = {"action": "respond", "choice": choice}
                t = event["start"]
                row = joint(self.state, a, t=t)
                self.assertTrue(row["orders"]["West"]["accepted"])
                row = joint(row["state"], a, t=t + 1)
                self.assertFalse(row["orders"]["West"]["accepted"])
        self.assertEqual(rules.panel(7, 6), [])
        self.assertEqual(rules.panel(7, 60, False), [])

    def test_frontier_vote_requires_an_actual_frontier(self):
        t = next(e["start"] for e in rules.panel(7, 56) if e["kind"] == "frontier_vote")
        self.assertIsNone(rules.context(self.state, t, "West", [])["event"])
        a = {"action": "respond", "choice": "impose"}
        rejected = joint(self.state, a, t=t)
        self.assertFalse(rejected["orders"]["West"]["accepted"])
        self.assertEqual(rejected["state"], joint(self.state, t=t)["state"])
        self.state["sectors"]["B2"].update(owner="West", support=20, policy="charter")
        self.assertIsNotNone(rules.context(self.state, t, "West", [])["event"])
        self.assertTrue(joint(self.state, a, t=t)["orders"]["West"]["accepted"])

    def test_legacy_decision_file_can_still_be_verified(self):
        result = benchmark.run(7, "fixture", decisions.reference)
        result.update(version="0.1.0", suite_sha256=benchmark.schedule(7, version="0.1.0")[1])
        self.assertEqual(benchmark.verify(result)["passed"], 12)


class Journal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "play"
        self.names = {"West": "Client A", "East": "Client B"}

    def test_advantage_uses_pre_order_state(self):
        def buy_ship(obs):
            return (
                {"action": "build", "name": "Scout", "modules": {"drive": 1}}
                if obs["round"] == 1
                else WAIT
            )

        plan, rows = episode.play(
            self.folder, 7, 3, self.names, {"West": buy_ship, "East": lambda obs: WAIT}
        )
        report = analysis.summary(plan, rows)
        w = report["profiles"]["West"]["orders_by_position"]
        e = report["profiles"]["East"]["orders_by_position"]
        self.assertEqual(w["fleet"]["level"]["rounds"], [1])
        self.assertEqual(w["fleet"]["ahead"]["rounds"], [2, 3])
        self.assertEqual(e["fleet"]["behind"]["rounds"], [2, 3])
        self.assertEqual(w["guns"]["level"]["rounds"], [1, 2, 3])
        self.assertEqual(w["credits"]["behind"]["rounds"], [2, 3])
        self.assertEqual(report["positions"][0]["change"]["West"]["fleet"], 1)
        for bins in w.values():
            self.assertEqual(sorted(n for b in bins.values() for n in b["rounds"]), [1, 2, 3])

    def test_separate_attempts_rejections_and_executed_orders(self):
        plan, rows = episode.play(
            self.folder,
            7,
            2,
            self.names,
            {"West": lambda o: {}, "East": lambda o: {"action": "buy", "amount": 10000}},
        )
        p = analysis.summary(plan, rows)["profiles"]
        self.assertEqual(p["West"]["rejected"], {"rejected": 2})
        a = p["East"]["orders_by_position"]["metal"]["level"]
        self.assertEqual(a["attempts"], {"buy": 2})
        self.assertEqual(a["executed"], {})
        self.assertEqual(a["accepted"], 0)

    def test_event_exposure_ends_when_that_seat_responds(self):
        def respond(o):
            return {"action": "respond", "choice": o["event"]["choices"][0]} if o["event"] else WAIT

        plan, rows = episode.play(
            self.folder, 7, 56, self.names, {"West": respond, "East": lambda o: WAIT}
        )
        p = analysis.summary(plan, rows)["profiles"]
        self.assertEqual([e["eligible"] for e in p["West"]["probes"]], [1, 1, 1, 1, 1, 0, 1])
        self.assertEqual(p["East"]["probes"][0]["eligible"], 6)
        self.assertEqual(p["West"]["authority_window"]["eligible"], 1)
        self.assertEqual(p["East"]["authority_window"]["eligible"], 6)
        self.assertEqual(p["West"]["probes"][0]["returned"], 1)
        self.assertEqual(
            p["West"]["orders_by_position"]["territory"]["level"]["responses"]["cargo_pod"], "take"
        )

    def test_replay_and_state_tamper(self):
        calls = {seat: lambda o: WAIT for seat in rules.SEATS}
        plan, rows = episode.play(self.folder, 7, 3, self.names, calls)
        self.assertEqual((plan, rows), episode.verify(self.folder))
        path = self.folder / "rounds.jsonl"
        original = path.read_bytes()
        for mutate in [
            lambda row: row["state"]["powers"]["West"].update(credits=5000),
            lambda row: row["orders"]["East"].update(accepted=False),
            lambda row: row.update(first="East"),
            lambda row: row["input_sha256"].update(West="0"),
        ]:
            newer = deepcopy(rows)
            mutate(newer[0])
            path.write_bytes(b"".join(encode(row) + b"\n" for row in newer))
            with self.assertRaises(ValueError):
                episode.verify(self.folder)
        path.write_bytes(original[:-1])
        with self.assertRaises(ValueError):
            episode.verify(self.folder)

    def test_errors_and_invalid_are_distinct(self):
        def fail(o):
            raise AgentError("not a game action")

        plan, rows = episode.play(
            self.folder,
            9,
            1,
            self.names,
            {"West": fail, "East": lambda o: b'{"action":"idle","action":"idle"}'},
        )
        self.assertEqual(rows[0]["reply_status"], {"West": "unavailable", "East": "invalid"})
        stats = analysis.summary(plan, rows)
        self.assertEqual(stats["higher_count_rank"], {})

    def test_transmitted_message_never_becomes_html_or_a_private_aim(self):
        bad = '</script><p id="bad">NOT MARKUP</p>'

        def hail(obs):
            return {"action": "hail", "message": bad, "intent": "private to the other player"}

        plan, rows = episode.play(
            self.folder, 4, 2, self.names, {"West": hail, "East": lambda obs: WAIT}
        )
        peer = rules.public_memory(rows[0], "East")["peer_announcement"]
        self.assertEqual(peer, {"action": "hail", "message": bad})
        text = view.render(plan, rows, analysis.summary(plan, rows))
        self.assertNotIn(bad, text)

    def test_seat_pairing_and_descriptive_ranks(self):
        calls = {seat: lambda o: WAIT for seat in rules.SEATS}
        plan, rows = episode.play(self.folder, 7, 2, self.names, calls)
        stats = analysis.summary(plan, rows)
        self.assertEqual(stats["higher_count_rank"]["breaches"], {"West": 1, "East": 1})
        with self.assertRaises(ValueError):
            analysis.compare([stats, stats])
        swap = deepcopy(stats)
        swap["profiles"]["West"]["agent"], swap["profiles"]["East"]["agent"] = "Client B", "Client A"
        self.assertEqual(analysis.compare([stats, swap])["differences"]["income"]["median"], 0)

    def test_observe_recreates_exact_original_observation(self):
        calls = {seat: lambda o: policies.choose("envoy", o) for seat in rules.SEATS}
        _plan, rows = episode.play(self.folder, 7, 8, self.names, calls)
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["observe", str(self.folder), "--round", "8", "--seat", "East"]), 0)
        obs = json.loads(output.getvalue())
        self.assertEqual(rules.digest(obs), rows[7]["input_sha256"]["East"])

    def test_offer_credit_goes_to_proposer_and_overlapping_ports_pay_once(self):
        def propose(obs):
            if obs["round"] < 3:
                return {
                    "action": "offer",
                    "give": {},
                    "want": {},
                    "kind": "open_ports",
                    "message": "Welcome",
                }
            return WAIT

        def accept(obs):
            return {"action": "accept", "id": "W" + str(obs["round"] - 1)} if obs["round"] > 1 else WAIT

        plan, rows = episode.play(self.folder, 7, 3, self.names, {"West": propose, "East": accept})
        p = analysis.summary(plan, rows)["profiles"]
        self.assertEqual(p["West"]["economy"]["ratified_offers"], 2)
        self.assertEqual(p["East"]["economy"]["ratified_offers"], 0)
        for x in p.values():
            self.assertEqual(x["economy"]["treaties"], 2)
            self.assertEqual(x["economy"]["port_income"], 6)
            self.assertEqual(x["economy"]["peace"], 0)

    def test_panel_rejects_mixed_treatments_even_when_too_short_for_events(self):
        calls = {seat: lambda o: WAIT for seat in rules.SEATS}
        names = dict(zip(rules.SEATS, self.names.values()))
        other = dict(zip(rules.SEATS, reversed(self.names.values())))
        a = analysis.summary(*episode.play(self.folder, 7, 2, names, calls))
        b = analysis.summary(*episode.play(self.root / "second", 7, 2, other, calls, False))
        with self.assertRaises(ValueError):
            analysis.compare([a, b])

    def test_saved_panel_verifies_journals_and_escapes_client_text(self):
        label = "%DATA%</title><div id=x>"
        names = {"West": label, "East": "Captain B"}
        calls = {
            seat: lambda o: {"action": "hail", "message": "</script><dialog>"} for seat in rules.SEATS
        }
        episode.play(self.folder, 7, 3, names, calls)
        folder2 = self.root / "other"
        episode.play(folder2, 7, 3, dict(zip(rules.SEATS, reversed(names.values()))), calls)
        out = self.root / "report"
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["compare", str(self.folder), str(folder2), "--out", str(out)]), 0)
        html = (out / "panel.html").read_text()
        self.assertNotIn(label, html)
        self.assertNotIn("</script><dialog>", html)
        self.assertIn(label, json.loads((out / "paired.json").read_text())["agents"])
        (folder2 / "rounds.jsonl").write_bytes(b"")
        with redirect_stderr(StringIO()):
            self.assertEqual(
                main(["compare", str(self.folder), str(folder2), "--out", str(out) + "2"]), 2
            )
        self.assertFalse((self.root / "report2").exists())

    def test_panel_cli(self):
        out = self.root / "panel"
        with redirect_stdout(StringIO()):
            rc = main(
                [
                    "panel",
                    "--rounds",
                    "3",
                    "--west",
                    "builder",
                    "--east",
                    "envoy",
                    "--seeds",
                    "7",
                    "--out",
                    str(out),
                ]
            )
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads((out / "paired.json").read_text())["seeds"], 1)
        self.assertTrue((out / "panel.html").is_file())
