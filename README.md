# MIT Calculator

## Quy tắc tính toán

- Với `n` khoang yêu cầu, chỉ xét `n` khoang cuối. Ví dụ `n = 3` thì xét `C9`, `C10`, `C11`.
- Mỗi dòng dữ liệu là 1 phút. Một phút được tính là đạt khi **tất cả** các khoang đang xét đều `>= 60°C`.
- Không có dữ liệu thì không tính. Khoảng trống thời gian không được nội suy hay tự điền.
- **Số phút đạt yêu cầu** = số phút (số dòng dữ liệu) đạt điều kiện.
- **Khối lượng** = `Hệ số × Số phút đạt yêu cầu / 60`.
- Kết quả theo từng ngày được tính theo đúng quy tắc trên cho từng ngày có dữ liệu; tổng các ngày bằng kết quả tổng.

Ví dụ: `Hệ số = 2000`, `Số khoang yêu cầu = 3`, số phút đạt yêu cầu là `4.137` thì:

`Khối lượng = 2000 × 4.137 / 60 = 137.900`
