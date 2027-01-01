"""Target eligibility is evaluated against the scan shown before the order."""

TARGETS = {
    "mine": "asteroids",
    "salvage": "wrecks",
    "dock": "stations",
    "attack": "ships",
}
CHANNELS = ("asteroids", "ships", "stations", "gates", "friendlies", "loot", "wrecks")


class IneligibleTarget(ValueError):
    def __init__(self, receipt):
        self.receipt = receipt
        super().__init__(receipt["error"])


def diagnose(verb, target, scan):
    """Return None if eligible, otherwise a fixed vocabulary receipt without IDs."""
    eligible = [TARGETS[verb]]
    if verb == "attack":
        eligible.append("friendlies")
    visible = []
    complete = isinstance(scan, dict)
    for channel in CHANNELS:
        objects = scan.get(channel) if isinstance(scan, dict) else None
        if not isinstance(objects, list) or not all(
            isinstance(obj, dict) for obj in objects
        ):
            complete = False
            continue
        if any(obj.get("id") == target for obj in objects):
            visible.append(channel)
    if any(k in eligible for k in visible):
        return None
    expected = " or ".join("scan." + k for k in eligible)
    if not complete:
        # An omitted channel may have held a valid match. Never infer absence.
        code = "incomplete_scan"
        message = "Incomplete scan."
    elif visible:
        code = "wrong_kind"
        message = (
            "Target is visible in " + ", ".join("scan." + k for k in visible) + "."
        )
    else:
        code = "not_in_scan"
        message = "Target is absent from this scan."
    return {
        "code": code,
        "verb": verb,
        "visible_in": visible,
        "eligible_in": eligible,
        "error": f"{message} Use a current ID from {expected} for {verb}.",
    }
