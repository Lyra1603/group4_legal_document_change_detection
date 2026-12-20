# B2: Bàn giao đối chiếu nguồn trước kiểm duyệt

Đây là ghi chú đối chiếu nguồn, không phải biên bản nghiệm thu. Không đổi nhãn, fixture, hash hay trạng thái `UNREVIEWED`. Năm ca kỹ thuật vẫn không được tính vào 30 ca đánh giá chính thức.

## Ba ca cần chốt

| Ca | Bằng chứng | Việc người duyệt cần chốt |
| --- | --- | --- |
| 002, nhãn 5 | [Quyết định 4790/QĐ-BVHTTDL, Điều 1–2, Công báo](https://congbao.cdnchinhphu.vn/180507251028987904/2026/1/15/4790signed-17684672633761731792012.pdf) đính chính đối tượng thay thế từ “theo pháp luật về hội” thành “và pháp luật về hội”, khớp cụm từ trong V1. | Đây là đính chính của S, không phải quy tắc chuẩn hóa ký tự. Giữ nguyên DOCX S hiện có; khi duyệt, ghi nguồn đính chính và xác định rõ benchmark dùng bản S nộp hay bản có đính chính. Chưa đưa điểm after vào báo cáo chính thức. |
| 002, nhãn 8 | [82/VBHN-BVHTTDL, trang PDF 4, khoản 1 Điều 4 và chú thích 8](https://bvhttdl.gov.vn/uploads/vanban/2026/03/11/122644/vbhn-82-1768036001178638679508.pdf#page=4): thân VBHN viết “thành viên”; chú thích dẫn chỉ thị S thay bằng “thành viên câu lạc bộ”. | Giữ `CONFLICT` và không chấm after khi chưa có nguồn giải quyết; không coi hai cụm là đồng nghĩa. |
| 003 | [359/2025/NĐ-CP, Điều 1 khoản 1–2](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/01/359-nd.signed.pdf) thêm khoản 1b Điều 4 và bãi bỏ khoản 3 Điều 37, khoản 3 Điều 39. [03/VBHN-BTC trong Công báo 130](https://congbao.cdnchinhphu.vn/180507251028987904/2026/3/4/cong-bao-so-130-ngay-28-02-47029signed-1772613365843813772539.pdf) giữ hai dòng xác nhận bãi bỏ ở trang in 49–50. | Chấm ba đích riêng. Khoản 1b khớp nội dung S sau khi bỏ đúng chú thích [3] và chuẩn hóa khoảng trắng; giữ toàn Điều làm ngữ cảnh. |
| 005 | [47/VBHN-BTC, PDF Công báo](https://congbao.chinhphu.vn/tai-ve-van-ban-so-47-vbhn-btc-14494-9561?format=pdf) cho phép xác minh chú thích 3–9 ở trang PDF 4–7 và 12. [VBPL ItemID 44701](https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=44701) xác định V1 là 153/2013/TT-BTC. | Giữ đúng offset của các chú thích. Sau khi bỏ chúng, một số nhãn vẫn khác dấu câu cuối giữa S và VBHN; không bỏ hàng loạt dấu câu hoặc sửa fixture thiếu số hiệu để ép Linker nhận đích. |

## Tìm VBHN cho tập dân sự

`screening/inventory.csv` có 45 bộ sàng lọc, trong đó 42 bộ có đoạn HTML cho cả V1 và S nhưng 0 bộ có đủ ba nguồn HTML. Hai nguồn bên dưới đáng ưu tiên, nhưng vẫn phải đối chiếu số hiệu, hồ sơ văn bản thành phần, phạm vi và từng chỉ thị. Đừng dùng sự có mặt của một PDF để đánh dấu cả ca là `REVIEWED`.

| V1 / S / VBHN | Nguồn chính thức | Quyết định sàng lọc |
| --- | --- | --- |
| 08/2018/TT-BTP / 06/2020/TT-BTP / 290/VBHN-BTP (ID 146533) | [PDF từ Cơ sở dữ liệu quốc gia về VBPL](https://vbpl.vn/FileData/TW/Lists/vbpq/Attachments/146533/VBHN%2006_2020%20TT-BTP%20va%2008_2018%20TT-BTP_phat%20hanh.pdf) | Ưu tiên rà: thi hành án dân sự và đăng ký giao dịch bảo đảm. Mở trang đầu để xác minh hai văn bản thành phần; chỉ lấy chỉ thị nhắm tới V1. |
| 100/2024/NĐ-CP / 261/2025/NĐ-CP / 19/VBHN-BXD (ID 185712) | [Hồ sơ VBPL và bản đính kèm](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=185712), [thông báo của Bộ Xây dựng](https://moc.gov.vn/vn/Pages/chitiettin.aspx?ChuyenmucID=1196&IDNews=90101) | Ưu tiên rà phạm vi. S sửa cả 192/2025/NĐ-CP; không gán nhãn các chỉ thị nhắm văn bản đó cho V1 này. |
| 61/2009/NĐ-CP / 135/2013/NĐ-CP / 7821/VBHN-BTP (ID 32930) | [Hồ sơ hai văn bản thành phần trên VBPL](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=32930) | Ứng viên lịch sử về Thừa phát lại. Xác minh tài liệu toàn văn và ghi rõ là ca lịch sử trước khi đưa vào tập. |
| 23/2015/NĐ-CP / 07/2025/NĐ-CP / 1067/VBHN-BTP (ID 176324) | [Hồ sơ công khai của cơ quan nhà nước](https://quaito.dienbien.gov.vn/tuyen-truyen-pho-bien-phap-luat/detail/VAN-BAN-HOP-NHAT-NGHI-DINH-CUA-CHINH-PHU-81/) | Ưu tiên các chỉ thị chứng thực nhắm đúng V1, không lấy các chỉ thị riêng về hộ tịch và quốc tịch. |
| 19/2011/NĐ-CP / 06/2025/NĐ-CP / 275/VBHN-BTP (ID 174653) | [Hồ sơ VBPL: bốn văn bản thành phần](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=174653) | **Loại** khỏi tập một S: ngoài cặp đề xuất, hồ sơ liệt kê cả 114/2016/NĐ-CP và 24/2019/NĐ-CP. Đây là ví dụ dữ liệu quan hệ HF có thể thiếu thành viên; kiểm tra hồ sơ chính thức trước khi gán nhãn các bộ khác. |

Trình tự: xác minh đủ nguồn và đúng một S → gán nhãn từng đích → người khác đối chiếu nguồn, mâu thuẫn và phạm vi → cập nhật manifest, hash và trạng thái. Không ghi tài liệu gold vào catalog nạp LightRAG.

## Đối chiếu AI độc lập: các ca kỹ thuật còn lại

- **001 (44/VBHN-BQP)**: đã đối chiếu định danh với [V1 trên VBPL](https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=172310), [S trên Công báo](https://congbao.chinhphu.vn/van-ban/thong-tu-so-130-2025-tt-bqp-46678.htm) và [VBHN trên Công báo](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-44-vbhn-bqp-469242.htm). Hai vùng `basis=S` khớp toàn bộ đoạn thay thế được dẫn trong JSON (không kể dấu ngoặc ngoài). VBHN có khác biệt nội dung; không gộp hai nguồn làm một. Chủ đề chứng nhận xe thuộc phạm vi Bộ Quốc phòng, giữ ca kỹ thuật.
- **004 (68/VBHN-BCT)**: đã xác định [S bản ký](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/7/278-ndcp.signed.pdf) và [VBHN bản ký](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/7/68-vbhn-bct.pdf). Vùng `basis=S` ở nhãn 5 lấy đủ đoạn thay thế trong trích dẫn đã commit; phiên bản VBHN khác chữ hoa và dấu kết câu. Giữ khác biệt nguồn. Không đưa ca quản lý giá điện này vào tập chính thức chỉ vì có đủ nguồn.

Các kiểm tra trên xác thực vùng trích dẫn đã ghi, không phải nghiệm thu toàn văn hoặc toàn bộ nhãn. Đây là kiểm tra của AI, không phải xác nhận của Dũng hay người duyệt khác.

## Danh sách thêm sau khi lọc văn bản thành phần

Các bản ghi dưới đây được đối chiếu với hồ sơ cơ quan nhà nước. “Đúng hai thành phần” chỉ là điều kiện vào hàng chờ gán nhãn.

| ID VBHN | V1 + S | Nguồn và quyết định |
| --- | --- | --- |
| 32929 | 58/2009/NĐ-CP + 125/2013/NĐ-CP | [7820/VBHN-BTP, VBPL](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=32929). Ưu tiên: thủ tục thi hành án dân sự. |
| 32774 | 32/2002/NĐ-CP + 06/2012/NĐ-CP | [8015/VBHN-BTP, toàn văn trên cổng nhà nước](https://btllang.mod.gov.vn/van-ban/vbpq-do-nha-nuoc-ban-hanh/3468-van-ban-hop-nhat-8015-vbhn-btp-hop-nhat-nghi-dinh-ve-viec-ap-dung-luat-hon-nhan-va-gia-dinh-doi-voi-cac-dan-toc-thieu-so.html). Ưu tiên: hôn nhân và gia đình; chỉ lấy các đích thuộc V1. |
| 57035 | 12/2011/TT-BTP + 24/2014/TT-BTP | [465/VBHN-BTP, Công báo](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-465-vbhn-btp-6876/3617.htm). Ưu tiên: biểu mẫu nuôi con nuôi; xem ghi chú thử nghiệm bên dưới. |
| 146445 | 03/2017/TT-BTP + 08/2020/TT-BTP | [249/VBHN-BTP, Công báo](https://congbao.chinhphu.vn/tai-ve-van-ban-so-249-vbhn-btp-33151-34610). Cần chốt có tính tiêu chuẩn ngạch công chức thi hành án vào phạm vi dân sự hay không. |
| 171730 | 82/2020/NĐ-CP + 117/2024/NĐ-CP | [6545/VBHN-BTP, VBPL](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=171730). Tập hỗn hợp xử phạt hành chính; chỉ lấy đích chứng minh được trong phạm vi. |
| 116988 / 98585 | 110/2013/NĐ-CP + 67/2015/NĐ-CP | [462/VBHN-BTP, Công báo](https://congbao.chinhphu.vn/van-ban/van-ban-hop-nhat-so-462-vbhn-btp-19216.htm). Hai ID cùng một VBHN, chỉ tính một bộ; chốt phạm vi trước khi gán nhãn. |
| 118980 | 32/2014/TT-BCT + 06/2016/TT-BCT | [13/VBHN-BCT, VBPL](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=118980). Có hợp đồng mua bán điện mẫu; cần xác nhận phù hợp phạm vi benchmark. |
| 54606 | Loại khỏi tập một S | [12/VBHN-VPQH, VBPL](https://vbpl.vn/TW/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=54606) liệt kê sáu văn bản thành phần. |
| 175585 | Loại khỏi tập một S | [964/VBHN-BTP, VBPL Bộ Tư pháp](https://vbpl.moj.gov.vn/botuphap/Pages/vbpq-thuoctinh-hopnhat.aspx?ItemID=175585&dvid=41) liệt kê bốn văn bản thành phần. |

### Phiếu nháp cho ID 57035

V1 và S có DOCX trong kho, định danh bằng ID 26528 và 48124. [Công báo của V1](https://congbao.chinhphu.vn/van-ban/thong-tu-so-12-2011-tt-btp-5149.htm) và [của S](https://congbao.chinhphu.vn/van-ban/thong-tu-so-24-2014-tt-btp-5150.htm) giúp kiểm lại. PDF VBHN tải từ liên kết Công báo, SHA-256 `3da09ec845008206c47171be82d6b8189c1f148b011e48e9e0afa1fa0c450f47`; có lớp chữ ở 9/10 trang. Điều 1 của S cho danh sách đích nháp:

| Mục của S | Thao tác | Đích trong V1 |
| --- | --- | --- |
| 1 | AMEND | Điều 3 (bao gồm bảng mẫu; không lấy đoạn chữ thay cho toàn Điều) |
| 2 | AMEND | Điều 4 |
| 3 | AMEND | Điều 5 / khoản 2 |
| 4 | AMEND | Điều 6 / khoản 3 / điểm c |
| 5 | ADD | Điều 7 / khoản 7 |

Điều 2 của S là hiệu lực của S, không phải đích sửa V1. Phiếu này chưa phải `gold.json`: cần khóa đúng phạm vi bảng nhiều trang, kiểm tra nội dung từng bên và gắn trích dẫn nguồn đủ trước khi đưa vào manifest hoặc tính điểm. Không dùng đầu ra Linker để sinh đáp án.

Một lượt AI khác đối chiếu năm đích với [S trên Công báo](https://congbao.chinhphu.vn/tai-ve-van-ban-so-24-2014-tt-btp-5150-2470?format=pdf#page=1); [danh mục của Bộ Tư pháp](https://congbao.chinhphu.vn/tai-ve-van-ban-so-134-qd-btp-19032-13546#page=21) đối chiếu thêm bốn vị trí sửa. Bảng trong phần thay thế Điều 3 trải qua ba trang in 36–38 của S. Kiểm tra vị trí bằng Điều/Khoản/Điểm, không dựa vào thứ tự nhận dạng ký tự nếu PDF và bản HTML khác nhau.

Đã thử dựng ba DOCX cục bộ trong `runtime/b2-official/pilot-57035/`. PDF gốc được giữ nguyên. Converter từ chối bản 10 trang do trang cuối không có lớp chữ; ảnh trang này đã được xem và chỉ chứa thông tin xuất bản Công báo. Bản dẫn xuất trang PDF 1–9 (SHA-256 `4a13371f81c07b3fdcd617ebf2f34b4b5d850349d08031e96849d188fcf02840`) chuyển được thành DOCX và parser mở được. Tìm thấy đủ số thứ tự 01–27, nhưng bảng bị chia qua nhiều khối, converter báo `needs_review` và có ảnh ở trang 2–4. Không suy ra các mã mẫu và thứ tự cột đều đúng chỉ từ số thứ tự. Vì vậy không commit DOCX dẫn xuất, không nhập kho, không đưa vào manifest và không ghi nhận ca 57035 là đã duyệt.
