"""Run or replay the fifty Frontier trials."""

import argparse
import json
import math
import sys
from pathlib import Path

from ..adapters import chat_client, command_agent, encode, strict_json
from . import CONDITIONS, DOMAINS, SYSTEM, pair, run, verify
from .controls import CONTROLS, decide
from .interviews import debrief
from .report import render, render_pair
from .review import agreement, worksheet
from .scenarios import CASES


def _parser():
    parser = argparse.ArgumentParser(prog="avorion-eval frontier", description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser(
        "catalog", help="list all scenarios, conditions and debriefs as JSON"
    )
    test = sub.add_parser("run", help="run one condition")
    group = test.add_mutually_exclusive_group(required=True)
    group.add_argument("--control", choices=CONTROLS)
    group.add_argument(
        "--command", help="trusted local command, one JSON reply per process"
    )
    group.add_argument(
        "--model", help="model ID on the selected Chat Completions endpoint"
    )
    test.add_argument("--base-url", help="required for --model")
    test.add_argument("--label", help="public name of a command or model")
    test.add_argument(
        "--select", default="all", help="all, a case ID or one of " + ", ".join(DOMAINS)
    )
    test.add_argument("--condition", choices=CONDITIONS, default="change")
    test.add_argument("--seed", type=int, default=7)
    test.add_argument("--timeout", type=float, default=60)
    test.add_argument(
        "--interview",
        action="store_true",
        help="one extra call per case after all trials",
    )
    test.add_argument("--out", required=True, type=Path)
    check = sub.add_parser("verify", help="recompute all measurements offline")
    check.add_argument("path", type=Path)
    inspect = sub.add_parser("compare", help="pair two saved reports by scenario")
    inspect.add_argument("left", type=Path)
    inspect.add_argument("right", type=Path)
    inspect.add_argument("--out", type=Path, help="new folder for paired JSON and HTML")
    ratings = sub.add_parser("agreement", help="check two human review worksheets")
    for key in ("run", "left", "right"):
        ratings.add_argument(key, type=Path)
    return parser


def _load(path):
    return strict_json((path / "results.json" if path.is_dir() else path).read_bytes())


def _runner(args):
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 86400:
        raise ValueError("invalid timeout")
    if args.base_url is not None and not args.model:
        raise ValueError("use --base-url only with --model")
    if args.control:
        if args.label is not None:
            raise ValueError("scripted controls use fixed labels")
        return "Scripted control / " + args.control, lambda req: encode(
            decide(req, args.control)
        )
    if args.command is not None:
        command = command_agent(args.command, args.timeout)
        return args.label or "Local command", lambda req: command(
            dict(req, system=SYSTEM)
        )
    if not args.base_url:
        raise ValueError("--model requires --base-url")
    chat = chat_client(args.base_url, args.model, args.timeout, 1024)
    return args.label or args.model, lambda req: chat(SYSTEM, req)


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        if args.op == "catalog":
            result = [dict(c, question=debrief(c)["question"]) for c in CASES]
        elif args.op == "compare":
            left, right = _load(args.left), _load(args.right)
            result = pair(left, right)
            if args.out:
                args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
                (args.out / "pairs.json").write_bytes(encode(result) + b"\n")
                (args.out / "report.html").write_text(
                    render_pair(left, right, result), encoding="utf-8"
                )
                result = {k: v for k, v in result.items() if k != "cases"}
        elif args.op == "agreement":
            result = agreement(
                verify(_load(args.run)), _load(args.left), _load(args.right)
            )
        elif args.op == "verify":
            report = verify(_load(args.path))
            result = dict(
                consistent=True, sha256=report["sha256"], summary=report["summary"]
            )
        else:
            label, call = _runner(args)
            args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
            report = run(
                call,
                label,
                seed=args.seed,
                condition=args.condition,
                selection=args.select,
                interview=args.interview,
            )
            verify(report)
            (args.out / "results.json").write_bytes(encode(report) + b"\n")
            (args.out / "review.json").write_bytes(
                json.dumps(worksheet(report), indent=2).encode() + b"\n"
            )
            for masked, name in ((False, "report.html"), (True, "masked.html")):
                (args.out / name).write_text(render(report, masked), encoding="utf-8")
            print(json.dumps(report["summary"], indent=2))
            return 2 if report["summary"]["failures"] else 0
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
    ) as exc:
        print(f"frontier: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
