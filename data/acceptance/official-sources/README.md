# Nguồn dẫn xuất phục vụ nghiệm thu kho trống

Nguồn đối chiếu: https://vbpl.vn/botuphap/Pages/vbpq-toanvan.aspx?ItemID=26170

Bản DOCX local trước đó thiếu phần số hiệu mà bộ nhận dạng đọc được. Đã mở trang VBPL chính thức và quan sát số hiệu, cơ quan, ngày cùng toàn văn. Tải trực tiếp HTML từ terminal trả HTTP 403; không lưu trang lỗi như toàn văn. `26170-rendered.json` lưu các dòng 70–448 của văn bản hiển thị do công cụ web đọc được, không phải HTML/PDF gốc và không khẳng định là bản chụp máy chủ vừa cập nhật tại thời điểm xem.

`05_2011_TT-BTP-official-derived.docx` là bản dẫn xuất riêng từ phần chữ này: giữ số hiệu lấy từ nguồn, bỏ ký hiệu liên kết/Markdown của công cụ, mỗi dòng không rỗng thành một đoạn. Có 24 Điều; các phụ lục được dẫn bằng liên kết không nằm trong bản dẫn xuất. Không ghi đè bản raw hoặc corpus; không tự chèn số hiệu do suy đoán vào bản cũ. Layout và ranh giới đoạn có thể khác nguồn gốc.

`26170-provenance.json` ghim URL, hash snapshot, hash DOCX, cách chuyển và giới hạn. Script `prepare_official_v1.py` tạo bản rebuilt-review riêng để đối chiếu, không ghi đè bản đã ghim. DOCX tạo lại có thể đổi byte do metadata ZIP, cần cập nhật hash và chạy lại ca nếu thay nguồn.

AC-07 giữ nguyên kho ứng viên rỗng và tiêu chí. Thêm đầu vào upload có nguồn rõ để kiểm đường thành công; bản raw cũ vẫn được dùng trong đường từ chối an toàn. Nhận dạng được số hiệu không xác minh phiên bản ngay trước S hoặc độ đầy đủ pháp lý; legal_version_verified vẫn false.
