# Hệ thống Quản lý Thư viện (LMS)

Hệ thống quản lý thư viện full-stack với ba vai trò: Sinh viên (`SinhVien`),
Thủ thư (`ThuThu`) và Quản trị viên (`Admin`). Sinh viên tra cứu danh mục sách,
gửi yêu cầu mượn và theo dõi phiếu mượn; thủ thư xử lý duyệt yêu cầu, bàn giao
tại quầy, nhận trả và quản lý kho; quản trị viên quản lý tài khoản và nhật ký
kiểm toán. Backend là ứng dụng FastAPI + SQLAlchemy dùng SQLite; frontend là
ứng dụng đơn trang React/Vite. Xem [spec.md](spec.md) để biết đặc tả đầy đủ.

## Chức năng

### Xác thực và phân quyền

- Đăng nhập bằng email/mật khẩu, cấp JWT có chữ ký (hết hạn sau 8 giờ) và
  `GET /api/auth/me` để lấy hồ sơ hiện tại.
- Mọi route đều được kiểm tra vai trò ở phía server; giao diện tự chuyển hướng
  mỗi vai trò về trang chủ tương ứng sau khi đăng nhập.

### Sinh viên (`SinhVien`)

| Màn hình | Chức năng |
| --- | --- |
| `/student/books` | Tra cứu danh mục theo tên sách và tác giả, lọc các đầu sách còn bản có thể mượn, kết quả phân trang kèm số lượng bản khả dụng của từng đầu sách. |
| `/student/books/:id` | Thông tin đầy đủ của đầu sách (nhà xuất bản, năm, ngôn ngữ, giá bìa, BNB id) cùng danh sách bản sao vật lý và vị trí kệ. |
| Yêu cầu mượn | Gửi yêu cầu mượn một đầu sách; server giữ chỗ ngay một bản sao còn trống. |
| `/student/loans` | Phiếu đang xử lý kèm thanh tiến trình 4 bước (Chờ duyệt → Đang chuẩn bị → Sẵn sàng nhận → Đã nhận) và tab lịch sử 90 ngày. Hiển thị tổng nợ phạt nếu còn khoản chưa thanh toán. |
| Tự hủy yêu cầu | Hủy yêu cầu khi phiếu còn ở trạng thái `ChoDuyet`, `DangChuanBi` hoặc `SanSangNhan` — tức là bất cứ lúc nào trước khi sách được bàn giao. Bản sao đã giữ chỗ tự động trở về trạng thái có thể mượn. |
| Đăng ký tài khoản | Tự tạo tài khoản sinh viên ngay ở trang đăng nhập (mã sinh viên, họ tên, email, mật khẩu). Tài khoản mới có thẻ **hết hạn**, buộc phải xin cấp thẻ. |
| Cấp thẻ thư viện | Xem hạn thẻ hiện tại và gửi yêu cầu cấp thẻ mới khi thẻ đã hết hạn, kèm số điện thoại để in lên thẻ. Mỗi lúc chỉ một yêu cầu đang chờ. |
| Nộp phạt trực tuyến | Nộp từng khoản phạt chưa thanh toán qua màn hình **chuyển khoản ngân hàng mô phỏng** (không phát sinh tiền thật). Hệ thống ghi nhận phương thức `ChuyenKhoan`, thời điểm nộp và đánh dấu đã thanh toán ngay. |
| Lịch sử nộp phạt | Xem các khoản đã nộp trong **15 ngày gần nhất**, kèm số tiền, phương thức và người thu. |
| Thông báo | Hộp thư kèm huy hiệu số chưa đọc trên thanh tiêu đề; mỗi thông báo có thể đánh dấu đã đọc. |

Các điều kiện chặn khi gửi yêu cầu mượn (mỗi trường hợp trả về một mã `A` riêng):

- `A1_OUT_OF_STOCK` — không còn bản sao nào có thể mượn.
- `A2_ACCOUNT_LOCKED`, `A2_CARD_EXPIRED` — tài khoản bị khóa hoặc thẻ thư viện hết hạn.
- `A2_UNPAID_FINE`, `A2_OVERDUE_BOOK` — còn khoản phạt chưa trả hoặc đang có sách quá hạn.
- `A2_MAX_LIMIT` — đã đạt giới hạn 3 phiếu mượn đang hoạt động.
- `A3_DUPLICATE_REQUEST` — đã có yêu cầu/phiếu mượn đang hoạt động cho cùng đầu sách.

### Thủ thư (`ThuThu`)

| Màn hình | Chức năng |
| --- | --- |
| `/librarian/approvals` | Hàng đợi phiếu mượn, lọc theo trạng thái, khoảng ngày yêu cầu, vị trí kệ và mã sinh viên. |
| Duyệt | Chuyển `ChoDuyet` → `DangChuanBi` và **bắt buộc nhập hạn trả**; hạn trả được chốt tại bước duyệt và giữ nguyên khi bàn giao. |
| Duyệt hàng loạt / đánh dấu sẵn sàng | Xử lý nhiều phiếu đã chọn trong 2–3 cú nhấp; duyệt hàng loạt áp dụng hạn trả mặc định 14 ngày. Phiếu lỗi được báo riêng mà không hủy cả lô. |
| Từ chối | Bắt buộc nhập lý do, giải phóng bản sao đã giữ chỗ và gửi thông báo cho sinh viên. |
| Đánh dấu sẵn sàng | Chuyển `DangChuanBi` → `SanSangNhan` và thông báo cho sinh viên biết sách đã ở quầy. |
| `/librarian/counter` | Bàn giao bằng quét mã: quét mã sinh viên và mã bản sao, từ chối nếu không khớp, sau đó ghi nhận `DaNhan`, ngày mượn và chuyển bản sao sang `DangMuon`. |
| Nhận trả | Tra cứu bằng quét mã kèm xem trước tình trạng quá hạn theo thời gian thực, sau đó ghi nhận trả sách ở dạng nguyên vẹn / hư hỏng / mất và xác nhận thanh toán phạt tách riêng khỏi trạng thái trả sách. |
| Thu phạt | Tra cứu khoản phạt chưa thanh toán (tất cả hoặc theo mã sinh viên), xem tổng nợ và thu tiền sau khi xác nhận. Hệ thống ghi lại số tiền, thủ thư thu và thời điểm thu; không thể thu hai lần và không thu được khi sách chưa trả. |
| Lịch sử thu phạt | Xem các khoản đã thu trong **15 ngày gần nhất**, gồm cả tiền mặt tại quầy và chuyển khoản do sinh viên tự nộp, kèm người thu. |
| `/librarian/overdue` | Danh sách sách quá hạn, lọc theo số ngày tối thiểu và bộ lọc cảnh báo quá `>30 ngày`. |
| `/librarian/warehouse` | Thêm/sửa/xóa đầu sách và bản sao, nhập hàng loạt và báo cáo tồn kho. |

Quy tắc tính phạt:

- Quá hạn: `số_ngày_trễ × 5.000₫`, áp dụng cho **mọi** trường hợp trả muộn, không
  phụ thuộc thẻ còn hạn hay không (thẻ hết hạn đã bị chặn từ trước, ở bước mượn).
- Hư hỏng: 50% giá bìa. Mất sách: 100% giá bìa.
- Khoản phạt chưa thanh toán sẽ chặn các yêu cầu mượn mới cho đến khi tất toán.

### Quản trị viên (`Admin`)

| Màn hình | Chức năng |
| --- | --- |
| `/admin/users` | Quản lý tài khoản sinh viên (xem danh sách/tạo mới/cập nhật hạn thẻ và trạng thái khóa) và tài khoản nhân viên. |
| Yêu cầu cấp thẻ | Duyệt hoặc từ chối yêu cầu cấp thẻ của sinh viên. Duyệt sẽ cấp thẻ mới hạn **12 tháng** và gửi thông báo; từ chối để sinh viên gửi lại yêu cầu đã sửa. |
| Nhật ký kiểm toán | Mọi thao tác thêm/sửa/xóa/nhập kho đều được ghi vào `QuanLyKho` và hiển thị tại đây có phân trang. |
| Tác vụ bảo trì | Chạy thủ công các tác vụ định kỳ hằng ngày, phục vụ kiểm thử. |

Chỉ `Admin` được xóa đầu sách hoặc bản sao; bản sao đang giữ chỗ, đang cho mượn
hoặc gắn với khoản phạt chưa thanh toán thì không thể xóa trong mọi trường hợp.

### Kho sách và nhập dữ liệu

- Báo cáo tồn kho tổng hợp theo tình trạng bản sao và theo vị trí kệ.
- Bảng kho có phân trang và tìm kiếm tự do theo đầu sách lẫn bản sao.
- Nhập hàng loạt hỗ trợ **cả** `.xlsx` và `.csv`, tự nhận dạng định dạng nội bộ
  và định dạng dữ liệu BNB gốc; có sẵn file mẫu để tải về. Các dòng hợp lệ được
  chèn theo lô, dòng không hợp lệ được báo lỗi theo từng dòng.

### Thay đổi cơ sở dữ liệu

Các thay đổi dưới đây được áp dụng **tự động khi backend khởi động** (`init_db()`), không cần chạy lại seed và không mất dữ liệu cũ:

| Đối tượng | Thay đổi | Mục đích |
| --- | --- | --- |
| Bảng mới `YeuCauCapThe` | `MaYeuCau`, `MaSV`, `TrangThai`, `NgayYeuCau`, `NgayDuyet`, `MaTT` | Lưu yêu cầu cấp thẻ và người duyệt |
| `ChiTietPhieuMuon.NgayThanhToan` | `DATETIME NULL` | Thời điểm thu phạt, dùng cho lịch sử 15 ngày |
| `ChiTietPhieuMuon.MaTTThu` | `VARCHAR(30) NULL, FK → ThuThu(MaTT)` | Thủ thư thu tiền; `NULL` khi sinh viên tự nộp |
| `ChiTietPhieuMuon.PhuongThuc` | `VARCHAR(20) NULL` | `TienMat` (thu tại quầy) hoặc `ChuyenKhoan` (sinh viên tự nộp) |

- Bảng `SinhVien` **không đổi**: số điện thoại dùng cột `SDT` có sẵn.
- Cột mới được thêm bằng `ALTER TABLE` trong `app/database.py`; bảng mới do `create_all` tạo.
- **Lưu ý bảo mật:** đăng ký tài khoản đang mở tự do và chỉ kiểm tra mã sinh viên / email chưa tồn tại. Đây là lựa chọn cho đồ án và demo, **không** phù hợp triển khai thật — cần thêm xác minh email hoặc mã xác nhận do nhà trường cấp.

### Tác vụ tự động hằng ngày

Chạy bằng APScheduler trong tiến trình, hẹn giờ vào 0 giờ mỗi ngày, và quản trị
viên cũng có thể kích hoạt thủ công:

1. **Nhắc nhở quá hạn** — mỗi phiếu quá hạn nhận tối đa một thông báo mỗi ngày,
   kèm cảnh báo nghiêm trọng khi quá 30 ngày.
2. **Tự động tạo phiếu phạt** — tạo/cập nhật khoản phạt chưa thanh toán cho mọi
   bản sao đã quá hạn, tăng dần theo từng ngày và không bị nhân đôi khi chạy lại.
3. **Dọn lịch sử 90 ngày** — xóa các phiếu đã kết thúc vượt thời hạn lưu trữ,
   không bao giờ xóa phiếu còn nợ phạt, sau đó vacuum cơ sở dữ liệu.

### Giao diện

- Bố cục responsive cho cả ba vai trò, dùng chung bộ design token (màu chính
  `#1E40AF`, màu nền `#F8FAFC`, font Inter).
- Chỉ dùng chuyển động có mục đích: phản hồi khi nhấn nút, hiệu ứng xuất hiện của
  modal và hiệu ứng lần lượt của các thẻ kết quả, cùng hiệu ứng trượt từ trên
  xuống / từ dưới lên cho các khối chính của mỗi màn hình.
- Toàn bộ chuyển động thu về hiệu ứng mờ dần thuần khi hệ điều hành bật
  `prefers-reduced-motion`.

## Backend

```bash
cd backend
pip install -r requirements.txt
python seed.py --limit 1000   # khởi tạo library.db (idempotent)
python -m pytest tests -q     # chạy bộ kiểm thử
```

Chạy API cục bộ bằng `uvicorn app.main:app --reload` từ thư mục `backend/`.

## Frontend

```bash
cd frontend
npm install
npm run build
```

Dùng `npm run dev` để khởi động development server.

## Tài khoản demo

Tất cả tài khoản dùng mật khẩu `123456`.

| Email | Vai trò |
| --- | --- |
| `sv01@student.edu.vn` | Sinh viên (thẻ còn hạn) |
| `sv02@student.edu.vn` | Sinh viên (thẻ hết hạn, có phiếu quá hạn) |
| `sv03@student.edu.vn` | Sinh viên (thẻ còn hạn, có phiếu quá hạn) |
| `thuthu@library.edu.vn` | Thủ thư |
| `admin@library.edu.vn` | Quản trị viên |

Ngoài các tài khoản demo, sinh viên có thể tự đăng ký tài khoản ngay tại trang đăng nhập; tài khoản mới có thẻ hết hạn và cần gửi yêu cầu cấp thẻ để mượn được sách.

## Kiểm thử tải (Locust)

`backend/locustfile.py` mô phỏng một sinh viên đã đăng nhập: đăng nhập, tra cứu
danh mục có phân trang (trọng số 5), xem chi tiết sách (2), `/api/loans/my` (2),
thông báo (1) và `/api/auth/me` (1), với thời gian nghĩ 0,5–2 giây. Các tài khoản
demo được luân phiên để mỗi người dùng ảo có phiên JWT riêng.

```bash
cd backend
python seed.py --limit 1000
uvicorn app.main:app --host 127.0.0.1 --port 8000

# Ở terminal thứ hai:
locust -f locustfile.py --headless -u 300 -r 30 -t 30s \
  --host http://127.0.0.1:8000 --html locust-report.html
```

### Kết quả đo thực tế (2026-11-28)

| Chỉ số | Kết quả |
| --- | --- |
| Số người dùng mục tiêu | 300, đạt sau khoảng 10 giây và giữ đến hết lượt chạy 30 giây |
| Số request hoàn tất | 252 (Locust không ghi nhận lỗi nào) |
| Trung bình / p95 tổng hợp | 259 ms / 600 ms |
| RPS cao nhất | ~28,5 |
| `POST /api/auth/login` | 119 request, trung bình 413 ms, p95 670 ms |
| `GET /api/books` | 75 request, trung bình 144 ms, p95 530 ms |
| `GET /api/loans/my` | 22 request, trung bình 100 ms, p95 250 ms |
| `GET /api/auth/me` | 18 request, trung bình 95 ms, p95 410 ms |
| `GET /api/notifications/my` | 14 request, trung bình 100 ms, p95 250 ms |
| `GET /api/books/{id}` | 4 request, trung bình 25 ms, p95 70 ms |

Báo cáo HTML được lưu tại `backend/locust-report.html`. Mục tiêu 300 người dùng
đã đạt được, nhưng thông lượng bị giới hạn bởi hai điểm nghẽn: 300 lượt đăng nhập
bcrypt đồng thời trên một worker uvicorn duy nhất, và connection pool mặc định
của SQLAlchemy (size 5 + overflow 10). Log uvicorn ghi nhận lỗi timeout kết nối
`QueuePool` trong và sau khi tắt, dù Locust không thấy phản hồi nào thất bại.
Khi triển khai thật, nên chạy nhiều worker, tinh chỉnh pool và cân nhắc cache
các dữ liệu danh mục được đọc thường xuyên.

## Kiểm thử bảo mật (pytest)

`backend/tests/test_security.py` bổ sung 20 test trên giao diện HTTP công khai:

- token ẩn danh, sai định dạng, bị chỉnh sửa và đã hết hạn đều bị từ chối;
- thông tin đăng nhập sai không bao giờ cấp token, và không có hash mật khẩu nào
  xuất hiện trong phản hồi đăng nhập hay hồ sơ;
- sinh viên không truy cập được route của thủ thư/quản trị, thủ thư không truy cập
  được route quản trị và không xóa được sách;
- chống IDOR: sinh viên không hủy được phiếu của sinh viên khác và không đánh
  dấu đã đọc được thông báo của người khác;
- dữ liệu tìm kiếm trông giống SQL được bind an toàn và `page_size` quá lớn bị
  từ chối với 422 trước khi truy vấn cơ sở dữ liệu.

```bash
cd backend
python -m pytest tests/test_security.py -q   # 20 passed
```

## Chạy bằng Docker

Chạy các lệnh sau ở terminal tại thư mục gốc dự án (cần có Docker):

```bash
docker compose up -d --build
docker compose ps
```

Sau đó truy cập **http://localhost:8080**.

Lưu ý: chỉ cổng **8080** được mở ra ngoài (ánh xạ vào cổng 80 của nginx trong
container frontend). Backend không mở cổng nào mà chỉ nằm trong mạng nội bộ của
compose. Nếu cần kiểm tra backend, dùng:

```bash
docker compose exec backend curl -s http://localhost:8000/health
```

Lần chạy đầu sẽ lâu vì phải tải image và cài đặt thư viện. Nếu cơ sở dữ liệu
chưa có dữ liệu, nạp bằng:

```bash
docker compose exec backend python seed.py --limit 1000
```

## Chạy trực tiếp bằng uvicorn (không dùng Docker)

Cài đủ thư viện trong `requirements.txt`.

Terminal tại thư mục `backend`:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal tại thư mục `frontend`:

```bash
npm run dev
```

Frontend chạy ở **http://localhost:5173** (backend ở cổng 8000). Truy cập địa chỉ
này bằng trình duyệt để sử dụng ứng dụng. Nếu đăng nhập báo lỗi trong khi mật
khẩu đúng, kiểm tra biến `CORS_ORIGINS` có chứa đúng origin đang mở hay không.

Các tài khoản thử nghiệm ở mục trên, mật khẩu là `123456`.
