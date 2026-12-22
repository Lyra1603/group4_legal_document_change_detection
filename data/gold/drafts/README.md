# Bộ ca nháp: case_017–020 (dev)

Đây là bốn cặp S–V1 mới, ban đầu dự định làm tập test độc lập. Cả bốn ca đã được dùng để sửa linker trong commit b2e67f8: trước khi sửa, linker lỗi HTTP 500 ở cả bốn ca khi trích dẫn qua ngắt trang Công báo, và case_018 làm lộ lỗi bãi bỏ cụm từ tại nhiều khoản. Vì vậy cả bốn ca đã được chuyển sang `dev`. Lịch sử sử dụng từng ca ghi trong `case_usage.csv`. Điểm chấm trên các ca này không còn là điểm test độc lập. Cần chuẩn bị một bộ ca test mới chưa từng dùng để chỉnh linker. Nguồn là bản PDF Công báo trong `data/raw/case_05`–`case_08`, chuyển sang DOCX bằng `backend/app/document_processing/pdf_to_docx.py` (pdf2docx 0.5.13) và không sửa chữ. Nhãn được làm bằng cách đọc S và V1 rồi cắt vùng chữ thủ công (xem `preparation_log` trong `manifest.csv`). Khi gán nhãn không chạy linker.

Thư mục này tách khỏi `data/gold/case_*` vì còn thiếu hai thứ, nên chưa thể đưa vào gói gold chính:

1. **VBHN.** `test_manifest_sources_and_labels` đòi mỗi ca có đủ `v1`, `s`, `vbhn`, `gold`. Phiên làm việc này không truy cập được vbpl.vn và congbao.chinhphu.vn.
2. **Kiểm duyệt độc lập.** Mọi dòng đều là `UNREVIEWED`, annotator là `Claude (draft)`.

Khi đủ hai thứ trên, chuyển thư mục ca vào `data/gold/`, gộp các dòng vào `data/gold/manifest.csv` (thêm dòng `vbhn`) và đưa ID ca vào `splits.dev` trong `data/gold/eval_config.json`.

| Ca | V1 | S | Chỉ dẫn gán nhãn | Phần chưa gán nhãn |
|---|---|---|---:|---|
| case_017 | 51/2021/TT-BTC | 20/2025/TT-BTC | 5 | Phụ lục I |
| case_018 | 116/2020/NĐ-CP | 60/2025/NĐ-CP | 16 | Mẫu số của Phụ lục. Khoản 4 Điều 12 (S bỏ cụm "hoặc đấu thầu", nhưng V1 viết ", đấu thầu") |
| case_019 | 43/2017/NĐ-CP | 111/2021/NĐ-CP | 13 | Phụ lục I, IV, V. Điều 24 trong S chỉ có khoản 1, 4, 5 và thiếu ngoặc đóng, người duyệt cần chốt |
| case_020 | 132/2020/NĐ-CP | 20/2025/NĐ-CP | 4 | Phụ lục I |

Chấm thử (không phải số chính thức):

```powershell
python data/gold/evaluate.py --include-drafts --gold-dir data/gold/drafts --report runtime/eval/drafts/dev.json
```

Lưu ý: chế độ `--include-drafts` không truyền số hiệu V1 đã duyệt cho linker. Linker phải tự đọc số hiệu từ V1.

Quy tắc cho ca mới: nếu dùng lỗi của một ca test để sửa linker, phải chuyển ca đó sang `dev` trong cả `eval_config.json` và cột `split` của `manifest.csv`, rồi thêm một dòng vào `case_usage.csv`. `test/data_suite/test_gold_drafts.py` sẽ báo lỗi nếu ca có `used_for_linker_development=yes` mà vẫn nằm ở test.
