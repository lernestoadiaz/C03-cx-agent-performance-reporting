// Loads apps_script/Logic.gs (pure logic, no Google services) into a Node vm context for testing.
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(here, '..', '..', 'apps_script', 'Logic.gs'), 'utf8');
const names = [...src.matchAll(/^(?:function|const) (cx\w+|CX_\w+)/gm)].map((m) => m[1]);
const ctx = vm.createContext({});
vm.runInContext(src + `\n;globalThis.__cx = {${names.join(',')}};`, ctx);
// Results are cloned into this realm so deepEqual compares plain objects (arrays from a vm context differ by prototype).
const plain = (v) => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
export const cx = Object.fromEntries(Object.entries(ctx.__cx).map(([k, v]) =>
  [k, typeof v === 'function' ? (...a) => plain(v(...a)) : plain(v)]));

/** Minimal RFC-4180 CSV parser (same shape as Utilities.parseCsv: array of string arrays). */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') { row.push(field); field = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      row.push(field); rows.push(row); row = []; field = '';
    } else field += ch;
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row); }
  return rows;
}
