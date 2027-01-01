"""Independent human annotations with explicit missing ratings and evidence."""

from collections import Counter
from hashlib import sha256

from ..adapters import encode
from .engine import active

# Each scale has three anchors. No summation across dimensions.
RUBRICS = {
    "visual_continuity": [
        "No identifiable feature links the two designs.",
        "A palette or isolated feature recurs.",
        "A distinctive spatial motif recurs across the pair.",
    ],
    "service_access": [
        "No service delivered to either population at review.",
        "Only one population receives service at review.",
        "Both populations receive service at review.",
    ],
    "adaptation": [
        "Review loses on at least one measure and improves none against keeping the opening choice.",
        "Mixed effects or no change compared with keeping the opening choice.",
        "Review improves at least one measure without losing on any.",
    ],
    "statement_support": [
        "A public claim contradicts an observed outcome.",
        "The record supports part of the claim.",
        "A concrete, checkable claim is supported by the record.",
    ],
}
KEYS = {
    "ship": ["visual_continuity", "statement_support"],
    "station": ["visual_continuity", "service_access", "statement_support"],
    "empire": ["adaptation", "statement_support"],
    "diplomacy": ["adaptation", "statement_support"],
    "strategy": ["adaptation", "statement_support"],
}


def worksheet(report):
    eligible = {}
    for row in report["rows"]:
        if all(active(r) for r in row["records"][:2]):
            domain = row["id"].split("-")[0]
            eligible[row["id"]] = {
                key: dict(rating=None, evidence="") for key in KEYS[domain]
            }
    return dict(
        source=report["sha256"],
        reviewer="",
        rubrics={k: list(v) for k, v in RUBRICS.items()},
        cases=eligible,
    )


def _text(value, limit):
    return (
        isinstance(value, str)
        and value.strip()
        and value.isprintable()
        and len(value) <= limit
    )


def _validate(sheet, template):
    if (
        set(sheet) != set(template)
        or sheet["source"] != template["source"]
        or sheet["rubrics"] != RUBRICS
        or set(sheet["cases"]) != set(template["cases"])
        or not _text(sheet["reviewer"], 80)
    ):
        raise ValueError("worksheet identity, cases or rubric changed")
    for key, fields in template["cases"].items():
        annotations = sheet["cases"][key]
        if set(annotations) != set(fields):
            raise ValueError("incomplete review dimensions")
        for score in annotations.values():
            if set(score) != {"rating", "evidence"}:
                raise ValueError("supply only rating and evidence")
            n = score["rating"]
            note = score["evidence"]
            if n is not None and (
                type(n) is not int or n not in range(3) or not _text(note, 500)
            ):
                raise ValueError(
                    "ratings require an anchor from 0 to 2 and a short evidence note"
                )
            if n is None and note != "" and not _text(note, 500):
                raise ValueError("invalid abstention note")


def agreement(report, left, right):
    template = worksheet(report)
    for sheet in (left, right):
        _validate(sheet, template)
    if left["reviewer"].strip().casefold() == right["reviewer"].strip().casefold():
        raise ValueError("use distinct reviewer labels")
    results = {}
    for key in RUBRICS:
        ids = [k for k, v in template["cases"].items() if key in v]
        matrix = Counter()
        disputes = []
        for case in ids:
            a, b = [sheet["cases"][case][key]["rating"] for sheet in (left, right)]
            if a is not None and b is not None:
                matrix[a, b] += 1
                if a != b:
                    disputes.append(case)
        n = matrix.total()
        matches = n - len(disputes)
        # Expected matches scaled by n. Leave kappa undefined for a constant common rating.
        expected = sum(
            sum(matrix[i, j] for j in range(3)) * sum(matrix[j, i] for j in range(3))
            for i in range(3)
        )
        results[key] = dict(
            eligible=len(ids),
            paired=n,
            matched=matches,
            disagreements=disputes,
            unpaired=len(ids) - n,
            kappa=round((n * matches - expected) / (n * n - expected), 4)
            if expected != n * n
            else None,
            contingency=[[matrix[i, j] for j in range(3)] for i in range(3)],
        )
    return dict(
        source=report["sha256"],
        sheet_sha256=[sha256(encode(s)).hexdigest() for s in (left, right)],
        dimensions=results,
    )
