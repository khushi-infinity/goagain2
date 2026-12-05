/* ==========================================================================
   SynthForge — lightweight SVG charts (line, bar, histogram, ring, spark)
   ========================================================================== */
'use strict';

SF.charts = {};
const niceMax = (v) => { if (v <= 0) return 1; const p = Math.pow(10, Math.floor(Math.log10(v))); const n = v / p; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p; };
const tipAttr = (h, rows) => `data-ct="${SF.attr(JSON.stringify({ h, rows }))}"`;

/** Monotone cubic interpolation path (no overshoot below the baseline). */
const monotonePath = (pts) => {
  if (pts.length < 2) return pts.length ? `M${pts[0][0]},${pts[0][1]}` : '';
  const n = pts.length, dx = [], dy = [], m = [], t = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0]; dy[i] = pts[i + 1][1] - pts[i][1]; m[i] = dy[i] / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (3 * (dx[i - 1] + dx[i])) / ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += `C${(pts[i][0] + h).toFixed(1)},${(pts[i][1] + h * t[i]).toFixed(1)} ${(pts[i + 1][0] - h).toFixed(1)},${(pts[i + 1][1] - h * t[i + 1]).toFixed(1)} ${pts[i + 1][0].toFixed(1)},${pts[i + 1][1].toFixed(1)}`;
  }
  return d;
};

SF.charts.line = ({ labels, series, height = 250, fmt = SF.compact, area = true, title = 'Line chart' }) => {
  const W = 820, H = height, L = 46, R = 12, T = 12, B = 28;
  const max = niceMax(Math.max(1, ...series.flatMap((s) => s.values)));
  const x = (i) => L + (labels.length <= 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (labels.length - 1));
  const y = (v) => T + (H - T - B) * (1 - v / max);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((k) => max * k);
  const every = Math.ceil(labels.length / 10);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${SF.attr(title)}"><g class="grid">`;
  ticks.forEach((t) => { s += `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" ${t ? 'stroke-dasharray="3 4"' : ''}/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${fmt(t)}</text>`; });
  s += '</g>';
  labels.forEach((lb, i) => { if (i % every === 0 || i === labels.length - 1) s += `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${SF.esc(lb)}</text>`; });
  s += '<defs>' + series.map((se, k) => `<linearGradient id="lg${k}${se.color.replace(/\W/g, '')}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${se.color}" stop-opacity=".22"/><stop offset="1" stop-color="${se.color}" stop-opacity="0"/></linearGradient>`).join('') + '</defs>';
  series.forEach((se, k) => {
    const pts = se.values.map((v, i) => [x(i), y(v)]);
    const d = monotonePath(pts);
    if (area && se.area !== false && pts.length > 1) s += `<path d="${d}L${pts[pts.length - 1][0]},${y(0)}L${pts[0][0]},${y(0)}Z" fill="url(#lg${k}${se.color.replace(/\W/g, '')})"/>`;
    s += `<path d="${d}" fill="none" stroke="${se.color}" stroke-width="2.4" stroke-linecap="round" ${se.dash ? 'stroke-dasharray="6 5"' : ''}/>`;
  });
  const colW = (W - L - R) / Math.max(1, labels.length - 1);
  labels.forEach((lb, i) => {
    s += `<rect x="${x(i) - colW / 2}" y="${T}" width="${colW}" height="${H - T - B}" fill="transparent" class="hov" ${tipAttr(lb, series.map((se) => [se.name, se.color, fmt(se.values[i])]))}><title>${SF.esc(lb)}</title></rect>`;
  });
  return s + '</svg>';
};

SF.charts.bars = ({ labels, series, height = 220, stacked = false, fmt = SF.compact, title = 'Bar chart', rotate = false }) => {
  const W = 820, H = height, L = 46, R = 10, T = 10, B = rotate ? 56 : 28;
  const totals = labels.map((_, i) => (stacked ? series.reduce((a, se) => a + (se.values[i] || 0), 0) : Math.max(...series.map((se) => se.values[i] || 0))));
  const max = niceMax(Math.max(1, ...totals));
  const y = (v) => T + (H - T - B) * (1 - v / max);
  const band = (W - L - R) / Math.max(1, labels.length);
  const bw = Math.min(46, band * 0.62);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${SF.attr(title)}"><g class="grid">`;
  [0, 0.5, 1].forEach((k) => { const t = max * k; s += `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" ${t ? 'stroke-dasharray="3 4"' : ''}/><text x="${L - 8}" y="${y(t) + 4}" text-anchor="end">${fmt(t)}</text>`; });
  s += '</g>';
  labels.forEach((lb, i) => {
    const cx = L + band * i + band / 2;
    if (stacked) {
      let acc = 0;
      series.forEach((se) => { const v = se.values[i] || 0; if (!v) return; const y0 = y(acc), y1 = y(acc + v); s += `<rect x="${cx - bw / 2}" y="${y1}" width="${bw}" height="${Math.max(0, y0 - y1)}" fill="${se.color}" rx="3"/>`; acc += v; });
    } else {
      const w = bw / series.length;
      series.forEach((se, k) => { const v = se.values[i] || 0; s += `<rect x="${cx - bw / 2 + k * w + 1}" y="${y(v)}" width="${Math.max(1, w - 2)}" height="${Math.max(0, y(0) - y(v))}" fill="${se.color}" rx="4"/>`; });
    }
    const lbl = SF.esc(String(lb).length > 16 ? String(lb).slice(0, 15) + '…' : lb);
    s += rotate ? `<text x="${cx}" y="${H - B + 14}" text-anchor="end" transform="rotate(-28 ${cx} ${H - B + 14})">${lbl}</text>` : `<text x="${cx}" y="${H - 8}" text-anchor="middle">${lbl}</text>`;
    s += `<rect x="${cx - band / 2}" y="${T}" width="${band}" height="${H - T - B}" fill="transparent" class="hov" ${tipAttr(lb, series.map((se) => [se.name, se.color, fmt(se.values[i] || 0)]))}><title>${SF.esc(lb)}</title></rect>`;
  });
  return s + '</svg>';
};

/** Horizontal bar list in HTML (better for long category names). */
SF.charts.hbars = (items, { fmt = SF.fmt, color = 'var(--accent)', max } = {}) => {
  if (!items.length) return '<div class="muted small">No data.</div>';
  const mx = max || Math.max(1, ...items.map((x) => x.total ?? x.value));
  return items.map((it) => {
    const segs = it.segments ? it.segments.map((sg) => `<i style="width:${(sg.value / mx) * 100}%;background:${sg.color}" title="${SF.attr(sg.name + ': ' + fmt(sg.value))}"></i>`).join('') : `<i style="width:${(it.value / mx) * 100}%;background:${it.color || color}"></i>`;
    return `<div class="hbar"><div class="hb-l" title="${SF.attr(it.label)}">${it.mono ? `<span class="mono">${SF.esc(it.label)}</span>` : SF.esc(it.label)}</div><div class="hb-track">${segs}</div><div class="hb-v">${fmt(it.total ?? it.value)}</div></div>`;
  }).join('');
};

SF.charts.ring = (pct, { size = 92, color = 'var(--ink)', track = 'rgba(0,0,0,.08)', label } = {}) => {
  const r = size / 2 - 8, c = 2 * Math.PI * r, v = SF.clamp(pct, 0, 100);
  return `<div class="ring" style="width:${size}px;height:${size}px"><svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" aria-hidden="true"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${track}" stroke-width="9"/><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="9" stroke-linecap="round" stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/></svg><span class="rv">${label ?? Math.round(v) + '%'}</span></div>`;
};

SF.charts.spark = (values, { height = 110, color = 'var(--coral)', labels } = {}) => {
  const W = 300, H = height, P = 8;
  const max = Math.max(1, ...values) * 1.1;
  const x = (i) => P + (i * (W - 2 * P)) / Math.max(1, values.length - 1);
  const y = (v) => H - 18 - (H - 30) * (v / max);
  const pts = values.map((v, i) => [x(i), y(v)]);
  const d = monotonePath(pts);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" aria-hidden="true"><defs><linearGradient id="spk" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".55"/><stop offset="1" stop-color="${color}" stop-opacity=".05"/></linearGradient></defs>`;
  if (pts.length > 1) s += `<path d="${d}L${pts[pts.length - 1][0]},${H - 18}L${pts[0][0]},${H - 18}Z" fill="url(#spk)"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2"/>`;
  pts.forEach((p, i) => { s += `<circle cx="${p[0]}" cy="${p[1]}" r="2.6" fill="${color}"/>`; if (labels && labels[i]) s += `<text x="${p[0]}" y="${H - 3}" text-anchor="middle" font-size="9">${SF.esc(labels[i])}</text>`; });
  return s + '</svg>';
};

SF.charts.legend = (items) => `<div class="legend">${items.map(([n, c]) => `<span><i class="dotc" style="background:${c}"></i>${SF.esc(n)}</span>`).join('')}</div>`;

/* hover tooltip for any element with data-ct */
SF.initChartTips = () => {
  const tip = document.createElement('div'); tip.className = 'chart-tip'; tip.setAttribute('aria-hidden', 'true'); document.body.appendChild(tip);
  document.addEventListener('mousemove', (e) => {
    const t = e.target.closest && e.target.closest('[data-ct]');
    if (!t) { tip.style.display = 'none'; return; }
    let d; try { d = JSON.parse(t.getAttribute('data-ct')); } catch (err) { return; }
    tip.innerHTML = `<div class="ct-h">${SF.esc(d.h)}</div>` + d.rows.map(([n, c, v]) => `<div class="ct-r"><span><i class="dotc" style="background:${c}"></i> ${SF.esc(n)}</span><b>${SF.esc(v)}</b></div>`).join('');
    tip.style.display = 'block';
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(window.innerWidth - w - 10, e.clientX + 14) + 'px';
    tip.style.top = Math.max(10, e.clientY - h - 12) + 'px';
  });
};
