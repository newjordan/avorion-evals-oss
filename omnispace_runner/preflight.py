"""Fail-closed checks for a live native-visual Avorion client."""
from __future__ import annotations

import os
import pathlib
import stat
from dataclasses import dataclass
from typing import Any

from .avorion import AvorionCommandClient
from .x11 import X11Window, discover_avorion_window


@dataclass(frozen=True)
class LivePreflight:
    valid: bool
    checks: dict[str, bool]
    errors: tuple[str, ...]
    window: X11Window | None
    proof: dict[str, Any] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checks": self.checks,
            "errors": list(self.errors),
            "window": (
                {
                    "display": self.window.display,
                    "window_id": self.window.window_id,
                    "pid": self.window.pid,
                    "title": self.window.title,
                    "width": self.window.width,
                    "height": self.window.height,
                }
                if self.window else None
            ),
            "proof": self.proof,
        }


def run_live_preflight(
    command: AvorionCommandClient,
    *,
    client_pid: int,
    display: str,
) -> LivePreflight:
    checks = {
        "client_process_alive": False,
        "server_fifo": False,
        "exact_window": False,
        "mod_control_plane": False,
        "player_craft": False,
    }
    errors: list[str] = []
    window: X11Window | None = None
    proof: dict[str, Any] | None = None

    try:
        os.kill(client_pid, 0)
        checks["client_process_alive"] = True
    except (OSError, ValueError) as exc:
        errors.append(f"client process is unavailable: {exc}")

    try:
        mode = command.paths.fifo.stat().st_mode
        checks["server_fifo"] = stat.S_ISFIFO(mode)
        if not checks["server_fifo"]:
            errors.append(
                f"server command path is not a FIFO: {command.paths.fifo}")
    except OSError as exc:
        errors.append(f"server command FIFO is unavailable: {exc}")

    if checks["client_process_alive"]:
        try:
            window = discover_avorion_window(client_pid, display=display)
            checks["exact_window"] = (
                window.width == 1280 and window.height == 720)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"exact Avorion window check failed: {exc}")

    if checks["server_fifo"]:
        try:
            proof = command.request("proof")
            checks["mod_control_plane"] = proof.get("ok") is True
            state = proof.get("state") or {}
            checks["player_craft"] = bool(
                state.get("player_id") and state.get("craft_id"))
            if not checks["player_craft"]:
                errors.append("control proof has no assigned player craft")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Omnispace mod control-plane check failed: {exc}")

    return LivePreflight(
        valid=all(checks.values()),
        checks=checks,
        errors=tuple(errors),
        window=window,
        proof=proof,
    )
