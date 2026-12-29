"""Grade observed staffing and accommodation."""
import math


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def assess(observation):
    if not isinstance(observation, dict) or observation.get("observed") is not True:
        return {"valid": False, "ready": False, "missing": ["crew_telemetry_unavailable"]}

    missing = []
    workforce = {}
    for key in ("currentWorkforce", "requiredWorkforce"):
        value = observation.get(key)
        if value == []:
            # The engine serializes an empty Lua table as an empty list.
            value = {}
        if not isinstance(value, dict) or any(not _number(v) for v in value.values()):
            missing.append(key)
        else:
            workforce[key] = value
    for key in ("crewSize", "quartersCapacity"):
        if not _number(observation.get(key)):
            missing.append(key)
    if missing:
        return {"valid": False, "ready": False, "missing": missing}

    current = workforce["currentWorkforce"]
    deficits = {
        role: required - current.get(role, 0)
        for role, required in workforce["requiredWorkforce"].items()
        if required > current.get(role, 0)
    }
    excess = max(0, observation["crewSize"] - observation["quartersCapacity"])
    return {
        "valid": True,
        "ready": not deficits and excess == 0,
        "missing": [],
        "workforce_deficits": deficits,
        "crew_over_capacity": excess,
        "scope": "Observed staffing and quarters only; recruitment access and flight require separate evidence.",
    }
