"""Independent synthetic native-recording tests. No local game required."""
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from avorion_eval.pixels import encode_nonce
from omnispace_runner.__main__ import MOD, scripted
from omnispace_runner.avorion import AvorionNativeVisualDriver
from omnispace_runner.backends import NativeVisualBackend
from omnispace_runner.flight import audit_flight
from omnispace_runner.journal import EvidenceJournal, read_events, verify_journal
from omnispace_runner.runner import EpisodeRunner
from omnispace_runner.types import (EpisodeSpec, InputProgram, ProtocolId, flight_errors,
                                    semantic_hash, validate_program)
from omnispace_runner.vision import Frame
from omnispace_runner.x11 import X11Window
from tests.test_avorion_live_driver import _FakeCommand, _FakeInjector

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None


class ContractTest(unittest.TestCase):
    def test_invalid_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "journal.jsonl"
            for raw in ("", "\n", "[]\n", "{}\n", '{"a":1,"a":2}\n'):
                p.write_text(raw)
                self.assertFalse(verify_journal(p).ok)
                self.assertFalse(audit_flight(p.parent)["valid"])

    def test_input_subset(self):
        for event in [{"kind": "key_down", "key": "W"},
                      {"kind": "key_up", "key": "W"},
                      {"kind": "key_down", "key": "TAB"},
                      {"kind": "button_down", "button": "right"},
                      {"kind": "wheel", "delta": 1}]:
            program = InputProgram.from_mapping({
                "episode_id": "e", "observation_id": "a", "action_id": "input",
                "events": [{"at_ms": 0, **event}]})
            self.assertTrue(flight_errors(program))

    def test_invalid_key_type_fails_atomic_validation(self):
        program = InputProgram.from_mapping({
            "episode_id": "e", "observation_id": "a", "action_id": "input",
            "events": [{"at_ms": 0, "kind": "key_down", "key": ["W"]}]})
        check = validate_program(program, episode_id="e", observation_id="a")
        self.assertFalse(check.accepted)
        self.assertEqual(check.program.events[0].kind.value, "wait")

    def test_mod_preserves_other_entities(self):
        command = (MOD / "data/scripts/commands/omnispacecontrol.lua").read_text()
        self.assertNotIn("deleteEntity", command)
        self.assertIn('getValue("omnispace.bootstrap_fixture_version")', command)

    def test_firing_cannot_be_reused_across_episodes(self):
        client = mock.Mock()
        client.request.return_value = {"events": [{"sequence": 1, "episode_id": "earlier"}]}
        driver = AvorionNativeVisualDriver(client, mock.Mock(), mock.Mock(), Path("."))
        with self.assertRaisesRegex(RuntimeError, "foreign or stale"):
            driver._drain_engine_events(mock.Mock(episode_id="later"))


class FlightCommand(_FakeCommand):
    def request(self, operation, *args):
        reply = super().request(operation, *args)
        if operation == "receipts" and self.engine_runtime:
            reply["receipts"].insert(2, {"kind": "mouse_move", "sequence": 3})
            for i, event in enumerate(reply["receipts"], 1):
                event["sequence"] = i
            reply["latest_sequence"] = 5
        if operation == "events" and self.engine_runtime:
            reply["events"][-1]["payload"]["firing"] = True
        return reply


@unittest.skipUnless(Image, "install the native extra for HUD tests")
class FlightTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "journal.jsonl"
        frames = self.root / "frames"
        frames.mkdir()
        client = FlightCommand()
        window = X11Window(":99", "123", 999, "Avorion", 1280, 720)
        driver = AvorionNativeVisualDriver(client, window, _FakeInjector(), frames)

        def capture(window, folder, tag):
            image = Image.new("L", (1280, 720))
            draw = ImageDraw.Draw(image)
            for y, row in enumerate(encode_nonce(client.current["nonce"])):
                for x, c in enumerate(row):
                    if c == "#":
                        a, b = 1188 + 10*x, 8 + 10*y
                        draw.rectangle((a, b, a + 9, b + 9), fill=255)
            path = folder / (tag + ".png")
            image.save(path)
            return Frame(path=path, ok=True, width=1280, height=720,
                         sha256=hashlib.sha256(path.read_bytes()).hexdigest())

        spec = EpisodeSpec(ProtocolId.NATIVE_VISUAL_V2, "flight-fire-v1", 7, max_steps=1,
                           metadata={"reference_snapshot_verified": True,
                                     "expected_snapshot_manifest_sha256": "e"*64,
                                     "expected_initial_fingerprint": semantic_hash(client._state()),
                                     "flight_inputs_only": True})
        with mock.patch("omnispace_runner.avorion.capture_exact_window", side_effect=capture):
            result = EpisodeRunner(NativeVisualBackend(driver), self.path).run(spec, scripted)
        self.assertEqual(result.status, "complete", result.invalid_reason)
        self.assertFalse(result.environment_valid)
        self.assertFalse(result.scientifically_eligible)

    def test_regrade_and_reject_modified_frame(self):
        result = audit_flight(self.root)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["displacement_m"], 10)
        next((self.root / "frames").glob("*.png")).write_bytes(b"changed")
        self.assertFalse(audit_flight(self.root)["valid"])

    def test_rehashed_substitution_is_rejected(self):
        records = list(read_events(self.path))
        self.path.unlink()
        journal = EvidenceJournal(self.path)
        for record in records:
            payload = record["payload"]
            if record["event_type"] == "model_inference":
                payload["raw_output"]["events"][0]["key"] = "A"
            journal.append(record["event_type"], payload, episode_id=record["episode_id"],
                           step_index=record["step_index"])
        self.assertTrue(verify_journal(self.path).ok)
        self.assertFalse(audit_flight(self.root)["valid"])
