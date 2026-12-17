# Giải thích quan hệ cần rà

Sau khi đồ thị và Text Diff xác định một quan hệ có căn cứ, bước giải thích kiểm tra nguyên văn của chỉ dẫn S, V1 trước sửa, đoạn thay thế và quy định sử dụng trong B. Trạng thái rà soát vẫn thuộc về người dùng. Phần tổng hợp chỉ được chọn và sắp xếp các nhận định đã qua kiểm tra nguồn.

Cấu hình qua file môi trường máy chủ truyền cho `backend.shared_demo --provider-env-file`. Bản mặc định vẫn báo kết quả quy tắc. Dùng `POCS_INDIRECT_MODE=mock` để xem chế độ mô phỏng. Để gọi dịch vụ thật, đặt `POCS_INDIRECT_MODE=live`, `POCS_INDIRECT_PROVIDER=groq` hoặc `openai`, `POCS_INDIRECT_MODEL` và `POCS_INDIRECT_API_KEY`. Dữ liệu trích của S, V1 và B được gửi đến nhà cung cấp ở chế độ thật. Lưu khóa ngoài Git.

```powershell
python -m unittest test.context_suite.test_indirect_review
```

Test sử dụng V1 và B từ kho, chỉ dẫn S được dựng để tái hiện và provider mô phỏng.
