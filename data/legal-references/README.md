# Tài liệu tham chiếu pháp lý của PoCS

Các tài liệu này làm căn cứ thiết kế và review, không được tự trộn vào corpus dân sự ở legal-dataset-study/data/lightrag. CLI trích thuộc tính mặc định vẫn dùng thư mục corpus đó; khi nạp LightRAG cần chỉ định đúng thư mục dữ liệu. Không dùng số file tham chiếu để tăng số văn bản dân sự đã xử lý.

## Danh mục và xuất xứ

manifest.csv có 13 bản sao file, 11 tài liệu khác nhau. Ba bản Luật 64/2025 giống byte được giữ nguyên theo nhóm người dùng đã phân loại; duplicate_of xác định bản trùng, không coi thành ba văn bản pháp lý. Giữ nguyên toàn bộ file nguồn.

reference_url là đường dẫn đối chiếu, không khẳng định đó là URL đã tải file local. original_download_url đang trống vì chưa có lịch sử tải. dataset_ids lấy từ metadata theo cả số hiệu và loại văn bản; ID trong tên file không tự coi là ID dataset. Trong metadata có cả Bộ luật và Nghị quyết mang số 91/2015/QH13, nên không ghép bằng số hiệu đơn lẻ.

Sáu PDF là bản scan, cần OCR hoặc bản chữ song song; chữ ký số đọc được không phải toàn văn. Không sửa hoặc thay thế bản gốc bằng OCR. OCR cần giữ trang và trạng thái kiểm chứng.

## Căn cứ sử dụng

| Nhóm | Sử dụng |
|---|---|
| 01 | Phân loại văn bản theo loại, thẩm quyền và thời kỳ; không tự suy ra từ tên loại |
| 02 | Khung phạm vi dân sự, không thay thế nhãn kiểm chứng corpus |
| 03 | Cấu trúc, số hiệu, văn bản được ban hành kèm theo; NĐ 30 và VBQPPL có phạm vi khác nhau |
| 04 | Phiên bản áp dụng và chuyển tiếp; Luật 32/2026 hiệu lực từ 01/03/2027, không dùng như luật đã có hiệu lực tại 06/12/2026 |
| 05 | Phân biệt bản hợp nhất với văn bản sửa đổi và bản gốc |
| 06 | Loại quan hệ, phạm vi sửa đổi và rà soát tác động |
| 07 | Xuất xứ, dữ liệu đầy đủ và quản lý bản chụp |

rules.json liên kết quy tắc đã dùng trong code với vị trí và hash tài liệu. Đây là căn cứ thiết kế cần kiểm tra phạm vi thời gian, không phải chứng nhận tuân thủ pháp luật cho mọi tài liệu trong corpus. Không có căn cứ trong bộ tài liệu này để bắt mọi văn bản có đủ các trường ngữ nghĩa do dự án thiết kế.

## Giới hạn dữ liệu đang biết

Catalog có 3.689 bản ghi tải thành công và 404 bản ghi failed. Trong 404 có 5 skipped_unverified: file tồn tại nhưng chưa xác minh cùng dataset/revision. Báo cáo corpus_quality_audit.csv hiện mới phủ 3.682 file, thiếu 12 DOCX bổ sung; không dùng báo cáo cũ để khẳng định chất lượng toàn bộ 3.694 file. Chưa thay đổi các trạng thái nguồn chỉ để tăng tỷ lệ thành công.
