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

Tài liệu upload được dọn sau từng request. Shared demo lưu trạng thái phiên cấp S, báo cáo theo đích, các phiên bản báo cáo trước khi cập nhật, bằng chứng và quyết định rà soát trong SQLite. Mặc định launcher dùng `runtime/analyses/analysis.sqlite3`; có thể chọn đường dẫn bằng `--analysis-store`. Mở mục **Mở phiên đã lưu trên máy chủ** để đọc lại sau khi khởi động server hoặc đóng tab. Nếu cần đối chiếu tiếp, cung cấp lại S và V1 khớp mã băm; kiểm tra lại danh mục hiện tại trước khi chạy. Chỉ lưu JSON và đoạn bằng chứng đã có trong báo cáo, không lưu file upload gốc hay khóa. Dùng máy chủ loopback một worker. Các bản ghi được giữ đến khi quản trị dọn kho lưu phiên. Định dạng báo cáo này là hợp đồng demo để review theo SRS mục 1.8. API /api/compare và các điểm nhận đích cũ vẫn dùng hợp đồng hiện có.

Kiểm thử API nằm trong test/context_suite/test_s_analysis.py. Kiểm thử UI nhiều đích dùng DOCX thật và catalog kiểm soát ở data/acceptance/run_s_analysis_ui.py. Smoke test CI web kiểm tra cả thao tác tải báo cáo cấp S.

Kiểm tra web bật/tắt truy xuất bằng python data/acceptance/run_s_context_ui.py. Ca bật dùng HTTP giả lập LightRAG để kiểm chứng giao diện và ánh xạ nguồn, cần kiểm chứng provider thật khi máy chủ sẵn sàng.

### Kiểm tra trước khi lưu và trả báo cáo

Validator cấp S kiểm tra ID đích, liên kết chỉ dẫn–thao tác, hash/phiên bản S và V1, thống kê kết luận, nhận định trực tiếp và quyết định rà soát, các mục chưa xử lý và nguồn thao tác của kết quả gián tiếp. Validator cặp vẫn kiểm tra hợp đồng và Text Diff. Kiểm tra nguồn nguyên văn được thực hiện ở bước phân tích khi còn tài liệu. SQLite ghi một phiên bản mới bằng transaction và kiểm tra revision để phát hiện ghi đè đồng thời. Nếu báo cáo không hợp lệ, lần cập nhật bị từ chối và bản lưu trước được giữ.

`GET /api/demo/analyses` liệt kê tối đa 30 phiên gần đây; URI theo `analysis_id` trả báo cáo hiện tại. Lịch sử revision nằm trong bảng `analysis_revisions`; phiên bản schema lưu là 1. Nhận định truy xuất đã lưu vẫn cần kiểm lại nguồn khi index hoặc snapshot đổi.
