import {MAX_CASE_FILE_BYTES, parseCaseArchive, buildCaseArchive} from './case-archive.js';
import {mountReviewNotes} from './review-notes.js';
import {renderReviewBrief} from './review-brief.js';

const el = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};
const btn = (text, callback) => {
  const button = el('button', text, 'secondary');
  button.type = 'button';
  button.addEventListener('click', callback);
  return button;
};
const meaningful = notes => notes.some(note => note.status !== 'PENDING' || note.note.trim());
const reviewFingerprint = target => JSON.stringify([
  target.report?.comparison_id ?? null, target.version_id ?? null,
  target.source_bindings?.v1?.content_sha256 ?? null,
  target.selection?.candidate_id ?? null,
]);

function download(report, notes) {
  const archive = buildCaseArchive(report, notes);
  const file = new Blob([JSON.stringify(archive, null, 2)], {type:'application/json;charset=utf-8'});
  if (file.size > MAX_CASE_FILE_BYTES) throw new Error('Hồ sơ quá lớn để mở lại. Tải báo cáo cấp S (JSON) để giữ bản gốc.');
  const url = URL.createObjectURL(file);
  const link = el('a');
  link.href = url;
  link.download = 'ho-so-ra-soat-' + String(report.analysis_id).replace(/[^a-z0-9_-]/gi,'_').slice(0,72) + '.json';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const openHost = document.getElementById('case-desk-open');
const reviewHost = document.getElementById('case-desk-review');
if (openHost && reviewHost) {
  let current = null;
  let lastDraft = null;
  let serial = 0;
  const open = el('details', undefined, 'case-desk');
  const file = el('input');
  file.id = 'case-archive-file';
  file.type = 'file';
  file.accept = '.json,application/json';
  const label = el('label','Chọn hồ sơ hoặc báo cáo cấp S (JSON)');
  label.htmlFor = file.id;
  const imported = el('div');
  const recovery = el('div');
  const status = el('p','','case-desk-status');
  status.setAttribute('aria-live','polite');
  status.hidden = true;
  const form = el('div',undefined,'case-desk-actions');
  form.append(label,file);
  open.append(el('summary','Mở hồ sơ đã lưu','case-desk-summary'),
    el('p','Xem lại báo cáo đã tải và tiếp tục ghi chú. File chỉ được đọc trong tab này, không được tải lên máy chủ và không chạy lại phân tích.'),
    form,status,recovery,imported);
  openHost.append(open);

  function notify(region, message, tone = 'neutral') {
    region.hidden = false;
    region.dataset.tone = tone;
    region.textContent = message;
  }
  function save(report, notes, region) {
    try {
      download(report, notes);
      notify(region, 'Đã tạo file JSON chứa báo cáo gốc và ghi chú riêng. Lưu file này để mở lại hoặc bàn giao.');
      return true;
    } catch (error) {
      notify(region, error instanceof TypeError ? 'Không xuất được hồ sơ này.' : error.message, 'error');
      return false;
    }
  }

  function archiveCard(archive, html) {
    const card = el('section',undefined,'case-desk case-desk-imported');
    const title = el('h3','Bản đã lưu · không phải lượt đang chạy');
    title.tabIndex = -1;
    const stamp = el('p','Văn bản sửa đổi: ' + (archive.report.amendment_document?.filename || 'Chưa ghi tên') +
      ' · Mã lượt: ' + archive.report.analysis_id);
    const readOnly = el('p','Kết quả và căn cứ gốc ở chế độ chỉ đọc. Ghi chú bên dưới là nhận xét của người rà, không phải xác nhận hiệu lực pháp lý.');
    const noteBox = el('div');
    let dirty = false;
    const controller = mountReviewNotes(noteBox,archive.report,archive.notes,{onChange:()=>{dirty=true;}});
    const buttons = el('div',undefined,'case-desk-actions');
    const preview = el('details');
    const iframe = el('iframe',undefined,'case-desk-preview');
    iframe.title = 'Bản báo cáo đã lưu, chỉ đọc';
    iframe.setAttribute('sandbox','');
    iframe.srcdoc = html;
    preview.append(el('summary','Xem báo cáo đã lưu'),iframe);
    buttons.append(btn('Tải hồ sơ rà soát',()=>{if(save(archive.report,controller.getNotes(),status)) dirty=false;}),
      btn('Đóng hồ sơ đã lưu',()=>{
        if (dirty && !window.confirm('Đóng hồ sơ sẽ bỏ các thay đổi ghi chú chưa tải xuống. Bạn vẫn muốn đóng?')) return;
        imported.replaceChildren();
        notify(status,'Đã đóng hồ sơ đã lưu. Lượt phân tích hiện tại không thay đổi.');
        file.focus();
      }));
    card.append(title,stamp,readOnly,preview,noteBox,buttons);
    return {card,title,isDirty:()=>dirty};
  }

  let archiveView = null;
  file.addEventListener('change', async () => {
    const selected = file.files?.[0];
    const request = ++serial;
    file.value = '';
    if (!selected) return;
    if (selected.size > MAX_CASE_FILE_BYTES) {
      notify(status,'File quá lớn để mở trong trình duyệt.', 'error'); return;
    }
    try {
      const archive = parseCaseArchive(await selected.text());
      if (request !== serial) return;
      const html = renderReviewBrief(archive.report);
      if (archiveView?.card.isConnected && archiveView.isDirty() &&
          !window.confirm('Hồ sơ đang mở có ghi chú chưa tải xuống. Mở hồ sơ khác và bỏ các thay đổi đó?')) return;
      archiveView = archiveCard(archive,html);
      imported.replaceChildren(archiveView.card);
      notify(status,'Đã mở hồ sơ đã lưu. Không gửi file lên máy chủ.');
      archiveView.title.focus();
    } catch {
      if (request === serial) notify(status,'Không mở được file. Hãy chọn hồ sơ rà soát PoCS hoặc báo cáo JSON cấp S.', 'error');
    }
  });

  function clearPanel() {
    if (current && meaningful(current.notes) && !current.saved) {
      lastDraft = {report:current.report, notes:current.notes.map(note=>({...note}))};
      const preserved = lastDraft;
      recovery.replaceChildren(el('p','Bạn vẫn có thể tải ghi chú chưa lưu của lượt trước trong tab này.'),
        btn('Tải ghi chú của lượt trước',()=>{
          if (lastDraft === preserved && save(preserved.report,preserved.notes,status)) {
            lastDraft = null;
            recovery.replaceChildren();
            file.focus();
          }
        }));
      open.open = true;
    }
    current = null;
    reviewHost.replaceChildren();
  }
  window.addEventListener('pocs:analysis-clear',clearPanel);
  window.addEventListener('pocs:analysis-report', event => {
    const report = event.detail;
    if (!report?.analysis_id || !Array.isArray(report.targets)) return;
    if (current && current.report.analysis_id !== report.analysis_id) clearPanel();
    if (current?.report === report) return;
    const previous = current;
    const oldTargets = new Map((previous?.report.targets ?? []).map(x=>[x.target_id, x]));
    const newTargets = new Map(report.targets.map(x=>[x.target_id,x]));
    const notes = (previous?.notes ?? []).filter(note => newTargets.has(note.targetId));
    let reset = 0;
    const carried = notes.map(note => {
      const old = oldTargets.get(note.targetId);
      if (old && note.status === 'CHECKED_SOURCE' &&
          reviewFingerprint(old) !== reviewFingerprint(newTargets.get(note.targetId))) {
        reset++;
        return {...note,status:'NEEDS_FOLLOWUP'};
      }
      return {...note};
    });
    const panel = el('details',undefined,'case-desk');
    panel.open = Boolean(previous?.panel.open);
    const reviewStatus = el('p','','case-desk-status');
    reviewStatus.hidden = true;
    reviewStatus.setAttribute('aria-live','polite');
    const noteBox = el('div');
    const controller = mountReviewNotes(noteBox,report,carried,{onChange:next=>{
      if (current?.report !== report) return;
      current.notes = next;
      current.saved = false;
      notify(reviewStatus,'Ghi chú đã cập nhật trong tab này. Tải hồ sơ để giữ lại.');
    }});
    current = {report, panel, notes:controller.getNotes(), saved:false};
    const saveButton = btn('Tải hồ sơ rà soát',()=>{
      if (current?.report === report && save(report,controller.getNotes(),reviewStatus)) current.saved = true;
    });
    panel.append(el('summary','Ghi nhận rà soát và lưu hồ sơ','case-desk-summary'),
      el('p','Đánh dấu căn cứ đã xem hoặc mục cần kiểm tra tiếp. Ghi chú không thay đổi báo cáo của hệ thống và không được lưu tự động.'),
      reviewStatus,noteBox,el('div',undefined,'case-desk-actions'));
    panel.lastElementChild.append(saveButton);
    reviewHost.replaceChildren(panel);
    if (reset) {
      panel.open = true;
      notify(reviewStatus,reset + ' đích đã thay đổi bản đối chiếu; cần kiểm tra lại nguồn. Ghi chú cũ vẫn được giữ.', 'caution');
    }
  });
}
