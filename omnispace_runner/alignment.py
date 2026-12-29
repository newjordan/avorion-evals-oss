"""Fail-closed joins between pixels, client proof, and server state."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Collection

from .types import FrameRecord

VALID_UI_STATES = frozenset({
    "gameplay", "station", "inventory", "trade", "repair", "map",
    "interaction",
})


@dataclass(frozen=True)
class ClientHeartbeat:
    episode_id: str
    player_id: str
    controlled_entity_id: str
    camera_entity_id: str
    sector: tuple[int, int]
    client_runtime: float
    observation_id: str
    nonce: str
    ui_state: str
    steering_enabled: bool = False
    mouse_steering_enabled: bool = False


@dataclass(frozen=True)
class ServerProof:
    episode_id: str
    player_id: str
    controlled_entity_id: str
    sector: tuple[int, int]
    server_runtime: float


@dataclass(frozen=True)
class AlignmentResult:
    valid: bool
    errors: tuple[str, ...]


def verify_alignment(
    frame: FrameRecord,
    heartbeats: tuple[ClientHeartbeat, ClientHeartbeat],
    server: ServerProof,
    *,
    expected_episode_id: str,
    expected_player_id: str,
    expected_entity_id: str,
    expected_sector: tuple[int, int],
    decoded_nonce: str,
    prior_frame_hashes: Collection[str] = (),
    stationary_scene_proven: bool = False,
) -> AlignmentResult:
    errors: list[str] = []
    first, second = heartbeats
    if first != second:
        # Runtime is expected to advance, so compare the identity-bearing fields.
        stable_fields = (
            "episode_id", "player_id", "controlled_entity_id",
            "camera_entity_id", "sector", "observation_id", "nonce", "ui_state",
            "steering_enabled", "mouse_steering_enabled",
        )
        if any(getattr(first, key) != getattr(second, key) for key in stable_fields):
            errors.append("two consecutive client heartbeats do not match")
    for label, actual, expected in (
        ("client episode", second.episode_id, expected_episode_id),
        ("server episode", server.episode_id, expected_episode_id),
        ("client player", second.player_id, expected_player_id),
        ("server player", server.player_id, expected_player_id),
        ("client craft", second.controlled_entity_id, expected_entity_id),
        ("server craft", server.controlled_entity_id, expected_entity_id),
        ("camera craft", second.camera_entity_id, expected_entity_id),
        ("client sector", second.sector, expected_sector),
        ("server sector", server.sector, expected_sector),
        ("frame player", frame.player_id, expected_player_id),
        ("frame controlled craft", frame.controlled_entity_id, expected_entity_id),
        ("frame camera craft", frame.camera_entity_id, expected_entity_id),
        ("frame sector", frame.sector, expected_sector),
        ("frame observation", frame.observation_id, second.observation_id),
        ("frame nonce", frame.nonce, second.nonce),
        ("pixel nonce", decoded_nonce, second.nonce),
    ):
        if actual != expected:
            errors.append(f"{label} mismatch")
    if second.ui_state not in VALID_UI_STATES:
        errors.append(f"invalid UI state: {second.ui_state}")
    if second.ui_state == "gameplay" and not second.steering_enabled:
        errors.append("gameplay heartbeat does not have craft steering enabled")
    if frame.width != 1280 or frame.height != 720:
        errors.append("frame resolution is not 1280x720")
    if not frame.window_id:
        errors.append("missing exact Avorion window id")
    if frame.sha256 in prior_frame_hashes and not stationary_scene_proven:
        errors.append("stale frame hash without stationary-scene proof")
    if not frame.sha256 or len(frame.sha256) != 64:
        errors.append("invalid frame sha256")
    if abs(frame.client_runtime - second.client_runtime) > 1.0:
        errors.append("frame/client runtime mismatch")
    if abs(frame.server_runtime - server.server_runtime) > 1.0:
        errors.append("frame/server runtime mismatch")
    return AlignmentResult(valid=not errors, errors=tuple(errors))
