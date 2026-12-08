# Demo web dùng chung cho nhóm

## Phạm vi hiện tại

Một máy chủ chạy web/API. Thành viên mở cùng URL; không cần clone repo, Docker hoặc nhập khóa LightRAG hoặc khóa API nhà cung cấp để dùng demo. Backend tự sinh khóa server riêng và không trả khóa cho trình duyệt. LightRAG chỉ được publish trên loopback của máy chủ, không mở Web UI quản trị trực tiếp ra LAN.

Mục [Đồ thị quan hệ văn bản pháp luật](document-relation-graph.md) nằm trước form nộp S. Đồ thị dùng dữ liệu đã dựng và chạy được khi chưa cấu hình LightRAG.

Các chức năng của web chung:
- Nộp văn bản sửa đổi S để tìm từng văn bản gốc theo số hiệu trong chỉ dẫn. Hệ thống tự dùng V1 cho đúng cặp mẫu `case_02` đã kiểm chứng. Với các bản trong danh mục nguồn chưa xác minh phiên bản, người dùng chọn ứng viên. Nếu thiếu V1, web yêu cầu bổ sung theo từng đích. Các tài liệu tham chiếu là tùy chọn.
- Từng đích có V1 được đối chiếu qua Reader/Parser → Adapter/Linker → Text Diff song song chuẩn bị chỉ mục → truy xuất Context → Semantic/Scorer quy tắc → báo cáo. Đích thiếu nguồn vẫn hiện chỉ dẫn và lý do. Trường hợp chưa đủ căn cứ phân tách một chỉ dẫn có nhiều số hiệu được giữ để kiểm tra.
- Index/query và xem graph LightRAG thực tế trên hai bản ghi metadata Bộ luật Dân sự 2005/2015, ID `18128`, `95942`, dataset `th1nhng0/vietnamese-legal-documents`, revision `8977887f17be2defae4c5171d55562e1cde7d695`. Đây là metadata có sẵn trong main, không phải toàn văn/đáp án và chưa được xác minh tình trạng hiệu lực hiện tại. Quan hệ graph do model trích xuất chưa phải căn cứ pháp lý.

ComparisonReport vẫn là báo cáo từng cặp V1–S. Luồng chỉ nộp S trên demo dùng chung trả thêm báo cáo tổng hợp từ các điểm gọi riêng. Xem [luồng và hợp đồng demo cấp S](s-analysis-demo.md).

## Chuẩn bị một lần trên máy chủ

Xem [README triển khai LightRAG](../deploy/lightrag/README.md) để chọn chế độ chạy và chuẩn bị Docker.

Cài Python và Docker Desktop. Từ gốc repo:

```powershell
python -m pip install -r requirements-demo.txt
docker build -t pocs-lightrag:28ff1b05 https://github.com/HKUDS/LightRAG.git#28ff1b05f2ac3f3e6fa14dd2cd33656579bd0c9c
Copy-Item deploy/lightrag/context-provider.env.example deploy/lightrag/.env.groq-jina
```

Quản trị dùng [Groq Free](https://console.groq.com/keys) cho trích xuất thực thể, quan hệ và từ khóa. Dùng [Jina Embeddings](https://jina.ai/api-dashboard/key-manager) cho các vector tìm kiếm. Điền `GROQ_API_KEY` và `JINA_API_KEY` vào `.env.groq-jina` trên máy chủ. Git bỏ qua file này. Thành viên sử dụng qua web.

Mẫu cấu hình chọn openai/gpt-oss-20b qua Groq và jina-embeddings-v4 (2048 chiều). Kiểm tra đúng model, hạn mức và số dư thử nghiệm trong bảng điều khiển của hai dịch vụ. Có thể chọn lại Gemini hoặc OpenAI bằng cấu hình rõ ràng. Chỉ mục được dựng mới cho mỗi instance và dùng cùng một model embedding khi nạp và truy vấn.

Kiểm tra kết nối bằng hai yêu cầu nhỏ với dữ liệu giả định trước khi chạy web:

```powershell
python -m backend.shared_demo --provider-env-file deploy/lightrag/.env.groq-jina --check-providers
```

Cả Groq và Jina cần trả về OK. Lệnh kiểm tra nội dung JSON từ Groq và độ dài vector Jina. Lệnh chỉ in trạng thái, mã HTTP và số chiều nếu đạt.

Với Groq–Jina, demo đặt giới hạn 12 đoạn mỗi lần gửi lập chỉ mục và 2.500 ký tự nguồn mỗi đoạn. Khi cần nhiều lô, bộ đối chiếu ưu tiên block của từng chỉ dẫn, giữ định danh và vị trí nguồn. Nếu hết ngân sách, báo cáo giữ Text Diff và bằng chứng từ các lô đã xác minh.

Mỗi instance LightRAG của demo Groq–Jina dùng bộ chuyển tiếp chỉ lắng nghe trên loopback của máy chủ. Docker Desktop gọi qua `host.docker.internal`. Bộ chuyển tiếp cấp một mã tạm riêng cho mỗi instance và chỉ gửi yêu cầu chat tới Groq với đúng model đã cấu hình. Jina nhận yêu cầu embedding trực tiếp từ LightRAG. Với Docker native khác Docker Desktop, cần kiểm chứng khả năng kết nối loopback trước khi dùng cấu hình này. Lệnh `--check-providers` kiểm tra riêng, nên chạy trước các lượt demo.

Đặt `GROQ_RPM`, `GROQ_TPM` theo [Limits của tổ chức](https://console.groq.com/settings/limits). `GROQ_RPD` và `GROQ_TPD` tùy chọn, giá trị 0 bỏ giới hạn ngày do ứng dụng tự đặt. Bộ chuyển tiếp chỉ gửi một request tại một thời điểm, dự trù token đầu ra, chừa phần dư và cập nhật từ token đã dùng và header của Groq. Header request là số liệu theo ngày. Với 429, bộ chuyển tiếp ưu tiên thời gian chờ do Groq trả, thử lại tối đa một lần trong thời hạn của lượt và ghi riêng trường hợp hết quota ngày. Giới hạn nội bộ tính từ lúc mở tiến trình, còn hạn mức Groq dùng chung với các lượt gọi khác trong tổ chức. Xem [mô tả header của Groq](https://console.groq.com/docs/rate-limits#rate-limit-headers).

File `groq-requests.jsonl` trong thư mục runtime ghi mã phản hồi, token ước lượng/thực tế nếu có, thời gian chờ và số liệu hạn mức nhìn thấy được. File này không chứa prompt, body phản hồi hay khóa. Chế độ truy xuất mặc định là `naive`. Chế độ truy xuất dùng LLM tạo từ khóa cũng qua cùng bộ chuyển tiếp. Semantic/Scorer hiện dùng quy tắc cục bộ. Chỉ dùng văn bản công khai được phép gửi cho nhà cung cấp.

## Dựng đồ thị và khởi động demo

Tạo thư mục kết quả mới khi dựng lại. Thêm hai đường dẫn đồ thị sau khi các lệnh tạo dữ liệu đã xong.

~~~powershell
python -m backend.document_graph_cli --mode corpus --output-dir runtime/lightrag/demo-graph
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/demo-semantic
python -m backend.shared_demo --provider-env-file deploy/lightrag/.env.groq-jina --host 127.0.0.1 --port 8002 --runtime-dir runtime/lightrag/demo-run --document-graph-file runtime/lightrag/demo-graph/document-graph.json --semantic-graph-cases runtime/lightrag/demo-semantic/cases.json
~~~

Có thể đặt `$env:LEGAL_DEADLINE_SECONDS='480'` trước khi khởi động để chạy ca nhiều đích có đủ thời gian chờ. Mặc định là 300 giây mỗi đích. Kiểm tra model trong cấu hình local. Bản thử dùng openai/gpt-oss-20b **qua Groq**, cùng embedding Jina đã cấu hình. Dùng host 0.0.0.0 thay cho 127.0.0.1 khi quản trị chủ động mở truy cập LAN.

Máy chủ mở `http://127.0.0.1:8002`. Thành viên cùng LAN mở `http://<IP-máy-chủ>:8002`; nếu firewall chặn thì quản trị cho phép đúng cổng trên mạng của nhóm. Không tự public lên Internet. Chạy đúng **một process/worker**, không dùng reload hoặc nhiều worker vì lock, nguồn và kết quả demo được giữ trong process này. Chỉ tiến trình chủ cần Docker và provider credentials.

Web/API khởi động trước; LightRAG instance được tạo khi nạp kho hoặc chạy đối chiếu. Nếu image/Docker/provider thiếu, web vẫn mở và báo lỗi, không thay bằng mock. Cấu hình model chỉ được áp dụng lại sau khi khởi động lại lệnh trên.

## Thao tác và kết quả

1. Mở web, không có hộp nhập API key.
2. Bấm **Index metadata thật** một lần. Trạng thái đi từ IDLE → INDEXING → READY hoặc FAILED. Trang tự cập nhật, có thể dùng nút cập nhật thủ công. READY chỉ sau khi upstream xác nhận các bản ghi processed và graph hợp lệ.
3. Khi READY, nhập câu hỏi và bấm **Truy xuất thật**. Xem quote nguyên văn cùng document_id/source_refs, ID dataset/revision. Mở mục nguồn thực thể và liên hệ LightRAG để đọc nguồn.
4. Chọn S hoặc nạp S của mẫu Ngân hàng, rồi bấm **Tìm văn bản gốc**. Với các đích khác, chọn bản ứng viên hoặc bổ sung file V1 đúng số hiệu. Nếu đã có cả hai file, dùng **Tôi có sẵn V1**. Khi xong, báo cáo giữ nguyên và có phần **LightRAG của lượt đối chiếu**: trạng thái, context, bằng chứng và graph. Index chỉ gồm toàn bộ block được trích làm bằng chứng chỉ dẫn/đích và các block tham chiếu đã nộp. Có cảnh báo RETRIEVAL_SCOPE_LIMITED; đây chưa phải kho toàn văn hoặc chứng nhận đủ context.
5. Khi provider lỗi/thiếu cấu hình, Text Diff vẫn được giữ nếu xử lý nguồn thành công; báo cáo PARTIAL và mã lỗi cụ thể. Không tự chuyển lỗi retrieval thành “không thay đổi”. Semantic/Scorer vẫn giữ null/review khi thiếu căn cứ.

PDF phụ thuộc bộ chuyển đổi; DOCX là đường chạy đã kiểm thử. Bước tìm V1 đối chiếu số hiệu chính xác với các bản BASE có file và checksum hợp lệ trong danh mục. Tìm số hiệu không gọi Groq/Jina. Hệ thống chưa tìm ngoài kho, chưa suy ra lịch sử hiệu lực và chưa tự chọn bản mới nhất.

## Vòng đời và đồng thời

- Một lock giới hạn một thao tác provider tại một thời điểm (index/query/đối chiếu). Lượt khác nhận DEMO_BUSY; không tự nạp trùng hoặc xếp hàng ẩn.
- Kho metadata dùng instance riêng, giữ tới khi tắt web. Sau lỗi index, không tự replay hoặc thay kho đang lỗi; quản trị kiểm tra cấu hình và khởi động lại web để có instance sạch.
- Mỗi đối chiếu dùng instance/ledger khác; cleanup chỉ tài nguyên được gắn nhãn sở hữu của chính lượt đó. Không dùng cleanup comparison để xóa kho metadata.
- Khi tắt bằng Ctrl+C, chờ thao tác đang chạy và cleanup đúng instance kho metadata. Dữ liệu runtime và khóa tạm bị Git bỏ qua. Nếu mất điện/kill process, quản trị kiểm tra các container mang nhãn `pocs.context.session`; không chạy purge toàn Docker.
- Giữ tối đa 10 context gần nhất trong bộ nhớ dùng chung của nhóm; restart xóa cache. Đây là demo chung, chưa có tài khoản/phân quyền cá nhân, lịch sử bền vững hoặc hủy tác vụ.

## API phụ trợ (trình duyệt không gửi khóa upstream)

| Route | Vai trò |
| --- | --- |
| GET /health, GET /api/demo/config | Cấu hình công khai, tách configured khỏi ready |
| POST /api/demo/corpus/index | Nạp bộ metadata cố định, không nhận đường dẫn tùy ý |
| GET /api/demo/corpus | Trạng thái, nguồn và graph đã quan sát |
| POST /api/demo/corpus/query | Câu hỏi dài 1–8000 ký tự, chỉ query sau READY |
| GET /api/demo/contexts/{comparison_id} | Context/graph phụ trợ của lượt so sánh đã trả về |
| POST /api/demo/targets | Nhận S, trả nhóm đích, ứng viên và chỉ dẫn còn thiếu căn cứ |
| GET /api/demo/targets/candidates/{candidate_id} | Tải bản trong danh mục đã kiểm checksum |
| POST /api/demo/targets/verify-v1 | Kiểm tra số hiệu của V1 được chọn trước khi đối chiếu |
| POST /api/compare | Payload và ComparisonReport cho một V1–S hiện có, không đổi |

## Kiểm chứng và giới hạn nghiệm thu

`test/context_suite/test_shared_demo.py` kiểm tra HTTP/DOCX, key không vào browser, nguồn thật từ CSV, từ chối sai nguồn, retrieval rỗng, thiếu cấu hình, busy, cleanup comparison không xóa corpus và graph có mapping. Các ca này dùng HTTP double có nhãn, **không tính là LightRAG thật**.

```powershell
python -m unittest discover -s test/context_suite -v
python -m unittest discover -s test/demo_suite -v
```

Khi chạy LightRAG thật trên POCS, ghi lại commit, ca, trạng thái chỉ mục, bằng chứng trả về và kết quả dọn container.

Kiểm chứng Groq–Jina qua web bằng bộ metadata thật trên, sau đó chạy ca DOCX cặp V1–S. Chỉ ghi nhận nghiệm thu khi kho READY, truy vấn trả bằng chứng đúng nguồn và graph có node/cạnh thực tế. Với ca DOCX, kiểm tra cảnh báo, Text Diff và artifact Context chuyển vào Semantic. Ghi định danh nguồn và kết quả thực tế, tách khỏi kết quả kiểm thử mô phỏng.

### Kiểm thử luồng nộp S

- case_02 tự nạp bản V1 đã ghim theo checksum và chạy đối chiếu.
- case_10 nhận diện hai đích. 05/2011/TT-BTP có bản ứng viên cần xác nhận. 22/2010/TT-BTP yêu cầu bổ sung V1. Kết quả cho đích có nguồn được giữ khi đích kia còn thiếu.
- Với khoản dài, câu truy xuất dùng các đoạn sát vị trí thay đổi. Bước Semantic vẫn nhận Text Diff đầy đủ. Đồ thị ẩn nút/cạnh thiếu nguồn và ghi số lượng hoặc lý do trong phần kiểm tra nguồn.
