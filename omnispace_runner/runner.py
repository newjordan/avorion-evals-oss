"""Protocol state machine shared by solo and multi-agent episodes."""
from __future__ import annotations

import concurrent.futures
import pathlib
import time
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable, Mapping

from .backends import WorldBackend
from .ids import uuid7
from .journal import EvidenceJournal, JournalVerification, verify_journal
from .types import (
    ALLOWED_BUTTONS,
    ALLOWED_KEYS,
    MAX_EVENTS,
    EpisodeSpec,
    EventKind,
    InputProgram,
    ModelRequest,
    ObservationEnvelope,
    ProtocolId,
    StepReceipt,
    ValidationResult,
    as_jsonable,
    validate_program,
    flight_errors,
)


class RunnerState(str, Enum):
    RESET = "reset"
    ALIGN = "align"
    SETTLE = "settle"
    OBSERVE = "observe"
    DECISION_FROZEN = "decision_frozen"
    APPLY = "apply"
    EXECUTE = "execute"
    COMPLETE = "complete"
    INVALID = "invalid"
    ERROR = "error"


@dataclass(frozen=True)
class ModelResponse:
    """A model's visible output plus provider evidence for the journal."""

    output: str | Mapping[str, Any]
    provenance: Mapping[str, Any]


ModelCallable = Callable[
    [ModelRequest], str | Mapping[str, Any] | ModelResponse]


@dataclass(frozen=True)
class EpisodeResult:
    episode_id: str
    protocol: ProtocolId
    status: str
    steps: int
    effects_witnessed: int
    invalid_actions: int
    invalid_reason: str | None
    journal_path: str
    journal: JournalVerification
    environment_valid: bool
    visual_alignment_valid: bool | None
    input_valid: bool
    execution_valid: bool
    scientifically_eligible: bool
    release_eligible: bool
    whitebox_valid: bool | None


def _call_with_timeout(model: ModelCallable, request: ModelRequest,
                       timeout_s: float) -> tuple[Any, str | None, float]:
    started = time.monotonic()
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(model, request)
    try:
        output = future.result(timeout=timeout_s)
        return output, None, time.monotonic() - started
    except concurrent.futures.TimeoutError:
        future.cancel()
        return None, "model_timeout", time.monotonic() - started
    except Exception as exc:  # noqa: BLE001
        return None, f"model_error:{type(exc).__name__}:{exc}", (
            time.monotonic() - started)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _parse_program(raw: Any, observation: ObservationEnvelope) -> tuple[
        InputProgram, tuple[str, ...], Any]:
    visible_raw = raw
    try:
        if isinstance(raw, str):
            from avorion_eval.adapters import strict_json
            decoded = strict_json(raw)
        elif isinstance(raw, Mapping):
            decoded = dict(raw)
        else:
            raise ValueError("model output must be a JSON object or JSON string")
        if not isinstance(decoded, Mapping):
            raise ValueError("model output JSON must be an object")
        parsed = InputProgram.from_mapping(decoded)
        return parsed, (), visible_raw
    except (ValueError, TypeError, RecursionError) as exc:
        return (
            InputProgram.no_op(
                observation.episode_id, observation.observation_id,
                action_id=uuid7()),
            (f"malformed model output: {exc}",),
            visible_raw,
        )


def _alignment_errors(observation: ObservationEnvelope,
                      protocol: ProtocolId) -> tuple[str, ...]:
    if protocol == ProtocolId.SEMANTIC_BRIDGE_V2:
        return ()
    frame = observation.frame
    errors: list[str] = []
    if not frame.alignment_verified:
        errors.append("frame alignment was not verified")
    if frame.observation_id != observation.observation_id:
        errors.append("frame and envelope observation IDs differ")
    if frame.controlled_entity_id != frame.camera_entity_id:
        errors.append("camera and controlled craft differ")
    if not frame.window_id:
        errors.append("exact Avorion window ID is missing")
    if frame.width != 1280 or frame.height != 720:
        errors.append("frame resolution is not protocol-pinned 1280x720")
    if not frame.nonce:
        errors.append("frame nonce is missing")
    return tuple(errors)


class EpisodeRunner:
    def __init__(self, backend: WorldBackend, journal_path: pathlib.Path | str,
                 *, inference_timeout_s: float = 120.0) -> None:
        if inference_timeout_s <= 0:
            raise ValueError("inference_timeout_s must be positive")
        self.backend = backend
        self.journal = EvidenceJournal(journal_path)
        self.inference_timeout_s = inference_timeout_s
        self._state: RunnerState | None = None

    def _transition(self, state: RunnerState, spec: EpisodeSpec,
                    *, step_index: int | None = None,
                    detail: Mapping[str, Any] | None = None) -> None:
        previous = self._state.value if self._state else None
        self._state = state
        self.journal.append(
            "runner_state",
            {"from": previous, "to": state.value, **(detail or {})},
            episode_id=spec.episode_id,
            step_index=step_index,
        )

    def _freeze(self, frozen: bool) -> None:
        method = getattr(self.backend, "set_decision_frozen", None)
        if callable(method):
            method(frozen)

    def run(self, spec: EpisodeSpec, model: ModelCallable) -> EpisodeResult:
        self._environment_valid = False
        self._visual_alignment_valid = (
            None if spec.protocol == ProtocolId.SEMANTIC_BRIDGE_V2 else False)
        self._input_valid = True
        self._execution_valid = True
        steps = 0
        effects = 0
        invalid_actions = 0
        invalid_reason: str | None = None
        status = "error"
        memory_by_agent = {agent_id: "" for agent_id in spec.agent_ids}
        seen_observation_ids: set[str] = set()
        seen_frame_hashes: dict[str, set[str]] = {
            agent_id: set() for agent_id in spec.agent_ids}
        seen_action_ids: set[str] = set()

        def record_observation(
                observation: ObservationEnvelope, step_index: int
                ) -> tuple[str, ...]:
            errors = list(_alignment_errors(observation, spec.protocol))
            if observation.observation_id in seen_observation_ids:
                errors.append("observation_id was reused")
            if (spec.protocol != ProtocolId.SEMANTIC_BRIDGE_V2
                    and observation.frame.sha256
                    in seen_frame_hashes[observation.agent_id]
                    and not observation.stationary_scene_proven):
                errors.append(
                    "stale frame hash without stationary-scene proof")
            self.journal.append(
                "observation", observation,
                episode_id=spec.episode_id, step_index=step_index)
            self.journal.append(
                "quality_assertion",
                {"name": "visual_alignment", "valid": not errors,
                 "errors": errors},
                episode_id=spec.episode_id, step_index=step_index)
            if not errors:
                seen_observation_ids.add(observation.observation_id)
                seen_frame_hashes[observation.agent_id].add(
                    observation.frame.sha256)
            return tuple(errors)

        self._transition(RunnerState.RESET, spec)
        try:
            reset = self.backend.reset(spec)
            self.journal.append(
                "reset_receipt", reset, episode_id=spec.episode_id)
            if reset.episode_id != spec.episode_id:
                raise RuntimeError("backend reset receipt has wrong episode_id")
            if reset.protocol != spec.protocol:
                raise RuntimeError("backend reset receipt has wrong protocol")
            reference_match = (spec.protocol == ProtocolId.NATIVE_VISUAL_V2
                               and spec.metadata.get("reference_snapshot_verified") is True
                               and reset.reference_state_verified)
            if not reset.environment_reset_verified and not reference_match:
                invalid_reason = "environment reset was not verified"
                self._transition(
                    RunnerState.INVALID, spec,
                    detail={"reason": invalid_reason})
                status = "invalid_episode"
                return self._result(
                    spec, status, steps, effects, invalid_actions, invalid_reason)
            expected_fingerprint = spec.metadata.get(
                "expected_initial_fingerprint")
            expected_manifest = spec.metadata.get(
                "expected_snapshot_manifest_sha256")
            reset_errors: list[str] = []
            if (expected_fingerprint is not None
                    and reset.initial_fingerprint != expected_fingerprint):
                reset_errors.append("initial semantic fingerprint mismatch")
            if (expected_manifest is not None
                    and reset.snapshot_manifest_sha256 != expected_manifest):
                reset_errors.append("snapshot manifest hash mismatch")
            if reset_errors:
                invalid_reason = "; ".join(reset_errors)
                self.journal.append(
                    "quality_assertion",
                    {"name": "episode_reset", "valid": False,
                     "errors": reset_errors},
                    episode_id=spec.episode_id)
                self._transition(
                    RunnerState.INVALID, spec,
                    detail={"reason": invalid_reason})
                status = "invalid_episode"
                return self._result(
                    spec, status, steps, effects, invalid_actions, invalid_reason)
            self._environment_valid = reset.environment_reset_verified

            self._transition(RunnerState.ALIGN, spec)
            observations: dict[str, ObservationEnvelope] = {}
            observation_versions: dict[str, int] = {}
            for agent_id in spec.agent_ids:
                observation = self.backend.observe(agent_id)
                errors = record_observation(observation, steps)
                if errors:
                    invalid_reason = "; ".join(errors)
                    self._transition(
                        RunnerState.INVALID, spec,
                        detail={"reason": invalid_reason})
                    status = "invalid_episode"
                    return self._result(
                        spec, status, steps, effects, invalid_actions,
                        invalid_reason)
                observations[agent_id] = observation
                observation_versions[agent_id] = steps
            if spec.protocol != ProtocolId.SEMANTIC_BRIDGE_V2:
                self._visual_alignment_valid = True

            terminal = False
            while steps < spec.max_steps and not terminal:
                for agent_id in spec.agent_ids:
                    if steps >= spec.max_steps or terminal:
                        break
                    if observation_versions[agent_id] != steps:
                        self._transition(
                            RunnerState.OBSERVE, spec, step_index=steps,
                            detail={"agent_id": agent_id,
                                    "reason": "shared_world_advanced"})
                        refreshed = self.backend.observe(agent_id)
                        errors = record_observation(refreshed, steps)
                        if errors:
                            self._visual_alignment_valid = False
                            invalid_reason = "; ".join(errors)
                            self._transition(
                                RunnerState.INVALID, spec, step_index=steps,
                                detail={"reason": invalid_reason})
                            status = "invalid_episode"
                            return self._result(
                                spec, status, steps, effects, invalid_actions,
                                invalid_reason)
                        observations[agent_id] = refreshed
                        observation_versions[agent_id] = steps
                    observation = observations[agent_id]
                    self._transition(
                        RunnerState.DECISION_FROZEN, spec, step_index=steps,
                        detail={"agent_id": agent_id})
                    self._freeze(True)
                    before = self.backend.checkpoint()
                    model_request = ModelRequest(
                        episode_id=observation.episode_id,
                        observation_id=observation.observation_id,
                        task_objective=observation.task_objective,
                        remaining_steps=observation.remaining_steps,
                        remaining_simulated_time_s=(
                            observation.remaining_steps
                            * spec.execution_window_ms / 1000.0),
                        frame_sha256=observation.frame.sha256,
                        frame_artifact_path=observation.frame.artifact_path,
                        frame_width=observation.frame.width,
                        frame_height=observation.frame.height,
                        allowed_event_kinds=tuple(kind.value for kind in EventKind),
                        allowed_keys=tuple(sorted(ALLOWED_KEYS)),
                        allowed_buttons=tuple(sorted(ALLOWED_BUTTONS)),
                        max_events=MAX_EVENTS,
                        execution_window_ms=spec.execution_window_ms,
                        memory=memory_by_agent[agent_id],
                        semantic_observation=(
                            observation.semantic_observation
                            if spec.protocol == ProtocolId.SEMANTIC_BRIDGE_V2
                            else None),
                    )
                    if spec.metadata.get("flight_inputs_only"):
                        model_request = replace(
                            model_request, allowed_keys=("A", "D", "S", "W"),
                            allowed_buttons=("left",),
                            allowed_event_kinds=("key_down", "key_up", "mouse_move_relative",
                                                 "button_down", "button_up", "wait"))
                    response, inference_error, latency_s = _call_with_timeout(
                        model, model_request, self.inference_timeout_s)
                    if isinstance(response, ModelResponse):
                        raw = response.output
                        model_provenance = dict(response.provenance)
                    else:
                        raw = response
                        model_provenance = {}
                    after = self.backend.checkpoint()
                    drift = (
                        before.semantic_fingerprint != after.semantic_fingerprint
                        or before.engine_runtime_s != after.engine_runtime_s
                    )
                    self.journal.append(
                        "model_inference",
                        {
                            "agent_id": agent_id,
                            "observation_id": observation.observation_id,
                            "request": model_request,
                            "raw_output": raw,
                            "provenance": model_provenance,
                            "latency_s": latency_s,
                            "error": inference_error,
                            "simulated_time_advanced_s": (
                                after.engine_runtime_s - before.engine_runtime_s),
                        },
                        episode_id=spec.episode_id, step_index=steps)
                    if drift:
                        self._execution_valid = False
                        invalid_reason = (
                            "scored state changed during DECISION_FROZEN")
                        self.journal.append(
                            "quality_assertion",
                            {
                                "name": "decision_freeze_drift",
                                "valid": False,
                                "before": before,
                                "after": after,
                            },
                            episode_id=spec.episode_id, step_index=steps)
                        self._transition(
                            RunnerState.INVALID, spec, step_index=steps,
                            detail={"reason": invalid_reason})
                        status = "invalid_episode"
                        return self._result(
                            spec, status, steps, effects, invalid_actions,
                            invalid_reason)

                    program, parse_errors, visible_raw = _parse_program(
                        raw, observation)
                    parsed_program = program
                    validation: ValidationResult = validate_program(
                        program,
                        episode_id=spec.episode_id,
                        observation_id=observation.observation_id,
                    )
                    action_errors = list(parse_errors)
                    action_errors.extend(validation.errors)
                    if spec.metadata.get("flight_inputs_only"):
                        action_errors.extend(flight_errors(program))
                    if program.action_id in seen_action_ids:
                        action_errors.append("action_id was reused")
                    if inference_error:
                        action_errors.append(inference_error)
                    accepted = not action_errors and validation.accepted
                    if not accepted:
                        invalid_actions += 1
                        program = InputProgram.no_op(
                            spec.episode_id, observation.observation_id,
                            action_id=uuid7(),
                            memory=program.memory)
                    else:
                        program = validation.program
                    seen_action_ids.add(program.action_id)
                    memory_by_agent[agent_id] = program.memory

                    self.journal.append(
                        "decision",
                        {
                            "raw_output": visible_raw,
                            "parsed_request": as_jsonable(parsed_program),
                            "validated_request": as_jsonable(program),
                            "validated": accepted,
                            "validation_errors": action_errors,
                        },
                        episode_id=spec.episode_id, step_index=steps)
                    for sequence, event in enumerate(program.events):
                        self.journal.append(
                            "requested_input_event",
                            {"action_id": program.action_id,
                             "sequence": sequence, "event": event},
                            episode_id=spec.episode_id, step_index=steps)

                    self._transition(
                        RunnerState.APPLY, spec, step_index=steps,
                        detail={"agent_id": agent_id,
                                "action_id": program.action_id})
                    self._transition(
                        RunnerState.EXECUTE, spec, step_index=steps)
                    # Keep the world frozen through parsing, validation, and
                    # journaling. The execution clock starts immediately
                    # before the backend applies the first event.
                    self._freeze(False)
                    receipt: StepReceipt = self.backend.step(agent_id, program)
                    # The scored world must not continue advancing while the
                    # runner persists receipts or calls the model.
                    self._freeze(True)
                    receipt_errors: list[str] = []
                    if receipt.episode_id != spec.episode_id:
                        receipt_errors.append("step receipt episode_id mismatch")
                    if receipt.observation_id != observation.observation_id:
                        receipt_errors.append(
                            "step receipt observation_id mismatch")
                    if receipt.action_id != program.action_id:
                        receipt_errors.append("step receipt action_id mismatch")
                    if len(receipt.client_receipts) != len(program.events):
                        receipt_errors.append(
                            "client receipt count does not match input events")
                    if tuple(
                            item.sequence for item in receipt.client_receipts
                    ) != tuple(range(len(program.events))):
                        receipt_errors.append(
                            "client receipt sequence is incomplete")
                    if any(not item.injected for item in receipt.client_receipts):
                        self._input_valid = False
                        receipt_errors.append(
                            "one or more OS input events were not injected")
                    if any(
                        not item.client_seen
                        and item.requested.get("kind") != EventKind.WAIT.value
                        for item in receipt.client_receipts
                    ):
                        self._input_valid = False
                        receipt_errors.append(
                            "one or more injected inputs were not observed "
                            "by the Avorion client")
                    if abs(
                        receipt.execution_engine_s
                        - spec.execution_window_ms / 1000.0
                    ) > 1e-9:
                        receipt_errors.append(
                            "backend did not execute exactly 2.0 seconds of "
                            "engine update time")
                    if receipt_errors:
                        self._execution_valid = False
                        invalid_reason = "; ".join(receipt_errors)
                        self.journal.append(
                            "quality_assertion",
                            {"name": "execution_window", "valid": False,
                             "actual_s": receipt.execution_engine_s,
                             "errors": receipt_errors},
                            episode_id=spec.episode_id, step_index=steps)
                        self._transition(
                            RunnerState.INVALID, spec, step_index=steps,
                            detail={"reason": invalid_reason})
                        status = "invalid_episode"
                        return self._result(
                            spec, status, steps, effects, invalid_actions,
                            invalid_reason)
                    self.journal.append(
                        "step_receipt", receipt,
                        episode_id=spec.episode_id, step_index=steps)
                    for client_receipt in receipt.client_receipts:
                        self.journal.append(
                            "client_receipt", client_receipt,
                            episode_id=spec.episode_id, step_index=steps)
                    for engine_event in receipt.engine_events:
                        self.journal.append(
                            "engine_event", engine_event,
                            episode_id=spec.episode_id, step_index=steps)
                    self.journal.append(
                        "state_delta",
                        {
                            "action_id": program.action_id,
                            "delta": receipt.state_delta,
                            "effect_witnessed": receipt.effect_witnessed,
                        },
                        episode_id=spec.episode_id, step_index=steps)
                    if receipt.effect_witnessed:
                        effects += 1
                    steps += 1
                    terminal = receipt.terminal

                    self._transition(
                        RunnerState.SETTLE, spec, step_index=steps - 1,
                        detail={"settle_window_ms": spec.settle_window_ms})
                    settle = getattr(self.backend, "settle", None)
                    if callable(settle):
                        settle(spec.settle_window_ms)
                    self._transition(
                        RunnerState.OBSERVE, spec, step_index=steps)
                    post_observation = self.backend.observe(agent_id)
                    errors = record_observation(post_observation, steps)
                    if errors:
                        self._visual_alignment_valid = False
                        invalid_reason = "; ".join(errors)
                        self._transition(
                            RunnerState.INVALID, spec, step_index=steps,
                            detail={"reason": invalid_reason})
                        status = "invalid_episode"
                        return self._result(
                            spec, status, steps, effects, invalid_actions,
                            invalid_reason)
                    observations[agent_id] = post_observation
                    observation_versions[agent_id] = steps

            status = "complete"
            if not self._input_valid:
                invalid_reason = "one or more OS input events were not injected"
                self._transition(
                    RunnerState.INVALID, spec, step_index=steps,
                    detail={"reason": invalid_reason})
                status = "invalid_episode"
                return self._result(
                    spec, status, steps, effects, invalid_actions,
                    invalid_reason)
            self._transition(
                RunnerState.COMPLETE, spec, step_index=steps,
                detail={"termination": "backend" if terminal else "step_limit"})
            return self._result(
                spec, status, steps, effects, invalid_actions, invalid_reason)
        except Exception as exc:  # noqa: BLE001
            self._execution_valid = False
            invalid_reason = f"{type(exc).__name__}: {exc}"
            self._transition(
                RunnerState.ERROR, spec, step_index=steps,
                detail={"reason": invalid_reason})
            status = "error"
            return self._result(
                spec, status, steps, effects, invalid_actions, invalid_reason)
        finally:
            try:
                self._freeze(False)
            except Exception:
                pass
            try:
                self.backend.close()
            except Exception:
                pass

    def _result(self, spec: EpisodeSpec, status: str, steps: int, effects: int,
                invalid_actions: int,
                invalid_reason: str | None) -> EpisodeResult:
        verification = verify_journal(self.journal.path)
        return EpisodeResult(
            episode_id=spec.episode_id,
            protocol=spec.protocol,
            status=status,
            steps=steps,
            effects_witnessed=effects,
            invalid_actions=invalid_actions,
            invalid_reason=invalid_reason,
            journal_path=str(self.journal.path),
            journal=verification,
            environment_valid=self._environment_valid,
            visual_alignment_valid=self._visual_alignment_valid,
            input_valid=self._input_valid,
            execution_valid=self._execution_valid,
            # A working input loop does not attest study design, model identity
            # or the connection between a stopped snapshot and the live server.
            scientifically_eligible=False,
            # Release eligibility additionally needs an immutable episode
            # allowlist, rights/QA checks, and artifact completeness.
            release_eligible=False,
            whitebox_valid=None,
        )
