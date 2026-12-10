from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Iterator, Literal

import jwt
import qrcode
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator


APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
DB_PATH = Path(os.environ.get("VISITFLOW_DB") or DATA_DIR / "visitflow.sqlite3")
JWT_ALGORITHM = "HS256"
TOKEN_MINUTES = 8 * 60
ROLES = {"admin", "receptionist", "host", "security"}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?[0-9().\-\s]+$")
DOCUMENT_LAST4_PATTERN = re.compile(r"^[0-9]{4}$")
DB_SCHEMA_VERSION = 2
bearer = HTTPBearer(auto_error=False)

app = FastAPI(title="VisitFlow API", docs_url=None, redoc_url=None, openapi_url=None)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def local_day_utc_bounds() -> tuple[str, str]:
    today = datetime.now().astimezone().date()
    start = datetime.combine(today, time.min).astimezone()
    end = datetime.combine(today + timedelta(days=1), time.min).astimezone()
    return iso(start), iso(end)


def iso(value: datetime | None = None) -> str:
    value = value or utc_now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def get_db_path() -> Path:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return DB_PATH


def load_jwt_secret() -> str:
    configured = os.environ.get("VISITFLOW_JWT_SECRET", "").strip()
    if configured:
        if len(configured.encode("utf-8")) < 32:
            raise RuntimeError("VISITFLOW_JWT_SECRET phải dài ít nhất 32 byte.")
        return configured
    secret_path = DATA_DIR / "jwt.secret"
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if secret_path.exists():
        secret = secret_path.read_text(encoding="utf-8").strip()
        if len(secret.encode("utf-8")) < 32:
            raise RuntimeError(f"Khóa JWT trong {secret_path} không hợp lệ; cần ít nhất 32 byte.")
        return secret
    secret = secrets.token_urlsafe(64)
    secret_path.write_text(secret, encoding="utf-8")
    return secret


JWT_SECRET = load_jwt_secret()


@contextmanager
def db_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(get_db_path(), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    path = get_db_path()
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        current_version = conn.execute("PRAGMA user_version").fetchone()[0]
        if current_version > DB_SCHEMA_VERSION:
            raise RuntimeError(
                f"Cơ sở dữ liệu VisitFlow phiên bản {current_version} mới hơn chương trình ({DB_SCHEMA_VERSION})."
            )
        conn.executescript((APP_DIR / "visitflow" / "schema.sql").read_text(encoding="utf-8"))
        conn.execute("BEGIN IMMEDIATE")
        # Additive migrations keep data from earlier VisitFlow databases intact.
        guest_columns = {row[1] for row in conn.execute("PRAGMA table_info(guests)")}
        if "document_type" not in guest_columns:
            conn.execute("ALTER TABLE guests ADD COLUMN document_type TEXT NOT NULL DEFAULT 'cccd' CHECK (document_type IN ('cccd', 'passport'))")
        if "document_last4" not in guest_columns:
            conn.execute("ALTER TABLE guests ADD COLUMN document_last4 TEXT NOT NULL DEFAULT '' CHECK (document_last4 = '' OR (length(document_last4) = 4 AND document_last4 NOT GLOB '*[^0-9]*'))")
        visit_columns = {row[1] for row in conn.execute("PRAGMA table_info(visit_requests)")}
        if "access_area" not in visit_columns:
            conn.execute("ALTER TABLE visit_requests ADD COLUMN access_area TEXT NOT NULL DEFAULT ''")
        if "visitor_count" not in visit_columns:
            conn.execute("ALTER TABLE visit_requests ADD COLUMN visitor_count INTEGER NOT NULL DEFAULT 1 CHECK (visitor_count BETWEEN 1 AND 1000)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_site_status_start ON visit_requests(site_id, status, scheduled_start)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visits_created_at ON visit_requests(created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_visit_events_type_time ON visit_events(event_type, event_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_guests_name ON guests(full_name COLLATE NOCASE)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_guests_organization ON guests(organization COLLATE NOCASE)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, active, full_name COLLATE NOCASE)")
        conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSION}")
        # Older versions incorrectly used approval columns when rejecting a request.
        # Rejection actor and time remain available in audit_logs.
        conn.execute("UPDATE visit_requests SET approved_by_user_id=NULL, approved_at=NULL WHERE status='rejected'")
        conn.execute(
            "INSERT INTO sites(name, address, created_at) SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM sites)",
            ("Cơ sở chính", "", iso()),
        )


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    rounds = 310_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return f"pbkdf2_sha256${rounds}${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(digest).decode()}"


def password_matches(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt_text, expected_text = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(rounds)
        if not 100_000 <= iterations <= 2_000_000:
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(expected_text.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (OverflowError, ValueError, TypeError):
        return False


def audit(conn: sqlite3.Connection, actor_id: int | None, action: str, entity: str, entity_id: int | None, details: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_logs(actor_user_id, action, entity_type, entity_id, details, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (actor_id, action, entity, entity_id, details[:500], iso()),
    )


def user_public(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "username": row["username"], "full_name": row["full_name"],
        "email": row["email"], "role": row["role"], "department": row["department"],
        "active": bool(row["active"]),
    }


def issue_jwt(user: sqlite3.Row) -> str:
    now = utc_now()
    return jwt.encode(
        {"sub": str(user["id"]), "username": user["username"], "role": user["role"], "iat": now, "exp": now + timedelta(minutes=TOKEN_MINUTES)},
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Cần đăng nhập")
    try:
        claims = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(claims["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn")
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ? AND active = 1", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Tài khoản không còn hoạt động")
    return user_public(row)


def require_roles(*allowed: str):
    def dependency(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in allowed:
            raise HTTPException(status_code=403, detail="Bạn không có quyền thực hiện thao tác này")
        return user
    return dependency


def trim_text(value):
    return value.strip() if isinstance(value, str) else value


def valid_email(value: str) -> str:
    if value and not EMAIL_PATTERN.fullmatch(value):
        raise ValueError("Email không hợp lệ")
    return value


class SetupAdmin(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("username", "full_name", mode="before")
    @classmethod
    def trim_required_fields(cls, value):
        return trim_text(value)


class LoginBody(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username", mode="before")
    @classmethod
    def trim_username(cls, value):
        return trim_text(value)


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(default="", max_length=160)
    password: str = Field(min_length=10, max_length=128)
    role: Literal["admin", "receptionist", "host", "security"]
    department: str = Field(default="", max_length=120)

    @field_validator("username", "full_name", "email", "department", mode="before")
    @classmethod
    def trim_text_fields(cls, value):
        return trim_text(value)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return valid_email(value)


class UserUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(default="", max_length=160)
    role: Literal["admin", "receptionist", "host", "security"]
    department: str = Field(default="", max_length=120)
    active: bool

    @field_validator("full_name", "email", "department", mode="before")
    @classmethod
    def trim_text_fields(cls, value):
        return trim_text(value)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return valid_email(value)


class GuestBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=6, max_length=40)
    email: str = Field(default="", max_length=160)
    organization: str = Field(default="", max_length=160)
    document_type: Literal["cccd", "passport"] = "cccd"
    document_last4: str = Field(default="", max_length=4)

    @field_validator("full_name", "phone", "email", "organization", mode="before")
    @classmethod
    def trim_text_fields(cls, value):
        return trim_text(value)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not PHONE_PATTERN.fullmatch(value) or sum(char in "0123456789" for char in value) < 6:
            raise ValueError("Số điện thoại cần có ít nhất 6 chữ số")
        return value

    @field_validator("document_last4", mode="before")
    @classmethod
    def trim_document_last4(cls, value):
        return trim_text(value)

    @field_validator("document_last4")
    @classmethod
    def validate_document_last4(cls, value: str) -> str:
        if value and not DOCUMENT_LAST4_PATTERN.fullmatch(value):
            raise ValueError("Chỉ nhập 4 chữ số cuối của giấy tờ")
        return value

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return valid_email(value)


class VisitBody(BaseModel):
    guest_id: int
    host_user_id: int | None = None
    site_id: int | None = None
    purpose: str = Field(min_length=2, max_length=500)
    access_area: str = Field(default="", max_length=120)
    visitor_count: int = Field(default=1, ge=1, le=1000)
    scheduled_start: datetime
    scheduled_end: datetime

    @field_validator("purpose", "access_area", mode="before")
    @classmethod
    def trim_purpose(cls, value):
        return trim_text(value)

    @field_validator("scheduled_start", "scheduled_end")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Thời gian cần kèm múi giờ (ví dụ: +07:00)")
        return value

    @field_validator("scheduled_end")
    @classmethod
    def end_after_start(cls, value: datetime, info):
        start = info.data.get("scheduled_start")
        if start is not None and value <= start:
            raise ValueError("Thời gian kết thúc phải sau thời gian bắt đầu")
        return value


class VisitUpdate(VisitBody):
    pass


class KioskVisitBody(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=6, max_length=40)
    email: str = Field(default="", max_length=160)
    organization: str = Field(default="", max_length=160)
    host_user_id: int
    purpose: str = Field(min_length=2, max_length=500)
    access_area: str = Field(default="", max_length=120)
    visitor_count: int = Field(default=1, ge=1, le=1000)

    @field_validator("full_name", "phone", "email", "organization", "purpose", "access_area", mode="before")
    @classmethod
    def trim_text_fields(cls, value):
        return trim_text(value)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        if not PHONE_PATTERN.fullmatch(value) or sum(char in "0123456789" for char in value) < 6:
            raise ValueError("Số điện thoại cần có ít nhất 6 chữ số")
        return value

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return valid_email(value)


class RejectBody(BaseModel):
    reason: str = Field(default="", max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value):
        return trim_text(value)


class QRBody(BaseModel):
    token: str = Field(min_length=20, max_length=256)
    device_name: str = Field(default="Desktop", max_length=100)

    @field_validator("token", "device_name", mode="before")
    @classmethod
    def trim_text_fields(cls, value):
        return trim_text(value)


def visit_select() -> str:
    return """
        SELECT v.*, g.full_name AS guest_name, g.phone AS guest_phone,
               g.organization AS guest_organization, u.full_name AS host_name,
               s.name AS site_name
        FROM visit_requests v
        JOIN guests g ON g.id = v.guest_id
        JOIN users u ON u.id = v.host_user_id
        JOIN sites s ON s.id = v.site_id
    """


def visit_public(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys()}


def require_visit_access(conn: sqlite3.Connection, visit_id: int, user: dict) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM visit_requests WHERE id = ?", (visit_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch hẹn")
    if user["role"] == "host" and row["host_user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Bạn chỉ được xử lý lịch hẹn do mình chủ trì")
    return row


def default_site_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT id FROM sites WHERE active=1 ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(status_code=409, detail="Chưa có cơ sở tiếp đón đang hoạt động")
    return row["id"]


def make_qr_data_uri(token: str) -> str:
    image = qrcode.make(token)
    from io import BytesIO
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def make_visit_token(conn: sqlite3.Connection, visit: sqlite3.Row) -> str:
    token = secrets.token_urlsafe(32)
    expiry = datetime.fromisoformat(visit["scheduled_end"]) + timedelta(hours=2)
    conn.execute(
        "INSERT INTO qr_tokens(visit_request_id, token_hash, issued_at, expires_at, revoked_at) VALUES (?, ?, ?, ?, NULL) "
        "ON CONFLICT(visit_request_id) DO UPDATE SET token_hash=excluded.token_hash, issued_at=excluded.issued_at, expires_at=excluded.expires_at, revoked_at=NULL",
        (visit["id"], token_digest(token), iso(), iso(expiry)),
    )
    return token


def expire_stale_approvals(conn: sqlite3.Connection) -> None:
    cutoff = iso()
    stale = conn.execute(
        "SELECT v.id FROM visit_requests v JOIN qr_tokens q ON q.visit_request_id=v.id "
        "WHERE v.status='approved' AND q.expires_at<=?",
        (cutoff,),
    ).fetchall()
    if not stale:
        return
    conn.execute("BEGIN IMMEDIATE")
    stale = conn.execute(
        "SELECT v.id FROM visit_requests v JOIN qr_tokens q ON q.visit_request_id=v.id "
        "WHERE v.status='approved' AND q.expires_at<=?",
        (cutoff,),
    ).fetchall()
    for item in stale:
        visit_id = item["id"]
        changed = conn.execute(
            "UPDATE visit_requests SET status='expired', updated_at=? WHERE id=? AND status='approved'",
            (cutoff, visit_id),
        ).rowcount
        if changed:
            audit(conn, None, "expire", "visit_request", visit_id)


def checkin_or_checkout(body: QRBody, event_type: str, actor_id: int | None = None) -> dict:
    now = utc_now()
    expired = False
    result = None
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT q.*, v.status, v.scheduled_start, v.scheduled_end, v.id AS visit_id "
            "FROM qr_tokens q JOIN visit_requests v ON v.id = q.visit_request_id "
            "WHERE q.token_hash = ?",
            (token_digest(body.token),),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            raise HTTPException(status_code=404, detail="QR không hợp lệ")
        if event_type == "check_in":
            qr_expired = now >= datetime.fromisoformat(row["expires_at"])
            if row["status"] == "approved" and qr_expired:
                conn.execute("UPDATE visit_requests SET status='expired', updated_at=? WHERE id=?", (iso(now), row["visit_id"]))
                audit(conn, actor_id, "expire", "visit_request", row["visit_id"])
                expired = True
            elif row["status"] == "expired" and qr_expired:
                expired = True
            elif row["status"] != "approved":
                raise HTTPException(status_code=409, detail="Lịch hẹn chưa được duyệt hoặc khách đã check-in")
            else:
                start = datetime.fromisoformat(row["scheduled_start"])
                if now < start - timedelta(hours=1):
                    raise HTTPException(status_code=409, detail="Khách đến sớm hơn một giờ so với lịch hẹn")
                conn.execute("UPDATE visit_requests SET status='checked_in', updated_at=? WHERE id=?", (iso(now), row["visit_id"]))
        else:
            if row["status"] != "checked_in":
                raise HTTPException(status_code=409, detail="Khách chưa check-in hoặc đã check-out")
            # Allow a guest who is already inside to check out after the QR arrival window.
            conn.execute("UPDATE visit_requests SET status='checked_out', updated_at=? WHERE id=?", (iso(now), row["visit_id"]))
            conn.execute("UPDATE qr_tokens SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (iso(now), row["id"]))
        if not expired:
            conn.execute(
                "INSERT INTO visit_events(visit_request_id, event_type, event_at, recorded_by_user_id, device_name) VALUES (?, ?, ?, ?, ?)",
                (row["visit_id"], event_type, iso(now), actor_id, body.device_name),
            )
            audit(conn, actor_id, event_type, "visit_request", row["visit_id"], body.device_name)
            result = conn.execute(visit_select() + " WHERE v.id=?", (row["visit_id"],)).fetchone()
    if expired:
        raise HTTPException(status_code=410, detail="QR đã hết hạn")
    return {"message": "Đã check-in" if event_type == "check_in" else "Đã check-out", "visit": visit_public(result)}


@app.get("/health")
def health():
    return {"ok": True, "service": "VisitFlow", "database": str(get_db_path().name)}


@app.get("/api/setup/status")
def setup_status():
    with db_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"needs_admin": count == 0}


@app.post("/api/setup/admin", status_code=201)
def setup_admin(body: SetupAdmin):
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise HTTPException(status_code=409, detail="Tài khoản quản trị đã được khởi tạo")
        try:
            cur = conn.execute(
                "INSERT INTO users(username, full_name, password_hash, role, created_at) VALUES (?, ?, ?, 'admin', ?)",
                (body.username.strip(), body.full_name.strip(), password_hash(body.password), iso()),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
        audit(conn, cur.lastrowid, "setup_admin", "user", cur.lastrowid)
    return {"message": "Đã tạo tài khoản quản trị"}


@app.post("/api/auth/login")
def login(body: LoginBody):
    with db_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (body.username.strip(),)).fetchone()
    if row is None or not row["active"] or not password_matches(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Tên đăng nhập hoặc mật khẩu không đúng")
    return {"access_token": issue_jwt(row), "token_type": "bearer", "user": user_public(row)}


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)):
    return user


@app.get("/api/users", dependencies=[Depends(require_roles("admin"))])
def list_users():
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY full_name COLLATE NOCASE").fetchall()
    return [user_public(row) for row in rows]


@app.post("/api/users", status_code=201)
def create_user(body: UserCreate, user: dict = Depends(require_roles("admin"))):
    with db_conn() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO users(username, full_name, email, password_hash, role, department, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (body.username.strip(), body.full_name.strip(), body.email.strip(), password_hash(body.password), body.role, body.department.strip(), iso()),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Tên đăng nhập đã được sử dụng")
        row = conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
        audit(conn, user["id"], "create", "user", row["id"])
    return user_public(row)


@app.put("/api/users/{user_id}")
def update_user(user_id: int, body: UserUpdate, user: dict = Depends(require_roles("admin"))):
    if user_id == user["id"] and not body.active:
        raise HTTPException(status_code=409, detail="Không thể vô hiệu hóa tài khoản đang đăng nhập")
    if user_id == user["id"] and body.role != "admin":
        raise HTTPException(status_code=409, detail="Không thể đổi vai trò tài khoản quản trị đang đăng nhập")
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT role, active FROM users WHERE id=?", (user_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
        removing_last_admin = existing["role"] == "admin" and existing["active"] and (body.role != "admin" or not body.active)
        if removing_last_admin:
            other_admins = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND id<>?", (user_id,)
            ).fetchone()[0]
            if other_admins == 0:
                raise HTTPException(status_code=409, detail="Phải giữ lại ít nhất một quản trị viên đang hoạt động")
        cur = conn.execute(
            "UPDATE users SET full_name=?, email=?, role=?, department=?, active=? WHERE id=?",
            (body.full_name.strip(), body.email.strip(), body.role, body.department.strip(), int(body.active), user_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản")
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        audit(conn, user["id"], "update", "user", user_id)
    return user_public(row)


@app.get("/api/kiosk/hosts")
def kiosk_hosts():
    with db_conn() as conn:
        rows = conn.execute("SELECT id, full_name, department FROM users WHERE role='host' AND active=1 ORDER BY full_name COLLATE NOCASE").fetchall()
    return [dict(row) for row in rows]


@app.get("/api/guests")
def list_guests(user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM guests ORDER BY updated_at DESC, full_name COLLATE NOCASE").fetchall()
    return [dict(row) for row in rows]


@app.post("/api/guests", status_code=201)
def create_guest(body: GuestBody, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        cur = conn.execute(
            "INSERT INTO guests(full_name, phone, email, organization, document_type, document_last4, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (body.full_name.strip(), body.phone.strip(), body.email.strip(), body.organization.strip(),
             body.document_type, body.document_last4, iso(), iso()),
        )
        audit(conn, user["id"], "create", "guest", cur.lastrowid)
        row = conn.execute("SELECT * FROM guests WHERE id=?", (cur.lastrowid,)).fetchone()
    return dict(row)


@app.put("/api/guests/{guest_id}")
def update_guest(guest_id: int, body: GuestBody, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        cur = conn.execute(
            "UPDATE guests SET full_name=?, phone=?, email=?, organization=?, document_type=?, document_last4=?, updated_at=? WHERE id=?",
            (body.full_name.strip(), body.phone.strip(), body.email.strip(), body.organization.strip(),
             body.document_type, body.document_last4, iso(), guest_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Không tìm thấy khách")
        audit(conn, user["id"], "update", "guest", guest_id)
        row = conn.execute("SELECT * FROM guests WHERE id=?", (guest_id,)).fetchone()
    return dict(row)


@app.delete("/api/guests/{guest_id}", status_code=204)
def delete_guest(guest_id: int, user: dict = Depends(require_roles("admin", "receptionist"))):
    with db_conn() as conn:
        try:
            cur = conn.execute("DELETE FROM guests WHERE id=?", (guest_id,))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Khách đã có lịch sử ra vào nên không thể xóa")
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Không tìm thấy khách")
        audit(conn, user["id"], "delete", "guest", guest_id)


@app.get("/api/sites")
def list_sites(user: dict = Depends(current_user)):
    with db_conn() as conn:
        rows = conn.execute("SELECT * FROM sites WHERE active=1 ORDER BY name").fetchall()
    return [dict(row) for row in rows]


@app.post("/api/visits", status_code=201)
def create_visit(body: VisitBody, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    host_id = user["id"] if user["role"] == "host" else body.host_user_id
    if host_id is None:
        raise HTTPException(status_code=422, detail="Cần chọn nhân viên chủ trì")
    start, end = iso(body.scheduled_start), iso(body.scheduled_end)
    with db_conn() as conn:
        site_id = body.site_id if body.site_id is not None else default_site_id(conn)
        if not conn.execute("SELECT 1 FROM guests WHERE id=?", (body.guest_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy khách")
        host = conn.execute("SELECT id FROM users WHERE id=? AND role='host' AND active=1", (host_id,)).fetchone()
        if host is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên chủ trì")
        if not conn.execute("SELECT 1 FROM sites WHERE id=? AND active=1", (site_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy cơ sở")
        cur = conn.execute(
            "INSERT INTO visit_requests(guest_id, site_id, host_user_id, purpose, access_area, visitor_count, scheduled_start, scheduled_end, source, created_by_user_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'staff', ?, ?, ?)",
            (body.guest_id, site_id, host_id, body.purpose.strip(), body.access_area.strip(), body.visitor_count,
             start, end, user["id"], iso(), iso()),
        )
        audit(conn, user["id"], "create", "visit_request", cur.lastrowid)
        row = conn.execute(visit_select() + " WHERE v.id=?", (cur.lastrowid,)).fetchone()
    return visit_public(row)


@app.get("/api/visits")
def list_visits(status_filter: str | None = None, user: dict = Depends(require_roles("admin", "receptionist", "host", "security"))):
    allowed_status = {"pending", "approved", "rejected", "cancelled", "checked_in", "checked_out", "expired"}
    if status_filter and status_filter not in allowed_status:
        raise HTTPException(status_code=422, detail="Trạng thái không hợp lệ")
    sql, params = visit_select(), []
    filters = []
    if user["role"] == "host":
        filters.append("v.host_user_id=?")
        params.append(user["id"])
    if status_filter:
        filters.append("v.status=?")
        params.append(status_filter)
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    sql += " ORDER BY v.scheduled_start DESC LIMIT 500"
    with db_conn() as conn:
        expire_stale_approvals(conn)
        rows = conn.execute(sql, params).fetchall()
    return [visit_public(row) for row in rows]


@app.put("/api/visits/{visit_id}")
def update_visit(visit_id: int, body: VisitUpdate, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    host_id = user["id"] if user["role"] == "host" else body.host_user_id
    if host_id is None:
        raise HTTPException(status_code=422, detail="Cần chọn nhân viên chủ trì")
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        site_id = body.site_id if body.site_id is not None else default_site_id(conn)
        visit = require_visit_access(conn, visit_id, user)
        if visit["status"] != "pending":
            raise HTTPException(status_code=409, detail="Chỉ cập nhật được lịch đang chờ duyệt")
        if not conn.execute("SELECT 1 FROM guests WHERE id=?", (body.guest_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy khách")
        if not conn.execute("SELECT 1 FROM users WHERE id=? AND role='host' AND active=1", (host_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên chủ trì")
        if not conn.execute("SELECT 1 FROM sites WHERE id=? AND active=1", (site_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Không tìm thấy cơ sở")
        conn.execute(
            "UPDATE visit_requests SET guest_id=?, site_id=?, host_user_id=?, purpose=?, access_area=?, visitor_count=?, scheduled_start=?, scheduled_end=?, updated_at=? WHERE id=?",
            (body.guest_id, site_id, host_id, body.purpose.strip(), body.access_area.strip(), body.visitor_count,
             iso(body.scheduled_start), iso(body.scheduled_end), iso(), visit_id),
        )
        audit(conn, user["id"], "update", "visit_request", visit_id)
        row = conn.execute(visit_select() + " WHERE v.id=?", (visit_id,)).fetchone()
    return visit_public(row)


@app.post("/api/kiosk/visits", status_code=201)
def kiosk_register(body: KioskVisitBody):
    now = utc_now()
    end = now + timedelta(hours=3)
    with db_conn() as conn:
        site_id = default_site_id(conn)
        host = conn.execute("SELECT id FROM users WHERE id=? AND role='host' AND active=1", (body.host_user_id,)).fetchone()
        if host is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhân viên chủ trì")
        guest = conn.execute("SELECT id FROM guests WHERE phone=? ORDER BY id DESC LIMIT 1", (body.phone,)).fetchone()
        if guest:
            # A public kiosk has not verified phone ownership; do not let it rewrite a guest profile.
            guest_id = guest["id"]
        else:
            cur = conn.execute(
                "INSERT INTO guests(full_name, phone, email, organization, document_type, document_last4, created_at, updated_at) VALUES (?, ?, ?, ?, 'cccd', '', ?, ?)",
                (body.full_name, body.phone, body.email, body.organization, iso(), iso()),
            )
            guest_id = cur.lastrowid
        cur = conn.execute(
            "INSERT INTO visit_requests(guest_id, site_id, host_user_id, purpose, access_area, visitor_count, scheduled_start, scheduled_end, source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'kiosk', ?, ?)",
            (guest_id, site_id, body.host_user_id, body.purpose, body.access_area, body.visitor_count,
             iso(now), iso(end), iso(now), iso(now)),
        )
        audit(conn, None, "kiosk_register", "visit_request", cur.lastrowid)
    return {"message": "Đã gửi yêu cầu. Vui lòng chờ nhân viên chủ trì phê duyệt."}


@app.post("/api/visits/{visit_id}/approve")
def approve_visit(visit_id: int, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        visit = require_visit_access(conn, visit_id, user)
        if visit["status"] != "pending":
            raise HTTPException(status_code=409, detail="Chỉ duyệt được yêu cầu đang chờ")
        expires_at = datetime.fromisoformat(visit["scheduled_end"]) + timedelta(hours=2)
        if expires_at <= utc_now():
            raise HTTPException(status_code=409, detail="Lịch đã quá hạn cấp QR. Hãy sửa thời gian rồi duyệt lại.")
        token = make_visit_token(conn, visit)
        conn.execute(
            "UPDATE visit_requests SET status='approved', approved_by_user_id=?, approved_at=?, updated_at=?, rejection_reason='' WHERE id=?",
            (user["id"], iso(), iso(), visit_id),
        )
        audit(conn, user["id"], "approve", "visit_request", visit_id)
        row = conn.execute(visit_select() + " WHERE v.id=?", (visit_id,)).fetchone()
    return {"visit": visit_public(row), "qr_token": token, "qr_image_data_uri": make_qr_data_uri(token)}


@app.post("/api/visits/{visit_id}/reissue-qr")
def reissue_visit_qr(visit_id: int, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    """Issue a fresh QR for an approved or checked-in visit; the previous code stops working."""
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        visit = require_visit_access(conn, visit_id, user)
        if visit["status"] not in ("approved", "checked_in"):
            raise HTTPException(status_code=409, detail="Chỉ mở lại được mã QR của lịch đã duyệt hoặc khách đang ở trong")
        expires_at = datetime.fromisoformat(visit["scheduled_end"]) + timedelta(hours=2)
        if visit["status"] == "approved" and expires_at <= utc_now():
            raise HTTPException(status_code=409, detail="Lịch đã quá hạn cấp QR. Hãy tạo lịch mới.")
        token = make_visit_token(conn, visit)
        audit(conn, user["id"], "reissue_qr", "visit_request", visit_id)
        row = conn.execute(visit_select() + " WHERE v.id=?", (visit_id,)).fetchone()
    return {"visit": visit_public(row), "qr_token": token, "qr_image_data_uri": make_qr_data_uri(token), "reissued": True}


@app.post("/api/visits/{visit_id}/reject")
def reject_visit(visit_id: int, body: RejectBody, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        visit = require_visit_access(conn, visit_id, user)
        if visit["status"] != "pending":
            raise HTTPException(status_code=409, detail="Chỉ từ chối được yêu cầu đang chờ")
        conn.execute(
            "UPDATE visit_requests SET status='rejected', rejection_reason=?, updated_at=? WHERE id=?",
            (body.reason, iso(), visit_id),
        )
        audit(conn, user["id"], "reject", "visit_request", visit_id, body.reason)
    return {"message": "Đã từ chối yêu cầu"}


@app.post("/api/visits/{visit_id}/cancel")
def cancel_visit(visit_id: int, user: dict = Depends(require_roles("admin", "receptionist", "host"))):
    with db_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        visit = require_visit_access(conn, visit_id, user)
        if visit["status"] not in ("pending", "approved"):
            raise HTTPException(status_code=409, detail="Không thể hủy lịch ở trạng thái hiện tại")
        conn.execute("UPDATE visit_requests SET status='cancelled', updated_at=? WHERE id=?", (iso(), visit_id))
        conn.execute("UPDATE qr_tokens SET revoked_at=? WHERE visit_request_id=? AND revoked_at IS NULL", (iso(), visit_id))
        audit(conn, user["id"], "cancel", "visit_request", visit_id)
    return {"message": "Đã hủy lịch hẹn"}


@app.post("/api/check-in")
def check_in(body: QRBody, user: dict = Depends(require_roles("admin", "receptionist", "security"))):
    return checkin_or_checkout(body, "check_in", user["id"])


@app.post("/api/check-out")
def check_out(body: QRBody, user: dict = Depends(require_roles("admin", "receptionist", "security"))):
    return checkin_or_checkout(body, "check_out", user["id"])


@app.post("/api/kiosk/check-in")
def kiosk_check_in(body: QRBody):
    return checkin_or_checkout(body, "check_in", None)


@app.post("/api/kiosk/check-out")
def kiosk_check_out(body: QRBody):
    return checkin_or_checkout(body, "check_out", None)


@app.get("/api/history")
def history(user: dict = Depends(require_roles("admin", "receptionist", "host", "security"))):
    sql = """
        SELECT e.id, e.event_type, e.event_at, e.device_name,
               g.full_name AS guest_name, g.phone AS guest_phone,
               u.full_name AS host_name, v.purpose, v.status
        FROM visit_events e
        JOIN visit_requests v ON v.id=e.visit_request_id
        JOIN guests g ON g.id=v.guest_id
        JOIN users u ON u.id=v.host_user_id
    """
    params: tuple = ()
    if user["role"] == "host":
        sql += " WHERE v.host_user_id=?"
        params = (user["id"],)
    sql += " ORDER BY e.event_at DESC LIMIT 1000"
    with db_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/dashboard")
def dashboard(user: dict = Depends(require_roles("admin", "receptionist", "host", "security"))):
    today_start, tomorrow_start = local_day_utc_bounds()
    now = iso()
    with db_conn() as conn:
        expire_stale_approvals(conn)
        where = " WHERE host_user_id=?" if user["role"] == "host" else ""
        params = (user["id"],) if where else ()
        counts = conn.execute(
            "SELECT status, COUNT(*) AS total FROM visit_requests" + where + " GROUP BY status", params
        ).fetchall()
        today_params = (user["id"], today_start, tomorrow_start) if where else (today_start, tomorrow_start)
        today_sql = "SELECT COUNT(*) FROM visit_requests WHERE scheduled_start>=? AND scheduled_start<?"
        if where:
            today_sql = "SELECT COUNT(*) FROM visit_requests WHERE host_user_id=? AND scheduled_start>=? AND scheduled_start<?"
        today_count = conn.execute(today_sql, today_params).fetchone()[0]
        inside_sql = "SELECT COUNT(*) FROM visit_requests WHERE status='checked_in'"
        inside_params: tuple = ()
        if where:
            inside_sql += " AND host_user_id=?"
            inside_params = (user["id"],)
        inside_count = conn.execute(inside_sql, inside_params).fetchone()[0]
        event_sql = """
            SELECT e.event_type, e.event_at
            FROM visit_events e
            JOIN visit_requests v ON v.id=e.visit_request_id
            WHERE e.event_at>=? AND e.event_at<?
        """
        event_params: tuple = (today_start, tomorrow_start)
        if where:
            event_sql += " AND v.host_user_id=?"
            event_params += (user["id"],)
        events = conn.execute(event_sql, event_params).fetchall()
        upcoming_sql = "SELECT COUNT(*) FROM visit_requests WHERE status='approved' AND scheduled_start>=?"
        upcoming_params: tuple = (now,)
        if where:
            upcoming_sql += " AND host_user_id=?"
            upcoming_params += (user["id"],)
        upcoming_count = conn.execute(upcoming_sql, upcoming_params).fetchone()[0]

    hourly = [{"hour": hour, "check_ins": 0, "check_outs": 0} for hour in range(24)]
    for event in events:
        try:
            local_hour = datetime.fromisoformat(event["event_at"]).astimezone().hour
        except (TypeError, ValueError):
            continue
        key = "check_ins" if event["event_type"] == "check_in" else "check_outs"
        hourly[local_hour][key] += 1
    result = {status: 0 for status in ("pending", "approved", "rejected", "cancelled", "checked_in", "checked_out", "expired")}
    result.update({row["status"]: row["total"] for row in counts})
    result.update({
        "today": today_count,
        "currently_inside": inside_count,
        "checkins_today": sum(1 for event in events if event["event_type"] == "check_in"),
        "checkouts_today": sum(1 for event in events if event["event_type"] == "check_out"),
        "upcoming": upcoming_count,
        "hourly": hourly,
    })
    return result


init_db()
