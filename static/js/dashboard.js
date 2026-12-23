(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fmt = (n, d = 0) => Number(n).toLocaleString('en-IN', { minimumFractionDigits: d, maximumFractionDigits: d });
  const COL = { Pending: '#f2c94c', Accepted: '#5aa5f0', Packed: '#9a85f5', Shipped: '#2cc3c3', Delivered: '#34c06f', Cancelled: '#ee6b60', Farmers: '#34c06f', Buyers: '#5aa5f0', Admins: '#f2c94c' };
  const PAL = ['#34c06f', '#5aa5f0', '#f2c94c', '#9a85f5', '#2cc3c3', '#ee6b60'];
  const NS = 'http://www.w3.org/2000/svg';
  const el = (t, a = {}, p) => { const n = document.createElementNS(NS, t); for (const k in a) n.setAttribute(k, a[k]); p && p.appendChild(n); return n; };

  // Ripple on every button (works site-wide)
  document.addEventListener('pointerdown', e => {
    const b = e.target.closest('.dx-btn'); if (!b || reduce) return;
    const r = b.getBoundingClientRect(), s = Math.max(r.width, r.height), x = document.createElement('span');
    x.className = 'dx-ripple'; x.style.cssText = `width:${s}px;height:${s}px;left:${e.clientX - r.left - s / 2}px;top:${e.clientY - r.top - s / 2}px`;
    b.appendChild(x); setTimeout(() => x.remove(), 650);
  });

  const root = $('.dx'); if (!root) return;
  root.classList.add('js');

  // Scroll reveal (staggered)
  const io = new IntersectionObserver(es => es.forEach(e => {
    if (!e.isIntersecting) return; const t = e.target; t.classList.add('is-in'); io.unobserve(t);
    t.querySelectorAll('[data-count]').forEach(countUp); t.querySelectorAll('[data-w]').forEach(b => b.style.width = b.dataset.w + '%');
    if (t.matches('[data-count]')) countUp(t); if (t.matches('[data-w]')) t.style.width = t.dataset.w + '%';
    t.querySelectorAll('.dx-chart').forEach(c => c.classList.add('is-drawn'));
    t.querySelectorAll('[data-donut]').forEach(donutIn);
  }), { threshold: .15 });
  $$('.dx-reveal').forEach((n, i) => { n.style.setProperty('--i', i % 8); io.observe(n); });

  // Count-up numbers
  function countUp(n) {
    if (n.dataset.done) return; n.dataset.done = 1;
    const to = parseFloat(n.dataset.count) || 0, d = +n.dataset.decimals || 0, pre = n.dataset.prefix || '';
    if (reduce || !to) { n.textContent = pre + fmt(to, d); return; }
    const t0 = performance.now(), dur = 1200;
    const tick = t => { const p = Math.min((t - t0) / dur, 1), e = 1 - Math.pow(1 - p, 3); n.textContent = pre + fmt(to * e, d); if (p < 1) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
  }

  // Tooltip
  const tip = document.createElement('div'); tip.className = 'dx-tip'; document.body.appendChild(tip);
  const showTip = (t, x, y) => { tip.textContent = t; tip.style.left = x + 12 + 'px'; tip.style.top = y - 44 + 'px'; tip.classList.add('on'); };
  const hideTip = () => tip.classList.remove('on');

  // Smooth area/line chart
  $$('[data-line]').forEach(box => {
    const d = JSON.parse(box.dataset.line), pre = box.dataset.prefix || '', W = 560, H = 230, p = { l: 52, r: 16, t: 16, b: 28 };
    const max = Math.max(...d.values, 1) * 1.18, n = d.values.length;
    const x = i => p.l + i * (W - p.l - p.r) / Math.max(n - 1, 1), y = v => p.t + (H - p.t - p.b) * (1 - v / max);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}` }, box);
    const defs = el('defs', {}, svg), g = el('linearGradient', { id: 'dxg', x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    el('stop', { offset: '0%', 'stop-color': '#34c06f', 'stop-opacity': .38 }, g); el('stop', { offset: '100%', 'stop-color': '#34c06f', 'stop-opacity': 0 }, g);
    const grid = el('g', { class: 'grid' }, svg);
    for (let i = 0; i <= 4; i++) { const v = max * i / 4, yy = y(v); el('line', { x1: p.l, x2: W - p.r, y1: yy, y2: yy }, grid); el('text', { x: p.l - 8, y: yy + 3, 'text-anchor': 'end' }, grid).textContent = pre + (v >= 1000 ? fmt(v / 1000, 1) + 'k' : fmt(v)); }
    let dp = `M${x(0)} ${y(d.values[0])}`; for (let i = 1; i < n; i++) { const mx = (x(i - 1) + x(i)) / 2; dp += ` C${mx} ${y(d.values[i - 1])},${mx} ${y(d.values[i])},${x(i)} ${y(d.values[i])}`; }
    el('path', { class: 'ar', d: `${dp} L${x(n - 1)} ${H - p.b} L${x(0)} ${H - p.b}Z` }, svg);
    const ln = el('path', { class: 'ln', d: dp }, svg), len = ln.getTotalLength();
    if (!reduce) { ln.style.strokeDasharray = len; ln.style.strokeDashoffset = len; ln.getBoundingClientRect(); ln.style.transition = 'stroke-dashoffset 1.6s cubic-bezier(.3,.7,.2,1)'; }
    d.labels.forEach((l, i) => { el('text', { x: x(i), y: H - 8, 'text-anchor': 'middle' }, svg).textContent = l; });
    d.values.forEach((v, i) => {
      const c = el('circle', { class: 'dot', cx: x(i), cy: y(v), r: 4.5 }, svg);
      const h = el('rect', { x: x(i) - 24, y: 0, width: 48, height: H, fill: 'transparent' }, svg);
      h.addEventListener('mousemove', e => { c.classList.add('on'); showTip(`${d.labels[i]} · ${pre}${fmt(v, pre ? 2 : 0)}`, e.clientX, e.clientY); });
      h.addEventListener('mouseleave', () => { c.classList.remove('on'); hideTip(); });
    });
    new IntersectionObserver((es, o) => es.forEach(e => { if (e.isIntersecting) { ln.style.strokeDashoffset = 0; o.disconnect(); } })).observe(box);
  });

  // Donut chart with legend
  function buildDonut(box) {
    const d = JSON.parse(box.dataset.donut), ent = Object.entries(d).filter(([, v]) => v > 0), total = Object.values(d).reduce((a, b) => a + b, 0);
    const R = 56, C = 2 * Math.PI * R, wrap = box.closest('.dx-donut-wrap'), leg = $('.dx-legend', wrap);
    const svg = el('svg', { viewBox: '0 0 140 140' }, box); el('circle', { class: 'bg', cx: 70, cy: 70, r: R }, svg);
    let acc = 0; box._segs = ent.map(([k, v], i) => {
      const len = v / total * C, c = el('circle', { class: 'seg', cx: 70, cy: 70, r: R, stroke: COL[k] || PAL[i % 6], 'stroke-dasharray': `0 ${C}`, 'stroke-dashoffset': -acc }, svg);
      c.dataset.len = Math.max(len - 3, .5); c.dataset.c = C; acc += len; c.addEventListener('mouseenter', () => showSeg(k)); c.addEventListener('mouseleave', () => showSeg(null)); return [k, c, v];
    });
    const ctr = document.createElement('div'); ctr.className = 'dx-donut-c'; ctr.innerHTML = `<b data-count="${total}">${total}</b><small>TOTAL</small>`; box.appendChild(ctr);
    leg.innerHTML = Object.keys(d).map((k, i) => `<div data-k="${k}"><i style="background:${COL[k] || PAL[i % 6]}"></i>${k}<b>${d[k]}</b></div>`).join('');
    $$('div', leg).forEach(r => { r.onmouseenter = () => showSeg(r.dataset.k); r.onmouseleave = () => showSeg(null); });
    function showSeg(k) { box._segs.forEach(([n, c]) => c.classList.toggle('on', n === k)); const b = $('b', ctr), s = $('small', ctr); b.textContent = k ? d[k] : total; s.textContent = k ? k.toUpperCase() : 'TOTAL'; }
    if (!total) { ctr.innerHTML = '<small>NO DATA YET</small>'; }
  }
  function donutIn(box) { (box._segs || []).forEach(([, c]) => { c.setAttribute('stroke-dasharray', `${c.dataset.len} ${c.dataset.c}`); }); }
  $$('[data-donut]').forEach(buildDonut);

  // Sparklines
  $$('[data-spark]').forEach(s => {
    const v = JSON.parse(s.dataset.spark), m = Math.max(...v, 1), pts = v.map((a, i) => `${i * 86 / Math.max(v.length - 1, 1)},${28 - a / m * 24}`).join(' ');
    s.setAttribute('viewBox', '0 0 86 30'); const pl = el('polyline', { points: pts, fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: .75 }, s);
    const L = pl.getTotalLength(); if (!reduce) { pl.style.strokeDasharray = L; pl.style.strokeDashoffset = L; pl.getBoundingClientRect(); pl.style.transition = 'stroke-dashoffset 1.4s ease .3s'; setTimeout(() => pl.style.strokeDashoffset = 0, 60); }
  });

  // Tables: search, chips, sort, CSV export
  $$('table.dx-tbl').forEach(t => {
    const tb = $('tbody', t), rows = () => $$('tr:not(.dx-empty-row)', tb), id = '#' + t.id;
    const search = $(`[data-filter="${id}"]`), chips = $$(`[data-chips="${id}"] .dx-chip`);
    let chip = 'all';
    const apply = () => {
      const q = (search?.value || '').toLowerCase().trim(); let n = 0;
      rows().forEach(r => { const ok = r.textContent.toLowerCase().includes(q) && (chip === 'all' || r.dataset.status === chip); r.hidden = !ok; if (ok) n++; });
      let e = $('.dx-empty-row', tb); if (!n) { if (!e) { e = tb.insertRow(); e.className = 'dx-empty-row'; e.innerHTML = `<td colspan="${t.rows[0].cells.length}">No matching records</td>`; } } else e?.remove();
    };
    search?.addEventListener('input', apply);
    chips.forEach(c => c.addEventListener('click', () => { chips.forEach(x => x.classList.remove('on')); c.classList.add('on'); chip = c.dataset.chip; apply(); }));
    $$('th[data-sort]', t).forEach(th => th.addEventListener('click', () => {
      const i = th.cellIndex, dir = th.classList.contains('asc') ? -1 : 1; $$('th', t).forEach(x => x.classList.remove('asc', 'desc')); th.classList.add(dir > 0 ? 'asc' : 'desc');
      const val = r => { const s = r.cells[i].textContent.replace(/[₹,]/g, '').trim(), n = parseFloat(s); return isNaN(n) ? s.toLowerCase() : n; };
      rows().sort((a, b) => { const x = val(a), y = val(b); return (x > y ? 1 : x < y ? -1 : 0) * dir; }).forEach((r, k) => { r.classList.remove('dx-row-in'); r.style.animationDelay = k * 25 + 'ms'; void r.offsetWidth; r.classList.add('dx-row-in'); tb.appendChild(r); });
    }));
    $$(`[data-export="${id}"]`).forEach(b => b.addEventListener('click', () => {
      const keep = [...t.rows[0].cells].map(c => !c.hasAttribute('data-noexport')), clean = s => '"' + s.replace(/\s+/g, ' ').trim().replace(/"/g, '""') + '"';
      const csv = [...t.rows].filter(r => !r.hidden && !r.classList.contains('dx-empty-row')).map(r => [...r.cells].filter((c, i) => keep[i]).map(c => clean(c.textContent)).join(',')).join('\n');
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); a.download = (t.dataset.name || 'krishikart') + '.csv'; a.click();
    }));
  });

  // Confirmation modal for destructive forms
  const ov = $('#dxConfirm');
  if (ov) {
    let pending = null; const close = () => { ov.hidden = true; pending = null; };
    document.addEventListener('submit', e => {
      const f = e.target.closest('form[data-confirm-modal]'); if (!f || f.dataset.ok) return; e.preventDefault(); e.stopImmediatePropagation(); pending = f;
      $('h3', ov).textContent = f.dataset.title || 'Are you sure?'; $('p', ov).textContent = f.dataset.msg || 'This action cannot be undone.'; $('.go', ov).textContent = f.dataset.btn || 'Confirm'; ov.hidden = false; $('.go', ov).focus();
    }, true);
    $('.go', ov).onclick = () => { const f = pending; if (f) { f.dataset.ok = 1; close(); f.submit(); } };
    $('.no', ov).onclick = close; ov.addEventListener('click', e => { if (e.target === ov) close(); });
  }

  // Scroll-spy + mobile drawer
  const side = $('#dxSide'), links = $$('.dx-link[href^="#"]');
  const spy = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) links.forEach(l => l.classList.toggle('is-active', l.getAttribute('href') === '#' + e.target.id)); }), { rootMargin: '-35% 0px -55% 0px' });
  $$('[data-spy]').forEach(s => spy.observe(s));
  $('#dxBurger')?.addEventListener('click', () => side.classList.toggle('open'));
  document.addEventListener('click', e => { if (side.classList.contains('open') && !side.contains(e.target) && !e.target.closest('#dxBurger')) side.classList.remove('open'); if (e.target.closest('.dx-link')) side.classList.remove('open'); });

  // Command palette (Ctrl/Cmd + K or "/")
  const pal = $('#dxPalette');
  if (pal) {
    const input = $('input', pal), list = $('ul', pal); let items = [], idx = 0;
    const seen = new Set(); $$('.dx a[href], .main-nav a[href]').forEach(a => { const t = a.textContent.replace(/\s+/g, ' ').replace(/[↗→]/g, '').trim(), h = a.getAttribute('href'); if (t && t.length < 40 && !seen.has(h + t) && !seen.has(h)) { seen.add(h); items.push([t, h]); } });
    const draw = () => { const q = input.value.toLowerCase(), f = items.filter(i => i[0].toLowerCase().includes(q)); idx = Math.min(idx, Math.max(f.length - 1, 0)); list.innerHTML = f.map((i, k) => `<li class="${k === idx ? 'on' : ''}"><a href="${i[1]}">⟶ ${i[0]}</a></li>`).join('') || '<li style="padding:14px;color:var(--dx-muted)">Nothing found</li>'; };
    const open = () => { pal.hidden = false; input.value = ''; idx = 0; draw(); input.focus(); }, shut = () => pal.hidden = true;
    $('#dxCmd')?.addEventListener('click', open); pal.addEventListener('click', e => { if (e.target === pal) shut(); });
    document.addEventListener('keydown', e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); pal.hidden ? open() : shut(); }
      else if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) { e.preventDefault(); open(); }
      else if (e.key === 'Escape') { shut(); ov && (ov.hidden = true); }
      else if (!pal.hidden && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); idx += e.key === 'ArrowDown' ? 1 : -1; idx = Math.max(0, idx); draw(); }
      else if (!pal.hidden && e.key === 'Enter') { const a = $('li.on a', list); a && (location.href = a.href); }
    });
    input.addEventListener('input', () => { idx = 0; draw(); });
  }

  // Live clock
  const clk = $('#dxClock'); if (clk) { const t = () => clk.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); t(); setInterval(t, 30000); }
})();
