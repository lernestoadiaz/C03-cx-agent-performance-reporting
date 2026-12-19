/**
 * C03 · Entry points: menu, refresh, folder setup and the filter trigger.
 * Flow (reports/report_design.md §1): read published files → validate against the manifest →
 * validate targets → compute everything in memory → write each tab in one batch.
 * Nothing in the spreadsheet changes unless every check passes.
 */

const CX_PROP_FOLDER = 'C03_DATA_FOLDER_ID';
const CX_FILES = { MANIFEST: 'manifest.json', AGENT_DAY: 'agent_day.csv', QUALITY: 'data_quality.csv' };

function onOpen() {
  SpreadsheetApp.getUi().createMenu('CX Report')
    .addItem('Refresh report', 'refreshReport')
    .addSeparator()
    .addItem('Set data folder…', 'setDataFolder')
    .addItem('Set up tabs (first time)', 'setupReport')
    .addToUi();
}

/** Simple trigger: re-draws daily / period when a filter cell changes. */
function onEdit(e) {
  if (!e || !e.range) return;
  const sh = e.range.getSheet();
  const name = sh.getName();
  const row = e.range.getRow();
  const col = e.range.getColumn();
  if (col !== 2 || row < 3 || row > 6) return;
  const ss = e.source;
  if (name === CX_TAB.DAILY && row <= 4) {
    cxRebuildDaily_(ss);
  } else if (name === CX_TAB.PERIOD) {
    if (row === 4) cxResetPeriodChoices_(ss, true);
    cxRebuildPeriod_(ss);
  }
}

function setupReport() {
  const ss = SpreadsheetApp.getActive();
  cxEnsureTabs_(ss);
  cxSetupHowTo_(ss);
  cxSetupTargets_(ss);
  ss.toast('Tabs ready. Set the data folder, then Refresh report.', 'CX Report', 8);
}

function setDataFolder() {
  const ui = SpreadsheetApp.getUi();
  const answer = ui.prompt('Data folder', 'Paste the link or ID of the Drive folder that holds manifest.json, agent_day.csv and data_quality.csv:', ui.ButtonSet.OK_CANCEL);
  if (answer.getSelectedButton() !== ui.Button.OK) return null;
  const m = String(answer.getResponseText()).match(/[-\w]{25,}/);
  if (!m) { ui.alert('That does not look like a Drive folder link or ID.'); return null; }
  try {
    DriveApp.getFolderById(m[0]).getName();
  } catch (err) {
    ui.alert('Cannot open that folder: ' + err.message);
    return null;
  }
  PropertiesService.getDocumentProperties().setProperty(CX_PROP_FOLDER, m[0]);
  return m[0];
}

function refreshReport() {
  const t0 = Date.now();
  const ss = SpreadsheetApp.getActive();
  const ui = SpreadsheetApp.getUi();
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(10000)) { ui.alert('Another refresh is running. Try again in a minute.'); return; }
  let runId = '';
  let rowCount = '';
  const phases = [];
  let tp = Date.now();
  const lap = function (name) { const n = Date.now(); phases.push(name + ' ' + Math.round((n - tp) / 100) / 10); tp = n; };
  try {
    cxEnsureTabs_(ss);
    cxSetupHowTo_(ss);
    cxSetupTargets_(ss);
    lap('tabs');

    let folderId = PropertiesService.getDocumentProperties().getProperty(CX_PROP_FOLDER);
    if (!folderId) folderId = setDataFolder();
    if (!folderId) throw new Error('No data folder set. Use CX Report → Set data folder…');
    const folder = DriveApp.getFolderById(folderId);

    ss.toast('Reading and validating the published files…', 'CX Report', 5);
    const published = cxReadPublished_(folder);
    lap('read');
    const manifest = published.manifest;
    runId = manifest.run_id;
    const rows = cxParseAgentDay(published.agentDay);
    rowCount = rows.length;
    const problems = cxValidateAgainstManifest(rows, manifest, published.checksums);
    if (problems.length) throw new Error('Validation against the manifest failed: ' + problems.join(' | '));

    const parsed = cxReadTargets_(ss);
    if (parsed.errors.length) throw new Error('Targets rejected: ' + parsed.errors.join(' | '));
    const index = cxTargetIndex(parsed.rules);
    lap('validate');

    ss.toast('Computing scorecards…', 'CX Report', 5);
    const scorecard = cxBuildScorecard(rows, index);
    const weekly = cxBuildWeekly(rows, index);
    lap('compute');

    ss.toast('Writing tabs…', 'CX Report', 5);
    const dataMatrix = cxToMatrix(CX_AGENT_DAY_COLUMNS, rows);
    cxWriteTable_(ss.getSheetByName(CX_TAB.DATA), dataMatrix, CX_TEXT_COLUMNS);
    lap('w_data');
    cxWriteTable_(ss.getSheetByName(CX_TAB.SCORECARD), cxToMatrix(cxScorecardColumns(), scorecard), CX_TEXT_COLUMNS, CX_FORMATS);
    lap('w_scorecard');
    cxWriteTable_(ss.getSheetByName(CX_TAB.WEEK), cxToMatrix(cxWeeklyColumns(), weekly), CX_TEXT_COLUMNS, CX_FORMATS);
    lap('w_week');
    cxWriteTable_(ss.getSheetByName(CX_TAB.DQ), published.quality, ['source', 'check_name', 'date', 'detail']);
    cxWriteTable_(ss.getSheetByName(CX_TAB.MANIFEST), cxFlattenManifest_(manifest), ['key', 'value']);
    cxFormatTargetColumn_(ss.getSheetByName(CX_TAB.TARGETS));
    SpreadsheetApp.flush();
    lap('w_small');

    cxSetupDaily_(ss, scorecard);
    lap('daily');
    cxSetupPeriod_(ss, { rows: rows, weekly: weekly });
    lap('period');
    cxProtect_(ss);
    lap('protect');

    const secs = Math.round((Date.now() - t0) / 100) / 10;
    cxLog_(ss, runId, rowCount, 'OK', secs, parsed.rules.length + ' target rules; ' + weekly.length + ' week rows; s: ' + phases.join(', '));
    ss.toast('Report refreshed: ' + rowCount + ' agent-days in ' + secs + ' s (run ' + runId + ').', 'CX Report', 10);
  } catch (err) {
    const secs = Math.round((Date.now() - t0) / 100) / 10;
    try { cxLog_(ss, runId, rowCount, 'FAILED', secs, String(err.message).slice(0, 1500)); } catch (ignore) { /* log tab missing */ }
    ui.alert('Refresh stopped; the report was not changed.\n\n' + err.message);
  } finally {
    lock.releaseLock();
  }
}

// ---------- Drive ----------

/** Newest file with this name in the folder (a re-upload creates a second file with the same name). */
function cxNewestFile_(folder, name) {
  const it = folder.getFilesByName(name);
  let best = null;
  while (it.hasNext()) {
    const f = it.next();
    if (!best || f.getLastUpdated() > best.getLastUpdated()) best = f;
  }
  if (!best) throw new Error(name + ' not found in the data folder');
  return best;
}

function cxSha256Hex_(bytes) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, bytes)
    .map(function (b) { return ('0' + (b & 0xff).toString(16)).slice(-2); }).join('');
}

function cxReadPublished_(folder) {
  const manifestFile = cxNewestFile_(folder, CX_FILES.MANIFEST);
  const manifest = JSON.parse(manifestFile.getBlob().getDataAsString('UTF-8'));
  const adBytes = cxNewestFile_(folder, CX_FILES.AGENT_DAY).getBlob().getBytes();
  const dqBytes = cxNewestFile_(folder, CX_FILES.QUALITY).getBlob().getBytes();
  const parse = function (bytes) { return Utilities.parseCsv(Utilities.newBlob(bytes).getDataAsString('UTF-8')); };
  const quality = parse(dqBytes).filter(function (r) { return !(r.length === 1 && r[0] === ''); })
    .map(function (r, i) { return i === 0 ? r : [r[0], r[1], r[2], r[3] === '' ? '' : Number(r[3]), r[4]]; });
  return {
    manifest: manifest,
    agentDay: parse(adBytes),
    quality: quality,
    checksums: { agent_day: cxSha256Hex_(adBytes), data_quality: cxSha256Hex_(dqBytes) },
  };
}
