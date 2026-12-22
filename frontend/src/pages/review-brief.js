// Standalone, offline evidence brief. Treat all report fields as plain text.
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);
const array = value => Array.isArray(value) ? value : [];
const display = value => esc(value || 'Chưa có');

export function evidenceKey(source) {
  return JSON.stringify([source.document_id, source.source_refs, source.quote]);
}

export function directChangeSources(amendment) {
  // These fields come from the source-validated comparison, not retrieval or the LLM summary.
  const rows = [amendment?.instruction, ...array(amendment?.evidence)]
    .filter(row => row && typeof row.quote === 'string' && row.quote.trim());
  return [...new Map(rows.map(row => [evidenceKey(row), row])).values()];
}
const titles = {
  SUCCESS:'Hoàn thành trong phạm vi kiểm tra', COMPLETE:'Hoàn thành trong phạm vi kiểm tra',
  PARTIAL:'Cần rà soát thêm', FAILED:'Chưa phân tích được', READY:'Có bằng chứng đã xác minh',
  NEEDS_REVIEW:'Cần rà soát', NOT_ASSESSED:'Chưa đánh giá', NOT_RUN:'Chưa chạy',
  NO_IMPACT_SHOWN:'Chưa thấy tác động trong phạm vi đã rà',
  POTENTIALLY_AFFECTED:'Có thể bị ảnh hưởng',
};
const label = value => display(titles[value] ?? value);
const operations = {ADD:'Bổ sung', AMEND:'Sửa đổi', REPEAL:'Bãi bỏ', UNRESOLVED:'Chưa xác định'};
function evidence(rows) {
  const items = array(rows).filter(row => row && typeof row.quote === 'string' && row.quote.trim());
  if (!items.length) return '<p>Chưa có đoạn nguồn để hiển thị.</p>';
  return '<ul class="sources">' + items.map(row =>
    '<li><p class="ref">' + display(row.document_id) + ' · ' +
    display([row.role || row.purpose, row.locator, ...array(row.source_refs), row.source_ref, row.path, row.version_sha256].filter(Boolean).join(' · ')) + '</p><blockquote>' + esc(row.quote) + '</blockquote></li>'
  ).join('') + '</ul>';
}
function issues(rows) {
  const groups = new Map();
  for (const value of array(rows)) {
    const row = typeof value === 'string' ? {code: value} : value;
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
const line = (name, value) => value == null || value === '' ? '' : '<p><strong>' + esc(name) + ':</strong> ' + esc(value) + '</p>';
const bullets = rows => array(rows).length ? '<ul>' + rows.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '';
function reviewFindings(review) {
  if (!review) return '<p>Chưa có kết quả rà quan hệ theo điều khoản.</p>';
  const findings = [...array(review.items), ...array(review.references)];
  return bullets(review.issues) + (findings.length ? findings.map(item => {
    const b = item.related_provision ?? {};
    return '<article class="change"><h4>' + display([b.document_number, b.locator,
      b.article && 'Điều ' + b.article, b.clause && 'Khoản ' + b.clause, b.point && 'Điểm ' + b.point].filter(Boolean).join(' · ')) +
      '</h4><p class="review">' + label(item.impact_status || 'NOT_ASSESSED') + ' · Cần rà soát</p>' +
      line('Căn cứ đánh giá', item.impact_basis) + line('Lý do', item.reason) + evidence([item.instruction, item.changed_provision, b]) + '</article>';
  }).join('') : '<p>Không có mục cần rà được trả về trong phạm vi lần chạy; không suy ra không có tác động.</p>');
}
function indirect(report) {
  if (!Array.isArray(report.indirect_impacts)) return '<p>Chưa có kết quả rà tác động gián tiếp.</p>';
  if (!report.indirect_impacts.length) return '<p>Không có mục tác động gián tiếp được trả về trong phạm vi đã rà.</p>';
  return report.indirect_impacts.map(item => '<article class="change"><h3>' +
    display([item.related_document_number ?? item.related_provision?.number,
      item.related_locator ?? item.related_provision?.locator].filter(Boolean).join(' · ')) +
    '</h3><p class="review">' + label(item.status ?? 'NOT_ASSESSED') + '</p>' +
    line('Lý do', item.reason) + line('Cạnh', item.edge_id) +
    line('SHA-256 nguồn liên quan', item.related_version_sha256 ?? item.related_provision?.version_sha256) +
    (item.simulated_s ? '<p class="review">Dùng văn bản S mô phỏng.</p>' : '') +
    bullets(item.limits) + '<h4>Đoạn nguồn làm căn cứ của nhận định</h4>' + evidence(item.evidence) + '</article>').join('');
}
function unresolvedEntries(rows) {
  return rows.map(item => '<article class="change"><h3>' + display(item?.target_id || 'Đích chưa xác định') + '</h3>' +
    line('Mã chỉ dẫn', item?.instruction_id) + line('Lý do', item?.reason) + line('Chi tiết', item?.detail) +
    line('Số hiệu được nhắc', array(item?.mentioned_numbers).join(' · ')) +
    evidence([item?.instruction]) + '</article>').join('');
}
function scopeAndVersion(report) {
  const scope = report.scope_check;
  const version = report.version_check;
  return '<section class="section" id="scope"><h2>Phạm vi và nguồn dữ liệu</h2><p>Chỉ xét các chỉ dẫn nhận diện được và nguồn V1 được chọn trong lượt. Không thấy trong danh mục không có nghĩa là ngoài phạm vi dân sự.</p>' +
    line('Nguồn danh mục', report.coverage?.source_kind) + line('Số ứng viên trong danh mục', report.coverage?.catalog_candidates) +
    line('Căn cứ phạm vi', scope?.reason) +
    [...array(scope?.targets), ...array(scope?.unresolved)].map(item => '<article class="change">' +
      line('Đích', item.target_id ?? item.document_number) + line('Phạm vi', item.reason) +
      evidence([{quote:item.instruction_quote, document_id:'S', source_refs:item.instruction_refs}]) + '</article>').join('') +
    line('Rà lịch sử', version?.reason) + bullets(version?.limits) +
    '<p>Hash nhận diện bản tệp; không xác nhận hiệu lực hay nội dung hợp nhất.</p></section>';
}
function direct(result) { return Boolean(result?.text_diff) && result?.amendment?.applicability !== "OTHER_DOCUMENT"; }
function semanticResults(result) {
  const semantic = result.semantic_diff;
  if (!semantic) return '<p>Chưa có kết quả phân tích ngữ nghĩa.</p>';
  const scores = array(result.scoring);
  const coverage = semantic.coverage;
  return '<h4>Phân tích ý nghĩa và mức tác động</h4>' +
    (coverage ? line('Vùng chưa giải thích', array(coverage.unexplained_indices).map(i => i + 1).join(', ') || 'Không có') : '') +
    array(semantic.changes).map(change => {
      const score = scores.find(item => item.change_id === change.change_id);
      return '<div class="change">' + line('Thay đổi về nghĩa', change.is_meaningful_change == null ? 'Chưa xác định' : change.is_meaningful_change ? 'Có' : 'Không') +
        line('Giải thích', change.diff_details) + array(change.aspects).map(aspect =>
          line('Nhóm', aspect.field_group) + line('Giải thích', aspect.interpretation) + evidence(aspect.evidence)).join('') +
        line('Mức đề xuất LLM', score?.proposed_significance) + line('Phạm vi đề xuất', score?.proposal_scope) + line('Lý do đề xuất', score?.proposal_reason) + line('Mức tác động', score?.significance ?? 'Chưa xác định') + line('Lý do', score?.reason) +
        line('Cần rà soát', score?.review_reason || change.review_reason) + '</div>';
    }).join('');
}
function renderChange(result) {
  const a = result?.amendment ?? {};
  const hasDiff = direct(result);
  const before = (a.before_text === '' || a.before_text == null) && a.operation === 'ADD'
    ? '<span class="hint">Đơn vị mới chưa tồn tại trong V1.</span>' : display(a.before_text);
  return `<article class="change"><h3>${label(operations[a.operation] ?? a.operation)} · ${display(a.target_locator)}</h3>
    ${hasDiff ? '<div class="columns"><div><h4>Trước · V1</h4><pre>' + before + '</pre></div><div><h4>Sau · kết quả đối chiếu</h4><pre>' + display(a.after_text) + '</pre></div></div>' : '<p>Chưa có kết quả trước–sau cho mục này.</p>'}
    <section aria-label="Nguồn đối chiếu trực tiếp"><h4>Nguồn đối chiếu trực tiếp</h4>
    <p class="hint">Chỉ dẫn trong S và đoạn nguồn đối chiếu; không phụ thuộc vào truy xuất LightRAG.</p>
    ${evidence(directChangeSources(a))}</section>
    ${a.review_reason ? '<p class="review">' + esc(a.review_reason) + '</p>' : ''}
    ${hasDiff ? semanticResults(result) : ""}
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
    ${line("SHA-256 V1", target?.source_bindings?.v1?.content_sha256)}${line("Phiên bản V1", target?.version_id)}
    ${target?.selection_reason ? '<p>' + esc(target.selection_reason) + '</p>' : ''}
    ${target?.error ? '<p class="review">' + display(target.error.message || target.error.code || (typeof target.error === 'string' ? target.error : 'Đích này gặp lỗi.')) + '</p>' : ''}
    ${data ? array(data.results).filter(r => r?.amendment?.applicability !== "OTHER_DOCUMENT").map(renderChange).join('') : '<p>Đích này chưa có báo cáo đối chiếu.</p>'}
    <h3>Truy xuất LightRAG</h3><p class="hint">${label(retrieval?.state || 'NOT_RUN')}. Nguồn truy xuất không phải kết luận tác động pháp lý.</p>
    ${evidence(verified)}${issues([...array(retrieval?.issues), ...array(retrieval?.items).flatMap(item => array(item?.issues))])}
    ${target?.semantic_b_search ? '<h3>Văn bản B tìm từ V1</h3><p class="hint">Ứng viên từ kho đã ghim; không xác nhận tác động pháp lý.</p>'
      + '<h4>Cạnh đồ thị đã kiểm chứng</h4>'
      + array(target.semantic_b_search.verified_graph_edges).map(edge=>'<p>' + display(edge.number)
        + ' · ' + display(edge.rule_id) + ' · ' + display(edge.dependency_role) + '</p>' + evidence(array(edge.evidence))).join('')
      + '<h4>Ứng viên LightRAG</h4>'
      + array(target.semantic_b_search.candidates).map(b=>'<p class="ref">' + display(b.number) + ' · '
        + display(array(b.source_refs).join(', ')) + '</p><blockquote>' + display(b.quote) + '</blockquote>').join('')
      + (target.semantic_b_search.issue ? '<p>' + display(target.semantic_b_search.issue) + '</p>' : '') : ''}
    <h3>Quan hệ cần rà theo điều khoản</h3>${reviewFindings(target?.related_review)}
    <p class="back"><a href="#top">Về mục lục ↑</a></p>
    ${issues([...array(data?.errors), ...array(data?.warnings)])}
    </section>`;
}
const css = `*{box-sizing:border-box}body{margin:0;background:#f3f7f5;color:#172d3a;font:16px/1.58 system-ui,sans-serif}main{max-width:1000px;margin:auto;padding:clamp(16px,4vw,44px)}header,.target,.section{background:white;border:1px solid #d7e3df;border-radius:14px;margin:0 0 20px;padding:clamp(16px,3vw,32px)}header{border-top:6px solid #18766c}h1,h2,h3,h4,p{margin:0 0 10px}h1{font-size:clamp(26px,4vw,40px);line-height:1.15}h2{font-size:24px}h4{font-size:15px}.tag{color:#125f57;font-size:.85rem;letter-spacing:.06em;font-weight:700}.hint,.ref{color:#465f68}.ref{font-size:.85rem;margin:0}.review{background:#fff5db;border-left:3px solid #987023;padding:8px 12px}.change{border-top:1px solid #d7e3df;padding:18px 0 0;margin:16px 0}.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.columns>div{background:#f1f6f4;border-radius:8px;padding:10px}.sources,.issues{padding-left:20px}.sources li,.issues li{margin-bottom:10px}blockquote{margin:3px 0;white-space:pre-wrap}pre{font:inherit;margin:0;white-space:pre-wrap}code,pre,blockquote,dd{overflow-wrap:anywhere}dd{margin:0 0 6px}nav a{display:inline-block;margin:.25rem .45rem .25rem 0}:target{scroll-margin-top:1rem}dt{font-weight:650}a{color:#116257}.summary{font-size:1.05rem}@media(max-width:640px){.columns{grid-template-columns:1fr}}@media print{body{background:white}main{padding:0}header,.target,.section{border-radius:0}nav,.back{display:none}@page{margin:15mm}.columns>div,.review{background:white;border:1px solid #999}h2,h3,h4{break-after:avoid}blockquote{break-inside:avoid}}`;
export function renderReviewBrief(report) {
  if (!report?.analysis_id || !Array.isArray(report.targets)) throw new TypeError('Cần báo cáo cấp S.');
  const targets = report.targets;
  const diffCount = targets.filter(t => array(t?.report?.results).some(direct)).length;
  const doc = report.amendment_document ?? {};
  const unresolved = array(report.unresolved_amendments);
  return `<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Báo cáo rà soát PoCS</title><style>${css}</style></head>
<body><main id="top">
<header><p class="tag">POCS · NHÓM 4 · BẢN RÀ SOÁT</p><h1>Báo cáo đối chiếu văn bản sửa đổi</h1>
<p class="summary">${label(report.status)} · ${diffCount}/${targets.length} đích có Text Diff</p>
<dl><dt>Văn bản S</dt><dd>${display(doc.filename)}</dd><dt>Mã lượt phân tích</dt><dd>${esc(report.analysis_id)}</dd>
<dt>SHA-256 của S</dt><dd>${display(doc.content_sha256)}</dd><dt>Snapshot kho</dt><dd>${display(report.corpus_snapshot_id)}</dd></dl>
<p class="review">Bản xuất để rà soát, không xác nhận hiệu lực pháp lý. Chưa có bằng chứng không đồng nghĩa không có tác động. Dùng bản JSON để xem toàn bộ dữ liệu kỹ thuật.</p>
<nav aria-label="Mục lục"><a href="#scope">Phạm vi</a> · <a href="#indirect">Gián tiếp</a> · <a href="#unresolved">Chưa xử lý</a>
${targets.map((t,i) => '<a href="#target-' + (i + 1) + '">' + (i + 1) + '. ' + display(t?.document_number) + '</a>').join(' · ')}</nav>
</header>
${scopeAndVersion(report)}
${targets.map(renderTarget).join('')}
<section class="section" id="indirect"><h2>Tác động gián tiếp: rà theo đoạn nguồn</h2><p>Đoạn nguồn đi kèm giúp kiểm tra nhận định; không xác nhận tác động thực tế.</p>${indirect(report)}</section>
<section class="section" id="unresolved"><h2>Chỉ dẫn chưa xử lý và cảnh báo</h2>
<p>${unresolved.length} mục chưa xử lý hoặc chưa phân giải đích.</p>${unresolvedEntries(unresolved)}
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
