"""Exact-window PNG capture and frame quality checks for the native driver.

The driver decodes the HUD nonce separately and joins it to both heartbeats,
the server record and the actual controlled craft before any model call.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import shutil
import subprocess
import time
from dataclasses import dataclass, asdict
from typing import Any, Callable


DEFAULT_DISPLAY = os.environ.get("AVORION_DISPLAY", ":99")

# Fiducial geometry mirrors omnispaceclientproof.lua:
#   left = resolution.x - 92, top = 8, 8x8 grid of 10px cells.
# `left` is width-relative so a 1920x1080 career decodes as well as the pinned
# 1280x720 conformance capture.
FIDUCIAL_RIGHT_INSET = int(os.environ.get("OMNISPACE_FIDUCIAL_INSET", "92"))
FIDUCIAL_TOP = int(os.environ.get("OMNISPACE_FIDUCIAL_TOP", "8"))
FIDUCIAL_CELL = int(os.environ.get("OMNISPACE_FIDUCIAL_CELL", "10"))


@dataclass
class Frame:
    path: pathlib.Path | None
    ok: bool
    reason: str = ""
    width: int = 0
    height: int = 0
    mean_luminance: float = 0.0
    bright_frac: float = 0.0   # fraction of pixels with max-channel > 40
    edge_content_frac: float = 0.0  # edge-band pixels with max-channel > 8
    bytes: int = 0
    display: str = DEFAULT_DISPLAY
    window_id: str = ""
    sha256: str = ""
    captured_at: float = 0.0
    # --- alignment evidence (empty when the Omnispace mod is not active) --- #
    fiducial_nonce: str = ""     # decoded out of THESE pixels
    fiducial_expected: str = ""  # what the mod was told to draw this turn
    fiducial_ok: bool = False
    fiducial_error: str = ""
    ui_state: str = ""           # from the client heartbeat, at capture time
    modal_detected: bool = False
    modal_uniform_frac: float = 0.0

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["path"] = str(self.path) if self.path else None
        return d


def capture(outdir: pathlib.Path | str, *, tag: str = "",
            display: str | None = None,
            window_id: str | None = None,
            expect_nonce: str = "",
            require_fiducial: bool | None = None,
            ui_state_probe: Callable[[], str] | None = None) -> Frame:
    """Grab the exact Avorion X11 window into ``outdir``.

    Root-desktop capture is deliberately unsupported: dialogs or another game
    client must not be accepted as the controlled craft's observation. The
    caller supplies ``window_id`` or sets ``AVORION_WINDOW_ID``.

    ``expect_nonce`` is this turn's 16-hex-character fiducial nonce. When it is
    supplied, the frame is usable only if that nonce
    decodes out of the captured pixels and ``ui_state_probe()`` — read
    immediately after the grab, so the join is tight — returns ``"gameplay"``.
    """
    outdir = pathlib.Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    disp = display or DEFAULT_DISPLAY
    if window_id:
        win, discovery_error = window_id, ""
    else:
        win, discovery_error = os.environ.get("AVORION_WINDOW_ID", ""), ""
    if not win or any(c not in "0123456789abcdefABCDEFxX" for c in win):
        return Frame(
            path=None, ok=False,
            reason=discovery_error or (
                "invalid exact Avorion window id (AVORION_WINDOW_ID)"),
            display=disp, window_id=win, captured_at=time.time())
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"frame-{stamp}"
    if tag:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in tag)[:40]
        name += f"-{safe}"
    path = outdir / f"{name}.png"

    env = dict(os.environ)
    env["DISPLAY"] = disp

    if require_fiducial is None:
        require_fiducial = bool(expect_nonce)
    gate = dict(
        expect_nonce=expect_nonce,
        require_fiducial=bool(require_fiducial),
        ui_state_probe=ui_state_probe,
    )

    err = ""
    # Prefer ImageMagick import (clean PNG), then xwd+ffmpeg. scrot's portable
    # modes select the root or active window and therefore are not admissible.
    try:
        if shutil.which("import"):
            r = subprocess.run(
                ["import", "-window", win, str(path)],
                env=env, capture_output=True, timeout=15,
            )
            if r.returncode != 0 or not path.exists():
                err = (r.stderr or b"").decode()[:200]
                path.unlink(missing_ok=True)
            else:
                return _quality(path, disp, win, **gate)
        if shutil.which("xwd") and shutil.which("ffmpeg"):
            # xwd to stdout -> ffmpeg png
            p1 = subprocess.Popen(
                ["xwd", "-id", win, "-display", disp],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            p2 = subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error",
                 "-f", "image2pipe", "-vcodec", "xwd", "-i", "-",
                 str(path)],
                stdin=p1.stdout, capture_output=True, timeout=20,
            )
            if p1.stdout:
                p1.stdout.close()
            p1.wait(timeout=5)
            if p2.returncode == 0 and path.exists() and path.stat().st_size > 0:
                return _quality(path, disp, win, **gate)
            err = (p2.stderr or b"").decode()[:200] or "xwd|ffmpeg failed"
            path.unlink(missing_ok=True)
        else:
            err = err or "no exact-window capture tool (import/xwd+ffmpeg)"
    except Exception as exc:  # noqa: BLE001
        err = f"capture error: {exc}"
        path.unlink(missing_ok=True)

    return Frame(path=None, ok=False, reason=err or "capture failed",
                 display=disp, window_id=win, captured_at=time.time())


def decode_fiducial(path: pathlib.Path | str, *, width: int = 0) -> tuple[str, str]:
    """Decode the client HUD nonce block. Returns ``(nonce, error)``.

    Geometry follows ``omnispaceclientproof.lua`` and is width-relative, so a
    1920x1080 career decodes with the same code as the 1280x720 conformance
    capture. A low-contrast crop raises rather than guessing — that is the
    fiducial's whole point.
    """
    from omnispace_runner.fiducial import decode_image
    try:
        if not width:
            from PIL import Image
            with Image.open(path) as probe:
                width = probe.size[0]
        left = int(width) - FIDUCIAL_RIGHT_INSET
        if left < 0:
            return "", "frame is narrower than the fiducial inset"
        return decode_image(
            path, left=left, top=FIDUCIAL_TOP,
            cell_width=FIDUCIAL_CELL, cell_height=FIDUCIAL_CELL), ""
    except Exception as exc:  # noqa: BLE001 — an undecodable frame is data
        return "", f"fiducial decode failed: {exc}"


def _modal_signature(im, w: int, h: int, step: int) -> tuple[bool, float]:
    """Cheap interim detector for a centred, flat, lit panel over the HUD.

    Avorion draws its DLC / tutorial / "we detected a crash" modals *inside*
    the GL canvas, so they have no X window to find and they pass every
    luminance threshold — the archived false positive that made this whole
    gate untrustworthy. A dialog is a big axis-aligned rectangle of nearly one
    colour; a sector view is not.

    Honest limits: this is a heuristic, not a proof. A ship parked nose-first
    against a flat lit station hull could trip it (the frame is then dropped,
    which is the safe direction), and a translucent modal over a busy scene can
    slip past. The fiducial + ui_state check above is the real gate; this is
    what an install without the mod gets.
    """
    import statistics
    x0, x1 = int(w * 0.25), int(w * 0.75)
    y0, y1 = int(h * 0.30), int(h * 0.70)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return False, 0.0
    centre = [
        sum(im.getpixel((x, y))) / 3.0
        for y in range(y0, y1, step)
        for x in range(x0, x1, step)
    ]
    if len(centre) < 16:
        return False, 0.0
    median = statistics.median(centre)
    spread = statistics.pstdev(centre)
    uniform = sum(1 for v in centre if abs(v - median) <= 8.0) / len(centre)
    # A lit flat slab: uniform, low-variance, and not simply black space.
    modal = uniform >= 0.75 and spread <= 12.0 and median >= 20.0
    return modal, round(uniform, 4)


def _quality(path: pathlib.Path, display: str, window_id: str = "", *,
             expect_nonce: str = "", require_fiducial: bool = False,
             ui_state_probe: Callable[[], str] | None = None) -> Frame:
    """Decide whether a captured frame is a usable view of the played craft.

    Order of authority (see the module docstring): fiducial nonce + client
    ``ui_state`` first, then the modal detector, then the historical luminance
    / edge-band floor. The luminance test alone was never sufficient — it
    accepted a DLC modal covering the whole screen — so it may now only *veto*,
    never certify.
    """
    try:
        from PIL import Image
        import statistics
        im = Image.open(path).convert("RGB")
        w, h = im.size
        # subsample for speed
        step = max(1, min(w, h) // 128)
        # Pillow 10 (the system runtime) exposes getdata; newer versions also
        # provide get_flattened_data. Both yield the flattened pixel sequence.
        flatten = getattr(im, "get_flattened_data", None)
        pixels = list(flatten() if flatten is not None else im.getdata())
        sample = pixels[::step] if step > 1 else pixels
        if not sample:
            return Frame(path=path, ok=False, reason="empty image",
                         width=w, height=h, bytes=path.stat().st_size,
                         display=display, window_id=window_id,
                         captured_at=time.time())
        lums = [(r + g + b) / 3.0 for r, g, b in sample]
        bright = sum(1 for r, g, b in sample if max(r, g, b) > 40) / len(sample)
        mean_l = float(statistics.fmean(lums))
        edge_band = max(1, min(w, h) // 20)
        edge_sample = [
            im.getpixel((x, y))
            for y in range(0, h, step)
            for x in range(0, w, step)
            if (x < edge_band or x >= w - edge_band
                or y < edge_band or y >= h - edge_band)
        ]
        edge_content = (
            sum(1 for r, g, b in edge_sample if max(r, g, b) > 8)
            / len(edge_sample)
        ) if edge_sample else 0.0
        nbytes = path.stat().st_size
        luminance_ok = (
            mean_l >= 12.0
            and bright >= 0.02
            and edge_content >= 0.01
            and nbytes >= 20_000
        )
        modal, uniform_frac = _modal_signature(im, w, h, step)

        # The client's own report of what it is showing, read right after the
        # grab so the join is temporally tight.
        ui_state = ""
        if ui_state_probe is not None:
            try:
                ui_state = str(ui_state_probe() or "")
            except Exception:  # noqa: BLE001 — an unreachable client is data
                ui_state = ""

        nonce, fiducial_error = ("", "")
        if require_fiducial or expect_nonce:
            nonce, fiducial_error = decode_fiducial(path, width=w)
        fiducial_ok = bool(
            nonce and expect_nonce and nonce.lower() == expect_nonce.lower())

        # Treat a modal signature as a fallback only. A fresh fiducial decoded
        # from this exact frame plus a gameplay heartbeat is stronger evidence
        # than a dark planet or HUD area that resembles a flat panel.
        verified_gameplay = fiducial_ok and ui_state == "gameplay"
        reasons: list[str] = []
        if modal and not verified_gameplay:
            reasons.append(
                f"modal (centred flat panel, uniform_frac={uniform_frac:.2f})")
        if not luminance_ok:
            reasons.append(
                f"low-content frame mean_lum={mean_l:.1f} "
                f"bright_frac={bright:.3f} "
                f"edge_content_frac={edge_content:.3f} bytes={nbytes} "
                f"(client loading, dialog-only, wrong display, or empty "
                f"sector view)")
        if require_fiducial:
            if not expect_nonce:
                reasons.append(
                    "fiducial required but no nonce was issued for this turn")
            elif not fiducial_ok:
                reasons.append(
                    "fiducial nonce did not decode from these pixels"
                    + (f" ({fiducial_error})" if fiducial_error
                       else f" (decoded {nonce!r}, expected {expect_nonce!r})"))
            if ui_state != "gameplay":
                reasons.append(
                    f"client ui_state={ui_state or 'unknown'!r}, not gameplay")

        ok = not reasons
        # "modal" leads the reason string for that class so it stays greppable.
        reason = "; ".join(reasons)
        return Frame(
            path=path, ok=ok, reason=reason, width=w, height=h,
            mean_luminance=round(mean_l, 2), bright_frac=round(bright, 4),
            edge_content_frac=round(edge_content, 4),
            bytes=nbytes, display=display, captured_at=time.time(),
            window_id=window_id,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            fiducial_nonce=nonce,
            fiducial_expected=expect_nonce,
            fiducial_ok=fiducial_ok,
            fiducial_error=fiducial_error,
            ui_state=ui_state,
            modal_detected=modal,
            modal_uniform_frac=uniform_frac,
        )
    except Exception as exc:  # noqa: BLE001
        return Frame(path=path, ok=False, reason=f"quality check failed: {exc}",
                     bytes=path.stat().st_size if path.exists() else 0,
                     display=display, window_id=window_id,
                     captured_at=time.time())
