# 🚪 VisitFlow – Quản lý khách ra vào

<p align="center">
  <strong>Đặt lịch hẹn · Cấp mã QR · Ghi nhận giờ vào ra</strong><br>
  Ứng dụng desktop và kiosk Windows hỗ trợ lễ tân, người chủ trì và bảo vệ.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Desktop-Windows-0078D4" alt="Desktop Windows">
  <img src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white" alt="API FastAPI">
  <img src="https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white" alt="Database SQLite">
  <img src="https://img.shields.io/badge/Auth-JWT-7A3E9D?logo=jsonwebtokens&logoColor=white" alt="Auth JWT">
</p>

## 📖 Giới thiệu

VisitFlow quản lý một lượt thăm từ khi khách đăng ký đến khi rời cơ sở. Lễ tân có thể tạo lịch trước hoặc tiếp nhận yêu cầu từ kiosk. Sau khi lịch được duyệt, khách dùng mã QR để ghi nhận giờ vào và giờ ra.

Màn hình nhân viên và kiosk gọi cùng một API nội bộ. Nhờ đó, các thay đổi về lịch hẹn, trạng thái khách và lịch sử ra vào được lưu vào cùng cơ sở dữ liệu SQLite.

<p align="center">
  <img src="docs/screenshots/dashboard.png" alt="Màn hình tổng quan VisitFlow" width="860">
</p>

> Đây là bản demo trên một máy Windows. Dữ liệu khách, tài khoản và khóa ký phiên được tạo cục bộ khi sử dụng.

## 🧭 Mục lục

- [Tính năng](#-tính-năng)
- [Luồng tiếp đón khách](#-luồng-tiếp-đón-khách)
- [Giao diện](#-giao-diện)
- [Công nghệ](#-công-nghệ)
- [Cấu trúc thư mục](#-cấu-trúc-thư-mục)
- [Cài đặt và chạy](#-cài-đặt-và-chạy)
- [Vai trò và quyền truy cập](#-vai-trò-và-quyền-truy-cập)
- [Cấu hình và an toàn](#-cấu-hình-và-an-toàn)
- [API nội bộ](#-api-nội-bộ)
- [Giới hạn hiện tại](#-giới-hạn-hiện-tại)
- [Tác giả](#-tác-giả)

## ✨ Tính năng

| Khu vực | Chức năng |
| --- | --- |
| Dashboard | Thống kê khách, lịch hẹn, check-in/check-out theo giờ. Cảnh báo quá giờ và hoạt động gần đây. |
| Hồ sơ khách | Tạo, sửa, tìm kiếm khách. Lưu thông tin liên hệ và tối đa 4 số cuối giấy tờ. |
| Lịch hẹn | Tạo lịch, chọn cơ sở và người chủ trì, theo dõi trạng thái và phê duyệt yêu cầu. |
| QR | Tạo mã theo lượt thăm. Quét bằng camera ngay trong ứng dụng, đầu đọc QR USB hoặc nhập mã thủ công. **Mở lại QR** cấp mã mới khi khách làm mất mã, mã cũ hết hiệu lực ngay. |
| Check-in/out | Ghi nhận thời điểm và thiết bị, kiểm tra trạng thái lượt khách, hiện kết quả màu xanh/đỏ. Dashboard, lịch hẹn và lịch sử tự cập nhật ngay sau mỗi lượt. |
| Kiosk | Khách tự gửi yêu cầu đến thăm. Nhân viên có thẩm quyền duyệt trước khi cấp QR. |
| Lịch sử | Tra cứu các sự kiện ra vào và xem chi tiết lượt khách. |
| Quản trị | Quản lý tài khoản và vai trò. Giới hạn tính năng theo quyền. |
| Xuất dữ liệu | Xuất CSV UTF-8 từ dashboard, lịch hẹn, khách, nhân viên và lịch sử. |

### 🔄 Luồng tiếp đón khách

1. Khách đăng ký tại kiosk hoặc nhân viên tạo lịch với cơ sở, người chủ trì và giờ hẹn.
2. Người có quyền xem yêu cầu, duyệt lịch và cấp QR cho lượt thăm.
3. Khi khách đến, lễ tân hoặc bảo vệ quét QR tại **Check-in / Check-out**. Khách được check-in sớm nhất một giờ trước giờ hẹn.
4. Khi khách rời cơ sở, quét lại mã ở chế độ check-out. Mã của lượt đã kết thúc không dùng lại được.
5. Mở **Lịch sử** để đối chiếu giờ vào, giờ ra và thiết bị ghi nhận.

**Khi khách mất mã** · Chọn lượt đã duyệt hoặc đang ở trong cơ sở, sau đó bấm **Mở lại QR**. Ứng dụng phát hành mã mới và vô hiệu hóa mã cũ ngay lập tức.

## 🎨 Giao diện

| Đăng nhập | Lịch hẹn |
| --- | --- |
| <img src="docs/screenshots/login.png" alt="Màn đăng nhập" width="420"> | <img src="docs/screenshots/lich-hen.png" alt="Danh sách lịch hẹn" width="420"> |
| **Check-in / Check-out** | **Kiosk** |
| <img src="docs/screenshots/check-in.png" alt="Check-in bằng mã QR" width="420"> | <img src="docs/screenshots/kiosk.png" alt="Kiosk đăng ký khách" width="420"> |

<p align="center">
  <img src="docs/screenshots/ma-qr.png" alt="Hộp thoại mã QR" width="320"><br>
  <sub>Hộp thoại mã QR cho phép lưu PNG, sao chép mã dự phòng hoặc mở lại mã mới.</sub>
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

## 🗂 Cấu trúc thư mục

~~~text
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
~~~

## 🚀 Cài đặt và chạy

### Yêu cầu

Windows 10/11 và Python 3.10 trở lên có Tkinter. Thêm Python vào `PATH` và kết nối Internet để cài thư viện lần đầu. Webcam và đầu đọc USB là tùy chọn.

### 1. Tải mã nguồn và mở ứng dụng nhân viên

~~~powershell
git clone https://github.com/NguyenVinh68/VisitFlow.git
cd VisitFlow
.\run.ps1
~~~

`run.ps1` tạo môi trường `.venv`, cài thư viện và mở ứng dụng cùng API ở `127.0.0.1:8765`. Lần đầu, tạo quản trị viên với mật khẩu từ 10 ký tự. Tạo thêm tài khoản người chủ trì trước khi thử đặt lịch.

### 2. Mở kiosk

Chạy lệnh sau trong cửa sổ PowerShell thứ hai, tại cùng thư mục. Kiosk mở toàn màn hình. Nhấn `Esc` để thoát.

~~~powershell
.\run.ps1 -Kiosk
~~~

### 3. Thử ghi nhận một lượt

Trong **Check-in / Check-out**, chọn **QR thủ công / đầu đọc**, dán mã dự phòng hoặc dùng đầu đọc USB, rồi xác nhận thao tác vào hoặc ra.

Vào **Check-in / Check-out** → **Camera trực tiếp**, chọn check-in hoặc check-out ở cột thao tác bên trái. Hình webcam hiển thị ngay trong khung của ứng dụng. Chọn **Dừng quét** để tắt camera. Nếu camera không mở, kiểm tra quyền camera trong Windows và đóng ứng dụng khác đang sử dụng webcam.

## 🔐 Vai trò và quyền truy cập

| Vai trò | Quyền chính |
| --- | --- |
| Quản trị | Quản lý tài khoản và vai trò, hồ sơ khách, lịch hẹn và các lượt ra vào |
| Lễ tân | Tạo hồ sơ, duyệt lịch, cấp lại QR và ghi nhận khách đến hoặc rời đi |
| Người chủ trì | Tạo và xử lý lịch do mình chủ trì |
| Bảo vệ | Xem lịch và thực hiện check-in, check-out |

Tài khoản nhân viên dùng JWT với thời hạn 8 giờ. Kiosk có nhóm API riêng cho khách.

## ⚙ Cấu hình và an toàn

VisitFlow tạo `data/visitflow.sqlite3` và `data/jwt.secret` khi chạy lần đầu. Lược đồ và khóa ngoại được mô tả trong [`visitflow/schema.sql`](visitflow/schema.sql). Các lần nâng cấp schema giữ lại dữ liệu hiện có. SQLite dùng WAL khi API và giao diện cùng truy cập.

| Bảng | Dữ liệu |
| --- | --- |
| `users` | Tài khoản, vai trò và trạng thái nhân viên. |
| `guests` | Hồ sơ khách và thông tin liên hệ. |
| `sites` | Cơ sở tiếp đón. |
| `visit_requests` | Lịch hẹn, người chủ trì, mục đích và trạng thái duyệt. |
| `qr_tokens` | Hash SHA-256 của token QR, thời hạn và lượt thăm liên quan. |
| `visit_events` | Sự kiện check-in/check-out. |
| `audit_logs` | Nhật ký thao tác quan trọng. |

QR chứa chuỗi ngẫu nhiên, không nhúng thông tin cá nhân. CSDL lưu hash của mã. Mã QR hết hạn theo thời gian của lịch hẹn. Hồ sơ giấy tờ chỉ giữ loại giấy tờ và tối đa bốn số cuối, không lưu toàn bộ số CCCD/hộ chiếu.

Có thể đặt `VISITFLOW_DB` để đổi đường dẫn CSDL hoặc `VISITFLOW_JWT_SECRET` để cấp khóa JWT riêng dài tối thiểu 32 byte. `.env.example` là tệp tham khảo. `run.ps1` không tự nạp `.env`.

Giữ tệp SQLite, khóa ký, bản xuất CSV và ảnh QR ngoài kho mã nguồn. Dùng thông tin giả khi trình diễn.

## 📡 API nội bộ

API không bật trang tài liệu web công khai. Các tuyến chính nằm dưới `/api`.

| Nhóm | Endpoint tiêu biểu |
| --- | --- |
| Xác thực | `POST /api/auth/login`, `GET /api/auth/me` |
| Người dùng | `GET/POST /api/users`, `PUT /api/users/{user_id}` |
| Khách | `GET/POST /api/guests`, `PUT/DELETE /api/guests/{guest_id}` |
| Lịch hẹn | `GET/POST /api/visits`, `PUT /api/visits/{visit_id}` |
| Phê duyệt | `POST /api/visits/{visit_id}/approve`, `/reject`, `/cancel` |
| Cấp lại QR | `POST /api/visits/{visit_id}/reissue-qr` (lịch đã duyệt hoặc khách đang ở trong; vô hiệu mã cũ) |
| Ra vào | `POST /api/check-in`, `POST /api/check-out` |
| Kiosk | `POST /api/kiosk/visits`, `/api/kiosk/check-in`, `/api/kiosk/check-out` |
| Tra cứu | `GET /api/history`, `GET /api/dashboard` |

Các thao tác nghiệp vụ cần JWT. Kiosk dùng nhóm tuyến `/api/kiosk/*` để gửi yêu cầu và ghi nhận lượt khách theo quy trình.

### Chạy API riêng

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn visitflow.backend:app --host 127.0.0.1 --port 8765
~~~

Trong cửa sổ PowerShell khác, chạy `.\.venv\Scripts\python.exe -m visitflow.desktop` từ thư mục gốc.

## 🧩 Giới hạn hiện tại

- Bản demo được thiết kế cho một máy chạy API và SQLite cục bộ. Không đặt tệp CSDL trên thư mục mạng.
- API chỉ nên giữ ở `127.0.0.1`. Để dùng qua mạng cần TLS, reverse proxy, firewall/allowlist và rà soát riêng các tuyến kiosk.
- Chưa có sao lưu CSDL trong ứng dụng, phân trang cho tập dữ liệu lớn, thông báo tự động cho người chủ trì hoặc đồng bộ với hệ thống kiểm soát cửa.
- Chưa có bộ kiểm thử tự động cho toàn bộ luồng nghiệp vụ.
- Ứng dụng chưa bật DPI awareness. Khi Windows đặt Scale trên 100%, chữ có thể hơi mờ.

## 👤 Tác giả

**Nguyễn Quang Vinh** · [GitHub](https://github.com/NguyenVinh68)

---

<p align="center"><sub>VisitFlow · Quản lý lượt thăm từ lịch hẹn đến check-out</sub></p>
