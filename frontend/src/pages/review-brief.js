// Standalone, offline evidence brief. Treat all report fields as plain text.
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const array = value => Array.isArray(value) ? value : [];
const display = value => esc(value || 'Chưa có');
const titles = {
  SUCCESS:'Hoàn thành trong phạm vi kiểm tra', COMPLETE:'Hoàn thành trong phạm vi kiểm tra',
  PARTIAL:'Cần rà soát thêm', FAILED:'Chưa phân tích được', READY:'Có bằng chứng đã xác minh',
  NEEDS_REVIEW:'Cần rà soát', NOT_ASSESSED:'Chưa đánh giá', NOT_RUN:'Chưa chạy',
  POTENTIALLY_AFFECTED:'Có thể bị ảnh hưởng',
};
const label = value => display(titles[value] ?? value);
const operations = {ADD:'Bổ sung', AMEND:'Sửa đổi', REPEAL:'Bãi bỏ', UNRESOLVED:'Chưa xác định'};
function evidence(rows) {
  const items = array(rows).filter(row => row && typeof row.quote === 'string' && row.quote.trim());
  if (!items.length) return '<p>Chưa có đoạn nguồn để hiển thị.</p>';
  return '<ul class="sources">' + items.map(row =>
    '<li><p class="ref">' + display(row.document_id) + ' · ' +
    display(array(row.source_refs).join(' · ')) + '</p><blockquote>' + esc(row.quote) + '</blockquote></li>'
  ).join('') + '</ul>';
}
function issues(rows) {
  const groups = new Map();
  for (const row of array(rows)) {
    if (!row || (!row.code && !row.message)) continue;
    const code = row.code || 'Ghi chú';
    const key = JSON.stringify([code, row.message || '']);
    const item = groups.get(key) || {code, message: row.message || '', count: 0};
    item.count++;
    groups.set(key, item);
  }
  if (!groups.size) return '';
  return '<ul class="issues">' + [...groups.values()].map(x =>
    '<li><code>' + esc(x.code) + '</code>' + (x.count > 1 ? ' × ' + x.count : '') +
    (x.message ? ' · ' + esc(x.message) : '') + '</li>'
  ).join('') + '</ul>';
}
function renderChange(result) {
  const a = result?.amendment ?? {};
  const hasDiff = Boolean(result?.text_diff);
  const before = a.before_text === '' && a.operation === 'ADD'
    ? '<span class="hint">Đơn vị mới chưa tồn tại trong V1.</span>' : display(a.before_text);
  return `<article class="change"><h3>${label(operations[a.operation] ?? a.operation)} · ${display(a.target_locator)}</h3>
    ${a.instruction?.quote ? '<p class="hint">Chỉ dẫn trong S</p>' + evidence([a.instruction]) : ''}
    ${hasDiff ? '<div class="columns"><div><h4>Trước · V1</h4><pre>' + before + '</pre></div><div><h4>Sau · kết quả đối chiếu</h4><pre>' + display(a.after_text) + '</pre></div></div>' : '<p>Chưa có kết quả trước–sau cho mục này.</p>'}
    ${a.review_reason ? '<p class="review">' + esc(a.review_reason) + '</p>' : ''}
    <h4>Căn cứ đối chiếu trực tiếp</h4>${evidence(a.evidence)}
    </article>`;
}
function renderTarget(target, index) {
  const data = target?.report;
  const retrieval = target?.retrieval;
  const verified = array(retrieval?.items).filter(item => item?.verified === true)
    .flatMap(item => array(item.evidence));
  const candidates = array(target?.candidates);
  const selected = candidates.find(entry => entry?.id === target?.selection?.candidate_id);
  const baseFile = data?.base_document?.filename || selected?.filename;
  return `<section class="target" id="target-${index + 1}">
    <h2>${index + 1}. ${display(target?.document_number)}</h2>
    <p class="hint">Đối chiếu: ${label(data?.status ?? target?.status)} · V1: ${display(baseFile)}</p>
    ${target?.selection_reason ? '<p>' + esc(target.selection_reason) + '</p>' : ''}
    ${target?.error ? '<p class="review">' + display(target.error.message || target.error.code || (typeof target.error === 'string' ? target.error : 'Đích này gặp lỗi.')) + '</p>' : ''}
    ${data ? array(data.results).map(renderChange).join('') : '<p>Đích này chưa có báo cáo đối chiếu.</p>'}
    <h3>Truy xuất LightRAG</h3><p class="hint">${label(retrieval?.state || 'NOT_RUN')}. Nguồn truy xuất không phải kết luận tác động pháp lý.</p>
    ${evidence(verified)}
    ${issues([...array(data?.errors), ...array(data?.warnings)])}
    </section>`;
}
const css = `*{box-sizing:border-box}body{margin:0;background:#f3f7f5;color:#172d3a;font:16px/1.58 system-ui,sans-serif}main{max-width:1000px;margin:auto;padding:clamp(16px,4vw,44px)}header,.target,.section{background:white;border:1px solid #d7e3df;border-radius:14px;margin:0 0 20px;padding:clamp(16px,3vw,32px)}header{border-top:6px solid #18766c}h1,h2,h3,h4,p{margin:0 0 10px}h1{font-size:clamp(26px,4vw,40px);line-height:1.15}h2{font-size:24px}h4{font-size:15px}.tag{color:#125f57;font-size:.85rem;letter-spacing:.06em;font-weight:700}.hint,.ref{color:#465f68}.ref{font-size:.85rem;margin:0}.review{background:#fff5db;border-left:3px solid #987023;padding:8px 12px}.change{border-top:1px solid #d7e3df;padding:18px 0 0;margin:16px 0}.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.columns>div{background:#f1f6f4;border-radius:8px;padding:10px}.sources,.issues{padding-left:20px}.sources li,.issues li{margin-bottom:10px}blockquote{margin:3px 0;white-space:pre-wrap}pre{font:inherit;margin:0;white-space:pre-wrap}code,pre,blockquote,dd{overflow-wrap:anywhere}dd{margin:0 0 6px}dt{font-weight:650}a{color:#116257}.summary{font-size:1.05rem}@media(max-width:640px){.columns{grid-template-columns:1fr}}@media print{body{background:white}main{padding:0}header,.target,.section{border-radius:0}nav{display:none}h2,h3,h4{break-after:avoid}blockquote{break-inside:avoid}}`;
export function renderReviewBrief(report) {
  if (!report?.analysis_id || !Array.isArray(report.targets)) throw new TypeError('Cần báo cáo cấp S.');
  const targets = report.targets;
  const diffCount = targets.filter(t => array(t?.report?.results).some(r => r?.text_diff)).length;
  const doc = report.amendment_document ?? {};
  const unresolved = array(report.unresolved_amendments);
  return `<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Báo cáo rà soát PoCS</title><style>${css}</style></head>
<body><main>
<header><p class="tag">POCS · NHÓM 4 · BẢN RÀ SOÁT</p><h1>Báo cáo đối chiếu văn bản sửa đổi</h1>
<p class="summary">${label(report.status)} · ${diffCount}/${targets.length} đích có Text Diff</p>
<dl><dt>Văn bản S</dt><dd>${display(doc.filename)}</dd><dt>Mã lượt phân tích</dt><dd>${esc(report.analysis_id)}</dd>
<dt>SHA-256 của S</dt><dd>${display(doc.content_sha256)}</dd><dt>Snapshot kho</dt><dd>${display(report.corpus_snapshot_id)}</dd></dl>
<p class="review">Bản xuất để rà soát, không xác nhận hiệu lực pháp lý. Chưa có bằng chứng không đồng nghĩa không có tác động. Dùng bản JSON để xem toàn bộ dữ liệu kỹ thuật.</p>
${targets.length ? '<nav aria-label="Văn bản đích">' + targets.map((t,i) => '<a href="#target-' + (i + 1) + '">' + display(t?.document_number) + '</a>').join(' · ') + '</nav>' : ''}
</header>
${targets.map(renderTarget).join('')}
<section class="section"><h2>Điểm còn cần rà soát</h2>
<p>${unresolved.length} chỉ dẫn chưa phân giải đích.</p>
${issues([...array(report.errors), ...array(report.warnings)])}
</section>
</main></body></html>`;
}
export function downloadReviewBrief(report) {
  const blob = new Blob([renderReviewBrief(report)], {type:'text/html;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'bao-cao-ra-soat-' + String(report.analysis_id).replace(/[^a-z0-9_-]/gi, '_').slice(0, 72) + '.html';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
