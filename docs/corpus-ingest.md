# Nạp kho DOCX vào LightRAG

Chuyển CLI từ [HCI PR #4](https://github.com/BACHCONGDUNG/legal-document-review-hitl/pull/4) tại 6564193decb9305253e9b57fd2d6a292458e4e49. CLI dùng client, parser, định dạng nguồn POCS_SOURCE và cấu hình POCS_LIGHTRAG của PoCS. Điểm nối web demo, tìm V1 và báo cáo không đọc chỉ mục corpus này trong lượt cập nhật.

## Chuẩn bị một kho riêng

Dùng một Compose project, workspace, cổng, volume và thư mục tiến độ riêng cho kho. Giữ workspace và volume để chạy tiếp. Tạo cấu hình local từ deploy/lightrag/.env.example, điền model, khóa provider và khóa server, rồi đổi WORKSPACE. Đặt POCS_LIGHTRAG_SERVER_ENV_FILE trỏ đúng file cấu hình local khi dùng tên khác .env.

~~~powershell
docker compose -p pocs-corpus -f deploy/lightrag/compose.yaml --env-file deploy/lightrag/.env up -d
$env:POCS_LIGHTRAG_URL = 'http://127.0.0.1:9621'
$env:POCS_LIGHTRAG_WORKSPACE = 'pocs_corpus'
# Nạp POCS_LIGHTRAG_API_KEY từ cấu hình local, có cùng giá trị LIGHTRAG_API_KEY của server.
python -m backend.corpus_cli --root data/legal-dataset-study/data/lightrag --catalog data/legal-dataset-study/data/ung_vien_dan_su.csv --manifest runtime/lightrag/pocs-corpus/manifest.json --batch-size 5
~~~

Chỉ dùng toàn kho sau khi xác nhận hạn mức. Để thử trước, dùng thư mục có vài DOCX công khai với workspace mới. Khi dùng --catalog, CLI dùng bản ghi success và ID dataset của PoCS. Với kho riêng không có CSV, ID được tạo từ đường dẫn tương đối. Dùng --query để chạy một câu truy xuất kiểm chứng sau khi nạp. Bằng chứng phải khớp file, SHA-256, block và nguyên văn. Truy xuất rỗng hoặc sai nguồn làm CLI trả mã lỗi khi đã yêu cầu truy vấn.

## Chạy tiếp và xử lý lỗi

| Tình huống | Cách xử lý |
| --- | --- |
| Đã có track ID, nhưng mất kết nối khi chờ | Chạy lại cùng lệnh, manifest, endpoint, workspace, snapshot và giới hạn lô. Client kiểm tra track đã nhận và bỏ qua phần đã xác nhận. |
| Mất ACK của POST hoặc nhận HTTP 429 khi gửi POST | Ledger giữ SUBMITTING_UNKNOWN_UNTIL_ACK. Lần chạy sau dừng ở INDEX_SUBMISSION_UNCERTAIN. Đối chiếu trạng thái nhập và nguồn ở workspace. Nếu không thể đối soát, tạo workspace và manifest riêng để nạp lại. |
| Provider trả 429 sau khi đã có track ID | Báo INDEX_PROVIDER_RATE_LIMITED. Sau khi hạn mức hồi phục, kiểm tra track trên server rồi chạy lại để poll cùng track. Nếu track vẫn failed, cần xử lý ở workspace hoặc tạo kho độc lập mới. CLI không tự gửi lại POST. |
| Thiếu khối nguồn hoặc một khối vượt giới hạn | File bị đánh dấu FAILED và ghi lý do. Để chạy lại với cách chia đoạn khác, cần snapshot và workspace riêng phù hợp cấu hình. |

Manifest, ledger và báo cáo nằm trong runtime/lightrag theo lệnh trên. Chạy lại với dữ liệu hoặc cấu hình sai phạm vi sẽ bị từ chối. CLI đóng kết nối HTTP khi kết thúc và để lại kho server cùng các lô đã xử lý. Các test trong test/context_suite/test_corpus_ingest.py dùng HTTP giả lập, tách riêng với kết quả Docker/provider thật.
