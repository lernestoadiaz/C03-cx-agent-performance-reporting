// Usage: node export_weekly.mjs <published dir>  → JSON of the weekly rows on stdout (used by the reconciliation test).
import fs from 'node:fs';
import path from 'node:path';
import { cx, parseCsv } from './load_logic.mjs';

const dir = process.argv[2];
const rows = cx.cxParseAgentDay(parseCsv(fs.readFileSync(path.join(dir, 'agent_day.csv'), 'utf8')));
const parsed = cx.cxParseTargets([]);
const weekly = cx.cxBuildWeekly(rows, cx.cxTargetIndex(parsed.rules));
process.stdout.write(JSON.stringify(weekly));
