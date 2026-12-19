import {MAX_CASE_FILE_BYTES, inspectCaseArchive, sealCaseArchive, buildCaseArchive} from './case-archive.js';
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

const jsonFile = value => new Blob([JSON.stringify(value, null, 2)],{type:'application/json;charset=utf-8'});
const safeId = value => String(value).replace(/[^a-z0-9_-]/gi,'_').slice(0,72);
const MAX_DRAFTS = 4;
const MAX_DRAFT_BYTES = 2 * MAX_CASE_FILE_BYTES;

async function download(report, notes) {
  const file = jsonFile(await sealCaseArchive(report,notes));
  if (file.size > MAX_CASE_FILE_BYTES) throw new Error('Hồ sơ quá lớn để mở lại. Tải báo cáo cấp S (JSON) để giữ bản gốc.');
  downloadFile(file,'ho-so-ra-soat-' + safeId(report.analysis_id) + '.json');
}

function downloadFile(file, name) {
  const url = URL.createObjectURL(file);
  const link = el('a');
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const openHost = document.getElementById('case-desk-open');
const reviewHost = document.getElementById('case-desk-review');
if (openHost && reviewHost) {
  let current = null;
  const drafts = [];
  let archiveView = null;
  let watchingUnload = false;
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
  function warnUnload(event) {
    event.preventDefault();
    event.returnValue = '';
  }
  function syncUnload() {
    const unsaved = drafts.length > 0 || (current && !current.saved && meaningful(current.notes))
      || (archiveView?.card.isConnected && archiveView.isDirty());
    if (Boolean(unsaved) === watchingUnload) return;
    watchingUnload = Boolean(unsaved);
    if (watchingUnload) window.addEventListener('beforeunload',warnUnload);
    else window.removeEventListener('beforeunload',warnUnload);
  }
  async function save(report, notes, region) {
    try {
      await download(report, notes);
      notify(region, 'Đã tạo hồ sơ JSON có mã kiểm tra toàn vẹn. Hãy kiểm tra thư mục tải xuống.');
      return true;
    } catch (error) {
      notify(region, error.message || 'Không xuất được hồ sơ này.', 'error');
      return false;
    }
  }

  function archiveCard(archive, html, integrity) {
    const card = el('section',undefined,'case-desk case-desk-imported');
    const title = el('h3','Bản đã lưu · không phải lượt đang chạy');
    title.tabIndex = -1;
    const stamp = el('p','Văn bản sửa đổi: ' + (archive.report.amendment_document?.filename || 'Chưa ghi tên') +
      ' · Mã lượt: ' + archive.report.analysis_id);
    const readOnly = el('p','Kết quả và căn cứ gốc ở chế độ chỉ đọc. Ghi chú bên dưới là nhận xét của người rà, không phải xác nhận hiệu lực pháp lý.');
    const noteBox = el('div');
    let lastSaved;
    let dirty = false;
    const controller = mountReviewNotes(noteBox,archive.report,archive.notes,{onChange:next=>{
      dirty = JSON.stringify(next) !== lastSaved && (meaningful(next) || meaningful(JSON.parse(lastSaved)));
      syncUnload();
    }});
    lastSaved = JSON.stringify(controller.getNotes());
    const buttons = el('div',undefined,'case-desk-actions');
    const preview = el('details');
    const iframe = el('iframe',undefined,'case-desk-preview');
    iframe.title = 'Bản báo cáo đã lưu, chỉ đọc';
    iframe.setAttribute('sandbox','');
    iframe.srcdoc = html;
    preview.append(el('summary','Xem báo cáo đã lưu'),iframe);
    buttons.append(btn('Tải hồ sơ rà soát',async()=>{
      const notes = controller.getNotes();
      if (await save(archive.report,notes,status)) {
        lastSaved = JSON.stringify(notes);
        const latest = controller.getNotes();
        dirty = JSON.stringify(latest) !== lastSaved && (meaningful(latest) || meaningful(notes));
        syncUnload();
      }
    }),
      btn('Đóng hồ sơ đã lưu',()=>{
        if (dirty && !window.confirm('Đóng hồ sơ sẽ bỏ các thay đổi ghi chú chưa tải xuống. Bạn vẫn muốn đóng?')) return;
        imported.replaceChildren();
        archiveView = null;
        syncUnload();
        notify(status,'Đã đóng hồ sơ đã lưu. Lượt phân tích hiện tại không thay đổi.');
        file.focus();
      }));
    const integrityNote = el('p', integrity === 'verified'
      ? 'Mã kiểm tra nội dung khớp. Không xác minh tác giả hoặc nguồn phát hành.'
      : 'File cũ chưa có mã kiểm tra nội dung. Không xác minh tác giả hoặc nguồn phát hành.', 'case-desk-status');
    integrityNote.dataset.tone = integrity === 'verified' ? 'readonly' : 'caution';
    integrityNote.dataset.integrity = integrity;
    card.append(title,stamp,readOnly,integrityNote,preview,noteBox,buttons);
    return {card,title,isDirty:()=>dirty};
  }

  file.addEventListener('change', async () => {
    const selected = file.files?.[0];
    const request = ++serial;
    file.value = '';
    if (!selected) return;
    if (selected.size > MAX_CASE_FILE_BYTES) {
      notify(status,'File quá lớn để mở trong trình duyệt.', 'error'); return;
    }
    try {
      const {archive,integrity} = await inspectCaseArchive(await selected.text());
      if (request !== serial) return;
      const html = renderReviewBrief(archive.report);
      if (archiveView?.card.isConnected && archiveView.isDirty() &&
          !window.confirm('Hồ sơ đang mở có ghi chú chưa tải xuống. Mở hồ sơ khác và bỏ các thay đổi đó?')) return;
      archiveView = archiveCard(archive,html,integrity);
      imported.replaceChildren(archiveView.card);
      syncUnload();
      notify(status,'Đã mở hồ sơ đã lưu. Không gửi file lên máy chủ.');
      archiveView.title.focus();
    } catch (error) {
      if (request === serial) {
        const reason = error instanceof TypeError && error.message ? ' ' + error.message : '';
        notify(status,'Không mở được file.' + reason, 'error');
      }
    }
  });

  function renderRecovery(focus = false) {
    recovery.replaceChildren();
    if (!drafts.length) {
      if (focus) file.focus();
      return;
    }
    const heading = el('h3','Ghi chú chưa lưu trong tab này');
    heading.tabIndex = -1;
    const list = el('ul');
    for (const draft of drafts) {
      const row = el('li');
      const remove = () => {
        const index = drafts.indexOf(draft);
        if (index === -1) return;
        drafts.splice(index,1);
        renderRecovery(true);
        syncUnload();
      };
      row.append(el('p',draft.title),btn(draft.notesOnly ? 'Tải riêng ghi chú' : 'Tải hồ sơ chưa lưu',async event=>{
        const control = event.currentTarget;
        control.disabled = true;
        try {
          if (draft.notesOnly) downloadFile(draft.file,draft.name);
          else {
            const {archive} = await inspectCaseArchive(await draft.file.text());
            if (!drafts.includes(draft)) return;
            await download(archive.report,archive.notes);
          }
          notify(status,'Đã yêu cầu tải file. Hãy kiểm tra thư mục tải xuống.');
          remove();
        } catch {notify(status,'Chưa tải được file. Bản nháp vẫn ở trong tab này.','error');}
        finally {control.disabled = false;}
      }),btn('Bỏ bản nháp',()=>{
        if (window.confirm('Bỏ ghi chú chưa tải của ' + draft.title + '?')) remove();
      }));
      list.append(row);
    }
    recovery.append(heading,list);
    if (focus) heading.focus();
  }

  function preserveDraft(report,notes) {
    const id = safeId(report.analysis_id);
    const title = (report.amendment_document?.filename || 'Văn bản sửa đổi') + ' · ' + report.analysis_id;
    const substantive = notes.filter(note=>meaningful([note]));
    const fallback = jsonFile({type:'pocs-notes-only',analysisId:report.analysis_id,filename:title,notes:substantive});
    let file;
    try {file = jsonFile(buildCaseArchive(report,notes));} catch {file = fallback;}
    if (file.size > MAX_CASE_FILE_BYTES) file = fallback;
    const draft = {file,title,notesOnly:file===fallback,
      name:(file===fallback ? 'ghi-chu-ra-soat-' : 'ho-so-ra-soat-') + id + '.json'};
    open.open = true;
    const bytes = drafts.reduce((sum,item)=>sum+item.file.size,0);
    if (drafts.length >= MAX_DRAFTS || bytes+file.size > MAX_DRAFT_BYTES) {
      downloadFile(fallback,'ghi-chu-ra-soat-' + id + '.json');
      notify(status,'Danh sách khôi phục đã đầy. Đã yêu cầu tải riêng ghi chú của ' + title +
        '. Hãy kiểm tra file vừa tải; các bản nháp đang có không bị ghi đè.','caution');
      return;
    }
    drafts.push(draft);
    renderRecovery();
  }

  function clearPanel() {
    if (current && meaningful(current.notes) && !current.saved) preserveDraft(current.report,current.notes);
    current = null;
    reviewHost.replaceChildren();
    syncUnload();
  }
  window.addEventListener('pocs:before-analysis-change',event=>{
    if (!current || current.saved || !meaningful(current.notes)) return;
    const used = drafts.reduce((sum,draft)=>sum+draft.file.size,0);
    if (drafts.length < MAX_DRAFTS && used+MAX_CASE_FILE_BYTES <= MAX_DRAFT_BYTES) return;
    event.preventDefault();
    open.open = true;
    notify(status,'Chưa đổi lượt để giữ ghi chú. Hãy tải hồ sơ đang rà hoặc giải phóng một bản nháp đã giữ trước khi tiếp tục.','caution');
    window.dispatchEvent(new Event('pocs:show-draft-recovery'));
  });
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
      syncUnload();
      notify(reviewStatus,'Ghi chú đã cập nhật trong tab này. Tải hồ sơ để giữ lại.');
    }});
    current = {report, panel, notes:controller.getNotes(),
      saved: Boolean(previous?.saved && !reset && JSON.stringify(previous.notes) === JSON.stringify(controller.getNotes()))};
    syncUnload();
    const saveButton = btn('Tải hồ sơ rà soát',async event=>{
      if (current?.report !== report) return;
      const control = event.currentTarget;
      control.disabled = true;
      const notes = controller.getNotes();
      try {
        const ok = await save(report,notes,reviewStatus);
        if (ok && current?.report === report && JSON.stringify(current.notes) === JSON.stringify(notes)) {
          current.saved = true;
          syncUnload();
        }
      } finally {control.disabled = false;}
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
