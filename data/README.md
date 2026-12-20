## DATA-B2 — Bộ gold S–V1–VBHN

Xem [quy ước gán nhãn, nguồn và kiểm duyệt](gold/README.md). Dùng Python 3.12 với requirements-demo.txt từ thư mục gốc. Giải nén artifact B1 vào runtime/relationships/ trước khi chạy.

```bash
python -B -m unittest discover -s test/data_suite -v
python data/legal-dataset-study/find_gold_candidates.py --output runtime/gold-candidates.csv
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --check-readiness
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --report runtime/gold-baseline.json
```

Các cột id, title, so_ky_hieu của danh sách bộ ba trỏ đến VBHN. Để lấy cả V1 và S còn thiếu, dùng thêm tùy chọn --downloads. Chỉ tải các ID đã chọn sau khi kiểm tra danh sách. Downloader cập nhật CSV đầu vào nên dùng bản sao trong runtime.

```bash
python data/legal-dataset-study/find_gold_candidates.py --limit 40 --output runtime/gold-shortlist.csv --downloads runtime/gold-downloads.csv
python data/legal-dataset-study/open_document.py --candidates runtime/gold-downloads.csv --output-dir runtime/gold-download --all-candidates --dry-run
```

Báo cáo mặc định chỉ tính ca REVIEWED. Để kiểm tra đầu ra nháp, chạy thêm lệnh sau.

```bash
python -X utf8 data/gold/evaluate_linker.py --gold-dir data/gold --include-drafts --report runtime/gold-preview.json
```

Trên main `35ef49380dbb72e272fd0a223d2dc14ea92d0da0`, 5 ca UNREVIEWED có 29 đích. Kết quả sơ bộ chỉ dùng để kiểm tra định dạng và cách tính.

| Thao tác | Trùng | Dự đoán | Nhãn nháp | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMEND | 3 | 19 | 25 | 15,79% | 12% |
| ADD | 1 | 2 | 2 | 50% | 50% |
| REPEAL | 0 | 5 | 2 | 0% | 0% |

Không đưa data/gold vào nguồn nạp LightRAG. Giữ manifest của bộ gold độc lập với data/manifest.csv.

[Báo cáo lỗi lịch sử](gold/analysis-5-cases.md) giữ nguyên số liệu trước khi tách đơn vị ADD/REPEAL. Theo [quy ước hiện tại](gold/README.md#kiểm-tra-nội-dung-và-phân-loại-lỗi), 1/1 đích ADD đã định vị khớp khoản mới. Trong 3 đích AMEND đã định vị, 1 khớp trước, 0 khớp sau. Chưa có đích REPEAL khớp vị trí để so nội dung. Các số trên là kết quả lịch sử, không phải điểm hiện tại. Năm ca technical chỉ dùng kiểm thử. Báo cáo chính thức chỉ được xuất khi có ít nhất 30 ca REVIEWED hợp lệ ngoài tập technical.
