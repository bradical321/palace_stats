"""Tests for profiles.py against a throwaway local storage folder."""
import tempfile
import unittest

import builder as B
import profiles as P
from storage import LocalStorage


class Profiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.st = LocalStorage(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_and_email_normalized(self):
        prof = P.empty_profile()
        prof["archetype_levels"] = {"Spark": 70}
        prof["builds"]["Sunday"] = P.build_to_dict(B.Build("Spark", 70, 175, 60, {"Agility": 5}, ["Technical"]))
        P.save_profile(self.st, "  Me@Example.com ", prof)
        got = P.load_profile(self.st, "me@example.com")
        self.assertEqual(got["archetype_levels"], {"Spark": 70})
        self.assertEqual(got["builds"]["Sunday"]["bought"], {"Agility": 5})
        self.assertIsNone(P.load_profile(self.st, "nobody@example.com"))

    def test_saving_one_profile_keeps_others(self):
        P.save_profile(self.st, "a@x.com", P.empty_profile())
        P.save_profile(self.st, "b@x.com", P.empty_profile())
        P.save_profile(self.st, "a@x.com", {**P.empty_profile(), "archetype_levels": {"Boss": 10}})
        self.assertIsNotNone(P.load_profile(self.st, "b@x.com"))
        self.assertEqual(P.load_profile(self.st, "a@x.com")["archetype_levels"], {"Boss": 10})

    def test_pin(self):
        prof = P.set_pin(P.empty_profile(), "1234")
        P.save_profile(self.st, "a@x.com", prof)
        got = P.load_profile(self.st, "a@x.com")
        self.assertTrue(P.has_pin(got))
        self.assertTrue(P.check_pin(got, "1234"))
        self.assertFalse(P.check_pin(got, "9999"))
        self.assertNotIn("1234", str(got))  # stored hashed

    def test_club_facilities_default_then_saved(self):
        self.assertEqual(P.load_club_facilities(self.st).attributes, B.load_default_facilities().attributes)
        P.save_club_facilities(self.st, B.Facilities({"Vision": 4}, ["Tiki Taka"]))
        f = P.load_club_facilities(self.st)
        self.assertEqual((f.attributes, f.playstyles), ({"Vision": 4}, ["Tiki Taka"]))


if __name__ == "__main__":
    unittest.main()
