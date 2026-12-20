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
