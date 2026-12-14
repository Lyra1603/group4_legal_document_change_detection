# Nghiệm thu danh mục S–V1

Chạy từ gốc repo với môi trường Python đã cài phụ thuộc kiểm thử:

```powershell
python -X utf8 -m data.acceptance.audit_s_v1 --output-dir runtime/s-v1-audit
```

Script chạy API nội bộ với danh mục thật, không gọi dịch vụ bên ngoài.
Danh mục JSON ghi SHA-256 của S, ứng viên theo đích và thông tin V1
đã thử. CSV liệt kê đích thiếu ứng viên, đích có nhiều ứng viên và
chỉ dẫn chưa xác định đích, kèm trích đoạn để rà soát.

Ba ca kỳ vọng: 08/2014/TT-BTP có hai đích, 152/2024/NĐ-CP có đích
62/2015/NĐ-CP, 01/2017/NĐ-CP có ba đích. Ca đầu kiểm thêm Text Diff cho
cả hai V1. Bản 05/2011 là DOCX dẫn xuất từ nguồn VBPL, thiếu các phụ lục
được liên kết. Xem official-sources/26170-provenance.json.
Hash và Text Diff chỉ xác nhận file đã dùng và khả năng đối chiếu.
Cần xác minh riêng chuỗi sửa đổi và phiên bản pháp lý trước S.
