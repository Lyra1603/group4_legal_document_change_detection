# Kho → đồ thị → truy xuất → báo cáo theo đích

Demo này dùng một tập DOCX/CSV đã chốt và chỉ mục các đoạn đã chọn. Provider dùng cấu hình hiện có của dự án; không phụ thuộc OAuth, ChatGPT Plus, model embedding local hoặc thư mục thử nghiệm cá nhân. Không đổi architecture hay schema ComparisonReport. Thông tin truy xuất đi kèm báo cáo cấp S vẫn là sidecar; adapter chuẩn hóa ID về v1/s trước khi đưa ngữ cảnh vào bước phân tích.

## Chuẩn bị và chạy từ checkout mới

Cài requirements-demo.txt, Docker và image LightRAG theo deploy/lightrag/compose.yaml. Chuẩn bị cấu hình provider theo deploy/lightrag/context-provider.env.example; file thật nằm ngoài Git. Không gửi key qua trình duyệt.

```powershell
python -m backend.pinned_demo --prepare-sample runtime/lightrag/pinned-sample
python -m backend.pinned_demo --sample-dir runtime/lightrag/pinned-sample/sample-repo --selection-file runtime/lightrag/pinned-sample/selection.json --provider-env-file <file-env-cua-ban> --port 8005
```

Lệnh đầu chỉ sao chép bốn DOCX ID 26170, 56666, 159372, 147004 đã có trong repo, tạo CSV riêng và selection chứa hash cùng block. Không tải mạng hoặc sửa kho gốc. Thư mục đích phải mới; không ghi đè lượt cũ.

Lệnh sau tạo container/workspace riêng, index các đoạn chọn, ghi manifest nguồn và chỉ mở web sau READY. Groq–Jina dùng cùng bộ ngân sách/relay của demo hiện tại. Khi thoát có dọn đúng container của phiên. Không dùng manifest lịch sử để khẳng định server còn chạy. Nếu lần trước bị dừng cưỡng bức, kiểm tra container của phiên đó trước khi chạy lại.

Mẫu chỉ index bốn block, không phải toàn văn/toàn kho. Với selection khác, chọn các block có nội dung trả lời và giữ giới hạn độ dài; vượt giới hạn sẽ báo lỗi, không cắt ngầm. Không coi đủ bốn ID là đủ chất lượng truy xuất.

## Kiểm tra trên web

1. Chọn nút 99/2022/NĐ-CP, mở bằng chứng quanh nút, bấm truy xuất ngữ cảnh rồi mở đoạn nguồn. Hiển thị ID, đường dẫn tương đối, source_refs và hash.
2. Nộp 08_2014_TT-BTP-56666.docx làm S. Với đích 05/2011/TT-BTP, chọn 05_2011_TT-BTP-26170.docx có nhãn khớp snapshot. Cùng số hiệu chưa đủ để coi là cùng file.
3. Báo cáo đích có trước–sau, phần ngữ cảnh và nút xác minh lại nguồn. Nguồn kho chỉ gán sang ID v1/s/reference của báo cáo khi hash khớp. Các nguồn chưa được nộp kèm không tự trở thành bằng chứng của ComparisonReport.
4. Nhãn khớp snapshot chỉ chứng minh đúng file đã index; không xác minh đây là phiên bản lịch sử phù hợp ngày S có hiệu lực.

Mỗi lần query/mở nguồn đọc lại snapshot. CSV/DOCX đổi hoặc hash sai thì chặn nguồn cũ. Một văn bản có nhiều block được ánh xạ riêng theo ID, source_refs và hash quote. Chỉ mục này chỉ đọc qua web; không thêm dữ liệu bằng endpoint index.

## Tắt truy xuất

```powershell
python -m backend.pinned_demo --sample-dir runtime/lightrag/pinned-sample/sample-repo --disable-retrieval --port 8005
```

Không cần Docker/provider. Vẫn nộp S, chọn V1 và xem trước–sau. Giao diện thông báo chưa truy xuất ngữ cảnh; không gắn bằng chứng giả. Dừng phiên đang dùng cổng trước khi chạy chế độ khác.

## Xuất xứ khác với độ liên quan

`source_verified`/`VERIFIED_FOR_SCOPE` xác nhận nguồn thuộc snapshot và trích dẫn khớp nguyên văn. `relevance_status=NOT_ASSESSED` nghĩa là chưa xác nhận nguồn trả lời đúng câu hỏi. Kết quả là ứng viên ngữ cảnh, không chứng minh tác động pháp lý. Báo cáo giữ cảnh báo cần rà soát và PARTIAL khi chỉ có phạm vi chọn block.

Lượt nghiên cứu local ngày 08/12/2026 trên 35 block của cùng bốn DOCX: LightRAG naive đúng top 1 ở 8/13 câu, top 5 ở 12/13; BM25 đối chứng là 11/13 và 13/13. Hai câu ngoài phạm vi vẫn có ứng viên. Đây là tập phát triển nhỏ có nhãn thủ công theo nguyên văn, chưa phải benchmark do chuyên gia duyệt. Không dùng kết quả đó để thay LightRAG hoặc tự đặt ngưỡng loại nguồn. Provider/OAuth của lượt nghiên cứu không nằm trong PR tích hợp này.

Đồ thị một văn bản/một nút của dự án và đồ thị thực thể bên trong LightRAG là hai biểu diễn khác nhau. CLI không tự tạo cạnh ngữ nghĩa mới. Có thể nạp semantic cases đã được kiểm chứng qua --semantic-cases-file; chưa nghiệm thu chuỗi tác động gián tiếp S → V1 → B. Semantic diff vẫn dùng baseline hiện tại.

## Kiểm thử tái lập

```powershell
python -m unittest test.context_suite.test_pinned_corpus test.context_suite.test_pinned_demo -v
python -m test.ci.pinned_web_smoke
# Nếu dùng Edge trên máy Windows:
python -m test.ci.pinned_web_smoke --channel msedge
```

Browser contract test chạy API/UI thật với retrieval double ghi rõ trong summary. Kiểm tra bật/tắt, trước–sau, mở đúng nguồn và gỡ xác minh cũ khi snapshot đổi. Không gọi provider, không chứng minh chất lượng model. Lượt LightRAG thật trước đây được báo cáo riêng; không cộng contract test vào kết quả retrieval thật.

## Tìm văn bản B từ phần V1 bị sửa

Trong bản demo Pinned có LightRAG đã lập chỉ mục, đối chiếu S với V1 rồi mở lại
**Tài liệu → đích tương ứng → Tìm văn bản B liên quan đến V1**. Bấm **Truy xuất
V1 → B qua LightRAG**. Máy chủ lấy đoạn trước sửa đổi của một đích có Text Diff
đã gắn nguồn, đối chiếu đúng bản V1 với chỉ mục và gửi một truy vấn ngữ nghĩa
giới hạn. Không dùng nội dung S làm từ khóa. Không truy vấn nếu bản V1 không
khớp chỉ mục hoặc chưa có đoạn V1 có căn cứ.

Kết quả trả tối đa năm văn bản B khác V1/S, một đoạn đã kiểm nguồn cho mỗi B.
Có thể mở trích đoạn và xác minh lại với kho. Nếu đồ thị có cạnh ngữ nghĩa đã
kiểm nguồn cho cặp V1/B, giao diện ghi riêng điều đó. Tìm được đoạn tương
đồng không khẳng định liên hệ pháp lý hoặc tác động. Không tìm được ứng viên
trong chỉ mục mẫu không đồng nghĩa không có tác động. Trạng thái và ứng viên
đi vào báo cáo S (JSON/HTML), tách khỏi kết luận gián tiếp đã có.

Không chạy thao tác này khi chỉ có đồ thị offline hoặc LightRAG của cặp S/V1
mà chưa có chỉ mục kho ghim. Kết quả tìm thành công được giữ theo đúng mã đối
chiếu; đổi V1/đối chiếu mới sẽ bỏ kết quả cũ. Nếu snapshot đổi hoặc dịch vụ lỗi,
giao diện báo không khả dụng và vẫn giữ Text Diff.


### Demo luồng tích hợp S → V1 → diff → B

1. Tải S, xác nhận V1, rồi mở **Trước – sau**. Ở chỉ dẫn có đoạn V1 bị sửa,
   bấm **Tìm văn bản liên quan**. Truy vấn dùng đúng đoạn của chỉ dẫn đã chọn;
   JSON lưu lần tra cứu gần nhất của mỗi đích.
2. Đọc riêng **Cạnh đồ thị đã kiểm chứng** (nếu do đúng đoạn V1 và bản DOCX)
   và **Ứng viên LightRAG**. Mở trích dẫn B rồi bấm **Kiểm tra lại nguồn B**.
   Kho ghim vẫn chỉ có các khối đã chọn, không phải chỉ mục toàn kho.
3. Sang **Kết luận** → **Việc cần làm để hoàn tất rà soát**. Mở đúng thẻ đích
   chưa có V1 và bổ sung tệp ở thẻ đó. Những đích đã có kết quả không chạy lại.
   Khi không có chỉ mục hoặc bộ truy xuất lỗi, bản trước–sau vẫn đọc được.

Nếu đồ thị đầy đủ được mở qua shared demo mà không có kho ghim, nút này chỉ
kiểm tra cạnh đồ thị đã xác minh, không gọi mô hình thay thế rồi gọi đó là LightRAG.
