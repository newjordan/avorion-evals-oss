"""Contract test for the live Avorion native-visual driver."""
from __future__ import annotations

import hashlib
import pathlib
import tempfile
import unittest
from unittest import mock

from omnispace_runner.vision import Frame
from omnispace_runner.avorion import AvorionNativeVisualDriver
from omnispace_runner.backends import NativeVisualBackend
from omnispace_runner.runner import EpisodeRunner
from omnispace_runner.types import EpisodeSpec, ProtocolId, semantic_hash
from omnispace_runner.x11 import InjectionResult, X11Window


class _FakeInjector:
    def __init__(self):
        self.releases = 0
        self.closed = False

    def prepare(self):
        pass

    def execute(self, program):
        return tuple(
            InjectionResult(index, event, True, "fake-xtest")
            for index, event in enumerate(program.events)
        )

    def release_all(self):
        self.releases += 1

    def close(self):
        self.closed = True


class _FakeCommand:
    def __init__(self):
        self.episode_id = ""
        self.engine_runtime = 0.0
        self.window_kind = ""
        self.window_elapsed = 0.0
        self.frozen = True
        self.position = [0.0, 0.0, 0.0]
        self.current = self._blank_heartbeat()
        self.previous = self._blank_heartbeat()
        self.receipt_sequence = 0
        self.finished = False

    @staticmethod
    def _blank_heartbeat():
        return {
            "episode_id": "",
            "player_id": "1",
            "controlled_entity_id": "craft-1",
            "camera_entity_id": "craft-1",
            "sector": [-302, -333],
            "client_runtime": 10.0,
            "observation_id": "",
            "nonce": "",
            "ui_state": "gameplay",
            "sequence": 0,
            "steering_enabled": True,
            "mouse_steering_enabled": True,
        }

    def _state(self):
        return {
            "player_id": "1",
            "craft_id": "craft-1",
            "position": list(self.position),
            "velocity": [5.0, 0.0, 0.0] if self.position[0] else [0.0, 0.0, 0.0],
            "hull": 100.0,
            "max_hull": 100.0,
            "shield": 50.0,
        }

    def _proof(self):
        return {
            "ok": True,
            "current_heartbeat": dict(self.current),
            "previous_heartbeat": dict(self.previous),
            "state": self._state(),
            "server": {
                "episode_id": self.episode_id,
                "player_id": "1",
                "controlled_entity_id": "craft-1",
                "sector": [-302, -333],
                "server_runtime": 10.0 + self.engine_runtime,
                "engine_runtime": self.engine_runtime,
                "phase": "decision" if self.frozen else self.window_kind,
                "decision_frozen": self.frozen,
                "window_kind": self.window_kind,
                "window_target": self.window_elapsed,
                "window_elapsed": self.window_elapsed,
            },
        }

    def request(self, operation, *arguments):
        if operation == "begin":
            self.episode_id = str(arguments[0])
        elif operation == "prepare":
            observation_id, nonce = str(arguments[0]), str(arguments[1])
            base = {
                **self._blank_heartbeat(),
                "episode_id": self.episode_id,
                "observation_id": observation_id,
                "nonce": nonce,
            }
            self.previous = {**base, "sequence": self.current["sequence"] + 1}
            self.current = {
                **base,
                "sequence": self.previous["sequence"] + 1,
                "client_runtime": self.previous["client_runtime"] + 0.1,
            }
        elif operation == "freeze":
            self.frozen = True
        elif operation == "window":
            self.window_kind = str(arguments[0])
            self.window_elapsed = float(arguments[1])
            self.engine_runtime += self.window_elapsed
            self.frozen = True
            if self.window_kind == "execution":
                self.position = [10.0, 0.0, 0.0]
        elif operation == "receipts":
            if self.engine_runtime == 0:
                return {**self._proof(), "receipts": [], "latest_sequence": 0}
            receipts = [
                {"sequence": 1, "kind": "key_down", "name": "W",
                 "down": True, "control_action": "accelerate"},
                {"sequence": 2, "kind": "key_up", "name": "W",
                 "down": False, "control_action": "accelerate"},
                {"sequence": 3, "kind": "button_down", "name": "1",
                 "down": True, "control_action": "fire_1"},
                {"sequence": 4, "kind": "button_up", "name": "1",
                 "down": False, "control_action": "fire_1"},
            ]
            return {**self._proof(), "receipts": receipts,
                    "latest_sequence": 4}
        elif operation == "events":
            if self.engine_runtime == 0:
                return {**self._proof(), "events": []}
            return {
                **self._proof(),
                "events": [
                    {"sequence": 1, "episode_id": self.episode_id, "kind": "weapon_fired",
                     "server_runtime": 12.0, "payload": {}},
                    {"sequence": 2, "episode_id": self.episode_id, "kind": "control_state",
                     "server_runtime": 12.0,
                     "payload": {"desired_velocity": 1}},
                ],
            }
        elif operation == "finish":
            self.finished = True
        return self._proof()


class TestAvorionNativeVisualDriver(unittest.TestCase):
    def test_full_runner_joins_pixels_receipts_and_engine_effect(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = pathlib.Path(temporary.name)
        image_path = directory / "frame.png"
        image_path.write_bytes(b"synthetic-frame")
        command = _FakeCommand()
        injector = _FakeInjector()
        window = X11Window(":99", "1234", 999, "Avorion", 1280, 720)
        capture_count = 0

        def capture(*args, **kwargs):
            nonlocal capture_count
            capture_count += 1
            digest = hashlib.sha256(
                f"frame-{capture_count}".encode()).hexdigest()
            return Frame(
                path=image_path, ok=True, width=1280, height=720,
                bytes=image_path.stat().st_size, window_id="1234",
                sha256=digest)

        driver = AvorionNativeVisualDriver(
            command, window, injector, directory / "frames",
            nonce_decoder=lambda path: command.current["nonce"])
        initial_state = command._state()
        spec = EpisodeSpec(
            protocol=ProtocolId.NATIVE_VISUAL_V2,
            scenario_id="live-flight-fire-contract",
            seed=7,
            max_steps=1,
            metadata={
                "task_objective": "Move and fire.",
                "reference_snapshot_verified": True,
                "expected_snapshot_manifest_sha256": "a" * 64,
                "expected_initial_fingerprint": semantic_hash(initial_state),
            },
        )

        def model(request):
            return {
                "episode_id": request.episode_id,
                "observation_id": request.observation_id,
                "action_id": "live-contract-action",
                "events": [
                    {"at_ms": 0, "kind": "key_down", "key": "W"},
                    {"at_ms": 100, "kind": "key_up", "key": "W"},
                    {"at_ms": 200, "kind": "button_down", "button": "left"},
                    {"at_ms": 300, "kind": "button_up", "button": "left"},
                ],
                "memory": "moved and fired",
            }

        with mock.patch(
                "omnispace_runner.avorion.capture_exact_window",
                side_effect=capture):
            result = EpisodeRunner(
                NativeVisualBackend(driver), directory / "evidence.jsonl"
            ).run(spec, model)

        self.assertEqual(result.status, "complete", result.invalid_reason)
        self.assertEqual(result.effects_witnessed, 1)
        self.assertFalse(result.scientifically_eligible)
        self.assertTrue(result.journal.ok)
        self.assertGreaterEqual(injector.releases, 2)
        self.assertTrue(injector.closed)
        self.assertTrue(command.finished)


if __name__ == "__main__":
    unittest.main()
