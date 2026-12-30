# Nâng cấp khả năng đối chiếu và truy nguồn của PoCS

Mốc đối chiếu `b7f829f`. Phạm vi là hồ sơ DOCX phục vụ rà soát dân sự. Người dùng cần biết **điều khoản nào đổi, bản nào được dùng và trích dẫn nào có thể kiểm tra lại**. Kết quả mô hình hay cạnh đồ thị riêng lẻ chưa đủ xác nhận hiệu lực pháp lý.

## Đường chạy đã kiểm tra

```mermaid
flowchart LR
  S[DOCX sửa đổi S] --> R[Đọc và tách điều khoản]
  R --> V{Đủ căn cứ chọn V1?}
  V -->|Chưa| H[Chờ xác nhận hoặc bổ sung theo từng đích]
  H --> V
  V -->|Có| L[Linker dựng trước và sau]
  L --> T[Text Diff theo chuỗi gốc]
  T --> C[Context và đối chiếu nguồn]
  I[LightRAG nếu được bật] --> C
  C --> M[Semantic Diff và Scorer]
  M --> U[Báo cáo và rà soát]
  D[Kho DOCX và CSV] --> G[Đồ thị văn bản trực tiếp]
  D --> V
  G --> P[Đối chiếu điều khoản ở hai đầu]
  P --> U
  G --> X[So sánh hai bản xuất bằng CLI]
```

FastAPI phục vụ trang web và API trên cùng máy. Phân tích đã lưu có thể dùng SQLite. Kiểm thử dùng thư mục tạm. Không đổi hợp đồng báo cáo, cấu hình mô hình, cơ sở dữ liệu hoặc quyền truy cập. Chế độ ngoại tuyến vẫn cho xem đối chiếu chữ khi chưa có nhà cung cấp.

## Phát hiện và cách sửa

- **Nguồn trích dẫn.** Trước đây một đoạn khớp một khối có thể mang vị trí của toàn bộ nhóm. Nay dùng chiều dài các khối Reader để tìm đúng nơi chứa nguyên văn, kể cả xuống dòng trong khối. Nếu cùng câu khớp nhiều vị trí khác nhau, từ chối gắn nguồn. Kiểm tra từng kết quả trước khi loại trùng. Giữ một bản đọc DOCX trong từng truy vấn, kiểm tra lại phiên bản ở lượt sau. Khóa lưu truy vấn phân biệt chế độ và giới hạn.
- **Nạp kho.** Nạp và mở lại dùng chung cách chia đoạn dài. Đoạn lặp ở các vị trí khác nhau có siêu dữ liệu riêng để dịch vụ phân biệt. Đoạn chưa xác minh không được dùng suy ra rằng không có thay đổi.
- **Quan hệ.** Giữ phần chỉ vị trí sau cụm từ trích dẫn và điểm có hậu tố số. Chặn kế thừa sai đích qua phụ lục, tên văn bản chưa rõ, câu khác hoặc tiêu đề trích dẫn. Bảng có viện dẫn chuyển sang rà soát. So đồ thị theo ID có hướng, loại và phạm vi. Giữ các lần xuất hiện, bằng chứng, dấu kiểm tra phiên bản và tránh dùng số thứ tự cạnh để nhận diện. Lệnh diff kiểm tra bản xuất, còn `corpus_integrity` mở lại nguồn.
- **Thời gian.** Trong một lượt chẩn đoán, dựng liên hệ điều khoản mất 8,88 giây, kiểm kho lần đầu 7,51 giây. Bỏ đọc lại thuộc tính đường dẫn ở tệp thường ngay dưới thư mục gốc. Với tệp lồng và liên kết vẫn kiểm tra đường dẫn. Chỉ chạy bộ tìm dẫn chiếu đi khi cả hai đầu đủ điều kiện và cần xác nhận nguồn. Mỗi ứng dụng chỉ công bố bản đồ thị sau khi kiểm tra xong. Các yêu cầu đồng thời dùng chung kết quả và kiểm tra lại danh mục, DOCX và phiên bản tệp đồ thị. Lưu JSON của sơ đồ theo từng bản.
- **So chữ.** Chỉ dùng đường tắt khi toàn bộ chuỗi ngắn hơn là tiền tố. Vị trí trùng dài nhất khi đó bắt đầu tại 0. Mọi tình huống khác vẫn dùng SequenceMatcher với `autojunk=False`. Đối chiếu 50 cặp với thuật toán cũ, gồm ký tự tổ hợp, dấu xuống dòng và nội dung lặp. Bản gốc giữ nguyên.
- **Web.** Đưa bộ lọc lên trên, đồng bộ cảnh báo chấm điểm, chuyển giữa từng vùng thay đổi, giữ tiêu điểm khi mở nguồn và quay lại. Bỏ phiên khôi phục đúng cách, giữ bảo vệ nháp, khóa tải báo cáo chưa có V1 và bỏ kết quả tìm kiếm cũ khi đổi từ khóa. Số hiệu và ID khớp trọn vẹn được xếp trước bản khớp một phần. Chuẩn hóa dấu cho tìm kiếm, giữ nguyên bằng chứng.
- **Độ tin cậy.** Từ chối XML khai báo DTD hoặc tệp mã hóa, báo lỗi cấu trúc quá sâu. Không công bố đồ thị có ID nút trùng. Kiểm thử thay tệp cùng kích thước và thời gian sửa, thay trong khi đọc, thiếu rồi khôi phục nguồn và tám yêu cầu cùng lúc. `/health` thêm `lookup_preload` và `graph_artifact`. `PRESENT` chỉ xác nhận có tệp. Dùng `/api/demo/integration` để kiểm tra liên kết với kho.

## Kết quả đo

Windows, Python 3.14.8, FastAPI TestClient, không gửi yêu cầu ra nhà cung cấp. Dùng cùng `document-graph.json` dựng ở bản nền, 5.930 nút, 16.690 cạnh trực tiếp, thêm 62 cạnh quy tắc khi mở. So sánh SHA-256 của JSON chuẩn hóa đầy đủ trước và sau. Mỗi mẫu tạo ứng dụng mới trong cùng tiến trình, gọi lần đầu rồi gọi lại. Không xóa bộ nhớ đệm của hệ điều hành. P50 là trung vị, P95 lấy hạng làm tròn lên, với 5 mẫu là giá trị lớn nhất.

| Đo bằng mili giây | Trước P50 | Sau P50 | Trước P95 | Sau P95 |
|---|---:|---:|---:|---:|
| Khởi tạo ứng dụng | 34.122 | 35.884 | 69.4 | 79.134 |
| Mở đồ thị lần đầu | 18971.981 | 10728.429 | 20704.131 | 11557.97 |
| Mở lại đồ thị | 965.926 | 851.086 | 1000.359 | 1047.58 |
| Thêm cuối chuỗi mẫu | 127.69 | 0.001 | 160.329 | 0.003 |

Lượt đo tuần tự trước và sau đều có mã phản hồi chuẩn hóa `6fc7769be7ea1005b7de340af4379bb67c4ed40bc98978fd009e39224f3ecc8c`. P50 lần đầu giảm 43,5%, mở lại giảm 11,9%. P95 mở lại tăng 47 ms và thời gian tạo ứng dụng tăng nhẹ. Ở lượt kiểm tra khác khi đang rà kho, P50 mở lại là 762 → 764 ms. Không cam kết độ trễ tối đa.

Mẫu thêm cuối gồm 2.610 ký tự lặp và 23 ký tự mới. Không suy rộng kết quả đó thành thời gian phân tích toàn hệ thống. Máy có tải nền, kết quả lặp lại dao động. CI chỉ kiểm tra hành vi và việc chạy được lệnh đo.

| Đánh giá | Quan sát | Giới hạn |
|---|---|---|
| Tìm văn bản trong danh mục | Precision@1 4/7 → 7/7, Recall@3 0,857 → 1, MRR@3 0,714 → 1. Ca không có kết quả đạt. | 7 truy vấn dương tổng hợp có đáp án. Không đo xếp hạng vector. |
| Trích dẫn sau truy xuất | 2.250/2.250 trích đoạn xác định đúng khối, 30.133 vị trí thừa khi dùng cả nhóm → 0. | 13 DOCX thật, mô phỏng trả về câu duy nhất dài từ 25 ký tự trong nhóm nhiều khối, giới hạn 2.500. Đây là phép đo định vị có điều kiện. |
| Thao tác chữ | 7/7 cả hai bản, gồm rỗng, thiếu và khoảng trắng | Bộ nhỏ tổng hợp. |
| Linker, lớp A | 11 ca đã rà. Khớp nghiêm ngặt 65/82, precision, recall và F1 đều 0,793. Chuẩn hóa đạt 81/82, F1 0,988. | Chế độ `reviewed-preview` có sẵn số hiệu từ danh mục tham chiếu. Không phải điểm chính thức, chưa đo độ đúng của lập luận LLM. |

### Đồ thị dựng lại

3.887 DOCX trên đĩa, đọc 3.882 bản khớp tải thành công. 5 file không có bản ghi thành công, 25 số hiệu không chuẩn hóa được. Không tự gán số hiệu. 6.036 nút gồm 3.882 có toàn văn và 2.154 thiếu toàn văn, 516 nút đứng riêng. 16.949 cạnh trực tiếp gồm 382 sửa đổi, 374 bổ sung, 420 bãi bỏ, 7.162 dẫn chiếu, 8.611 căn cứ. Đã mở lại và đối chiếu 17.685 trích dẫn. Đây là kiểm tra nguyên văn và vị trí. Cần người đánh giá việc phân loại quan hệ.

Thời gian dựng quan sát một lần 164,51 → 107,82 giây. Khối lượng trích xuất thay đổi nên hai số này chỉ mang tính tham khảo. Cùng bản chụp kho, thêm 175 nút, bỏ 69, thêm 482 nhóm quan hệ, bỏ 269 và thay bằng chứng ở 40 nhóm. Mỗi nhóm có thể chứa nhiều cạnh. Bản nền thiếu mã bộ trích xuất nên `same_extractor=null`. Chênh lệch mô tả thay đổi cách trích xuất, không chứng minh luật đã thay đổi.

## Chạy lại

Cài theo [README](../../README.md), kiểm tra Git LFS đã tải đủ. Từ gốc repo, thay `run1` bằng tên mới khi đã tồn tại để giữ lần chạy trước.

```powershell
python -X utf8 data/legal-dataset-study/verify_data_version.py
python -X utf8 -m backend.document_graph_cli --mode corpus --output-dir runtime/run1
python -X utf8 -m test.ci.corpus_integrity --graph-dir runtime/run1
python -X utf8 -m scripts.benchmark_offline --graph runtime/run1/document-graph.json --samples 5 --output runtime/timing.json
python -X utf8 -m scripts.benchmark_citations
python -X utf8 -m data.gold.evaluate --reviewed-preview --report runtime/linker.json
.\scripts\start-shared-demo.ps1 -Port 8002 -DocumentGraphFile runtime/run1/document-graph.json
```

Để so hai bản, tạo worktree ở `b7f829f`, cài cùng phiên bản thư viện và dùng cùng kho. Dựng đồ thị ở đó vào `runtime/base`. Sao chép riêng `scripts/benchmark_offline.py` từ nhánh này vào thư mục scripts của bản nền. Từ mỗi worktree, chạy lệnh benchmark với `--graph` trỏ cùng đường dẫn tuyệt đối đến đồ thị nền, lưu kết quả riêng. Kiểm tra `graph_sha256` và `response_sha256`. Sau đó chạy từ nhánh mới, với `$baseGraph` là đường dẫn tệp JSON nền.

```powershell
python -m backend.document_graph_cli --mode diff --before $baseGraph --after runtime/run1/document-graph.json --output-dir runtime/delta
python -m unittest discover -s test/context_suite
python -m unittest discover -s test/demo_suite
python -m pip install -r requirements-ci-web.txt
python -m playwright install --only-shell chromium
python -m unittest test.e2e.test_review_navigation
```

## Kiểm thử và giới hạn

- Đã chạy các bộ xử lý tài liệu, dữ liệu, lưu trữ, schema, context, demo và bàn giao. Xem [workflow](../../.github/workflows/branch-checks.yml) cho lệnh đầy đủ. Kiểm thử tên tệp dài trên Windows cần thư mục tạm đủ ngắn để tạo tệp đầu vào. Bài kiểm tra lịch sử dùng `runtime/kg-direct/document-graph.json`. Hai ca máy chủ thật và chuyển PDF tùy chọn chưa chạy. Schema còn một lỗi dự kiến về trùng `change_id` trên toàn báo cáo.
- Trên máy cục bộ, Chromium đã mở bản dựng toàn kho tại cổng 8002. Trạng thái bản chụp `MATCHED`, 6.036 nút và 17.011 cạnh (16.949 trực tiếp, 62 theo quy tắc điều khoản). Chọn 08/2014/TT-BTP → 05/2011/TT-BTP mở đúng khối 22 và tiêu đề khối 21. Luồng `case_02` trả 1/1 đích, có khoản 5 Điều 16, không có lỗi JavaScript. Dịch vụ chạy ở `LOCAL_BASELINE`.
- Trong bộ kiểm thử web độc lập, Chromium mở báo cáo `case_02`, kiểm tra bàn phím và 390 px, mở nguồn `dataset:56666 · block:22`, giữ báo cáo 43/2014/NĐ-CP khi hai đích khác thiếu V1. Kiểm thử bật/tắt truy xuất dùng phản hồi giả lập, đồ thị nhỏ và máy chủ tạm. Kiểm tra khung hình bằng bộ đếm lệnh vẽ không thay cho tốc độ khung hình thực tế.
- Bản `civil-data-2026.12.23-r2` cập nhật dấu kiểm tra công cụ. Không đổi DOCX, CSV hay SQLite. Có thể giữ đồ thị cũ để đối chiếu. Dựng mới sang thư mục khác để nhận quy tắc mới. Khi thay thông số chia đoạn, tạo miền chỉ mục và manifest riêng. Giữ nguyên chỉ mục cũ đến khi đối chiếu được nguồn.
- Bộ nhớ đệm tệp giả định hệ thống tệp cục bộ thông thường. Nếu có chỉnh sửa giữ nguyên toàn bộ dấu nhận dạng, khởi động lại và dựng lại từ nguồn tin cậy. Khi có lỗi bản chụp, đối chiếu CSV và tệp, không bỏ kiểm tra. Không chạy dịch vụ trả phí. Chưa đánh giá đầy đủ chuyển số, tách/gộp điều, hiệu lực lịch sử hay tác động gián tiếp bằng mô hình thật.
- Ưu tiên tiếp theo là rà 17 mục lệch theo tiêu chí nghiêm ngặt, gắn nhãn đúng/sai cho các cạnh đổi và tuyển tập câu hỏi truy xuất có đáp án để so sánh mô hình trong giới hạn chi phí được duyệt.
