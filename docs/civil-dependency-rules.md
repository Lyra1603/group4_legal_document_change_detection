# Chuẩn hóa quy định và xét phụ thuộc dân sự

Lệnh chạy ngoại tuyến ở gốc repo, sau khi có kết quả của backend.civil_semantic_cli.
Thay đường dẫn bằng thư mục đã có attribute-index.json, nodes.json và attributes.jsonl.
Dùng thư mục đầu ra mới cho từng lần chạy.

```powershell
python -B -m backend.civil_dependency_cli --knowledge-results runtime/knowledge --output-dir runtime/sd-01
```

Lệnh đối chiếu hash kho DOCX và CSV trước và sau khi chạy. Chỉ sử dụng bản trích xuất từ nguồn tin cậy.
Hash của kho không xác thực nội dung của từng dòng JSONL. Chỉ dùng kết quả khi có summary.json.
Không gọi API. Không sửa đồ thị hoặc tự xác nhận quan hệ.

## Đầu vào và kết quả

- documents.json lưu metadata theo document_id. version là SHA-256 của tệp, không chứng nhận phiên bản pháp lý.
- atoms.jsonl.gz lưu từng mệnh đề. start và end là khoảng nửa mở trong đoạn gốc, tính bằng ký tự Python.
  Một thuộc tính có inherited=true có thể nằm trước mệnh đề trong cùng đoạn. Kiểm tra parent_id và source_ref.
  missing_fields là các trường chưa xác định. confidence=null khi chưa có hiệu chuẩn.
  Bộ tách xử lý mẫu nối rõ, không tự suy đoán chủ thể ẩn. Cụm phức tạp, phủ định và phạm vi dùng chung cần rà soát.
- decisions.jsonl lưu hai quyết định có hướng cho mỗi cặp. source phụ thuộc target. Đối chiếu ID và versions với bản atom của cùng lần chạy.
  REJECTED có nghĩa là cặp không đạt bộ lọc theo chiều xét. NEEDS_REVIEW có trở ngại về dữ liệu, phạm vi hoặc phiên bản.
  NEEDS_LLM là ứng viên qua bộ lọc, cần xác minh tiếp. Mọi kết quả đều chưa phải cạnh chính thức.
- summary.json đếm theo hướng. Một hướng có thể khớp nhiều nhóm. Mặc định lấy tối đa ba văn bản đầu tiên mỗi nhóm, vai trò và khái niệm để thử.
  Mẫu thiên lệch theo thứ tự tệp, không dùng để ước lượng độ chính xác hoặc số quan hệ toàn kho.
- Dùng thêm `--pairs runtime/pairs.jsonl` để xét các cặp đã chọn từ cùng snapshot với cùng phiên bản bộ tách.
  Mỗi dòng có dạng `{"source":"<id atom A>","target":"<id atom B>"}`. Không cần lặp chiều ngược.

## Các nhóm dấu hiệu

| Mã | Phía phụ thuộc | Phía làm căn cứ |
|---|---|---|
| SD-01 | Dùng khái niệm | Định nghĩa |
| SD-02 | Áp dụng cho chủ thể | Xác định tư cách chủ thể |
| SD-03 | Điều chỉnh loại tài sản | Phân loại tài sản |
| SD-04 | Viện điều kiện | Đặt điều kiện |
| SD-05 | Quyền yêu cầu | Nghĩa vụ đối ứng |
| SD-06 | Quá hạn | Đặt thời hạn có đơn vị thời gian |
| SD-07 | Áp dụng mức | Giá trị tiền hoặc tỷ lệ |
| SD-08 | Yêu cầu hoàn tất thủ tục | Quy trình, hồ sơ |
| SD-09 | Phát sinh, chấm dứt | Mốc sự kiện |
| SD-10 | Trách nhiệm khi vi phạm | Quy định nghĩa vụ |
| SD-11 | Quy tắc chung | Ngoại lệ |
| SD-12 | Quy định áp dụng | Phạm vi áp dụng |

Các mã là giả thuyết kỹ thuật. Ví dụ đối chiếu với [Bộ luật Dân sự 91/2015/QH13 trên CSDL quốc gia](https://vbpl.vn/FileData/TW/Lists/vbpq/Attachments/95942/VanBanGoc_91.2015.QH13.P1.pdf).
Điều 105 minh họa phân loại tài sản, Điều 117 về điều kiện, Điều 278 về thời hạn và Điều 357 về chậm trả tiền.
Dùng dữ liệu mã 95942, block:1622 để kiểm tra trích xuất Điều 357. Ví dụ trong cùng văn bản không tạo cạnh liên văn bản.
Các ca tổng hợp trong test.context_suite.test_civil_dependencies chỉ kiểm tra cơ chế lọc.
Chưa có bộ nhãn chuyên gia xác nhận độ chính xác của 12 nhóm.

## Rà soát theo ngữ cảnh và chạy lại tập cố định

civil_scope.annotate ghi context trên từng mệnh đề. Các danh sách rỗng và giá trị null
biểu thị chưa nhận diện. Phạm vi phủ định và ngoại lệ chỉ là đoạn khớp quy tắc,
chưa chứng minh đầy đủ phạm vi chi phối của câu. Địa bàn suy ra từ tên cơ quan
địa phương khi nhận diện được. Không tự xác nhận hiệu lực từ ngày trong CSV.

Để đo thay đổi mà không đổi mẫu, dùng thư mục kết quả cũ chứa summary.json,
decisions.jsonl, documents.json, atoms.jsonl.gz. Lệnh sau kiểm tra snapshot,
giữ nguyên hai ID và phiên bản theo đúng chiều đã lưu, bổ sung ngữ cảnh và xét lại
từng hướng NEEDS_REVIEW. Không tìm cặp mới hoặc xét lại những hướng từng bị loại.

```powershell
python -B -m backend.civil_dependency_replay --source runtime/sd-audit-02 --output-dir runtime/sd-replay-new
python -B -m unittest test.context_suite.test_civil_scope test.context_suite.test_civil_dependencies test.context_suite.test_civil_semantic_graph -q
```

comparison.csv đối chiếu từng hướng. Cột excluded nêu lý do loại từng nhóm SD.
summary.json đếm lý do đầu tiên cho hướng bị loại hoàn toàn. Có thể có nhiều nhóm trên cùng hướng.
Dùng civil_dependency_cli với thư mục mới để dựng lại toàn bộ mệnh đề nếu cần.

### Bộ hồi quy civil_scope_cases.json

- Ca 1–43 là mẫu đã đọc thủ công để phát triển quy tắc. Hai ca 25, 33 chỉ cần giữ rà soát theo SD-08 và SD-02.
- Ca 44–47 xét nhánh đăng ký quyền sử dụng đất thuộc phạm vi điểm a khoản 1 Điều 6 [NĐ 99/2022, bản hợp nhất](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/4/2161-vbhn-btp.pdf).
  Phía sử dụng mốc là Điều 297, 298, 319 [BLDS 2015](https://thuvienphapluat.vn/van-ban/Quyen-dan-su/Bo-luat-dan-su-2015-296215.aspx)
  và khoản 2 Điều 23 [NĐ 21/2021](https://thuvienphapluat.vn/van-ban/Quyen-dan-su/Nghi-dinh-21-2021-ND-CP-huong-dan-Bo-luat-Dan-su-bao-dam-thuc-hien-nghia-vu-468069.aspx).
  Chỉ xét dấu hiệu SD-09, không mở rộng sang nhánh nắm giữ tài sản.
- Ca 48–49 dùng khoản 1 Điều 2 và khoản 1 Điều 6 [NQ 01/2021/NQ-HĐTP](https://thuvienphapluat.vn/van-ban/Trach-nhiem-hinh-su/Nghi-quyet-01-2021-NQ-HDTP-huong-dan-ap-dung-Dieu-201-cua-Bo-luat-Hinh-su-471888.aspx)
  sử dụng mức lãi suất của khoản 1 Điều 468 BLDS. Đây là đối chứng có dẫn chiếu, giao thoa hình sự và dân sự.
- Các đối chứng kiểm tra hướng sử dụng thuộc tính trong phạm vi cụ thể, không khẳng định thứ bậc hay hiệu lực hiện hành.
  Chưa có tập kiểm định độc lập cho 12 nhóm.

## Rà soát cặp vai trò pháp lý

Từ bản cập nhật sau 41a6735, civil_roles.py nhận diện các cặp vai trò có hướng trên mệnh đề.
Mỗi dấu hiệu giữ nguyên đoạn trích và vị trí. Hai phía phải khớp cùng chức năng.
Kênh tìm ứng viên dùng các vai trò này trong requires/provides. Kết quả mới gắn
CHECK_ROLE_SCOPE để rà thủ công, chưa xác nhận cạnh và chưa xác nhận hiệu lực.
Cần trích lại mệnh đề từ nguồn để nhận vai trò mới trên các bản xuất cũ.

Bộ 12 cặp đã được xem khi phát triển nên chỉ dùng cho hồi quy. Trên cặp cố định,
số ca đúng nhóm và chiều tăng từ 0 lên 11. Không phát sinh gợi ý trên 12 ca đối chứng
và 12 chiều ngược. SD-07 cần thông tin phân biệt thiệt hại về người và tài sản.
Không đưa ghi chú tình huống của người gán nhãn vào đầu vào máy.
Các kết quả này chưa đo khả năng tìm kiếm trên toàn kho hoặc độ chính xác pháp lý.

Chạy từ gốc dự án bằng `python -B -m unittest test.context_suite.test_civil_roles test.context_suite.test_sd_holdout`.
