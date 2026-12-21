# Đối chiếu 5 ca thử DATA-B2

Mốc main `35ef49380dbb72e272fd0a223d2dc14ea92d0da0`. Cả 5 ca còn UNREVIEWED. Đây là kết quả chẩn đoán trên nhãn nháp, chưa dùng làm chỉ số nghiệm thu. Chạy lại theo [README](README.md#đánh-giá).

## Tổng hợp

| Thao tác | Đích nháp | Dự đoán | Khớp thao tác và vị trí | Precision | Recall | Khớp trước / sau / cả hai trong số khớp vị trí |
|---|---:|---:|---:|---:|---:|---|
| AMEND | 25 | 19 | 3 | 15,79% | 12% | 1 / 0 / 0 |
| ADD | 2 | 2 | 1 | 50% | 50% | 0 / 0 / 0 |
| REPEAL | 2 | 5 | 0 | 0% | 0% | Không có cặp để so |

Có 25 đích chưa khớp trong 29 đích. Theo block chỉ thị S, 18 đầu ra chưa xác định được vị trí và 7 đích chưa được tách. Không có chỉ thị nào mất toàn bộ tín hiệu ở block S đã gán, cũng không có đích đã phân giải nhưng trỏ nhầm. Một ca sai thao tác đồng thời chưa xác định vị trí. Có 4 dự đoán dư ngoài các block đích. Các nhóm lỗi có thể chồng lên nhau.

Trong 4 cặp khớp, 3 khác trước và 4 khác sau. Hai cặp thiếu dữ liệu, một cặp khác phạm vi và một cặp khác văn bản nguồn. Chưa thể kết luận cả 4 đều do Linker dựng sai.

## Đối chiếu từng nhãn

Số sau dấu # là hậu tố amendment_id. Các block ghi dưới đây thuộc S. Với một đầu ra chưa phân giải cho nhiều đích, công cụ gắn nó cho đích đầu theo thứ tự nhãn rồi ghi các đích còn lại là thiếu. Thứ tự này không chứng minh Linker chọn đúng đích đầu.

### case_001 — 130/2025/TT-BQP

- #1 (block 8) và #2 (11), điểm a khoản 3 Điều 5 và Điều 6. Linker nhận AMEND nhưng không xác định được văn bản đích. Parser có đủ hai điểm, V1 có số 67/2024/TT-BQP và S nêu số này ở block 3, 7. Trường target_document trả về rỗng. Cần kiểm tra cách Linker dùng tiêu đề S làm phạm vi khi chỉ thị chỉ nêu địa chỉ.

### case_002 — 16/2025/TT-BVHTTDL

- #1 (10), #2 (14), #3 (16), #4 (26) lần lượt là khoản 1 và điểm g khoản 3 Điều 2, Điều 3, Điều 6. #11 (33) là khoản 2 Điều 4, #12 (34) là Điều 7. Parser có đủ đơn vị. Số 18/2011/TT-BVHTTDL xuất hiện ở tiêu đề S và nhận diện được ở V1, nhưng Linker không nối được ngữ cảnh này với các chỉ thị.
- #5 (31) bỏ cụm từ tại Điều 1. Linker trả REPEAL do động từ “Bãi bỏ”. Nhãn dùng AMEND vì Điều 1 vẫn còn. Dũng cần xác nhận quy ước bỏ cụm từ khác với bỏ cả đơn vị.
- #6–10 (32) thay cụm từ tại điểm d, đ khoản 3 Điều 2, khoản 1 Điều 4 và điểm a, b khoản 2 Điều 5. Linker trả một chỉ thị chưa phân giải, thiếu bốn đầu ra. Cần tách nhiều địa chỉ khi đã xác minh V1.
- Dự đoán dư ở block 9 và 30 là tiêu đề bao quát các chỉ thị con. Dùng block 10 và 14 để phân biệt #1 và #2 dù cùng trích tiêu đề block 9.

### case_003 — 359/2025/NĐ-CP

- #1 (8) thêm khoản 1b Điều 4. Linker trả trước là null và sau là khoản 1b. Nhãn đối chiếu toàn Điều theo hướng dẫn. Sau khi loại dấu [3] đã đánh dấu và chuẩn hóa khoảng trắng, phần khoản 1b trùng nội dung Linker trả. Đây là khác biệt về đơn vị so sánh. Cần chốt quy ước cho ADD.
- #2 và #3 (14) bỏ khoản 3 Điều 37 và khoản 3 Điều 39. Linker chỉ hỗ trợ một Điều ở nhánh xử lý này, trả một REPEAL chưa phân giải. Parser có cả hai khoản.
- Lỗi gán nhãn đã sửa ở #1 và #2. Trước đây phần trích kéo sang tiêu đề Chương II và Chương IV kế tiếp. Đã cắt đúng ranh giới ở cả V1 và VBHN, cập nhật nguồn tham chiếu và hash.

### case_004 — 278/2026/NĐ-CP

- #1–2 (13) và #3–4 (16) sửa điểm a và b khoản 1 Điều 5 và Điều 6. Parser có đủ bốn điểm. Linker trả một dự đoán chưa phân giải cho mỗi cặp, thiếu hai đích, do giới hạn một điểm mỗi chỉ thị.
- #5 (19) sửa Điều 7. Phần trước khớp. Phần sau có “Tập đoàn điện lực Việt Nam” trong S và đầu ra Linker, còn VBHN viết “Tập đoàn Điện lực Việt Nam”. VBHN còn đuôi dấu đóng trích dẫn và dấu chấm. Đánh dấu khác chuỗi do nguồn và dấu câu, chưa kết luận có thay đổi nghĩa. Không tự hạ chữ hoa hay bỏ dấu câu để tăng điểm.

### case_005 — 105/2014/TT-BTC

- #1 (13), #4 (19), #5 (21), #6 (28), #7 (30) là khoản 3 Điều 4, khoản 2, 2a, 5 Điều 5 và điểm a khoản 2 Điều 11. Chưa xác minh được V1. #2–3 (16) có đúng địa chỉ khoản 5, 6 Điều 4 nhưng UNRESOLVED, cả trước và sau đều null.
- HTML V1 mở đầu bằng “THÔNG TƯ”, thiếu dòng số hiệu ở đầu. Parser giữ nội dung đó. Kiểm tra riêng với tham số verified_base_number lấy từ metadata 153/2013/TT-BTC cho kết quả APPLIES ở cả bảy đích. Thử nghiệm này chỉ giúp khoanh vùng vấn đề định danh nguồn, không đưa vào điểm.
- Block 35 là tiêu đề, block 36 chỉ đến Thông tư 190/2013/TT-BTC khác V1. Hai dự đoán này nằm ngoài nhãn. Cần xem lại việc lọc phạm vi tại Linker.
- VBHN có ký hiệu chú thích dính vào nhãn như “54.” và “65.”. Các vị trí tách số 4, 5 được đánh dấu trong bản nháp theo đối chiếu với S. Cần người duyệt xác nhận lại bằng bản trình bày chính thức.

**Parser:** Chưa tìm thấy bằng chứng mất đơn vị đích hiện hữu ở 5 ca này. Hai khoản thêm mới không tồn tại trong V1 theo định nghĩa. Không sửa Parser hay Linker trong PR này.
