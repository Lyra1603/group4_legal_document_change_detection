"""DOCX export of the direct S conclusion and the user's recorded review decisions."""
from io import BytesIO
import re

from docx import Document
from docx.oxml import OxmlElement
from docx.shared import Cm, Pt

from .change_analysis.llm_semantic import GROUP_LABELS


DECISION_LABELS = {'PENDING': 'Chưa có kết luận', 'AGREE': 'Đồng ý', 'REJECT': 'Từ chối'}


def compact_statement(claim):
    text = claim['text'].strip()
    # Remove only redundant introductory wording for a confirmed addition.
    # Preserve the remaining explanation, including its conditions and caveats.
    if claim['operation'] == 'ADD':
        text = re.sub(r'^Bản cũ chưa có quy định này\.\s*', '', text, flags=re.I)
        text = re.sub(r'^Bản mới yêu cầu\s+', 'Bổ sung yêu cầu ', text, flags=re.I)
        text = re.sub(r'^Bản mới bổ sung\s+', 'Bổ sung ', text, flags=re.I)
    elif claim['operation'] == 'REPEAL':
        text = re.sub(r'^Bản mới bãi bỏ\s+', 'Bãi bỏ ', text, flags=re.I)
    return text


def _no_split(row):
    row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))


def _table(document, claims, decisions):
    table = document.add_table(rows=2, cols=3)
    table.style = 'Table Grid'
    table.autofit = False
    for column, width in zip(table.columns, (Cm(4.1), Cm(9.4), Cm(3.5))):
        column.width = width
    for row in table.rows:
        for cell, width in zip(row.cells, (Cm(4.1), Cm(9.4), Cm(3.5))):
            cell.width = width
    table.cell(0, 0).merge(table.cell(1, 0)).text = 'Tên trường'
    table.cell(0, 1).merge(table.cell(0, 2)).text = 'Kết luận'
    table.cell(1, 1).text = 'Nội dung'
    table.cell(1, 2).text = 'Ý kiến người dùng'
    for row in table.rows:
        row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
    for key, label in GROUP_LABELS.items():
        group = [claim for claim in claims if claim.get('group') == key]
        rows = []
        for claim in group or [None]:
            row = table.add_row()
            _no_split(row)
            for cell, width in zip(row.cells, (Cm(4.1), Cm(9.4), Cm(3.5))):
                cell.width = width
            rows.append(row)
            if claim:
                cell = row.cells[1]
                locator = claim.get('locator')
                if locator:
                    cell.paragraphs[0].add_run(locator).bold = True
                    cell.add_paragraph(compact_statement(claim))
                else:
                    cell.text = compact_statement(claim)
                row.cells[2].text = DECISION_LABELS[decisions.get(claim['claim_id'], 'PENDING')]
        label_cell = rows[0].cells[0]
        if len(rows) > 1:
            label_cell = label_cell.merge(rows[-1].cells[0])
        label_cell.text = label


def build_direct_report_docx(report):
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(2)
    normal = document.styles['Normal']
    normal.font.name, normal.font.size = 'Arial', Pt(11)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.15
    document.add_heading('Báo cáo tổng hợp thay đổi văn bản S', 0)
    document.add_paragraph(report['amendment_document']['filename'])
    direct = report['direct_conclusion']
    stats = direct['statistics']
    document.add_paragraph(f"Đã đối chiếu {stats['targets_with_diff']}/{stats['target_count']} văn bản đích, "
                           f"{stats['compared']} vị trí. Còn {stats['unresolved_instructions']} chỉ dẫn cần rà soát.")
    if stats.get('proposed_levels'):
        document.add_paragraph('Mức tác động LLM đề xuất theo vị trí cần rà: ' + ', '.join(
            f'{level}: {count}' for level, count in stats['proposed_levels'].items()))
    document.add_paragraph('Bảng ghi các nhận định tiêu biểu đã hiển thị ở bước kết luận. Ý kiến của người dùng '
                           'được ghi riêng với nhận định hỗ trợ; cần xác minh phiên bản và căn cứ pháp lý.')
    summaries = {target['target_id']: target for target in direct['targets']}
    decisions = report.get('review_decisions', {})
    for index, target in enumerate(report['targets']):
        if index:
            document.add_page_break()
        document.add_heading(target['target_id'], level=1)
        summary = summaries.get(target['target_id'])
        if not summary or not summary['statistics']['compared']:
            document.add_paragraph('Chưa có kết quả đối chiếu văn bản này.')
        else:
            document.add_paragraph(f"{summary['statistics']['compared']} vị trí đã đối chiếu; "
                                   f"{summary['claim_count']} nhận định đủ điều kiện; "
                                   f"{len(summary['statements'])} nhận định tiêu biểu.")
        claims = summary['statements'] if summary else []
        _table(document, claims, decisions)
        wording = [claim for claim in claims if claim.get('group') not in GROUP_LABELS]
        if wording:
            document.add_heading('Nhận định ngoài tám nhóm thay đổi ngữ nghĩa', level=2)
            for claim in wording:
                document.add_paragraph(f"{claim.get('locator') or ''} · {compact_statement(claim)}")
                document.add_paragraph(DECISION_LABELS[decisions.get(claim['claim_id'], 'PENDING')])
    output = BytesIO()
    document.save(output)
    return output.getvalue()
