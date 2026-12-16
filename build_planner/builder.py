"""
FC 27 Pro Clubs build engine: costs, final stats, PlayStyle checks, optimizer.

Rules data lives in builder_data/ (see its README for sources and checks).

Two numbers per attribute:
  build value = archetype start + points bought. Decides PlayStyles and
                Specializations, and the AP price of the next point.
  final value = build + body shift + masteries + facilities. What you play
                with, and what AcceleRATE is judged on.
"""
from __future__ import annotations

import csv
import math
import os
import random
from dataclasses import dataclass, field

import numpy as np

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "builder_data")

TIERS = ["cheapest", "cheap", "expensive", "most_expensive"]

# AP for one point, by the value being raised TO, per tier.
_COST_BANDS = [
    (60, (1, 1, 1, 2)), (63, (1, 1, 2, 3)), (66, (1, 2, 3, 4)), (69, (1, 2, 3, 5)),
    (74, (2, 3, 4, 6)), (79, (3, 4, 6, 8)), (84, (3, 5, 7, 10)), (89, (6, 8, 11, 15)),
    (92, (8, 11, 15, 20)), (94, (10, 15, 20, 25)), (95, (15, 20, 25, 30)),
    (96, (20, 25, 30, 35)), (97, (25, 30, 35, 40)), (98, (30, 35, 40, 45)), (99, (35, 40, 45, 50)),
]

# Mastery boosts by archetype level: (first attr, second attr) added at each milestone.
MASTERY_STEPS = [(10, (1, 1)), (30, (0, 2)), (55, (1, 1))]

# Regular PlayStyle slots open at these levels.
SLOT_LEVELS = [5, 15, 40, 55]
SIGNATURE_PLUS_LEVELS = [20, 55]  # Signature 1 / 2 turn into PlayStyle+ at these levels

# Body shifts. Each step away from the archetype's default body moves these.
HEIGHT_UP = ["Jumping", "Sprint Speed", "Strength"]
HEIGHT_DOWN = ["Acceleration", "Agility", "Balance"]
WEIGHT_UP = ["Balance", "Jumping", "Strength"]
WEIGHT_DOWN = ["Acceleration", "Agility", "Sprint Speed"]
HEIGHT_CM_PER_STEP = 4
WEIGHT_KG_PER_STEP = 8

MAX_VALUE = 99

# Skill Moves / Weak Foot: AP to reach each star, by price schedule.
# Checked against published totals for every outfield archetype (see tests).
STARS = ("Skill Moves", "Weak Foot")
STAR_COSTS = {
    "Skill Moves": {"normal": {3: 10, 4: 20, 5: 35}, "cheap": {3: 8, 4: 15, 5: 25}},
    "Weak Foot":   {"normal": {3: 20, 4: 35, 5: 50}, "cheap": {3: 15, 4: 25, 5: 40}},  # cheap 2->3 unconfirmed, unused
}


def star_cost(stat: str, tier: str, start: int, target: int) -> int:
    return sum(STAR_COSTS[stat][tier][s] for s in range(start + 1, target + 1))
MAX_LEVEL = 70  # the optimizer only plans max-level builds


def point_cost(value_to: int, tier: str) -> int:
    """AP to raise an attribute to value_to (from value_to - 1)."""
    t = TIERS.index(tier)
    for hi, costs in _COST_BANDS:
        if value_to <= hi:
            return costs[t]
    raise ValueError(f"value {value_to} above {MAX_VALUE}")


def raise_cost(start: int, target: int, tier: str) -> int:
    """AP to raise from start to target (0 if target <= start)."""
    return sum(point_cost(v, tier) for v in range(start + 1, target + 1))


def _parse_reqs(s: str) -> dict[str, int]:
    out = {}
    for part in s.split(";"):
        k, v = part.split("=")
        out[k.strip()] = int(v)
    return out


def _read(name):
    with open(os.path.join(DATA_DIR, name), newline="") as f:
        return list(csv.DictReader(f))


@dataclass
class Attr:
    name: str
    group: str
    start: int
    cap: int
    tier: str


@dataclass
class Archetype:
    name: str
    attrs: dict[str, Attr]
    default_height: int
    default_weight: int
    height_range: tuple[int, int] | None
    weight_range: tuple[int, int]
    signatures: list[str]
    mastery_attrs: tuple[str, str]
    specializations: dict[str, dict]  # name -> {playstyle_plus, reqs, published_ap}
    stars: dict[str, tuple[int, int, str]] = field(default_factory=dict)  # stat -> (start, max, tier)


@dataclass
class Rules:
    archetypes: dict[str, Archetype]
    playstyles: dict[str, dict[str, int]]
    level_ap: dict[int, int]
    attribute_order: list[str]


def load_rules() -> Rules:
    attr_rows = _read("archetype_attributes.csv")
    order = []
    by_arch: dict[str, dict[str, Attr]] = {}
    for r in attr_rows:
        a = Attr(r["attribute"], r["group"], int(r["start"]), int(r["cap"]), r["tier"])
        by_arch.setdefault(r["archetype"], {})[a.name] = a
        if a.name not in order:
            order.append(a.name)

    specs: dict[str, dict] = {}
    for r in _read("specializations.csv"):
        specs.setdefault(r["archetype"], {})[r["specialization"]] = {
            "playstyle_plus": r["playstyle_plus"],
            "reqs": _parse_reqs(r["requirements"]),
            "published_ap": int(r["published_ap"]),
            "confirmed": r["fully_confirmed"] == "True",
        }

    archetypes = {}
    for r in _read("archetypes.csv"):
        name = r["archetype"]
        hr = (int(r["height_min_cm"]), int(r["height_max_cm"])) if r["height_min_cm"] else None
        archetypes[name] = Archetype(
            name=name,
            attrs=by_arch[name],
            default_height=int(r["default_height_cm"]),
            default_weight=int(r["default_weight_kg"]),
            height_range=hr,
            weight_range=(int(r["weight_min_kg"]), int(r["weight_max_kg"])),
            signatures=[r["signature_1"], r["signature_2"]],
            mastery_attrs=(r["mastery_attr_1"], r["mastery_attr_2"]),
            specializations=specs.get(name, {}),
            stars={"Skill Moves": (int(r["sm_start"]), int(r["sm_max"]), r["sm_tier"]),
                   "Weak Foot": (int(r["wf_start"]), int(r["wf_max"]), r["wf_tier"])},
        )

    playstyles = {r["playstyle"]: _parse_reqs(r["requirements"]) for r in _read("playstyles.csv")}
    level_ap = {int(r["level"]): int(r["cumulative_ap"]) for r in _read("level_milestones.csv")}
    return Rules(archetypes, playstyles, level_ap, order)


FACILITY_BUDGET_MIN, FACILITY_BUDGET_MAX = 1_000_000, 2_500_000


@dataclass
class FacilityLevel:
    facility: str
    level: int
    cost: int                   # total cost of the facility at this level (not on top of the level below)
    boosts: dict[str, int]
    playstyle: str | None
    plus: bool                  # the PlayStyle is PlayStyle+ (gold)


def load_facility_catalog() -> dict[str, list[FacilityLevel]]:
    """facility -> its levels, [L1, L2, L3]."""
    cat: dict[str, list[FacilityLevel]] = {}
    for r in _read("facilities.csv"):
        cat.setdefault(r["facility"], []).append(FacilityLevel(
            r["facility"], int(r["level"]), int(r["cost"]),
            {r["stat1"]: int(r["boost1"]), r["stat2"]: int(r["boost2"])} if r["stat1"] != r["stat2"]
            else {r["stat1"]: int(r["boost1"]) + int(r["boost2"])},
            r["playstyle"] or None, r["plus"] == "1"))
    for levels in cat.values():
        levels.sort(key=lambda f: f.level)
    return cat


def club_cost(catalog: dict[str, list[FacilityLevel]], levels: dict[str, int]) -> int:
    return sum(catalog[f][lv - 1].cost for f, lv in levels.items() if lv and f in catalog)


def club_facilities(catalog: dict[str, list[FacilityLevel]], levels: dict[str, int]) -> "Facilities":
    """What a club's facility levels add up to. Boosts to the same attribute stack."""
    attrs: dict[str, int] = {}
    styles, plus = [], []
    for f, lv in levels.items():
        if not lv or f not in catalog:
            continue
        fl = catalog[f][lv - 1]
        for a, v in fl.boosts.items():
            attrs[a] = attrs.get(a, 0) + v
        if fl.playstyle and fl.playstyle not in styles:
            styles.append(fl.playstyle)
        if fl.playstyle and fl.plus and fl.playstyle not in plus:
            plus.append(fl.playstyle)
    return Facilities(attrs, styles, plus)


def load_default_club() -> tuple[int, dict[str, int]]:
    """Palace's budget and facility levels (the built-in default)."""
    budget, levels = FACILITY_BUDGET_MAX, {}
    for r in _read("facilities_default.csv"):
        if r["kind"] == "budget":
            budget = int(r["value"])
        elif r["kind"] == "level":
            levels[r["name"]] = int(r["value"])
    return budget, levels


def load_default_facilities() -> "Facilities":
    return club_facilities(load_facility_catalog(), load_default_club()[1])


# --- Inputs -------------------------------------------------------------------

@dataclass
class Facilities:
    attributes: dict[str, int] = field(default_factory=dict)
    playstyles: list[str] = field(default_factory=list)
    plus: list[str] = field(default_factory=list)  # facility PlayStyles that come as PlayStyle+


@dataclass
class Profile:
    """Things that carry across every build: other archetypes' levels, club facilities."""
    archetype_levels: dict[str, int] = field(default_factory=dict)
    facilities: Facilities = field(default_factory=Facilities)


@dataclass
class Build:
    archetype: str
    level: int
    height: int
    weight: int
    bought: dict[str, int] = field(default_factory=dict)  # points bought per attribute
    playstyles: list[str] = field(default_factory=list)   # chosen regular PlayStyles (slots)
    stars: dict[str, int] = field(default_factory=dict)     # Skill Moves / Weak Foot target stars
    spec_equip: dict = field(default_factory=dict)  # {"spec": name, "replaces": signature} when one is swapped in


# --- Level / AP ----------------------------------------------------------------

def ap_for_level(rules: Rules, level: int) -> tuple[int, bool]:
    """Total AP at a level, and whether it's exact (False = interpolated between milestones)."""
    pts = sorted(rules.level_ap.items())
    level = max(pts[0][0], min(level, pts[-1][0]))
    if level in rules.level_ap:
        return rules.level_ap[level], True
    if level > 55:  # 25 AP a level, 50 at 60/65/70
        ap = rules.level_ap[55] + sum(50 if l % 5 == 0 else 25 for l in range(56, level + 1))
        return ap, True
    for (l0, a0), (l1, a1) in zip(pts, pts[1:]):
        if l0 < level < l1:
            return round(a0 + (a1 - a0) * (level - l0) / (l1 - l0)), False
    raise AssertionError


def slots_for_level(level: int) -> int:
    return sum(level >= l for l in SLOT_LEVELS)


# --- Bonuses -------------------------------------------------------------------

def _steps(diff: int, per_step: int) -> int:
    return math.ceil(abs(diff) / per_step)


def body_shift(arch: Archetype, height: int, weight: int) -> dict[str, int]:
    out: dict[str, int] = {}
    dh = height - arch.default_height
    dw = weight - arch.default_weight
    hs, ws = _steps(dh, HEIGHT_CM_PER_STEP), _steps(dw, WEIGHT_KG_PER_STEP)
    sign_h = 1 if dh > 0 else -1
    sign_w = 1 if dw > 0 else -1
    if dh:
        for a in HEIGHT_UP:
            out[a] = out.get(a, 0) + sign_h * hs
        for a in HEIGHT_DOWN:
            out[a] = out.get(a, 0) - sign_h * hs
    if dw:
        for a in WEIGHT_UP:
            out[a] = out.get(a, 0) + sign_w * ws
        for a in WEIGHT_DOWN:
            out[a] = out.get(a, 0) - sign_w * ws
    return {k: v for k, v in out.items() if v}


def mastery_bonus(rules: Rules, archetype_levels: dict[str, int]) -> dict[str, int]:
    out: dict[str, int] = {}
    for name, lvl in archetype_levels.items():
        arch = rules.archetypes.get(name)
        if not arch:
            continue
        first, second = arch.mastery_attrs
        for need, (b1, b2) in MASTERY_STEPS:
            if lvl >= need:
                out[first] = out.get(first, 0) + b1
                out[second] = out.get(second, 0) + b2
    return {k: v for k, v in out.items() if v}


# --- Evaluate a build ----------------------------------------------------------

@dataclass
class Result:
    build_values: dict[str, int]
    final_values: dict[str, int]
    bonuses: dict[str, dict[str, int]]   # attr -> {"body": n, "mastery": n, "facilities": n}
    ap_spent: int
    ap_budget: int
    ap_exact: bool
    accelerate: str
    playstyles: dict[str, dict]          # name -> {"met": bool, "missing": {attr: pts}, "ap_needed": n}
    specializations: dict[str, dict]
    owned_playstyles: list[str]          # signatures + facility + chosen-and-met
    slots: int
    problems: list[str]
    stars: dict[str, int] = field(default_factory=dict)
    star_ap: int = 0


def accelerate(final: dict[str, int], height: int) -> str:
    agi, strg, acc = final["Agility"], final["Strength"], final["Acceleration"]
    if height <= 182 and agi >= 65 and agi - strg >= 10 and acc >= 80:
        return "Explosive"
    if height >= 185 and strg >= 65 and strg - agi >= 4 and acc >= 40:
        return "Lengthy"
    return "Controlled"


def _threshold_status(arch: Archetype, build_vals: dict[str, int], reqs: dict[str, int]) -> dict:
    missing, ap, reachable = {}, 0, True
    for a, need in reqs.items():
        have = build_vals[a]
        if have < need:
            missing[a] = need - have
            if need > arch.attrs[a].cap:
                reachable = False
            else:
                ap += raise_cost(have, need, arch.attrs[a].tier)
    return {"met": not missing, "missing": missing, "ap_needed": ap, "reachable": reachable}


def evaluate(rules: Rules, profile: Profile, build: Build, cap_bonuses: bool = False) -> Result:
    """cap_bonuses: if True, bonuses can't push a stat over its archetype cap (unconfirmed rule)."""
    arch = rules.archetypes[build.archetype]
    problems = []
    body = body_shift(arch, build.height, build.weight)
    mastery = mastery_bonus(rules, profile.archetype_levels)
    fac = profile.facilities.attributes

    build_vals, final_vals, bonuses, spent = {}, {}, {}, 0
    for name, a in arch.attrs.items():
        b = build.bought.get(name, 0)
        if b < 0:
            problems.append(f"{name}: negative points")
            b = 0
        bv = a.start + b
        if bv > a.cap:
            problems.append(f"{name}: {bv} is over its cap of {a.cap}")
        spent += raise_cost(a.start, min(bv, MAX_VALUE), a.tier)
        bon = {"body": body.get(name, 0), "mastery": mastery.get(name, 0), "facilities": fac.get(name, 0)}
        fv = bv + sum(bon.values())
        fv = min(fv, a.cap if cap_bonuses else MAX_VALUE)
        build_vals[name], final_vals[name] = bv, fv
        bonuses[name] = {k: v for k, v in bon.items() if v}

    stars, star_ap = {}, 0
    for stat, (st0, mx, tier) in arch.stars.items():
        v = int(build.stars.get(stat, st0))
        if not st0 <= v <= mx:
            problems.append(f"{stat}: {v}★ is outside {st0}★–{mx}★ for {arch.name}")
            v = min(max(v, st0), mx)
        stars[stat] = v
        star_ap += star_cost(stat, tier, st0, v)
    spent += star_ap

    budget, exact = ap_for_level(rules, build.level)
    if spent > budget:
        problems.append(f"Spent {spent} AP but level {build.level} only gives {budget}")

    slots = slots_for_level(build.level)
    chosen = [p for p in build.playstyles if p not in arch.signatures]
    if len(chosen) > slots:
        problems.append(f"{len(chosen)} PlayStyles chosen but level {build.level} only has {slots} slots")

    ps_status = {name: _threshold_status(arch, build_vals, reqs) for name, reqs in rules.playstyles.items()}
    spec_status = {name: {**_threshold_status(arch, build_vals, s["reqs"]), "playstyle_plus": s["playstyle_plus"]}
                   for name, s in arch.specializations.items()}

    owned = list(arch.signatures) + [p for p in profile.facilities.playstyles if p not in arch.signatures]
    for p in chosen:
        if p in ps_status and ps_status[p]["met"] and p not in owned:
            owned.append(p)
        elif p in ps_status and not ps_status[p]["met"]:
            problems.append(f"{p} chosen but requirements not met")

    return Result(build_vals, final_vals, bonuses, spent, budget, exact,
                  accelerate(final_vals, build.height), ps_status, spec_status, owned, slots, problems,
                  stars, star_ap)


# --- Optimizer -----------------------------------------------------------------

def _point_value(final_value: int, full_to: int = 89) -> float:
    """Each extra point is worth less once a stat passes full_to. Default 89
    because AP prices jump at 90 and 93, which is why published builds park
    most stats at 89 and a few at 92."""
    if final_value <= full_to:
        return 1.0
    if final_value <= max(full_to, 92):
        return 0.6
    return 0.25


def default_weights(arch: Archetype) -> dict[str, float]:
    """What the archetype is 'for', read from its caps: a high cap means EA meant it to go there."""
    return {n: max(0.0, a.cap - 80) / 19 for n, a in arch.attrs.items()}


def varied_weights(arch: Archetype, base: dict[str, float] | None = None, spread: float = 0.5,
                   seed: int | None = None) -> dict[str, float]:
    """Archetype-sensible weights with random noise, for 'surprise me' builds."""
    rng = random.Random(seed)
    base = base or default_weights(arch)
    return {n: w * math.exp(rng.gauss(0, spread)) for n, w in base.items()}


@dataclass
class OptimizeRequest:
    archetype: str
    height: int
    weight: int
    level: int = MAX_LEVEL
    playstyles: list[str] = field(default_factory=list)       # regular PlayStyles to unlock
    specialization: str | None = None
    final_targets: dict[str, int] = field(default_factory=dict)  # e.g. {"Sprint Speed": 90} on final value
    weights: dict[str, float] | None = None                    # priorities for leftover AP
    accelerate: str | None = None                              # "Explosive" / "Lengthy" / None
    full_value_to: dict[str, int] = field(default_factory=dict)  # per attr; see _point_value
    spare_ceiling: dict[str, int] = field(default_factory=dict)  # spare AP never takes these past this final value
    stars: dict[str, int] = field(default_factory=dict)  # Skill Moves / Weak Foot to buy first


@dataclass
class OptimizeResult:
    feasible: bool
    build: Build | None
    result: Result | None
    required_ap: int
    message: str


def _min_points(arch, bonus_total, req: OptimizeRequest, rules: Rules) -> tuple[dict[str, int], list[str]]:
    """Fewest points per attribute to meet every hard target. Returns (points, errors)."""
    need: dict[str, int] = {}
    errors = []

    def want_build(a, value, why):
        at = arch.attrs[a]
        if value > at.cap:
            errors.append(f"{why} needs {a} {value}, but {arch.name} caps it at {at.cap}")
            return
        need[a] = max(need.get(a, 0), value - at.start)

    for p in req.playstyles:
        if p in arch.signatures:
            continue
        for a, v in rules.playstyles[p].items():
            want_build(a, v, p)
    if req.specialization:
        for a, v in arch.specializations[req.specialization]["reqs"].items():
            want_build(a, v, req.specialization)
    for a, v in req.final_targets.items():
        want_build(a, v - bonus_total.get(a, 0), f"Final {a} {v}")
    return {a: max(0, n) for a, n in need.items()}, errors


def optimize(rules: Rules, profile: Profile, req: OptimizeRequest) -> OptimizeResult:
    arch = rules.archetypes[req.archetype]
    budget, _ = ap_for_level(rules, req.level)
    star_targets = {}
    for stat, (st0, mx, tier) in arch.stars.items():
        v = min(max(int(req.stars.get(stat, st0)), st0), mx)
        star_targets[stat] = v
        budget -= star_cost(stat, tier, st0, v)  # stars come out of the same AP
    slots = slots_for_level(req.level)
    chosen = [p for p in req.playstyles if p not in arch.signatures
              and p not in profile.facilities.playstyles]
    if len(chosen) > slots:
        return OptimizeResult(False, None, None, 0,
                              f"{len(chosen)} PlayStyles need slots but level {req.level} has {slots}")

    body = body_shift(arch, req.height, req.weight)
    mastery = mastery_bonus(rules, profile.archetype_levels)
    bonus_total = {a: body.get(a, 0) + mastery.get(a, 0) + profile.facilities.attributes.get(a, 0)
                   for a in arch.attrs}

    req_eff = OptimizeRequest(**{**req.__dict__, "playstyles": chosen})
    base, errors = _min_points(arch, bonus_total, req_eff, rules)

    # AcceleRATE: hold the stat that could break it at its minimum, and make the
    # other one clear it.
    locked: set[str] = set()
    if req.accelerate == "Explosive":
        if req.height > 182:
            errors.append("Explosive needs height 182 cm or under")
        locked.add("Strength")
        s_final = arch.attrs["Strength"].start + base.get("Strength", 0) + bonus_total["Strength"]
        agi_need = max(65, s_final + 10) - bonus_total["Agility"]
        acc_need = 80 - bonus_total["Acceleration"]
        for a, v in (("Agility", agi_need), ("Acceleration", acc_need)):
            if v > arch.attrs[a].cap:
                errors.append(f"Explosive needs {a} beyond {arch.name}'s cap")
            base[a] = max(base.get(a, 0), v - arch.attrs[a].start)
    elif req.accelerate == "Lengthy":
        if req.height < 185:
            errors.append("Lengthy needs height 185 cm or over")
        locked.add("Agility")
        a_final = arch.attrs["Agility"].start + base.get("Agility", 0) + bonus_total["Agility"]
        str_need = max(65, a_final + 4) - bonus_total["Strength"]
        if str_need > arch.attrs["Strength"].cap:
            errors.append(f"Lengthy needs Strength beyond {arch.name}'s cap")
        base["Strength"] = max(base.get("Strength", 0), str_need - arch.attrs["Strength"].start)
        acc_need = 40 - bonus_total["Acceleration"]
        base["Acceleration"] = max(base.get("Acceleration", 0), acc_need - arch.attrs["Acceleration"].start)
    base = {a: max(0, n) for a, n in base.items()}

    if errors:
        return OptimizeResult(False, None, None, 0, "; ".join(errors))

    required = sum(raise_cost(arch.attrs[a].start, arch.attrs[a].start + n, arch.attrs[a].tier)
                   for a, n in base.items())
    if required > budget:
        return OptimizeResult(False, None, None, required,
                              f"those settings need {required} AP but only {budget} is available after stars "
                              f"({required - budget} short). Lower a priority or two")

    # Spend what's left: multiple-choice knapsack over attributes, exact via DP on AP.
    weights = req.weights or default_weights(arch)
    left = budget - required
    NEG = -1e18
    dp = np.full(left + 1, NEG)
    dp[0] = 0.0
    choice = []  # per attribute: array of chosen extra points at each spend level
    # Zero-weight stats ("skip") never get extra points, even to soak up spare AP.
    names = [n for n in arch.attrs if n not in locked and weights.get(n, 0.0) > 0]
    for n in names:
        a = arch.attrs[n]
        w = weights.get(n, 0.0)
        cur = a.start + base.get(n, 0)
        # Points past 99 final are wasted, so stop there.
        top = min(a.cap, MAX_VALUE - bonus_total.get(n, 0))
        if n in req.spare_ceiling:
            top = min(top, req.spare_ceiling[n] - bonus_total.get(n, 0))
        new = dp.copy()
        pick = np.zeros(left + 1, dtype=np.int16)
        cost, value = 0, 0.0
        for k in range(1, max(0, top - cur) + 1):
            cost += point_cost(cur + k, a.tier)
            if cost > left:
                break
            value += w * _point_value(cur + k + bonus_total.get(n, 0), req.full_value_to.get(n, 89))
            cand = np.full(left + 1, NEG)
            cand[cost:] = dp[:left + 1 - cost] + value
            better = cand > new
            new[better] = cand[better]
            pick[better] = k
        dp = new
        choice.append(pick)

    # Best total value; among ties prefer spending more (fewer wasted AP).
    best = float(dp.max())
    spend = int(np.flatnonzero(dp >= best - 1e-9).max())
    extra = {}
    for n, pick in zip(reversed(names), reversed(choice)):
        k = int(pick[spend])
        if k:
            extra[n] = k
            cur = arch.attrs[n].start + base.get(n, 0)
            spend -= raise_cost(cur, cur + k, arch.attrs[n].tier)
    bought = {a: base.get(a, 0) + extra.get(a, 0) for a in arch.attrs}
    bought = {a: v for a, v in bought.items() if v}

    b = Build(req.archetype, req.level, req.height, req.weight, bought, chosen, dict(star_targets))
    res = evaluate(rules, profile, b)
    return OptimizeResult(True, b, res, required,
                          f"Targets cost {required} AP; {res.ap_budget - res.ap_spent} AP left unspent")


# --- Priorities + role presets ----------------------------------------------------
#
# The optimizer is driven by priority sliders (Pace, Dribbling, Passing, ...),
# each Off..Max. Roles are just presets for those sliders plus a suggested body,
# AcceleRATE, Specialization and PlayStyle pool.

ROLE_DEFAULT = "role"  # use the role's own suggestion for body / AcceleRATE / Specialization


def load_roles() -> dict:
    import json
    with open(os.path.join(DATA_DIR, "roles.json")) as f:
        return json.load(f)


def categories(roles: dict) -> dict[str, list[str]]:
    """Slider name -> every stat it covers (key, core, then light)."""
    return {c: list(v["key"]) + v["core"] + v["light"] for c, v in roles["categories"].items()}


def level_names(roles: dict) -> list[str]:
    return [l["name"] for l in roles["levels"]]


def role_names(roles: dict, archetype: str) -> list[str]:
    return [r["role"] for r in roles["archetypes"].get(archetype, [])]


def get_role(roles: dict, archetype: str, role: str) -> dict:
    for r in roles["archetypes"][archetype]:
        if r["role"] == role:
            return r
    raise KeyError(f"{archetype} has no role {role!r}")


def role_body(rules: Rules, roles: dict, archetype: str, role: str) -> tuple[int, int]:
    arch = rules.archetypes[archetype]
    h, w = get_role(roles, archetype, role).get("body") or (arch.default_height, arch.default_weight)
    if arch.height_range:
        h = min(max(h, arch.height_range[0]), arch.height_range[1])
    w = min(max(w, arch.weight_range[0]), arch.weight_range[1])
    return h, w


def reachable_playstyles(rules: Rules, archetype: str, pool: list[str]) -> list[str]:
    arch = rules.archetypes[archetype]
    return [p for p in pool if p in rules.playstyles
            and all(v <= arch.attrs[a].cap for a, v in rules.playstyles[p].items())]


def priority_settings(roles: dict, priorities: dict[str, int], extra: dict[str, int] | None = None,
                      archetype: str | None = None, downplay: list[str] | None = None):
    """Slider positions -> (floors, weights, full_value_to, tags) per attribute.

    key stats: the ones people push hard; at Max their minimum is the stat's own
    target (pace 97, Agility 93, ...). core stats get the level's minimum. light
    stats only get spare AP, at reduced weight and never valued past ~84.
    extra = single-stat minimums on top (role targets), even if the slider is Off.
    downplay = stats the role cares less about (a CB's Dribbling): treated as lower
    priority within their group, so no minimum and only leftover points.
    tags[attr] = (slider level, "key" | "core" | "light" | "extra") for easing order.
    """
    floors, weights, full_to, tags = {}, {}, {}, {}
    light_cfg = roles.get("light", {"weight_factor": 0.5, "full_value_to_max": 84})
    # Some archetypes aim higher at Max (e.g. strikers' Finishing 95 instead of 93).
    key_override = roles.get("max_targets_by_archetype", {}).get(archetype or "", {})
    for cat, g in roles["categories"].items():
        lv = int(priorities.get(cat, 0))
        L = roles["levels"][lv]
        for a, target in g["key"].items():
            target = key_override.get(a, target)
            weights[a] = L["key_weight"]
            kf = target if L["key_floor"] == "stat" else L["key_floor"]
            if kf is not None:
                floors[a] = kf
            kfull = min(99, target + 2) if L["key_full_value_to"] == "stat" else L["key_full_value_to"]
            full_to[a] = kfull
            tags[a] = (lv, "key")
        for a in g["core"]:
            weights[a] = L["weight"]
            full_to[a] = L["full_value_to"]
            if L["floor"] is not None:
                floors[a] = L["floor"]
            tags[a] = (lv, "core")
        for a in g["light"]:
            weights[a] = L["weight"] * light_cfg["weight_factor"]
            full_to[a] = min(L["full_value_to"] - 10, light_cfg["full_value_to_max"])
            tags[a] = (lv, "light")
    for a in downplay or []:
        if a in tags and tags[a][1] != "light":
            lv = tags[a][0]
            L = roles["levels"][lv]
            weights[a] = L["weight"] * light_cfg["weight_factor"]
            full_to[a] = min(L["full_value_to"] - 10, light_cfg["full_value_to_max"])
            floors.pop(a, None)
            tags[a] = (lv, "light")
    # Baseline minimums (Stamina 80) on every build: a floor only, no extra share of spare AP.
    for a, v in roles.get("baseline", {}).items():
        if floors.get(a, 0) < v:
            floors[a] = v
            full_to[a] = max(full_to.get(a, 0), v)
            tags[a] = (max(tags.get(a, (0,))[0], 2), tags.get(a, (0, "core"))[1] if a in tags else "core")
    # Minimums that follow a slider for some archetypes (midfielders' Stamina 80 -> 85).
    for a, sc in roles.get("scaled_minimums", {}).items():
        if sc.get("archetypes") == "all" or archetype in sc.get("archetypes", []):
            v = sc["levels"][int(priorities.get(sc["group"], 0))]
            if floors.get(a, 0) < v:
                floors[a] = v
                full_to[a] = max(full_to.get(a, 0), v)
                tags[a] = (max(tags.get(a, (0,))[0], 2), tags.get(a, (0, "core"))[1])
    for a, v in (extra or {}).items():
        floors[a] = max(floors.get(a, 0), v)
        weights[a] = max(weights.get(a, 0), 0.8)
        full_to[a] = max(full_to.get(a, 0), v)
        tags[a] = (max(tags.get(a, (0,))[0], 4), "extra")
    return floors, weights, full_to, tags


@dataclass
class PlanResult:
    outcome: OptimizeResult
    height: int
    weight: int
    accelerate: str | None
    specialization: str | None
    floors: dict[str, int]
    playstyles: list[str]
    relaxed: list[str]  # what was eased to make it fit
    spikes: list[str] = field(default_factory=list)  # 'surprise me' stats pushed to an extreme


def optimize_priorities(rules: Rules, profile: Profile, roles: dict, archetype: str,
                        priorities: dict[str, int], height: int, weight: int, *,
                        extra: dict[str, int] | None = None, downplay: list[str] | None = None,
                        stars: dict[str, int] | None = None,
                        playstyles: list[str] | None = None, playstyle_pool: list[str] | None = None,
                        specialization: str | None = None, accelerate: str | None = None,
                        seed: int | None = None, spread: float = 0.3) -> PlanResult:
    """Plan a level-70 build from priority sliders.

    Off = no points in that group (unless a chosen PlayStyle/Specialization needs
    one). Higher levels set a minimum final value for every stat in the group and
    a bigger share of spare AP. With a seed, it varies the build within those
    settings: different stats inside each group get the spare AP, minimums move
    by a point or two (never below the level's), and PlayStyles are picked at
    random from ones the settings support.
    """
    arch = rules.archetypes[archetype]
    rng = random.Random(seed)
    floors, weights, full_to, tags = priority_settings(roles, priorities, extra, archetype, downplay)
    level_of = {a: t[0] for a, t in tags.items()}
    if specialization and specialization not in arch.specializations:
        specialization = None

    mastery = mastery_bonus(rules, profile.archetype_levels)
    body = body_shift(arch, height, weight)
    lim = roles.get("limits", {})
    max_final, no_limit = lim.get("max_final", MAX_VALUE), set(lim.get("no_limit", []))

    def reach(a):
        top = min(MAX_VALUE, arch.attrs[a].cap + body.get(a, 0) + mastery.get(a, 0)
                  + profile.facilities.attributes.get(a, 0))
        return top if a in no_limit else min(top, max_final)

    spikes: list[str] = []
    if seed is not None:
        weights = {a: (w * math.exp(rng.gauss(0, spread)) if w > 0 else 0.0) for a, w in weights.items()}
        floors = {a: v + rng.randint(-1, 2) for a, v in floors.items()}
        # Push one or two stats from the high-priority groups to an extreme.
        cands = [a for a, (lv, kind) in tags.items() if lv >= 4 and kind in ("key", "core") and a in arch.attrs]
        for a in rng.sample(cands, k=min(len(cands), rng.choice([1, 2]))):
            top = reach(a)
            floors[a] = max(floors.get(a, 0), top - rng.randint(0, 2))
            weights[a] = max(weights.get(a, 0), 1.6)
            full_to[a] = 99
            spikes.append(a)

    owned = set(arch.signatures) | set(profile.facilities.playstyles)
    if playstyles is None:
        # Only PlayStyles whose stats the sliders actually care about (Medium or higher).
        pool = playstyle_pool if playstyle_pool is not None else list(rules.playstyles)
        # Light stats (Jumping, Heading, ...) don't count: a Medium Physical slider
        # shouldn't quietly buy Jumping 80 for Precision Header.
        def supported(a):
            lv, kind = tags.get(a, (0, "none"))
            return lv >= 2 and kind != "light"
        pool = [p for p in reachable_playstyles(rules, archetype, pool) if p not in owned
                and all(supported(a) for a in rules.playstyles[p])]
        if seed is not None:
            rng.shuffle(pool)
        playstyles = pool[:slots_for_level(MAX_LEVEL)]

    floors = {a: min(v, reach(a)) for a, v in floors.items() if a in arch.attrs}

    # Easing order when it doesn't fit: core minimums from the lowest slider up,
    # then key minimums the same way, and only then the Max targets (pace 97 etc).
    # Leftover AP: light stats stop at their full value; nothing but pace goes past max_final.
    ceiling = {a: max_final for a in arch.attrs if a not in no_limit}
    # Lower-priority stats (Stamina, Jumping, ...) stop at their minimum / full value, even
    # when a role target set it: a Stamina 85 target means 85, not 85 plus leftovers.
    light_names = {a for g in roles["categories"].values() for a in g["light"]}
    for a in light_names:
        if a in ceiling and a in full_to:
            ceiling[a] = min(ceiling[a], max(full_to[a], floors.get(a, 0)))
    steps = ([("core", lv) for lv in (2, 3, 4, 5) for _ in range(2)]
             + [("key", lv) for lv in (2, 3, 4) for _ in range(2)]
             + [("key", 5)] * 4 + [("acc", None), ("spec", None)])
    relaxed: list[str] = []
    ps = list(playstyles)
    names = level_names(roles)
    # Minimums that easing never goes below (pace 90): other stats give way first.
    protect = {a: min(floors[a], v) for a, v in roles.get("protected_minimums", {}).items() if a in floors}
    while True:
        req = OptimizeRequest(archetype, height, weight, playstyles=ps, specialization=specialization,
                              final_targets=floors, weights=weights, accelerate=accelerate,
                              full_value_to=full_to, stars=dict(stars or {}),
                              spare_ceiling=ceiling)
        out = optimize(rules, profile, req)
        if out.feasible:
            break
        step = None
        if "short" not in out.message:  # impossible, not just expensive: drop the culprit
            if accelerate and f"{accelerate} needs" in out.message:
                accelerate, step = None, f"no AcceleRATE target ({accelerate} can't work here)"
            elif specialization and specialization in out.message:
                specialization, step = None, f"no Specialization ({specialization} out of reach)"
            elif ps and any(p in out.message for p in ps):
                bad = next(p for p in ps if p in out.message)
                ps.remove(bad)
                step = f"dropped {bad} (out of reach)"
        while step is None and steps:
            kind, lv = steps.pop(0)
            if kind in ("core", "key"):
                hit = [a for a in floors if tags.get(a, (None, None)) == (lv, kind)
                       or (kind == "core" and tags.get(a, (None, None))[0] == lv and tags[a][1] == "extra")]
                hit = [a for a in hit if floors[a] - 2 >= protect.get(a, 0)]
                if hit:
                    floors = {a: (v - 2 if a in hit else v) for a, v in floors.items()}
                    step = f"{names[lv]} {'top stats' if kind == 'key' else 'minimums'} -2"
            elif kind == "acc" and accelerate:
                accelerate, step = None, "no AcceleRATE target"
            elif kind == "spec" and specialization:
                specialization, step = None, "no Specialization"
        if step is None:
            if not ps:
                break
            step = f"dropped {ps.pop()}"
        relaxed.append(step)
    return PlanResult(out, height, weight, accelerate, specialization, floors, ps, relaxed, spikes)


def summarize_relaxed(relaxed: list[str]) -> str:
    """['Medium minimums -2', 'Medium minimums -2', 'no Specialization'] -> 'Medium minimums -4, no Specialization'."""
    import re
    totals: dict[str, int] = {}
    other: list[str] = []
    for r in relaxed:
        m = re.fullmatch(r"(.+) -(\d+)", r)
        if m:
            totals[m.group(1)] = totals.get(m.group(1), 0) + int(m.group(2))
        elif r not in other:
            other.append(r)
    return ", ".join([f"{k} -{v}" for k, v in totals.items()] + other)


def optimize_role(rules: Rules, profile: Profile, roles: dict, archetype: str, role: str,
                  height: int | None = None, weight: int | None = None, *,
                  playstyles: list[str] | None = None,
                  specialization: str | None = ROLE_DEFAULT, accelerate: str | None = ROLE_DEFAULT,
                  seed: int | None = None) -> PlanResult:
    """A role preset: its sliders, body, AcceleRATE, Specialization and PlayStyle pool."""
    r = get_role(roles, archetype, role)
    if height is None or weight is None:
        height, weight = role_body(rules, roles, archetype, role)
    return optimize_priorities(
        rules, profile, roles, archetype, r["priorities"], height, weight,
        extra=r.get("extra"), downplay=r.get("downplay"), playstyles=playstyles, playstyle_pool=r.get("playstyles"),
        specialization=r.get("specialization") if specialization == ROLE_DEFAULT else specialization,
        accelerate=r.get("accelerate") if accelerate == ROLE_DEFAULT else accelerate,
        seed=seed)


# --- Smart unlock ----------------------------------------------------------------

@dataclass
class UnlockResult:
    bought: dict[str, int]
    added: dict[str, int]      # points added to meet the requirements
    removed: dict[str, int]    # points taken back to pay for them
    lost: list[str]            # PlayStyles / minimums that had to give way (empty if none)
    ap_left: int


def smart_unlock(rules: Rules, profile: Profile, build: Build, target: str, roles: dict | None = None,
                 priorities: dict[str, int] | None = None, extra: dict[str, int] | None = None,
                 downplay: list[str] | None = None) -> UnlockResult:
    """Meet a Specialization's (or PlayStyle's) requirements, then take points back from
    the stats the priorities care least about until the build fits the AP budget again.

    Each step removes the point that costs the least 'value' per AP refunded, the
    reverse of how the optimizer spends. Requirements of the target, the build's slotted
    PlayStyles, protected minimums (pace 90) and the priorities' minimums are kept; if that's
    impossible they give way in reverse order and are listed in `lost`.
    """
    arch = rules.archetypes[build.archetype]
    reqs = (arch.specializations[target]["reqs"] if target in arch.specializations
            else rules.playstyles[target])
    bought = {a: v for a, v in build.bought.items() if v > 0}
    added = {}
    for a, need in reqs.items():
        cur = arch.attrs[a].start + bought.get(a, 0)
        if cur < need:
            bought[a] = need - arch.attrs[a].start
            added[a] = need - cur

    if roles and priorities is not None:
        floors, weights, full_to, _ = priority_settings(roles, priorities, extra, build.archetype, downplay)
        protect = dict(roles.get("protected_minimums", {}))
    else:
        floors, weights, full_to, protect = {}, default_weights(arch), {}, {}
    base_res = evaluate(rules, profile, Build(**{**build.__dict__, "bought": bought}))
    final, budget = dict(base_res.final_values), base_res.ap_budget
    over = base_res.ap_spent - budget

    keep_ps = {}
    for p in build.playstyles:
        for a, v in rules.playstyles.get(p, {}).items():
            keep_ps[a] = max(keep_ps.get(a, 0), v)

    def candidates(level):
        out = []
        for a, at in arch.attrs.items():
            b = bought.get(a, 0)
            if b <= 0:
                continue
            bv = at.start + b
            if bv - 1 < reqs.get(a, 0):
                continue  # never undo the thing we're unlocking
            if level < 3 and bv - 1 < keep_ps.get(a, 0):
                continue
            if level < 2 and final[a] - 1 < protect.get(a, 0):
                continue
            if level < 1 and final[a] - 1 < floors.get(a, 0):
                continue
            refund = point_cost(bv, at.tier)
            loss = weights.get(a, 0.0) * _point_value(final[a], full_to.get(a, 89))
            short = floors.get(a, 0) - (final[a] - 1)
            if short > 0:  # below its minimum: spread the shortfall instead of gutting one stat
                loss = max(loss, 0.5) * (1 + short)
            out.append((loss / refund, -final[a], a))
        return out

    removed, lost, level = {}, [], 0
    while over > 0:
        c = candidates(level)
        if not c:
            if level >= 3:
                break
            level += 1
            continue
        _, _, a = min(c)
        at = arch.attrs[a]
        over -= point_cost(at.start + bought[a], at.tier)
        bought[a] -= 1
        final[a] -= 1
        removed[a] = removed.get(a, 0) + 1
        if not bought[a]:
            del bought[a]
    # The last point taken back can overshoot; spend what's left on the most useful stats.
    lim = (roles or {}).get("limits", {})
    max_final, no_limit = lim.get("max_final", MAX_VALUE), set(lim.get("no_limit", []))
    while over < 0:
        best = None
        for a, at in arch.attrs.items():
            bv = at.start + bought.get(a, 0)
            if bv >= at.cap or (a not in no_limit and final[a] >= max_final) or weights.get(a, 0) <= 0:
                continue
            cost = point_cost(bv + 1, at.tier)
            if cost > -over:
                continue
            gain = weights[a] * _point_value(final[a] + 1, full_to.get(a, 89))
            if floors.get(a, 0) > final[a]:
                gain *= 2
            if best is None or gain / cost > best[0]:
                best = (gain / cost, a, cost)
        if best is None:
            break
        _, a, cost = best
        bought[a] = bought.get(a, 0) + 1
        final[a] += 1
        over += cost
        if removed.get(a):
            removed[a] -= 1
            if not removed[a]:
                del removed[a]
        else:
            added[a] = added.get(a, 0) + 1
    if level and over <= 0:
        # Only report what actually broke.
        chk = evaluate(rules, profile, Build(**{**build.__dict__, "bought": bought}))
        lost = [p for p in build.playstyles if p in chk.playstyles and not chk.playstyles[p]["met"]]
        lost += [f"{a} {chk.final_values[a]}" for a, v in protect.items() if chk.final_values[a] < v]
        if level >= 1:
            lost += [f"{a} {chk.final_values[a]} (min {v})" for a, v in floors.items()
                     if chk.final_values[a] < v and a not in protect]
    return UnlockResult(bought, added, removed, lost, -over)
