"""World backend contract and protocol-separated implementations."""
from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, runtime_checkable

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


@runtime_checkable
class WorldBackend(Protocol):
    def reset(self, spec: EpisodeSpec) -> ResetReceipt: ...
    def observe(self, agent_id: str) -> ObservationEnvelope: ...
    def step(self, agent_id: str, action: InputProgram) -> StepReceipt: ...
    def checkpoint(self) -> CheckpointRef: ...
    def close(self) -> None: ...


@runtime_checkable
class LiveWorldDriver(Protocol):
    """Host/game adapter used by the three live protocol backends.

    A driver owns server/client lifecycle, exact-window capture, injection, and
    Avorion proof collection. Returning typed receipts is deliberate: a live
    adapter cannot claim an effect merely because an OS event was requested.
    """

    def reset(self, spec: EpisodeSpec) -> ResetReceipt: ...
    def observe(self, agent_id: str) -> ObservationEnvelope: ...
    def native_visual_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt: ...
    def native_control_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt: ...
    def semantic_step(
        self, agent_id: str, action: InputProgram, execution_window_ms: int
    ) -> StepReceipt: ...
    def checkpoint(self) -> CheckpointRef: ...
    def set_decision_frozen(self, frozen: bool) -> None: ...
    def settle(self, settle_window_ms: int) -> None: ...
    def release_all_controls(self) -> None: ...
    def close(self) -> None: ...


class _DriverBackend:
    protocol: ProtocolId
    scientific_backend = True

    def __init__(self, driver: LiveWorldDriver) -> None:
        self.driver = driver
        self.spec: EpisodeSpec | None = None

    def reset(self, spec: EpisodeSpec) -> ResetReceipt:
        if spec.protocol != self.protocol:
            raise ValueError(
                f"{type(self).__name__} requires {self.protocol.value}, "
                f"not {spec.protocol.value}")
        self.spec = spec
        return self.driver.reset(spec)

    def observe(self, agent_id: str) -> ObservationEnvelope:
        envelope = self.driver.observe(agent_id)
        if self.spec is None or envelope.episode_id != self.spec.episode_id:
            raise RuntimeError("driver returned an observation for the wrong episode")
        return envelope

    def checkpoint(self) -> CheckpointRef:
        return self.driver.checkpoint()

    def set_decision_frozen(self, frozen: bool) -> None:
        if frozen:
            self.driver.release_all_controls()
        self.driver.set_decision_frozen(frozen)

    def settle(self, settle_window_ms: int) -> None:
        self.driver.settle(settle_window_ms)

    def close(self) -> None:
        try:
            self.driver.release_all_controls()
        finally:
            self.driver.close()


class NativeVisualBackend(_DriverBackend):
    """Pixels in, OS keyboard/mouse events out."""
    protocol = ProtocolId.NATIVE_VISUAL_V2

    def step(self, agent_id: str, action: InputProgram) -> StepReceipt:
        if self.spec is None:
            raise RuntimeError("backend has not been reset")
        try:
            return self.driver.native_visual_step(
                agent_id, action, self.spec.execution_window_ms)
        finally:
            self.driver.release_all_controls()


class NativeControlBackend(_DriverBackend):
    """Aligned pixels in, Avorion ControlUnit virtual buttons out."""
    protocol = ProtocolId.NATIVE_CONTROL_V2

    def step(self, agent_id: str, action: InputProgram) -> StepReceipt:
        if self.spec is None:
            raise RuntimeError("backend has not been reset")
        try:
            return self.driver.native_control_step(
                agent_id, action, self.spec.execution_window_ms)
        finally:
            self.driver.release_all_controls()


class SemanticBridgeBackend(_DriverBackend):
    """Structured-observation compatibility track; never mixed with native."""
    protocol = ProtocolId.SEMANTIC_BRIDGE_V2

    def step(self, agent_id: str, action: InputProgram) -> StepReceipt:
        if self.spec is None:
            raise RuntimeError("backend has not been reset")
        return self.driver.semantic_step(
            agent_id, action, self.spec.execution_window_ms)


@dataclass
class _FakeAgent:
    player_id: str
    craft_id: str
    position: float = 0.0
    velocity: float = 0.0
    shots: int = 0
    hull: float = 100.0


class DeterministicFakeBackend:
    """Deterministic conformance backend exercising the complete trace path."""
    scientific_backend = False

    def __init__(self, *, task_objective: str = "Move and fire.",
                 alignment_valid: bool = True) -> None:
        self.task_objective = task_objective
        self.alignment_valid = alignment_valid
        self.spec: EpisodeSpec | None = None
        self._agents: dict[str, _FakeAgent] = {}
        self._engine_runtime = 0.0
        self._step_index = 0
        self._frozen = False
        self._closed = False
        self._rng = random.Random(0)

    def _require_spec(self) -> EpisodeSpec:
        if self.spec is None:
            raise RuntimeError("backend has not been reset")
        if self._closed:
            raise RuntimeError("backend is closed")
        return self.spec

    def _state(self) -> dict[str, Any]:
        return {
            agent_id: {
                "player_id": state.player_id,
                "craft_id": state.craft_id,
                "position": round(state.position, 6),
                "velocity": round(state.velocity, 6),
                "shots": state.shots,
                "hull": state.hull,
            }
            for agent_id, state in sorted(self._agents.items())
        }

    def reset(self, spec: EpisodeSpec) -> ResetReceipt:
        self.spec = spec
        self._closed = False
        self._engine_runtime = 0.0
        self._step_index = 0
        self._frozen = False
        self._rng = random.Random(spec.seed)
        self._agents = {
            agent_id: _FakeAgent(
                player_id=f"player-{agent_id}",
                craft_id=f"craft-{agent_id}",
            )
            for agent_id in spec.agent_ids
        }
        fingerprint = semantic_hash(self._state())
        manifest = semantic_hash({
            "scenario_id": spec.scenario_id,
            "seed": spec.seed,
            "protocol": spec.protocol.value,
        })
        return ResetReceipt(
            episode_id=spec.episode_id,
            protocol=spec.protocol,
            initial_fingerprint=fingerprint,
            snapshot_manifest_sha256=manifest,
            agent_ids=spec.agent_ids,
            environment_reset_verified=True,
        )

    def observe(self, agent_id: str) -> ObservationEnvelope:
        spec = self._require_spec()
        if agent_id not in self._agents:
            raise KeyError(f"unknown agent {agent_id!r}")
        state = self._agents[agent_id]
        observation_id = uuid7()
        nonce = hashlib.sha256(
            f"{spec.episode_id}:{observation_id}".encode()).hexdigest()[:16]
        pixels = json.dumps({
            "episode": spec.episode_id,
            "observation": observation_id,
            "nonce": nonce,
            "state": self._state(),
        }, sort_keys=True).encode()
        player_id = state.player_id
        craft_id = state.craft_id
        camera_id = craft_id if self.alignment_valid else "wrong-camera"
        frame = FrameRecord(
            observation_id=observation_id,
            sha256=hashlib.sha256(pixels).hexdigest(),
            window_id=f"fake-window-{agent_id}",
            player_id=player_id,
            controlled_entity_id=craft_id,
            camera_entity_id=camera_id,
            sector=(-302, -333),
            client_runtime=self._engine_runtime,
            server_runtime=self._engine_runtime,
            nonce=nonce,
            alignment_verified=self.alignment_valid,
        )
        return ObservationEnvelope(
            episode_id=spec.episode_id,
            observation_id=observation_id,
            agent_id=agent_id,
            frame=frame,
            task_objective=self.task_objective,
            remaining_steps=max(0, spec.max_steps - self._step_index),
            state_fingerprint=semantic_hash(self._state()),
            observed_at_engine_s=self._engine_runtime,
        )

    def set_decision_frozen(self, frozen: bool) -> None:
        self._require_spec()
        self._frozen = frozen

    def step(self, agent_id: str, action: InputProgram) -> StepReceipt:
        spec = self._require_spec()
        if self._frozen:
            raise RuntimeError("cannot step while decision state is frozen")
        if agent_id not in self._agents:
            raise KeyError(f"unknown agent {agent_id!r}")
        agent = self._agents[agent_id]
        pre_state = copy.deepcopy(self._state())
        receipts: list[InputReceipt] = []
        events: list[EngineEvent] = []
        thrust_down_at: int | None = None
        fire_down_at: int | None = None

        for sequence, event in enumerate(action.events):
            applied: str | None = None
            if event.kind == EventKind.KEY_DOWN and event.key == "W":
                thrust_down_at = event.at_ms
                applied = "thrust"
            elif event.kind == EventKind.KEY_UP and event.key == "W":
                if thrust_down_at is not None:
                    duration = max(0, event.at_ms - thrust_down_at) / 1000.0
                    agent.velocity += duration * 10.0
                    thrust_down_at = None
                applied = "thrust"
            elif event.kind == EventKind.BUTTON_DOWN and event.button == "left":
                fire_down_at = event.at_ms
                applied = "fire"
            elif event.kind == EventKind.BUTTON_UP and event.button == "left":
                if fire_down_at is not None:
                    agent.shots += 1
                    events.append(EngineEvent(
                        sequence=len(events),
                        kind="weapon_fired",
                        engine_time_s=self._engine_runtime + event.at_ms / 1000.0,
                        subject_entity_id=agent.craft_id,
                        payload={"button": "left"},
                    ))
                    fire_down_at = None
                applied = "fire"
            elif event.kind == EventKind.MOUSE_MOVE_RELATIVE:
                applied = "aim"
            elif event.kind == EventKind.POINTER_MOVE_ABSOLUTE:
                applied = "pointer"
            elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
                applied = f"button:{event.button}"
            elif event.kind in (EventKind.KEY_DOWN, EventKind.KEY_UP):
                applied = f"key:{event.key}"
            elif event.kind == EventKind.WHEEL:
                applied = "wheel"
            receipts.append(InputReceipt(
                sequence=sequence,
                requested=event.to_dict(),
                injected=True,
                client_seen=True,
                applied_control=applied,
            ))

        if thrust_down_at is not None:
            duration = (spec.execution_window_ms - thrust_down_at) / 1000.0
            agent.velocity += max(0.0, duration) * 10.0
        if fire_down_at is not None:
            agent.shots += 1
            events.append(EngineEvent(
                sequence=len(events),
                kind="weapon_fired",
                engine_time_s=(
                    self._engine_runtime + spec.execution_window_ms / 1000.0),
                subject_entity_id=agent.craft_id,
                payload={"boundary_release": True},
            ))

        engine_s = spec.execution_window_ms / 1000.0
        agent.position += agent.velocity * engine_s
        if agent.position != pre_state[agent_id]["position"]:
            events.append(EngineEvent(
                sequence=len(events),
                kind="craft_moved",
                engine_time_s=self._engine_runtime + engine_s,
                subject_entity_id=agent.craft_id,
                payload={
                    "position": round(agent.position, 6),
                    "velocity": round(agent.velocity, 6),
                },
            ))
        self._engine_runtime += engine_s
        self._step_index += 1
        post_state = copy.deepcopy(self._state())
        delta = {
            "position": (
                post_state[agent_id]["position"]
                - pre_state[agent_id]["position"]),
            "velocity": (
                post_state[agent_id]["velocity"]
                - pre_state[agent_id]["velocity"]),
            "shots": (
                post_state[agent_id]["shots"]
                - pre_state[agent_id]["shots"]),
        }
        effect = bool(events) or any(value != 0 for value in delta.values())
        terminal = self._step_index >= spec.max_steps
        return StepReceipt(
            episode_id=spec.episode_id,
            observation_id=action.observation_id,
            action_id=action.action_id,
            accepted=True,
            execution_engine_s=engine_s,
            client_receipts=tuple(receipts),
            engine_events=tuple(events),
            pre_state=pre_state,
            post_state=post_state,
            state_delta=delta,
            effect_witnessed=effect,
            terminal=terminal,
            termination_reason="step_limit" if terminal else None,
        )

    def checkpoint(self) -> CheckpointRef:
        self._require_spec()
        return CheckpointRef(
            checkpoint_id=uuid7(),
            semantic_fingerprint=semantic_hash(self._state()),
            engine_runtime_s=self._engine_runtime,
        )

    def settle(self, settle_window_ms: int) -> None:
        self._require_spec()
        if settle_window_ms < 0:
            raise ValueError("settle_window_ms must not be negative")
        was_frozen = self._frozen
        self._frozen = False
        self._engine_runtime += settle_window_ms / 1000.0
        self._frozen = was_frozen

    def close(self) -> None:
        self._frozen = False
        self._closed = True
