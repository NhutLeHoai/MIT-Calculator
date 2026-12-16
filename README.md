# MIT Calculator

**MIT Calculator** là chương trình desktop viết bằng Python, dựng giao diện bằng **Tkinter** và vẽ biểu đồ bằng **Matplotlib**, phân tích dữ liệu nhiệt độ từ file Excel do người dùng nhập vào. Biểu tượng cửa sổ và logo ở đầu chương trình lấy từ file `Icon.png` đặt cạnh `app.py`.

## Tính năng

- Khi mở chương trình chưa có sẵn dữ liệu. Người dùng nhập file bằng cách **kéo & thả file Excel** vào cửa sổ hoặc nhấn nút **Nhập dữ liệu** / **Chọn file Excel**; có thể nhập file mới bất cứ lúc nào.
- Vẽ đủ 11 đường nhiệt độ `C1`…`C11` trên một biểu đồ; làm nổi bật các khoang cuối đang được xét; có đường đứt ngang tại `60°C`.
- Trục thời gian dùng thời gian thực, chia theo các mốc chẵn (6 giờ, 3 giờ, 2 giờ, 1 giờ, 30 phút…). Mốc `00:00` hiển thị kèm ngày.
- Khoảng trống dữ liệu lớn hơn 1 phút được ngắt đường và để trống trên biểu đồ.
- Crosshair khi di chuột: hiển thị thời điểm, nhiệt độ tại con trỏ, khoang gần nhất và giá trị tất cả khoang tại mẫu gần nhất.
- Kéo chuột chọn một vùng hình chữ nhật để zoom đồng thời **trục thời gian** và **trục nhiệt độ**. Sau khi zoom, trục thời gian tự chia lại mốc chẵn và trục nhiệt độ tự chọn mốc đẹp (bước 1, 2, 5 × 10ⁿ). Nháy đúp hoặc nhấn `Esc` / nút **Xem toàn bộ** để trở về ban đầu.
- Nhập **Hệ số** và **Số khoang yêu cầu**; kết quả tự cập nhật.
- Hiển thị **Số phút đạt yêu cầu** và **Khối lượng** tổng, kèm bảng **Theo từng ngày** (số phút, khối lượng của mỗi ngày có dữ liệu và dòng tổng cộng).
- Kiểm tra đầu vào và báo lỗi thân thiện khi dữ liệu nhập không hợp lệ.

## Quy tắc tính

- Với `n` khoang yêu cầu, xét `n` khoang cuối: `C(12−n)`…`C11`.
  - Ví dụ `n = 3` → `C9`, `C10`, `C11`.
- Một dòng dữ liệu được tính là đạt khi **tất cả** các khoang đang xét đều `>= 60°C`. Giá trị đúng bằng `60°C` vẫn tính.
- **Số phút đạt yêu cầu** = số dòng dữ liệu đạt điều kiện (mỗi dòng tính 1 phút). Không có dữ liệu thì không tính và không nội suy.
- **Khối lượng** = `Hệ số × Số phút đạt yêu cầu / 60`. Không làm tròn ở bước trung gian; kết quả hiển thị 2 chữ số thập phân.
- **Theo từng ngày:** áp dụng đúng quy tắc trên cho từng ngày xuất hiện trong dữ liệu. Ngày không có dòng dữ liệu nào không được đưa vào bảng; tổng các ngày bằng kết quả tổng.

Với file mẫu hiện tại, `Hệ số = 2000`, `Số khoang yêu cầu = 3` cho kết quả:

- Số phút đạt yêu cầu: **4.137 phút**
- Khối lượng: **137.900,00**

Ngưỡng `60°C` nằm ở hằng số `THRESHOLD_C` trong `core.py`.

## Cài đặt và chạy

Yêu cầu: Python 3.10 trở lên (đã kiểm tra với Python 3.15 trên Windows). Tkinter có sẵn trong bản Python Windows; trên Linux cần cài thêm gói `python3-tk` của hệ thống.

```powershell
python -m pip install -r requirements.txt
python app.py
```

Khi mở lên, chương trình ở trạng thái chưa có dữ liệu. Nhập dữ liệu bằng một trong các cách:

- Kéo & thả file `.xlsx` / `.xlsm` từ Windows Explorer vào bất kỳ vị trí nào trong cửa sổ.
- Nhấn nút **Nhập dữ liệu** ở góc trên bên phải.
- Nhấn nút **Chọn file Excel** ở vùng hướng dẫn ban đầu.

Sau khi đã có dữ liệu, có thể nhập file khác để thay thế. Kéo-thả dùng cơ chế sẵn có của Windows, không cần cài thư viện bổ sung; trên hệ điều hành khác vẫn có thể dùng nút chọn file.

Nếu muốn mở sẵn một file ngay khi khởi động, có thể truyền đường dẫn (hoặc thả file Excel lên biểu tượng `MIT Calculator.exe`):

```powershell
python app.py "D:\duong_dan\Historical data.xlsx"
```

Khi không truyền tham số, chương trình luôn bắt đầu ở trạng thái chưa có dữ liệu.

File Excel cần có một sheet chứa dòng tiêu đề gồm cột `Time` và các cột `C1`, `C2`…; chương trình đọc sheet hợp lệ đầu tiên, không phụ thuộc tên file hay tên sheet. Các dòng lỗi (sai thời gian, thiếu hoặc không đọc được số) sẽ được bỏ qua và đếm để thông báo trên tiêu đề. File không hợp lệ sẽ hiện hộp thoại báo lỗi và dữ liệu đang xem (nếu có) được giữ nguyên.

## Thao tác trên biểu đồ

| Thao tác | Chức năng |
|---|---|
| Di chuyển chuột trong vùng vẽ | Hiện crosshair, tooltip và bảng giá trị C1…C11 |
| Nhấn giữ chuột trái và kéo | Chọn vùng hình chữ nhật (thời gian × nhiệt độ) để zoom |
| Thả chuột | Zoom vào đúng vùng đã chọn; chia lại mốc thời gian và mốc nhiệt độ |
| Nháy đúp vào biểu đồ | Trở về toàn bộ dữ liệu |
| Nút **Xem toàn bộ** hoặc `Esc` | Trở về toàn bộ dữ liệu |

## Kiểm thử

```powershell
python -m unittest discover -s tests -v
```

Bộ test kiểm tra quy tắc tính, biên `60°C`, công thức khối lượng, kết quả theo từng ngày, đọc file Excel, mốc thời gian chẵn và mốc nhiệt độ khi xem toàn bộ / khi zoom, cùng kết quả trên file dữ liệu thật.

## Build file EXE tự động trên GitHub

Workflow `.github/workflows/build-windows.yml` dùng **GitHub Actions** và **PyInstaller** để đóng gói toàn bộ chương trình thành một file thực thi duy nhất `MIT Calculator.exe` (không cần cài Python trên máy chạy).

- Tự động chạy mỗi khi `push` lên GitHub (bất kỳ nhánh nào hoặc tag) hoặc chạy thủ công bằng `workflow_dispatch`.
- Chạy trên `windows-latest`, Python 3.12.
- Build bằng `--onefile --windowed`; dùng `Icon.ico` làm biểu tượng file exe và đóng gói kèm `Icon.png` làm logo trong ứng dụng.
- Kiểm tra file exe tồn tại, chạy thử để chắc chắn cửa sổ **MIT Calculator** mở được, sau đó đính kèm artifact.
- Artifact có tên **`MIT-Calculator-Windows`**, lưu 30 ngày.
- Nếu push tag dạng `v*` hoặc chạy thủ công kèm `release_tag`, workflow tự tạo/cập nhật **GitHub Release** và đính kèm file `MIT-Calculator.exe` (asset của Release dùng dấu gạch nối để GitHub không đổi tên file).

Cách tải file từ artifact sau khi push:

1. Vào repository trên GitHub → tab **Actions** → workflow **Build Windows EXE**.
2. Chọn lần chạy mới nhất → mục **Artifacts** → tải `MIT-Calculator-Windows`.
3. Giải nén và chạy `MIT Calculator.exe`.

### Tự động đưa file exe vào mục Releases

**Cách 1 – Push tag phiên bản (khuyên dùng):**

```powershell
git tag v1.0.0
git push origin v1.0.0
```

Workflow tự build exe, tạo Release tên **`MIT Calculator v1.0.0`** (kèm ghi chú phát hành tự động) và đính kèm `MIT-Calculator.exe`. Người dùng chỉ cần vào tab **Releases** của repository để tải, không cần đăng nhập hay vào Actions. Nếu push lại cùng tag, file exe trong Release được cập nhật thay thế.

**Cách 2 – Chạy thủ công từ GitHub:**

1. Vào **Actions** → **Build Windows EXE** → **Run workflow**.
2. Chọn nhánh cần build và nhập `release_tag`, ví dụ `v1.0.0` (để trống nếu chỉ muốn build artifact).
3. Nhấn **Run workflow**. Release sẽ được tạo từ commit đang chọn với tag đã nhập.

Các lần push nhánh thông thường (không phải tag `v*`) chỉ build và upload artifact, không tạo Release.

> **Lưu ý về quyền:** job tạo Release cần quyền ghi cho `GITHUB_TOKEN`. Nếu repository đang giới hạn quyền đọc, vào **Settings → Actions → General → Workflow permissions**, chọn **Read and write permissions** rồi lưu lại.

Build thủ công trên máy Windows (cần cài Python):

```powershell
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name "MIT Calculator" --icon "Icon.ico" --add-data "Icon.png;." app.py
```

File kết quả nằm ở `dist\MIT Calculator.exe`.

## Cấu trúc mã nguồn

| File | Nội dung |
|---|---|
| `app.py` | Giao diện Tkinter, nhập file, ô nhập, kết quả, bảng đọc giá trị, logo và icon ứng dụng |
| `file_drop.py` | Nhận file kéo-thả từ Windows Explorer (WM_DROPFILES) |
| `Icon.png` | Logo / biểu tượng của MIT Calculator (đóng gói kèm exe) |
| `Icon.ico` | Biểu tượng của file `MIT Calculator.exe` |
| `.github/workflows/build-windows.yml` | Workflow GitHub Actions tự build exe một file |
| `requirements-build.txt` | Thư viện cài thêm để build exe (PyInstaller) |
| `.gitignore` | Bỏ qua thư mục build, cache khi push Git |
| `chart.py` | Biểu đồ, ngắt đường tại khoảng trống, crosshair, kéo để zoom 2 trục |
| `timeaxis.py` | Chọn bước chia và căn mốc chẵn cho trục thời gian, chọn mốc đẹp cho trục nhiệt độ |
| `core.py` | Đọc Excel, kiểm tra dữ liệu, tính số phút và khối lượng tổng / theo ngày |
| `tests/test_core.py` | Test tính toán và đọc file |
| `tests/test_timeaxis.py` | Test trục thời gian |
| `requirements.txt` | Thư viện cần cài |
