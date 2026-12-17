/** A portable browser-only S review snapshot, not a live analysis session. */
export const MAX_CASE_FILE_BYTES = 10 * 1024 * 1024;
const FORMAT = 'pocs-review-case';
const VERSION = 1;
const MAX_TARGETS = 256;
const MAX_NOTE = 2000;
const MAX_FIELDS = 300000;
const STATUSES = new Set(['PENDING', 'CHECKED_SOURCE', 'NEEDS_FOLLOWUP']);
const UNSAFE_KEYS = new Set(['__proto__', 'constructor', 'prototype']);
const encoder = new TextEncoder();

function invalid(message) { throw new TypeError(message); }
function requireSize(text) {
  if (text.length > MAX_CASE_FILE_BYTES || encoder.encode(text).byteLength > MAX_CASE_FILE_BYTES) {
    invalid('Tệp hồ sơ vượt giới hạn 10 MiB.');
  }
}
function record(value) {
  return value !== null && typeof value === 'object' &&
    (Object.getPrototypeOf(value) === Object.prototype || Object.getPrototypeOf(value) === null);
}
function has(obj, key) { return Object.prototype.hasOwnProperty.call(obj, key); }
function validId(value) {
  return typeof value === 'string' && value.length <= 512 && value.trim() === value &&
    value.length > 0 && !/[\u0000-\u001f\u007f]/.test(value);
}

// Keep report evidence losslessly, without prototypes, accessors, special numbers,
// or non-JSON objects. The structural budget applies before the final byte check.
function copyJson(root) {
  let fields = 0;
  let characters = 0;
  function visit(value, depth) {
    if (++fields > MAX_FIELDS || depth > 40) invalid('Cấu trúc báo cáo vượt giới hạn.');
    if (value === null || typeof value === 'boolean' || Number.isFinite(value)) return value;
    if (typeof value === 'string') {
      characters += value.length;
      if (characters > MAX_CASE_FILE_BYTES) invalid('Tệp hồ sơ vượt giới hạn 10 MiB.');
      return value;
    }
    if (Array.isArray(value)) {
      if (value.length > MAX_FIELDS - fields) invalid('Cấu trúc báo cáo vượt giới hạn.');
      return Array.from({length: value.length}, (_, index) => visit(read(value, String(index)), depth + 1));
    }
    if (!record(value)) invalid('Báo cáo chứa dữ liệu không phải JSON.');
    const entries = Object.keys(value);
    if (entries.length > MAX_FIELDS - fields) invalid('Cấu trúc báo cáo vượt giới hạn.');
    const result = {};
    for (const key of entries) {
      if (UNSAFE_KEYS.has(key) || key.length > 512) invalid('Báo cáo có tên trường không hợp lệ.');
      characters += key.length;
      if (characters > MAX_CASE_FILE_BYTES) invalid('Tệp hồ sơ vượt giới hạn 10 MiB.');
      result[key] = visit(read(value, key), depth + 1);
    }
    return result;
  }
  return visit(root, 0);
}

function read(value, key) {
  const descriptor = Object.getOwnPropertyDescriptor(value, key);
  if (!descriptor || !has(descriptor, 'value')) invalid('Báo cáo chứa trường không phải JSON.');
  return descriptor.value;
}

export function buildCaseArchive(report, notes = []) {
  if (!record(report) || !has(report, 'analysis_id') || !has(report, 'targets') ||
      !validId(read(report, 'analysis_id')) || !Array.isArray(read(report, 'targets'))) {
    invalid('Cần tệp JSON báo cáo cấp S, không phải JSON Text Diff của một đích.');
  }
  if (read(report, 'targets').length > MAX_TARGETS) invalid('Báo cáo có quá nhiều đích.');
  const cleanReport = copyJson(report);
  const targetIds = new Set();
  for (const target of cleanReport.targets) {
    if (!record(target) || !has(target, 'target_id') || !validId(target.target_id) || targetIds.has(target.target_id)) {
      invalid('Mã đích thiếu, không hợp lệ hoặc bị trùng.');
    }
    targetIds.add(target.target_id);
  }
  if (!Array.isArray(notes) || notes.length > targetIds.size) invalid('Danh sách ghi chú không hợp lệ.');
  const seen = new Set();
  const cleanNotes = Array.from({length: notes.length}, (_, index) => {
    const entry = read(notes, String(index));
    if (!record(entry) || Object.keys(entry).length !== 3) invalid('Ghi chú không đúng định dạng.');
    const targetId = read(entry, 'targetId');
    const status = read(entry, 'status');
    const note = read(entry, 'note');
    if (!targetIds.has(targetId) || seen.has(targetId)) invalid('Ghi chú trỏ tới đích không tồn tại hoặc bị trùng.');
    if (!STATUSES.has(status) || typeof note !== 'string' || note.length > MAX_NOTE) invalid('Trạng thái hoặc nội dung ghi chú không hợp lệ.');
    seen.add(targetId);
    return {targetId, status, note};
  });
  const archive = {format: FORMAT, version: VERSION, report: cleanReport, notes: cleanNotes};
  requireSize(JSON.stringify(archive));
  return archive;
}

function decodeCaseJson(text) {
  if (typeof text !== 'string') invalid('Cần nội dung văn bản JSON.');
  requireSize(text);
  let parsed;
  try { parsed = JSON.parse(text.replace(/^\uFEFF/, '')); }
  catch { invalid('Không đọc được JSON hồ sơ.'); }
  if (!record(parsed)) invalid('Tệp hồ sơ không đúng định dạng.');
  return parsed;
}

function parseUnsigned(parsed) {
  if (!has(parsed, 'format') && !has(parsed, 'report') && !has(parsed, 'notes')) return buildCaseArchive(parsed);
  if (parsed.format !== FORMAT || parsed.version !== VERSION || Object.keys(parsed).length !== 4 ||
      !has(parsed, 'report') || !has(parsed, 'notes') || !Array.isArray(parsed.notes)) {
    invalid('Định dạng hoặc phiên bản hồ sơ chưa được hỗ trợ.');
  }
  return buildCaseArchive(parsed.report, parsed.notes);
}

export function parseCaseArchive(text) {
  return parseUnsigned(decodeCaseJson(text));
}

// Sort key strings by UTF-16 code unit at every depth; preserve array order.
function canonicalJson(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']';
  return '{' + Object.keys(value).sort().map(key =>
    JSON.stringify(key) + ':' + canonicalJson(value[key])).join(',') + '}';
}

async function archiveDigest({version, report, notes}) {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) invalid('Không thể kiểm tra SHA-256. Hãy mở ứng dụng qua HTTPS hoặc localhost.');
  const bytes = encoder.encode(canonicalJson({version, report, notes}));
  const digest = await subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
}

/** An unkeyed checksum detects changes; it does not authenticate the author. */
export async function sealCaseArchive(report, notes = []) {
  const archive = {...buildCaseArchive(report, notes), version: 2};
  requireSize(JSON.stringify({...archive, digest: '0'.repeat(64)}));
  return {...archive, digest: await archiveDigest(archive)};
}

export async function inspectCaseArchive(text) {
  const parsed = decodeCaseJson(text);
  if (parsed.format !== FORMAT || parsed.version !== 2) {
    return {archive: parseUnsigned(parsed), integrity: 'unsigned'};
  }
  if (Object.keys(parsed).length !== 5 || !has(parsed, 'report') || !Array.isArray(parsed.notes) ||
      !has(parsed, 'digest') || typeof parsed.digest !== 'string' || !/^[a-f0-9]{64}$/.test(parsed.digest)) {
    invalid('Hồ sơ phiên bản 2 thiếu hoặc có mã kiểm tra SHA-256 không hợp lệ.');
  }
  const archive = {...buildCaseArchive(parsed.report, parsed.notes), version: 2};
  if (await archiveDigest(archive) !== parsed.digest) {
    invalid('Mã kiểm tra SHA-256 không khớp. Nội dung hồ sơ có thể đã bị thay đổi hoặc tệp bị lỗi.');
  }
  return {archive, integrity: 'verified'};
}
