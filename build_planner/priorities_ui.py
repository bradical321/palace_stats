"""Priority picker: one colour-coded, clickable meter per slider group.

Off is red, then orange, yellow, green, teal, and Max is blue, so you can see
at a glance what each group is set to. Click a segment to set that level.
"""
from __future__ import annotations

import os

import streamlit as st

_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

LEVEL_COLORS = ["#ef4444", "#f97316", "#eab308", "#22c55e", "#14b8a6", "#3b82f6"]

CSS = """
:host { display:block; }
.grid { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:14px 22px;
        font-family: var(--st-font, sans-serif); color: var(--st-text-color, #fafafa); }
@media (max-width: 900px) { .grid { grid-template-columns:repeat(2, minmax(0,1fr)); } }
@media (max-width: 520px) { .grid { grid-template-columns:1fr; } }
.card { border:1px solid rgba(128,128,128,.25); border-radius:10px; padding:10px 12px 12px; }
.head { display:flex; justify-content:space-between; align-items:baseline; margin-bottom:8px; }
.cat { font-weight:700; font-size:1rem; }
.lvl { font-weight:700; font-size:.95rem; }
.meter { display:grid; grid-template-columns:repeat(6, 1fr); gap:4px; }
.seg { height:22px; border-radius:5px; cursor:pointer; border:1px solid rgba(128,128,128,.35);
       background:rgba(128,128,128,.12); position:relative; transition:transform .08s; }
.seg:hover { transform:translateY(-1px); border-color:rgba(255,255,255,.6); }
.seg .t { position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
          font-size:.68rem; font-weight:700; opacity:0; color:#0b0f19; pointer-events:none; }
.seg:hover .t { opacity:.9; }
.seg.empty .t { color: var(--st-text-color, #fafafa); }
.stats { font-size:.78rem; opacity:.65; margin-top:7px; line-height:1.3; }
"""

JS = """
export default function(component) {
  const { data, setStateValue, parentElement } = component;
  let root = parentElement.querySelector('.grid');
  if (!root) { root = document.createElement('div'); root.className = 'grid'; parentElement.appendChild(root); }
  root.innerHTML = '';
  const vals = Object.assign({}, data.values);
  const short = ['Off', 'Low', 'Med', 'High', 'V.high', 'Max'];

  for (const cat of Object.keys(data.cats)) {
    const card = document.createElement('div'); card.className = 'card';
    card.innerHTML = `<div class="head"><span class="cat">${cat}</span><span class="lvl"></span></div>
      <div class="meter"></div><div class="stats">${data.cats[cat]}</div>`;
    root.appendChild(card);
    const lvlEl = card.querySelector('.lvl'), meter = card.querySelector('.meter');
    const segs = data.levels.map((name, i) => {
      const s = document.createElement('div'); s.className = 'seg'; s.title = name;
      s.innerHTML = `<span class="t">${short[i] || name}</span>`;
      s.onclick = () => { vals[cat] = i; draw(); setStateValue('values', Object.assign({}, vals)); };
      meter.appendChild(s); return s;
    });
    const draw = () => {
      const v = vals[cat] ?? 0, col = data.colors[v];
      lvlEl.textContent = data.levels[v]; lvlEl.style.color = col;
      segs.forEach((s, i) => {
        // Off: just the first segment, in red. Otherwise fill up to the level in its colour.
        const on = v === 0 ? i === 0 : (i >= 1 && i <= v);
        s.style.background = on ? col : 'rgba(128,128,128,.12)';
        s.style.borderColor = on ? col : 'rgba(128,128,128,.35)';
        s.classList.toggle('empty', !on);
      });
    };
    draw();
  }
}
"""

_picker = st.components.v2.component("priority_picker", css=CSS, js=JS)


def priority_picker(cats: dict[str, str], levels: list[str], values: dict[str, int], key: str) -> dict[str, int] | None:
    """cats: group name -> one-line description of its stats. values: group -> level index.
    Returns the new values after a click, or None if untouched."""
    res = _picker(data={"cats": cats, "levels": levels, "values": values, "colors": LEVEL_COLORS},
                  key=key, default={"values": None}, on_values_change=lambda: None)
    val = res.get("values") if isinstance(res, dict) else getattr(res, "values", None)
    if val is None:
        return None
    return {k: int(v) for k, v in val.items()}
