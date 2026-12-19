import {downloadReviewBrief} from './review-brief.js';
import {mountReviewerWorkbench} from './reviewer-workbench.js';

// Small same-origin demo UI. All document text is rendered as text nodes, never HTML.
const $ = selector => document.querySelector(selector);
const state = {v1: [], s: [], references: [], busy: false, config: null, report: null, lookup: null, expired: false};
const labels = {SUCCESS: 'Hoàn thành', PARTIAL: 'Cần kiểm tra thêm', FAILED: 'Xử lý thất bại'};
const statusDetails = {
  SUCCESS: 'Các mục đã có thể hiển thị theo dữ liệu backend trả về.',
  PARTIAL: 'Một số mục hoặc căn cứ chưa đủ để kết luận; không đồng nghĩa không có thay đổi.',
  FAILED: 'Chưa tạo được mục phân tích dùng được; các chỉ dẫn đã nhận diện và lý do chưa xử lý được giữ bên dưới.'
};
const operations = {AMEND: 'Sửa đổi', ADD: 'Bổ sung', REPEAL: 'Bãi bỏ', UNRESOLVED: 'Chưa xác định thao tác'};
const groups = {TIME_QUANTITY:'Thời gian / số lượng', SUBJECT_OBJECT:'Chủ thể / đối tượng',
  RIGHTS_DUTIES_ACTIONS:'Quyền / nghĩa vụ', CONDITIONS_EXCEPTIONS:'Điều kiện / ngoại lệ',
  PROCEDURE_AUTHORITY:'Thủ tục / thẩm quyền', CONSEQUENCES_SANCTIONS:'Hậu quả / chế tài',
  DEFINITIONS_REFERENCES:'Định nghĩa / dẫn chiếu', SCOPE_EFFECT_TRANSITION:'Phạm vi / hiệu lực', WORDING_ONLY:'Chỉ đổi diễn đạt'};

function node(tag, text, className) {
  const result = document.createElement(tag);
  if (text !== undefined && text !== null) result.textContent = String(text);
  if (className) result.className = className;
  return result;
}
function message(text = '', error = false) {
  const box = $('#form-message');
  box.textContent = text; box.className = `message${error ? ' error' : ''}`; box.hidden = !text;
}
function processStage(text) {
  const status = $('#processing-stage');
  if (status) status.textContent = text;
}
function setBusy(busy) {
  state.busy = busy;
  $('#compare-form').querySelectorAll('button,input,select').forEach(el => {el.disabled = busy;});
  const lookupOnly = state.config?.target_lookup_enabled && !state.v1.length;
  $('#submit-button').disabled = busy || !state.config || !state.s.length || (!lookupOnly && !state.v1.length);
  $('#submit-button').textContent = lookupOnly ? 'Tìm văn bản gốc' : 'Bắt đầu đối chiếu';
  document.querySelectorAll('[data-lookup-action]').forEach(el => {el.disabled = busy;});
  $('#download-json').disabled = busy || !state.report;
  $('#processing').hidden = !busy;
  const hint = $('#flow-hint');
  if (hint) hint.textContent = busy ? 'Vui lòng chờ trước khi đổi tài liệu.'
    : !state.config ? 'Chờ kết nối với dịch vụ.'
    : !state.s.length ? 'Nạp văn bản sửa đổi S hoặc chọn dữ liệu mẫu để bắt đầu.'
    : !lookupOnly && !state.v1.length ? 'Nạp thêm văn bản gốc V1 để bắt đầu đối chiếu.'
    : lookupOnly ? 'Tìm văn bản gốc, sau đó xác nhận hoặc bổ sung V1 cho từng đích.'
    : 'Đối chiếu cặp V1 và S đã chọn.';
  $('#compare-form').setAttribute('aria-busy', String(busy));
}
let activeStep = 'documents';
const stepButtons = [...document.querySelectorAll('[data-analysis-step]')];

function selectStep(step, {focus = false} = {}) {
  const available = {
    documents: true,
    diff: Boolean(state.report),
    conclusion: Boolean(state.lookup?.analysis_id),
  };
  activeStep = available[step] ? step : 'documents';
  $('#analysis-documents').hidden = activeStep !== 'documents';
  $('#results').hidden = activeStep !== 'diff';
  $('#analysis-conclusion').hidden = activeStep !== 'conclusion';
  for (const button of stepButtons) {
    const name = button.dataset.analysisStep;
    button.disabled = !available[name];
    button.dataset.stepState = name === activeStep ? 'current' : available[name] ? 'available' : 'pending';
    if (name === activeStep) button.setAttribute('aria-current','step');
    else button.removeAttribute('aria-current');
  }
  if (focus) {
    const heading = $({
      documents: '#upload-title', diff: '#results-title', conclusion: '#analysis-conclusion-title',
    }[activeStep]);
    heading.tabIndex = -1;
    heading.focus();
  }
}

for (const button of stepButtons) {
  button.addEventListener('click', () => selectStep(button.dataset.analysisStep,{focus:true}));
  button.addEventListener('keydown', event => {
    const actions = {ArrowLeft: -1, ArrowRight: 1, Home: 'first', End: 'last'};
    if (!Object.hasOwn(actions,event.key)) return;
    event.preventDefault();
    const enabled = stepButtons.filter(item=>!item.disabled);
    const action = actions[event.key];
    const index = action === 'first' ? 0 : action === 'last' ? enabled.length - 1
      : (enabled.indexOf(button) + action + enabled.length) % enabled.length;
    enabled[index]?.focus();
  });
}

function clearReport() {
  state.report = null;
  for (const id of ['report-meta', 'report-summary', 'report-issues', 'report-items']) {
    document.getElementById(id).replaceChildren();
  }
  $('#download-json').disabled = true;
  selectStep('documents');
  window.dispatchEvent(new Event('pocs:clear-report'));
}
function size(bytes) {return `${(bytes / 1024).toFixed(1)} KB`;}
function renderFiles() {
  for (const [role, id] of [['v1','v1-list'],['s','s-list'],['references','references-list']]) {
    const list = document.getElementById(id); list.replaceChildren();
    state[role].forEach((file, index) => {
      const row = node('li'); row.append(node('span', file.name, 'file-name'), node('span',size(file.size),'file-size'));
      const remove = node('button', '×', 'remove'); remove.type = 'button';
      remove.setAttribute('aria-label',`Bỏ file ${file.name}`); remove.disabled = state.busy;
      remove.addEventListener('click', () => {
        if (state.busy || !mayReplaceAnalysis()) return;
        state[role].splice(index,1);
        invalidateInputs();
        message();
        renderFiles();
      });
      row.append(remove); list.append(row);
    });
  }
  setBusy(state.busy);
}
function validateFiles(selection) {
  if (!state.config) throw new Error('Chưa lấy được cấu hình từ máy chủ. Hãy tải lại trang.');
  const all = [...selection.v1,...selection.s,...selection.references];
  if (selection.references.length > state.config.max_reference_files) throw new Error(`Chỉ nhận tối đa ${state.config.max_reference_files} tài liệu tham chiếu.`);
  let total = 0;
  for (const file of all) {
    if (!/\.(docx|pdf)$/i.test(file.name)) throw new Error(`File ${file.name}: chỉ nhận DOCX hoặc PDF có lớp chữ.`);
    if (!file.size) throw new Error(`File ${file.name} đang rỗng.`);
    if (file.size > state.config.max_file_bytes) throw new Error(`File ${file.name} vượt giới hạn ${Math.round(state.config.max_file_bytes/1048576)} MB.`);
    total += file.size;
  }
  if (total > state.config.max_total_bytes) throw new Error('Tổng dung lượng các file vượt giới hạn cho phép.');
}
function choose(role, files) {
  if (state.busy) return;
  const incoming = Array.from(files);
  if (!incoming.length) return;
  if (role !== 'references' && incoming.length !== 1) {message('Mỗi ô V1 hoặc S chỉ nhận một file.',true); return;}
  const next = {...state, [role]: role === 'references' ? [...state.references] : incoming};
  if (role === 'references') {
    for (const file of incoming) if (!next.references.some(f => f.name === file.name && f.size === file.size && f.lastModified === file.lastModified)) next.references.push(file);
  }
  try {
    validateFiles(next);
    if (role === 'references' && next.references.length === state.references.length) return;
    if (!mayReplaceAnalysis()) return;
    state[role] = next[role];
    invalidateInputs();
    message();
    renderFiles();
  }
  catch (error) {message(error.message, true);}
}
for (const [id, role] of [['v1-file','v1'],['s-file','s'],['reference-files','references']]) {
  document.getElementById(id).addEventListener('change', event => {choose(role,event.target.files); event.target.value = '';});
}
document.querySelectorAll('.upload-slot').forEach(slot => {
  const drop = slot.querySelector('.dropzone');
  for (const type of ['dragenter','dragover']) drop.addEventListener(type,event => {event.preventDefault(); if (!state.busy) drop.classList.add('dragover');});
  drop.addEventListener('dragleave',()=>drop.classList.remove('dragover'));
  drop.addEventListener('drop',event=>{event.preventDefault();drop.classList.remove('dragover');choose(slot.dataset.role,event.dataTransfer.files);});
});

function sourceLabel(evidence, identities) {
  const file = identities[evidence.document_id]?.filename || evidence.document_id;
  return `${file} · ${evidence.document_id} · ${(evidence.source_refs || []).join(', ')}`;
}
function addIssue(container, issue, error = false) {
  const box = node('div', undefined, `report-issue${error ? ' error' : ''}`);
  box.append(node('strong',issue.message || issue.code || 'Chưa xử lý được.'));
  const metadata = [issue.stage, issue.code].filter(Boolean).join(' · ');
  if (metadata) box.append(node('div',metadata,'source'));
  container.append(box);
}
function reviewReason(value) {
  return value || 'Cần kiểm tra thêm theo dữ liệu backend trả về.';
}
function renderEvidence(container, evidence, identities) {
  if (!evidence) return;
  const block = node('div',undefined,'evidence');
  block.append(node('div',sourceLabel(evidence,identities),'source'),node('p',evidence.quote || ''));
  container.append(block);
}
function renderEvidenceDetails(container, title, evidence, identities) {
  if (!evidence?.length) return;
  const details = node('details');
  details.append(node('summary',`${title} · ${evidence.length} nguồn`));
  evidence.forEach(item => renderEvidence(details,item,identities));
  container.append(details);
}
function renderReview(container, needsReview, reason) {
  if (!needsReview) return;
  container.append(node('span','Cần kiểm tra','badge warning'),node('p',reviewReason(reason),'review-reason'));
}
function valueLabel(value) {
  return value === null ? 'Chưa biết: thiếu căn cứ' : value;
}
function pane(title, text, changes, side) {
  const box = node('div',undefined,'text-pane'); box.append(node('div',title,'pane-title'));
  const content = node('pre',undefined,'text-content');
  let cursor = 0;
  for (const change of changes || []) {
    const start = change[`${side}_start`], end = change[`${side}_end`];
    // Python offsets count Unicode code points; use Array.from, not JS UTF-16 indexing.
    const characters = Array.from(text || '');
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < cursor || end > characters.length) continue;
    content.append(document.createTextNode(characters.slice(cursor,start).join('')));
    if (end > start) content.append(node('mark',characters.slice(start,end).join(''),side === 'old' ? 'old-mark' : 'new-mark'));
    cursor = end;
  }
  content.append(document.createTextNode(Array.from(text || '').slice(cursor).join('')));
  box.append(content); return box;
}
function renderItem(result, warnings, identities, index) {
  const item = result.amendment;
  const card = node('article',undefined,'result-card');
  const header = node('div',undefined,'item-header');
  header.append(node('h3',`${String(index+1).padStart(2,'0')} · ${item.target_locator || 'Chưa xác định đích'}`));
  const badges = node('div'); badges.append(node('span',operations[item.operation] || item.operation,'badge'));
  if (item.applicability === 'OTHER_DOCUMENT') badges.append(node('span','Văn bản khác','badge warning'));
  else if (item.applicability === 'UNRESOLVED') badges.append(node('span','Đích chưa rõ','badge error'));
  else badges.append(node('span','Áp dụng cho V1','badge'));
  if (item.needs_review) badges.append(node('span','Cần kiểm tra','badge warning'));
  header.append(badges); card.append(header);
  card.append(node('blockquote',item.instruction.quote,'instruction'), node('p',sourceLabel(item.instruction,identities),'source'));
  if (item.needs_review) card.append(node('p',reviewReason(item.review_reason),'review-reason'));
  const local = warnings.filter(w=>w.amendment_id === item.amendment_id);
  const modelResult = local.find(w=>['LLM_LIVE_RESULT','LLM_MOCK_RESULT'].includes(w.code));
  if (result.text_diff === null) {
    if (local.length) for (const warning of local) addIssue(card,warning);
    else addIssue(card,{message:item.review_reason || 'Chưa xử lý được chỉ dẫn này.',code:'NOT_ANALYZED'});
  } else {
    for (const warning of local) addIssue(card,warning);
    const diff = node('div',undefined,'diff-grid');
    diff.append(pane('V1 · Nội dung trước sửa đổi',item.before_text,result.text_diff.changes,'old'),
      pane(item.after_basis === 'DERIVED' ? 'Sau sửa đổi · Suy ra từ chỉ dẫn (DERIVED)' : 'S · Nội dung thay thế trích nguyên văn',item.after_text,result.text_diff.changes,'new'));
    card.append(diff);
    const analysis = node('div',undefined,'analysis-grid');
    const semantic = node('div'); semantic.append(node('h4','Phân tích ý nghĩa'));
    if (modelResult) semantic.append(node('span', modelResult.code === 'LLM_MOCK_RESULT' ? 'LLM mock' : 'LLM thật', 'badge warning'));
    const coverage = result.semantic_diff?.coverage;
    if (coverage) {
      const total = result.text_diff.changes.length;
      semantic.append(node('p', `LLM giải thích ${total - coverage.unexplained_indices.length}/${total} vùng thay đổi.`));
      for (const index of coverage.unexplained_indices) {
        const region = result.text_diff.changes[index];
        semantic.append(node('p', `Vùng ${index + 1} cần review · Trước: ${region.old_text || '—'} · Sau: ${region.new_text || '—'}`, 'review-reason'));
      }
    }
    const changes = result.semantic_diff?.changes || [];
    const scores = new Map((result.scoring || []).filter(entry => entry.change_id).map(entry => [entry.change_id,entry]));
    if (!changes.length) semantic.append(node('p','Chưa có kết luận ngữ nghĩa để hiển thị.'));
    for (const change of changes) {
      const changeBox = node('div',undefined,'semantic-change');
      const meaningLabel = change.is_meaningful_change === null
        ? 'Chưa biết: thiếu căn cứ'
        : (modelResult ? 'Đề xuất: ' : '') + (change.is_meaningful_change ? 'Có đổi nghĩa' : 'Không đổi nghĩa');
      changeBox.append(node('div',`${change.change_id || 'Thay đổi chưa định danh'} · ${meaningLabel}`,
        `badge ${change.is_meaningful_change === false ? '' : 'warning'}`));
      changeBox.append(node('p',change.diff_details || 'Chưa có diễn giải tổng thể.'));
      renderReview(changeBox,change.needs_review,change.review_reason);
      renderEvidenceDetails(changeBox,'Bằng chứng nhận định',change.evidence,identities);
      for (const [index, aspect] of (change.aspects || []).entries()) {
        const aspectBox = node('div',undefined,'semantic-aspect');
        aspectBox.append(node('strong',aspect.aspect_id || 'Khía cạnh chưa định danh'));
        aspectBox.append(node('p',aspect.field_group ? groups[aspect.field_group] || aspect.field_group : 'Chưa xác định nhóm tác động'));
        aspectBox.append(node('p',`Trước: ${valueLabel(aspect.old_value)} · Sau: ${valueLabel(aspect.new_value)}`));
        aspectBox.append(node('p',aspect.interpretation || 'Chưa có diễn giải.'));
        const mapped = coverage?.points[index]?.text_diff_indices;
        if (mapped?.length) aspectBox.append(node('p', `Vùng Text Diff ${mapped.map(i=>i+1).join(', ')}`, 'source'));
        renderReview(aspectBox,aspect.needs_review,aspect.review_reason);
        renderEvidenceDetails(aspectBox,'Bằng chứng khía cạnh',aspect.evidence,identities);
        aspectBox.append(node('p',`Trích cũ: ${valueLabel(aspect.old_quote)} · Trích mới: ${valueLabel(aspect.new_quote)}`,'source'));
        changeBox.append(aspectBox);
      }
      const scoreEntry = scores.get(change.change_id);
      if (scoreEntry) {
        const scoreBox = node('div',undefined,'score-entry');
        scoreBox.append(node('strong','Phân loại & mức tác động'));
        scoreBox.append(node('span',scoreEntry.significance === null ? 'Chưa xác định' : scoreEntry.significance,'badge warning'));
        scoreBox.append(node('p',scoreEntry.category ? groups[scoreEntry.category] || scoreEntry.category : 'Chưa xác định nhóm tác động.'));
        scoreBox.append(node('p',scoreEntry.reason || 'Chưa có lý do chấm điểm.'));
        renderReview(scoreBox,scoreEntry.needs_review,scoreEntry.review_reason);
        changeBox.append(scoreBox);
        scores.delete(change.change_id);
      }
      semantic.append(changeBox);
    }
    const score = node('div'); score.append(node('h4','Phân loại & mức tác động'));
    for (const entry of scores.values()) {
      score.append(node('span',entry.significance === null ? 'Chưa xác định' : entry.significance || 'Chưa chấm mức tác động','badge warning'));
      score.append(node('p',entry.category ? groups[entry.category] || entry.category : 'Chưa xác định nhóm tác động.'));
      score.append(node('p',entry.reason || 'Chưa có lý do chấm điểm.'));
      renderReview(score,entry.needs_review,entry.review_reason);
    }
    if (!scores.size && !changes.length) score.append(node('p','Chưa có mức tác động để hiển thị.'));
    analysis.append(semantic);
    if (scores.size || !changes.length) analysis.append(score);
    else analysis.classList.add('analysis-grid--single');
    card.append(analysis);
  }
  if (item.effect_info?.length) {
    const effects = node('details');
    effects.append(node('summary','Hiệu lực và chuyển tiếp trích từ S · cần kiểm tra'));
    effects.append(node('p','Thông tin của văn bản S; chưa xác nhận phiên bản lịch sử của V1 hoặc việc áp dụng cho từng thao tác.','review-reason'));
    for (const effect of item.effect_info) {
      effects.append(node('p',effect.applies_to,'source'),node('blockquote',effect.text));
      renderReview(effects,effect.needs_review,effect.review_reason);
      for (const evidence of effect.evidence || []) renderEvidence(effects,evidence,identities);
    }
    card.append(effects);
  }
  const all = [...(item.evidence || []),...(item.effect_info || []).flatMap(effect => effect.evidence || []),
    ...(item.context?.evidence || [])];
  const unique = [...new Map(all.map(e=>[JSON.stringify(e),e])).values()];
  const details = node('details'); details.append(node('summary',`${unique.length} bằng chứng nguồn · xem nguyên văn`));
  unique.forEach(evidence => renderEvidence(details,evidence,identities));
  card.append(details); return card;
}
function renderReport(report) {
  state.report = report;
  const identities = Object.fromEntries([report.base_document,report.amendment_document,...(report.reference_documents||[])].filter(Boolean).map(d=>[d.document_id,d]));
  const meta = $('#report-meta'); meta.replaceChildren();
  meta.append(node('span',labels[report.status] || report.status,`badge ${report.status === 'FAILED' ? 'error' : 'warning'}`));
  meta.append(node('p',statusDetails[report.status] || 'Trạng thái do backend trả về.','status-description'));
  meta.append(node('p',`V1: ${report.base_document?.filename || ''} · S: ${report.amendment_document?.filename || ''}`,'meta'));
  meta.append(node('p',`Mã đối chiếu: ${report.comparison_id}`,'source'));
  const results = report.results || [], summary = $('#report-summary'); summary.replaceChildren();
  for (const [value,label] of [[results.length,'Chỉ dẫn được ghi nhận'],[results.filter(r=>r.text_diff !== null).length,'Mục đã so sánh chữ'],[results.filter(r=>r.text_diff === null).length,'Mục chưa phân tích được']]) {
    const stat = node('div',undefined,'stat'); stat.append(node('strong',value),node('span',label)); summary.append(stat);
  }
  const issues = $('#report-issues'); issues.replaceChildren();
  for (const error of report.errors || []) addIssue(issues,error,true);
  const parserWarnings = (report.warnings || []).filter(w=>!w.amendment_id && w.stage === 'parser');
  const analysisWarnings = (report.warnings || []).filter(w=>!w.amendment_id && w.stage !== 'parser');
  if (analysisWarnings.length) {
    const technical = node('details',undefined,'report-processing-notes');
    technical.append(node('summary',`${analysisWarnings.length} ghi chú về cách xử lý và giới hạn`));
    for (const warning of analysisWarnings) addIssue(technical,warning);
    issues.append(technical);
  }
  if (parserWarnings.length) {
    const details = node('details');
    details.append(node('summary',`${parserWarnings.length} cảnh báo đọc tài liệu · mở để kiểm tra giới hạn nguồn`));
    const grouped = new Map();
    for (const warning of parserWarnings) {
      const key = `${warning.code}:${warning.message}`;
      if (grouped.has(key)) grouped.get(key).count++;
      else grouped.set(key,{...warning,count:1});
    }
    for (const warning of grouped.values()) addIssue(details,{...warning,message:warning.count > 1 ? `${warning.message} (${warning.count} lần)` : warning.message});
    issues.append(details);
  }
  const items = $('#report-items'); items.replaceChildren();
  if (!results.length) addIssue(items,{message:'Chưa tạo được mục phân tích. Hãy xem lỗi/cảnh báo phía trên; kết quả này không có nghĩa là văn bản không thay đổi.'});
  const rows = results.map((result,index) => {
    const element = renderItem(result,report.warnings || [],identities,index);
    items.append(element);
    return {element, operation:result.amendment.operation, needsReview:Boolean(result.amendment.needs_review || !result.text_diff)};
  });
  if (rows.length) {
    const workbench = node('div');
    items.prepend(workbench);
    mountReviewerWorkbench({container:workbench,rows});
  }
  if (state.lookup?.analysis_id) meta.append(selectTargetAction('Xem kết luận và căn cứ',()=>{
    selectStep('conclusion',{focus:true});
  }));
  $('#download-json').disabled = state.busy;
  selectStep('diff',{focus:true});
}

function showReport(report, {withContext = true} = {}) {
  message();
  renderReport(report);
  window.dispatchEvent(withContext ? new CustomEvent('pocs:report', {detail:{comparison_id:report.comparison_id}})
    : new Event('pocs:clear-report'));
}

async function requestJson(path, options) {
  const response = await fetch(path, options);
  let payload;
  try {payload = JSON.parse(await response.text());}
  catch {throw new Error(`Lỗi máy chủ (HTTP ${response.status}): phản hồi không phải JSON.`);}
  if (response.ok || (payload?.comparison_id && Array.isArray(payload.results))) return payload;
  const detail = payload?.detail;
  const explanation = Array.isArray(detail) ? 'Thiếu hoặc sai file bắt buộc.'
    : typeof detail === 'string' ? detail : [detail?.code, detail?.message].filter(Boolean).join(': ');
  const error = new Error(`HTTP ${response.status}: ${explanation || 'Máy chủ chưa trả được kết quả.'}`);
  if (typeof detail?.code === 'string') error.code = detail.code;
  throw error;
}

async function compareFiles(base, signal) {
  validateFiles({...state,v1:[base]});
  const data = new FormData();
  data.append('doc_v1',base);
  data.append('doc_s',state.s[0]);
  for (const file of state.references) data.append('reference_files',file);
  const report = await requestJson('/api/compare',{method:'POST',body:data,signal});
  if (!report?.comparison_id || !Array.isArray(report.results)) throw new Error('Máy chủ chưa trả báo cáo đối chiếu.');
  return report;
}

async function runRequest(work) {
  if (state.busy) return;
  processStage('Kiểm tra đầu vào.');
  message(state.report ? 'Đang xử lý lượt mới. Báo cáo bên dưới thuộc lượt trước.' : '');
  setBusy(true);
  const controller = new AbortController();
  const timer = setTimeout(()=>controller.abort(),(state.config.deadline_seconds+30)*1000);
  try { await work(controller.signal); }
  catch(error) {
    message(error.name === 'AbortError' ? 'Hết thời gian chờ. Máy chủ có thể vẫn đang kết thúc xử lý.'
      : error.message === 'Failed to fetch' ? 'Lỗi kết nối. Kiểm tra dịch vụ rồi thử lại.' : error.message,true);
  } finally {clearTimeout(timer); setBusy(false);}
}

function mayReplaceAnalysis() {
  return window.dispatchEvent(new Event('pocs:before-analysis-change',{cancelable:true}));
}

window.addEventListener('pocs:show-draft-recovery',()=>{
  selectStep('documents',{focus:true});
  message('Chưa đổi lượt vì còn ghi chú cần giữ. Mở phần hồ sơ để tải hoặc xử lý bản nháp.',true);
});
function clearAnalysis() {
  state.expired = false;
  state.lookup = null;
  window.dispatchEvent(new Event('pocs:analysis-clear'));
}

function invalidateInputs() {
  clearAnalysis();
  $('#analysis-conclusion-content').replaceChildren();
  clearReport();
  const panel = $('#target-lookup');
  if (panel) {panel.replaceChildren(); panel.hidden = true;}
}

function sourceInstructions(parent, instructions) {
  const details = node('details');
  details.append(node('summary',`Chỉ dẫn trong S (${instructions.length})`));
  for (const source of instructions) {
    details.append(node('p',source.source_refs.join(', '),'source'),node('blockquote',source.quote));
  }
  parent.append(details);
}

function selectTargetAction(text, action) {
  const actionButton = node('button',text,'secondary');
  actionButton.type = 'button';
  actionButton.dataset.lookupAction = '';
  actionButton.disabled = state.busy;
  actionButton.addEventListener('click', () => {if (!state.busy) action();});
  return actionButton;
}

function versionLine(report) {
  const check = report.version_check;
  if (!check) return node('p','Lịch sử bản trong kho: chưa dựng được chuỗi (chưa có đồ thị kho).','source');
  if (check.status === 'NOT_RUN') return node('p','Lịch sử bản trong kho: ' + check.reason,'source');
  const label = check.status === 'CURRENT_AT_S'
    ? 'Lịch sử bản trong kho: chưa thấy sửa đổi nào trước mốc thời điểm.'
    : 'Lịch sử bản trong kho: cần rà soát.';
  return node('p', label + ' ' + check.reason,
    check.status === 'CURRENT_AT_S' ? 'source' : 'review-reason');
}

function appendVersionDetails(parent, report) {
  const check = report.version_check;
  if (!check || !check.targets?.length) return;
  const statusText = {
    CURRENT_AT_S: 'Chưa thấy sửa đổi trước mốc',
    AMENDED_BEFORE_S: 'Đã bị sửa đổi, bổ sung trước mốc',
    REPEALED_BEFORE_S: 'Đã bị bãi bỏ trước mốc',
    NEEDS_REVIEW: 'Cần rà soát'
  };
  const details = node('details');
  details.append(node('summary','Lịch sử bản trong kho theo từng đích (' + check.targets.length + ')'));
  if (check.subject_note) details.append(node('p',check.subject_note,'review-reason'));
  if (check.amendment_date) {
    details.append(node('p','Mốc thời điểm: ' + check.amendment_date + ' · ' + check.amendment_date_label,'source'));
    details.append(node('p','Ngày ban hành của S: ' + (check.amendment_document_date || 'chưa đọc được')
      + ' · Ngày S có hiệu lực: ' + (check.amendment_effective_date || 'chưa đọc được'),'source'));
    if (check.amendment_date_note) details.append(node('p',check.amendment_date_note,'source'));
    const basis = check.amendment_date_evidence;
    if (basis?.quote) {
      details.append(node('p','Căn cứ mốc · ' + (basis.source_refs || []).join(', '),'source'),
        node('blockquote',basis.quote));
    }
  }
  if (check.amendment_identified === false) {
    details.append(node('p','Chưa đọc được số hiệu của S nên chưa loại trừ được chính S khỏi chuỗi.','review-reason'));
  }
  for (const limit of check.limits || []) details.append(node('p',limit,'source'));
  for (const row of check.targets) {
    details.append(node('p',(statusText[row.status] || row.status) + ' · ' + row.document_number,
      row.status === 'CURRENT_AT_S' ? 'source' : 'review-reason'));
    details.append(node('p',row.reason,'source'));
    if (row.effective_date) details.append(node('p','Bản trong kho có hiệu lực từ ' + row.effective_date,'source'));
    appendAmendmentRows(details, 'Có hiệu lực trước mốc', row.amendments_before);
    appendAmendmentRows(details, 'Có hiệu lực đúng mốc', row.amendments_same_day);
    appendAmendmentRows(details, 'Có hiệu lực sau mốc', row.amendments_after);
    appendAmendmentRows(details, 'Chưa đọc được ngày có hiệu lực', row.amendments_undated);
  }
  parent.append(details);
}

function appendAmendmentRows(parent, title, rows) {
  if (!rows?.length) return;
  const group = node('details');
  group.append(node('summary',title + ' (' + rows.length + ')'));
  for (const row of rows) {
    group.append(node('p',[row.effective_date || 'chưa rõ ngày', row.document_number, row.relation_label]
      .filter(Boolean).join(' · ')));
    if (row.title) group.append(node('p',row.title,'source'));
    for (const instruction of row.instructions || []) {
      const where = instruction.scope?.length ? ' · ' + instruction.scope.join(', ') : '';
      group.append(node('p',instruction.relation_label + where + ' · '
        + (instruction.evidence?.source_refs || []).join(', '),'source'));
      if (instruction.evidence?.quote) group.append(node('blockquote',instruction.evidence.quote));
    }
  }
  parent.append(group);
}


const semanticBIssues = {
  V1_OUTSIDE_INDEX_SCOPE: 'Bản V1 này không khớp duy nhất với một văn bản trong kho đã lập chỉ mục.',
  V1_CHANGED_SOURCE_REQUIRED: 'Chưa có đoạn trước sửa đổi có nguồn để tìm văn bản B.',
  CORPUS_SNAPSHOT_MISMATCH: 'Dữ liệu kho đã thay đổi. Không dùng kết quả cũ để xác minh nguồn.',
  RETRIEVAL_EMPTY_UNCONFIRMED: 'Lượt tìm chưa có kết quả truy xuất xác minh được.',
  DEMO_BUSY: 'Kho đang xử lý lượt khác. Thử lại sau.',
};

function renderSemanticB(target, {interactive = false} = {}) {
  const search = target.semantic_b_search;
  const panel = node('section',undefined,'semantic-b-panel report-issue');
  panel.tabIndex = -1;
  panel.dataset.semanticBTarget = target.target_id;
  panel.append(node('h4','Tìm văn bản B liên quan đến V1'),
    node('p','LightRAG tìm đoạn tương đồng từ phần V1 bị sửa trong kho đã ghim. Đây là đầu mối rà soát, không xác nhận B liên quan pháp lý hay chịu tác động.','source'));
  if (!search && !state.config?.semantic_b_enabled) {
    panel.append(node('p','Cần chạy bản demo có kho LightRAG đã ghim theo snapshot.'));
    return panel;
  }
  if (search?.seed) panel.append(node('p','Điểm xuất phát: ' + search.seed.number + ' · ' + search.seed.locator,'source'));
  if (search?.issue) panel.append(node('p',semanticBIssues[search.issue] || ('Chưa truy xuất được: ' + search.issue),'review-reason'));
  if (search?.state === 'NO_CANDIDATE') {
    panel.append(node('p','Không tìm được B trong các đoạn đã lập chỉ mục. Không suy ra là không có tác động.'));
  }
  for (const b of search?.candidates || []) {
    const row = node('details');
    row.append(node('summary',b.number + ' · ' + b.source_refs.join(', ')),
      node('blockquote',b.quote),node('p','Nguồn khớp bản chụp; mức độ liên quan chưa được đánh giá.','source'));
    if (b.curated_semantic_edge) row.append(node('p','Đồ thị có cạnh ngữ nghĩa đã kiểm nguồn cho cặp V1/B này.','source'));
    if (interactive && b.evidence_id) {
      const check = node('button','Kiểm tra lại nguồn B','secondary');
      check.type = 'button';
      const result = node('p',undefined,'source');
      result.setAttribute('role','status');
      check.addEventListener('click',async()=>{
        check.disabled = true;
        result.textContent = 'Đang kiểm tra bản chụp.';
        try {
          const value = await requestJson('/api/demo/corpus/evidence/' + encodeURIComponent(b.evidence_id));
          if (value.version !== b.version || value.quote !== b.quote) throw new Error('Nguồn B không còn khớp kết quả đã lưu.');
          result.textContent = 'Nguồn B đã kiểm tra · SHA-256 ' + value.version;
        } catch (error) {result.textContent = error.message;}
        finally {check.disabled = false;}
      });
      row.append(check,result);
    }
    panel.append(row);
  }
  if (interactive && state.config?.semantic_b_enabled && (!search || search.state === 'UNAVAILABLE')) {
    panel.append(selectTargetAction('Truy xuất V1 → B qua LightRAG',()=>runRequest(async signal=>{
      const analysisId = state.lookup?.analysis_id;
      const comparisonId = target.report?.comparison_id;
      if (!analysisId || !comparisonId) return;
      processStage('Đang tìm văn bản B từ phần V1 bị sửa.');
      const updated = await requestJson('/api/demo/analyses/' + encodeURIComponent(analysisId) + '/semantic-b',
        {method:'POST',signal,headers:{'Content-Type':'application/json'},
          body:JSON.stringify({target_id:target.target_id,comparison_id:comparisonId})});
      const current = state.lookup?.targets.find(item=>item.target_id === target.target_id);
      if (state.lookup?.analysis_id !== analysisId || current?.report?.comparison_id !== comparisonId) return;
      state.lookup = updated;
      message();
      renderTargets();
      const restored = [...document.querySelectorAll('#target-lookup [data-semantic-b-target]')]
        .find(item=>item.dataset.semanticBTarget === target.target_id);
      restored?.focus();
    })));
  }
  return panel;
}

function renderAnalysisSummary(panel, report) {
  const summary = node('section',null,'result-card');
  summary.append(node('h3','Báo cáo tổng hợp văn bản S'),
    node('p',report.amendment_document.filename,'source'),
    node('p',(labels[report.status] || report.status) + ' · ' + report.coverage.targets_with_diff
      + '/' + report.coverage.target_count + ' đích có kết quả so sánh'),
    node('p',report.coverage.catalog_candidates + ' ứng viên trong danh mục tại lúc tìm đích','source'),
    node('p',report.coverage.indirect_analysis === 'NOT_RUN'
      ? 'Tác động gián tiếp: chưa phân tích.'
      : 'Tác động gián tiếp: đã rà trong phạm vi cạnh và điều khoản có căn cứ.','review-reason'));
  if (report.status !== 'SUCCESS') {
    summary.append(node('p','Đây là kết quả rà soát chưa đầy đủ. Mục chưa xử lý không có nghĩa là không thay đổi. Về Tài liệu để kiểm tra ứng viên hoặc bổ sung V1 cho từng đích.','review-reason'));
  }
  summary.append(versionLine(report));
  appendVersionDetails(summary, report);
  if (report.scope_check) {
    const scope = node('details');
    scope.append(node('summary','Phạm vi dân sự'), node('p',report.scope_check.reason));
    for (const entry of [...report.scope_check.targets, ...report.scope_check.unresolved]) {
      scope.append(node('p',entry.reason), node('p',entry.instruction_refs.join(', '),'source'));
      if (entry.instruction_quote) scope.append(node('blockquote',entry.instruction_quote));
    }
    summary.append(scope);
  }
  for (const warning of report.warnings.filter(item => item.code === 'INDIRECT_ANALYSIS_SCOPE')) {
    summary.append(node('p',warning.message,'review-reason'));
  }
  for (const impact of report.indirect_impacts || []) {
    const entry = node('details');
    entry.append(node('summary','Có thể ảnh hưởng · ' + impact.related_document_number + ' · ' + impact.related_locator),
      node('p',impact.reason));
    for (const evidence of impact.evidence) {
      entry.append(node('h5',evidence.role),node('p',sourceLabel(evidence, {}),'source'),
        node('blockquote',evidence.quote));
      if (evidence.path) entry.append(node('p',evidence.path,'source'));
    }
    summary.append(entry);
  }
  if (report.related_conclusion) {
    const conclusion = report.related_conclusion;
    const details = node('details');
    details.append(node('summary','Tổng hợp quan hệ cần rà'),
      node('p',`Chế độ ${conclusion.mode}. ${conclusion.review_count} nhận định còn cần đối chiếu.`,'source'));
    for (const statement of conclusion.statements) {
      details.append(node('p',statement.text));
      for (const source of statement.evidence) {
        details.append(node('p',source.document_id + ' · ' + source.source_ref,'source'),
          node('blockquote',source.quote));
      }
    }
    summary.append(details);
  }
  for (const target of report.targets) {
    if (target.semantic_b_search) summary.append(renderSemanticB(target));
  }
  if (report.unresolved_amendments.length) {
    const pending = node('details');
    pending.append(node('summary',report.unresolved_amendments.length + ' mục chưa xử lý'));
    for (const item of report.unresolved_amendments) {
      const label = item.target_id ? item.target_id + ' · ' : '';
      pending.append(node('p',label + item.detail,'review-reason'),
        node('p',item.instruction.source_refs.join(', '),'source'),
        node('blockquote',item.instruction.quote));
    }
    summary.append(pending);
  }
  if (report.effect_info.length) {
    const effects = node('details');
    effects.append(node('summary','Hiệu lực và chuyển tiếp của S'));
    for (const effect of report.effect_info) {
      effects.append(node('p',effect.applies_to,'source'),node('blockquote',effect.text));
      renderReview(effects,effect.needs_review,effect.review_reason);
    }
    summary.append(effects);
  }
  summary.append(selectTargetAction('Tải báo cáo cấp S (JSON)',()=>{
    if (state.lookup !== report) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
    const link = node('a');
    link.href = url;
    link.download = 'bao-cao-s-' + report.analysis_id + '.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }));
  summary.append(selectTargetAction('Tải báo cáo HTML',()=>{
    if (state.lookup === report) downloadReviewBrief(report);
  }));
  panel.append(summary);
}

function renderTargets() {
  const panel = $('#target-lookup');
  const title = node('h3','Văn bản đích tìm được từ S');
  title.id = 'target-lookup-title';
  panel.replaceChildren(title);
  panel.hidden = false;
  const scoped = Boolean(state.lookup.analysis_id);
  const conclusion = $('#analysis-conclusion-content');
  conclusion.replaceChildren();
  if (scoped) {
    const report = state.lookup;
    renderAnalysisSummary(conclusion,report);
    if (report === state.lookup) window.dispatchEvent(new CustomEvent('pocs:analysis-report',{detail:report}));
    panel.append(selectTargetAction('Xem kết luận và căn cứ',()=>selectStep('conclusion',{focus:true})));
  }
  if (state.expired) {
    const recovery = node('section',undefined,'report-issue warning');
    recovery.append(node('strong','Lượt phân tích đã hết hạn'),
      node('p','Bạn vẫn có thể đọc và tải kết quả hiện có. Để xử lý thêm, tạo lượt mới từ chính tệp S đang chọn. Lượt mới chỉ tìm đích, chưa gọi mô hình.'),
      selectTargetAction('Tạo lượt mới từ tệp S',()=>runRequest(signal=>findTargets(signal,{autoCompare:false}))));
    panel.append(recovery);
    if (scoped) conclusion.prepend(node('p','Lượt đã hết hạn trên máy chủ. Đây là kết quả còn giữ trong tab; hãy tải hồ sơ nếu muốn lưu lại.','review-reason'));
  }
  selectStep(activeStep);
  for (const target of state.lookup.targets) {
    const card = node('section',null,'result-card');
    card.dataset.targetId = target.target_id || target.document_number;
    const targetHeading = node('h4',target.document_number);
    card.append(targetHeading);
    const lookupStatus = target.lookup_status || target.status;
    const status = target.report ? `Đã có báo cáo · ${labels[target.report.status] || target.report.status}`
      : lookupStatus === 'AUTO_MATCH' ? 'Đã tìm thấy bản gốc của ca demo đã kiểm chứng.'
      : lookupStatus === 'NEEDS_V1' ? 'Kho chưa có V1 cho đích này. Hãy bổ sung file nếu có.'
      : 'Có bản ứng viên. Hãy xác nhận đúng phiên bản trước khi đối chiếu.';
    card.append(node('p',status));
    if (target.report) {
      const base = target.source_bindings?.v1 || target.report.base_document;
      const historical = target.selection?.historical_version_verified;
      card.append(node('p','V1 đã dùng: ' + base.filename,'source'),
        node('p',historical ? 'Đã xác minh phiên bản lịch sử.'
          : 'Đã xác nhận file cho đích này. Phiên bản lịch sử chưa được xác minh.','source'));
    } else if (target.selection_reason) {
      card.append(node('p', target.selection_reason, 'source selection-reason'));
    }
    if (target.error) {
      const issue = node('p',target.error.message || target.error,'report-issue error');
      issue.id = 'target-retry-' + panel.children.length;
      targetHeading.setAttribute('aria-describedby',issue.id);
      card.append(issue,
        node('p',target.report
          ? 'Lượt thử chưa cập nhật báo cáo này. Bạn có thể dùng lại phiên bản đã chọn hoặc nạp V1 khác.'
          : 'Kiểm tra kết nối và số hiệu V1, rồi thử lại ngay trên thẻ này.','review-reason'));
    }
    sourceInstructions(card,target.instructions);
    if (target.related_review) {
      const related = target.related_review;
      const section = node('details');
      section.append(node('summary','Quan hệ cần rà theo điều khoản'));
      for (const warning of related.issues || []) section.append(node('p',warning,'review-reason'));
      for (const item of [...related.items, ...(related.references || [])]) {
        const provision = item.related_provision;
        const entry = node('details');
        const locus = [provision.article && 'Điều ' + provision.article,
          provision.clause && 'Khoản ' + provision.clause, provision.point && 'Điểm ' + provision.point]
          .filter(Boolean).join(' · ');
        entry.append(node('summary',[provision.document_number, locus].filter(Boolean).join(' · ')),
          node('p',item.reason),node('p','Giữ để rà soát. Kiểm tra nguồn trước khi dùng nhận định.'));
        for (const [label, evidence] of [['Chỉ dẫn S',item.instruction], ['Quy định V1',item.changed_provision], ['Quy định liên quan',provision]]) {
          if (!evidence?.quote) continue;
          entry.append(node('h5',label),node('p',sourceLabel(evidence, {}),'source'),
            node('blockquote',evidence.quote));
        }
        if (item.explanation) {
          entry.append(node('p','Giải thích: ' + item.explanation.mode + ' · ' +
            (item.explanation.issue || item.explanation.state),'source'));
          for (const point of item.explanation.points) entry.append(node('p',point.text));
        }
        section.append(entry);
      }
      if (!related.items.length && !related.references?.length) {
        section.append(node('p','Chưa thấy quan hệ cần rà trong phạm vi phát hiện được.'));
      }
      card.append(section);
    }
    if (target.report) card.append(selectTargetAction('Xem báo cáo đích này',()=>showReport(target.report,{withContext:!scoped})));
    if (target.report) {
      const retrieval = target.retrieval;
      const section = node('details',undefined,'target-context');
      section.append(node('summary','Ngữ cảnh và đoạn nguồn của đích này'));
      if (!retrieval?.retrieval_attempted) {
        section.append(node('p','Chưa truy xuất được ngữ cảnh. Báo cáo trước–sau vẫn có thể xem.'));
      } else {
        section.append(node('p','Trạng thái truy xuất: ' + retrieval.state));
        if (retrieval.index_scope === 'SELECTED_DOCX_BLOCKS_ONLY') section.append(node('p','Đã kiểm tra nguồn theo snapshot; chưa xác nhận độ liên quan hoặc đủ ngữ cảnh toàn văn.','review-reason'));
        if (!retrieval.items.some(item => item.evidence?.length)) {
          section.append(node('p','Chưa có đoạn nguồn truy xuất đã xác minh.'));
        }
        for (const item of retrieval.items) {
          section.append(node('h5',item.amendment_id),node('p',item.general_context || ''));
          for (const issue of item.issues || []) {
            section.append(node('p',issue.code + ' · ' + issue.message,'review-reason'));
          }
          for (const evidence of item.evidence || []) {
            const source = node('details');
            source.append(node('summary',evidence.document_id + ' · ' + evidence.source_refs.join(', ')),
              node('blockquote',evidence.quote));
            if (evidence.evidence_id) {
              const check = node('button','Xác minh nguồn trong kho');check.type='button';
              const verification = node('div');source.append(verification);
              check.addEventListener('click',async()=>{
                check.disabled=true;verification.replaceChildren();
                try{
                  const response=await fetch('/api/demo/corpus/evidence/'+encodeURIComponent(evidence.evidence_id));
                  const value=await response.json();if(!response.ok)throw Error(value.detail?.message || 'Không xác minh được nguồn.');
                  verification.replaceChildren(node('p',(evidence.corpus_document_id || '')+' → '+evidence.document_id),node('p','SHA-256 '+value.version),node('blockquote',value.quote));source.open=true;
                }catch(error){verification.replaceChildren(node('p',error.message,'review-reason'));}
                finally{check.disabled=false;}
              });source.append(check);
            }
            section.append(source);
          }
        }
      }
      if (retrieval?.issues?.length) section.append(node('p',retrieval.issues.join(' · '),'review-reason'));
      card.append(section);
      if (scoped) card.append(renderSemanticB(target,{interactive:true}));
    }
    for (const candidate of target.candidates) {
      const row = node('div',null,'report-issue');
      if (typeof candidate.index_snapshot_match === 'boolean') {
        row.dataset.indexSnapshotMatch = String(candidate.index_snapshot_match);
        row.append(node('p',candidate.index_snapshot_match
          ? 'Khớp bản chụp trong chỉ mục mẫu; chưa xác minh phiên bản lịch sử.'
          : 'Khác bản chụp chỉ mục mẫu; vẫn có thể đối chiếu trước–sau.','source'));
      }
      row.append(node('strong',candidate.filename),
        node('p',[candidate.issuing_body,candidate.document_date,candidate.version_note,candidate.source].filter(Boolean).join(' · '),'source'),
        selectTargetAction('Dùng phiên bản này',()=>runRequest(signal=>compareTarget(target,candidate,null,signal,{restoreFocus:true}))));
      card.append(row);
    }
    if (lookupStatus === 'NEEDS_V1' || lookupStatus === 'NEEDS_CONFIRMATION') {
      const upload = node('input');
      upload.type = 'file';
      upload.accept = '.docx,.pdf';
      upload.dataset.lookupAction = '';
      upload.disabled = state.busy;
      upload.setAttribute('aria-label',`Bổ sung V1 cho ${target.document_number}`);
      upload.addEventListener('change',()=>{
        const file = upload.files[0];
        if (file) runRequest(signal=>compareTarget(target,null,file,signal,{restoreFocus:true}));
      });
      const label = lookupStatus === 'NEEDS_V1' && !target.report
        ? `Bổ sung V1 cho ${target.document_number}`
        : `Nộp V1 khác cho ${target.document_number}`;
      const uploadLabel = node('label',label,'secondary file-button');
      uploadLabel.append(upload);
      card.append(uploadLabel);
    }
    panel.append(card);
  }
  if (!scoped && state.lookup.unresolved.length) {
    const group = node('section',null,'result-card');
    group.append(node('h4','Chỉ dẫn chưa xác định được một đích duy nhất'),
                 node('p','Hãy kiểm tra số hiệu trong các chỉ dẫn bên dưới. Có thể dùng chế độ cung cấp V1 thủ công để đối chiếu một đích.'));
    sourceInstructions(group,state.lookup.unresolved.map(entry=>entry.instruction));
    panel.append(group);
  }
  if (!state.lookup.targets.length && !(state.lookup.unresolved || state.lookup.unresolved_amendments).length) {
    panel.append(node('p','Chưa nhận diện được chỉ dẫn thuộc mẫu hỗ trợ. Có thể bổ sung V1 thủ công để kiểm tra tiếp.'));
  }
  setBusy(state.busy);
}

async function compareTarget(target, candidate, file, signal, {restoreFocus = false} = {}) {
  if (state.expired) {
    message('Lượt cũ đã hết hạn. Dùng nút Tạo lượt mới từ tệp S trước khi đối chiếu tiếp.',true);
    return;
  }
  target.error = '';
  try {
    let base = file;
    if (candidate) {
      processStage('Đang tải V1 từ kho: ' + target.document_number);
      const response = await fetch(`/api/demo/targets/candidates/${encodeURIComponent(candidate.id)}`,{signal});
      if (!response.ok) throw new Error('Không tải được V1 đã chọn từ kho.');
      base = new File([await response.blob()],candidate.filename);
    }
    validateFiles({...state,v1:[base]});
    processStage('Đang đối chiếu đích: ' + target.document_number);
    if (state.lookup.analysis_id) {
      const data = new FormData();
      data.append('doc_v1',base);
      data.append('doc_s',state.s[0]);
      if (candidate) data.append('candidate_id',candidate.id);
      for (const reference of state.references) data.append('reference_files',reference);
      const path = '/api/demo/analyses/' + encodeURIComponent(state.lookup.analysis_id)
        + '/targets/' + encodeURIComponent(target.target_id);
      state.lookup = await requestJson(path,{method:'POST',body:data,signal});
      const updated = state.lookup.targets.find(entry=>entry.target_id === target.target_id);
      if (updated.report && !updated.error) showReport(updated.report,{withContext:false});
      return;
    }
    const validation = new FormData();
    validation.append('doc_v1',base);
    validation.append('document_number',target.document_number);
    await requestJson('/api/demo/targets/verify-v1',{method:'POST',body:validation,signal});
    target.report = await compareFiles(base,signal);
    showReport(target.report);
  } catch(error) {
    if (error.code === 'ANALYSIS_EXPIRED') state.expired = true;
    target.error = error.name === 'AbortError' ? 'Hết thời gian chờ ở đích này.' : error.message;
  } finally {
    message();
    renderTargets();
    if (restoreFocus && activeStep === 'documents') {
      const cards = $('#target-lookup').querySelectorAll('[data-target-id]');
      const card = [...cards].find(item=>item.dataset.targetId === (target.target_id || target.document_number));
      const heading = card?.querySelector('h4');
      if (heading) {
        heading.tabIndex = -1;
        heading.focus();
      }
    }
  }
}

async function findTargets(signal, {autoCompare = true} = {}) {
  if (!mayReplaceAnalysis()) return;
  processStage('Đang đọc S và tra cứu những văn bản đích.');
  const data = new FormData();
  data.append('doc_s',state.s[0]);
  const endpoint = state.config.s_analysis_enabled ? '/api/demo/analyses' : '/api/demo/targets';
  const report = await requestJson(endpoint,{method:'POST',body:data,signal});
  clearAnalysis();
  state.expired = false;
  state.lookup = report;
  clearReport();
  message();
  renderTargets();
  if (!autoCompare) return;
  for (const target of state.lookup.targets) {
    if (target.status === 'AUTO_MATCH' && target.candidates.length === 1 && !signal.aborted) {
      await compareTarget(target,target.candidates[0],null,signal);
    }
  }
  if (activeStep === 'documents') {
    const title = $('#target-lookup-title');
    title.tabIndex = -1;
    title.focus();
  }
}

$('#compare-form').addEventListener('submit', event => {
  event.preventDefault();
  if (state.busy) return;
  try {
    validateFiles(state);
    if (!state.s.length || (!state.config.target_lookup_enabled && !state.v1.length)) {
      throw new Error(state.config.target_lookup_enabled ? 'Cần chọn S.' : 'Cần chọn đủ V1 và S.');
    }
  } catch(error) {message(error.message,true); return;}
  if (state.v1.length) runRequest(async signal=>{
    processStage('Đang đối chiếu văn bản V1 và S.');
    showReport(await compareFiles(state.v1[0],signal));
  });
  else runRequest(findTargets);
});

$('#load-sample').addEventListener('click',async()=>{
  const sample = state.config?.samples.find(s=>s.id === $('#sample-select').value);
  if (!sample || state.busy) {message('Hãy chọn một bộ dữ liệu mẫu trước.'); return;}
  processStage('Đang tải tài liệu mẫu từ kho.');
  setBusy(true); message();
  try {
    const roles = state.config.target_lookup_enabled ? ['s'] : ['v1','s'];
    const files = await Promise.all(roles.map(async role=>{
      const response = await fetch(`/api/demo/files/${encodeURIComponent(sample.id)}/${role}`);
      if (!response.ok) throw new Error('Không tải được bộ dữ liệu trong data/raw.');
      return new File([await response.blob()],sample[role],{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'});
    }));
    const next = state.config.target_lookup_enabled ? {v1:[],s:files,references:[]}
      : {v1:[files[0]],s:[files[1]],references:[]};
    validateFiles(next);
    if (!mayReplaceAnalysis()) return;
    Object.assign(state,next);
    invalidateInputs();
    renderFiles();
    message(state.config.target_lookup_enabled ? 'Đã nạp S mẫu. Bấm Tìm văn bản gốc để tiếp tục.'
      : 'Đã nạp V1 và S từ data/raw. Đây là tài liệu trong repo; chưa xác minh hiệu lực hiện tại.');
  } catch(error) {message(error.message,true);} finally {setBusy(false);}
});
$('#download-json').addEventListener('click',()=>{
  if (state.busy || !state.report) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(state.report,null,2)],{type:'application/json;charset=utf-8'}));
  const anchor = node('a'); anchor.href = url; anchor.download = `pocs-${state.report.comparison_id}.json`;
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
});

try {
  const response = await fetch('/api/demo/config');
  if (!response.ok) throw new Error('Không lấy được cấu hình demo.');
  state.config = await response.json();
  if (state.config.target_lookup_enabled) {
    $('.intro p:last-child').textContent = 'Tải văn bản sửa đổi để tìm văn bản gốc. Sau đó kiểm tra phần trước–sau và mở căn cứ cho từng thay đổi.';
    $('#upload-title').closest('.section-head').querySelector('.small-label').textContent = 'Bắt đầu bằng văn bản sửa đổi S';
    const base = $('[data-role="v1"]');
    const grid = $('.upload-grid');
    grid.prepend($('[data-role="s"]'));
    base.hidden = true;
    const toggle = selectTargetAction('Tôi có sẵn văn bản gốc (V1)',()=>{
      if (!base.hidden && state.v1.length && !mayReplaceAnalysis()) return;
      base.hidden = !base.hidden;
      toggle.textContent = base.hidden ? 'Tôi có sẵn văn bản gốc (V1)' : 'Không dùng văn bản gốc đã tải';
      if (base.hidden && state.v1.length) {
        state.v1 = [];
        invalidateInputs();
        message();
        renderFiles();
      }
    });
    grid.after(toggle);
    const panel = node('section');
    panel.id = 'target-lookup';
    panel.hidden = true;
    $('#compare-form').after(panel);
    $('#sample-select option').textContent = 'Chọn một văn bản sửa đổi mẫu…';
  }
  for (const sample of state.config.samples) {
    const option = node('option',sample.label); option.value = sample.id; $('#sample-select').append(option);
  }
  $('#limits').textContent = `Tối đa ${Math.round(state.config.max_file_bytes/1048576)} MB/file · ${state.config.max_reference_files} file tham chiếu`;
  renderFiles();
} catch(error) {message('Không kết nối được API demo. Hãy chạy backend.demo:app rồi tải lại trang.',true);}
