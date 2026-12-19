# Kết quả chuẩn bị hoàn thiện data

Nền: PR #29, commit 7a85e0b. Nhánh nghiên cứu: bachdung/data-readiness-review-20261204. Không nối quality gate vào ingest và không đổi dữ liệu đang chờ merge.

## 1. Hàng xử lý 416 ca lỗi

| Nhóm xử lý | Số ca |
|---|---:|
| HTML không dùng được | 313 |
| Xung đột số ký hiệu | 45 |
| Không có content trong snapshot | 22 |
| Nhãn danh sách | 12 |
| Dạng số chưa hỗ trợ | 9 |
| Bảng chồng ô | 6 |
| File có sẵn chưa xác minh | 5 |
| Ký tự nguồn U+FFFD | 3 |
| Toàn vẹn chữ | 1 |

Đọc lại nguồn cho 313 HTML không dùng được: 309 rỗng/khung; 3 chỉ ảnh; 1 ký tự vô hình. Có chữ cho 81 ca còn lại, cần sửa/đối chiếu đúng nhóm; 22 ID thiếu content được giữ nguyên ID. Có hash và chi tiết nguồn trong failed_snapshot_evidence.json.

## 2. Rà 37 văn bản ngắn

13 Lệnh công bố; 5 văn bản phê chuẩn; 10 ca cần kiểm tra phần quy chế/quy định kèm theo; 9 ca có nội dung riêng. Đây là kết quả phân nhóm theo chữ, chưa chứng nhận nguồn đầy đủ. Chỉ dẫn và nguyên văn nằm trong short_documents_review.csv. Hai nghị quyết miễn thuế nông nghiệp có từ di chúc được gắn cờ duyệt phạm vi, không tự xác nhận là dân sự.

## 3. Chuẩn bị nguồn thay thế 6 ca thiếu toàn văn

Đã lấy 5 PDF từ VBPL, tổng 38 trang và xem trang đầu khớp số/cơ quan/ngày: 104207 (9 trang), 116999 (3), 133814 (8), 152392 (7), 92770 (11). Ba bản scan không có lớp chữ; 116999 có lớp chữ hỏng; 92770 đọc được chữ. Tất cả cần kiểm chứng đầy đủ trước thay corpus.

113111 có tên DOC trong metadata VBPL nhưng đường tải trả 404. Tìm được đầu mối PDF chính thức trên ipvietnam.gov.vn, tải trực tiếp bị lỗi xác thực chứng chỉ; không hạ mức kiểm tra TLS và không tạo file thay thế từ nguồn chưa lấy được.

Có 43 lần lấy bản ghi live chính thức cho 37+6 ca: 42 thành công khớp ID, ID 2305 trả HTTP 500 sau thử lại. Snapshot live giữ riêng với revision dataset đã chốt.

## 4. Khung duyệt corpus

corpus_review_registry.csv có đủ 4.093 ID. Tách nguồn, chuyển đổi, Parser, phạm vi dân sự, phiên bản và quyết định phát hành. Tất cả quyết định phát hành để PENDING; người duyệt phải điền bằng chứng. READY không suy ra từ tải success hoặc độ dài. Quy ước được ghi trong review_registry_schema.json.

## Tiếp theo sau khi main nhận PR #29

1. Thống nhất schema/gate với phần ingest hiện tại; chạy thử một corpus nhỏ đã duyệt.
2. Xử lý 12 lỗi danh sách và 6 bảng bằng tái hiện riêng, giữ phép kiểm bảo toàn chữ.
3. Đối chiếu 45 xung đột số và 9 dạng số trước khi sửa quy tắc.
4. Chốt luồng OCR cho 4 PDF cần xử lý chữ; kiểm tra đầy đủ bản 92770 trước chuyển.
5. Duyệt 10 ca nghi thiếu phần kèm theo, mở rộng nguồn chính thức và duyệt phạm vi dân sự theo nội dung.
6. Xuất manifest corpus đã duyệt, dùng chung cho S→V1, graph và LightRAG; giữ workspace/index cũ tách khỏi snapshot mới.

## Kiểm chứng bảo toàn

CSV metadata, ứng viên và danh sách lỗi giữ nguyên hash. Đủ/duy nhất: 416 hàng lỗi, 37 hàng ngắn, 4.093 hàng registry. Chỉ tạo báo cáo, snapshot và nguồn gốc trong bộ nghiên cứu; không thay DOCX, không đổi trạng thái success/failed, không sửa module sản phẩm hoặc PR #29.
