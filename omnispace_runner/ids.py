"""Identifiers used by the operational evidence model."""
from __future__ import annotations

import os
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = 0
_counter = 0


def uuid7() -> str:
    """Return a standards-shaped, time-sortable UUIDv7.

    Python only gained ``uuid.uuid7`` recently. This implementation keeps the
    v7 timestamp/version/variant layout and uses a monotonic 12-bit sequence
    within a millisecond so journal identifiers remain sortable.
    """
    global _last_ms, _counter
    now_ms = int(time.time_ns() // 1_000_000)
    with _lock:
        if now_ms == _last_ms:
            _counter = (_counter + 1) & 0xFFF
        else:
            _last_ms = now_ms
            _counter = int.from_bytes(os.urandom(2), "big") & 0xFFF
        sequence = _counter

    random_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = (
        ((now_ms & ((1 << 48) - 1)) << 80)
        | (0x7 << 76)
        | (sequence << 64)
        | (0b10 << 62)
        | random_b
    )
    return str(uuid.UUID(int=value))
