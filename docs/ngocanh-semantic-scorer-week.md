# Bàn giao Semantic Diff và Scorer tuần 29/11/2026

Nhánh cục bộ `ngocanh/semantic-scorer-week` được tách từ `main` tại `6f1e341`. Commit `78fdc0b` bàn giao luồng phân tích và bốn ca API. Commit `300f0d9` bổ sung ca sửa chính tả và ca đối chứng. [SRS](srs.md#35-module-semantic-diff--xác-định-thay-đổi-có-làm-đổi-nghĩa-hay-không) · [Decision](decision.md)

1. Rà SRS, schema và luồng shared demo từ Linker đến Text Diff, Context, Semantic Diff và Scorer.
2. Mở rộng quy tắc cho các mẫu có trích dẫn trước–sau và Text Diff hợp lệ. Một thay đổi có thể giữ đồng thời các khía cạnh chủ thể, nghĩa vụ và thời hạn. Cảnh báo về ngữ cảnh đi cùng kết luận và kết quả chấm.
3. Kiểm tra Scorer nối theo `change_id`. Sửa cách diễn đạt hoặc lỗi chính tả đã kiểm chứng được chấm `WORDING_ONLY / LOW`. Khi quy tắc chưa xác định được thay đổi hoặc chưa đủ căn cứ chấm mức tác động, trả `significance=null`, `is_critical=null` và ghi lý do rà soát.
4. Chạy các cặp DOCX tổng hợp qua `POST /api/compare` của shared demo, kiểm tra schema và xuất bằng chứng đi kèm từng thay đổi. Các ca dùng quy tắc cục bộ.

| Ca | Kết quả | Báo cáo |
| --- | --- | --- |
| Có đổi nghĩa | Giữ ba khía cạnh chủ thể, nghĩa vụ và thời hạn. Mức tác động chờ rubric. | [JSON](../data/demo-results/semantic-scorer/meaning.json) |
| Đổi cách diễn đạt | `false`, `WORDING_ONLY / LOW`. | [JSON](../data/demo-results/semantic-scorer/wording.json) |
| Thiếu căn cứ kết luận | `null`, kèm lý do rà soát. | [JSON](../data/demo-results/semantic-scorer/insufficient_evidence.json) |
| Nhiều thay đổi | Mỗi điểm gắn đúng `change_id`, kiểm tra cả trường hợp có mức `LOW` và mức `null`. | [JSON](../data/demo-results/semantic-scorer/multiple_changes.json) |
| Sửa chính tả | `thởi hạn` → `thời hạn` trả `false`, `WORDING_ONLY / LOW`. | [JSON](../data/demo-results/semantic-scorer/spelling.json) |
| Đối chứng thêm phủ định | Sửa chính tả đồng thời thêm “không” trả `null` và yêu cầu rà soát. | [JSON](../data/demo-results/semantic-scorer/negation.json) |

**Kết quả kiểm thử.** Tại `78fdc0b`, bộ test trên nhánh bàn giao có 186 ca đạt và 2 ca bỏ qua. Sau bản sửa chính tả, chạy lại 27 test liên quan, tất cả đều đạt.

**Còn chờ.** Push nhánh và mở PR vào `main`. Đối chiếu ca nhiều thay đổi trực tiếp trên web cùng Tuấn Anh để xác nhận diễn giải, mức độ, bằng chứng và lý do rà soát xuất hiện đúng thay đổi. Các mẫu ngoài phạm vi, như bổ sung điều kiện nộp lệ phí, hiện trả `null`. Rubric phân mức cho thay đổi có nghĩa chờ nhóm thống nhất.

### Chạy lại phần tuần này

Chạy từ thư mục gốc với Python 3.12 và `requirements-demo.txt`.

```powershell
python -m unittest test.handoff_suite.test_semantic_scorer_delivery test.handoff_suite.test_ngocanh_week10 test.demo_suite.test_web_demo
python -m test.handoff_suite.test_semantic_scorer_delivery --export .codex-tmp/semantic-scorer
```
