# Nền DOCX chung — trạng thái và bàn giao

## Trạng thái triển khai ngày 07/12/2026

Đối chiếu main `41a670e` sau PR #29, #30 và #31. Luồng demo dùng chung chạy bằng `backend.shared_demo:app`. Người dùng nộp S, nhận danh sách đích, chọn ứng viên hoặc bổ sung V1 cho từng đích và tải báo cáo cấp S. `/api/compare` tiếp tục trả ComparisonReport cho một cặp.

| Thành phần | Hiện có và phạm vi đã kiểm tra | Phần tiếp tục hoàn thiện |
| --- | --- | --- |
| Kho và nguồn | Kho main có 3.682 DOCX; CSV có 3.677 success và 416 failed. Có ID trong tên tệp, kiểm tra nguồn và báo cáo chất lượng. | Duyệt phạm vi dân sự, độ đầy đủ nguồn và lịch sử phiên bản; số liệu độ phủ thuộc tính trong báo cáo riêng dùng snapshot 3.694 tệp. |
| Nhận đích từ S | Tra số hiệu, metadata, ứng viên và kiểm tra V1 đã chọn hoặc upload. | Xác minh V1 ngay trước S theo chuỗi sửa đổi và hiệu lực. |
| Đối chiếu trực tiếp | Mẫu thay toàn điều, thêm/bãi bỏ, thao tác hỗn hợp và thay cụm từ có nguồn; Text Diff theo từng mục. | Các dạng ngoài mẫu, xung đột chỉ dẫn, thứ tự áp dụng và phiên bản trung gian. |
| Điều phối cấp S | analysis_id, snapshot danh mục, hash S/V1, kết quả và lỗi theo đích, chỉ dẫn chưa xử lý, JSON tổng hợp. | Validator đầy đủ theo SRS §1.8, lưu phiên bền và kiểm chứng lịch sử V1. |
| Ngữ cảnh LightRAG | API cấp S dùng dịch vụ của /api/compare; lưu và mở ngữ cảnh, đoạn nguồn theo từng đích. Có CLI nhập kho theo lô và dùng lại chỉ mục trên web. | Luồng so sánh giới hạn ở các khối bằng chứng được chọn và tài liệu tham chiếu nộp thêm. Truy xuất phục vụ tìm B cần tích hợp riêng. |
| Thuộc tính và đồ thị | Thuộc tính có span nguồn, hỗ trợ thêm thân không có Điều và phần kèm theo; quan hệ văn bản và pilot quan hệ ngữ nghĩa. | Tích hợp ranh giới phần kèm theo vào đối chiếu trực tiếp; mở rộng và đánh giá cạnh ngữ nghĩa. |
| Semantic/Scorer | Quy tắc cục bộ giữ bằng chứng và null/review khi thiếu căn cứ. | LLM và rubric dân sự được duyệt, bộ nhãn đánh giá độc lập. |
| Hiệu lực/chuyển tiếp | Trích và hiển thị một số mẫu có nguồn trong S. | Tính phạm vi áp dụng theo thời điểm, đối tượng và ngoại lệ. |
| Tác động gián tiếp | Có pilot/ca quan hệ riêng. Báo cáo cấp S ghi indirect_analysis=NOT_RUN và indirect_impacts=null. | Tìm B, kiểm chứng cơ chế tác động từ trước–sau, tổng hợp bằng chứng vào báo cáo cấp S. |

Báo cáo demo được giữ trong bộ nhớ tối đa tám lượt với thời gian không hoạt động 30 phút; ngữ cảnh được sao vào kết quả của từng đích. Ca web bật truy xuất ở PR #31 dùng LightRAG giả lập qua HTTP; ca tắt dùng cấu hình rỗng. Kiểm chứng provider thật của điểm nối cấp S còn cần thực hiện. Kết quả CI và các ca mẫu xác nhận phạm vi triển khai đã thử, còn yêu cầu nghiệm thu pháp lý và đánh giá toàn kho tiếp tục theo SRS.

Các mục nghiệp vụ mục tiêu của BRD/SRS tiếp tục áp dụng, gồm lựa chọn phiên bản có căn cứ, hai loại quan hệ độc lập, tác động gián tiếp và báo cáo một phần. Các ghi chú tháng 11 bên dưới giữ ý nghĩa lịch sử khi mô tả nền tại commit tương ứng. [Luồng API cấp S](s-analysis-demo.md) · [Nạp kho](corpus-ingest.md) · [Thuộc tính](attribute-coverage-review.md)

## Các mốc triển khai trước ngày 07/12/2026

## Hiện trạng ngày 20/11/2026 sau PR #7

Mốc main: `95e1d79f42e682fba361ecf36fc45321f52a2d9d`. Phần căn cứ và kết quả 12/11 phía dưới là lịch sử, không dùng làm trạng thái mới nhất. BRD/SRS kế thừa từ PR #9 (`e745237`) và Architecture mới mô tả hệ thống mục tiêu chỉ S trong kho dân sự, chưa phải demo đã có.

| Phần | Trạng thái ở mốc main này |
| --- | --- |
| Chạy demo | Giữ README: backend.demo:app, DOCX V1 + S + tham chiếu, route /api/compare; backend.main:app chưa gắn runner |
| Parser/Adapter | PR #6 đã merge, có test/unit/document_processing; các bộ PDF case_04–08 và manifest đã ở main, chưa xác nhận PDF xuyên luồng |
| Context bridge | PR #7 chuẩn bị index song song Text Diff, chờ cả hai rồi query có diff, kiểm tra ID/offset/nội dung và giữ lỗi/review |
| Dịch vụ | Demo client=None; HTTP mô phỏng chưa chứng minh LightRAG/model thật. Client dành server/storage riêng một comparison, chưa là kho dân sự bền vững |
| CI | Workflow Project checks có job Python tests, kiểm Parser/Adapter, schema, Context, demo và handoff; xem run gắn SHA, không suy cấu hình bảo vệ nhánh từ file workflow |
| Chưa có | Kho dân sự đã duyệt/phiên bản, trích yêu cầu độc lập V1, xác định đích, tác động gián tiếp, báo cáo/API/schema/validator cấp S |

Bằng chứng CI trước merge: [PR #7 run 43988347418](https://github.com/Lyra1603/group4_legal_document_change_detection/actions/runs/43988347418), commit `4178ec9`, các bước kiểm tra đều success. Đây là kiểm thử CI của lõi hiện có, không phải nghiệm thu nghiệp vụ chỉ S hoặc retrieval thật. Đợt đồng bộ này chỉ sửa tài liệu; kết quả kiểm tra mới được ghi trong PR, không ghi đè báo cáo lịch sử.

## Căn cứ

Đồng bộ ngày 12/11/2026 trên `ducanh_bachdung/integrate_LightRAG`. Tài liệu lấy từ `bachdung/docs` tại **6dbda8da7a050e4d21f354c5e59765244e2f176a**; code đối chiếu tại **c192f43b785f9a38a64c8ca6e4166c0e40622528**, gồm sửa Linker `f0ed2d7`. Schema giữ nguyên so với main `f76610e`. Tài liệu này không xác nhận thay đổi đã commit/push hoặc merge.

Quyết định Đức Anh: lấy tài liệu Dũng làm nền, một bộ fixture tại 9 điểm nối; ca 30 → 15 ngày giữ mức tác động null và report PARTIAL; giữ thiết kế index song song Linker/Text Diff rồi query; giữ báo cáo lịch sử. ADD/REPEAL, nhiều đích, model và retrieval thật tiếp tục sau merge nền DOCX.

Phân công cập nhật ngày 13/11 theo commit Dũng `ad4c272`, đã được Đức Anh duyệt: Semantic Diff và Scorer do Dũng + Đức Anh + Ngọc Anh phụ trách; Tuấn Anh tập trung UI và xử lý/hiển thị lỗi, cảnh báo, trạng thái từ Pipeline/API. Chưa chốt người làm chính từng chức năng trong nhóm ba người; không tự phân công thêm trong đợt nhận tài liệu này.

## Cách chạy và luồng hiện tại

Theo [README gốc](../README.md#chạy-nền-docx-hiện-tại): cài `requirements-demo.txt`, chạy `python -m uvicorn backend.demo:app --host 127.0.0.1 --port 8000`, mở http://127.0.0.1:8000. Không cần model, API key, Node hoặc LightRAG Server cho luồng này. `backend.main:app` chưa gắn runner và trả 501 sau đầu vào hợp lệ; tên module main không phải tên nhánh Git.

Upload V1/S/tham chiếu → Pipeline đọc/Parser → Adapter kho nguồn/Clause → Linker hẹp → Text Diff song song Context không retrieval → Semantic quy tắc giới hạn → Scorer → validation → ComparisonReport → giao diện. Demo tính kết quả từ DOCX, không dùng đáp án fixture.

## Đối chiếu thiết kế và code

| Phần | Code thực tế | Việc sau merge và người phụ trách |
| --- | --- | --- |
| Reader/Parser/Adapter | DOCX thật; `BoundaryData` chứa documents/clauses/units, giữ nguyên text và source_ref | Thọ review PDF/mapping nguồn. Fixture Adapter → Linker chưa mô tả units; cần binding/adapter nội bộ, không đổi schema |
| Linker | Xác minh số hiệu hoặc tên header chính xác; sửa cụm từ duy nhất/đoạn QUOTED tại một đích; DERIVED không giả quote S | Thọ triển khai ADD/REPEAL bằng đơn vị chứa, nhiều đích, thao tác phụ thuộc. Chưa bao phủ mọi kiểu câu; không coi không nhận diện được là không có thay đổi |
| Text Diff | TextDiffResult, offset ký tự Python; kiểm thử dựng lại after_text | Ngọc Anh review ca mở rộng và hai chuỗi cùng đơn vị |
| Context/LightRAG | Chunk/registry/client HTTP; bridge chuẩn bị index song song Text Diff, chờ hai nhánh rồi query có TextDiffResult; kiểm thử mô phỏng; demo client=None | Đức Anh + Dũng phối hợp Ngọc Anh kiểm thử chéo; tích hợp chuẩn bị index song song cả Linker ở Pipeline và kiểm chứng dịch vụ thật sau chọn môi trường/model |
| Semantic/AI Adapter | Rule hẹp; demo chưa xác nhận context đầy đủ, kết luận chưa rõ giữ null/review; AI Adapter chưa có implementation | Dũng + Đức Anh + Ngọc Anh hoàn thiện Semantic; Dũng + Đức Anh gọi model/validate output; không ép context_complete để sinh nhãn |
| Scorer | Null khi chưa đủ căn cứ; có rule HIGH cho ca thời hạn hẹp khi ngữ nghĩa đã xác nhận, demo chưa đi vào nhánh này | Dũng + Đức Anh + Ngọc Anh review rubric trước khi bật nhánh chấm mức; fixture 30 → 15 không mặc định MEDIUM/HIGH |
| Pipeline/API | Demo runner validate amendment/source/report; Pipeline nền kiểm tra envelope; HTTP phân biệt FAILED nghiệp vụ và lỗi thực thi | Dũng tích hợp runner chính thức/validation chung; route còn ở main.py, api/compare.py là khung |
| Frontend | HTML/CSS/JavaScript chọn file, diff/quote/source_ref/cảnh báo; report FAILED vẫn hiện item | Tuấn Anh tiếp tục từ demo; React/TypeScript là hướng mục tiêu, chưa bắt buộc trước merge |

Đợt này không thay thứ tự code, schema hoặc validator. Các khoảng cách trên là backlog công khai, không phải tính năng đã nghiệm thu. Source label khi chưa xác minh không phải document_id: code giữ chuỗi gợi ý hoặc rỗng và applicability=UNRESOLVED; bên nhận kiểm tra applicability trước khi xử lý.

## Fixture, dữ liệu và bằng chứng

- [Bộ fixture duy nhất](../data/module_handoff_fixtures/README.md): 9 file deadline_reduction, 2 ca chặn query và 6 ca lỗi. Là JSON giả định; Semantic dự kiến có thể khác output demo, không phải gold pháp lý hoặc retrieval thật.
- Ca chung dùng document_id v1 khi đã xác minh; significance/is_critical=null, có review_reason và report PARTIAL. SUCCESS dành cho ca hoàn tất mọi bước bắt buộc riêng.
- Ba bộ DOCX `data/raw/case_01`–`case_03` được demo kiểm thử. Năm cặp PDF `case_04`–`case_08` còn ở nhánh Dũng `6dbda8d`, chưa nhập local trong đợt docs/fixture này. Các ca dự kiến trong kế hoạch không là dữ liệu đã chạy được.
- JSON/ảnh `data/demo-results` là bằng chứng lịch sử ngày 11/11, không tự cập nhật khi code đổi. [Báo cáo schema lịch sử](schema-verification-report.md), [web demo](local-web-demo.md), [thử nghiệm LightRAG](lightrag-integration-report.md) được giữ nguyên ý nghĩa bằng chứng theo mốc, không thay kết quả kiểm thử mới.

## Kiểm chứng

Từ repo root sau khi cài dependency demo:

```powershell
python -m pip check
python -m unittest discover -s test/schema_suite
python -m unittest discover -s test/context_suite
python -m unittest discover -s test/demo_suite
python -m unittest discover -s test/handoff_suite
```

Kiểm tra lại ngày 12/11 sau đồng bộ docs/fixture, Python 3.14.8 trên Windows, code c192f43 và thay đổi tài liệu/fixture local:

| Bộ | Kết quả |
| --- | --- |
| pip check | Không có dependency hỏng |
| Schema | 51 ca: 49 đạt, 2 expected failures đã biết |
| Context | 26 ca: 24 đạt, 2 dịch vụ thật bỏ qua |
| Demo DOCX/API | 30/30 đạt; ba bộ DOCX giữ số mục/có Text Diff lần lượt 2/1, 1/1, 13/13 |
| Fixture và hàm thật | 8/8 đạt: nhất quán nguồn/ID/offset/mapping, Text Diff đúng fixture, Scorer giữ null/review trên ca chung, classifier trả PARTIAL |
| Liên kết Markdown | Không có đích file tương đối bị thiếu trong README/docs/README fixture |

Tổng 115 ca: 111 đạt, 2 expected failures và 2 skipped; không gọi đó là 115 ca đều đạt. Expected failure là validator chưa ép change_id duy nhất toàn report và reconstruction toàn diff. Test fixture không xác nhận đã nối 9 module thật hoặc chất lượng pháp lý. Kiểm thử API dùng TestClient với DOCX thật/tự dựng, không phải lần chụp trình duyệt mới.

Đã kiểm tra lại bốn bộ trong bản sao tạm chỉ chứa file tracked và tài liệu/fixture/test mới sẽ bàn giao, không mang .git, .env hoặc file local ngoài phạm vi. Kết quả giữ nguyên 111 đạt/2 expected failures/2 skipped. Dùng lại venv hiện tại, không phải lần cài dependency mới trên máy khác; chưa xác nhận mọi phiên bản Python được README cho phép đều chạy được. Không thấy lỗi chặn trong phạm vi nền DOCX đã thống nhất, nhưng không dùng kết quả này để nghiệm thu toàn bộ thiết kế.

Chưa kiểm chứng LightRAG/model thật, PDF xuyên luồng, đánh giá có gold hoặc benchmark chất lượng. Trình duyệt có bằng chứng lịch sử; đợt này không tự nhận đã thử lại tải xuống/di động. Deadline cooperative, khóa so sánh theo process: chạy một worker cho nền local; chưa xác nhận phục vụ nhiều người dùng.

## Mốc cập nhật nền chung

Khi chốt phiên, ghi SHA của nhánh chung, PR đã vào, ca thực sự đã chạy, kết quả và giới hạn. Kết quả kiểm chứng cũ gắn với mốc ghi ở phần trên.

| SHA nền | PR | Phần đã cập nhật | Kiểm chứng tại mốc | Việc còn lại |
| --- | --- | --- | --- | --- |
| `eea523d` | [#5](https://github.com/Lyra1603/group4_legal_document_change_detection/pull/5) | `case_04`–`case_08` và `data/manifest.csv` đã có trên `main`. Đây là cập nhật sau mốc lịch sử ở mục trên. | Đã đối chiếu dữ liệu trong cây Git. | Kiểm chứng PDF xuyên luồng khi đến phạm vi tích hợp PDF. |

## Điều kiện đưa vào main làm nền

1. Commit/push tài liệu và fixture, mở PR để Dũng/owner review. Thay đổi local chưa tự đến máy các thành viên.
2. Giữ lệnh demo, input API và schema; kiểm thử hồi quy đạt. Người nhận chạy README trên máy mình trước khi báo bàn giao.
3. Thông báo main là nền DOCX giới hạn. Thành viên cập nhật nhánh task từ main sau khi PR merge, bảo toàn code đang làm của họ; không reset nhánh cá nhân.

Kế hoạch ba phiên cũ còn dùng để tham khảo lõi V1–S; các điểm nối chỉ S và tác động gián tiếp cần kế hoạch bổ sung được nhóm xác nhận. Không cần làm lại module đã có hoặc nhập nhánh cũ để thay implementation bằng khung.
