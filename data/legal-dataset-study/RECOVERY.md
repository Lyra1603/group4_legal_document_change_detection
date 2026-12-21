# Kiểm tra độ đầy đủ và phục hồi bản đọc

Đợt thử trên `civil-data-2026.12.20-r3`. Hai công cụ này chỉ ghi dưới
`runtime/`. Danh mục, trạng thái tải, DOCX gốc và chỉ mục LightRAG vẫn giữ nguyên.
Kết quả sàng lọc không xác nhận giá trị pháp lý, phiên bản hay hiệu lực.

## Chạy lại từ gốc repo

Cần Git LFS, Python và các phụ thuộc của luồng dữ liệu (python-docx, lxml,
pyarrow, PyMuPDF, pdf2docx). Dùng môi trường đã cài đặt của dự án.

```powershell
python -X utf8 data/legal-dataset-study/verify_data_version.py
python -X utf8 data/legal-dataset-study/audit_document_completeness.py
python -X utf8 data/legal-dataset-study/source_cache.py verify
python -X utf8 data/legal-dataset-study/recover_documents.py --html --analyze
python -X utf8 data/legal-dataset-study/recover_documents.py --fetch
python -X utf8 data/legal-dataset-study/recover_documents.py --report
python -m unittest discover -s test/data_suite
```

Chỉ so sánh với lần chạy này nếu phiên bản khớp. Trước khi dùng `--html`, chuẩn bị
cache content.parquet bằng `python -X utf8 data/legal-dataset-study/source_cache.py download` nếu chưa có. Snapshot
`th1nhng0/vietnamese-legal-documents` tại `8977887f17be2defae4c5171d55562e1cde7d695`.
`--html` đọc theo lô từ cache. Chỉ `--fetch` gọi VBPL và Công báo, có thể chạy lâu.
Một JSON cho từng ID trong runtime/corpus-recovery cho phép tiếp tục khi ngắt.
Khi đổi snapshot hoặc muốn tải lại, lưu riêng thư mục runtime/corpus-recovery cũ
rồi chạy lại từ đầu trong thư mục trống. Không chạy hai lượt cùng ID một lúc.

## Đọc kết quả

- `runtime/completeness/document_completeness.csv` ghi từng DOCX theo ID, SHA-256,
  dấu hiệu cấu trúc, đoạn đầu và cuối. PASS chỉ nghĩa chưa phát hiện vấn đề.
  REVIEW cần đối chiếu, HOLD cần giữ riêng khi chọn dữ liệu cho các lượt thử.
  Công cụ không tự loại tệp khỏi đồ thị đang chạy. Dung lượng không quyết định.
- `runtime/completeness/recovery_queue.csv` gồm các bản thiếu đã xác nhận và
  các ID tải thất bại. Năm ID đã có DOCX nằm trong cả nhóm REVIEW và hàng đợi.
- `runtime/corpus-recovery/recovery.csv` hợp nhất theo ID. Xem `original_sha256`,
  `html_sha256`, `pdf_sha256` và `candidate_sha256` riêng. MATCH so chữ theo thứ tự
  sau khi bỏ khoảng trắng và ký tự cách vô hình. LIST_REPLAY_MATCH so lại sau
  khi dựng các dấu đầu dòng, số thứ tự từ HTML. TEXT_MATCH không xác nhận
  danh tính pháp lý. MISSING là thiếu dòng snapshot, UNREADABLE là thiếu chữ
  sử dụng được hoặc lỗi đọc. HAS_TEXT chỉ cho biết có chữ để thử chuyển đổi.
- `converted/<id>/` chứa bản thử từ HTML và báo cáo chuyển đổi.
  HEADER_VARIANT chỉ thử lại khi khác số 0 đầu hoặc dấu phân cách giữa các
  thành phần chữ. TABLE_LINEARIZED giữ thứ tự đọc nhưng có thể mất cấu trúc
  ô ghép. Bắt buộc đối chiếu bảng gốc. STRICT đi qua bộ chuyển mặc định.
- `pdf/` và `docx/` chứa kết quả của bộ tải PDF. previous_pdf so SHA-256 PDF
  với bản lưu cũ khi có. number_check so số đã phân giải với danh mục,
  không chứng minh đã đọc đúng tiêu đề từ PDF. DOCX có thể khác hash do
  thuộc tính thời gian. Các lỗi PDF mô tả kết quả của bộ tải, có thể có nhiều
  lần thử trên nhiều nguồn. Xem reason trong JSON cục bộ để biết chi tiết.
- Chỉ dùng bản có đúng ID, cơ quan ban hành, số hiệu, thời điểm, đủ nội dung
  và phụ lục sau khi người rà xác nhận. Đề xuất thay thế ở thay đổi riêng,
  cập nhật phiên bản và dựng lại đồ thị khi dữ liệu chính thức thay đổi.

## Phụ lục và dẫn chiếu

Mã dưới đây là dấu hiệu để phân công rà soát, không phải quyết định loại bỏ.

| Mã | Dấu hiệu |
| --- | --- |
| ATT01 | Có dòng tiêu đề phụ lục trong DOCX |
| ATT02 | Có dấu hiệu tiêu đề ở HTML nhưng khác phần chữ DOCX |
| ATT03 | Có liên kết tệp ngoài, cần kiểm tra có đúng phụ lục không |
| ATT04 | Các cụm kèm theo được nhận diện trỏ tới văn bản ghi số cụ thể |
| ATT05 | Chưa tìm thấy bằng chứng đủ để xác định vị trí phụ lục |
| ATT06 | Có thể báo nhầm do câu phủ định |
| ATT07 | Có dấu hiệu sửa đổi, bãi bỏ hoặc thay thế quy định kèm văn bản ghi số khác |
| ATT08 | Số văn bản đi cùng cụm kèm theo khớp chính số hiệu đang xét |
| ATT09 | Nêu ban hành kèm theo văn bản “này”, cần tìm nội dung đi kèm |

ATT08 và ATT09 xác định dấu hiệu thuộc văn bản đang đọc, chưa xác nhận
DOCX chứa đủ phụ lục. ATT04 và ATT07 chỉ gợi ý chuyển sang rà dẫn chiếu.
Mọi dòng vẫn giữ REVIEW. Bước sàng lọc đầu tiên giữ CHECK_ATTACHMENT để
không mất dấu ca cần phân loại khi chưa có snapshot.

Nếu đã có runtime/recovery-62 và chưa có runtime/corpus-recovery, công cụ
tiếp tục dùng thư mục cũ để giữ nguyên đường dẫn trong bằng chứng PDF.

Khi tệp bị khóa (LOCAL_LOCKED), bản dự phòng dùng OID của con trỏ trong
Git index và được kiểm hash. LFS_COPY chỉ đại diện cho bản staged. Không
thể xác nhận nội dung chưa lưu hoặc thay đổi trong working tree. Mở khóa
và chạy lại trước khi duyệt. AUDIT_STALE so với hash lần rà trước.

CI chạy audit_document_completeness.py --check và so tổng số, trạng thái,
lý do, loại nguồn và số bản success bị thiếu với completeness-baseline.json.
Không so hàng đợi phụ thuộc runtime cục bộ. Khi thay kho, cần rà lại baseline.

Với ARTICLE_GAP, kiểm tra câu sửa đổi và trích dẫn trước khi kết luận mất điều.
Đối chiếu HTML giống DOCX vẫn có thể bỏ sót nội dung đã thiếu ngay trong nguồn.

## Kết quả đợt chạy ngày 21/12/2026

[Bảng đối chiếu 991 ID](recovery-review.csv) là kết quả xuất từ `--report`.
Các SHA-256 ứng viên mô tả tệp của lượt chạy này, không yêu cầu DOCX tái tạo
ở máy khác giống từng byte. Các nguồn bên ngoài có thể thay đổi.

| Nhóm | Kết quả |
| --- | --- |
| Kho 3.694 DOCX | 3.102 PASS, 586 REVIEW, 6 HOLD |
| 6 bản thiếu | 92770 có bản thử từ PDF. 104207, 133814, 152392 gặp PDF scan. 113111 không lấy được PDF. 116999 chuyển đổi lỗi |
| 31 bản PDF cần khôi phục | 31 khớp hash PDF cũ, 24 PASS và 7 REVIEW sau chuyển đổi |
| 5 ID chưa xác minh | 5 TEXT_MATCH, chưa đổi trạng thái tải |
| 64 lỗi chuyển đổi HTML | 10 HEADER_VARIANT, 6 TABLE_LINEARIZED, 1 STRICT. Còn 38 xung đột, 5 số không hợp lệ, 3 lỗi mã hóa, 1 nguồn bị từ chối |
| 586 REVIEW | 479 cảnh báo gồm 33 ATT04, 32 ATT05, 68 ATT07, 2 ATT08 và 344 ATT09. Còn 107 bản có cảnh báo khác mà không bị gắn cờ phụ lục |
| 285 ca thiếu nguồn | 48 bản thử từ PDF, trong đó 31 PASS và 17 REVIEW |
| 19 lỗi PDF cũ | Đã thử lại cả 19, chưa tạo thêm DOCX |

Trong 592 DOCX được đối chiếu với HTML, 583 khớp trực tiếp và 8 khớp sau
khi dựng lại danh sách. Riêng 100228 có số ở tiêu đề bị hỏng, cần tìm bản gốc.
Trong 97 bản thử (80 PDF và 17 HTML), 72 PASS và 25 REVIEW. Tất cả vẫn
chờ duyệt, kể cả bản được đánh dấu PASS. Không dùng kết quả này để tự động
nâng trạng thái success hoặc xóa bản cũ.
