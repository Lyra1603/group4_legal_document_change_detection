# Rà soát độc lập corpus trước phát hành

Ngày rà soát: 04/12/2026. Nền dữ liệu: commit 7a85e0b của PR #29. Kết quả trong folder này không sửa CSV tải, metadata, DOCX hoặc hành vi ingest hiện tại. Không chứng nhận văn bản còn hiệu lực hay tư vấn pháp lý.

## Sử dụng kết quả

- `failure_worklist.csv`: đủ 416 ID failed, nhóm nguyên nhân, bằng chứng và hành động tiếp theo. `resolution_status` để OPEN tới khi có bằng chứng xử lý.
- `failed_snapshot_evidence.json`: kết quả đọc lại HTML từ revision dataset đã chốt, tra theo ID; gồm hash, dấu hiệu ảnh/đính kèm và lý do không đọc được.
- `short_documents_review.csv`: đủ 37 DOCX 500–999 ký tự trong audit, chứa nguyên văn và kết luận rà soát ban đầu. Văn bản cực ngắn (6 ca) đã có bảng riêng `../short_source_review.csv`. Tình trạng REVIEW_REQUIRED không đồng nghĩa nguồn sai.
- `source-snapshots/`: 43 response chính thức từ gateway VBPL, gồm URL, thời điểm fetch, hash response và JSON payload. Đây là quan sát nguồn live, tách riêng revision dataset.
- `replacement_downloads.csv` và `replacement-originals/`: file gốc tải được và cả lần thử thất bại. Hash chỉ xác định file nhận được; trạng thái DOWNLOADED_UNVERIFIED_CONTENT không tự cho phép thay corpus.
- `replacement_pdf_review.csv`: số trang, lớp chữ và kết quả xem trang đầu từng PDF. Khớp số/cơ quan/ngày ở trang đầu không chứng minh toàn bộ trang/phụ lục đầy đủ.
- `alternative_source_113111.json`: đầu mối PDF chính thức thay thế cho file DOC VBPL trả 404; tải trực tiếp gặp lỗi xác thực chứng chỉ, chưa có file local.
- `corpus_review_registry.csv` và `review_registry_schema.json`: hồ sơ đề xuất cho 4.093 ứng viên, tách chất lượng nguồn, chuyển đổi, Parser, phạm vi dân sự, phiên bản và quyết định phát hành. Các trường review phải có người/bằng chứng thực tế, không tự suy READY từ success.
- `summary.json`: thống kê và hash CSV gốc dùng để xác nhận không thay đầu vào.

## Kết luận sử dụng văn bản ngắn

1. Lệnh công bố được giữ như chính Lệnh đó; phải thu nhận văn bản được công bố riêng.
2. Quyết định/nghị quyết phê chuẩn hiệp định không thay thế toàn văn hiệp định.
3. Quyết định ban hành Quy chế/Quy định cần kiểm tra phần kèm theo; đoạn Điều 1–3 của quyết định gốc không đủ làm nội dung quy chế.
4. Sắc lệnh/quyết định/nghị quyết có nội dung ngắn không bị loại chỉ vì dung lượng; thiếu dấu hiệu phải được xem theo loại và thời kỳ.

Hai nghị quyết miễn thuế nông nghiệp ID 2070 và 2305 có từ di chúc nhưng cần duyệt phạm vi riêng: nội dung thuế không tự được xác nhận là luật thừa kế. Đây là đề xuất rà soát, chưa gán nhãn loại khỏi corpus.

## Tiêu chí bàn giao nguồn thay thế

Đúng ID nguồn hoặc ánh xạ có bằng chứng; đúng số ký hiệu, cơ quan và ngày; có đủ quyết định/phần kèm theo cần dùng; bản chữ/OCR được so với từng trang; giữ file gốc, hash và quan hệ dẫn xuất. Không thay file cũ hoặc đổi trạng thái tải trong đợt nghiên cứu này. Bản scan cần quyết định luồng OCR riêng trước khi trở thành DOCX dùng phân tích.

## Chạy lại

Từ gốc repo, dùng Python có lxml/datasets/python-docx:

```powershell
python -B data/legal-dataset-study/research_data_readiness.py
python -B data/legal-dataset-study/inspect_failed_snapshot.py
```

Lệnh đầu tái tạo từ báo cáo và snapshot đã lưu, giữ các trường ghi chú duyệt. Thêm `--fetch-official` để bổ sung snapshot chính thức còn thiếu và thử tải bản gốc. Lệnh thứ hai cần mạng để đọc lại content snapshot. Kiểm tra PDF dùng pdfplumber của runtime riêng, không thêm dependency vào module sản phẩm.

## Việc nối vào main sau PR #29

Thống nhất schema và quyết định quality gate; kiểm tra lại nhánh theo main; chỉ khi đã duyệt mới tạo manifest corpus phát hành. Giữ snapshot lịch sử đã index tách khỏi workspace mới nếu dữ liệu thay đổi. Không dùng bảng rà soát này làm đầu vào ingest tự động khi chưa có phần tích hợp được review.

Kết quả kiểm chứng đầu vào: 416 ID lỗi, 37 ID ngắn và 4.093 ID registry đều duy nhất. Có 43 lần lấy bản ghi chính thức, 42 thành công và khớp ID; ID 2305 trả HTTP 500 cả khi thử lại, nên chưa có bằng chứng live để xác minh ca này. Ba CSV gốc giữ nguyên hash. Năm PDF có tổng 38 trang: 3 scan không có chữ, 1 lớp chữ hỏng, 1 đọc được; kiểm tra danh tính bằng trang đầu đã thực hiện, chưa xác nhận mọi trang đủ nội dung.
