// Unit tests of apps_script/Logic.gs. Run: node --test tests/apps_script
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { cx, parseCsv } from './load_logic.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const published = path.join(here, '..', '..', 'data', 'processed');
const hasData = fs.existsSync(path.join(published, 'agent_day.csv'));

const rule = (level, key, kpi, target, from, to = '') => [level, key, kpi, target, from, to, 'test', ''];
const idx = (rows) => {
  const p = cx.cxParseTargets(rows);
  assert.deepEqual(p.errors, []);
  return cx.cxTargetIndex(p.rules);
};
const ctx = { employee_id: 'E1', team: 'Aurora', skill: 'voice' };

test('traffic light: higher is better', () => {
  const k = cx.CX_KPIS[0];
  assert.equal(cx.cxStatus(k, 6, 6), 'On target');
  assert.equal(cx.cxStatus(k, 5.7, 6), 'Near'); // exactly 95 %
  assert.equal(cx.cxStatus(k, 5.69, 6), 'Off target');
  assert.equal(cx.cxStatus(k, null, 6), 'No data');
  assert.equal(cx.cxStatus(k, 6, null), 'No target');
});

test('traffic light: lower is better (AHT)', () => {
  const k = cx.CX_KPIS[1];
  assert.equal(cx.cxStatus(k, 480, 480), 'On target');
  assert.equal(cx.cxStatus(k, 504, 480), 'Near'); // exactly +5 %
  assert.equal(cx.cxStatus(k, 504.1, 480), 'Off target');
});

test('KPI is sum / sum and null without denominator', () => {
  const cph = cx.CX_KPIS[0];
  assert.equal(cx.cxKpiValue(cph, { contacts: 12, productive_sec: 7200 }), 6);
  assert.equal(cx.cxKpiValue(cph, { contacts: 0, productive_sec: 0 }), null);
});

test('precedence: agent > team > skill > general, each valid on the date', () => {
  const index = idx([
    rule('general', '', 'CPH', 1, '2026-01-01'),
    rule('skill', 'voice', 'CPH', 2, '2026-01-01'),
    rule('team', 'Aurora', 'CPH', 3, '2026-01-01'),
    rule('agent', 'E1', 'CPH', 4, '2026-02-01'),
  ]);
  const at = (d, c = ctx) => cx.cxResolveTarget(index, 'cph', d, c, false);
  assert.deepEqual(at('2026-01-15'), { target: 3, level: 'team' });
  assert.deepEqual(at('2026-02-01'), { target: 4, level: 'agent' }); // from is inclusive
  assert.deepEqual(at('2026-01-15', { ...ctx, team: 'Boreal' }), { target: 2, level: 'skill' });
  assert.deepEqual(at('2026-01-15', { ...ctx, team: 'Boreal', skill: 'digital' }), { target: 1, level: 'general' });
  assert.deepEqual(at('2025-12-31'), { target: null, level: '' });
});

test('a rule that changes validity mid-period: inclusive end, next rule starts the day after', () => {
  const index = idx([
    rule('team', 'Aurora', 'AHT', 450, '2026-06-29', '2026-08-02'),
    rule('team', 'Aurora', 'AHT', 470, '2026-08-03'),
  ]);
  const at = (d) => cx.cxResolveTarget(index, 'aht_sec', d, ctx, false).target;
  assert.equal(at('2026-08-02'), 450);
  assert.equal(at('2026-08-03'), 470);
});

test('team rows skip agent and skill rules', () => {
  const index = idx([rule('skill', 'voice', 'CPH', 2, '2026-01-01'), rule('general', '', 'CPH', 6.5, '2026-01-01')]);
  assert.equal(cx.cxResolveTarget(index, 'cph', '2026-03-01', ctx, true).target, 6.5);
});

test('target validation rejects overlaps and malformed rules', () => {
  const bad = cx.cxParseTargets([
    rule('team', 'Aurora', 'AHT', 450, '2026-06-29', '2026-08-03'),
    rule('team', 'Aurora', 'AHT', 470, '2026-08-03'), // overlaps on 08-03
    rule('weird', '', 'CPH', 1, '2026-01-01'),
    rule('general', 'x', 'CPH', 1, '2026-01-01'),
    rule('skill', 'chat', 'CPH', 1, '2026-01-01'),
    rule('general', '', 'CSAT %', 85, '2026-01-01'),
    rule('general', '', 'QA score', 'abc', '2026-01-01'),
    rule('general', '', 'QA score', 80, '2026-02-01', '2026-01-01'),
  ]);
  assert.equal(bad.errors.length, 7);
  assert.ok(bad.errors.some((e) => e.includes('overlap')));
  assert.ok(bad.errors.some((e) => e.includes('fraction')));
});

test('non-overlapping rules of different keys or KPIs are accepted', () => {
  const ok = cx.cxParseTargets([
    rule('team', 'Aurora', 'AHT', 450, '2026-06-29'),
    rule('team', 'Boreal', 'AHT', 470, '2026-06-29'),
    rule('team', 'Aurora', 'CPH', 6, '2026-06-29'),
  ]);
  assert.deepEqual(ok.errors, []);
});

test('streaks: skip no-data weeks, Near breaks, off and on counted separately', () => {
  const mk = (week, status) => ({ level: 'agent', entity: 'E1', week_start: week,
    cph_status: status, aht_sec_status: 'No data', csat_pct_status: 'No data', qa_score_status: 'No data' });
  const rows = [mk('w5', 'Off target'), mk('w1', 'Off target'), mk('w2', 'Off target'), mk('w3', 'No data'),
    mk('w4', 'Off target'), mk('w6', 'Near'), mk('w7', 'On target'), mk('w8', 'On target')];
  cx.cxAddStreaks(rows);
  const by = Object.fromEntries(rows.map((r) => [r.week_start, [r.cph_weeks_off, r.cph_weeks_on]]));
  assert.deepEqual(by.w1, [1, 0]);
  assert.deepEqual(by.w2, [2, 0]);
  assert.deepEqual(by.w3, ['', '']);
  assert.deepEqual(by.w4, [3, 0]); // the no-data week did not break it
  assert.deepEqual(by.w5, [4, 0]);
  assert.deepEqual(by.w6, [0, 0]);
  assert.deepEqual(by.w7, [0, 1]);
  assert.deepEqual(by.w8, [0, 2]);
  assert.equal(cx.cxStreakLabel(4, 0), 'Off 4 wk');
  assert.equal(cx.cxStreakLabel(0, 2), 'On 2 wk');
  assert.equal(cx.cxStreakLabel('', ''), '');
});

test('date serials round-trip without time zones', () => {
  assert.equal(cx.cxIsoToSerial('1899-12-30'), 0);
  assert.equal(cx.cxIsoToSerial('2026-06-29'), 46202);
  assert.equal(cx.cxSerialToIso(46202), '2026-06-29');
});

test('period aggregation: ratios are sum / sum, not averages of daily values', () => {
  const day = (date, calls, handle) => ({ date, week_start: '2026-06-29', month: '2026-06', employee_id: 'E1', agent_name: 'A', site: 'N',
    team: 'Aurora', supervisor: 'S', skill: 'voice', tenure_days: 1,
    ...Object.fromEntries(cx.CX_MEASURES.map((m) => [m, 0])), calls_handled: calls, call_handle_sec: handle, productive_sec: 3600, contacts: calls });
  const rows = [day('2026-06-29', 2, 600), day('2026-06-30', 40, 24000)];
  const [w] = cx.cxAggregate(rows, 'agent', 'week_start', idx([]));
  assert.equal(Math.round(w.aht_sec), 586); // (600 + 24000) / 42, kpi_catalog.md §4
  assert.equal(w.last_active_date, '2026-06-30');
});

test('manifest validation fails on a changed row, a changed sum or a wrong checksum', { skip: !hasData }, () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(published, 'manifest.json'), 'utf8'));
  const rows = cx.cxParseAgentDay(parseCsv(fs.readFileSync(path.join(published, 'agent_day.csv'), 'utf8')));
  const ok = { agent_day: manifest.files['agent_day.csv'].sha256, data_quality: manifest.files['data_quality.csv'].sha256 };
  assert.deepEqual(cx.cxValidateAgainstManifest(rows, manifest, ok), []);
  assert.ok(cx.cxValidateAgainstManifest(rows, manifest, { ...ok, agent_day: 'x' }).length >= 1);
  const edited = rows.map((r) => ({ ...r }));
  edited[10].contacts += 1;
  assert.ok(cx.cxValidateAgainstManifest(edited, manifest, ok).some((p) => p.includes('contacts')));
  assert.ok(cx.cxValidateAgainstManifest(rows.slice(1), manifest, ok).some((p) => p.includes('rows')));
});

test('real published data: KPI totals equal the manifest; scorecard and weekly shapes', { skip: !hasData }, () => {
  const manifest = JSON.parse(fs.readFileSync(path.join(published, 'manifest.json'), 'utf8'));
  const rows = cx.cxParseAgentDay(parseCsv(fs.readFileSync(path.join(published, 'agent_day.csv'), 'utf8')));
  const total = cx.cxMeasureSums(rows).total;
  const want = manifest.kpi_totals;
  const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} vs ${b}`);
  near(cx.cxKpiValue(cx.CX_KPIS[0], total), want.cph);
  near(cx.cxKpiValue(cx.CX_KPIS[1], total), want.aht_sec);
  near(cx.cxKpiValue(cx.CX_KPIS[2], total), want.csat_pct);
  near(cx.cxKpiValue(cx.CX_KPIS[3], total), want.qa_score);

  const idx2 = idx([
    rule('skill', 'voice', 'CPH', 5.5, '2026-06-29'), rule('skill', 'digital', 'CPH', 7.5, '2026-06-29'),
    rule('skill', 'blended', 'CPH', 6.5, '2026-06-29'), rule('general', '', 'CPH', 6.5, '2026-06-29'),
    rule('general', '', 'AHT', 480, '2026-06-29'), rule('general', '', 'CSAT %', 0.85, '2026-06-29'),
    rule('general', '', 'QA score', 80, '2026-06-29'),
  ]);
  const sc = cx.cxBuildScorecard(rows, idx2);
  assert.equal(sc.length, rows.length);
  assert.equal(cx.cxToMatrix(cx.cxScorecardColumns(), sc)[0].length, 10 + 14 + 12);
  const weekly = cx.cxBuildWeekly(rows, idx2);
  const weeks = new Set(rows.map((r) => r.week_start)).size;
  const agents = new Set(rows.map((r) => r.employee_id)).size;
  const teams = new Set(rows.map((r) => r.team)).size;
  assert.equal(weeks, 13);
  assert.ok(weekly.filter((r) => r.level === 'team').length === weeks * teams);
  assert.ok(weekly.filter((r) => r.level === 'agent').length <= weeks * agents);
  // week sums of a measure equal the file total
  const wk = weekly.filter((r) => r.level === 'agent').reduce((s, r) => s + r.contacts, 0);
  assert.equal(wk, total.contacts);
  assert.equal(weekly.filter((r) => r.level === 'team').reduce((s, r) => s + r.contacts, 0), total.contacts);
});
