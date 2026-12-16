"""How much each facility level is worth, in AP saved, on our role presets.

Each role preset is optimized at level 70 with no facilities and no masteries.
Then, for every facility level:

- Attribute boosts: a +b boost on an attribute the build buys means its last b
  points don't need buying (but never below a PlayStyle / Specialization
  threshold the build relies on, since those count bought points only). The value
  is what those points cost at that attribute's price tier, times how much the
  role cares about the stat (1 for its key/core stats, LIGHT_FACTOR for stats it
  only tops up with spare AP, 0 for stats in no group it uses). Boosting an
  attribute the build doesn't buy is worth 0.
- PlayStyle: level-70 role builds clear nearly every PlayStyle threshold anyway
  (re-optimizing a role without one of its PlayStyles costs ~0 AP to get it back),
  so the AP to unlock one isn't a useful price. What a facility PlayStyle really
  gives is a slot: one more PlayStyle than the 4 regular slots allow. That has no
  AP price, so it's a set value, PS_AP (adjustable), for each role that wants it
  (it's in the role's PlayStyle list and isn't one of its Signatures), plus any AP
  it would still cost to unlock. PlayStyle+ (gold) can't be bought at all, so it
  counts PLUS_FACTOR times.

The headline number is the average over all role presets (a club's facilities
apply to every player in it), weighted so defence, midfield and attack count
equally and the most-played archetypes (KEY_ARCHETYPES) count double, and AP
per 100k of cost.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import builder as B

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

PLUS_FACTOR = 1.5
# Rating a club's facilities: defence, midfield and attack count equally; inside each, the
# most-played archetypes (two per group) count double; an archetype's presets share its weight.
POSITION_GROUPS = {"Defence": ["Marauder", "Boss", "Progressor"],
                   "Midfield": ["Disruptor", "Recycler", "Maestro", "Creator"],
                   "Attack": ["Spark", "Magician", "Finisher", "Target"]}
KEY_ARCHETYPES = {"Boss", "Marauder", "Maestro", "Creator", "Spark", "Magician"}
KEY_WEIGHT = 2.0


def role_weights(rbs: list["RoleBuild"]) -> list[float]:
    """Weight of each build in an average (sums to 1)."""
    group_of = {a: g for g, archs in POSITION_GROUPS.items() for a in archs}
    n_roles: dict[str, int] = {}
    for rb in rbs:
        n_roles[rb.archetype] = n_roles.get(rb.archetype, 0) + 1
    aw = {a: KEY_WEIGHT if a in KEY_ARCHETYPES else 1.0 for a in n_roles}
    g_sum: dict[str, float] = {}
    for a, w in aw.items():
        g_sum[group_of.get(a, a)] = g_sum.get(group_of.get(a, a), 0) + w
    n_groups = len(g_sum)
    return [aw[rb.archetype] / g_sum[group_of.get(rb.archetype, rb.archetype)] / n_roles[rb.archetype] / n_groups
            for rb in rbs]
PS_AP = 75  # what one more PlayStyle a role wants is worth, in AP


@dataclass
class RoleBuild:
    archetype: str
    role: str
    build: B.Build
    result: B.Result
    pool: list[str]
    weights: dict[str, float] | None = None  # how much the role cares about each stat (None = all fully)


@dataclass
class FacilityValue:
    facility: str
    level: int
    cost: int
    stat_ap: float                    # average AP saved from the boosts
    ps_ap: float                      # average AP the PlayStyle is worth
    by_role: dict[str, float] = field(default_factory=dict)  # "Archetype · role" -> AP

    @property
    def total(self) -> float:
        return self.stat_ap + self.ps_ap

    @property
    def per_100k(self) -> float:
        return self.total / (self.cost / 100_000)


def role_builds(rules: B.Rules, roles: dict) -> list[RoleBuild]:
    prof = B.Profile()
    out = []
    for arch_name, rs in roles["archetypes"].items():
        arch = rules.archetypes[arch_name]
        for r in rs:
            plan = B.optimize_role(rules, prof, roles, arch_name, r["role"])
            bv = plan.outcome.result.build_values
            build = B.Build(arch_name, B.MAX_LEVEL, plan.height, plan.weight,
                            {a: v - arch.attrs[a].start for a, v in bv.items() if v > arch.attrs[a].start},
                            list(plan.playstyles), dict(plan.outcome.result.stars))
            out.append(RoleBuild(arch_name, r["role"], build, B.evaluate(rules, prof, build),
                                 list(r.get("playstyles") or []), stat_weights(roles, arch_name, r)))
    return out


LIGHT_FACTOR = 0.5  # a stat the role only tops up with spare AP (Stamina, Crossing for a CB, ...)


def stat_weights(roles: dict, archetype: str, role: dict) -> dict[str, float]:
    """1 for stats in the role's groups (key/core, or a role target), LIGHT_FACTOR for light
    stats, 0 for stats in a group the role has Off or in no group (Att. Position, Volleys...)."""
    _, _, _, tags = B.priority_settings(roles, role["priorities"], role.get("extra"), archetype, role.get("downplay"))
    return {a: (0.0 if lv == 0 and kind != "extra" else LIGHT_FACTOR if kind == "light" else 1.0)
            for a, (lv, kind) in tags.items()}


def _floors(rules: B.Rules, rb: RoleBuild) -> dict[str, int]:
    """Bought value each attribute can't drop below: thresholds of the build's met PlayStyles/Specializations."""
    fl: dict[str, int] = {}
    reqs = [rules.playstyles[p] for p in rb.build.playstyles if rb.result.playstyles.get(p, {}).get("met")]
    arch = rules.archetypes[rb.archetype]
    reqs += [arch.specializations[n]["reqs"] for n, s in rb.result.specializations.items() if s["met"]]
    for rq in reqs:
        for a, v in rq.items():
            fl[a] = max(fl.get(a, 0), v)
    return fl


def boost_savings(rules: B.Rules, rb: RoleBuild, boosts: dict[str, int], floors: dict[str, int] | None = None) -> float:
    """AP the build no longer has to spend thanks to these attribute boosts, weighted by how
    much the role cares about each stat."""
    arch = rules.archetypes[rb.archetype]
    floors = _floors(rules, rb) if floors is None else floors
    ap = 0
    for a, b in boosts.items():
        at = arch.attrs[a]
        bv = rb.result.build_values[a]
        w = 1.0 if rb.weights is None else rb.weights.get(a, 0.0)
        k = max(0, min(b, bv - max(at.start, floors.get(a, 0))))
        ap += w * sum(B.point_cost(v, at.tier) for v in range(bv - k + 1, bv + 1))
    return ap


def unlock_cost(rules: B.Rules, roles: dict, rb: RoleBuild, ps: str, _cache: dict | None = None) -> int:
    """AP this role would spend to get ps on top of its build without it (0 if it doesn't want it)."""
    arch = rules.archetypes[rb.archetype]
    if ps not in rb.pool or ps in arch.signatures:
        return 0
    key = (rb.archetype, rb.role, ps)
    if _cache is not None and key in _cache:
        return _cache[key]
    if not any(r["role"] == rb.role for r in roles["archetypes"].get(rb.archetype, [])):
        st = rb.result.playstyles[ps]  # not a preset (the build on screen): read it off the build itself
        return 0 if st["met"] else int(st.get("ap_needed") or 0)
    prof = B.Profile()
    others = [p for p in rb.build.playstyles if p != ps]
    plan = B.optimize_role(rules, prof, roles, rb.archetype, rb.role, playstyles=others)
    bv = plan.outcome.result.build_values
    b = B.Build(rb.archetype, B.MAX_LEVEL, plan.height, plan.weight,
                {a: v - arch.attrs[a].start for a, v in bv.items() if v > arch.attrs[a].start}, others)
    st = B.evaluate(rules, prof, b).playstyles[ps]
    v = 0 if st["met"] else int(st.get("ap_needed") or 0)
    if _cache is not None:
        _cache[key] = v
    return v


def playstyle_value(rules: B.Rules, roles: dict, rb: RoleBuild, ps: str, ps_ap: float = PS_AP,
                    _cache: dict | None = None) -> float:
    if ps not in rb.pool or ps in rules.archetypes[rb.archetype].signatures:
        return 0
    return ps_ap + unlock_cost(rules, roles, rb, ps, _cache)


def value_table(rules: B.Rules, roles: dict, catalog: dict[str, list[B.FacilityLevel]] | None = None,
                ps_ap: float = PS_AP) -> list[FacilityValue]:
    catalog = catalog or B.load_facility_catalog()
    rbs = role_builds(rules, roles)
    floors = {id(rb): _floors(rules, rb) for rb in rbs}
    weights = role_weights(rbs)
    cache: dict = {}
    out = []
    for fac, levels in catalog.items():
        for fl in levels:
            by_role, stat_sum, ps_sum = {}, 0.0, 0.0
            for rb, w in zip(rbs, weights):
                s = boost_savings(rules, rb, fl.boosts, floors[id(rb)])
                p = playstyle_value(rules, roles, rb, fl.playstyle, ps_ap, cache) if fl.playstyle else 0
                p *= PLUS_FACTOR if fl.plus else 1
                by_role[f"{rb.archetype} · {rb.role}"] = s + p
                stat_sum += w * s
                ps_sum += w * p
            out.append(FacilityValue(fac, fl.level, fl.cost, stat_sum, ps_sum, by_role))
    return out


if __name__ == "__main__":
    import time
    t = time.time()
    rules, roles = B.load_rules(), B.load_roles()
    tab = value_table(rules, roles)
    print(f"{len(tab)} facility levels in {time.time() - t:.1f}s")
    for v in sorted(tab, key=lambda v: -v.per_100k):
        top = sorted(v.by_role.items(), key=lambda kv: -kv[1])[:2]
        print(f"{v.facility:22s} L{v.level} {v.cost / 1e6:4.1f}M  stats {v.stat_ap:5.1f}  ps {v.ps_ap:5.1f}  "
              f"total {v.total:5.1f}  per100k {v.per_100k:4.1f}  | " + ", ".join(f"{k} {a:.0f}" for k, a in top))


# --- A whole club ---------------------------------------------------------------------

def club_value(rules: B.Rules, roles: dict, rbs: list[RoleBuild], catalog: dict[str, list[B.FacilityLevel]],
               levels: dict[str, int], ps_ap: float = PS_AP, _cache: dict | None = None) -> float:
    """Average AP a set of facility levels is worth to these builds (boosts stack; each PlayStyle counts
    once), weighted by role_weights: position groups equal, key archetypes double."""
    fac = B.club_facilities(catalog, levels)
    if not rbs:
        return 0.0
    total = 0.0
    for rb, w in zip(rbs, role_weights(rbs)):
        v = boost_savings(rules, rb, fac.attributes)
        for p in fac.playstyles:
            v += playstyle_value(rules, roles, rb, p, ps_ap, _cache) * (PLUS_FACTOR if p in fac.plus else 1)
        total += w * v
    return total


def marginal(rules: B.Rules, roles: dict, rbs: list[RoleBuild], catalog: dict[str, list[B.FacilityLevel]],
             levels: dict[str, int], ps_ap: float = PS_AP, _cache: dict | None = None) -> dict[str, list[float]]:
    """For each facility, the AP each of its levels adds on top of the other facilities picked
    (list index 0 = level 1). So a boost or PlayStyle the club already has from elsewhere isn't counted twice."""
    out = {}
    for f, ls in catalog.items():
        base = {**levels, f: 0}
        v0 = club_value(rules, roles, rbs, catalog, base, ps_ap, _cache)
        out[f] = [club_value(rules, roles, rbs, catalog, {**base, f: L}, ps_ap, _cache) - v0
                  for L in range(1, len(ls) + 1)]
    return out


def suggest(rules: B.Rules, roles: dict, rbs: list[RoleBuild], catalog: dict[str, list[B.FacilityLevel]],
            budget: int, ps_ap: float = PS_AP, start: dict[str, int] | None = None,
            keep: bool = False, _cache: dict | None = None) -> dict[str, int]:
    """Facility levels worth the most to these builds within the budget.
    Greedy on value per cost, then single swaps (change one facility's level and
    another's) while they help. keep=True never lowers a level from start (fill the
    rest of the budget around what's already picked)."""
    cache: dict = {} if _cache is None else _cache
    levels = dict(start or {})
    if B.club_cost(catalog, levels) > budget:
        levels, keep = {}, False
    floor = dict(levels) if keep else {}
    val = lambda lv: club_value(rules, roles, rbs, catalog, lv, ps_ap, cache)  # noqa: E731
    cur = val(levels)
    while True:  # greedy: best value per extra cost
        best = None
        used = B.club_cost(catalog, levels)
        for f, ls in catalog.items():
            for L in range(levels.get(f, 0) + 1, len(ls) + 1):
                extra = ls[L - 1].cost - (ls[levels[f] - 1].cost if levels.get(f) else 0)
                if used + extra > budget:
                    continue
                v = val({**levels, f: L})
                r = (v - cur) / extra
                if v > cur + 1e-9 and (best is None or r > best[0]):
                    best = (r, f, L, v)
        if not best:
            break
        _, f, L, cur = best
        levels[f] = L
    improved = True
    while improved:  # swaps: move money from one facility to another
        improved = False
        for f, ls in catalog.items():
            for Lf in range(floor.get(f, 0), len(ls) + 1):
                if Lf == levels.get(f, 0):
                    continue
                base = {**levels, f: Lf}
                for g, lg in catalog.items():
                    if g == f:
                        continue
                    for Lg in range(floor.get(g, 0), len(lg) + 1):
                        cand = {**base, g: Lg} if Lg != levels.get(g, 0) else base
                        if B.club_cost(catalog, cand) > budget:
                            continue
                        v = val(cand)
                        if v > cur + 0.5:
                            levels, cur, improved = cand, v, True
                            break
                    if improved:
                        break
                if improved:
                    break
            if improved:
                break
    return {f: L for f, L in levels.items() if L}
