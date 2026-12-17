import assert from 'node:assert/strict';
import test from 'node:test';
import {MAX_CASE_FILE_BYTES, buildCaseArchive, parseCaseArchive} from '../../frontend/src/pages/case-archive.js';

const report = {analysis_id: 'run-1', status: 'PARTIAL', targets: [
  {target_id: '22/2022/ND-CP', report: {results: [{amendment: {before_text: 'trước', after_text: 'sau'}}]}},
  {target_id: '08/2014/TT-BTP', report: null},
]};
const entry = {targetId: report.targets[0].target_id, status: 'CHECKED_SOURCE', note: 'Đã đọc đoạn nguồn.'};
test('legacy S and archived report round-trip without mutating inputs', () => {
  const legacy = parseCaseArchive('\uFEFF' + JSON.stringify(report));
  assert.deepEqual(legacy, {format: 'pocs-review-case', version: 1, report, notes: []});
  const archive = buildCaseArchive(report, [entry]);
  assert.deepEqual(parseCaseArchive(JSON.stringify(archive)), archive);
  archive.report.targets[0].report.results.length = 0;
  archive.notes[0].note = '';
  assert.equal(report.targets[0].report.results.length, 1);
  assert.ok(entry.note);
});
test('reject invalid archives, diff reports and mismatched identities', () => {
  const bad = ['{', 'null', '{"status":"READY","results":[]}', JSON.stringify({analysis_id: 'run-1', targets: [{}]})];
  for (const text of bad) assert.throws(() => parseCaseArchive(text), TypeError);
  const archive = buildCaseArchive(report, [entry]);
  for (const alterations of [{version: 99}, {format: 'other'}, {notes: null}, {extra: true}]) {
    assert.throws(() => parseCaseArchive(JSON.stringify({...archive, ...alterations})), TypeError);
  }
  for (const notes of [[{...entry, targetId: 'unknown'}], [{...entry, status: 'OTHER'}], [entry, entry], [{...entry, note: 'a'.repeat(2001)}]]) {
    assert.throws(() => buildCaseArchive(report, notes), TypeError);
  }
});
test('enforce payload byte, target count and structural safety limits', () => {
  assert.throws(() => parseCaseArchive('x'.repeat(MAX_CASE_FILE_BYTES + 1)), /10 MiB/);
  assert.throws(() => parseCaseArchive('ấ'.repeat(Math.ceil(MAX_CASE_FILE_BYTES / 3) + 1)), /10 MiB/);
  assert.throws(() => buildCaseArchive({...report, targets: Array.from({length: 257}, (_, n) => ({target_id: String(n)}))}), TypeError);
  assert.throws(() => parseCaseArchive('{"analysis_id":"x","targets":[],"__proto__":{"polluted":true}}'), TypeError);
  assert.throws(() => buildCaseArchive({...report, metadata: () => 'unsafe'}), TypeError);
  assert.equal({}.polluted, undefined);
});
