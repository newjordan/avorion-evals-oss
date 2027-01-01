"""Explore empire policy, Bridge records, ship designs and decision tests."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

from . import __version__, benchmark, decisions
from .adapters import chat_client, command_agent, strict_json


def _parser():
    parser = argparse.ArgumentParser(prog="avorion-eval", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("campaign", help="compare Bridge journals over shared and individual rounds")
    sub.add_parser("frontier", help="run 50 design, power and adaptation experiments")
    sub.add_parser("freeplay", help="run an open two-captain Avorion server career")
    sub.add_parser("series", help="compare observed milestones in two saved captain journals")
    sub.add_parser("empire", help="run a shared strategy simulation or inspect its decisions")
    sub.add_parser("career", help="regrade multi-captain or solo Bridge campaigns")
    sub.add_parser("shipyard", help="inspect ship designs and measured performance")
    run = sub.add_parser("run", help="evaluate an agent on seeded offline decisions")
    agents = run.add_mutually_exclusive_group(required=True)
    agents.add_argument("--baseline", choices=("reference", "idle"))
    agents.add_argument("--command", help="local command, one JSON request per process")
    agents.add_argument("--model", help="model ID on an explicit Chat Completions endpoint")
    run.add_argument("--base-url", help="API base including /v1, required with --model")
    run.add_argument("--label", help="public agent label for external commands or models")
    run.add_argument("--timeout", type=float, default=60.0, help="seconds per call")
    run.add_argument("--max-tokens", type=int, default=512)
    run.add_argument("--out", type=Path, required=True, help="new output directory")
    cases = sub.add_parser("cases", help="print the schedule as JSON Lines without answers")
    for op in (run, cases):
        schedule = op.add_mutually_exclusive_group()
        schedule.add_argument("--seed", type=int, default=7)
        schedule.add_argument("--seeds", type=int, nargs="+", help="ordered, distinct seed list")
    verify = sub.add_parser("verify", help="regrade a saved results.json offline")
    verify.add_argument("result", type=Path)
    compare = sub.add_parser("compare", help="pair two complete runs on the same schedule")
    compare.add_argument("left", type=Path)
    compare.add_argument("right", type=Path)
    audit = sub.add_parser("audit", help="regrade a Bridge First Ship run locally")
    audit.add_argument("--pixels", action="store_true", help="decode each HUD nonce with Pillow")
    audit.add_argument("run", type=Path, help="run directory containing episode/")
    return parser


def _evaluate(args):
    if not 0 < args.timeout <= 86400 or not math.isfinite(args.timeout) or args.max_tokens < 1:
        raise ValueError("use a positive timeout up to 86400 seconds and positive token limit")
    if args.base_url is not None and not args.model:
        raise ValueError("--base-url requires --model")
    if args.baseline:
        if args.label:
            raise ValueError("baselines have fixed labels")
        label = "baseline/" + args.baseline
        call = decisions.reference if args.baseline == "reference" else lambda _: {"action": "idle"}
        settings = {"adapter": "baseline", "policy": args.baseline}
    elif args.command is not None:
        label = args.label or "local command"
        call = command_agent(args.command, args.timeout)
        settings = {"adapter": "command", "timeout_s": args.timeout}
    else:
        if not args.base_url:
            raise ValueError("--model requires --base-url")
        label = args.label or args.model
        chat = chat_client(args.base_url, args.model, args.timeout, args.max_tokens)
        settings = {"adapter": "chat", "model": args.model, "timeout_s": args.timeout,
                    "temperature": 0, "max_tokens": args.max_tokens}

        def call(case):
            return chat(benchmark.PROMPT, case)

    benchmark.schedule(args.seed)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    result = benchmark.run(args.seed, label, call, settings=settings)
    benchmark.verify(result)
    benchmark.write_run(args.out, result)
    return {"agent": label, "counts": result["counts"], "suite_sha256": result["suite_sha256"],
            "directory": str(args.out)}, 2 if result["counts"]["errors"] else 0


def _load(path):
    result = strict_json(path.read_bytes())
    benchmark.verify(result)
    return result


def compare(left, right):
    if left["suite_sha256"] != right["suite_sha256"] or left["seed"] != right["seed"]:
        raise ValueError("different schedules cannot be paired")
    if left["counts"]["errors"] or right["counts"]["errors"]:
        raise ValueError("provider errors prevent a complete comparison")
    pairs = {"both_pass": [], "left_only": [], "right_only": [], "neither": []}
    for a, b in zip(left["results"], right["results"], strict=True):
        lpass, rpass = a["status"] == "pass", b["status"] == "pass"
        key = ("both_pass" if rpass else "left_only") if lpass else (
            "right_only" if rpass else "neither")
        pairs[key].append(a["case"]["id"])
    return {"seed": left["seed"], "suite_sha256": left["suite_sha256"],
            "left": left["agent"], "right": right["agent"], "paired_cases": pairs}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("empire", "career", "shipyard", "freeplay", "series", "frontier", "campaign"):
        if argv[0] == "campaign":
            from .campaign import main as handler
        elif argv[0] == "frontier":
            from .frontier.__main__ import main as handler
        elif argv[0] == "empire":
            from .empire.__main__ import main as handler
        elif argv[0] == "freeplay":
            from .freeplay import main as handler
        elif argv[0] == "series":
            from .series import main as handler
        elif argv[0] == "career":
            from .career import main as handler
        else:
            from .shipyard import main as handler
        return handler(argv[1:])
    args = _parser().parse_args(argv)
    if getattr(args, "seeds", None):
        args.seed = args.seeds
    try:
        code = 0
        if args.operation == "cases":
            for case in benchmark.schedule(args.seed)[0]:
                print(json.dumps(case, ensure_ascii=False))
            return 0
        if args.operation == "run":
            result, code = _evaluate(args)
        elif args.operation == "verify":
            saved = _load(args.result)
            result = {"consistent": True, "counts": saved["counts"],
                      "suite_sha256": saved["suite_sha256"]}
        elif args.operation == "compare":
            result = compare(_load(args.left), _load(args.right))
        else:
            from .first_ship import audit
            result = audit(args.run, pixels=args.pixels)
            code = 0 if result["valid"] else 2
        print(json.dumps(result, indent=2, allow_nan=False))
        return code
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError,
            OverflowError, RecursionError) as exc:
        print(f"avorion-eval: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
