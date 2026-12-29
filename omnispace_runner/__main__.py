"""Native visual conformance commands for dedicated Linux test galaxies."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import json
import math
from pathlib import Path
import sys
import time

from avorion_eval.adapters import chat_client
from .avorion import AvorionCommandClient, AvorionNativeVisualDriver, CommandPaths
from .backends import DeterministicFakeBackend, NativeVisualBackend
from .flight import audit_flight
from .ids import uuid7
from .isolation import clone_snapshot, read_manifest, seal_snapshot, verify_snapshot
from .journal import verify_journal
from .modkit import configure_local_mod, install_local_mod, mod_tree_hash
from .preflight import run_live_preflight
from .runner import EpisodeRunner, ModelResponse
from .types import EpisodeSpec, ProtocolId, semantic_hash
from .x11 import X11InputInjector

MOD = Path(__file__).resolve().parent / "mod"
OBJECTIVE = ("Move the craft at least one metre with a movement key, adjust aim using "
             "relative mouse movement, and fire with the left mouse button. Survive "
             "the two-second flight window.")
INSTRUCTIONS = """Respond only with one JSON object containing the supplied episode_id,
observation_id, your own nonempty action_id, optional memory string and events array.
Use 1-16 ordered input events, each with integer at_ms in [0,1999], spaced at least
50 ms apart. Use kind key_down or key_up with key W, A, S or D, mouse_move_relative
with integer dx and dy in [-512,512], button_down or button_up with button left,
or wait. Release every held key and button. No prose or Markdown."""


def scripted(request):
    return {"episode_id": request.episode_id, "observation_id": request.observation_id,
            "action_id": uuid7(), "events": [
                {"at_ms": 0, "kind": "key_down", "key": "W"},
                {"at_ms": 600, "kind": "key_up", "key": "W"},
                {"at_ms": 700, "kind": "mouse_move_relative", "dx": 35, "dy": -12},
                {"at_ms": 900, "kind": "button_down", "button": "left"},
                {"at_ms": 1500, "kind": "button_up", "button": "left"}]}


def visual_agent(args):
    chat = chat_client(args.base_url, args.model, args.timeout, 800)

    def decide(request):
        pixels = Path(request.frame_artifact_path).read_bytes()
        if hashlib.sha256(pixels).hexdigest() != request.frame_sha256:
            raise ValueError("frame changed since observation")
        task = {"episode_id": request.episode_id, "observation_id": request.observation_id,
                "objective": request.task_objective}
        output = chat(INSTRUCTIONS, task, pixels)
        return ModelResponse(output=output, provenance={
            "provider": "chat_completions", "model": args.model,
            "system_prompt": INSTRUCTIONS, "task": task, "frame_sha256": request.frame_sha256,
            "temperature": 0, "max_tokens": 800, "identity_verified": False})

    return decide


def parser():
    p = argparse.ArgumentParser(prog="avorion-native", description=__doc__)
    sub = p.add_subparsers(dest="op", required=True)
    sub.add_parser("fake-trace", help="run the synthetic transport control").add_argument(
        "--out", required=True, type=Path)
    sub.add_parser("verify-journal", help="check the hash chain only").add_argument("path", type=Path)
    sub.add_parser("audit-flight", help="recheck native frames, input and effects").add_argument(
        "run", type=Path)
    sub.add_parser("mod-path", help="locate the bundled Lua mod")
    sub.add_parser("install-mod", help="install the client copy").add_argument(
        "--user-mods-dir", required=True, type=Path)
    sub.add_parser("configure-mod", help="configure a stopped test galaxy").add_argument(
        "--galaxy-dir", required=True, type=Path)
    seal = sub.add_parser("seal", help="seal a stopped dedicated galaxy")
    seal.add_argument("galaxy", type=Path)
    seal.add_argument("--seed", type=int, required=True)
    clone = sub.add_parser("clone", help="make a verified fresh copy of a sealed galaxy")
    clone.add_argument("snapshot", type=Path)
    clone.add_argument("destination", type=Path)
    bootstrap = sub.add_parser("bootstrap", help="assign an evaluation craft in a dedicated galaxy")
    pre = sub.add_parser("preflight", help="read server proof and window identity")
    fly = sub.add_parser("fly", help="run one native flight decision in a dedicated test display")
    for cmd in (pre, bootstrap, fly):
        cmd.add_argument("--fifo", required=True, type=Path)
        cmd.add_argument("--server-log", required=True, type=Path)
        cmd.add_argument("--player-index", type=int, required=True)
        if cmd is not bootstrap:
            cmd.add_argument("--display", required=True)
            cmd.add_argument("--client-pid", required=True, type=int)
    fly.add_argument("--out", required=True, type=Path)
    fly.add_argument("--snapshot", required=True, type=Path, help="sealed stopped source")
    fly.add_argument("--expected-state", required=True, help="initial state fingerprint")
    agent = fly.add_mutually_exclusive_group(required=True)
    agent.add_argument("--scripted", action="store_true")
    agent.add_argument("--model")
    fly.add_argument("--base-url")
    fly.add_argument("--timeout", type=float, default=120)
    return p


@contextmanager
def lock(fifo):
    if not fifo.is_fifo():
        raise ValueError("server console must be a named pipe")
    with fifo.with_name(fifo.name + ".avorion-evals.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def live(args):
    client = AvorionCommandClient(
        CommandPaths(args.fifo, args.fifo.parent, args.server_log),
        player_index=args.player_index)
    if args.op == "bootstrap":
        deadline = time.monotonic() + 30
        while True:
            try:
                client.request("bootstrap")
                break
            except RuntimeError as exc:
                if "bootstrap sector loading" not in str(exc) or time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)
        return {"activated": client.request("activate")["ok"]}, 0

    if args.client_pid < 1:
        raise ValueError("client PID must be positive")
    check = run_live_preflight(client, client_pid=args.client_pid, display=args.display)
    initial = semantic_hash(check.proof["state"]) if check.valid else None
    if args.op == "preflight" or not check.valid:
        return {"valid": check.valid, "checks": check.checks, "errors": check.errors,
                "state_sha256": initial}, 0 if check.valid else 2

    try:
        import PIL.Image
    except ImportError as exc:
        raise RuntimeError("install the native extra before starting a flight") from exc
    if initial != args.expected_state:
        raise ValueError("preflight differs from expected initial state")
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 86400:
        raise ValueError("timeout must be positive and at most one day")
    if bool(args.model) != bool(args.base_url):
        raise ValueError("supply --model and --base-url together")
    policy = scripted if args.scripted else visual_agent(args)
    snapshot = read_manifest(args.snapshot)
    if not snapshot.entries or not verify_snapshot(args.snapshot, snapshot).valid:
        raise ValueError("stopped reference snapshot failed verification")
    spec = EpisodeSpec(ProtocolId.NATIVE_VISUAL_V2, "flight-fire-v1", snapshot.world_seed,
                       max_steps=1, metadata={
                           "task_objective": OBJECTIVE,
                           "expected_initial_fingerprint": initial,
                           "expected_snapshot_manifest_sha256": snapshot.content_sha256,
                           "reference_snapshot_verified": True,
                           "flight_inputs_only": True})
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    driver = AvorionNativeVisualDriver(client, check.window, X11InputInjector(check.window),
                                      args.out / "frames")
    result = EpisodeRunner(NativeVisualBackend(driver), args.out / "journal.jsonl",
                           inference_timeout_s=args.timeout + 1).run(spec, policy)
    if result.status != "complete":
        return {"valid": False, "status": result.status, "reason": result.invalid_reason}, 2
    grade = audit_flight(args.out)
    grade.update(agent=args.model or "scripted", snapshot_sha256=snapshot.content_sha256,
                 initial_state=initial, live_clone_attested=False, mod_sha256=mod_tree_hash(MOD))
    (args.out / "flight.json").write_text(json.dumps(grade, indent=2) + "\n", encoding="utf-8")
    return grade, 0 if grade["valid"] else 2


def execute(args):
    if args.op == "mod-path":
        return {"path": str(MOD), "sha256": mod_tree_hash(MOD)}, 0
    if args.op == "install-mod":
        return install_local_mod(MOD, args.user_mods_dir).to_dict(), 0
    if args.op == "configure-mod":
        return configure_local_mod(args.galaxy_dir, MOD).to_dict(), 0
    if args.op == "seal":
        if not (args.galaxy / "server.ini").is_file():
            raise ValueError("expected a stopped test galaxy containing server.ini")
        manifest = seal_snapshot(args.galaxy, scenario_id="flight-fire-v1", world_seed=args.seed)
        return {"snapshot_sha256": manifest.content_sha256}, 0
    if args.op == "clone":
        manifest = clone_snapshot(args.snapshot, args.destination)
        return {"snapshot_sha256": manifest.content_sha256}, 0
    if args.op == "verify-journal":
        check = verify_journal(args.path)
        return asdict(check), 0 if check.ok else 2
    if args.op == "audit-flight":
        grade = audit_flight(args.run)
        return grade, 0 if grade["valid"] else 2
    if args.op == "fake-trace":
        args.out.parent.mkdir(exist_ok=True, parents=True)
        args.out.touch(mode=0o600, exist_ok=False)
        result = EpisodeRunner(DeterministicFakeBackend(), args.out).run(
            EpisodeSpec(ProtocolId.NATIVE_VISUAL_V2, "synthetic", 7, max_steps=1), scripted)
        ok = (result.status == "complete" and result.journal.ok and result.effects_witnessed == 1
              and result.invalid_actions == 0)
        return {"synthetic": True, "valid": ok, "effects": result.effects_witnessed,
                "journal": asdict(result.journal)}, 0 if ok else 2
    with lock(args.fifo):
        return live(args)


def main(argv=None):
    try:
        result, code = execute(parser().parse_args(argv))
        print(json.dumps(result, indent=2, allow_nan=False))
        return code
    except (ImportError, OSError, ValueError, RuntimeError, TypeError, KeyError) as exc:
        print(f"avorion-native: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
