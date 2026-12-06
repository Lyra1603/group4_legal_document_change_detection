# Căn cứ pháp lý và phạm vi xử lý dữ liệu PoCS

## Phân biệt các tầng dữ liệu

Metadata nguồn, ứng viên dân sự, file tải thành công, file có sẵn chưa xác minh, nội dung đọc được và thuộc tính trích được là các trạng thái riêng. ACCEPT/NO_BLOCKING_SIGNAL không phải chứng nhận toàn văn đầy đủ. Parser SUCCESS không chứng nhận hiệu lực pháp lý. Mỗi quy định có thể thiếu những trường ngữ nghĩa không thể hiện trong nguồn; không ép có đủ bộ thuộc tính do dự án thiết kế.

## Quy tắc đã thực hiện trong PR thuộc tính

| Quy tắc | Căn cứ | Hành vi |
|---|---|---|
| ATTACHED_BODY_V1 | VBHN 4231/BTP Điều 63 khoản 4 và chỉ dẫn trong chính DOCX | Tách phần ban hành khỏi Quy định/Quy chế/Điều lệ kèm theo; yêu cầu lời ban hành trong phần cha, tiêu đề và liên kết khớp loại cùng số hiệu cha |
| LEGACY_SOURCE_BODY_V2 | Các nguồn lịch sử đã kiểm chứng span | Nhãn chỉ xác định vị trí, không yêu cầu chuỗi 1–2; giữ heuristic riêng cho cấu trúc không có Điều |
| Định danh thành phần | Metadata có Luật và Nghị quyết cùng 91/2015/QH13 | ID nguồn và bản chụp được giữ; không ghép chỉ theo số hiệu. Điều1 của phần cha và Điều1 của phần kèm theo có component_id khác nhau |
| Tham chiếu và corpus | Danh mục legal-references | Chỉ quét corpus được chỉ định; không tự dùng 13 bản sao tham chiếu như 13 văn bản dân sự |

Bộ đọc phần kèm theo dùng lại cơ chế tách cấu trúc của parser hiện có trên từng phần đã liên kết. Không sửa kết quả parser chung, không đánh dấu văn bản hợp pháp và không cấp semantic_role của cha cho Điều của phần kèm theo. Các thuộc tính này không tự tạo cạnh ngữ nghĩa.

Không có tiêu đề, chỉ dẫn cha hoặc liên kết đúng loại/số hiệu thì phần kèm theo vẫn NEEDS_REVIEW. Bảng, phụ lục thông thường, nội dung trích dẫn và cấu trúc không có Điều trong phần kèm theo chưa được tự công nhận. Nhận diện hiện hỗ trợ tiêu đề QUY ĐỊNH, QUY CHẾ, ĐIỀU LỆ; đây là phạm vi triển khai, không phải danh sách pháp lý đầy đủ.

## Thời gian và phiên bản

Luật 32/2026/QH16 có hiệu lực từ 01/03/2027; tại mốc rà soát 06/12/2026 đây là căn cứ tương lai, không thay ngay toàn bộ quy tắc hiện hành. Luật 64/2025 cần được đọc cùng sửa đổi 87/2025. VBHN 4231 là bản hợp nhất, không đồng nhất với văn bản sửa đổi 187/2025 hoặc văn bản gốc 78/2025. Cần kiểm tra thời điểm và chuyển tiếp trước khi gán luật áp dụng cho một văn bản.

Liên kết REF-4231-ARTICLE-63-4 trong rules.json là căn cứ thiết kế phân vùng. Không mặc định quy định năm 2025 có hiệu lực hồi tố cho văn bản 2006 hoặc 2011; bản thân chỉ dẫn ban hành và dòng liên kết trong DOCX là bằng chứng cấu trúc được dùng cho các ca đó. legal_version_verified vẫn false.

## Công việc chưa được tự động giải quyết

- OCR sáu PDF tham chiếu; giữ bản gốc và đối chiếu trang trước khi sử dụng bản OCR.
- Cập nhật audit chất lượng cho 12 DOCX mới và xác minh 5 skipped_unverified. Không đổi thành success khi chỉ tìm thấy file trên đĩa.
- Kiểm chứng phạm vi dân sự, tính chất VBQPPL và hiệu lực theo thời kỳ bằng người có chuyên môn; tên loại hoặc một nhãn metadata chưa đủ.
- Nhận diện bản hợp nhất, gốc và sửa đổi trong mọi luồng; quan hệ trực tiếp không tự chứng minh tác động ngữ nghĩa.
- Đo precision/recall bằng bộ nhãn độc lập. Số file có thuộc tính chỉ phản ánh độ phủ mẫu nhận diện.
