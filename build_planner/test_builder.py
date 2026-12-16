"""Tests for builder.py. Run: python -m unittest test_builder (from streamlit_app/)."""
import unittest

import builder as B

R = B.load_rules()
NO_BONUS = B.Profile()


class DataChecks(unittest.TestCase):
    def test_every_archetype_has_29_attributes_with_tiers(self):
        self.assertEqual(len(R.archetypes), 11)
        for a in R.archetypes.values():
            self.assertEqual(len(a.attrs), 29, a.name)
            for at in a.attrs.values():
                self.assertIn(at.tier, B.TIERS, (a.name, at.name))
                self.assertLessEqual(at.start, at.cap, (a.name, at.name))

    def test_all_33_specialization_costs_match_published(self):
        n = 0
        for a in R.archetypes.values():
            for name, s in a.specializations.items():
                cost = sum(B.raise_cost(a.attrs[k].start, v, a.attrs[k].tier) for k, v in s["reqs"].items())
                self.assertEqual(cost, s["published_ap"], f"{a.name} {name}")
                n += 1
        self.assertEqual(n, 33)

    def test_single_stat_costs(self):
        m = R.archetypes["Marauder"].attrs
        self.assertEqual(B.raise_cost(m["Crossing"].start, 90, m["Crossing"].tier), 92)
        self.assertEqual(B.raise_cost(m["Sprint Speed"].start, 90, m["Sprint Speed"].tier), 129)
        # in-game: next Crossing point (75 -> 76) costs 4
        self.assertEqual(B.point_cost(76, m["Crossing"].tier), 4)

    def test_star_costs_match_published_totals(self):
        # (archetype, stat, from, to, published AP) from pro11 / Pro Clubs HQ
        cases = [("Marauder", "Skill Moves", 2, 5, 65), ("Marauder", "Weak Foot", 3, 5, 65),
                 ("Boss", "Skill Moves", 2, 3, 10), ("Boss", "Weak Foot", 2, 4, 55),
                 ("Progressor", "Skill Moves", 2, 4, 30), ("Progressor", "Weak Foot", 3, 4, 25),
                 ("Disruptor", "Skill Moves", 2, 4, 30), ("Disruptor", "Weak Foot", 3, 5, 85),
                 ("Recycler", "Skill Moves", 2, 4, 23), ("Recycler", "Weak Foot", 3, 5, 65),
                 ("Maestro", "Skill Moves", 2, 5, 65), ("Maestro", "Weak Foot", 3, 5, 65),
                 ("Creator", "Skill Moves", 2, 5, 65), ("Creator", "Weak Foot", 3, 5, 65),
                 ("Spark", "Skill Moves", 3, 5, 40), ("Spark", "Weak Foot", 3, 5, 65),
                 ("Magician", "Skill Moves", 3, 5, 55), ("Magician", "Weak Foot", 3, 5, 65),
                 ("Finisher", "Skill Moves", 3, 5, 40), ("Finisher", "Weak Foot", 3, 5, 85),
                 ("Target", "Skill Moves", 2, 5, 65), ("Target", "Weak Foot", 2, 5, 105)]
        for arch, stat, lo, hi, pub in cases:
            st0, mx, tier = R.archetypes[arch].stars[stat]
            self.assertEqual((st0, mx), (lo, hi), (arch, stat))
            self.assertEqual(B.star_cost(stat, tier, lo, hi), pub, (arch, stat))

    def test_stars_cost_ap_in_build_and_optimizer(self):
        b = B.Build("Marauder", 70, 178, 75, {}, [], {"Skill Moves": 5, "Weak Foot": 5})
        r = B.evaluate(R, NO_BONUS, b)
        self.assertEqual(r.ap_spent, 130)
        req = B.OptimizeRequest("Marauder", 178, 75, weights=None, stars={"Weak Foot": 5})
        out = B.optimize(R, NO_BONUS, req)
        self.assertEqual(out.result.stars["Weak Foot"], 5)
        self.assertLessEqual(out.result.ap_spent, out.result.ap_budget)

    def test_level_ap(self):
        self.assertEqual(B.ap_for_level(R, 66), (1744, True))  # in-game screenshot
        self.assertEqual(B.ap_for_level(R, 70), (1869, True))
        self.assertEqual(B.ap_for_level(R, 55), (1419, True))
        self.assertFalse(B.ap_for_level(R, 23)[1])
        self.assertEqual([B.slots_for_level(l) for l in (1, 5, 39, 40, 70)], [0, 1, 2, 3, 4])


class Bonuses(unittest.TestCase):
    def test_body_shift(self):
        m = R.archetypes["Marauder"]  # default 178 / 75
        self.assertEqual(B.body_shift(m, 178, 75), {})
        s = B.body_shift(m, 173, 75)  # 5 cm shorter -> 2 steps
        self.assertEqual(s["Agility"], 2)
        self.assertEqual(s["Strength"], -2)
        s = B.body_shift(m, 182, 70)  # 4 cm taller (1 step), 5 kg lighter (1 step)
        self.assertEqual(s.get("Strength", 0), 0)
        self.assertEqual(s["Sprint Speed"], 1 + 1)
        self.assertEqual(s.get("Agility", 0), 0)

    def test_masteries(self):
        self.assertEqual(B.mastery_bonus(R, {"Spark": 9}), {})
        self.assertEqual(B.mastery_bonus(R, {"Spark": 10}), {"Crossing": 1, "Dribbling": 1})
        self.assertEqual(B.mastery_bonus(R, {"Spark": 70}), {"Crossing": 2, "Dribbling": 4})


class Evaluate(unittest.TestCase):
    def test_bonuses_dont_unlock_playstyles(self):
        # Facilities +5 Long Pass on a Marauder: final goes up, build value (PlayStyle check) doesn't.
        prof = B.Profile(facilities=B.Facilities({"Long Pass": 5}))
        b = B.Build("Marauder", 70, 178, 75, bought={"Crossing": 5, "Long Pass": 5})
        r = B.evaluate(R, prof, b)
        self.assertEqual(r.final_values["Long Pass"], 75)
        self.assertEqual(r.build_values["Long Pass"], 70)
        self.assertFalse(r.playstyles["Whipped Pass"]["met"])  # needs Long Pass 75 bought

    def test_facility_playstyle_is_owned_without_slot(self):
        prof = B.Profile(facilities=B.Facilities(playstyles=["Pinged Pass"]))
        r = B.evaluate(R, prof, B.Build("Finisher", 1, 177, 80))
        self.assertIn("Pinged Pass", r.owned_playstyles)
        self.assertEqual(r.problems, [])

    def test_over_budget_flagged(self):
        b = B.Build("Marauder", 1, 178, 75, bought={"Crossing": 15, "Stamina": 15})  # 92 + 90 AP > 100 at level 1
        self.assertTrue(any("AP" in p for p in B.evaluate(R, NO_BONUS, b).problems))


class Optimize(unittest.TestCase):
    def test_specialization_target_costs_exactly_published(self):
        req = B.OptimizeRequest("Finisher", 177, 80, specialization="Finisher+", weights={})
        out = B.optimize(R, NO_BONUS, req)
        self.assertTrue(out.feasible, out.message)
        self.assertEqual(out.required_ap, 308)
        self.assertTrue(out.result.specializations["Finisher+"]["met"])

    def test_spends_budget_and_stays_within(self):
        req = B.OptimizeRequest("Creator", 175, 75, playstyles=["Tiki Taka", "Incisive Pass"])
        out = B.optimize(R, NO_BONUS, req)
        self.assertTrue(out.feasible, out.message)
        r = out.result
        self.assertEqual(r.problems, [])
        self.assertLessEqual(r.ap_spent, r.ap_budget)
        self.assertGreater(r.ap_spent, r.ap_budget - 60)  # nothing big left on the table
        self.assertTrue(r.playstyles["Tiki Taka"]["met"])

    def test_infeasible_reports_shortfall(self):
        req = B.OptimizeRequest("Marauder", 178, 75, level=10, specialization="Speedster")
        out = B.optimize(R, NO_BONUS, req)
        self.assertFalse(out.feasible)
        self.assertIn("short", out.message)

    def test_over_cap_target_rejected(self):
        req = B.OptimizeRequest("Boss", 188, 90, final_targets={"Finishing": 90})
        self.assertFalse(B.optimize(R, NO_BONUS, req).feasible)

    def test_final_target_uses_bonuses(self):
        prof = B.Profile(facilities=B.Facilities({"Sprint Speed": 1}), archetype_levels={"Marauder": 70})
        req = B.OptimizeRequest("Spark", 175, 70, final_targets={"Sprint Speed": 90}, weights={})
        out = B.optimize(R, prof, req)
        # Spark start 75; +1 facility +4 Marauder mastery -> only needs build 85
        self.assertEqual(out.build.bought["Sprint Speed"], 10)
        self.assertEqual(out.result.final_values["Sprint Speed"], 90)

    def test_explosive(self):
        req = B.OptimizeRequest("Finisher", 175, 75, accelerate="Explosive")
        out = B.optimize(R, NO_BONUS, req)
        self.assertTrue(out.feasible, out.message)
        self.assertEqual(out.result.accelerate, "Explosive")

    def test_lengthy(self):
        req = B.OptimizeRequest("Target", 192, 90, accelerate="Lengthy")
        out = B.optimize(R, NO_BONUS, req)
        self.assertTrue(out.feasible, out.message)
        self.assertEqual(out.result.accelerate, "Lengthy")

    def test_varied_builds_differ_but_stay_valid(self):
        seen = set()
        for seed in range(5):
            w = B.varied_weights(R.archetypes["Spark"], seed=seed)
            out = B.optimize(R, NO_BONUS, B.OptimizeRequest("Spark", 175, 70, weights=w))
            self.assertEqual(out.result.problems, [])
            seen.add(tuple(sorted(out.build.bought.items())))
        self.assertGreater(len(seen), 1)


ROLES = B.load_roles()
CLUB = B.Profile(archetype_levels={}, facilities=B.load_default_facilities())


class Roles(unittest.TestCase):
    CATS = B.categories(ROLES)
    CORE = {c: list(v["key"]) + v["core"] for c, v in ROLES["categories"].items()}

    def _needed(self, arch, plan):
        a = R.archetypes[arch]
        need = {k for p in plan.playstyles for k in R.playstyles[p]}
        if plan.specialization:
            need |= set(a.specializations[plan.specialization]["reqs"])
        return need

    def test_every_role_preset_is_valid(self):
        for arch in R.archetypes:
            for r in ROLES["archetypes"][arch]:
                self.assertEqual(set(r["priorities"]), set(self.CATS), (arch, r["role"]))
                for at in r.get("extra", {}):
                    self.assertIn(at, R.attribute_order, (arch, r["role"], at))
                for p in r["playstyles"]:
                    self.assertIn(p, R.playstyles, (arch, r["role"], p))
                if r.get("specialization"):
                    self.assertIn(r["specialization"], R.archetypes[arch].specializations, (arch, r["role"]))
                lo, hi = R.archetypes[arch].height_range
                self.assertTrue(lo <= r["body"][0] <= hi, (arch, r["role"], "height"))

    def test_every_role_plans_a_valid_build(self):
        for arch, a in R.archetypes.items():
            for role in B.role_names(ROLES, arch):
                plan = B.optimize_role(R, CLUB, ROLES, arch, role)
                self.assertTrue(plan.outcome.feasible, f"{arch} {role}: {plan.outcome.message}")
                res = plan.outcome.result
                self.assertEqual(res.problems, [], f"{arch} {role}")
                if plan.accelerate:
                    self.assertEqual(res.accelerate, plan.accelerate, f"{arch} {role}")
                if plan.specialization:
                    self.assertTrue(res.specializations[plan.specialization]["met"], f"{arch} {role}")

    def test_off_means_no_points(self):
        pr = {c: 3 for c in self.CATS}
        pr["Defending"] = 0
        plan = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 178, 75)
        need = self._needed("Marauder", plan)
        for at in self.CATS["Defending"]:
            if at not in need:
                self.assertEqual(plan.outcome.build.bought.get(at, 0), 0, at)
        for at in ("Penalties", "FK Acc.", "Att. Position", "Volleys"):  # in no category
            if at not in need:
                self.assertEqual(plan.outcome.build.bought.get(at, 0), 0, at)

    def test_max_means_every_stat_87_plus(self):
        pr = {c: 0 for c in self.CATS}
        pr.update({"Pace": 5, "Ball Control": 5, "Passing": 3})
        plan = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 178, 75)
        self.assertEqual(plan.relaxed, [])
        f = plan.outcome.result.final_values
        for at in self.CORE["Pace"] + self.CORE["Ball Control"]:
            self.assertGreaterEqual(f[at], 87, at)
        for at in self.CORE["Passing"]:
            self.assertGreaterEqual(f[at], 80, at)

    def test_extra_targets_apply_even_when_slider_off(self):
        pr = {c: 3 for c in self.CATS}
        pr["Physical"] = 0
        plan = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 178, 75, extra={"Stamina": 88})
        f = plan.outcome.result.final_values
        self.assertGreaterEqual(f["Stamina"], 88)
        self.assertEqual(plan.outcome.build.bought.get("Strength", 0), 0)

    def test_light_stats_have_no_minimum(self):
        pr = {c: 0 for c in self.CATS}
        pr["Defending"] = 5
        plan = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 178, 75)
        self.assertNotIn("Heading Acc.", plan.floors)
        self.assertNotIn("Slide Tackle", plan.floors)

    def test_max_pace_goes_as_high_as_it_can(self):
        pr = {c: 0 for c in self.CATS}
        pr["Pace"] = 5
        plan = B.optimize_priorities(R, CLUB, ROLES, "Spark", pr, 170, 60)
        f = plan.outcome.result.final_values
        self.assertGreaterEqual(f["Acceleration"], 97)
        self.assertGreaterEqual(f["Sprint Speed"], 95)  # Spark caps Sprint at 95 (+ boosts)

    def test_max_is_not_flat(self):
        pr = {c: 2 for c in self.CATS}
        pr["Ball Control"] = 5
        plan = B.optimize_priorities(R, CLUB, ROLES, "Spark", pr, 175, 65)
        f = plan.outcome.result.final_values
        self.assertGreaterEqual(min(f["Agility"], f["Reactions"]), 93)
        self.assertLess(min(f["Balance"], f["Composure"]), min(f["Agility"], f["Reactions"]))

    def test_surprise_spikes_a_stat(self):
        pr = dict(B.get_role(ROLES, "Spark", "Speed winger")["priorities"])
        tops = []
        for seed in range(6):
            plan = B.optimize_priorities(R, CLUB, ROLES, "Spark", pr, 175, 60, seed=seed)
            self.assertTrue(plan.spikes)
            tops.append(max(plan.outcome.result.final_values[a] for a in plan.spikes))
        self.assertGreaterEqual(max(tops), 95)

    def test_surprise_stays_within_settings(self):
        pr = dict(B.get_role(ROLES, "Marauder", "Box-to-box mid")["priorities"])
        pr["Shooting"] = 0
        base = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 180, 75)
        seen = set()
        for seed in range(6):
            plan = B.optimize_priorities(R, CLUB, ROLES, "Marauder", pr, 180, 75, seed=seed)
            self.assertTrue(plan.outcome.feasible, plan.outcome.message)
            f = plan.outcome.result.final_values
            need = self._needed("Marauder", plan)
            for at, v in base.floors.items():
                if not plan.relaxed:
                    self.assertGreaterEqual(f[at], v - 1, (seed, at))
            for at in self.CATS["Shooting"]:
                if at not in need:
                    self.assertEqual(plan.outcome.build.bought.get(at, 0), 0, (seed, at))
            seen.add(tuple(sorted(plan.outcome.build.bought.items())))
        self.assertGreater(len(seen), 3)

    def test_impossible_accelerate_dropped_without_easing_minimums(self):
        plan = B.optimize_role(R, CLUB, ROLES, "Spark", "Speed winger", 175, 70, accelerate="Lengthy")
        self.assertTrue(plan.outcome.feasible)
        self.assertEqual(len(plan.relaxed), 1, plan.relaxed)
        self.assertIn("Lengthy", plan.relaxed[0])


class SmartUnlock(unittest.TestCase):
    def test_unlocks_and_stays_in_budget(self):
        rules, roles = B.load_rules(), B.load_roles()
        prof = B.Profile(facilities=B.load_default_facilities())
        r = B.get_role(roles, "Progressor", "Deep-lying playmaker (CDM)")
        plan = B.optimize_role(rules, prof, roles, "Progressor", "Deep-lying playmaker (CDM)")
        arch = rules.archetypes["Progressor"]
        bv = plan.outcome.result.build_values
        build = B.Build("Progressor", 70, plan.height, plan.weight,
                        {a: v - arch.attrs[a].start for a, v in bv.items() if v > arch.attrs[a].start},
                        list(plan.playstyles), dict(plan.outcome.result.stars))
        u = B.smart_unlock(rules, prof, build, "Pioneer", roles, r["priorities"], r.get("extra"), r.get("downplay"))
        res = B.evaluate(rules, prof, B.Build(**{**build.__dict__, "bought": u.bought}))
        self.assertTrue(res.specializations["Pioneer"]["met"])
        self.assertLessEqual(res.ap_spent, res.ap_budget)
        self.assertEqual(u.ap_left, res.ap_budget - res.ap_spent)
        self.assertGreaterEqual(min(res.final_values["Acceleration"], res.final_values["Sprint Speed"]), 90)
        for p in build.playstyles:  # slotted PlayStyles still unlocked
            self.assertTrue(res.playstyles[p]["met"], p)


class Facilities(unittest.TestCase):
    def test_palace_levels_match_old_boosts(self):
        f = B.load_default_facilities()
        self.assertEqual(f.attributes, {"Long Pass": 5, "Short Pass": 5, "Acceleration": 3, "Sprint Speed": 1,
                                        "Reactions": 2, "Balance": 2, "Vision": 3})
        self.assertEqual(f.playstyles, ["Pinged Pass"])
        cat = B.load_facility_catalog()
        self.assertEqual(B.club_cost(cat, B.load_default_club()[1]), 1_900_000)

    def test_catalog_names_are_known(self):
        rules = B.load_rules()
        cat = B.load_facility_catalog()
        self.assertEqual(len(cat), 32)
        for levels in cat.values():
            self.assertEqual([fl.level for fl in levels], [1, 2, 3])
            for fl in levels:
                self.assertTrue(set(fl.boosts) <= set(rules.attribute_order), fl)
                self.assertTrue(fl.playstyle is None or fl.playstyle in rules.playstyles, fl)

    def test_gold_playstyle_and_stacking(self):
        cat = B.load_facility_catalog()
        f = B.club_facilities(cat, {"Sports Scientist": 3, "Speed Parachute": 2})
        self.assertEqual(f.attributes["Acceleration"], 7)
        self.assertEqual(f.plus, ["Long Throw"])

    def test_suggest_stays_in_budget_and_beats_palace(self):
        import facility_value as FV
        rules, roles, cat = B.load_rules(), B.load_roles(), B.load_facility_catalog()
        rbs = FV.role_builds(rules, roles)
        for budget in (1_000_000, 1_900_000, 2_500_000):
            s = FV.suggest(rules, roles, rbs, cat, budget)
            self.assertLessEqual(B.club_cost(cat, s), budget)
        palace = B.load_default_club()[1]
        self.assertGreater(FV.club_value(rules, roles, rbs, cat, FV.suggest(rules, roles, rbs, cat, 1_900_000)),
                           FV.club_value(rules, roles, rbs, cat, palace))

    def test_role_weights_even_out_position_groups(self):
        import facility_value as FV
        rbs = FV.role_builds(B.load_rules(), B.load_roles())
        self.assertEqual(set(FV.POSITION_GROUPS["Defence"] + FV.POSITION_GROUPS["Midfield"]
                             + FV.POSITION_GROUPS["Attack"]), {rb.archetype for rb in rbs})
        w = FV.role_weights(rbs)
        by_group, by_arch = {}, {}
        for rb, x in zip(rbs, w):
            g = next(k for k, v in FV.POSITION_GROUPS.items() if rb.archetype in v)
            by_group[g] = by_group.get(g, 0) + x
            by_arch[rb.archetype] = by_arch.get(rb.archetype, 0) + x
        for g in by_group.values():
            self.assertAlmostEqual(g, 1 / 3)
        self.assertAlmostEqual(by_arch["Boss"], 2 * by_arch["Progressor"])   # key archetypes count double
        self.assertAlmostEqual(by_arch["Spark"], 2 * by_arch["Finisher"])
        self.assertAlmostEqual(sum(FV.role_weights(rbs[:1])), 1.0)          # a single build still averages to itself


if __name__ == "__main__":
    unittest.main()
