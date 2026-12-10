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

# Body shifts. Each step away from the archetype's default body moves these.
HEIGHT_UP = ["Jumping", "Sprint Speed", "Strength"]
HEIGHT_DOWN = ["Acceleration", "Agility", "Balance"]
WEIGHT_UP = ["Balance", "Jumping", "Strength"]
WEIGHT_DOWN = ["Acceleration", "Agility", "Sprint Speed"]
HEIGHT_CM_PER_STEP = 4
WEIGHT_KG_PER_STEP = 8

MAX_VALUE = 99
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
        )

    playstyles = {r["playstyle"]: _parse_reqs(r["requirements"]) for r in _read("playstyles.csv")}
    level_ap = {int(r["level"]): int(r["cumulative_ap"]) for r in _read("level_milestones.csv")}
    return Rules(archetypes, playstyles, level_ap, order)


def load_default_facilities() -> "Facilities":
    attrs, styles = {}, []
    for r in _read("facilities_default.csv"):
        if r["kind"] == "attribute":
            attrs[r["name"]] = int(r["value"])
        else:
            styles.append(r["name"])
    return Facilities(attrs, styles)


# --- Inputs -------------------------------------------------------------------

@dataclass
class Facilities:
    attributes: dict[str, int] = field(default_factory=dict)
    playstyles: list[str] = field(default_factory=list)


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
                  accelerate(final_vals, build.height), ps_status, spec_status, owned, slots, problems)


# --- Optimizer -----------------------------------------------------------------

def _point_value(final_value: int) -> float:
    """Each extra point is worth less once a stat is high. The steps sit where
    AP prices jump (90 and 93), which is why published builds park most stats
    at 89 and a few at 92."""
    if final_value <= 89:
        return 1.0
    if final_value <= 92:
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
                              f"Targets cost {required} AP; level {req.level} gives {budget} "
                              f"({required - budget} short)")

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
        new = dp.copy()
        pick = np.zeros(left + 1, dtype=np.int16)
        cost, value = 0, 0.0
        for k in range(1, max(0, top - cur) + 1):
            cost += point_cost(cur + k, a.tier)
            if cost > left:
                break
            value += w * _point_value(cur + k + bonus_total.get(n, 0))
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

    b = Build(req.archetype, req.level, req.height, req.weight, bought, chosen)
    res = evaluate(rules, profile, b)
    return OptimizeResult(True, b, res, required,
                          f"Targets cost {required} AP; {res.ap_budget - res.ap_spent} AP left unspent")


# --- Roles ("Defensive full-back Marauder", "Speed winger Spark", ...) ---------------

ROLE_DEFAULT = "role"  # use the role's own suggestion for body / AcceleRATE / Specialization


def load_roles() -> dict:
    import json
    with open(os.path.join(DATA_DIR, "roles.json")) as f:
        return json.load(f)


def role_names(roles: dict, archetype: str) -> list[str]:
    return [r["role"] for r in roles["archetypes"].get(archetype, [])]


def get_role(roles: dict, archetype: str, role: str) -> dict:
    for r in roles["archetypes"][archetype]:
        if r["role"] == role:
            return r
    raise KeyError(f"{archetype} has no role {role!r}")


def _tier_of(roles: dict, role: dict, attr: str) -> str:
    for t in ("primary", "secondary", "tertiary", "skip"):
        if attr in role.get(t, []):
            return t
    return "skip" if attr in roles["global"]["skip"] else "other"


def role_weights(rules: Rules, roles: dict, archetype: str, role: str) -> dict[str, float]:
    r = get_role(roles, archetype, role)
    return {a: roles["tiers"][_tier_of(roles, r, a)]["weight"] for a in rules.archetypes[archetype].attrs}


def role_floors(roles: dict, archetype: str, role: str) -> dict[str, int]:
    """Minimum FINAL values: the global ones plus the role's primary/secondary tiers."""
    r = get_role(roles, archetype, role)
    floors = dict(roles["global"]["floors"])
    for t in ("primary", "secondary"):
        f = roles["tiers"][t]["floor"]
        for a in r.get(t, []):
            floors[a] = max(floors.get(a, 0), f)
    return floors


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


@dataclass
class RoleBuild:
    role: str
    outcome: OptimizeResult
    height: int
    weight: int
    accelerate: str | None
    specialization: str | None
    floors: dict[str, int]
    playstyles: list[str]
    relaxed: list[str]  # what was eased to make it fit


def optimize_role(rules: Rules, profile: Profile, roles: dict, archetype: str, role: str,
                  height: int | None = None, weight: int | None = None, *,
                  playstyles: list[str] | None = None,
                  specialization: str | None = ROLE_DEFAULT, accelerate: str | None = ROLE_DEFAULT,
                  seed: int | None = None, spread: float = 0.35) -> RoleBuild:
    """Plan a level-70 build for a role. Height/weight None = the role's suggested body.
    With a seed, the role's priorities, minimums and PlayStyle picks are shuffled a
    little ('surprise me'), so each run is a different build that still fits the role."""
    arch = rules.archetypes[archetype]
    r = get_role(roles, archetype, role)
    rng = random.Random(seed)
    if height is None or weight is None:
        height, weight = role_body(rules, roles, archetype, role)
    if specialization == ROLE_DEFAULT:
        specialization = r.get("specialization")
    if specialization and specialization not in arch.specializations:
        specialization = None
    if accelerate == ROLE_DEFAULT:
        accelerate = r.get("accelerate")

    weights = role_weights(rules, roles, archetype, role)
    floors = role_floors(roles, archetype, role)
    primary = set(r.get("primary", []))
    owned = set(arch.signatures) | set(profile.facilities.playstyles)

    if seed is not None:
        weights = {a: w * math.exp(rng.gauss(0, spread)) for a, w in weights.items()}
        floors = {a: v + rng.randint(-3, 2) for a, v in floors.items()}

    if playstyles is None:
        pool = [p for p in reachable_playstyles(rules, archetype, r["playstyles"]) if p not in owned]
        if seed is not None:
            rng.shuffle(pool)
        playstyles = pool[:slots_for_level(MAX_LEVEL)]

    # A final value can't exceed cap + bonuses.
    mastery = mastery_bonus(rules, profile.archetype_levels)
    body = body_shift(arch, height, weight)
    def reach(a):
        return arch.attrs[a].cap + body.get(a, 0) + mastery.get(a, 0) + profile.facilities.attributes.get(a, 0)
    floors = {a: min(v, reach(a), MAX_VALUE) for a, v in floors.items() if a in arch.attrs}

    # If it doesn't fit, ease off in this order.
    steps = (["secondary minimums -2"] * 3 + ["primary minimums -2"] * 2
             + ["no AcceleRATE target", "no Specialization"])
    relaxed: list[str] = []
    ps = list(playstyles)
    while True:
        req = OptimizeRequest(archetype, height, weight, playstyles=ps, specialization=specialization,
                              final_targets=floors, weights=weights, accelerate=accelerate)
        out = optimize(rules, profile, req)
        if out.feasible:
            break
        # Impossible (not just expensive) targets go first, without touching the minimums.
        step = None
        if "short" not in out.message:
            if accelerate and (f"{accelerate} needs" in out.message):
                accelerate, step = None, f"no AcceleRATE target ({accelerate} can't work here)"
            elif specialization and specialization in out.message:
                specialization, step = None, f"no Specialization ({specialization} out of reach)"
            elif ps and any(p in out.message for p in ps):
                bad = next(p for p in ps if p in out.message)
                ps.remove(bad)
                step = f"dropped {bad} (out of reach)"
            elif "slots" in out.message and ps:
                step = f"dropped {ps.pop()}"
            if step:
                relaxed.append(step)
                continue
        while steps and step is None:
            cand = steps.pop(0)
            if cand.startswith("secondary") and any(a not in primary for a in floors):
                floors = {a: (v if a in primary else v - 2) for a, v in floors.items()}
                step = cand
            elif cand.startswith("primary") and any(a in primary for a in floors):
                floors = {a: (v - 2 if a in primary else v) for a, v in floors.items()}
                step = cand
            elif cand == "no AcceleRATE target" and accelerate:
                accelerate, step = None, cand
            elif cand == "no Specialization" and specialization:
                specialization, step = None, cand
        if step is None:
            if not ps:
                break
            step = f"dropped {ps.pop()}"
        relaxed.append(step)
    return RoleBuild(role, out, height, weight, accelerate, specialization, floors, ps, relaxed)
