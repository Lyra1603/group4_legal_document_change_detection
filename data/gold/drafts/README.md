# Bộ ca nháp: case_017–020 (dev) và case_021–026 (test)

## Dev: case_017–020

Đây là bốn cặp S–V1 mới, ban đầu dự định làm tập test độc lập. Cả bốn ca đã được dùng để sửa linker trong commit b2e67f8: trước khi sửa, linker lỗi HTTP 500 ở cả bốn ca khi trích dẫn qua ngắt trang Công báo, và case_018 làm lộ lỗi bãi bỏ cụm từ tại nhiều khoản. Vì vậy cả bốn ca đã được chuyển sang `dev`. Lịch sử sử dụng từng ca ghi trong `case_usage.csv`. Điểm chấm trên các ca này không còn là điểm test độc lập. Bộ ca test thay thế là case_021–026 bên dưới. Nguồn là bản PDF Công báo trong `data/raw/case_05`–`case_08`, chuyển sang DOCX bằng `backend/app/document_processing/pdf_to_docx.py` (pdf2docx 0.5.13) và không sửa chữ. Nhãn được làm bằng cách đọc S và V1 rồi cắt vùng chữ thủ công (xem `preparation_log` trong `manifest.csv`). Khi gán nhãn không chạy linker.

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

## Test: case_021–026

Sáu cặp S–V1 lấy từ kho `data/legal-dataset-study/data/lightrag`, chép nguyên file DOCX. Đây là các ca để đo, không dùng để sửa linker.

Cách chọn: từ các cặp được để dành (chưa dùng khi sửa linker), lọc theo nội dung văn bản: S dài 1.500–20.000 ký tự, có 3–20 lệnh sửa đổi, V1 có ít nhất 3 Điều, V1 chưa có trong bộ gold. Còn 23 cặp, lấy ngẫu nhiên theo thứ tự (`seed 72`). Không xem kết quả linker khi chọn và khi gán nhãn. Sáu cặp rút trúng nhưng bị loại sau khi đọc văn bản:

| S | V1 trong kho | Lý do loại |
|---|---|---|
| 104/2024/QĐ-UBND (Ninh Bình) | 55/2023/QĐ-UBND (Bến Tre) | Trùng số hiệu, khác tỉnh |
| 10/2008/QĐ-UBND (Sơn La) | 03/2008/QĐ-UBND (Quảng Bình) | Trùng số hiệu, khác tỉnh |
| 43/2019/QĐ-UBND (Tây Ninh) | 44/2016/QĐ-UBND (Hà Nội) | Trùng số hiệu, khác tỉnh |
| 07/2023/QĐ-UBND (Hưng Yên) | 77/2021/QĐ-UBND | File V1 thiếu Quy định kèm theo, là phần bị sửa |
| 04/2018/QĐ-UBND (Thanh Hóa) | 2344/2016/QĐ-UBND | File V1 thiếu Quy định kèm theo, là phần bị sửa |
| 08/2023/TT-BTC | 86/2016/TT-BTC | Bãi bỏ toàn bộ văn bản, bộ gold chưa có quy ước nhãn |

| Ca | V1 | S | Chỉ dẫn gán nhãn | Phần chưa gán nhãn |
|---|---|---|---:|---|
| case_021 | 18/2018/NQ-HĐND | 12/2022/NQ-HĐND | 2 | |
| case_022 | 44/2015/TT-BCT | 16/2020/TT-BCT | 15 | Tên Chương III, các Phụ lục, thay cụm từ trên toàn văn bản |
| case_023 | 23/2014/TT-BTNMT | 02/2023/TT-BTNMT | 4 | Khoản 3 Điều 17 (V1 không có khoản này) |
| case_024 | 19/2011/NĐ-CP | 24/2019/NĐ-CP | 16 | Thay cụm từ tại khoản 2 Điều 1 và Mục 6 Chương II (V1 không có nguyên văn cụm từ) |
| case_025 | 45/2011/QĐ-UBND | 21/2014/QĐ-UBND | 3 | |
| case_026 | 63/2011/NĐ-CP | 124/2018/NĐ-CP | 9 | |

Chi tiết phần chưa gán nhãn và chỗ người duyệt cần chốt nằm trong `scope_note` của từng `gold.json`. Hai việc còn thiếu (VBHN, kiểm duyệt độc lập) giống nhóm dev.

## Chấm và cập nhật

Chấm thử (không phải số chính thức):

```powershell
python data/gold/evaluate.py --include-drafts --gold-dir data/gold/drafts --report runtime/eval/drafts/dev.json
```

Lưu ý: chế độ `--include-drafts` không truyền số hiệu V1 đã duyệt cho linker. Linker phải tự đọc số hiệu từ V1.

Quy tắc cho ca mới: nếu dùng lỗi của một ca test để sửa linker, phải chuyển ca đó sang `dev` trong cả `eval_config.json` và cột `split` của `manifest.csv`, rồi thêm một dòng vào `case_usage.csv`. `test/data_suite/test_gold_drafts.py` sẽ báo lỗi nếu ca có `used_for_linker_development=yes` mà vẫn nằm ở test.
