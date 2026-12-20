# Pilot quan hệ ngữ nghĩa dân sự

Pilot quy tắc và CLI xuất kết quả riêng. Chiều cạnh ngữ nghĩa dùng trong pilot là **quy định xác định mốc → quy định sử dụng mốc**. Quy ước áp dụng cho sản phẩm còn cần thống nhất theo BRD §8.7 và SRS §1.9. Web có thể thêm RG-04 và BLDS-319 vào đồ thị PoCS PR #23 bằng cờ `--semantic-graph-cases` với kết quả `cases.json`.

Chạy từ gốc PoCS sau khi cài requirements-demo.txt. Chọn thư mục mới mỗi lượt.

~~~powershell
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/civil-semantic-cases
~~~

CLI khớp đường dẫn chính xác với CSV và kiểm tra ID, số hiệu, SHA-256 của ba DOCX trong sources.json trước khi thử. Kết quả giữ Điều/Khoản/Điểm, vị trí block, khoảng ký tự và nguyên văn của hai đầu cạnh. Nhiều ứng viên cùng số hiệu hoặc thiếu định danh/bản chụp được xếp vào diện rà soát. Hash xác định bản chụp đã đọc. Phiên bản pháp lý và hiệu lực cần kiểm chứng riêng.

| Ca | Kỳ vọng |
| --- | --- |
| RG-04 | Khoản 2 Điều 23 NĐ 21/2021 dùng mốc đăng ký do điểm a khoản 1 Điều 6 NĐ 99/2022 xác định. Hai DOCX được kiểm tra số hiệu đối ứng. |
| RG-05 | Khoản 5 Điều 23 dùng mốc gửi tài sản ký quỹ. Quy tắc từ chối gán quan hệ với mốc đăng ký quyền sử dụng đất. |
| RG-06 | Chỉ dẫn đổi tên cơ quan tại Điều 10 không chạm quy định nguồn tại Điều 6. Trả NO_IMPACT_SHOWN trong phạm vi chỉ dẫn đang xét. |
| BLDS-319 | Khoản 2 Điều 319 dùng mốc đăng ký để xác định hiệu lực đối kháng. |

RG-06 dùng đoạn chỉ dẫn và vị trí nguồn của bộ fixture kiểm chứng. Đoạn này là tham chiếu ngoài kho DOCX PoCS. Pilot đối chiếu vị trí Điều 10 với cạnh dựa trên Điều 6 và giữ giới hạn kiểm chứng trong kết quả. Đánh giá tác động dương tính cần ca có nội dung trước/sau đã đối chiếu và quy định B sử dụng đúng phần thay đổi. Bộ [ca báo cáo cấp S](../data/semantic-relation-cases/impact-report-cases.json) giữ RG-06 và bổ sung RG-07. Hồ sơ RG-07 tách trích đoạn Công báo, bản chụp V1/B trong kho và nhận định tác động có điều kiện.

Kết quả sinh trong runtime gồm attributes.jsonl, nodes.json, relations.json, statistics.json và cases.json. Bỏ cờ --verify-cases để khảo sát toàn thư mục. Báo cáo toàn kho có thể lớn.

## Mở RG-04 và BLDS-319 trên web 8002

~~~powershell
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/demo-semantic
python -m backend.shared_demo --port 8002 --document-graph-file runtime/lightrag/document-relation-graph/document-graph.json --semantic-graph-cases runtime/lightrag/demo-semantic/cases.json
~~~

Tìm **99/2022/NĐ-CP**, mở **Quanh một văn bản**, rồi chọn cạnh **Quan hệ ngữ nghĩa**. Hai đầu cần khớp ID và số hiệu của nút, checksum của đồ thị và DOCX hiện có, vị trí và nguyên văn đã trích trong CLI. Nếu kiểm tra thất bại, web hiển thị lý do rà soát và vẫn mở các cạnh trực tiếp.

Bộ lọc **Quan hệ trực tiếp** gom sửa đổi, bổ sung, bãi bỏ, dẫn chiếu và căn cứ. Khi mở bằng chứng, tên từng quan hệ vẫn được giữ. Cạnh **Quan hệ ngữ nghĩa** cho biết quy định ở đầu đích sử dụng nội dung gì từ quy định ở đầu nguồn.

Web kiểm từng cạnh, đối chiếu ID, checksum và vị trí nguyên văn ở hai đầu. Một ca trùng hoàn toàn chỉ hiện một lần. Ca cùng mã nhưng khác nội dung được ghi để rà soát. Phân tích tác động dương tính qua báo cáo cấp S hiện chỉ có đáp án đối chiếu cho RG-07 bằng cạnh RG-04. Xem BLDS-319 trên đồ thị để đọc quan hệ giữa hai quy định.
# Chạy bộ quy tắc quan hệ ngữ nghĩa

Bản PoCS giữ các cạnh trực tiếp và có thể bổ sung kết quả quan hệ ngữ nghĩa từ CLI. Cạnh ngữ nghĩa hiển thị hai quy định có liên hệ và bằng chứng ở từng đầu. Quan hệ này không tự xác nhận tác động của một lần sửa đổi.

```powershell
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/semantic-cases
python -m backend.civil_semantic_cli --output-dir runtime/lightrag/knowledge-results
python -m backend.document_graph_cli --mode corpus --output-dir runtime/lightrag/document-graph
python -m backend.shared_demo --host 127.0.0.1 --port 8002 --document-graph-file runtime/lightrag/document-graph/document-graph.json --knowledge-results runtime/lightrag/knowledge-results
```

Mỗi thư mục đầu ra mới phải chưa tồn tại. CLI nạp kết quả từ kho đang dùng. Web kiểm tra dấu vết kho giống đồ thị trực tiếp, sau đó đối chiếu ID, checksum và đoạn gốc của mỗi cạnh đủ căn cứ. Giữ báo cáo review khi kho hoặc nguồn không khớp. Ca kiểm thử riêng RG-04, RG-05, RG-06 và BLDS-319 có thể chạy với lệnh đầu, còn chế độ `--knowledge-results` yêu cầu kết quả từ lệnh toàn kho.


## Cạnh ngữ nghĩa dẫn chiếu áp dụng trên đồ thị corpus

`OPERATIVE_PROVISION_REFERENCE` bổ sung một quan hệ có hướng: quy định nguồn dùng
cụm chỉ dẫn như “thực hiện theo” hoặc “xác định theo” đến một Điều/Khoản/Điểm
cụ thể của văn bản khác. Không nâng cạnh dẫn chiếu chung, độ tương đồng
LightRAG, văn bản thiếu DOCX, đích mơ hồ hoặc trích dẫn không khớp thành cạnh
kiểm chứng. Hai đầu cạnh có đoạn nguồn, vị trí và mã SHA-256 của DOCX.
Kết quả chỉ xác nhận quan hệ thể hiện trong bản nguồn được quét,
không xác nhận hiệu lực thời gian hay ảnh hưởng của văn bản S.

Chạy riêng đồ thị corpus và quan hệ dẫn chiếu áp dụng (không cần API key hoặc
Docker; dùng thư mục kết quả mới):

```powershell
python -m backend.document_graph_cli --mode corpus --output-dir runtime/corpus-semantic-demo
python -m backend.shared_demo --host 127.0.0.1 --port 8009 --document-graph-file runtime/corpus-semantic-demo/document-graph.json
```

Đổi cổng nếu 8009 đã được dùng. Mở tab **Tra cứu đồ thị** để xem tổng dẫn chiếu
đã sàng lọc và số nút có cạnh xác minh. Chọn một cạnh **Ngữ nghĩa** để xem hai
nguồn. Cờ `--knowledge-results` vẫn nạp thêm dữ liệu thuộc tính và quy tắc thời
điểm đăng ký từ bản quét khớp snapshot. Bản Pinned dùng các khối được chọn;
kết quả truy xuất tương đồng không được tự động thêm vào đồ thị này.

“Chưa có cạnh” chỉ nói về các quy tắc hiện có và nguồn đã xác minh, không
khẳng định hai văn bản không liên quan.

## Hai cơ sở tạo quan hệ ngữ nghĩa

Cạnh văn bản giữ quan hệ dẫn chiếu và sửa đổi theo nguồn. Cạnh ngữ nghĩa có trường `semantic_basis` phân biệt phụ thuộc áp dụng một điều khoản có dẫn chiếu (`EXPLICIT_OPERATIVE_DEPENDENCY`) với quy tắc thuộc tính (`ATTRIBUTE_RULE`). Cờ `has_document_relation` cho biết hai đầu có cạnh văn bản trong đồ thị đã dựng. Bộ đếm `edges_without_document_relation` phản ánh phạm vi đồ thị hiện tại.

Khi A áp dụng quy định của V1, cạnh phụ thuộc hướng A → V1. Nếu S sửa vùng giao với điều khoản được dẫn và V1 khớp snapshot, báo cáo ghi A là văn bản cần rà (`NEEDS_REVIEW`) kèm căn cứ nguồn. Đánh giá mức tác động cần kiểm tra cơ chế cụ thể và điều kiện áp dụng.

Truy xuất B theo từng thao tác lưu kết quả riêng trong báo cáo. Truy vấn ưu tiên cửa sổ vùng thay đổi, dùng nội dung mới cho ADD có nguồn neo V1. Truy vấn mặc định dùng thao tác đủ điều kiện đầu tiên và ghi phạm vi. Các ứng viên tương đồng được giữ để rà, chưa tạo cạnh ngữ nghĩa tự động.
