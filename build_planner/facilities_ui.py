"""Club facilities: pick a club (the Palace preset, your saved clubs, or Custom) and
edit its facility levels inside its budget. A level you can't afford is refused
on the spot, so a club is never over budget."""
from __future__ import annotations

import os

import streamlit as st

import builder as B
import facility_value as FV

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

PALACE = "Palace"
CUSTOM = "Custom"
ss = st.session_state


def money(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1e6:.2f}".rstrip("0").rstrip(".") + "M"
    return f"{n // 1000}k"


def level_text(fl: B.FacilityLevel) -> str:
    parts = [f"+{v} {a}" for a, v in fl.boosts.items()]
    if fl.playstyle:
        parts.append(f"{fl.playstyle}{'+' if fl.plus else ''} PlayStyle")
    return ", ".join(parts)


def totals_text(cat: dict, levels: dict[str, int]) -> str:
    """Everything a set of facility levels adds up to: '+7 Reactions, +5 Acceleration, ..., Pinged Pass'."""
    fac = B.club_facilities(cat, {f: lv for f, lv in levels.items() if f in cat})
    adds = [f"+{v} {a}" for a, v in sorted(fac.attributes.items(), key=lambda kv: (-kv[1], kv[0]))]
    adds += [p + ("+" if p in fac.plus else "") + " PlayStyle" for p in fac.playstyles]
    return ", ".join(adds)


def summary_lines(cat: dict, levels: dict[str, int]) -> list[str]:
    return [f"**{f}** L{lv}: {level_text(cat[f][lv - 1])}" for f, lv in levels.items() if lv and f in cat]


# --- Editor dialog ---------------------------------------------------------------------

def seed(cat: dict, budget: int, levels: dict[str, int]):
    """Load a club into the editor's widgets (call before opening it)."""
    ss["dlg_budget"] = ss["dlg_prev_budget"] = int(budget)
    ss["dlg_note"] = None
    for f in cat:
        ss[f"dlg_{f}"] = ss[f"dlg_prev_{f}"] = int(levels.get(f, 0))
    ss["dlg_msg"] = None


SKIP = "x"  # picker value: don't use this facility (Fill leaves it out)


def _levels(cat) -> dict[str, int]:
    return {f: int(v) if (v := ss.get(f"dlg_{f}")) not in (None, SKIP) else 0 for f in cat}


def _skipped(cat) -> set[str]:
    return {f for f in cat if ss.get(f"dlg_{f}") == SKIP}


def _guard(cat, f):
    """A level change that would go over budget is undone."""
    if ss.get(f"dlg_{f}") is None:  # clicking the picked level again = Off
        ss[f"dlg_{f}"] = 0
    lv = _levels(cat)
    used = B.club_cost(cat, lv)
    if used > ss["dlg_budget"]:
        ss[f"dlg_{f}"] = ss[f"dlg_prev_{f}"]
        ss["dlg_msg"] = (f"{f} L{lv[f]} would put you {money(used - ss['dlg_budget'])} over budget. "
                         "Lower another facility first.")
    else:
        ss[f"dlg_prev_{f}"] = lv[f]
        ss["dlg_msg"] = None
    ss["dlg_note"] = None


def _guard_budget(cat):
    used = B.club_cost(cat, _levels(cat))
    if ss["dlg_budget"] < used:
        ss["dlg_msg"] = (f"Your facilities use {money(used)}, so the budget can't go below that. "
                         "Lower some facilities first.")
        ss["dlg_budget"] = ss.get("dlg_prev_budget", used)
    else:
        ss["dlg_prev_budget"] = ss["dlg_budget"]
        ss["dlg_msg"] = None


def _set_all(cat, levels):
    for f in cat:
        ss[f"dlg_{f}"] = ss[f"dlg_prev_{f}"] = int(levels.get(f, 0))
    ss["dlg_msg"] = ss["dlg_note"] = None


# --- Value rating ------------------------------------------------------------------------

GROUP_ORDER = ["Pace", "Scoring", "Passing", "Ball Control", "Defending", "Physical"]
DOT_STEPS = [1, 6, 12, 18, 25]  # AP per 100k for 1..5 dots
_PS_CACHE: dict = {}  # AP to unlock a PlayStyle on a role preset (slow to work out, never changes)


def group_of(rules: B.Rules, fl: B.FacilityLevel) -> str:
    """The in-game attribute group of the facility's first boost."""
    arch = next(iter(rules.archetypes.values()))
    for a in fl.boosts:
        if a in arch.attrs:
            return arch.attrs[a].group
    return "Other"


def dots(per_100k: float) -> str:
    n = sum(per_100k >= t for t in DOT_STEPS)
    return "●" * n + "○" * (5 - n)


def _tooltip(f, ls, gains, best, target, ps_ap, helps: list[str]) -> str:
    lines = [f"**Average worth to {target}**, on top of the other facilities you've picked:", ""]
    for L, (fl, g) in enumerate(zip(ls, gains), 1):
        mark = " ← best deal" if L == best and g > 0.5 else ""
        lines.append(f"- **L{L} · {money(fl.cost)}**: {level_text(fl)}. Saves ≈{g:.0f} AP "
                     f"({g / (fl.cost / 100_000):.1f} per 100k){mark}")
    lines += ["", "AP saved = attribute points you no longer have to buy (never below a PlayStyle "
              f"threshold). A PlayStyle your build uses or your role wants counts as {ps_ap} AP "
              "(one more slot), 1.5× for Gold, plus any AP it would still cost to unlock. A boost or "
              "PlayStyle you already get from another facility isn't counted again.",
              "", "A boost to a stat the role relies on counts in full. A boost to a minor stat for that role "
              "(e.g. Crossing for a CB) counts half, and a stat the role ignores counts nothing.",
              "", "Value is averaged over typical level-70 builds, with defence, midfield and attack weighted "
              "equally, so it reflects what the facility is worth to the whole team.",
              "", "Dots: ● per 1 · 6 · 12 · 18 · 25 AP per 100k at the best level."]
    if helps:
        lines[2:2] = [f"**Helps most:** {', '.join(helps)}", ""]
    return "\n".join(lines)


def _fill(ctx, budget):
    """Spend what's left on the facilities worth most to the target, keeping the picks."""
    cat, rules, roles, rbs = ctx["cat"], ctx["rules"], ctx["roles"], ctx["target_rbs"]
    levels, skip = _levels(cat), _skipped(cat)
    v_now = FV.club_value(rules, roles, rbs, cat, levels, FV.PS_AP, _PS_CACHE)
    allowed = {f: ls for f, ls in cat.items() if f not in skip}
    best = FV.suggest(rules, roles, rbs, allowed, budget, FV.PS_AP, start=levels, keep=True, _cache=_PS_CACHE)
    v_new = FV.club_value(rules, roles, rbs, cat, best, FV.PS_AP, _PS_CACHE)
    added = [f"{f} L{L}" for f, L in best.items() if L != levels.get(f, 0)]
    _set_all(cat, best)
    for f in skip:
        ss[f"dlg_{f}"] = SKIP
    ss["dlg_note"] = (f"Added {', '.join(added)}: ≈{v_new - v_now:.0f} more AP for {ctx['target']}."
                      if added else "Nothing left in the budget is worth adding.")


def _helps(rules, roles, rbs, cat, levels, f, L, ps_ap, n=3) -> list[str]:
    """The roles a facility level is worth most to, on top of the other picks."""
    base = {**levels, f: 0}
    gain = {}
    for rb in rbs:
        g = (FV.club_value(rules, roles, [rb], cat, {**base, f: L}, ps_ap, _PS_CACHE)
             - FV.club_value(rules, roles, [rb], cat, base, ps_ap, _PS_CACHE))
        if g > 0.5:
            gain[f"{rb.role} ({rb.archetype})"] = g
    return [k for k, _ in sorted(gain.items(), key=lambda kv: -kv[1])[:n]]


@st.dialog("Club facilities", width="large")
def editor(ctx: dict):
    """ctx: cat, rules, roles, club, user_clubs, signed_in, admin, target (label), target_rbs
    [RoleBuild], and callbacks apply(budget, levels), save_club(name, budget, levels),
    delete_club(name), save_palace(budget, levels)."""
    cat, rules, roles, rbs = ctx["cat"], ctx["rules"], ctx["roles"], ctx["target_rbs"]
    ps_ap = FV.PS_AP
    c1, c2 = st.columns([1, 2])
    c1.number_input("Club budget", B.FACILITY_BUDGET_MIN, B.FACILITY_BUDGET_MAX, step=100_000,
                    key="dlg_budget", on_change=_guard_budget, args=(cat,), format="%d",
                    help="Your club's facility budget (it grows with Club Reputation: 1M up to 2.5M).")
    levels = _levels(cat)
    used = B.club_cost(cat, levels)
    budget = ss["dlg_budget"]
    with c2:
        st.progress(min(used / budget, 1.0), text=f"**{money(used)}** of {money(budget)} used · "
                                                   f"{money(budget - used)} left")
        st.caption(f"Dots rate value for money across **{ctx['target']}**, since a club's facilities apply to every "
                   "player (hover the ? for details); PlayStyles in *italics*. Each price is "
                   "the facility's total at that level; boosts from different facilities stack. "
                   "🔒 = can't afford it with what's left. 🚫 = don't use it, so Fill leaves it out "
                   "(Clear all resets these).")
    left = budget - used
    a1, a2, a3, a4 = st.columns([3, 4, 2, 3])
    if a1.button("✅ Use these", type="primary", width="stretch",
                 help="Use these facilities for your builds now (as Custom, unless they match the club you picked)."):
        ctx["apply"](budget, _levels(cat))
        st.rerun()
    a2.button(f"💡 Fill my remaining {money(left)}", disabled=left <= 0, width="stretch", on_click=_fill,
              args=(ctx, budget), help=f"Keeps what you've picked and spends the rest on what's worth most to "
                                       f"{ctx['target']}.")
    a3.button("Clear all", width="stretch", on_click=_set_all, args=(cat, {}))
    if ctx["club"] == PALACE and ctx["admin"]:
        if a4.button("💾 Save as Palace preset", width="stretch", help="Admin: changes Palace for everyone."):
            if ctx["save_palace"](budget, _levels(cat)):
                st.rerun()
    if ctx["signed_in"]:
        s1, s2, s3 = st.columns([5, 3, 3], vertical_alignment="bottom")
        default = ctx["club"] if ctx["club"] in ctx["user_clubs"] else ""
        name = s1.text_input("Save as one of your clubs", value=default, placeholder="e.g. UFL Rippettes",
                             key="dlg_club_name", help="Saved to your profile. Pick it any time from the Club "
                                                       "facilities dropdown, e.g. one for each team you play on.")
        if s2.button("💾 Save club", width="stretch"):
            n = name.strip()
            if not n or n in (PALACE, CUSTOM):
                st.error("Give the club a name (not Palace or Custom).")
            elif ctx["save_club"](n, budget, _levels(cat)):
                st.rerun()
        if ctx["club"] in ctx["user_clubs"] and s3.button(f"🗑 Delete {ctx['club']}", key="dlg_del",
                                                          width="stretch"):
            ctx["delete_club"](ctx["club"])
            st.rerun()
    else:
        st.info("To save this as one of your clubs, close this and load or create a profile at the top of "
                "the sidebar. You can still use these facilities without saving.", icon="💾")
    if ss.get("dlg_msg"):
        st.warning(ss["dlg_msg"])
    if ss.get("dlg_note"):
        st.success(ss["dlg_note"])
    with st.container(border=True):
        st.markdown("**Your facilities add up to:** " + (totals_text(cat, levels) or "nothing yet. Pick some below."))

    gains = FV.marginal(rules, roles, rbs, cat, levels, ps_ap, _PS_CACHE)
    others_used = {f: used - (cat[f][levels[f] - 1].cost if levels[f] else 0) for f in cat}
    groups: dict[str, list[str]] = {}
    for f, ls in cat.items():
        groups.setdefault(group_of(rules, ls[0]), []).append(f)
    order = [g for g in GROUP_ORDER if g in groups] + [g for g in groups if g not in GROUP_ORDER]
    # Two columns, groups kept whole, balanced by row count.
    sides: list[list[str]] = [[], []]
    counts = [0, 0]
    half = sum(len(v) for v in groups.values()) / 2
    for g in order:
        i = 0 if counts[0] < half else 1
        sides[i].append(g)
        counts[i] += len(groups[g]) + 1
    for col, gs in zip(st.columns(2, gap="large"), sides):
        with col:
            for g in gs:
                st.markdown(f"<div style='font-size:.8rem;font-weight:700;letter-spacing:.08em;opacity:.6;"
                            f"margin-top:.4rem'>{g.upper()}</div>", unsafe_allow_html=True)
                for f in sorted(groups[g]):
                    ls = cat[f]
                    per = [gn / (fl.cost / 100_000) for fl, gn in zip(ls, gains[f])]
                    best = max(range(len(per)), key=per.__getitem__) + 1
                    helps = _helps(rules, roles, rbs, cat, levels, f, best, ps_ap) if max(per) > 0.5 else []
                    stats = ", ".join(dict.fromkeys(a for fl in ls for a in fl.boosts))
                    ps = next((fl.playstyle + ("+" if fl.plus else "") for fl in ls if fl.playstyle), None)
                    n1, n2 = st.columns([5, 8], vertical_alignment="center")
                    nm = f"~~{f}~~" if ss.get(f"dlg_{f}") == SKIP else f"**{f}**"
                    n1.markdown(f"{nm} <span style='letter-spacing:.05em;color:#14b8a6'>{dots(max(per))}"
                                f"</span><br><span style='font-size:.75rem;opacity:.65'>{stats}"
                                f"{' · <i>' + ps + '</i>' if ps else ''}</span>", unsafe_allow_html=True,
                                help=_tooltip(f, ls, gains[f], best, ctx["target"], ps_ap, helps))

                    def label(L, f=f):
                        if L == SKIP:
                            return "🚫"
                        if not L:
                            return "Off"
                        fl = cat[f][L - 1]
                        lock = "🔒" if others_used[f] + fl.cost > budget else ""
                        return f"{lock}L{L}·{money(fl.cost)}"
                    n2.segmented_control(f, [0, 1, 2, 3, SKIP], key=f"dlg_{f}", format_func=label,
                                         label_visibility="collapsed", on_change=_guard, args=(cat, f))
