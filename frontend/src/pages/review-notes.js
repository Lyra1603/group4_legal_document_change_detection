const MAX_NOTE_LENGTH = 2000;
const STATUS_LABELS = new Map([
  ['PENDING', 'Chưa đối chiếu'],
  ['CHECKED_SOURCE', 'Đã đối chiếu nguồn'],
  ['NEEDS_FOLLOWUP', 'Cần kiểm tra thêm'],
]);

function hasDirectSourceEvidence(target) {
  const results = target.report?.results;
  return Array.isArray(results) && results.some(row => {
    const evidence = row?.amendment?.evidence;
    return row?.text_diff != null && Array.isArray(evidence)
      && ['s', 'v1'].every(documentId => evidence.some(item =>
        item?.document_id === documentId && !!item.quote && item.source_refs?.length));
  });
}

/** Human notes for this report only; no implied legal approval or persistence. */
export function mountReviewNotes(container, report, notes = [], { onChange = () => {} } = {}) {
  const make = (tag, text) => {
    const node = container.ownerDocument.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const targets = new Map();
  for (const target of Array.isArray(report?.targets) ? report.targets : []) {
    if (typeof target?.target_id !== 'string' || !target.target_id.trim() || targets.has(target.target_id)) continue;
    targets.set(target.target_id, { label: target.document_number || target.target_id, canCheck: hasDirectSourceEvidence(target) });
  }

  const saved = new Map();
  for (const entry of Array.isArray(notes) ? notes : []) {
    if (!targets.has(entry?.targetId) || saved.has(entry.targetId)
        || !STATUS_LABELS.has(entry.status) || typeof entry.note !== 'string') continue;
    saved.set(entry.targetId, {
      targetId: entry.targetId,
      status: entry.status === 'CHECKED_SOURCE' && !targets.get(entry.targetId).canCheck
        ? 'NEEDS_FOLLOWUP' : entry.status,
      note: entry.note.slice(0, MAX_NOTE_LENGTH),
    });
  }
  let current = [...targets.keys()].map(targetId =>
    saved.get(targetId) ?? { targetId, status: 'PENDING', note: '' });
  const getNotes = () => current.map(entry => ({ ...entry }));

  const panel = make('section');
  panel.className = 'review-notes';
  panel.setAttribute('aria-label', 'Ghi chú rà soát theo văn bản');
  const heading = make('h3', 'Ghi chú rà soát theo văn bản');
  const disclaimer = make('p', 'Trạng thái chỉ ghi nhận việc đối chiếu nguồn, không phải xác nhận hiệu lực hay kết luận pháp lý. Ghi chú nằm trong báo cáo này; hãy xuất bản lưu nếu muốn giữ lại.');
  const summary = make('p');
  summary.className = 'review-notes-summary';
  summary.setAttribute('role', 'status');
  summary.setAttribute('aria-atomic', 'true');
  panel.append(heading, disclaimer, summary);

  function renderSummary() {
    let text = 'Không có văn bản đích để ghi chú.';
    if (current.length) {
      const totals = { PENDING: 0, CHECKED_SOURCE: 0, NEEDS_FOLLOWUP: 0 };
      for (const entry of current) totals[entry.status] += 1;
      text = `${current.length} văn bản: ${totals.PENDING} chưa đối chiếu, ${totals.CHECKED_SOURCE} đã đối chiếu nguồn, ${totals.NEEDS_FOLLOWUP} cần kiểm tra thêm.`;
    }
    if (text !== summary.textContent) summary.textContent = text;
  }

  for (const [index, entry] of current.entries()) {
    const group = make('fieldset');
    group.className = 'review-notes-target';
    group.dataset.targetId = entry.targetId;
    const target = targets.get(entry.targetId);
    group.append(make('legend', target.label));
    const stateLabel = make('label');
    const state = make('select');
    for (const [value, label] of STATUS_LABELS) {
      const option = make('option', label);
      option.value = value;
      option.disabled = value === 'CHECKED_SOURCE' && !target.canCheck;
      state.append(option);
    }
    state.value = entry.status;
    stateLabel.append(make('span', 'Trạng thái đối chiếu nguồn'), state);
    const noteLabel = make('label');
    const note = make('textarea');
    note.rows = 3;
    note.maxLength = MAX_NOTE_LENGTH;
    note.value = entry.note;
    noteLabel.append(make('span', 'Ghi chú (tối đa 2.000 ký tự)'), note);
    group.append(stateLabel);
    if (!target.canCheck) group.append(make('p', 'Chưa có đối chiếu trực tiếp kèm trích dẫn từ hai tài liệu để đánh dấu đã đối chiếu nguồn.'));
    group.append(noteLabel);
    panel.append(group);

    function update() {
      const status = state.value;
      if (!STATUS_LABELS.has(status) || (status === 'CHECKED_SOURCE' && !target.canCheck)) return;
      const nextNote = note.value.slice(0, MAX_NOTE_LENGTH);
      if (note.value !== nextNote) note.value = nextNote;
      if (status === current[index].status && nextNote === current[index].note) return;
      current = current.map((value, i) =>
        i === index ? { targetId: value.targetId, status, note: nextNote } : value);
      renderSummary();
      onChange(getNotes());
    }
    state.addEventListener('change', update);
    note.addEventListener('input', update);
  }
  renderSummary();
  container.replaceChildren(panel);
  return { getNotes };
}
