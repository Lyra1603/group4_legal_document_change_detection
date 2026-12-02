# Pilot quan hệ ngữ nghĩa dân sự

Chuyển quy tắc và CLI từ [HCI PR #3](https://github.com/BACHCONGDUNG/legal-document-review-hitl/pull/3) tại 3847de2f9ad997c244e118c9999887b4d5914732. Pilot xuất kết quả riêng. Chiều cạnh ngữ nghĩa dùng trong pilot là **quy định xác định mốc → quy định sử dụng mốc**. Quy ước áp dụng cho sản phẩm còn cần thống nhất theo BRD §8.7 và SRS §1.9. Đồ thị quan hệ trực tiếp từ PoCS PR #23 tiếp tục dùng cho web.

Chạy từ gốc PoCS sau khi cài requirements-demo.txt. Chọn thư mục mới mỗi lượt.

~~~powershell
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/civil-semantic-cases
~~~

CLI khớp đường dẫn chính xác với CSV và kiểm tra ID, số hiệu, SHA-256 của ba DOCX trong sources.json trước khi thử. Kết quả giữ Điều/Khoản/Điểm, vị trí block, khoảng ký tự và nguyên văn của hai đầu cạnh. Nhiều ứng viên cùng số hiệu hoặc thiếu định danh/bản chụp được xếp vào diện rà soát. Hash xác định bản chụp đã đọc. Phiên bản pháp lý và hiệu lực cần kiểm chứng riêng.

| Ca | Kỳ vọng |
| --- | --- |
| RG-04 | Khoản 2 Điều 23 NĐ 21/2021 dùng mốc đăng ký do điểm a khoản 1 Điều 6 NĐ 99/2022 xác định. Hai DOCX được kiểm tra số hiệu đối ứng. |
| RG-05 | Khoản 5 Điều 23 dùng mốc gửi tài sản ký quỹ. Quy tắc từ chối gán quan hệ với mốc đăng ký quyền sử dụng đất. |
| RG-06 | Chỉ dẫn đổi tên cơ quan tại Điều 10 không chạm quy định nguồn tại Điều 6. Trả NO_IMPACT_SHOWN trong phạm vi chỉ dẫn đang xét. |
| BLDS-319 | Khoản 2 Điều 319 dùng mốc đăng ký để xác định hiệu lực đối kháng. |

RG-06 dùng đoạn chỉ dẫn và vị trí nguồn chuyển từ fixture HCI. Đoạn này là tham chiếu ngoài kho DOCX PoCS. Pilot đối chiếu vị trí Điều 10 với cạnh dựa trên Điều 6 và giữ giới hạn kiểm chứng trong kết quả. Đánh giá tác động dương tính cần ca có nội dung trước/sau đã đối chiếu và quy định B sử dụng đúng phần thay đổi. Đợt này chưa có ca như vậy.

Kết quả sinh trong runtime gồm attributes.jsonl, nodes.json, relations.json, statistics.json và cases.json. Bỏ cờ --verify-cases để khảo sát toàn thư mục. Báo cáo toàn kho có thể lớn.
