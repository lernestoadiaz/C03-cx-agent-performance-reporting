/**
 * C03 · CX agent performance report — pure logic (no Google services).
 *
 * Everything that decides a number lives here so it can be tested in Node (tests/apps_script/):
 * manifest validation, target rules and precedence, traffic lights, sum / sum aggregation,
 * scorecards and streaks. Sheets.gs / Main.gs only read and write cells.
 * Rules: reports/report_design.md §2–§3; KPI definitions: reports/kpi_catalog.md.
 * Dates travel as ISO strings (yyyy-mm-dd), which compare correctly as text.
 */

const CX_VERSION = '0.1.0';
const CX_FAR_FUTURE = '9999-12-31';
const CX_NEAR = 0.05; // "Near" band: within 5 % of the target

const CX_MEASURES = [
  'logged_sec', 'productive_sec', 'calls_handled', 'call_handle_sec', 'tickets_touched',
  'ticket_replies', 'tickets_solved', 'contacts', 'interactions', 'csat_responses',
  'csat_satisfied', 'qa_evaluations', 'qa_score_sum', 'qa_critical_fails',
];

const CX_AGENT_DAY_COLUMNS = [
  'date', 'employee_id', 'agent_name', 'site', 'team', 'supervisor', 'skill', 'tenure_days',
  'week_start', 'month',
].concat(CX_MEASURES);

const CX_DATE_COLUMNS = ['date', 'week_start', 'last_active_date'];

/** KPIs that carry a target. `label` is the name used in the targets tab. */
const CX_KPIS = [
  { key: 'cph', label: 'CPH', num: 'contacts', den: 'productive_sec', scale: 3600, better: 'higher' },
  { key: 'aht_sec', label: 'AHT', num: 'call_handle_sec', den: 'calls_handled', scale: 1, better: 'lower' },
  { key: 'csat_pct', label: 'CSAT %', num: 'csat_satisfied', den: 'csat_responses', scale: 1, better: 'higher' },
  { key: 'qa_score', label: 'QA score', num: 'qa_score_sum', den: 'qa_evaluations', scale: 1, better: 'higher' },
];

const CX_LEVELS = ['agent', 'team', 'skill', 'general'];
const CX_SKILLS = ['voice', 'digital', 'blended'];

const CX_STATUS = {
  ON: 'On target', NEAR: 'Near', OFF: 'Off target', NO_DATA: 'No data', NO_TARGET: 'No target',
};

// ---------- KPI and status ----------

/** SUM(numerator) / SUM(denominator) over any object holding the base measures; null if denominator is 0. */
function cxKpiValue(kpi, m) {
  const den = Number(m[kpi.den]);
  if (!den) return null;
  return kpi.scale * Number(m[kpi.num]) / den;
}

/** Traffic light (report_design.md §3). */
function cxStatus(kpi, value, target) {
  if (value === null || value === undefined) return CX_STATUS.NO_DATA;
  if (target === null || target === undefined) return CX_STATUS.NO_TARGET;
  const eps = 1e-9;
  if (kpi.better === 'higher') {
    if (value >= target - eps) return CX_STATUS.ON;
    if (value >= target * (1 - CX_NEAR) - eps) return CX_STATUS.NEAR;
    return CX_STATUS.OFF;
  }
  if (value <= target + eps) return CX_STATUS.ON;
  if (value <= target * (1 + CX_NEAR) + eps) return CX_STATUS.NEAR;
  return CX_STATUS.OFF;
}

// ---------- Published table: parsing and validation ----------

/** 2-D array (header + rows, as strings) → array of row objects with numbers converted. Throws on a wrong shape. */
function cxParseAgentDay(table) {
  if (!table || table.length < 2) throw new Error('agent_day.csv is empty');
  const header = table[0].map(String);
  if (header.join('|') !== CX_AGENT_DAY_COLUMNS.join('|')) {
    throw new Error('agent_day.csv columns differ from the expected ' + CX_AGENT_DAY_COLUMNS.length +
      ': found [' + header.join(', ') + ']');
  }
  const numeric = {};
  CX_MEASURES.concat(['tenure_days']).forEach(function (c) { numeric[c] = true; });
  const rows = [];
  for (let i = 1; i < table.length; i++) {
    const r = table[i];
    if (r.length === 1 && r[0] === '') continue; // trailing blank line
    if (r.length !== header.length) throw new Error('agent_day.csv row ' + (i + 1) + ' has ' + r.length + ' fields');
    const o = {};
    for (let c = 0; c < header.length; c++) {
      const name = header[c];
      if (numeric[name]) {
        const n = Number(r[c]);
        if (r[c] === '' || !isFinite(n)) throw new Error('agent_day.csv row ' + (i + 1) + ': "' + name + '" is not a number');
        o[name] = n;
      } else {
        o[name] = String(r[c]);
      }
    }
    rows.push(o);
  }
  return rows;
}

/** Sums of every base measure, overall and per team. */
function cxMeasureSums(rows) {
  const total = {};
  const byTeam = {};
  CX_MEASURES.forEach(function (m) { total[m] = 0; });
  rows.forEach(function (r) {
    if (!byTeam[r.team]) {
      byTeam[r.team] = {};
      CX_MEASURES.forEach(function (m) { byTeam[r.team][m] = 0; });
    }
    CX_MEASURES.forEach(function (m) { total[m] += r[m]; byTeam[r.team][m] += r[m]; });
  });
  return { total: total, byTeam: byTeam };
}

/** Returns a list of problems (empty = valid). `checksums` = {agent_day, data_quality} hex SHA-256 of the files read. */
function cxValidateAgainstManifest(rows, manifest, checksums) {
  const problems = [];
  const files = manifest.files || {};
  const ad = files['agent_day.csv'] || {};
  const dq = files['data_quality.csv'] || {};
  if (ad.rows !== rows.length) problems.push('agent_day rows: file ' + rows.length + ' vs manifest ' + ad.rows);
  if (checksums) {
    if (checksums.agent_day !== ad.sha256) problems.push('agent_day.csv checksum differs from the manifest (file edited or from another run?)');
    if (checksums.data_quality !== dq.sha256) problems.push('data_quality.csv checksum differs from the manifest');
  }
  const sums = cxMeasureSums(rows);
  const expected = manifest.measure_sums || {};
  CX_MEASURES.forEach(function (m) {
    if (sums.total[m] !== expected[m]) problems.push('sum of ' + m + ': file ' + sums.total[m] + ' vs manifest ' + expected[m]);
  });
  const expectedTeams = manifest.measure_sums_by_team || {};
  const teams = Object.keys(sums.byTeam).sort();
  if (teams.join('|') !== Object.keys(expectedTeams).sort().join('|')) {
    problems.push('teams in the file [' + teams.join(', ') + '] differ from the manifest');
  } else {
    teams.forEach(function (t) {
      CX_MEASURES.forEach(function (m) {
        if (sums.byTeam[t][m] !== expectedTeams[t][m]) problems.push(t + ' · sum of ' + m + ': file ' + sums.byTeam[t][m] + ' vs manifest ' + expectedTeams[t][m]);
      });
    });
  }
  const keys = {};
  rows.forEach(function (r) {
    const k = r.employee_id + '|' + r.date;
    if (keys[k]) { if (keys[k] === 1) problems.push('duplicate agent-day ' + k); keys[k] = 2; } else keys[k] = 1;
    if (r.date < manifest.start || r.date > manifest.end) problems.push('date outside the manifest period: ' + r.date);
  });
  return problems.slice(0, 20);
}

// ---------- Targets ----------

/**
 * Parses the targets tab (rows after the header; dates already ISO strings or '').
 * Returns {rules, errors}. Any error rejects the whole refresh (report_design.md §3).
 */
function cxParseTargets(rows) {
  const errors = [];
  const rules = [];
  const byLabel = {};
  CX_KPIS.forEach(function (k) { byLabel[k.label] = k; });
  rows.forEach(function (r, i) {
    const line = i + 2; // sheet row
    if (r.every(function (v) { return v === '' || v === null || v === undefined; })) return;
    const level = String(r[0]).trim();
    const key = String(r[1]).trim();
    const kpi = byLabel[String(r[2]).trim()];
    const target = r[3];
    const from = String(r[4] || '').trim();
    const to = String(r[5] || '').trim() || CX_FAR_FUTURE;
    const bad = function (msg) { errors.push('targets row ' + line + ': ' + msg); };
    if (CX_LEVELS.indexOf(level) < 0) return bad('level "' + level + '" must be one of ' + CX_LEVELS.join(', '));
    if (!kpi) return bad('kpi "' + r[2] + '" must be one of ' + CX_KPIS.map(function (k) { return k.label; }).join(', '));
    if (level === 'general' && key !== '') return bad('a general rule must have an empty key');
    if (level !== 'general' && key === '') return bad('a ' + level + ' rule needs a key');
    if (level === 'skill' && CX_SKILLS.indexOf(key) < 0) return bad('skill key "' + key + '" must be voice, digital or blended');
    if (target === '' || target === null || typeof target !== 'number' || !isFinite(target) || target < 0) return bad('target must be a number ≥ 0');
    if (kpi.key === 'csat_pct' && target > 1) return bad('CSAT % target must be a fraction between 0 and 1 (e.g. 85%)');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(from)) return bad('valid_from must be a date');
    if (to !== CX_FAR_FUTURE && !/^\d{4}-\d{2}-\d{2}$/.test(to)) return bad('valid_to must be a date or empty');
    if (to < from) return bad('valid_to is before valid_from');
    rules.push({ level: level, key: key, kpi: kpi.key, target: target, from: from, to: to, line: line });
  });
  // Overlaps within the same level + key + kpi
  const groups = {};
  rules.forEach(function (r) {
    const g = r.level + '|' + r.key + '|' + r.kpi;
    (groups[g] = groups[g] || []).push(r);
  });
  Object.keys(groups).forEach(function (g) {
    const list = groups[g].slice().sort(function (a, b) { return a.from < b.from ? -1 : a.from > b.from ? 1 : 0; });
    for (let i = 1; i < list.length; i++) {
      if (list[i].from <= list[i - 1].to) {
        errors.push('targets rows ' + list[i - 1].line + ' and ' + list[i].line + ' overlap (' + g + ')');
      }
    }
  });
  return { rules: rules, errors: errors };
}

function cxTargetIndex(rules) {
  const idx = {};
  rules.forEach(function (r) {
    const k = r.level + '|' + r.key + '|' + r.kpi;
    (idx[k] = idx[k] || []).push(r);
  });
  return idx;
}

/**
 * Target in force: agent → team → skill → general, each valid on `date`.
 * Team rows (no employee) use team → general. Returns {target, level} or {target: null, level: ''}.
 */
function cxResolveTarget(index, kpiKey, date, ctx, isTeamRow) {
  const chain = isTeamRow
    ? [['team', ctx.team], ['general', '']]
    : [['agent', ctx.employee_id], ['team', ctx.team], ['skill', ctx.skill], ['general', '']];
  for (let i = 0; i < chain.length; i++) {
    const list = index[chain[i][0] + '|' + chain[i][1] + '|' + kpiKey];
    if (!list) continue;
    for (let j = 0; j < list.length; j++) {
      if (list[j].from <= date && date <= list[j].to) return { target: list[j].target, level: chain[i][0] };
    }
  }
  return { target: null, level: '' };
}

// ---------- Scorecards ----------

function cxKpiColumns(kpi, withStreak) {
  const cols = [kpi.key, kpi.key + '_target', kpi.key + '_status'];
  if (withStreak) cols.push(kpi.key + '_weeks_off', kpi.key + '_weeks_on');
  return cols;
}

/** Agent-day scorecard: the published row plus value, target and status per KPI. */
function cxBuildScorecard(rows, index) {
  return rows.map(function (r) {
    const o = Object.assign({}, r);
    CX_KPIS.forEach(function (k) {
      const v = cxKpiValue(k, r);
      const t = cxResolveTarget(index, k.key, r.date, r, false).target;
      o[k.key] = v; o[k.key + '_target'] = t; o[k.key + '_status'] = cxStatus(k, v, t);
    });
    return o;
  });
}

function cxScorecardColumns() {
  let cols = CX_AGENT_DAY_COLUMNS.slice();
  CX_KPIS.forEach(function (k) { cols = cols.concat(cxKpiColumns(k, false)); });
  return cols;
}

/**
 * Sums the agent-day rows by (employee | team) × period field ('week_start' or 'month').
 * level 'agent': attributes (team, skill…) come from the last active day; level 'team': by the row's team.
 * The period target is the one in force on the last active day (report_design.md §3).
 */
function cxAggregate(rows, level, periodField, index) {
  const groups = {};
  const order = [];
  rows.forEach(function (r) {
    const entity = level === 'agent' ? r.employee_id : r.team;
    const g = entity + '|' + r[periodField];
    let o = groups[g];
    if (!o) {
      o = groups[g] = { level: level, entity: entity, last: null, agentSet: {} };
      o[periodField] = r[periodField];
      CX_MEASURES.forEach(function (m) { o[m] = 0; });
      order.push(g);
    }
    CX_MEASURES.forEach(function (m) { o[m] += r[m]; });
    o.agentSet[r.employee_id] = true;
    if (o.last === null || r.date >= o.last.date) o.last = r;
  });
  return order.map(function (g) {
    const o = groups[g];
    const l = o.last;
    o.last_active_date = l.date;
    o.team = l.team;
    if (level === 'agent') {
      o.employee_id = l.employee_id; o.agent_name = l.agent_name; o.site = l.site;
      o.supervisor = l.supervisor; o.skill = l.skill;
    } else {
      o.employee_id = ''; o.agent_name = ''; o.site = ''; o.supervisor = ''; o.skill = '';
    }
    o.agents = Object.keys(o.agentSet).length;
    delete o.agentSet; delete o.last;
    CX_KPIS.forEach(function (k) {
      const v = cxKpiValue(k, o);
      const t = cxResolveTarget(index, k.key, o.last_active_date, o, level === 'team').target;
      o[k.key] = v; o[k.key + '_target'] = t; o[k.key + '_status'] = cxStatus(k, v, t);
    });
    return o;
  });
}

/**
 * Streaks of consecutive weeks on / off target per KPI. Only weeks with data and a target count:
 * a week with "No data" or "No target" neither extends nor breaks a streak (its cells stay empty);
 * "Near" breaks both. Mutates and returns the weekly rows.
 */
function cxAddStreaks(weekRows) {
  const byEntity = {};
  weekRows.forEach(function (r) {
    const e = r.level + '|' + r.entity;
    (byEntity[e] = byEntity[e] || []).push(r);
  });
  Object.keys(byEntity).forEach(function (e) {
    const list = byEntity[e].sort(function (a, b) { return a.week_start < b.week_start ? -1 : a.week_start > b.week_start ? 1 : 0; });
    CX_KPIS.forEach(function (k) {
      let off = 0;
      let on = 0;
      list.forEach(function (r) {
        const s = r[k.key + '_status'];
        if (s === CX_STATUS.NO_DATA || s === CX_STATUS.NO_TARGET) {
          r[k.key + '_weeks_off'] = ''; r[k.key + '_weeks_on'] = '';
          return;
        }
        if (s === CX_STATUS.OFF) { off += 1; on = 0; }
        else if (s === CX_STATUS.ON) { on += 1; off = 0; }
        else { off = 0; on = 0; }
        r[k.key + '_weeks_off'] = off; r[k.key + '_weeks_on'] = on;
      });
    });
  });
  return weekRows;
}

/** Agent-week and team-week rows with period targets, statuses and streaks (the `scorecard_week` tab). */
function cxBuildWeekly(rows, index) {
  const agent = cxAggregate(rows, 'agent', 'week_start', index);
  const team = cxAggregate(rows, 'team', 'week_start', index);
  return cxAddStreaks(agent.concat(team));
}

function cxWeeklyColumns() {
  let cols = ['level', 'week_start', 'employee_id', 'agent_name', 'site', 'team', 'supervisor', 'skill', 'agents', 'last_active_date']
    .concat(CX_MEASURES);
  CX_KPIS.forEach(function (k) { cols = cols.concat(cxKpiColumns(k, true)); });
  return cols;
}

// ---------- Matrices for Sheets ----------

/** ISO date → Google Sheets serial number (days since 1899-12-30); no time-zone involved. */
function cxIsoToSerial(iso) {
  const p = iso.split('-');
  return Date.UTC(Number(p[0]), Number(p[1]) - 1, Number(p[2])) / 86400000 + 25569;
}

function cxSerialToIso(serial) {
  const d = new Date(Math.round((serial - 25569) * 86400000));
  return d.toISOString().slice(0, 10);
}

/** Objects → 2-D array (header first); dates become serials, null → ''. */
function cxToMatrix(columns, objs) {
  const out = [columns.slice()];
  objs.forEach(function (o) {
    out.push(columns.map(function (c) {
      const v = o[c];
      if (v === null || v === undefined) return '';
      if (CX_DATE_COLUMNS.indexOf(c) >= 0 && v !== '') return cxIsoToSerial(v);
      return v;
    }));
  });
  return out;
}

/** Status with an icon for the human tabs (daily, period). */
function cxStatusLabel(status) {
  const icon = {}; icon[CX_STATUS.ON] = '🟢'; icon[CX_STATUS.NEAR] = '🟡'; icon[CX_STATUS.OFF] = '🔴';
  icon[CX_STATUS.NO_DATA] = '⚪'; icon[CX_STATUS.NO_TARGET] = '⚪';
  return (icon[status] || '') + ' ' + status;
}

/** Streak text for the period tab, e.g. "Off 3 wk" / "On 2 wk" / "". */
function cxStreakLabel(off, on) {
  if (off !== '' && off > 0) return 'Off ' + off + ' wk';
  if (on !== '' && on > 0) return 'On ' + on + ' wk';
  return '';
}

/** Distinct sorted values of a field. */
function cxDistinct(rows, field) {
  const seen = {};
  rows.forEach(function (r) { seen[r[field]] = true; });
  return Object.keys(seen).sort();
}
