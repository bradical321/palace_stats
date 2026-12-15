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
# Colour of each attribute's number by rating (lowest value of the band, colour), best first.
RATING_BANDS = [[90, "#3b82f6"], [80, "#22c55e"], [70, "#eab308"], [60, "#f97316"], [0, "#ef4444"]]

CSS = """
:host { display:block; }
.board { font-family: var(--st-font, sans-serif); color: var(--st-text-color, #fafafa); }
.head { display:flex; flex-wrap:wrap; align-items:center; gap:14px 22px; margin:0 0 14px; }
.ap { font-size:1.3rem; font-weight:700; }
.ap.over { color:#ef4444; }
.apbox { border:1px solid rgba(128,128,128,.35); border-radius:10px; padding:10px 12px; margin-top:4px; }
.apbox .big { font-size:1.25rem; font-weight:800; font-variant-numeric:tabular-nums; }
.apbox .sub { font-size:.8rem; opacity:.75; margin-top:2px; }
.apbox.over { border-color:#ef4444; background:rgba(239,68,68,.12); }
.apbox.over .big { color:#ef4444; }
.apbox.full .big { color:#22c55e; }
.apbtns { display:flex; gap:8px; margin-top:10px; }
.abtn { flex:1; padding:7px 10px; border-radius:8px; border:1px solid rgba(128,128,128,.45); background:transparent;
        color:inherit; font:inherit; font-size:.92rem; font-weight:600; cursor:pointer; }
.abtn:hover { background:rgba(128,128,128,.2); }
.abtn.undo { flex:0 0 auto; }
.apbox .hint { font-size:.75rem; opacity:.6; margin-top:6px; }
.board.over .btn.plus:not(:disabled) { color:#ef4444; border-color:#ef4444; border-style:solid; opacity:.85; }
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
.btn { position:relative; }
.btn.cant { color:rgba(128,128,128,.55); border-style:dashed; border-color:rgba(128,128,128,.35); }
.btn[data-tip]:hover::after { content:attr(data-tip); position:absolute; bottom:calc(100% + 6px); left:50%;
  transform:translateX(-50%); white-space:nowrap; background:#111827; color:#f9fafb; border:1px solid #374151;
  font-size:.8rem; font-weight:600; padding:3px 7px; border-radius:5px; pointer-events:none; z-index:10; }
.btn.cant[data-tip]:hover::after { color:#fca5a5; }
.val { min-width:38px; text-align:center; font-weight:800; font-size:1.05rem; font-variant-numeric:tabular-nums;
       padding:1px 6px; border-radius:6px; color:#0b0f19; background:rgba(128,128,128,.4); }
.track { position:relative; height:16px; margin-top:6px; border-radius:4px; cursor:pointer;
         background:rgba(128,128,128,.18); touch-action:none; }
.seg { position:absolute; top:0; bottom:0; }
.beyond { position:absolute; top:0; bottom:0; right:0;
          background:repeating-linear-gradient(135deg, rgba(128,128,128,.28) 0 3px, transparent 3px 6px); }
.cap { position:absolute; top:-4px; bottom:-4px; width:3px; background:var(--st-text-color, #fafafa); opacity:.7; }
.base { background:rgba(160,160,160,.55); border-radius:4px 0 0 4px; }
.bought { background:#14b8a6; }
.mastery { background:#a855f7; }
.facilities { background:#ec4899; }
.bodyup { background:#bef264; }
.starline { display:flex; align-items:baseline; gap:10px; margin-top:3px; flex-wrap:wrap; }
.stars { letter-spacing:2px; font-size:1.35rem; color:#facc15; line-height:1; }
.stars .off { color:rgba(128,128,128,.45); }
.stars .locked { color:rgba(128,128,128,.18); }
.starnote { font-size:.8rem; opacity:.7; }
.mark { position:absolute; top:-5px; width:9px; height:9px; margin-left:-4.5px; transform:rotate(45deg);
        border-radius:2px; border:1px solid #0b0f19; z-index:2; pointer-events:auto; }
.mark.ok { background:#4ade80; }
.mark.todo { background:#fbbf24; }
.marks { font-size:.72rem; opacity:.75; margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.marks .ok { color:#4ade80; }
.marks .todo { color:#fbbf24; }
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
  const S = data.stars || {};
  const stars = Object.assign({}, data.star_vals || {});
  const spent = () => Object.keys(A).reduce((s, n) => s + A[n].costs[bought[n] || 0], 0)
    + Object.keys(S).reduce((s, n) => s + S[n].costs[(stars[n] || S[n].start) - S[n].start], 0);
  // Rating pill behind the number: same colour scale as the priority meters.
  const BANDS = data.bands || [];
  const rateColor = v => (BANDS.find(b => v >= b[0]) || [0, ''])[1];
  const finalOf = n => {
    const a = A[n], b = a.start + (bought[n] || 0);
    return Math.min(99, b + a.bonus.mastery + a.bonus.facilities + a.bonus.body);
  };

  // Header: live AP + legend
  let apBox = null;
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
    // Second AP readout in the space under Passing, and red + buttons, so going over is obvious mid-tweak.
    root.classList.toggle('over', left < 0);
    if (apBox) {
      apBox.classList.toggle('over', left < 0); apBox.classList.toggle('full', left === 0);
      apBox.querySelector('.big').textContent = left < 0 ? `Over by ${(-left).toLocaleString()} AP`
        : left === 0 ? 'All AP spent' : `${left.toLocaleString()} AP left`;
      apBox.querySelector('.sub').textContent = left < 0 ? 'Take points back with − (or drag a bar left) until this is 0.'
        : `of ${data.budget.toLocaleString()} for this level`;
    }
    // Fade every + that costs more than what's left.
    for (const b of root.querySelectorAll('.btn.plus')) {
      const c = Number(b.dataset.cost || 0);
      b.classList.toggle('cant', !b.disabled && c > left);
    }
  };

  let timer = null;
  const commit = (now) => {
    clearTimeout(timer);
    const send = () => setStateValue('build', {bought: Object.assign({}, bought), stars: Object.assign({}, stars)});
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
    // PlayStyle / Specialization targets: they count start + bought only.
    const mk = (data.marks || {})[n] || [];
    for (const m of mk) {
      const ok = b >= m.v;
      segs += `<div class="mark ${ok ? 'ok' : 'todo'}" style="left:${pct(m.v)}%" title="${m.label} needs ${m.v} (start + bought)${ok ? ' ✓' : ''}"></div>`;
    }
    r.track.innerHTML = segs;
    if (r.marks) r.marks.innerHTML = mk.map(m => `<span class="${b >= m.v ? 'ok' : 'todo'}">◆ ${m.label} ${m.v}</span>`).join(' · ');
    const fv = finalOf(n);
    r.val.textContent = fv;
    r.val.style.background = rateColor(fv);
    r.minus.disabled = b <= a.start;
    r.plus.disabled = b >= a.cap;
    // Hover tips: what the next point costs / what removing the last one gives back.
    const kb = bought[n] || 0;
    if (b < a.cap) { const c = a.costs[kb + 1] - a.costs[kb]; r.plus.dataset.cost = c; r.plus.dataset.tip = `+${c} AP`; }
    else { r.plus.dataset.cost = 0; r.plus.dataset.tip = 'at cap'; }
    if (kb > 0) r.minus.dataset.tip = `−${a.costs[kb] - a.costs[kb - 1]} AP`; else delete r.minus.dataset.tip;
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
          <span class="val"></span></div><div class="track"></div>${(data.marks || {})[n] ? '<div class="marks"></div>' : ''}`;
        g.appendChild(wrap);
        const r = rows[n] = { wrap, track: wrap.querySelector('.track'), val: wrap.querySelector('.val'),
                              minus: wrap.querySelector('.minus'), plus: wrap.querySelector('.plus'),
                              marks: wrap.querySelector('.marks') };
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
  // AP readout + Reallocate / Undo: last column on desktop, the very bottom when the columns stack on a phone.
  {
    apBox = document.createElement('div'); apBox.className = 'apbox';
    apBox.innerHTML = `<div class="big"></div><div class="sub"></div>
      ${(data.has_build || data.can_undo) ? `<div class="apbtns">
      ${data.has_build ? '<button class="abtn reroll" title="Re-plan with your optimizer settings: same priorities, a different spread of points">🎲 Reallocate</button>' : ''}
      ${data.can_undo ? '<button class="abtn undo" title="Back to the build before the last Optimize / Reallocate / Smart unlock / Clear">↶ Undo</button>' : ''}</div>` : ''}
      ${data.has_build ? '<div class="hint">Reallocate uses your optimizer settings: same priorities, a different spread of points.</div>' : ''}`;
    cols.children[data.ap_column].appendChild(apBox);
    const act = kind => setStateValue('action', {kind, t: Date.now()});
    const rr = apBox.querySelector('.reroll'); if (rr) rr.onclick = () => act('reroll');
    const u = apBox.querySelector('.undo'); if (u) u.onclick = () => act('undo');
  }
  // Other: Skill Moves / Weak Foot, under Passing.
  if (Object.keys(S).length) {
    const g = document.createElement('div'); g.className = 'group';
    g.innerHTML = `<div class="gname">Other</div>`;
    cols.children[data.stars_column].appendChild(g);
    for (const n of Object.keys(S)) {
      const st = S[n];
      const wrap = document.createElement('div'); wrap.className = 'row';
      wrap.innerHTML = `<div class="top"><span class="name">${n}</span>
        <button class="btn minus">−</button><button class="btn plus">+</button></div>
        <div class="starline"><span class="stars"></span><span class="starnote"></span></div>`;
      g.appendChild(wrap);
      const starsEl = wrap.querySelector('.stars'), note = wrap.querySelector('.starnote');
      const minus = wrap.querySelector('.minus'), plus = wrap.querySelector('.plus');
      const draw = () => {
        const v = stars[n] || st.start;
        starsEl.innerHTML = [1,2,3,4,5].map(i => `<span class="${i <= v ? '' : (i <= st.max ? 'off' : 'locked')}">★</span>`).join('');
        const nextCost = v < st.max ? `next ★ ${st.costs[v + 1 - st.start] - st.costs[v - st.start]} AP` : 'maxed';
        note.textContent = `${nextCost} · spent ${st.costs[v - st.start]} AP` + (st.max < 5 ? ` · max ${st.max}★` : '');
        minus.disabled = v <= st.start; plus.disabled = v >= st.max;
        const i = v - st.start;
        if (v < st.max) { const c = st.costs[i + 1] - st.costs[i]; plus.dataset.cost = c; plus.dataset.tip = `+${c} AP`; }
        else { plus.dataset.cost = 0; plus.dataset.tip = 'maxed'; }
        if (i > 0) minus.dataset.tip = `−${st.costs[i] - st.costs[i - 1]} AP`; else delete minus.dataset.tip;
      };
      minus.onclick = () => { const v = stars[n] || st.start; if (v > st.start) { stars[n] = v - 1; draw(); drawAp(); commit(false); } };
      plus.onclick  = () => { const v = stars[n] || st.start; if (v < st.max) { stars[n] = v + 1; draw(); drawAp(); commit(false); } };
      draw();
    }
  }
  drawAp();
  return () => clearTimeout(timer);
}
"""

_board = st.components.v2.component("attribute_board", css=CSS, js=JS)


def board_data(rules: B.Rules, arch: B.Archetype, profile: B.Profile, height: int, weight: int,
               bought: dict[str, int], budget: int, key_attrs: set[str] = frozenset(),
               show_boosts: bool = True, stars: dict[str, int] | None = None,
               marks: dict[str, list[dict]] | None = None, can_undo: bool = False) -> dict:
    """show_boosts=False is the in-game 'Attribute Totals: OFF' view: start + bought only.
    marks: attr -> [{"v": target, "label": "Finesse Shot"}], drawn as diamonds on the bar."""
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
    star_info = {}
    for stat, (st0, mx, tier) in arch.stars.items():
        star_info[stat] = {"start": st0, "max": mx,
                           "costs": [B.star_cost(stat, tier, st0, v) for v in range(st0, mx + 1)]}
    star_vals = {k: int((stars or {}).get(k, v["start"])) for k, v in star_info.items()}
    return {
        "attrs": attrs, "bought": bought, "budget": budget, "scale_min": SCALE_MIN,
        "columns": [[[g, groups[g]] for g in col] for col in COLUMNS],
        "stars": star_info, "star_vals": star_vals, "marks": marks or {}, "bands": RATING_BANDS,
        # Skill Moves / Weak Foot under Passing; AP box + Reallocate in the last column (bottom on a phone).
        "stars_column": next(i for i, col in enumerate(COLUMNS) if "Passing" in col),
        "ap_column": len(COLUMNS) - 1, "can_undo": can_undo,
    }


def attribute_board(data: dict, key: str):
    """Draw the board. Returns ((bought points, stars) or None if untouched,
    action or None), where action is {"kind": "reroll" | "undo", "t": click time}."""
    res = _board(data=data, key=key, default={"build": None, "action": None},
                 on_build_change=lambda: None, on_action_change=lambda: None)
    get = (lambda k: res.get(k)) if isinstance(res, dict) else (lambda k: getattr(res, k, None))
    val, action = get("build"), get("action")
    if val is None:
        return None, action
    bought = {k: int(v) for k, v in (val.get("bought") or {}).items() if int(v) > 0}
    stars = {k: int(v) for k, v in (val.get("stars") or {}).items()}
    return (bought, stars), action
