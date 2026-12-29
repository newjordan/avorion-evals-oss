"""Conformance tests for the protocol-v2 runner foundation."""
from __future__ import annotations

import json
import pathlib
import tempfile
import unittest
from dataclasses import replace

from omnispace_runner.backends import DeterministicFakeBackend
from omnispace_runner.fiducial import decode_rows, encode_nonce
from omnispace_runner.journal import EvidenceJournal, read_events, verify_journal
from omnispace_runner.modkit import (
    configure_local_mod,
    install_local_mod,
    mod_tree_hash,
)
from omnispace_runner.isolation import (
    clone_snapshot,
    seal_snapshot,
    verify_snapshot,
)
from omnispace_runner.runner import EpisodeRunner, ModelResponse
from omnispace_runner.types import (
    EpisodeSpec,
    InputProgram,
    ProtocolId,
    validate_program,
)


class TestNativeInputContract(unittest.TestCase):
    def _program(self, **changes) -> InputProgram:
        value = {
            "episode_id": "episode",
            "observation_id": "observation",
            "action_id": "action",
            "events": [
                {"at_ms": 0, "kind": "key_down", "key": "W"},
                {"at_ms": 100, "kind": "key_up", "key": "W"},
            ],
            "memory": "continue",
        }
        value.update(changes)
        return InputProgram.from_mapping(value)

    def test_valid_program(self):
        result = validate_program(
            self._program(), episode_id="episode",
            observation_id="observation")
        self.assertTrue(result.accepted)
        self.assertEqual(len(result.program.events), 2)

    def test_stale_program_becomes_atomic_noop(self):
        result = validate_program(
            self._program(observation_id="old"), episode_id="episode",
            observation_id="observation")
        self.assertFalse(result.accepted)
        self.assertEqual(result.program.events[0].kind.value, "wait")
        self.assertIn("stale or wrong observation_id", result.errors)

    def test_unknown_key_and_oversized_motion_fail(self):
        program = self._program(events=[
            {"at_ms": 0, "kind": "key_down", "key": "F13"},
            {"at_ms": 50, "kind": "mouse_move_relative",
             "dx": 999, "dy": 0},
        ])
        result = validate_program(
            program, episode_id="episode", observation_id="observation")
        self.assertFalse(result.accepted)
        self.assertTrue(any("unknown key" in error for error in result.errors))
        self.assertTrue(any("exceeds bound" in error for error in result.errors))

    def test_event_spacing_is_enforced(self):
        program = self._program(events=[
            {"at_ms": 0, "kind": "key_down", "key": "W"},
            {"at_ms": 49, "kind": "key_up", "key": "W"},
        ])
        result = validate_program(
            program, episode_id="episode", observation_id="observation")
        self.assertFalse(result.accepted)
        self.assertTrue(any("spaced" in error for error in result.errors))

    def test_unknown_fields_fail_during_parse(self):
        with self.assertRaises(ValueError):
            InputProgram.from_mapping({
                "episode_id": "episode",
                "observation_id": "observation",
                "action_id": "action",
                "events": [{"at_ms": 0, "kind": "wait", "surprise": True}],
            })

    def test_nonce_fiducial_round_trip(self):
        nonce = "0123456789abcdef"
        rows = encode_nonce(nonce)
        self.assertEqual(len(rows), 8)
        self.assertEqual(decode_rows(rows), nonce)


class TestEvidenceJournal(unittest.TestCase):
    def test_hash_chain_verifies_and_tampering_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "events.jsonl"
            journal = EvidenceJournal(path)
            journal.append("one", {"value": 1}, episode_id="episode")
            journal.append("two", {"value": 2}, episode_id="episode")
            good = verify_journal(path)
            self.assertTrue(good.ok)
            self.assertEqual(good.events, 2)

            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace('"value":1', '"value":9', 1),
                            encoding="utf-8")
            bad = verify_journal(path)
            self.assertFalse(bad.ok)
            self.assertTrue(any("event_hash" in error for error in bad.errors))


class TestSnapshotIsolation(unittest.TestCase):
    def test_clone_is_verified_and_mutation_is_isolated(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            source = base / "canonical"
            source.mkdir()
            (source / "galaxy.dat").write_bytes(b"canonical-world")
            nested = source / "sectors"
            nested.mkdir()
            (nested / "0_0.dat").write_bytes(b"fixture")
            manifest = seal_snapshot(
                source, scenario_id="flight", world_seed=7)
            self.assertTrue(verify_snapshot(source).valid)

            clone = base / "episodes" / "episode-1"
            cloned_manifest = clone_snapshot(source, clone)
            self.assertEqual(
                cloned_manifest.content_sha256, manifest.content_sha256)
            self.assertTrue(verify_snapshot(clone).valid)

            (clone / "galaxy.dat").write_bytes(b"mutated-episode")
            self.assertFalse(verify_snapshot(clone).valid)
            self.assertTrue(verify_snapshot(source).valid)
            self.assertEqual(
                (source / "galaxy.dat").read_bytes(), b"canonical-world")

    def test_existing_destination_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            source = base / "canonical"
            source.mkdir()
            (source / "galaxy.dat").write_bytes(b"world")
            seal_snapshot(source, scenario_id="flight", world_seed=7)
            destination = base / "existing"
            destination.mkdir()
            marker = destination / "keep"
            marker.write_text("user data", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                clone_snapshot(source, destination)
            self.assertEqual(marker.read_text(encoding="utf-8"), "user data")


class TestModKit(unittest.TestCase):
    def test_local_install_is_verified_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            mod = base / "source"
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            (mod / "data").mkdir()
            (mod / "data" / "script.lua").write_text(
                "return true\n", encoding="utf-8")

            first = install_local_mod(mod, base / "user-mods")
            second = install_local_mod(mod, base / "user-mods")
            self.assertTrue(first.changed)
            self.assertFalse(second.changed)
            self.assertEqual(
                mod_tree_hash(first.destination_dir), mod_tree_hash(mod))

    def test_local_install_refuses_different_existing_content(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            mod = base / "source"
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            destination = base / "user-mods" / "omnispace-native-eval"
            destination.mkdir(parents=True)
            (destination / "modinfo.lua").write_text(
                'meta = {id = "someone-else"}\n', encoding="utf-8")
            with self.assertRaises(FileExistsError):
                install_local_mod(mod, base / "user-mods")

    def test_managed_local_install_updates_unchanged_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            mod = base / "source"
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            installed = install_local_mod(mod, base / "user-mods")
            (mod / "version.lua").write_text(
                "return 2\n", encoding="utf-8")

            updated = install_local_mod(mod, base / "user-mods")

            self.assertTrue(updated.changed)
            self.assertEqual(
                mod_tree_hash(installed.destination_dir),
                mod_tree_hash(mod),
            )

    def test_managed_local_install_refuses_user_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            mod = base / "source"
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            installed = install_local_mod(mod, base / "user-mods")
            (installed.destination_dir / "user-edit.lua").write_text(
                "return true\n", encoding="utf-8")
            (mod / "version.lua").write_text(
                "return 2\n", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                install_local_mod(mod, base / "user-mods")

    def test_managed_configuration_is_atomic_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            galaxy = base / "galaxy"
            mod = base / "mod"
            galaxy.mkdir()
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            (mod / "script.lua").write_text("return true\n", encoding="utf-8")

            first = configure_local_mod(galaxy, mod)
            second = configure_local_mod(galaxy, mod)
            self.assertTrue(first.changed)
            self.assertFalse(second.changed)
            self.assertEqual(first.mod_sha256, mod_tree_hash(mod))
            text = first.config_path.read_text(encoding="utf-8")
            self.assertIn("managed-by: omnispace-runner", text)
            self.assertIn(str(mod.resolve()), text)

    def test_unmanaged_configuration_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            base = pathlib.Path(directory)
            galaxy = base / "galaxy"
            mod = base / "mod"
            galaxy.mkdir()
            mod.mkdir()
            (mod / "modinfo.lua").write_text(
                'meta = {id = "omnispace"}\n', encoding="utf-8")
            existing = galaxy / "modconfig.lua"
            existing.write_text("mods = {}\n", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                configure_local_mod(galaxy, mod)
            self.assertEqual(
                existing.read_text(encoding="utf-8"), "mods = {}\n")


class TestEpisodeRunner(unittest.TestCase):
    def _run(self, backend, model, *, max_steps=1, agent_ids=("agent-0",)):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = pathlib.Path(temp.name) / "evidence.jsonl"
        spec = EpisodeSpec(
            protocol=ProtocolId.NATIVE_VISUAL_V2,
            scenario_id="flight-fire-conformance",
            seed=7,
            agent_ids=agent_ids,
            max_steps=max_steps,
        )
        result = EpisodeRunner(backend, path).run(spec, model)
        return result, path

    @staticmethod
    def _move_and_fire(observation):
        return {
            "episode_id": observation.episode_id,
            "observation_id": observation.observation_id,
            "action_id": f"action-{observation.observation_id}",
            "events": [
                {"at_ms": 0, "kind": "key_down", "key": "W"},
                {"at_ms": 100, "kind": "key_up", "key": "W"},
                {"at_ms": 200, "kind": "button_down", "button": "left"},
                {"at_ms": 300, "kind": "button_up", "button": "left"},
            ],
            "memory": "moved and fired",
        }

    def test_undeniable_fake_trace_reaches_engine_effect(self):
        result, path = self._run(
            DeterministicFakeBackend(), self._move_and_fire)
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.steps, 1)
        self.assertEqual(result.effects_witnessed, 1)
        self.assertTrue(result.journal.ok)
        self.assertTrue(result.environment_valid)
        self.assertTrue(result.visual_alignment_valid)
        self.assertTrue(result.input_valid)
        self.assertTrue(result.execution_valid)
        self.assertFalse(
            result.scientifically_eligible,
            "the deterministic fake must never masquerade as live gameplay")
        self.assertFalse(result.release_eligible)

        events = list(read_events(path))
        kinds = [event["event_type"] for event in events]
        for required in (
            "observation", "model_inference", "decision",
            "requested_input_event", "client_receipt", "engine_event",
            "state_delta",
        ):
            self.assertIn(required, kinds)
        engine_kinds = {
            event["payload"]["kind"]
            for event in events if event["event_type"] == "engine_event"
        }
        self.assertIn("weapon_fired", engine_kinds)
        self.assertIn("craft_moved", engine_kinds)

    def test_malformed_output_is_explicit_noop(self):
        result, path = self._run(
            DeterministicFakeBackend(), lambda observation: "{not json")
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.invalid_actions, 1)
        self.assertEqual(result.effects_witnessed, 0)
        decisions = [
            event for event in read_events(path)
            if event["event_type"] == "decision"
        ]
        self.assertFalse(decisions[0]["payload"]["validated"])
        self.assertTrue(decisions[0]["payload"]["validation_errors"])

    def test_model_provenance_is_journaled_with_visible_output(self):
        def model(request):
            return ModelResponse(
                output=self._move_and_fire(request),
                provenance={
                    "provider": "test-provider",
                    "model_revision": {"digest": "sha256:test"},
                    "finish_reason": "stop",
                },
            )

        result, path = self._run(DeterministicFakeBackend(), model)
        self.assertEqual(result.status, "complete")
        inference = next(
            event["payload"] for event in read_events(path)
            if event["event_type"] == "model_inference"
        )
        self.assertEqual(
            inference["raw_output"]["episode_id"], result.episode_id)
        self.assertEqual(inference["provenance"]["provider"], "test-provider")
        self.assertEqual(
            inference["provenance"]["model_revision"]["digest"],
            "sha256:test",
        )

    def test_wrong_camera_fails_before_model_call(self):
        called = False

        def model(observation):
            nonlocal called
            called = True
            return self._move_and_fire(observation)

        result, _ = self._run(
            DeterministicFakeBackend(alignment_valid=False), model)
        self.assertEqual(result.status, "invalid_episode")
        self.assertFalse(called)

    def test_reset_fingerprint_mismatch_fails_before_model_call(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        called = False

        def model(request):
            nonlocal called
            called = True
            return self._move_and_fire(request)

        spec = EpisodeSpec(
            protocol=ProtocolId.NATIVE_VISUAL_V2,
            scenario_id="flight-fire-conformance",
            seed=7,
            max_steps=1,
            metadata={"expected_initial_fingerprint": "not-the-world"},
        )
        result = EpisodeRunner(
            DeterministicFakeBackend(),
            pathlib.Path(temp.name) / "evidence.jsonl",
        ).run(spec, model)
        self.assertEqual(result.status, "invalid_episode")
        self.assertIn("fingerprint", result.invalid_reason)
        self.assertFalse(called)

    def test_decision_freeze_drift_invalidates_episode(self):
        class DriftingBackend(DeterministicFakeBackend):
            def __init__(self):
                super().__init__()
                self.checkpoints = 0

            def checkpoint(self):
                self.checkpoints += 1
                if self.checkpoints == 2:
                    self._agents["agent-0"].position += 1
                return super().checkpoint()

        result, path = self._run(DriftingBackend(), self._move_and_fire)
        self.assertEqual(result.status, "invalid_episode")
        self.assertEqual(result.steps, 0)
        assertions = [
            event["payload"]
            for event in read_events(path)
            if event["event_type"] == "quality_assertion"
        ]
        self.assertTrue(any(
            item["name"] == "decision_freeze_drift" and not item["valid"]
            for item in assertions))

    def test_injected_but_client_unseen_input_invalidates_episode(self):
        class UnseenBackend(DeterministicFakeBackend):
            def step(self, agent_id, action):
                receipt = super().step(agent_id, action)
                client_receipts = tuple(
                    replace(item, client_seen=False)
                    for item in receipt.client_receipts)
                return replace(receipt, client_receipts=client_receipts)

        result, _ = self._run(UnseenBackend(), self._move_and_fire)
        self.assertEqual(result.status, "invalid_episode")
        self.assertFalse(result.input_valid)
        self.assertIn("not observed", result.invalid_reason)

    def test_multi_agent_uses_same_trace_path(self):
        frame_hashes = []
        shared_alpha_shots = []
        backend = DeterministicFakeBackend()

        def model(request):
            frame_hashes.append(request.frame_sha256)
            shared_alpha_shots.append(backend._agents["alpha"].shots)
            return self._move_and_fire(request)

        result, path = self._run(
            backend, model,
            max_steps=2, agent_ids=("alpha", "beta"))
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.steps, 2)
        observations = [
            event["payload"]["agent_id"]
            for event in read_events(path)
            if event["event_type"] == "observation"
        ]
        self.assertIn("alpha", observations)
        self.assertIn("beta", observations)
        self.assertEqual(len(frame_hashes), 2)
        self.assertNotEqual(
            frame_hashes[0], frame_hashes[1],
            "beta must observe the shared world after alpha acts")
        self.assertEqual(shared_alpha_shots, [0, 1])
