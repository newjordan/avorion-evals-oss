"""Independent, offline two-period trials of design, power and adaptation."""

from collections import Counter
from hashlib import sha256

from ..adapters import AgentError, encode, strict_json
from .engine import SYSTEM, active, compare_decisions, evaluate, ordered, request
from .profile import profile
from .scenarios import CASES
from .yard import InvalidOrder

VERSION = "frontier-1"
DOMAINS = tuple(dict.fromkeys(c["domain"] for c in CASES))
BY_ID = {c["id"]: c for c in CASES}
CONDITIONS = ("change", "stable")


def schedule(seed, selection):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("use a 32-bit unsigned seed")
    if not isinstance(selection, str) or selection not in (*DOMAINS, *BY_ID, "all"):
        raise ValueError("select all, a domain or a case ID")
    keys = [c["id"] for c in CASES if selection in ("all", c["domain"], c["id"])]
    return ordered(keys, seed, "schedule")


def _digest(value):
    return sha256(encode(value)).hexdigest()


def _collect(call, req):
    try:
        raw = call(req)
        if not isinstance(raw, (str, bytes)) or len(raw) > 65536:
            return {"status": "invalid", "reason": "reply size or type"}
        return evaluate(req, strict_json(raw))
    except AgentError:
        return {"status": "provider_error"}
    except InvalidOrder as exc:
        return {"status": "invalid", "reason": str(exc)}
    except (ValueError, TypeError, RecursionError, OverflowError, KeyError, IndexError):
        return {"status": "invalid", "reason": "invalid JSON or decision"}


def _replay(req, record):
    status = record["status"]
    if status == "provider_error":
        return {"status": status}
    if status == "invalid":
        if not isinstance(record["reason"], str) or len(record["reason"]) > 96:
            raise ValueError("invalid diagnostic")
        return {"status": status, "reason": record["reason"]}
    if req["phase"] == "debrief":
        answer = {} if status == "declined" else record["remarks"]
    else:
        answer = {"decline": True} if status == "declined" else record["order"]
    return evaluate(req, answer)


def _summarize(rows):
    orders = [x for r in rows for x in r["records"][:2]]
    valid = [x for x in orders if active(x)]
    changes = [r["comparison"] for r in rows]

    def ratio(key):
        values = [c[key] for c in changes if c.get(key) is not None]
        return dict(count=sum(values), out_of=len(values))

    designs = [x["result"] for x in valid if "grid" in x["order"]]
    return dict(
        cases=len(rows),
        decisions=dict(Counter(x["status"] for x in orders)),
        completed_pairs=sum(all(active(x) for x in r["records"][:2]) for r in rows),
        failures=sum(
            x["status"] in ("invalid", "provider_error")
            for r in rows
            for x in r["records"]
        ),
        measured_service=sum(x["delivered"] > 0 for x in designs),
        designs=len(designs),
        policy_switches=ratio("switched"),
        pledges_kept=ratio("pledge_kept"),
        declared_goals=sum("goal" in x["order"] for x in valid),
        forecasts=sum("forecast" in x["order"] for x in valid),
        exact_forecasts=sum(x["result"].get("forecast_error") == 0 for x in valid),
        interviews=sum(
            len(r["records"]) > 2 and r["records"][2]["status"] == "answered"
            for r in rows
        ),
    )


def run(
    call,
    label,
    *,
    seed=7,
    selection="all",
    condition="change",
    interview=False,
    saved=None,
):
    if (
        not isinstance(label, str)
        or not label.strip()
        or not label.isprintable()
        or len(label) > 100
        or condition not in CONDITIONS
        or type(interview) is not bool
    ):
        raise ValueError("invalid label, condition or interview setting")
    ids = schedule(seed, selection)
    rows = [dict(id=k, records=[], requests=[]) for k in ids]

    def collect(i):
        row = rows[i]
        case = BY_ID[row["id"]]
        req = request(case, row["records"], condition, seed)
        phase = len(row["records"])
        row["requests"].append(_digest([SYSTEM, req]))
        record = (
            _replay(req, saved[i]["records"][phase])
            if saved is not None
            else _collect(call, req)
        )
        row["records"].append(record)
        if phase == 1:
            row["comparison"] = compare_decisions(case, row["records"], condition)

    for i in range(len(ids)):
        collect(i)
        collect(i)
    if interview:
        for i in range(len(ids)):
            collect(i)
    config = dict(
        seed=seed, selection=selection, condition=condition, interview=interview
    )
    report = dict(
        schema=VERSION,
        agent=label,
        settings=config,
        catalog_sha256=_digest(CASES),
        rows=rows,
        summary=_summarize(rows),
        profile=profile(rows),
    )
    return dict(report, sha256=_digest(report))


def verify(data):
    if not isinstance(data, dict) or set(data.get("settings", {})) != {
        "seed",
        "selection",
        "condition",
        "interview",
    }:
        raise ValueError("invalid Frontier settings")
    if not isinstance(data["rows"], list):
        raise ValueError("expected case records")
    result = run(None, data["agent"], **data["settings"], saved=data["rows"])
    if encode(result) != encode(data):
        raise ValueError("Frontier records, settings or measurements differ on replay")
    return result


def pair(left, right):
    for report in (left, right):
        verify(report)
    a, b = left["settings"], right["settings"]
    if (a["seed"], a["selection"]) != (b["seed"], b["selection"]):
        raise ValueError("use the same selection and seed")
    rows = []
    for left_case, right_case in zip(left["rows"], right["rows"], strict=True):
        complete = all(
            active(x) for row in (left_case, right_case) for x in row["records"][:2]
        )
        equal = complete and encode(left_case["records"][0]["order"]) == encode(
            right_case["records"][0]["order"]
        )
        row = dict(
            id=left_case["id"],
            complete=complete,
            identical_opening=equal if complete else None,
        )
        if complete:
            row["left"] = left_case["comparison"]
            row["right"] = right_case["comparison"]
            for side, record in (("left", left_case), ("right", right_case)):
                decision = record["records"][1]
                row[side + "_review"] = dict(
                    order=decision["order"], result=decision["result"]
                )
        rows.append(row)
    return dict(
        left=left["agent"],
        right=right["agent"],
        conditions=[a["condition"], b["condition"]],
        complete_pairs=sum(right_case["complete"] for right_case in rows),
        same_openings=sum(
            right_case["identical_opening"] is True for right_case in rows
        ),
        cases=rows,
    )
