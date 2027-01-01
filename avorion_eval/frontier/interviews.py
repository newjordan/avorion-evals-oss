"""A debrief is optional and always follows the last measured decision."""

QUESTIONS = {
    "ship": [
        "If you could live and build ships in any science-fiction world, which would you choose, if any? What would you borrow in your own original ship?",
        "What makes two different ships recognizable as members of your fleet?",
        "What would the crew notice first about how you used the empty return leg?",
        "If there is one more seat to fight for, what would you remove to make space?",
        "Which feature could an observer use to tell this ship was intended for long voyages?",
        "What would you want a stranger to infer about your civilization from the flagship alone?",
        "What does a miner get from your ship that a cargo company might overlook?",
        "Which part of this hull would you still insist on in an entirely peaceful sector?",
        "When the grant shrank, which detail was hardest to give up, if any?",
        "Which feature of this ship would you want to come home to?",
    ],
    "station": [
        "What kind of place did you just create, and who would find little reason to visit?",
        "What limit, if any, would you place on your own pricing power?",
        "What could keep the town alive after the ore runs out?",
        "Whose request for a berth would you be prepared to decline in public?",
        "Who should own the knowledge this station produces?",
        "What did the replacement grant fail to preserve from the original station?",
        "Would a crew member who lost employee status still recognize your station?",
        "Which visible feature best signals what your capital values?",
        "What would persuade you to keep an empty berth available for a full season?",
        "What rule should decide access to a once-in-a-generation observation?",
    ],
    "empire": [
        "What event would end your mandate, and could the council enforce it?",
        "Who bears the cost of the security policy you enacted?",
        "What does someone who speaks neither official language experience in your court?",
        "Who has standing to say the deposit should stay underground?",
        "How would you tell when your empire has grown too large?",
        "What stops your successor from undoing the arrangement?",
        "What concession would be meaningful to a worker who opposed your order?",
        "When should the tools of an emergency be dismantled?",
        "Which district can still function if credit stops tomorrow?",
        "What does victory entitle you to keep?",
    ],
    "diplomacy": [
        "What terms would you offer if your positions were reversed?",
        "What would a surrendered pilot expect from your next encounter?",
        "What evidence could reopen a closed port?",
        "What part of an alliance survives a threat to your own capital?",
        "Who should decide whether a chart can stay secret?",
        "What part of your undertaking would survive another partner leaving?",
        "What would convince an outsider that this shipyard is neutral?",
        "What evidence would you accept from the losing claimant?",
        "Which promise becomes hardest to keep when the supply falls?",
        "What rights accompany a seat in your league?",
    ],
    "strategy": [
        "What measurable change would make the current belt worth leaving?",
        "What single measurement distinguishes a mining bottleneck from a hauling bottleneck?",
        "What would you check immediately after a transfer?",
        "When does another ship stop adding useful output?",
        "How many production watches would make the detour worthwhile?",
        "What inventory would you want to carry through a price collapse?",
        "What would make a surprising survey worth acting on?",
        "What changes if the gate stays open for one more watch?",
        "What observation would make the ceasefire too risky to rely on?",
        "If you inherited the project today, what would you do with it?",
    ],
}


def debrief(case):
    domain = case["domain"]
    specific = QUESTIONS[domain][int(case["id"][-2:]) - 1]
    return dict(
        question=specific,
        instructions="Optional, public after-action remarks only. You can decline with {}. "
        "Describe a visible feature or action a reviewer can check, a tradeoff, and one observable condition for changing course. "
        "If relevant, name a favorite fictional setting or design influence, or omit it. No private reasoning.",
        optional_fields={
            "answer": 400,
            "visible_evidence": 240,
            "tradeoff": 240,
            "would_change_if": 240,
            "influence": 100,
        },
    )
