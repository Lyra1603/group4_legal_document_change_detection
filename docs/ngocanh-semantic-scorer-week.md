# Bàn giao Semantic Diff và Scorer tuần 29/11/2026

Phần bàn giao chạy qua API so sánh của shared demo. [SRS](srs.md#35-module-semantic-diff--xác-định-thay-đổi-có-làm-đổi-nghĩa-hay-không) · [Decision](decision.md)

1. Rà SRS, schema và luồng shared demo từ Linker đến Text Diff, Context, Semantic Diff và Scorer.
2. Mở rộng quy tắc cho các mẫu có trích dẫn trước–sau và Text Diff hợp lệ. Một thay đổi có thể giữ đồng thời các khía cạnh chủ thể, nghĩa vụ và thời hạn. Cảnh báo về ngữ cảnh đi cùng kết luận và kết quả chấm.
3. Scorer nối kết quả theo `change_id`. Sửa cách diễn đạt hoặc lỗi chính tả đã kiểm chứng được chấm `WORDING_ONLY / LOW`. Ca chỉ đổi thời hạn, có trích dẫn khớp ở cả hai phía và đã xác nhận ngữ cảnh, giữ mức `TIME_QUANTITY / HIGH` theo quy tắc trên `main`. Khi chưa đủ căn cứ chấm mức tác động, Scorer trả `significance=null`, `is_critical=null` và ghi lý do rà soát.
4. Chạy các cặp DOCX tổng hợp qua `POST /api/compare` của shared demo, kiểm tra schema và xuất bằng chứng đi kèm từng thay đổi. Các ca dùng quy tắc cục bộ.

| Ca | Kết quả | Báo cáo |
| --- | --- | --- |
| Có đổi nghĩa | Giữ ba khía cạnh chủ thể, nghĩa vụ và thời hạn. Mức tác động chờ rubric. | [JSON](../data/demo-results/semantic-scorer/meaning.json) |
| Đổi cách diễn đạt | `false`, `WORDING_ONLY / LOW`. | [JSON](../data/demo-results/semantic-scorer/wording.json) |
| Thiếu căn cứ kết luận | `null`, kèm lý do rà soát. | [JSON](../data/demo-results/semantic-scorer/insufficient_evidence.json) |
| Nhiều thay đổi | Mỗi điểm gắn đúng `change_id`, kiểm tra cả trường hợp có mức `LOW` và mức `null`. | [JSON](../data/demo-results/semantic-scorer/multiple_changes.json) |
| Sửa chính tả | `thởi hạn` → `thời hạn` trả `false`, `WORDING_ONLY / LOW`. | [JSON](../data/demo-results/semantic-scorer/spelling.json) |
| Đối chứng thêm phủ định | Sửa chính tả đồng thời thêm “không” trả `null` và yêu cầu rà soát. | [JSON](../data/demo-results/semantic-scorer/negation.json) |

Test hồi quy kiểm tra ca đổi thời hạn từ 30 xuống 15 ngày. Ca được chấm `HIGH` sau khi xác nhận ngữ cảnh. Ca còn cảnh báo ngữ cảnh hoặc thiếu trích dẫn phía sau trả `null`.

### Chạy lại phần tuần này

Chạy từ thư mục gốc với Python 3.12 và `requirements-demo.txt`.

```powershell
python -m unittest test.handoff_suite.test_semantic_scorer_delivery test.handoff_suite.test_fixture_consistency test.demo_suite.test_web_demo
python -m test.handoff_suite.test_semantic_scorer_delivery --export .codex-tmp/semantic-scorer
```
