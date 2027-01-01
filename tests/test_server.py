"""Disposable server transport tests. No installed game, namespace or network needed."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from avorion_eval import server

OBSERVE = {"cmd": "observe", "sector": [-302, -333], "who": "TestPilot"}


class FakeProcess:
    """Simulate only the two console commands and the JSON file exchange."""

    def __init__(self, args, **kwargs):
        self.args = args
        self.options = kwargs
        self.data = Path(args[args.index("--bind") + 1])
        self.base = self.data.parent
        self.stdin = self
        self.closed = self.ignored_stop = self.killed = self.terminated = False
        self.returncode = None
        self.lines = []
        self.requests = []
        self.responses = []
        kwargs["stdout"].write(b"Private diagnostic text\nServer startup complete\n")

    def write(self, line):
        self.lines.append(line.decode("ascii").rstrip("\n"))
        if self.lines[-1] == "/stop":
            if not self.ignored_stop:
                self.returncode = 0
            return
        command, src, dst = self.lines[-1].split()
        if command != "/world":
            raise AssertionError("Unexpected console command")
        source, destination = (self.data / Path(p).relative_to("/eval") for p in (src, dst))
        self.requests.append(json.loads(source.read_text(encoding="utf-8")))
        response = self.responses.pop(0) if self.responses else {"ok": True}
        if callable(response):
            response(destination)
        elif response is not None:
            destination.write_text(json.dumps(response), encoding="utf-8")

    def flush(self):
        pass

    def close(self):
        self.closed = True

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        if self.returncode is None:
            raise subprocess.TimeoutExpired("private diagnostic text", timeout)
        return self.returncode

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True
        self.returncode = -9


@unittest.skipUnless(sys.platform == "linux", "Linux-only dedicated server transport")
class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.game = root / "Private Game Directory"
        self.src = root / "Private Galaxy Directory"
        self.scratch = root / ("Long scratch directory " * 8)
        for directory in (
            self.src,
            self.scratch,
            self.game / "bin",
            self.game / "data/scripts/lib",
            self.game / "data/scripts/commands",
            self.src / "sectors",
            self.src / "shipeval",
        ):
            directory.mkdir(parents=True)
        (self.game / "bin/AvorionServer").touch(mode=0o700)
        (self.game / "data/scripts/lib/shiputility.lua").write_bytes(b"vanilla")
        (self.src / "server.ini").write_bytes(b"config")
        (self.src / "modconfig.lua").write_bytes(b"operator-config")
        (self.src / "serverlog-1.txt").write_bytes(b"archive")
        (self.src / "shipeval/1.out.json").write_bytes(b"stale")
        (self.src / "sectors/sample").write_bytes(b"original")
        self.processes = []

        def spawn(*args, **kwargs):
            proc = FakeProcess(*args, **kwargs)
            self.processes.append(proc)
            return proc

        for context in (
            patch.dict(os.environ, TMPDIR=str(self.scratch), PRIVATE_VALUE="must-not-leak"),
            patch.object(server.subprocess, "Popen", side_effect=spawn),
            patch.object(server.shutil, "which", side_effect=lambda name, **_: "/usr/bin/" + name),
            patch.object(server.time, "sleep"),
        ):
            self.addCleanup(context.stop)
            context.start()
        self.instance = server.IsolatedServer(self.game, self.src)

    def test_private_clone_and_overlays_no_host_home_or_environment(self):
        with self.instance as instance:
            proc = self.processes[-1]
            args = proc.args
            self.assertIn("--unshare-net", args)
            self.assertIn("--unshare-pid", args)
            self.assertIn("--die-with-parent", args)
            self.assertIn("--clearenv", args)
            self.assertEqual(proc.options["env"], {"PATH": "/usr/bin:/bin"})
            self.assertTrue(proc.options["close_fds"])
            self.assertNotIn("must-not-leak", repr(args))
            self.assertNotIn(str(self.src), args)
            readonly = {args[i + 2]: args[i + 1] for i, key in enumerate(args) if key == "--ro-bind"}
            self.assertNotIn("/", readonly)
            self.assertNotIn(str(Path.home()), readonly)
            self.assertEqual(readonly["/game"], str(self.game))
            self.assertEqual(
                Path(readonly["/etc/passwd"]).read_text(),
                f"runner:x:{os.getuid()}:{os.getgid()}:runner:/tmp/runner:/bin/false\n",
            )
            if Path("/usr/libexec/coreutils").is_dir():
                self.assertEqual(readonly["/usr/libexec/coreutils"], "/usr/libexec/coreutils")
            for part, filename in server._SCRIPTS.items():
                dest = f"/game/data/scripts/{part}"
                self.assertEqual(Path(readonly[dest]), proc.base / part)
                self.assertTrue((proc.base / part / filename).is_file())
                self.assertEqual(
                    Path(readonly[dest + "/" + filename]), server._BRIDGE / part / filename
                )
                self.assertFalse((self.game / "data/scripts" / part / filename).exists())
            self.assertEqual((proc.base / "lib/shiputility.lua").read_bytes(), b"vanilla")
            galaxy = proc.data / "galaxy"
            self.assertEqual((galaxy / "modconfig.lua").read_text(), server._NO_MODS)
            self.assertFalse((galaxy / "serverlog-1.txt").exists())
            self.assertEqual(list((galaxy / "shipeval").iterdir()), [])
            self.assertEqual((galaxy / "sectors/sample").read_bytes(), b"original")
            (galaxy / "sectors/sample").write_bytes(b"changed")
            self.assertTrue(instance.step(OBSERVE)["ok"])
            self.assertLess(len(proc.lines[0]), 200)
            self.assertNotIn(str(self.scratch), proc.lines[0])
            self.assertEqual(list((galaxy / "shipeval").iterdir()), [])
        self.assertEqual(proc.lines[-1], "/stop")
        self.assertTrue(proc.closed)
        self.assertFalse(proc.base.exists())
        self.assertEqual((self.src / "sectors/sample").read_bytes(), b"original")
        self.assertEqual((self.src / "modconfig.lua").read_bytes(), b"operator-config")
        self.assertEqual((self.src / "shipeval/1.out.json").read_bytes(), b"stale")

    def test_retry_only_explicit_unloaded_no_console_interpolation(self):
        with self.instance as instance:
            proc = self.processes[-1]
            reply = {"ok": True, "order_ok": False, "order_error": "target unavailable"}
            proc.responses = [{"loaded": False, "ok": False}, reply]
            order = dict(OBSERVE, cmd="order", action="mine", target="A\n/stop")
            self.assertEqual(instance.step(order), reply)
            self.assertEqual(proc.requests, [order, order])
            self.assertNotEqual(proc.lines[0], proc.lines[1])
            self.assertFalse(any("/stop" in line for line in proc.lines))
            proc.responses = [{"ok": False, "error": "rejected"}]
            self.assertFalse(instance.step(OBSERVE)["ok"])
            self.assertEqual(len(proc.requests), 3)

    def test_context_reuse_and_context_failure(self):
        with self.assertRaises(server.ServerError):
            self.instance.step(OBSERVE)
        with self.assertRaisesRegex(RuntimeError, "caller stopped"), self.instance as instance:
            proc = self.processes[-1]
            instance.step(OBSERVE)
            raise RuntimeError("caller stopped")
        self.assertEqual(proc.lines[-1], "/stop")
        self.assertFalse(proc.base.exists())
        with self.instance as instance:
            self.assertTrue(instance.step(OBSERVE)["ok"])
            self.assertNotEqual(self.processes[-1].base, proc.base)
        with self.assertRaises(server.ServerError):
            self.instance.step(OBSERVE)

    def test_invalid_or_player_orders_do_not_reach_console(self):
        with self.instance as instance:
            for bad in (
                dict(OBSERVE, cmd="scaffold"),
                dict(OBSERVE, cmd="diag"),
                dict(OBSERVE, player_index=1),
                dict(OBSERVE, untrusted=True),
                dict(OBSERVE, sector=[True, 0]),
                dict(OBSERVE, sector=[501, 0]),
                dict(OBSERVE, who="../unsafe"),
                dict(OBSERVE, owner="bad\nname"),
                dict(OBSERVE, cmd="order", action="unknown"),
                dict(OBSERVE, x=float("nan")),
            ):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    instance.step(bad)
            self.assertEqual(self.processes[-1].lines, [])
            self.assertTrue(instance.step(OBSERVE)["ok"])

    def test_special_files_and_template_links_are_refused(self):
        bad = self.src / "sectors/linked"
        for make in (
            lambda: bad.symlink_to(self.game),
            lambda: bad.hardlink_to(self.src / "server.ini"),
            lambda: os.mkfifo(bad),
        ):
            make()
            with self.assertRaises(server.ServerError), self.instance:
                self.fail("unexpected launch")
            bad.unlink()
        self.assertFalse(self.processes)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_no_unsandboxed_fallback_or_source_as_scratch(self):
        with (
            patch.object(server.shutil, "which", return_value=None),
            self.assertRaises(server.ServerError),
            self.instance,
        ):
            self.fail("unexpected launch")
        with (
            patch.dict(os.environ, TMPDIR=str(self.game)),
            self.assertRaises(server.ServerError),
            self.instance,
        ):
            self.fail("unexpected launch")
        self.assertFalse(self.processes)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_incomplete_reply_is_not_retried_as_an_order(self):
        with self.instance as instance:
            proc = self.processes[-1]
            proc.responses = [lambda out: out.write_text('{"ok":')]
            with (
                patch.object(server, "_REPLY_TIMEOUT", 0.003),
                self.assertRaisesRegex(server.ServerError, "will not be replayed"),
            ):
                instance.step(OBSERVE)
            with self.assertRaises(server.ServerError):
                instance.step(OBSERVE)
            self.assertEqual(len(proc.requests), 1)

    def test_loading_retry_limit_and_failed_shutdown_cleanup(self):
        with self.instance as instance:
            proc = self.processes[-1]
            proc.responses = [{"loaded": False}] * server._LOAD_ATTEMPTS
            proc.ignored_stop = True
            with self.assertRaisesRegex(server.ServerError, "did not load"):
                instance.step(OBSERVE)
            self.assertEqual(len(proc.requests), server._LOAD_ATTEMPTS)
        self.assertTrue(proc.terminated and proc.killed and proc.closed)
        self.assertFalse(proc.base.exists())

    def test_startup_failure_does_not_print_source_or_log(self):
        with (
            patch.object(server, "_START_TIMEOUT", 0),
            self.assertRaises(server.ServerError) as caught,
            self.instance,
        ):
            self.fail("unexpected launch")
        self.assertTrue(self.processes[-1].closed)
        self.assertNotIn("Private", str(caught.exception))
        with (
            patch.object(server.subprocess, "Popen", side_effect=OSError("private path")),
            self.assertRaises(server.ServerError) as caught,
            self.instance,
        ):
            self.fail("unexpected launch")
        self.assertNotIn("private path", str(caught.exception))
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_linked_reply_refused_without_touching_external_file(self):
        with self.instance as instance:
            proc = self.processes[-1]
            proc.responses = [lambda out: out.symlink_to(self.src / "server.ini")]
            with self.assertRaises(server.ServerError):
                instance.step(OBSERVE)
        self.assertEqual((self.src / "server.ini").read_bytes(), b"config")


if __name__ == "__main__":
    unittest.main()
