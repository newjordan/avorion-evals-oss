"""Exact-window X11 discovery, capture, and bounded input injection."""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import pathlib
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from typing import Callable

from omnispace_runner.vision import Frame, capture

from .types import EventKind, InputEvent, InputProgram


@dataclass(frozen=True)
class X11Window:
    display: str
    window_id: str
    pid: int
    title: str
    width: int
    height: int


def _run_xdotool(arguments: list[str], *, display: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["DISPLAY"] = display
    binary = os.environ.get("AVORION_XDOTOOL") or shutil.which("xdotool")
    if not binary:
        raise RuntimeError("xdotool is unavailable")
    return subprocess.run(
        [binary, *arguments],
        env=env, capture_output=True, text=True, timeout=10)


def discover_avorion_window(pid: int, *, display: str = ":99") -> X11Window:
    """Resolve exactly one visible Avorion window owned by ``pid``."""
    result = _run_xdotool(
        ["search", "--all", "--onlyvisible", "--pid", str(pid), "--name", "Avorion"],
        display=display)
    candidates = [line.strip() for line in result.stdout.splitlines()
                  if line.strip().isdigit()]
    if result.returncode != 0 or len(candidates) != 1:
        raise RuntimeError(
            f"expected one visible Avorion window for pid {pid}, "
            f"found {len(candidates)}")
    window_id = candidates[0]
    name = _run_xdotool(["getwindowname", window_id], display=display)
    owner = _run_xdotool(["getwindowpid", window_id], display=display)
    if owner.stdout.strip() != str(pid) or "avorion" not in name.stdout.casefold():
        raise RuntimeError("window identity changed during discovery")
    geometry = _run_xdotool(
        ["getwindowgeometry", "--shell", window_id], display=display)
    fields = dict(re.findall(r"^([A-Z]+)=(.*)$", geometry.stdout, re.MULTILINE))
    width = int(fields.get("WIDTH", "0"))
    height = int(fields.get("HEIGHT", "0"))
    if (width, height) != (1280, 720):
        raise RuntimeError(
            f"Avorion window must be 1280x720, found {width}x{height}")
    return X11Window(
        display=display,
        window_id=window_id,
        pid=pid,
        title=name.stdout.strip(),
        width=width,
        height=height,
    )


def capture_exact_window(window: X11Window, outdir: pathlib.Path | str,
                         *, tag: str = "") -> Frame:
    return capture(
        outdir, tag=tag, display=window.display,
        window_id=window.window_id)


class _XTest:
    _KEYSYMS = {
        "SPACE": "space",
        "SHIFT": "Shift_L",
        "CTRL": "Control_L",
        "ALT": "Alt_L",
        "ESC": "Escape",
        "ENTER": "Return",
        "TAB": "Tab",
    }
    _BUTTONS = {"left": 1, "middle": 2, "right": 3}

    def __init__(self, display: str) -> None:
        x11_name = ctypes.util.find_library("X11")
        xtst_name = ctypes.util.find_library("Xtst")
        if not x11_name or not xtst_name:
            raise RuntimeError("libX11/libXtst not available")
        self.x11 = ctypes.CDLL(x11_name)
        self.xtst = ctypes.CDLL(xtst_name)
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.x11.XDefaultRootWindow.restype = ctypes.c_ulong
        self.x11.XTranslateCoordinates.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
        ]
        self.x11.XTranslateCoordinates.restype = ctypes.c_int
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.xtst.XTestFakeKeyEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeRelativeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_ulong]
        self.handle = self.x11.XOpenDisplay(display.encode())
        if not self.handle:
            raise RuntimeError(f"cannot open X display {display}")

    def close(self) -> None:
        if self.handle:
            self.x11.XCloseDisplay(self.handle)
            self.handle = None

    def flush(self) -> None:
        self.x11.XFlush(self.handle)

    def key(self, key: str, down: bool) -> int:
        name = self._KEYSYMS.get(key, key.lower())
        keysym = self.x11.XStringToKeysym(name.encode())
        keycode = int(self.x11.XKeysymToKeycode(self.handle, keysym))
        if not keycode:
            raise RuntimeError(f"X11 has no keycode for {key}")
        if not self.xtst.XTestFakeKeyEvent(self.handle, keycode, int(down), 0):
            raise RuntimeError("XTestFakeKeyEvent failed")
        self.flush()
        return keycode

    def relative(self, dx: int, dy: int) -> None:
        if not self.xtst.XTestFakeRelativeMotionEvent(
                self.handle, dx, dy, 0):
            raise RuntimeError("XTestFakeRelativeMotionEvent failed")
        self.flush()

    def absolute(self, window_id: str, x: float, y: float,
                 width: int, height: int) -> tuple[int, int]:
        """Move to normalized coordinates inside one exact X11 window."""
        source = int(window_id, 0)
        root = int(self.x11.XDefaultRootWindow(self.handle))
        root_x = ctypes.c_int()
        root_y = ctypes.c_int()
        child = ctypes.c_ulong()
        translated = self.x11.XTranslateCoordinates(
            self.handle,
            source,
            root,
            0,
            0,
            ctypes.byref(root_x),
            ctypes.byref(root_y),
            ctypes.byref(child),
        )
        if not translated:
            raise RuntimeError(
                f"cannot translate exact window {window_id} to root coordinates")
        pixel_x = min(width - 1, max(0, round(x * (width - 1))))
        pixel_y = min(height - 1, max(0, round(y * (height - 1))))
        target_x = root_x.value + pixel_x
        target_y = root_y.value + pixel_y
        if not self.xtst.XTestFakeMotionEvent(
                self.handle, -1, target_x, target_y, 0):
            raise RuntimeError("XTestFakeMotionEvent failed")
        self.flush()
        return target_x, target_y

    def button(self, button: str, down: bool) -> int:
        number = self._BUTTONS[button]
        if not self.xtst.XTestFakeButtonEvent(
                self.handle, number, int(down), 0):
            raise RuntimeError("XTestFakeButtonEvent failed")
        self.flush()
        return number

    def wheel(self, delta: int) -> None:
        number = 4 if delta > 0 else 5
        for _ in range(abs(delta)):
            self.xtst.XTestFakeButtonEvent(self.handle, number, 1, 0)
            self.xtst.XTestFakeButtonEvent(self.handle, number, 0, 0)
        self.flush()


@dataclass(frozen=True)
class InjectionResult:
    sequence: int
    event: InputEvent
    injected: bool
    mechanism: str
    error: str | None = None


class X11InputInjector:
    """Inject into one pinned window; XTest primary, xdotool fallback."""

    def __init__(self, window: X11Window, *, allow_xdotool_fallback: bool = True,
                 clock: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[float], None] = time.sleep) -> None:
        self.window = window
        self.allow_xdotool_fallback = allow_xdotool_fallback
        self.clock = clock
        self.sleeper = sleeper
        self._pressed_keys: set[str] = set()
        self._pressed_buttons: set[str] = set()
        try:
            self._xtest: _XTest | None = _XTest(window.display)
        except RuntimeError:
            if not allow_xdotool_fallback:
                raise
            self._xtest = None

    def _focus(self) -> None:
        result = _run_xdotool(
            ["windowfocus", "--sync", self.window.window_id],
            display=self.window.display)
        if result.returncode != 0:
            raise RuntimeError(f"cannot focus exact Avorion window: {result.stderr}")

    def _xdotool_event(self, event: InputEvent) -> None:
        key = event.key
        if event.kind == EventKind.KEY_DOWN:
            args = ["keydown", "--window", self.window.window_id, str(key)]
        elif event.kind == EventKind.KEY_UP:
            args = ["keyup", "--window", self.window.window_id, str(key)]
        elif event.kind == EventKind.MOUSE_MOVE_RELATIVE:
            args = ["mousemove_relative", "--", str(event.dx), str(event.dy)]
        elif event.kind == EventKind.POINTER_MOVE_ABSOLUTE:
            args = [
                "mousemove", "--window", self.window.window_id,
                str(round(float(event.x) * (self.window.width - 1))),
                str(round(float(event.y) * (self.window.height - 1))),
            ]
        elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
            number = _XTest._BUTTONS[str(event.button)]
            verb = "mousedown" if event.kind == EventKind.BUTTON_DOWN else "mouseup"
            args = [verb, str(number)]
        elif event.kind == EventKind.WHEEL:
            number = "4" if int(event.delta) > 0 else "5"
            args = ["click", "--repeat", str(abs(int(event.delta))), number]
        else:
            return
        result = _run_xdotool(args, display=self.window.display)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "xdotool injection failed")

    def _inject(self, event: InputEvent) -> str:
        if event.kind == EventKind.WAIT:
            return "no_op"
        if self._xtest is not None:
            if event.kind in (EventKind.KEY_DOWN, EventKind.KEY_UP):
                down = event.kind == EventKind.KEY_DOWN
                self._xtest.key(str(event.key), down)
                (self._pressed_keys.add if down else self._pressed_keys.discard)(
                    str(event.key))
            elif event.kind == EventKind.MOUSE_MOVE_RELATIVE:
                self._xtest.relative(int(event.dx), int(event.dy))
            elif event.kind == EventKind.POINTER_MOVE_ABSOLUTE:
                self._xtest.absolute(
                    self.window.window_id,
                    float(event.x),
                    float(event.y),
                    self.window.width,
                    self.window.height,
                )
            elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
                down = event.kind == EventKind.BUTTON_DOWN
                self._xtest.button(str(event.button), down)
                (self._pressed_buttons.add
                 if down else self._pressed_buttons.discard)(str(event.button))
            elif event.kind == EventKind.WHEEL:
                self._xtest.wheel(int(event.delta))
            return "xtest"
        if not self.allow_xdotool_fallback:
            raise RuntimeError("XTest unavailable and fallback disabled")
        self._xdotool_event(event)
        if event.kind in (EventKind.KEY_DOWN, EventKind.KEY_UP):
            down = event.kind == EventKind.KEY_DOWN
            (self._pressed_keys.add if down else self._pressed_keys.discard)(
                str(event.key))
        elif event.kind in (EventKind.BUTTON_DOWN, EventKind.BUTTON_UP):
            down = event.kind == EventKind.BUTTON_DOWN
            (self._pressed_buttons.add
             if down else self._pressed_buttons.discard)(str(event.button))
        return "xdotool"

    def prepare(self) -> None:
        if discover_avorion_window(self.window.pid, display=self.window.display).window_id != self.window.window_id:
            raise RuntimeError("Avorion window changed before dispatch")
        self._focus()
        self._prepared = True

    def execute(self, program: InputProgram) -> tuple[InjectionResult, ...]:
        if not getattr(self, "_prepared", False):
            self.prepare()
        self._prepared = False
        started = self.clock()
        results: list[InjectionResult] = []
        try:
            for sequence, event in enumerate(program.events):
                remaining = started + event.at_ms / 1000.0 - self.clock()
                if remaining > 0:
                    self.sleeper(remaining)
                try:
                    mechanism = self._inject(event)
                    results.append(InjectionResult(
                        sequence, event, True, mechanism))
                except Exception as exc:  # noqa: BLE001
                    results.append(InjectionResult(
                        sequence, event, False, "none", str(exc)))
            boundary = started + 2.0
            remaining = boundary - self.clock()
            if remaining > 0:
                self.sleeper(remaining)
            return tuple(results)
        finally:
            self.release_all()

    def release_all(self) -> None:
        for key in tuple(self._pressed_keys):
            try:
                if self._xtest is not None:
                    self._xtest.key(key, False)
                else:
                    self._xdotool_event(InputEvent(
                        at_ms=0, kind=EventKind.KEY_UP, key=key))
            finally:
                self._pressed_keys.discard(key)
        for button in tuple(self._pressed_buttons):
            try:
                if self._xtest is not None:
                    self._xtest.button(button, False)
                else:
                    self._xdotool_event(InputEvent(
                        at_ms=0, kind=EventKind.BUTTON_UP, button=button))
            finally:
                self._pressed_buttons.discard(button)

    def close(self) -> None:
        self.release_all()
        if self._xtest is not None:
            self._xtest.close()
