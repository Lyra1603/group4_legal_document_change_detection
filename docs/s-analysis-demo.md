# Luồng báo cáo cấp S trong demo dùng chung

Nộp S ở trang demo dùng chung rồi bấm **Tìm văn bản gốc**. Báo cáo tổng hợp hiển thị các đích tìm được và các mục đang chờ xử lý. Chọn ứng viên hoặc bổ sung V1 ở từng đích. Báo cáo chi tiết V1–S và bằng chứng được giữ theo đích. Có thể tải JSON tổng hợp ở bất kỳ bước nào.

| Điểm gọi | Đầu vào và kết quả |
| --- | --- |
| POST /api/demo/analyses | Multipart doc_s. Tạo analysis_id và trả báo cáo ban đầu từ Parser, nhận đích và danh mục V1. |
| POST /api/demo/analyses/{analysis_id}/targets/{target_id} | Multipart doc_s, doc_v1, candidate_id tùy chọn nếu lấy từ kho, reference_files tùy chọn. target_id là số hiệu chuẩn hóa từ báo cáo, cần mã hóa khi đưa vào URL. Trả báo cáo cấp S đã cập nhật. |
| GET /api/demo/analyses/{analysis_id} | Trả báo cáo cấp S hiện tại của lượt phân tích. |

Mỗi lượt gắn với hash byte của S và hash danh mục ứng viên tại lúc tìm đích. Mỗi đích có căn cứ chọn V1, hash nguồn, và báo cáo ComparisonReport với ánh xạ v1/s/ref_N. Một chỉ dẫn dùng ID từ vị trí nguồn trong S. instruction_results liên kết ID đó với các amendment_id cục bộ trong từng đích, kể cả khi một chỉ dẫn tách thành nhiều thao tác. Đọc khóa cục bộ theo cặp target_id và amendment_id.

Trong báo cáo, unresolved_amendments giữ phần thiếu V1, cần chọn phiên bản, chưa xác định đích hoặc chưa phân tích được. Thao tác gửi sai V1 hoặc sai S trả lỗi có cấu trúc ở đích đó trong báo cáo, với HTTP 200 cho lần cập nhật thành công báo cáo. Báo cáo so sánh trước được giữ nếu thử lại thất bại. Lượt không tồn tại trả 404. Lượt đang xử lý trả 409. Đối với chỉ dẫn nêu cơ quan địa phương hoặc ngày ban hành, đối chiếu thông tin trong S với header hoặc metadata gắn hash của V1. Nếu nhiều cơ quan trong kho cùng dùng một số hiệu, cần thêm căn cứ để ghép đúng đích. Khi việc xác minh cần danh mục và danh mục đã đổi, hệ thống yêu cầu tìm đích lại.

API cấp S dùng cùng dịch vụ đối chiếu với /api/compare. Bằng chứng truy xuất đã xác minh được lưu theo từng chỉ dẫn và đích. Truy xuất rỗng và đoạn bị từ chối xác minh có mã riêng. Text Diff và kết quả của các đích khác được giữ khi một đích lỗi.

Khi nạp đồ thị ngữ nghĩa, báo cáo cấp S đối chiếu theo văn bản đích, checksum V1 và vị trí Điều/Khoản/Điểm. Tiêu chí kết luận dương tính hiện có cho RG-04 kiểm cả phần trước–sau và nguyên văn tại S, V1, B. Khi thay đổi chạm nguồn cạnh BLDS-319, báo cáo giữ phạm vi cần rà soát cho tới khi có ca tác động riêng. Thử RG-07 với DOCX Công báo và checksum trong [hồ sơ ca](../data/semantic-relation-cases/impact-report-cases.json). coverage.indirect_analysis là PARTIAL sau khi rà trong phạm vi đã hỗ trợ, còn NOT_RUN và indirect_impacts null khi không có đủ dữ kiện để thực hiện. Nếu đã rà và không sinh tác động, danh sách trả rỗng kèm phạm vi. Báo cáo dùng POTENTIALLY_AFFECTED cho ca có căn cứ, giữ điều kiện cần rà soát và không suy ra hiệu lực hoặc tác động trên một hồ sơ thực tế. Chọn V1 vẫn giữ historical_version_verified là false.

Tài liệu upload được dọn sau từng request. Báo cáo chi tiết nằm trong bộ nhớ của một tiến trình, tối đa tám lượt gần nhất với thời gian không hoạt động 30 phút. Mã lượt dùng để đọc lại báo cáo trong demo. Dùng một worker và mạng được nhóm tin cậy. Tải JSON để giữ kết quả khi hết hạn hoặc khởi động lại. Định dạng báo cáo này là hợp đồng demo để review theo SRS mục 1.8. API /api/compare và các điểm nhận đích cũ vẫn dùng hợp đồng hiện có.

Kiểm thử API nằm trong test/context_suite/test_s_analysis.py. Kiểm thử UI nhiều đích dùng DOCX thật và catalog kiểm soát ở data/acceptance/run_s_analysis_ui.py. Smoke test CI web kiểm tra cả thao tác tải báo cáo cấp S.

Kiểm tra web bật/tắt truy xuất bằng python data/acceptance/run_s_context_ui.py. Ca bật dùng HTTP giả lập LightRAG để kiểm chứng giao diện và ánh xạ nguồn, cần kiểm chứng provider thật khi máy chủ sẵn sàng.
