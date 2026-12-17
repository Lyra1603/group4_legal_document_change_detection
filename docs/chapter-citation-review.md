# Rà dẫn chiếu theo chương hoặc mục

Khi một quy định của B dẫn chiếu tên chương hoặc mục trong V1, hệ thống đọc các Điều thuộc phạm vi đó từ đúng bản DOCX đã dùng để đối chiếu. Nếu chỉ dẫn S thực sự chạm một Điều trong phạm vi đó, thẻ đích hiển thị quy định B, nguyên văn dẫn chiếu, vị trí và lý do cần rà.

Ở mức chương hoặc mục, hệ thống giữ `NEEDS_REVIEW` về trạng thái rà soát. Nếu báo cáo trực tiếp xác định thay đổi ý nghĩa và từng khía cạnh có trích dẫn khớp V1 trước sửa và phần thay thế trích nguyên văn từ S, hệ thống có thể ưu tiên B với `POTENTIALLY_AFFECTED` và căn cứ `CITATION_SECTION_MEANING_CHANGED`. Các trường hợp thiếu một trong hai đoạn hoặc dùng nội dung suy ra giữ `NOT_ASSESSED`. Dẫn chiếu nhiều mục, phủ định hoặc cấu trúc đích chưa rõ được giữ để đối chiếu. Dữ liệu nằm trong `targets[].related_review` của báo cáo cấp S.

```powershell
python -m unittest test.context_suite.test_indirect_review
```

Nguồn triển khai [HCI PR #35](https://github.com/BACHCONGDUNG/legal-document-review-hitl/pull/35).

Khi backend đã bật phân tích trực tiếp bằng LLM thật, các Điều có quan hệ trong kho được ưu tiên trong giới hạn lượt gọi của một đích. Gợi ý này yêu cầu đồ thị đã xác minh và đúng số hiệu, checksum của V1. Thứ tự các mục trong báo cáo vẫn theo chỉ dẫn S.
