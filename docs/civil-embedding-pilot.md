# Thử truy xuất quy định 2A–2C

Chạy tại gốc repo với môi trường Python có requirements-civil-pilot.txt. Cần các bản xuất local runtime/sd-audit-02, runtime/sd-replay-02 và runtime/integrated-check-57/document-graph.json cùng snapshot. Các file runtime và khóa không đi cùng mã nguồn.

```powershell
python -B -m backend.civil_embedding_pilot prepare
python -B -m backend.civil_embedding_pilot 2A
python -B -m backend.civil_embedding_pilot 2B
python -B -m backend.civil_embedding_pilot 2C
python -B -m unittest test.context_suite.test_civil_retrieval -q
```

Mặc định dùng cache đã có. Chỉ thêm `--live` vào từng lệnh 2A, 2B hoặc 2C khi chấp nhận gửi phần văn bản còn thiếu tới Jina. Cấu hình ở deploy/lightrag/.env.llm. Không dùng khóa chat. SQLite lưu embedding theo model, task, chiều và nội dung. Bảng calls ghi usage.total_tokens thực nhận theo giai đoạn tạo vector lần đầu. Giới hạn 400.000 dùng số đã ghi và ước lượng bảo thủ theo byte trước mỗi lô, không thay thế hạn mức của nhà cung cấp. Chạy tuần tự. Không có lệnh toàn kho.

Mẫu 2A gồm 71 đoạn của 49 ca và 100 đoạn gây nhiễu. 2B là hợp của các nguồn trong 1.780 hướng với 71 đoạn đối chứng. 2C thêm 50 văn bản có 8–22 mệnh đề, chọn theo hash ID ngoài 2B. Chỉ đọc chỉ mục cũ để lựa mẫu và xác minh hash các tệp đã chọn. 50 văn bản ngắn không đại diện cho văn bản dài.

Ba lớp vector gồm tiêu đề và metadata, mệnh đề, chuỗi thuộc tính có ít nhất hai thành phần. Giới hạn nội dung theo ký tự lần lượt 1000, 2600, 1000. Jina v4 text-matching 2048 chiều. Hợp nhất bằng RRF k=60, trọng số nội dung 25%, thuộc tính 20%, bổ sung 30%, BM25 15%, đồ thị 10%. Điểm nội dung trộn 8% vector văn bản. BM25 dùng từ và cặp từ. Đồ thị xét dẫn chiếu, láng giềng và đích chung, chưa tự phân giải tham chiếu đến cùng khoản. Có thể truyền PinnedCorpusReader, snapshot và queries vào rank_all khi có chỉ mục LightRAG phù hợp. Chỉ nhận bằng chứng đúng phiên bản, vị trí, nguyên văn và snapshot. Lượt đánh giá này dùng đồ thị local, chưa đo server LightRAG thật.

Giữ tối đa 30 ứng viên mỗi nguồn, 4 mỗi văn bản đích, ưu tiên tối đa 10 vị trí có cả nhu cầu và dấu hiệu cung cấp rõ. Nhánh strong_extra giữ riêng ứng viên mạnh ngoài giới hạn. Hai chiều truy vấn độc lập. File rankings giữ thứ hạng, điểm, provides/requires. File screened giữ các hướng khớp SD, chưa xác nhận cạnh. checks đối chiếu 49 ca, results ghi MRR@20 và số lượt tìm lại. Các file rrf-v1 là thứ hạng lịch sử trước điều chỉnh, chỉ dùng nếu đã có ở cùng thư mục thử nghiệm.

Mẫu đối chứng được dùng khi chỉnh tham số, chỉ bao phủ SD-07 và SD-09. Không dùng điểm số để suy ra recall toàn kho. Không coi 1.780 hướng cũ là nhãn đúng. Thử nghiệm dùng ma trận dày có giới hạn, cần chỉ mục tìm lân cận và truy vấn theo lô trước khi mở rộng.
