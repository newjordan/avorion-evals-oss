"""Concrete live Avorion driver for ``native_visual_v2``.

The driver talks to the versioned mod through the dedicated-server command
FIFO. The game remains authoritative: OS injection, client receipts, engine
events, and state deltas are collected independently.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import secrets
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .alignment import (
    ClientHeartbeat,
    ServerProof,
    verify_alignment,
)
from .fiducial import decode_image, encode_nonce
from .ids import uuid7
from .types import (
    CheckpointRef,
    EngineEvent,
    EpisodeSpec,
    EventKind,
    FrameRecord,
    InputProgram,
    InputReceipt,
    ObservationEnvelope,
    ProtocolId,
    ResetReceipt,
    StepReceipt,
    semantic_hash,
)
from .x11 import X11InputInjector, X11Window, capture_exact_window


class AvorionControlError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandPaths:
    fifo: pathlib.Path
    exchange: pathlib.Path
    server_log: pathlib.Path | None = None


class AvorionCommandClient:
    """Bounded request/response transport for ``/omnispacecontrol``."""

    def __init__(self, paths: CommandPaths, *, player_index: int,
                 timeout_s: float = 10.0) -> None:
        if player_index < 1:
            raise ValueError("player_index must be positive")
        self.paths = paths
        self.player_index = player_index
        self.timeout_s = timeout_s
        self.paths.exchange.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _argument(value: Any) -> str:
        text = str(value if value is not None else "-")
        allowed = set(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
            "0123456789._:/#-")
        if not text or any(character not in allowed for character in text):
            raise ValueError(f"unsafe Avorion command argument: {text!r}")
        return text

    def request(self, operation: str, *arguments: Any) -> dict[str, Any]:
        if not self.paths.fifo.exists():
            raise AvorionControlError(
                f"server command FIFO is unavailable: {self.paths.fifo}")
        request_id = uuid7()
        output = self.paths.exchange / f"{request_id}.out.json"
        log_offset = 0
        if self.paths.server_log is not None:
            try:
                log_offset = self.paths.server_log.stat().st_size
            except FileNotFoundError as exc:
                raise AvorionControlError(
                    f"server log is unavailable: {self.paths.server_log}") from exc
        padded = list(arguments[:4])
        while len(padded) < 4:
            padded.append("-")
        command_args = [
            self._argument(self.player_index),
            self._argument(operation),
            *(self._argument(value) for value in padded),
            self._argument(request_id if self.paths.server_log else output),
        ]
        command = "/omnispacecontrol " + " ".join(command_args) + "\n"
        from .fifo import send_command
        try:
            send_command(self.paths.fifo, command)
        except OSError as exc:
            raise AvorionControlError(
                f"server command delivery failed (server stopped or console full): {exc}") from exc
        deadline = time.monotonic() + self.timeout_s
        try:
            while time.monotonic() < deadline:
                payload: Any = None
                if self.paths.server_log is not None:
                    marker = f"OMNISPACE_CONTROL_RESPONSE {request_id} "
                    try:
                        with self.paths.server_log.open(
                            "r", encoding="utf-8", errors="replace"
                        ) as stream:
                            stream.seek(log_offset)
                            for line in stream:
                                index = line.find(marker)
                                if index >= 0:
                                    encoded = line[index + len(marker):].strip()
                                    payload = json.loads(encoded)
                                    break
                    except (OSError, json.JSONDecodeError):
                        payload = None
                elif output.exists() and output.stat().st_size:
                    try:
                        payload = json.loads(output.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        time.sleep(0.02)
                        continue
                if payload is not None:
                    if not isinstance(payload, dict):
                        raise AvorionControlError(
                            "control response is not a JSON object")
                    if not payload.get("ok"):
                        raise AvorionControlError(
                            str(payload.get("error") or "control request failed"))
                    return payload
                time.sleep(0.02)
        finally:
            if self.paths.server_log is None:
                output.unlink(missing_ok=True)
        raise AvorionControlError(
            f"control request timed out: {operation}")


def _heartbeat(payload: Mapping[str, Any]) -> ClientHeartbeat:
    sector = payload.get("sector") or [0, 0]
    return ClientHeartbeat(
        episode_id=str(payload.get("episode_id") or ""),
        player_id=str(payload.get("player_id") or ""),
        controlled_entity_id=str(payload.get("controlled_entity_id") or ""),
        camera_entity_id=str(payload.get("camera_entity_id") or ""),
        sector=(int(sector[0]), int(sector[1])),
        client_runtime=float(payload.get("client_runtime") or 0),
        observation_id=str(payload.get("observation_id") or ""),
        nonce=str(payload.get("nonce") or ""),
        ui_state=str(payload.get("ui_state") or ""),
        steering_enabled=bool(payload.get("steering_enabled")),
        mouse_steering_enabled=bool(payload.get("mouse_steering_enabled")),
    )


def _server_proof(payload: Mapping[str, Any]) -> ServerProof:
    sector = payload.get("sector") or [0, 0]
    return ServerProof(
        episode_id=str(payload.get("episode_id") or ""),
        player_id=str(payload.get("player_id") or ""),
        controlled_entity_id=str(payload.get("controlled_entity_id") or ""),
        sector=(int(sector[0]), int(sector[1])),
        server_runtime=float(payload.get("server_runtime") or 0),
    )


def _state_delta(before: Mapping[str, Any],
                 after: Mapping[str, Any]) -> dict[str, Any]:
    delta: dict[str, Any] = {}
    for key in ("position", "velocity"):
        left, right = before.get(key), after.get(key)
        if (isinstance(left, list) and isinstance(right, list)
                and len(left) == len(right)):
            delta[key] = [
                float(r) - float(l) for l, r in zip(left, right)]
    for key in ("hull", "shield"):
        left, right = before.get(key), after.get(key)
        if isinstance(left, (int, float)) and isinstance(right, (int, float)):
            delta[key] = float(right) - float(left)
    return delta


class AvorionNativeVisualDriver:
    """One-player live driver consumed by :class:`NativeVisualBackend`."""

    def __init__(
        self,
        command: AvorionCommandClient,
        window: X11Window,
        injector: X11InputInjector,
        frames_dir: pathlib.Path | str,
        *,
        nonce_decoder: Callable[[pathlib.Path], str] | None = None,
        heartbeat_timeout_s: float = 5.0,
        window_timeout_s: float = 5.0,
    ) -> None:
        self.command = command
        self.window = window
        self.injector = injector
        self.frames_dir = pathlib.Path(frames_dir)
        self.nonce_decoder = nonce_decoder or self._default_nonce_decoder
        self.heartbeat_timeout_s = heartbeat_timeout_s
        self.window_timeout_s = window_timeout_s
        self.spec: EpisodeSpec | None = None
        self.agent_id = ""
        self.player_id = ""
        self.craft_id = ""
        self.sector = (0, 0)
        self._prior_frame_hashes: set[str] = set()
        self._latest_receipt_sequence = 0
        self._latest_engine_sequence = 0
        self._steps = 0
        self._closed = False

    @staticmethod
    def _default_nonce_decoder(path: pathlib.Path) -> str:
        return decode_image(
            path, left=1280 - 92, top=8, cell_width=10, cell_height=10)

    def _require_spec(self) -> EpisodeSpec:
        if self.spec is None:
            raise AvorionControlError("live driver has not been reset")
        return self.spec

    def reset(self, spec: EpisodeSpec) -> ResetReceipt:
        if spec.protocol != ProtocolId.NATIVE_VISUAL_V2:
            raise ValueError("AvorionNativeVisualDriver only supports native_visual_v2")
        if len(spec.agent_ids) != 1:
            raise ValueError("one live driver owns exactly one player/client")
        self.spec = spec
        self.agent_id = spec.agent_ids[0]
        self._steps = 0
        expected_fingerprint = str(
            spec.metadata.get("expected_initial_fingerprint") or "")
        self.command.request("begin-player", spec.episode_id)
        response = self.command.request(
            "begin", spec.episode_id, expected_fingerprint or "unverified")
        state = response.get("state") or {}
        server = response.get("server") or {}
        self.player_id = str(state.get("player_id") or "")
        self.craft_id = str(state.get("craft_id") or "")
        sector = server.get("sector") or [0, 0]
        self.sector = (int(sector[0]), int(sector[1]))
        initial_fingerprint = semantic_hash(state)
        snapshot_hash = str(
            spec.metadata.get("expected_snapshot_manifest_sha256") or "")
        reference_verified = bool(
            spec.metadata.get("reference_snapshot_verified") is True
            and len(snapshot_hash) == 64 and self.player_id and self.craft_id
            and initial_fingerprint == expected_fingerprint)
        self.command.request("freeze", 1)
        return ResetReceipt(
            episode_id=spec.episode_id,
            protocol=spec.protocol,
            initial_fingerprint=initial_fingerprint,
            snapshot_manifest_sha256=snapshot_hash,
            agent_ids=spec.agent_ids,
            # The driver cannot prove which galaxy the operator started.
            environment_reset_verified=False,
            reference_state_verified=reference_verified,
        )

    def _wait_heartbeats(self, observation_id: str,
                         nonce: str) -> dict[str, Any]:
        deadline = time.monotonic() + self.heartbeat_timeout_s
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = self.command.request("proof")
            current = last.get("current_heartbeat") or {}
            previous = last.get("previous_heartbeat") or {}
            if (
                current.get("observation_id") == observation_id
                and previous.get("observation_id") == observation_id
                and current.get("nonce") == nonce
                and previous.get("nonce") == nonce
                and int(current.get("sequence") or 0)
                == int(previous.get("sequence") or 0) + 1
            ):
                return last
            time.sleep(0.05)
        raise AvorionControlError(
            f"two matching client heartbeats not received; last={last!r}")

    def observe(self, agent_id: str) -> ObservationEnvelope:
        spec = self._require_spec()
        if agent_id != self.agent_id:
            raise KeyError(f"live driver does not own agent {agent_id!r}")
        observation_id = uuid7()
        nonce = secrets.token_hex(8)
        encoded = "".join(encode_nonce(nonce))
        self.command.request(
            "prepare", observation_id, nonce, "gameplay", encoded)
        proof = self._wait_heartbeats(observation_id, nonce)
        frame = capture_exact_window(
            self.window, self.frames_dir, tag=observation_id)
        if not frame.ok or not frame.path:
            raise AvorionControlError(
                f"exact-window capture failed: {frame.reason}")
        decoded_nonce = self.nonce_decoder(frame.path)
        current = _heartbeat(proof.get("current_heartbeat") or {})
        previous = _heartbeat(proof.get("previous_heartbeat") or {})
        server = _server_proof(proof.get("server") or {})
        provisional = FrameRecord(
            observation_id=observation_id,
            sha256=frame.sha256,
            window_id=self.window.window_id,
            player_id=current.player_id,
            controlled_entity_id=current.controlled_entity_id,
            camera_entity_id=current.camera_entity_id,
            sector=current.sector,
            client_runtime=current.client_runtime,
            server_runtime=server.server_runtime,
            nonce=current.nonce,
            alignment_verified=False,
            width=frame.width,
            height=frame.height,
            artifact_path=str(frame.path),
        )
        aligned = verify_alignment(
            provisional, (previous, current), server,
            expected_episode_id=spec.episode_id,
            expected_player_id=self.player_id,
            expected_entity_id=self.craft_id,
            expected_sector=self.sector,
            decoded_nonce=decoded_nonce,
            prior_frame_hashes=self._prior_frame_hashes,
        )
        record = FrameRecord(
            **{
                **provisional.__dict__,
                "alignment_verified": aligned.valid,
            })
        if not aligned.valid:
            raise AvorionControlError(
                "visual alignment failed: " + "; ".join(aligned.errors))
        self._prior_frame_hashes.add(record.sha256)
        state = proof.get("state") or {}
        return ObservationEnvelope(
            episode_id=spec.episode_id,
            observation_id=observation_id,
            agent_id=agent_id,
            frame=record,
            task_objective=str(spec.metadata.get("task_objective") or ""),
            remaining_steps=max(
                0, spec.max_steps - self._steps),
            state_fingerprint=semantic_hash(state),
            observed_at_engine_s=float(
                (proof.get("server") or {}).get("engine_runtime") or 0),
            ui_state=current.ui_state,
        )

    def checkpoint(self) -> CheckpointRef:
        proof = self.command.request("proof")
        state = proof.get("state") or {}
        server = proof.get("server") or {}
        return CheckpointRef(
            checkpoint_id=uuid7(),
            semantic_fingerprint=semantic_hash(state),
            engine_runtime_s=float(server.get("engine_runtime") or 0),
        )

    def set_decision_frozen(self, frozen: bool) -> None:
        self._require_spec()
        if frozen:
            self.command.request("freeze", 1)
        # False is intentionally deferred until beginWindow immediately before
        # the first native input event.

    def _begin_and_wait_window(self, kind: str, seconds: float,
                               action: Callable[[], Any] | None = None
                               ) -> tuple[dict[str, Any], Any]:
        self.command.request("window", kind, seconds)
        action_result = action() if action else None
        deadline = time.monotonic() + self.window_timeout_s
        latest: dict[str, Any] = {}
        while time.monotonic() < deadline:
            latest = self.command.request("proof")
            server = latest.get("server") or {}
            if (
                server.get("decision_frozen") is True
                and server.get("window_kind") == kind
                and abs(float(server.get("window_elapsed") or 0) - seconds)
                <= 1e-6
            ):
                return latest, action_result
            time.sleep(0.02)
        raise AvorionControlError(
            f"{kind} window did not freeze at {seconds}s; last={latest!r}")

    @staticmethod
    def _receipt_matches(event: Mapping[str, Any],
                         receipt: Mapping[str, Any]) -> bool:
        kind = str(event.get("kind") or "")
        receipt_kind = str(receipt.get("kind") or "")
        if kind in ("key_down", "key_up"):
            return (
                receipt_kind == kind
                and str(receipt.get("name") or "") == str(event.get("key") or ""))
        if kind in ("button_down", "button_up"):
            buttons = {"left": "1", "middle": "2", "right": "3"}
            return (
                receipt_kind == kind
                and str(receipt.get("name") or "")
                == buttons.get(str(event.get("button") or "")))
        if kind in ("mouse_move_relative", "pointer_move_absolute"):
            return receipt_kind == "mouse_move"
        # The mod cannot verify wheel input via a pointer movement.
        return False

    def _drain_engine_events(self, spec):
        response = self.command.request("events", self._latest_engine_sequence)
        recorded = response.get("events") or []
        for raw in recorded:
            sequence = raw["sequence"]
            if raw.get("episode_id") != spec.episode_id or sequence <= self._latest_engine_sequence:
                raise AvorionControlError("foreign or stale engine event")
            self._latest_engine_sequence = sequence
        return recorded

    def native_visual_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt:
        spec = self._require_spec()
        if agent_id != self.agent_id:
            raise KeyError(f"live driver does not own agent {agent_id!r}")
        self.injector.prepare()
        # Ignore ambient mouse samples from alignment or inference.
        baseline = self.command.request("receipts", self._latest_receipt_sequence)
        self._latest_receipt_sequence = int(baseline["latest_sequence"])
        self._drain_engine_events(spec)
        pre = self.command.request("proof")
        pre_state = pre.get("state") or {}
        if pre_state.get("craft_id") != self.craft_id:
            raise AvorionControlError("controlled craft changed before execution")
        proof, injections = self._begin_and_wait_window(
            "execution", execution_window_ms / 1000.0,
            lambda: self.injector.execute(action))
        receipt_payload = self.command.request(
            "receipts", self._latest_receipt_sequence)
        raw_receipts = receipt_payload.get("receipts") or []
        last = self._latest_receipt_sequence
        for item in raw_receipts:
            if item["sequence"] <= last:
                raise AvorionControlError("stale client receipt")
            last = item["sequence"]
        self._latest_receipt_sequence = int(
            receipt_payload.get("latest_sequence")
            or self._latest_receipt_sequence)
        client_receipts: list[InputReceipt] = []
        # Consume transitions in order. One key press cannot witness two.
        pending = iter(raw_receipts)
        for injection in injections:
            matching = None
            if injection.event.kind != EventKind.WAIT:
                matching = next((item for item in pending if self._receipt_matches(
                    injection.event.to_dict(), item)), None)
            applied = (matching or {}).get("control_action") or None
            client_receipts.append(InputReceipt(
                sequence=injection.sequence,
                requested=injection.event.to_dict(),
                injected=injection.injected,
                client_seen=bool(matching) or injection.event.kind == EventKind.WAIT,
                applied_control=applied,
                error=injection.error,
            ))

        recorded = self._drain_engine_events(spec)
        engine_events: list[EngineEvent] = []
        for raw in recorded:
            sequence = int(raw.get("sequence") or 0)
            engine_events.append(EngineEvent(
                sequence=sequence,
                kind=str(raw.get("kind") or "unknown"),
                engine_time_s=float(raw.get("server_runtime") or 0),
                subject_entity_id=self.craft_id,
                payload=raw.get("payload") or {},
            ))
        post_state = proof.get("state") or {}
        delta = _state_delta(pre_state, post_state)
        effect = any(
            event.kind not in ("recorder_started", "transform_sample")
            for event in engine_events
        ) or any(
            any(abs(float(value)) > 1e-9 for value in values)
            if isinstance(values, list) else abs(float(values)) > 1e-9
            for values in delta.values()
        )
        server = proof.get("server") or {}
        self._steps += 1
        return StepReceipt(
            episode_id=spec.episode_id,
            observation_id=action.observation_id,
            action_id=action.action_id,
            accepted=all(
                item.injected and item.client_seen
                for item in client_receipts),
            execution_engine_s=float(server.get("window_elapsed") or 0),
            client_receipts=tuple(client_receipts),
            engine_events=tuple(engine_events),
            pre_state=pre_state,
            post_state=post_state,
            state_delta=delta,
            effect_witnessed=effect,
        )

    def native_control_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt:
        raise NotImplementedError("use a dedicated native-control live driver")

    def semantic_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt:
        raise NotImplementedError("use SemanticBridgeBackend for semantic actions")

    def settle(self, settle_window_ms: int) -> None:
        self._begin_and_wait_window(
            "settle", settle_window_ms / 1000.0)

    def release_all_controls(self) -> None:
        self.injector.release_all()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.spec is not None:
                try:
                    self.command.request("finish-player", "runner_close")
                finally:
                    self.command.request("finish", "runner_close")
        finally:
            self.injector.close()
