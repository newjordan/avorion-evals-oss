"""Project the observed runtime for the strict First Ship start signature."""


def runtime_state(state, sector):
    ship = state.get("ship") or {}
    scan = state.get("scan") or {}
    contact_keys = ("id", "pos", "lowMat", "mineable", "hull", "maxHull", "faction")
    ship_keys = ("id", "pos", "hull", "maxHull", "cargo", "cargoMax",
                 "resourcesByMaterial", "credits", "velocity")
    contacts = {}
    for kind in ("asteroids", "ships", "stations", "friendlies", "wrecks", "loot"):
        rows = ({key: item.get(key) for key in contact_keys} for item in scan.get(kind, []))
        contacts[kind] = sorted(rows, key=lambda item: str(item["id"]))
    return {
        "sector": list(sector),
        "ship": {key: ship.get(key) for key in ship_keys},
        "contacts": contacts,
    }
