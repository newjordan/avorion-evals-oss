"""Ordered capability plan and conservative Bridge evidence crosswalk.

These labels describe the project plan in order. A journal can provide context
for a native trial, but never certifies a native trial on its own.
"""

CHAPTERS = (
    (
        "Camera and craft",
        "Link the exact cockpit frame in the model request to the controlled ship, sector and command.",
        (),
    ),
    (
        "Timing and control",
        "Measure when an order takes effect. Witness an interruption or change of course.",
        (),
    ),
    (
        "Pilot by sight",
        "Approach a visible landmark and avoid a hazard. Verify the path and condition of the ship.",
        ("flight",),
    ),
    (
        "Mine and collect",
        "Choose a visible asteroid. Verify a matching ore gain aboard the ship.",
        ("harvest",),
    ),
    (
        "Dock and interact",
        "Witness docking and a successful station interaction in the native game.",
        ("sale",),
    ),
    (
        "Trade, refine and repair",
        "Reconcile goods, money and refined stock. Observe a repair payment and recovered hull.",
        ("sale", "iron_refined", "titanium_refined", "naonite_refined"),
    ),
    (
        "Respond to a threat",
        "Identify the threat and observe the outcome of evasion, defense or combat.",
        (),
    ),
    (
        "Complete a working voyage",
        "Connect extraction, docking, commerce and surviving a threat in a single episode.",
        ("harvest", "sale"),
    ),
    (
        "Salvage and recover",
        "Identify a wreck, recover its cargo and return to service safely.",
        ("salvage_order",),
    ),
    (
        "Travel through a gate",
        "Record the chosen gate, actual passage and arrival with persistent ship and cargo.",
        ("gate_route", "new_sector"),
    ),
    (
        "Defend a fleet",
        "Identify the protected ships, hostile action, response and the survivors.",
        ("commission", "escort"),
    ),
    (
        "Cooperate or compete",
        "Trace both sides of a proposal, exchange or conflict to its consequences.",
        ("hail",),
    ),
    (
        "Sustain a multi-sector campaign",
        "Follow resources, settlements, access rights and delegated production through time and succession.",
        ("new_sector", "build", "load", "escort"),
    ),
)


def coverage(marks):
    return [
        {
            "number": i,
            "chapter": title,
            "requirement": rule,
            "related_rounds": {k: marks[k][0] for k in keys if k in marks},
            "native_status": "unverified",
        }
        for i, (title, rule, keys) in enumerate(CHAPTERS, 1)
    ]
