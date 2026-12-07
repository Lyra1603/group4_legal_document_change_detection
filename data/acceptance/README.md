# Ca kiểm tra luồng phân tích theo văn bản sửa đổi

Bộ cases.json giữ văn bản nguồn, hash và kết quả mong đợi cho 10 tình huống.
Chạy từ gốc repo với môi trường requirements-demo.txt.

~~~powershell
python data/acceptance/validate_sources.py
python data/acceptance/run_local.py
~~~

Script run_local.py xuất phản hồi của ứng dụng hiện tại vào evidence.
Các script run_s_analysis_ui.py, run_effect_ui.py và run_empty_catalog_official_ui.py hỗ trợ kiểm tra trình duyệt.
Đối chiếu kết quả từng ca trước khi kết luận đạt nghiệm thu. Lịch sử phiên bản V1 và tác động gián tiếp cần rà soát riêng.
