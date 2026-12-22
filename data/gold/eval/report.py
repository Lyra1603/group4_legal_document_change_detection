import csv
import json


def percent(value):
    return '—' if value is None else f'{value:.2%}'


def write_tables(folder, layer, baseline=None, report=None):
    rows = layer['items']
    with (folder/'items.csv').open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=['case', 'gold_id', 'prediction', 'group',
                                'operation', 'locator', 'strict', 'normalized', 'errors', 'reason', 'held_kind', 'gold_groups',
                                'system_groups', 'gold_level', 'system_level', 'system_proposed_level', 'gold_critical'])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: '|'.join(v) if isinstance(v, list) else v for k, v in row.items()})
    scores = layer['overall']
    lines = ['# Phát hiện thay đổi · kết quả thử nghiệm', '',
             '| Cách chấm | Khớp | Dự đoán | Gold | Precision | Recall | F1 | Δ F1 |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    previous = {}
    if baseline:
        data = json.loads(baseline.read_bytes())
        if data['cases'] != list(layer['by_case']) or data['mode'] != layer['mode']:
            raise ValueError('Incompatible baseline cases or mode')
        if 'A' in data:
            previous = data['A']['overall']
        else:
            ops = list(data['by_operation'].values())
            den = sum(o['predicted'] + o['expected'] for o in ops)
            previous['legacy'] = {'f1': 2*sum(o['matches'] for o in ops)/den if den else None}
    for name in ('legacy', 'loose', 'strict', 'normalized'):
        m = scores[name]
        old = previous.get(name, {}).get('f1')
        delta = '—' if None in (old, m['f1']) else f"{100*(m['f1']-old):+.2f} pp"
        lines.append(f"| {name} | {m['tp']} | {m['predicted']} | {m['expected']} | "
                     f"{percent(m['precision'])} | {percent(m['recall'])} | {percent(m['f1'])} | {delta} |")
    lines.extend(['', f"HELD {scores['held']}/{scores['legacy']['predicted']} ({percent(scores['held_rate'])}): "
                  f"{scores['held_on_gold']} mục giữ lại trùng khối S của chỉ dẫn gold bị thiếu, "
                  f"{scores['held_no_gold']} mục không có chỉ dẫn gold tương ứng.",
                  '', '| Ca | Khớp | Sai | Giữ lại | Thiếu | F1 lỏng | F1 chặt | F1 chuẩn hóa |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|'])
    for case, m in layer['by_case'].items():
        lines.append(f"| {case} | {m['loose']['tp']} | {m['wrong']} | {m['held']} | "
                     f"{m['missed']} | {percent(m['loose']['f1'])} | {percent(m['strict']['f1'])} | {percent(m['normalized']['f1'])} |")
    lines.extend(['', 'F1 chuẩn hóa giữ cùng thao tác, vị trí và các phía cần so sánh như F1 chặt. '
                  'Chỉ chuẩn hóa Unicode NFC, vị trí dấu thanh ở cuối âm tiết oa/oe/uy, '
                  'dấu chấm hoặc chấm phẩy cuối đoạn và dấu hai chấm trước (i) sau chữ cái. '
                  'Chỉ số này không xác nhận tương đương pháp lý.'])
    add_errors(lines, rows)
    ci = layer['ci95']
    lines.extend(['', f"## Khoảng tin cậy 95% trên {len(layer['by_case'])} ca",
                  '', f"Bootstrap theo ca, {ci['samples']} lần, seed {ci['seed']}.",
                  '', '| Chỉ số | Cận dưới | Cận trên | Lượt có mẫu số |',
                  '|---|---:|---:|---:|'])
    for key, interval in ci['intervals'].items():
        lines.append(f"| {key} | {percent(interval['low'])} | {percent(interval['high'])} | "
                     f"{interval['defined']}/{ci['samples']} |")
    if report and 'annotation_status' in report:
        add_layers(lines, report)
    (folder/'summary.md').write_text('\n'.join(lines)+'\n', encoding='utf8')


ERROR_LABELS = {
    'UNRESOLVED_TARGET': 'Thấy chỉ dẫn nhưng chưa xác định được đích',
    'MISSING_TARGET': 'Không có dự đoán nào cho chỉ dẫn trong khối S',
    'MISSED_INSTRUCTION': 'Không nhận ra chỉ dẫn',
    'WRONG_TARGET': 'Sai vị trí đích',
    'WRONG_OPERATION': 'Sai loại thao tác',
    'WRONG_BEFORE': 'Sai nội dung trước sửa đổi',
    'WRONG_AFTER': 'Sai nội dung sau sửa đổi',
    'EXTRA_PREDICTION': 'Dự đoán không có trong gold',
}


def add_errors(lines, rows):
    """Count error codes on rows that cost precision or recall, plus strict misses."""
    from collections import Counter, defaultdict
    totals, cases = Counter(), defaultdict(Counter)
    for row in rows:
        lost = row['group'] in ('MISSED', 'WRONG') or (row['group'] == 'MATCH' and not row['strict'])
        if not lost:
            continue
        for code in filter(None, row['errors'].split('|')):
            totals[code] += 1
            cases[code][row['case']] += 1
    lines.extend(['', '## Phân loại lỗi', '',
                  'Đếm trên mục bị thiếu, mục khẳng định sai và mục khớp vị trí nhưng lệch nội dung. '
                  'Một mục có thể mang nhiều mã.', '',
                  '| Mã lỗi | Ý nghĩa | Số mục | Ca |', '|---|---|---:|---|'])
    for code, count in totals.most_common():
        where = ', '.join(f'{c} ({n})' for c, n in sorted(cases[code].items()))
        lines.append(f"| {code} | {ERROR_LABELS.get(code, '—')} | {count} | {where} |")
    if not totals:
        lines.append('| — | Không có lỗi | 0 | — |')


def add_layers(lines, report):
    status = report['annotation_status']
    lines.extend(['', '## Nhãn và báo cáo cấp S', '',
                  f"Đủ đầu vào {status['complete_cases']}/{status['total_cases']} ca. "
                  f"Thiếu nhãn cuối ở {len(status['missing_labels'])} ca, "
                  f"thiếu báo cáo ở {len(status['missing_reports'])} ca."])
    for pair in report['agreement']:
        def fmt(v):
            return '—' if v is None else f'{v:.3f}'
        lines.append(f"- {' / '.join(pair['annotators'])} (n={pair['n']}) · "
                     f"κ tập nhóm {fmt(pair['groups'])} · κ trọng yếu {fmt(pair['critical'])}")
    for key, title in [('B', 'Phân loại ngữ nghĩa'), ('C', 'Phát hiện thay đổi trọng yếu'),
                       ('C_PROPOSED', 'Chẩn đoán: trọng yếu kể cả mức model đề xuất (không phải điểm chính thức)')]:
        if key not in report:
            continue
        layer = report[key]
        lines.extend(['', f'## {key} · {title}', ''])
        if layer.get('status') == 'NOT_READY':
            lines.append('Chưa đủ dữ liệu để chấm toàn tập.')
            continue
        if layer.get('status') == 'PARTIAL':
            lines.extend([f"**Tạm tính trên {len(layer['cases'])}/{status['total_cases']} ca** "
                          f"({', '.join(layer['cases'])}). Không phải điểm toàn tập.", ''])
        for mode, label in [('conditional', 'Đã khớp A'), ('end_to_end', 'Đầu cuối')]:
            m = layer['overall'][mode]
            if key == 'B':
                micro = m['micro']
                lines.append(f"- {label} · Accuracy {percent(m['accuracy'])} ({m['correct']}/{m['n']}), "
                             f"macro-F1 {percent(m['macro_f1'])} ({m['active_groups']} nhóm), "
                             f"micro-F1 {percent(m['micro_f1'])} "
                             f"(TP {micro['tp']}, dự đoán {micro['predicted']}, gold {micro['expected']}).")
            else:
                lines.append(f"- {label} · Recall {percent(m['recall'])} ({m['hits']}/{m['n']}), "
                             f"precision {percent(m['precision'])} ({m['hits']}/{m['alerts']} cảnh báo, "
                             f"{m['false_alarms']} cảnh báo thừa).")
        for metric, ci in layer['ci95']['intervals'].items():
            lines.append(f"- {metric} · 95% {percent(ci['low'])} – {percent(ci['high'])} "
                         f"({ci['defined']}/{layer['ci95']['samples']}).")
