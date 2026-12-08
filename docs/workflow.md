# WORKFLOW — Quy trình làm việc, Git và kiểm thử chéo

**Đối chiếu triển khai ngày 07/12/2026.** Main `41a670e` đã có demo S nhiều đích, các mẫu ADD/REPEAL và ngữ cảnh LightRAG theo từng đích. Xem [trạng thái hiện tại](common-baseline.md) và [hợp đồng demo cấp S](s-analysis-demo.md). Các phân công, quyết định và kết quả mang ngày/commit tháng 11 bên dưới được đọc theo mốc lịch sử. Nghiệm thu phiên bản pháp lý, LLM và tác động gián tiếp tiếp tục theo BRD/SRS.

**Dự án:** Legal Document Change Detection — POCS, Nhóm 4
**Phiên bản:** Bản đầu tiên
**Trạng thái:** Bản dự thảo để nhóm đọc và thống nhất áp dụng

## Cập nhật phạm vi ngày 20/11/2026

Architecture/BRD/SRS mới định hướng chỉ S trong kho dân sự. Nền code sau PR #7 vẫn là demo V1–S; chín fixture lịch sử chỉ kiểm lõi từng đích. Các ví dụ V1–S và mốc nhánh tháng 11 bên dưới đọc theo phạm vi đó, không coi là đầy đủ điểm nối hệ thống mới. Giữ quy trình bán song song, review bên giao/nhận và main qua PR; thay đổi contract cấp S phải kèm schema/validator/fixture và kế hoạch chuyển tiếp trước khi tích hợp code. Không tự thay bảng phân công hoặc lịch sử báo cáo trong đợt tài liệu.

## 1. Mục đích và phạm vi

Tài liệu quy định cách thành viên phối hợp từ lúc chốt lựa chọn đến khi code được kiểm tra và tích hợp. Quy trình chung: **chốt → code song song → tự kiểm tra → kiểm thử lẫn nhau → sửa lỗi → tích hợp**.

| Tài liệu | Vai trò |
| --- | --- |
| decision.md | Câu hỏi cần chốt, phương án, người tham gia và kết luận lựa chọn/hợp đồng |
| module.md | Phân công, nhiệm vụ, file chính và điểm nối của module sau khi quyết định liên quan được chốt |
| workflow.md | Cách nhận việc, code song song, dùng Git, kiểm thử chéo và đưa kết quả vào nhánh chung |

Quy tắc Git và các checklist dưới đây là đề xuất vận hành của bản đầu tiên, không khẳng định nhóm đã thông qua hoặc GitHub đã bật cấu hình bảo vệ. Quyết định và phân công mới nhất được nhóm xác nhận là căn cứ; khi tài liệu còn lệch nhau, cập nhật phần liên quan trước khi dựa vào đó để triển khai.

Theo phân công hiện có: Dũng phụ trách tích hợp/API và dữ liệu/docs; Thọ phụ trách xử lý tài liệu; Ngọc Anh phụ trách Text Diff; Dũng + Đức Anh + Ngọc Anh phụ trách Semantic Diff và Scorer; Tuấn Anh phụ trách UI và xử lý lỗi trả về; Dũng + Đức Anh phụ trách AI Adapter. Dũng + Đức Anh phụ trách gọi/tích hợp LightRAG; Đức Anh phụ trách context và điều phối kế hoạch đánh giá.

## 2. Quy trình làm việc

### 2.1. Nhận task và chốt trước khi code

Mỗi task có một người chịu trách nhiệm chính. Ghi task trong issue hoặc một nơi theo dõi chung mà nhóm thống nhất; không bắt buộc tạo thêm file tài liệu riêng.

Thông tin tối thiểu của task:

- Người làm chính và người review bên kết nối.
- Chức năng/file sẽ sửa, phạm vi được phép thay đổi.
- Đầu ra cần bàn giao và điều kiện được coi là xong.
- Quyết định/hợp đồng phụ thuộc; đang chờ ai hoặc điều gì nếu có.
- Nhánh nguồn để tạo branch và nhánh đích của PR.

Trước một task phụ thuộc, bên cung cấp và bên nhận thống nhất:

1. Input/output: tên trường, kiểu, ý nghĩa, ID, nguồn/offset và trường bắt buộc/tùy chọn.
2. Tên hàm hoặc giao diện gọi; giá trị null, danh sách rỗng, lỗi và cảnh báo.
3. Một bộ input/output mẫu cùng kết quả mong đợi đã được hai bên review.
4. Phiên bản hợp đồng hoặc commit làm căn cứ, để hai bên không code theo hai bản khác nhau.

Ghi lựa chọn trong decision.md; cập nhật module.md và schema liên quan khi đã chốt. Nếu mới có đề xuất, không tự coi đó là hợp đồng chung. Chỉ cần chốt các quyết định liên quan trực tiếp đến task để bắt đầu phần độc lập; không cần chờ toàn bộ dự án xong quyết định. Riêng chi tiết LK-13 được chốt sau các quyết định còn lại theo thứ tự đã thống nhất; phương án LightRAG HTTP vẫn giữ nguyên.

### 2.2. Code song song bằng dữ liệu mẫu

- Bên cung cấp hiện thực để trả đúng hợp đồng đã chốt.
- Bên nhận sử dụng fixture/mock cùng hợp đồng để code ngay, không đợi bên cung cấp hoàn thiện toàn module.
- JSON có thể dùng lưu mẫu; các module trong cùng backend bàn giao dict/list theo TypedDict của schema Đức Anh đã chốt; object nội bộ khác cần adapter tại điểm bàn giao. Không bắt mọi điểm nối ghi file hoặc gọi HTTP.
- Mock phải có nhãn rõ, nằm ở phần phát triển/kiểm thử phù hợp. Không dùng kết quả mock để tuyên bố đã tích hợp với module thật.
- Khi giao AI assistant làm task, cung cấp cùng phiên bản quyết định, đặc tả module và dữ liệu mẫu. Không để AI tự thêm trường/đổi contract để code chạy được.

Ví dụ: Thọ và Ngọc Anh chốt nội dung trước/sau cục bộ cùng ID và căn cứ mà Text Diff cần. Ngọc Anh code với fixture đó trong khi Thọ hoàn thiện đầu ra thật. Chỉ có cây Parser chưa đủ thay cho bước trích/liên kết chỉ dẫn V1–S; dữ liệu mẫu phải bao phủ đúng điểm nối được dùng.

### 2.3. Tự kiểm tra trước khi bàn giao

Người làm tự đọc diff và kiểm tra phần mình trước khi đề nghị bên khác review. Cần có lệnh chạy, dữ liệu mẫu, kết quả thực tế và giới hạn còn lại. Phần chưa hiện thực phải báo rõ; không trả thành công giả hoặc dùng mảng rỗng để che lỗi.

### 2.4. Kiểm thử chéo và tích hợp

Khi có output thật, hai owner chạy theo mục 4. Sau khi sửa lỗi và đạt điều kiện bàn giao, mở/hoàn thiện PR vào nhánh chung. Có thể mở draft PR sớm để cùng review nhưng chưa merge như phần đã hoàn thành.

Không đợi mọi module xong mới thử ghép: tích hợp từng điểm nối có dữ liệu thật và chạy lại phần bị ảnh hưởng. Dũng điều phối tích hợp/API, phối hợp các owner chạy kiểm tra toàn luồng.

### 2.5. Khi cần thay đổi hoặc bị chặn

| Tình huống | Cách xử lý |
| --- | --- |
| Đổi thuật toán nội bộ, không ảnh hưởng contract/dependency chung | Người phụ trách chủ động triển khai, tự kiểm tra và báo trong PR |
| Đổi trường, kiểu, ý nghĩa, nguồn/offset hoặc giao diện công khai | Báo bên cung cấp/nhận; thống nhất decision trước, rồi cập nhật schema, mẫu và code phụ thuộc |
| Đổi dependency/cấu hình ảnh hưởng môi trường chung | Phối hợp Dũng và người phụ trách kỹ thuật liên quan trước khi tích hợp |
| Chưa có output thật | Tiếp tục phần độc lập bằng fixture/mock; ghi đang chờ gì, chưa đánh dấu đã tích hợp |
| Hợp đồng chưa rõ | Đưa ví dụ cụ thể vào decision, không để hai bên tự chọn cách hiểu riêng |
| Cần sửa file thuộc người khác | Thống nhất phạm vi với owner hoặc mở PR để owner review; không tự sửa hợp đồng ngầm |

## 3. Giới hạn thay đổi và quy định Git

### 3.1. Phạm vi được tự sửa

- Giữ folder chính và file bắt buộc theo cấu trúc đã chốt; không tự xóa, đổi tên hoặc chuyển vị trí.
- Được sửa implementation và thêm file hỗ trợ trong phần việc mình, theo nhiệm vụ đã giao. Không tạo module/folder chính mới hoặc buộc module khác import helper nội bộ khi chưa thống nhất.
- Không tự đổi schema chung, kết quả của người khác hoặc nội dung quyết định đã chốt. Mọi thay đổi ảnh hưởng bên nhận cần phối hợp theo mục 2.5.
- Không ghi đè implementation bằng file khung. Khi lấy code từ branch khác, kiểm tra hợp đồng và dependency trước, không mặc định code đó đã tương thích.

### 3.2. Nhánh chung và việc tạo branch

Nhánh công việc của Dũng + Đức Anh: `ducanh_bachdung/integrate_LightRAG`, phục vụ tích hợp thử nghiệm/demo; không thay `main` làm nhánh tích hợp chung và không đổi tên nhánh hiện có.

Đợt chuẩn bị nền ngày 12/11 dùng tài liệu Dũng `6dbda8d` và code LightRAG `c192f43`; cách chạy và giới hạn ở [common-baseline.md](common-baseline.md). Chỉ sau commit/push, PR được review/merge vào main thì nhóm mới pull nền từ main. Điểm khởi chạy thống nhất là `backend.demo:app`, không yêu cầu `backend.main:app` đã gắn runner. Mọi báo cáo lịch sử giữ nhãn commit/môi trường; không coi mock hoặc fixture qua validator là dịch vụ thật đã chạy.

Nhóm thông báo nhánh tích hợp cho từng phiên. `main` là mốc cấu trúc và hợp đồng schema đã merge. Mỗi việc triển khai dùng nhánh riêng và đưa kết quả vào nhánh chung qua PR.

- Tạo branch từ nhánh tích hợp đã cập nhật, theo một task/phạm vi cụ thể.
- Không tự lập nhánh chung mới hoặc tạo branch không rõ mục đích. Thành viên được tạo branch công việc theo quy ước, không cần xin phép lại cho từng task đã nhận.
- Không tạo branch mới chỉ vì đổi máy hoặc bắt đầu buổi làm việc mới. Task đang làm tiếp tục dùng branch hiện có.
- Branch cũ chỉ đóng/đổi tên sau khi phối hợp người liên quan; không viết lại lịch sử cũ chỉ để đổi cách đặt tên.
- Không code trực tiếp trên nhánh chung, không push trực tiếp hoặc force push vào nhánh chung. Đưa thay đổi vào bằng PR.

### 3.3. Đặt tên branch

Mẫu: `ten_owner/module` — tên owner và module/chức năng viết thường, không dấu; phần module dùng tên thống nhất trong nhóm.

Ví dụ: `tho/document_processing`, `ngocanh/text_diff`, `tuananh/semantic_diff`, `dung/api`, `ducanh/ai_adapter`.

Không đưa loại thay đổi như feat, fix hoặc docs vào tên branch. Loại thay đổi được ghi trong commit theo mục 3.4.

Một branch không gom các task không liên quan. Không tự đổi cấu trúc chính dưới danh nghĩa refactor.

### 3.4. Commit

Mẫu: `type(scope): mô tả ngắn`, ví dụ `fix(text-diff): correct replacement offsets` hoặc `docs(decision): chot hop dong text diff`.

| Loại (type) | Khi dùng | Ví dụ commit |
| --- | --- | --- |
| feat | Thêm chức năng | feat(parser): preserve source spans |
| fix | Sửa lỗi | fix(text-diff): correct replacement offsets |
| docs | Sửa tài liệu | docs(decision): update module assignments |
| test | Bổ sung kiểm thử | test(semantic-diff): add input fixtures |
| refactor | Tổ chức lại code trong phạm vi đã thống nhất | refactor(ai-adapter): separate response parsing |

- Commit theo một thay đổi có mục đích rõ; thông điệp cho biết thay gì, không chỉ ghi “sửa”, “update”, “done”.
- Có thể commit công việc đang làm trên branch task nếu ghi rõ chưa hoàn thiện; không coi commit đã push là đã nghiệm thu/merge.
- Trước commit, kiểm tra branch, git status và phần staged. Chỉ stage các file thuộc task; không dùng git add . một cách máy móc.
- Không commit khóa/API token, .env chứa bí mật, môi trường ảo, cache hoặc file tạm. Dữ liệu mẫu đưa vào repo phải đúng phạm vi và nguồn được thống nhất.
- Không tự viết lại commit người khác hoặc force push branch dùng chung. Nếu cần xử lý lịch sử branch cá nhân đã có người phụ thuộc, trao đổi trước.

### 3.5. PR, review, merge và xung đột

PR ghi tối thiểu: task/phạm vi, file/chức năng đổi, contract/version sử dụng, dữ liệu và lệnh kiểm tra, kết quả, phần chưa xong và bên bị ảnh hưởng.

Khi rà PR, Dũng, Đức Anh hoặc reviewer được phân công ghi SHA thực sự đã kiểm tra và dẫn ca chạy hoặc kết quả liên quan. Khi owner đẩy commit sửa, reviewer xem phần diff kể từ SHA đã kiểm tra và chạy lại các ca bị ảnh hưởng trước khi xác nhận SHA mới.

- Người nhận đầu ra review cách module cung cấp dữ liệu; owner phần liên quan review thay đổi trong phạm vi của mình. Nếu cùng một người làm hai chức năng nối nhau, nhờ một thành viên khác review phần tích hợp; không tự gọi đó là kiểm thử chéo độc lập.
- Dũng phụ trách tích hợp và merge vào nhánh chung, hoặc chỉ định người thực hiện cụ thể. Người làm không tự merge trước khi reviewer cần thiết xác nhận.
- Chỉ merge khi các kiểm tra phù hợp đã đạt, không còn lỗi chặn và contract/schema/mẫu khớp nhau. Thay đổi cần nhiều PR phải ghi thứ tự tích hợp.
- Khi có conflict, phối hợp owner file liên quan; không chọn toàn bộ ours/theirs chỉ để hết lỗi. Sau giải quyết, đọc diff và chạy lại kiểm tra bị ảnh hưởng.
- Cấu hình bảo vệ nhánh/CI có thể thực thi các quy tắc sau khi được thiết lập. Khi chưa có, vẫn phải có bằng chứng review/test trong PR; không khẳng định cấu hình đã bật.

## 4. Kiểm thử lẫn nhau giữa hai module

### 4.1. Chia trách nhiệm

Với điểm nối A → B:

| Người | Việc phải làm |
| --- | --- |
| Owner A — bên cung cấp | Tự kiểm tra A; tạo output thật theo contract; kiểm tra B có đọc đúng ý nghĩa dữ liệu và giả định của A không |
| Owner B — bên nhận | Kiểm tra output A có đúng trường, giá trị, nguồn và đủ để B dùng; chạy B bằng cả fixture và output thật |
| Hai owner | Cùng thống nhất expected output, tái hiện lỗi, xác định bên sửa và xác nhận kiểm tra lại |
| Thành viên khác | Review phụ hoặc nghiệp vụ theo phạm vi; hỗ trợ xử lý bất đồng, không thay việc hai owner tự kiểm tra |

Dũng điều phối tích hợp; Đức Anh điều phối kế hoạch đánh giá. Thiết kế đánh giá, matching và phép đo theo [Kế hoạch kiểm thử và đánh giá](test_evaluation_plan.md).

Không triển khai Evaluator riêng. Các phép kiểm tra tự động và script đo nếu cần vẫn được viết trong test/; kiểm thử chéo không chỉ là nhìn kết quả rồi nhận xét miệng.

### 4.2. Những cặp cần kiểm tra

Dùng [bảng chín điểm nối](module.md#4-đầu-vàođầu-ra-và-các-điểm-nối) để xác định bên giao, bên nhận, input, output và fixture. Bên giao tự kiểm tra payload và nguồn. Bên nhận chạy với fixture rồi với đầu ra thật. Với điểm nối mà hai phía có cùng owner, mời một người khác review. Ghi điều kiện bỏ qua trong ca tương ứng khi bước thiếu đầu vào.

Các module và điểm nối nằm trên luồng runtime trong [Architecture](architecture.md#41-một-lượt-phân-tích). Nhóm phát triển bán song song bằng fixture đã thống nhất.

### 4.3. Trình tự kiểm thử một điểm nối

1. Xác nhận hai bên đang dùng cùng contract và bộ mẫu đã review.
2. Chạy A với input đã thống nhất; lưu output thật gắn với commit, không dùng output giả thay thế.
3. B kiểm tra cấu trúc lẫn ý nghĩa: ID, nội dung, nguồn, offset, null/rỗng, lỗi/cảnh báo liên quan.
4. Chạy B với output đó; A review cách B đọc và sử dụng các trường.
5. Đối chiếu với expected output độc lập; thêm ca lỗi vào kiểm tra tự động phù hợp nếu phát hiện lỗi cần ngăn tái diễn.
6. Hai bên ghi kết quả, phần phải sửa, kiểm tra lại sau sửa; chỉ xác nhận đạt khi output thật đã dùng được đúng hợp đồng.

Các ca tối thiểu tùy điểm nối: bình thường, không có kết quả hợp lệ, thiếu/chưa xác định dữ liệu, lỗi bước trước, lệch ID/nguồn/offset và giới hạn đầu vào liên quan. Không bắt mọi cặp chạy ca không liên quan.

Đáp án không chỉ sao chép từ output của A. Ví dụ số Điều/Khoản/Điểm phải đối chiếu mẫu nguồn; hai module cùng dùng sai một trường vẫn có thể chạy thông nhau nhưng không đúng nghiệp vụ.

### 4.4. Ghi nhận và xử lý lỗi

Owner từng module tự xử lý và báo lỗi thuộc phần mình; chuyển bằng chứng có nguồn cùng lỗi/cảnh báo và phạm vi bị ảnh hưởng cho module nhận đầu ra theo contract chung. Bên nhận kiểm tra dữ liệu, không bỏ cảnh báo hoặc biến thiếu căn cứ thành không có thay đổi. Pipeline tổng hợp trạng thái báo cáo, không thay owner xử lý lỗi nội bộ.

Mỗi lỗi nên có mẫu ngắn:

```text
Điểm nối:
Contract/version và commit hai bên:
Input tái hiện:
Output thực tế:
Kết quả mong đợi và căn cứ:
Bước/lệnh tái hiện:
Bên chịu trách nhiệm sửa:
Trạng thái và kết quả chạy lại:
Mức ảnh hưởng (chặn bàn giao của phần liên quan / có thể chuyển phiên):
Điểm nối khác bị ảnh hưởng (nếu có):
Reviewer, SHA bản sửa và bằng chứng xác nhận:
```

Phân biệt: A trả sai contract → A sửa; A đúng nhưng B dùng sai → B sửa; contract mâu thuẫn/thiếu quy tắc → hai bên thống nhất lại decision, rồi cập nhật mẫu và code. Nếu bất đồng chưa giải quyết, đưa ví dụ cho Dũng điều phối và mời người phù hợp review; không âm thầm sửa expected output để test đạt.

Ghi lỗi trên PR đang review nếu việc sửa thuộc phạm vi PR. Dùng issue nếu lỗi cần theo dõi qua nhiều PR hoặc nhiều phiên. Owner báo lại tại cùng chỗ với SHA mới, phần đã sửa và kết quả chạy lại. Reviewer xác nhận trên đúng bản sửa. Khi chuyển việc sang phiên sau, dẫn lại PR hoặc issue gốc.

## 5. Checklist xác nhận hoàn thành

### Trước khi bắt đầu task phụ thuộc

- [ ] Có người làm chính, bên review và phạm vi file/chức năng rõ ràng.
- [ ] Quyết định liên quan đã chốt hoặc phần chưa chốt được tách khỏi phạm vi đang code.
- [ ] Hai bên có cùng contract và input/output mẫu đã review.
- [ ] Nhánh nguồn/nhánh đích PR được xác định.

### Trước khi merge

- [ ] Người làm đã tự kiểm tra, đọc diff và ghi lệnh/kết quả.
- [ ] Output thật đã được bên nhận kiểm tra và chạy qua điểm nối liên quan.
- [ ] Cách sử dụng dữ liệu đã được bên cung cấp review.
- [ ] Lỗi đã sửa được kiểm tra lại; giới hạn còn lại được ghi rõ, không có lỗi chặn bị che đi.
- [ ] Contract, schema, fixture và tài liệu bị ảnh hưởng nhất quán.
- [ ] Reviewer cần thiết xác nhận; Dũng hoặc người được giao thực hiện tích hợp.

Phân biệt **đã code**, **đã tự kiểm tra**, **đã kiểm thử chéo**, **đã merge** và **đã chạy toàn luồng**. Chỉ báo trạng thái đã có bằng chứng; merge một điểm nối không tự xác nhận toàn bộ hệ thống đã hoàn thành.

## 6. Chốt kết quả theo phiên code

Dũng và Đức Anh dùng trình tự sau để tổng hợp tình trạng tích hợp. Các thành viên tiếp tục báo kết quả trong PR hoặc issue đang làm.

1. **Đầu phiên:** Đức Anh xác nhận phạm vi trên một SHA của nhánh chung. Dũng đối chiếu điểm nối, ca chung và đầu ra kỳ vọng.
2. **Trong phiên:** Dũng rà nghiệp vụ và điểm nối tích hợp. Đức Anh rà schema và các phụ thuộc liên quan. Reviewer từng module xác nhận phần được giao theo mục 3.5. Ghi kết quả theo SHA và chuyển việc cần sửa cho owner theo mục 4.4.
3. **Sau khi owner cập nhật:** Reviewer kiểm tra bản sửa và cập nhật kết quả trên cùng PR hoặc issue. Ghi rõ ca nào đã chạy thật, ca nào còn dùng mock và phần nào chưa xác nhận.
4. **Cuối phiên:** Dũng đối chiếu các điểm nối đã tích hợp. Đức Anh tổng hợp SHA của nhánh chung, PR đã merge, ca đã chạy, lỗi còn mở và việc đã thống nhất cho phiên sau. Cập nhật [mốc kiểm chứng](common-baseline.md#mốc-cập-nhật-nền-chung) và [kế hoạch phiên](implementation-plan.md#việc-chuyển-sang-phiên-sau).

- Trước phiên, Đức Anh xác nhận phạm vi và người phụ trách. Mỗi task có owner, reviewer, điểm nối, fixture và điều kiện đạt. Các quy tắc dùng chung tra tại [Decision](decision.md).
- Cuối phiên, owner gửi commit, lệnh và kết quả chạy, ca lỗi tái hiện được, phần đang dùng mock, giới hạn và đề xuất thay đổi. Đức Anh điều phối tổng hợp. Dũng đối chiếu nghiệp vụ và các điểm nối Pipeline/API.
- Khi thay đổi hợp đồng, bên giao và bên nhận cùng review. Đức Anh điều phối thay đổi schema nếu cần. Dũng và các owner liên quan review quy tắc căn cứ, nhãn hoặc phạm vi nghiệp vụ. Quyết định đã xác nhận ghi vào `decision.md`, yêu cầu bị ảnh hưởng cập nhật tại SRS, và fixture được cập nhật cùng hai phía.
- Owner có thể chọn thuật toán nội bộ theo phạm vi được giao và báo thay đổi môi trường. Thay đổi phạm vi, mốc hoặc ownership được xác nhận với những người liên quan. Bản kế hoạch cập nhật đầu ra và phụ thuộc của phiên sau theo kết quả chạy.
