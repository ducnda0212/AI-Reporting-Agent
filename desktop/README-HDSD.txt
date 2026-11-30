PMO REPORTING (AI-Reporting-Agent) - HƯỚNG DẪN SỬ DỤNG NHANH
=============================================================

1. GIẢI NÉN TRƯỚC KHI CHẠY
   - Bấm chuột phải vào file .zip > "Extract All..." (Giải nén tất cả), chọn một thư mục cố định
     (ví dụ: D:\PMO-Reporting\).
   - KHÔNG chạy app trực tiếp bên trong file .zip: app sẽ không lưu được dữ liệu.
   - Mở app bằng file AI-Reporting-Agent.exe trong thư mục vừa giải nén.

2. LẦN ĐẦU MỞ APP
   - Nếu Windows hiện cảnh báo "Windows protected your PC" (SmartScreen):
     bấm "More info" (Thông tin thêm) > "Run anyway" (Vẫn chạy).
   - Nếu app báo thiếu Microsoft Edge WebView2 Runtime (thường gặp trên Windows 10 bản cũ):
     tải và cài tại https://developer.microsoft.com/microsoft-edge/webview2/ rồi mở lại app.
   - Mỗi thư mục app chỉ mở được MỘT cửa sổ. Bấm mở lần nữa sẽ đưa cửa sổ đang chạy lên trước.

3. BẬT AI THẬT (mặc định app chạy chế độ thử AI_MODE=mock, không gọi AI)
   - Mở file ".env" nằm cạnh AI-Reporting-Agent.exe bằng Notepad
     (chuột phải > Open with > Notepad).
   - Dùng OpenAI:
       AI_MODE=vllm
       AI_PROVIDER=openai
       OPENAI_API_KEY=<khoá của bạn>
   - Dùng V-LLM nội bộ:
       AI_MODE=vllm
       AI_PROVIDER=vllm
       VLLM_BASE_URL=<địa chỉ máy chủ, kết thúc bằng /v1>
       (kèm VLLM_API_KEY, hoặc bộ VLLM_AUTH_URL + VLLM_CLIENT_ID + VLLM_CLIENT_SECRET)
   - Lưu file (Ctrl+S), đóng app rồi mở lại để áp dụng.
   - KHÔNG gửi file .env hoặc khoá API cho người khác.

4. DỮ LIỆU VÀ CẬP NHẬT PHIÊN BẢN MỚI
   - Dữ liệu (lịch sử báo cáo, file đã nhập, mẫu báo cáo) được lưu trong thư mục storage\
     cạnh file .exe; cấu hình lưu trong file .env.
   - Khi chép đè bản cập nhật mới: GIỮ LẠI thư mục storage\ và file .env cũ
     (không xoá, không ghi đè), chỉ thay AI-Reporting-Agent.exe và thư mục _internal\.

5. CỠ GIAO DIỆN VÀ COPY CHỮ
   - Màn hình nhỏ (laptop 13-14 inch): app tự thu nhỏ giao diện khi mở (khoảng 75-100%).
   - Tự chỉnh thêm: Ctrl + "+" phóng to, Ctrl + "-" thu nhỏ, Ctrl + 0 về mặc định (hoặc Ctrl + lăn chuột).
   - Muốn cố định một mức: thêm dòng PMO_ZOOM=0.85 (ví dụ) vào file .env rồi mở lại app.
   - Bôi đen chữ ở bất kỳ đâu (câu trả lời của Trợ lý, ô bảng...) rồi Ctrl + C để copy.

6. KHI GẶP LỖI
   - Nhật ký lỗi nằm tại storage\logs\app.log. Gửi file này cho bộ phận hỗ trợ
     (kiểm tra và xoá khoá API nếu có trước khi gửi).
