"""Bridge-compatible parsing for recorded decisions."""
import json
import re


def extract_json(text: str) -> dict | None:
    """Use the final complete object in a fenced reply or free text."""
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    candidates = [fence.group(1)] if fence else []
    candidates.append(text)
    for cand in candidates:
        decoder = json.JSONDecoder()
        last = None
        offset = 0
        while True:
            start = cand.find("{", offset)
            if start < 0:
                break
            try:
                value, end = decoder.raw_decode(cand, start)
            except json.JSONDecodeError:
                offset = start + 1
                continue
            if isinstance(value, dict):
                last = value
            offset = end
        if last is not None:
            return last
    return None
