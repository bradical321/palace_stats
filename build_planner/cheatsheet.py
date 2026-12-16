"""Build cheat sheet: one portrait PNG (or PDF) to keep on your phone while you
set the build up in game.

Each attribute row shows the value to BUY UP TO (what the game shows with
Attribute Totals OFF) in big type, and the total after masteries, body and club
facilities (Totals ON) beside it, with a bar in the board's colours. Attributes
are listed in the in-game order. PlayStyles are drawn with their icons.
"""
from __future__ import annotations

import base64
import io
import os

from PIL import Image, ImageDraw, ImageFont

import builder as B
import playstyle_ui as PSUI

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

W = 1080
M = 48  # side margin
SCALE_MIN, SCALE_MAX = 30, 99

BG = "#0b0f19"
PANEL = "#151b2b"
TEXT = "#f3f4f6"
DIM = "#8b93a7"
FAINT = "#4b5563"
TRACK = "#232a3b"
C_BASE = "#7d8592"
C_BOUGHT = "#14b8a6"
C_MASTERY = "#a855f7"
C_FAC = "#ec4899"
C_BODY = "#bef264"
C_DOWN = "#ef4444"
GOLD = "#f59e0b"
SILVER = "#9ca3af"
BANDS = [(90, "#3b82f6"), (80, "#22c55e"), (70, "#eab308"), (60, "#f97316"), (0, "#ef4444")]

_FONT_DIR = os.path.join(os.path.dirname(__file__), "builder_data", "fonts")
_fonts: dict = {}


def font(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    k = (size, weight)
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(os.path.join(_FONT_DIR, f"Inter-{weight}.ttf"), size)
    return _fonts[k]


def _band(v: int) -> str:
    return next(c for lo, c in BANDS if v >= lo)


def _ft_in(cm: int) -> str:
    inches = round(cm / 2.54)
    return f"{inches // 12}'{inches % 12}\""


def _icon(ps: str, size: int) -> Image.Image | None:
    """The PlayStyle's glyph as a white image with its alpha mask, or None."""
    uri = PSUI.icons().get(ps.rstrip("+"))
    if not uri:
        return None
    raw = base64.b64decode(uri.split(",", 1)[1])
    mask = Image.open(io.BytesIO(raw)).convert("RGBA").getchannel("A").resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), TEXT)
    out.putalpha(mask)
    return out


def _star(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill: str):
    import math
    pts = []
    for i in range(10):
        rr = r if i % 2 == 0 else r * 0.45
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def _chip(d, x, y, label, value, h=64):
    """Small labelled box; returns its right edge."""
    lw = d.textlength(label, font=font(20, "Bold"))
    vw = d.textlength(value, font=font(28, "Bold"))
    w = max(lw, vw) + 36
    d.rounded_rectangle((x, y, x + w, y + h), 12, fill=PANEL)
    d.text((x + 18, y + 8), label, font=font(20, "Bold"), fill=DIM)
    d.text((x + 18, y + 30), value, font=font(28, "Bold"), fill=TEXT)
    return x + w


def _stars_chip(d, x, y, label, have, mx=5, h=64):
    w = max(d.textlength(label, font=font(20, "Bold")), mx * 30) + 36
    d.rounded_rectangle((x, y, x + w, y + h), 12, fill=PANEL)
    d.text((x + 18, y + 8), label, font=font(20, "Bold"), fill=DIM)
    for i in range(mx):
        _star(d, x + 18 + 13 + i * 30, y + 45, 13, "#facc15" if i < have else FAINT)
    return x + w


def _ps_badge(img, d, cx, y, ps, ring, plus=False, caption=None, dim=False):
    """Round PlayStyle badge with its name under it. cx = centre."""
    r = 52
    cy = y + r
    if plus:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GOLD)
        d.ellipse((cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6), fill="#3b2a07")
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ring)
        d.ellipse((cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6), fill=PANEL)
    ic = _icon(ps, 62)
    if ic is not None:
        if dim:
            ic.putalpha(ic.getchannel("A").point(lambda a: a // 3))
        img.paste(ic, (int(cx - 31), int(cy - 31)), ic)
    name = ps.rstrip("+") + ("+" if plus else "")
    f = font(22, "Bold")
    while d.textlength(name, font=f) > 170 and f.size > 15:
        f = font(f.size - 1, "Bold")
    d.text((cx, cy + r + 10), name, font=f, fill=DIM if dim else TEXT, anchor="mt")
    if caption:
        fc = font(18)
        while d.textlength(caption, font=fc) > 180 and fc.size > 13:
            fc = font(fc.size - 1)
        d.text((cx, cy + r + 38), caption, font=fc, fill=C_DOWN if dim else DIM, anchor="mt")


def _wrap(d, text: str, f, width: int) -> list[str]:
    out, line = [], ""
    for w in text.split(" "):
        t = f"{line} {w}".strip()
        if line and d.textlength(t, font=f) > width:
            out.append(line)
            t = w
        line = t
    return out + ([line] if line else [])


def render(rules: B.Rules, profile: B.Profile, build: B.Build, title: str | None = None,
           club: str | None = None, fac_head: str | None = None, fac_lines: list[str] | None = None,
           fac_total: str | None = None) -> Image.Image:
    """fac_head / fac_lines / fac_total: the facilities the build was saved with (a heading,
    one line per facility, and everything they add up to), listed above the footer."""
    arch = rules.archetypes[build.archetype]
    res = B.evaluate(rules, profile, build)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    total_lines = _wrap(probe, fac_total, font(22, "Bold"), W - 2 * M) if fac_total else []

    groups: list[tuple[str, list[str]]] = []
    for n in rules.attribute_order:
        g = arch.attrs[n].group
        if not groups or groups[-1][0] != g:
            groups.append((g, []))
        groups[-1][1].append(n)

    ROW, GH = 66, 74
    header_h = 330
    stats_h = 70 + len(groups) * GH + len(rules.attribute_order) * ROW
    ps_h = 560
    foot_h = 150
    fac_h = (90 + 36 * max(1, len(fac_lines or [])) + 32 * len(total_lines) + 20) if fac_head else 0
    H = header_h + stats_h + ps_h + fac_h + foot_h
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # --- Header -------------------------------------------------------------------
    y = 44
    t = title or build.archetype
    f = font(60, "ExtraBold")
    while d.textlength(t, font=f) > W - 2 * M and f.size > 30:
        f = font(f.size - 2, "ExtraBold")
    d.text((M, y), t, font=f, fill=TEXT)
    y += 80
    sub = (f"{build.archetype}  ·  Level {build.level}  ·  {_ft_in(build.height)} ({build.height} cm)  ·  "
           f"{round(build.weight * 2.20462)} lbs ({build.weight} kg)")
    d.text((M, y), sub, font=font(28, "Bold"), fill=DIM)
    y += 56
    x = M
    x = _chip(d, x, y, "AcceleRATE", res.accelerate) + 14
    stars = {k: int(build.stars.get(k, v[0])) for k, v in arch.stars.items()}
    for k in ("Skill Moves", "Weak Foot"):
        if k in stars:
            x = _stars_chip(d, x, y, k, stars[k]) + 14
    x = _chip(d, x, y, "AP spent", f"{res.ap_spent:,} / {res.ap_budget:,}") + 14
    y += 84
    met = [n for n, s in res.specializations.items() if s["met"]]
    spec = (build.spec_equip or {}).get("spec")
    if met:
        txt = "Specialization: " + ", ".join(met)
        if spec in met:
            txt += f"  ·  equip {arch.specializations[spec]['playstyle_plus']}"
    else:
        txt = "Specialization: none"
    d.text((M, y), txt, font=font(26, "Bold"), fill=GOLD if met else DIM)

    # --- Attributes -----------------------------------------------------------------
    y = header_h
    bar_x0, bar_x1 = 330, 760
    buy_cx, tot_cx = 850, 985
    d.text((buy_cx, y + 4), "BUY TO", font=font(22, "ExtraBold"), fill=C_BOUGHT, anchor="mt")
    d.text((buy_cx, y + 30), "Totals OFF", font=font(17), fill=DIM, anchor="mt")
    d.text((tot_cx, y + 4), "TOTAL", font=font(22, "ExtraBold"), fill=TEXT, anchor="mt")
    d.text((tot_cx, y + 30), "Totals ON", font=font(17), fill=DIM, anchor="mt")
    y += 70

    def xv(v):
        v = max(SCALE_MIN, min(SCALE_MAX, v))
        return bar_x0 + (v - SCALE_MIN) / (SCALE_MAX - SCALE_MIN) * (bar_x1 - bar_x0)

    for g, names in groups:
        spent = sum(B.point_cost(v, arch.attrs[n].tier)
                    for n in names for v in range(arch.attrs[n].start + 1, res.build_values[n] + 1))
        d.text((M, y + 30), g.upper(), font=font(26, "ExtraBold"), fill=TEXT)
        if spent:
            d.text((W - M, y + 34), f"{spent:,} AP", font=font(20, "Bold"), fill=DIM, anchor="ra")
        d.line((M, y + 66, W - M, y + 66), fill="#1f2637", width=2)
        y += GH
        for n in names:
            a = arch.attrs[n]
            bv, fv = res.build_values[n], res.final_values[n]
            bonus = res.bonuses.get(n, {})
            pts = bv - a.start
            cy = y + ROW // 2
            d.text((M, cy - 2), n, font=font(28, "Bold" if pts else "Regular"),
                   fill=TEXT if pts else DIM, anchor="lm")
            # bar
            top, bot = cy - 11, cy + 11
            d.rounded_rectangle((bar_x0, top, bar_x1, bot), 6, fill=TRACK)
            d.rounded_rectangle((bar_x0, top, xv(a.start), bot), 6, fill=C_BASE)
            if pts:
                d.rectangle((xv(a.start), top, xv(bv), bot), fill=C_BOUGHT)
            cur = bv
            for key, col in (("mastery", C_MASTERY), ("facilities", C_FAC), ("body", C_BODY)):
                v = bonus.get(key, 0)
                if v > 0:
                    d.rectangle((xv(cur), top, xv(cur + v), bot), fill=col)
                    cur += v
            if fv < cur:  # body takes points off: hatch them red
                d.rectangle((xv(fv), top, xv(cur), bot), fill=C_DOWN)
            capx = xv(a.cap)
            d.rectangle((capx - 1, top - 5, capx + 1, bot + 5), fill="#e5e7eb")
            # numbers
            if pts:
                d.text((buy_cx, cy), str(bv), font=font(40, "ExtraBold"), fill=C_BOUGHT, anchor="mm")
            else:
                d.text((buy_cx, cy), str(bv), font=font(28), fill=FAINT, anchor="mm")
            pill = (tot_cx - 44, cy - 22, tot_cx + 44, cy + 22)
            d.rounded_rectangle(pill, 10, fill=_band(fv))
            d.text((tot_cx, cy), str(fv), font=font(30, "ExtraBold"), fill="#0b0f19", anchor="mm")
            y += ROW

    # --- PlayStyles ------------------------------------------------------------------
    y += 30
    d.text((M, y), "PLAYSTYLES", font=font(26, "ExtraBold"), fill=TEXT)
    y += 50
    replaced = (build.spec_equip or {}).get("replaces") if spec in met else None
    left, mid, right = [], [], []
    for sg, lv in zip(arch.signatures, B.SIGNATURE_PLUS_LEVELS):
        if sg == replaced:
            pp = arch.specializations[spec]["playstyle_plus"]
            left.append((pp, True, f"replaces {sg}", False))
        else:
            left.append((sg, build.level >= lv, "Signature" if build.level >= lv else f"+ at level {lv}", False))
    for p in profile.facilities.playstyles:
        if p not in arch.signatures:
            mid.append((p, p in profile.facilities.plus, "Facility", False))
    chosen = [p for p in build.playstyles if p not in arch.signatures]
    for p in chosen:
        ok = res.playstyles.get(p, {}).get("met", False)
        right.append((p, False, None if ok else "not met", not ok))

    d.text((M, y), "Signature", font=font(20, "Bold"), fill=DIM)
    if mid:
        d.text((M + 2 * 190 + 40, y), "Facility", font=font(20, "Bold"), fill=DIM)
    y += 34
    cx = M + 85
    for ps, plus, cap, dim in left:
        _ps_badge(img, d, cx, y, ps, SILVER, plus, cap, dim)
        cx += 190
    cx += 40
    for ps, plus, cap, dim in mid:
        _ps_badge(img, d, cx, y, ps, PSUI.GROUP_COLORS[PSUI.group_of(ps)], plus, cap, dim)
        cx += 190
    y += 210
    d.text((M, y), f"Your slots ({len(chosen)}/4)", font=font(20, "Bold"), fill=DIM)
    y += 34
    if right:
        cx = M + 85
        for ps, plus, cap, dim in right:
            _ps_badge(img, d, cx, y, ps, PSUI.GROUP_COLORS[PSUI.group_of(ps)], plus, cap, dim)
            cx += 245
    else:
        d.text((M, y + 30), "None picked", font=font(24), fill=FAINT)
    y += 210

    # --- Facilities the build was saved with -------------------------------------------
    if fac_head:
        d.line((M, y, W - M, y), fill="#1f2637", width=2)
        y += 26
        d.text((M, y), "FACILITIES", font=font(26, "ExtraBold"), fill=TEXT)
        d.text((M + d.textlength("FACILITIES", font=font(26, "ExtraBold")) + 18, y + 4), fac_head,
               font=font(22, "Bold"), fill=DIM)
        y += 50
        for line in fac_lines or ["None"]:
            name, _, rest = line.partition(" · ")
            d.text((M, y), name, font=font(23, "Bold"), fill=TEXT)
            if rest:
                d.text((M + 330, y), rest, font=font(22), fill=DIM)
            y += 36
        y += 8
        for line in total_lines:
            d.text((M, y), line, font=font(22, "Bold"), fill=C_FAC)
            y += 32
        y += 20

    # --- Footer -----------------------------------------------------------------------
    d.line((M, y, W - M, y), fill="#1f2637", width=2)
    y += 26
    x = M
    for col, lab in ((C_BASE, "Start"), (C_BOUGHT, "You buy"), (C_MASTERY, "Masteries"),
                     (C_FAC, "Facilities"), (C_BODY, "Body"), (C_DOWN, "Body −")):
        d.rounded_rectangle((x, y + 4, x + 24, y + 24), 4, fill=col)
        d.text((x + 32, y + 14), lab, font=font(21), fill=DIM, anchor="lm")
        x += 32 + d.textlength(lab, font=font(21)) + 28
    y += 46
    d.text((M, y), "Buy each attribute up to the BUY TO number (in-game Attribute Totals OFF).",
           font=font(21), fill=DIM)
    d.text((M, y + 30), "TOTAL adds archetype masteries, height/weight and club facilities"
           + (f" ({club})." if club else "."),
           font=font(21), fill=DIM)
    return img


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()

