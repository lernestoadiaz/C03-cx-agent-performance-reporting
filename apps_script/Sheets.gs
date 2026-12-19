/**
 * C03 · Sheets layer: tabs, reading and writing cells, filters and formatting.
 * No business rules here (see Logic.gs). Layout: reports/report_design.md §2.
 */

const CX_TAB = {
  HOW: 'How to use', TARGETS: 'targets', DAILY: 'daily', PERIOD: 'period',
  SCORECARD: 'scorecard', WEEK: 'scorecard_week', DATA: 'data_agent_day',
  DQ: 'data_quality', MANIFEST: 'manifest', LOG: 'load_log',
};
const CX_TAB_ORDER = [CX_TAB.HOW, CX_TAB.TARGETS, CX_TAB.DAILY, CX_TAB.PERIOD, CX_TAB.SCORECARD,
  CX_TAB.WEEK, CX_TAB.DATA, CX_TAB.DQ, CX_TAB.MANIFEST, CX_TAB.LOG];

const CX_TEXT_COLUMNS = ['month', 'employee_id', 'agent_name', 'site', 'team', 'supervisor', 'skill', 'level',
  'cph_status', 'aht_sec_status', 'csat_pct_status', 'qa_score_status'];
const CX_FORMATS = {
  cph: '0.00', cph_target: '0.00', aht_sec: '0.0', aht_sec_target: '0', csat_pct: '0.0%', csat_pct_target: '0%',
  qa_score: '0.0', qa_score_target: '0',
};
const CX_DAILY = { headerRow: 7, firstRow: 8 };
const CX_PERIOD = { headerRow: 8, firstRow: 9 };
const CX_COLORS = { ON: '#c6efce', NEAR: '#ffeb9c', OFF: '#ffc7ce', NONE: '#e7e6e6' };

// ---------- Tabs ----------

function cxEnsureTabs_(ss) {
  CX_TAB_ORDER.forEach(function (name, i) {
    let sh = ss.getSheetByName(name);
    if (!sh) {
      sh = ss.insertSheet(name, i);
    }
  });
  const stray = ss.getSheetByName('Sheet1') || ss.getSheetByName('Hoja 1');
  if (stray && ss.getSheets().length > 1 && stray.getLastRow() === 0) ss.deleteSheet(stray);
  CX_TAB_ORDER.forEach(function (name, i) {
    const sh = ss.getSheetByName(name);
    ss.setActiveSheet(sh);
    ss.moveActiveSheet(i + 1);
  });
  ss.setActiveSheet(ss.getSheetByName(CX_TAB.HOW));
}

function cxEnsureSize_(sh, rows, cols) {
  if (sh.getMaxRows() < rows) sh.insertRowsAfter(sh.getMaxRows(), rows - sh.getMaxRows());
  if (sh.getMaxColumns() < cols) sh.insertColumnsAfter(sh.getMaxColumns(), cols - sh.getMaxColumns());
}

/** Writes header + rows in a single setValues. Text columns keep their text (no auto-conversion to dates). */
function cxWriteTable_(sh, matrix, textColumns, extraFormats) {
  const n = matrix.length;
  const cols = matrix[0].length;
  cxEnsureSize_(sh, n, cols);
  sh.clearContents();
  const header = matrix[0];
  header.forEach(function (name, c) {
    const rng = sh.getRange(2, c + 1, Math.max(n - 1, 1), 1);
    if (textColumns.indexOf(name) >= 0) rng.setNumberFormat('@');
  });
  sh.getRange(1, 1, n, cols).setValues(matrix);
  header.forEach(function (name, c) {
    const rng = sh.getRange(2, c + 1, Math.max(n - 1, 1), 1);
    if (CX_DATE_COLUMNS.indexOf(name) >= 0) rng.setNumberFormat('yyyy-mm-dd');
    else if (extraFormats && extraFormats[name]) rng.setNumberFormat(extraFormats[name]);
  });
  sh.getRange(1, 1, 1, cols).setFontWeight('bold').setBackground('#f1f3f4');
  sh.setFrozenRows(1);
}

// ---------- Reading ----------

function cxCellIso_(v, tz) {
  if (v instanceof Date) return Utilities.formatDate(v, tz, 'yyyy-MM-dd');
  return v === null || v === undefined ? '' : String(v).trim();
}

/** Reads a generated tab into row objects (dates → ISO). */
function cxReadObjects_(sh) {
  const tz = sh.getParent().getSpreadsheetTimeZone();
  const last = sh.getLastRow();
  if (last < 2) return [];
  const values = sh.getRange(1, 1, last, sh.getLastColumn()).getValues();
  const header = values[0];
  const out = [];
  for (let i = 1; i < values.length; i++) {
    const o = {};
    for (let c = 0; c < header.length; c++) {
      o[header[c]] = CX_DATE_COLUMNS.indexOf(header[c]) >= 0 ? cxCellIso_(values[i][c], tz) : values[i][c];
    }
    out.push(o);
  }
  return out;
}

/**
 * Reads only the block of rows that match `pred` (evaluated on the named columns). Cheap for filter edits:
 * two small column reads, then one read of the rows from the first to the last match (data is ordered by date).
 */
function cxReadWhere_(sh, names, pred) {
  const tz = sh.getParent().getSpreadsheetTimeZone();
  const last = sh.getLastRow();
  if (last < 2) return [];
  const width = sh.getLastColumn();
  const header = sh.getRange(1, 1, 1, width).getValues()[0];
  const cols = names.map(function (n) { return sh.getRange(2, header.indexOf(n) + 1, last - 1, 1).getValues(); });
  let lo = -1;
  let hi = -1;
  for (let i = 0; i < last - 1; i++) {
    const o = {};
    names.forEach(function (n, j) { o[n] = cxCellIso_(cols[j][i][0], tz); });
    if (pred(o)) { if (lo < 0) lo = i; hi = i; }
  }
  if (lo < 0) return [];
  const values = sh.getRange(lo + 2, 1, hi - lo + 1, width).getValues();
  return values.map(function (row) {
    const o = {};
    for (let c = 0; c < width; c++) o[header[c]] = CX_DATE_COLUMNS.indexOf(header[c]) >= 0 ? cxCellIso_(row[c], tz) : row[c];
    return o;
  });
}

function cxReadTargets_(ss) {
  const sh = ss.getSheetByName(CX_TAB.TARGETS);
  const tz = ss.getSpreadsheetTimeZone();
  const last = sh.getLastRow();
  if (last < 2) return cxParseTargets([]);
  const values = sh.getRange(2, 1, last - 1, 8).getValues();
  return cxParseTargets(values.map(function (r) {
    return [r[0], r[1], r[2], r[3], cxCellIso_(r[4], tz), cxCellIso_(r[5], tz), r[6], r[7]];
  }));
}

/** Distinct sorted values of one column of a generated tab. */
function cxColumnValues_(sh, name) {
  const last = sh.getLastRow();
  if (last < 2) return [];
  const header = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0];
  const c = header.indexOf(name);
  if (c < 0) return [];
  const tz = sh.getParent().getSpreadsheetTimeZone();
  const seen = {};
  sh.getRange(2, c + 1, last - 1, 1).getValues().forEach(function (r) { seen[cxCellIso_(r[0], tz)] = true; });
  return Object.keys(seen).sort();
}

// ---------- Targets tab ----------

const CX_TARGET_HEADER = ['level', 'key', 'kpi', 'target', 'valid_from', 'valid_to', 'set_by', 'note'];

function cxSeedTargets_() {
  const d = function (iso) { return cxIsoToSerial(iso); };
  const open = '';
  const seed = 'seed (C03-T09)';
  return [
    ['skill', 'voice', 'CPH', 5.5, d('2026-06-29'), open, seed, 'Voice agents handle ~5.8 contacts per productive hour'],
    ['skill', 'digital', 'CPH', 7.5, d('2026-06-29'), open, seed, 'Digital agents handle ~8 contacts per productive hour'],
    ['skill', 'blended', 'CPH', 6.5, d('2026-06-29'), open, seed, ''],
    ['general', '', 'CPH', 6.5, d('2026-06-29'), open, seed, 'Used by team rows (no skill)'],
    ['general', '', 'AHT', 480, d('2026-06-29'), open, seed, 'Seconds, lower is better'],
    ['general', '', 'CSAT %', 0.85, d('2026-06-29'), open, seed, ''],
    ['general', '', 'QA score', 80, d('2026-06-29'), open, seed, ''],
    ['team', 'Aurora', 'AHT', 450, d('2026-06-29'), d('2026-08-02'), seed, 'Demo of a team rule that changes mid-period'],
    ['team', 'Aurora', 'AHT', 470, d('2026-08-03'), open, seed, 'Demo: the target moved on 2026-08-03'],
    ['agent', 'E1001', 'CPH', 5.0, d('2026-08-10'), open, seed, 'Demo of an agent rule that starts mid-period (agent rule beats skill rule)'],
  ];
}

function cxSetupTargets_(ss) {
  const sh = ss.getSheetByName(CX_TAB.TARGETS);
  if (sh.getLastRow() < 2) {
    const rows = cxSeedTargets_();
    cxEnsureSize_(sh, 500, 8);
    sh.getRange(1, 1, 1, 8).setValues([CX_TARGET_HEADER]).setFontWeight('bold').setBackground('#f1f3f4');
    sh.getRange(2, 1, rows.length, 8).setValues(rows);
    sh.setFrozenRows(1);
  }
  const n = Math.max(sh.getMaxRows() - 1, 1);
  sh.getRange(2, 2, n, 1).setNumberFormat('@');
  sh.getRange(2, 5, n, 2).setNumberFormat('yyyy-mm-dd');
  sh.getRange(2, 1, n, 1).setDataValidation(SpreadsheetApp.newDataValidation()
    .requireValueInList(CX_LEVELS, true).setAllowInvalid(false).build());
  sh.getRange(2, 3, n, 1).setDataValidation(SpreadsheetApp.newDataValidation()
    .requireValueInList(CX_KPIS.map(function (k) { return k.label; }), true).setAllowInvalid(false).build());
  sh.getRange(2, 4, n, 1).setDataValidation(SpreadsheetApp.newDataValidation()
    .requireNumberGreaterThanOrEqualTo(0).setAllowInvalid(false)
    .setHelpText('A number ≥ 0. CSAT % as a percentage (e.g. 85%).').build());
  sh.getRange(2, 5, n, 2).setDataValidation(SpreadsheetApp.newDataValidation()
    .requireDate().setAllowInvalid(false).setHelpText('A date. valid_to empty = open.').build());
  cxFormatTargetColumn_(sh);
}

/** Number format of the target cell depends on the KPI of its row (CSAT % shows as a percentage). */
function cxFormatTargetColumn_(sh) {
  const last = sh.getLastRow();
  if (last < 2) return;
  const kpis = sh.getRange(2, 3, last - 1, 1).getValues();
  const formats = kpis.map(function (r) { return [r[0] === 'CSAT %' ? '0%' : '0.0##']; });
  sh.getRange(2, 4, last - 1, 1).setNumberFormats(formats);
}

// ---------- Static and log tabs ----------

function cxSetupHowTo_(ss) {
  const sh = ss.getSheetByName(CX_TAB.HOW);
  const lines = [
    ['CX agent performance report'],
    ['Synthetic data. Every KPI is SUM(numerator) / SUM(denominator): ratios are never averaged.'],
    [''],
    ['Tab', 'What it is'],
    ['targets', 'Editable. One rule per row: level (agent, team, skill, general), key, KPI, target, valid_from, valid_to. The first valid rule wins: agent → team → skill → general. Overlapping rules in the same level and key are rejected at refresh.'],
    ['daily', 'One team, one date: pick them in the yellow cells (B3, B4).'],
    ['period', 'Team or agent by ISO week or calendar month: pick the filters in the yellow cells (B3–B6). A week or month uses the target in force on the last day with activity. Weekly rows show how many consecutive weeks a KPI has been on or off target.'],
    ['scorecard', 'Generated. One row per agent and day with the target and status of each KPI (Looker Studio source).'],
    ['scorecard_week', 'Generated. Agent-week and team-week rows with period targets, statuses and streaks (Looker Studio source).'],
    ['data_agent_day, data_quality, manifest', 'Loaded from the published files; protected.'],
    ['load_log', 'One row per refresh with the validation result.'],
    [''],
    ['How to refresh', 'Menu CX Report → Refresh report. It reads agent_day.csv, data_quality.csv and manifest.json from the Drive folder, checks them against the manifest (rows, checksums, every measure sum) and changes nothing if any check fails.'],
    ['Status', '🟢 On target · 🟡 Near (within 5 % of the target) · 🔴 Off target · ⚪ No data (no denominator) or No target (no rule in force).'],
    ['Streaks', 'Only weeks with data and a target count. A week with no data neither extends nor breaks a streak; "Near" breaks it.'],
    ['Version', 'Apps Script ' + CX_VERSION],
  ];
  const width = 2;
  const matrix = lines.map(function (l) { return l.length === 1 ? [l[0], ''] : l; });
  sh.clearContents();
  sh.getRange(1, 1, matrix.length, width).setValues(matrix);
  sh.getRange(1, 1).setFontSize(14).setFontWeight('bold');
  sh.getRange(4, 1, 1, 2).setFontWeight('bold').setBackground('#f1f3f4');
  sh.setColumnWidth(1, 220);
  sh.setColumnWidth(2, 760);
  sh.getRange(1, 1, matrix.length, 2).setWrap(true).setVerticalAlignment('top');
}

function cxFlattenManifest_(manifest) {
  const rows = [];
  const add = function (key, value) {
    const isNum = typeof value === 'number';
    rows.push([key, String(value), isNum ? value : '']);
  };
  ['run_id', 'period', 'start', 'end', 'seed', 'generator_config_hash', 'raw_run_manifest_sha256'].forEach(function (k) { add(k, manifest[k]); });
  Object.keys(manifest.files).forEach(function (f) {
    Object.keys(manifest.files[f]).forEach(function (k) { add('files.' + f + '.' + k, manifest.files[f][k]); });
  });
  Object.keys(manifest.measure_sums).forEach(function (k) { add('measure_sums.' + k, manifest.measure_sums[k]); });
  Object.keys(manifest.measure_sums_by_team).forEach(function (t) {
    Object.keys(manifest.measure_sums_by_team[t]).forEach(function (k) { add('measure_sums_by_team.' + t + '.' + k, manifest.measure_sums_by_team[t][k]); });
  });
  Object.keys(manifest.kpi_totals).forEach(function (k) { add('kpi_totals.' + k, manifest.kpi_totals[k]); });
  return [['key', 'value', 'value_num']].concat(rows);
}

function cxLog_(ss, runId, rows, result, seconds, message) {
  const sh = ss.getSheetByName(CX_TAB.LOG);
  if (sh.getLastRow() === 0) {
    sh.getRange(1, 1, 1, 7).setValues([['timestamp', 'run_id', 'rows', 'result', 'seconds', 'script_version', 'message']])
      .setFontWeight('bold').setBackground('#f1f3f4');
    sh.setFrozenRows(1);
  }
  sh.appendRow([new Date(), runId, rows, result, seconds, CX_VERSION, message]);
  const r = sh.getLastRow();
  sh.getRange(r, 1).setNumberFormat('yyyy-mm-dd hh:mm:ss');
  sh.getRange(r, 2).setNumberFormat('@').setValue(String(runId));
}

// ---------- Filters: daily and period ----------

function cxList_(values) {
  return SpreadsheetApp.newDataValidation().requireValueInList(values, true).setAllowInvalid(false).build();
}

function cxStatusRules_(range) {
  const mk = function (text, color) {
    return SpreadsheetApp.newConditionalFormatRule().whenTextContains(text).setBackground(color).setRanges([range]).build();
  };
  return [mk(CX_STATUS.ON, CX_COLORS.ON), mk(CX_STATUS.NEAR, CX_COLORS.NEAR), mk(CX_STATUS.OFF, CX_COLORS.OFF),
    mk(CX_STATUS.NO_DATA, CX_COLORS.NONE), mk(CX_STATUS.NO_TARGET, CX_COLORS.NONE)];
}

/** `sc`: agent-day scorecard rows already in memory (refresh); omitted on filter edits, which read the tab. */
function cxSetupDaily_(ss, sc) {
  const sh = ss.getSheetByName(CX_TAB.DAILY);
  const teams = cxDistinct(sc, 'team');
  const dates = cxDistinct(sc, 'date').reverse();
  cxEnsureSize_(sh, 400, 16);
  sh.getRange('A1').setValue('Daily scorecard').setFontSize(14).setFontWeight('bold');
  sh.getRange('A3:A4').setValues([['Team'], ['Date']]).setFontWeight('bold');
  sh.getRange('B3:B4').setBackground('#fff2cc').setNumberFormat('@');
  sh.getRange('B3').setDataValidation(cxList_(teams));
  sh.getRange('B4').setDataValidation(cxList_(dates));
  if (teams.indexOf(String(sh.getRange('B3').getValue())) < 0) sh.getRange('B3').setValue(teams[0] || '');
  if (dates.indexOf(cxCellIso_(sh.getRange('B4').getValue(), ss.getSpreadsheetTimeZone())) < 0) sh.getRange('B4').setValue(dates[0] || '');
  const statusCols = [6, 9, 12, 15];
  const rules = [];
  statusCols.forEach(function (c) { cxStatusRules_(sh.getRange(CX_DAILY.firstRow, c, 380, 1)).forEach(function (r) { rules.push(r); }); });
  sh.setConditionalFormatRules(rules);
  cxFormatKpiColumns_(sh, CX_DAILY.firstRow, 4, 380);
  sh.setFrozenRows(CX_DAILY.headerRow);
  cxRebuildDaily_(ss, sc);
}

function cxRebuildDaily_(ss, sc) {
  const sh = ss.getSheetByName(CX_TAB.DAILY);
  const tz = ss.getSpreadsheetTimeZone();
  const team = String(sh.getRange('B3').getValue());
  const date = cxCellIso_(sh.getRange('B4').getValue(), tz);
  const rows = (sc || cxReadWhere_(ss.getSheetByName(CX_TAB.SCORECARD), ['team', 'date'], function (o) { return o.team === team && o.date === date; })).filter(function (r) { return r.team === team && r.date === date; })
    .sort(function (a, b) { return a.agent_name < b.agent_name ? -1 : 1; });
  const header = ['Agent', 'Skill', 'Contacts'];
  CX_KPIS.forEach(function (k) { header.push(k.label, k.label + ' target', k.label + ' status'); });
  const out = rows.map(function (r) {
    const line = [r.agent_name, r.skill, r.contacts];
    CX_KPIS.forEach(function (k) { line.push(r[k.key] === null ? '' : r[k.key], r[k.key + '_target'] === null ? '' : r[k.key + '_target'], cxStatusLabel(r[k.key + '_status'])); });
    return line;
  });
  sh.getRange(CX_DAILY.headerRow, 1, 1, header.length).setValues([header]).setFontWeight('bold').setBackground('#f1f3f4');
  sh.getRange(CX_DAILY.firstRow, 1, 380, header.length).clearContent();
  if (out.length) sh.getRange(CX_DAILY.firstRow, 1, out.length, header.length).setValues(out);
  sh.getRange('A5').setValue(out.length ? out.length + ' agents with activity on ' + date + '.' : 'No activity for this team on this date.');
}

/** Number formats for the KPI blocks (value, target, status) starting at column `col`. */
function cxFormatKpiColumns_(sh, firstRow, col, nRows, step) {
  const width = step || 3;
  CX_KPIS.forEach(function (k, i) {
    const c = col + i * width;
    sh.getRange(firstRow, c, nRows, 1).setNumberFormat(CX_FORMATS[k.key]);
    sh.getRange(firstRow, c + 1, nRows, 1).setNumberFormat(CX_FORMATS[k.key + '_target']);
  });
}

// ---------- Period tab ----------

/** `mem` = {rows (agent-day), weekly}: in-memory data from a refresh; omitted on filter edits. */
function cxPeriodChoices_(ss, type, mem) {
  if (mem) return cxDistinct(type === 'Month' ? mem.rows : mem.weekly, type === 'Month' ? 'month' : 'week_start').reverse();
  if (type === 'Month') return cxColumnValues_(ss.getSheetByName(CX_TAB.DATA), 'month').reverse();
  return cxColumnValues_(ss.getSheetByName(CX_TAB.WEEK), 'week_start').reverse();
}

function cxSetupPeriod_(ss, mem) {
  const sh = ss.getSheetByName(CX_TAB.PERIOD);
  const teams = ['All'].concat(cxDistinct(mem.rows, 'team'));
  cxEnsureSize_(sh, 400, 20);
  sh.getRange('A1').setValue('Period report').setFontSize(14).setFontWeight('bold');
  sh.getRange('A3:A6').setValues([['Level'], ['Period type'], ['Period'], ['Team']]).setFontWeight('bold');
  sh.getRange('B3:B6').setBackground('#fff2cc').setNumberFormat('@');
  sh.getRange('B3').setDataValidation(cxList_(['Team', 'Agent']));
  sh.getRange('B4').setDataValidation(cxList_(['Week', 'Month']));
  sh.getRange('B6').setDataValidation(cxList_(teams));
  if (['Team', 'Agent'].indexOf(String(sh.getRange('B3').getValue())) < 0) sh.getRange('B3').setValue('Team');
  if (['Week', 'Month'].indexOf(String(sh.getRange('B4').getValue())) < 0) sh.getRange('B4').setValue('Week');
  if (teams.indexOf(String(sh.getRange('B6').getValue())) < 0) sh.getRange('B6').setValue('All');
  cxResetPeriodChoices_(ss, false, mem);
  const rules = [];
  [7, 11, 15, 19].forEach(function (c) { cxStatusRules_(sh.getRange(CX_PERIOD.firstRow, c, 380, 1)).forEach(function (r) { rules.push(r); }); });
  sh.setConditionalFormatRules(rules);
  cxFormatKpiColumns_(sh, CX_PERIOD.firstRow, 5, 380, 4);
  sh.setFrozenRows(CX_PERIOD.headerRow);
  cxRebuildPeriod_(ss, mem);
}

/** Refreshes the period dropdown for the chosen period type; keeps the current choice when still valid. */
function cxResetPeriodChoices_(ss, forceDefault, mem) {
  const sh = ss.getSheetByName(CX_TAB.PERIOD);
  const choices = cxPeriodChoices_(ss, String(sh.getRange('B4').getValue()), mem);
  sh.getRange('B5').setDataValidation(cxList_(choices));
  const cur = cxCellIso_(sh.getRange('B5').getValue(), ss.getSpreadsheetTimeZone());
  if (forceDefault || choices.indexOf(cur) < 0) sh.getRange('B5').setValue(choices[0] || '');
}

function cxRebuildPeriod_(ss, mem) {
  const sh = ss.getSheetByName(CX_TAB.PERIOD);
  const tz = ss.getSpreadsheetTimeZone();
  const level = String(sh.getRange('B3').getValue()) === 'Agent' ? 'agent' : 'team';
  const type = String(sh.getRange('B4').getValue());
  const period = cxCellIso_(sh.getRange('B5').getValue(), tz);
  const team = String(sh.getRange('B6').getValue());
  const isWeek = type === 'Week';
  let rows;
  let note = '';
  if (isWeek) {
    rows = (mem ? mem.weekly : cxReadWhere_(ss.getSheetByName(CX_TAB.WEEK), ['level', 'week_start'], function (o) { return o.level === level && o.week_start === period; })).filter(function (r) { return r.level === level && r.week_start === period; });
  } else {
    const parsed = cxReadTargets_(ss);
    if (parsed.errors.length) {
      rows = [];
      note = 'Targets need fixing: ' + parsed.errors[0];
    } else {
      const data = (mem ? mem.rows : cxReadWhere_(ss.getSheetByName(CX_TAB.DATA), ['month'], function (o) { return o.month === period; })).filter(function (r) { return r.month === period; });
      rows = cxAggregate(data, level, 'month', cxTargetIndex(parsed.rules));
    }
  }
  if (level === 'agent' && team !== 'All') rows = rows.filter(function (r) { return r.team === team; });
  rows.sort(function (a, b) { return (level === 'agent' ? a.agent_name : a.team) < (level === 'agent' ? b.agent_name : b.team) ? -1 : 1; });
  const header = [level === 'agent' ? 'Agent' : 'Team', 'Team', 'Skill', 'Contacts'];
  CX_KPIS.forEach(function (k) { header.push(k.label, k.label + ' target', k.label + ' status', k.label + ' streak'); });
  const out = rows.map(function (r) {
    const line = [level === 'agent' ? r.agent_name : r.team, r.team, level === 'agent' ? r.skill : 'all', r.contacts];
    CX_KPIS.forEach(function (k) {
      line.push(r[k.key] === null ? '' : r[k.key], r[k.key + '_target'] === null ? '' : r[k.key + '_target'], cxStatusLabel(r[k.key + '_status']),
        isWeek ? cxStreakLabel(r[k.key + '_weeks_off'], r[k.key + '_weeks_on']) : '');
    });
    return line;
  });
  sh.getRange(CX_PERIOD.headerRow, 1, 1, header.length).setValues([header]).setFontWeight('bold').setBackground('#f1f3f4');
  sh.getRange(CX_PERIOD.firstRow, 1, 380, header.length).clearContent();
  if (out.length) sh.getRange(CX_PERIOD.firstRow, 1, out.length, header.length).setValues(out);
  sh.getRange('A7').setValue(note || (out.length
    ? out.length + ' rows for ' + (isWeek ? 'the week of ' : '') + period + '. Targets: in force on the last day with activity.'
    : 'No rows for this selection.'));
}

// ---------- Protection ----------

function cxProtect_(ss) {
  const sheets = CX_TAB_ORDER.filter(function (n) { return n !== CX_TAB.TARGETS; });
  sheets.forEach(function (name) {
    const sh = ss.getSheetByName(name);
    if (sh.getProtections(SpreadsheetApp.ProtectionType.SHEET).length) return;
    const p = sh.protect().setDescription('Generated tab: only the owner edits it');
    p.removeEditors(p.getEditors());
    if (p.canDomainEdit()) p.setDomainEdit(false);
    if (name === CX_TAB.DAILY) p.setUnprotectedRanges([sh.getRange('B3:B4')]);
    if (name === CX_TAB.PERIOD) p.setUnprotectedRanges([sh.getRange('B3:B6')]);
  });
}
