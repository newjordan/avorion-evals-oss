"""Compare arbitrary named Bridge captains without writing raw journals into a report."""

import argparse
import json
import math
import sys
from collections import Counter
from hashlib import sha256
from html import escape
from pathlib import Path

from .adapters import encode, strict_json
from .career import ACTIONS, MATERIALS, NAMED, STATUSES
from .shipyard import design_profile
from .targets import TARGETS, diagnose

SCHEMA = "bridge-campaign-2"


def _count(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("expected a nonnegative integer reading")
    return value


def _volume(value):
    if value is None:
        return None
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid cargo volume")
    return value


def _materials(value):
    if not isinstance(value, dict) or set(value) - set(MATERIALS):
        raise ValueError("invalid material ledger")
    return {k: _count(v) for k, v in value.items()}


def _usage(row):
    client = row.get("client")
    if client is None:
        return None
    u = client.get("usage")
    if u is None:
        return None
    for key in (
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "cached_input_tokens",
        "reasoning_output_tokens",
    ):
        if u.get(key) is not None:
            _count(u[key])
    parts = (u.get("input_tokens"), u.get("output_tokens"))
    total = u.get("total_tokens")
    if None not in parts:
        if total is not None and sum(parts) != total:
            raise ValueError("inconsistent token total")
        total = sum(parts)
    for k, v in zip(("cached_input_tokens", "reasoning_output_tokens"), parts):
        if v is not None and u.get(k) is not None and u[k] > v:
            raise ValueError("invalid token subset")
    return total


def _validate(row, n, name):
    obs = row["observation"]
    if _count(row["turn"]) != n or _count(obs["round"]) != n or obs["captain"] != name:
        raise ValueError(f"expected {name} at round {n}")
    if row["action"] not in ACTIONS or row["command_status"] not in STATUSES | {
        "error"
    }:
        raise ValueError("unknown action or command status")
    accepted = row["command_status"] == "accepted"
    if row.get("accepted_action") != (row["action"] if accepted else None):
        raise ValueError("contradictory acceptance")
    if accepted and (
        row["action"] == "unparseable"
        or row.get("submitted", {}).get("action") != row["action"]
    ):
        raise ValueError("missing or mismatched submission")
    for key in ("ship_lost", "engine_error"):
        if row.get(key) is not None and type(row[key]) is not bool:
            raise ValueError("ambiguous terminal state")
    if not all(
        isinstance(v, dict) for v in (obs["ship"], row["after"], row["outcome"])
    ):
        raise ValueError("missing ship or receipt")


class Account:
    def __init__(self):
        self.n = 0
        self.lost = False
        self.ore = Counter()
        self.identity_boundary = Counter()
        self.inventory_pairs = 0
        self.first = {}
        self.previous = None
        self.start = None
        self.samples = 0
        self.gaps = 0
        self.counters = 0
        self.mismatches = []
        self.status = Counter()
        self.accepted = Counter()
        self.tokens = 0
        self.missing = 0
        self.sales = 0
        self.unmatched = 0
        self.refined = Counter()
        self.build_cost = Counter()
        self.refit_cost = Counter()
        self.builds = []
        self.active_build = None
        self.refits = 0
        self.full = 0
        self.volume_samples = 0
        self.sectors = set()
        self.last_state = "unknown"
        self.uncertain = 0
        self.target_issues = []
        self.prior_mismatches = Counter()

    def sample(self, ship, terminal=False, transfer=False):
        uid = ship.get("id")
        if (
            not uid
            or not isinstance(uid, str)
            or (
                "hold" not in ship
                or (ship.get("cargoUnits") is None and not ship["hold"])
            )
        ):
            if not terminal:
                self.gaps += 1
            self.previous = None
            return
        if ship.get("cargoUnits") is not None:
            _count(ship["cargoUnits"])
        stock = Counter()
        for name, units in ship["hold"].items():
            _count(units)
            if name.lower().endswith(" ore") and name.lower()[:-4] in MATERIALS:
                stock[name.lower()[:-4]] += units
        if self.start is None:
            self.start = stock
        if self.previous is not None:
            identity, before = self.previous
            if identity == uid or transfer:
                gains = stock - before
                if identity != uid:
                    self.identity_boundary.update(gains)
                self.inventory_pairs += 1
                self.ore.update(gains)
                for k in gains:
                    self.first.setdefault(k, self.n)
            else:
                self.gaps += 1
        self.samples += 1
        self.previous = (uid, stock)
        if self.active_build:
            old_id, build = self.active_build
            if old_id != uid or _volume(ship.get("cargoMax")) != build["after"]:
                self.active_build = None
            elif build["used_extra_at"] is None:
                cap = _volume(ship.get("cargoMax"))
                free = _volume(ship.get("cargoFree"))
                if cap is not None and free is not None:
                    build["later_volume_samples"] += 1
                    if cap - free > build["before"] + 1e-5:
                        build["used_extra_at"] = self.n

    def receipt(self, row, before, after):
        action = row["accepted_action"]
        out = row["outcome"]
        if action == "trade":
            if (
                out.get("side") == "sell"
                and _count(out.get("sold", 0)) > 0
                and _count(out.get("credits_gained", 0)) > 0
                and before.get("credits") is not None
                and after.get("credits") is not None
                and _count(after["credits"]) - _count(before["credits"])
                == out["credits_gained"]
            ):
                self.sales += out["credits_gained"]
            else:
                self.unmatched += 1
        if action == "refine" and out.get("refined") is not None:
            self.refined.update(_materials(out["refined"]))
        if action == "refit" and out.get("paid") is True:
            self.refit_cost.update(_materials({out["material"]: out["cost"]}))
            self.refits += 1
        if action == "build" and out.get("paid") is True and out.get("rebuilt") is True:
            self.active_build = None
            self.build_cost.update(_materials(out["cost"]))
            a, b = _volume(before.get("cargoMax")), _volume(after.get("cargoMax"))
            build = dict(
                round=self.n,
                before=a,
                after=b,
                later_volume_samples=0,
                used_extra_at=None,
            )
            design = row["submitted"].get("design")
            if (
                isinstance(design, dict)
                and isinstance(design.get("blocks"), list)
                and 1 <= len(design["blocks"]) <= 48
            ):
                plan = design_profile(design)
                build["plan"] = {
                    k: plan[k]
                    for k in (
                        "block_count",
                        "dimensions",
                        "volume_by_role",
                        "color_count",
                        "fingerprint",
                    )
                }
                build["repeated_layout"] = any(
                    b.get("plan", {}).get("fingerprint") == plan["fingerprint"]
                    for b in self.builds
                )
            self.builds.append(build)
            if a is not None and b is not None and b > a + 1e-5 and after.get("id"):
                self.active_build = (after["id"], build)

    def target_check(self, row, usage):
        if row["command_status"] not in {"invalid", "invalid_action", "invalid_target"}:
            return
        order = row.get("submitted")
        if not isinstance(order, dict) or order.get("action") != row["action"]:
            return
        verb = order.get("order") if row["action"] == "fleet_order" else row["action"]
        target = order.get("target")
        if (
            not isinstance(verb, str)
            or verb not in TARGETS
            or not isinstance(target, str)
            or not target.strip()
            or len(target) > 64
            or not target.isprintable()
        ):
            return
        issue = diagnose(verb, target, row["observation"].get("scan"))
        if issue is None:
            return
        bucket = (verb, target, issue["code"])
        self.prior_mismatches[bucket] += 1
        self.target_issues.append(
            dict(
                round=self.n,
                verb=verb,
                code=issue["code"],
                visible_in=issue["visible_in"],
                eligible_in=issue["eligible_in"],
                occurrence=self.prior_mismatches[bucket],
                tokens=usage,
            )
        )

    def step(self, row):
        self.n += 1
        if self.lost:
            raise ValueError("records after a flagship loss require a separate career")
        self.lost = row.get("ship_lost") is True
        self.last_state = (
            "lost"
            if self.lost
            else "observed"
            if row.get("ship_lost") is False
            else "unknown"
        )
        self.status[row["command_status"]] += 1
        if row["command_status"] == "accepted":
            self.accepted[row["accepted_action"]] += 1
        usage = _usage(row)
        self.target_check(row, usage)
        if usage is None:
            self.missing += 1
        else:
            self.tokens += usage
        before = row["observation"]["ship"]
        after = row["after"]
        for sector in (row["observation"].get("sector"), row.get("sector")):
            if sector is not None:
                if (
                    not isinstance(sector, list)
                    or len(sector) != 2
                    or any(type(x) is not int for x in sector)
                ):
                    raise ValueError("invalid sector")
                self.sectors.add(tuple(sector))
        self.sample(before)
        free = _volume(before.get("cargoFree"))
        cap = _volume(before.get("cargoMax"))
        if cap and free is not None:
            self.volume_samples += 1
            self.full += int(free <= 0.01 * cap)
        if row.get("engine_error") is True:
            self.uncertain += 1
            self.sample({})
        else:
            if row.get("accepted_action") == "build":
                self.active_build = None
            self.sample(
                after, self.lost, row.get("accepted_action") in ("travel", "build")
            )
            if row["command_status"] == "accepted":
                self.receipt(row, before, after)
        if row.get("material_acquired") is not None and self.start is not None:
            self.counters += 1
            if self.ore + self.start != +Counter(_materials(row["material_acquired"])):
                self.mismatches.append(self.n)

    def report(self):
        if not self.n:
            raise ValueError("empty journal")
        units = self.ore.total() if self.inventory_pairs else None
        comparable = (
            units is not None
            and not self.gaps
            and not self.mismatches
            and not self.missing
            and self.tokens > 0
        )
        return dict(
            rounds=self.n,
            last_state=self.last_state,
            commands=dict(self.status),
            accepted_actions=dict(self.accepted),
            observed_sectors=len(self.sectors),
            engine_errors=self.uncertain,
            invalid_targets=self.target_issues,
            wrong_kind=sum(x["code"] == "wrong_kind" for x in self.target_issues),
            ore=units,
            ore_by_tier={k: self.ore[k] for k in MATERIALS}
            if units is not None
            else None,
            identity_boundary_ore=dict(+self.identity_boundary),
            first_gain=self.first,
            hold_samples=self.samples,
            inventory_gaps=self.gaps,
            counters_checked=self.counters,
            counter_mismatch_rounds=self.mismatches,
            tokens=self.tokens if self.missing < self.n else None,
            unmetered_rounds=self.missing,
            ore_per_1000_tokens=round(1000 * units / self.tokens, 3)
            if comparable
            else None,
            sale_receipts=self.sales,
            unmatched_trades=self.unmatched,
            refined=dict(+self.refined),
            refits=self.refits,
            refit_materials=dict(+self.refit_cost),
            builds=self.builds,
            build_materials=dict(+self.build_cost),
            nearly_full=self.full,
            volume_samples=self.volume_samples,
        )


def _read(path, through=None):
    name = NAMED.fullmatch(path.name)[1]
    account = Account()
    digest = sha256()
    with path.open("rb") as f:
        for n, line in enumerate(f, 1):
            if not line.endswith(b"\n"):
                raise ValueError("incomplete record, choose a sealed --through round")
            row = strict_json(line)
            _validate(row, n, name)
            account.step(row)
            digest.update(line)
            if n == through:
                break
    if through and account.n < through and not account.lost:
        raise ValueError(f"{name} has no sealed round {through}")
    return dict(account.report(), journal_sha256=digest.hexdigest())


def score(folder, through=None):
    if through is not None and (type(through) is not int or through <= 0):
        raise ValueError("through must be positive")
    paths = {}
    for path in sorted(folder.glob("career-*.jsonl")):
        m = NAMED.fullmatch(path.name)
        if not m or not path.is_file() or path.is_symlink():
            raise ValueError("expect regular, named career journals")
        paths[m[1]] = path
    if len(paths) < 2:
        raise ValueError("provide at least two career journals")
    lifetime = {k: _read(p, through) for k, p in paths.items()}
    n = min(v["rounds"] for v in lifetime.values())
    shared = {
        k: lifetime[k] if lifetime[k]["rounds"] == n else _read(p, n)
        for k, p in paths.items()
    }
    return dict(
        schema=SCHEMA,
        through=through,
        common_rounds=n,
        shared=shared,
        observed=lifetime,
    )


def render(report):
    sections = []
    for key, title in (
        ("shared", "Common rounds"),
        ("observed", "All observed rounds"),
    ):
        rows = []
        for seat, r in report[key].items():
            flags = []
            if r["identity_boundary_ore"]:
                flags.append(
                    f"{sum(r['identity_boundary_ore'].values())} across hull changes"
                )
            if r["inventory_gaps"]:
                flags.append("inventory gaps")
            if r["counter_mismatch_rounds"]:
                flags.append("ore discrepancy")
            if r["unmetered_rounds"]:
                flags.append(
                    "partial tokens" if r["tokens"] is not None else "unmetered"
                )
            used = sum(b["used_extra_at"] is not None for b in r["builds"])

            def number(n):
                return "—" if n is None else f"{n:,}"

            rows.append(
                f"<tr><th>{escape(seat)}</th><td>{r['rounds']}</td><td>{number(r['ore'])}</td>"
                f"<td>{number(r['sale_receipts'])}</td><td>{used} / {len(r['builds'])}</td>"
                f"<td>{number(r['tokens'])}</td><td>{number(r['ore_per_1000_tokens'])}</td>"
                f"<td>{r['wrong_kind']}</td><td>{r['last_state']}</td><td>{', '.join(flags)}</td></tr>"
            )
        sections.append(
            f"<h2>{title}</h2><div><table><tr><th>Captain</th><th>Rounds</th><th>Gross ore</th>"
            "<th>Sales</th><th>Extra hold used / builds</th><th>Tokens</th><th>Ore / 1k</th>"
            "<th>Wrong target type</th><th>Last state</th><th>Coverage</th></tr>"
            + "".join(rows)
            + "</table></div>"
        )
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8"><title>Bridge campaign</title>
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{margin:5%;color:#133842;background:#f4f5ec;font:16px/1.6 system-ui}
    div{overflow-x:auto}table{width:100%;border-spacing:0;text-align:right;background:white}
    th,td{padding:12px;border-bottom:1px solid #d1dfdf}tr:first-child{background:#123641;color:white}
    th:first-child{text-align:left}p{max-width:80ch}</style><body>
    <b>AVORION EVALS / BRIDGE</b><h1>Campaign ledger</h1>
    <p>Gross ore counts positive changes in named flagship ore. Receipts require a sale and matching credit gain.
    Each build counts once. Extra capacity counts only after a later load exceeds the previous limit.</p>"""
        + "".join(sections)
        + """
    <p>Wrong target type counts invalid orders naming a visible object outside the eligible scan list. Missing token readings are excluded. A dash means unavailable. A loss ends the observed career.
    Equal rounds may cover different amounts of time. Check results.json for per-tier observations, pressure,
    unmatched trades and counter discrepancies.</p></body></html>"""
    )


def main(argv=None):
    parser = argparse.ArgumentParser(prog="avorion-eval campaign", description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    test = sub.add_parser("score")
    test.add_argument("folder", type=Path)
    test.add_argument("--through", type=int)
    test.add_argument("--out", type=Path, required=True)
    check = sub.add_parser("verify")
    check.add_argument("folder", type=Path)
    check.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.op == "verify":
            saved = strict_json((args.report / "results.json").read_bytes())
            report = score(args.folder, saved["through"])
            if encode(report) != encode(saved):
                raise ValueError("campaign differs from original journals")
        else:
            report = score(args.folder, args.through)
            args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
            (args.out / "results.json").write_bytes(encode(report) + b"\n")
            (args.out / "report.html").write_text(render(report), encoding="utf-8")
        print(
            json.dumps(
                dict(
                    common_rounds=report["common_rounds"], seats=list(report["shared"])
                )
            )
        )
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        OSError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        print(f"campaign: {exc}", file=sys.stderr)
        return 2
