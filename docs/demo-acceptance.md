# Runbook nghiệm thu demo PoCS

Đây là **kịch bản và tiêu chí dự kiến**, không phải kết quả. Chỉ ghi PASS sau khi làm trên bản sẽ trình bày; ghi commit, ngày giờ và chế độ cho từng lượt.

## Chuẩn bị

1. Chạy launcher từ repo theo [README](../README.md), mở http://127.0.0.1:8002 và kiểm tra `/health`, `/api/demo/config`. Ghi commit (`git rev-parse HEAD`), trạng thái working tree (`git status --short`), thời gian, tên file và SHA-256 (`Get-FileHash -Algorithm SHA256 <file>`). Giữ nguyên bản build và file đầu vào đã tập.
2. Tập offline trước. Chỉ nếu được phép gửi văn bản công khai tới provider, cấu hình Docker/image và file env máy chủ theo [hướng dẫn shared demo](shared-web-demo.md); dùng `./scripts/start-shared-demo.ps1 -CheckProviders -ProviderEnvFile deploy/lightrag/.env.groq-jina` để kiểm tra riêng, sau đó chạy launcher với `-ProviderEnvFile deploy/lightrag/.env.groq-jina`. Probe thành công không chứng minh index hoặc retrieval thành công.
3. Tập từ trình duyệt sạch và lưu báo cáo/ảnh trước buổi trình bày. Nếu vượt thời gian hoặc provider lỗi/quota, chuyển sang bản offline hoặc artifact đã lưu, nói rõ lần chạy và chế độ. Chuẩn bị 8000 riêng nếu shared web không lên; không gọi bản dự phòng là demo LightRAG.

## Ba ca, mỗi ca có một điều cần chứng minh

| Ca | Thao tác | PASS quan sát được | FAIL nếu |
| --- | --- | --- | --- |
| A. Tìm được V1 đã ghim | Nạp S `data/raw/case_02/08_2020_TT-NHNN.docx`, bấm tìm văn bản gốc và chạy đối chiếu. | Đích là 22/2019/TT-NHNN, giao diện dùng đúng V1 ghim; mở một mục Text Diff và lần ngược chỉ dẫn S, before V1, after S. | Phải âm thầm thay V1; số hiệu không khớp; hoặc không chỉ ra được căn cứ của mục thay đổi. |
| B. Nhiều đích, thiếu nguồn | Nạp S `data/raw/case_10/08_2014_TT-BTP.docx`; xem 05/2011/TT-BTP và 22/2010/TT-BTP. Đọc thông tin rồi xác nhận ứng viên 05/2011; không nạp V1 cho đích 22/2010 trong ca này. | Hai đích được phân biệt; kết quả dùng được của đích đã có V1 không bị mất; đích thiếu V1 và chỉ dẫn/phụ lục chưa đủ căn cứ còn hiện, tổng thể là PARTIAL. | Hệ thống báo hoàn tất cả hai, che lỗi/thiếu phụ lục, hoặc làm mất kết quả dùng được của đích còn lại. |
| C. Sai V1, có đường sửa | Dùng lại S của ca A. Từ luồng có sẵn V1, chọn nhầm file `data/raw/case_10/05_2011_TT-BTP.docx`, sau đó thay bằng `data/raw/case_02/22_2019_TT-NHNN_v1.docx`. | File sai số hiệu không được dùng như V1 hợp lệ; UI/API nêu vấn đề; chọn lại đúng file thì có thể đối chiếu. | File sai đi qua như đúng, hoặc không có cách sửa và thử lại. |

Giới thiệu ngắn: “S là văn bản sửa đổi, V1 là bản gốc cần có căn cứ. Máy giúp tìm ứng viên và đối chiếu; người dùng xác nhận phiên bản hoặc nguồn chưa đủ.” Demo A trọn luồng, B để cho thấy hành vi khi thiếu dữ liệu, C để cho thấy cách phục hồi. Khi mở graph, chỉ ra cạnh và đoạn nguồn tương ứng; tài liệu được trích dẫn hoặc đoạn truy xuất có liên quan **không tự động** là tác động gián tiếp.

## Cổng nghiệm thu riêng cho dữ liệu/provider thật

- [ ] Hồ sơ biết chính xác đang dùng bộ metadata, corpus ghim/thử nghiệm hay index toàn văn; ghi dataset/revision, manifest hoặc snapshot/binding nếu có. Không suy từ số node thành số DOCX.
- [ ] Index báo READY, truy vấn trả về đoạn nguyên văn đúng tài liệu cùng ID/vị trí hoặc source ref; mở nguồn để đối chiếu. Graph nếu trình bày phải có node/cạnh truy ngược được tới nguồn.
- [ ] Nếu tuyên bố luồng S có LightRAG thật, báo cáo của **chính lượt** đó cho thấy Context đã chạy, phạm vi tìm kiếm và bằng chứng còn truy được. READY của corpus không chứng minh báo cáo S xong; READY của một ca không bảo đảm cơ sở dữ liệu đầy đủ.
- [ ] Nếu provider lỗi/timeout, giữ kết quả Text Diff có căn cứ, nêu lỗi thật và tình trạng PARTIAL; nếu chưa thử thì ghi NOT RUN. Không gọi mock, offline, screenshot lịch sử hoặc fixture là provider thật.
- [ ] Semantic không có căn cứ phải được đánh dấu để rà soát, không suy điểm chắc chắn từ thay đổi chữ. Đoạn trích được xác thực không đồng nghĩa kết luận ngữ nghĩa chính xác. Không tuyên bố đã đạt mục tiêu F1/recall trong kế hoạch nếu chưa có tập gán nhãn và kết quả đo.

## Lưu bằng chứng

- Lưu ngoài mã nguồn (ví dụ thư mục runtime của lượt hoặc thư mục nội bộ). Mỗi ca ghi mã ca, kết quả mong đợi/thực tế, PASS/FAIL/NOT RUN, chế độ offline/mock/live, mã lỗi, thời gian và commit. Chụp màn hình đầu vào/đích, báo cáo, đoạn nguồn; với B/C chụp cả trạng thái thiếu hoặc sai V1.
- Tại bước **Kết luận**, tải cả báo cáo **HTML** để mở offline và bản **JSON** để kiểm tra dữ liệu đầy đủ. Với lượt PARTIAL, giữ nguyên nhãn và chỉ trình bày các đoạn nguồn thực sự kiểm được.
- Nếu UI có tải JSON, lưu file cùng mã ca. Nếu không, mở DevTools → Network → Fetch/XHR trước khi chạy và lưu **response JSON**, không lưu toàn bộ HAR: chọn request tìm đích, verify V1, báo cáo so sánh và context tương ứng. Với luồng nhiều đích, giữ response tổng hợp và từng đích có liên quan; phân biệt trạng thái tổng thể với trạng thái một phép so sánh. Dùng endpoint thực sự xuất hiện trong lượt; danh sách API tham khảo ở [hướng dẫn shared demo](shared-web-demo.md).
- Với live, lưu thêm kết quả index/query đã kiểm đúng nguồn và thông tin provider đã lọc. Không lưu/chia sẻ khóa, cookie, header xác thực, file env, đường dẫn cá nhân hoặc tài liệu không được phép. Không dùng dữ liệu lịch sử trong repo để thay thế acceptance của bản demo này.

## Rà nhanh trải nghiệm trước demo

Dùng bản sẽ trình bày và một người chưa quen giao diện. Ghi PASS/FAIL/NOT RUN kèm thao tác hoặc ảnh đã quan sát. Đây là checklist giao diện PoCS, không phải kết quả repo HCI hoặc nghiên cứu người dùng.

- [ ] Người thử nhìn được bước hiện tại, biết phải làm gì tiếp theo sau khi nạp S, thiếu V1 hoặc sai V1.
- [ ] Chỉ dùng bàn phím vẫn chọn/tải được nguồn và mở báo cáo; thứ tự Tab hợp lý, focus nhìn rõ; trạng thái không chỉ phân biệt bằng màu.
- [ ] Ở màn hình hẹp và mức zoom 200%, người thử vẫn đọc được trước/sau, mã nguồn và cảnh báo mà không bị cắt.
- [ ] Xuất HTML, mở offline và thử in PDF: mục lục dẫn đến đúng đích; đoạn nguồn/cảnh báo không bị khuất; phân biệt trực tiếp, quan hệ cần rà và chưa đủ căn cứ. Đối chiếu ít nhất một chỉ dẫn chưa xử lý và một đoạn nguồn với JSON.
- [ ] Người thử phân biệt được bằng chứng nguồn được trích với nhận định tác động, và biết báo cáo không khẳng định hiệu lực, phiên bản pháp lý hiện hành hay không có tác động.

Giới hạn: các ca mẫu DOCX, danh mục/graph và nguồn được chọn không đại diện toàn bộ pháp luật; PDF/OCR, hiệu lực ngoài kho, tác động ngoài chỉ dẫn nhận diện và độ chính xác pháp lý cần kiểm chứng riêng.

## Trình bày bàn giao hồ sơ rà soát

Dùng bản shared, offline, và một DOCX công khai. Không dùng file `data/demo-results/case_02.json` làm tệp nhập: đó là báo cáo **V1–S đơn lẻ**, không phải hồ sơ phân tích cấp S.

1. **Tạo và ghi chú:** làm ca B, mở hai đích. Nếu đã tự mở đoạn nguồn cho 05/2011/TT-BTP, ghi trạng thái **Đã đối chiếu nguồn** và ghi ngắn: “Đối chiếu đoạn nguồn đang hiển thị; chưa kiểm tra bản có hiệu lực và phụ lục liên kết.” Với 22/2010/TT-BTP chọn **Cần kiểm tra thêm**, ghi “Chưa có V1 trong lượt này; chưa thể đối chiếu.” Hai ghi chú không thay đổi trạng thái báo cáo PARTIAL.
2. **Xuất và mở lại:** tải **hồ sơ JSON** kèm ghi chú. Trong phiên trình duyệt mới, mở tệp từ mục hồ sơ đã lưu. So mã lượt, các đích, trạng thái kỹ thuật, hai ghi chú, một chỉ dẫn chưa xử lý và một mã đoạn nguồn với bản trước khi xuất. Kiểm tra cảnh báo rằng đây là bản lưu, không tiếp tục phiên xử lý trên máy chủ. Xuất lại và mở lại lần hai nếu muốn chứng minh đã lưu chỉnh sửa của người rà.
3. **Đối chứng:** thử tệp báo cáo từng cặp nói trên hoặc JSON sai định dạng; giao diện phải giải thích lý do không nhận, không trộn dữ liệu với hồ sơ đang xem. Tệp hồ sơ có giới hạn 10 MiB; một ghi chú mỗi đích, tối đa 2.000 ký tự. Chỉ nói những cổng kiểm tra đã chạy thật.
4. **Khi trình bày:** cho thầy xem sự khác nhau giữa “có đoạn nguồn”, “người rà đã đọc đoạn nguồn” và “chưa kiểm chứng phiên bản có hiệu lực”. Cả hai trạng thái đầu không phải phê duyệt pháp lý. Bản HTML là bản đọc/in, không dùng để nhập lại; giữ JSON nếu muốn mở lại cùng ghi chú.

**Lưu trữ và riêng tư.** Nhập hồ sơ xử lý trong trình duyệt; không cần gọi provider hoặc gửi lại DOCX cho máy chủ để đọc bản lưu. Không coi ghi chú chưa xuất là đã lưu bền vững; tải hồ sơ JSON trước khi đóng/tải lại trang. Tệp lưu không mã hóa và có thể chứa tên tệp, đoạn nguồn, lý do, mã định danh và ghi chú. Mở/chia sẻ như tài liệu nội bộ, chỉ gửi bản đã kiểm nội dung cho người được phép. Bản lưu không chứa bản DOCX gốc và không phải bản sao phiên backend; ghi chú có thể sửa, không phải dấu kiểm chứng có chữ ký. Nạp DOCX để **tạo** lượt là luồng riêng, có thể gửi đoạn nguồn tới provider nếu quản trị bật chế độ live.


### Toàn vẹn tệp, bản nháp và hết hạn

- Xuất hồ sơ mới dạng v2, có mã SHA-256 của báo cáo và ghi chú. Mở lại để kiểm mã; nếu nội dung không khớp thì dùng bản xuất gốc. Mã này phát hiện thay đổi, **không xác thực tác giả, cơ quan phát hành hay hiệu lực**. Hồ sơ cũ vẫn đọc được và được đánh dấu chưa có mã.
- Thử đổi giữa hai lượt có ghi chú chưa tải và kiểm tra cả hai còn trong mục khôi phục. Khi chạm giới hạn, tải một bản đã giữ hoặc hồ sơ đang rà trước khi đổi tiếp. Không bật lưu tự động tài liệu vào bộ nhớ lưu trữ của trình duyệt.
- Khi server báo lượt hết hạn, vẫn có thể tải báo cáo đang xem. Bấm **Tạo lượt mới từ tệp S** để chỉ tìm lại đích; kiểm tra V1 rồi chủ động đối chiếu lại. Không nhập báo cáo cũ như một phiên có quyền cập nhật trên server.
- Chạy trên loopback. Bản này không phải một cổng upload công khai. Nếu PDF là bản quét hoặc mã hóa, hiển thị hướng dẫn dùng bản có lớp chữ/DOCX đáng tin; không khẳng định đã OCR hay đã xác minh trích dẫn theo trang PDF gốc.

### Kiểm tra PDF có lớp chữ (tùy chọn)

Cài vào môi trường PoCS riêng bằng `python -m pip install -r requirements-pdf.txt`. Không cần cài bộ này nếu chỉ quay DOCX. Chạy `python -m unittest test.demo_suite.test_pdf_preflight` để kiểm tra giới hạn tải và thông báo lỗi.

Kiểm chứng cục bộ qua API với cặp PDF thật `data/raw/case_06`: trả PARTIAL, có 8 mục Text Diff và cảnh báo `PDF_SOURCE_MAPPING_UNVERIFIED`. Ca `case_04` bị chặn ở bước kiểm tra lớp chữ. Đây là kiểm tra dữ liệu cụ thể, không chứng minh xử lý được mọi PDF; ưu tiên DOCX cho video.
## Rubric các tình huống khó

| Tình huống có nguồn trong repo | PASS cần nhìn thấy | Không kết luận quá mức |
| --- | --- | --- |
| Thiếu/ứng viên chưa xác nhận V1: `data/raw/case_10/08_2014_TT-BTP.docx` (ca B). | 05/2011 và 22/2010 là hai đích, có lý do chọn/bổ sung theo từng đích; không biến “ứng viên” thành “bản pháp lý đúng” và không làm mất phần đã đối chiếu khi đích khác còn thiếu. | Nếu audit nạp thủ công cả hai V1, đó là lượt khác với demo cố ý để thiếu. Bản 05/2011 dẫn xuất từ VBPL vẫn thiếu phụ lục liên kết. Nếu muốn chứng minh **nhiều ứng viên cùng một đích**, phải thấy danh sách/CSV của lượt đó, không lấy “hai văn bản đích” thay cho “hai ứng viên V1”. |
| ADD thực tế: `data/raw/case_09/85_2011_NĐ-CP.docx` + `data/raw/case_09/100_2006_NĐ-CP.docx`, [AC-02](../data/acceptance/cases.json). | Tìm chỉ dẫn bổ sung Điều 19a sau Điều 19; before của Điều 19a không tồn tại, after là nội dung từ S; Điều 19 không bị thay bằng 19a. Lưu đoạn chỉ dẫn và Text Diff nếu pass. | Tiêu chí trong fixture là kỳ vọng ghi từ nguồn, không phải bằng chứng UI/app đã pass. Nếu không pass, cho xem nguồn và nói rõ lỗi. |
| Phiên bản chưa xác nhận: xem [audit S–V1](../data/acceptance/S_V1_AUDIT.md) và [provenance 05/2011](../data/acceptance/official-sources/26170-provenance.json). | Đọc được số hiệu nguồn, bản tệp/hash, cảnh báo phụ lục hoặc lịch sử; tách lý do nhận file khỏi xác nhận văn bản hợp nhất. | Hash chứng minh nhận diện tệp; không chứng minh đúng phiên bản pháp lý tại ngày hiệu lực của S. |

Kiểm thử có thể lặp lại: chạy `python -X utf8 -m data.acceptance.audit_s_v1 --output-dir runtime/s-v1-audit`. Đây là audit API nội bộ, không gọi provider thật, kiểm ba S và Text Diff khi cung cấp hai bản V1 cho 08/2014/TT-BTP. Mở `s-v1-catalog.json` và `s-v1-frontier.csv` để chỉ đúng nguồn hoặc cảnh báo; audit này không kiểm browser, ghi chú, in HTML hay ADD ở case_09.

Ghi nhận 17/12/2026 trên bản nâng cấp, chạy offline bằng TestClient: audit trả **3 ca, 20 dòng cần rà, 0 lỗi theo audit**. Kiểm tra API riêng với cặp AC-02 của case_09 trả `ADD` cho “Điều 19a (sau Điều 19)”, `before_text: null`, nội dung sau 1.204 ký tự và Text Diff có mặt. Đây là quan sát API, chưa phải PASS cho trình bày UI hoặc thẩm định pháp lý.
