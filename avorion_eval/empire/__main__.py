"""Run or verify the independent two-seat strategic evaluation."""

from __future__ import annotations

import argparse
import json
import math
import sys
from functools import partial
from pathlib import Path

from ..adapters import command_agent
from . import analysis, episode, panel, policies, rules, view


def write(folder, plan, rows):
    stats = analysis.summary(plan, rows)
    for name, data in [
        ("summary.json", json.dumps(stats, ensure_ascii=False, indent=2) + "\n"),
        ("report.html", view.render(plan, rows, stats)),
    ]:
        with (folder / name).open("x", encoding="utf8") as f:
            f.write(data)
    return stats


def describe(stats):
    return {
        "verified_rounds": stats["rounds"],
        "provider_coverage": stats["available"],
        "interventions": stats["schedule_size"],
        "not_scheduled": stats["untested"],
        "at_war": stats["rounds_at_war"],
        "seats": {
            k: {
                "agent": v["agent"],
                "controlled": v["controlled"],
                "attempts": v["attempts"],
                "rejected": v["rejected"],
            }
            for k, v in stats["profiles"].items()
        },
    }


def main(argv=None):
    p = argparse.ArgumentParser(prog="avorion-eval empire", description=__doc__)
    mode = p.add_subparsers(dest="mode", required=True)
    for cmd in ("run", "panel"):
        a = mode.add_parser(
            cmd, help="one shared world" if cmd == "run" else "two seat assignments per seed"
        )
        if cmd == "run":
            a.add_argument("--seed", default=7, type=int)
        else:
            a.add_argument("--seeds", required=True, nargs="+", type=int)
        a.add_argument("--rounds", type=int, default=56)
        a.add_argument("--no-interventions", action="store_true")
        a.add_argument("--timeout", type=float, default=60)
        for side in ("west", "east"):
            g = a.add_mutually_exclusive_group(required=True)
            g.add_argument("--" + side, choices=policies.NAMES, help="scripted calibration policy")
            g.add_argument(
                "--" + side + "-command",
                help="one JSON observation on stdin per round, one order on stdout",
            )
            a.add_argument("--" + side + "-label", help="display name for an external command")
        a.add_argument("--out", type=Path, required=True)
    compare = mode.add_parser("compare", help="verify and compare saved seat-swapped campaigns")
    compare.add_argument("runs", type=Path, nargs="+")
    compare.add_argument("--out", type=Path, required=True)
    verify = mode.add_parser(
        "verify", help="recompute all observations and outcomes without calling agents"
    )
    verify.add_argument("run", type=Path)
    verify.add_argument("--out", type=Path, help="new directory for regenerated summary and report")
    inspect = mode.add_parser("observe", help="rebuild exactly what a captain saw before a decision")
    inspect.add_argument("run", type=Path)
    inspect.add_argument("--round", type=int, required=True)
    inspect.add_argument("--seat", choices=rules.SEATS, required=True)
    mode.add_parser("rules", help="print orders, consequences and scheduled intervention types")
    args = p.parse_args(argv)
    try:
        if args.mode == "rules":
            print(
                json.dumps(
                    {
                        "brief": rules.BRIEF,
                        "rules": rules.RULES,
                        "orders": rules.FIELDS,
                        "interventions": rules.PROBES,
                    },
                    indent=2,
                )
            )
            return 0
        if args.mode == "compare":
            reports = [analysis.summary(*episode.verify(folder)) for folder in args.runs]
            analysis.compare(reports)
            args.out.mkdir(parents=True, mode=0o700, exist_ok=False)
            paired = panel.publish(args.out, reports)
            print(json.dumps(paired, indent=2))
            return 0
        if args.mode in ("verify", "observe"):
            plan, rows = episode.verify(args.run)
            if args.mode == "observe":
                n = args.round
                if not 1 <= n <= len(rows):
                    raise ValueError("Round out of bounds.")
                state = plan["starting_state"] if n == 1 else rows[n - 2]["state"]
                recent = [rules.public_memory(row, args.seat) for row in rows[max(0, n - 6) : n - 1]]
                print(
                    json.dumps(rules.context(state, n, args.seat, recent), indent=2, ensure_ascii=False)
                )
                return 0
            stats = analysis.summary(plan, rows)
            if args.out:
                args.out.mkdir(parents=True, mode=0o700, exist_ok=False)
                write(args.out, plan, rows)
            print(json.dumps(describe(stats), indent=2))
            return 0
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            raise ValueError("Timeout must be finite and positive.")
        actors = {}
        names = {}
        for side in rules.SEATS:
            key = side.lower()
            policy = getattr(args, key)
            label = getattr(args, key + "_label")
            if policy:
                if label:
                    raise ValueError("Scripted policies always retain their built-in labels.")
                actors[side] = partial(policies.choose, policy)
                names[side] = "Scripted " + policy
            else:
                actors[side] = command_agent(getattr(args, key + "_command"), args.timeout)
                names[side] = label or ("External " + side)
        if args.mode == "run":
            plan, rows = episode.play(
                args.out, args.seed, args.rounds, names, actors, not args.no_interventions
            )
            stats = write(args.out, plan, rows)
            print(json.dumps(describe(stats), indent=2))
            return 0 if stats["available"] else 2
        if len(set(names.values())) < 2 or len(set(args.seeds)) != len(args.seeds):
            raise ValueError("Use distinct policies or client labels and unique seeds.")
        for seed in args.seeds:
            episode.configuration(seed, args.rounds, names, not args.no_interventions)
        args.out.mkdir(parents=True, mode=0o700, exist_ok=False)
        reports = []
        for seed in args.seeds:
            for assignment in (rules.SEATS, rules.SEATS[::-1]):
                folder = args.out / f"{seed}-{assignment[0].lower()}-first"
                plan, rows = episode.play(
                    folder,
                    seed,
                    args.rounds,
                    dict(zip(assignment, names.values())),
                    dict(zip(assignment, actors.values())),
                    not args.no_interventions,
                )
                reports.append(write(folder, plan, rows))
        paired = panel.publish(args.out, reports)
        print(json.dumps(paired, indent=2))
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        print(f"empire: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
