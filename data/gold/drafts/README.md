# Bộ ca nháp: case_017–040 (đều là dev)

## Dev: case_017–020

Đây là bốn cặp S–V1 mới, ban đầu dự định làm tập test độc lập. Cả bốn ca đã được dùng để sửa linker trong commit b2e67f8: trước khi sửa, linker lỗi HTTP 500 ở cả bốn ca khi trích dẫn qua ngắt trang Công báo, và case_018 làm lộ lỗi bãi bỏ cụm từ tại nhiều khoản. Vì vậy cả bốn ca đã được chuyển sang `dev`. Lịch sử sử dụng từng ca ghi trong `case_usage.csv`. Điểm chấm trên các ca này không còn là điểm test độc lập. Hiện không còn ca test độc lập nào (xem case_036–040 bên dưới). Nguồn là bản PDF Công báo trong `data/raw/case_05`–`case_08`, chuyển sang DOCX bằng `backend/app/document_processing/pdf_to_docx.py` (pdf2docx 0.5.13) và không sửa chữ. Nhãn được làm bằng cách đọc S và V1 rồi cắt vùng chữ thủ công (xem `preparation_log` trong `manifest.csv`). Khi gán nhãn không chạy linker.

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

## Dev: case_021–026

Sáu cặp S–V1 lấy từ kho `data/legal-dataset-study/data/lightrag`, chép nguyên file DOCX. Ban đầu đây là bộ test. Sau khi chấm, các lỗi ở nhóm ca này đã được dùng để sửa linker (commit 586ed12 trên nhánh `bachdung/linker-payload-forms`), nên cả sáu ca chuyển sang `dev`.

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

## Dev: case_027–035

Chín cặp S–V1 lấy từ cùng tập để dành, chép nguyên file DOCX, tổng cộng 83 chỉ dẫn. Ban đầu đây là bộ test: trước khi xem từng lỗi, linker ở main 7b6f00c đạt 62/83 đúng vị trí (F1 84,4%) và 48/83 đúng nội dung (F1 65,3%). Đó là điểm độc lập cuối cùng. Sau đó các lỗi còn lại đã được dùng để sửa linker (commit a6e3a7f trên nhánh `bachdung/linker-held-cases`), nên cả chín ca chuyển sang `dev`. Điểm sau khi sửa cho biết các ca này đã được xử lý, không cho biết linker làm tốt đến đâu trên văn bản mới.

Cách chọn: bỏ cặp có V1 khác cơ quan ban hành, cặp chỉ bãi bỏ cả văn bản và cặp đã có trong bộ gold chính. Từ phần còn lại, người gán nhãn chọn các văn bản trung ương và địa phương có độ dài và cách viết khác nhau; việc chọn này không ngẫu nhiên. Không xem kết quả linker của từng cặp trước khi gán nhãn. Trước đó các cặp để dành chỉ được dùng để đếm tổng số chỉ dẫn dựng được và lỗi hệ thống. case_033, case_034 và case_035 được thêm sau khi đã thấy điểm tổng của sáu ca đầu. Hai cặp bị loại sau khi đọc:

- 11/2015/TT-BTP sửa 08/2014/TT-BTP: V1 cũng là văn bản sửa đổi và S sửa các Điều nằm trong phần trích của V1, bộ gold chưa có cách ghi đích dạng này.
- 19/2024/TT-NHNN sửa 08/2023/TT-NHNN: trùng case_010.

| Ca | V1 | S | Chỉ dẫn gán nhãn | Phần chưa gán nhãn |
|---|---|---|---:|---|
| case_027 | 04/2021/TT-BTC | 14/2022/TT-BTC | 2 | Điều 1 của S (sửa văn bản khác) |
| case_028 | 04/2000/NĐ-CP | 66/2001/NĐ-CP | 20 | |
| case_029 | 61/2009/NĐ-CP | 135/2013/NĐ-CP | 19 | Tên Nghị định, thay cụm từ trên toàn văn bản |
| case_030 | 10/2020/TT-BTP | 10/2025/TT-BTP | 4 | Phụ lục; “Bộ Tư pháp” tại khoản 3 Điều 7 (V1 không có cụm từ này) |
| case_031 | 1179/2011/QĐ-UBND | 3869/2011/QĐ-UBND | 2 | |
| case_032 | 81/2014/QĐ-UBND | 32/2019/QĐ-UBND | 8 | “Địa điểm nộp hồ sơ” trong câu dẫn khoản 1 Điều 5 và Điều 6 |
| case_033 | 62/2015/NĐ-CP | 152/2024/NĐ-CP | 25 | Khoản 2 Điều 4 của S (sửa văn bản khác) |
| case_034 | 40/2017/QĐ-UBND | 36/2020/QĐ-UBND | 1 | |
| case_035 | 156/1999/QĐ-UB | 80/2000/QĐ-UB | 2 | |

Chi tiết và chỗ người duyệt cần chốt nằm trong `scope_note` của từng `gold.json`. Hai việc còn thiếu giống nhóm dev.

## Chấm và cập nhật

Chấm thử (không phải số chính thức):

```powershell
python data/gold/evaluate.py --include-drafts --manifest-numbers --gold-dir data/gold/drafts --split dev --report runtime/eval/drafts/dev.json
```

`--manifest-numbers` truyền số hiệu V1 ghi trong `manifest.csv` cho linker, giống ứng dụng khi lấy số hiệu từ danh mục văn bản. Nhiều file V1 trong kho không in số hiệu trong nội dung; nếu không có tùy chọn này, linker phải tự đọc số hiệu từ V1 và sẽ giữ lại mọi chỉ dẫn của các ca đó.

Quy tắc cho ca mới: nếu dùng lỗi của một ca test để sửa linker, phải chuyển ca đó sang `dev` trong cả `eval_config.json` và cột `split` của `manifest.csv`, rồi thêm một dòng vào `case_usage.csv`. `test/data_suite/test_gold_drafts.py` sẽ báo lỗi nếu ca có `used_for_linker_development=yes` mà vẫn nằm ở test.

## Dev: case_036–040

Năm cặp S–V1 lấy từ cùng tập để dành, chép nguyên file DOCX, tổng cộng 75 chỉ dẫn. Ban đầu đây là bộ test. Nhãn được gán bằng cách đọc S và V1, xong mới chạy linker. Lần chấm đầu dùng linker ở commit 457f628; sau đó lỗi của nhóm ca này đã được dùng để sửa linker (nhánh `bachdung/linker-held-cases`), nên cả năm ca chuyển sang `dev`.

Cách chọn: xếp ngẫu nhiên các cặp chưa dùng (`seed 20261223`), bỏ trước các cặp đã từng xem kết quả linker, rồi lấy lần lượt năm cặp đầu tiên gán nhãn được. Mười cặp rút trúng nhưng bị loại sau khi đọc: năm cặp bãi bỏ cả văn bản; các cặp còn lại có V1 không chia Điều, S chỉ sửa một dòng của bảng, S không sửa V1, V1 của tỉnh khác, hoặc file V1 thiếu Quy định kèm theo.

| Ca | V1 | S | Chỉ dẫn gán nhãn | Phần chưa gán nhãn |
|---|---|---|---:|---|
| case_036 | 98/2020/NĐ-CP | 24/2025/NĐ-CP | 67 | Đích không có hoặc khác chữ trong V1 (V1 là bản gốc, chưa có sửa đổi của Nghị định 17/2022), tên Mục |
| case_037 | 78/2014/QĐ-UBND | 37/2018/QĐ-UBND | 4 | Khoản 3 Điều 9 được nhập vào khoản 2 |
| case_038 | 61/2024/QĐ-UBND | 100/2025/QĐ-UBND | 2 | |
| case_039 | 71/2017/QĐ-UBND | 64/2019/QĐ-UBND | 1 | |
| case_040 | 90/2007/QĐ-UBND | 58/2008/QĐ-UBND | 1 | |

Điểm độc lập, đo trước khi sửa linker: đúng vị trí 36/75 (F1 63,7%), đúng nội dung 33/75 (F1 58,4%). case_036 chiếm 67/75 chỉ dẫn, trong đó 21 chỉ dẫn thuộc một lệnh thay cả Mục, nên cần xem thêm điểm từng ca. Điểm sau khi sửa chỉ cho biết các ca này đã được xử lý.

Nhãn được sửa một chỗ sau lần chấm đầu: Điều 54 của S in liền trong đoạn của Điều 53a và ban đầu bị gộp vào Điều 53a. Nhãn nay tách thành hai chỉ dẫn (trước khi sửa nhãn là 74 chỉ dẫn, F1 64,3% và 58,9%).

```bash
python data/gold/evaluate.py --include-drafts --manifest-numbers --gold-dir data/gold/drafts --split dev
```
