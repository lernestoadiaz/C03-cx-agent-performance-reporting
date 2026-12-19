// Usage: node export_weekly.mjs <published dir> [targets.csv]  → JSON of the weekly rows on stdout.
// Runs apps_script/Logic.gs, the same code as the sheet. Without a targets file every status is "No target"
// (reconciliation test); with the targets tab of the sheet (reports/analysis/targets.csv) the statuses and
// streaks are those of `scorecard_week` (analysis, src/analysis.py).
import fs from 'node:fs';
import path from 'node:path';
import { cx, parseCsv } from './load_logic.mjs';

const dir = process.argv[2];
const targetsFile = process.argv[3];
const rows = cx.cxParseAgentDay(parseCsv(fs.readFileSync(path.join(dir, 'agent_day.csv'), 'utf8')));
let targetRows = [];
if (targetsFile) {
  // Same cell types as the sheet: target is a number (CSAT % as a fraction), dates are yyyy-mm-dd text.
  targetRows = parseCsv(fs.readFileSync(targetsFile, 'utf8')).slice(1)
    .filter((r) => r.some((v) => v !== ''))
    .map((r) => [r[0], r[1], r[2], r[3] === '' ? '' : Number(r[3]), r[4], r[5], r[6], r[7]]);
}
const parsed = cx.cxParseTargets(targetRows);
if (parsed.errors.length) {
  process.stderr.write(parsed.errors.join('\n') + '\n');
  process.exit(1);
}
const weekly = cx.cxBuildWeekly(rows, cx.cxTargetIndex(parsed.rules));
process.stdout.write(JSON.stringify(weekly));
