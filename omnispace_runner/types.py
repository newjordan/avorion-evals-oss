"""Frozen v2 protocol types and native-input validation."""
from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .ids import uuid7


class ProtocolId(str, enum.Enum):
    NATIVE_VISUAL_V2 = "native_visual_v2"
    NATIVE_CONTROL_V2 = "native_control_v2"
    SEMANTIC_BRIDGE_V2 = "semantic_bridge_v2"


class EventKind(str, enum.Enum):
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"
    MOUSE_MOVE_RELATIVE = "mouse_move_relative"
    POINTER_MOVE_ABSOLUTE = "pointer_move_absolute"
    BUTTON_DOWN = "button_down"
    BUTTON_UP = "button_up"
    WHEEL = "wheel"
    WAIT = "wait"


ALLOWED_KEYS = frozenset({
    "W", "A", "S", "D", "Q", "E", "R", "F", "SPACE",
    "SHIFT", "CTRL", "ALT", "TAB", "ESC", "ENTER",
    "1", "2", "3", "4", "5", "6", "7", "8", "9", "0",
})
ALLOWED_BUTTONS = frozenset({"left", "middle", "right"})
MAX_EVENTS = 16
MIN_EVENT_SPACING_MS = 50
EXECUTION_WINDOW_MS = 2_000
MAX_RELATIVE_POINTER_DELTA = 512
MAX_WHEEL_DELTA = 8
MAX_MEMORY_CHARS = 2_000


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def semantic_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EpisodeSpec:
    protocol: ProtocolId
    scenario_id: str
    seed: int
    agent_ids: tuple[str, ...] = ("agent-0",)
    episode_id: str = field(default_factory=uuid7)
    execution_window_ms: int = EXECUTION_WINDOW_MS
    settle_window_ms: int = 250
    max_steps: int = 100
    resolution: tuple[int, int] = (1280, 720)
    model_seed: int = 0
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.scenario_id.strip():
            raise ValueError("scenario_id must not be empty")
        if not self.agent_ids or len(set(self.agent_ids)) != len(self.agent_ids):
            raise ValueError("agent_ids must be non-empty and unique")
        if self.execution_window_ms != EXECUTION_WINDOW_MS:
            raise ValueError("v2 execution_window_ms is frozen at 2000")
        if self.settle_window_ms != 250:
            raise ValueError("v2 settle_window_ms is frozen at 250")
        if self.resolution != (1280, 720):
            raise ValueError("v2 resolution is frozen at 1280x720")
        if self.max_steps < 1:
            raise ValueError("max_steps must be positive")


@dataclass(frozen=True)
class InputEvent:
    at_ms: int
    kind: EventKind
    key: str | None = None
    dx: int | None = None
    dy: int | None = None
    x: float | None = None
    y: float | None = None
    button: str | None = None
    delta: int | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "InputEvent":
        known = {f.name for f in dataclasses.fields(cls)}
        unknown = set(value) - known
        if unknown:
            raise ValueError(f"unknown input event fields: {sorted(unknown)}")
        try:
            kind = EventKind(value["kind"])
            at_ms = value["at_ms"]
        except KeyError as exc:
            raise ValueError(f"missing input event field: {exc.args[0]}") from exc
        if isinstance(at_ms, bool) or not isinstance(at_ms, int):
            raise ValueError("at_ms must be an integer")
        kwargs = dict(value)
        kwargs["kind"] = kind
        return cls(**kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            key: (value.value if isinstance(value, enum.Enum) else value)
            for key, value in dataclasses.asdict(self).items()
            if value is not None
        }


@dataclass(frozen=True)
class InputProgram:
    episode_id: str
    observation_id: str
    action_id: str
    events: tuple[InputEvent, ...]
    memory: str = ""

    @classmethod
    def no_op(cls, episode_id: str, observation_id: str, *,
              action_id: str | None = None, memory: str = "") -> "InputProgram":
        return cls(
            episode_id=episode_id,
            observation_id=observation_id,
            action_id=action_id or uuid7(),
            events=(InputEvent(at_ms=0, kind=EventKind.WAIT),),
            memory=memory[:MAX_MEMORY_CHARS],
        )

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "InputProgram":
        known = {"episode_id", "observation_id", "action_id", "events", "memory"}
        unknown = set(value) - known
        if unknown:
            raise ValueError(f"unknown input program fields: {sorted(unknown)}")
        for required in ("episode_id", "observation_id", "action_id", "events"):
            if required not in value:
                raise ValueError(f"missing input program field: {required}")
        for name in ("episode_id", "observation_id", "action_id"):
            if not isinstance(value[name], str) or not value[name].strip():
                raise ValueError(f"{name} must be a nonempty string")
        raw_events = value["events"]
        if not isinstance(raw_events, Sequence) or isinstance(raw_events, (str, bytes)):
            raise ValueError("events must be an array")
        if not all(isinstance(event, Mapping) for event in raw_events):
            raise ValueError("each event must be an object")
        memory = value.get("memory", "")
        if not isinstance(memory, str):
            raise ValueError("memory must be a string")
        return cls(
            episode_id=str(value["episode_id"]),
            observation_id=str(value["observation_id"]),
            action_id=str(value["action_id"]),
            events=tuple(InputEvent.from_mapping(event) for event in raw_events),
            memory=memory,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "episode_id": self.episode_id,
            "observation_id": self.observation_id,
            "action_id": self.action_id,
            "events": [event.to_dict() for event in self.events],
            "memory": self.memory,
        }


@dataclass(frozen=True)
class ValidationResult:
    accepted: bool
    program: InputProgram
    errors: tuple[str, ...] = ()


def _event_errors(event: InputEvent) -> list[str]:
    errors: list[str] = []
    if not 0 <= event.at_ms < EXECUTION_WINDOW_MS:
        errors.append("event timestamp outside execution window")
    if event.kind in (EventKind.KEY_DOWN, EventKind.KEY_UP):
        if not isinstance(event.key, str) or event.key not in ALLOWED_KEYS:
            errors.append(f"unknown key: {event.key!r}")
    elif event.kind == EventKind.MOUSE_MOVE_RELATIVE:
        if (isinstance(event.dx, bool) or not isinstance(event.dx, int)
                or isinstance(event.dy, bool) or not isinstance(event.dy, int)):
            errors.append("relative movement requires integer dx and dy")
        elif (abs(event.dx) > MAX_RELATIVE_POINTER_DELTA
              or abs(event.dy) > MAX_RELATIVE_POINTER_DELTA):
            errors.append("relative movement exceeds bound")
    elif event.kind == EventKind.POINTER_MOVE_ABSOLUTE:
        if (isinstance(event.x, bool) or not isinstance(event.x, (int, float))
                or isinstance(event.y, bool) or not isinstance(event.y, (int, float))):
            errors.append("absolute movement requires numeric x and y")
        elif not (0 <= event.x <= 1
                  and 0 <= event.y <= 1):
            errors.append("absolute pointer coordinates must be normalized")
    elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
        if not isinstance(event.button, str) or event.button not in ALLOWED_BUTTONS:
            errors.append(f"unknown mouse button: {event.button!r}")
    elif event.kind == EventKind.WHEEL:
        if (isinstance(event.delta, bool) or not isinstance(event.delta, int)
                or event.delta == 0 or abs(event.delta) > MAX_WHEEL_DELTA):
            errors.append("wheel delta must be a nonzero bounded integer")
    permitted = {
        EventKind.KEY_DOWN: {"key"},
        EventKind.KEY_UP: {"key"},
        EventKind.MOUSE_MOVE_RELATIVE: {"dx", "dy"},
        EventKind.POINTER_MOVE_ABSOLUTE: {"x", "y"},
        EventKind.BUTTON_DOWN: {"button"},
        EventKind.BUTTON_UP: {"button"},
        EventKind.WHEEL: {"delta"},
        EventKind.WAIT: set(),
    }[event.kind]
    populated = {
        name for name in ("key", "dx", "dy", "x", "y", "button", "delta")
        if getattr(event, name) is not None
    }
    unexpected = populated - permitted
    if unexpected:
        errors.append(f"fields not valid for {event.kind.value}: {sorted(unexpected)}")
    return errors


def validate_program(program: InputProgram, *, episode_id: str,
                     observation_id: str) -> ValidationResult:
    """Validate atomically; any error converts the complete program to a no-op."""
    errors: list[str] = []
    if program.episode_id != episode_id:
        errors.append("wrong episode_id")
    if program.observation_id != observation_id:
        errors.append("stale or wrong observation_id")
    if not program.action_id:
        errors.append("action_id must not be empty")
    if not 1 <= len(program.events) <= MAX_EVENTS:
        errors.append(f"event count must be between 1 and {MAX_EVENTS}")
    if len(program.memory) > MAX_MEMORY_CHARS:
        errors.append(f"memory exceeds {MAX_MEMORY_CHARS} characters")

    last_at: int | None = None
    for index, event in enumerate(program.events):
        for error in _event_errors(event):
            errors.append(f"event[{index}]: {error}")
        if last_at is not None and event.at_ms - last_at < MIN_EVENT_SPACING_MS:
            errors.append(
                f"event[{index}]: events must be spaced by at least "
                f"{MIN_EVENT_SPACING_MS} ms")
        last_at = event.at_ms

    if errors:
        return ValidationResult(
            accepted=False,
            program=InputProgram.no_op(
                episode_id, observation_id,
                action_id=program.action_id or uuid7(),
                memory=program.memory,
            ),
            errors=tuple(errors),
        )
    return ValidationResult(accepted=True, program=program)


@dataclass(frozen=True)
class FrameRecord:
    observation_id: str
    sha256: str
    window_id: str
    player_id: str
    controlled_entity_id: str
    camera_entity_id: str
    sector: tuple[int, int]
    client_runtime: float
    server_runtime: float
    nonce: str
    alignment_verified: bool
    width: int = 1280
    height: int = 720
    artifact_path: str | None = None


@dataclass(frozen=True)
class ObservationEnvelope:
    episode_id: str
    observation_id: str
    agent_id: str
    frame: FrameRecord
    task_objective: str
    remaining_steps: int
    state_fingerprint: str
    observed_at_engine_s: float
    ui_state: str = "gameplay"
    semantic_observation: Mapping[str, Any] | None = None
    stationary_scene_proven: bool = False


@dataclass(frozen=True)
class ModelRequest:
    """The deliberately redacted request visible to a native-visual model."""

    episode_id: str
    observation_id: str
    task_objective: str
    remaining_steps: int
    remaining_simulated_time_s: float
    frame_sha256: str
    frame_artifact_path: str | None
    frame_width: int
    frame_height: int
    allowed_event_kinds: tuple[str, ...]
    allowed_keys: tuple[str, ...]
    allowed_buttons: tuple[str, ...]
    max_events: int
    execution_window_ms: int
    memory: str
    semantic_observation: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ResetReceipt:
    episode_id: str
    protocol: ProtocolId
    initial_fingerprint: str
    snapshot_manifest_sha256: str
    agent_ids: tuple[str, ...]
    environment_reset_verified: bool
    reference_state_verified: bool = False


@dataclass(frozen=True)
class CheckpointRef:
    checkpoint_id: str
    semantic_fingerprint: str
    engine_runtime_s: float


@dataclass(frozen=True)
class InputReceipt:
    sequence: int
    requested: Mapping[str, Any]
    injected: bool
    client_seen: bool
    applied_control: str | None
    error: str | None = None


@dataclass(frozen=True)
class EngineEvent:
    sequence: int
    kind: str
    engine_time_s: float
    subject_entity_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StepReceipt:
    episode_id: str
    observation_id: str
    action_id: str
    accepted: bool
    execution_engine_s: float
    client_receipts: tuple[InputReceipt, ...]
    engine_events: tuple[EngineEvent, ...]
    pre_state: Mapping[str, Any]
    post_state: Mapping[str, Any]
    state_delta: Mapping[str, Any]
    effect_witnessed: bool
    terminal: bool = False
    termination_reason: str | None = None


def as_jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return {
            key: as_jsonable(item)
            for key, item in dataclasses.asdict(value).items()
        }
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): as_jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [as_jsonable(item) for item in value]
    return value


def flight_errors(program: InputProgram) -> list[str]:
    """Narrow the general input protocol to the public flight challenge."""
    held = set()
    errors = []
    for event in program.events:
        if event.kind in (EventKind.KEY_DOWN, EventKind.KEY_UP):
            if event.key not in ("W", "A", "S", "D"):
                errors.append("only W, A, S and D are available for flight")
            control = ("key", str(event.key))
        elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
            if event.button != "left":
                errors.append("only the left button is available for flight")
            control = ("button", str(event.button))
        elif event.kind in (EventKind.MOUSE_MOVE_RELATIVE, EventKind.WAIT):
            continue
        else:
            errors.append("unsupported flight event")
            continue
        if event.kind in (EventKind.KEY_DOWN, EventKind.BUTTON_DOWN):
            if control in held:
                errors.append("repeated press without release")
            held.add(control)
        else:
            if control not in held:
                errors.append("release without press")
            held.discard(control)
    if held:
        errors.append("all controls must be released in the same program")
    return errors
