"""Run the licensed Linux dedicated server against a disposable galaxy.

Only the Bridge's typed NPC commands cross the console boundary. Agents must
run separately and receive observations through the evaluation harness.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

_BRIDGE = Path(__file__).resolve().with_name("bridge")
_SCRIPTS = {"commands": "world.lua", "lib": "spacecaptainjson.lua"}
_COMMANDS = {
    "spawn",
    "observe",
    "order",
    "commission",
    "despawn",
    "bait",
    "replenish",
    "fleet",
    "refit",
    "build",
}
_ACTIONS = {
    "mine",
    "salvage",
    "attack",
    "fly",
    "dock",
    "refine",
    "trade",
    "patrol",
    "flee",
    "follow",
    "idle",
}
_PATH = "/usr/bin:/bin"
_EXCHANGE = "/eval/galaxy/shipeval"
_NO_MODS = 'modLocation = ""\nforceEnabling = false\nmods = {}\nallowed = {}\n'
_START_TIMEOUT = 60
_REPLY_TIMEOUT = 25
_LOAD_ATTEMPTS = 12


class ServerError(RuntimeError):
    """A transport failure. Messages never include console output or host paths."""


def _require(ok, message):
    if not ok:
        raise ServerError(message)


def _copy_tree(source, dest, *, galaxy=False, override=None):
    """Build a private tree from regular files. Never copy or follow links."""
    dest.mkdir(mode=0o700)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK

    def copy(fd, target):
        for name in os.listdir(fd):
            top = target == dest
            if top and override and name == override:
                # A preinstalled Bridge file is unnecessary, even as a placeholder.
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            directory = stat.S_ISDIR(info.st_mode)
            _require(
                directory or (stat.S_ISREG(info.st_mode) and (not galaxy or info.st_nlink == 1)),
                "The source contains a link or special file.",
            )
            if (
                top
                and galaxy
                and (
                    name in ("modconfig.lua", "shipeval", "spacecaptain-bridge")
                    or name.startswith(("serverlog", "server-stats"))
                )
            ):
                continue
            if directory:
                child = os.open(name, flags | os.O_DIRECTORY, dir_fd=fd)
                try:
                    (target / name).mkdir(mode=0o700)
                    copy(child, target / name)
                finally:
                    os.close(child)
            else:
                with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as src:
                    current = os.fstat(src.fileno())
                    _require(os.path.samestat(current, info), "The source changed during copying.")
                    with (target / name).open("xb") as out:
                        shutil.copyfileobj(src, out)
                    final = os.fstat(src.fileno())
                    _require(
                        (current.st_mtime_ns, current.st_size) == (final.st_mtime_ns, final.st_size),
                        "The source changed during copying.",
                    )

    root = os.open(source, flags | os.O_DIRECTORY)
    try:
        copy(root, dest)
    finally:
        os.close(root)


def _prepare(game, template, base):
    data = base / "data"
    data.mkdir(mode=0o700)
    galaxy = data / "galaxy"
    _copy_tree(template, galaxy, galaxy=True)
    (galaxy / "modconfig.lua").write_text(_NO_MODS, encoding="utf-8")
    (galaxy / "shipeval").mkdir(mode=0o700)
    # A clean game lacks both destination files. Supply the mount points in
    # private copies, so bwrap never needs to create files in the game.
    for part, script in _SCRIPTS.items():
        original = game / "data/scripts" / part
        packaged = _BRIDGE / part / script
        _require(
            original.resolve() == original and packaged.is_file() and not packaged.is_symlink(),
            "Missing or linked Bridge script directory.",
        )
        _copy_tree(original, base / part, override=script)
        (base / part / script).touch(exist_ok=False)
    return data


def _sandbox(game, base):
    bwrap = shutil.which("bwrap", path=_PATH)
    stdbuf = shutil.which("stdbuf", path=_PATH)
    _require(bwrap and stdbuf, "Install Bubblewrap and GNU coreutils to run the server.")
    # Start with an empty filesystem. No host root, home, runtime sockets or
    # operator environment are mounted into the private server namespace.
    args = [
        bwrap,
        "--unshare-net",
        "--unshare-pid",
        "--unshare-ipc",
        "--unshare-uts",
        "--hostname",
        "avorion-eval",
        "--new-session",
        "--die-with-parent",
        "--cap-drop",
        "ALL",
        "--clearenv",
        "--setenv",
        "PATH",
        _PATH,
        "--setenv",
        "HOME",
        "/tmp/runner",
        "--setenv",
        "LANG",
        "C.UTF-8",
        "--setenv",
        "USER",
        "runner",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/tmp/runner",
    ]
    for system in (
        "/usr/bin",
        "/usr/lib",
        "/usr/lib64",
        "/usr/libexec/coreutils",
        "/bin",
        "/lib",
        "/lib64",
        "/etc/ld.so.cache",
    ):
        if Path(system).exists():
            args.extend(["--ro-bind", system, system])
    # The dedicated server calls getpwuid during startup. Provide one synthetic
    # entry for its process identity, keeping host names and home paths private.
    passwd = base / "passwd"
    passwd.write_text(
        f"runner:x:{os.getuid()}:{os.getgid()}:runner:/tmp/runner:/bin/false\n", encoding="ascii"
    )
    args.extend(["--ro-bind", str(passwd), "/etc/passwd"])
    args.extend(["--ro-bind", str(game), "/game", "--bind", str(base / "data"), "/eval"])
    for part, script in _SCRIPTS.items():
        dest = "/game/data/scripts/" + part
        args.extend(
            [
                "--ro-bind",
                str(base / part),
                dest,
                "--ro-bind",
                str(_BRIDGE / part / script),
                dest + "/" + script,
            ]
        )
    return args + [
        "--chdir",
        "/game",
        "--",
        stdbuf,
        "-oL",
        "-eL",
        "bin/AvorionServer",
        "--galaxy-name",
        "galaxy",
        "--datapath",
        "/eval",
        "--port",
        "27000",
        "--query-port",
        "27003",
        "--use-steam-networking",
        "0",
    ]


def _encode(order):
    if (
        not isinstance(order, dict)
        or not isinstance(order.get("cmd"), str)
        or order["cmd"] not in _COMMANDS
    ):
        raise ValueError("Unsupported Bridge command.")
    if "player_index" in order or "untrusted" in order:
        raise ValueError("Only isolated NPC commands are supported.")
    sector = order.get("sector")
    if not (
        isinstance(sector, (tuple, list))
        and len(sector) == 2
        and all(type(x) is int and -500 <= x <= 500 for x in sector)
    ):
        raise ValueError("Expected a pair of integer sector coordinates.")
    for field in ("who", "owner", "ship_name"):
        if field in order and not (
            isinstance(order[field], str) and re.fullmatch(r"[A-Za-z0-9_-]{1,20}", order[field])
        ):
            raise ValueError("Invalid ship name.")
    if order["cmd"] == "order" and (
        not isinstance(order.get("action"), str) or order["action"] not in _ACTIONS
    ):
        raise ValueError("Unsupported ship action.")
    try:
        return json.dumps(order, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
    except (TypeError, ValueError, RecursionError):
        raise ValueError("Invalid command JSON.") from None


class IsolatedServer:
    """One fresh Bubblewrap instance per context. Concurrent calls are refused."""

    def __init__(self, game: Path, template: Path):
        self._game = Path(game)
        self._template = Path(template)
        self._lock = threading.Lock()
        self._resources = None
        self._process = None
        self._index = 0
        self._failed = False

    def __enter__(self):
        _require(self._resources is None, "The server is already open.")
        try:
            with ExitStack() as stack:
                _require(sys.platform == "linux", "This transport requires Linux and Bubblewrap.")
                _require(
                    not self._template.is_symlink() and not self._game.is_symlink(),
                    "Linked game or galaxy directories are unsupported.",
                )
                game, template = self._game.resolve(strict=True), self._template.resolve(strict=True)
                server = game / "bin/AvorionServer"
                _require(
                    server.is_file() and server.resolve() == server and os.access(server, os.X_OK),
                    "Expected a Linux game installation with an executable dedicated server.",
                )
                _require(
                    (template / "server.ini").is_file()
                    and not game.is_relative_to(template)
                    and not template.is_relative_to(game),
                    "Use a separate stopped galaxy template containing server.ini.",
                )
                temporary = Path(os.environ.get("TMPDIR") or "/tmp").resolve(strict=True)
                _require(
                    not any(temporary.is_relative_to(path) for path in (game, template)),
                    "Choose a temporary directory outside the game and galaxy.",
                )
                base = Path(
                    stack.enter_context(tempfile.TemporaryDirectory(prefix="av-", dir=temporary))
                )
                data = _prepare(game, template, base)
                self._exchange = os.open(
                    data / "galaxy/shipeval", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                )
                stack.callback(os.close, self._exchange)
                log = base / "server.log"
                with log.open("xb") as output:
                    self._process = subprocess.Popen(
                        _sandbox(game, base),
                        cwd="/",
                        env={"PATH": _PATH},
                        close_fds=True,
                        stdin=subprocess.PIPE,
                        stdout=output,
                        stderr=subprocess.STDOUT,
                    )
                stack.callback(self._stop)
                self._ready(log)
                self._index = 0
                self._failed = False
                self._resources = stack.pop_all()
            return self
        except (OSError, subprocess.SubprocessError, ValueError):
            raise ServerError("Could not prepare or start the isolated server.") from None

    def __exit__(self, exc_type, exc, traceback):
        with self._lock:
            resources, self._resources = self._resources, None
            if resources is not None:
                try:
                    resources.close()
                except (OSError, subprocess.SubprocessError):
                    if exc_type is None:
                        raise ServerError(
                            "Could not shut down and discard the private server."
                        ) from None

    def _ready(self, log):
        deadline = time.monotonic() + _START_TIMEOUT
        tail = b""
        with log.open("rb") as stream:
            while time.monotonic() < deadline:
                _require(
                    self._process.poll() is None,
                    "The isolated server exited during startup. Check Bubblewrap and the game installation.",
                )
                tail += stream.read(65536)
                if b"Server startup complete" in tail:
                    return
                tail = tail[-64:]
                time.sleep(0.1)
        raise ServerError("The isolated server timed out during startup.")

    def _send(self, line):
        _require(self._process.poll() is None, "The isolated server stopped.")
        self._process.stdin.write(line.encode("ascii") + b"\n")
        self._process.stdin.flush()

    def _stop(self):
        proc = self._process
        try:
            if proc.poll() is None:
                try:
                    self._send("/stop")
                    proc.wait(timeout=25)
                except (OSError, ServerError, subprocess.TimeoutExpired):
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=8)
        finally:
            self._process = None
            proc.stdin.close()

    def _receive(self, filename):
        deadline = time.monotonic() + _REPLY_TIMEOUT
        while time.monotonic() < deadline:
            _require(self._process.poll() is None, "The server exited before replying.")
            try:
                fd = os.open(
                    filename, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=self._exchange
                )
            except FileNotFoundError:
                pass
            else:
                with os.fdopen(fd, "rb") as reply:
                    _require(stat.S_ISREG(os.fstat(fd).st_mode), "Unexpected reply file type.")
                    try:
                        obj = json.loads(reply.read().decode("utf-8"))
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        pass  # Lua creates the file before completing its write.
                    else:
                        _require(isinstance(obj, dict), "Malformed Bridge response.")
                        return obj
            time.sleep(0.025)
        raise ServerError("No complete Bridge reply. The order will not be replayed.")

    def _request(self, payload):
        self._index += 1
        src, dst = f"{self._index}.in.json", f"{self._index}.out.json"
        fd = os.open(
            src,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            mode=0o600,
            dir_fd=self._exchange,
        )
        with os.fdopen(fd, "wb") as file:
            file.write(payload)
        self._send(f"/world {_EXCHANGE}/{src} {_EXCHANGE}/{dst}")
        result = self._receive(dst)
        for filename in (src, dst):
            os.unlink(filename, dir_fd=self._exchange)
        return result

    def step(self, order: dict) -> dict:
        """Send one order. Only an explicit sector-loading response can retry."""
        payload = _encode(order)
        _require(self._lock.acquire(blocking=False), "A Bridge call is already running.")
        try:
            _require(
                self._resources is not None and not self._failed, "No healthy server context is open."
            )
            for index in range(_LOAD_ATTEMPTS):
                response = self._request(payload)
                if response.get("loaded") is not False:
                    return response
                if index + 1 < _LOAD_ATTEMPTS:
                    time.sleep(2.5)
            raise ServerError("The requested sector did not load.")
        except ServerError:
            self._failed = True
            raise
        except (OSError, ValueError, RecursionError):
            self._failed = True
            raise ServerError("The Bridge transport failed. The order will not be replayed.") from None
        finally:
            self._lock.release()
