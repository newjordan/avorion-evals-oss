"""8x8 nonce/checksum fiducial used to join pixels to client proof."""
from __future__ import annotations

from io import BytesIO
import pathlib
from typing import Sequence


def encode_nonce(nonce: str) -> tuple[str, ...]:
    """Encode the protocol's 64-bit (16 hex character) nonce as eight rows."""
    normalized = nonce.lower()
    if len(normalized) != 16 or any(c not in "0123456789abcdef" for c in normalized):
        raise ValueError("frame nonce must contain exactly 16 hexadecimal characters")
    bits = f"{int(normalized, 16):064b}"
    return tuple(
        "".join("#" if bit == "1" else "." for bit in bits[offset:offset + 8])
        for offset in range(0, 64, 8)
    )


def decode_rows(rows: Sequence[str]) -> str:
    if len(rows) != 8 or any(
            len(row) != 8 or any(char not in ".#" for char in row)
            for row in rows):
        raise ValueError("fiducial must be eight rows of eight '.'/'#' cells")
    bits = "".join(
        "1" if char == "#" else "0" for row in rows for char in row)
    return f"{int(bits, 2):016x}"


def decode_image(
    path: pathlib.Path | str | BytesIO,
    *,
    left: int,
    top: int,
    cell_width: int,
    cell_height: int,
    foreground_is_bright: bool = True,
) -> str:
    """Decode cell-center luminance from a pinned HUD crop.

    Geometry is part of the protocol lock for a live build. The threshold is
    the midpoint between the darkest and brightest cell centers; a low-contrast
    crop fails rather than guessing.
    """
    from PIL import Image

    with Image.open(path) as source:
        if source.format != "PNG" or source.size != (1280, 720):
            raise ValueError("expected a 1280 by 720 PNG")
        image = source.convert("L")
    values: list[int] = []
    for row in range(8):
        for column in range(8):
            x = left + column * cell_width + cell_width // 2
            y = top + row * cell_height + cell_height // 2
            if not (0 <= x < image.width and 0 <= y < image.height):
                raise ValueError("fiducial crop falls outside frame")
            values.append(int(image.getpixel((x, y))))
    low, high = min(values), max(values)
    if high - low < 32:
        raise ValueError("fiducial crop has insufficient contrast")
    threshold = (low + high) / 2
    bits = [
        value >= threshold if foreground_is_bright else value < threshold
        for value in values
    ]
    rows = tuple(
        "".join("#" if bit else "." for bit in bits[offset:offset + 8])
        for offset in range(0, 64, 8)
    )
    return decode_rows(rows)


def frame_nonce(data: bytes) -> str:
    """Read the native 1280 by 720 evaluation HUD from the same bytes hashed."""
    return decode_image(BytesIO(data), left=1188, top=8, cell_width=10, cell_height=10)
