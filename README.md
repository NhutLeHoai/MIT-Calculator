# MIT Calculator

Ứng dụng phân tích nhiệt độ các khoang theo thời gian từ file Excel.

## Chức năng

- Nhập file Excel (`.xlsx`, `.xlsm`) bằng cách kéo & thả vào cửa sổ hoặc dùng nút **Nhập dữ liệu** / **Chọn file Excel**.
- Vẽ biểu đồ nhiệt độ `C1`…`C11` theo thời gian, làm nổi bật các khoang đang xét.
- Di chuột trên biểu đồ để xem crosshair, thời điểm, nhiệt độ và giá trị các khoang.
- Kéo chuột chọn vùng để zoom cả trục thời gian và trục nhiệt độ; nháy đúp hoặc nhấn `Esc` để xem toàn bộ.
- Nhập **Hệ số** và **Số khoang yêu cầu**; tự động tính **Số phút đạt yêu cầu**, **Khối lượng** và bảng kết quả **theo từng ngày**.
- Trong bảng **Theo từng ngày**: kéo chuột để chọn (tô đen) nhiều dòng, nhấn `Ctrl+A` để chọn tất cả và `Ctrl+C` để sao chép **Số phút** và **Khối lượng**.
- Tự kiểm tra bản cập nhật mới trên GitHub Releases khi khởi động và hỏi người dùng trước khi tải, cài đặt bản mới.

## Hướng dẫn sử dụng

1. Tải và chạy `MIT Calculator.exe` trong mục **Releases** (hoặc chạy `python app.py` nếu dùng mã nguồn).
2. Nhập dữ liệu: kéo & thả file Excel vào cửa sổ, hoặc nhấn **Nhập dữ liệu** / **Chọn file Excel**. Khi mở lên chương trình chưa có dữ liệu.
3. Nhập **Hệ số** (ví dụ `2000`) và **Số khoang yêu cầu** (ví dụ `3`). Kết quả tổng và bảng theo từng ngày sẽ tự cập nhật. Có thể kéo chọn các dòng trong bảng rồi nhấn `Ctrl+C` để sao chép Số phút và Khối lượng.
4. Di chuột lên biểu đồ để xem giá trị; kéo chuột để zoom; nháy đúp, nhấn `Esc` hoặc nút **Xem toàn bộ** để trở về ban đầu.
5. Muốn đổi dữ liệu, chỉ cần nhập file Excel mới.
6. Khi có bản mới, chương trình sẽ hỏi bạn có muốn cập nhật không. Chọn **Cập nhật ngay** để tải và khởi động lại; chọn **Để sau** để tiếp tục dùng bản hiện tại. Có thể kiểm tra lại bằng nút **Kiểm tra cập nhật**.

File Excel cần có cột `Time` và các cột `C1`, `C2`, …
