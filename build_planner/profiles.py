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
    # clubs: name -> {"budget": n, "levels": {facility: level}}; club: the one picked ("Palace" = the shared preset)
    return {"archetype_levels": {}, "facilities_off": [], "builds": {}, "clubs": {}, "club": "Palace"}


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

def load_club(storage) -> tuple[int, dict[str, int]]:
    """Palace's facility budget and levels as set by the admin, or the built-in default.
    (An old-format table of raw boosts falls back to the default.)"""
    df = storage.read_csv(TABLE_FACILITIES, dtype=str)
    if df.empty or "level" not in set(df["kind"]):
        return B.load_default_club()
    budget, levels = B.FACILITY_BUDGET_MAX, {}
    for _, r in df.fillna("").iterrows():
        if r["kind"] == "budget":
            budget = int(float(r["value"]))
        elif r["kind"] == "level" and int(float(r["value"] or 0)):
            levels[r["name"]] = int(float(r["value"]))
    return budget, levels


def save_club(storage, budget: int, levels: dict[str, int]) -> None:
    rows = [{"kind": "budget", "name": "", "value": int(budget)}]
    rows += [{"kind": "level", "name": f, "value": int(lv)} for f, lv in sorted(levels.items()) if lv]
    storage.write_csv(TABLE_FACILITIES, pd.DataFrame(rows, columns=["kind", "name", "value"]))


# --- Shared builds -------------------------------------------------------------------
# One row per shared build. The sharer's profile name is stored for the admin and
# for "unshare", but never shown to other people.

TABLE_SHARED = "planner_shared_builds.csv"
SHARED_COLS = ["id", "archetype", "description", "build_json", "shared_by", "build_name", "shared_at"]
DESC_MAX = 200


def load_shared(storage) -> list[dict]:
    """Shared builds, newest first: {id, archetype, description, build, shared_by, build_name, shared_at}."""
    df = storage.read_csv(TABLE_SHARED, dtype=str)
    out = []
    for r in ([] if df.empty else df.fillna("").to_dict("records")):
        try:
            build = json.loads(r["build_json"])
        except (ValueError, KeyError, TypeError):
            continue
        out.append({**{c: r.get(c, "") for c in SHARED_COLS if c != "build_json"}, "build": build})
    return sorted(out, key=lambda s: s["shared_at"], reverse=True)


def _shared_df(storage) -> pd.DataFrame:
    df = storage.read_csv(TABLE_SHARED, dtype=str)
    return pd.DataFrame(columns=SHARED_COLS) if df.empty else df.fillna("")


def share_build(storage, owner: str, build_name: str, description: str, build: dict) -> str:
    """Share (or re-share) one of owner's saved builds. Re-sharing the same build
    replaces the earlier copy. Returns the shared id."""
    import uuid
    owner = normalize_email(owner)
    description = " ".join((description or "").split())[:DESC_MAX]
    if not owner or not description:
        raise ValueError("owner and description required")
    df = _shared_df(storage)
    same = df[(df["shared_by"] == owner) & (df["build_name"] == build_name)]
    sid = same["id"].iloc[0] if len(same) else uuid.uuid4().hex[:12]
    df = df[df["id"] != sid]
    row = {"id": sid, "archetype": build["archetype"], "description": description,
           "build_json": json.dumps({k: v for k, v in build.items() if k != "saved_at"}, sort_keys=True),
           "shared_by": owner, "build_name": build_name,
           "shared_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    storage.write_csv(TABLE_SHARED, df[SHARED_COLS])
    return sid


def unshare_build(storage, shared_id: str) -> None:
    df = _shared_df(storage)
    storage.write_csv(TABLE_SHARED, df[df["id"] != shared_id][SHARED_COLS])
