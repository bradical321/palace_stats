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
    def test_every_archetype_has_roles_with_valid_names(self):
        for arch in R.archetypes:
            roles = ROLES["archetypes"][arch]
            self.assertGreaterEqual(len(roles), 2, arch)
            for r in roles:
                for t in ("primary", "secondary", "tertiary", "skip"):
                    for k in r.get(t, []):
                        self.assertIn(k, R.attribute_order, (arch, r["role"], k))
                if r.get("specialization"):
                    self.assertIn(r["specialization"], R.archetypes[arch].specializations, (arch, r["role"]))
                for p in r["playstyles"]:
                    self.assertIn(p, R.playstyles, (arch, r["role"], p))

    def test_low_priority_stats_stay_low(self):
        w = B.role_weights(R, ROLES, "Marauder", "Defensive full-back")
        self.assertEqual(w["Penalties"], 0)
        self.assertEqual(w["Att. Position"], 0)
        self.assertGreater(w["Stand Tackle"], w["Shot Power"])

    def test_every_role_plans_a_valid_build(self):
        for arch, a in R.archetypes.items():
            for role in B.role_names(ROLES, arch):
                rb = B.optimize_role(R, CLUB, ROLES, arch, role)
                self.assertTrue(rb.outcome.feasible, f"{arch} {role}: {rb.outcome.message}")
                res = rb.outcome.result
                self.assertEqual(res.problems, [], f"{arch} {role}")
                for p in rb.playstyles:
                    self.assertIn(p, res.owned_playstyles)
                needed = {k for p in rb.playstyles for k in R.playstyles[p]}
                if rb.specialization:
                    needed |= set(a.specializations[rb.specialization]["reqs"])
                for skip in ROLES["global"]["skip"]:
                    if skip not in needed:
                        self.assertEqual(res.build_values[skip], a.attrs[skip].start, f"{arch} {role} bought {skip}")
                if rb.accelerate:
                    self.assertEqual(res.accelerate, rb.accelerate, f"{arch} {role}")
                if rb.specialization:
                    self.assertTrue(res.specializations[rb.specialization]["met"], f"{arch} {role}")

    def test_surprise_me_varies_and_stays_valid(self):
        seen = set()
        for seed in range(6):
            rb = B.optimize_role(R, CLUB, ROLES, "Marauder", "Box-to-box mid", seed=seed)
            self.assertTrue(rb.outcome.feasible, rb.outcome.message)
            seen.add(tuple(sorted(rb.outcome.build.bought.items())))
        self.assertGreater(len(seen), 3)


    def test_impossible_accelerate_dropped_without_easing_minimums(self):
        rb = B.optimize_role(R, CLUB, ROLES, "Spark", "Speed winger", 175, 70, accelerate="Lengthy")
        self.assertTrue(rb.outcome.feasible)
        self.assertEqual(len(rb.relaxed), 1, rb.relaxed)
        self.assertIn("Lengthy", rb.relaxed[0])


if __name__ == "__main__":
    unittest.main()
