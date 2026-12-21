> Ảnh chụp tiến độ lô 01. Ca 008 đã được kiểm tra lại trong [lô 02](batch-02-review.md).

# DATA-B2: lô dân sự thử nghiệm 01

Lô này tách khỏi năm ca kỹ thuật. Người lập và người rà là các lượt AI khác nhau theo phê duyệt của nhóm trưởng; manifest ghi rõ AI, không sử dụng tên hay chữ ký thành viên. `REVIEWED` trong lô này là đã đối chiếu độc lập bằng AI, không phải thẩm định pháp lý của người. Không thêm dữ liệu gold vào LightRAG.

| Ca | Nguồn đối chiếu | Nhãn | Trạng thái |
| --- | --- | ---: | --- |
| `case_006` | 32/2002/NĐ-CP + 06/2012/NĐ-CP → [8015/VBHN-BTP](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-8015-vbhn-btp-10799.htm) | 1 AMEND | AI REVIEWED |
| `case_007` | [12/2011/TT-BTP](https://congbao.chinhphu.vn/van-ban/thong-tu-so-12-2011-tt-btp-5149.htm) + [24/2014/TT-BTP](https://congbao.chinhphu.vn/van-ban/thong-tu-so-24-2014-tt-btp-5150.htm) → [465/VBHN-BTP](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-465-vbhn-btp-6876/3617.htm) | 4 AMEND, 1 ADD | AI REVIEWED |
| `case_008` | 58/2009/NĐ-CP + [125/2013/NĐ-CP](https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-125-2013-nd-cp-5597.htm) → [7820/VBHN-BTP](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-7820-vbhn-btp-10176.htm) | 8 AMEND, 12 ADD | UNREVIEWED: còn hai khác biệt S/VBHN |

## case_006: Điều 8 về hôn nhân và gia đình

- [Cổng Chính phủ: V1](https://vanban.chinhphu.vn/default.aspx?docid=10447&pageid=27160) và [S](https://vanban.chinhphu.vn/default.aspx?docid=154585&pageid=27160). Bản hợp nhất Công báo 937+938, trang in 13 nêu đúng hai tài liệu thành phần. PDF gốc SHA-256 `7e0338290c557e7de2d375c591d4c8e4508c4c44cf8741d2366c3435fcc77a0d`.
- Điều 2 của S thay toàn bộ Điều 8; Điều 1, 3, 4 của S nhắm văn bản khác, Điều 5 quy định thi hành. Lượt rà độc lập đối chiếu nội dung ở trang in 15–16 với đúng đoạn S. Chỉ tách chú thích đã ghi; giữ lỗi chữ hiện diện trong cả hai văn bản.
- V1, S dùng bản DOCX corpus; VBHN lấy lớp chữ của bản 12 trang, ghép xuống dòng, chuyển chú thích ra cuối, bỏ đầu/chân trang xuất bản. Không lấy dự đoán Linker làm nhãn.

## case_007: biểu mẫu nuôi con nuôi

- Bốn AMEND: Điều 3 (cả bảng và khoản 2), Điều 4, khoản 2 Điều 5, điểm c khoản 3 Điều 6. Một ADD: khoản 7 Điều 7. Điều 2 của S là điều khoản hiệu lực, không chấm như sửa đổi V1.
- PDF VBHN gốc SHA-256 `3da09ec845008206c47171be82d6b8189c1f148b011e48e9e0afa1fa0c450f47`. Chỉ bỏ trang cuối là thông tin nhà in khi chuyển sang DOCX; giữ riêng PDF gốc. Dùng tọa độ PDF đối chiếu từng mô tả và mã của cả 27 dòng (01–27) trên các trang 2–4. Chỉ tái bố trí bảng sau khi 27/27 ô mô tả và 27/27 mã khớp với bảng trong S sau chuẩn hóa khoảng trắng. Điều 3 giữ đủ ba nhóm và khoản 2.
- Chú thích [4], [5], [6] được tách khỏi số khoản/điểm theo glyph chỉ số trên trong PDF, giữ marker trong trích dẫn. Bản sao S sửa duy nhất khoảng trắng `vớinhững` thành `với những`, đã đối chiếu PDF Công báo của S trang 4 (SHA-256 `2bd7ef11b25ecea517f7b4f53ce507fc7d8f1e6999e3b5d80e8d2ec1ebdcf687`). Không sửa DOCX trong corpus. Hai lượt AI rà độc lập xác nhận 5 đích và vùng bằng chứng.

## case_008: thủ tục thi hành án dân sự

- PDF S Công báo 707+708 SHA-256 `d2e9c87a6ab77d76a0d04e14f11890d9588922d5566fd153dbb5402d599496c1`; PDF VBHN Công báo 879+880 SHA-256 `95f1a87302e7a56884ce15ad456dfa01281158b6df1568b6ae5120052c0acfbe`. Chuyển DOCX từ lớp chữ của các PDF này, giữ lại bằng chứng theo đoạn. S lấy từ bản Công báo để có đủ khoản 3 Điều 8b mà bản DOCX corpus đang thiếu.
- 18 mục đánh số cho 20 đích vì mục 16 sửa khoản 5 và thêm khoản 6, 7 Điều 34. Với Điều mới hoàn toàn, dùng hai Điều kề nhau trong V1 và xác nhận tiêu đề đích không tồn tại, thay vì đòi trích tiêu đề chưa tồn tại.
- Hai điểm chưa chấm phần sau: Điều 24a khác cách ngắt câu/dấu câu; tiêu đề Điều 34a trong VBHN thiếu cụm “dân sự” so với S. Không chuẩn hóa để che khác biệt. Lượt AI độc lập xác minh 20 nhãn có nguồn và giữ ca `UNREVIEWED`.

Lệnh `python -X utf8 data/gold/evaluate_linker.py --check-readiness` phải báo **2/30**, với một ca dân sự chưa duyệt. Không dùng preview làm precision/recall chính thức. Riêng ca 006, preview có thể tính cả dự đoán `UNRESOLVED` của văn bản ngoài đích trong phần dư; đây là giới hạn cần tách ra khi giải thích số liệu, không sửa Linker hay gạt dự đoán đi dựa trên đáp án.
