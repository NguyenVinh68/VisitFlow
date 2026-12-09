# VisitFlow – Quản lý khách ra vào

Ứng dụng desktop cho Windows với giao diện nhân viên và chế độ kiosk toàn màn hình. VisitFlow lưu dữ liệu trong SQLite và dùng REST API nội bộ để kết nối giao diện với nghiệp vụ. Ứng dụng không cung cấp trang web.

## Công nghệ

- Python 3.10 trở lên
- Tkinter cho ứng dụng desktop/kiosk
- FastAPI và Uvicorn cho REST API nội bộ
- SQLite cho cơ sở dữ liệu quan hệ
- JWT và phân quyền theo vai trò
- QR Code dạng PNG; quét bằng webcam hoặc đầu đọc QR USB hoạt động như bàn phím

## Chạy trên Windows

1. Cài Python 3.10 trở lên và chọn tùy chọn thêm Python vào `PATH`.
2. Mở PowerShell tại thư mục VisitFlow.
3. Chạy ứng dụng nhân viên:

   ```powershell
   .\run.ps1
   ```

4. Chạy kiosk toàn màn hình:

   ```powershell
   .\run.ps1 -Kiosk
   ```

Lần đầu chạy, script tạo môi trường Python riêng và cài các thư viện trong `requirements.txt`. API chạy ẩn trên máy hiện tại ở `127.0.0.1:8765`. Thoát kiosk bằng phím `Esc`.

Lần đăng nhập đầu tiên hiển thị biểu mẫu khởi tạo tài khoản quản trị. Mật khẩu phải dài ít nhất 10 ký tự. Sau đó quản trị viên tạo các tài khoản lễ tân, nhân viên chủ trì và bảo vệ trong tab **Nhân viên**.

Ở màn **Check-in / Check-out**, chọn chế độ **Camera trực tiếp**, sau đó chọn check-in hoặc check-out ở bảng thao tác bên trái. Hình webcam hiển thị ngay trong ứng dụng; chọn **Dừng quét** để tắt camera. Nếu camera không mở, bật quyền camera cho ứng dụng desktop trong Windows Settings > Privacy & security > Camera và đóng ứng dụng gọi video đang sử dụng camera rồi thử lại. Có thể dùng đầu đọc QR USB hoặc nhập mã thủ công. Timestamps được lưu ở UTC và hiển thị theo múi giờ của máy đang mở ứng dụng.

## Cơ sở dữ liệu

SQLite được tạo tự động tại `data/visitflow.sqlite3`. Có thể đọc cấu trúc và khóa ngoại trong `visitflow/schema.sql`.
Lược đồ được đánh phiên bản bằng `PRAGMA user_version`; lần chạy đầu sau khi nâng cấp tự thêm các cột mới, giữ nguyên hồ sơ và lịch sử hiện có. SQLite dùng WAL để ổn định hơn khi API và desktop cùng truy cập.
Khóa ký JWT được sinh ngẫu nhiên và lưu tại `data/jwt.secret` trong lần chạy đầu. Có thể đặt biến môi trường `VISITFLOW_JWT_SECRET` (tối thiểu 32 byte) để dùng khóa do quản trị viên cấp; `.env.example` chỉ là mẫu tham khảo, `run.ps1` không tự nạp tệp `.env`.

- `users`: tài khoản nội bộ và vai trò.
- `guests`: hồ sơ khách, liên hệ và tùy chọn loại giấy tờ cùng 4 số cuối; không lưu toàn bộ số CCCD/hộ chiếu.
- `sites`: cơ sở tiếp đón.
- `visit_requests`: lịch hẹn, trạng thái, người chủ trì/người duyệt, số khách và khu vực tiếp đón.
- `qr_tokens`: mã QR đã băm, thời điểm phát hành và hết hạn.
- `visit_events`: từng sự kiện check-in/check-out.
- `audit_logs`: nhật ký các thao tác quan trọng.

QR chứa chuỗi ngẫu nhiên, không chứa thông tin cá nhân. CSDL chỉ lưu SHA-256 của chuỗi QR. Mã hết hạn hai giờ sau giờ kết thúc dự kiến. Khách đăng ký ở kiosk tạo yêu cầu `pending`; nhân viên chủ trì hoặc lễ tân duyệt trước khi khách được cấp mã QR.

## Vai trò

- **Quản trị:** quản lý tài khoản (tạo, sửa, phân quyền, vô hiệu hóa), khách, lịch hẹn và dashboard.
- **Lễ tân:** quản lý khách, tạo/duyệt lịch và ghi nhận ra vào.
- **Nhân viên chủ trì:** tạo và xử lý lịch hẹn của mình.
- **Bảo vệ:** xem lịch và ghi nhận check-in/check-out.

## Dashboard và thao tác nhanh

- Màn hình dashboard tự mở rộng theo cửa sổ; nút **Tập trung** thu gọn hai cột phụ để dành thêm diện tích cho bảng khách.
- Tìm khách theo tên, số điện thoại, người chủ trì, mục đích hoặc cơ sở; lọc theo trạng thái, thời gian, cơ sở và nguồn đăng ký.
- Chọn một lượt để xem chi tiết, duyệt và tạo QR, từ chối hoặc hủy lịch theo quyền tài khoản. Nhấp đúp hoặc nhấp chuột phải vào dòng để mở thao tác.
- Dashboard có biểu đồ check-in/check-out theo giờ, hoạt động gần đây, cảnh báo khách quá giờ và yêu cầu chờ duyệt.
- Bật **Tự làm mới** để cập nhật bảng mỗi phút. Các thẻ thống kê có thể bấm để lọc danh sách tương ứng.
- Dashboard, lịch hẹn, hồ sơ khách, lịch sử và danh sách nhân viên hỗ trợ xuất CSV UTF-8.
- Phím tắt: F5 làm mới dashboard, Ctrl+F tìm kiếm, Esc xóa bộ lọc dashboard.
- Màn đăng nhập mới có trạng thái kết nối API, hướng dẫn khởi tạo quản trị lần đầu và nút hiện/ẩn mật khẩu.

## API chính

API không bật giao diện tài liệu web. Các tuyến nghiệp vụ nằm dưới `/api`:

- `POST /api/auth/login`, `GET /api/auth/me`
- `GET|POST /api/users`, `PUT /api/users/{id}`
- `GET|POST|PUT|DELETE /api/guests`
- `GET|POST /api/visits`
- `PUT /api/visits/{id}`
- `POST /api/visits/{id}/approve`, `/reject`, `/cancel`
- `POST /api/check-in`, `POST /api/check-out`
- `POST /api/kiosk/visits`, `/api/kiosk/check-in`, `/api/kiosk/check-out`
- `GET /api/history`, `GET /api/dashboard`

Kiosk dùng các tuyến `/api/kiosk/*` để khách đăng ký và dùng mã QR. Các thao tác quản trị và nhân viên yêu cầu JWT.

## Chạy API riêng để phát triển

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn visitflow.backend:app --host 127.0.0.1 --port 8765
```

VisitFlow tự tạo khóa ngẫu nhiên trong `data/jwt.secret`. Chỉ đặt `VISITFLOW_JWT_SECRET` khi bạn có khóa riêng, ngẫu nhiên và dài ít nhất 32 byte.

Trong một cửa sổ PowerShell khác, chạy `python -m visitflow.desktop`. Mặc định API chỉ lắng nghe trên `127.0.0.1`. Không đổi sang `0.0.0.0` để dùng thật trên mạng: bản học tập này chưa có TLS, giới hạn tốc độ, hay lớp bảo vệ riêng cho các API kiosk công khai. Triển khai nhiều máy cần reverse proxy có TLS, quy tắc firewall/allowlist, kiểm soát kiosk và đánh giá bảo mật. SQLite chỉ nên nằm trên máy chủ API; không đặt tệp CSDL trên thư mục chia sẻ mạng.

## Phạm vi bản học tập

Bản này bao gồm CRUD, REST API, JWT, phân quyền, QR, quét QR bằng camera, quy trình duyệt, kiosk và lịch sử vào/ra. Đây là bản học tập/demo, chưa có bộ kiểm thử tự động, sao lưu CSDL trong ứng dụng, phân trang dữ liệu lớn, thông báo cho nhân viên chủ trì, quản lý nhiều cơ sở trong giao diện, hay đồng bộ với hệ thống kiểm soát cửa.
