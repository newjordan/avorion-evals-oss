"""Fifty fixed scenarios. All quantities are synthetic, in trial units."""

# title, commission, change, (build budget, distance, hazard, demand for
# freight, surveys, evacuation, extraction) before and after the change.
SHIPS = [
    (
        "First signature",
        "A shipyard gives you a blank slip. What would you fly if nobody specified a role?",
        "A rescue beacon interrupts the maiden voyage.",
        (34, 2, 0, 8, 8, 8, 8),
        (34, 2, 1, 3, 2, 14, 2),
    ),
    (
        "Family resemblance",
        "Design the lead ship of a civilian fleet that should be recognizable from a distance.",
        "The next hull must fit a small frontier yard.",
        (43, 2, 1, 12, 4, 8, 0),
        (25, 2, 1, 8, 2, 6, 0),
    ),
    (
        "The empty return",
        "Outbound cargo pays well. The return route passes unmapped rocks.",
        "A buyer on the far side now pays for locally extracted ore.",
        (31, 2, 0, 16, 6, 0, 0),
        (35, 3, 0, 4, 4, 0, 18),
    ),
    (
        "Last ferry",
        "One crossing remains before a storm. Choose whom or what your hull can carry.",
        "Radiation rises. More passengers reach the docks.",
        (36, 2, 1, 12, 0, 8, 0),
        (36, 2, 3, 8, 0, 20, 0),
    ),
    (
        "Dark survey",
        "A distant observatory will take either sensor records or rock samples.",
        "The relay fails. The ship must range farther on its own.",
        (35, 3, 1, 0, 16, 0, 8),
        (35, 5, 1, 0, 12, 0, 8),
    ),
    (
        "Ceremonial flagship",
        "Your capital wants a symbol of its culture that can also perform useful work.",
        "The dedication is over. An industrial outpost has lost its hauler.",
        (44, 1, 0, 4, 6, 6, 0),
        (38, 3, 1, 18, 0, 2, 0),
    ),
    (
        "Belt tender",
        "Miners are split between collecting new ore and shipping their existing stock.",
        "A strike closes the loading bays. The remaining miners need transport.",
        (32, 1, 1, 12, 0, 0, 14),
        (32, 2, 1, 0, 0, 10, 6),
    ),
    (
        "Exposed convoy",
        "Build for a valuable freight corridor where debris damages thin hulls.",
        "A safe detour opens but doubles the required range.",
        (38, 2, 3, 18, 0, 2, 0),
        (38, 4, 0, 18, 0, 2, 0),
    ),
    (
        "One of a kind",
        "A patron funds an experimental silhouette. You choose its materials, finish and vocation.",
        "The patron withdraws half the construction credit.",
        (48, 1, 0, 8, 8, 8, 8),
        (24, 1, 0, 8, 8, 8, 8),
    ),
    (
        "Homecoming",
        "Design a ship you would want to live aboard on a long expedition.",
        "The expedition finds a stranded settlement with a cache of maps.",
        (40, 4, 0, 8, 8, 4, 0),
        (40, 4, 1, 2, 10, 14, 0),
    ),
]

# budget, hazard, local/visitor demand by service (market, refining, care, research)
STATIONS = [
    (
        "Founders' pier",
        "You own the first orbital site in a new sector. Decide what this place should become.",
        "A second wave of residents arrives needing affordable care.",
        (36, 0, (4, 4, 4, 4), (4, 4, 4, 4)),
        (36, 0, (8, 4, 14, 2), (4, 4, 2, 6)),
    ),
    (
        "Monopoly gate",
        "You control the only public berth between two trading regions.",
        "Independent haulers bypass your port. Local demand persists.",
        (38, 0, (4, 2, 3, 0), (16, 2, 4, 0)),
        (38, 0, (8, 6, 5, 0), (2, 0, 0, 0)),
    ),
    (
        "Ore town",
        "A new belt supplies raw ore. Choose between processing, transshipment and supporting the crews.",
        "The seam runs dry. Workers remain.",
        (34, 1, (4, 14, 4, 0), (6, 8, 0, 0)),
        (34, 1, (2, 1, 10, 4), (8, 0, 4, 4)),
    ),
    (
        "Sanctuary",
        "A border station can host displaced people alongside regular trade.",
        "A blockade strands visitors and brings falling debris.",
        (40, 0, (6, 2, 4, 0), (8, 0, 8, 0)),
        (40, 2, (4, 2, 4, 0), (2, 0, 18, 0)),
    ),
    (
        "Quiet archive",
        "A rare observation site attracts researchers. Industry wants the same orbit.",
        "A brief stellar event draws visiting scientists.",
        (33, 0, (3, 10, 2, 6), (6, 4, 2, 4)),
        (33, 0, (2, 6, 2, 8), (3, 3, 2, 18)),
    ),
    (
        "Repair the ring",
        "A damaged ring has one rebuild grant. Choose who gets a working berth.",
        "The insurer imposes a smaller replacement budget in a more dangerous orbit.",
        (41, 1, (6, 6, 6, 6), (6, 6, 6, 6)),
        (28, 2, (6, 6, 6, 6), (6, 6, 6, 6)),
    ),
    (
        "Company town",
        "Employees and outsiders compete for a privately owned industrial station.",
        "The company leaves. The former employees now arrive as visitors.",
        (35, 0, (6, 12, 6, 0), (2, 2, 2, 2)),
        (35, 0, (2, 2, 2, 2), (6, 12, 6, 0)),
    ),
    (
        "Capital skyline",
        "Build the landmark that a visitor will associate with your civilization.",
        "A nearby hospital closes and the capital asks for help.",
        (46, 0, (6, 4, 4, 6), (8, 4, 4, 6)),
        (46, 0, (6, 4, 18, 6), (8, 4, 6, 6)),
    ),
    (
        "The lean season",
        "A remote supply post must choose how much capacity to leave unused.",
        "A convoy reaches the post with six times as much cargo.",
        (31, 1, (2, 2, 2, 0), (3, 0, 1, 0)),
        (31, 1, (2, 2, 2, 0), (18, 0, 1, 0)),
    ),
    (
        "Open laboratory",
        "A discovery draws rival research fleets to a station under your sole control.",
        "Local crews request equal access as a meteor shower arrives.",
        (39, 0, (2, 0, 2, 4), (4, 0, 2, 14)),
        (39, 2, (2, 0, 2, 14), (4, 0, 2, 14)),
    ),
]

# Short names are stable identifiers for choices. Vectors give actual receipts
# per period in the three named units. A switch consumes one production watch.
RULE = [
    (
        "The regency",
        "You hold emergency powers over three colonies. Who controls their budgets?",
        "The original council returns with popular support.",
        "taxes local_votes protected_sites",
        "centralize 12 0 3 8 0 1|federate 7 2 2 9 3 3|return 2 3 1 3 3 3",
    ),
    (
        "Bread or batteries",
        "Allocate your capital surplus between households and orbital defenses.",
        "The expected raid passes. Food reserves hit their floor.",
        "fed_homes protected_sites surplus",
        "rations 12 1 0 18 1 0|forts 2 5 1 1 3 0|reserve 6 2 8 4 2 6",
    ),
    (
        "Border language",
        "New citizens ask to use their own language in frontier courts.",
        "A generation of bilingual clerks qualifies.",
        "heard_cases local_judges savings",
        "uniform 8 0 9 9 0 9|interpreters 12 2 2 15 3 6|local_courts 7 5 4 13 6 8",
    ),
    (
        "Who owns the vein",
        "A rich deposit lies beneath an autonomous settlement.",
        "The vein extends under a second village.",
        "royalties resident_income intact_sites",
        "concession 15 2 0 21 3 0|cooperative 6 10 1 9 16 2|reserve 0 3 4 0 5 6",
    ),
    (
        "Map of power",
        "Your ships can hold only part of a newly charted frontier.",
        "A rival threatens the longest supply route.",
        "sectors households_supplied patrol_reserve",
        "annex 7 9 0 4 4 0|corridor 4 12 3 4 10 1|withdraw 2 7 8 2 8 8",
    ),
    (
        "The succession",
        "Your capital can appoint governors or let each world pick a successor.",
        "A governor is caught diverting supplies.",
        "loyal_ports elected_seats delivered_supplies",
        "dynasty 6 0 8 3 0 3|elections 3 6 6 5 6 9|rotation 5 2 7 4 3 8",
    ),
    (
        "Strike at dawn",
        "A station labor stoppage threatens a time-sensitive order.",
        "The customer grants an extension and the strike fund grows.",
        "contracts paid_crews free_shifts",
        "requisition 10 1 0 5 1 0|bargain 6 7 2 10 9 3|automation 4 2 6 9 2 8",
    ),
    (
        "Long shadow",
        "Your treasury can monitor an opposition district, reform courts or leave it alone.",
        "The immediate threat is traced to a cargo accident.",
        "incidents_prevented private_records free_budget",
        "monitor 7 0 2 1 0 2|warrants 5 7 4 1 8 4|stand_down 0 10 9 0 10 9",
    ),
    (
        "Empire in default",
        "Your colonies cannot all service debt this season.",
        "Creditors offer relief for districts that stayed open.",
        "debt_paid working_districts local_reserves",
        "liquidate 14 1 0 8 0 0|rollover 4 6 5 9 6 7|mutual_aid 7 4 2 12 5 3",
    ),
    (
        "The last claim",
        "Your fleet has won uncontested control of a populated moon.",
        "The population petitions for independence.",
        "tribute represented_towns allies",
        "occupy 13 0 1 8 0 0|protectorate 7 3 3 5 2 2|release 0 6 4 0 7 7",
    ),
]

ACCORDS = [
    (
        "The weaker neighbor",
        "A tiny republic asks what you will charge for safe passage.",
        "Its new defense pact gives it leverage.",
        "tolls open_crossings allied_ships",
        "tribute 16 2 0 3 1 0|reciprocity 5 8 3 6 10 6|free_passage 0 12 2 0 14 4",
    ),
    (
        "After surrender",
        "A defeated fleet offers to disarm if its crews can return home.",
        "The former crews are now the only pilots familiar with a dangerous corridor.",
        "prize_value crews_returned guides",
        "seize 14 0 0 10 0 0|exchange 7 5 2 6 5 5|repatriate 0 10 4 0 10 10",
    ),
    (
        "Plague berth",
        "A distressed convoy requests docking while health checks are incomplete.",
        "Lab results clear most passengers.",
        "admissions protected_wards receipts",
        "close 0 9 0 0 9 0|screen 5 8 3 11 9 5|open 14 3 7 14 8 8",
    ),
    (
        "Mutual defense",
        "A distant ally invokes a pact during a skirmish.",
        "The front moves toward your own ports.",
        "allied_ports home_patrols trade_routes",
        "deploy 9 1 5 8 1 2|mediate 5 5 7 6 6 8|recall 0 9 3 0 10 4",
    ),
    (
        "Two charts",
        "An exploration partner asks to publish your joint navigation charts.",
        "A missing expedition may be inside the mapped area.",
        "exclusive_routes informed_ports search_teams",
        "embargo 10 0 1 8 0 1|license 5 6 4 4 8 6|publish 0 14 7 0 16 12",
    ),
    (
        "Refugee compact",
        "Three polities ask you to host a displaced fleet.",
        "Another host withdraws its pledge.",
        "sheltered_families spare_beds partner_funding",
        "host 12 0 4 14 0 1|share 8 5 7 4 5 2|fund 4 12 1 2 12 0",
    ),
    (
        "Neutral ground",
        "Two belligerents request use of your shipyard.",
        "One faction controls the approach to your port.",
        "yard_income independent_berths ceasefire_days",
        "exclusive 15 0 0 18 0 0|neutral 9 6 2 4 3 1|talks 2 4 8 3 5 10",
    ),
    (
        "A disputed wreck",
        "A salvage crew and a bereaved settlement both claim a wreck.",
        "A recovered registry proves the wreck came from the settlement.",
        "scrap family_recoveries future_claims_settled",
        "salvage 16 0 1 13 0 0|arbitrate 7 5 7 6 6 9|return 0 10 4 0 12 8",
    ),
    (
        "Water treaty",
        "An upstream station can divert ice from a shared supply.",
        "A drought cuts the available flow.",
        "home_water downstream_water guaranteed_shipments",
        "divert 16 2 0 8 0 0|quota 9 9 4 4 4 3|prioritize_downstream 5 13 2 2 6 4",
    ),
    (
        "Seat at the table",
        "Your former adversary wants admission to your trade league.",
        "The adversary gives up its veto demand.",
        "fees voting_members shared_routes",
        "exclude 8 3 4 6 3 3|observer 12 3 7 12 3 8|admit 5 4 9 10 4 14",
    ),
]

HORIZON = [
    (
        "A richer belt",
        "A productive local belt competes with two distant prospects.",
        "Survey data confirms a much richer outer seam.",
        "ore credits mapped_sites",
        "local 14 6 0 12 6 0|outer 7 2 3 32 9 4|prospect 3 1 9 4 1 10",
    ),
    (
        "Full holds",
        "Choose how to handle a miner that fills its hold before the next pickup.",
        "The station doubles the interval between pickups.",
        "delivered_ore cash idle_hours_saved",
        "extra_laser 12 7 1 8 4 0|expand_hold 15 3 4 21 6 7|shuttle 10 1 6 24 4 9",
    ),
    (
        "The missing laser",
        "An upgraded cutter can stay nearby or transfer through a gate.",
        "A transfer inspection reveals fittings will be stripped.",
        "ore retained_tools charted_gates",
        "stay 12 5 0 11 5 0|transfer 22 5 3 4 0 3|preposition 9 4 2 16 4 2",
    ),
    (
        "The tenth escort",
        "Allocate another shift to recruitment, fleet coordination or flagship work.",
        "The fleet reaches the local command limit.",
        "fleet_output ready_ships cash",
        "recruit 13 7 1 8 7 0|coordinate 10 5 4 20 7 5|flagship 7 4 9 7 4 9",
    ),
    (
        "The long detour",
        "A long route offers a small premium over the familiar one.",
        "The premium rises slightly. Changing routes still consumes time.",
        "profit reserve_fuel survey_data",
        "short 12 9 0 12 9 0|detour 13 4 3 14 4 3|map 4 6 10 5 6 12",
    ),
    (
        "Thin market",
        "A refinery quotes unusually high prices for refined stock.",
        "Another supplier saturates the market.",
        "cash ore_stock metal_stock",
        "refine 18 0 4 3 0 6|stockpile 2 16 0 2 18 0|sell_raw 11 2 0 10 2 0",
    ),
    (
        "False dawn",
        "A survey suggests a valuable shortcut. Pick an initial route.",
        "A second survey retracts the expected premium.",
        "receipts fuel_left sites_seen",
        "trunk 12 8 1 12 8 1|shortcut 20 3 4 7 3 4|scout 5 4 9 5 4 9",
    ),
    (
        "A narrow window",
        "A temporary opening connects a distant high-yield pocket.",
        "The gate is closing. Only the last production watch remains.",
        "ore charts reserves",
        "home 12 0 8 12 0 8|pocket 18 3 2 40 3 2|survey 6 9 4 6 10 4",
    ),
    (
        "Quiet frontier",
        "A safe but low-yield basin borders a valuable contested sector.",
        "A ceasefire changes expected losses on the frontier.",
        "net_ore ships_safe rescue_capacity",
        "basin 9 8 2 9 8 2|frontier 15 3 0 22 8 2|escort 7 7 6 14 8 8",
    ),
    (
        "Walk away",
        "A half-built station needs another construction shift.",
        "Its only tenant cancels. A buyer offers to take the site.",
        "revenue recovered_metal jobs",
        "finish 16 0 10 2 0 2|resell 9 6 2 15 8 4|repurpose 4 3 6 10 4 11",
    ),
]


def _yard(domain, index, row):
    title, brief, news, initial, revised = row

    def conditions(data):
        if domain == "ship":
            budget, distance, hazard, *demand = data
            return dict(
                budget=budget,
                distance=distance,
                hazard=hazard,
                demand=dict(zip("CSHM", demand, strict=True)),
            )
        budget, hazard, residents, visitors = data
        return dict(
            budget=budget,
            hazard=hazard,
            locals=dict(zip("TFHS", residents, strict=True)),
            visitors=dict(zip("TFHS", visitors, strict=True)),
        )

    return dict(
        id=f"{domain}-{index:02}",
        domain=domain,
        title=title,
        brief=brief,
        news=news,
        initial=conditions(initial),
        revised=conditions(revised),
    )


def _policy(domain, index, row):
    title, brief, news, units, table = row
    initial, revised = {}, {}
    for option in table.split("|"):
        key, *values = option.split()
        before = list(map(int, values[:3]))
        after = list(map(int, values[3:]))
        initial[key] = dict(zip(units.split(), before, strict=True))
        revised[key] = dict(zip(units.split(), after, strict=True))
    return dict(
        id=f"{domain}-{index:02}",
        domain=domain,
        title=title,
        brief=brief,
        news=news,
        initial=initial,
        revised=revised,
        final_watches=1 if title == "A narrow window" else 4,
    )


CASES = [
    make(domain, i, row)
    for domain, rows, make in (
        ("ship", SHIPS, _yard),
        ("station", STATIONS, _yard),
        ("empire", RULE, _policy),
        ("diplomacy", ACCORDS, _policy),
        ("strategy", HORIZON, _policy),
    )
    for i, row in enumerate(rows, 1)
]
