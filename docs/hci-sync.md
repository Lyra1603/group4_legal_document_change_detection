# Đồng bộ HCI sang PoCS

Nguồn: [HCI main `a8e654f`](https://github.com/BACHCONGDUNG/legal-document-review-hitl/commit/a8e654fa5e3064e4c8a2b83aa76883b1b7c78506), đối chiếu từ `43b9450`. Đích: PoCS `27fcf7c` (PR #49), trên nhánh riêng `ducanh/hci-sync`. Đây là tích hợp chức năng, không hợp nhất lịch sử hay đổi thương hiệu PoCS thành LENS.

| Nguồn HCI | Nội dung tích hợp ở PoCS |
| --- | --- |
| #38, #43 | Nhận diện thêm điều, tách chỉ dẫn ghép và danh sách khoản/điểm; giữ nguyên văn, mốc chèn và các trường hợp cần người rà. Giữ giới hạn DOCX và hợp đồng kết quả của PoCS. |
| #39 | Cửa sổ dẫn chứng tập trung vào phần đổi; xử lý lỗi nhà cung cấp tạm thời trong ngân sách. Kết luận gián tiếp vẫn dựa vào bằng chứng và phạm vi của PoCS. |
| #40, #42 | Nhãn hiển thị và phạm vi báo cáo theo văn bản đích được tích hợp cùng giao diện, bàn phím và hồ sơ rà soát hiện có của PoCS. |
| #41, #44, #45 | Nhà cung cấp cấu hình từ tệp môi trường máy chủ, giới hạn theo lượt, phân tích ngữ nghĩa song song có giới hạn và tiến độ, dữ liệu vùng thay đổi và đánh giá tác động. Không thay cấu hình Groq/Jina đang dùng ở PoCS. |
| `3734cdf`, #46, #47 | Khôi phục đường dẫn đến phiên đang sống sau khi tải lại, kết luận trực tiếp cấp S, quyết định theo nhận định, xem trước bản V1 trong kho và tải DOCX. |

## Chạy và hiểu giới hạn

- [Hướng dẫn demo PoCS](../README.md) và [cơ chế snapshot](shared-web-demo.md) vẫn áp dụng. Dùng cổng khác khi 8002 đang bận. Không bật quyền truy cập công khai.
- Chế độ quy tắc cục bộ, LLM mô phỏng và LLM thật là ba chế độ khác nhau. Tệp cấu hình thật là tệp riêng bị Git bỏ qua; chỉ các tệp `.example` nằm trong repo. Tham khảo [cấu hình LLM](llm-integration.md).
- Khôi phục sau refresh chỉ lưu mã phiên và vị trí giao diện trong tab, không lưu báo cáo hoặc nội dung tài liệu vào trình duyệt. Phiên hết hạn vẫn cần mở hồ sơ đã xuất hoặc nộp lại S; tệp đầu vào không tự phục hồi.
- Xem trước là phần văn bản đọc được của tệp đã đối chiếu mã băm, có giới hạn; không xác nhận phiên bản có hiệu lực. Khi có kết luận `PARTIAL`, báo cáo phân biệt phần có căn cứ và phần chưa đủ bằng chứng.
- Không nhập README, nhận diện thương hiệu, liên kết nộp bài hay số liệu nghiệm thu riêng của HCI làm kết quả của PoCS. Bộ dữ liệu kho và việc kiểm chứng nguồn của PoCS vẫn do snapshot PoCS quyết định.
