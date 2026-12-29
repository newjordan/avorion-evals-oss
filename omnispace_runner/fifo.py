"""Atomic nonblocking command delivery to the Avorion server console."""
from __future__ import annotations

import os
import stat
from pathlib import Path


def send_command(path: Path, command: str) -> None:
    """Fail promptly on a stale/full FIFO; never wait indefinitely at open().

    Commands fit PIPE_BUF and use one write, so concurrent clients cannot
    interleave their arguments. Delivery is not evidence of engine execution.
    """
    fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
    try:
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):
            raise OSError(f"server console is not a FIFO: {path}")
        data = command.encode("utf-8")
        if len(data) > os.fpathconf(fd, "PC_PIPE_BUF"):
            raise OSError("server command exceeds atomic FIFO write limit")
        written = os.write(fd, data)
        if written != len(data):
            raise OSError("incomplete server command write")
    finally:
        os.close(fd)
