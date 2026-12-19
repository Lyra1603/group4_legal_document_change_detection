import assert from 'node:assert/strict';
import test from 'node:test';
import {MAX_CASE_FILE_BYTES, buildCaseArchive, parseCaseArchive, sealCaseArchive, inspectCaseArchive} from '../../frontend/src/pages/case-archive.js';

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

test('canonical v2 checksum independently matches and legacy stays unsigned', async () => {
  const {createHash} = await import('node:crypto');
  const doc = {targets: [], meta: {2:'two', 10:'ten', z:[{z:0,a:true}]}, analysis_id:'r'};
  const {digest,...archive} = await sealCaseArchive(doc);
  const canonical = '{"notes":[],"report":{"analysis_id":"r","meta":{"10":"ten","2":"two","z":[{"a":true,"z":0}]},"targets":[]},"version":2}';
  assert.equal(digest,createHash('sha256').update(canonical).digest('hex'));
  const reversed = {digest,report:{analysis_id:'r',targets:[],meta:{z:[{a:true,z:0}],10:'ten',2:'two'}},notes:[],format:archive.format,version:2};
  assert.deepEqual(await inspectCaseArchive(JSON.stringify(reversed,null,2)),{archive,integrity:'verified'});
  assert.throws(()=>parseCaseArchive(JSON.stringify(reversed)), TypeError);
  const old = buildCaseArchive(report,[entry]);
  assert.deepEqual(await inspectCaseArchive(JSON.stringify(old)),{archive:old,integrity:'unsigned'});
  assert.deepEqual(await inspectCaseArchive(JSON.stringify(report)),{archive:buildCaseArchive(report),integrity:'unsigned'});
});

test('v2 rejects edited report, notes, and malformed checksum; counts envelope overhead', async () => {
  const second={targetId:report.targets[1].target_id,status:'PENDING',note:''};
  const sealed=await sealCaseArchive(report,[entry,second]);
  for(const obj of [
    {...sealed,report:{...sealed.report,status:'READY'}},
    {...sealed,notes:[{...entry,note:'changed'},second]},
    {...sealed,notes:[second,entry]},
    {...sealed,digest:'0'.repeat(64)},
    {...sealed,digest:null},
    {...sealed,digest:'a'.repeat(63)},
  ]) await assert.rejects(inspectCaseArchive(JSON.stringify(obj)), /SHA-256/);
  await assert.rejects(inspectCaseArchive('x'.repeat(MAX_CASE_FILE_BYTES+1)), /10 MiB/);
  const blank={analysis_id:'x',targets:[],fill:''};
  const near={...blank,fill:'a'.repeat(MAX_CASE_FILE_BYTES-JSON.stringify(buildCaseArchive(blank)).length)};
  assert.equal(JSON.stringify(buildCaseArchive(near)).length,MAX_CASE_FILE_BYTES);
  await assert.rejects(sealCaseArchive(near),/10 MiB/);
});
