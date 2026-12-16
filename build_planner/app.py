"""Pro Clubs Build Planner — plan a build by hand on the attribute board, or let
the optimizer plan a level-70 one for a role. Game rules: builder.py / builder_data/.

Run: streamlit run app.py   (from build_planner/)
"""
import dataclasses
import importlib
import os
import random
import re
import sys

import pandas as pd
import streamlit as st

# After a deploy, Streamlit reruns this file but keeps the old versions of the
# modules below in memory, so new code here can call functions they don't have
# yet. Reload any whose file changed since it was loaded (dependencies first).
for _name in ("storage", "builder", "profiles", "board", "priorities_ui", "playstyle_ui", "cheatsheet",
              "facility_value", "facilities_ui"):
    _mod = sys.modules.get(_name)
    if _mod is not None and getattr(_mod, "__file__", None):
        if getattr(_mod, "_LOADED_MTIME", None) != os.path.getmtime(_mod.__file__):
            importlib.reload(_mod)
            st.cache_resource.clear()

import builder as B  # noqa: E402
import cheatsheet as CS  # noqa: E402
import facility_value as FV  # noqa: E402
import facilities_ui as FUI  # noqa: E402
import board as _board_mod  # noqa: E402
import profiles as P  # noqa: E402

# If Streamlit re-imported builder on its own (it does on file change), modules
# that imported the old copy still point at it. Bring them onto the same one.
for _dep in (P, _board_mod):
    if getattr(_dep, "B", B) is not B:
        importlib.reload(_dep)
from board import attribute_board, board_data  # noqa: E402
from priorities_ui import priority_picker  # noqa: E402
import playstyle_ui as PSUI  # noqa: E402
from storage import _setting, get_storage

st.set_page_config(page_title="Clubs Archetype Optimizer", page_icon="🛠️", layout="wide")


@st.cache_resource
def _rules(engine_version: float, data_version: float):
    # The versions are part of the cache key: new engine code or data files
    # after a deploy mean new archetype objects, not ones left over from before.
    return B.load_rules(), B.load_roles()


def _data_version() -> float:
    d = B.DATA_DIR
    return max(os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d))


RULES, ROLES = _rules(B._LOADED_MTIME, _data_version())
ARCHS = list(RULES.archetypes)
STORAGE = get_storage()
ss = st.session_state
ss.setdefault("bought", {})      # archetype -> {attr: points}
ss.setdefault("equipped", {})    # archetype -> [playstyles]
ss.setdefault("stars", {})       # archetype -> {"Skill Moves": n, "Weak Foot": n}
ss.setdefault("spec_equip", {})  # archetype -> {"spec": name, "replaces": signature}
ss.setdefault("undo", {})  # archetype -> the build before the last Optimize / Reallocate / Smart unlock / Clear


def _snapshot(a: str):
    """Remember archetype a's build so one Undo can bring it back."""
    ss["undo"][a] = {"bought": dict(ss["bought"].get(a, {})), "equipped": list(ss["equipped"].get(a, [])),
                     "stars": dict(ss["stars"].get(a, {})), "spec_equip": dict(ss["spec_equip"].get(a, {}))}
ss.setdefault("ver", 0)          # bump to redraw widgets after loading a plan
ss.setdefault("note", None)
ss.setdefault("level", B.MAX_LEVEL)
ss.setdefault("fac_ver", 0)
ss.setdefault("email", None)     # signed-in profile
ss.setdefault("profile", None)


FAC_CAT = B.load_facility_catalog()


@st.cache_data(show_spinner=False)
def _palace_club(ver: int):
    return P.load_club(STORAGE)  # (budget, {facility: level}); plain data, safe across code reloads


def _club_source(name: str, prof: dict | None = None) -> tuple[int, dict]:
    """Budget and levels of a club by name: the Palace preset, a saved club, or Custom."""
    prof = prof if prof is not None else ss.get("profile")
    if name == FUI.PALACE:
        b, lv = _palace_club(ss["fac_ver"])
        return int(b), dict(lv)
    c = (prof or {}).get("clubs", {}).get(name) or ((prof or {}).get("custom_club") if name == FUI.CUSTOM else None)
    if c:
        return int(c["budget"]), {k: int(v) for k, v in c["levels"].items()}
    if name == FUI.CUSTOM and "club_levels" in ss:
        return int(ss["club_budget"]), dict(ss["club_levels"])
    b, lv = _palace_club(ss["fac_ver"])
    return int(b), dict(lv)


def _use_club(name: str, budget: int, levels: dict, set_picker: bool = True):
    ss["club"], ss["club_budget"], ss["club_levels"] = name, int(budget), {k: v for k, v in levels.items() if v}
    if set_picker:
        ss["pending_club_pick"] = name


def _store_club(prof: dict):
    """Remember the picked club on the profile (Custom keeps its levels)."""
    prof["club"] = ss["club"]
    if ss["club"] == FUI.CUSTOM:
        prof["custom_club"] = {"budget": ss["club_budget"], "levels": dict(ss["club_levels"])}
    prof.pop("facilities_off", None)


if "club" not in ss:
    _use_club(FUI.PALACE, *_club_source(FUI.PALACE))


def _club_snapshot() -> dict:
    """The facilities in use now, saved with a build so its cheat sheet shows what it was made with."""
    return {"name": ss["club"], "budget": int(ss["club_budget"]),
            "levels": {k: int(v) for k, v in ss["club_levels"].items() if v}}


def _build_club(bd: dict, own: bool = True) -> dict | None:
    """The facilities a saved or shared build was made with. Builds saved before facilities
    were stored: Palace (or, for your own builds, your club of that name); otherwise unknown."""
    snap = bd.get("facilities")
    if isinstance(snap, dict) and "levels" in snap:
        return {"name": snap.get("name") or bd.get("club") or FUI.CUSTOM, "budget": int(snap.get("budget") or 0),
                "levels": {k: int(v) for k, v in snap["levels"].items() if int(v)}}
    name = bd.get("club") or FUI.PALACE
    if name == FUI.PALACE or (own and name in (ss.get("profile") or {}).get("clubs", {})):
        b_, lv_ = _club_source(name)
        return {"name": name, "budget": b_, "levels": lv_}
    return None


def _club_text(c: dict) -> tuple[str, list[str], str]:
    """Heading, one line per facility, and what they add up to."""
    head = f"{c['name']} · {FUI.money(B.club_cost(FAC_CAT, c['levels']))} of {FUI.money(c['budget'])} budget"
    lines = [f"{f} L{lv} · {FUI.level_text(FAC_CAT[f][lv - 1])}" for f, lv in c["levels"].items() if f in FAC_CAT]
    fac = B.club_facilities(FAC_CAT, c["levels"])
    adds = [f"+{v} {a}" for a, v in sorted(fac.attributes.items(), key=lambda kv: (-kv[1], kv[0]))]
    adds += [p + ("+" if p in fac.plus else "") for p in fac.playstyles]
    return head, lines, ", ".join(adds)


MASTERY_BRACKETS = {0: "Under 10", 10: "10–29", 30: "30–54", 55: "55+"}


def _bracket(level: int) -> int:
    return max(b for b in MASTERY_BRACKETS if int(level) >= b)


def _apply_profile(prof: dict):
    """Push a loaded profile into the setup widgets (must run before they draw)."""
    for a in ARCHS:
        ss[f"lvl_{a}"] = _bracket(prof["archetype_levels"].get(a, 0))
    name = prof.get("club", FUI.PALACE)
    if name not in (FUI.PALACE, FUI.CUSTOM) and name not in prof.get("clubs", {}):
        name = FUI.PALACE
    _use_club(name, *_club_source(name, prof))


def _apply_build(bd: dict):
    a = bd["archetype"]
    ss["arch"], ss["level"], ss["last_arch"] = a, int(bd["level"]), a
    ss[f"h_{a}"], ss[f"w_{a}"] = int(bd["height"]), int(bd["weight"])
    ss["bought"][a] = {k: int(v) for k, v in bd["bought"].items()}
    ss["stars"][a] = {k: int(v) for k, v in (bd.get("stars") or {}).items()}
    for stat, v in ss["stars"][a].items():
        ss[f"opt_{stat}_{a}"] = v
    ss["equipped"][a] = list(bd.get("playstyles", []))
    ss["spec_equip"][a] = dict(bd.get("spec_equip") or {})
    ss["ver"] += 1


if ss.pop("pending_level", None):  # a loaded plan is level 70; set before the widget draws
    ss["level"] = B.MAX_LEVEL
if pb := ss.pop("pending_body", None):  # and uses the plan's body
    ss[f"h_{pb[0]}"], ss[f"w_{pb[0]}"] = pb[1], pb[2]
if pp := ss.pop("pending_profile", None):
    _apply_profile(pp)
if pbuild := ss.pop("pending_build", None):
    _apply_build(pbuild)
if psync := ss.pop("pending_star_sync", None):
    for _stat, _v in psync[1].items():
        ss[f"opt_{_stat}_{psync[0]}"] = _v

# Remembered via the URL (?profile=you@x.com) so a bookmark brings your setup back.
if ss["email"] is None and (qp := st.query_params.get("profile")):
    prof = P.load_profile(STORAGE, qp)
    if prof:
        ss["email"], ss["profile"] = P.normalize_email(qp), prof
        _apply_profile(prof)

def _friendly_relaxed(relaxed: list[str]) -> str:
    """'Medium minimums -4, Max top stats -2, no Specialization' -> plain English."""
    import re
    out = []
    for part in B.summarize_relaxed(relaxed).split(", "):
        m = re.fullmatch(r"(.+) (minimums|top stats) -(\d+)", part)
        if m:
            what = "key stats" if m.group(2) == "top stats" else "stats"
            out.append(f"{m.group(1)}-priority {what} lowered by {m.group(3)}")
        else:
            out.append(part.replace("no AcceleRATE target", "skipped the AcceleRATE target")
                           .replace("no Specialization", "skipped the Specialization"))
    return ", ".join(out)


def safe_save(what: str, fn) -> bool:
    """Run a storage write; on failure show a message instead of crashing the page."""
    try:
        fn()
        return True
    except Exception as e:  # Drive errors, network, permissions
        reason = ""
        try:
            import json as _json
            err = _json.loads(getattr(e, "content", b"{}"))["error"]
            reason = f" ({err.get('code')}: {err.get('message', '')[:140]})"
        except Exception:
            reason = f" ({type(e).__name__})"
        st.error(f"Couldn't save {what}{reason}. Nothing was lost on this page; try again, "
                 "or tell the admin if it keeps happening.")
        return False


def _current_setup() -> dict:
    """Archetype levels as they're set right now."""
    lv = {a: int(ss.get(f"lvl_{a}") or 0) for a in ARCHS}
    return {a: l for a, l in lv.items() if l}


def signin_form(form_key: str):
    """Load an existing profile by name, or create a new one (names are first come, first served)."""
    with st.form(form_key, border=False):
        name_in = st.text_input("Profile name", placeholder="e.g. brad", key=f"{form_key}_name",
                                help="Any name or email. Not case-sensitive.")
        c_load, c_new = st.columns(2)
        load = c_load.form_submit_button("Load", width="stretch")
        create = c_new.form_submit_button("Create new", width="stretch")
        if not (load or create):
            return
        name = P.normalize_email(name_in)
        if not name:
            st.error("Type a profile name.")
            return
        prof = P.load_profile(STORAGE, name)
        if load and prof is None:
            st.error(f"No profile called “{name}”. Check the spelling, or press Create new.")
            return
        if create and prof is not None:
            st.error(f"“{name}” is already taken. Pick another name, or press Load if it's yours.")
            return
        if create:
            prof = P.empty_profile()
            prof["archetype_levels"] = _current_setup()
            _store_club(prof)
            if not safe_save("the new profile", lambda: P.save_profile(STORAGE, name, prof)):
                return
        ss["email"], ss["profile"] = name, prof
        st.query_params["profile"] = name
        if load:
            ss["pending_profile"] = prof
        ss["note"] = ("ok", f"Created profile “{name}”. Your setup and builds save to it." if create
                      else f"Loaded profile “{name}”.")
        st.rerun()


# --- Sidebar: profile + setup ----------------------------------------------------------
with st.sidebar:
    st.header("Profile")
    if ss["email"]:
        st.markdown(f"Signed in as **{ss['email']}**")
        if st.button("Sign out", width="stretch"):
            ss["email"], ss["profile"] = None, None
            st.query_params.clear()
            st.rerun()
    else:
        signin_form("signin")
        st.caption("Load or create a profile to save your archetype levels and builds. "
                   "No password: anyone who types your profile name can open it.")

    st.header("Your setup")
    save_slot = st.container()  # Save setup button goes here, filled in below once values are known
    with st.expander("Archetype levels (masteries)"):
        st.caption("How far you've levelled each archetype. Mastery boosts unlock at levels 10, 30 and 55 "
                   "and apply to all your builds.")
        levels = {}
        for a in ARCHS:
            m1, m2 = RULES.archetypes[a].mastery_attrs
            ss.setdefault(f"lvl_{a}", 0)
            levels[a] = st.segmented_control(
                f"{a} · {m1} / {m2}", list(MASTERY_BRACKETS), format_func=MASTERY_BRACKETS.get,
                key=f"lvl_{a}", width="stretch") or 0
    if (pcp := ss.pop("pending_club_pick", None)) is not None:
        ss["club_pick"] = pcp
    _user_clubs = sorted((ss["profile"] or {}).get("clubs", {})) if ss["email"] else []
    _club_names = [FUI.PALACE] + _user_clubs + [FUI.CUSTOM]
    if ss.get("club_pick") not in _club_names:
        ss["club_pick"] = ss["club"] if ss["club"] in _club_names else FUI.PALACE

    def _pick_club():
        _use_club(ss["club_pick"], *_club_source(ss["club_pick"]), set_picker=False)
        ss["note"] = None

    st.selectbox("Club facilities", _club_names, key="club_pick", on_change=_pick_club,
                 help="Palace's facilities, a club you saved to your profile, or Custom to try your own mix.")
    with st.expander("Facilities in this club"):
        _used = B.club_cost(FAC_CAT, ss["club_levels"])
        st.progress(min(_used / ss["club_budget"], 1.0),
                    text=f"{FUI.money(_used)} of {FUI.money(ss['club_budget'])} budget used")
        for _line in FUI.summary_lines(FAC_CAT, ss["club_levels"]) or ["No facilities."]:
            st.caption(_line)
        if st.button("✏️ Edit facilities", width="stretch",
                     help="Change levels within the budget (with a value rating for each facility), fill what's left, "
                          "or save the club to your profile."):
            FUI.seed(FAC_CAT, ss["club_budget"], ss["club_levels"])
            ss["open_fac_editor"] = True
    _fac = B.club_facilities(FAC_CAT, ss["club_levels"])
    fac_attrs, fac_styles = dict(_fac.attributes), list(_fac.playstyles)

    with save_slot:
        if ss["email"]:
            if st.button("💾 Save setup", type="primary", width="stretch",
                         help="Saves your archetype levels and the club you picked to your profile."):
                prof = ss["profile"]
                prof["archetype_levels"] = {a: l for a, l in levels.items() if l}
                _store_club(prof)
                if safe_save("your setup", lambda: P.save_profile(STORAGE, ss["email"], prof)):
                    st.toast("Setup saved")
        else:
            st.caption("Load or create a profile above to save these.")

    # --- Admin: the Palace preset and shared-build moderation ------------------------
    with st.expander("Admin"):
        expected = _setting("PLANNER_ADMIN_PASSWORD") or _setting("FC_ADMIN_PASSWORD")
        if not ss.get("admin_ok"):
            pw = st.text_input("Admin password", type="password", key="admin_pw")
            if st.button("Unlock", width="stretch"):
                if expected and pw == expected:
                    ss["admin_ok"] = True
                    st.rerun()
                st.error("Wrong password." if expected else "No admin password is configured.")
        else:
            st.caption("Admin unlocked. You can now:\n- change the **Palace** preset everyone sees: pick Palace "
                       "under Club facilities, ✏️ Edit facilities, **Save as Palace preset**;\n- see who shared "
                       "each shared build and 🗑 delete junk ones.")

profile = B.Profile(archetype_levels={a: l for a, l in levels.items() if l},
                    facilities=_fac)

st.title("Clubs Archetype Optimizer")
st.caption("FC 27 Season 3 · outfield archetypes")

# --- Archetype + body ---------------------------------------------------------------
CATS = B.categories(ROLES)
LEVELS = B.level_names(ROLES)


def ft_in(cm: int) -> str:
    inches = round(cm / 2.54)
    return f"{inches // 12}'{inches % 12}\""


def lbs(kg: int) -> str:
    return f"{round(kg * 2.20462)} lbs"


def ft_in_cm(cm: int) -> str:  # 175 and 176 cm are both 5'9"; the cm keeps them apart
    return f"{ft_in(cm)} · {cm} cm"


c1, c2, c3, c4 = st.columns([1.2, 0.7, 1, 1])
arch_name = c1.selectbox("Archetype", ARCHS, key="arch")
if ss.get("last_arch") not in (None, arch_name):
    ss["note"] = None  # a plan message belongs to the archetype it was made for
ss["last_arch"] = arch_name
arch = RULES.archetypes[arch_name]
h_lo, h_hi = arch.height_range
w_lo, w_hi = arch.weight_range
level = c2.number_input("Level", 1, B.MAX_LEVEL, key="level")
hk, wk = f"h_{arch_name}", f"w_{arch_name}"
# First visit to an archetype: start at its first role's suggested body.
_dh, _dw = B.role_body(RULES, ROLES, arch_name, ss.get(f"role_{arch_name}", B.role_names(ROLES, arch_name)[0]))
ss[hk] = min(max(int(ss.get(hk, _dh)), h_lo), h_hi)
ss[wk] = min(max(int(ss.get(wk, _dw)), w_lo), w_hi)
height = c3.select_slider("Height", list(range(h_lo, h_hi + 1)), key=hk, format_func=ft_in_cm,
                          help=f"{arch_name}: {ft_in(h_lo)} to {ft_in(h_hi)}. Default {ft_in(arch.default_height)}.")
weight = c4.select_slider("Weight", list(range(w_lo, w_hi + 1)), key=wk, format_func=lbs,
                          help=f"{arch_name}: {lbs(w_lo)} to {lbs(w_hi)}. Default {lbs(arch.default_weight)}.")

owned_free = set(arch.signatures) | set(fac_styles)
reachable = [p for p in B.reachable_playstyles(RULES, arch_name, list(RULES.playstyles)) if p not in owned_free]


# --- Optimizer ------------------------------------------------------------------------
def _pr_key(cat):
    return f"pr_{arch_name}_{cat}"


def _apply_role(set_body: bool = True):
    """Picking a role sets the sliders and the role's height/weight (once; you can change them after)."""
    r = B.get_role(ROLES, arch_name, ss[f"role_{arch_name}"])
    for cat in CATS:
        ss[_pr_key(cat)] = LEVELS[r["priorities"][cat]]
    ss["pr_ver"] = ss.get("pr_ver", 0) + 1  # redraw the picker with the role's levels
    if set_body:
        ss[hk], ss[wk] = B.role_body(RULES, ROLES, arch_name, ss[f"role_{arch_name}"])


def _role_body_to_sliders():
    ss[hk], ss[wk] = B.role_body(RULES, ROLES, arch_name, ss[f"role_{arch_name}"])


SPEC_PREFIX = "spec:"  # Specializations listed in the PlayStyle picker are stored as "spec:Name"
spec_key, wantps_key = f"spec_{arch_name}", f"wantps_{arch_name}"


def _spec_to_picker():
    """Specialization dropdown changed: show the same one in the PlayStyle picker."""
    cur = [x for x in ss.get(wantps_key, []) if not x.startswith(SPEC_PREFIX)]
    if ss.get(spec_key, "None") != "None":
        cur.append(SPEC_PREFIX + ss[spec_key])
    ss[wantps_key] = cur


def _picker_to_spec():
    """PlayStyle picker changed: a Specialization picked there sets the dropdown (one at a time)."""
    val = ss.get(wantps_key, [])
    specs = [x for x in val if x.startswith(SPEC_PREFIX)]
    if specs:
        last = specs[-1]
        ss[wantps_key] = [x for x in val if not x.startswith(SPEC_PREFIX)] + [last]
        ss[spec_key] = last[len(SPEC_PREFIX):]
    elif ss.get(spec_key, "None") != "None":
        ss[spec_key] = "None"  # removed from the picker -> removed from the dropdown


role_key = f"role_{arch_name}"
ss.setdefault(role_key, B.role_names(ROLES, arch_name)[0])
if _pr_key("Pace") not in ss:
    _apply_role(set_body=False)  # body was set above, before its sliders drew

with st.expander("⚡ Optimizer: plan a level-70 build", expanded=not ss["bought"].get(arch_name)):
    o1, o2, o3, o4 = st.columns([1.2, 1, 1, 1.1])
    o1.selectbox("Start from a role", B.role_names(ROLES, arch_name), key=role_key, on_change=_apply_role,
                 help="Fills in priorities, height & weight, Specialization and AcceleRATE for that role. "
                      "Change anything you like after.")
    rdef = B.get_role(ROLES, arch_name, ss[role_key])
    rh, rw = B.role_body(RULES, ROLES, arch_name, ss[role_key])
    role_spec, role_acc = rdef.get("specialization"), rdef.get("accelerate")
    spec = o2.selectbox("Specialization", ["None"] + list(arch.specializations),
                        format_func=lambda x: f"{x} (role's pick)" if x == role_spec else x,
                        help="Optional. Unlocking one costs a lot of AP (300-600). "
                             "You can also pick it in the PlayStyles box below.",
                        key=spec_key, on_change=_spec_to_picker)
    accel = o3.selectbox("AcceleRATE", [f"Role default ({role_acc or 'any'})", "Any", "Explosive", "Lengthy"],
                         key=f"acc_{arch_name}")
    o4.write("")
    o4.button(f"↺ Role's height & weight ({ft_in(rh)}, {lbs(rw)})", on_click=_role_body_to_sliders,
              width="stretch", help="The optimizer plans for the height and weight at the top. "
                                    "This puts them back to the role's suggestion.")

    st.markdown("**Priorities** · Off = no points · Medium = 75+ · High = 80+ · Very high = 84+ · "
                "**Max** = the group's key stats pushed hard (pace up to 97+), the rest 87+")
    st.caption("Click a bar to set each group. Nothing but pace goes past 95. Long Shots, Slide Tackle, Heading, "
               "Jumping and Crossing are lower priority and get leftover points. Stamina is at least 80 "
               "(midfielders: up to 85 with Physical).")
    priorities = {cat: LEVELS.index(ss[_pr_key(cat)]) for cat in CATS}
    descr = {}
    for cat in CATS:
        g = ROLES["categories"][cat]
        descr[cat] = ("Key: " + ", ".join(g["key"])
                      + (f" · Also: {', '.join(g['core'])}" if g["core"] else "")
                      + (f" · Lower priority: {', '.join(g['light'])}" if g["light"] else ""))
    picked = priority_picker(descr, LEVELS, priorities, key=f"prio_{arch_name}_{ss.get('pr_ver', 0)}")
    if picked is not None and picked != priorities:
        for cat, v in picked.items():
            ss[_pr_key(cat)] = LEVELS[v]
        st.rerun()
    role_extra = rdef.get("extra") or {}
    role_down = rdef.get("downplay") or []
    _tgt = ", ".join(f"{k} {v}" for k, v in role_extra.items())
    _less = ("; less: " + ", ".join(role_down)) if role_down else ""
    use_extra = st.checkbox(
        "Match role-specific targets: " + (_tgt or "none") + _less,
        True, key=f"useextra_{arch_name}_{ss[role_key]}",
        help="'Less' stats get no minimum, only leftover points (e.g. a centre-back's Dribbling).") \
        if (role_extra or role_down) else False

    sc1, sc2, _ = st.columns([1, 1, 1])
    want_stars = {}
    for col_, stat in zip((sc1, sc2), B.STARS):
        st0, mx, tier = arch.stars[stat]
        k = f"opt_{stat}_{arch_name}"
        # Weak Foot defaults to 4★ for planned builds (every archetype can reach it).
        default_star = min(max(4, st0), mx) if stat == "Weak Foot" else st0
        ss.setdefault(k, ss["stars"].get(arch_name, {}).get(stat, default_star))
        want_stars[stat] = col_.select_slider(
            stat, list(range(st0, mx + 1)), key=k,
            format_func=lambda n, mx=mx: "★" * n + "☆" * (mx - n),
            help=f"{arch_name} goes from {st0}★ to {mx}★ ({B.star_cost(stat, tier, st0, mx)} AP to max). "
                 "Stars are bought before attributes.")

    p1, p2, p3 = st.columns([2.4, 0.8, 0.8])
    _slots = B.slots_for_level(B.MAX_LEVEL)
    _spec_opts = [SPEC_PREFIX + n for n in arch.specializations]
    _cur_spec = ss.get(spec_key, "None")
    ss.setdefault(wantps_key, [SPEC_PREFIX + _cur_spec] if _cur_spec != "None" else [])
    _picked = p1.multiselect(
        "PlayStyles & Specialization to unlock (leave empty to pick automatically)", reachable + _spec_opts,
        format_func=lambda x: (f"⭐ {x[len(SPEC_PREFIX):]} · Specialization → "
                               f"{arch.specializations[x[len(SPEC_PREFIX):]]['playstyle_plus']}")
        if x.startswith(SPEC_PREFIX) else x,
        max_selections=_slots + 1, key=wantps_key, on_change=_picker_to_spec,
        help=f"Up to {_slots} PlayStyles plus one ⭐ Specialization (same as the dropdown above). "
             "Signature and facility PlayStyles are already yours and don't use a slot.")
    want_ps = [x for x in _picked if not x.startswith(SPEC_PREFIX)]
    if len(want_ps) > _slots:
        p1.warning(f"Only {_slots} PlayStyle slots; using the first {_slots}.")
        want_ps = want_ps[:_slots]
    _owned = [f"{p} ({ss['club']} facility)" for p in fac_styles] + \
             [f"{p} (signature)" for p in arch.signatures if p not in fac_styles]
    if _owned:
        p1.caption("Already yours, so not in the list: " + ", ".join(_owned) + ".")
    p2.write(""); p3.write("")
    go = p2.button("Optimize", type="primary", width="stretch")
    surprise = p3.button("🎲 Reallocate", width="stretch", key="reroll_panel",
                         help="Same settings, a different spread of points, pushing one or two of your "
                              "top-priority stats extra high. Optimize always gives the same build.")
    st.caption("Att. Position, FK Accuracy, Penalties and Volleys only get points when a PlayStyle or "
               "Specialization needs them.")

    def run_plan(reroll: bool):
        """Plan with the settings above. reroll = same settings, a different spread of points."""
        plan = B.optimize_priorities(
            RULES, profile, ROLES, arch_name, priorities, height, weight,
            extra=role_extra if use_extra else None, downplay=role_down if use_extra else None,
            stars=want_stars, playstyles=want_ps or None,
            playstyle_pool=None if want_ps else rdef.get("playstyles"),
            specialization=None if spec == "None" else spec,
            accelerate=role_acc if accel.startswith("Role default") else (None if accel == "Any" else accel),
            seed=random.randrange(1_000_000) if reroll else None)
        out = plan.outcome
        if out.feasible:
            _snapshot(arch_name)
            ss["bought"][arch_name] = dict(out.build.bought)
            ss["equipped"][arch_name] = list(plan.playstyles)
            ss["stars"][arch_name] = dict(out.build.stars)
            ss["ver"] += 1
            ss["pending_level"] = True
            r_ = out.result
            extras = [f"{ft_in(plan.height)}, {lbs(plan.weight)}"]
            if plan.accelerate:
                extras.append(plan.accelerate)
            if plan.specialization:
                extras.append(f"{plan.specialization} unlocked")
            left = r_.ap_budget - r_.ap_spent
            extras.append("all AP spent" if left == 0 else f"{left} AP left")
            note = f"{'Reallocated' if reroll else 'Optimized'}: {' · '.join(extras)}."
            if plan.relaxed:
                note += f" Not everything fit, so: {_friendly_relaxed(plan.relaxed)}."
            if plan.spikes:
                note += f" Extra focus this time: {', '.join(plan.spikes)}."
            ss["note"] = ("ok", note)
        else:
            ss["note"] = ("err", f"Can't fit that: {out.message}")
        st.rerun()

    if go or surprise:
        run_plan(reroll=surprise)

if ss["note"]:
    kind, msg = ss["note"]
    (st.success if kind == "ok" else st.error)(msg)

# --- Summary + tabs -------------------------------------------------------------------
bought = ss["bought"].setdefault(arch_name, {})
budget, exact = B.ap_for_level(RULES, level)
stars = ss["stars"].setdefault(arch_name, {})
spec_eq = ss["spec_equip"].setdefault(arch_name, {})
res = B.evaluate(RULES, profile, B.Build(arch_name, level, height, weight, dict(bought),
                                         ss["equipped"].get(arch_name, []), dict(stars), dict(spec_eq)))

def save_build_ui(key: str):
    """Name + save the current build (or sign in first)."""
    if not ss["email"]:
        st.caption("Load or create a profile to save builds.")
        signin_form(f"signin_{key}")
        return
    name = st.text_input("Build name", placeholder=f"e.g. {arch_name} Sunday league", key=f"bname_{key}")
    if st.button("💾 Save", type="primary", width="stretch", key=f"bsave_{key}"):
        if not name.strip():
            st.error("Give the build a name first.")
            return
        ss["profile"]["builds"][name.strip()] = {**P.build_to_dict(
            B.Build(arch_name, level, height, weight, dict(bought), ss["equipped"].get(arch_name, []),
                    dict(stars), dict(spec_eq))), "club": ss["club"], "facilities": _club_snapshot()}
        if safe_save("the build", lambda: P.save_profile(STORAGE, ss["email"], ss["profile"])):
            ss["note"] = ("ok", f"Saved build **{name.strip()}**.")
            st.rerun()


m1, m2, m3 = st.columns(3)
m1.metric("AP spent", f"{res.ap_spent:,} / {res.ap_budget:,}")
m2.metric("AcceleRATE", res.accelerate)
unlocked_specs = [n for n, s_ in res.specializations.items() if s_["met"]]
m3.metric("Specialization", ", ".join(unlocked_specs) or "none yet")

@st.cache_resource(show_spinner=False)
def _role_builds(engine_version: float, data_version: float):
    return FV.role_builds(RULES, ROLES)


def _this_build_target() -> FV.RoleBuild:
    """The build on screen as the facilities see it: what you'd buy with no facilities
    (bought + current facility boosts), and the PlayStyles you use or your role wants."""
    ref = {}
    for a_, at in arch.attrs.items():
        v = at.start + bought.get(a_, 0) + (fac_attrs.get(a_, 0) if bought.get(a_, 0) else 0)
        if v > at.start:
            ref[a_] = min(v, at.cap) - at.start
    b_ = B.Build(arch_name, level, height, weight, ref, list(ss["equipped"].get(arch_name, [])))
    pool = list(dict.fromkeys(list(b_.playstyles) + list(B.get_role(ROLES, arch_name, ss[role_key]).get("playstyles") or [])))
    return FV.RoleBuild(arch_name, "this build", b_, B.evaluate(RULES, B.Profile(), b_), pool)


def _apply_club(budget: int, levels: dict):
    levels = {k: v for k, v in levels.items() if v}
    src_b, src_l = _club_source(ss["club"])
    same = (int(budget), levels) == (src_b, {k: v for k, v in src_l.items() if v})
    _use_club(ss["club"] if same else FUI.CUSTOM, budget, levels)
    ss["note"] = None if same else ("ok", "Using your Custom facilities. Save the club to keep it, or pick "
                                          "another club to go back.")


def _save_club(name: str, budget: int, levels: dict) -> bool:
    ss["profile"].setdefault("clubs", {})[name] = {"budget": int(budget), "levels": {k: v for k, v in levels.items() if v}}
    _use_club(name, budget, levels)
    _store_club(ss["profile"])
    if safe_save("the club", lambda: P.save_profile(STORAGE, ss["email"], ss["profile"])):
        ss["note"] = ("ok", f"Saved club **{name}**. Pick it any time under Club facilities.")
        return True
    return False


def _delete_club(name: str):
    ss["profile"].get("clubs", {}).pop(name, None)
    _use_club(FUI.PALACE, *_club_source(FUI.PALACE))
    _store_club(ss["profile"])
    safe_save("the change", lambda: P.save_profile(STORAGE, ss["email"], ss["profile"]))


def _save_palace(budget: int, levels: dict) -> bool:
    if safe_save("the Palace facilities", lambda: P.save_club(STORAGE, budget, levels)):
        ss["fac_ver"] += 1
        _palace_club.clear()  # for everyone, not just this session
        _use_club(FUI.PALACE, budget, levels)
        ss["note"] = ("ok", "Saved the Palace preset for everyone.")
        return True
    return False


if ss.pop("open_fac_editor", False):
    _rbs = _role_builds(B._LOADED_MTIME, _data_version())
    FUI.editor({
        "cat": FAC_CAT, "rules": RULES, "roles": ROLES, "club": ss["club"],
        "user_clubs": sorted((ss["profile"] or {}).get("clubs", {})) if ss["email"] else [],
        "signed_in": bool(ss["email"]), "admin": bool(ss.get("admin_ok")),
        **({"target": "your build", "target_rbs": [_this_build_target()]} if bought else
           {"target": f"the {ss[role_key]} {arch_name} preset",
            "target_rbs": [r_ for r_ in _rbs if r_.archetype == arch_name and r_.role == ss[role_key]]}),
        "apply": _apply_club, "save_club": _save_club, "delete_club": _delete_club, "save_palace": _save_palace,
    })


def build_from_dict(bd: dict) -> B.Build:
    return B.Build(bd["archetype"], int(bd["level"]), int(bd["height"]), int(bd["weight"]),
                   {k: int(v) for k, v in bd.get("bought", {}).items()}, list(bd.get("playstyles", [])),
                   {k: int(v) for k, v in bd.get("stars", {}).items()}, dict(bd.get("spec_equip") or {}))


def cheat_sheet_button(build: B.Build, title: str, key: str, label="📄 Cheat sheet", club: dict | None = None, **kw):
    """Download a PNG of the build to follow in game (made only when clicked). club: the
    facilities the build was saved with (default: the ones in use now)."""
    c = club or _club_snapshot()  # read now: the callable runs on another thread
    head, lines, total = _club_text(c)
    prof = dataclasses.replace(profile, facilities=B.club_facilities(FAC_CAT, c["levels"]))
    st.download_button(label, data=lambda: CS.png_bytes(CS.render(RULES, prof, build, title, club=c["name"],
                                                                   fac_head=head, fac_lines=lines,
                                                                   fac_total="Adds up to: " + (total or "nothing"))),
                       file_name=f"{re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_') or 'build'}_cheat_sheet.png",
                       mime="image/png", key=key, on_click="ignore",
                       help="A picture of the build to keep on your phone while you set it up in game: "
                            "the value to buy each attribute up to, the total after masteries, body and "
                            "facilities, the facilities it was made with, and your PlayStyles.", **kw)


b1, b2, b3 = st.columns(3)
with b1.popover("💾 Save build", width="stretch"):
    save_build_ui("pop")
with b2:
    cheat_sheet_button(B.Build(arch_name, level, height, weight, dict(bought), ss["equipped"].get(arch_name, []),
                               dict(stars), dict(spec_eq)), arch_name, "cs_current", width="stretch")
if b3.button("↺ Clear build", width="stretch",
             help="Back to the archetype's starting values: no points, no extra stars. "
                  "Handy for entering a build by hand."):
    _snapshot(arch_name)
    ss["bought"][arch_name] = {}
    ss["stars"][arch_name] = {}
    ss["equipped"][arch_name] = []
    ss["spec_equip"][arch_name] = {}
    ss["ver"] += 1
    ss["note"] = None
    st.rerun()
for p in res.problems:
    if "chosen but" not in p:
        st.warning(p)


def _status(s_):
    if s_["met"]:
        return "✅ unlocked"
    if not s_["reachable"]:
        return "❌ out of reach"
    return ", ".join(f"+{v} {k}" for k, v in s_["missing"].items()) + f" ({s_['ap_needed']} AP)"


n_ps = sum(1 for p in res.playstyles if res.playstyles[p]["met"] and p not in owned_free)
n_saved = len(ss["profile"]["builds"]) if ss["email"] else 0
VIEWS = {"attr": "📊 Attributes", "ps": f"🎯 PlayStyles · {n_ps} unlocked",
         "spec": f"⭐ Specializations · {len(unlocked_specs)}/3", "saved": f"💾 Builds · {n_saved}"}
ss.setdefault("view", "attr")
if pv := ss.pop("pending_view", None):
    ss["view"] = pv


def _keep_a_view():  # clicking the selected view again would deselect it; stay put instead
    if ss["view"] is None:
        ss["view"] = ss.get("last_view", "attr")
    ss["last_view"] = ss["view"]


view = st.segmented_control("View", list(VIEWS), format_func=VIEWS.get, key="view", on_change=_keep_a_view,
                            label_visibility="collapsed", width="stretch") or "attr"
ss["last_view"] = view

if view == "attr":
    show_boosts = st.toggle("Show boosts", True, key="show_boosts",
                            help="Off = the in-game 'Attribute Totals: OFF' view: starting values plus what you buy, "
                                 "without facilities, masteries or height/weight. Shows what to buy up to in game.")
    marks: dict[str, list[dict]] = {}
    targets = [(p, RULES.playstyles[p]) for p in ss["equipped"].get(arch_name, [])[:res.slots]
               if p in RULES.playstyles and p not in owned_free]
    # The swapped-in Specialization, or the one picked in the optimizer if none is swapped in yet.
    _sp = spec_eq.get("spec") or (spec if spec != "None" else None)
    if _sp in arch.specializations:
        targets.append((_sp, arch.specializations[_sp]["reqs"]))
    for label, reqs in targets:
        for attr, v in reqs.items():
            marks.setdefault(attr, []).append({"v": int(v), "label": label})
    data = board_data(RULES, arch, profile, height, weight, bought, budget, show_boosts=show_boosts,
                      stars=res.stars, marks=marks)
    data = {**data, "can_undo": bool(ss["undo"].get(arch_name)), "has_build": bool(bought)}
    new, action = attribute_board(data, key=f"board_{arch_name}_{ss['ver']}")
    if action and action.get("t") != ss.get("last_board_action"):
        ss["last_board_action"] = action.get("t")
        if action.get("kind") == "reroll":
            run_plan(reroll=True)
        elif action.get("kind") == "undo" and (u_ := ss["undo"].pop(arch_name, None)):
            ss["bought"][arch_name], ss["equipped"][arch_name] = u_["bought"], u_["equipped"]
            ss["stars"][arch_name], ss["spec_equip"][arch_name] = u_["stars"], u_["spec_equip"]
            ss["pending_star_sync"] = (arch_name, dict(u_["stars"]))
            ss["ver"] += 1
            ss["note"] = ("ok", "Undone: back to the build before your last change.")
            st.rerun()
    if new is not None and (new[0] != bought or new[1] != res.stars):
        ss["bought"][arch_name], ss["stars"][arch_name] = new
        ss["pending_star_sync"] = (arch_name, dict(new[1]))  # optimizer pickers follow the board
        st.rerun()
    st.caption("Drag or click a bar to set what you buy, or use − / + for one point. "
               "Hover a stat for its breakdown and the price of the next point."
               + ("" if exact else f" Level {level}'s AP total is estimated (exact at milestones and 55+)."))

def _need_text(s_) -> str:
    if s_["met"]:
        return "Unlocked"
    if not s_["reachable"]:
        return "Out of reach for this archetype"
    return "Needs " + ", ".join(f"+{v} {k}" for k, v in s_["missing"].items()) + f" ({s_['ap_needed']} AP)"


def _ring(ps_: str) -> str:
    return PSUI.GROUP_COLORS[PSUI.group_of(ps_)]


if view == "ps":
    eq = [p for p in ss["equipped"].get(arch_name, []) if p in res.playstyles and p not in owned_free]
    slot_list = [{"level": lv, "open": level >= lv, "ps": None} for lv in B.SLOT_LEVELS]
    for i, p in enumerate([p for p in eq][:res.slots]):
        slot_list[i]["ps"] = p
    owned_label = {**{p: "Facility" for p in fac_styles}, **{p: "Signature" for p in arch.signatures}}
    ps_data = {
        "level": level, "slots": slot_list,
        "signatures": [{"name": sg, "plus": level >= lv, "plus_level": lv, "glyph": PSUI.glyph(sg), "ring": _ring(sg)}
                       for sg, lv in zip(arch.signatures, B.SIGNATURE_PLUS_LEVELS)],
        "facility": [{"name": p, "glyph": PSUI.glyph(p), "ring": _ring(p)}
                     for p in fac_styles if p not in arch.signatures],
        "playstyles": [{"name": p, "glyph": PSUI.glyph(p), "ring": _ring(p), "met": s_["met"],
                        "need": _need_text(s_), "owned": owned_label.get(p),
                        "reqs": ", ".join(f"{k} {v}" for k, v in RULES.playstyles[p].items())}
                       for p, s_ in res.playstyles.items()],
        "specs": [{"name": n, "plus": s_["playstyle_plus"], "met": s_["met"], "need": _need_text(s_),
                   "glyph": PSUI.glyph(s_["playstyle_plus"]), "ring": _ring(s_["playstyle_plus"]),
                   "reqs": ", ".join(f"{k} {v}" for k, v in arch.specializations[n]["reqs"].items())}
                  for n, s_ in res.specializations.items()],
        "spec_equip": spec_eq or None,
        "groups": [[g, names] for g, names in PSUI.GROUPS.items()],
        "group_colors": PSUI.GROUP_COLORS,
    }
    picked_lo = PSUI.loadout(ps_data, key=f"loadout_{arch_name}_{ss['ver']}")
    if picked_lo is not None:
        new_eq = [p for p in picked_lo["slots"] if p]
        new_spec = picked_lo["spec"] or {}
        if new_eq != eq or new_spec != spec_eq:
            ss["equipped"][arch_name] = new_eq
            ss["spec_equip"][arch_name] = dict(new_spec)
            st.rerun()
    if spec_eq and not res.specializations.get(spec_eq.get("spec"), {}).get("met"):
        st.warning(f"{spec_eq['spec']} is swapped in but its requirements aren't met with this build.")
    st.caption("Badge edges are coloured by group. Signatures turn gold (PlayStyle+) at levels "
               f"{B.SIGNATURE_PLUS_LEVELS[0]} and {B.SIGNATURE_PLUS_LEVELS[1]}. "
               "Your slotted PlayStyles and Specialization also show as markers on the attribute bars.")

if view == "spec":
    rows = []
    for name, s_ in res.specializations.items():
        d = arch.specializations[name]
        rows.append({"Specialization": name, "PlayStyle+": s_["playstyle_plus"],
                     "Needs (bought points)": ", ".join(f"{k} {v}" for k, v in d["reqs"].items())
                                             + ("" if d["confirmed"] else " (+ one unconfirmed)"),
                     "Status": _status(s_)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("A Specialization lets you swap a Signature for its PlayStyle+. Only one can be active.")

    def _smart_unlock(name: str):
        u = B.smart_unlock(RULES, profile, B.Build(arch_name, level, height, weight, dict(bought),
                                                   ss["equipped"].get(arch_name, []), dict(stars), dict(spec_eq)),
                           name, ROLES, priorities, role_extra if use_extra else None,
                           role_down if use_extra else None)
        _snapshot(arch_name)
        ss["bought"][arch_name] = u.bought
        ss[spec_key] = name  # the optimizer keeps it if you re-plan
        _spec_to_picker()
        ss["ver"] += 1
        fmt = lambda d, sign: ", ".join(f"{sign}{v} {k}" for k, v in sorted(d.items(), key=lambda t: -t[1]))
        msg = f"Unlocked **{name}**: {fmt(u.added, '+')}."
        if u.removed:
            msg += f" Paid for with {fmt(u.removed, '−')} (your lowest priorities first)."
        msg += f" {u.ap_left} AP left." if u.ap_left else " All AP spent."
        if u.lost:
            msg += " To fit, a few stats dipped below their priority minimums: " + ", ".join(u.lost[:6]) \
                   + (" …" if len(u.lost) > 6 else "") + "."
        msg += " Swap it in on the PlayStyles tab."
        ss["note"] = ("ok", msg)

    todo = [n for n, s_ in res.specializations.items() if not s_["met"] and s_["reachable"]]
    if todo:
        st.markdown("**Smart unlock** · adds the points a Specialization needs, then takes points back from "
                    "your lowest-priority stats (the optimizer's priority bars) so your AP still adds up.")
        for col_, n in zip(st.columns(len(todo)), todo):
            col_.button(f"✨ Unlock {n}", key=f"smart_{arch_name}_{n}", width="stretch",
                        on_click=_smart_unlock, args=(n,),
                        help=f"Needs {_status(res.specializations[n])}. Keeps your slotted PlayStyles' "
                             "requirements and pace at 90+.")

@st.cache_data(ttl=120, show_spinner=False)
def shared_builds(ver: int) -> list[dict]:
    try:
        return P.load_shared(STORAGE)
    except Exception:
        return []


ss.setdefault("shared_ver", 0)


def _shared_write(what: str, fn) -> bool:
    ok = safe_save(what, fn)
    if ok:
        ss["shared_ver"] += 1
        shared_builds.clear()  # everyone sees the change on their next rerun
    return ok


def _unique_name(base: str, taken) -> str:
    base = base.strip()[:40] or "Shared build"
    n, i = base, 2
    while n in taken:
        n, i = f"{base} ({i})", i + 1
    return n


def my_builds():
    builds = ss["profile"]["builds"]
    mine_shared = {s_["build_name"]: s_ for s_ in shared_builds(ss["shared_ver"]) if s_["shared_by"] == ss["email"]}
    c_l, c_r = st.columns([1, 1.6])
    with c_l:
        st.markdown("**Save the current build**")
        save_build_ui("tab")
    with c_r:
        st.markdown("**Your builds**")
        if not builds:
            st.caption("Nothing saved yet.")
        for n in sorted(builds, key=lambda n: builds[n].get("saved_at", ""), reverse=True):
            bd = builds[n]
            sh = mine_shared.get(n)
            r1, r2, r3, r4, r5 = st.columns([1.8, 0.6, 0.75, 0.85, 0.7])
            r1.markdown(f"**{n}**" + (" · 🔗 shared" if sh else "") + f"  \n{bd['archetype']} · level {bd['level']} · "
                        f"{ft_in(int(bd['height']))}, {lbs(int(bd['weight']))}")
            if r2.button("Load", key=f"load_{n}", width="stretch"):
                ss["pending_build"] = bd
                ss["note"] = ("ok", f"Loaded saved build **{n}**.")
                ss["pending_view"] = "attr"
                st.rerun()
            with r3:
                cheat_sheet_button(build_from_dict(bd), n, f"cs_{n}", label="📄 Sheet", width="stretch",
                                   club=_build_club(bd))
            with r4.popover("🔗 Share", width="stretch"):
                st.caption("Shared builds show the archetype and your description to everyone. "
                           "Your profile name isn't shown. Sharing again updates the shared copy.")
                desc = st.text_area("Description", value=sh["description"] if sh else "", max_chars=P.DESC_MAX,
                                    key=f"sdesc_{n}", placeholder="e.g. Pacey wing-back, overlaps and crosses. "
                                                                  "Pinged Pass+ from Pioneer.")
                if st.button("Update shared copy" if sh else "Share", type="primary", key=f"share_{n}",
                             width="stretch"):
                    if len(desc.strip()) < 5:
                        st.error("Add a short description first.")
                    elif _shared_write("the shared build",
                                       lambda: P.share_build(STORAGE, ss["email"], n, desc, bd)):
                        ss["note"] = ("ok", f"Shared **{n}**. It's on the Shared builds list now.")
                        st.rerun()
                if sh and st.button("Unshare", key=f"unshare_{n}", width="stretch"):
                    if _shared_write("the change", lambda: P.unshare_build(STORAGE, sh["id"])):
                        ss["note"] = ("ok", f"**{n}** is no longer shared.")
                        st.rerun()
            if r5.button("Delete", key=f"del_{n}", width="stretch",
                         help="Deletes your saved copy. A shared copy stays shared until you unshare it."):
                del builds[n]
                if safe_save("the change", lambda: P.save_profile(STORAGE, ss["email"], ss["profile"])):
                    st.rerun()


def shared_list():
    allb = shared_builds(ss["shared_ver"])
    admin = bool(ss.get("admin_ok"))
    counts = {}
    for s_ in allb:
        counts[s_["archetype"]] = counts.get(s_["archetype"], 0) + 1
    opts = ["All"] + [a for a in RULES.archetypes if a in counts]
    c_f, c_n = st.columns([1, 2])
    pick = c_f.selectbox("Archetype", opts, key="shared_filter",
                         format_func=lambda a: f"All archetypes ({len(allb)})" if a == "All" else f"{a} ({counts[a]})")
    c_n.caption("Builds other players shared. Load one to tweak it, or save a copy to your builds. "
                "Loading one keeps your own club facilities; the cheat sheet shows the ones it was made with." + (" **Admin:** you see who shared each one."
                                                                          if admin else ""))
    rows = [s_ for s_ in allb if pick == "All" or s_["archetype"] == pick]
    if not rows:
        st.caption("No shared builds yet. Share one from **My builds**.")
    for s_ in rows:
        bd = s_["build"]
        try:
            b_ = build_from_dict(bd)
            r_ = B.evaluate(RULES, profile, b_)
        except Exception:
            continue
        specs = [n for n, v in r_.specializations.items() if v["met"]]
        mine = ss["email"] and s_["shared_by"] == ss["email"]
        with st.container(border=True):
            t1, t2 = st.columns([2.4, 1.6])
            t1.markdown(f"**{b_.archetype}** · level {b_.level} · {ft_in(b_.height)}, {lbs(b_.weight)}"
                        + (" · *yours*" if mine else "") + f"  \n{s_['description']}")
            ps_ = [p for p in b_.playstyles if p not in RULES.archetypes[b_.archetype].signatures]
            t1.caption(("⭐ " + ", ".join(specs) + " · " if specs else "") + ("PlayStyles: " + ", ".join(ps_)
                       if ps_ else "No PlayStyles picked") + f" · shared {s_['shared_at'][:10]}"
                       + (f" · by **{s_['shared_by']}**" if admin else ""))
            club_ = _build_club(bd, own=bool(mine))
            if club_:
                h_, l_, tot_ = _club_text(club_)
                t1.caption(f"Facilities: **{h_}** · " + (", ".join(x.split(" · ")[0] for x in l_) or "none")
                           + (f" → {tot_}" if tot_ else ""))
            else:
                t1.caption(f"Facilities: {bd.get('club') or 'not saved with this build'}")
            with t2:
                a1, a2 = st.columns(2)
                if a1.button("Load", key=f"sload_{s_['id']}", width="stretch"):
                    ss["pending_build"] = bd
                    ss["note"] = ("ok", f"Loaded the shared {b_.archetype} build.")
                    ss["pending_view"] = "attr"
                    st.rerun()
                with a2:
                    cheat_sheet_button(b_, s_["description"][:40] or b_.archetype, f"scs_{s_['id']}",
                                       label="📄 Sheet", width="stretch", club=club_)
                a3, a4 = st.columns(2)
                if ss["email"] and a3.button("💾 Save copy", key=f"scopy_{s_['id']}", width="stretch"):
                    name = _unique_name(s_["description"].split(".")[0], ss["profile"]["builds"])
                    ss["profile"]["builds"][name] = {**bd, "saved_at": P.build_to_dict(b_)["saved_at"],
                                                    "club": ss["club"], "facilities": _club_snapshot()}
                    if safe_save("the build", lambda: P.save_profile(STORAGE, ss["email"], ss["profile"])):
                        ss["note"] = ("ok", f"Saved a copy as **{name}** in My builds.")
                        st.rerun()
                if (mine or admin) and a4.button("Unshare" if mine else "🗑 Delete", key=f"sdel_{s_['id']}",
                                                 width="stretch"):
                    if _shared_write("the change", lambda: P.unshare_build(STORAGE, s_["id"])):
                        st.rerun()


if view == "saved":
    mode = st.segmented_control("Builds", ["My builds", "Shared builds"], default="My builds",
                                key="builds_mode", label_visibility="collapsed") or "My builds"
    if mode == "Shared builds":
        shared_list()
    elif not ss["email"]:
        st.markdown("**Load or create a profile to save builds.** Any name works, e.g. *brad*.")
        c_l, _ = st.columns([1, 1])
        with c_l:
            signin_form("signin_saved")
    else:
        my_builds()
