"""Pro Clubs Build Planner — plan a build by hand on the attribute board, or let
the optimizer plan a level-70 one for a role. Game rules: builder.py / builder_data/.

Run: streamlit run app.py   (from build_planner/)
"""
import random

import pandas as pd
import streamlit as st

import builder as B
import profiles as P
from board import attribute_board, board_data
from storage import _setting, get_storage

st.set_page_config(page_title="Pro Clubs Build Planner", page_icon="🛠️", layout="wide")


@st.cache_resource
def _rules():
    return B.load_rules(), B.load_roles()


RULES, ROLES = _rules()
ARCHS = list(RULES.archetypes)
STORAGE = get_storage()
ss = st.session_state
ss.setdefault("bought", {})      # archetype -> {attr: points}
ss.setdefault("equipped", {})    # archetype -> [playstyles]
ss.setdefault("ver", 0)          # bump to redraw widgets after loading a plan
ss.setdefault("note", None)
ss.setdefault("level", B.MAX_LEVEL)
ss.setdefault("fac_ver", 0)
ss.setdefault("email", None)     # signed-in profile
ss.setdefault("profile", None)


@st.cache_data(show_spinner=False)
def _club_facilities(_v: int):
    return P.load_club_facilities(STORAGE)


CLUB_FAC = _club_facilities(ss["fac_ver"])


def _apply_profile(prof: dict):
    """Push a loaded profile into the setup widgets (must run before they draw)."""
    for a in ARCHS:
        ss[f"lvl_{a}"] = int(prof["archetype_levels"].get(a, 0))
    off = set(prof.get("facilities_off", []))
    for n in CLUB_FAC.attributes:
        ss[f"fac_{n}"] = n not in off
    for ps_ in CLUB_FAC.playstyles:
        ss[f"facps_{ps_}"] = ps_ not in off


def _apply_build(bd: dict):
    a = bd["archetype"]
    ss["arch"], ss["level"] = a, int(bd["level"])
    ss[f"h_{a}"], ss[f"w_{a}"] = int(bd["height"]), int(bd["weight"])
    ss["bought"][a] = {k: int(v) for k, v in bd["bought"].items()}
    ss["equipped"][a] = list(bd.get("playstyles", []))
    ss["ver"] += 1


if ss.pop("pending_level", None):  # a loaded plan is level 70; set before the widget draws
    ss["level"] = B.MAX_LEVEL
if pb := ss.pop("pending_body", None):  # and uses the plan's body
    ss[f"h_{pb[0]}"], ss[f"w_{pb[0]}"] = pb[1], pb[2]
if pp := ss.pop("pending_profile", None):
    _apply_profile(pp)
if pbuild := ss.pop("pending_build", None):
    _apply_build(pbuild)

# Remembered via the URL (?profile=you@x.com) so a bookmark brings your setup back.
if ss["email"] is None and (qp := st.query_params.get("profile")):
    prof = P.load_profile(STORAGE, qp)
    if prof and not P.has_pin(prof):
        ss["email"], ss["profile"] = P.normalize_email(qp), prof
        _apply_profile(prof)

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
        with st.form("signin", border=False):
            email_in = st.text_input("Email", placeholder="you@example.com")
            pin_in = st.text_input("PIN (only if you set one)", type="password", max_chars=8)
            if st.form_submit_button("Load or create profile", width="stretch"):
                em = P.normalize_email(email_in)
                if "@" not in em:
                    st.error("Enter an email.")
                else:
                    prof = P.load_profile(STORAGE, em)
                    if prof and not P.check_pin(prof, pin_in):
                        st.error("Wrong PIN for that profile.")
                    else:
                        new_profile = prof is None
                        ss["email"], ss["profile"] = em, prof or P.empty_profile()
                        st.query_params["profile"] = em
                        if not new_profile:
                            ss["pending_profile"] = prof
                        ss["note"] = ("ok", f"New profile for {em}: set your levels and press Save setup."
                                      if new_profile else f"Loaded {em}.")
                        st.rerun()
        st.caption("Sign in to save your archetype levels and builds. No password: anyone who "
                   "types your email can see your profile unless you add a PIN.")

    st.header("Your setup")
    with st.expander("Archetype levels (masteries)"):
        st.caption("Each archetype's level gives every build permanent boosts at levels 10, 30 and 55.")
        levels = {}
        for a in ARCHS:
            m1, m2 = RULES.archetypes[a].mastery_attrs
            ss.setdefault(f"lvl_{a}", 0)
            levels[a] = st.number_input(f"{a} ({m1} / {m2})", 0, B.MAX_LEVEL, key=f"lvl_{a}")
    with st.expander("Club facilities", expanded=True):
        st.caption("Your club's setup. Untick anything you don't have.")
        fac_attrs = {}
        for n, v in CLUB_FAC.attributes.items():
            ss.setdefault(f"fac_{n}", True)
            if st.checkbox(f"+{v} {n}", key=f"fac_{n}"):
                fac_attrs[n] = v
        fac_styles = []
        for p in CLUB_FAC.playstyles:
            ss.setdefault(f"facps_{p}", True)
            if st.checkbox(f"{p} PlayStyle", key=f"facps_{p}"):
                fac_styles.append(p)

    if ss["email"]:
        if st.button("💾 Save setup", type="primary", width="stretch"):
            prof = ss["profile"]
            prof["archetype_levels"] = {a: l for a, l in levels.items() if l}
            prof["facilities_off"] = [n for n in CLUB_FAC.attributes if n not in fac_attrs] + \
                                     [p for p in CLUB_FAC.playstyles if p not in fac_styles]
            P.save_profile(STORAGE, ss["email"], prof)
            st.toast("Setup saved")
        with st.expander("PIN"):
            st.caption("Optional. With a PIN, your profile can't be opened from just your email.")
            new_pin = st.text_input("New PIN (blank = remove)", type="password", max_chars=8, key="new_pin")
            if st.button("Set PIN", width="stretch"):
                P.set_pin(ss["profile"], new_pin or None)
                P.save_profile(STORAGE, ss["email"], ss["profile"])
                if new_pin:  # don't auto-load from the URL any more
                    st.query_params.clear()
                st.toast("PIN set" if new_pin else "PIN removed")

    # --- Club admin: edit the club's facilities --------------------------------------
    with st.expander("Club admin"):
        expected = _setting("PLANNER_ADMIN_PASSWORD") or _setting("FC_ADMIN_PASSWORD")
        if not ss.get("admin_ok"):
            pw = st.text_input("Admin password", type="password", key="admin_pw")
            if st.button("Unlock", width="stretch"):
                if expected and pw == expected:
                    ss["admin_ok"] = True
                    st.rerun()
                st.error("Wrong password." if expected else "No admin password is configured.")
        else:
            st.caption("The club's facilities everyone starts from. One row per boost or PlayStyle.")
            fac_df = pd.DataFrame(
                [{"Kind": "attribute", "Name": n, "Value": v} for n, v in CLUB_FAC.attributes.items()]
                + [{"Kind": "playstyle", "Name": p, "Value": None} for p in CLUB_FAC.playstyles])
            edited = st.data_editor(
                fac_df, num_rows="dynamic", hide_index=True, width="stretch", key=f"fac_editor_{ss['fac_ver']}",
                column_config={
                    "Kind": st.column_config.SelectboxColumn(options=["attribute", "playstyle"], required=True),
                    "Name": st.column_config.SelectboxColumn(options=RULES.attribute_order + list(RULES.playstyles),
                                                             required=True),
                    "Value": st.column_config.NumberColumn(min_value=1, max_value=10, step=1,
                                                           help="Boost size (attributes only)"),
                })
            if st.button("Save club facilities", type="primary", width="stretch"):
                attrs, styles, bad = {}, [], []
                for _, r in edited.dropna(subset=["Kind", "Name"]).iterrows():
                    if r["Kind"] == "attribute":
                        if r["Name"] in RULES.attribute_order and pd.notna(r["Value"]):
                            attrs[r["Name"]] = int(r["Value"])
                        else:
                            bad.append(r["Name"])
                    elif r["Name"] in RULES.playstyles:
                        styles.append(r["Name"])
                    else:
                        bad.append(r["Name"])
                if bad:
                    st.error(f"Fix these rows: {', '.join(map(str, bad))}")
                else:
                    P.save_club_facilities(STORAGE, B.Facilities(attrs, styles))
                    ss["fac_ver"] += 1
                    st.rerun()

profile = B.Profile(archetype_levels={a: l for a, l in levels.items() if l},
                    facilities=B.Facilities(fac_attrs, fac_styles))

st.title("Pro Clubs Build Planner")
st.caption("FC 27 Season 3 · outfield archetypes. PlayStyles and Specializations only count points you buy, not boosts.")

# --- Archetype + body ---------------------------------------------------------------
c1, c2, c3, c4 = st.columns([1.2, 0.7, 1, 1])
arch_name = c1.selectbox("Archetype", ARCHS, key="arch")
arch = RULES.archetypes[arch_name]
h_lo, h_hi = arch.height_range or (arch.default_height - 13, arch.default_height + 13)
level = c2.number_input("Level", 1, B.MAX_LEVEL, key="level")
ss.setdefault(f"h_{arch_name}", arch.default_height)
ss.setdefault(f"w_{arch_name}", arch.default_weight)
height = c3.slider("Height (cm)", h_lo, h_hi, key=f"h_{arch_name}",
                   help=None if arch.height_range else "This archetype's exact height range isn't confirmed yet.")
weight = c4.slider("Weight (kg)", *arch.weight_range, key=f"w_{arch_name}")

owned_free = set(arch.signatures) | set(fac_styles)
reachable = [p for p in B.reachable_playstyles(RULES, arch_name, list(RULES.playstyles)) if p not in owned_free]

# --- Optimizer ------------------------------------------------------------------------
with st.expander("⚡ Optimizer: plan a level-70 build for a role", expanded=not ss["bought"].get(arch_name)):
    o1, o2, o3 = st.columns([1.2, 1.6, 1])
    role = o1.selectbox("Role", B.role_names(ROLES, arch_name), key=f"role_{arch_name}")
    rdef = B.get_role(ROLES, arch_name, role)
    rh, rw = B.role_body(RULES, ROLES, arch_name, role)
    want_ps = o2.multiselect("PlayStyles to unlock (blank = the role's picks)", reachable,
                             max_selections=B.slots_for_level(B.MAX_LEVEL), key=f"wantps_{arch_name}",
                             help="Signature and facility PlayStyles are already yours and don't use a slot.")
    role_spec = rdef.get("specialization")
    spec = o3.selectbox("Specialization", [f"Role default ({role_spec or 'none'})", "None"] + list(arch.specializations),
                        key=f"spec_{arch_name}")
    o4, o5, o6, o7 = st.columns([1.2, 1.2, 0.8, 0.8])
    role_acc = rdef.get("accelerate")
    accel = o4.selectbox("AcceleRATE", [f"Role default ({role_acc or 'any'})", "Any", "Explosive", "Lengthy"],
                         key=f"acc_{arch_name}")
    use_body = o5.checkbox(f"Use role's body ({rh} cm / {rw} kg)", True, key=f"usebody_{arch_name}",
                           help="Off = plan for the height and weight set above.")
    go = o6.button("Optimize", type="primary", width="stretch")
    surprise = o7.button("🎲 Surprise me", width="stretch")
    st.caption(f"**{role}** focuses on {', '.join(rdef['primary'])}; then {', '.join(rdef['secondary'])}."
               + (f" Source: {rdef['source']}." if rdef.get("source") else ""))

    if go or surprise:
        rb = B.optimize_role(RULES, profile, ROLES, arch_name, role,
                             None if use_body else height, None if use_body else weight,
                             playstyles=want_ps or None,
                             specialization=B.ROLE_DEFAULT if spec.startswith("Role default") else
                                            (None if spec == "None" else spec),
                             accelerate=B.ROLE_DEFAULT if accel.startswith("Role default") else
                                        (None if accel == "Any" else accel),
                             seed=random.randrange(1_000_000) if surprise else None)
        out = rb.outcome
        if out.feasible:
            ss["bought"][arch_name] = dict(out.build.bought)
            ss["equipped"][arch_name] = list(rb.playstyles)
            ss["ver"] += 1
            ss["pending_level"] = True
            ss["pending_body"] = (arch_name, rb.height, rb.weight)
            extras = [f"{rb.height} cm / {rb.weight} kg"]
            if rb.accelerate:
                extras.append(rb.accelerate)
            if rb.specialization:
                extras.append(f"{rb.specialization} unlocked")
            note = (f"Loaded a **{role}** plan{' (surprise)' if surprise else ''}: {', '.join(extras)}. "
                    f"{out.message}.")
            if rb.relaxed:
                note += f" Adjusted to make it work: {', '.join(rb.relaxed)}."
            ss["note"] = ("ok", note)
        else:
            ss["note"] = ("err", f"Can't build that: {out.message}")
        st.rerun()

if ss["note"]:
    kind, msg = ss["note"]
    (st.success if kind == "ok" else st.error)(msg)

# --- Attribute board ----------------------------------------------------------------
bought = ss["bought"].setdefault(arch_name, {})
budget, exact = B.ap_for_level(RULES, level)

with st.container(border=True):
    data = board_data(RULES, arch, profile, height, weight, bought, budget)
    new = attribute_board(data, key=f"board_{arch_name}_{ss['ver']}")
    if new is not None and new != bought:
        ss["bought"][arch_name] = new
        st.rerun()
    st.caption("Drag or click a bar to set what you buy, or use − / + for one point. "
               "Hover a stat for its breakdown and the price of the next point."
               + ("" if exact else f" Level {level}'s AP total is estimated (exact at milestones and 55+)."))

res = B.evaluate(RULES, profile, B.Build(arch_name, level, height, weight, dict(bought),
                                         ss["equipped"].get(arch_name, [])))

m1, m2, m3, m4 = st.columns(4)
m1.metric("AP spent", f"{res.ap_spent:,} / {res.ap_budget:,}")
m2.metric("AcceleRATE", res.accelerate)
m3.metric("PlayStyle slots", f"{res.slots} at level {level}")
if m4.button("Reset build", width="stretch"):
    ss["bought"][arch_name] = {}
    ss["equipped"][arch_name] = []
    ss["ver"] += 1
    ss["note"] = None
    st.rerun()
for p in res.problems:
    if "chosen but" not in p:
        st.warning(p)

# --- Saved builds ----------------------------------------------------------------------
with st.container(border=True):
    st.subheader("Saved builds")
    if not ss["email"]:
        st.caption("Sign in (sidebar) to save builds and come back to them.")
    else:
        builds = ss["profile"]["builds"]
        s1, s2 = st.columns([2, 1])
        name = s1.text_input("Name this build", placeholder=f"e.g. {arch_name} for Sunday league",
                             label_visibility="collapsed")
        if s2.button("💾 Save build", width="stretch", disabled=not name.strip()):
            builds[name.strip()] = P.build_to_dict(B.Build(arch_name, level, height, weight, dict(bought),
                                                           ss["equipped"].get(arch_name, [])))
            P.save_profile(STORAGE, ss["email"], ss["profile"])
            st.toast(f"Saved {name.strip()}")
        if builds:
            names = sorted(builds, key=lambda n: builds[n].get("saved_at", ""), reverse=True)
            l1, l2, l3 = st.columns([2, 0.5, 0.5])
            pick = l1.selectbox("Your builds", names, label_visibility="collapsed",
                                format_func=lambda n: f"{n} · {builds[n]['archetype']} lvl {builds[n]['level']}")
            if l2.button("Load", width="stretch"):
                ss["pending_build"] = builds[pick]
                ss["note"] = ("ok", f"Loaded saved build **{pick}**.")
                st.rerun()
            if l3.button("Delete", width="stretch"):
                del builds[pick]
                P.save_profile(STORAGE, ss["email"], ss["profile"])
                st.rerun()

# --- PlayStyles + Specializations -----------------------------------------------------
def _status(s):
    if s["met"]:
        return "✅ unlocked"
    if not s["reachable"]:
        return "❌ out of reach"
    return ", ".join(f"+{v} {k}" for k, v in s["missing"].items()) + f" ({s['ap_needed']} AP)"


left, right = st.columns([3, 2])
with left:
    st.subheader("PlayStyles")
    st.caption(f"Signatures: **{', '.join(arch.signatures)}**"
               + (f" · From facilities: **{', '.join(fac_styles)}**" if fac_styles else ""))
    met = [p for p, s in res.playstyles.items() if s["met"] and p not in owned_free]
    eq_key = f"eq_{arch_name}_{ss['ver']}"
    ss[eq_key] = [p for p in ss.get(eq_key, ss["equipped"].get(arch_name, [])) if p in met][:res.slots]
    ss["equipped"][arch_name] = st.multiselect(
        f"Equipped ({res.slots} slots)", met, max_selections=res.slots or None, key=eq_key, disabled=res.slots == 0)
    order = sorted((p for p in res.playstyles if p not in owned_free),
                   key=lambda p: (not res.playstyles[p]["met"], not res.playstyles[p]["reachable"],
                                  res.playstyles[p]["ap_needed"]))
    st.dataframe(pd.DataFrame([{"PlayStyle": p,
                                "Needs (bought points)": ", ".join(f"{k} {v}" for k, v in RULES.playstyles[p].items()),
                                "Status": _status(res.playstyles[p])} for p in order]),
                 hide_index=True, width="stretch", height=420)
with right:
    st.subheader("Specializations")
    rows = []
    for name, s in res.specializations.items():
        d = arch.specializations[name]
        rows.append({"Specialization": name, "PlayStyle+": s["playstyle_plus"],
                     "Needs": ", ".join(f"{k} {v}" for k, v in d["reqs"].items())
                              + ("" if d["confirmed"] else " (+ one unconfirmed)"),
                     "Status": _status(s)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("A Specialization lets you swap a Signature for its PlayStyle+. Only one can be active.")
