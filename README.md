# 🚪 VisitFlow – Quản lý khách ra vào

<p align="center">
  <strong>Đón tiếp an tâm · Kiểm soát ra vào · Lưu vết rõ ràng</strong><br>
  Ứng dụng desktop và kiosk Windows số hóa quy trình tiếp đón khách.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Desktop-Windows-0078D4?logo=windows&logoColor=white" alt="Windows desktop">
  <img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/Auth-JWT-7A3E9D?logo=jsonwebtokens&logoColor=white" alt="JWT">
</p>

## 📖 Giới thiệu

VisitFlow hỗ trợ lễ tân, bảo vệ và nhân viên chủ trì quản lý hành trình của khách: từ đăng ký lịch hẹn, phê duyệt, cấp QR đến check-in, check-out và tra cứu lịch sử. Giao diện nhân viên và kiosk dùng chung REST API nội bộ; dữ liệu được lưu trong SQLite trên máy chạy API.

Đây là ứng dụng desktop, không phải website. Bản mã nguồn phù hợp để học CRUD, REST API, JWT, phân quyền, SQLite, QR Code và xử lý quy trình nghiệp vụ.

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Màn hình tổng quan VisitFlow" width="860">
</p>

> VisitFlow là dự án học tập/demo. CSDL và khóa ký JWT được tạo cục bộ khi chạy lần đầu; dữ liệu khách và tài khoản trong máy cá nhân không nằm trong repository.

## 🧭 Mục lục

- [Tính năng](#-tính-năng)
- [Giao diện](#-giao-diện)
- [Công nghệ](#-công-nghệ)
- [Cấu trúc dự án](#-cấu-trúc-dự-án)
- [Cài đặt và chạy trên Windows](#-cài-đặt-và-chạy-trên-windows)
- [Cơ sở dữ liệu và QR](#-cơ-sở-dữ-liệu-và-qr)
- [Vai trò](#-vai-trò)
- [API](#-api)
- [Chạy API riêng](#-chạy-api-riêng)
- [Giới hạn hiện tại](#-giới-hạn-hiện-tại)
- [Tác giả](#-tác-giả)

## ✨ Tính năng

| Khu vực | Chức năng |
| --- | --- |
| Dashboard | Thống kê khách, lịch hẹn, check-in/check-out theo giờ; cảnh báo quá giờ và hoạt động gần đây. |
| Hồ sơ khách | Tạo, sửa, tìm kiếm khách; lưu thông tin liên hệ và tối đa 4 số cuối giấy tờ. |
| Lịch hẹn | Tạo lịch, chọn cơ sở và người chủ trì, theo dõi trạng thái và phê duyệt yêu cầu. |
| QR | Tạo mã theo lượt thăm; quét bằng camera ngay trong ứng dụng, đầu đọc QR USB hoặc nhập mã thủ công. **Mở lại QR** cấp mã mới khi khách làm mất mã, mã cũ hết hiệu lực ngay. |
| Check-in/out | Ghi nhận thời điểm và thiết bị, kiểm tra trạng thái lượt khách, hiện kết quả màu xanh/đỏ; dashboard, lịch hẹn và lịch sử tự cập nhật ngay sau mỗi lượt. |
| Kiosk | Khách tự gửi yêu cầu đến thăm; nhân viên có thẩm quyền duyệt trước khi cấp QR. |
| Lịch sử | Tra cứu các sự kiện ra vào và xem chi tiết lượt khách. |
| Quản trị | Quản lý tài khoản và vai trò; giới hạn tính năng theo quyền. |
| Xuất dữ liệu | Xuất CSV UTF-8 từ dashboard, lịch hẹn, khách, nhân viên và lịch sử. |

## 🎨 Giao diện

Giao diện theo phong cách mềm mại: thẻ, nút, ô nhập và tab đều bo tròn, có bóng đổ nhẹ; tông màu chàm–tím; thanh điều hướng sáng nổi trên nền; màn đăng nhập và kiosk dùng nền chuyển màu. Tkinter không có sẵn bo góc nên các thành phần này được dựng bằng ảnh 9-slice (Pillow) gắn vào theme `ttk`.

| Đăng nhập | Lịch hẹn |
| --- | --- |
| <img src="docs/screenshots/login.png" alt="Màn đăng nhập" width="420"> | <img src="docs/screenshots/lich-hen.png" alt="Danh sách lịch hẹn" width="420"> |
| **Check-in / Check-out** | **Kiosk** |
| <img src="docs/screenshots/check-in.png" alt="Check-in bằng mã QR" width="420"> | <img src="docs/screenshots/kiosk.png" alt="Kiosk đăng ký khách" width="420"> |

<p align="center">
  <img src="docs/screenshots/ma-qr.png" alt="Hộp thoại mã QR" width="320"><br>
  <sub>Hộp thoại mã QR: lưu PNG, sao chép mã dự phòng hoặc mở lại mã mới.</sub>
</p>

<sub>Ảnh chụp dùng dữ liệu mẫu.</sub>

## 🧰 Công nghệ

| Thành phần | Công nghệ |
| --- | --- |
| Giao diện | Python, Tkinter/ttk, Pillow (thành phần bo tròn, nền chuyển màu) |
| API nội bộ | FastAPI, Uvicorn, REST |
| Cơ sở dữ liệu | SQLite, migration theo phiên bản schema |
| Xác thực | JWT và phân quyền theo vai trò |
| QR | QR Code PNG, OpenCV cho webcam, đầu đọc USB dạng bàn phím |

## 🗂️ Cấu trúc dự án

```text
VisitFlow/
├── visitflow/
│   ├── backend.py       # REST API và nghiệp vụ
│   ├── desktop.py       # Giao diện nhân viên và kiosk
│   └── schema.sql       # Lược đồ SQLite
├── docs/screenshots/    # Ảnh chụp giao diện cho README
├── data/                # CSDL và khóa cục bộ, tự tạo và được Git bỏ qua
├── requirements.txt
├── run.ps1              # Khởi chạy trên Windows
├── .env.example
└── README.md
```

## 🚀 Cài đặt và chạy trên Windows

### Yêu cầu

- Windows 10/11.
- Python 3.10 trở lên, có Tkinter và được thêm vào `PATH`.
- Webcam nếu muốn quét QR trực tiếp; đầu đọc QR USB hoặc nhập mã thủ công là các lựa chọn khác.

### Chạy ứng dụng nhân viên

```powershell
git clone https://github.com/NguyenVinh68/VisitFlow.git
cd VisitFlow
.\run.ps1
```

Lần chạy đầu, `run.ps1` tạo môi trường Python riêng trong `.venv`, cài các thư viện cần thiết và khởi chạy API nội bộ cùng ứng dụng desktop. API mặc định chỉ lắng nghe trên `127.0.0.1:8765`.

### Chạy kiosk

```powershell
.\run.ps1 -Kiosk
```

Kiosk chạy toàn màn hình; nhấn `Esc` để thoát. Lần khởi tạo đầu tiên, VisitFlow hiển thị biểu mẫu tạo tài khoản quản trị. Mật khẩu cần tối thiểu 10 ký tự; quản trị viên có thể tạo thêm lễ tân, nhân viên chủ trì và bảo vệ.

### Check-in / Check-out bằng mã

Vào **Check-in / Check-out** → **QR thủ công / đầu đọc**, quét bằng đầu đọc USB hoặc dán mã dự phòng rồi chọn **Xác nhận check-in** / **Xác nhận check-out**. Khách chỉ check-in được từ một giờ trước giờ hẹn; mã đã check-out không dùng lại được.

### Mở lại mã QR

Khi khách làm mất mã, chọn lượt khách rồi bấm **Mở lại QR** (trên trang **Lịch hẹn**, trên dashboard hoặc chuột phải vào dòng). Vì CSDL chỉ lưu hash nên không thể lấy lại mã cũ: hệ thống cấp mã mới và mã cũ hết hiệu lực ngay. Áp dụng cho lịch đã duyệt và khách đang ở trong tòa nhà.

### Dùng camera

Vào **Check-in / Check-out** → **Camera trực tiếp**, chọn check-in hoặc check-out ở cột thao tác bên trái. Hình webcam hiển thị ngay trong khung của ứng dụng. Chọn **Dừng quét** để tắt camera. Nếu camera không mở, kiểm tra quyền camera trong Windows và đóng ứng dụng khác đang sử dụng webcam.

## 🧱 Cơ sở dữ liệu và QR

VisitFlow tạo `data/visitflow.sqlite3` và `data/jwt.secret` khi chạy lần đầu. Lược đồ và khóa ngoại được mô tả trong [`visitflow/schema.sql`](visitflow/schema.sql); các lần nâng cấp schema giữ lại dữ liệu hiện có. SQLite dùng WAL khi API và giao diện cùng truy cập.

| Bảng | Dữ liệu |
| --- | --- |
| `users` | Tài khoản, vai trò và trạng thái nhân viên. |
| `guests` | Hồ sơ khách và thông tin liên hệ. |
| `sites` | Cơ sở tiếp đón. |
| `visit_requests` | Lịch hẹn, người chủ trì, mục đích và trạng thái duyệt. |
| `qr_tokens` | Hash SHA-256 của token QR, thời hạn và lượt thăm liên quan. |
| `visit_events` | Sự kiện check-in/check-out. |
| `audit_logs` | Nhật ký thao tác quan trọng. |

QR chứa chuỗi ngẫu nhiên, không nhúng thông tin cá nhân; CSDL lưu hash của mã. Mã QR hết hạn theo thời gian của lịch hẹn. Hồ sơ giấy tờ chỉ giữ loại giấy tờ và tối đa bốn số cuối, không lưu toàn bộ số CCCD/hộ chiếu.

Có thể đặt `VISITFLOW_DB` để đổi đường dẫn CSDL hoặc `VISITFLOW_JWT_SECRET` để cấp khóa JWT riêng dài tối thiểu 32 byte. `.env.example` là tệp tham khảo; `run.ps1` không tự nạp `.env`.

## 🔐 Vai trò

- **Quản trị:** quản lý tài khoản, khách, lịch hẹn và dashboard.
- **Lễ tân:** quản lý hồ sơ khách, tạo/duyệt lịch và ghi nhận ra vào.
- **Nhân viên chủ trì:** tạo và xử lý lịch hẹn của mình.
- **Bảo vệ:** xem lịch và ghi nhận check-in/check-out theo quyền được cấp.

## 📡 API

API không bật trang tài liệu web công khai. Các tuyến chính nằm dưới `/api`:

| Nhóm | Endpoint tiêu biểu |
| --- | --- |
| Xác thực | `POST /api/auth/login`, `GET /api/auth/me` |
| Người dùng | `GET/POST /api/users`, `PUT /api/users/{id}` |
| Khách | `GET/POST/PUT/DELETE /api/guests` |
| Lịch hẹn | `GET/POST /api/visits`, `PUT /api/visits/{id}` |
| Phê duyệt | `POST /api/visits/{id}/approve`, `/reject`, `/cancel` |
| Cấp lại QR | `POST /api/visits/{id}/reissue-qr` (lịch đã duyệt hoặc khách đang ở trong; vô hiệu mã cũ) |
| Ra vào | `POST /api/check-in`, `POST /api/check-out` |
| Kiosk | `POST /api/kiosk/visits`, `/api/kiosk/check-in`, `/api/kiosk/check-out` |
| Tra cứu | `GET /api/history`, `GET /api/dashboard` |

Các thao tác nghiệp vụ cần JWT. Kiosk dùng nhóm tuyến `/api/kiosk/*` để gửi yêu cầu và ghi nhận lượt khách theo quy trình.

## 🛠️ Chạy API riêng

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn visitflow.backend:app --host 127.0.0.1 --port 8765
```

Trong cửa sổ PowerShell khác, chạy `python -m visitflow.desktop`.

## ⚠️ Giới hạn hiện tại

- Bản demo được thiết kế cho một máy chạy API và SQLite cục bộ; không đặt tệp CSDL trên thư mục mạng.
- API chỉ nên giữ ở `127.0.0.1`. Để dùng qua mạng cần TLS, reverse proxy, firewall/allowlist và rà soát riêng các tuyến kiosk.
- Chưa có sao lưu CSDL trong ứng dụng, phân trang cho tập dữ liệu lớn, thông báo tự động cho người chủ trì hoặc đồng bộ với hệ thống kiểm soát cửa.
- Chưa có bộ kiểm thử tự động cho toàn bộ luồng nghiệp vụ.
- Ứng dụng chưa bật DPI awareness: khi Windows đặt Scale trên 100%, chữ có thể hơi mờ.
- Repository không chứa CSDL người dùng hay khóa JWT cá nhân. CSDL mới được tạo cục bộ khi khởi chạy.

## 👤 Tác giả

**Nguyễn Quang Vinh** · [GitHub](https://github.com/NguyenVinh68)

---

<p align="center"><sub>VisitFlow · Đón tiếp gọn gàng, kiểm soát ra vào rõ ràng.</sub></p>
