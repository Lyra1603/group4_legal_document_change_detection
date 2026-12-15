# Kiểm kê độ sẵn sàng của kho DOCX

Các công cụ kiểm kê, hàng đợi và chuẩn bị lô chỉ ghi thư mục đầu ra. Kết quả lô thử được tách khỏi trạng thái kho chính; không có nghĩa lô đã được nhập kho. Kho chính và metadata không bị sửa bởi các lệnh này.

Từ thư mục gốc của repo, dùng môi trường Python của dự án:

```powershell
python data/legal-dataset-study/audit_corpus_readiness.py --output-dir runtime/corpus-readiness
```

`readiness.csv` có một dòng mỗi DOCX hoặc mỗi ID chưa tìm được file. Có thể lọc theo `flags`. `summary.json` đếm theo dòng, một dòng có thể có nhiều cờ. Script ghép theo ID từ tên file và dùng SHA-256 hiện tại để kiểm tra audit nội dung còn áp dụng. Các file nguồn và các báo cáo audit cũ chỉ được đọc.

- `DOCX_MISSING` / `DOWNLOAD_NOT_SUCCESS`: kiểm tra khả năng lấy lại nguồn. Trạng thái tải và sự hiện diện của file được ghi riêng.
- `QUALITY_AUDIT_MISSING` / `QUALITY_AUDIT_STALE`: chạy lại audit nội dung với đúng nguồn và revision.
- `DOWNLOAD_HASH_NOT_RECORDED` / `DOWNLOAD_HASH_MISMATCH`: thiếu hash tải hoặc file khác hash đã ghi. Đối chiếu provenance trước khi cập nhật metadata.
- `CONTENT_REVIEW`: xem `quality_flags` và nguyên văn. Thiếu dấu kết thúc hay Điều đánh số chỉ là tín hiệu rà soát.
- `NUMBER_AUDIT_EXISTS`: xem `number_audit_status` và hồ sơ số hiệu gốc. Cờ này cũng xuất hiện cho hồ sơ đã xác minh.

`PASS_SAMPLED` không xác nhận phiên bản pháp lý trước S. Checklist không thay đổi điều kiện nạp đồ thị hoặc chọn V1 của ứng dụng.

## Danh sách văn bản cần bổ sung từ đồ thị

```powershell
python -X utf8 -m backend.document_graph_cli --mode corpus --output-dir runtime/graph-frontier-01
```

Mỗi lần chạy dùng thư mục đầu ra mới. Sau khi cập nhật kho và danh mục,
chạy lại để phân giải theo dữ liệu mới. Lọc `corpus-frontier.csv` theo
`ACQUIRE_SOURCE` để tìm văn bản ngoài danh mục hoặc chưa có DOCX đọc được.
`REVIEW` giữ số hiệu mơ hồ và chỉ dẫn chưa phân giải để kiểm tra thủ công.
Danh sách ưu tiên số văn bản nguồn có quan hệ sửa đổi, bổ sung hoặc bãi bỏ.
CSV giữ một trích đoạn mẫu cho mỗi nhóm. Xem toàn bộ bằng chứng trong
`build-report.json`. Một chỉ dẫn có thể nêu nhiều số hiệu và xuất hiện
ở nhiều nhóm. Có DOCX đọc được chưa xác minh đúng phiên bản V1.

### Hàng đợi thu thập và đối chiếu hai lần dựng

```powershell
python -X utf8 -m backend.corpus_frontier_cli --current runtime/graph-frontier-02 --previous runtime/graph-frontier-01 --output-dir runtime/frontier-comparison-02
```

Bỏ `--previous` để chỉ tạo `acquisition-queue.csv`. Hàng đợi ưu tiên
đích đã có trong danh mục, rồi đến số văn bản nguồn có quan hệ sửa đổi,
bổ sung, bãi bỏ. Rà phạm vi trước khi đưa nguồn ngoài danh mục vào kho.

Khi có hai lần dựng, `frontier-changes.csv` đối chiếu theo số hiệu và
lý do. `LINKED_TO_READABLE_DOCX` yêu cầu các quan hệ nguồn tương ứng
đã nối đến DOCX đọc được. `NO_LONGER_REPORTED` cần rà nguyên nhân.
`NOW_AMBIGUOUS` báo số hiệu chuyển sang mơ hồ. `NEW` và
`STILL_PRESENT` là nhóm mới và nhóm còn trong báo cáo.

### Chuẩn bị lô DOCX để duyệt

```powershell
python -X utf8 data/legal-dataset-study/stage_corpus_batch.py --stage runtime/download-batch-01 --candidates runtime/download-batch-01/five-candidates.csv --output-dir runtime/intake-review-01
```

Dùng CSV riêng đã được trình tải cập nhật cho lô từ snapshot của dự án.
Lệnh tạo review.json, catalog-patch.csv và bản sao DOCX đủ điều kiện kỹ
thuật trong một thư mục mới. Người duyệt đối chiếu chính văn, cơ quan,
ngày và phạm vi trước khi áp dụng patch theo ID. Các đích ngoài danh mục
được đánh dấu new_catalog_id. Hash trùng file đã có thì bỏ qua. Cùng ID
nhưng khác byte hoặc trạng thái danh mục mâu thuẫn thì giữ để rà.

### Nghiệm thu lô đầu

Hai bản snapshot 36136 và 36140 dùng để thử kỹ thuật. Cổng TTĐT Chính phủ
xác nhận số hiệu, cơ quan và ngày 15/05/2014. Đã kiểm tra các điều mẫu trong
DOCX, nhưng chưa đối chiếu toàn văn và phụ lục với bản ký hoặc xác minh
chuỗi phiên bản ngay trước 01/2017/NĐ-CP.

Trong bản sao kho, chạy cùng mã trước và sau khi thêm hai DOCX.
Số file đọc được tăng từ 3.687 lên 3.689. Hai đích chuyển sang có DOCX
đọc được. Từ S, 44/2014 có 4 cạnh bổ sung dẫn Điều 3 và 47/2014 có 5 cạnh
bổ sung dẫn Điều 4. Các chỉ dẫn ghép còn cần rà. Edge mở được hai báo cáo
PARTIAL, mỗi đích có 2 Text Diff. Chạy lại lô cho 2 ALREADY_PRESENT và
3 NEEDS_SOURCE, không tạo patch mới. Hai tên file dài ngoài lô không được
sao chép vào cả hai mốc trên Windows. Kho chính chưa nhập hai DOCX.
