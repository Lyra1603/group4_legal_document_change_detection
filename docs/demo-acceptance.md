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
