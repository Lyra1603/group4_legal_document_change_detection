# Khôi phục thử Quyết định 29/2019/QĐ-UBND

**ID dataset 139235 · Bình Dương · 03/12/2019**

## Bản khôi phục

Bản DOCX thử nghiệm có 12 trang. Trang 1 giữ hai điều của quyết định và ngày hiệu lực từ bản dataset, đồng thời bổ sung số ký hiệu, ngày ban hành, nơi nhận và tên người ký từ PDF ký. Trang 2–12 dùng Word chính thức của quy chế kèm theo. Hình con dấu, chữ ký và ghi chú viết tay được lưu trong PDF nguồn. Bản DOCX này phục vụ kiểm thử dữ liệu.

Đã đối chiếu số và tiêu đề Điều 1–25 với các trang tương ứng trong PDF ký. Trích xuất toàn bộ chữ của 27 điều từ DOCX ghép và so sánh chính xác với hai DOCX đầu vào, theo nội dung Parser đọc được. PDF ký có lớp OCR sai nhiều nên kiểm chứng chữ theo hai nguồn được thực hiện ở mức tiêu đề và vị trí điều. Đã render lại và kiểm tra 12 trang của bản Word thử.

[Nguồn PDF ký](../official-files/139235-documentContentFileName.pdf) · [Word chính thức của quy chế](../official-files/139235-documentContentFileDocName.docx)

## Kết quả Parser

| Cách chạy | Trạng thái | Kết quả |
| --- | --- | --- |
| Gọi Parser trực tiếp trên DOCX ghép | `SUCCESS` | 2 điều. Parser dừng ở “Nơi nhận” của quyết định và đưa phần sau vào `AFTER_BODY`. |
| Nối phần chữ HTML với Word của quy chế, bỏ phần nơi nhận của quyết định để đối chứng | `PARTIAL` | 27 điều trong một danh sách phẳng. Hai cặp Điều 1 và Điều 2 bị báo trùng nhãn. |
| Tách DOCX ghép tại ranh giới trước quy chế rồi gọi cùng Parser cho từng phần | `SUCCESS` cho cả hai phần | Quyết định có 2 điều. Quy chế có 25 điều, 76 khoản, 18 điểm. Có 27 địa chỉ điều duy nhất và tất cả được kiểm chứng trỏ về đúng khối nguồn trong DOCX ghép. |

Hai địa chỉ ví dụ trong kết quả thử nghiệm là `139235/decision/article/1` cho điều ban hành quy chế và `139235/regulation/article/1` cho điều về phạm vi điều chỉnh, đối tượng áp dụng. Mỗi địa chỉ giữ cùng ID văn bản và thêm phần chứa điều. Bản thử đánh dấu ranh giới đã xác minh bằng bookmark Word `QuyCheKemTheo`.

[Địa chỉ và khối nguồn của 27 điều](parser-check.json)

## Điều kiện đưa vào kho

Bản thử nằm trong thư mục rà soát. Trạng thái thử thành công áp dụng cho thao tác tách và đọc theo từng phần. Cần chuyển kết quả tách sang luồng phân tích chính để hạ nguồn biết điều được viện dẫn thuộc quyết định hay quy chế. Dùng ca này làm kiểm thử hồi quy trước khi áp dụng cho các bản PDF còn lại.
