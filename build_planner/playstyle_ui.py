"""PlayStyles loadout: the in-game style slots plus a clickable grid of every PlayStyle.

Top row: the two Signatures (silver, gold once they turn PlayStyle+), any facility
PlayStyles, then the 4 regular slots (locked until their level). Click an unlocked
PlayStyle to drop it into the first open slot; click a filled slot to empty it.
Below: the archetype's Specializations, each able to swap one Signature for its PlayStyle+.
"""
from __future__ import annotations

import json
import os

import streamlit as st

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

# Fallback emoji per PlayStyle (used where there's no icon below); ring colour by group.
GLYPHS = {
    "Acrobatic": "🤸", "Chip Shot": "🪂", "Dead Ball": "🎯", "Finesse Shot": "🌀", "Gamechanger": "✨",
    "Low Driven Shot": "⚡", "Power Shot": "💥", "Precision Header": "🗣️",
    "Incisive Pass": "🔪", "Inventive": "🎩", "Long Ball Pass": "🚀", "Pinged Pass": "📍",
    "Tiki Taka": "🔁", "Whipped Pass": "🌪️",
    "Aerial Fortress": "🏰", "Anticipate": "👁️", "Block": "🧱", "Intercept": "✋", "Jockey": "🛡️",
    "Slide Tackle": "🦵",
    "First Touch": "🧲", "Press Proven": "🔥", "Rapid": "🐆", "Technical": "🎨", "Trickster": "🃏",
    "Bruiser": "🦍", "Enforcer": "💪", "Long Throw": "🙌", "Quick Step": "👟", "Relentless": "🔋",
}
GROUPS = {
    "Shooting": ["Acrobatic", "Chip Shot", "Dead Ball", "Finesse Shot", "Gamechanger", "Low Driven Shot",
                 "Power Shot", "Precision Header"],
    "Passing": ["Incisive Pass", "Inventive", "Long Ball Pass", "Pinged Pass", "Tiki Taka", "Whipped Pass"],
    "Defending": ["Aerial Fortress", "Anticipate", "Block", "Intercept", "Jockey", "Slide Tackle"],
    "Ball Control": ["First Touch", "Press Proven", "Rapid", "Technical", "Trickster"],
    "Physical": ["Bruiser", "Enforcer", "Long Throw", "Quick Step", "Relentless"],
}
GROUP_COLORS = {"Shooting": "#ef4444", "Passing": "#3b82f6", "Defending": "#22c55e",
                "Ball Control": "#eab308", "Physical": "#a855f7"}


# Icon glyphs as alpha masks (data URIs), cut from a reference sheet of the in-game icons.
# A PlayStyle without one falls back to its emoji.
_ICON_FILE = os.path.join(os.path.dirname(__file__), "builder_data", "playstyle_icons.json")
_icon_cache: dict = {}


def icons() -> dict[str, str]:
    """Re-read when the file changes (new icons after a deploy show up without a reboot)."""
    if not os.path.exists(_ICON_FILE):
        return {}
    m = os.path.getmtime(_ICON_FILE)
    if _icon_cache.get("m") != m:
        _icon_cache.update(m=m, d=json.load(open(_ICON_FILE)))
    return _icon_cache["d"]


def group_of(ps: str) -> str:
    base = ps.rstrip("+")
    return next((g for g, names in GROUPS.items() if base in names), "Physical")


def glyph(ps: str) -> str:
    return GLYPHS.get(ps.rstrip("+"), "◆")


CSS = """
:host { display:block; }
.wrap { font-family: var(--st-font, sans-serif); color: var(--st-text-color, #fafafa); }
h4 { margin:4px 0 10px; font-size:1.02rem; font-weight:700; }
.sub { font-size:.82rem; opacity:.65; font-weight:400; margin-left:6px; }
.loadout { display:flex; flex-wrap:wrap; gap:12px; margin-bottom:8px; }
.slot { width:112px; min-height:132px; border-radius:12px; border:1px solid rgba(128,128,128,.3);
        padding:10px 6px 8px; display:flex; flex-direction:column; align-items:center; gap:6px;
        text-align:center; position:relative; background:rgba(128,128,128,.06); }
.slot.empty { border-style:dashed; justify-content:center; opacity:.75; }
.slot.locked { border-style:dashed; justify-content:center; opacity:.4; }
.slot.click { cursor:pointer; }
.slot.click:hover { border-color:rgba(255,255,255,.6); }
.slot.bad { border-color:#ef4444; }
.slot .kind { font-size:.68rem; text-transform:uppercase; letter-spacing:.06em; opacity:.6; }
.slot .nm { font-size:.82rem; font-weight:600; line-height:1.15; }
.slot .x { position:absolute; top:4px; right:7px; font-size:.85rem; opacity:0; }
.slot.click:hover .x { opacity:.8; }
.slot .warn { font-size:.68rem; color:#f87171; }
.sep { width:1px; background:rgba(128,128,128,.3); margin:0 2px; }
.badge { width:52px; height:52px; border-radius:14px; transform:rotate(45deg); display:flex;
         align-items:center; justify-content:center; flex:none;
         background:linear-gradient(135deg,#e5e7eb,#9ca3af 55%,#6b7280);
         border:3px solid var(--ring, #9ca3af); box-shadow:0 1px 4px rgba(0,0,0,.4); }
.badge.plus { background:linear-gradient(135deg,#fde68a,#f59e0b 55%,#b45309); }
.badge span { transform:rotate(-45deg); font-size:24px; line-height:1; }
.badge i { transform:rotate(-45deg); width:78%; height:78%; background:#16181d; display:block;
           -webkit-mask-size:contain; mask-size:contain; -webkit-mask-repeat:no-repeat; mask-repeat:no-repeat;
           -webkit-mask-position:center; mask-position:center; }
.badge.sm { width:40px; height:40px; border-radius:11px; border-width:2px; }
.badge.sm span { font-size:18px; }
.msg { min-height:22px; font-size:.88rem; margin:4px 0 8px; color:#fbbf24; }
.groups { display:grid; grid-template-columns:repeat(auto-fill, minmax(220px, 1fr)); gap:4px 18px; }
.gname { font-weight:700; font-size:.92rem; margin:10px 0 6px; padding-left:8px;
         border-left:4px solid var(--ring); }
.ps { display:flex; align-items:center; gap:12px; padding:6px 8px; border-radius:9px; cursor:pointer;
      border:1px solid transparent; }
.ps:hover { background:rgba(128,128,128,.12); }
.ps.on { border-color:rgba(59,130,246,.7); background:rgba(59,130,246,.12); }
.ps.no { opacity:.45; }
.ps.owned { cursor:default; }
.ps .t { display:flex; flex-direction:column; line-height:1.2; min-width:0; }
.ps .n { font-weight:600; font-size:.9rem; }
.ps .s { font-size:.74rem; opacity:.7; }
.ps .s.ok { color:#4ade80; opacity:1; }
.specs { display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:12px; }
.spec { border:1px solid rgba(128,128,128,.3); border-radius:12px; padding:10px 12px; display:flex; gap:14px;
        align-items:flex-start; }
.spec.active { border-color:#f59e0b; background:rgba(245,158,11,.08); }
.spec.no { opacity:.55; }
.spec .t { flex:1; min-width:0; }
.spec .n { font-weight:700; }
.spec .s { font-size:.76rem; opacity:.75; margin:2px 0 6px; line-height:1.25; }
.spec button { font:inherit; font-size:.76rem; padding:3px 8px; margin:2px 4px 0 0; border-radius:6px;
               border:1px solid rgba(128,128,128,.5); background:transparent; color:inherit; cursor:pointer; }
.spec button:hover { background:rgba(128,128,128,.2); }
"""

JS = """
export default function(component) {
  const { data, setStateValue, parentElement } = component;
  let root = parentElement.querySelector('.wrap');
  if (!root) { root = document.createElement('div'); root.className = 'wrap'; parentElement.appendChild(root); }
  const slots = data.slots.map(s => s.ps);
  let spec = data.spec_equip ? Object.assign({}, data.spec_equip) : null;
  let msg = '';
  const P = Object.fromEntries(data.playstyles.map(p => [p.name, p]));
  const IC = data.icons || {};
  const badge = (g, ring, plus, sm, name) => {
    const u = IC[(name || '').replace(/\+$/, '')];
    const inner = u ? `<i style="-webkit-mask-image:url(${u});mask-image:url(${u})"></i>` : `<span>${g}</span>`;
    return `<div class="badge${plus ? ' plus' : ''}${sm ? ' sm' : ''}" style="--ring:${ring}">${inner}</div>`;
  };
  const send = () => setStateValue('loadout', {slots: slots.slice(), spec});

  const pick = name => {
    const p = P[name];
    if (p.owned) { msg = `${name} is already yours (${p.owned}), no slot needed.`; return draw(); }
    const at = slots.indexOf(name);
    if (at >= 0) { slots[at] = null; msg = ''; draw(); return send(); }
    if (!p.met) { msg = `${name} isn't unlocked yet: ${p.need}.`; return draw(); }
    const open = data.slots.map((s, i) => s.open ? i : -1).filter(i => i >= 0);
    if (!open.length) { msg = `No PlayStyle slots yet. The first opens at level ${data.slots[0].level}.`; return draw(); }
    const free = open.find(i => !slots[i]);
    if (free === undefined) { msg = 'All slots are full. Click one of your slots to empty it first.'; return draw(); }
    slots[free] = name; msg = ''; draw(); send();
  };

  const draw = () => {
    root.innerHTML = '';
    // --- Loadout row ---
    const h = document.createElement('h4');
    h.innerHTML = `Your PlayStyles<span class="sub">level ${data.level} · ${data.slots.filter(s => s.open).length} of 4 slots open</span>`;
    root.appendChild(h);
    const row = document.createElement('div'); row.className = 'loadout'; root.appendChild(row);
    data.signatures.forEach((sg, i) => {
      const swapped = spec && spec.replaces === sg.name;
      const card = document.createElement('div');
      if (swapped) {
        const sp = data.specs.find(s => s.name === spec.spec);
        card.className = 'slot click';
        card.title = `${sp.plus} from ${sp.name}, in place of ${sg.name}. Click to swap back.`;
        card.innerHTML = `<span class="x">✕</span><div class="kind">Specialization</div>
          ${badge(sp.glyph, sp.ring, true, false, sp.plus)}<div class="nm">${sp.plus}</div>`;
        card.onclick = () => { spec = null; draw(); send(); };
      } else {
        card.className = 'slot';
        card.title = sg.plus ? `${sg.name}+ (PlayStyle+ since level ${sg.plus_level})`
                             : `${sg.name}. Turns into PlayStyle+ at level ${sg.plus_level}.`;
        card.innerHTML = `<div class="kind">Signature</div>${badge(sg.glyph, sg.ring, sg.plus, false, sg.name)}
          <div class="nm">${sg.name}${sg.plus ? '+' : ''}</div>`;
      }
      row.appendChild(card);
    });
    for (const f of data.facility) {
      const card = document.createElement('div'); card.className = 'slot';
      card.title = `${f.name} from club facilities, on top of your slots.`;
      card.innerHTML = `<div class="kind">Facility</div>${badge(f.glyph, f.ring, false, false, f.name)}<div class="nm">${f.name}</div>`;
      row.appendChild(card);
    }
    const sep = document.createElement('div'); sep.className = 'sep'; row.appendChild(sep);
    data.slots.forEach((s, i) => {
      const card = document.createElement('div');
      const name = slots[i];
      if (!s.open) {
        card.className = 'slot locked';
        card.innerHTML = `<div class="kind">Slot ${i + 1}</div><div class="nm">🔒 Level ${s.level}</div>`;
      } else if (!name) {
        card.className = 'slot empty';
        card.innerHTML = `<div class="kind">Slot ${i + 1}</div><div class="nm">Empty</div>`;
      } else {
        const p = P[name];
        card.className = 'slot click' + (p.met ? '' : ' bad');
        card.title = `Click to remove ${name}`;
        card.innerHTML = `<span class="x">✕</span><div class="kind">Slot ${i + 1}</div>
          ${badge(p.glyph, p.ring, false, false, name)}<div class="nm">${name}</div>${p.met ? '' : '<div class="warn">not unlocked</div>'}`;
        card.onclick = () => { slots[i] = null; msg = ''; draw(); send(); };
      }
      row.appendChild(card);
    });
    const m = document.createElement('div'); m.className = 'msg'; m.textContent = msg; root.appendChild(m);

    // --- Specializations ---
    if (data.specs.length) {
      const hs = document.createElement('h4');
      hs.innerHTML = `Specializations<span class="sub">unlock one to swap a Signature for its PlayStyle+</span>`;
      root.appendChild(hs);
      const box = document.createElement('div'); box.className = 'specs'; root.appendChild(box);
      for (const sp of data.specs) {
        const active = spec && spec.spec === sp.name;
        const el = document.createElement('div');
        el.className = 'spec' + (active ? ' active' : '') + (sp.met ? '' : ' no');
        el.innerHTML = `${badge(sp.glyph, sp.ring, true, true, sp.plus)}<div class="t"><div class="n">${sp.name} · ${sp.plus}</div>
          <div class="s">${sp.reqs}<br>${sp.met ? '<span style="color:#4ade80">Unlocked</span>' : sp.need}</div></div>`;
        const t = el.querySelector('.t');
        if (active) {
          const b = document.createElement('button'); b.textContent = `Swap back to ${spec.replaces}`;
          b.onclick = () => { spec = null; draw(); send(); }; t.appendChild(b);
        } else if (sp.met) {
          for (const sg of data.signatures) {
            const b = document.createElement('button'); b.textContent = `Replace ${sg.name}${sg.plus ? '+' : ''}`;
            b.onclick = () => { spec = {spec: sp.name, replaces: sg.name}; msg = ''; draw(); send(); };
            t.appendChild(b);
          }
        }
        box.appendChild(el);
      }
    }

    // --- Every PlayStyle, by group ---
    const ha = document.createElement('h4');
    ha.innerHTML = `All PlayStyles<span class="sub">click one to put it in a slot · needs count bought points only</span>`;
    root.appendChild(ha);
    const grid = document.createElement('div'); grid.className = 'groups'; root.appendChild(grid);
    for (const [g, names] of data.groups) {
      const col = document.createElement('div'); grid.appendChild(col);
      col.innerHTML = `<div class="gname" style="--ring:${data.group_colors[g]}">${g}</div>`;
      for (const n of names) {
        const p = P[n]; if (!p) continue;
        const on = slots.includes(n);
        const el = document.createElement('div');
        el.className = 'ps' + (on ? ' on' : '') + (p.owned ? ' owned' : (p.met ? '' : ' no'));
        el.title = `${n}: needs ${p.reqs}`;
        const status = p.owned ? `<span class="s ok">${p.owned}</span>`
          : on ? `<span class="s ok">In a slot · click to remove</span>`
          : p.met ? `<span class="s ok">Unlocked</span>` : `<span class="s">${p.need}</span>`;
        el.innerHTML = `${badge(p.glyph, p.ring, false, true, n)}<div class="t"><span class="n">${n}</span>${status}</div>`;
        el.onclick = () => pick(n);
        col.appendChild(el);
      }
    }
  };
  draw();
}
"""

_loadout = st.components.v2.component("playstyle_loadout", css=CSS, js=JS)


def loadout(data: dict, key: str) -> dict | None:
    """Returns {"slots": [name|None x4], "spec": {"spec", "replaces"} | None} after a click, else None."""
    data = {**data, "icons": icons()}
    res = _loadout(data=data, key=key, default={"loadout": None}, on_loadout_change=lambda: None)
    val = res.get("loadout") if isinstance(res, dict) else getattr(res, "loadout", None)
    if val is None:
        return None
    return {"slots": list(val.get("slots") or []), "spec": val.get("spec") or None}
