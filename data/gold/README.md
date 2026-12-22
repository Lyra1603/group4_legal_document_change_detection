# DATA-B2 — Bộ đối chiếu V1, S và VBHN

Đã rà độc lập bằng AI 11/30 ca dân sự (006–016). Năm ca kỹ thuật 001–005 tách riêng. Xem [hồ sơ lô 02](batch-02-review.md). Không đưa dữ liệu gold vào chỉ mục LightRAG.

## Chọn nguồn

Từ gốc repo, dùng Python 3.12 và requirements-demo.txt. Tải artifact DATA-B1 và giải nén vào `runtime/relationships/`, hoặc chạy `python data/legal-dataset-study/download_relationships.py`.

```powershell
python data/legal-dataset-study/find_gold_candidates.py
python -m unittest discover -s test/data_suite
python data/gold/evaluate_linker.py --reviewed-preview --output runtime/lightrag/b2/reviewed-preview.json
python data/gold/evaluate_linker.py --include-drafts --output runtime/lightrag/b2/preview.json
python data/gold/evaluate_linker.py --check-readiness
```

Script xuất `runtime/gold-candidates.csv`. Mỗi VBHN phải có đúng hai thành viên có metadata, không có cạnh hợp nhất thiếu metadata và có quan hệ sửa đổi hoặc bổ sung một chiều từ S đến V1. Đây là bộ lọc ứng viên. Cần đối chiếu phần mở đầu của văn bản hợp nhất và kiểm tra từng chỉ thị trước khi duyệt.

Có thể truyền `--texts <thư_mục>` với các tệp UTF-8 tên `<id>.txt` để ước lượng số chỉ thị. Ưu tiên V1 thuộc ung_vien_dan_su.csv, sau đó S thuộc danh sách này. Trong từng nhóm, ưu tiên Thông tư và Nghị định có 3–15 chỉ thị ước tính. Hai cột v1_in_civil và s_in_civil chỉ báo thành viên danh sách, vẫn cần xác minh phạm vi dân sự của từng bộ. Thêm `--require-sources --output runtime/gold-ready.csv` để chỉ giữ bộ có cả ba tệp và hai số hiệu trong VBHN. Cách đếm theo dòng có thể tính cả tiêu đề chỉ thị.

Các DOCX thí điểm được chuyển từ HTML của dataset th1nhng0/vietnamese-legal-documents, revision `8977887f17be2defae4c5171d55562e1cde7d695` bằng converter của repo. ID nguồn nằm trong từng gold.json. SHA-256 của content.parquet là `69c5b99c7e22bd14075ebc60e8d216e9eb35c4f1ab28bfc4c0bc38a87de45aab`.

## Quy ước đề xuất cho 5 ca đầu

- Manifest dùng chính xác tiêu đề của data/manifest.csv. Mỗi pair_id có bốn dòng cho v1, s, vbhn và gold. File JSON được băm theo byte UTF-8, LF. Tên và trạng thái người duyệt phải đồng nhất trong cùng ca.
- Mỗi phần tử directives tuân theo AmendmentItem. Chỉ thị nhiều đích dùng chung instruction, mỗi đích một target_locator. Chỉ gán nhãn đích thuộc V1 của ca.
- Từng EvidenceRef dùng source_refs của parser. Các block trong cùng trích dẫn được nối bằng xuống dòng. instruction thuộc S. evidence chứa đủ S, V1 và VBHN. before_text và after_text trích từ V1 và VBHN. ADD chỉ chấm after_text của đơn vị mới, before_text là null. REPEAL chỉ chấm before_text của đơn vị bị bỏ, after_text là null và after_basis là ABSENT. Với các Khoản đang xét, giữ toàn Điều ở cả hai phiên bản trong context.evidence để đối chiếu, không đưa toàn Điều vào phần chấm. Bằng chứng VBHN vẫn giữ nguyên chú thích và dòng xác nhận bãi bỏ.
- QUOTED chỉ được ghi khi toàn bộ after_text xuất hiện nguyên văn trong instruction.quote. Với DERIVED, người duyệt cần đối chiếu việc áp dụng chỉ thị và ký hiệu chú thích của VBHN.
- Người gán nhãn kiểm tra bản nháp, ghi tên thật vào annotator. Người khác kiểm tra nguồn, phạm vi, các đích còn thiếu và nội dung từng nhãn. Chỉ sau khi kiểm duyệt mới xử lý cờ needs_review và review_reason, cập nhật SHA-256 của gold.json, ghi reviewer và chuyển review_status sang REVIEWED. Thay đổi nhãn sau đó cần duyệt lại.

## Đánh giá

Với tập đã kiểm tra, đầu vào gồm S, V1 và số hiệu V1 đã xác nhận trong manifest, tương ứng bước sau chọn V1 trên web. Linker không nhận nhãn, vị trí đích hoặc nội dung VBHN. Chế độ thử tất cả bản nháp giữ cách gọi cũ, không truyền số hiệu đã xác nhận. Không dùng các kết quả này để đo khả năng tự tìm V1.

Trên lô 01, chế độ `--reviewed-preview` khớp 5/5 khóa AMEND. Còn một ADD ở Điều 7 thay vì khoản 7 Điều 7 (007), một REPEAL chưa phân giải thuộc chỉ dẫn nhắc đến 77/2001/NĐ-CP (006) và hai lỗi nội dung trước sửa. Khớp khóa không đồng nghĩa khớp toàn văn. Giữ các lỗi này trong báo cáo để kiểm tra Linker.

Dùng `--reviewed-preview` để chạy riêng các ca đã đối chiếu, có kiểm tra SHA-256, nguồn và nhãn. Kết quả có `official: false`. Lệnh dừng nếu chưa có ca đạt hoặc có hồ sơ duyệt không hợp lệ. Chế độ `--include-drafts` dùng để tìm lỗi trên tất cả các ca, gồm cả nhóm kỹ thuật. Không so sánh hai tập này như cùng một thước đo.

Mặc định chỉ tính ca REVIEWED ngoài tập technical và chỉ xuất báo cáo chính thức khi có ít nhất 30 ca hợp lệ. Năm ca đầu mang split=technical, được giữ riêng để kiểm thử kể cả khi đã duyệt. `--check-readiness` không chạy Linker; lệnh in số ca đủ điều kiện, tách riêng ca kỹ thuật và ca lỗi, trả mã 2 khi chưa đủ điều kiện. Kiểm tra bốn dòng manifest mỗi ca, người duyệt khác người gán nhãn, SHA-256, bằng chứng khớp DOCX, bộ ba nguồn không trùng và không còn nhãn hay ghi chú chưa xử lý. Đây là kiểm tra kỹ thuật, không thay thế người duyệt độc lập. Dùng `--include-drafts` cho kết quả thử. Mỗi khóa gồm mã ca, operation và target_locator. Loại OTHER_DOCUMENT, bỏ phần mô tả vị trí neo sau địa chỉ chuẩn và tính số lần xuất hiện của từng khóa. UNRESOLVED vẫn được tính theo vị trí Linker trả về. Precision hoặc recall không có mẫu số được ghi null. Báo cáo ghi missed, extra, SHA của origin/main cục bộ và HEAD.

### Kiểm tra nội dung và phân loại lỗi

```bash
python -B -m unittest discover -s test/data_suite -v
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --include-drafts --report runtime/gold-preview.json
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --check-readiness
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --report runtime/gold-baseline.json
```

[Báo cáo 5 ca đầu](analysis-5-cases.md) giữ nguyên kết quả lịch sử tại 481bd93, trước khi đổi phạm vi ADD/REPEAL. Điểm theo thao tác và vị trí vẫn được tính như trước. Phần diagnostics ghép riêng theo block chỉ thị S, ưu tiên cặp đúng, sau đó cùng vị trí, cùng thao tác rồi các dự đoán còn lại. Mỗi đầu ra chỉ được dùng một lần. Mặc định dùng block đầu trong instruction. Nếu trích dẫn chứa cả tiêu đề chung, instruction_blocks chỉ ra block chỉ thị con. Các dự đoán dư nằm trong unmatched_predictions.

| Mã | Cách đọc |
| --- | --- |
| MISSED_INSTRUCTION | Không có đầu ra cùng block chỉ thị S trong phạm vi V1 |
| WRONG_OPERATION | Khác thao tác |
| WRONG_TARGET / UNRESOLVED_TARGET | Trỏ sai vị trí / chưa phân giải được vị trí |
| MISSING_TARGET | Có nhận diện chỉ thị nhưng không đủ đầu ra cho từng đích |
| WRONG_BEFORE / WRONG_AFTER | Đúng thao tác và vị trí nhưng thiếu, thừa hoặc khác nội dung |

content_by_operation đếm số cặp được so. unit_matches tính số đơn vị khớp tất cả các phía cần chấm. Với ADD chỉ tính after, REPEAL chỉ tính before, AMEND cần cả hai. Trường không áp dụng là null. Một nhãn có thể có nhiều lỗi. Chênh lệch chuỗi là dấu hiệu cần đối chiếu nguồn, không tự động chứng minh khác nghĩa. Giữ nguyên chữ hoa, dấu câu và số pháp lý. Chuẩn hóa khoảng trắng. Chỉ bỏ dấu chú thích đã liệt kê trong editorial_notes của từng amendment_id khi so after_text. offset tính từ 0 theo ký tự Unicode trong after_text gốc, marker phải khớp tại vị trí đó. Không sửa trích dẫn gốc. Mọi thay đổi đoạn trích phải kiểm tra lại các offset và SHA-256.

### Rà soát năm ca kỹ thuật

- Đối chiếu từng chỉ thị với S, V1, VBHN và gold.json. Với case_002, case_003 và case_004, kiểm tra mỗi đích dùng một AmendmentItem riêng.
- Case_003, kiểm tra khoản 1b Điều 4 (VBHN block 36–40) và khoản 3 của Điều 37, Điều 39 (V1 block 409–412 và 431). Phần chấm khoản 1b dài 1.665 ký tự kể cả dấu [3]. Toàn Điều sau sửa đổi dài 15.799 ký tự, chỉ dùng để tra cứu.
- Không đổi trạng thái chỉ vì đã thống nhất hướng làm. Sau khi chốt phạm vi và nhãn, mới mở rộng tập dân sự và chạy đánh giá chính thức trên các ca đã duyệt.

### Đối chiếu S với VBHN sau review kỹ thuật

Giữ nguyên after_text và bằng chứng VBHN. Trường after_review ở cấp ca chỉ điều khiển chấm điểm, không thay đổi AmendmentItem.

- Với case_001 (nhãn 1, 2) và case_004 (nhãn 5), basis=S chọn nguyên văn trong instruction.quote theo [start,end). Chấm theo S và báo riêng vbhn_comparison. Không bỏ dấu câu hay đổi hoa thường.
- Với case_002 (nhãn 5, 8), basis=CONFLICT giữ lý do khác nguồn. Vẫn chấm thao tác, địa chỉ và before_text khi ghép được. Không tính after_text và điểm cả đơn vị. denominators cho biết mẫu số từng phía. Cần giải quyết trước khi dùng làm đáp án chính thức.
- Case_003 giữ nguyên cách chấm từng khoản. Case_005 đối chiếu [Công báo 971+972](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-47-vbhn-btc-14494.htm). Chú thích 3–9 ở trang PDF 4, 4, 5, 5, 6, 7, 12 theo thứ tự. Chỉ xóa ký hiệu đúng offset khi so sánh. [Bản ghi 44701](https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=44701) xác nhận số 153/2013/TT-BTC, không truyền số hiệu để ép kết quả Linker.

Các ca vẫn là technical, UNREVIEWED. Báo cáo analysis-5-cases.md là kết quả lịch sử ở 481bd93.

## Rà nguồn dân sự trước khi gán nhãn

Xem [bàn giao rà nguồn và kiểm duyệt độc lập](source-review-handoff.md) để tiếp tục lấy nguồn và xác nhận từng ca.

Sau khi tạo runtime/gold-candidates.csv theo hướng dẫn trên, chạy
`python data/gold/screen_candidates.py PATH_TO_CONTENT_PARQUET` với bản đã ghim.
Cần pyarrow và lxml. Chạy lại từ danh sách đầy đủ, không dùng --limit.

Trong 926 bộ, 45 bộ có V1 trong danh sách ứng viên dân sự, 30 bộ có cả S trong danh sách.
Xem screening/inventory.csv theo ID và số hiệu. Các cột kết thúc bằng _p đếm
đoạn HTML p chứa chữ hoặc số. Có 44/45 V1, 43/45 S và 0/45 VBHN có đoạn
như vậy. Đây là số bộ, có văn bản dùng chung. Thành viên danh sách chưa xác
nhận phạm vi nghiệp vụ. Cần lấy bản hợp nhất từ nguồn khác và đối chiếu cả
số hiệu, cơ quan, ngày cùng các văn bản thành phần trước khi lập đáp án.

screening/<vbhn_id>.json lưu các câu có từ khóa trong S để rà thủ công.
p là thứ tự thẻ p trong HTML từ 1, không phải block của DOCX. Xem đoạn theo
ID trong runtime/b2-source/<id>.json sau khi chạy. Có thể có câu dẫn,
chỉ dẫn nhắm tới văn bản khác hoặc thiếu chỉ dẫn. Không tính danh sách này
vào nhãn, không suy diễn nội dung sau sửa khi VBHN thiếu.

[Lô dân sự đầu tiên và ghi chú rà soát độc lập](batch-01-review.md).

## Gán nhãn và đánh giá tầng B, C

Xem [hướng dẫn gán nhãn, phân xử và chạy evaluator](ANNOTATION.md).
