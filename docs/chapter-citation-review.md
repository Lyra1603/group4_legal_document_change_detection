# Rà dẫn chiếu theo chương hoặc mục

Khi một quy định của B dẫn chiếu tên chương hoặc mục trong V1, hệ thống đọc các Điều thuộc phạm vi đó từ đúng bản DOCX đã dùng để đối chiếu. Nếu chỉ dẫn S thực sự chạm một Điều trong phạm vi đó, thẻ đích hiển thị quy định B, nguyên văn dẫn chiếu, vị trí và lý do cần rà.

Ở mức chương hoặc mục, hệ thống giữ kết quả `NOT_ASSESSED` về tác động và `NEEDS_REVIEW` về trạng thái rà soát. Dẫn chiếu nhiều mục, phủ định hoặc cấu trúc đích chưa rõ được giữ để đối chiếu. Dữ liệu nằm trong `targets[].related_review` của báo cáo cấp S.

```powershell
python -m unittest test.context_suite.test_indirect_review
```

Nguồn triển khai [HCI PR #35](https://github.com/BACHCONGDUNG/legal-document-review-hitl/pull/35).
