# Giải thích quan hệ cần rà

Sau khi đồ thị và Text Diff xác định một quan hệ có căn cứ, bước giải thích kiểm tra nguyên văn của chỉ dẫn S, V1 trước sửa, đoạn thay thế và quy định sử dụng trong B. Trạng thái rà soát vẫn thuộc về người dùng. Phần tổng hợp chỉ được chọn và sắp xếp các nhận định đã qua kiểm tra nguồn.

Cấu hình qua file môi trường máy chủ truyền cho `backend.shared_demo --provider-env-file`. Bản mặc định vẫn báo kết quả quy tắc. Dùng `POCS_INDIRECT_MODE=mock` để xem chế độ mô phỏng. Để gọi dịch vụ thật, đặt `POCS_INDIRECT_MODE=live`, `POCS_INDIRECT_PROVIDER=groq` hoặc `openai`, `POCS_INDIRECT_MODEL` và `POCS_INDIRECT_API_KEY`. Nếu đã chọn dịch vụ tương thích OpenAI của nhóm, dùng `POCS_INDIRECT_PROVIDER=custom` cùng `POCS_INDIRECT_BASE_URL` dạng HTTPS. Dữ liệu trích của S, V1 và B được gửi đến nhà cung cấp ở chế độ thật. Lưu khóa ngoài Git.

```powershell
python -m unittest test.context_suite.test_indirect_review
```

Cửa sổ nguồn cho cạnh dẫn chiếu giữ các câu mà Text Diff chạm tới. Nếu đoạn nguồn cắt ra xuất hiện nhiều lần và không ánh xạ chắc chắn, hệ thống giữ nguyên đơn vị. Phản hồi chỉ được chấp nhận sau khi kiểm tra nguyên văn và vị trí thay đổi. Lỗi HTTP 500/502/503/504 của provider diễn giải chỉ được thử lại tối đa một lần trong cùng ngân sách.

Test sử dụng V1 và B từ kho, chỉ dẫn S được dựng để tái hiện và provider mô phỏng.
