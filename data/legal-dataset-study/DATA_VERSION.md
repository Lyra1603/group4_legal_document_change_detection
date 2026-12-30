# Phiên bản dữ liệu dân sự

Mốc `civil-data-2026.12.23-r2` được ghi tại DATA_VERSION.json. Phiên bản này gồm nội dung/tên 3.887 DOCX trong kho, 13 CSV nguồn và 30 tệp công cụ của luồng tải, chuyển đổi, audit, hàng đợi, nhập kho chờ duyệt, đồ thị và index. Số liệu danh mục: 4.223 ID, 3.882 success, 341 failed. Không đồng nhất trạng thái success với đã duyệt pháp lý.

Bản r2 chỉ cập nhật mã công cụ dựng và so sánh đồ thị, kiểm tra bản chụp và nạp kho. So với r1, 3.887 DOCX và toàn bộ CSV giữ nguyên. Cần dựng lại đồ thị để nhận quy tắc trích xuất mới. Việc cập nhật công cụ không thay đổi trạng thái phê duyệt của r1.

Bản r1 là đề xuất, chưa được người duyệt. Bản này thay 21 DOCX thiếu nội dung bằng bản chuyển từ PDF chính thức:
- Đã xét 65 văn bản thiếu nội dung có PDF chính thức: thay 21, giữ tệp cũ 44. Lý do từng bản, SHA-256 cũ và mới, nguồn PDF nằm ở [pdf-replacements-batch-01.csv](pdf-replacements-batch-01.csv).
- Tên tệp, ID và số lượng DOCX giữ nguyên. Các DOCX còn lại không đổi.
- Kiểm kê vẫn là 3.258 PASS, 623 REVIEW, 6 HOLD. 21 bản đã thay hết báo `CHECK_ATTACHMENT`, nhưng còn REVIEW vì `AUDIT_STALE`: hash trong `corpus_quality_audit.csv` là của tệp cũ. Bảng đó là lịch sử nên không sửa. ID 97649 có thêm `ARTICLE_GAP` vì chính PDF không có Điều 13.
- Muốn bỏ đề xuất này, `git revert` đúng một commit của bản r1.

Bản 2026.12.23 thêm 193 DOCX của đợt 1:
- 63 văn bản trước đây tải lỗi, đã phục hồi từ HTML snapshot hoặc PDF chính thức.
- 130 văn bản sửa đổi, bổ sung hoặc hợp nhất lấy từ `relation_queue.csv`; 11 bản trong số này chuyển từ PDF chính thức vì HTML thiếu nội dung.
- Nguồn PDF của 66 bản nằm ở `data/official_sources_batch_01.csv`. Bảng `fallback_sources.csv` của lô trước giữ nguyên.
- 119 văn bản không nhập, kèm lý do ở [left-out-batch-01.csv](left-out-batch-01.csv).
- Kết quả rà 586 bản REVIEW cũ và 58 bản REVIEW của đợt này ở [review-recheck-batch-01.csv](review-recheck-batch-01.csv). Đây là rà nội dung, chờ người duyệt, chưa phải duyệt pháp lý. Quy tắc audit giữ nguyên.
- 3.694 DOCX cũ không đổi. Kiểm kê mới: 3.258 PASS, 623 REVIEW, 6 HOLD.

Mốc trước là `civil-data-2026.12.20-r5` (3.694 DOCX, 11 CSV, 4.093 ID, 3.689 success, 404 failed).

Bản r5 cập nhật cách đọc ID hhtquyetdinh và đối chiếu tên DOCX với danh mục. metadata.csv được chuyển sang Git LFS, giữ nguyên nội dung trong Git.

Bản r4 cập nhật hash sau khi tách quy ước tên, dùng chung I/O và chuyển công cụ đổi tên sang archive. Bổ sung các module kiểm kê, phục hồi và quan hệ vào danh sách kiểm tra. Giữ nguyên DOCX và CSV.

Bản r3 cập nhật SHA-256 của hai công cụ:
- `backend/app/context/corpus_snapshot.py` sau khi tối ưu tra cứu V1 và dùng lại mã băm của DOCX chưa thay đổi.
- `data/legal-dataset-study/verify_data_version.py` sau khi bổ sung nhận diện con trỏ Git LFS.

Nội dung 3.694 DOCX và 11 CSV nguồn giữ nguyên.

Bản r2 cập nhật SHA-256 của `backend/app/context/corpus_ingest.py` sau khi thêm cache truy vấn B có kiểm tra nguồn.

Bản r1 cập nhật SHA-256 của `backend/app/context/document_graph.py` cho luồng demo tích hợp. Nội dung kho DOCX và các CSV nguồn giữ nguyên.

```powershell
python -X utf8 data/legal-dataset-study/verify_data_version.py
```

Lệnh đọc và băm lại đầu vào, trả MATCHED hoặc MISMATCH cùng danh sách thành phần lệch. Không sửa dữ liệu, không truy cập mạng. CSV/code chỉ chuẩn hóa BOM UTF-8 và CRLF/LF; DOCX phải khớp từng byte. Khi có thay đổi dữ liệu hoặc công cụ có chủ ý, rà diff và cập nhật manifest như một phần của PR, không dùng việc ghi lại hash để tự xác nhận dữ liệu hợp lệ.

Mốc này không bao gồm credential, cache, chỉ mục runtime hoặc kết luận hiệu lực/phiên bản pháp lý. Snapshot và header nguồn vẫn dùng định dạng POCS. Các báo cáo kiểm tra, bộ fixture và tài liệu dự án có vòng đời riêng, không phải bản thay thế kho văn bản.

## Kết quả kiểm tra trên kho (mốc 2026.12.20-r5)

- 3.694 DOCX hiện diện; 3.689 bản được đưa vào đồ thị theo bản ghi success. Năm file chưa có ánh xạ success vẫn được nêu riêng.
- Kiểm kê: 399 ID thiếu DOCX; 12 DOCX thiếu audit tổng hợp; 1.117 dòng có CONTENT_REVIEW; 2.688 dòng thiếu hash tải đã ghi. Đây là cờ rà soát, không phải tự động loại văn bản.
- Dựng toàn kho sau sửa dấu nháy: 5.545 nút, 15.497 cạnh văn bản; 1.856 nhóm hàng đợi cần thu thập. Số lượng cạnh không chứng minh chất lượng pháp lý hoặc tác động ngữ nghĩa.
- Ba ca S–V1 thực tế chạy với API local: không lỗi nghiệm thu; 20 mục thiếu/nhiều ứng viên hoặc chưa phân giải được giữ để rà.
- Lượt so sánh cùng một đồ thị chỉ sinh STILL_PRESENT; một mục biến mất không được tự coi là đã tìm đủ nguồn.

Tham khảo [quy trình kiểm kê và bổ sung kho](CORPUS_READINESS.md), [nghiệm thu S–V1](../acceptance/S_V1_AUDIT.md) và [bằng chứng khôi phục danh sách](../conversion-experiments/list-label-recovery/README.md). Các lệnh nghiệm thu chỉ ghi thư mục runtime, không tự nhập lô chờ duyệt vào kho chính.

## Cập nhật `civil-data-2026.12.20` (DATA-A1)
- Kế thừa từ `civil-data-2026.12.14`: giữ nguyên 3.694 DOCX, 11 CSV nguồn và số liệu danh mục (4.093 ID, 3.689 success, 404 failed).
- Bổ sung `source_cache.py` và `build_catalog.py` vào `tool_files` (tổng 29 tệp công cụ).
- Cập nhật hash `open_document.py` (`--source stream|cache`, ghi `source_html_sha256`) và `civil_metadata_rules.py` (thêm `source_html_sha256` vào `tracking_columns`).
