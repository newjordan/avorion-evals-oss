"""Crash-safe append-only evidence journal with an event hash chain."""
from __future__ import annotations

import hashlib
import os
import pathlib
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from avorion_eval.adapters import strict_json
from .ids import uuid7
from .types import as_jsonable, canonical_json

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class JournalVerification:
    ok: bool
    events: int
    final_hash: str
    errors: tuple[str, ...] = ()


def _event_hash(record_without_hash: Mapping[str, Any]) -> str:
    encoded = canonical_json(record_without_hash).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def read_events(path: pathlib.Path | str) -> Iterable[dict[str, Any]]:
    with pathlib.Path(path).open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.endswith("\n"):
                raise ValueError(f"truncated journal line {line_number}")
            record = strict_json(line)
            if not isinstance(record, dict):
                raise ValueError(f"journal line {line_number} is not an object")
            yield record


def verify_journal(path: pathlib.Path | str) -> JournalVerification:
    previous = GENESIS_HASH
    errors: list[str] = []
    count = 0
    try:
        for count, record in enumerate(read_events(path), 1):
            expected_sequence = count - 1
            if type(record.get("sequence")) is not int or record["sequence"] != expected_sequence:
                errors.append(
                    f"event {count}: sequence {record.get('sequence')!r}, "
                    f"expected {expected_sequence}")
            if record.get("previous_hash") != previous:
                errors.append(f"event {count}: previous_hash mismatch")
            claimed = record.get("event_hash")
            unsigned = dict(record)
            unsigned.pop("event_hash", None)
            actual = _event_hash(unsigned)
            if claimed != actual:
                errors.append(f"event {count}: event_hash mismatch")
            previous = str(claimed or "")
        if count == 0:
            errors.append("empty journal")
    except (OSError, ValueError, RecursionError) as exc:
        errors.append(str(exc))
    return JournalVerification(
        ok=not errors,
        events=count,
        final_hash=previous,
        errors=tuple(errors),
    )


class EvidenceJournal:
    """Write one canonical JSON object and fsync it before returning.

    The writer will only resume an existing journal after verifying its entire
    chain. This makes a partial final line or manual edit fail closed.
    """

    def __init__(self, path: pathlib.Path | str) -> None:
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._sequence = 0
        self._previous_hash = GENESIS_HASH
        if self.path.exists() and self.path.stat().st_size:
            verification = verify_journal(self.path)
            if not verification.ok:
                raise ValueError(
                    "cannot append to invalid journal: "
                    + "; ".join(verification.errors))
            self._sequence = verification.events
            self._previous_hash = verification.final_hash

    @property
    def next_sequence(self) -> int:
        return self._sequence

    @property
    def head_hash(self) -> str:
        return self._previous_hash

    def append(self, event_type: str, payload: Any, *,
               episode_id: str | None = None,
               step_index: int | None = None) -> dict[str, Any]:
        if not event_type.strip():
            raise ValueError("event_type must not be empty")
        with self._lock:
            record: dict[str, Any] = {
                "event_id": uuid7(),
                "sequence": self._sequence,
                "event_type": event_type,
                "recorded_at_ns": time.time_ns(),
                "episode_id": episode_id,
                "step_index": step_index,
                "previous_hash": self._previous_hash,
                "payload": as_jsonable(payload),
            }
            record["event_hash"] = _event_hash(record)
            encoded = canonical_json(record) + "\n"
            flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
            descriptor = os.open(self.path, flags, 0o640)
            try:
                view = memoryview(encoded.encode("utf-8"))
                while view:
                    written = os.write(descriptor, view)
                    if not written:
                        raise OSError("incomplete journal write")
                    view = view[written:]
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            self._sequence += 1
            self._previous_hash = record["event_hash"]
            return record
