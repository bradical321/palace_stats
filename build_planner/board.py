"""The attribute board: in-game style grouped bars you drag to buy points.

Each bar shows where the number comes from: starting value, points bought,
mastery, facilities, body (+ or -), with a tick at the archetype's cap.
Built on st.components.v2 so dragging is live in the browser and only the
final value goes back to Python.
"""
from __future__ import annotations

import streamlit as st

import builder as B

import os  # noqa: E402
_LOADED_MTIME = os.path.getmtime(__file__)  # app.py reloads this module when the file changes

# In-game column layout.
COLUMNS = [["Ball Control", "Pace"], ["Scoring", "Physical"], ["Passing"], ["Defending"]]
SCALE_MIN = 30

CSS = """
:host { display:block; }
.board { font-family: var(--st-font, sans-serif); color: var(--st-text-color, #fafafa); }
.head { display:flex; flex-wrap:wrap; align-items:center; gap:14px 22px; margin:0 0 14px; }
.ap { font-size:1.3rem; font-weight:700; }
.ap.over { color:#ef4444; }
.legend { display:flex; flex-wrap:wrap; gap:6px 16px; font-size:.88rem; opacity:.85; }
.legend span { display:inline-flex; align-items:center; gap:5px; }
.legend i { width:14px; height:10px; border-radius:2px; display:inline-block; }
.cols { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:22px 34px; }
@media (max-width: 1100px) { .cols { grid-template-columns:repeat(2, minmax(0,1fr)); } }
@media (max-width: 560px)  { .cols { grid-template-columns:1fr; } }
.group { margin-bottom:16px; }
.gname { font-weight:700; font-size:1.05rem; margin:0 0 8px; letter-spacing:.02em; }
.row { margin:0 0 13px; }
.top { display:flex; align-items:center; gap:7px; font-size:1rem; line-height:1.25; }
.name { flex:1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.name.key { color:#4ade80; }
.btn { width:26px; height:26px; border-radius:5px; border:1px solid rgba(128,128,128,.45);
       background:transparent; color:inherit; cursor:pointer; font-size:16px; line-height:1; padding:0; }
.btn:hover { background:rgba(128,128,128,.2); }
.btn:disabled { opacity:.3; cursor:default; }
.val { width:34px; text-align:right; font-weight:700; font-size:1.1rem; font-variant-numeric:tabular-nums; }
.track { position:relative; height:16px; margin-top:6px; border-radius:4px; cursor:pointer;
         background:rgba(128,128,128,.18); touch-action:none; }
.seg { position:absolute; top:0; bottom:0; }
.beyond { position:absolute; top:0; bottom:0; right:0;
          background:repeating-linear-gradient(135deg, rgba(128,128,128,.28) 0 3px, transparent 3px 6px); }
.cap { position:absolute; top:-4px; bottom:-4px; width:3px; background:var(--st-text-color, #fafafa); opacity:.7; }
.base { background:rgba(160,160,160,.55); border-radius:4px 0 0 4px; }
.bought { background:#3b82f6; }
.mastery { background:#a855f7; }
.facilities { background:#22c55e; }
.bodyup { background:#f59e0b; }
.bodydown { background:repeating-linear-gradient(135deg, #ef4444 0 3px, rgba(239,68,68,.35) 3px 6px); }
"""

JS = """
export default function(component) {
  const { data, setStateValue, parentElement } = component;
  let root = parentElement.querySelector('.board');
  if (!root) { root = document.createElement('div'); root.className = 'board'; parentElement.appendChild(root); }
  root.innerHTML = '';

  const A = data.attrs, lo = data.scale_min, hi = 99;
  const bought = Object.assign({}, data.bought);
  const pct = v => Math.max(0, Math.min(100, (v - lo) / (hi - lo) * 100));
  const spent = () => Object.keys(A).reduce((s, n) => s + A[n].costs[bought[n] || 0], 0);
  const finalOf = n => {
    const a = A[n], b = a.start + (bought[n] || 0);
    return Math.min(99, b + a.bonus.mastery + a.bonus.facilities + a.bonus.body);
  };

  // Header: live AP + legend
  const head = document.createElement('div'); head.className = 'head';
  const ap = document.createElement('div'); ap.className = 'ap'; head.appendChild(ap);
  const legend = document.createElement('div'); legend.className = 'legend';
  [['base','Start'],['bought','Bought'],['mastery','Mastery'],['facilities','Facilities'],
   ['bodyup','Body +'],['bodydown','Body −']].forEach(([c, t]) => {
    const s = document.createElement('span'); s.innerHTML = `<i class="${c}"></i>${t}`; legend.appendChild(s);
  });
  const capLeg = document.createElement('span'); capLeg.innerHTML = '<i style="width:2px;height:12px;background:currentColor"></i>Cap';
  legend.appendChild(capLeg);
  head.appendChild(legend); root.appendChild(head);
  const drawAp = () => {
    const left = data.budget - spent();
    ap.textContent = `AP left ${left.toLocaleString()} / ${data.budget.toLocaleString()}`;
    ap.classList.toggle('over', left < 0);
  };

  let timer = null;
  const commit = (now) => {
    clearTimeout(timer);
    const send = () => setStateValue('bought', Object.assign({}, bought));
    if (now) send(); else timer = setTimeout(send, 450);
  };

  const rows = {};
  const drawRow = n => {
    const a = A[n], r = rows[n], b = a.start + (bought[n] || 0);
    let segs = `<div class="seg base" style="left:0;width:${pct(a.start)}%"></div>`;
    if (b > a.start) segs += `<div class="seg bought" style="left:${pct(a.start)}%;width:${pct(b) - pct(a.start)}%"></div>`;
    let cur = b;
    for (const [k, cls] of [['mastery','mastery'],['facilities','facilities']]) {
      const v = a.bonus[k];
      if (v > 0) { const nx = Math.min(99, cur + v);
        segs += `<div class="seg ${cls}" style="left:${pct(cur)}%;width:${pct(nx) - pct(cur)}%"></div>`; cur = nx; }
    }
    const body = a.bonus.body;
    if (body > 0) { const nx = Math.min(99, cur + body);
      segs += `<div class="seg bodyup" style="left:${pct(cur)}%;width:${pct(nx) - pct(cur)}%"></div>`; cur = nx; }
    if (body < 0) { const nx = Math.max(lo, cur + body);
      segs += `<div class="seg bodydown" style="left:${pct(nx)}%;width:${pct(cur) - pct(nx)}%"></div>`; }
    segs += `<div class="beyond" style="width:${100 - pct(a.cap)}%"></div>`;
    segs += `<div class="cap" style="left:calc(${pct(a.cap)}% - 1px)"></div>`;
    r.track.innerHTML = segs;
    r.val.textContent = finalOf(n);
    r.minus.disabled = b <= a.start;
    r.plus.disabled = b >= a.cap;
    const k = bought[n] || 0;
    const next = b < a.cap ? `${a.costs[k + 1] - a.costs[k]} AP` : 'at cap';
    const bon = [['mastery','mastery'],['facilities','facilities'],['body','body']]
      .filter(([key]) => a.bonus[key]).map(([key, t]) => `${a.bonus[key] > 0 ? '+' : ''}${a.bonus[key]} ${t}`);
    r.wrap.title = `${n}: start ${a.start}, bought +${k} (= ${b}), cap ${a.cap}` +
      (bon.length ? `\\nBoosts: ${bon.join(', ')}` : '') +
      `\\nFinal ${finalOf(n)} · next point ${next} · ${a.tier} · spent ${a.costs[k]} AP`;
  };

  const setBuild = (n, v) => {
    const a = A[n];
    v = Math.max(a.start, Math.min(a.cap, Math.round(v)));
    const k = v - a.start;
    if ((bought[n] || 0) === k) return false;
    if (k) bought[n] = k; else delete bought[n];
    drawRow(n); drawAp(); return true;
  };

  const cols = document.createElement('div'); cols.className = 'cols'; root.appendChild(cols);
  for (const col of data.columns) {
    const c = document.createElement('div'); cols.appendChild(c);
    for (const [gname, names] of col) {
      const g = document.createElement('div'); g.className = 'group';
      g.innerHTML = `<div class="gname">${gname}</div>`; c.appendChild(g);
      for (const n of names) {
        const wrap = document.createElement('div'); wrap.className = 'row';
        wrap.innerHTML = `<div class="top"><span class="name${A[n].key ? ' key' : ''}">${n}</span>
          <button class="btn minus" aria-label="minus">−</button><button class="btn plus" aria-label="plus">+</button>
          <span class="val"></span></div><div class="track"></div>`;
        g.appendChild(wrap);
        const r = rows[n] = { wrap, track: wrap.querySelector('.track'), val: wrap.querySelector('.val'),
                              minus: wrap.querySelector('.minus'), plus: wrap.querySelector('.plus') };
        r.minus.onclick = () => { if (setBuild(n, A[n].start + (bought[n] || 0) - 1)) commit(false); };
        r.plus.onclick  = () => { if (setBuild(n, A[n].start + (bought[n] || 0) + 1)) commit(false); };
        // Drag or click on the bar sets the build value at that point (bought part only).
        let drag = false, changed = false;
        const fromX = e => { const box = r.track.getBoundingClientRect();
          return lo + (e.clientX - box.left) / box.width * (hi - lo); };
        r.track.addEventListener('pointerdown', e => { drag = true; changed = false;
          r.track.setPointerCapture(e.pointerId); changed = setBuild(n, fromX(e)) || changed; });
        r.track.addEventListener('pointermove', e => { if (drag) changed = setBuild(n, fromX(e)) || changed; });
        const end = () => { if (drag) { drag = false; if (changed) commit(true); } };
        r.track.addEventListener('pointerup', end);
        r.track.addEventListener('pointercancel', end);
        drawRow(n);
      }
    }
  }
  drawAp();
  return () => clearTimeout(timer);
}
"""

_board = st.components.v2.component("attribute_board", css=CSS, js=JS)


def board_data(rules: B.Rules, arch: B.Archetype, profile: B.Profile, height: int, weight: int,
               bought: dict[str, int], budget: int, key_attrs: set[str] = frozenset(),
               show_boosts: bool = True) -> dict:
    """show_boosts=False is the in-game 'Attribute Totals: OFF' view: start + bought only."""
    body = B.body_shift(arch, height, weight) if show_boosts else {}
    mastery = B.mastery_bonus(rules, profile.archetype_levels) if show_boosts else {}
    groups: dict[str, list[str]] = {}
    for n in rules.attribute_order:
        groups.setdefault(arch.attrs[n].group, []).append(n)
    attrs = {}
    for n, a in arch.attrs.items():
        costs = [0]
        for v in range(a.start + 1, a.cap + 1):
            costs.append(costs[-1] + B.point_cost(v, a.tier))
        attrs[n] = {
            "start": a.start, "cap": a.cap, "tier": a.tier.replace("_", " "), "costs": costs,
            "key": n in key_attrs,
            "bonus": {"mastery": mastery.get(n, 0),
                      "facilities": profile.facilities.attributes.get(n, 0) if show_boosts else 0,
                      "body": body.get(n, 0)},
        }
    return {
        "attrs": attrs, "bought": bought, "budget": budget, "scale_min": SCALE_MIN,
        "columns": [[[g, groups[g]] for g in col] for col in COLUMNS],
    }


def attribute_board(data: dict, key: str) -> dict[str, int] | None:
    """Draw the board. Returns the bought points the user set, or None if untouched."""
    res = _board(data=data, key=key, default={"bought": None}, on_bought_change=lambda: None)
    val = res.get("bought") if isinstance(res, dict) else getattr(res, "bought", None)
    if val is None:
        return None
    return {k: int(v) for k, v in val.items() if int(v) > 0}
