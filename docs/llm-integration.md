# Phân tích thay đổi bằng LLM trên UI 8002


## Cách tích hợp

Nộp S để xác định đích, chọn hoặc bổ sung V1 rồi chạy đối chiếu. Sau Parser, Linker, Text Diff và Context, backend gửi một mục của đúng đích tới LLM. Đầu vào chứa chỉ dẫn của S, nguyên văn trước và sau đã kiểm chứng, offset thay đổi và tối đa bốn đoạn ngữ cảnh có nguồn từ V1 hoặc tài liệu tham chiếu của đích. Với bổ sung và bãi bỏ, phía vắng mặt phải được Linker xác nhận. Với nội dung sau suy ra từ quy tắc thay cụm từ (`DERIVED`), luồng giữ Text Diff và yêu cầu review nguồn.

Điểm nối nội bộ chuẩn bị từ `AmendmentItem`, `TextDiffResult` và `EvidenceRef`. Ví dụ với `AMEND`, `before.quote` chứa “trong thời hạn 30 ngày”, `after.quote` chứa “trong thời hạn 15 ngày”, và `text_diff` giữ offset của phần đổi. Kết quả model đề xuất `{"kind":"CONTENT","points":[{"group":"TIME_QUANTITY","old":"30 ngày","new":"15 ngày","explanation":"Chủ thể có ít thời gian hơn để thực hiện nghĩa vụ trong đoạn.","context_indices":[]}]}`. Ứng dụng xác minh từng cụm khớp nguyên văn với phía tương ứng và ánh xạ từng điểm đến vùng Text Diff được bao phủ. Backend sinh ID và bằng chứng `document_id`/`source_refs` từ tài liệu đã đọc. Mỗi mục xuất qua `SemanticDiffResult`, `ScoringResult` và cảnh báo theo `amendment_id` trong `target.report` hiện có. Đường dẫn API giữ nguyên, schema chỉ thêm trường tùy chọn.

Các chiều phân tích gồm chủ thể/đối tượng, quyền/nghĩa vụ/hành vi, điều kiện/ngoại lệ, thời hạn/số lượng, thủ tục/thẩm quyền, hậu quả/chế tài, định nghĩa/dẫn chiếu và phạm vi/chuyển tiếp. Mỗi điểm trả `explanation` (hệ quả cụ thể và giới hạn) và `context_indices` (chỉ số từ 0 trong `context_evidence`, hoặc `[]`). Backend nối các chỉ số về đúng `EvidenceRef` đã gửi, loại tham chiếu ngoài danh sách và kiểm tra trích dẫn số Điều/Khoản/Điểm theo nguồn của điểm. Kiểm tra nguồn không xác nhận suy luận pháp lý, nên giải thích luôn hiển thị là đề xuất cần review.

`SemanticDiffResult.coverage` là trường tùy chọn, giữ tương thích với báo cáo cũ. Text Diff vẫn giữ nguyên văn bản và offset. Các vùng thay đổi dài được chia thành phần tối đa 280 ký tự mỗi phía, ưu tiên ranh giới khoảng trắng hoặc dòng. `regions` ghi mã phần ổn định (`r1.1`...), chỉ số Text Diff gốc và offset tuyệt đối. Model chọn `region_ids`, backend tự lấy nguyên văn từ S/V1 đã xác minh; các phần của một thay thế dài cùng thuộc chỉ dẫn gốc, không suy ra căn chỉnh pháp lý riêng. Từng nhận định được kiểm tra độc lập, `rejected_points` ghi lỗi an toàn của nhận định bị loại. `text_diff_indices` ghi các vùng gốc được phủ đủ bởi hợp các phần đã chọn; `unexplained_indices` giữ vùng chưa phủ đủ. UI hiển thị cả phần đã liên kết bằng chứng và phần còn cần review. Báo cáo cũ không có `regions` vẫn được đọc theo hợp đồng cũ. `WORDING` chỉ được chấp nhận nếu phủ hết vùng và toàn bộ mục tương đương theo danh sách phép sửa đã xác minh (sửa chính tả cụ thể và hai cách ghi hạn chót đã hỗ trợ). Mọi khác biệt khác, kể cả chủ thể, quyền/nghĩa vụ, phủ định, điều kiện, ngoại lệ, toán tử kết hợp và số lượng, đều giữ mức tác động chưa xác định. Lỗi model giữ Text Diff, nguồn và kết luận quy tắc nếu có. `DERIVED` có cảnh báo riêng `LLM_DERIVED_UNSUPPORTED`.


## Cấu hình và chạy

```powershell
Copy-Item deploy/lightrag/semantic-llm.env.example deploy/lightrag/.env.semantic-llm
python -m backend.shared_demo --host 127.0.0.1 --port 8002 --provider-env-file deploy/lightrag/.env.semantic-llm
```

- `local` chạy quy tắc hiện có và là mặc định khi chưa cấu hình.
- `mock` chạy mô phỏng có nhãn trên UI, cho phép thử luồng nộp S và xem báo cáo mà không cần API key.
- `live` dùng `POCS_SEMANTIC_PROVIDER=groq` hoặc `openai` với model hỗ trợ JSON mode. Đặt model và khóa trong `.env.semantic-llm` được Git bỏ qua hoặc trong môi trường tiến trình máy chủ. Cấu hình LightRAG và cấu hình phân tích ý nghĩa độc lập. Dữ liệu trích theo đích được gửi tới provider đã chọn ở chế độ `live`.

Sau khi Text Diff và Context được chuẩn bị cho cả đích, backend chọn các mục có thay đổi và bằng chứng hợp lệ theo thứ tự ưu tiên. Mặc định `POCS_SEMANTIC_MAX_CALLS=100` (1–200), `POCS_SEMANTIC_WORKERS=3` (1–8), `POCS_SEMANTIC_TIMEOUT_SECONDS=60` (1–60), `POCS_SEMANTIC_MAX_RETRIES=6` (0–30), `POCS_SEMANTIC_INPUT_BYTES=16000` (2.500–16.000) và `POCS_SEMANTIC_OUTPUT_TOKENS=1200` (200–1.200). Số lượt gọi thực tế phụ thuộc số mục đủ điều kiện; mục thiếu nguồn hoặc không có vùng đổi không chiếm lượt gọi. Thời gian lô dựa trên số nhóm chạy đồng thời và timeout từng lượt, giới hạn bởi deadline chung `LEGAL_DEADLINE_SECONDS` (mặc định 300 giây, đặt trong môi trường tiến trình). Các báo cáo giữ nguyên schema. UI có thể đọc tiến độ qua endpoint riêng theo mã lượt chạy ngẫu nhiên, không chứa văn bản hay khóa. Lượt chính được xử lý trước; nếu còn ngân sách, ưu tiên phục hồi các nhóm chưa có nhận định hợp lệ, sau đó bổ sung các vùng chưa được giải thích của nhóm đã có kết quả một phần. Tổng lượt HTTP trực tiếp không vượt `MAX_CALLS` (mỗi lượt trực tiếp chỉ gửi một request). Cảnh báo theo mục ghi thời gian, kích thước input và mã nguyên nhân an toàn như `ENVELOPE_SCHEMA`, `INVALID_JSON`, `POINT_SCHEMA`, `UNKNOWN_OR_DUPLICATE_REGION_ID`, `QUOTE_NOT_UNIQUE`, `REQUEST_DEADLINE`; khi thử lại ghi cả hai kết quả. Kết quả và cảnh báo gắn theo ID thao tác, giữ thứ tự báo cáo. Lỗi từng mục giữ Text Diff; các mục còn lại tiếp tục chạy. UI báo số mục đã xử lý, độ bao phủ đầy đủ/một phần và số mục chưa có giải thích được xác minh. Trong lúc chờ, thanh tiến độ hiển thị số mục đã xử lý, số có kết quả và số mục đủ điều kiện. Thống kê cuối lượt dựa trên báo cáo. Payload, key và body lỗi provider không xuất hiện trong log hoặc báo cáo.

```powershell
python -m unittest test.context_suite.test_llm_semantic test.context_suite.test_s_analysis test.context_suite.test_shared_demo test.context_suite.test_context test.handoff_suite.test_semantic_scorer_delivery test.demo_suite.test_atomic_amendments -q
python -m playwright install ffmpeg
python -m test.ci.llm_web_demo --channel msedge --output runtime/lightrag/llm-web-smoke
```

Script quay Edge trên cổng 8002 bằng fixture DOCX giả định và ghi checksum dữ liệu cùng báo cáo JSON. Có thể truyền `--provider-env-file deploy/lightrag/.env.semantic-llm` để chạy cùng luồng qua provider thật khi đã chốt dữ liệu và cấu hình.

### Phân bổ ngân sách và mức tác động đề xuất

Mỗi thao tác đủ nguồn được ưu tiên một request trước khi chạy những phần tiếp theo của các thao tác dài. Khi provider cắt đầu ra, lượt phục hồi có thể chia các vùng còn thiếu thành nhóm nhỏ trong ngân sách đã cấu hình. Prompt quy định rõ độ dài và chỉ số nguồn; lỗi schema ghi cả tên trường và loại lỗi. Nội dung giải thích hợp lệ được giữ khi trường đề xuất mức tác động tùy chọn vượt giới hạn, và mức tác động vẫn cần rà soát. Validator cho phép dẫn chiếu tới vị trí Điều/Khoản/Điểm đã được Linker xác định, đồng thời tiếp tục từ chối viện dẫn ngoài nguồn và vị trí này.

Scorer tổng hợp mức cao nhất từ các khía cạnh có chủ thể, lý do, bằng chứng và mã đề xuất hợp lệ (`LIMITED_PROCEDURE` → MEDIUM, `SUBSTANTIAL_CHANGE` → HIGH, `CORE_REVERSAL` → CRITICAL). Báo cáo tách `proposed_significance` và `proposal_scope` khỏi `significance` đã chấm bằng rubric. Mức đề xuất cần người rà xác nhận; nếu thiếu vùng hoặc thiếu đề xuất của khía cạnh, phạm vi đề xuất là PARTIAL. Các mức chưa đủ căn cứ vẫn giữ null. Thống kê `proposed_levels` đếm theo vị trí, tách với thống kê rubric.
