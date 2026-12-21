# Demo web dùng chung cho nhóm

## Chạy tích hợp từ gốc repo

Dùng môi trường đã cài requirements-demo.txt. Lệnh dưới đây dựng đồ thị vào thư mục riêng
theo snapshot, hoặc dùng lại kết quả khớp CSV và DOCX. Web đọc deploy/lightrag/.env.llm
nếu có. Cấu hình POCS_SEMANTIC_* và POCS_INDIRECT_* điều khiển hai lượt phân tích.
Có thể chọn file khác qua --provider-env-file.

~~~powershell
python -m backend.integrated_demo --port 8002
~~~

- Thêm `--check-only` để kiểm tra đồ thị mà không mở web, hoặc `--graph <đường-dẫn-json>` để dùng đồ thị đã dựng.
- Thêm `--build-knowledge` để trích thuộc tính toàn kho lần đầu và dùng lại trong cùng snapshot. Với dữ liệu đã xuất, dùng `--knowledge-results <thư-mục>`.
- Để truy xuất ứng viên B qua server, thiết lập workspace, endpoint và khóa theo [hướng dẫn nạp kho](corpus-ingest.md). Giữ server hoạt động và truyền `--manifest runtime/lightrag/pocs-corpus/manifest.json`. Thêm `--ingest` để chủ động nạp hoặc tiếp tục nạp kho qua provider. Khi snapshot đổi, tạo workspace và manifest riêng. Kiểm tra local đối chiếu file và workspace. Truy vấn thật mới kiểm tra kết nối cùng các lô trên server.
- Trên báo cáo của đích đã chọn, mở **Tìm văn bản liên quan** tại từng thao tác. Cạnh đồ thị, dẫn chiếu ngược, đường đi tầng hai cần rà và ứng viên truy xuất được trình bày riêng. Mỗi lượt xét tối đa năm ứng viên truy xuất. LLM gián tiếp chỉ đề xuất tác động khi có trích dẫn ở cả vùng thay đổi và B. Cần rà soát phạm vi và hiệu lực trước khi sử dụng kết quả.
- Lịch sử dựa trên các cạnh đọc được và ngày hiệu lực trong kho. Khi chọn thao tác, hệ thống có thể dựng thử chuỗi thay thế nguyên đơn vị cùng vị trí, có ngày rõ ràng và nguồn khớp. Nội dung này nằm trong phần rà soát. Phép đối chiếu trực tiếp vẫn dùng bản người dùng chọn. Các sửa cụm từ, bãi bỏ, thiếu ngày và xung đột cần kiểm tra riêng.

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

Đặt `GROQ_RPM`, `GROQ_TPM` theo [Limits của tổ chức](https://console.groq.com/settings/limits). `GROQ_RPD` và `GROQ_TPD` tùy chọn, giá trị 0 bỏ giới hạn ngày do ứng dụng tự đặt. Bộ chuyển tiếp chỉ gửi một request tại một thời điểm, dự trù token đầu ra, chừa phần dư và cập nhật từ token đã dùng và header của Groq. Header request là số liệu theo ngày. Với 429, bộ chuyển tiếp ưu tiên thời gian chờ do Groq trả, thử lại tối đa một lần trong thời hạn của lượt (dùng chung giới hạn thử lại với lỗi kết nối tạm thời và HTTP 502/503/504) và ghi riêng trường hợp hết quota ngày. Giới hạn nội bộ tính từ lúc mở tiến trình, còn hạn mức Groq dùng chung với các lượt gọi khác trong tổ chức. Xem [mô tả header của Groq](https://console.groq.com/docs/rate-limits#rate-limit-headers).

File `groq-requests.jsonl` trong thư mục runtime ghi mã phản hồi, token ước lượng/thực tế nếu có, thời gian chờ và số liệu hạn mức nhìn thấy được. File này không chứa prompt, body phản hồi hay khóa. Chế độ truy xuất mặc định là `naive`. Chế độ truy xuất dùng LLM tạo từ khóa cũng qua cùng bộ chuyển tiếp. Semantic/Scorer hiện dùng quy tắc cục bộ. Chỉ dùng văn bản công khai được phép gửi cho nhà cung cấp.

## Dựng đồ thị và khởi động demo

Tạo thư mục kết quả mới khi dựng lại. Thêm hai đường dẫn đồ thị sau khi các lệnh tạo dữ liệu đã xong.

~~~powershell
python -m backend.document_graph_cli --mode corpus --output-dir runtime/lightrag/demo-graph
python -m backend.civil_semantic_cli --verify-cases --output-dir runtime/lightrag/demo-semantic
python -m backend.shared_demo --provider-env-file deploy/lightrag/.env.groq-jina --host 127.0.0.1 --port 8002 --runtime-dir runtime/lightrag/demo-run --document-graph-file runtime/lightrag/demo-graph/document-graph.json --semantic-graph-cases runtime/lightrag/demo-semantic/cases.json
~~~

Có thể đặt `$env:LEGAL_DEADLINE_SECONDS='480'` trước khi khởi động để chạy ca nhiều đích có đủ thời gian chờ. Launcher PowerShell cũng giữ biến này. Mặc định là 300 giây mỗi đích. Kiểm tra model trong cấu hình local. Bản thử dùng openai/gpt-oss-20b **qua Groq**, cùng embedding Jina đã cấu hình. Giữ cấu hình loopback; bản demo chưa có tài khoản và phân quyền nhiều người.

Máy chủ mở `http://127.0.0.1:8002`. Mở trên chính máy chủ. Không bind ra LAN, không đưa qua proxy để công khai API và không mở cổng tường lửa cho bản demo. Chạy đúng **một process/worker**, không dùng reload hoặc nhiều worker vì lock, nguồn và kết quả demo được giữ trong process này. Chỉ tiến trình chủ cần Docker và provider credentials.

Web/API khởi động trước; LightRAG instance được tạo khi nạp kho hoặc chạy đối chiếu. Nếu image/Docker/provider thiếu, web vẫn mở và báo lỗi, không thay bằng mock. Cấu hình model chỉ được áp dụng lại sau khi khởi động lại lệnh trên.

## Thao tác và kết quả

1. Mở web, không có hộp nhập API key.
2. Bấm **Index metadata thật** một lần. Trạng thái đi từ IDLE → INDEXING → READY hoặc FAILED. Trang tự cập nhật, có thể dùng nút cập nhật thủ công. READY chỉ sau khi upstream xác nhận các bản ghi processed và graph hợp lệ.
3. Khi READY, nhập câu hỏi và bấm **Truy xuất thật**. Xem quote nguyên văn cùng document_id/source_refs, ID dataset/revision. Mở mục nguồn thực thể và liên hệ LightRAG để đọc nguồn.
4. Chọn S hoặc nạp S của mẫu Ngân hàng, rồi bấm **Tìm văn bản gốc**. Với các đích khác, chọn bản ứng viên hoặc bổ sung file V1 đúng số hiệu. Nếu đã có cả hai file, dùng **Tôi có sẵn V1**. Khi xong, báo cáo giữ nguyên và có phần **LightRAG của lượt đối chiếu**: trạng thái, context, bằng chứng và graph. Index chỉ gồm toàn bộ block được trích làm bằng chứng chỉ dẫn/đích và các block tham chiếu đã nộp. Có cảnh báo RETRIEVAL_SCOPE_LIMITED; đây chưa phải kho toàn văn hoặc chứng nhận đủ context.
5. Khi provider lỗi/thiếu cấu hình, Text Diff vẫn được giữ nếu xử lý nguồn thành công; báo cáo PARTIAL và mã lỗi cụ thể. Không tự chuyển lỗi retrieval thành “không thay đổi”. Semantic/Scorer vẫn giữ null/review khi thiếu căn cứ.

PDF phụ thuộc bộ chuyển đổi; DOCX là đường chạy đã kiểm thử. Bước tìm V1 đối chiếu số hiệu chính xác với các bản BASE có file và checksum hợp lệ trong danh mục. Tìm số hiệu không gọi Groq/Jina. Hệ thống chưa tìm ngoài kho, chưa suy ra lịch sử hiệu lực và chưa tự chọn bản mới nhất.

### Đo thời gian tìm văn bản gốc

Khi tự tải S, bấm **Tìm văn bản gốc** để xem danh sách ứng viên. Bấm **Dùng phiên bản này** khi muốn đối chiếu. Nếu dùng **Nạp file mẫu** với ca Ngân hàng đã kiểm chứng, demo vẫn tự đối chiếu sau khi tìm thấy V1 duy nhất khớp checksum.

Khi khởi động bằng `scripts/start-shared-demo.ps1` hoặc `python -m backend.shared_demo`, máy chủ chuẩn bị danh mục, chỉ mục theo số hiệu và lịch sử phiên bản ở luồng nền. Web có thể mở trong lúc chuẩn bị. Nếu tìm ngay lúc đó, yêu cầu đầu có thể phải đợi phần việc còn lại. Dòng `V1 lookup ready in … s` trong Terminal báo thời gian chuẩn bị, kể cả khi không gắn đồ thị. Thao tác này không gọi nhà cung cấp AI.

Ứng dụng lưu dấu nhận diện tệp và SHA-256 của các DOCX trong thư mục gốc của kho vào `runtime/v1-docx-digests.cache` để dùng lại khi bật máy chủ lần sau. Bộ nhớ đệm này không chứa nội dung văn bản hoặc tệp S do người dùng nộp. Khi chọn V1, máy chủ vẫn kiểm tra lại nội dung tệp trước khi trả về. Nếu muốn đo lại từ đầu, dừng máy chủ và đổi tên riêng tệp cache này. Giữ nguyên thư mục chứa các phiên phân tích đã lưu.

Để đo trên trình duyệt, tự chọn file S và bấm **Tìm văn bản gốc**. Số mili giây dưới tiêu đề **Văn bản đích tìm được từ S** ước tính thời gian từ khi gửi biểu mẫu đến sau một khung hình hiển thị kết quả. Giữ tab ở phía trước khi đo. So sánh cùng một DOCX, cùng cấu hình và cùng thời điểm sau khi bật máy chủ. Ghi riêng lần đầu, lần khởi động lại và các lần tìm lặp.

Trong Chrome, mở F12 → Network → chọn yêu cầu POST `/api/demo/analyses` → Timing. Xem các số đo Server Timing theo mili giây.

- `parse` đo bước lưu và đọc S, gồm cả chuyển đổi nếu dùng PDF.
- `catalog` đo bước lấy danh mục và tính mã kiểm tra. Mã được dùng lại khi danh sách ứng viên giữ nguyên.
- `lookup` đo bước tìm đích, xác định phạm vi và trích thông tin hiệu lực.
- `versions` đo bước kiểm tra kho và tra lịch sử sửa đổi từ đồ thị trực tiếp. Máy chủ vẫn kiểm tra trạng thái tệp mỗi lượt. Việc tải đồ thị ngữ nghĩa được tách khỏi bước tìm V1.
- `store` đo bước lập và lưu báo cáo.

Các số đo này không gồm thời gian truyền tệp từ trình duyệt, chờ xử lý trước khi vào hàm API hay hiển thị kết quả. Yêu cầu `/targets/…` sau khi chọn V1 là bước đối chiếu riêng.

## Vòng đời và đồng thời

- Một lock giới hạn một thao tác provider tại một thời điểm (index/query/đối chiếu). Lượt khác nhận DEMO_BUSY; không tự nạp trùng hoặc xếp hàng ẩn.
- Kho metadata dùng instance riêng, giữ tới khi tắt web. Sau lỗi index, không tự replay hoặc thay kho đang lỗi; quản trị kiểm tra cấu hình và khởi động lại web để có instance sạch.
- Mỗi đối chiếu dùng instance/ledger khác; cleanup chỉ tài nguyên được gắn nhãn sở hữu của chính lượt đó. Không dùng cleanup comparison để xóa kho metadata.
- Khi tắt bằng Ctrl+C, chờ thao tác đang chạy và cleanup đúng instance kho metadata. Dữ liệu runtime và khóa tạm bị Git bỏ qua. Nếu mất điện/kill process, quản trị kiểm tra các container mang nhãn `pocs.context.session`; không chạy purge toàn Docker.
- Giữ tối đa 10 context gần nhất trong bộ nhớ dùng chung của nhóm; restart xóa bộ nhớ đệm context. Đây là demo chung, chưa có tài khoản/phân quyền cá nhân, lịch sử bền vững hoặc hủy tác vụ.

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


## Snapshot chung giữa danh mục, DOCX, đồ thị và chỉ mục

Đồ thị dựng bằng `document_graph_cli --mode corpus` ghi thêm `corpus_binding` gồm hash CSV ứng viên, danh sách đường dẫn DOCX tương đối và hash từng file. Mọi DOCX trong thư mục đều thuộc snapshot, kể cả file chưa được chọn qua bản ghi success. Nhờ vậy thêm, xóa, đổi tên hoặc sửa file cũng làm đổi snapshot. ID này không phụ thuộc đường dẫn máy tính và không chứng nhận hiệu lực hay thứ tự sửa đổi pháp lý.

Khi lập chỉ mục bằng `backend.corpus_cli`, truyền `--catalog data/legal-dataset-study/data/ung_vien_dan_su.csv` và `--root data/legal-dataset-study/data/lightrag`. Manifest ghi cùng `corpus_binding`, bên cạnh `snapshot_id` sẵn có của lượt index. ID lượt index cũ vẫn dùng để nhận diện ledger, không thay bằng ID mới. Chỉ những DOCX được ánh xạ qua bản ghi success mới được index; snapshot chung vẫn theo dõi toàn bộ thư mục.

Khi resume, binding phải khớp. Nếu nguồn thay đổi giữa lúc index, manifest không được đánh dấu READY. Với manifest cũ thiếu binding hoặc nguồn đã đổi, quản trị dựng lại đồ thị và dùng manifest/workspace riêng cho snapshot đã duyệt; không tự xóa chỉ mục cũ hoặc tự gắn nhãn mới cho nó.

Kiểm tra offline, không gọi model:

```powershell
python -m backend.corpus_snapshot_cli --graph runtime/lightrag/demo-graph/document-graph.json
# Khi đã có manifest index thật, thêm --manifest <duong-dan-manifest.json>
```

`GRAPH_ONLY` nghĩa là CSV/DOCX/đồ thị khớp, chưa kiểm tra chỉ mục. `MATCHED` khi cả manifest READY có cùng binding và ánh xạ ID/hash đúng với các file success; đây chỉ là kiểm tra cục bộ, chưa phải kiểm tra sức khỏe dịch vụ hoặc chất lượng retrieval. `INDEX_NOT_READY` nghĩa là snapshot khớp nhưng manifest chưa READY. Lệnh trả mã lỗi khác 0 khi thiếu binding, nguồn lệch hoặc chỉ mục chưa sẵn sàng.

Demo có `GET /api/demo/integration` để xem trạng thái này. Khi gắn chỉ mục, có thể truyền `--indexed-corpus-catalog` nếu CSV không ở vị trí mặc định. API query kiểm tra binding, danh sách ID và hash trước khi gọi LightRAG; kiểm tra ledger/workspace và nguyên văn nguồn hiện có vẫn được giữ. API đồ thị kiểm tra lại danh sách file và thông tin thay đổi mỗi yêu cầu; máy chủ kiểm tra size/mtime/ctime/inode và thiết bị trước khi dùng lại mã băm đã lưu. File thay đổi được hash lại trước khi dùng đồ thị. Lượt kiểm tra đầu tiên có thể chậm hơn do đọc hash toàn kho. Kiểm tra offline/build/ingest luôn đọc hash mới, không dùng cache này. Cơ chế cache giả định filesystem cục bộ bình thường, không chống sửa file có chủ ý rồi giữ nguyên mọi thuộc tính stat. Đồ thị cũ thiếu binding chỉ được xem với trạng thái UNVERIFIED và không được dùng cho phân tích tác động gián tiếp. Các lượt đối chiếu dùng chỉ mục riêng theo nguồn nộp vào vẫn giữ phạm vi riêng, chưa tự trở thành chỉ mục toàn kho.

Kiểm thử bổ sung: `python -m unittest test.context_suite.test_corpus_snapshot -v`.


### Tập thử nhỏ có thể tái hiện

```powershell
python -m test.ci.snapshot_pilot --output-dir runtime/lightrag/snapshot-pilot
# Sau khi kiểm tra provider và khóa còn hiệu lực:
python -m test.ci.snapshot_pilot --output-dir runtime/lightrag/snapshot-pilot --provider-env-file <file-cau-hinh> --budget 1800
```

Bước chuẩn bị sao chép bốn DOCX thật (ID 26170, 56666, 159372, 147004), tạo CSV cùng snapshot, dựng cạnh sửa đổi 08/2014/TT-BTP → 05/2011/TT-BTP và kiểm chứng riêng cạnh ngữ nghĩa 99/2022/NĐ-CP → 21/2021/NĐ-CP. Đây là hai ca riêng; chưa có S thật trong tập này sửa 99/2022 để nghiệm thu chuỗi tác động gián tiếp. Những văn bản chỉ được dẫn chiếu mà không nằm trong bốn file vẫn hiện là thiếu toàn văn.

Lượt thật dùng container/workspace riêng và index toàn văn bốn file qua `run_corpus_ingest` (truyền `repo_root` để giải đúng đường dẫn CSV của tập mẫu). Sau READY, script kiểm tra binding và truy xuất ba câu hỏi bằng LightRAG chế độ naive: ID, hash, vị trí và nguyên văn phải được adapter kiểm chứng; từng câu hỏi còn phải tìm thấy văn bản kỳ vọng. Sau đó script sửa một bản sao DOCX, yêu cầu query phải bị từ chối vì lệch snapshot, rồi khôi phục file. Kết quả và bằng chứng nằm trong `pilot-summary.json` và `index/*.json`, không có API key. Container thử được dừng và gỡ sau lượt chạy; READY trong artifact là kết quả lịch sử, không có nghĩa dịch vụ còn chạy. Sau lượt index lỗi, dùng thư mục output mới cho lần chạy mới.

`MATCHED_VERIFIED` của tập mẫu không chứng minh chất lượng ngữ nghĩa toàn kho hoặc tác động gián tiếp. Các test dùng HTTP double được ghi riêng, không tính là lượt LightRAG thật.

## Truy xuất trực tiếp từ nút và báo cáo đúng đích

Xem [demo kho được ghim theo snapshot](pinned-corpus-demo.md) để chuẩn bị từ checkout mới, chạy bằng provider hiện có hoặc tắt retrieval. Nguồn xác minh theo ID/hash/nguyên văn không đồng nghĩa đã xác nhận độ liên quan.
