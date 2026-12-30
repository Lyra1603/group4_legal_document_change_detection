# Group 4 — Legal Document Change Detection (PoCS)

PoCS hỗ trợ rà soát văn bản sửa đổi DOCX: đọc chỉ dẫn trong S, tìm văn bản gốc V1 theo từng đích, đối chiếu nội dung và hiển thị căn cứ để người dùng kiểm tra. Báo cáo không phải văn bản hợp nhất hay kết luận pháp lý về hiệu lực hoặc tác động.

[Báo cáo kỹ thuật và số đo](docs/engineering/comprehensive-upgrade.md) · [Kiểm kê nguồn](data/legal-dataset-study/DATA_VERSION.md) · [Đồ thị văn bản](docs/document-relation-graph.md)

Để kiểm tra nhanh sau khi cài thư viện, chạy `python -m scripts.benchmark_offline --samples 3` trên bộ ví dụ nhỏ và `python -m scripts.benchmark_citations` trên DOCX mẫu. Hai lệnh không cần khóa. Muốn đo trên cả kho, thêm `--graph <đường-dẫn-document-graph.json>` vào lệnh đầu. Báo cáo kỹ thuật có lệnh dựng, kiểm chứng nguyên văn và đối chiếu hai bản đồ thị.

## Chọn đúng bản demo

| Chế độ | Mục đích |
| --- | --- |
| **Shared PoCS, cổng 8002** | Bản để trình bày: nạp S → tìm/chọn/bổ sung V1 theo từng đích → báo cáo và bằng chứng. Mặc định chạy offline; LightRAG/provider thật phải bật riêng và nghiệm thu riêng. |
| **DOCX fallback, cổng 8000** | Bản dự phòng chỉ đối chiếu cặp V1 + S, thêm tài liệu tham chiếu nếu có. Không dùng để chứng minh luồng tìm V1, dữ liệu đã index hay LightRAG thật. |

Từ thư mục repo, dùng Python 3.11 trở lên. Trên Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-demo.txt
./scripts/start-shared-demo.ps1
```

Mở http://127.0.0.1:8002. Nếu cổng đã có demo khác, chạy với `-Port 8010` (hoặc `-Port 0` để chọn cổng trống và đọc URL launcher in ra). Chạy theo [runbook nghiệm thu demo](docs/demo-acceptance.md). Cấu hình Docker, provider và corpus nằm trong [hướng dẫn máy chủ chung](docs/shared-web-demo.md). Không nhập khóa trong trình duyệt hoặc công khai máy chủ ra Internet.

Để chuẩn bị cả đồ thị trực tiếp và ngữ nghĩa cho buổi demo, chạy `./scripts/start-shared-demo.ps1 -BuildGraph`. Lệnh dựng từ kho DOCX của checkout và in hai đường dẫn để dùng lại bằng `-DocumentGraphFile` và `-KnowledgeResults`. Đồ thị này mở được ở chế độ offline.

Để chạy LightRAG thật, dùng Docker Desktop và bản sao riêng `deploy/lightrag/.env.groq-jina` từ `context-provider.env.example`. Điền Groq cho mô hình và Jina cho embedding. Git bỏ qua file này.

```powershell
./scripts/start-shared-demo.ps1 -CheckProviders -ProviderEnvFile deploy/lightrag/.env.groq-jina
./scripts/start-shared-demo.ps1 -BuildGraph -ProviderEnvFile deploy/lightrag/.env.groq-jina
```

Probe chỉ kiểm tra Groq và Jina. Nghiệm thu LightRAG bằng một lượt đối chiếu có truy xuất và mở được đoạn nguồn của chính lượt đó.

Nếu cần **fallback 8000**:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.demo:app --host 127.0.0.1 --port 8000
```

Mở http://127.0.0.1:8000 và chọn V1, S, tham chiếu tùy chọn. `backend.main:app` không phải entrypoint của hai bản demo trên.

## Tài liệu

- [Yêu cầu](docs/srs.md), [kiến trúc](docs/architecture.md), [module và phân công](docs/module.md), [quyết định](docs/decision.md), [workflow](docs/workflow.md)
- [Hợp đồng ComparisonReport và schema](docs/schema-integration.md), [fixture bàn giao](data/module_handoff_fixtures/README.md), [kế hoạch đánh giá](docs/test_evaluation_plan.md)
- [Web DOCX dự phòng](docs/local-web-demo.md), [LightRAG](docs/lightrag-integration-report.md), [snapshot và nguồn truy xuất](docs/pinned-corpus-demo.md)

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s test/schema_suite -p "test_*.py" -v
```

Xem số test pass, fail, skip và expected failure riêng biệt; bộ test xanh không thay thế chạy trình duyệt trên dữ liệu và provider thật.
- [Luồng phân tích và rà soát](docs/review-workflow.md)

## Git LFS cho metadata.csv và kho DOCX

Cài Git LFS rồi chạy `git lfs install` và `git lfs pull` tại gốc repo.
Nếu metadata.csv hoặc DOCX bắt đầu bằng `version https://git-lfs.github.com/spec/v1`, bạn đang có
con trỏ. Kiểm tra quyền truy cập, hạn mức LFS và tải lại trước khi chạy demo.
Việc chuyển sang LFS không viết lại lịch sử. Các bản DOCX Git cũ vẫn nằm trong
lịch sử của bản clone đầy đủ.

CI chạy khi mở/cập nhật PR vào main, khi push main hoặc chạy thủ công.
Một job chuẩn bị cache object theo danh sách LFS. Các job kiểm tra dùng lại
cache vì cả demo web và kiểm tra toàn kho có thể truy cập DOCX qua danh mục.
Cache có phạm vi theo nhánh và có thể bị thu hồi. Lượt tải mới vẫn tính vào
[băng thông LFS](https://docs.github.com/en/billing/concepts/product-billing/git-lfs).
Xem [hướng dẫn rà độ đầy đủ](data/legal-dataset-study/RECOVERY.md).
