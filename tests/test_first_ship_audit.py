"""A small, entirely synthetic Bridge recording exercises the file boundary."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from avorion_eval.first_ship import audit
from avorion_eval.first_ship.crew_transaction import audit_purchase
from avorion_eval.first_ship.feedback import feedback
from avorion_eval.first_ship.fixture import start_signature
from avorion_eval.first_ship.observation import instruments
from avorion_eval.first_ship.mission import score


def tiny_png(pixel):
    def chunk(kind, contents):
        crc = zlib.crc32(kind + contents)
        return struct.pack(">I", len(contents)) + kind + contents + struct.pack(">I", crc)

    header = struct.pack(">2I5B", 1, 1, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(bytes([0, pixel]))) + chunk(b"IEND", b""))


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.episode = self.root / "episode"
        self.frames = self.episode / "frames"
        self.frames.mkdir(parents=True)
        self.state = {
            "sector": [1, 2],
            "ship": {
                "id": "craft", "hull": 100, "pos": [0, 0, 0], "cargoMax": 40,
                "resourcesByMaterial": {"iron": 100},
                "crewReadiness": {
                    "observed": True, "crewSize": 2, "quartersCapacity": 4,
                    "currentWorkforce": {"4": 2}, "requiredWorkforce": {"4": 2}},
                "nativeRecruitmentAccount": {
                    "observed": True, "craft_faction_index": 1, "native_faction_credits": 100,
                    "controlling_players": [{"player_index": 1, "craft_id": "craft",
                                             "native_player_credits": 100}]},
                "stationRecruitmentGeometry": {"observed": True, "stations": [
                    {"station_id": "station", "observed": True, "geometry_allows_hiring": True,
                     "crew_board": {"observed": True, "offers": [
                         {"offer_index": 1, "profession": 4, "available": 5}]}}]}
            }
        }
        self.build = {"action": "build", "design": {"blocks": [{"type": "Hull"}]}}
        self.flown = {"action": "fly", "target": [101, 0, 0]}
        self.outcome = self.episode / "002-outcome.json"

    def record(self, *, status="budget_completed", vision=False, hire=False, distance=101):
        start = start_signature(self.state, self.state["sector"])
        write(self.root / "fixture-proof.json", {
            "first_ship_restore_verified": True, "task_craft_id": "craft",
            "sector": self.state["sector"], "starts": [{"first_ship_signature": start}] * 2})
        write(self.episode / "start.json", {
            "signature": start, "expected_hash": start["sha256"], "raw": self.state})
        config = {"turns": 2 if status == "budget_completed" else 4, "player_index": 1,
                  "interface": "vision" if vision else "instruments"}
        write(self.episode / "config.json", config)
        rows = []
        state = copy.deepcopy(self.state)
        for i, decision in enumerate((self.build, self.flown), 1):
            before = copy.deepcopy(state)
            ship = state["ship"]
            purchase = None
            if i == 1:
                ship["resourcesByMaterial"]["iron"] -= 10
                result = {"build": {"rebuilt": True, "paid": True, "identity_preserved": True,
                                    "crew_policy": "preserve_actual", "cost": {"iron": 10}}}
            elif hire:
                decision = {"action": "hire_crew", "station_id": "station",
                            "offer_index": 1, "quantity": 1}
                result = {"request_dispatched": True,
                          "hiring_preflight": {"native_cost": 5.7, "quantity": 1}}
                account = ship["nativeRecruitmentAccount"]
                account["native_faction_credits"] -= 5
                account["controlling_players"][0]["native_player_credits"] -= 5
                board = ship["stationRecruitmentGeometry"]["stations"][0]["crew_board"]
                board["offers"][0]["available"] -= 1
                ship["crewReadiness"].update(crewSize=3, currentWorkforce={"4": 3})
                purchase = audit_purchase(
                    before, state, craft_id="craft", player_index=1, station_id="station",
                    offer_index=1, quantity=1, quoted_total=5.7,
                    money_conversion="positive_total_truncation_v1")
            else:
                ship["pos"][0] = distance
                if status == "craft_destroyed":
                    ship["hull"] = 0
                result = {"order_ok": True}
            name = f"{i:03d}-"
            row = {"turn": i, "decision": decision, "request_id": f"turn-{i}", "result": result}
            projection = instruments(before)
            projection["episode"] = {"turn": i, "turn_budget": config["turns"],
                                     "decisions_remaining_including_this": config["turns"] - i + 1}
            if rows:
                projection["previous_action"] = feedback(rows[-1])
            content = [{"type": "text", "text": json.dumps(projection)}]
            for j, (phase, snapshot) in enumerate((("before", before), ("after", state))):
                nonce = 2 * i + j
                png = tiny_png(nonce)
                file = f"turn-{i}-{phase}.png"
                (self.frames / file).write_bytes(png)
                row[phase] = copy.deepcopy(snapshot)
                row[phase + "_frame"] = {
                    "turn": i, "phase": phase, "state": row[phase], "ok": True,
                    "view_alignment": {"aligned": True, "controlled_entity_id": "craft"},
                    "vision": {"ok": True, "sha256": hashlib.sha256(png).hexdigest(),
                               "path": f"/old/episode/frames/{file}", "fiducial_ok": True,
                               "fiducial_nonce": nonce, "fiducial_expected": nonce}}
                if phase == "before":
                    if vision:
                        url = "data:image/png;base64," + base64.b64encode(png).decode()
                        content.append({"type": "image_url", "image_url": {"url": url}})
                    write(self.episode / (name + "dispatch.json"), row)
            if purchase:
                row["purchase_audit"] = purchase
            write(self.episode / (name + "request.json"),
                  {"request_id": row["request_id"], "config": config,
                   "messages": [{"role": "system", "content": "synthetic"},
                                {"role": "user", "content": content}]})
            write(self.episode / (name + "response.json"),
                  {"unfinished": False, "text": json.dumps(decision)})
            write(self.episode / (name + "outcome.json"), row)
            rows.append(row)
        mission = score(rows, expected_craft_id="craft", episode_status=status)
        write(self.episode / "mission-score.json", mission)
        summary = {"rows": ["001-outcome.json", "002-outcome.json"], "status": status,
                   "model_calls": 2, "mission_grade": mission}
        if status == "invalid_or_interrupted":
            summary["error"] = "TimeoutError: local test"
        self.save_summary(summary)

    def save_summary(self, summary):
        write(self.episode / "summary.json", summary)
        write(self.root / "launch-result.json", {
            "source_unchanged": True, "episode": summary, "status": summary["status"]})

    def assert_invalid(self, code):
        outcome = audit(self.root)
        self.assertFalse(outcome["valid"])
        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["status"], "invalid")
        self.assertIn(code, outcome["errors"])

    def test_relocated_frames_and_paid_build_pass(self):
        self.record(vision=True)
        result = audit(self.root)
        self.assertEqual(result["status"], "passed")
        self.assertTrue(result["valid"] and result["passed"])
        self.assertEqual(result["turns"], 2)
        self.assertEqual(result["credited_flight_m"], 101)
        self.assertNotIn("/old/", json.dumps(result))

    def test_short_flight_is_a_valid_failure(self):
        self.record(distance=99)
        result = audit(self.root)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["valid"])
        self.assertFalse(result["checks"]["post_build_flight"])

    def test_destruction_is_a_valid_failure(self):
        self.record(status="craft_destroyed")
        result = audit(self.root)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["checks"], {"survived": False})

    def test_interruption_is_unscored(self):
        self.record(status="invalid_or_interrupted")
        result = audit(self.root)
        self.assertEqual(result["status"], "interrupted")
        self.assertFalse(result["valid"])

    def test_missing_or_malformed_input_is_redacted(self):
        self.assert_invalid("missing_or_unsafe_file")
        (self.episode / "summary.json").write_text("PRIVATE", encoding="utf-8")
        self.assert_invalid("missing_or_malformed_evidence")
        self.assertNotIn("PRIVATE", json.dumps(audit(self.root)))

    def test_unsafe_path_and_changed_frame(self):
        self.record()
        original = read(self.outcome)
        altered = copy.deepcopy(original)
        altered["after_frame"]["vision"]["path"] = "../episode/frames/turn-2-after.png"
        write(self.outcome, altered)
        self.assert_invalid("unsafe_frame_path")
        write(self.outcome, original)
        (self.frames / "turn-2-after.png").write_bytes(tiny_png(127))
        self.assert_invalid("frame_hash_or_format_mismatch")

    def test_symlink_to_another_file_is_refused(self):
        self.record()
        frame = self.frames / "turn-2-after.png"
        target = self.root / "outside.png"
        frame.rename(target)
        try:
            frame.symlink_to(target)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assert_invalid("missing_or_unsafe_file")

    def test_mismatched_alignment_and_state(self):
        self.record()
        row = read(self.outcome)
        for key, value in (("state", {}), ("view_alignment", {
                "aligned": True, "controlled_entity_id": "replacement"})):
            with self.subTest(key=key):
                bad = copy.deepcopy(row)
                bad["after_frame"][key] = value
                write(self.outcome, bad)
                self.assert_invalid("frame_state_or_alignment_mismatch")

    def test_forged_pass_despite_matching_saved_scores(self):
        self.record(distance=1)
        summary = read(self.episode / "summary.json")
        summary["mission_grade"]["passed"] = True
        write(self.episode / "mission-score.json", summary["mission_grade"])
        self.save_summary(summary)
        self.assert_invalid("mission_score_mismatch")

    def test_hiring_deltas_are_rechecked(self):
        self.record(hire=True)
        result = audit(self.root)
        self.assertTrue(result["valid"])
        self.assertEqual(result["purchases"], 1)
        row = read(self.outcome)
        for after in (row["after"], row["after_frame"]["state"]):
            after["ship"]["nativeRecruitmentAccount"]["native_faction_credits"] = 100
        write(self.outcome, row)
        self.assert_invalid("purchase_evidence_mismatch")

    def test_missing_outcome_and_illegal_sequence(self):
        self.record()
        summary = read(self.episode / "summary.json")
        summary["rows"].reverse()
        self.save_summary(summary)
        self.assert_invalid("noncontiguous_summary_rows")
        summary["rows"].pop()
        self.save_summary(summary)
        self.assert_invalid("incomplete_turn_budget")

    def test_edited_response_is_rejected(self):
        self.record()
        write(self.episode / "002-response.json", {"text": "{}", "unfinished": False})
        self.assert_invalid("decision_mismatch")

    def test_edited_request_image_is_rejected(self):
        self.record(vision=True)
        request = self.episode / "001-request.json"
        data = read(request)
        data["messages"][1]["content"].pop()
        write(request, data)
        self.assert_invalid("request_image_mismatch")

    def test_stale_or_invented_instruments_are_rejected(self):
        self.record()
        request = self.episode / "002-request.json"
        data = read(request)
        text = data["messages"][1]["content"][0]
        projection = json.loads(text["text"])
        projection["previous_action"]["action"] = "idle"
        text["text"] = json.dumps(projection)
        write(request, data)
        self.assert_invalid("request_instrument_mismatch")

    def test_start_state_recomputed(self):
        self.record()
        start = self.episode / "start.json"
        data = read(start)
        data["raw"]["ship"]["hull"] -= 1
        write(start, data)
        self.assert_invalid("start_signature_mismatch")

    def test_unknown_duplicate_keys_and_nonfinite_numbers_refused(self):
        self.record()
        path = self.episode / "config.json"
        for raw, code in [('{"turns": 2, "turns": 2}', "duplicate_json_key"),
                          ('{"turns": 1e700}', "nonfinite_number")]:
            with self.subTest(raw=raw):
                path.write_text(raw, encoding="utf-8")
                self.assert_invalid(code)
