import {directChangeSources, downloadReviewBrief, evidenceKey} from './review-brief.js';
import {mountReviewerWorkbench} from './reviewer-workbench.js';

// Small same-origin demo UI. All document text is rendered as text nodes, never HTML.
const $ = selector => document.querySelector(selector);
const loadedSamples = new WeakSet();
const STEPS = ['documents', 'diff', 'conclusion'];
const ANALYSIS_RESUME_KEY = 'pocs.analysis.resume.v1';
const state = {
  v1: [],
  s: [],
  references: [],
  busy: false,
  reviewSaving: false,
  reportExporting: false,
  config: null,
  report: null,
  lookup: null,
  expired: false,
  activeDiffTargetId: null,
  returnToConclusion: null,
};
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
function reportHasTextDiff(report) {
  return Boolean(report && Array.isArray(report.results) && report.results.some(r => r.text_diff !== null));
}

function getTargetProgress() {
  const targets = state.lookup?.targets || [];
  const total = targets.length;
  const withDiff = targets.filter(t => reportHasTextDiff(t.report)).length;
  const unresolvedCount = (state.lookup?.unresolved || state.lookup?.unresolved_amendments || []).length;
  return {total, withDiff, unresolvedCount};
}

function hasAnyTextDiff() {
  if (reportHasTextDiff(state.report)) return true;
  return (state.lookup?.targets || []).some(t => reportHasTextDiff(t.report));
}

function rememberAnalysis() {
  if (!state.lookup?.analysis_id) return;
  // Remember only a tab-local reference and view position, never report or file contents.
  try {
    sessionStorage.setItem(ANALYSIS_RESUME_KEY, JSON.stringify({
      analysisId: state.lookup.analysis_id,
      step: activeStep,
      targetIndex: state.lookup.targets.findIndex(t => t.target_id === state.activeDiffTargetId),
      scroll: window.scrollY
    }));
  } catch { /* Browser storage may be unavailable; normal analysis remains usable. */ }
}

function forgetAnalysis() {
  try { sessionStorage.removeItem(ANALYSIS_RESUME_KEY); } catch { /* Storage may be blocked. */ }
}

window.addEventListener('pagehide', rememberAnalysis);

function processStage(text) {
  const status = $('#processing-stage');
  if (status) status.textContent = text;
}
function setBusy(busy) {
  state.busy = busy;
  const formLocked = busy || !state.config;
  $('#compare-form').querySelectorAll('button,input,select').forEach(el => {el.disabled = formLocked;});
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
  syncReviewActions();
}
let activeStep = 'documents';
const stepButtons = [...document.querySelectorAll('[data-analysis-step]')];

function selectStep(step, {focus = false} = {}) {
  const available = {
    documents: true,
    diff: Boolean(state.report) || hasAnyTextDiff(),
    conclusion: Boolean(state.lookup?.analysis_id || reportHasTextDiff(state.report)),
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
  rememberAnalysis();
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
  renderDiffReturnBar();
  renderDiffTargetSwitcher();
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
    if (role === 's' && !state.s.length && state.lookup?.analysis_id) {
      const row = node('li');
      row.append(node('span', state.lookup.amendment_document?.filename || 'Văn bản S của phiên đã lưu', 'file-name'),
        node('span', 'Đã khôi phục báo cáo · Chọn lại S để đối chiếu thêm', 'source'));
      const remove = node('button', '×', 'remove');
      remove.type = 'button';
      remove.disabled = state.busy;
      remove.setAttribute('aria-label', 'Bỏ phiên phân tích đã khôi phục');
      remove.addEventListener('click', () => {
        if (state.busy || !mayReplaceAnalysis()) return;
        invalidateInputs();
        renderFiles();
        message('Đã đóng phiên trên trình duyệt. Bạn vẫn có thể mở lại phiên đã lưu trên máy chủ.');
        $('#s-file').focus();
      });
      row.append(remove); list.append(row);
    }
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
async function choose(role, files) {
  if (state.busy || !state.config) return;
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
    // A restored report has the hash of S but no browser File. Reattaching
    // the exact same file lets the user continue without losing completed V1s.
    if (role === 's' && !state.s.length && state.lookup?.analysis_id
        && state.lookup.amendment_document?.content_sha256 && globalThis.crypto?.subtle) {
      setBusy(true);
      try {
        const hash = await crypto.subtle.digest('SHA-256', await incoming[0].arrayBuffer());
        const digest = Array.from(new Uint8Array(hash), value => value.toString(16).padStart(2, '0')).join('');
        if (digest === state.lookup.amendment_document.content_sha256) {
          state.s = incoming;
          renderFiles();
          message('Đã nạp lại đúng S của phiên trước. Có thể tiếp tục chọn hoặc bổ sung V1.');
          return;
        }
      } finally { setBusy(false); }
    }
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
  for (const type of ['dragenter','dragover']) drop.addEventListener(type,event => {event.preventDefault(); if (!state.busy && state.config) drop.classList.add('dragover');});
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
function pane(title, text, changes, side) {
  const box = node('div',undefined,'text-pane'); box.append(node('div',title,'pane-title'));
  const content = node('pre',undefined,'text-content');
  // Python offsets count Unicode code points, not JS UTF-16 code units.
  const characters = Array.from(text || '');
  let cursor = 0;
  for (const [index, change] of (changes || []).entries()) {
    const start = change[`${side}_start`], end = change[`${side}_end`];
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < cursor || end < start || end > characters.length) continue;
    content.append(document.createTextNode(characters.slice(cursor,start).join('')));
    if (end > start) {
      const highlight = node('mark',characters.slice(start,end).join(''),side === 'old' ? 'old-mark' : 'new-mark');
      highlight.title = `Vùng thay đổi ${index + 1}`;
      highlight.dataset.region = String(index + 1);
      content.append(highlight);
    }
    cursor = end;
  }
  content.append(document.createTextNode(characters.slice(cursor).join('')));
  box.append(content); return box;
}

// Insertions and deletions may have a mark on just one side. Keep the original
// region numbers so they agree with the explanations and exported report.
function addRegionNavigation(card, grid) {
  const regions = new Map();
  for (const mark of grid.querySelectorAll('mark[data-region]')) {
    const number = Number(mark.dataset.region);
    if (!regions.has(number)) regions.set(number, []);
    regions.get(number).push(mark);
  }
  if (!regions.size) return;
  const numbers = [...regions.keys()].sort((a,b) => a-b);
  const bar = node('div', undefined, 'diff-regions');
  const status = node('span', `${numbers.length} vùng thay đổi`);
  status.setAttribute('role', 'status');
  const prev = node('button', '← Trước', 'secondary');
  const next = node('button', 'Sau →', 'secondary');
  prev.type = next.type = 'button';
  prev.setAttribute('aria-label', 'Vùng thay đổi trước');
  next.setAttribute('aria-label', 'Vùng thay đổi tiếp theo');
  let active = -1;
  function move(step) {
    const previous = regions.get(numbers[active]) || [];
    previous.forEach(mark => mark.classList.remove('active-region'));
    active = active < 0 ? (step > 0 ? 0 : numbers.length - 1)
      : (active + step + numbers.length) % numbers.length;
    const selected = regions.get(numbers[active]);
    const side = selected.length > 1 ? 'cả hai bản' : selected[0].classList.contains('old-mark') ? 'bản cũ' : 'bản mới';
    status.textContent = `Vùng ${numbers[active]}/${numbers.at(-1)} · ${side}`;
    for (const mark of selected) {
      mark.classList.add('active-region');
      const pane = mark.parentElement;
      // Scroll inside each pane without moving keyboard focus or the page.
      pane.scrollTop += mark.getBoundingClientRect().top - pane.getBoundingClientRect().top - pane.clientHeight / 3;
    }
  }
  prev.addEventListener('click', () => move(-1));
  next.addEventListener('click', () => move(1));
  bar.append(status, prev, next);
  card.append(bar);
}

const impactLevels = {LOW: 'Thấp', MEDIUM: 'Trung bình', HIGH: 'Cao', CRITICAL: 'Nghiêm trọng'};
const proposedImpact = {LIMITED_PROCEDURE: 'Trung bình', SUBSTANTIAL_CHANGE: 'Cao', CORE_REVERSAL: 'Nghiêm trọng'};
const unknownImpact = 'Mức tác động · Chưa xác định';

function semanticExplanation(text) {
  const marker = 'Giải thích đề xuất:';
  const start = text.indexOf(marker);
  return start >= 0 ? text.slice(start + marker.length).trim() : text;
}

function regionRanges(indices) {
  const ranges = [];
  for (const index of indices) {
    const number = index + 1;
    const last = ranges.at(-1);
    if (last && number === last[1] + 1) last[1] = number;
    else ranges.push([number, number]);
  }
  return ranges.map(([first, last]) => first === last ? first : `${first}–${last}`).join(', ');
}

function requiresReview(result) {
  return Boolean(result.amendment.needs_review || result.semantic_diff?.needs_review
    || result.scoring?.some(score => score.needs_review)
    || result.semantic_diff?.coverage?.unexplained_indices?.length
    || (!result.text_diff && !isOtherDocument(result)));
}

function renderItem(result, warnings, identities, index) {
  const item = result.amendment;
  const semantic = result.semantic_diff;
  const changes = semantic?.changes || [];
  const coverage = semantic?.coverage;
  const scores = new Map((result.scoring || []).map(entry => [entry.change_id, entry]));
  const modelResult = warnings.find(w => w.amendment_id === item.amendment_id
    && ['LLM_LIVE_RESULT', 'LLM_MOCK_RESULT'].includes(w.code));
  const card = node('article', undefined, 'result-card');
  if (item.amendment_id) card.dataset.amendmentId = item.amendment_id;
  if (item.target_locator) card.dataset.targetLocator = item.target_locator;

  const header = node('div', undefined, 'item-header');
  header.append(node('h3', `${String(index+1).padStart(2,'0')} · ${item.target_locator || 'Chưa xác định đích'}`));
  const badges = node('div');
  badges.append(node('span', operations[item.operation] || item.operation, 'badge'));
  if (item.applicability === 'OTHER_DOCUMENT') badges.append(node('span', 'Văn bản khác', 'badge warning'));
  else if (item.applicability === 'UNRESOLVED') badges.append(node('span', 'Đích chưa rõ', 'badge error'));
  const needsReview = requiresReview(result);
  if (needsReview) badges.append(node('span', 'Cần kiểm tra', 'badge warning'));
  header.append(badges);
  card.append(header);

  if (result.text_diff !== null) {
    const diff = node('div', undefined, 'diff-grid');
    diff.append(
      pane('V1 · Nội dung trước sửa đổi',
        item.before_text ?? 'Chưa có quy định này trong V1.', item.before_text === null ? [] : result.text_diff.changes, 'old'),
      pane(item.after_basis === 'DERIVED' ? 'Sau sửa đổi · Suy ra từ chỉ dẫn'
        : 'S · Nội dung thay thế trích nguyên văn',
        item.after_text ?? 'Nội dung bị bãi bỏ.', item.after_text === null ? [] : result.text_diff.changes, 'new')
    );
    addRegionNavigation(card, diff);
    card.append(diff);
  }

  const conclusion = node('section', undefined, 'item-conclusion');
  conclusion.append(node('h4', 'Kết luận và mức tác động'));
  if (result.text_diff === null) {
    const reason = item.applicability === 'OTHER_DOCUMENT' ? 'Chỉ dẫn thuộc văn bản đích khác.'
      : (item.review_reason || 'Chưa đủ căn cứ để đối chiếu nội dung trước và sau.');
    if (item.applicability !== 'OTHER_DOCUMENT') conclusion.append(node('strong', 'Điểm cần rà soát'));
    conclusion.append(node('p', reason, 'review-reason'));
  } else {
    if (modelResult) conclusion.append(node('span', modelResult.code === 'LLM_MOCK_RESULT' ? 'LLM mô phỏng' : 'Đề xuất từ LLM', 'badge warning'));
    const remaining = coverage?.unexplained_indices || [];
    const total = result.text_diff.changes.length;
    if (coverage && total) {
      conclusion.append(node('p', `LLM đã đối chiếu đầy đủ ${total - remaining.length}/${total} vùng thay đổi.`, 'source'));
    }
    const wording = new Set((coverage?.points || []).map(point => point.wording_details).filter(Boolean));
    if (wording.size && changes.some(change => change.aspects?.length)) {
      const note = node('div', undefined, 'semantic-aspect');
      note.append(node('strong', 'Thay đổi cách trình bày'));
      for (const explanation of wording) note.append(node('p', explanation));
      conclusion.append(note);
    }
    if (remaining.length) {
      const pending = node('div', undefined, 'conclusion-review');
      pending.append(node('strong', 'Điểm cần rà soát'));
      const questions = new Map((coverage.region_reviews || []).map(review => [review.index, review.question]));
      const regionsByQuestion = new Map();
      for (const index of remaining) {
        const question = questions.get(index) ||
          'Đối chiếu vùng này trong bản cũ và bản mới để xác định thay đổi và chủ thể chịu tác động.';
        if (!regionsByQuestion.has(question)) regionsByQuestion.set(question, []);
        regionsByQuestion.get(question).push(index);
      }
      for (const [question, indices] of regionsByQuestion) {
        const entry = node('div', undefined, 'conclusion-region');
        entry.append(node('p', `Vùng thay đổi ${regionRanges(indices)}`, 'source'),
          node('p', question, 'review-reason'));
        pending.append(entry);
      }
      conclusion.append(pending);
    }
    const localOnly = Boolean(remaining.length && !coverage.points.length);
    const visibleChanges = localOnly ? changes.filter(change => change.is_meaningful_change != null) : changes;
    if (!visibleChanges.length && !remaining.length) conclusion.append(node('p', total
      ? 'Chưa đủ căn cứ kết luận thay đổi ý nghĩa.' : 'Hai đoạn đối chiếu trùng khớp.'));
    for (const change of visibleChanges) {
      const block = node('div', undefined, 'semantic-change');
      const meaning = localOnly ? 'Kết quả từ quy tắc cục bộ'
        : remaining.length ? 'Nhận định về phần đã đối chiếu'
        : change.is_meaningful_change === null ? 'Chưa xác định thay đổi ý nghĩa'
        : change.is_meaningful_change ? 'Có thay đổi ý nghĩa' : 'Không thay đổi ý nghĩa';
      block.append(node('strong', meaning));
      if (change.aspects?.length) {
        for (const aspect of change.aspects) {
          const group = groups[aspect.field_group] || aspect.field_group;
          const explanation = semanticExplanation(aspect.interpretation || '');
          const aspectBox = node('div', undefined, 'semantic-aspect');
          if (group) aspectBox.append(node('strong', group));
          if (explanation) aspectBox.append(node('p', explanation));
          aspectBox.append(node('p', `Ai chịu tác động · ${aspect.affected_party || 'Chưa xác định từ trích đoạn'}`));
          const proposal = proposedImpact[aspect.impact_rule];
          if (proposal) {
            aspectBox.append(node('p', `Mức tác động LLM đề xuất · ${proposal}`));
            if (aspect.impact_reason) aspectBox.append(node('p', aspect.impact_reason, 'review-reason'));
          }
          if (aspect.review_reason && aspect.affected_party !== undefined
            && (!aspect.impact_rule || aspect.impact_rule === 'CORE_REVERSAL')) {
            aspectBox.append(node('p', aspect.review_reason, 'review-reason'));
          }
          block.append(aspectBox);
        }
      } else if (wording.size) {
        for (const explanation of wording) block.append(node('p', explanation));
      } else if (change.diff_details) {
        block.append(node('p', semanticExplanation(change.diff_details)));
      }
      const score = scores.get(change.change_id);
      if (score && (!remaining.length || score.proposed_significance)) {
        const scoreBox = node('div', undefined, 'score-entry');
        const legacyModelScore = modelResult && score.significance && score.significance !== 'LOW'
          && score.basis !== 'RUBRIC_RULE';
        const level = legacyModelScore || remaining.length ? null : impactLevels[score.significance];
        scoreBox.append(node('strong', level ? `Mức tác động · ${level}` : unknownImpact));
        if (legacyModelScore) scoreBox.append(node('p', 'Cần đối chiếu lại để xác định mức theo tiêu chí của dự án.'));
        else if (score.reason) scoreBox.append(node('p', score.reason));
        if (score.proposed_significance) scoreBox.append(node('p', 'Mức đề xuất tổng hợp: ' + impactLevels[score.proposed_significance] + (score.proposal_scope === 'PARTIAL' ? ' · Chỉ phần có căn cứ' : ' · Cần rà soát')));
        block.append(scoreBox);
      }
      conclusion.append(block);
    }
    if (remaining.length || (total && !(result.scoring || []).length)) {
      conclusion.append(node('p', unknownImpact, 'review-reason'));
    }

  }
  card.append(conclusion);

  // Display the direct source beside the diff even if retrieval is unavailable.
  const direct = directChangeSources(item);
  const pinned = new Set(direct.map(evidenceKey));
  const supporting = [...(item.context?.evidence || []),
    ...changes.flatMap(change => [...(change.evidence || []), ...(change.aspects || []).flatMap(aspect => aspect.evidence || [])]),
    ...(item.effect_info || []).flatMap(effect => effect.evidence || [])].filter(Boolean);
  const extra = [...new Map(supporting.filter(e => !pinned.has(evidenceKey(e)))
    .map(e => [evidenceKey(e), e])).values()];
  const details = node('details', undefined, 'item-evidence');
  details.open = result.text_diff !== null && direct.length > 0;
  details.append(node('summary', `Bằng chứng · ${direct.length} nguồn trực tiếp, ${extra.length} bổ sung`));
  const primary = node('section', undefined, 'direct-change-sources');
  primary.append(node('h4', 'Nguồn đối chiếu trực tiếp'),
    node('p', 'Chỉ dẫn trong S và đoạn nguồn đối chiếu, không phụ thuộc vào truy xuất LightRAG.', 'source'));
  if (!direct.length) primary.append(node('p', 'Chưa có đoạn nguồn trực tiếp để hiển thị.', 'review-reason'));
  direct.forEach(evidence => renderEvidence(primary, evidence, identities));
  details.append(primary);
  renderEvidenceDetails(details, 'Nguồn bổ sung và phân tích', extra, identities);
  if (needsReview) {
    const reasons = new Set([item.review_reason, semantic?.review_reason,
      ...(result.scoring || []).map(score => score.review_reason)].filter(Boolean));
    if (reasons.size) {
      const review = node('details');
      review.append(node('summary', 'Lưu ý khi rà soát'));
      for (const reason of reasons) review.append(node('p', reason, 'review-reason'));
      details.append(review);
    }
  }
  card.insertBefore(details, conclusion);
  return card;
}

function renderDiffReturnBar() {
  const bar = $('#diff-return-bar');
  if (!bar) return;
  bar.replaceChildren();
  if (!state.returnToConclusion) {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  bar.append(node('span', `Đang xem bằng chứng dẫn từ Kết luận${state.returnToConclusion.label ? `: ${state.returnToConclusion.label}` : ''}.`));
  const backBtn = node('button', '← Quay lại Kết luận', 'secondary compact-btn');
  backBtn.type = 'button';
  backBtn.addEventListener('click', () => {
    const {scrollY, trigger} = state.returnToConclusion;
    state.returnToConclusion = null;
    renderDiffReturnBar();
    selectStep('conclusion',{focus:!trigger?.isConnected});
    if (trigger?.isConnected) trigger.focus({preventScroll:true});
    window.scrollTo(0, scrollY);
  });
  bar.append(backBtn);
}

function switchDiffTarget(target) {
  // A manual switch leaves the evidence link that led to the previous target.
  state.returnToConclusion = null;
  if (target.report) {
    showReport(target.report, {autoSwitch:false, targetId:target.target_id, withContext:!state.lookup.analysis_id});
  } else {
    renderEmptyTargetDiff(target);
  }
  $('#diff-target-bar [aria-pressed="true"]')?.focus();
}

function renderDiffTargetSwitcher() {
  const bar = $('#diff-target-bar');
  if (!bar) return;
  bar.replaceChildren();
  const targets = state.lookup?.targets || [];
  if (!targets.length) {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  const {total, withDiff} = getTargetProgress();
  const header = node('div', undefined, 'target-switcher-head');
  header.append(
    node('strong', 'Chọn văn bản đích để xem Trước – sau:'),
    node('span', `Tiến độ: ${withDiff}/${total} đích đã có đối chiếu`, 'badge progress-badge')
  );
  bar.append(header);

  const list = node('div', undefined, 'target-switcher-list');
  for (const target of targets) {
    const hasDiff = reportHasTextDiff(target.report);
    const isSelected = state.activeDiffTargetId === target.target_id;
    const tag = hasDiff ? 'Đã đối chiếu' : (target.error ? 'Lỗi V1' : 'Chưa có V1');
    const btn = node('button', `${target.document_number} (${tag})`, `target-chip${isSelected ? ' active' : ''}`);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', String(isSelected));
    btn.addEventListener('click', () => switchDiffTarget(target));
    list.append(btn);
  }
  bar.append(list);
}

function renderEmptyTargetDiff(target) {
  state.activeDiffTargetId = target.target_id;
  state.report = null;
  $('#download-json').disabled = true;
  window.dispatchEvent(new Event('pocs:clear-report'));
  renderDiffReturnBar();
  renderDiffTargetSwitcher();
  const meta = $('#report-meta'); meta.replaceChildren();
  meta.append(node('span', target.error ? 'Lỗi đối chiếu ở đích này' : 'Chưa đối chiếu đích này', `badge ${target.error ? 'error' : 'warning'}`));
  meta.append(node('p', `Văn bản đích: ${target.document_number}`, 'meta'));
  $('#report-summary').replaceChildren();
  const issues = $('#report-issues'); issues.replaceChildren();
  if (target.error) {
    addIssue(issues, {message: target.error.message || target.error, code: 'TARGET_V1_ERROR'}, true);
  } else {
    addIssue(issues, {message: 'Đích này chưa được xác nhận hoặc bổ sung V1. Các đích đã đối chiếu khác vẫn được giữ nguyên.', code: 'MISSING_V1'});
  }
  const back = node('button', 'Quay lại Tài liệu để chọn / bổ sung V1', 'secondary');
  back.type = 'button';
  back.addEventListener('click', () => selectStep('documents',{focus:true}));
  issues.append(back);
  const items = $('#report-items'); items.replaceChildren();
  sourceInstructions(items, target.instructions || []);
  selectStep(activeStep);
  rememberAnalysis();
}

function renderReport(report, {autoSwitch = false, targetId = null} = {}) {
  state.report = report;
  state.activeDiffTargetId = targetId ?? state.lookup?.targets?.find(t=>t.report?.comparison_id === report.comparison_id)?.target_id ?? null;
  renderDiffReturnBar();
  renderDiffTargetSwitcher();
  const identities = Object.fromEntries([report.base_document,report.amendment_document,...(report.reference_documents||[])].filter(Boolean).map(d=>[d.document_id,d]));
  const meta = $('#report-meta'); meta.replaceChildren();
  meta.append(node('span',labels[report.status] || report.status,`badge ${report.status === 'FAILED' ? 'error' : 'warning'}`));
  meta.append(node('p',statusDetails[report.status] || 'Trạng thái do backend trả về.','status-description'));
  meta.append(node('p',`V1: ${report.base_document?.filename || ''} · S: ${report.amendment_document?.filename || ''}`,'meta'));
  meta.append(node('p',`Mã đối chiếu: ${report.comparison_id}`,'source'));
  const results = report.results || [], summary = $('#report-summary'); summary.replaceChildren();
  // Keep the position in S as each card's number, so a card reads the same in every target.
  const indexed = results.map((result, index) => ({result, index}));
  const inScope = indexed.filter(({result}) => !isOtherDocument(result));
  const otherDocument = indexed.filter(({result}) => isOtherDocument(result));
  // Statistics cover only the target being viewed: an instruction that S addresses to
  // another document is not a failed comparison here.
  for (const [value,label] of [[inScope.length,'Chỉ dẫn thuộc đích này'],
    [inScope.filter(({result})=>result.text_diff !== null).length,'Mục đã so sánh chữ'],
    [inScope.filter(({result})=>result.text_diff === null).length,'Mục chưa phân tích được'],
    [otherDocument.length,'Chỉ dẫn thuộc đích khác']]) {
    const stat = node('div',undefined,'stat'); stat.append(node('strong',value),node('span',label)); summary.append(stat);
  }
  const semanticWarnings = new Map((report.warnings || [])
    .filter(w => w.amendment_id && w.stage === 'semantic' && w.code.startsWith('LLM_'))
    .map(w => [w.amendment_id, w.code]));
  if (semanticWarnings.size) {
    const changed = inScope.filter(({result}) => result.text_diff?.changes?.length);
    const completed = changed.filter(({result}) => ['LLM_LIVE_RESULT','LLM_MOCK_RESULT']
      .includes(semanticWarnings.get(result.amendment.amendment_id)) && result.semantic_diff?.coverage?.points?.length > 0);
    const full = completed.filter(({result}) => result.semantic_diff?.coverage?.unexplained_indices?.length === 0);
    const skipped = new Set(['LLM_BUDGET_EXHAUSTED','LLM_CONFIG_MISSING','LLM_NEEDS_SOURCE',
      'LLM_DERIVED_UNSUPPORTED','LLM_INPUT_LIMIT']);
    const processed = changed.filter(({result}) => {
      const code = semanticWarnings.get(result.amendment.amendment_id);
      return code && !skipped.has(code);
    });
    const detail = node('section', undefined, 'report-issue');
    detail.setAttribute('aria-label', 'Độ bao phủ phân tích LLM');
    const mode = [...semanticWarnings.values()].includes('LLM_MOCK_RESULT') ? ' (mô phỏng)' : '';
    detail.append(node('strong', `Phân tích LLM${mode}: ${processed.length}/${changed.length} mục có thay đổi chữ đã xử lý`),
      node('p', `Phủ đủ vùng thay đổi: ${full.length} · Phủ một phần: ${completed.length - full.length} · Chưa có giải thích đạt kiểm tra nguồn: ${changed.length - completed.length}`, 'meta'),
      node('p', 'Số liệu phản ánh độ bao phủ trích dẫn Text Diff. Nhận định ngữ nghĩa vẫn cần người rà soát kiểm tra.', 'source'));
    meta.append(detail);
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
  else if (!inScope.length) addIssue(items,{message:'Không có chỉ dẫn nào của S áp dụng cho đích này. Các chỉ dẫn đã ghi nhận đều thuộc văn bản đích khác, xem mục thu gọn bên dưới.'});
  const rows = inScope.map(({result,index}) => {
    const element = renderItem(result,report.warnings || [],identities,index);
    const target = state.lookup?.targets?.find(t=>t.target_id === state.activeDiffTargetId);
    const changedV1 = result.text_diff?.changes?.length && result.amendment.before_text
      && result.amendment.evidence?.some(e=>e.document_id === 'v1' && e.quote);
    if (target && changedV1 && state.config?.semantic_b_enabled) {
      element.append(renderSemanticB(target,{interactive:true,amendmentId:result.amendment.amendment_id}));
    }
    items.append(element);
    return {element, operation:result.amendment.operation, needsReview:requiresReview(result)};
  });
  if (rows.length) mountReviewerWorkbench({container:items,rows});
  const viewedTarget = state.lookup ? state.activeDiffTargetId : null;
  const unresolvedHere = [], unresolvedElsewhere = [];
  for (const item of state.lookup?.unresolved_amendments || []) {
    // An entry with an operation is already a card: above for this target, in the folded
    // block below for another one. Only entries without a card are listed separately.
    if (!item.target_id) unresolvedHere.push(item);
    else if (item.amendment_id) continue;
    else if (item.target_id === viewedTarget) unresolvedHere.push(item);
    else unresolvedElsewhere.push(item);
  }
  if (otherDocument.length || unresolvedElsewhere.length) {
    items.append(renderOtherDocumentBlock(otherDocument, unresolvedElsewhere, report.warnings || [], identities, viewedTarget));
  }

  // S-level instructions with no target yet stay visible in every target for review.
  if (unresolvedHere.length) {
    const unresolvedWrap = node('details', undefined, 'unresolved-s-block');
    unresolvedWrap.open = true;
    unresolvedWrap.append(node('summary', `${unresolvedHere.length} chỉ dẫn trong S chưa xác định được đích hoặc chưa đối chiếu được (giữ nguyên cùng lý do)`));
    for (const item of unresolvedHere) {
      const box = node('div', undefined, 'report-issue');
      const label = [item.target_id, item.target_locator].filter(Boolean).join(' · ');
      if (label) box.append(node('strong', label));
      box.append(node('p', item.detail || item.reason || 'Chưa phân giải được chỉ dẫn.', 'review-reason'));
      if (item.instruction) sourceInstructions(box, [item.instruction]);
      unresolvedWrap.append(box);
    }
    items.append(unresolvedWrap);
  }



  if (!state.lookup?.analysis_id && reportHasTextDiff(report)) renderSinglePairConclusion(report);
  selectStep(activeStep);
  if (autoSwitch) {
    selectStep('diff',{focus:true});
  }
  $('#download-json').disabled = state.busy;
  rememberAnalysis();
}

function isOtherDocument(result) {
  return result?.amendment?.applicability === 'OTHER_DOCUMENT';
}

// Instructions S addresses to another document, folded away from the target being viewed.
// Their cards keep their operation ids, so a jump from the conclusion can still open them.
function renderOtherDocumentBlock(results, unresolved, warnings, identities, viewedTarget) {
  const block = node('details', undefined, 'other-target-block');
  const total = results.length + unresolved.length;
  block.append(node('summary', `${total} chỉ dẫn thuộc văn bản đích khác · không tính là lỗi đối chiếu của đích này`));
  block.append(node('p', 'S có các chỉ dẫn sửa văn bản khác với V1 đang xem'
    + (viewedTarget ? ` (${viewedTarget})` : '')
    + '. Chúng được đối chiếu khi chọn đúng văn bản đích đó ở thanh chọn đích phía trên, nên ở đây chỉ được liệt kê để tra cứu.',
    'review-reason'));
  // The linker stores document numbers in lower case; match targets regardless of case.
  const sameNumber = (a, b) => String(a || '').toLowerCase() === String(b || '').toLowerCase();
  const groups = new Map();
  const groupOf = name => {
    const target = name ? (state.lookup?.targets || []).find(t => sameNumber(t.target_id, name) || sameNumber(t.document_number, name)) : null;
    const key = String(target?.document_number || name || 'Văn bản khác chưa rõ số hiệu');
    if (!groups.has(key.toLowerCase())) groups.set(key.toLowerCase(), {name: key, target, results: [], unresolved: []});
    return groups.get(key.toLowerCase());
  };
  for (const entry of results) groupOf(entry.result.amendment.target_document).results.push(entry);
  for (const item of unresolved) groupOf(item.target_id).unresolved.push(item);
  for (const group of groups.values()) {
    const {name, target} = group;
    const section = node('section', undefined, 'other-target-group');
    section.append(node('h4', `${name} · ${group.results.length + group.unresolved.length} chỉ dẫn`));
    if (target) {
      const open = node('button', `Xem đối chiếu của ${target.document_number} →`, 'secondary compact-btn');
      open.type = 'button';
      open.addEventListener('click', () => switchDiffTarget(target));
      section.append(open);
    }
    group.results.forEach(({result, index}) => section.append(renderItem(result, warnings, identities, index)));
    for (const item of group.unresolved) {
      const box = node('div', undefined, 'report-issue');
      const label = [item.target_id, item.target_locator].filter(Boolean).join(' · ');
      if (label) box.append(node('strong', label));
      box.append(node('p', item.detail || item.reason || 'Chưa phân giải được chỉ dẫn.', 'review-reason'));
      if (item.instruction) sourceInstructions(box, [item.instruction]);
      section.append(box);
    }
    block.append(section);
  }
  return block;
}

function showReport(report, {withContext = true, autoSwitch = true, targetId = null} = {}) {
  message();
  renderReport(report, {autoSwitch, targetId});
  window.dispatchEvent(withContext ? new CustomEvent('pocs:report', {detail:{comparison_id:report.comparison_id}})
    : new Event('pocs:clear-report'));
}

function jumpToDiffEvidence({targetId = null, targetNumber = null, amendmentId = null, locator = null, label = ''}, trigger) {
  $('#analysis-conclusion-content .jump-error')?.remove();
  const targets = state.lookup?.targets || [];
  let chosenTarget = null;
  if (targets.length) {
    chosenTarget = targets.find(t => targetId ? t.target_id === targetId : targetNumber && t.document_number === targetNumber);
    if (!chosenTarget && (targetId || targetNumber)) {
      const warning = node('p', 'Không tìm thấy đúng văn bản đích của dẫn chứng.', 'message error jump-error');
      warning.setAttribute('role', 'alert');
      trigger.after(warning);
      return;
    }
    chosenTarget ||= targets.find(t => reportHasTextDiff(t.report)) || targets[0];
  }
  state.returnToConclusion = {
    trigger,
    scrollY: window.scrollY,
    label: label || [targetNumber || targetId, locator].filter(Boolean).join(' · '),
  };
  if (chosenTarget) {
    state.activeDiffTargetId = chosenTarget.target_id;
    if (chosenTarget.report) {
      renderReport(chosenTarget.report, {autoSwitch: false, targetId: chosenTarget.target_id});
    } else {
      renderEmptyTargetDiff(chosenTarget);
    }
  } else {
    renderDiffReturnBar();
  }
  selectStep('diff',{focus:true});

  // A single-pair summary links to the report as a whole.
  if (!amendmentId && !locator) return;
  const cards = Array.from(document.querySelectorAll('#report-items article.result-card'));
  cards.forEach(c => c.classList.remove('jump-highlight'));
  let matchCard = null;
  if (amendmentId) {
    matchCard = cards.find(c => c.dataset.amendmentId === amendmentId);
  }
  const wanted = locatorKey(locator);
  if (!amendmentId && wanted) {
    const matches = cards.filter(c => locatorKey(c.dataset.targetLocator) === wanted);
    if (matches.length === 1) matchCard = matches[0];
  }
  if (matchCard) {
    // A card folded under "thuộc văn bản đích khác" must be opened before it can be shown.
    for (let folded = matchCard.closest('details'); folded; folded = folded.parentElement?.closest('details')) {
      folded.open = true;
    }
    matchCard.classList.add('jump-highlight');
    matchCard.tabIndex = -1;
    matchCard.focus({preventScroll:true});
    matchCard.scrollIntoView({block:'start'});
    return;
  }
  // Never fall back to the first card: that would show evidence of another operation
  // as if it belonged to this statement.
  const warning = node('p', 'Chưa xác định được thao tác tương ứng với nhận định này'
    + (label ? ` (${label})` : '') + '. Hãy kiểm tra danh sách bên dưới.', 'message error');
  warning.setAttribute('role', 'alert');
  $('#diff-return-bar').append(warning);
}

// Read a provision address written in either order into one comparable key, so
// "điểm a khoản 1 Điều 6" and "Điều 6 / khoản 1 / điểm a" compare equal.
function locatorKey(text) {
  const source = String(text || '');
  const article = /Điều\s+(\d+[a-zđ]?)/i.exec(source)?.[1];
  if (!article) return '';
  const clause = /khoản\s+(\d+[a-zđ]?)/i.exec(source)?.[1] || '';
  const point = /điểm\s+(\d+\.\d+|[a-zđ]\d*)\b/i.exec(source)?.[1] || '';
  return [article, clause, point].join('/').toLowerCase();
}

function makeJumpToDiffButton(opts) {
  const btn = node('button', 'Xem đối chiếu trước – sau →', 'secondary compact-btn jump-diff-btn');
  btn.type = 'button';
  btn.addEventListener('click', () => jumpToDiffEvidence(opts, btn));
  return btn;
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

const analysisSession = globalThis.crypto?.randomUUID?.().replaceAll('-', '');
const stages = {
  PREPARING: 'Kiểm tra hồ sơ', READING: 'Đọc S và V1', LINKING: 'Xác định điều khoản',
  TEXT: 'So sánh chữ', TEXT_READY: 'Đã so sánh chữ', STARTING: 'Chuẩn bị LightRAG',
  REUSE: 'Kiểm tra chỉ mục đã có', INDEX: 'Lập chỉ mục LightRAG', CONTEXT: 'Chuẩn bị ngữ cảnh',
  RETRIEVE: 'Truy xuất nguồn', MEANING: 'Phân tích ngữ nghĩa', SCORING: 'Đánh giá mức tác động',
  GRAPH: 'Đối chiếu nguồn đồ thị', CLEANUP: 'Dọn chỉ mục tạm', SUMMARY: 'Tổng hợp thay đổi trực tiếp',
  INDIRECT: 'Kiểm tra tác động gián tiếp'
};

function showEarlyDiff(panel, status) {
  panel.append(node('h3', 'Xem trước đối chiếu chữ · ' + status.preview.length + '/' + status.diff_count + ' mục'));
  panel.append(node('p', 'Phân tích vẫn đang chạy. Kết luận và bằng chứng sẽ có trong báo cáo cuối.', 'stage-note'));
  status.preview.forEach((item, index) => {
    const row = node('details');
    row.open = index === 0;
    const grid = node('div', undefined, 'diff-grid');
    grid.append(pane('V1 · Trước sửa đổi', item.before ?? 'Bổ sung mới', item.changes, 'old'),
      pane('Sau sửa đổi · Theo chỉ dẫn S', item.after ?? 'Bãi bỏ', item.changes, 'new'));
    row.append(node('summary', item.id + ' · ' + item.changes.length + ' vùng thay đổi'), grid);
    panel.append(row);
  });
}

async function comparisonRequest(path, options) {
  if (!state.config?.semantic_progress_enabled || !globalThis.crypto?.randomUUID) {
    return requestJson(path, options);
  }
  const token = crypto.randomUUID().replaceAll('-', '');
  const initialText = $('#processing-stage')?.textContent || '';
  const panel = node('section', undefined, 'early-diff');
  panel.hidden = true;
  $('#processing').after(panel);
  const start = performance.now();
  const headers = {'X-POCS-Session': analysisSession};
  let stopped = false, timer;
  const poll = async () => {
    if (stopped || options.signal.aborted) return;
    try {
      const response = await fetch(`/api/demo/semantic-progress/${token}`, {signal: options.signal, headers});
      if (response.ok && !stopped) {
        const status = await response.json();
        if (stopped || options.signal.aborted) return;
        if (status.preview?.length && panel.hidden) {
          showEarlyDiff(panel, status);
          panel.hidden = false;
          headers['X-POCS-Preview'] = 'received';
          $('#processing').scrollIntoView({block:'nearest'});
        }
        const elapsed = Math.floor((performance.now() - start) / 1000) + ' giây · ';
        const reuse = status.reused ? 'Dùng lại chỉ mục · ' : '';
        if (stages[status.phase]) {
          const detail = status.phase === 'INDEX' ? ' · ' + (status.indexed + (status.batch_done || 0)) + '/' + status.chunks + ' đoạn đã xác nhận'
            : status.phase === 'RETRIEVE' ? ' · mục ' + status.step + '/' + status.total : '';
          const label = status.reused && status.phase === 'INDEX' ? stages.REUSE : stages[status.phase];
          processStage(elapsed + reuse + label + detail);
        }
        if (status.phase === 'SEMANTIC') {
          processStage(elapsed + reuse + ` LLM: ${status.finished}/${status.scheduled} mục đã xử lý · ${status.eligible} mục đủ điều kiện · ${status.verified} có giải thích kèm trích dẫn khớp nguồn · `
            + (status.retry_total ? ` Đang thử lại ${status.retried}/${status.retry_total} mục.` : ''));
        }
      }
    } catch { /* The comparison response remains authoritative. */ }
    if (!stopped && !options.signal.aborted) timer = setTimeout(poll, 1000);
  };
  try {
    const pending = requestJson(path, {...options, headers: {...headers, 'X-POCS-Progress-ID': token}});
    timer = setTimeout(poll, 300);
    return await pending;
  } finally {
    stopped = true;
    panel.remove();
    clearTimeout(timer);
    processStage(initialText);
  }
}

async function compareFiles(base, signal) {
  validateFiles({...state,v1:[base]});
  const data = new FormData();
  data.append('doc_v1',base);
  data.append('doc_s',state.s[0]);
  for (const file of state.references) data.append('reference_files',file);
  const report = await comparisonRequest('/api/compare',{method:'POST',body:data,signal});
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
  forgetAnalysis();
  state.activeDiffTargetId = null;
  state.returnToConclusion = null;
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
    details.append(node('p',(source.source_refs || []).join(', '),'source'),node('blockquote',source.quote));
  }
  parent.append(details);
}

function selectTargetAction(text, action) {
  const actionButton = node('button',text,'secondary');
  actionButton.type = 'button';
  actionButton.dataset.lookupAction = '';
  actionButton.disabled = state.busy;
  actionButton.addEventListener('click', event => {if (!state.busy) action(event);});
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


const reviewStates = ['PENDING', 'AGREE', 'REJECT'];
const reviewLabels = {PENDING: 'Chưa có kết luận', AGREE: 'Đồng ý', REJECT: 'Từ chối'};
const reviewMarks = {PENDING: '', AGREE: '✓', REJECT: '×'};

function paintReviewDecision(button, status) {
  button.dataset.reviewState = status;
  button.textContent = reviewMarks[status];
  button.title = reviewLabels[status];
  button.setAttribute('aria-label', `Ý kiến người dùng: ${reviewLabels[status]}. Bấm để đổi.`);
}

function reviewActionsBlocked() {
  return state.busy || state.reviewSaving || state.reportExporting;
}

function syncReviewActions() {
  document.querySelectorAll('.claim-review-toggle, .review-report-download').forEach(button => {
    button.disabled = reviewActionsBlocked() || Boolean(state.expired && button.dataset.serverBound);
  });
}

function reviewControl(claim, report) {
  const button = node('button', '', 'claim-review-toggle');
  button.type = 'button';
  button.dataset.claimId = claim.claim_id;
  button.dataset.serverBound = 'true';
  button.disabled = reviewActionsBlocked() || state.expired;
  paintReviewDecision(button, report.review_decisions?.[claim.claim_id] || 'PENDING');
  const error = node('p', '', 'review-reason');
  error.setAttribute('role', 'status');
  error.hidden = true;
  button.addEventListener('click', async () => {
    if (state.expired || reviewActionsBlocked() || state.lookup?.analysis_id !== report.analysis_id) return;
    const target = report.targets.find(t => t.target_id === claim.target_id);
    const comparisonId = target?.report?.comparison_id;
    if (!comparisonId) return;
    const matching = () => Array.from(document.querySelectorAll('.claim-review-toggle'))
      .filter(el => el.dataset.claimId === claim.claim_id);
    const status = reviewStates[(reviewStates.indexOf(button.dataset.reviewState) + 1) % reviewStates.length];
    state.reviewSaving = true;
    syncReviewActions();
    error.hidden = true;
    try {
      const response = await requestJson(`/api/demo/analyses/${encodeURIComponent(report.analysis_id)}/review-decisions`, {
        method: 'PATCH', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({claim_id: claim.claim_id, comparison_id: comparisonId, status})
      });
      const current = state.lookup?.targets?.find(t => t.target_id === claim.target_id);
      if (state.lookup?.analysis_id === report.analysis_id && current?.report?.comparison_id === comparisonId) {
        const decisions = {...state.lookup.review_decisions};
        const savedStatus = response.review_decisions[claim.claim_id] || 'PENDING';
        if (savedStatus === 'PENDING') delete decisions[claim.claim_id];
        else decisions[claim.claim_id] = savedStatus;
        state.lookup.review_decisions = decisions;
        report.review_decisions = decisions;
        matching().forEach(el => paintReviewDecision(el, savedStatus));
      }
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      state.reviewSaving = false;
      syncReviewActions();
    }
  });
  return {button, error};
}

function renderDirectSummary(container, direct, report) {
  if (!direct) return;
  const block = node('section', null, 'direct-s-conclusion');
  block.append(node('h3', 'Kết luận thay đổi trực tiếp của S'));
  const stats = direct.statistics;
  block.append(node('p', `S đã được đối chiếu với ${stats.targets_with_diff}/${stats.target_count} văn bản đích. Có ${stats.changed} vị trí thay đổi trong ${stats.compared} vị trí đã đối chiếu.`, 'meta'));
  const incomplete = stats.semantic_partial + stats.semantic_unexplained + stats.rule_only;
  if (stats.unresolved_instructions || stats.targets_with_diff < stats.target_count || incomplete) {
    block.append(node('p', `Kết luận hiện tại phản ánh phần đã đối chiếu. Còn ${stats.unresolved_instructions} chỉ dẫn chưa xử lý và ${incomplete} vị trí chưa có giải thích LLM đầy đủ.`, 'review-reason'));
  }
  const operationText = Object.entries(stats.operations || {}).map(([key, count]) => `${operations[key] || key}: ${count}`);
  const groupText = Object.entries(stats.groups || {}).sort((a,b) => b[1] - a[1]).map(([key, count]) => `${groups[key] || key}: ${count}`);
  const levelText = Object.entries(stats.levels || {}).map(([key, count]) => `${impactLevels[key] || 'Chưa xác định'}: ${count}`);
  const proposalText = Object.entries(stats.proposed_levels || {}).map(([key, count]) => `${impactLevels[key] || key}: ${count}`);
  const renderStatements = (parent, result) => {
    if (!result?.statements?.length) {
      parent.append(node('p', 'Chưa có nhận định đủ nguồn để tổng hợp.', 'review-reason'));
      return;
    }
    const source = result.state === 'SUMMARIZED' ? 'LLM lựa chọn từ các nhận định bước 2'
      : result.state === 'FALLBACK' ? 'Tổng hợp cục bộ do không thể dùng LLM' : 'Tổng hợp cục bộ';
    const candidateNote = result.candidate_count != null && result.candidate_count < result.claim_count
      ? ` · ${result.candidate_count} ứng viên từ kết luận từng đích` : '';
    parent.append(node('p', `${source} · ${result.statements.length}/${result.claim_count} nhận định đủ điều kiện${candidateNote}`, 'source'));
    for (const claim of result.statements) {
      const entry = node('div', null, 'semantic-aspect');
      const heading = node('div', null, 'claim-review-heading');
      const review = reviewControl(claim, report);
      heading.append(node('strong', [claim.target_id, claim.locator, groups[claim.group] || claim.group].filter(Boolean).join(' · ')), review.button);
      entry.append(heading, node('p', claim.text), review.error);
      if (claim.affected_party) entry.append(node('p', `Chủ thể: ${claim.affected_party}`));
      if (claim.significance) entry.append(node('p', `Mức tác động theo rubric: ${impactLevels[claim.significance]}`));
      else if (proposedImpact[claim.proposed_impact]) entry.append(node('p', `Mức tác động LLM đề xuất: ${proposedImpact[claim.proposed_impact]}`));
      if (claim.needs_review) entry.append(node('p', 'Cần rà soát', 'review-reason'));
      entry.append(makeJumpToDiffButton({targetId: claim.target_id, amendmentId: claim.amendment_id,
        locator: claim.locator, label: `${claim.target_id} · ${claim.locator}`}));
      parent.append(entry);
    }
  };
  block.append(node('h4', 'Kết luận chung về S'));
  renderStatements(block, direct.conclusion);
  block.append(node('h4', 'Kết luận theo từng văn bản đích'));
  for (const target of direct.targets || []) {
    const detail = node('details');
    detail.append(node('summary', `${target.target_id} · ${target.statistics.compared} vị trí đã đối chiếu`));
    renderStatements(detail, target);
    block.append(detail);
  }
  if (direct.pending_targets?.length) {
    const pending = node('details');
    pending.append(node('summary', `${direct.pending_targets.length} văn bản đích chưa có kết quả`));
    for (const target of direct.pending_targets) pending.append(node('p', `${target.target_id} · ${target.reason || 'Cần chọn hoặc bổ sung V1'}`));
    block.append(pending);
  }
  const details = node('details', null, 'direct-conclusion-statistics');
  details.append(node('summary', 'Số liệu và độ bao phủ phân tích'),
    node('p', `LLM đầy đủ: ${stats.semantic_full} · Một phần: ${stats.semantic_partial} · Chỉ quy tắc: ${stats.rule_only} · Chưa giải thích: ${stats.semantic_unexplained}`),
    node('p', `${stats.needs_review} vị trí cần người rà soát.`));
  if (operationText.length) details.append(node('p', 'Thao tác — ' + operationText.join(' · ')));
  if (groupText.length) details.append(node('p', 'Nhóm thay đổi (số vị trí) — ' + groupText.join(' · ')));
  if (levelText.length) details.append(node('p', 'Mức tác động theo rubric — ' + levelText.join(' · ')));
  if (proposalText.length) details.append(node('p', 'Mức LLM đề xuất theo vị trí cần rà — ' + proposalText.join(' · ')));
  block.append(details);
  container.append(block);
}

function renderSinglePairConclusion(report) {
  const panel = $('#analysis-conclusion-content');
  if (!panel) return;
  panel.replaceChildren();
  const comparedPositions = (report.results || []).filter(r => r.text_diff !== null).length;
  const unresolvedPositions = (report.results || []).filter(r => r.text_diff === null).length;
  const card = node('section', null, 'result-card');
  card.append(
    node('h3', 'Kết luận & kiểm tra đối chiếu trực tiếp V1 – S'),
    node('p', `V1: ${report.base_document?.filename || ''} · S: ${report.amendment_document?.filename || ''}`, 'source'),
    node('p', `Tổng kết số liệu đã xác định: ${comparedPositions} vị trí đã đối chiếu chữ · 1 văn bản đích trực tiếp · ${unresolvedPositions} vị trí chưa đối chiếu được.`, 'meta'),
    node('p', 'Trạng thái chưa phân tích quan hệ: chế độ đối chiếu trực tiếp một cặp V1 – S chưa chạy rà soát tác động gián tiếp trên đồ thị kho (không đồng nghĩa văn bản không có tác động).', 'review-reason')
  );
  card.append(makeJumpToDiffButton({label: 'Quay lại đối chiếu V1 – S'}));
  card.append(selectTargetAction('Tải báo cáo JSON ↓', () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json;charset=utf-8'}));
    const link = node('a');
    link.href = url;
    link.download = `pocs-${report.comparison_id}.json`;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }));
  panel.append(card);
}

const semanticBIssues = {
  V1_OUTSIDE_INDEX_SCOPE: 'Bản V1 này không khớp duy nhất với một văn bản trong kho đã lập chỉ mục.',
  V1_CHANGED_SOURCE_REQUIRED: 'Chưa có đoạn trước sửa đổi có nguồn để tìm văn bản B.',
  CORPUS_SNAPSHOT_MISMATCH: 'Dữ liệu kho đã thay đổi. Không dùng kết quả cũ để xác minh nguồn.',
  DOCUMENT_GRAPH_NOT_BUILT: 'Chưa nạp đồ thị. Bạn vẫn xem được bản trước–sau.',
  RETRIEVAL_EMPTY_UNCONFIRMED: 'Lượt tìm chưa có kết quả truy xuất xác minh được.',
  DEMO_BUSY: 'Kho đang xử lý lượt khác. Thử lại sau.',
  SEMANTIC_B_INDEX_REQUIRED: 'Chưa có kho LightRAG ghim để tìm thêm ứng viên tương đồng.',
  GROQ_UPSTREAM_UNAVAILABLE: 'Nhà cung cấp không phản hồi. Bản đối chiếu trước–sau vẫn được giữ.',
};

function appendImpactAssessment(row, candidate) {
  if (candidate.assessment) {
    const assessment = candidate.assessment;
    const statuses = {POTENTIALLY_AFFECTED:'Có thể bị ảnh hưởng', NOT_AFFECTED:'Chưa thấy tác động',
      CONFLICT:'Có dấu hiệu mâu thuẫn', INSUFFICIENT_EVIDENCE:'Chưa đủ căn cứ'};
    row.append(node('strong', 'Đề xuất cần rà soát · ' + statuses[assessment.status]),
      node('p', assessment.reason || assessment.issue));
    if (assessment.temporal_scope) {
      const timing = {UNKNOWN:'Chưa đủ mốc hiệu lực', OUTSIDE_REPORTED_DATES:'Ngoài khoảng hiệu lực theo danh mục',
        WITHIN_REPORTED_DATES:'Trong khoảng thời gian đã ghi nhận'};
      row.append(node('p', timing[assessment.temporal_scope], 'source'));
    }
    if (assessment.quote_change) row.append(node('blockquote', assessment.quote_change));
    if (assessment.quote_b) row.append(node('blockquote', assessment.quote_b));
    if (assessment.severity !== 'UNKNOWN') row.append(node('p', 'Mức đề xuất · ' + impactLevels[assessment.severity]));
  }
}

function renderSemanticB(target, {interactive = false, amendmentId = null} = {}) {
  const latest = target.semantic_b_searches?.[amendmentId || '__default__'] || target.semantic_b_search;
  const search = latest && (amendmentId === null || latest.amendment_id === amendmentId) ? latest : null;
  const panel = node('section',undefined,'semantic-b-panel report-issue');
  panel.tabIndex = -1;
  panel.dataset.semanticBTarget = target.target_id;
  panel.dataset.semanticBAmendment = amendmentId || '';
  panel.append(node('h4','Văn bản liên quan đến phần V1 bị sửa'),
    node('p','Cạnh có hai nguồn khác với ứng viên tương đồng LightRAG. Cả hai đều không xác nhận tác động pháp lý.','source'));
  if (!state.config?.semantic_b_retrieval_enabled) {
    panel.append(node('p','Cần gắn chỉ mục LightRAG đã kiểm tra để tìm ứng viên tương đồng; vẫn có thể kiểm tra cạnh đồ thị.','source'));
  }
  const history = search?.history || target.provision_histories?.[amendmentId];
  if (history) {
    panel.append(node('p', history.reason, 'source'));
    if (history.text_before_s) {
      panel.append(node('strong', 'Nội dung trước S dựng thử từ chuỗi sửa đổi, cần xác minh'),
        node('blockquote', history.text_before_s));
    }
    for (const link of history.links) {
      panel.append(node('p', link.number + ' · ' + (link.effective_date || 'Chưa rõ ngày hiệu lực')),
        node('blockquote', link.evidence.quote));
    }
  }
  if (search?.seed) panel.append(node('p','Điểm xuất phát: ' + search.seed.number + ' · ' + search.seed.locator,'source'));
  if (search?.search_scope === 'FIRST_ELIGIBLE_AMENDMENT') panel.append(node('p','Lượt tìm mặc định chỉ xét thao tác đầu tiên đủ điều kiện. Chọn từng thao tác để rà thêm.','source'));
  if (search?.issue) panel.append(node('p',semanticBIssues[search.issue] || ('Chưa truy xuất được: ' + search.issue),'review-reason'));
  if (search?.state === 'NO_CANDIDATE') {
    panel.append(node('p','Không tìm được B trong các đoạn đã lập chỉ mục. Không suy ra là không có tác động.'));
  }
  if (search) {
    panel.append(node('h5','Cạnh đồ thị đã kiểm chứng'));
    const edges = search.verified_graph_edges || [];
    if (!edges.length) panel.append(node('p','Chưa có cạnh đã kiểm chứng khớp đoạn V1 này.','source'));
    for (const edge of edges) {
      const row = node('details');
      row.append(node('summary',edge.number + ' · ' + (edge.rule_id || 'Đồ thị')));
      const directions = {B_DEPENDS_ON_V1:'B phụ thuộc vào V1', V1_DEPENDS_ON_B:'V1 phụ thuộc vào B', DIRECTION_NOT_ESTABLISHED:'Chưa xác định chiều phụ thuộc'};
      if (edge.dependent_source) appendImpactAssessment(row, edge.dependent_source);
      if (edge.dependency_role) row.append(node('p',directions[edge.dependency_role],'source'));
      if (edge.semantic_basis) row.append(node('p',edge.semantic_basis === 'EXPLICIT_OPERATIVE_DEPENDENCY' ? 'Phụ thuộc có dẫn chiếu' : 'Quan hệ từ quy tắc thuộc tính','source'));
      for (const e of edge.evidence) row.append(
        node('p',e.source_refs.join(', ') + ' · SHA-256 ' + e.version_sha256,'source'),
        node('blockquote',e.quote));
      panel.append(row);
    }
    for (const path of search.second_hop_reviews || []) {
      const row = node('details');
      row.append(node('summary', 'Tầng 2 cần rà soát · ' + (path.number || path.document_id)),
        node('p', 'Qua ' + path.via + ' · ' + path.edge_ids.join(' → ')));
      for (const evidence of path.evidence) row.append(node('blockquote', evidence.quote));
      panel.append(row);
    }
    if (search.incoming_references?.length) {
      const refs = node('details');
      refs.append(node('summary', 'Dẫn chiếu đến V1 cần kiểm tra phạm vi · ' + search.incoming_references.length));
      for (const ref of search.incoming_references) {
        refs.append(node('strong', ref.number || ref.document_id), node('blockquote', ref.evidence[0].quote));
      }
      panel.append(refs);
    }
    panel.append(node('h5','Ứng viên LightRAG'));
  }
  for (const b of search?.candidates || []) {
    const row = node('details');
    row.append(node('summary',b.number + ' · ' + b.source_refs.join(', ')),
      node('blockquote',b.quote),node('p',b.assessment ? 'Nguồn khớp bản chụp. Cần xác minh phiên bản và hiệu lực.' : 'Nguồn khớp bản chụp; mức độ liên quan chưa được đánh giá.','source'));
    appendImpactAssessment(row, b);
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
  if (interactive && !state.expired && state.config?.semantic_b_enabled && (!search || search.state === 'UNAVAILABLE')) {
    const label = amendmentId ? 'Tìm văn bản liên quan' : state.config.semantic_b_retrieval_enabled
      ? 'Truy xuất V1 → B qua LightRAG' : 'Kiểm tra cạnh có nguồn trong đồ thị';
    panel.append(selectTargetAction(label,()=>{if (!reviewActionsBlocked()) runRequest(async signal=>{
      const analysisId = state.lookup?.analysis_id;
      const comparisonId = target.report?.comparison_id;
      if (!analysisId || !comparisonId) return;
      processStage('Đang tìm văn bản B từ phần V1 bị sửa.');
      const updated = await requestJson('/api/demo/analyses/' + encodeURIComponent(analysisId) + '/semantic-b',
        {method:'POST',signal,headers:{'Content-Type':'application/json'},
          body:JSON.stringify({target_id:target.target_id,comparison_id:comparisonId,amendment_id:amendmentId})});
      const current = state.lookup?.targets.find(item=>item.target_id === target.target_id);
      if (state.lookup?.analysis_id !== analysisId || current?.report?.comparison_id !== comparisonId) return;
      state.lookup = updated;
      message();
      renderTargets();
      const diff = activeStep === 'diff' && state.activeDiffTargetId === target.target_id;
      if (diff) renderReport(current.report,{targetId:target.target_id});
      const area = diff ? '#report-items' : '#target-lookup';
      const restored = [...document.querySelectorAll(area + ' [data-semantic-b-target]')]
        .find(item=>item.dataset.semanticBTarget === target.target_id && item.dataset.semanticBAmendment === (amendmentId || ''));
      restored?.focus();
    });}));
  }
  return panel;
}

function renderRecovery(container, report) {
  if (!report.unresolved_amendments.length) return;
  const box = node('section',null,'report-issue warning recovery-checklist');
  box.append(node('h4','Việc cần làm để hoàn tất rà soát'),
    node('p','Xử lý riêng từng đích. Kết quả đã đối chiếu ở các đích khác vẫn được giữ.'));
  const byTarget = new Map();
  for (const item of report.unresolved_amendments) {
    const id = item.target_id || '';
    if (!byTarget.has(id)) byTarget.set(id, []);
    byTarget.get(id).push(item);
  }
  for (const [id, pending] of byTarget) {
    const target = report.targets.find(t=>t.target_id === id);
    const row = node('details');
    row.append(node('summary',(id || 'Chưa xác định văn bản đích') + ' · ' + pending.length + ' mục'),
      node('p', !id ? 'Kiểm tra S có nêu đủ số hiệu và điều khoản không.'
        : target?.report ? 'Kiểm tra chỉ dẫn S và bản V1; chỉ chạy lại đích này khi có căn cứ tốt hơn.'
        : target?.candidates?.length ? 'Kiểm tra ứng viên rồi xác nhận V1 cho đích này.'
        : 'Bổ sung đúng file V1 cho đích này.'));
    for (const item of pending) {
      row.append(node('p',[item.target_locator,item.detail || item.reason].filter(Boolean).join(' · '),'review-reason'));
      if (item.instruction?.quote) row.append(node('blockquote',item.instruction.quote));
    }
    if (id) row.append(selectTargetAction('Mở thẻ ' + id,()=>{
      selectStep('documents',{focus:true});
      const card = [...document.querySelectorAll('#target-lookup [data-target-id]')].find(e=>e.dataset.targetId === id);
      const heading = card?.querySelector('h4');
      if (heading) {heading.tabIndex = -1; heading.focus(); card.scrollIntoView({block:'start'});}
    }));
    box.append(row);
  }
  container.append(box);
}

function renderAnalysisSummary(panel, report) {
  const summary = node('section',null,'result-card');
  const comparedPositions = (report.targets || []).reduce(
    (acc, t) => acc + ((t.report?.results || []).filter(r => r.text_diff !== null).length),
    0
  );
  const unresolvedCount = (report.unresolved_amendments || []).length;
  const isPartialCoverage = report.coverage.targets_with_diff < report.coverage.target_count
    || unresolvedCount > 0
    || report.coverage.indirect_analysis !== 'COMPLETE';

  summary.append(
    node('h3','Báo cáo tổng hợp văn bản S'),
    node('p',report.amendment_document.filename,'source'),
    node('p',(labels[report.status] || report.status) + ' · ' + report.coverage.targets_with_diff
      + '/' + report.coverage.target_count + ' đích có kết quả so sánh')
  );
  if (isPartialCoverage) {
    summary.append(node('p','Lưu ý phạm vi: kết quả hiện tại mới phản ánh các đích và phạm vi đã đối chiếu được; không diễn đạt kết quả một phần thành đã phân tích hết toàn bộ S.','review-reason'));
  }
  if (report.direct_conclusion) renderDirectSummary(summary, report.direct_conclusion, report);
  else summary.append(node('p', `${comparedPositions} vị trí đã đối chiếu chữ.`,'meta'));
  renderRecovery(summary, report);
  const modeText = state.config?.semantic_mode
    ? ({LLM_LIVE: 'LLM thật', LLM_MOCK: 'LLM mô phỏng (mock)', LLM_CONFIG_MISSING: 'Thiếu cấu hình LLM', LOCAL_BASELINE: 'Quy tắc cục bộ'}[state.config.semantic_mode] || state.config.semantic_mode)
    : 'Quy tắc cục bộ';
  summary.append(
    node('p',`Chế độ mô hình: ${modeText}` + (report.coverage.indirect_snapshot_ids?.length ? ` · Mã bản chụp: ${report.coverage.indirect_snapshot_ids.join(', ')}` : ''),'source'),
    node('p',(report.lookup_catalog?.candidate_count ?? report.coverage.catalog_candidates)
      + ' ứng viên trong danh mục tại lúc tìm đích','source'),
    node('p','Truy xuất ngữ cảnh: ' + ({
      NOT_RUN: 'chưa chạy', PARTIAL: 'mới có ở một phần các đích', COMPLETE: 'đã có kết quả ở tất cả đích'
    }[report.coverage.retrieval] || 'chưa rõ') + '.','source'),
    versionLine(report)
  );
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
  if (report.effect_info.length) {
    const effects = node('details');
    effects.append(node('summary','Hiệu lực và chuyển tiếp của S'));
    for (const effect of report.effect_info) {
      effects.append(node('p',effect.applies_to,'source'),node('blockquote',effect.text));
      renderReview(effects,effect.needs_review,effect.review_reason);
    }
    summary.append(effects);
  }
  const docxDownload = selectTargetAction('Tải báo cáo cấp S (DOCX)', async () => {
    if (state.lookup !== report || reviewActionsBlocked()) return;
    state.reportExporting = true;
    syncReviewActions();
    try {
      const response = await fetch(`/api/demo/analyses/${encodeURIComponent(report.analysis_id)}/report.docx`);
      if (!response.ok) throw new Error(`Không tải được báo cáo DOCX (HTTP ${response.status}).`);
      const url = URL.createObjectURL(await response.blob());
      const link = node('a');
      link.href = url;
      link.download = `bao-cao-s-${report.analysis_id}.docx`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      summary.append(node('p', err.message, 'review-reason'));
    } finally {
      state.reportExporting = false;
      syncReviewActions();
    }
  });
  docxDownload.classList.add('review-report-download');
  docxDownload.dataset.serverBound = 'true';
  docxDownload.disabled = reviewActionsBlocked() || state.expired;
  summary.append(docxDownload);
  const jsonDownload = selectTargetAction('Tải báo cáo cấp S (JSON)',()=>{
    if (state.lookup !== report || reviewActionsBlocked()) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
    const link = node('a');
    link.href = url;
    link.download = 'bao-cao-s-' + report.analysis_id + '.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  jsonDownload.classList.add('review-report-download');
  jsonDownload.disabled = reviewActionsBlocked();
  summary.append(jsonDownload);
  summary.append(selectTargetAction('Tải báo cáo HTML',()=>{
    if (state.lookup === report) downloadReviewBrief(report);
  }));
  panel.append(summary);
}

async function openCandidatePreview(target, candidate, trigger) {
  if (state.busy) return;
  const dialog = node('dialog', null, 'candidate-preview');
  const header = node('header', null, 'candidate-preview-header');
  const title = node('h2', `${target.document_number} · ${candidate.filename}`);
  title.id = 'candidate-preview-title';
  dialog.setAttribute('aria-labelledby', title.id);
  const actions = node('div', null, 'candidate-preview-actions');
  const use = node('button', 'Dùng phiên bản này', 'primary');
  use.type = 'button'; use.disabled = true;
  const close = node('button', '×', 'candidate-preview-close');
  close.type = 'button'; close.setAttribute('aria-label', 'Đóng xem văn bản');
  actions.append(use, close); header.append(title, actions);
  const content = node('div', null, 'candidate-preview-content');
  content.setAttribute('aria-label', 'Nội dung văn bản trong kho');
  content.tabIndex = 0;
  content.append(node('p', 'Đang tải văn bản…', 'source'));
  dialog.append(header, content); document.body.append(dialog);
  const controller = new AbortController();
  let confirming = false;
  dialog.addEventListener('close', () => {
    controller.abort(); dialog.remove();
    if (!confirming && trigger?.isConnected) trigger.focus();
  }, {once: true});
  close.addEventListener('click', () => dialog.close());
  use.addEventListener('click', () => {
    confirming = true; dialog.close();
    runRequest(signal => compareTarget(target, candidate, null, signal));
  });
  dialog.showModal();
  close.focus();
  try {
    const preview = await requestJson(`/api/demo/targets/candidates/${encodeURIComponent(candidate.id)}/preview`, {signal: controller.signal});
    if (!dialog.open) return;
    if (preview.preview_available === false) {
      content.replaceChildren(node('p', preview.message || 'Không đọc được nội dung xem trước.', 'review-reason'));
      // The preview endpoint verified the candidate bytes; comparison verifies them again.
      use.disabled = false;
      return;
    }
    content.replaceChildren(node('p', 'Nội dung trích từ bản gốc trong kho, bao gồm đoạn văn và bảng chữ.', 'source'));
    if (preview.preview_truncated) content.append(node('p', 'Bản xem trước đã rút gọn vì vượt giới hạn hiển thị. Tệp gốc vẫn được giữ nguyên.', 'review-reason'));
    for (const block of preview.blocks || []) {
      if (typeof block.text !== 'string' || !block.text.trim()) continue;
      if (block.kind === 'TABLE') content.append(node('pre', block.text, 'candidate-preview-table'));
      else content.append(node('p', block.text, 'candidate-preview-paragraph'));
    }
    if (preview.warnings?.length) {
      const warnings = node('details');
      warnings.append(node('summary', 'Lưu ý khi đọc văn bản'));
      for (const warning of preview.warnings) warnings.append(node('p', warning.message));
      content.append(warnings);
    }
    content.scrollTop = 0; use.disabled = false;
  } catch (err) {
    if (dialog.open) content.replaceChildren(node('p', err.message, 'review-reason'));
  }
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
    if (target.report) card.append(selectTargetAction('Xem báo cáo đích này',()=>showReport(target.report,{withContext:!scoped,targetId:target.target_id})));
    if (target.report) {
      const retrieval = target.retrieval;
      const section = node('details',undefined,'target-context');
      section.append(node('summary','Ngữ cảnh và đoạn nguồn của đích này'));
      if (!retrieval?.retrieval_attempted) {
        section.append(node('p','Chưa truy xuất được ngữ cảnh. Báo cáo trước–sau vẫn có thể xem.'));
        const codes = new Set(['LIGHTRAG_DISABLED', ...(retrieval?.issues || [])]);
        for (const warning of target.report.warnings || []) {
          if (codes.has(warning.code) && warning.message) {
            section.append(node('p', warning.message, 'review-reason'));
          }
        }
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
        selectTargetAction('Dùng phiên bản này',()=>runRequest(signal=>compareTarget(target,candidate,null,signal,{restoreFocus:true}))),
        selectTargetAction('Kiểm tra văn bản', event=>openCandidatePreview(target,candidate,event.currentTarget)));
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
  rememberAnalysis();
}

async function compareTarget(target, candidate, file, signal, {restoreFocus = false} = {}) {
  if (state.expired) {
    message('Lượt cũ đã hết hạn. Dùng nút Tạo lượt mới từ tệp S trước khi đối chiếu tiếp.',true);
    return;
  }
  if (!state.s.length) {
    message('Hãy chọn lại đúng file S của phiên đã khôi phục trước khi đối chiếu thêm V1.', true);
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
      const nextLookup = await comparisonRequest(path,{method:'POST',body:data,signal});
      // Preserve prior target reports if any target wasn't returned or had an error
      if (state.lookup.analysis_id !== nextLookup?.analysis_id || !Array.isArray(nextLookup.targets)) {
        throw new Error('Máy chủ trả báo cáo không khớp lượt đối chiếu.');
      }
      {
        const prevById = new Map(state.lookup.targets.map(t => [t.target_id, t]));
        nextLookup.targets = nextLookup.targets.map(t => {
          const prev = prevById.get(t.target_id);
          if (!t.report && prev?.report) return {...t, report: prev.report, selection: t.selection || prev.selection, source_bindings: t.source_bindings || prev.source_bindings};
          return t;
        });
      }
      state.lookup = nextLookup;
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

function showLookupTiming(started) {
  const title = $('#target-lookup-title');
  const elapsed = node('p', '', 'meta');
  elapsed.id = 'lookup-elapsed';
  title.after(elapsed);
  // Allow a frame for the candidate cards to paint. Do not hold up comparison.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (!elapsed.isConnected) return;
    const ms = Math.round(performance.now() - started);
    elapsed.textContent = 'Thời gian tìm văn bản gốc trên trình duyệt · ' + ms.toLocaleString('vi-VN') + ' ms';
  }));
}

async function findTargets(signal, {autoCompare = false, started = performance.now()} = {}) {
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
  showLookupTiming(started);
  if (autoCompare) {
    for (const target of state.lookup.targets) {
      if (target.status === 'AUTO_MATCH' && target.candidates.length === 1 && !signal.aborted) {
        await compareTarget(target,target.candidates[0],null,signal);
      }
    }
  }
  if (activeStep === 'documents') {
    const title = $('#target-lookup-title');
    title.tabIndex = -1;
    title.focus();
  }
}

$('#compare-form').addEventListener('submit', event => {
  const started = performance.now();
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
  // Only the built-in demo may chain comparison after an exact fixture match.
  else runRequest(signal => findTargets(signal, {started, autoCompare: loadedSamples.has(state.s[0])}));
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
    loadedSamples.add(state.s[0]);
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

function mountSavedAnalyses() {
  const panel = node('details', undefined, 'case-desk');
  panel.append(node('summary', 'Mở phiên đã lưu trên máy chủ'));
  const list = node('div');
  const load = async () => {
    list.replaceChildren(node('p', 'Đang đọc danh sách phiên…'));
    try {
      const response = await requestJson('/api/demo/analyses');
      list.replaceChildren();
      if (!response.analyses.length) list.append(node('p', 'Chưa có phiên đã lưu.'));
      for (const saved of response.analyses) {
        const row = node('p');
        row.dataset.savedAnalysisId = saved.analysis_id;
        row.append(node('span', saved.filename + ' · ' + new Date(saved.updated_at * 1000).toLocaleString('vi-VN') + ' '));
        row.append(selectTargetAction('Mở phiên', async () => {
          if (state.busy || !mayReplaceAnalysis()) return;
          state.v1 = []; state.s = []; state.references = [];
          invalidateInputs(); renderFiles();
          await restoreAnalysis({analysisId:saved.analysis_id, step:'conclusion'});
        }));
        list.append(row);
      }
    } catch (error) { list.replaceChildren(node('p', error.message, 'message error')); }
  };
  panel.append(node('p', 'Báo cáo và bằng chứng được lưu trên máy này. Khi cần chạy lại, nộp S khớp mã băm.'), list);
  panel.addEventListener('toggle', () => { if (panel.open) load(); });
  $('#case-desk-open').append(panel);
}

async function restoreAnalysis(selected = null) {
  if (!state.config?.s_analysis_enabled) return;
  let saved;
  try { saved = selected || JSON.parse(sessionStorage.getItem(ANALYSIS_RESUME_KEY) || 'null'); }
  catch { return; }
  if (!saved || !/^[0-9a-f]{32}$/.test(saved.analysisId || '')) return;
  setBusy(true);
  const remainingMs = ((state.config.deadline_seconds || 300) + 30) * 1000;
  const deadline = Date.now() + remainingMs;
  const signal = AbortSignal.timeout(remainingMs);
  try {
    const path = '/api/demo/analyses/' + encodeURIComponent(saved.analysisId);
    let response = await fetch(path, {cache: 'no-store', signal});
    while (response.status === 409 && Date.now() < deadline) {
      const conflict = await response.clone().json().catch(() => ({}));
      if (conflict.detail?.code !== 'ANALYSIS_BUSY') throw new Error(conflict.detail?.message || 'Chưa khôi phục được phiên đã lưu.');
      message('Phiên trước đang xử lý. Đang chờ kết quả từ máy chủ…');
      await new Promise(resolve => setTimeout(resolve, 2000));
      response = await fetch(path, {cache: 'no-store', signal});
    }
    if (response.status === 404) {
      forgetAnalysis();
      message('Phiên phân tích trước đã hết hạn hoặc máy chủ vừa khởi động lại. Hãy nộp lại S.');
      return;
    }
    if (!response.ok) throw new Error('Chưa tải được phiên phân tích trước. Hãy tải lại trang để thử lại.');
    const report = await response.json();
    if (report.analysis_id !== saved.analysisId || !Array.isArray(report.targets)) {
      throw new Error('Báo cáo trả về không khớp phiên đã lưu.');
    }
    state.lookup = report;
    const target = (Number.isSafeInteger(saved.targetIndex) && saved.targetIndex >= 0
      ? report.targets[saved.targetIndex] : undefined)
      || report.targets.find(t => reportHasTextDiff(t.report))
      || report.targets.find(t => t.report);
    renderTargets();
    if (target?.report) renderReport(target.report, {targetId: target.target_id});
    else if (target) renderEmptyTargetDiff(target);
    const step = STEPS.includes(saved.step) ? saved.step : 'documents';
    selectStep(step);
    if (Number.isFinite(saved.scroll) && saved.scroll >= 0) window.scrollTo(0,saved.scroll);
    message('Đã khôi phục kết quả phiên trước. Chọn lại file S nếu cần tiếp tục đối chiếu.');
  } catch (error) {
    message(error.message || 'Chưa khôi phục được phiên trước.', true);
  } finally {
    setBusy(false);
    renderFiles();
  }
}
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
  if (state.config.s_analysis_enabled) mountSavedAnalyses();
  await restoreAnalysis();
} catch(error) {message('Không kết nối được API demo. Hãy chạy backend.demo:app rồi tải lại trang.',true);}
