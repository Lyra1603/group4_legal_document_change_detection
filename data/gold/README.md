# DATA-B2 — Bộ đối chiếu V1, S và VBHN

Năm ca đầu là bản nháp để thống nhất cách gán nhãn. Chưa ca nào được kiểm duyệt độc lập. Không đưa thư mục này vào chỉ mục LightRAG hoặc manifest chung.

## Chọn nguồn

Từ gốc repo, dùng Python 3.12 và requirements-demo.txt. Tải artifact DATA-B1 và giải nén vào `runtime/relationships/`, hoặc chạy `python data/legal-dataset-study/download_relationships.py`.

```powershell
python data/legal-dataset-study/find_gold_candidates.py
python -m unittest discover -s test/data_suite
python data/gold/evaluate_linker.py --include-drafts --output runtime/lightrag/b2/preview.json
python data/gold/evaluate_linker.py
```

Script xuất `runtime/gold-candidates.csv`. Mỗi VBHN phải có đúng hai thành viên có metadata, không có cạnh hợp nhất thiếu metadata và có quan hệ sửa đổi hoặc bổ sung một chiều từ S đến V1. Đây là bộ lọc ứng viên. Cần đối chiếu phần mở đầu của văn bản hợp nhất và kiểm tra từng chỉ thị trước khi duyệt.

Có thể truyền `--texts <thư_mục>` với các tệp UTF-8 tên `<id>.txt` để ước lượng số chỉ thị. Ưu tiên Thông tư và Nghị định có 3–15 chỉ thị ước tính. Thêm `--require-sources --output runtime/gold-ready.csv` để chỉ giữ bộ có cả ba tệp và hai số hiệu trong VBHN. Cách đếm theo dòng có thể tính cả tiêu đề chỉ thị.

Các DOCX thí điểm được chuyển từ HTML của dataset th1nhng0/vietnamese-legal-documents, revision `8977887f17be2defae4c5171d55562e1cde7d695` bằng converter của repo. ID nguồn nằm trong từng gold.json. SHA-256 của content.parquet là `69c5b99c7e22bd14075ebc60e8d216e9eb35c4f1ab28bfc4c0bc38a87de45aab`.

## Quy ước đề xuất cho 5 ca đầu

- Manifest dùng chính xác tiêu đề của data/manifest.csv. Mỗi pair_id có bốn dòng cho v1, s, vbhn và gold. File JSON được băm theo byte UTF-8, LF. Tên và trạng thái người duyệt phải đồng nhất trong cùng ca.
- Mỗi phần tử directives tuân theo AmendmentItem. Chỉ thị nhiều đích dùng chung instruction, mỗi đích một target_locator. Chỉ gán nhãn đích thuộc V1 của ca.
- Từng EvidenceRef dùng source_refs của parser. Các block trong cùng trích dẫn được nối bằng xuống dòng. instruction thuộc S. evidence chứa đủ S, V1 và VBHN. before_text và after_text trích từ V1 và VBHN. Khi thêm hoặc bãi bỏ Khoản, so sánh toàn Điều chứa Khoản đó. Giữ dấu chú thích của VBHN trong bản nháp để kiểm tra.
- QUOTED chỉ được ghi khi toàn bộ after_text xuất hiện nguyên văn trong instruction.quote. Với DERIVED, người duyệt cần đối chiếu việc áp dụng chỉ thị và ký hiệu chú thích của VBHN.
- Người gán nhãn kiểm tra bản nháp, ghi tên thật vào annotator. Người khác kiểm tra nguồn, phạm vi, các đích còn thiếu và nội dung từng nhãn. Chỉ sau khi kiểm duyệt mới xử lý cờ needs_review và review_reason, cập nhật SHA-256 của gold.json, ghi reviewer và chuyển review_status sang REVIEWED. Thay đổi nhãn sau đó cần duyệt lại.

## Đánh giá

Mặc định chỉ tính REVIEWED. Khi chưa có ca duyệt, báo cáo chính thức rỗng. Dùng --include-drafts cho kết quả thử. Mỗi khóa gồm mã ca, operation và target_locator. Loại OTHER_DOCUMENT, bỏ phần mô tả vị trí neo sau địa chỉ chuẩn và tính số lần xuất hiện của từng khóa. UNRESOLVED vẫn được tính theo vị trí Linker trả về. Precision hoặc recall không có mẫu số được ghi null. Báo cáo ghi missed, extra, SHA của origin/main cục bộ và HEAD.
