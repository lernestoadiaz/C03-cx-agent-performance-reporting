// C03-T11 · Fingerprint of the Google Sheet report, for `python -m src.reconcile --sheet <file>.json`.
// Run it in the browser console of a tab that has the report open (signed in as the owner, or the sheet shared
// by link): it reads the tabs as CSV through the sheet's own origin, changes nothing, and copies the JSON.
// Recipe identical to src/reconcile.py: sorted lines of integer measures → SHA-256; ratios checked against
// sum/sum of the same row within their display rounding (the CSV export gives formatted values).
(async () => {
  const ID = location.pathname.split('/')[3];
  const M = ['logged_sec', 'productive_sec', 'calls_handled', 'call_handle_sec', 'tickets_touched', 'ticket_replies',
    'tickets_solved', 'contacts', 'interactions', 'csat_responses', 'csat_satisfied', 'qa_evaluations', 'qa_score_sum',
    'qa_critical_fails'];
  const parse = (txt) => {
    const rows = []; let row = [], f = '', q = false;
    for (let i = 0; i < txt.length; i++) {
      const c = txt[i];
      if (q) { if (c === '"') { if (txt[i + 1] === '"') { f += '"'; i++; } else q = false; } else f += c; }
      else if (c === '"') q = true;
      else if (c === ',') { row.push(f); f = ''; }
      else if (c === '\n') { row.push(f); rows.push(row); row = []; f = ''; }
      else if (c !== '\r') f += c;
    }
    row.push(f); rows.push(row); return rows;
  };
  const tab = async (t) => {
    const r = await fetch(`/spreadsheets/d/${ID}/gviz/tq?tqx=out:csv&headers=1&sheet=${t}`);
    if (!r.ok) throw new Error(`${t}: HTTP ${r.status}`);
    const a = parse(await r.text()); const cols = a[0];
    return a.slice(1).filter((x) => x.length > 1).map((x) => {
      const o = {}; cols.forEach((c, i) => { o[c] = x[i] === '' ? null : x[i]; }); return o;
    });
  };
  const sha = async (s) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))]
    .map((x) => x.toString(16).padStart(2, '0')).join('');
  const n = (v) => (v === null ? 0 : Number(String(v).replace(/,/g, '')));
  const num = (v) => {
    if (v === null) return null; const s = String(v).replace(/,/g, '');
    if (s.endsWith('%')) return Number(s.slice(0, -1)) / 100;
    if (/^\d+:\d\d$/.test(s)) { const [a, b] = s.split(':'); return +a * 60 + +b; }
    return Number(s);
  };
  const dec = (v) => { const s = String(v).replace('%', ''); const i = s.indexOf('.'); return i < 0 ? 0 : s.length - i - 1; };
  const R = {
    cph: (r) => (r.productive_sec > 0 ? r.contacts / (r.productive_sec / 3600) : null),
    aht_sec: (r) => (r.calls_handled > 0 ? r.call_handle_sec / r.calls_handled : null),
    csat_pct: (r) => (r.csat_responses > 0 ? r.csat_satisfied / r.csat_responses : null),
    qa_score: (r) => (r.qa_evaluations > 0 ? r.qa_score_sum / r.qa_evaluations : null),
  };
  const ratioCheck = (rows) => {
    const res = {}; for (const k in R) res[k] = { checked: 0, maxExcess: 0, nullMismatch: 0 };
    for (const r of rows) {
      const rr = {}; M.forEach((m) => { rr[m] = n(r[m]); });
      for (const k in R) {
        const e = R[k](rr), g = num(r[k]);
        if (e === null || g === null) { if ((e === null) !== (g === null)) res[k].nullMismatch++; continue; }
        const tol = 0.5 * 10 ** -dec(r[k]) / (String(r[k]).endsWith('%') ? 100 : 1) + 1e-9;
        const ex = Math.abs(g - e) - tol; res[k].checked++;
        if (ex > res[k].maxExcess) { res[k].maxExcess = ex; res[k].worst = [r.employee_id || r.team, r.date || r.week_start, r[k], e]; }
      }
    }
    return res;
  };
  const out = {};
  const manifest = await tab('manifest');
  out.run_id = manifest.find((r) => r.key === 'run_id').value;
  for (const t of ['data_agent_day', 'scorecard']) {
    const rows = await tab(t);
    const sums = {}; M.forEach((m) => { sums[m] = rows.reduce((a, r) => a + n(r[m]), 0); });
    out[t] = {
      rows: rows.length,
      distinct: new Set(rows.map((r) => `${r.employee_id}|${r.date}`)).size,
      sums,
      hash: await sha(rows.map((r) => [r.date, r.employee_id, r.team, r.skill, ...M.map((m) => n(r[m]))].join(',')).sort().join('\n')),
    };
    if (t === 'scorecard') out[t].ratios = ratioCheck(rows);
  }
  {
    const rows = await tab('scorecard_week'); const levels = {};
    rows.forEach((r) => { levels[r.level] = (levels[r.level] || 0) + 1; });
    out.scorecard_week = {
      rows: rows.length, levels, ratios: ratioCheck(rows),
      hash: await sha(rows.map((r) => [r.level, r.week_start, r.level === 'team' ? r.team : r.employee_id, ...M.map((m) => n(r[m]))].join(',')).sort().join('\n')),
    };
  }
  {
    const rows = await tab('data_quality');
    out.data_quality = {
      rows: rows.length,
      hash: await sha(rows.map((r) => [r.source, r.check_name, r.date ?? '', r.value === null ? '' : Number(r.value), r.detail ?? ''].join('\t')).sort().join('\n')),
    };
  }
  out.taken_at = new Date().toISOString();
  if (typeof copy === 'function') copy(JSON.stringify(out, null, 2));
  return out;
})();
