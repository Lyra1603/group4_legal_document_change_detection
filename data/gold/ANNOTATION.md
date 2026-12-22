# Gán nhãn thay đổi trực tiếp cho tầng B và C

Mỗi người đọc độc lập 82 chỉ dẫn thuộc 11 ca dev trong `case_006` đến `case_016`. Đơn vị gán là **một amendment_id của gold**. Một chỉ dẫn có thể chứa nhiều thay đổi. Không gán theo số câu, số đoạn được truy xuất hoặc số kết quả LLM. Chỉ đánh giá đích V1 của ca đó.

## Quy trình cho người gán

1. Nhận mã riêng như `a1`, `a2`. Mỗi người làm trong thư mục riêng. Chưa xem kết quả của hệ thống hoặc người còn lại. Từ gốc repo, chạy `python data/gold/prepare_labels.py a1` để tạo 11 phiếu trống trong `runtime/eval/sheets/a1/`. Thay a1 bằng mã của bạn. Lệnh từ chối ghi đè.
2. Mở phiếu `case_006.json` cùng `data/gold/case_006/gold.json`. Tìm từng ID trong `directives`. Kiểm tra số hiệu V1 và S trong `sources`, vị trí trong `target_locator` và câu lệnh trong `instruction`. Đọc cả khoản chứa điểm bị sửa, phạm vi áp dụng và các ngoại lệ liên quan trong v1.docx và s.docx.
3. So `before_text` với `after_text`. Đối chiếu vbhn.docx để kiểm tra bản sau. Chỉ bỏ đúng chú thích đã đánh dấu trong `editorial_notes`. Khi `after_review.basis` là S, lấy phần từ start đến trước end của instruction.quote. Nếu nguồn mâu thuẫn, thiếu căn cứ hoặc sai đích, tạm dừng mục đó và báo người điều phối bằng ID, đoạn trích và vị trí. Không sửa gold hay đoán nhãn. Phiếu đang dở giữ ở runtime.
4. Chọn các nhóm được chứng minh bởi khác biệt, một mức quan trọng cho toàn chỉ dẫn và hai trích đoạn ngắn đủ hiểu thay đổi. Giữ nguyên số, đơn vị, dấu và từ phủ định. Dùng null cho before của ADD hoặc after của REPEAL. Viết rationale giải thích ai chịu tác động, thay đổi gì và vì sao chọn mức đó.
5. Sau khi hai người khóa phiếu độc lập, điều phối viên đặt từng phiếu vào `data/gold/case_XXX/labels/<annotator>.json`. Trường annotator trùng tên file không có đuôi. Mỗi phiếu phải có đủ các ID của ca, mỗi ID đúng một lần. Giữ bản gốc để đo đồng thuận.

## Chọn nhóm theo phần thực sự thay đổi

| Mã | Khi chọn | Ví dụ giả lập |
|---|---|---|
| SUBJECT_OBJECT | Đổi chủ thể chịu điều chỉnh hoặc đối tượng của quy định | Mở rộng từ cá nhân sang cả tổ chức |
| RIGHTS_DUTIES_ACTIONS | Đổi quyền, nghĩa vụ, điều cấm hoặc hành vi được phép | Có thể báo cáo thành bắt buộc báo cáo |
| CONDITIONS_EXCEPTIONS | Đổi điều kiện kích hoạt, điều kiện loại trừ hoặc ngoại lệ | Bổ sung trường hợp miễn nộp |
| TIME_QUANTITY | Đổi thời hạn, tần suất, số lượng, tiền, tỷ lệ hoặc ngưỡng | 30 ngày còn 15 ngày |
| PROCEDURE_AUTHORITY | Đổi thủ tục, nơi nộp, thẩm quyền, hồ sơ hoặc trình tự | Đổi cơ quan tiếp nhận |
| CONSEQUENCES_SANCTIONS | Đổi hậu quả khi vi phạm, chế tài hoặc trách nhiệm phát sinh | Thêm hậu quả đình chỉ |
| DEFINITIONS_REFERENCES | Đổi định nghĩa, cách hiểu hoặc quy định được dẫn chiếu | Đổi căn cứ từ khoản 1 sang khoản 2 |
| SCOPE_EFFECT_TRANSITION | Đổi phạm vi áp dụng, hiệu lực, quy định chuyển tiếp | Hồ sơ nộp trước ngày hiệu lực tiếp tục theo quy định cũ |

Nếu chỉ đổi 30 thành 15 ngày, chọn TIME_QUANTITY. Không thêm PROCEDURE_AUTHORITY chỉ vì câu có nhắc đến thủ tục. Nếu còn đổi cơ quan tiếp nhận, chọn cả hai. Ngày có hiệu lực thay đổi thuộc SCOPE_EFFECT_TRANSITION, thêm TIME_QUANTITY nếu chính mốc thời gian cũng đổi. Khi chỉ sửa câu chữ, xác định chủ đề được diễn đạt lại, ghi rõ không thấy thay đổi quyền hoặc nghĩa vụ và chọn LOW. Nếu chỉ có dấu câu và không xác định được nhóm, chuyển điều phối viên rà, không ép nhãn.

## Chấm mức quan trọng

Đây là quy ước nghiên cứu của nhóm. Không suy ra trọng yếu từ độ dài văn bản, tên loại văn bản hoặc số ký tự khác nhau.

| Mức | Căn cứ chọn |
|---|---|
| LOW | Chỉnh diễn đạt, trình bày hoặc làm rõ mà chưa thấy thay đổi cách áp dụng |
| MEDIUM | Cần điều chỉnh thao tác thực hiện, chưa có bằng chứng ảnh hưởng đáng kể đến quyền, nghĩa vụ hoặc kết quả |
| HIGH | Có thay đổi đáng kể về điều kiện hưởng quyền, nghĩa vụ, hạn thực hiện, thẩm quyền hoặc kết quả áp dụng. Nêu hệ quả cụ thể |
| CRITICAL | Hệ quả nghiêm trọng được nguồn chứng minh, chẳng hạn mất quyền hoặc phát sinh chế tài nghiêm trọng khi không đáp ứng điều kiện mới. Ghi rõ mối liên hệ |

Chọn mức cao nhất **có bằng chứng** trong chỉ dẫn. Mặc định HIGH và CRITICAL cho `critical=true`, hai mức còn lại cho false. Trong eval_config.json, annotation_critical_levels cố định quy ước khi gán và tính κ. critical_levels là ngưỡng đánh giá cho cả gold và hệ thống, có thể thay đổi khi phân tích độ nhạy mà không sửa phiếu. Không tự động gán HIGH chỉ vì một con số thay đổi.

## Ví dụ phiếu giả lập

```json
{
  "case_id": "case_901",
  "annotator": "a1",
  "taxonomy_version": "groups-v1",
  "items": [{
    "amendment_id": "case_901:1",
    "groups": ["TIME_QUANTITY", "PROCEDURE_AUTHORITY"],
    "significance": "HIGH",
    "critical": true,
    "rationale": "Người nộp chỉ còn một nửa thời gian chuẩn bị và phải chuyển hồ sơ sang cơ quan B để được tiếp nhận đúng hạn.",
    "evidence": {
      "before": "Nộp hồ sơ tại cơ quan A trong 30 ngày.",
      "after": "Nộp hồ sơ tại cơ quan B trong 15 ngày."
    }
  }]
}
```

## Phân xử và đánh giá

Người thứ ba đọc nguồn, đối chiếu hai phiếu, tạo `labels/adjudicated.json` với mã annotator riêng, ví dụ a3. Ghi đủ mọi ID, kể cả mục đồng thuận. Nếu khác tập nhóm hoặc mức độ giữa bất kỳ phiếu nào, thêm `adjudication_reason` ngay trong item, giải thích quyết định và dẫn vị trí. Không sửa phiếu hai người để tăng kappa. Báo cáo tính Cohen’s κ cho từng cặp trên tập nhóm chính xác, từng nhóm nhị phân và critical. κ không xác định khi mọi nhãn trùng một giá trị.

Lưu báo cáo cấp S đã xuất của mỗi ca thành `runtime/eval/reports/case_XXX.json`. Chọn đúng V1 và chạy cùng phiên bản linker với evaluator. Lệnh dưới đây đọc file offline, kiểm tra báo cáo, số hiệu đích, SHA-256 của S/V1 và các thao tác đối chiếu. Không dùng báo cáo cặp đơn lẻ thay báo cáo cấp S.

`export_reports.py` xuất các báo cáo này qua đúng API của demo: nộp S, chọn đích trùng số hiệu V1 đã review, nộp V1 của ca. Script không chấm điểm và không bỏ qua bước xác minh V1 của ứng dụng. Ca nào ứng dụng từ chối thì ghi FAILED kèm mã lỗi.

```powershell
git lfs pull --include="data/legal-dataset-study/data/lightrag/*"
$env:POCS_SEMANTIC_MODE = "live"   # cùng cấu hình model muốn báo cáo
python data/gold/export_reports.py --split dev --out runtime/eval/reports
```

- V1 không có dòng "Số:" ở đầu file chỉ xác minh được khi bản trong kho LFS trùng SHA-256. Thiếu LFS thì các ca này báo V1_IDENTITY_MISMATCH. Có LFS, 10/11 ca reviewed xuất được. case_016 (77/2001/NĐ-CP) không có trong kho nên vẫn bị ứng dụng từ chối.
- Mỗi đích có giới hạn 300 giây. Với model live, ca nhiều chỉ dẫn có thể hết giờ; đặt `$env:LEGAL_DEADLINE_SECONDS = "900"` trước khi chạy.
- Nếu nhà cung cấp model từ chối hoặc lỗi (hết hạn mức, sai khóa) ở bất kỳ mục nào, ca đó ghi INCOMPLETE, lưu thành `case_XXX.incomplete.json` và không được chấm. Hết giờ của từng mục vẫn được chấm như không có kết quả, số lượng nằm trong `model_errors`.
- Khi ca chạy lại bị FAILED hoặc INCOMPLETE, báo cáo cũ được đổi tên thành `case_XXX.previous.json` để không bị chấm nhầm. Tên model của từng ca nằm trong `export_summary.json`.
- Chế độ mặc định `local` không sinh semantic_diff hay significance. Script cảnh báo khi không ca nào có nhóm hoặc mức độ, vì khi đó B/C không có gì để chấm.

```powershell
python data/gold/evaluate.py --reviewed-preview --split dev --layers A,B,C --reports-dir runtime/eval/reports --report runtime/eval/abc/dev.json
```

- Ở chế độ preview, B/C chấm các ca đã đủ phiếu cuối và báo cáo. Nếu còn ca thiếu thì trạng thái là PARTIAL, kèm danh sách ca đã chấm; không báo cáo số này như điểm toàn tập. Chưa ca nào đủ, hoặc chế độ chính thức còn thiếu ca, thì báo NOT_READY. Xem annotation_status trong JSON để biết ca còn thiếu. Có thể chạy trước khi có báo cáo để kiểm tra nhãn và đồng thuận.
- B lấy hợp các field_group trong các aspects của mỗi chỉ dẫn. Accuracy yêu cầu trùng cả tập. Micro-F1 cộng TP, FP, FN theo nhãn. Macro-F1 lấy trung bình các nhóm xuất hiện trong gold hoặc dự đoán. Nhóm không xuất hiện ở cả hai phía có mẫu số bằng 0 và được loại khỏi trung bình.
- C lấy significance cao nhất có giá trị trong scoring. Không dùng proposed_significance. Khi chọn C, báo cáo có thêm mục `C_PROPOSED` chấm cùng cách nhưng tính cả proposed_significance của model. Mục này chỉ để chẩn đoán model, không phải điểm chính thức, vì đề xuất chưa được luật xác nhận. Recall lấy số mục trọng yếu đạt ngưỡng chia cho số mục trọng yếu gold.
- Bản có điều kiện chỉ tính MATCH theo A lỏng. Bản đầu cuối tính mọi ID gold, kể cả MISSED. Thiếu đầu ra trên mục đã khớp được tính như không dự đoán. Nhãn dự đoán dư trên đúng mục bị tính FP ở B. Các dự đoán không ghép được với gold được theo dõi tại A.
- Xem dev.json, items.csv và summary.md trong runtime/eval/abc. Báo cáo có khoảng 95% theo ca. Không dùng kết quả dev để công bố điểm test độc lập. Chưa có xác nhận chuyên gia thì chỉ dùng reviewed-preview.

## Đọc thêm trong summary.md

- HELD được tách hai loại. `ON_GOLD`: hệ thống thấy chỉ dẫn ở đúng khối S của một chỉ dẫn gold bị thiếu nhưng giữ lại, đây là recall bị mất. `NO_GOLD`: khối S không có chỉ dẫn gold nào, thường là chỉ dẫn cho văn bản khác, đây là từ chối đúng phạm vi. Cột `held_kind` trong items.csv ghi loại của từng mục.
- Bảng "Phân loại lỗi" đếm mã lỗi trên mục bị thiếu, mục khẳng định sai và mục khớp vị trí nhưng lệch nội dung, kèm số mục theo ca. Dùng bảng này để chọn việc sửa tiếp.
- Tầng C báo cả precision và số cảnh báo thừa. Recall một mình có thể đạt 100% nếu hệ thống gắn HIGH cho mọi mục, nên luôn đọc recall cùng precision.
