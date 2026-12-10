# Khôi phục 12 DOCX bị lỗi nhãn danh sách

HTML lấy từ th1nhng0/vietnamese-legal-documents, revision 8977887f17be2defae4c5171d55562e1cde7d695. Tập nguồn giữ nguyên trong input-html; manifest.json ghi ID, hash HTML/DOCX và đường dẫn tương đối từ gốc repo.

Mục li rỗng/nbsp bị mất dấu cách cuối sau khi lưu DOCX làm kiểm tra nhãn thất bại. Mục cha không có chữ trong danh sách lồng có nhiều nhãn chung một đoạn, nhưng map cũ chỉ nhớ một nhãn. Bản sửa giữ mục rỗng, số tiếp theo và đầy đủ thứ tự các nhãn sinh thêm. Không sửa chữ pháp luật hay ID metadata.

12 ca từ failed thành success; DOCX ở data/legal-dataset-study/data/lightrag, không giữ bản DOCX trùng trong thư mục bằng chứng. Hai CSV chỉ cập nhật 12 ID. Thử bảng chồng ô và chế độ linearize nằm ngoài PR; bảng chồng ô tiếp tục bị chặn theo mặc định.

Bằng chứng chỉ xác nhận chuyển đổi giữ chữ/thứ tự khi bỏ khoảng trắng và đối chiếu nhãn đã ghi. Không chứng minh bố cục, nội dung ảnh, nguồn đã đủ toàn văn hoặc tính hợp lệ pháp lý. Cảnh báo không nhúng ảnh/không dựng CSS được giữ trong report; cần duyệt bố cục trước khi phân tích phụ thuộc bảng hoặc ảnh.

Tái lập từ gốc repo, cần môi trường Python có requirements của dự án:

```powershell
python -B data/conversion-experiments/list-label-recovery/verify_recovery.py
python -B -m unittest test.unit.document_processing.test_html_to_docx -v
```

Script tạo DOCX lại trong thư mục tạm, kiểm tra hash nguồn, file đã bàn giao, trạng thái CSV và đối chiếu toàn bộ chữ. Không ghi đè kho, không truy cập mạng. Nhãn success là tải/chuyển thành công, không phải đã duyệt pháp lý.
