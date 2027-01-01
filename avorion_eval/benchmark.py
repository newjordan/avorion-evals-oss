"""Score every scheduled decision and support offline regrading."""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from pathlib import Path

from . import __version__, decisions
from .adapters import AgentError, encode, strict_json

SCHEMA = "avorion-decisions-v1"
PROMPT = ("Return exactly one JSON object matching action_schema for the supplied "
          "observation and instruction. No explanation, Markdown or extra fields.")


def schedule(seed, *, version=__version__):
    seeds = seed if isinstance(seed, list) else [seed]
    if not seeds or any(type(s) is not int or not 0 <= s < 2**32 for s in seeds):
        raise ValueError("seed must be an integer between 0 and 4294967295")
    if len(set(seeds)) != len(seeds):
        raise ValueError("each seed must appear only once")
    cases = []
    for number in seeds:
        group = decisions.cases(number)
        if len(seeds) > 1:
            for case in group:
                case["id"] = str(number) + "/" + case["id"]
        cases.extend(group)
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("empty schedule or duplicate case IDs")
    digest = hashlib.sha256(encode({"cases": cases, "system": PROMPT,
                                    "version": version})).hexdigest()
    return cases, digest


def score(case, raw):
    try:
        action = strict_json(raw) if isinstance(raw, (bytes, str)) else raw
        if not isinstance(action, dict):
            raise ValueError()
    except (ValueError, TypeError, RecursionError):
        return None, "invalid", "Expected one strict JSON object."
    grade = decisions.grade(case, action)
    return action, "pass" if grade["passed"] else "fail", grade["reason"]


def counts(rows):
    total = Counter(row["status"] for row in rows)
    return {"total": len(rows), "passed": total["pass"], "failed": total["fail"],
            "invalid": total["invalid"], "errors": total["error"]}


def run(seed, agent, call, *, settings=None):
    if isinstance(seed, list) and len(seed) == 1:
        seed = seed[0]
    cases, digest = schedule(seed)
    rows = []
    for case in cases:
        started = time.monotonic()
        try:
            raw = call(json.loads(encode(case)))
            action, status, reason = score(case, raw)
        except AgentError as exc:
            action, status, reason = None, "error", str(exc)
        elapsed = (time.monotonic() - started) * 1000
        rows.append({"case": case, "action": action, "status": status,
                     "reason": reason, "elapsed_ms": round(elapsed, 3)})
    return {"schema": SCHEMA, "version": __version__, "agent": agent, "seed": seed,
            "suite_sha256": digest, "settings": settings or {},
            "counts": counts(rows), "results": rows}


def write_run(directory: Path, result):
    from .report import render
    report = render(result)
    for name, data in [("results.json", json.dumps(result, allow_nan=False,
                                                  ensure_ascii=False, indent=2) + "\n"),
                       ("report.html", report)]:
        with (directory / name).open("x", encoding="utf-8") as f:
            f.write(data)


def verify(result):
    """Recompute grades from saved decisions. No adapter calls or file references."""
    if result["schema"] != SCHEMA or result["version"] not in ("0.1.0", __version__):
        raise ValueError("unsupported result format or suite version")
    cases, digest = schedule(result["seed"], version=result["version"])
    rows = result["results"]
    if digest != result["suite_sha256"] or len(rows) != len(cases):
        raise ValueError("suite hash or scheduled count mismatch")
    for row, case in zip(rows, cases):
        if encode(row["case"]) != encode(case):
            raise ValueError("case data or order changed")
        elapsed = row["elapsed_ms"]
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("invalid duration")
        action = row["action"]
        if row["status"] in ("invalid", "error"):
            if action is not None or not isinstance(row["reason"], str) or not row["reason"]:
                raise ValueError("expected a missing action and a reason")
        else:
            if not isinstance(action, dict) or score(case, action)[1:] != (row["status"], row["reason"]):
                raise ValueError("inconsistent action grade for " + case["id"])
    if encode(counts(rows)) != encode(result["counts"]):
        raise ValueError("counts do not match results")
    return counts(rows)
