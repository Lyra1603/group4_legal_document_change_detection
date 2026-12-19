# Sửa lỗi danh sách và thử xuất chữ bảng chồng ô

Nền: PR #29 và nhánh nghiên cứu readiness. Tập thử gồm đúng 12 LIST_LABEL_INTEGRITY và 6 TABLE_OVERLAP, lấy nguyên HTML từ revision 8977887f17be2defae4c5171d55562e1cde7d695.

## Kết quả

- Baseline: 0/18 tạo DOCX, tái hiện đúng 12 lỗi nhãn và 6 bảng chồng ô.
- Sau sửa, chế độ mặc định: 12/12 danh sách chuyển được; 6 bảng vẫn bị chặn.
- Chế độ thử linearize: 6/6 bảng có bản chữ cần duyệt. Không coi các file này là bảng đã bảo toàn quan hệ cột.
- Đối chiếu độc lập: 18/18 bản thử giữ toàn bộ chữ/thứ tự nguồn khi bỏ khoảng trắng và đúng nhãn sinh thêm được ghi trong report. Không chứng minh bố cục, khoảng cách từ hay toàn vẹn nguồn gốc pháp lý.
- 122 test dữ liệu và xử lý văn bản đạt.

## Nguyên nhân và cách sửa

Danh sách rỗng: HTML chứa li rỗng, nbsp hoặc chỉ thẻ không có chữ. Bộ chuyển tạo nhãn có dấu cách cuối, bước trim đoạn cắt dấu cách rồi kiểm tra prefix thất bại. Sửa bằng cách ghi nhãn không có dấu cách cuối khi mục rỗng; giữ mục và số tiếp theo. Không bỏ mục hoặc sửa số văn bản.

Danh sách lồng không có chữ của mục cha: nhiều nhãn có thể cùng đứng trước một đoạn; map cũ chỉ giữ nhãn cuối. Sửa map lưu toàn bộ prefix theo thứ tự thực tế trước khi so với chữ nguồn.

Bảng: các nguồn có rowspan/colspan tạo hình chữ nhật chồng nhau, cả ô trống lẫn ô có nội dung. Không có đủ bằng chứng để tự đoán lại lưới. Mặc định tiếp tục reject. Tùy chọn table_overlap_policy=linearize chỉ duyệt chữ theo thứ tự hàng/ô trong DOM, giữ nested content và cảnh báo TABLE_OVERLAP_LINEARIZED. Bắt buộc report; report ghi số bảng tuyến tính hóa và table_layout_verified=false. Chưa nối chế độ này vào downloader hoặc ingest.

## File bằng chứng

- input-html/: 18 HTML nguồn đã cache, đối chiếu hash giữa các lượt.
- baseline-results.csv: kết quả trước sửa.
- fixed-strict-results.csv và fixed-strict/: kết quả sau sửa theo mặc định; 12 DOCX và report.
- table-review-results.csv và table-review/: 6 DOCX thử có cảnh báo mất bố cục.
- independent-verification.csv: hash đầu vào/đầu ra, độ dài chữ chuẩn hóa và xác nhận khớp toàn bộ chữ theo đúng thứ tự.
- summary.json: số liệu trước/sau.

## Chạy lại trong thư mục đầu ra mới

```powershell
python -B data/legal-dataset-study/retest_list_table_conversion.py --label retry-strict
python -B data/legal-dataset-study/retest_list_table_conversion.py --label retry-table --table-policy linearize --group TABLE_OVERLAP
```

Không dùng lại label đã tạo DOCX vì bộ chuyển không ghi đè. Đã nhập 12 DOCX danh sách vào corpus local theo list-import-results.json: 3.689 success, 404 failed, 3.694 DOCX thực tế. Giữ metadata và các dòng không liên quan. Sáu bản bảng chưa nhập và cần duyệt trước mọi sử dụng phân tích. Các báo cáo baseline/thử nghiệm giữ số liệu tại thời điểm thử; báo cáo import ghi trạng thái sau nhập.
