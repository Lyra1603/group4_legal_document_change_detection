# legal-dataset-study

Thư mục khảo sát nguồn văn bản pháp luật, lọc ứng viên dân sự từ metadata và tải văn bản thành DOCX theo số hiệu. HTML được xử lý tạm trong luồng mặc định.

## Từ dataset đến kho kiểm định

Mỗi bước có thể chạy riêng nếu đã có đầu vào tương ứng. Tên script tính từ
`data/legal-dataset-study/`. Các đường dẫn `runtime/` tính từ gốc repo.
Bắt đầu từ dữ liệu đã checkout bằng Git LFS nếu chỉ muốn kiểm kê hoặc dựng catalog.
Không cần tải lại dataset cho hai bước này.

| Bước | Script | Đầu vào | Đầu ra |
| --- | --- | --- | --- |
| 1. Metadata | `download_metadata.py` | Metadata trên Hugging Face | `data/metadata.csv`, thống kê và danh sách ứng viên ban đầu |
| 2. Lọc ứng viên | `civil_metadata_rules.py` | Metadata và danh sách ứng viên | `ung_vien_dan_su.csv`, bằng chứng và thống kê lượt lọc |
| 3. Cache và tải | `source_cache.py`, `open_document.py` | Snapshot, ID ứng viên và thư mục đích | Cache Parquet hoặc HTML theo ID, DOCX và trạng thái tải theo chế độ chạy |
| 4. Chuyển đổi | `source_quality.py` được gọi bởi `open_document.py`, bộ chuyển `backend/app/document_processing/html_to_docx.py` | HTML và số hiệu | Quyết định sàng lọc, DOCX hoặc lý do lỗi |
| 5. PDF dự phòng | `fetch_official_source.py` | Các ID lỗi nguồn trong CSV hoặc catalog, VBPL và Công báo | PDF, DOCX thử, `fallback_sources.csv`, `batch_candidates.csv` trong thư mục chạy |
| 6. Rà nội dung | `audit_document_completeness.py` | DOCX, danh mục, bằng chứng đã lưu | `runtime/completeness/` gồm báo cáo, danh sách REVIEW, HOLD và hàng đợi |
| 7. Kiểm kê và phục hồi | `audit_corpus_readiness.py`, `recover_documents.py`, `stage_corpus_batch.py` | Kho và CSV để kiểm kê, hàng đợi để phục hồi, lô DOCX để duyệt | `readiness.csv`, `summary.json`, báo cáo phục hồi hoặc đề xuất `catalog-patch.csv` riêng |
| 8. Catalog | `build_catalog.py` | CSV, ánh xạ tên, DOCX và manifest ca mẫu | `runtime/catalog/catalog.sqlite` |
| 9. Quan hệ | `download_relationships.py`, `build_relation_queue.py` | Snapshot quan hệ, metadata, ID trong kho | Bảng quan hệ, bảng thiếu metadata, `relation_queue.csv` và báo cáo |
| 10. Phiên bản | `verify_data_version.py` | `DATA_VERSION.json`, kho, CSV và mã nguồn | MATCHED hoặc MISMATCH cùng danh sách khác biệt |

### Chọn đúng công cụ audit

- **Dùng `audit_document_completeness.py` làm chuẩn rà nội dung DOCX hiện tại.**
  PASS là chưa thấy dấu hiệu chặn. Xem [quy trình rà và phục hồi](../RECOVERY.md).
- `audit_corpus_readiness.py` chỉ đọc kho và ghép bằng chứng theo ID. Báo cáo
  này kiểm tra độ phủ, trạng thái tải và hash. Nó không chấm lại nội dung.
- `audit_corpus_quality.py` phục vụ tái hiện báo cáo lịch sử khi cần đối chiếu
  HTML với DOCX. Luồng thường chỉ đọc `corpus_quality_audit.csv` đã lưu.
  Khi thử lại, chỉ định `--output` riêng để tránh ghi đè báo cáo gốc.
- Giữ `audit_document_numbers.py`, `document_number_audit.csv` và
  `number_rules_retest.csv` để rà số hiệu. `docx_filename_migration.csv`
  là bằng chứng nối tên cũ với ID và được catalog sử dụng.
- `common.py` cung cấp hàm đọc CSV và DOCX, chuẩn hóa khoảng trắng và tính
  SHA-256. `backend/app/corpus/naming.py` quản lý cách tạo tên và đọc ID.
  Không chạy trực tiếp hai module thư viện này.

Có thể xác minh kho hiện có mà không cập nhật CSV bằng các lệnh từ gốc repo.

```powershell
$s = "data/legal-dataset-study"
python "$s/audit_document_completeness.py" --check
python "$s/audit_corpus_readiness.py" --output-dir runtime/readiness
python "$s/build_catalog.py" --output runtime/catalog/catalog.sqlite
python "$s/verify_data_version.py"
```

## Cấu trúc thư mục

```text
legal-dataset-study/
├── download_metadata.py           Tải metadata, xuất CSV và gọi bộ lọc ứng viên
├── civil_metadata_rules.py        Bổ sung quy tắc lọc dữ liệu dân sự từ metadata
├── archive/                     Công cụ đổi tên một lần và test lịch sử
├── common.py                    Hàm I/O dùng chung
├── open_document.py               Tải ứng viên thành DOCX theo số hiệu
└── data/
    ├── README.md                 Hướng dẫn sử dụng thư mục
    ├── docx_filename_migration.csv  Tên cũ/mới, ID, hash và căn cứ ánh xạ
    ├── metadata.csv              Metadata gốc xuất từ dataset
    ├── thong_ke_linh_vuc.csv      Thống kê số văn bản theo linh_vuc
    ├── ung_vien_dan_su.csv        Danh sách ứng viên sau các lượt lọc metadata
    ├── ung_vien_dan_su_luot2_evidence.csv
    │                             Quy tắc và giá trị metadata làm căn cứ theo ID
    ├── ung_vien_dan_su_luot2_report.json
    │                             Thống kê kết quả, vai trò cột và nguồn tham khảo
    ├── vbpl-111436.html           HTML mẫu trích từ PDF nguồn
    └── lightrag/                 Thư mục đích minh họa, chứa DOCX theo số hiệu
```

## Nguồn dữ liệu

Nguồn chính: [th1nhng0/vietnamese-legal-documents](https://huggingface.co/datasets/th1nhng0/vietnamese-legal-documents).

Các script tải dữ liệu cố định revision `8977887f17be2defae4c5171d55562e1cde7d695`.

| Thành phần dataset | Nội dung | Sử dụng trong thư mục |
| --- | --- | --- |
| `metadata` | Thông tin mô tả từng văn bản | Xuất thành `data/metadata.csv`, dùng để khảo sát và lọc ứng viên |
| `content` | Toàn văn trong trường `content_html` | Đọc streaming theo ID; chuyển HTML tạm thành DOCX |
| `relationships` | Quan hệ giữa các văn bản | Xử lý bằng `download_relationships.py` và `build_relation_queue.py` |

[vohuutridung/vietnamese-legal-documents](https://huggingface.co/datasets/vohuutridung/vietnamese-legal-documents) là nguồn tham khảo bổ sung, chưa được tích hợp vào các script hiện tại.

`metadata.csv` có 171.556 dòng và 17 cột trong snapshot đi kèm. File được xuất từ metadata của dataset, không chứa toàn văn. Có metadata trên máy không đồng nghĩa đã tải toàn bộ nội dung văn bản.

## Chức năng các script

| File | Chức năng |
| --- | --- |
| `download_metadata.py` | Tải phần metadata, xuất `metadata.csv`, thống kê lĩnh vực và cập nhật danh sách ứng viên qua bộ quy tắc lọc |
| `civil_metadata_rules.py` | Bổ sung việc lọc ứng viên dân sự ngoài cách chỉ tìm từ “dân sự” trong `title` và `linh_vuc`; kết hợp thêm các cột metadata phù hợp, lưu căn cứ cho từng ID |
| `open_document.py` | Chỉ nhận ID trong CSV ứng viên; kiểm tra HTML/PDF/DOCX đã có ở thư mục đích và thư mục con, tải những văn bản còn thiếu, kiểm tra có chữ rồi chuyển DOCX theo số hiệu |

## Chuẩn bị môi trường

Mở PowerShell tại thư mục gốc repo, sau đó chuyển vào thư mục nghiên cứu:

```powershell
Set-Location .\data\legal-dataset-study
$studyVenv = Join-Path $env:USERPROFILE '.venvs\pocs-study'
python -m venv $studyVenv
$studyPython = Join-Path $studyVenv 'Scripts\python.exe'
& $studyPython -m pip install datasets pandas python-docx lxml
```

Dùng môi trường riêng ở đường dẫn ngắn để tránh giới hạn Windows. Khi mở cửa sổ PowerShell mới, khai báo lại `$studyVenv` và `$studyPython` như trên; không cần tạo lại môi trường hoặc cài lại thư viện nếu đã có. Các lệnh dưới đây chạy tại `legal-dataset-study`, trừ khi có ghi chú khác.

## Tải hoặc xem metadata

Các CSV đi kèm có thể sử dụng ngay. Chỉ chạy lệnh sau khi cần tải lại metadata:

```powershell
& $studyPython -u .\download_metadata.py
```

download_metadata.py ghi lại metadata.csv và thống kê lĩnh vực, sau đó bộ lọc cập nhật ứng viên/evidence/report. Script dùng đường dẫn tương đối nên chạy tại legal-dataset-study. Lệnh chưa tải toàn văn. Hugging Face có thể lưu cache ngoài thư mục dự án.

Xem danh sách ứng viên và tra một văn bản:

```powershell
Import-Csv .\data\ung_vien_dan_su.csv -Encoding UTF8 | Select-Object -First 10 id, so_ky_hieu, title
Import-Csv .\data\metadata.csv -Encoding UTF8 | Where-Object { $_.id -eq '15289' } | Format-List id, so_ky_hieu, title
```

## Lọc ứng viên dân sự từ metadata

- Lượt 1: tìm từ “dân sự” trong `title` hoặc `linh_vuc`.
- Lượt 2: mở rộng theo chủ đề và các cột metadata phù hợp bằng `civil_metadata_rules.py`.

`title`, `linh_vuc`, `nganh` và `thong_tin_ap_dung` có thể cung cấp dấu hiệu chủ đề. `co_quan_ban_hanh` và `loai_van_ban` chỉ hỗ trợ kết hợp ngữ cảnh hoặc ưu tiên duyệt. Cột trống không được tự bổ sung giá trị. Số hiệu, ngày tháng, hiệu lực, người ký và phạm vi lãnh thổ không được dùng để quyết định văn bản thuộc dân sự.

Xem quy tắc, kiểm tra dự kiến và cập nhật kết quả:

```powershell
& $studyPython .\civil_metadata_rules.py --describe-rules
& $studyPython .\civil_metadata_rules.py --dry-run
& $studyPython .\civil_metadata_rules.py
```

`--dry-run` không ghi file. Chạy cập nhật nhiều lần không nhân bản ID. Script giữ các ứng viên đã có, bổ sung dòng mới và không sửa `metadata.csv`. Có thể chỉ định `--metadata`, `--candidates`, `--evidence`, `--report` để thử trên bản sao.

| File kết quả | Cách sử dụng |
| --- | --- |
| `ung_vien_dan_su.csv` | Danh sách để lựa chọn văn bản cần tải; giữ nguyên 17 cột metadata, bổ sung cột trạng thái khi tải |
| `ung_vien_dan_su_luot2_evidence.csv` | Nối với danh sách qua `id`; xem nhóm đề xuất, ưu tiên, mã quy tắc, cờ cần duyệt và giá trị metadata làm căn cứ |
| `ung_vien_dan_su_luot2_report.json` | Xem số lượng, độ đầy đủ/vai trò các cột, phiên bản quy tắc và nguồn tham khảo |

Snapshot đi kèm có 506 ứng viên từ lượt 1 và 4.093 ứng viên sau lượt 2. Các số lượng có thể thay đổi khi cập nhật dữ liệu hoặc quy tắc; xem report của lần chạy tương ứng.

Danh sách này chưa phải tập văn bản dân sự đã xác nhận. Nhóm liên quan/hỗ trợ và trường hợp dễ nhầm được đánh dấu để đọc toàn văn. Ngược lại, một văn bản không được chọn qua metadata cũng chưa có nghĩa đã được xác định ngoài phạm vi.

## Tải văn bản thành DOCX

Chạy các lệnh sau tại `data/legal-dataset-study`, sau khi đã khai báo `$studyPython` theo phần chuẩn bị môi trường. Script nhận lựa chọn qua tham số terminal, không hỏi nhập đường dẫn khi chạy. Các đường dẫn tương đối được tính từ thư mục terminal hiện tại.

Kiểm tra một ID trong ứng viên, chưa tải hoặc chuyển đổi:

```powershell
& $studyPython -u .\open_document.py --id 15289 --output-dir .\data\lightrag --dry-run
```

Tải thật cùng ID; có thể truyền nhiều ID sau `--id`:

```powershell
& $studyPython -u .\open_document.py --id 15289 --output-dir .\data\lightrag
```

Xét danh sách ứng viên và thử tối đa 10 văn bản chưa có:

```powershell
& $studyPython -u .\open_document.py --all-candidates --limit 10 --output-dir .\data\lightrag --dry-run
& $studyPython -u .\open_document.py --all-candidates --limit 10 --output-dir .\data\lightrag
```

Mặc định thư mục đích chỉ nhận DOCX theo số hiệu, ví dụ `100_2006_NĐ-CP-15289.docx`. HTML được xử lý trong thư mục tạm rồi dọn, không tạo HTML, `.source.json` hoặc `.report.json` cho mỗi DOCX. Thư mục đích được tạo khi cần lưu kết quả. `data/lightrag/` có 2.669 DOCX tại lần đổi tên ngày 29/11/2026; đây là kho tài liệu nguồn. Chỉ mục và đồ thị runtime phải được dựng riêng từ CSV hiện tại.

### Kiểm tra trùng và nguồn

- Chỉ chấp nhận ID có trong CSV ứng viên, kể cả khi ID tồn tại trong metadata gốc.
- Quét thư mục đích và thư mục con để kiểm tra HTML/PDF/DOCX đã có. DOCX được kiểm tra gói ZIP và sự hiện diện của `word/document.xml`.
- Nếu có manifest hoặc bản ghi nguồn phù hợp, đối chiếu dataset, revision, ID và hash theo thông tin được cung cấp. Chỉ trùng tên file thì báo `skipped_unverified`, chưa xác nhận đúng nguồn/phiên bản.
- File đã có không bị ghi đè; file rỗng, hỏng hoặc xung đột nguồn được giữ lại và báo để kiểm tra. Số hiệu có thể trùng giữa các văn bản, vì vậy không dùng tên file làm định danh duy nhất.
- Script không tự cập nhật `data/manifest.csv`, xác định vai trò S–V1, phân loại toàn văn hoặc nạp LightRAG. Khi đưa dữ liệu vào kho chính thức, cần ghi ánh xạ dataset/revision/ID với đường dẫn file và nguồn đối chiếu.

Danh sách được xét theo thứ tự CSV, chưa sắp xếp theo `download_priority`. `--limit N` chỉ tính văn bản chưa có được thử tải; số DOCX thành công có thể ít hơn N vì lỗi tải/chuyển đổi. Bỏ `--limit` sẽ xét toàn bộ lựa chọn, bao gồm toàn bộ CSV khi dùng `--all-candidates`.

### Theo dõi trạng thái trong CSV ứng viên

Mỗi văn bản đã xử lý trong lần tải thật được cập nhật ngay vào CSV được chọn bởi `--candidates` (mặc định `data/ung_vien_dan_su.csv`):

| Cột | Nội dung |
| --- | --- |
| `download_status` | `success`: đã tải/chuyển thành công hoặc file đã có khớp nguồn; `failed`: lỗi hoặc chưa xác minh được file trùng tên |
| `download_result` | Trạng thái chi tiết và lý do, ví dụ `converted`, `empty_or_invalid_html`, `skipped_unverified` |
| `download_path` | Đường dẫn tương đối từ gốc repo, dùng dấu `/`, ví dụ `data/legal-dataset-study/data/lightrag/91_2015_QH13-95942.docx`. Ghép với gốc checkout hiện tại khi đọc; không tính từ CSV hay thư mục terminal. Với `failed`, file có thể không tồn tại |

ID chưa xử lý giữ nguyên giá trị cũ hoặc để trống. `--dry-run` không thêm cột hay ghi trạng thái. Lần chạy sau ghi kết quả mới nhất của ID được xử lý; trạng thái không tự loại ID khỏi lần tải sau. Chạy lại bộ lọc metadata giữ các cột này; `metadata.csv` không bị sửa. Không chạy đồng thời nhiều tiến trình cập nhật cùng CSV. Khi dừng giữa chừng, các kết quả đã ghi được giữ lại; ID chưa có kết quả không bị gán `failed`.

### Tham số terminal

| Tham số | Ý nghĩa |
| --- | --- |
| `--id ID [ID ...]` | Chọn một hoặc nhiều ID thuộc CSV ứng viên; không dùng cùng `--all-candidates` |
| `--all-candidates` | Xét các ID trong CSV ứng viên |
| `--limit N` | Giới hạn số văn bản chưa có được thử tải; N phải là số nguyên dương |
| `--output-dir PATH` | Thư mục kiểm tra trùng và lưu kết quả; mặc định `data` cạnh script |
| `--candidates PATH` | CSV ứng viên; mặc định `data/ung_vien_dan_su.csv` cạnh script |
| `--manifest PATH` | Manifest đối chiếu file có sẵn; mặc định `data/manifest.csv` tại gốc repo |
| `--manifest-root PATH` | Gốc tính `local_path` tương đối trong manifest; mặc định gốc repo |
| `--dry-run` | Lập kế hoạch offline, không tải/chuyển hoặc tạo file; có thể ghi kế hoạch nếu chỉ định `--report` |
| `--html-only` | Lưu `vbpl-<id>.html` và `vbpl-<id>.source.json`, bỏ chuyển DOCX |
| `--report PATH` | Ghi báo cáo JSON tổng tại đường dẫn mới; không ghi đè báo cáo đã có |
| `--open` | Mở đường dẫn DOCX/HTML vừa tạo qua trình duyệt hệ thống |

Ví dụ giữ HTML để kiểm tra hoặc gọi converter riêng:

```powershell
& $studyPython -u .\open_document.py --id 15289 --html-only --output-dir .\data
```

Streaming cần mạng và có thể đọc qua nhiều bản ghi trước khi gặp ID cần tìm. Terminal in thống kê và tối đa 20 dòng kết quả; dùng `--report` với tên file mới nếu cần lưu toàn bộ kết quả. `converted` là đã tạo DOCX; `downloaded` là đã lưu HTML; `would_download_and_convert` là dự kiến trong dry-run. `conversion_error`, `empty_or_invalid_html`, `not_found` và các lỗi nguồn/file cần được kiểm tra. Mã thoát 0 là không có trạng thái lỗi, vẫn có thể gồm file bỏ qua chưa xác minh; 1 là có lỗi xử lý, 2 là lỗi tham số/đầu vào. Kiểm tra nội dung và nguồn chính thức trước khi sử dụng tài liệu.

### HTML mẫu 111436

`data/vbpl-111436.html` là bản đọc trích từ lớp chữ của PDF văn bản hợp nhất `25/VBHN-BTC`, không phải HTML nguyên bản có toàn văn của dataset. File có các phần tương ứng 20 trang PDF.

```powershell
Invoke-Item .\data\vbpl-111436.html
```

Nguồn đối chiếu: [thông tin văn bản](https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/111436) và [PDF nguồn](https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/minio/buckets/vbpl/111436/25-VBHN-BTC_25-VBHN-BTC.pdf/download).

HTML nguồn đã kiểm tra của ID này có `body` rỗng. Bộ tải giữ nguyên mẫu đang có và báo `skipped_unverified` nếu chưa có bản ghi nguồn cùng dataset/revision. Khi tải vào một thư mục trống, HTML nguồn rỗng sẽ bị từ chối. Muốn có nội dung cần đối chiếu PDF/nguồn khác và ghi rõ việc chuyển đổi.

## Chuyển HTML sang DOCX

Bộ chuyển đổi nằm tại `backend/app/document_processing/html_to_docx.py`. Sau khi tải HTML, có thể gọi riêng từ thư mục nghiên cứu:

```powershell
& $studyPython -m pip install python-docx lxml
& $studyPython ..\..\backend\app\document_processing\html_to_docx.py .\data\vbpl-15289.html --document-number "100/2006/NĐ-CP" --output-dir ..\raw\case_moi
```

Ví dụ trên tạo `data/raw/case_moi/100_2006_NĐ-CP.docx` và report chuyển đổi. Thay thư mục, ID và số hiệu theo văn bản thực tế. Bộ chuyển đổi tự nhận diện số ký hiệu nếu HTML có thông tin phù hợp; `--document-number` dùng giá trị từ metadata đã đối chiếu khi HTML thiếu số của chính văn bản. Dấu `/` được đổi thành `_` trong tên file; đầu ra đã tồn tại sẽ không bị ghi đè.

DOCX là sản phẩm chuyển đổi, cần kiểm tra với HTML/nguồn chính thức trước khi dùng cho Parser. Mẫu kiểm thử converter nằm trong `data/test_html_to_docx`; PDF dùng bộ chuyển đổi riêng `backend/app/document_processing/pdf_to_docx.py`.

## Hướng phát triển lượt lọc 3

Lượt 3 chưa được triển khai. Giả định đầu vào là danh sách ứng viên sau lượt 2 cùng toàn văn đã tải và có thể đọc được. Hướng xử lý tiếp theo:

1. Đọc nội dung cụ thể, ưu tiên phạm vi điều chỉnh, đối tượng áp dụng và các quy định về quan hệ nhân thân/tài sản.
2. Đề xuất nhóm phù hợp phạm vi dân sự, liên quan/hỗ trợ, ngoài phạm vi hoặc chưa đủ căn cứ; kiểm tra lại các trường hợp metadata gây nhầm.
3. Ghi nguyên văn làm bằng chứng, vị trí Điều/Khoản/Điểm hoặc block, nguồn và phiên bản văn bản cho từng nhận định.
4. Rà soát thủ công một tập mẫu để đánh giá và điều chỉnh cách phân loại trước khi mở rộng.

Kết quả lọc theo nội dung nên được lưu riêng, nối qua ID và thông tin nguồn, không sửa metadata gốc hoặc ghi đè bằng chứng lượt 2. Việc chọn các cặp S–V1, xác minh phiên bản và nạp kho truy xuất là bước tiếp theo sau khi dữ liệu được duyệt.

## Quy ước khi bổ sung dữ liệu

- Đọc ID dưới dạng chuỗi và giữ kèm tên dataset, revision, số hiệu, nguồn đối chiếu.
- Không ghép hai nguồn chỉ vì ID giống nhau; cần đối chiếu định danh và phiên bản văn bản.
- Luồng mặc định chỉ giữ DOCX. Đối chiếu qua ID, dataset/revision trong CSV, số hiệu và manifest nếu có. --html-only là chế độ riêng để lưu HTML và .source.json.
- Các ca nguồn phục vụ dự án đặt trong `data/raw/<case_id>/`, cập nhật nguồn và thông tin file trong `data/manifest.csv`.
- Đáp án phân loại/trước–sau đã duyệt cần lưu riêng với nguồn dùng cho truy xuất.

## Kiểm thử bộ lọc và bộ tải

Chạy tại thư mục gốc repo bằng môi trường Python đang sử dụng:

```powershell
& $studyPython -B -m unittest discover -s test\data_suite -v
```

## Lỗi thường gặp

| Hiện tượng | Kiểm tra |
| --- | --- |
| Không tìm thấy `metadata.csv` | Chạy script tải metadata tại `legal-dataset-study`; kiểm tra file nằm trong thư mục con `data` |
| Môi trường `.venv` không chạy sau khi chuyển máy/thư mục | Tạo môi trường tại đường dẫn ngắn như $env:USERPROFILE\.venvs\pocs-study rồi cài thư viện |
| Tải toàn văn bị ngắt | Chạy lại cùng lựa chọn và đích. DOCX có sẵn được bỏ qua; khi chỉ có tên file, trạng thái là skipped_unverified. |
| Cảnh báo WinError 10038 sau khi báo `downloaded` | Chạy lại cùng ID và đích để kiểm tra file có sẵn. Hash cần manifest phù hợp; luồng DOCX-only không sinh bản ghi nguồn. |
| `existing_invalid` / `existing_identity_conflict` | Kiểm tra file cũ, hash, dataset và revision; bộ tải không tự sửa hoặc ghi đè |
| `empty_or_invalid_html` | Nguồn không có chữ đọc được; đối chiếu HTML/PDF chính thức thay vì tạo DOCX trắng |
| Không nhận diện được số ký hiệu khi chuyển DOCX | Bộ tải lấy so_ky_hieu từ CSV. Xác minh metadata nếu thiếu hoặc mâu thuẫn; --document-number chỉ dùng khi gọi converter thủ công. |
| Bộ lọc báo ứng viên không khớp metadata | Kiểm tra dataset, revision và giá trị gốc; không ghép hoặc ghi đè trước khi làm rõ |

Đầu ra ngoài repo được ghi bằng đường dẫn tương đối có `../`; chỉ dữ liệu nằm trong repo mới đi cùng bản clone. Không chọn đích ở ổ đĩa khác nếu cần lưu đường dẫn tương đối.

## Tên DOCX theo ID dataset

Trong `data/lightrag/`, tên là `<số-hiệu-đã-đổi-dấu-/>-<id>.docx`, ví dụ `33_2024_QĐ-UBND-174137.docx`. Giữ nguyên ID gốc và toàn bộ metadata nguồn. Hai ID khác nhau có thể có cùng số hiệu nhưng phải có tên file riêng. `open_document.py` dùng quy ước này cho các DOCX tải mới; converter HTML/PDF gọi riêng vẫn giữ cách đặt tên mặc định của converter.

Đợt đổi tên đã hoàn tất. Công cụ nằm trong `archive/rename_docx_with_ids.py`. Chạy riêng các test bằng `python -m unittest discover -s data/legal-dataset-study/archive` từ gốc repo. Không cần chạy lại migration khi tải văn bản mới.

Các dòng failed từng trỏ nhầm tên đang do ID khác sở hữu được chuyển sang đường dẫn dự kiến có ID của chính dòng đó; đường dẫn failed có thể chưa có file. Không dùng file của ID khác làm kết quả tải. Tên cũ trong báo cáo chạy lịch sử, ví dụ `data/demo-results/document-graph-pilot-live.json`, giữ nguyên để bảo toàn bằng chứng lần chạy; tra migration CSV để tìm vị trí file hiện tại. Dựng lại các graph/cache runtime sau khi đổi tên để dùng đường dẫn mới. Các fixture `data/raw` và bộ test độc lập không thuộc kho dataset nên giữ tên hiện có.

Tên DOCX trong kho được giới hạn 100 ký tự để tương thích checkout Windows có đường dẫn sâu. Khi số hiệu quá dài, chỉ phần số hiệu trong tên được rút gọn và đánh dấu `~`; ID dataset giữ nguyên đầy đủ, số hiệu gốc trong metadata/CSV không bị sửa. Áp dụng cùng một quy tắc cho migration, tải mới và dry-run.


### Bảng theo dõi chưa hoàn thành

`docx_failures.csv` tổng hợp các ID có trạng thái `failed` trong CSV ứng viên.
Các cột gồm `id`, `so_ky_hieu`, `title`, `failure_stage`, `failure_code`,
`failure_detail`, `dataset_revision`, `last_attempt_at`.
Bảng được đồng bộ sau mỗi kết quả, cập nhật theo ID và bỏ dòng khi ứng viên thành công.
Thời điểm và revision của các lỗi lịch sử chưa được ghi nhận được để trống;
không suy đoán từ ngày tạo bảng. Đây là trạng thái hiện tại, không phải lịch sử mọi lần thử.
Bảng còn bao gồm các ca có file nhưng chưa xác minh, không đồng nghĩa tất cả đều lỗi HTML.

Kiểm tra HTML và chuyển DOCX cùng dùng bộ phân tích `html_content.py` dựa trên lxml,
không chạy JavaScript, tải tài nguyên ngoài hoặc OCR. Cả hai cùng bỏ qua
head/script/style/noscript/template, từ chối nội dung chỉ có khoảng trắng hoặc ký tự vô hình U+200B/U+FEFF.


### Nhận diện và làm sạch số ký hiệu khi tải DOCX

`document_number.py` dùng chung cho nhận diện số hiệu và đặt tên. Quy tắc này là
cách xử lý dữ liệu, không phải công cụ chứng nhận một văn bản có thể thức hợp pháp.
Không sửa `id`, `title`, `so_ky_hieu` hoặc nội dung HTML/DOCX gốc để ép khớp mẫu.

- Bỏ nhãn đầu trường như `Số:`, `Số ký hiệu:`, `Quyết định số`; bỏ dấu nháy bao ngoài,
  dấu chấm kết thúc, và chú thích đúng dạng `(năm YYYY)`; giữ số 0 đầu.
- Chuẩn hóa NFC, chữ hoa, các dạng dấu gạch ngang và khoảng trắng quanh dấu phân cách.
  Giữ dấu `/`, `-`, dấu chấm nội bộ và hậu tố chữ của số hiệu lịch sử;
  không tự thêm năm/cơ quan hoặc đổi `/` thành `-` để giải quyết xung đột.
- `Không số`, `không có`, `không có số`, giá trị trống được coi là thiếu thông tin:
  tiếp tục tìm số hiệu có nhãn ở đầu HTML, thẻ metadata và tiêu đề xác định chính văn bản.
  Không tìm số bất kỳ trong phần căn cứ/nội dung làm số hiệu của chính văn bản.
- Nếu metadata không sử dụng được nhưng HTML có số hiệu nhận diện rõ ràng, dùng bằng chứng HTML,
  giữ giá trị metadata bị loại trong bằng chứng. Không tự đổi ký tự Cyrillic sang Latin hoặc
  cắt ghi chú bất kỳ như `lỗi file`. Nếu không có bằng chứng thay thế thì tiếp tục báo lỗi.
- Nếu nhiều số hiệu hợp lệ khác nhau, giữ lỗi xung đột. Nếu chỉ thiếu số và không tìm thấy số,
  tên dự phòng là `khong-so-ID.docx`; không coi ID là số ký hiệu pháp luật.
- Trong luồng dataset, tên có số là `so_ky_hieu-ID.docx` (dấu `/` và khoảng trắng trong tên thay bằng `_`).
  Các trường `resolved_document_number`, `document_number_evidence` (JSON chứa giá trị gốc,
  giá trị nhận diện, nguồn và trạng thái), `docx_sha256` được ghi riêng sau chuyển đổi thành công.
  Bước lọc metadata giữ các trường theo dõi này. Không thay metadata gốc.
- Bộ đọc ghép chữ trong các thẻ inline trước khi nhận diện: số hiệu bị chia thành nhiều `span/b`
  vẫn được đọc thành một cụm; đoạn, ô bảng và xuống dòng được dùng làm ranh giới.
- Dry-run không đọc nguồn; tên dự kiến có thể đổi khi tìm được số hiệu trong HTML.
  `success` của tải/chuyển không có nghĩa đã được duyệt pháp lý hoặc duyệt bố cục.

Căn cứ và giới hạn:

1. Luật 64/2025/QH15, khoản 3 Điều 7: yêu cầu số/ký hiệu thể hiện thứ tự, năm, loại và cơ quan/người ban hành.
   Đã đối chiếu bản DOCX người dùng cung cấp (`64_2025_QH15_639239.docx`).
   [CSDL quốc gia](https://vbpl.moj.gov.vn/botuphap/Pages/vbpq-vanbanlienquan.aspx?ItemID=175440).
2. Nghị định 30/2020/NĐ-CP, điểm c khoản 2 Điều 8, khoản 1 Điều 15 và Phụ lục I phần II mục 3:
   phân biệt nhãn trình bày và số/ký hiệu, quy định thể thức văn bản hành chính.
   Đã đọc bản DOCX người dùng cung cấp (`30_2020_ND-CP_436532.docx`).
   [Toàn văn](https://thuvienphapluat.vn/van-ban/bo-may-hanh-chinh/Nghi-dinh-30-2020-ND-CP-cong-tac-van-thu-436532.aspx).
3. Nghị định 78/2025/NĐ-CP, Điều 71 và Phụ lục I: bổ sung căn cứ thể thức VBQPPL;
   không áp mẫu văn bản hiện đại để sửa số hiệu lịch sử. Nghị định 78 đã được sửa đổi bởi
   [Nghị định 187/2025/NĐ-CP](https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Nghi-dinh-187-2025-ND-CP-sua-doi-Nghi-dinh-79-2025-ND-CP-xu-ly-van-ban-quy-pham-phap-luat-665054.aspx),
   trong đó có Phụ lục I về thể thức; các căn cứ này không được dùng để tự đính chính số hiệu của văn bản cũ.
   [Văn bản](https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Nghi-dinh-78-2025-ND-CP-bien-phap-to-chuc-thi-hanh-Luat-ban-hanh-van-ban-quy-pham-phap-luat-650683.aspx).
4. Bằng chứng về dạng lịch sử:
   [23-LCT/HĐNN8, ID 2311](https://vbpl.moj.gov.vn/bonoivu/Pages/vbpq-toanvan.aspx?ItemID=2311),
   [293A/2007/UBTVQH12, ID 13194](https://vbpl.moj.gov.vn/cantho/Pages/vbpq-toanvan.aspx?ItemID=13194&Keyword=).
   Các thao tác bỏ dấu nháy/tiền tố là chính sách làm sạch trường dữ liệu của dự án,
   không phải quy định pháp luật cho phép tự đính chính văn bản.


Kiểm tra hồi quy ngày 29/11/2026: `number_rules_retest.csv` ghi kết quả thử lại
192 ca `conversion_error` bằng HTML thật từ snapshot đã chốt, trên CSV và thư mục DOCX tạm riêng.
134 ca tạo DOCX, 58 ca còn lỗi; trong 134 ca có 23 ca tên dự phòng `khong-so-ID.docx`,
chưa tìm được số hiệu chứ không phải đã khôi phục được số hiệu.
Nhóm số hiệu không hợp lệ cũ: 132/141 chuyển được; nhóm xung đột cũ: 2/38 chuyển được.
Các nhóm danh sách (6), bảng (3), U+FFFD (3), toàn vẹn chữ (1) vẫn bị chặn.
Đây là báo cáo thử nghiệm, không tự cập nhật trạng thái của kho chính;
CSV báo cáo chỉ lưu tên file, không chứa đường dẫn tuyệt đối của máy chạy.


## Kiểm tra số ký hiệu từ HTML đã có

`../audit_document_numbers.py` đối chiếu `so_ky_hieu` trong metadata với số đọc từ phần định danh HTML bằng bộ đọc dùng chung. Chỉ xét nhãn số ký hiệu của chính văn bản trước phần Căn cứ/Điều/Chương; không dùng tiêu đề metadata làm bằng chứng HTML. Không tải mạng hoặc cập nhật CSV ứng viên, metadata, DOCX.

Chạy từ thư mục `legal-dataset-study` bằng Python có lxml:

```powershell
python -B .\audit_document_numbers.py --html-dir "đường dẫn thư mục HTML"
```

Mặc định kiểm tra các file `vbpl-ID.html` trong thư mục được chỉ định và có ID trong ứng viên. Thêm `--all-candidates` để liệt kê cả ứng viên chưa có HTML. Kết quả ở `document_number_audit.csv`; `html_filename` chỉ chứa tên file, `html_sha256` xác định snapshot đã kiểm tra.

Trạng thái: `MATCH` khớp sau chuẩn hóa; `HTML_MISSING` không đọc được số từ phần định danh HTML; `METADATA_MISSING` metadata không có số nhưng HTML có; `CONFLICT` hai số khác nhau; `BOTH_MISSING` cả hai chưa có số; `HTML_NOT_AVAILABLE` chưa có file; `METADATA_INVALID` số metadata không qua quy tắc nhận diện; `HTML_CHECK_ERROR` không đọc được HTML hoặc phần định danh có xung đột. Thiếu số không đồng nghĩa thiếu toàn văn hay văn bản không hợp lệ.

Các cột `verified_number`, `verification_source`, `review_note` dành cho xác minh thủ công và được giữ khi chạy lại. Kết quả tự động của ID được kiểm tra được cập nhật; các ID cũ ngoài lượt chạy được giữ nguyên. Bảng này chưa được dùng để điều khiển tải dữ liệu hoặc dựng graph.


## Kiểm tra chất lượng kho DOCX

Bộ đối chiếu lịch sử `../audit_corpus_quality.py` vẫn có thể chạy với Python và `lxml`. Để rà kho hiện tại, dùng `audit_document_completeness.py` ở phần đầu tài liệu.

```powershell
python -B ./audit_corpus_quality.py --html-dir ./data --output ../../runtime/quality-replay.csv
```

Mỗi dòng gồm ID, tên DOCX, số byte/ký tự/đoạn/Điều, hash DOCX, trạng thái tải trong CSV, kiểm tra hash khi có hash đã ghi, nguồn HTML cục bộ và hash của nó, mẫu đầu/cuối nguồn và DOCX, cùng các cờ cần rà soát. Bộ so sánh nguồn lấy ba đoạn ở đầu, giữa, cuối HTML và tìm trong DOCX theo thứ tự chữ; đây là kiểm tra mẫu, không chứng minh đủ toàn văn. `PASS_SAMPLED` chỉ có nghĩa các kiểm tra mẫu đã đạt. `UNVERIFIED` nghĩa thiếu HTML cục bộ; `REVIEW` là có dấu hiệu nghi vấn; `FAIL` dành cho DOCX không đọc được hoặc khác hash đã ghi. File rất ngắn, không có Điều hoặc thiếu dấu hiệu kết thúc chỉ gắn cờ để xem tay vì có loại văn bản hợp lệ rất ngắn.

Bảng không sửa `ung_vien_dan_su.csv`, metadata hoặc DOCX, cũng không tự loại tài liệu khỏi LightRAG. `download_integrity=NO_RECORDED_HASH` nêu rõ chưa có hash tải để đối chiếu. `dataset_revision` là revision mà script tải hiện tại cấu hình, không chứng minh provenance của mọi file lịch sử. Giữ `review_note` khi chạy lại.

Thêm `--dataset-source` để đọc toàn bộ snapshot HTML đã chốt từ Hugging Face và so sánh theo ID ngay trong lúc chạy; dữ liệu HTML chỉ giữ trong bộ nhớ. Lệnh cần mạng và có thể mất thời gian. Không có bản ghi content cho ID thì trạng thái nguồn tiếp tục là `SOURCE_NOT_LOCAL`.

Cập nhật kiểm tra chuyển đổi: trước khi dò ba cửa sổ, audit so toàn bộ chữ nguồn với DOCX sau khi bỏ khoảng trắng. Với HTML có danh sách, dựng ánh xạ các nhãn do bộ chuyển sinh và chỉ bỏ đúng nhãn tại vị trí đoạn tương ứng khi đối chiếu. Không bỏ chữ/số bất kỳ trong nội dung. `FULL_TEXT_MATCH_IGNORING_LAYOUT_AND_GENERATED_LIST_LABELS` xác nhận chữ và thứ tự khớp theo phép chuẩn hóa này, không chứng minh HTML nguồn đầy đủ hoặc bố cục giống bản gốc. `conversion_review_groups.csv` lưu phân nhóm 170 cảnh báo cũ và kết quả kiểm tra lại. Các ngưỡng tỷ lệ 0,98/1,02 phục vụ ưu tiên rà soát, không phải chuẩn pháp lý.


## Sàng lọc HTML trước khi tạo DOCX

`../source_quality.py` được `open_document.py` gọi trước bước chuyển DOCX. Body không có chữ bị từ chối; nội dung ngắn, rất gần tiêu đề metadata và không có dấu hiệu điều khoản thực chất bị từ chối với `TITLE_OR_SUMMARY_ONLY`. Ngưỡng nhận diện hiện tại: tối đa 90 từ, độ tương đồng chuỗi từ với title >= 0,75 và không có các dấu hiệu điều khoản, quyết nghị/quyết định có dấu hai chấm, hiệu lực, trách nhiệm hoặc công bố. Đây là heuristic thận trọng, không phải chuẩn xác nhận tính hợp pháp hay toàn vẹn văn bản.

Từ chối nguồn ghi `source_quality_rejected` qua cơ chế trạng thái hiện có; lý do có ID, hash HTML, quy tắc và đoạn bằng chứng trong `download_result`/`docx_failures.csv`. Dataset/revision vẫn dùng cấu hình downloader. Văn bản ngắn hoặc có ký tự thay thế nhưng chưa đủ bằng chứng loại nhận `REVIEW` trong báo cáo; hiện không tự chặn chuyển đổi các ca REVIEW. `ACCEPT` chỉ có nghĩa chưa phát hiện điều kiện chặn. Không áp dụng hồi tố để xóa hoặc đổi trạng thái file đã có. Chế độ `--html-only` tiếp tục lưu HTML phục vụ nghiên cứu.

Quy tắc hiện hành nằm trong `source_quality.py`. Kết quả ACCEPT, REVIEW và REJECT phụ thuộc snapshot và tập ID đã xét. Xem trạng thái từng lượt trong CSV ứng viên và báo cáo lỗi.

## Kiểm kê, hàng đợi bổ sung và nhập kho chờ duyệt

Xem [CORPUS_READINESS.md](../CORPUS_READINESS.md) cho kiểm kê audit/hash, hàng đợi đích thiếu nguồn, so sánh đồ thị trước–sau và chuẩn bị lô DOCX chờ duyệt. Các công cụ chỉ ghi thư mục đầu ra; việc áp dụng patch vào kho chính cần bước duyệt riêng. Xem [nghiệm thu S–V1](../../acceptance/S_V1_AUDIT.md) để kiểm tra đích và V1 trên dữ liệu thực.

Mốc và kiểm tra phiên bản kho/công cụ được ghi tại [DATA_VERSION.md](../DATA_VERSION.md).

## Cache nguồn HF, hash HTML và catalog SQLite (DATA-A1)

### 1. Tải và kiểm tra cache `content.parquet`

Mặc định cache nằm tại `~/.cache/pocs/hf/<revision>/` (revision cố định `8977887f17be2defae4c5171d55562e1cde7d695`), kiểm tra SHA-256 trước khi đọc theo ID bằng `pyarrow`:

```bash
python data/legal-dataset-study/source_cache.py download
python data/legal-dataset-study/source_cache.py verify
python data/legal-dataset-study/source_cache.py get 15289
```

Có thể đổi vị trí cache bằng `--cache-dir <path>` hoặc ràng buộc hash bằng `--expected-sha256 <64-hex>`.

### 2. Chế độ `--source stream|cache` trong `open_document.py`

Mặc định vẫn là `--source stream`. Cả hai chế độ đều ghi `source_html_sha256` (64 ký tự hex) vào CSV ứng viên và `docx_failures.csv`, kể cả các lượt bị từ chối/lỗi HTML:

```bash
python data/legal-dataset-study/open_document.py --id 15289 --source cache --candidates runtime/backfill/ung_vien.csv --output-dir runtime/backfill/out
```

Không chạy ghi đè trực tiếp vào `ung_vien_dan_su.csv` hoặc kho `lightrag/` khi thử backfill; chỉ xuất vào `runtime/`.

### 3. Dựng lại catalog SQLite

```bash
python data/legal-dataset-study/build_catalog.py
```

File đầu ra mặc định: `runtime/catalog/catalog.sqlite` (không commit vào Git), gồm 4 bảng: `documents`, `files`, `audits`, `cases`. Mọi ID đều giữ dạng `TEXT` để không mất số `0` đầu; script không ghi ngược vào CSV.

### 4. Bàn giao cho Tuấn Anh: lọc 335 ID lỗi nguồn (DATA-A2)

Lọc đúng 313 ca `empty_or_invalid_html` và 22 ca `not_found` (tách khỏi 64 `conversion_error` và 5 `skipped_unverified`):

```bash
python -c "import sqlite3; c=sqlite3.connect('runtime/catalog/catalog.sqlite'); rows=c.execute(\"SELECT id, so_ky_hieu, failure_code, failure_detail FROM documents WHERE failure_code IN ('empty_or_invalid_html', 'not_found') ORDER BY failure_code, id\").fetchall(); print(len(rows)); print(*rows[:5], sep='\n')"
```

## DATA-B1 — Quan hệ văn bản và hàng đợi tải

Chạy từ gốc repo với Python 3.12 và `pyarrow==26.0.1`. Các lệnh sau dùng PowerShell.

```powershell
$s = 'data/legal-dataset-study'
python -m pip install -r requirements-demo.txt
python "$s/download_relationships.py" --dry-run
python "$s/download_relationships.py"
python "$s/build_relation_queue.py"
$out = 'runtime/relationships'
$expected = (Get-Content "$s/data/relationships_report.json" -Raw -Encoding UTF8 | ConvertFrom-Json).sha256
foreach ($name in 'relationships.csv','missing_relationships.csv') {
    if ((Get-FileHash "$out/$name" -Algorithm SHA256).Hash -ne $expected.$name) { throw "SHA-256 sai: $name" }
}
Copy-Item "$out/relation_queue.csv","$out/relationships_report.json" "$s/data/"
python "$s/open_document.py" --candidates "$s/data/relation_queue.csv" --all-candidates --dry-run --html-only --output-dir runtime/lightrag/b1/check
python -m unittest discover -s test/data_suite
```

Hai bảng lớn nằm trong artifact `data-b1-relationships` của workflow **DATA-B1 relationship tables** trên GitHub Actions. Giải nén rồi chạy `sha256sum -c SHA256SUMS` trong thư mục chứa hai CSV. Các lệnh trên tái tạo bảng trong `runtime/relationships/` và kiểm tra với hash đã công bố trong báo cáo Git. Chỉ chép lại queue và báo cáo tổng hợp vào kho.

Trên Windows, nếu thư mục tạm và repo khác ổ, đặt `$env:TEMP` và `$env:TMP` về một thư mục tạm có sẵn trên ổ của repo trước khi chạy test. Downloader dùng đường dẫn tương đối.

Lệnh đầu chỉ in kế hoạch ngoại tuyến. Khi chạy thật, script kiểm tra SHA-256 của relationships.parquet tại revision `8977887`. Có thể dùng `--parquet` và `--graph` để đọc parquet và JSON đồ thị có sẵn của cùng kho. Nếu bỏ `--graph`, script dựng đồ thị regex trong bộ nhớ. Dùng `--output` rồi `--folder` với cùng đường dẫn để xuất riêng.

- `relationships.csv` giữ ID dạng chuỗi, số hiệu, nhãn nguồn và hai cờ ứng viên. Hướng chuẩn là văn bản tác động → văn bản đích. Đảo hai đầu cho “Văn bản sửa đổi”, “Văn bản bổ sung”, “Văn bản HD, QĐ chi tiết”. Nhãn gộp “Sửa đổi, bổ sung” vào AMENDS. Các nhãn chưa đủ rõ như hết hiệu lực vào OTHER. Khử trùng theo hai ID đã định hướng và nhãn gốc.
- `missing_relationships.csv` tách riêng cạnh thiếu metadata. Không đưa các cạnh này vào hàng đợi hoặc đối chiếu.
- `relationships_report.json` so sánh tập bộ ba (ID nguồn, ID đích, loại) của AMENDS, SUPPLEMENTS, REPEALS giữa các ứng viên với đồ thị regex có ID hai đầu. Tỷ lệ trùng bằng giao chia hợp, tỷ lệ khác bằng hiệu đối xứng chia hợp. Đây là độ phủ giữa hai nguồn, không phải độ chính xác pháp lý.
- `relation_queue.csv` lấy 17 cột metadata và thêm `relation_priority`, `relation_reason`. Ưu tiên 1 cho đầu thiếu DOCX của cặp ứng viên, 2 cho văn bản ngoài danh sách sửa đổi hoặc bổ sung ứng viên, 3 cho VBHN. Mỗi ID chỉ xuất hiện một lần ở mức ưu tiên cao nhất. Chỉ loại ID có trạng thái success, đường dẫn duy nhất trong kho và SHA-256 khớp bản ghi tải hoặc audit theo ID và tên file. Giữ lại nếu thiếu bằng chứng, hash mâu thuẫn hoặc chỉ trùng số hiệu. ID 152408 được giữ để rà soát.

### Thử nghiệm 10 ID thiếu nguồn và một ca có HTML hợp lệ

Để chạy lại với downloader mặc định cần cài `datasets` và các thư viện chuyển DOCX. Dùng thư mục thử mới cho mỗi lần chạy. Downloader cập nhật CSV truyền vào nên chỉ dùng bản sao.

```powershell
$batch = 'runtime/lightrag/b1/replay'
New-Item -ItemType Directory -Path $batch -ErrorAction Stop
Copy-Item "$s/data/relation_queue.csv" "$batch/sample.csv"
python "$s/open_document.py" --candidates "$batch/sample.csv" --all-candidates --limit 10 --output-dir "$batch/docx" --report "$batch/trial.json"
python "$s/open_document.py" --candidates "$batch/sample.csv" --id 105007 --output-dir "$batch/positive" --report "$batch/positive.json"
```

Kết quả trên kho `72ad41d` với 351 ID duy nhất (42 ưu tiên 1, 172 ưu tiên 2, 137 ưu tiên 3). Trong 1.033.255 dòng nguồn có 990.127 cạnh đủ metadata và 43.128 cạnh tách riêng. Đối chiếu 936 bộ ba HF với 228 bộ ba regex có 161 bộ ba chung trên 1.003 bộ ba trong hợp (16,05%).

Đã đọc 10 ID đầu theo nhóm dòng từ content.parquet cùng revision qua `stream_factory` của downloader. Cả 10 nguồn HTML đều không có chữ trong body, nên không tạo DOCX. Báo cáo chi tiết cục bộ ở `runtime/lightrag/b1/main-trial.json`. Các ID này cần nguồn dự phòng.

| Trạng thái | ID |
| --- | --- |
| empty_or_invalid_html | 111032, 112573, 118376, 129855, 130948, 131887, 131888, 133515, 134013, 134541 |

Ca riêng 105007 (Thông tư 04/2016/TT-BCT) đã tải HTML từ content.parquet, chuyển thành DOCX với trạng thái `converted` và mở lại được 81 đoạn văn. File thử chỉ nằm trong runtime.

Kiểm tra DOCX toàn hàng đợi bằng cách bỏ `--html-only` trong lệnh dry-run. Có 344 ID có thể thử chuyển và 7 ID bị từ chối ở bước kiểm tra số hiệu. Downloader trả mã 1 khi có lỗi từng ID. Giữ nguyên các dòng này để rà soát nguồn.

## DATA-A2a — Khôi phục nguồn PDF dự phòng

`../fetch_official_source.py` đọc danh sách **335 ID lỗi nguồn** (`313 empty_or_invalid_html` và `22 not_found`) từ `runtime/catalog/catalog.sqlite` (DATA-A1) hoặc từ `ung_vien_dan_su.csv` + `docx_failures.csv`. Công cụ loại trừ 64 ca `conversion_error`, 5 ca `skipped_unverified` và toàn bộ các bản đã tải thành công; không sửa CSV ứng viên và không ghi vào kho `data/lightrag/`.

### Khảo sát 5 ID trên VBPL và Công báo

| ID | Số hiệu | Lỗi nguồn A1 | Kết quả khảo sát VBPL (`ItemID`) & Công báo |
| --- | --- | --- | --- |
| `111436` | `25/VBHN-BTC` | `empty_or_invalid_html` | VBPL có PDF gốc `25-VBHN-BTC_25-VBHN-BTC.pdf` đủ lớp chữ 20/20 trang. Trên Công báo có bản `25/VBHN-BTC` năm 2022 về hóa đơn/chứng từ khác nội dung, nên bước ghép Công báo bắt buộc đối chiếu ngày ban hành hoặc độ khớp tiêu đề/trích yếu. |
| `111032` | `58/2016/NĐ-CP` | `empty_or_invalid_html` | PDF trên VBPL không trích xuất được lớp chữ (0/9 trang); Công báo (`id_van_ban=20017`, ngày `01/07/2016`) có PDF lớp chữ đầy đủ 25/25 trang, chuyển được sang DOCX. |
| `145918` | `08/2020/TT-BTP` | `empty_or_invalid_html` | PDF trên VBPL là bản quét (`PDF_SCAN_UNSUPPORTED`); Công báo (`id_van_ban=32938`, ngày `28/12/2020`) có PDF lớp chữ 8/8 trang, chuyển được sang DOCX. |
| `146533` | `290/VBHN-BTP` | `empty_or_invalid_html` | VBPL có 22/23 trang lớp chữ, Công báo có 61/62 trang lớp chữ (trang cuối là bìa/thông tin xuất bản không có lớp chữ); bị chặn tại `preflight_pdf` (`PDF_TEXT_UNREADABLE`), giữ nguyên PDF để rà thủ công, không tự cắt trang hay OCR. |
| `183621` | `62/2025/QĐ-UBND` | `not_found` | Hồ sơ VBPL địa phương không đính kèm PDF và không đăng trên Công báo trung ương; ghi nhận `no_official_pdf`. |

### Chạy thử 50 ID và đóng lô chờ duyệt

Từ thư mục gốc repo (môi trường đã cài `requirements-pdf.txt` và `lxml`):

```powershell
python data/legal-dataset-study/build_catalog.py
python data/legal-dataset-study/fetch_official_source.py --dry-run --limit 50
python data/legal-dataset-study/fetch_official_source.py --limit 50 --min-interval 0.5 --output-dir runtime/fallback-batch-02 --fallback-csv data/legal-dataset-study/data/fallback_sources.csv
python data/legal-dataset-study/stage_corpus_batch.py --stage runtime/fallback-batch-02/docx --candidates runtime/fallback-batch-02/batch_candidates.csv --output-dir runtime/fallback-batch-02/staged-review
python -B -m unittest discover -s test/data_suite -v
```

- `fallback_sources.csv` ghi 50 ID đã chạy thử cùng số hiệu, mã lỗi nguồn gốc, nhà cung cấp (`vbpl` hoặc `congbao`), URL trang/tệp, đường dẫn tương đối và SHA-256 của PDF/DOCX, thời điểm tải UTC, converter, mã kết quả/lý do và `review_status`.
- `official_sources_batch_01.csv` dùng cùng cột, ghi nguồn PDF của 66 văn bản đã nhập ở đợt 1. Bảng 50 ID ở trên giữ nguyên làm lịch sử.
- `../pdf-replacements-batch-01.csv` ghi 65 văn bản đã thử bù từ PDF chính thức: bản đã thay, bản giữ tệp cũ, hash và lý do.
- Kết quả lô 50 ID (`runtime/fallback-batch-02/`): **31/50 ID** tạo DOCX đọc được (tối thiểu 3.659 ký tự/tệp, gồm 12 bản từ VBPL và 19 bản từ Công báo) và cả **31/31** đạt `READY_FOR_SOURCE_REVIEW` khi đóng lô qua `stage_corpus_batch.py`; **19/50 ID** còn lại giữ nguyên trạng thái `NEEDS_SOURCE` kèm lý do cụ thể (`5 pdf_scan_unsupported`, `4 pdf_text_unreadable`, `4 pdf_conversion_failed` bao gồm chặn PDF scan chỉ có con dấu chữ ký số, `2 pdf_too_many_pages`, `2 not_a_pdf`, `2 no_official_pdf`). PDF, DOCX và lô chờ duyệt chỉ nằm trong `runtime/`, chưa nhập vào kho chính.

## Git LFS cho kho DOCX và metadata.csv

Git LFS lưu các DOCX trong `data/legal-dataset-study/data/lightrag/` và
`data/legal-dataset-study/data/metadata.csv`. Các CSV trạng thái vẫn do Git quản lý trực tiếp.
Chạy từ gốc repo để tải đủ dữ liệu và kiểm tra phiên bản.

```powershell
git lfs install
git lfs pull
python -X utf8 data/legal-dataset-study/verify_data_version.py
```

Kết quả cần là `MATCHED`. Nếu chỉ cần metadata, chạy
`git lfs pull --include="data/legal-dataset-study/data/metadata.csv"`.
Nếu tệp bắt đầu bằng `version https://git-lfs.github.com/spec/v1`, đó là con trỏ LFS.
CI dùng cache chung cho kho và metadata. Workflow xuất quan hệ chỉ tải metadata.
Không viết lại lịch sử Git.
