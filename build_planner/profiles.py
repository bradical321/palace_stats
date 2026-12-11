"""Saved profiles (by email) and the club's facilities, kept in the storage
backend (local CSVs in dev, the shared Drive folder when deployed).

profiles table: one row per email, the profile as JSON. A profile holds the
player's archetype levels (masteries), which club facilities they DON'T have,
and their saved builds. The profile name is anything people type (an email, 'brad');
it isn't private, just first come, first served.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

import builder as B

import os  # noqa: E402
_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

TABLE_PROFILES = "planner_profiles.csv"
TABLE_FACILITIES = "planner_club_facilities.csv"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def empty_profile() -> dict:
    return {"archetype_levels": {}, "facilities_off": [], "builds": {}}


def _read_all(storage) -> pd.DataFrame:
    df = storage.read_csv(TABLE_PROFILES, dtype=str)
    if df.empty:
        df = pd.DataFrame(columns=["email", "profile_json", "updated_at"])
    return df


def load_profile(storage, email: str) -> dict | None:
    email = normalize_email(email)
    df = _read_all(storage)
    row = df[df["email"] == email]
    if row.empty:
        return None
    prof = {**empty_profile(), **json.loads(row.iloc[0]["profile_json"])}
    return prof


def save_profile(storage, email: str, profile: dict) -> None:
    """Re-reads the table right before writing and replaces only this email's
    row, so two people saving around the same time don't wipe each other."""
    email = normalize_email(email)
    if not email:
        raise ValueError("email required")
    df = _read_all(storage)
    df = df[df["email"] != email]
    row = {"email": email, "profile_json": json.dumps(profile, sort_keys=True),
           "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True).sort_values("email")
    storage.write_csv(TABLE_PROFILES, df)


def build_to_dict(build: B.Build) -> dict:
    return {"archetype": build.archetype, "level": build.level, "height": build.height, "weight": build.weight,
            "bought": dict(build.bought), "playstyles": list(build.playstyles), "stars": dict(build.stars),
            "spec_equip": dict(build.spec_equip or {}),
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


# --- Club facilities ---------------------------------------------------------------

def load_club_facilities(storage) -> B.Facilities:
    """The club's facilities as set on the admin screen, or the built-in default."""
    df = storage.read_csv(TABLE_FACILITIES, dtype=str)
    if df.empty:
        return B.load_default_facilities()
    attrs, styles = {}, []
    for _, r in df.iterrows():
        if r["kind"] == "attribute":
            attrs[r["name"]] = int(float(r["value"]))
        elif r["kind"] == "playstyle":
            styles.append(r["name"])
    return B.Facilities(attrs, styles)


def save_club_facilities(storage, fac: B.Facilities) -> None:
    rows = [{"kind": "attribute", "name": n, "value": v} for n, v in fac.attributes.items()]
    rows += [{"kind": "playstyle", "name": p, "value": ""} for p in fac.playstyles]
    storage.write_csv(TABLE_FACILITIES, pd.DataFrame(rows, columns=["kind", "name", "value"]))
