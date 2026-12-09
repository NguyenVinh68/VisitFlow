from __future__ import annotations

import argparse
import base64
import csv
import io
import os
import tkinter as tk
from datetime import datetime, timedelta, timezone
from tkinter import filedialog, messagebox, simpledialog, ttk

import requests
from PIL import Image, ImageEnhance, ImageFilter, ImageTk


API_URL = os.environ.get("VISITFLOW_API_URL", "http://127.0.0.1:8765").rstrip("/")
STATUS_LABELS = {
    "pending": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối",
    "cancelled": "Đã hủy", "checked_in": "Đang ở trong", "checked_out": "Đã rời đi", "expired": "Hết hạn",
}
ROLE_LABELS = {"admin": "Quản trị", "receptionist": "Lễ tân", "host": "Nhân viên chủ trì", "security": "Bảo vệ"}


class ApiError(Exception):
    pass


def format_local_datetime(value: str) -> str:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return str(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


class ApiClient:
    def __init__(self):
        self.session = requests.Session()
        self.token: str | None = None

    def request(self, method: str, path: str, data: dict | None = None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = self.session.request(method, API_URL + path, json=data, headers=headers, timeout=12)
        except requests.RequestException as exc:
            raise ApiError(f"Không kết nối được VisitFlow API tại {API_URL}.\n\n{exc}") from exc
        if not response.ok:
            try:
                payload = response.json()
            except ValueError:
                payload = response.text
            detail = payload.get("detail", response.text) if isinstance(payload, dict) else payload
            if isinstance(detail, list):
                detail = "; ".join(item.get("msg", str(item)) if isinstance(item, dict) else str(item) for item in detail)
            raise ApiError(str(detail))
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(f"VisitFlow API trả dữ liệu không hợp lệ (HTTP {response.status_code}).") from exc

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, data: dict):
        return self.request("POST", path, data)

    def put(self, path: str, data: dict):
        return self.request("PUT", path, data)

    def delete(self, path: str):
        return self.request("DELETE", path)


def show_api_error(exc: Exception):
    messagebox.showerror("VisitFlow", str(exc))


def open_form_dialog(parent, title: str, subtitle: str, size: tuple[int, int] = (720, 600)):
    width, height = size
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent.winfo_toplevel())
    win.configure(bg="#F3F6FA")
    win.minsize(width, height)
    win.geometry(f"{width}x{height}")
    win.update_idletasks()
    owner = parent.winfo_toplevel()
    x = owner.winfo_rootx() + max(0, (owner.winfo_width() - width) // 2)
    y = owner.winfo_rooty() + max(0, (owner.winfo_height() - height) // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")

    outer = tk.Frame(win, bg="#F3F6FA", padx=18, pady=18)
    outer.pack(fill="both", expand=True)
    header = tk.Frame(outer, bg="#152D48", padx=20, pady=15)
    header.pack(fill="x")
    tk.Frame(header, bg="#60A5FA", width=4).pack(side="left", fill="y", padx=(0, 12))
    title_block = tk.Frame(header, bg="#152D48")
    title_block.pack(side="left", fill="x", expand=True)
    tk.Label(title_block, text=title, bg="#152D48", fg="white", font=("Segoe UI", 15, "bold")).pack(anchor="w")
    tk.Label(title_block, text=subtitle, bg="#152D48", fg="#C5D3E1", font=("Segoe UI", 9), wraplength=width - 100, justify="left").pack(anchor="w", pady=(3, 0))
    card = tk.Frame(outer, bg="white", padx=20, pady=18, highlightthickness=1, highlightbackground="#E0E6EE")
    card.pack(fill="both", expand=True, pady=(12, 0))
    win.grab_set()
    return win, card


def add_form_field(parent, label: str, widget_factory, *args, required: bool = False, helper: str = "", **kwargs):
    field = tk.Frame(parent, bg="white")
    label_row = tk.Frame(field, bg="white")
    label_row.pack(fill="x", pady=(0, 5))
    tk.Label(label_row, text=label, bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(side="left")
    if required:
        tk.Label(label_row, text=" *", bg="white", fg="#D04444", font=("Segoe UI", 9, "bold")).pack(side="left")
    widget = widget_factory(field, *args, **kwargs)
    widget.pack(fill="x")
    tk.Label(
        field, text=helper, bg="white", fg="#8793A4", font=("Segoe UI", 8),
        wraplength=340, justify="left", anchor="nw", height=2
    ).pack(anchor="w", fill="x", pady=(4, 0))
    return field, widget


class VisitFlowApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.api = ApiClient()
        self.user: dict | None = None
        self.root.title("VisitFlow | Quản lý khách ra vào")
        self.root.geometry("1580x940")
        self.root.minsize(1100, 700)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.root.configure(bg="#f3f6fb")
        self.show_auth()

    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()

    def show_auth(self):
        self.clear()
        for shortcut in ("<F5>", "<Control-f>", "<Escape>"):
            self.root.unbind(shortcut)
        outer = tk.Frame(self.root, bg="#EEF2F8")
        outer.pack(fill="both", expand=True)
        card = tk.Frame(outer, bg="white", highlightthickness=1, highlightbackground="#DCE4EE")
        card.place(relx=0.5, rely=0.48, anchor="center", width=1120, height=650)
        card.pack_propagate(False)

        welcome = tk.Frame(card, bg="#112A46", width=420)
        welcome.pack(side="left", fill="y")
        welcome.pack_propagate(False)
        tk.Frame(welcome, bg="#2F6FED", height=4).pack(fill="x")
        brand = tk.Frame(welcome, bg="#112A46", padx=34, pady=26)
        brand.pack(fill="x")
        tk.Label(brand, text="V", bg="#E7EFFF", fg="#3159B7", font=("Segoe UI", 15, "bold"), width=3, height=2).pack(side="left", padx=(0, 11))
        brand_text = tk.Frame(brand, bg="#112A46")
        brand_text.pack(side="left")
        tk.Label(brand_text, text="VISITFLOW", bg="#112A46", fg="white", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(brand_text, text="VISITOR MANAGEMENT", bg="#112A46", fg="#A7BED8", font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(3, 0))
        tk.Label(welcome, text="Đón tiếp an tâm.\nRa vào kiểm soát.", bg="#112A46", fg="white", font=("Segoe UI", 24, "bold"), justify="left").pack(anchor="w", padx=34, pady=(15, 9))
        tk.Label(welcome, text="Một điểm chạm cho toàn bộ hành trình khách đến doanh nghiệp của bạn.", bg="#112A46", fg="#B8C8D9", font=("Segoe UI", 10), justify="left", wraplength=342).pack(anchor="w", padx=34)

        art = tk.Canvas(welcome, width=350, height=205, bg="#183954", highlightthickness=0)
        art.pack(padx=34, pady=(21, 17), fill="x")
        art.create_rectangle(0, 151, 350, 205, fill="#1E4863", outline="")
        art.create_rectangle(32, 56, 133, 151, fill="#54758E", outline="")
        art.create_rectangle(45, 70, 64, 90, fill="#B8D6EA", outline="")
        art.create_rectangle(77, 70, 96, 90, fill="#B8D6EA", outline="")
        art.create_rectangle(45, 103, 64, 123, fill="#B8D6EA", outline="")
        art.create_rectangle(77, 103, 96, 123, fill="#B8D6EA", outline="")
        art.create_rectangle(153, 35, 242, 151, fill="#7894A8", outline="")
        art.create_rectangle(167, 52, 185, 72, fill="#D4E4F0", outline="")
        art.create_rectangle(197, 52, 215, 72, fill="#D4E4F0", outline="")
        art.create_rectangle(167, 87, 185, 107, fill="#D4E4F0", outline="")
        art.create_rectangle(197, 87, 215, 107, fill="#D4E4F0", outline="")
        art.create_rectangle(258, 85, 326, 160, fill="white", outline="")
        art.create_text(292, 97, text="VISITOR PASS", fill="#38536E", font=("Segoe UI", 7, "bold"))
        art.create_rectangle(275, 109, 309, 143, fill="#EEF3FA", outline="")
        for x, y, size in ((278,112,8),(290,112,5),(300,112,8),(278,124,5),(287,123,9),(300,125,5),(278,134,8),(291,134,5),(300,133,9)):
            art.create_rectangle(x, y, x+size, y+size, fill="#3159B7", outline="")
        art.create_oval(107, 112, 127, 132, fill="#E9BCA1", outline="")
        art.create_rectangle(111, 132, 124, 160, fill="#2F6FED", outline="")
        art.create_line(116, 158, 110, 174, fill="#D8E2EE", width=4)
        art.create_line(120, 158, 127, 174, fill="#D8E2EE", width=4)
        features = tk.Frame(welcome, bg="#112A46", padx=34)
        features.pack(fill="x")
        for text in ("✓  Phê duyệt lịch hẹn nhanh", "✓  Mã QR riêng cho từng lượt", "✓  Nhật ký ra vào rõ ràng"):
            tk.Label(features, text=text, bg="#112A46", fg="#D6E2EE", font=("Segoe UI", 9), anchor="w").pack(fill="x", pady=3)

        form = tk.Frame(card, bg="white", padx=58, pady=48)
        form.pack(side="left", fill="both", expand=True)
        tk.Label(form, text="CỔNG ĐIỀU HÀNH VISITFLOW", bg="white", fg="#3159B7", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(form, text="Chào mừng trở lại", bg="white", fg="#16263C", font=("Segoe UI", 24, "bold")).pack(anchor="w", pady=(7, 4))
        tk.Label(form, text="Đăng nhập để quản lý khách, lịch hẹn và hoạt động ra vào.", bg="white", fg="#77869A", font=("Segoe UI", 9), wraplength=510, justify="left").pack(anchor="w", pady=(0, 20))

        try:
            setup = self.api.get("/api/setup/status")
        except ApiError as exc:
            tk.Label(form, text="API CHƯA SẴN SÀNG", bg="#FFF0EE", fg="#B42318", font=("Segoe UI", 9, "bold"), padx=10, pady=8).pack(anchor="w")
            tk.Label(form, text=str(exc), bg="white", fg="#526174", wraplength=490, justify="left").pack(anchor="w", pady=10)
            ttk.Button(form, text="Thử kết nối lại", command=self.show_auth, style="Primary.TButton").pack(anchor="w", pady=(6, 0), ipady=5)
            return

        if setup.get("needs_admin"):
            tk.Label(form, text="Thiết lập lần đầu", bg="#FFF6DF", fg="#815500", font=("Segoe UI", 8, "bold"), padx=9, pady=5).pack(anchor="w", pady=(0, 4))
            self._auth_field(form, "Tên đăng nhập", "username")
            self._auth_field(form, "Họ tên quản trị viên", "full_name")
            self._auth_field(form, "Mật khẩu (ít nhất 10 ký tự)", "password", True)
            action = ttk.Button(form, text="Tạo tài khoản quản trị  →", command=self.create_first_admin, style="Primary.TButton")
            action.pack(fill="x", pady=(19, 0), ipady=7)
        else:
            self._auth_field(form, "Tên đăng nhập", "username")
            self._auth_field(form, "Mật khẩu", "password", True)
            self.auth_feedback = tk.Label(form, text="", bg="white", fg="#B42318", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=500)
            self.auth_feedback.pack(fill="x", pady=(10, 0))
            action = ttk.Button(form, text="Đăng nhập hệ thống  →", command=self.login, style="Primary.TButton")
            action.pack(fill="x", pady=(13, 0), ipady=8)
            self.root.bind("<Return>", lambda _event: self.login())
            self.auth_username.focus_set()
        tk.Frame(form, bg="#E8EDF3", height=1).pack(fill="x", pady=(26, 13))
        security = tk.Frame(form, bg="white")
        security.pack(fill="x")
        tk.Label(security, text="●  KẾT NỐI NỘI BỘ", bg="white", fg="#14816B", font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(security, text="Dữ liệu lưu trong SQLite", bg="white", fg="#8995A4", font=("Segoe UI", 8)).pack(side="right")
        tk.Label(form, text="Tài khoản truy cập do quản trị viên cấp. Nếu gặp sự cố, liên hệ bộ phận IT.", bg="white", fg="#9AA4B1", font=("Segoe UI", 8), wraplength=500, justify="left").pack(anchor="w", pady=(12, 0))

    def _auth_field(self, parent, label, key, secret=False):
        tk.Label(parent, text=label, bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(9, 5))
        field = tk.Frame(parent, bg="white", highlightthickness=1, highlightbackground="#D6DEE8")
        field.pack(fill="x")
        entry = ttk.Entry(field, show="●" if secret else "", style="Search.TEntry")
        entry.pack(side="left", fill="x", expand=True, padx=(10, 3), ipady=7)
        if secret:
            def toggle_password():
                hidden = bool(entry.cget("show"))
                entry.configure(show="" if hidden else "●")
                reveal.configure(text="Ẩn" if hidden else "Hiện")
            reveal = tk.Button(field, text="Hiện", command=toggle_password, relief="flat", borderwidth=0, bg="white", fg="#50647D", activebackground="white", font=("Segoe UI", 8, "bold"), cursor="hand2", padx=10)
            reveal.pack(side="right")
        setattr(self, f"auth_{key}", entry)

    def create_first_admin(self):
        username = self.auth_username.get().strip()
        full_name = self.auth_full_name.get().strip()
        password = self.auth_password.get()
        if not username or not full_name or len(password) < 10:
            messagebox.showwarning("Thiếu thông tin", "Nhập đủ thông tin và dùng mật khẩu ít nhất 10 ký tự.")
            return
        try:
            self.api.post("/api/setup/admin", {"username": username, "full_name": full_name, "password": password})
        except ApiError as exc:
            show_api_error(exc)
            return
        messagebox.showinfo("VisitFlow", "Đã tạo tài khoản quản trị. Hãy đăng nhập.")
        self.show_auth()

    def login(self):
        username = getattr(self, "auth_username", None)
        password = getattr(self, "auth_password", None)
        if username is None or password is None:
            return
        try:
            result = self.api.post("/api/auth/login", {"username": username.get().strip(), "password": password.get()})
        except ApiError as exc:
            feedback = getattr(self, "auth_feedback", None)
            if feedback is not None and feedback.winfo_exists():
                feedback.configure(text=str(exc), fg="#B42318")
            else:
                show_api_error(exc)
            return
        self.api.token = result["access_token"]
        self.user = result["user"]
        self.root.unbind("<Return>")
        self.show_main()

    def logout(self):
        self.api.token = None
        self.user = None
        self.show_auth()

    def show_main(self):
        self.clear()
        self.root.configure(bg="#F3F6FA")
        header = tk.Frame(self.root, bg="white", height=76, padx=22, pady=10, highlightthickness=1, highlightbackground="#E4EAF1")
        header.pack(fill="x")
        header.pack_propagate(False)
        header.grid_columnconfigure(1, weight=1)

        brand = tk.Frame(header, bg="white")
        brand.grid(row=0, column=0, sticky="w", padx=(0, 28))
        tk.Label(brand, text="V", bg="#EAF3FF", fg="#2453B2", font=("Segoe UI", 16, "bold"), width=2, height=1).pack(side="left", padx=(0, 11), ipady=4)
        brand_text = tk.Frame(brand, bg="white")
        brand_text.pack(side="left")
        tk.Label(brand_text, text="HỆ THỐNG QUẢN LÝ KHÁCH RA VÀO", bg="white", fg="#13233A", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(brand_text, text="Tòa nhà văn phòng & Doanh nghiệp", bg="white", fg="#738196", font=("Segoe UI", 8)).pack(anchor="w", pady=(2, 0))

        search_area = tk.Frame(header, bg="white")
        search_area.grid(row=0, column=1, sticky="ew", padx=(0, 20))
        search_area.grid_columnconfigure(0, weight=1)
        search_line = tk.Frame(search_area, bg="#FFFFFF", highlightthickness=1, highlightbackground="#D5DDE8")
        search_line.grid(row=0, column=0, sticky="ew")
        tk.Label(search_line, text="⌕", bg="white", fg="#728198", font=("Segoe UI Symbol", 15)).pack(side="left", padx=(10, 5))
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(search_line, textvariable=self.search_var, style="Search.TEntry")
        search_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))
        tk.Button(search_line, text="×", command=lambda: self.search_var.set(""), relief="flat", borderwidth=0, bg="white", fg="#8A96A5", activebackground="white", font=("Segoe UI", 13), cursor="hand2", padx=8).pack(side="right")
        self.search_var.trace_add("write", lambda *_args: getattr(self, "dashboard_tab", None) and self.dashboard_tab.refresh_table())
        quick = tk.Frame(search_area, bg="white")
        quick.grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.header_filters = {}
        for label, key, fg, bg in (("Hôm nay", "today", "#2453B2", "#EAF0FF"), ("Chờ duyệt", "pending", "#975A00", "#FFF2CE"), ("Đang ở trong", "inside", "#087253", "#DDF7ED")):
            chip = tk.Button(quick, text=label, relief="flat", borderwidth=0, bg=bg, fg=fg, activebackground=bg,
                             font=("Segoe UI", 8, "bold"), padx=9, pady=2, cursor="hand2",
                             command=lambda value=key: getattr(self, "dashboard_tab", None) and self.dashboard_tab.set_filter(value))
            chip.pack(side="left", padx=(0, 6))
            self.header_filters[key] = chip

        utility = tk.Frame(header, bg="white")
        utility.grid(row=0, column=2, sticky="e")
        self.api_status = tk.Label(utility, text="●", bg="white", fg="#119778", font=("Segoe UI", 11, "bold"))
        self.api_status.pack(side="left", padx=(0, 12))
        pending = getattr(self, "dashboard_tab", None)
        pending_count = pending.last_data.get("pending", 0) if pending else 0
        notice = tk.Button(utility, text=f"🔔  {pending_count}", command=lambda: getattr(self, "dashboard_tab", None) and self.dashboard_tab.set_filter("pending"),
                           bg="white", fg="#526174", activebackground="#F1F5F9", relief="flat", font=("Segoe UI Symbol", 11), cursor="hand2")
        notice.pack(side="left", padx=(0, 12))
        self.root.pending_button = notice
        tk.Frame(utility, bg="#E4EAF1", width=1, height=30).pack(side="left", padx=(0, 12))
        self.clock_label = tk.Label(utility, text="", bg="white", fg="#344054", font=("Segoe UI", 9))
        self.clock_label.pack(side="left", padx=(0, 14))
        tk.Frame(utility, bg="#E4EAF1", width=1, height=30).pack(side="left", padx=(0, 12))
        initials = "".join(part[0] for part in self.user["full_name"].split()[:2]).upper() or "VF"
        tk.Label(utility, text=initials, bg="#E8EEF5", fg="#34506E", font=("Segoe UI", 9, "bold"), width=3, height=2).pack(side="left", padx=(0, 8))
        profile = tk.Frame(utility, bg="white")
        profile.pack(side="left", padx=(0, 10))
        tk.Label(profile, text=self.user["full_name"], bg="white", fg="#203047", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(profile, text=ROLE_LABELS.get(self.user["role"], self.user["role"]), bg="white", fg="#7A8798", font=("Segoe UI", 8)).pack(anchor="w")
        ttk.Button(utility, text="↪", command=self.logout, style="Quiet.TButton", width=3).pack(side="left")
        self.root.api_status_label = self.api_status

        body = tk.Frame(self.root, bg="#F3F6FA")
        body.pack(fill="both", expand=True)
        rail = tk.Frame(body, bg="white", width=58, highlightthickness=1, highlightbackground="#E4EAF1")
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        page_host = tk.Frame(body, bg="#F3F6FA")
        page_host.pack(side="left", fill="both", expand=True)
        page_host.rowconfigure(0, weight=1)
        page_host.columnconfigure(0, weight=1)
        self.tabs = page_host
        pages = []
        route_by_title = {}

        def show_page(page):
            page.tkraise()
            for other_page, button, marker in pages:
                active = other_page is page
                button.configure(bg="#EAF1FF" if active else "white", fg="#2453B2" if active else "#65758A")
                marker.configure(bg="#2453B2" if active else "white")

        def add_page(page, title, icon):
            page.grid(row=0, column=0, sticky="nsew")
            button_wrap = tk.Frame(rail, bg="white", height=49)
            button_wrap.pack(fill="x", pady=(7, 0))
            button_wrap.pack_propagate(False)
            marker = tk.Frame(button_wrap, bg="white", width=3)
            marker.pack(side="left", fill="y")
            button = tk.Button(button_wrap, text=icon, relief="flat", borderwidth=0, bg="white", fg="#65758A",
                               activebackground="#EAF1FF", activeforeground="#2453B2", font=("Segoe UI Symbol", 16),
                               cursor="hand2", command=lambda p=page: show_page(p))
            button.pack(side="left", fill="both", expand=True, padx=(4, 7), pady=4)
            def show_tooltip(event, target=button, caption=title):
                tooltip = tk.Toplevel(self.root)
                tooltip.wm_overrideredirect(True)
                tooltip.wm_geometry(f"+{event.x_root + 12}+{event.y_root - 6}")
                tk.Label(tooltip, text=caption, bg="#18324B", fg="white", font=("Segoe UI", 8), padx=9, pady=5).pack()
                target._visitflow_tooltip = tooltip

            def hide_tooltip(_event, target=button):
                tooltip = getattr(target, "_visitflow_tooltip", None)
                if tooltip is not None and tooltip.winfo_exists():
                    tooltip.destroy()
                target._visitflow_tooltip = None

            button.bind("<Enter>", show_tooltip)
            button.bind("<Leave>", hide_tooltip)
            pages.append((page, button, marker))
            route_by_title[title] = page

        def navigate(title):
            page = route_by_title.get(title)
            if page is not None:
                show_page(page)

        self.root.title("VisitFlow | Quản lý khách ra vào")
        self._update_clock()

        role = self.user["role"]
        if role in ("admin", "receptionist", "host", "security"):
            self.dashboard_tab = DashboardTab(page_host, self.api, self.user, navigate, self.search_var)
            add_page(self.dashboard_tab, "Tổng quan", "⌂")
        if role in ("admin", "receptionist", "host", "security"):
            self.visits_tab = VisitsTab(page_host, self.api, self.user)
            add_page(self.visits_tab, "Lịch hẹn", "▣")
        if role in ("admin", "receptionist", "host"):
            self.guests_tab = GuestsTab(page_host, self.api, role)
            add_page(self.guests_tab, "Khách", "♙")
        if role in ("admin", "receptionist", "security"):
            self.check_tab = CheckTab(page_host, self.api, self.user)
            add_page(self.check_tab, "Check-in / Check-out", "⇄")
        if role in ("admin", "receptionist"):
            self.kiosk_tab = KioskRegistrationTab(page_host, self.api)
            add_page(self.kiosk_tab, "Đăng ký tại kiosk", "▦")
        self.history_tab = HistoryTab(page_host, self.api)
        add_page(self.history_tab, "Lịch sử ra vào", "◷")
        if role == "admin":
            self.users_tab = UsersTab(page_host, self.api)
            add_page(self.users_tab, "Nhân viên", "⚙")
        self.root._visitflow_routes = route_by_title
        self.root.bind("<F5>", lambda _event: self.dashboard_tab.refresh() if hasattr(self, "dashboard_tab") else None)
        self.root.bind("<Control-f>", lambda _event: search_entry.focus_set())
        self.root.bind("<Escape>", self._reset_dashboard_filters)
        if pages:
            first_page = pages[0]
            show_page(first_page[0])

    def _reset_dashboard_filters(self, _event=None):
        dashboard = getattr(self, "dashboard_tab", None)
        if dashboard is not None and dashboard.winfo_exists():
            self.search_var.set("")
            dashboard.period_var.set("Tất cả thời gian")
            dashboard.site_var.set("Tất cả cơ sở")
            dashboard.source_var.set("Tất cả nguồn")
            dashboard.period_filter = "Tất cả thời gian"
            dashboard.site_filter = "Tất cả cơ sở"
            dashboard.source_filter = "Tất cả nguồn"
            dashboard.set_filter("all")

    def _update_clock(self):
        if not self.root.winfo_exists():
            return
        label = getattr(self, "clock_label", None)
        if label is None or not label.winfo_exists():
            return
        label.configure(text=datetime.now().astimezone().strftime("%d/%m/%Y · %H:%M"))
        self.root.after(30_000, self._update_clock)


class BaseTab(ttk.Frame):
    def __init__(self, parent, api: ApiClient, padding=24):
        super().__init__(parent, padding=padding, style="Page.TFrame")
        self.api = api

    def heading(self, title: str, subtitle: str = ""):
        header = tk.Frame(self, bg="#F3F6FA", height=70)
        header.pack(fill="x", pady=(0, 16))
        header.pack_propagate(False)
        row = tk.Frame(header, bg="#F3F6FA")
        row.pack(fill="x", pady=(5, 0))
        tk.Frame(row, bg="#3159B7", width=4, height=28).pack(side="left", padx=(0, 10))
        text_block = tk.Frame(row, bg="#F3F6FA")
        text_block.pack(side="left", fill="x", expand=True)
        tk.Label(text_block, text=title, bg="#F3F6FA", fg="#15253B", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(text_block, text=subtitle, bg="#F3F6FA", fg="#7B8798", font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))
        tk.Label(row, text="VISITFLOW  ·  WORKSPACE", bg="#EAF1FF", fg="#365898", font=("Segoe UI", 8, "bold"), padx=10, pady=6).pack(side="right")
        tk.Frame(header, bg="#DFE6EE", height=1).pack(side="bottom", fill="x")


class DashboardTab(BaseTab):
    def __init__(self, parent, api, user, navigate, search_var):
        super().__init__(parent, api, padding=0)
        self.user = user
        self.navigate = navigate
        self.search_var = search_var
        self.visits = []
        self.visible_visits = []
        self.visit_by_id = {}
        self.last_data = {}
        self.active_filter = "all"
        self.period_var = tk.StringVar(value="Tất cả thời gian")
        self.site_var = tk.StringVar(value="Tất cả cơ sở")
        self.source_var = tk.StringVar(value="Tất cả nguồn")
        self.period_filter = "Tất cả thời gian"
        self.site_filter = "Tất cả cơ sở"
        self.source_filter = "Tất cả nguồn"
        self.auto_refresh_enabled = False
        self.auto_refresh_id = None
        self.focus_mode = False
        self.sites = []
        self.cards = {}
        self.filter_buttons = {}
        self.filter_count_labels = {}
        try:
            self.sites = self.api.get("/api/sites")
        except ApiError:
            self.sites = []
        self._make_layout()
        self.search_var.trace_add("write", lambda *_args: self.refresh_table())
        self.refresh()

    @staticmethod
    def _panel(parent, padx=14, pady=13):
        return tk.Frame(parent, bg="white", padx=padx, pady=pady, highlightthickness=1, highlightbackground="#E0E6EE")

    @staticmethod
    def _section_title(parent, text):
        return tk.Label(parent, text=text, bg="white", fg="#17263B", font=("Segoe UI", 9, "bold"), anchor="w")

    def _make_layout(self):
        self.configure(style="Page.TFrame")
        self.grid_columnconfigure(0, minsize=220, weight=0)
        self.grid_columnconfigure(1, weight=1, minsize=520)
        self.grid_columnconfigure(2, minsize=238, weight=0)
        self.grid_rowconfigure(0, weight=1)

        self.form_panel = self._panel(self, padx=16, pady=17)
        self.form_panel.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        self.center = tk.Frame(self, bg="#F3F6FA")
        self.center.grid(row=0, column=1, sticky="nsew", padx=7, pady=14)
        self.center.grid_columnconfigure(0, weight=1)
        self.center.grid_rowconfigure(2, weight=1)
        self.right = tk.Frame(self, bg="#F3F6FA", width=238)
        self.right.grid(row=0, column=2, sticky="nsew", padx=(7, 14), pady=14)
        self.right.grid_propagate(False)

        self._make_quick_form()
        self._make_center()
        self._make_right_rail()

    def _make_quick_form(self):
        self._section_title(self.form_panel, "ĐĂNG KÝ KHÁCH MỚI").pack(anchor="w")
        tk.Label(self.form_panel, text="Tạo yêu cầu tiếp đón nhanh", bg="white", fg="#8793A4", font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 12))
        self.quick_fields = {}
        if self.user["role"] not in ("admin", "receptionist"):
            tk.Label(self.form_panel, text="Tài khoản hiện tại không có quyền gửi đăng ký thay khách.", bg="white", fg="#637187", wraplength=185, justify="left", font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 12))
            ttk.Button(self.form_panel, text="Mở danh sách lịch hẹn", command=lambda: self.navigate("Lịch hẹn"), style="Primary.TButton").pack(fill="x", pady=(0, 8))
            ttk.Button(self.form_panel, text="Mở quét QR", command=lambda: self.navigate("Check-in / Check-out")).pack(fill="x")
            return

        for key, label in (("full_name", "Họ và tên"), ("phone", "Số điện thoại"), ("organization", "Đơn vị / Công ty")):
            self._form_field(self.form_panel, label, key)
        self.hosts = []
        try:
            self.hosts = self.api.get("/api/kiosk/hosts")
        except ApiError as exc:
            self.host_error = str(exc)
            self.hosts = []
        self.host_map = {self._host_label(host): host["id"] for host in self.hosts}
        self.host_var = tk.StringVar(value=next(iter(self.host_map), ""))
        self._field_label(self.form_panel, "Người đón tiếp")
        self.host_combo = ttk.Combobox(self.form_panel, textvariable=self.host_var, values=list(self.host_map), state="readonly")
        self.host_combo.pack(fill="x", pady=(4, 8))

        self._field_label(self.form_panel, "Mục đích")
        self.quick_fields["purpose"] = ttk.Combobox(self.form_panel, values=("Họp đối tác", "Phỏng vấn", "Bảo trì", "Giao nhận", "Khác"), state="normal")
        self.quick_fields["purpose"].set("Họp đối tác")
        self.quick_fields["purpose"].pack(fill="x", pady=(4, 8))

        self.quick_message = tk.Label(self.form_panel, text="", bg="white", fg="#087253", justify="left", wraplength=190, font=("Segoe UI", 8))
        self.quick_message.pack(anchor="w", pady=(3, 2))
        if getattr(self, "host_error", None):
            self.quick_message.configure(text=self.host_error, fg="#B42318")
        ttk.Button(self.form_panel, text="TIẾP NHẬN & GỬI DUYỆT", command=self.submit_quick_registration, style="Primary.TButton").pack(fill="x", pady=(8, 7), ipady=3)
        ttk.Button(self.form_panel, text="▣  Mở quét QR", command=lambda: self.navigate("Check-in / Check-out")).pack(fill="x")
        if not self.host_map:
            tk.Label(self.form_panel, text="Chưa có nhân viên chủ trì hoạt động.", bg="white", fg="#B42318", font=("Segoe UI", 8), wraplength=190, justify="left").pack(anchor="w", pady=(8, 0))

    @staticmethod
    def _host_label(host):
        department = host.get("department")
        return host["full_name"] + (f" · {department}" if department else "")

    @staticmethod
    def _field_label(parent, text):
        tk.Label(parent, text=text, bg="white", fg="#26364A", font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(7, 0))

    def _form_field(self, parent, label, key):
        self._field_label(parent, label)
        entry = ttk.Entry(parent)
        entry.pack(fill="x", pady=(4, 1))
        self.quick_fields[key] = entry

    def submit_quick_registration(self):
        if not self.host_map:
            self.quick_message.configure(text="Cần tạo nhân viên chủ trì trước khi đăng ký.", fg="#B42318")
            return
        payload = {key: widget.get().strip() for key, widget in self.quick_fields.items()}
        payload["host_user_id"] = self.host_map.get(self.host_var.get())
        if not payload["host_user_id"]:
            self.quick_message.configure(text="Hãy chọn người đón tiếp.", fg="#B42318")
            return
        try:
            result = self.api.post("/api/kiosk/visits", payload)
        except ApiError as exc:
            self.quick_message.configure(text=str(exc), fg="#B42318")
            return
        self.quick_message.configure(text=result.get("message", "Đã gửi yêu cầu."), fg="#087253")
        for key, widget in self.quick_fields.items():
            if key == "purpose":
                widget.set("Họp đối tác")
            else:
                widget.delete(0, "end")
        self.refresh()
        visits_page = getattr(self.winfo_toplevel(), "_visitflow_routes", {}).get("Lịch hẹn")
        if visits_page is not None:
            visits_page.refresh()

    def _make_center(self):
        title_line = tk.Frame(self.center, bg="#F3F6FA")
        title_line.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tk.Label(title_line, text="Dashboard", bg="#F3F6FA", fg="#15253B", font=("Segoe UI", 19, "bold")).pack(side="left")
        actions = tk.Frame(title_line, bg="#F3F6FA")
        actions.pack(side="right")
        self.focus_button = ttk.Button(actions, text="⛶  Tập trung", command=self.toggle_focus, style="Quiet.TButton")
        self.focus_button.pack(side="left", padx=(0, 5))
        self.auto_button = ttk.Button(actions, text="⟳  Tự làm mới: Tắt", command=self.toggle_auto_refresh, style="Quiet.TButton")
        self.auto_button.pack(side="left", padx=(0, 5))
        ttk.Button(actions, text="Xuất CSV", command=self.export_filtered_csv, style="Quiet.TButton").pack(side="left", padx=(0, 5))
        if self.user["role"] in ("admin", "receptionist", "host"):
            ttk.Button(actions, text="＋ Tạo lịch", command=self.create_appointment, style="Primary.TButton").pack(side="left", padx=(0, 5))
        ttk.Button(actions, text="↻", command=self.refresh, style="Quiet.TButton", width=3).pack(side="left")

        stats = tk.Frame(self.center, bg="#F3F6FA")
        stats.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        stat_items = (
            ("currently_inside", "KHÁCH ĐANG TRONG TÒA NHÀ", "♙", "Đang hiện diện"),
            ("checkins_today", "CHECK-IN HÔM NAY", "▦", "Lượt đã ghi nhận"),
            ("checkouts_today", "CHECK-OUT HÔM NAY", "⇥", "Đã rời tòa nhà"),
            ("upcoming", "LỊCH HẸN SẮP TỚI", "□", "Đã phê duyệt"),
        )
        for index, (key, label, icon, hint) in enumerate(stat_items):
            stats.grid_columnconfigure(index, weight=1, uniform="stat")
            card = tk.Frame(stats, bg="white", padx=9, pady=10, highlightthickness=1, highlightbackground="#E1E7EF")
            card.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 6, 0))
            top = tk.Frame(card, bg="white")
            top.pack(fill="x")
            tk.Label(top, text=icon, bg="#EEF3FF", fg="#3159B7", font=("Segoe UI Symbol", 10), width=2, pady=3).pack(side="left", padx=(0, 5))
            tk.Label(top, text=label, bg="white", fg="#4B5B70", font=("Segoe UI", 6, "bold"), justify="left", wraplength=82, anchor="w").pack(side="left", fill="x", expand=True)
            value = tk.Label(card, text="—", bg="white", fg="#142237", font=("Segoe UI", 22, "bold"))
            value.pack(anchor="w", pady=(6, 0))
            hint_label = tk.Label(card, text=hint, bg="white", fg="#7B8798", font=("Segoe UI", 8))
            hint_label.pack(anchor="w", pady=(1, 0))
            self.cards[key] = value
            target_filter = {"currently_inside": "inside", "checkins_today": "today", "checkouts_today": "checkedout", "upcoming": "appointments"}.get(key, "all")
            for widget in (card, top, value, hint_label, *top.winfo_children()):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _event, target=target_filter: self.set_filter(target))

        table_card = self._panel(self.center, padx=15, pady=13)
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(5, weight=1)
        toolbar = tk.Frame(table_card, bg="white")
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_columnconfigure(0, weight=1)
        tk.Label(toolbar, text="DANH SÁCH KHÁCH RA VÀO", bg="white", fg="#1A293D", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        table_actions = tk.Frame(toolbar, bg="white")
        table_actions.grid(row=0, column=1, sticky="e")
        self.details_button = ttk.Button(table_actions, text="Chi tiết", command=self.show_visit_details, style="Quiet.TButton", state="disabled")
        self.details_button.pack(side="left", padx=(0, 4))
        self.approve_button = None
        if self.user["role"] in ("admin", "receptionist", "host"):
            self.approve_button = ttk.Button(table_actions, text="Duyệt & QR", command=lambda: self._run_visit_action("approve"), style="Primary.TButton", state="disabled")
            self.approve_button.pack(side="left", padx=(0, 4))
        ttk.Button(table_actions, text="Lịch hẹn  ↗", command=lambda: self.navigate("Lịch hẹn"), style="Quiet.TButton").pack(side="left")

        filters = tk.Frame(table_card, bg="white")
        filters.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        self.filter_labels = {}
        for key, label in (("all", "Tất cả"), ("today", "Hôm nay"), ("pending", "Chờ duyệt"), ("inside", "Trong nhà"), ("appointments", "Lịch hẹn"), ("overdue", "Quá giờ"), ("checkedout", "Đã ra")):
            button = tk.Button(filters, text=label, relief="flat", borderwidth=0, bg="white", fg="#68778B", activebackground="#F0F5FC", font=("Segoe UI", 7), cursor="hand2", padx=7, pady=5, command=lambda value=key: self.set_filter(value))
            button.pack(side="left")
            self.filter_buttons[key] = button
            self.filter_labels[key] = label

        filter_tools = tk.Frame(table_card, bg="white")
        filter_tools.grid(row=2, column=0, sticky="ew", pady=(0, 7))
        self.table_count = tk.Label(filter_tools, text="", bg="white", fg="#8490A0", font=("Segoe UI", 8))
        self.table_count.pack(side="right", padx=(7, 0))
        self.source_values = {"Tất cả nguồn": None, "Lễ tân": "staff", "Kiosk": "kiosk"}
        self.source_combo = ttk.Combobox(filter_tools, textvariable=self.source_var, values=list(self.source_values), state="readonly", width=11)
        self.source_combo.pack(side="right", padx=(5, 0))
        self.source_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        self.site_values = {"Tất cả cơ sở": None}
        for site in self.sites:
            self.site_values[site["name"]] = site["id"]
        self.site_combo = ttk.Combobox(filter_tools, textvariable=self.site_var, values=list(self.site_values), state="readonly", width=15)
        self.site_combo.pack(side="right", padx=(5, 0))
        self.site_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        self.period_combo = ttk.Combobox(filter_tools, textvariable=self.period_var, values=("Tất cả thời gian", "Hôm nay", "7 ngày tới", "30 ngày tới"), state="readonly", width=13)
        self.period_combo.pack(side="right", padx=(5, 0))
        self.period_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        tk.Frame(table_card, bg="#E6EBF1", height=1).grid(row=3, column=0, sticky="ew")

        self.action_row = tk.Frame(table_card, bg="white")
        self.action_row.grid(row=4, column=0, sticky="ew", pady=(7, 0))
        tk.Label(self.action_row, text="Thao tác lượt đã chọn:", bg="white", fg="#8793A4", font=("Segoe UI", 8)).pack(side="left")
        self.reject_button = None
        self.cancel_button = None
        if self.user["role"] in ("admin", "receptionist", "host"):
            self.reject_button = ttk.Button(self.action_row, text="Từ chối", command=lambda: self._run_visit_action("reject"), style="Quiet.TButton", state="disabled")
            self.reject_button.pack(side="left", padx=(8, 3))
            self.cancel_button = ttk.Button(self.action_row, text="Hủy lịch", command=lambda: self._run_visit_action("cancel"), style="Quiet.TButton", state="disabled")
            self.cancel_button.pack(side="left", padx=3)
        if self.user["role"] in ("admin", "receptionist", "security"):
            ttk.Button(self.action_row, text="Mở quét QR", command=lambda: self.navigate("Check-in / Check-out"), style="Quiet.TButton").pack(side="right")

        table_body = tk.Frame(table_card, bg="white")
        table_body.grid(row=5, column=0, sticky="nsew", pady=(8, 0))
        table_body.grid_rowconfigure(0, weight=1)
        table_body.grid_columnconfigure(0, weight=1)
        columns = ("guest", "phone", "host", "time", "purpose", "site", "status")
        self.tree = ttk.Treeview(table_body, columns=columns, show="headings", selectmode="browse")
        headings = {"guest": "Khách hàng", "phone": "Liên hệ", "host": "Người đón", "time": "Giờ hẹn", "purpose": "Mục đích", "site": "Khu vực", "status": "Trạng thái"}
        widths = {"guest": 96, "phone": 70, "host": 82, "time": 70, "purpose": 82, "site": 66, "status": 90}
        for column in columns:
            self.tree.heading(column, text=headings[column])
            self.tree.column(column, width=widths[column], minwidth=42, stretch=False, anchor="w")
        self.tree.tag_configure("pending", background="#FFF8E7", foreground="#714800")
        self.tree.tag_configure("approved", background="#F0F5FF", foreground="#31539A")
        self.tree.tag_configure("checked_in", background="#E8F8F0", foreground="#17674D")
        self.tree.tag_configure("expired", background="#FFF0EE", foreground="#A53E35")
        self.tree.tag_configure("overdue", background="#FFF0EE", foreground="#A53E35")
        self.tree.tag_configure("neutral", background="white", foreground="#344054")
        tree_scroll = ttk.Scrollbar(table_body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Double-1>", lambda _event: self.show_visit_details())
        self.tree.bind("<Return>", lambda _event: self.show_visit_details())
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.tree.bind("<Configure>", self._resize_dashboard_columns)

    def _resize_dashboard_columns(self, event=None):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        width = (event.width if event is not None else self.tree.winfo_width()) - 18
        if width <= 0:
            return
        weights = {"guest": 0.18, "phone": 0.12, "host": 0.15, "time": 0.12, "purpose": 0.16, "site": 0.12, "status": 0.15}
        for column, fraction in weights.items():
            self.tree.column(column, width=max(42, int(width * fraction)), stretch=False)

    def _make_right_rail(self):
        camera_card = self._panel(self.right, padx=13, pady=12)
        camera_card.pack(fill="x", pady=(0, 12))
        self._section_title(camera_card, "CAMERA CHECK-IN & QUÉT QR").pack(anchor="w", pady=(0, 9))
        self.camera_canvas = tk.Canvas(camera_card, width=190, height=108, bg="#15263B", highlightthickness=0)
        self.camera_canvas.pack(fill="x")
        self.camera_canvas.bind("<Configure>", lambda _event: self.draw_camera_card())
        self.draw_camera_card()
        ttk.Button(camera_card, text="Mở màn hình quét QR", command=lambda: self.navigate("Check-in / Check-out"), style="Primary.TButton").pack(fill="x", pady=(9, 0))

        chart_card = self._panel(self.right, padx=13, pady=12)
        chart_card.pack(fill="x", pady=(0, 12))
        title_row = tk.Frame(chart_card, bg="white")
        title_row.pack(fill="x", pady=(0, 3))
        self._section_title(title_row, "LƯỢT KHÁCH THEO KHUNG GIỜ").pack(side="left")
        tk.Label(title_row, text="24 giờ", bg="white", fg="#8793A4", font=("Segoe UI", 8)).pack(side="right")
        self.chart_canvas = tk.Canvas(chart_card, width=190, height=112, bg="white", highlightthickness=0)
        self.chart_canvas.pack(fill="x")
        self.chart_canvas.bind("<Configure>", lambda _event: self.draw_hourly_chart())
        legend = tk.Frame(chart_card, bg="white")
        legend.pack(anchor="center", pady=(3, 0))
        tk.Label(legend, text="● Hôm nay", bg="white", fg="#48566B", font=("Segoe UI", 8)).pack(side="left", padx=(0, 11))
        tk.Label(legend, text="● Rời đi", bg="white", fg="#159783", font=("Segoe UI", 8)).pack(side="left")

        alert_card = self._panel(self.right, padx=13, pady=12)
        alert_card.pack(fill="x")
        self._section_title(alert_card, "CẦN THEO DÕI").pack(anchor="w", pady=(0, 7))
        self.alerts_frame = tk.Frame(alert_card, bg="white")
        self.alerts_frame.pack(fill="x")

        activity_card = self._panel(self.right, padx=13, pady=11)
        activity_card.pack(fill="x", pady=(12, 0))
        activity_head = tk.Frame(activity_card, bg="white")
        activity_head.pack(fill="x", pady=(0, 5))
        self._section_title(activity_head, "HOẠT ĐỘNG GẦN ĐÂY").pack(side="left")
        ttk.Button(activity_head, text="Mở lịch sử", command=lambda: self.navigate("Lịch sử ra vào"), style="Quiet.TButton").pack(side="right")
        self.activity_frame = tk.Frame(activity_card, bg="white")
        self.activity_frame.pack(fill="x")

    def draw_camera_card(self):
        canvas = getattr(self, "camera_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        width = max(canvas.winfo_width(), 180)
        height = max(canvas.winfo_height(), 108)
        canvas.configure(bg="#15263B")
        canvas.create_rectangle(0, height * 0.68, width, height, fill="#1F344B", outline="")
        canvas.create_rectangle(width * 0.12, height * 0.39, width * 0.40, height * 0.68, fill="#718197", outline="")
        canvas.create_rectangle(width * 0.59, height * 0.34, width * 0.84, height * 0.68, fill="#40566F", outline="")
        canvas.create_rectangle(width * 0.65, height * 0.42, width * 0.78, height * 0.58, fill="#D9E3EF", outline="")
        canvas.create_text(width * 0.5, height * 0.24, text="CAMERA CHƯA MỞ", fill="#D6E1ED", font=("Segoe UI", 8, "bold"))
        cx, cy = width * 0.5, height * 0.55
        size = 25
        color = "#52D6A4"
        for x, y, sx, sy in ((cx-size,cy-size,1,1),(cx+size,cy-size,-1,1),(cx-size,cy+size,1,-1),(cx+size,cy+size,-1,-1)):
            canvas.create_line(x, y, x + sx * 12, y, fill=color, width=2)
            canvas.create_line(x, y, x, y + sy * 12, fill=color, width=2)
        canvas.create_oval(cx-5, cy-5, cx+5, cy+5, fill=color, outline="")
        canvas.create_text(width * 0.5, height - 9, text="Bấm nút bên dưới để bắt đầu quét", fill="white", font=("Segoe UI", 7))

    def draw_hourly_chart(self):
        canvas = getattr(self, "chart_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        width, height = max(canvas.winfo_width(), 185), max(canvas.winfo_height(), 110)
        left, right, top, bottom = 26, width - 8, 10, height - 23
        bins = []
        hours = self.last_data.get("hourly", [])
        for start in range(0, 24, 3):
            section = hours[start:start+3]
            bins.append((start, sum(item.get("check_ins", 0) for item in section), sum(item.get("check_outs", 0) for item in section)))
        maximum = max((max(check_in, check_out) for _hour, check_in, check_out in bins), default=0)
        ceiling = max(4, ((maximum + 3) // 4) * 4)
        plot_h = bottom - top
        for fraction in (0, 0.5, 1):
            y = bottom - plot_h * fraction
            canvas.create_line(left, y, right, y, fill="#E7EBF1")
            canvas.create_text(left - 5, y, text=str(int(ceiling * fraction)), fill="#8591A1", anchor="e", font=("Segoe UI", 7))
        slot = max(10, (right - left) / 8)
        bar_w = max(3, min(8, slot * 0.24))
        for index, (hour, check_in, check_out) in enumerate(bins):
            center = left + slot * (index + 0.5)
            for offset, value, color in ((-bar_w/2, check_in, "#3159B7"), (bar_w/2, check_out, "#189B84")):
                bar_height = (value / ceiling) * plot_h
                canvas.create_rectangle(center + offset - bar_w/2, bottom - bar_height, center + offset + bar_w/2, bottom, fill=color, outline="")
            canvas.create_text(center, bottom + 12, text=f"{hour:02d}", fill="#718096", font=("Segoe UI", 7))

    def _render_alerts(self):
        for child in self.alerts_frame.winfo_children():
            child.destroy()
        now = datetime.now().astimezone()
        overdue = []
        pending = []
        for row in self.visits:
            if row.get("status") == "pending":
                pending.append(row)
            elif row.get("status") == "checked_in":
                try:
                    end = datetime.fromisoformat(row["scheduled_end"]).astimezone()
                    if end < now:
                        overdue.append((row, int((now - end).total_seconds() // 60)))
                except (KeyError, TypeError, ValueError):
                    continue
        alerts = [("!", f"{row['guest_name']} · Quá giờ {minutes} phút", "#B42318", "#FDE9E7") for row, minutes in sorted(overdue, key=lambda item: item[1], reverse=True)[:2]]
        for row in pending[:2]:
            alerts.append(("○", f"{row['guest_name']} · Chờ duyệt", "#9A6500", "#FFF2D1"))
        if not alerts:
            tk.Label(self.alerts_frame, text="✓  Không có cảnh báo cần xử lý", bg="white", fg="#16805F", font=("Segoe UI", 8), anchor="w", wraplength=210, justify="left").pack(fill="x", pady=3)
            return
        for icon, text, fg, bg in alerts[:2]:
            row_frame = tk.Frame(self.alerts_frame, bg="white")
            row_frame.pack(fill="x", pady=4)
            tk.Label(row_frame, text=icon, bg=bg, fg=fg, width=2, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
            tk.Label(row_frame, text=text, bg="white", fg="#35445A", font=("Segoe UI", 8), anchor="w", wraplength=180, justify="left").pack(side="left", fill="x", expand=True)
        ttk.Button(self.alerts_frame, text="Xem lịch hẹn", command=lambda: self.navigate("Lịch hẹn"), style="Quiet.TButton").pack(anchor="e", pady=(5, 0))

    def _render_activity(self, history):
        for child in self.activity_frame.winfo_children():
            child.destroy()
        if not history:
            tk.Label(self.activity_frame, text="Chưa có sự kiện ra vào.", bg="white", fg="#8793A4", font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=3)
            return
        for event in history[:2]:
            check_in = event.get("event_type") == "check_in"
            title = "Đã check-in" if check_in else "Đã check-out"
            color = "#14816B" if check_in else "#3159B7"
            time_label = format_local_datetime(event.get("event_at", ""))[-5:]
            line = tk.Frame(self.activity_frame, bg="white")
            line.pack(fill="x", pady=3)
            tk.Label(line, text="●", bg="white", fg=color, font=("Segoe UI", 8)).pack(side="left", padx=(0, 6))
            text = tk.Frame(line, bg="white")
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=f"{title} · {event.get('guest_name', 'Khách')}", bg="white", fg="#35445A", font=("Segoe UI", 8, "bold"), anchor="w", wraplength=155).pack(fill="x")
            tk.Label(text, text=f"{event.get('host_name', '')} · {time_label}", bg="white", fg="#8A96A5", font=("Segoe UI", 7), anchor="w").pack(fill="x")

    def _filter_combo_changed(self, _event=None):
        self.period_filter = self.period_var.get()
        self.site_filter = self.site_var.get()
        self.source_filter = self.source_var.get()
        self.refresh_table()

    def toggle_focus(self):
        self.focus_mode = not self.focus_mode
        if self.focus_mode:
            self.form_panel.grid_remove()
            self.right.grid_remove()
            self.grid_columnconfigure(0, minsize=0)
            self.grid_columnconfigure(2, minsize=0)
            self.focus_button.configure(text="⛶  Hiện đầy đủ")
        else:
            self.form_panel.grid()
            self.right.grid()
            self.grid_columnconfigure(0, minsize=220)
            self.grid_columnconfigure(2, minsize=238)
            self.focus_button.configure(text="⛶  Tập trung")

    def toggle_auto_refresh(self):
        self.auto_refresh_enabled = not self.auto_refresh_enabled
        if self.auto_refresh_enabled:
            self.auto_button.configure(text="⟳  Tự làm mới: Bật")
            self.auto_refresh_id = self.after(60_000, self._auto_refresh_tick)
        else:
            self.auto_button.configure(text="⟳  Tự làm mới: Tắt")
            if self.auto_refresh_id is not None:
                try:
                    self.after_cancel(self.auto_refresh_id)
                except tk.TclError:
                    pass
            self.auto_refresh_id = None

    def _auto_refresh_tick(self):
        if not self.auto_refresh_enabled or not self.winfo_exists():
            return
        self.refresh(silent=True)
        self.auto_refresh_id = self.after(60_000, self._auto_refresh_tick)

    def create_appointment(self):
        page = getattr(self.winfo_toplevel(), "_visitflow_routes", {}).get("Lịch hẹn")
        if page is not None:
            page.create_visit()

    def export_filtered_csv(self):
        rows = []
        for row in self.visible_visits:
            rows.append((
                row.get("id"), row.get("guest_name"), row.get("guest_phone"), row.get("guest_organization"),
                row.get("host_name"), format_local_datetime(row.get("scheduled_start", "")),
                format_local_datetime(row.get("scheduled_end", "")),
                STATUS_LABELS.get(row.get("status"), row.get("status")), row.get("purpose"),
                row.get("visitor_count", 1), row.get("site_name"), row.get("access_area"), row.get("source"),
            ))
        export_records_csv(
            self,
            f"VisitFlow_Dashboard_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            ("Mã lượt", "Khách", "Điện thoại", "Đơn vị", "Người đón", "Bắt đầu", "Kết thúc", "Trạng thái", "Mục đích", "Số khách", "Cơ sở", "Khu vực", "Nguồn"),
            rows,
        )

    def _selection_changed(self, _event=None):
        selection = self.tree.selection()
        row = self.visit_by_id.get(selection[0]) if selection else None
        if self.details_button is not None:
            self.details_button.configure(state="normal" if row else "disabled")
        if self.approve_button is not None:
            self.approve_button.configure(state="normal" if row and row.get("status") == "pending" else "disabled")
        if self.reject_button is not None:
            self.reject_button.configure(state="normal" if row and row.get("status") == "pending" else "disabled")
        if self.cancel_button is not None:
            self.cancel_button.configure(state="normal" if row and row.get("status") in ("pending", "approved") else "disabled")

    def _run_visit_action(self, action):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo("VisitFlow", "Chọn một lượt khách trước.")
            return
        page = getattr(self.winfo_toplevel(), "_visitflow_routes", {}).get("Lịch hẹn")
        if page is None:
            return
        page.tree.selection_set(selection[0])
        getattr(page, action)()
        self.refresh(silent=True)

    def set_filter(self, key):
        self.active_filter = key
        self.refresh_table()

    def _status_for_row(self, row):
        if row.get("status") == "checked_in":
            try:
                if datetime.fromisoformat(row["scheduled_end"]).astimezone() < datetime.now().astimezone():
                    return "overdue"
            except (KeyError, TypeError, ValueError):
                pass
        return row.get("status")

    def refresh_table(self):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        term = self.search_var.get().strip().casefold()
        now = datetime.now().astimezone()
        today = now.date()
        filtered = []
        for row in self.visits:
            status = self._status_for_row(row)
            try:
                scheduled = datetime.fromisoformat(row["scheduled_start"]).astimezone()
            except (KeyError, TypeError, ValueError):
                scheduled = None
            if self.active_filter == "today" and (scheduled is None or scheduled.date() != today):
                continue
            if self.active_filter == "pending" and row.get("status") != "pending":
                continue
            if self.active_filter == "inside" and row.get("status") != "checked_in":
                continue
            if self.active_filter == "checkedout" and row.get("status") != "checked_out":
                continue
            if self.active_filter == "appointments" and row.get("status") not in ("pending", "approved"):
                continue
            if self.active_filter == "overdue" and status not in ("expired", "overdue"):
                continue
            if self.site_filter != "Tất cả cơ sở":
                site_id = self.site_values.get(self.site_filter)
                if site_id is not None and row.get("site_id") != site_id:
                    continue
            if self.source_filter != "Tất cả nguồn":
                source_code = self.source_values.get(self.source_filter)
                if source_code is not None and row.get("source") != source_code:
                    continue
            if self.period_filter != "Tất cả thời gian":
                future_days = {"Hôm nay": 0, "7 ngày tới": 6, "30 ngày tới": 29}.get(self.period_filter)
                day_offset = (scheduled.date() - today).days if scheduled is not None else None
                if future_days is None or day_offset is None or day_offset < 0 or day_offset > future_days:
                    continue
            haystack = " ".join(str(row.get(key, "")) for key in ("guest_name", "guest_phone", "host_name", "purpose", "site_name", "access_area", "visitor_count")).casefold()
            if term and term not in haystack:
                continue
            filtered.append(row)

        self.visible_visits = filtered
        self.visit_by_id = {str(row["id"]): row for row in filtered}
        for item in self.tree.get_children():
            self.tree.delete(item)
        for row in filtered:
            status = self._status_for_row(row)
            try:
                scheduled_text = datetime.fromisoformat(row["scheduled_start"]).astimezone().strftime("%H:%M · %d/%m")
            except (KeyError, TypeError, ValueError):
                scheduled_text = "—"
            self.tree.insert("", "end", iid=str(row["id"]), values=(
                row.get("guest_name", "—"), row.get("guest_phone", "—"), row.get("host_name", "—"), scheduled_text,
                row.get("purpose", "—"), row.get("site_name", "—"), "Quá giờ" if status == "overdue" else STATUS_LABELS.get(row.get("status"), row.get("status", "—")),
            ), tags=(status if status in ("pending", "approved", "checked_in", "expired", "overdue") else "neutral",))
        self.table_count.configure(text=f"{len(filtered)} kết quả · tối đa 500 lượt gần nhất")
        for key, button in self.filter_buttons.items():
            active = key == self.active_filter
            button.configure(bg="#F0F5FF" if active else "white", fg="#2453B2" if active else "#68778B", font=("Segoe UI", 8, "bold" if active else "normal"))
        active_visits = [row for row in self.visits if row.get("status") == "checked_in"]
        today_visits = []
        for row in self.visits:
            try:
                if datetime.fromisoformat(row["scheduled_start"]).astimezone().date() == today:
                    today_visits.append(row)
            except (KeyError, TypeError, ValueError):
                continue
        appointments = [row for row in self.visits if row.get("status") in ("pending", "approved")]
        pending = [row for row in self.visits if row.get("status") == "pending"]
        checked_out = [row for row in self.visits if row.get("status") == "checked_out"]
        overdue = [row for row in self.visits if self._status_for_row(row) in ("expired", "overdue")]
        counts = {"all": len(self.visits), "today": len(today_visits), "pending": len(pending), "inside": len(active_visits),
                  "appointments": len(appointments), "overdue": len(overdue), "checkedout": len(checked_out)}
        for key, button in self.filter_buttons.items():
            button.configure(text=f"{self.filter_labels[key]} ({counts.get(key, 0)})")

    def _show_context_menu(self, event):
        row_id = self.tree.identify_row(event.y)
        if row_id:
            self.tree.selection_set(row_id)
            self.tree.focus(row_id)
            row = self.visit_by_id.get(row_id, {})
            menu = tk.Menu(self, tearoff=False)
            menu.add_command(label="Xem chi tiết", command=self.show_visit_details)
            if row.get("status") == "pending" and self.user["role"] in ("admin", "receptionist", "host"):
                menu.add_separator()
                menu.add_command(label="Duyệt và tạo QR", command=lambda: self._run_visit_action("approve"))
                menu.add_command(label="Từ chối yêu cầu", command=lambda: self._run_visit_action("reject"))
            if row.get("status") in ("pending", "approved") and self.user["role"] in ("admin", "receptionist", "host"):
                menu.add_command(label="Hủy lịch hẹn", command=lambda: self._run_visit_action("cancel"))
            if self.user["role"] in ("admin", "receptionist", "security"):
                menu.add_separator()
                menu.add_command(label="Mở check-in / check-out", command=lambda: self.navigate("Check-in / Check-out"))
            menu.tk_popup(event.x_root, event.y_root)

    def show_visit_details(self):
        selection = self.tree.selection()
        if not selection:
            return
        row = self.visit_by_id.get(selection[0])
        if not row:
            return
        details = (
            f"Khách: {row.get('guest_name', '—')}\n"
            f"Điện thoại: {row.get('guest_phone', '—')}\n"
            f"Đơn vị: {row.get('guest_organization') or '—'}\n"
            f"Người đón: {row.get('host_name', '—')}\n"
            f"Thời gian hẹn: {format_local_datetime(row.get('scheduled_start'))}\n"
            f"Thời gian kết thúc: {format_local_datetime(row.get('scheduled_end'))}\n"
            f"Mục đích: {row.get('purpose', '—')}\n"
            f"Số khách: {row.get('visitor_count', 1)}\n"
            f"Cơ sở: {row.get('site_name', '—')}\n"
            f"Tầng / khu vực: {row.get('access_area') or '—'}\n"
            f"Trạng thái: {STATUS_LABELS.get(row.get('status'), row.get('status', '—'))}"
        )
        messagebox.showinfo("Chi tiết lượt khách", details, parent=self.winfo_toplevel())

    def refresh(self, silent=False):
        try:
            self.last_data = self.api.get("/api/dashboard")
            self.visits = self.api.get("/api/visits")
        except ApiError as exc:
            status_label = getattr(self.winfo_toplevel(), "api_status_label", None)
            if status_label is not None and status_label.winfo_exists():
                status_label.configure(fg="#D14343")
            if not silent:
                show_api_error(exc)
            return
        try:
            recent_history = self.api.get("/api/history")
        except ApiError:
            recent_history = []
        for key, label in self.cards.items():
            label.configure(text=str(self.last_data.get(key, 0)))
        self.draw_hourly_chart()
        self._render_alerts()
        self._render_activity(recent_history)
        self.refresh_table()
        app = self.winfo_toplevel()
        notice = getattr(app, "pending_button", None)
        status_label = getattr(app, "api_status_label", None)
        if status_label is not None and status_label.winfo_exists():
            status_label.configure(fg="#119778")
        if notice is not None and notice.winfo_exists():
            notice.configure(text=f"🔔  {self.last_data.get('pending', 0)}")


def make_tree(parent, columns, headings, widths=None):
    container = ttk.Frame(parent)
    container.pack(fill="both", expand=True)
    tree = ttk.Treeview(container, columns=columns, show="headings", selectmode="browse")
    vs = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    hs = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
    tree.tag_configure("even", background="white")
    tree.tag_configure("odd", background="#F7F9FC")
    for index, (column, label) in enumerate(zip(columns, headings)):
        tree.heading(column, text=label)
        tree.column(column, width=(widths[index] if widths else 120), minwidth=65, stretch=True)
    tree.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)
    return tree


def selected_id(tree: ttk.Treeview) -> int | None:
    selection = tree.selection()
    if not selection:
        messagebox.showwarning("Chưa chọn dòng", "Hãy chọn một bản ghi trước.")
        return None
    return int(selection[0])


def export_records_csv(parent, filename, headers, rows):
    headers = list(headers)
    rows = list(rows)
    if not rows:
        messagebox.showinfo("Xuất dữ liệu", "Không có dữ liệu để xuất.", parent=parent)
        return

    win, card = open_form_dialog(
        parent, "Xuất dữ liệu CSV", "Kiểm tra bản xem trước, chọn định dạng và nơi lưu tệp.", (940, 700)
    )
    card.grid_columnconfigure(0, weight=1)
    card.grid_rowconfigure(4, weight=1)

    summary = tk.Frame(card, bg="#F2F6FC", padx=13, pady=11)
    summary.grid(row=0, column=0, sticky="ew", pady=(0, 12))
    tk.Label(summary, text=f"{len(rows):,}", bg="#F2F6FC", fg="#173A63", font=("Segoe UI", 18, "bold")).pack(side="left")
    tk.Label(summary, text="dòng sẽ xuất", bg="#F2F6FC", fg="#65758A", font=("Segoe UI", 9)).pack(side="left", padx=(7, 18))
    tk.Frame(summary, bg="#D8E2EF", width=1, height=28).pack(side="left", padx=(0, 14))
    tk.Label(summary, text=f"{len(headers)}", bg="#F2F6FC", fg="#173A63", font=("Segoe UI", 18, "bold")).pack(side="left")
    tk.Label(summary, text="cột dữ liệu", bg="#F2F6FC", fg="#65758A", font=("Segoe UI", 9)).pack(side="left", padx=(7, 0))

    path_line = tk.Frame(card, bg="white")
    path_line.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    path_line.grid_columnconfigure(0, weight=1)
    path_var = tk.StringVar(value="")
    path_entry = ttk.Entry(path_line, textvariable=path_var, state="readonly")
    path_entry.grid(row=0, column=0, sticky="ew")
    status = tk.Label(card, text="", bg="white", fg="#B42318", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=780)
    export_button = ttk.Button(path_line, text="Chọn nơi lưu…", style="Quiet.TButton")
    export_button.grid(row=0, column=1, padx=(8, 0))

    options = tk.Frame(card, bg="white")
    options.grid(row=2, column=0, sticky="ew", pady=(0, 10))
    tk.Label(options, text="Mã hóa", bg="white", fg="#526174", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
    encoding_var = tk.StringVar(value="Excel · UTF-8 BOM")
    ttk.Combobox(options, textvariable=encoding_var, values=("Excel · UTF-8 BOM", "UTF-8"), state="readonly", width=20).pack(side="left", padx=(0, 18))
    tk.Label(options, text="Dấu phân tách", bg="white", fg="#526174", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
    delimiter_var = tk.StringVar(value="Dấu phẩy (,)")
    ttk.Combobox(options, textvariable=delimiter_var, values=("Dấu phẩy (,)", "Dấu chấm phẩy (;)"), state="readonly", width=20).pack(side="left")

    preview_title = tk.Frame(card, bg="white")
    preview_title.grid(row=3, column=0, sticky="new")
    tk.Label(preview_title, text="XEM TRƯỚC DỮ LIỆU", bg="white", fg="#344054", font=("Segoe UI", 8, "bold")).pack(side="left")
    tk.Label(preview_title, text="Tối đa 8 dòng", bg="white", fg="#8793A4", font=("Segoe UI", 8)).pack(side="right")
    preview = tk.Frame(card, bg="white")
    preview.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
    preview.grid_rowconfigure(0, weight=1)
    preview.grid_columnconfigure(0, weight=1)
    preview_tree = ttk.Treeview(preview, columns=tuple(f"c{index}" for index in range(len(headers))), show="headings", height=8)
    for index, header in enumerate(headers):
        column = f"c{index}"
        preview_tree.heading(column, text=str(header))
        preview_tree.column(column, width=145, minwidth=90, stretch=False, anchor="w")
    vertical = ttk.Scrollbar(preview, orient="vertical", command=preview_tree.yview)
    horizontal = ttk.Scrollbar(preview, orient="horizontal", command=preview_tree.xview)
    preview_tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    preview_tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="ew")
    for index, row in enumerate(rows[:8]):
        values = list(row[:len(headers)]) + [""] * max(0, len(headers) - len(row))
        preview_tree.insert("", "end", iid=f"preview-{index}", values=values)

    note = tk.Label(card, text="Chỉ các dòng đang hiển thị sau khi lọc được đưa vào tệp. Công thức CSV nguy hiểm được chuyển thành văn bản.", bg="#F2F6FC", fg="#63748A", font=("Segoe UI", 8), anchor="w", padx=10, pady=8, wraplength=820, justify="left")
    note.grid(row=5, column=0, sticky="ew", pady=(10, 0))
    status.grid(row=6, column=0, sticky="ew", pady=(7, 0))
    actions = tk.Frame(card, bg="white")
    actions.grid(row=7, column=0, sticky="ew", pady=(10, 0))
    ttk.Button(actions, text="Đóng", command=win.destroy, style="Quiet.TButton").pack(side="right", padx=(8, 0))
    save_button = ttk.Button(actions, text="Xuất CSV", state="disabled", style="Primary.TButton")
    save_button.pack(side="right")

    def safe_cell(value):
        text = "" if value is None else str(value)
        return "'" + text if text[:1] in ("=", "+", "-", "@") else text

    def choose_path():
        path = filedialog.asksaveasfilename(
            parent=win, title="Chọn nơi lưu tệp CSV", defaultextension=".csv",
            initialfile=filename, filetypes=[("Tệp CSV", "*.csv")],
        )
        if path:
            path_var.set(path)
            status.configure(text="")
            save_button.configure(state="normal")

    def save():
        path = path_var.get()
        if not path:
            choose_path()
            return
        encoding = "utf-8-sig" if encoding_var.get().startswith("Excel") else "utf-8"
        delimiter = "," if delimiter_var.get() == "Dấu phẩy (,)" else ";"
        try:
            with open(path, "w", newline="", encoding=encoding) as output:
                writer = csv.writer(output, delimiter=delimiter)
                writer.writerow(headers)
                writer.writerows([safe_cell(cell) for cell in row] for row in rows)
        except OSError as exc:
            status.configure(text=f"Không thể lưu tệp: {exc}", fg="#B42318")
            return
        status.configure(text=f"Đã xuất {len(rows):,} dòng vào {path}", fg="#087253")
        save_button.configure(text="Hoàn tất", command=win.destroy)

    export_button.configure(command=choose_path)
    save_button.configure(command=save)


class VisitsTab(BaseTab):
    def __init__(self, parent, api, user):
        super().__init__(parent, api)
        self.user = user
        self.rows = []
        self.visible_rows = []
        self.search_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Tất cả trạng thái")
        self.heading("Lịch hẹn", "Tạo, duyệt và tra cứu các yêu cầu đến thăm.")
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        if user["role"] in ("admin", "receptionist", "host"):
            ttk.Button(toolbar, text="Tạo lịch hẹn", command=self.create_visit, style="Primary.TButton").pack(side="left")
            ttk.Button(toolbar, text="Sửa lịch", command=self.edit_visit).pack(side="left", padx=6)
            ttk.Button(toolbar, text="Duyệt & tạo QR", command=self.approve, style="Primary.TButton").pack(side="left", padx=6)
            ttk.Button(toolbar, text="Từ chối", command=self.reject).pack(side="left")
            ttk.Button(toolbar, text="Hủy lịch", command=self.cancel).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(6, 0))
        ttk.Button(toolbar, text="Làm mới", command=self.refresh).pack(side="right")
        filters = tk.Frame(self, bg="white", padx=12, pady=9, highlightthickness=1, highlightbackground="#E0E6EE")
        filters.pack(fill="x", pady=(0, 10))
        tk.Label(filters, text="TÌM LỊCH", bg="white", fg="#68778B", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 9))
        search = ttk.Entry(filters, textvariable=self.search_var, width=34)
        search.pack(side="left", fill="x", expand=True)
        search.bind("<Escape>", lambda _event: self.search_var.set(""))
        status_labels = ["Tất cả trạng thái", *STATUS_LABELS.values()]
        status_combo = ttk.Combobox(filters, textvariable=self.status_var, values=status_labels, state="readonly", width=17)
        status_combo.pack(side="left", padx=(8, 0))
        status_combo.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.result_count = tk.Label(filters, text="", bg="white", fg="#8793A4", font=("Segoe UI", 8))
        self.result_count.pack(side="right", padx=(10, 0))
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(self, ("guest", "phone", "host", "time", "status", "purpose", "location", "source"),
                              ("Khách", "Điện thoại", "Nhân viên chủ trì", "Bắt đầu (giờ địa phương)", "Trạng thái", "Mục đích", "Quy mô / khu vực", "Nguồn"),
                              (160, 115, 160, 170, 110, 190, 180, 80))
        for status, color in (("pending", "#FFF5DD"), ("approved", "#EEF4FF"), ("checked_in", "#E5F7EE"), ("expired", "#FFF0EE")):
            self.tree.tag_configure(status, background=color)
        self.refresh()

    def refresh(self):
        try:
            self.rows = self.api.get("/api/visits")
            self.render_rows()
        except ApiError as exc:
            show_api_error(exc)

    def render_rows(self):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        term = self.search_var.get().strip().casefold()
        selected_status = next((key for key, label in STATUS_LABELS.items() if label == self.status_var.get()), None)
        rows = []
        for row in self.rows:
            if selected_status and row.get("status") != selected_status:
                continue
            searchable = " ".join(str(row.get(key, "")) for key in ("guest_name", "guest_phone", "host_name", "purpose", "source", "site_name", "access_area", "visitor_count")).casefold()
            if term and term not in searchable:
                continue
            rows.append(row)
        self.visible_rows = rows
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, row in enumerate(rows):
            tag = row.get("status") if row.get("status") in ("pending", "approved", "checked_in", "expired") else ("even" if index % 2 == 0 else "odd")
            location = " · ".join(value for value in (row.get("site_name", ""), row.get("access_area", "")) if value)
            scale_location = f"{row.get('visitor_count', 1)} khách · {location or 'Chưa chọn khu vực'}"
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["guest_name"], row["guest_phone"], row["host_name"],
                format_local_datetime(row["scheduled_start"]), STATUS_LABELS.get(row["status"], row["status"]), row["purpose"], scale_location, row["source"]), tags=(tag,))
        self.result_count.configure(text=f"{len(rows)} kết quả")

    def export_csv(self):
        export_records_csv(
            self,
            f"VisitFlow_LichHen_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            ("Mã lượt", "Khách", "Điện thoại", "Người chủ trì", "Bắt đầu", "Kết thúc", "Trạng thái", "Mục đích", "Số khách", "Cơ sở", "Khu vực", "Nguồn"),
            [(row.get("id"), row.get("guest_name"), row.get("guest_phone"), row.get("host_name"),
              format_local_datetime(row.get("scheduled_start", "")), format_local_datetime(row.get("scheduled_end", "")),
              STATUS_LABELS.get(row.get("status"), row.get("status")), row.get("purpose"), row.get("visitor_count", 1),
              row.get("site_name"), row.get("access_area"), row.get("source"))
             for row in self.visible_rows],
        )

    def create_visit(self, existing=None):
        try:
            guests = self.api.get("/api/guests")
            hosts = self.api.get("/api/kiosk/hosts")
            sites = self.api.get("/api/sites")
        except ApiError as exc:
            show_api_error(exc)
            return
        if not guests:
            messagebox.showinfo("VisitFlow", "Hãy tạo hồ sơ khách trước khi lập lịch hẹn.")
            return
        if not hosts:
            messagebox.showinfo("VisitFlow", "Chưa có nhân viên chủ trì. Quản trị viên cần tạo tài khoản vai trò Nhân viên chủ trì.")
            return
        if not sites:
            messagebox.showinfo("VisitFlow", "Chưa có cơ sở tiếp đón đang hoạt động.")
            return
        title = "Sửa lịch hẹn" if existing else "Tạo lịch hẹn"
        subtitle = "Chọn khách, cơ sở, người chủ trì và khung giờ dự kiến. Lịch mới sẽ chờ phê duyệt."
        win, frame = open_form_dialog(self, title, subtitle, (820, 700))
        frame.grid_columnconfigure(0, weight=1, uniform="visit")
        frame.grid_columnconfigure(1, weight=1, uniform="visit")
        guest_map = {f"#{g['id']} · {g['full_name']} · {g['phone']}": g["id"] for g in guests}
        guest_by_label = {label: guest for label, guest in zip(guest_map, guests)}
        host_map = {f"#{h['id']} · {h['full_name']}" + (f" · {h['department']}" if h.get("department") else ""): h["id"] for h in hosts}
        site_map = {f"#{site['id']} · {site['name']}": site["id"] for site in sites}
        guest_label = next((label for label, item_id in guest_map.items() if existing and item_id == existing["guest_id"]), next(iter(guest_map)))
        host_label = next((label for label, item_id in host_map.items() if existing and item_id == existing["host_user_id"]), next(iter(host_map)))
        site_label = next((label for label, item_id in site_map.items() if existing and item_id == existing.get("site_id")), next(iter(site_map)))
        guest_var, host_var, site_var = tk.StringVar(value=guest_label), tk.StringVar(value=host_label), tk.StringVar(value=site_label)
        guest_field, guest_combo = add_form_field(frame, "Khách đến thăm", ttk.Combobox, textvariable=guest_var, values=list(guest_map), state="readonly", required=True)
        guest_field.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=(0, 14))
        site_field, site_combo = add_form_field(frame, "Cơ sở tiếp đón", ttk.Combobox, textvariable=site_var, values=list(site_map), state="readonly", required=True)
        site_field.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=(0, 14))
        if self.user["role"] != "host":
            host_field, host_combo = add_form_field(frame, "Nhân viên chủ trì", ttk.Combobox, textvariable=host_var, values=list(host_map), state="readonly", required=True)
        else:
            host_field, host_combo = add_form_field(frame, "Nhân viên chủ trì", ttk.Entry, required=True)
            host_combo.insert(0, self.user.get("full_name", "Tài khoản hiện tại"))
            host_combo.configure(state="readonly")
        host_field.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=(0, 14))
        purpose_field, purpose = add_form_field(
            frame, "Mục đích đến", ttk.Combobox,
            values=("Họp đối tác", "Phỏng vấn", "Bảo trì", "Giao nhận", "Đào tạo", "Khác"), state="normal", required=True
        )
        purpose_field.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=(0, 14))
        purpose.set(existing["purpose"] if existing else "Họp đối tác")
        area_field, area = add_form_field(frame, "Tầng / khu vực", ttk.Entry, helper="Ví dụ: Tầng 4 · Phòng họp A")
        area_field.grid(row=2, column=0, sticky="ew", padx=(0, 12), pady=(0, 14))
        area.insert(0, (existing or {}).get("access_area", ""))
        count_var = tk.StringVar(value=str((existing or {}).get("visitor_count", 1)))
        count_field, visitor_count = add_form_field(frame, "Số khách", ttk.Spinbox, from_=1, to=1000, textvariable=count_var, width=12, required=True)
        count_field.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(0, 14))
        time_note = "Giờ địa phương · YYYY-MM-DD HH:MM"
        start_field, start = add_form_field(frame, "Bắt đầu", ttk.Entry, required=True, helper=time_note)
        start_field.grid(row=3, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        local_start = datetime.fromisoformat(existing["scheduled_start"]).astimezone() if existing else datetime.now().astimezone().replace(second=0, microsecond=0)
        start.insert(0, local_start.strftime("%Y-%m-%d %H:%M"))
        end_field, end = add_form_field(frame, "Kết thúc", ttk.Entry, required=True, helper=time_note)
        end_field.grid(row=3, column=1, sticky="ew", padx=(12, 0), pady=(0, 12))
        local_end = datetime.fromisoformat(existing["scheduled_end"]).astimezone() if existing else local_start + timedelta(hours=1)
        end.insert(0, local_end.strftime("%Y-%m-%d %H:%M"))
        guest_hint = tk.Label(frame, text="", bg="#F2F6FC", fg="#586B82", font=("Segoe UI", 8), anchor="w", padx=10, pady=7)
        guest_hint.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        message = tk.Label(frame, text="", bg="white", fg="#B42318", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=680)
        message.grid(row=5, column=0, columnspan=2, sticky="ew")
        frame.grid_rowconfigure(6, weight=1)
        actions = tk.Frame(frame, bg="white")
        actions.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Hủy", command=win.destroy, style="Quiet.TButton").pack(side="right", padx=(8, 0))

        def show_guest_hint(*_args):
            guest = guest_by_label.get(guest_var.get())
            if guest:
                detail = " · ".join(value for value in (guest.get("organization", ""), guest.get("email", "")) if value)
                guest_hint.configure(text=f"Liên hệ: {guest.get('phone', '—')}" + (f"   ·   {detail}" if detail else ""))
            else:
                guest_hint.configure(text="Chọn hồ sơ khách đã có hoặc tạo mới trong tab Khách.")

        guest_var.trace_add("write", show_guest_hint)
        show_guest_hint()

        def submit():
            try:
                start_dt = datetime.strptime(start.get().strip(), "%Y-%m-%d %H:%M").astimezone()
                end_dt = datetime.strptime(end.get().strip(), "%Y-%m-%d %H:%M").astimezone()
                if end_dt <= start_dt:
                    raise ValueError("Thời điểm kết thúc phải sau thời điểm bắt đầu.")
                if len(purpose.get().strip()) < 2:
                    raise ValueError("Nhập mục đích đến gồm ít nhất 2 ký tự.")
                payload = {
                    "guest_id": guest_map[guest_var.get()],
                    "site_id": site_map[site_var.get()],
                    "purpose": purpose.get().strip(),
                    "access_area": area.get().strip(),
                    "visitor_count": int(count_var.get()),
                    "scheduled_start": start_dt.isoformat(timespec="seconds"),
                    "scheduled_end": end_dt.isoformat(timespec="seconds"),
                }
                if self.user["role"] != "host":
                    payload["host_user_id"] = host_map[host_var.get()]
                if existing:
                    self.api.put(f"/api/visits/{existing['id']}", payload)
                else:
                    self.api.post("/api/visits", payload)
            except (ValueError, KeyError) as exc:
                message.configure(text=str(exc) or "Kiểm tra lại ngày giờ và các trường bắt buộc.")
                return
            except ApiError as exc:
                message.configure(text=str(exc))
                return
            win.destroy()
            self.refresh()
            messagebox.showinfo("VisitFlow", "Đã lưu thay đổi." if existing else "Đã tạo lịch. Lịch đang chờ phê duyệt.")

        ttk.Button(actions, text="Lưu thay đổi" if existing else "Tạo lịch hẹn", command=submit, style="Primary.TButton").pack(side="right")

    def edit_visit(self):
        visit_id = selected_id(self.tree)
        if visit_id is None:
            return
        try:
            existing = next(item for item in self.api.get("/api/visits") if item["id"] == visit_id)
        except (ApiError, StopIteration) as exc:
            show_api_error(exc)
            return
        if existing["status"] != "pending":
            messagebox.showinfo("VisitFlow", "Chỉ sửa được lịch đang chờ duyệt.")
            return
        self.create_visit(existing)

    @staticmethod
    def _field(parent, label, widget):
        ttk.Label(parent, text=label).pack(anchor="w", pady=(8, 3))
        widget.pack(fill="x")

    def approve(self):
        visit_id = selected_id(self.tree)
        if visit_id is None:
            return
        try:
            result = self.api.post(f"/api/visits/{visit_id}/approve", {})
        except ApiError as exc:
            show_api_error(exc)
            return
        self.show_qr(result)
        self.refresh()

    def show_qr(self, result):
        visit = result["visit"]
        win, frame = open_form_dialog(
            self, "Mã QR khách", "Lượt đã được phê duyệt · xuất trình mã khi đến cổng.", (640, 720)
        )
        frame.grid_columnconfigure(0, weight=1)
        valid_until = "Theo thời hạn lịch hẹn"
        try:
            valid_until = (datetime.fromisoformat(visit["scheduled_end"]) + timedelta(hours=2)).astimezone().strftime("%d/%m/%Y · %H:%M")
        except (KeyError, TypeError, ValueError):
            pass
        badge = tk.Label(frame, text="●  MÃ ĐANG CÓ HIỆU LỰC", bg="#E5F7EE", fg="#087253", font=("Segoe UI", 8, "bold"), padx=10, pady=6)
        badge.grid(row=0, column=0, sticky="w", pady=(0, 8))
        tk.Label(frame, text=visit.get("guest_name", "Khách"), bg="white", fg="#15253B", font=("Segoe UI", 17, "bold")).grid(row=1, column=0, sticky="w")
        schedule = f"{format_local_datetime(visit.get('scheduled_start', ''))}  →  {format_local_datetime(visit.get('scheduled_end', ''))}"
        tk.Label(frame, text=f"{visit.get('host_name', 'Người chủ trì')}  ·  {schedule}", bg="white", fg="#63748A", font=("Segoe UI", 8), anchor="w", wraplength=520).grid(row=2, column=0, sticky="w", pady=(3, 8))
        info = tk.Frame(frame, bg="#F2F6FC", padx=10, pady=8)
        info.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        tk.Label(info, text=f"Hiệu lực đến  {valid_until}", bg="#F2F6FC", fg="#365898", font=("Segoe UI", 8, "bold")).pack(side="left")
        area_text = visit.get("access_area") or visit.get("site_name") or "Không có khu vực"
        tk.Label(info, text=f"{visit.get('visitor_count', 1)} khách  ·  {area_text}", bg="#F2F6FC", fg="#63748A", font=("Segoe UI", 8), wraplength=260).pack(side="right")
        raw = base64.b64decode(result["qr_image_data_uri"].split(",", 1)[1])
        image = Image.open(io.BytesIO(raw)).resize((280, 280), Image.Resampling.NEAREST)
        photo = ImageTk.PhotoImage(image)
        qr_card = tk.Frame(frame, bg="#F8FAFD", padx=12, pady=12, highlightthickness=1, highlightbackground="#E7EDF4")
        qr_card.grid(row=4, column=0, sticky="n", pady=(0, 10))
        image_label = tk.Label(qr_card, image=photo, bg="white", borderwidth=0)
        image_label.image = photo
        image_label.pack()
        token = result["qr_token"]
        tk.Label(frame, text="MÃ DỰ PHÒNG", bg="white", fg="#65758A", font=("Segoe UI", 8, "bold")).grid(row=5, column=0, sticky="w", pady=(0, 4))
        token_line = tk.Frame(frame, bg="white")
        token_line.grid(row=6, column=0, sticky="ew")
        token_line.grid_columnconfigure(0, weight=1)
        token_entry = ttk.Entry(token_line, font=("Consolas", 8))
        token_entry.grid(row=0, column=0, sticky="ew")
        token_entry.insert(0, token)
        token_entry.configure(state="readonly")
        status = tk.Label(frame, text="Giữ mã này riêng và chỉ chia sẻ với khách đã được duyệt.", bg="white", fg="#8793A4", font=("Segoe UI", 8), anchor="w", wraplength=520)
        status.grid(row=7, column=0, sticky="ew", pady=(7, 0))

        def save():
            path = filedialog.asksaveasfilename(parent=win, defaultextension=".png", filetypes=[("PNG image", "*.png")], initialfile=f"VisitFlow_QR_{visit['id']}.png")
            if path:
                try:
                    with open(path, "wb") as file:
                        file.write(raw)
                except OSError as exc:
                    status.configure(text=f"Không thể lưu ảnh QR: {exc}", fg="#B42318")
                    return
                status.configure(text=f"Đã lưu ảnh QR: {path}", fg="#087253")

        def copy_token():
            win.clipboard_clear()
            win.clipboard_append(token)
            status.configure(text="Đã sao chép mã dự phòng.", fg="#087253")

        actions = tk.Frame(frame, bg="white")
        actions.grid(row=8, column=0, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Đóng", command=win.destroy, style="Quiet.TButton").pack(side="right")
        ttk.Button(actions, text="Sao chép mã", command=copy_token, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        ttk.Button(actions, text="Lưu QR PNG", command=save, style="Primary.TButton").pack(side="left")

    def reject(self):
        visit_id = selected_id(self.tree)
        if visit_id is None:
            return
        reason = simpledialog.askstring("Từ chối lịch", "Lý do từ chối (có thể để trống):", parent=self)
        if reason is None:
            return
        try:
            self.api.post(f"/api/visits/{visit_id}/reject", {"reason": reason})
        except ApiError as exc:
            show_api_error(exc)
            return
        self.refresh()

    def cancel(self):
        visit_id = selected_id(self.tree)
        if visit_id is None or not messagebox.askyesno("Hủy lịch", "Bạn có chắc muốn hủy lịch này?"):
            return
        try:
            self.api.post(f"/api/visits/{visit_id}/cancel", {})
        except ApiError as exc:
            show_api_error(exc)
            return
        self.refresh()


class GuestsTab(BaseTab):
    def __init__(self, parent, api, role):
        super().__init__(parent, api)
        self.role = role
        self.rows = []
        self.visible_rows = []
        self.search_var = tk.StringVar()
        self.heading("Khách", "Quản lý hồ sơ khách và thông tin liên hệ.")
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Thêm khách", command=self.create_guest, style="Primary.TButton").pack(side="left")
        ttk.Button(toolbar, text="Sửa khách", command=self.edit_guest).pack(side="left", padx=6)
        if role in ("admin", "receptionist"):
            ttk.Button(toolbar, text="Xóa khách", command=self.delete_guest).pack(side="left")
        ttk.Button(toolbar, text="Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(6, 0))
        ttk.Button(toolbar, text="Làm mới", command=self.refresh).pack(side="right")
        filters = tk.Frame(self, bg="white", padx=12, pady=9, highlightthickness=1, highlightbackground="#E0E6EE")
        filters.pack(fill="x", pady=(0, 10))
        tk.Label(filters, text="TÌM KHÁCH", bg="white", fg="#68778B", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 9))
        search = ttk.Entry(filters, textvariable=self.search_var, width=42)
        search.pack(side="left", fill="x", expand=True)
        search.bind("<Escape>", lambda _event: self.search_var.set(""))
        self.result_count = tk.Label(filters, text="", bg="white", fg="#8793A4", font=("Segoe UI", 8))
        self.result_count.pack(side="right", padx=(10, 0))
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(self, ("name", "phone", "document", "email", "organization", "updated"),
                              ("Họ tên", "Điện thoại", "Giấy tờ", "Email", "Đơn vị", "Cập nhật"), (190, 130, 125, 190, 170, 170))
        self.refresh()

    def refresh(self):
        try:
            self.rows = self.api.get("/api/guests")
            self.render_rows()
        except ApiError as exc:
            show_api_error(exc)

    def render_rows(self):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        term = self.search_var.get().strip().casefold()
        self.visible_rows = [row for row in self.rows if not term or term in " ".join(str(row.get(key, "")) for key in ("full_name", "phone", "email", "organization", "document_last4")).casefold()]
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, row in enumerate(self.visible_rows):
            document_type = "Hộ chiếu" if row.get("document_type") == "passport" else "CCCD"
            document = f"{document_type} ···· {row['document_last4']}" if row.get("document_last4") else "—"
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["full_name"], row["phone"], document, row["email"], row["organization"], format_local_datetime(row["updated_at"])), tags=("even" if index % 2 == 0 else "odd",))
        self.result_count.configure(text=f"{len(self.visible_rows)} khách")

    def export_csv(self):
        export_records_csv(
            self,
            f"VisitFlow_Khach_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            ("Mã khách", "Họ tên", "Điện thoại", "Loại giấy tờ", "Email", "Đơn vị", "Cập nhật"),
            [(row.get("id"), row.get("full_name"), row.get("phone"), row.get("document_type"),
              row.get("email"), row.get("organization"), format_local_datetime(row.get("updated_at", ""))) for row in self.visible_rows],
        )

    def form(self, guest=None):
        title = "Sửa hồ sơ khách" if guest else "Thêm hồ sơ khách"
        subtitle = "Cập nhật thông tin liên hệ để nhân viên tra cứu nhanh và hạn chế nhập trùng."
        win, frame = open_form_dialog(self, title, subtitle, (820, 700))
        frame.grid_columnconfigure(0, weight=1, uniform="guest")
        frame.grid_columnconfigure(1, weight=1, uniform="guest")
        fields = {}
        field_specs = (
            ("full_name", "Họ và tên", ttk.Entry, {"required": True}),
            ("phone", "Số điện thoại", ttk.Entry, {"required": True, "helper": "Ít nhất 6 chữ số; có thể nhập mã quốc gia."}),
            ("organization", "Đơn vị / công ty", ttk.Entry, {}),
            ("email", "Email", ttk.Entry, {"helper": "Không bắt buộc."}),
        )
        for index, (key, label, factory, options) in enumerate(field_specs):
            row, column = divmod(index, 2)
            field, widget = add_form_field(frame, label, factory, **options)
            field.grid(row=row, column=column, sticky="ew", padx=(0, 12) if column == 0 else (12, 0), pady=(4, 14))
            widget.insert(0, (guest or {}).get(key, ""))
            fields[key] = widget

        document_labels = {"CCCD": "cccd", "Hộ chiếu": "passport"}
        reverse_document_labels = {value: label for label, value in document_labels.items()}
        document_var = tk.StringVar(value=reverse_document_labels.get((guest or {}).get("document_type", "cccd"), "CCCD"))
        document_field, document_combo = add_form_field(
            frame, "Loại giấy tờ", ttk.Combobox, textvariable=document_var,
            values=list(document_labels), state="readonly"
        )
        document_field.grid(row=2, column=0, sticky="ew", padx=(0, 12), pady=(4, 14))
        fields["document_type"] = document_combo
        validator = (win.register(lambda value: len(value) <= 4 and (not value or value.isdigit())), "%P")
        document_field, document_last4 = add_form_field(
            frame, "4 số cuối giấy tờ", ttk.Entry, required=False,
            helper="Chỉ lưu 4 số cuối, không nhập toàn bộ số CCCD/hộ chiếu.",
            validate="key", validatecommand=validator
        )
        document_field.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(4, 14))
        document_last4.insert(0, (guest or {}).get("document_last4", ""))
        fields["document_last4"] = document_last4

        note = tk.Label(
            frame,
            text="Thông tin có dấu * là bắt buộc. Dữ liệu giấy tờ được giới hạn ở 4 số cuối.",
            bg="#F2F6FC", fg="#5D6E83", font=("Segoe UI", 8), anchor="w", padx=11, pady=9
        )
        note.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        message = tk.Label(frame, text="", bg="white", fg="#B42318", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=650)
        message.grid(row=4, column=0, columnspan=2, sticky="ew")
        frame.grid_rowconfigure(5, weight=1)
        actions = tk.Frame(frame, bg="white")
        actions.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Hủy", command=win.destroy, style="Quiet.TButton").pack(side="right", padx=(8, 0))

        def save():
            payload = {key: widget.get().strip() for key, widget in fields.items() if key != "document_type"}
            payload["document_type"] = document_labels.get(document_var.get(), "cccd")
            if len(payload["full_name"]) < 2:
                message.configure(text="Nhập họ tên gồm ít nhất 2 ký tự.")
                fields["full_name"].focus_set()
                return
            if sum(char.isdigit() for char in payload["phone"]) < 6:
                message.configure(text="Số điện thoại cần có ít nhất 6 chữ số.")
                fields["phone"].focus_set()
                return
            try:
                if guest:
                    self.api.put(f"/api/guests/{guest['id']}", payload)
                else:
                    self.api.post("/api/guests", payload)
            except ApiError as exc:
                message.configure(text=str(exc))
                return
            win.destroy()
            self.refresh()

        ttk.Button(actions, text="Lưu hồ sơ", command=save, style="Primary.TButton").pack(side="right")
        fields["full_name"].focus_set()

    def create_guest(self):
        self.form()

    def edit_guest(self):
        guest_id = selected_id(self.tree)
        if guest_id is None:
            return
        try:
            guest = next(item for item in self.api.get("/api/guests") if item["id"] == guest_id)
        except (ApiError, StopIteration) as exc:
            show_api_error(exc)
            return
        self.form(guest)

    def delete_guest(self):
        guest_id = selected_id(self.tree)
        if guest_id is None or not messagebox.askyesno("Xóa khách", "Xóa hồ sơ khách này?"):
            return
        try:
            self.api.delete(f"/api/guests/{guest_id}")
        except ApiError as exc:
            show_api_error(exc)
            return
        self.refresh()


class CheckTab(BaseTab):
    def __init__(self, parent, api, user):
        super().__init__(parent, api)
        self.user = user
        self.heading("QR & Camera", "Hai cách ghi nhận vào/ra: đọc mã thủ công hoặc mở webcam để quét.")
        self.access_panel = QRAccessPanel(self, api)
        self.access_panel.pack(fill="both", expand=True)


class QRAccessPanel(ttk.Frame):
    def __init__(self, parent, api, kiosk=False):
        super().__init__(parent, style="Page.TFrame")
        self.api = api
        self.kiosk = kiosk
        self.camera_capture = None
        self.camera_cv2 = None
        self.camera_detector = None
        self.camera_after = None
        self.camera_running = False
        self.camera_action = "check-in"
        self.camera_photo = None
        self.camera_failed_frames = 0
        self.active_mode = "manual"
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        mode_bar = tk.Frame(self, bg="#E8EEF6", padx=4, pady=4)
        mode_bar.grid(row=0, column=0, sticky="w", pady=(0, 10))
        mode_button_style = {"relief": "flat", "bd": 0, "highlightthickness": 0, "font": ("Segoe UI", 9, "bold"), "padx": 16, "pady": 9, "cursor": "hand2"}
        self.manual_mode_button = tk.Button(mode_bar, text="▦  QR thủ công / đầu đọc", command=lambda: self.show_mode("manual"), **mode_button_style)
        self.manual_mode_button.pack(side="left", padx=(0, 3))
        self.camera_mode_button = tk.Button(mode_bar, text="◉  Camera trực tiếp", command=lambda: self.show_mode("camera"), **mode_button_style)
        self.camera_mode_button.pack(side="left")

        self.page_host = tk.Frame(self, bg="#F3F6FA")
        self.page_host.grid(row=1, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)
        self.manual_page = tk.Frame(self.page_host, bg="#F3F6FA")
        self.camera_page = tk.Frame(self.page_host, bg="#F3F6FA")
        self.manual_page.grid(row=0, column=0, sticky="nsew")
        self.camera_page.grid(row=0, column=0, sticky="nsew")
        self.bind("<Destroy>", self._on_destroy, add="+")
        self.bind("<Unmap>", self._on_unmap, add="+")
        self._make_manual_page()
        self._make_camera_page()
        self.result_card = tk.Frame(self, bg="#EAF1FF", padx=14, pady=11)
        self.result_card.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.result_mark = tk.Label(self.result_card, text="●", bg="#EAF1FF", fg="#365898", font=("Segoe UI", 9, "bold"))
        self.result_mark.pack(side="left", padx=(0, 9))
        self.result = tk.Label(self.result_card, text="Sẵn sàng ghi nhận lượt khách.", bg="#EAF1FF", fg="#365898", font=("Segoe UI", 9, "bold"), anchor="w", justify="left", wraplength=1000)
        self.result.pack(side="left", fill="x", expand=True)
        self.show_mode("manual")

    def _make_manual_page(self):
        card = tk.Frame(self.manual_page, bg="white", padx=20, pady=18, highlightthickness=1, highlightbackground="#E0E6EE")
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(0, minsize=250)
        card.grid_columnconfigure(1, weight=1)
        card.grid_rowconfigure(0, weight=1)

        controls = tk.Frame(card, bg="#F5F8FC", padx=16, pady=16, highlightthickness=1, highlightbackground="#E2E8F0")
        controls.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        qr_mark = tk.Canvas(controls, width=72, height=72, bg="#EAF1FF", highlightthickness=0)
        qr_mark.pack(anchor="w", pady=(0, 16))
        for x, y in ((10, 10), (42, 10), (10, 42)):
            qr_mark.create_rectangle(x, y, x + 20, y + 20, outline="#3159B7", width=3)
            qr_mark.create_rectangle(x + 6, y + 6, x + 14, y + 14, fill="#3159B7", outline="")
        qr_mark.create_rectangle(42, 42, 62, 62, fill="#3159B7", outline="")
        tk.Label(controls, text="GHI NHẬN LƯỢT KHÁCH", bg="#F5F8FC", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 10))
        ttk.Button(controls, text="✓  Xác nhận check-in", command=lambda: self.submit("check-in"), style="Primary.TButton").pack(fill="x", pady=(0, 8))
        ttk.Button(controls, text="↩  Xác nhận check-out", command=lambda: self.submit("check-out"), style="Quiet.TButton").pack(fill="x")
        tk.Frame(controls, bg="#DCE4EE", height=1).pack(fill="x", pady=14)
        tk.Label(controls, text="Mã QR chứa chuỗi ngẫu nhiên và chỉ dùng cho lượt khách hợp lệ.", bg="#F5F8FC", fg="#77869A", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=210).pack(fill="x", anchor="w")

        form = tk.Frame(card, bg="white")
        form.grid(row=0, column=1, sticky="nsew", padx=(8, 4), pady=6)
        tk.Label(form, text="ĐỌC MÃ QR", bg="white", fg="#3159B7", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(form, text="Nhập mã hoặc dùng đầu đọc", bg="white", fg="#16263C", font=("Segoe UI", 20, "bold")).pack(anchor="w", pady=(4, 3))
        tk.Label(form, text="Đầu đọc QR USB hoạt động như bàn phím. Bạn cũng có thể dán mã vào ô bên dưới.", bg="white", fg="#77869A", font=("Segoe UI", 9), wraplength=800, justify="left").pack(anchor="w", pady=(0, 22))
        tk.Label(form, text="MÃ QR CỦA KHÁCH", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 7))
        token_line = tk.Frame(form, bg="white")
        token_line.pack(fill="x")
        self.token = ttk.Entry(token_line, font=("Consolas", 14))
        self.token.pack(side="left", fill="x", expand=True, ipady=10)
        ttk.Button(token_line, text="Dán mã", command=self.paste_token, style="Quiet.TButton").pack(side="left", padx=(9, 0), ipady=4)
        ttk.Button(token_line, text="Xóa", command=lambda: self.token.delete(0, "end"), style="Quiet.TButton").pack(side="left", padx=(6, 0), ipady=4)
        tk.Label(form, text="Sau khi nhập mã, chọn check-in hoặc check-out ở bảng thao tác bên trái.", bg="white", fg="#8793A4", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=800).pack(anchor="w", pady=(9, 18))
        tk.Frame(form, bg="#E7EDF5", height=1).pack(fill="x", pady=(0, 14))
        tk.Label(form, text="BẢO MẬT", bg="white", fg="#087253", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(form, text="VisitFlow không hiển thị hay lưu toàn bộ số giấy tờ trong mã QR. Chỉ trạng thái lượt ra vào được ghi vào lịch sử.", bg="white", fg="#77869A", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=800).pack(anchor="w", pady=(4, 0))
        self.token.bind("<Return>", lambda _event: self.submit("check-in"))

    def _make_camera_page(self):
        card = tk.Frame(self.camera_page, bg="white", padx=20, pady=18, highlightthickness=1, highlightbackground="#E0E6EE")
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(0, minsize=250)
        card.grid_columnconfigure(1, weight=1)
        card.grid_rowconfigure(1, weight=1)
        top = tk.Frame(card, bg="white")
        top.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        text_block = tk.Frame(top, bg="white")
        text_block.pack(side="left", fill="x", expand=True)
        tk.Label(text_block, text="QUÉT TỰ ĐỘNG", bg="white", fg="#3159B7", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(text_block, text="Mở camera", bg="white", fg="#16263C", font=("Segoe UI", 20, "bold")).pack(anchor="w", pady=(3, 0))
        self.camera_status = tk.Label(top, text="●  CHƯA BẬT", bg="#F1F4F8", fg="#68778B", font=("Segoe UI", 8, "bold"), padx=10, pady=6)
        self.camera_status.pack(side="right", anchor="n")
        controls = tk.Frame(card, bg="#F5F8FC", padx=16, pady=16, highlightthickness=1, highlightbackground="#E2E8F0")
        controls.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
        tk.Label(controls, text="THAO TÁC", bg="#F5F8FC", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 10))
        self.camera_checkin_button = ttk.Button(controls, text="📷  Mở camera · check-in", command=lambda: self.scan("check-in"), style="Primary.TButton")
        self.camera_checkin_button.pack(fill="x", pady=(0, 8))
        self.camera_checkout_button = ttk.Button(controls, text="📷  Mở camera · check-out", command=lambda: self.scan("check-out"), style="Quiet.TButton")
        self.camera_checkout_button.pack(fill="x", pady=(0, 8))
        self.camera_stop_button = ttk.Button(controls, text="■  Dừng quét", command=self.stop_camera, style="Quiet.TButton", state="disabled")
        self.camera_stop_button.pack(fill="x")
        tk.Frame(controls, bg="#DCE4EE", height=1).pack(fill="x", pady=14)
        tk.Label(controls, text="Camera chỉ bật sau khi chọn thao tác. Đưa QR vào giữa khung hình; quét sẽ tự dừng sau khi nhận mã.", bg="#F5F8FC", fg="#77869A", font=("Segoe UI", 8), anchor="w", justify="left", wraplength=210).pack(fill="x", anchor="w")
        self.camera_canvas = tk.Canvas(card, height=360, bg="#102236", highlightthickness=0)
        self.camera_canvas.grid(row=1, column=1, sticky="nsew")
        self.camera_canvas.bind("<Configure>", lambda _event: self._draw_camera_idle())
        self._draw_camera_idle()

    def _draw_camera_idle(self):
        canvas = getattr(self, "camera_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        width = max(320, canvas.winfo_width())
        height = max(220, canvas.winfo_height())
        cx, cy = width / 2, height / 2
        size = min(54, height * 0.22)
        color = "#58D6A5"
        for x, y, sx, sy in ((cx-size, cy-size, 1, 1), (cx+size, cy-size, -1, 1), (cx-size, cy+size, 1, -1), (cx+size, cy+size, -1, -1)):
            canvas.create_line(x, y, x + sx * 24, y, fill=color, width=3)
            canvas.create_line(x, y, x, y + sy * 24, fill=color, width=3)
        canvas.create_text(cx, 34, text="CAMERA QR", fill="#D6E1ED", font=("Segoe UI", 9, "bold"))
        canvas.create_text(cx, height - 28, text="Chọn check-in hoặc check-out để bắt đầu quét", fill="#D6E1ED", font=("Segoe UI", 8))
        canvas.create_oval(cx-5, cy-5, cx+5, cy+5, fill=color, outline="")

    def _update_camera_controls(self):
        if self.camera_running:
            action_label = "CHECK-IN" if self.camera_action == "check-in" else "CHECK-OUT"
            self.camera_status.configure(text=f"●  ĐANG QUÉT · {action_label}", bg="#E5F7EE", fg="#087253")
            self.camera_checkin_button.configure(state="disabled")
            self.camera_checkout_button.configure(state="disabled")
            self.camera_stop_button.configure(state="normal")
        else:
            self.camera_status.configure(text="●  CHƯA BẬT", bg="#F1F4F8", fg="#68778B")
            self.camera_checkin_button.configure(state="normal")
            self.camera_checkout_button.configure(state="normal")
            self.camera_stop_button.configure(state="disabled")

    def show_mode(self, mode):
        if mode not in ("manual", "camera"):
            return
        if mode == "manual" and self.camera_running:
            self.stop_camera()
        self.active_mode = mode
        (self.manual_page if mode == "manual" else self.camera_page).tkraise()
        self.manual_mode_button.configure(
            bg="#3159B7" if mode == "manual" else "#E8EEF6",
            fg="white" if mode == "manual" else "#52647A",
            activebackground="#264A9E" if mode == "manual" else "#DCE5F0",
        )
        self.camera_mode_button.configure(
            bg="#3159B7" if mode == "camera" else "#E8EEF6",
            fg="white" if mode == "camera" else "#52647A",
            activebackground="#264A9E" if mode == "camera" else "#DCE5F0",
        )

    def _on_destroy(self, event):
        if event.widget is self and self.camera_running:
            self.stop_camera(redraw=False)

    def _on_unmap(self, event):
        if event.widget is self and self.camera_running:
            self.stop_camera()

    def scan(self, action):
        if self.camera_running:
            return
        try:
            import cv2
        except ImportError:
            messagebox.showerror("VisitFlow", "Thiếu thư viện quét QR bằng camera. Hãy đóng ứng dụng và chạy lại run.ps1.", parent=self.winfo_toplevel())
            return

        camera = None
        try:
            camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not camera.isOpened():
                camera.release()
                camera = cv2.VideoCapture(0)
        except cv2.error as exc:
            if camera is not None:
                camera.release()
            messagebox.showerror("Camera", f"Không khởi tạo được camera.\n\n{exc}", parent=self.winfo_toplevel())
            return
        if not camera.isOpened():
            camera.release()
            messagebox.showerror(
                "Không mở được camera",
                "VisitFlow không truy cập được camera. Hãy kiểm tra quyền camera trong Windows Settings và đóng các ứng dụng đang dùng camera.",
                parent=self.winfo_toplevel(),
            )
            return

        self.camera_capture = camera
        self.camera_cv2 = cv2
        self.camera_detector = cv2.QRCodeDetector()
        self.camera_action = action
        self.camera_running = True
        self.camera_failed_frames = 0
        try:
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 800)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 600)
            camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except cv2.error:
            pass
        self._update_camera_controls()
        self._read_camera_frame()

    def stop_camera(self, redraw=True):
        self.camera_running = False
        if self.camera_after is not None:
            try:
                self.camera_canvas.after_cancel(self.camera_after)
            except tk.TclError:
                pass
            self.camera_after = None
        if self.camera_capture is not None:
            try:
                self.camera_capture.release()
            except Exception:
                pass
            self.camera_capture = None
        self.camera_detector = None
        self.camera_cv2 = None
        self.camera_photo = None
        try:
            self._update_camera_controls()
            if redraw and self.camera_canvas.winfo_exists():
                self._draw_camera_idle()
        except tk.TclError:
            pass

    def _read_camera_frame(self):
        if not self.camera_running or self.camera_capture is None:
            return
        try:
            ok, frame = self.camera_capture.read()
            if not ok:
                self.camera_failed_frames += 1
                if self.camera_failed_frames >= 20:
                    self.stop_camera()
                    message = "Camera đã mở nhưng không đọc được hình ảnh."
                    self._set_result(message, "error")
                    messagebox.showerror("Camera", message, parent=self.winfo_toplevel())
                    return
                self.camera_after = self.camera_canvas.after(50, self._read_camera_frame)
                return
            self.camera_failed_frames = 0
            decoded, _points, _straight = self.camera_detector.detectAndDecode(frame)
        except self.camera_cv2.error as exc:
            self.stop_camera()
            message = f"Mất kết nối với camera hoặc lỗi khi đọc mã QR.\n\n{exc}"
            self._set_result(message, "error")
            messagebox.showerror("Camera", message, parent=self.winfo_toplevel())
            return

        if decoded.strip():
            action = self.camera_action
            token = decoded.strip()
            self.stop_camera()
            self.submit_token(action, token)
            return

        try:
            height, width = frame.shape[:2]
            canvas_width = max(1, self.camera_canvas.winfo_width())
            canvas_height = max(1, self.camera_canvas.winfo_height())
            source = Image.fromarray(self.camera_cv2.cvtColor(frame, self.camera_cv2.COLOR_BGR2RGB))
            resampling = getattr(Image, "Resampling", Image)
            cover_scale = max(canvas_width / width, canvas_height / height)
            bg_size = (max(1, int(width * cover_scale)), max(1, int(height * cover_scale)))
            background = source.resize(bg_size, resampling.LANCZOS)
            crop_left = max(0, (background.width - canvas_width) // 2)
            crop_top = max(0, (background.height - canvas_height) // 2)
            background = background.crop((crop_left, crop_top, crop_left + canvas_width, crop_top + canvas_height))
            background = ImageEnhance.Brightness(background.filter(ImageFilter.GaussianBlur(radius=18))).enhance(0.34)
            contain_scale = min(canvas_width / width, canvas_height / height)
            foreground_size = (max(1, int(width * contain_scale)), max(1, int(height * contain_scale)))
            foreground = source.resize(foreground_size, resampling.LANCZOS)
            background.paste(foreground, ((canvas_width - foreground.width) // 2, (canvas_height - foreground.height) // 2))
            self.camera_photo = ImageTk.PhotoImage(background)
            cx, cy = canvas_width / 2, canvas_height / 2
            self.camera_canvas.delete("all")
            self.camera_canvas.create_image(0, 0, image=self.camera_photo, anchor="nw")
            size = min(58, canvas_height * 0.22, canvas_width * 0.16)
            corner = max(14, size * 0.45)
            color = "#58D6A5"
            for x, y, sx, sy in ((cx-size, cy-size, 1, 1), (cx+size, cy-size, -1, 1), (cx-size, cy+size, 1, -1), (cx+size, cy+size, -1, -1)):
                self.camera_canvas.create_line(x, y, x + sx * corner, y, fill=color, width=3)
                self.camera_canvas.create_line(x, y, x, y + sy * corner, fill=color, width=3)
            mode = "CHECK-IN" if self.camera_action == "check-in" else "CHECK-OUT"
            self.camera_canvas.create_text(cx, 22, text=f"ĐANG QUÉT QR · {mode}", fill="white", font=("Segoe UI", 9, "bold"))
            self.camera_canvas.create_text(cx, canvas_height - 18, text="Đưa mã QR vào khung giữa · bấm Dừng quét để thoát", fill="white", font=("Segoe UI", 8))
        except (ValueError, tk.TclError, self.camera_cv2.error) as exc:
            self.stop_camera()
            message = f"Không hiển thị được hình ảnh camera.\n\n{exc}"
            self._set_result(message, "error")
            messagebox.showerror("Camera", message, parent=self.winfo_toplevel())
            return
        self.camera_after = self.camera_canvas.after(30, self._read_camera_frame)

    def paste_token(self):
        try:
            value = self.winfo_toplevel().clipboard_get().strip()
        except tk.TclError:
            value = ""
        if value:
            self.token.delete(0, "end")
            self.token.insert(0, value)
            self.token.focus_set()
        else:
            self._set_result("Clipboard không có mã QR dạng văn bản.", "error")

    def _set_result(self, text, kind="info"):
        colors = {
            "info": ("#EAF1FF", "#365898"),
            "success": ("#E5F7EE", "#087253"),
            "error": ("#FDEBE9", "#B42318"),
        }
        background, foreground = colors.get(kind, colors["info"])
        self.result.configure(text=text, bg=background, fg=foreground)

    def submit(self, action, token=None):
        token = (token if token is not None else self.token.get()).strip()
        if not token:
            message = "Quét hoặc nhập mã QR trước khi xác nhận."
            self._set_result(message, "error")
            messagebox.showwarning("Thiếu mã QR", message, parent=self.winfo_toplevel())
            self.token.focus_set()
            return
        self.submit_token(action, token)

    def submit_token(self, action, token):
        prefix = "/api/kiosk" if self.kiosk else "/api"
        device = os.environ.get("COMPUTERNAME", "Kiosk" if self.kiosk else "Desktop")
        try:
            result = self.api.post(f"{prefix}/{action}", {"token": token, "device_name": device})
        except ApiError as exc:
            message = str(exc)
            self._set_result(message, "error")
            title = "Check-in không thành công" if action == "check-in" else "Check-out không thành công"
            messagebox.showerror(title, message, parent=self.winfo_toplevel())
            return
        visit = result.get("visit") or {}
        message = result.get("message", "Đã ghi nhận thành công.")
        if visit:
            message += f": {visit.get('guest_name', 'Khách')} · {visit.get('host_name', 'Người chủ trì')}"
        self._set_result(message, "success")
        title = "Check-in thành công" if action == "check-in" else "Check-out thành công"
        messagebox.showinfo(title, message, parent=self.winfo_toplevel())
        if self.token.get():
            self.token.delete(0, "end")
            if self.active_mode == "manual":
                self.token.focus_set()


class KioskRegistrationTab(BaseTab):
    def __init__(self, parent, api):
        super().__init__(parent, api)
        self.heading("Đăng ký tại kiosk", "Khách gửi yêu cầu đến thăm; nhân viên chủ trì cần phê duyệt.")
        self.form_frame = tk.Frame(self, bg="white", padx=24, pady=22, highlightthickness=1, highlightbackground="#E0E6EE")
        self.form_frame.pack(anchor="nw", fill="x")
        self.form_frame.grid_columnconfigure(0, weight=1, uniform="kiosk_form")
        self.form_frame.grid_columnconfigure(1, weight=1, uniform="kiosk_form")
        try:
            self.hosts = self.api.get("/api/kiosk/hosts")
        except ApiError as exc:
            show_api_error(exc)
            self.hosts = []
        self.host_map = {f"#{item['id']} · {item['full_name']}" + (f" — {item['department']}" if item["department"] else ""): item["id"] for item in self.hosts}
        self.fields = {}
        field_specs = (("full_name", "Họ tên khách"), ("phone", "Điện thoại"), ("email", "Email (không bắt buộc)"), ("organization", "Đơn vị"))
        for index, (key, label) in enumerate(field_specs):
            row, column = divmod(index, 2)
            field = tk.Frame(self.form_frame, bg="white")
            field.grid(row=row, column=column, sticky="ew", padx=(0, 10) if column == 0 else (10, 0), pady=(8, 4))
            tk.Label(field, text=label, bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
            entry = ttk.Entry(field)
            entry.pack(fill="x")
            self.fields[key] = entry
        purpose_field = tk.Frame(self.form_frame, bg="white")
        purpose_field.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        tk.Label(purpose_field, text="Mục đích đến thăm", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        purpose_entry = ttk.Entry(purpose_field)
        purpose_entry.pack(fill="x")
        self.fields["purpose"] = purpose_entry
        area_field = tk.Frame(self.form_frame, bg="white")
        area_field.grid(row=3, column=0, sticky="ew", padx=(0, 10), pady=(8, 4))
        tk.Label(area_field, text="Tầng / khu vực", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        area_entry = ttk.Entry(area_field)
        area_entry.pack(fill="x")
        self.fields["access_area"] = area_entry
        count_field = tk.Frame(self.form_frame, bg="white")
        count_field.grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=(8, 4))
        tk.Label(count_field, text="Tổng số khách", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.visitor_count_var = tk.StringVar(value="1")
        count_entry = ttk.Spinbox(count_field, from_=1, to=1000, textvariable=self.visitor_count_var)
        count_entry.pack(fill="x")
        self.fields["visitor_count"] = count_entry
        host_field = tk.Frame(self.form_frame, bg="white")
        host_field.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        tk.Label(host_field, text="Nhân viên cần gặp", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.host_var = tk.StringVar(value=next(iter(self.host_map), ""))
        self.host_combo = ttk.Combobox(host_field, textvariable=self.host_var, values=list(self.host_map), state="readonly")
        self.host_combo.pack(fill="x")
        self.form_message = tk.Label(self.form_frame, text="Thông tin sẽ được gửi đến người chủ trì để phê duyệt.", bg="white", fg="#718096", font=("Segoe UI", 8), anchor="w")
        self.form_message.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(self.form_frame, text="Gửi yêu cầu đến thăm", command=self.submit, style="Primary.TButton").grid(row=5, column=1, sticky="e", pady=(10, 0))
        if not self.host_map:
            self.form_message.configure(text="Chưa có nhân viên chủ trì trong hệ thống.", fg="#B42318")

    def submit(self):
        if not self.host_map:
            self.form_message.configure(text="Chưa có nhân viên chủ trì để chọn.", fg="#B42318")
            return
        if len(self.fields["full_name"].get().strip()) < 2:
            self.form_message.configure(text="Nhập họ tên gồm ít nhất 2 ký tự.", fg="#B42318")
            self.fields["full_name"].focus_set()
            return
        if sum(char.isdigit() for char in self.fields["phone"].get()) < 6:
            self.form_message.configure(text="Số điện thoại cần có ít nhất 6 chữ số.", fg="#B42318")
            self.fields["phone"].focus_set()
            return
        if len(self.fields["purpose"].get().strip()) < 2:
            self.form_message.configure(text="Nhập mục đích đến thăm.", fg="#B42318")
            self.fields["purpose"].focus_set()
            return
        payload = {key: widget.get().strip() for key, widget in self.fields.items()}
        try:
            payload["visitor_count"] = int(payload["visitor_count"])
        except ValueError:
            self.form_message.configure(text="Số khách phải là số nguyên từ 1 đến 1000.", fg="#B42318")
            self.fields["visitor_count"].focus_set()
            return
        if not 1 <= payload["visitor_count"] <= 1000:
            self.form_message.configure(text="Số khách phải từ 1 đến 1000.", fg="#B42318")
            self.fields["visitor_count"].focus_set()
            return
        payload["host_user_id"] = self.host_map[self.host_var.get()]
        try:
            result = self.api.post("/api/kiosk/visits", payload)
        except ApiError as exc:
            self.form_message.configure(text=str(exc), fg="#B42318")
            return
        self.form_message.configure(text=result["message"], fg="#087253")
        for widget in self.fields.values():
            widget.delete(0, "end")
        self.visitor_count_var.set("1")


class HistoryTab(BaseTab):
    def __init__(self, parent, api):
        super().__init__(parent, api)
        self.rows = []
        self.visible_rows = []
        self.search_var = tk.StringVar()
        self.event_var = tk.StringVar(value="Tất cả sự kiện")
        self.heading("Lịch sử ra vào", "Các sự kiện check-in/check-out đã ghi nhận.")
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 8))
        ttk.Button(toolbar, text="Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="left")
        ttk.Button(toolbar, text="Làm mới", command=self.refresh).pack(side="right")
        filters = tk.Frame(self, bg="white", padx=12, pady=9, highlightthickness=1, highlightbackground="#E0E6EE")
        filters.pack(fill="x", pady=(0, 10))
        tk.Label(filters, text="TÌM SỰ KIỆN", bg="white", fg="#68778B", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 9))
        search = ttk.Entry(filters, textvariable=self.search_var)
        search.pack(side="left", fill="x", expand=True)
        search.bind("<Escape>", lambda _event: self.search_var.set(""))
        event_filter = ttk.Combobox(filters, textvariable=self.event_var, values=("Tất cả sự kiện", "Check-in", "Check-out"), state="readonly", width=15)
        event_filter.pack(side="left", padx=(8, 0))
        event_filter.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.result_count = tk.Label(filters, text="", bg="white", fg="#8793A4", font=("Segoe UI", 8))
        self.result_count.pack(side="right", padx=(10, 0))
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(self, ("time", "type", "guest", "phone", "host", "purpose", "device"),
                              ("Thời điểm (giờ địa phương)", "Sự kiện", "Khách", "Điện thoại", "Chủ trì", "Mục đích", "Thiết bị"), (190, 110, 160, 120, 160, 210, 120))
        self.refresh()

    def refresh(self):
        try:
            self.rows = self.api.get("/api/history")
            self.render_rows()
        except ApiError as exc:
            show_api_error(exc)

    def render_rows(self):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        term = self.search_var.get().strip().casefold()
        kind = self.event_var.get()
        self.visible_rows = []
        for row in self.rows:
            event_label = "Check-in" if row["event_type"] == "check_in" else "Check-out"
            if kind != "Tất cả sự kiện" and kind != event_label:
                continue
            haystack = " ".join(str(row.get(key, "")) for key in ("guest_name", "guest_phone", "host_name", "purpose", "device_name", "event_type")).casefold()
            if term and term not in haystack:
                continue
            self.visible_rows.append(row)
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, row in enumerate(self.visible_rows):
            event_label = "Check-in" if row["event_type"] == "check_in" else "Check-out"
            self.tree.insert("", "end", iid=str(row["id"]), values=(format_local_datetime(row["event_at"]), event_label, row["guest_name"], row["guest_phone"], row["host_name"], row["purpose"], row["device_name"]), tags=("even" if index % 2 == 0 else "odd",))
        self.result_count.configure(text=f"{len(self.visible_rows)} sự kiện")

    def export_csv(self):
        export_records_csv(
            self,
            f"VisitFlow_LichSu_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            ("Mã sự kiện", "Sự kiện", "Thời điểm", "Khách", "Điện thoại", "Người chủ trì", "Mục đích", "Thiết bị"),
            [(row.get("id"), "Check-in" if row.get("event_type") == "check_in" else "Check-out", format_local_datetime(row.get("event_at", "")),
              row.get("guest_name"), row.get("guest_phone"), row.get("host_name"), row.get("purpose"), row.get("device_name")) for row in self.visible_rows],
        )


class UsersTab(BaseTab):
    def __init__(self, parent, api):
        super().__init__(parent, api)
        self.rows = []
        self.visible_rows = []
        self.search_var = tk.StringVar()
        self.role_var = tk.StringVar(value="Tất cả vai trò")
        self.heading("Nhân viên", "Tạo tài khoản và phân quyền truy cập.")
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Button(toolbar, text="Tạo tài khoản", command=self.create_user, style="Primary.TButton").pack(side="left")
        ttk.Button(toolbar, text="Sửa / vô hiệu hóa", command=self.edit_user).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(6, 0))
        ttk.Button(toolbar, text="Làm mới", command=self.refresh).pack(side="right")
        filters = tk.Frame(self, bg="white", padx=12, pady=9, highlightthickness=1, highlightbackground="#E0E6EE")
        filters.pack(fill="x", pady=(0, 10))
        tk.Label(filters, text="TÌM NHÂN VIÊN", bg="white", fg="#68778B", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 9))
        search = ttk.Entry(filters, textvariable=self.search_var)
        search.pack(side="left", fill="x", expand=True)
        search.bind("<Escape>", lambda _event: self.search_var.set(""))
        roles = ["Tất cả vai trò", *ROLE_LABELS.values()]
        role_filter = ttk.Combobox(filters, textvariable=self.role_var, values=roles, state="readonly", width=19)
        role_filter.pack(side="left", padx=(8, 0))
        role_filter.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.result_count = tk.Label(filters, text="", bg="white", fg="#8793A4", font=("Segoe UI", 8))
        self.result_count.pack(side="right", padx=(10, 0))
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(self, ("name", "username", "role", "department", "email", "active"),
                              ("Họ tên", "Tài khoản", "Vai trò", "Phòng ban", "Email", "Hoạt động"), (190, 130, 160, 150, 200, 90))
        self.refresh()

    def refresh(self):
        try:
            self.rows = self.api.get("/api/users")
            self.render_rows()
        except ApiError as exc:
            show_api_error(exc)

    def render_rows(self):
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        term = self.search_var.get().strip().casefold()
        role_label = self.role_var.get()
        role_code = next((role for role, label in ROLE_LABELS.items() if label == role_label), None)
        self.visible_rows = []
        for row in self.rows:
            if role_code and row.get("role") != role_code:
                continue
            searchable = " ".join(str(row.get(key, "")) for key in ("full_name", "username", "email", "department")).casefold()
            if term and term not in searchable:
                continue
            self.visible_rows.append(row)
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, row in enumerate(self.visible_rows):
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["full_name"], row["username"], ROLE_LABELS.get(row["role"], row["role"]), row["department"], row["email"], "Có" if row["active"] else "Không"), tags=("even" if index % 2 == 0 else "odd",))
        self.result_count.configure(text=f"{len(self.visible_rows)} nhân viên")

    def export_csv(self):
        export_records_csv(
            self,
            f"VisitFlow_NhanVien_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            ("Mã nhân viên", "Tài khoản", "Họ tên", "Email", "Vai trò", "Phòng ban", "Hoạt động"),
            [(row.get("id"), row.get("username"), row.get("full_name"), row.get("email"), ROLE_LABELS.get(row.get("role"), row.get("role")),
              row.get("department"), "Có" if row.get("active") else "Không") for row in self.visible_rows],
        )

    def edit_user(self):
        user_id = selected_id(self.tree)
        if user_id is None:
            return
        try:
            user = next(item for item in self.api.get("/api/users") if item["id"] == user_id)
        except (ApiError, StopIteration) as exc:
            show_api_error(exc)
            return

        win, frame = open_form_dialog(self, "Sửa tài khoản nhân viên", "Cập nhật hồ sơ và phạm vi quyền truy cập.", (820, 700))
        frame.grid_columnconfigure(0, weight=1, uniform="user")
        frame.grid_columnconfigure(1, weight=1, uniform="user")
        fields = {}
        for index, (key, label) in enumerate((("username", "Tên đăng nhập"), ("full_name", "Họ và tên"), ("email", "Email"), ("department", "Phòng ban"))):
            row, column = divmod(index, 2)
            field, entry = add_form_field(frame, label, ttk.Entry, required=(key == "full_name"))
            field.grid(row=row, column=column, sticky="ew", padx=(0, 12) if column == 0 else (12, 0), pady=(0, 14))
            entry.insert(0, user.get(key, ""))
            if key == "username":
                entry.configure(state="readonly")
            fields[key] = entry
        role_field = tk.Frame(frame, bg="white")
        role_field.grid(row=2, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        tk.Label(role_field, text="Vai trò", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 5))
        role_map = {label: value for value, label in ROLE_LABELS.items()}
        role_var = tk.StringVar(value=ROLE_LABELS[user["role"]])
        ttk.Combobox(role_field, textvariable=role_var, values=list(role_map), state="readonly").pack(fill="x")
        active_box = tk.Frame(frame, bg="white")
        active_box.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(20, 12))
        active_var = tk.BooleanVar(value=user["active"])
        ttk.Checkbutton(active_box, text="Tài khoản đang hoạt động", variable=active_var).pack(anchor="w", pady=(8, 0))
        message = tk.Label(frame, text="", bg="white", fg="#B42318", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=600)
        message.grid(row=3, column=0, columnspan=2, sticky="ew")
        frame.grid_rowconfigure(4, weight=1)
        actions = tk.Frame(frame, bg="white")
        actions.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Hủy", command=win.destroy, style="Quiet.TButton").pack(side="right", padx=(8, 0))

        def save():
            payload = {key: widget.get().strip() for key, widget in fields.items() if key != "username"}
            payload.update({"role": role_map[role_var.get()], "active": active_var.get()})
            if len(payload["full_name"]) < 2:
                message.configure(text="Họ tên cần có ít nhất 2 ký tự.")
                fields["full_name"].focus_set()
                return
            try:
                self.api.put(f"/api/users/{user_id}", payload)
            except ApiError as exc:
                message.configure(text=str(exc))
                return
            win.destroy()
            self.refresh()

        ttk.Button(actions, text="Lưu thay đổi", command=save, style="Primary.TButton").pack(side="right")

    def create_user(self):
        win, frame = open_form_dialog(self, "Tạo tài khoản nhân viên", "Thông tin đăng nhập và vai trò áp dụng ngay sau khi tạo.", (820, 700))
        frame.grid_columnconfigure(0, weight=1, uniform="new_user")
        frame.grid_columnconfigure(1, weight=1, uniform="new_user")
        fields = {}
        specs = (
            ("username", "Tên đăng nhập", False, "Ít nhất 3 ký tự."),
            ("full_name", "Họ và tên", False, ""),
            ("email", "Email", False, "Không bắt buộc."),
            ("department", "Phòng ban", False, ""),
            ("password", "Mật khẩu", True, "Ít nhất 10 ký tự."),
            ("confirm_password", "Nhập lại mật khẩu", True, ""),
        )
        for index, (key, label, secret, helper) in enumerate(specs):
            row, column = divmod(index, 2)
            field, entry = add_form_field(frame, label, ttk.Entry, required=key in ("username", "full_name", "password", "confirm_password"), helper=helper, show="●" if secret else "")
            field.grid(row=row, column=column, sticky="ew", padx=(0, 12) if column == 0 else (12, 0), pady=(0, 14))
            fields[key] = entry
        role_field = tk.Frame(frame, bg="white")
        role_field.grid(row=3, column=0, sticky="ew", padx=(0, 12), pady=(0, 12))
        tk.Label(role_field, text="Vai trò", bg="white", fg="#344054", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 5))
        role_map = {label: value for value, label in ROLE_LABELS.items()}
        role_var = tk.StringVar(value=ROLE_LABELS["host"])
        ttk.Combobox(role_field, textvariable=role_var, values=list(role_map), state="readonly").pack(fill="x")
        show_password_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Hiện mật khẩu", variable=show_password_var, command=lambda: [fields[key].configure(show="" if show_password_var.get() else "●") for key in ("password", "confirm_password")]).grid(row=3, column=1, sticky="w", padx=(12, 0), pady=(20, 12))
        message = tk.Label(frame, text="", bg="white", fg="#B42318", font=("Segoe UI", 9), anchor="w", justify="left", wraplength=620)
        message.grid(row=4, column=0, columnspan=2, sticky="ew")
        frame.grid_rowconfigure(5, weight=1)
        actions = tk.Frame(frame, bg="white")
        actions.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(actions, text="Hủy", command=win.destroy, style="Quiet.TButton").pack(side="right", padx=(8, 0))

        def save():
            payload = {
                key: (widget.get() if key == "password" else widget.get().strip())
                for key, widget in fields.items() if key != "confirm_password"
            }
            payload["role"] = role_map[role_var.get()]
            if len(payload["username"]) < 3:
                message.configure(text="Tên đăng nhập cần có ít nhất 3 ký tự.")
                fields["username"].focus_set()
                return
            if len(payload["full_name"]) < 2:
                message.configure(text="Họ tên cần có ít nhất 2 ký tự.")
                fields["full_name"].focus_set()
                return
            if len(payload["password"]) < 10:
                message.configure(text="Mật khẩu cần có ít nhất 10 ký tự.")
                fields["password"].focus_set()
                return
            if payload["password"] != fields["confirm_password"].get():
                message.configure(text="Hai lần nhập mật khẩu chưa khớp.")
                fields["confirm_password"].focus_set()
                return
            try:
                self.api.post("/api/users", payload)
            except ApiError as exc:
                message.configure(text=str(exc))
                return
            win.destroy()
            self.refresh()

        ttk.Button(actions, text="Tạo tài khoản", command=save, style="Primary.TButton").pack(side="right")
        fields["username"].focus_set()


class KioskApp:
    """Fullscreen touchscreen mode; Escape exits the kiosk window."""
    def __init__(self, root: tk.Tk):
        self.root = root
        self.api = ApiClient()
        root.title("VisitFlow Kiosk")
        root.configure(bg="#EEF3F8")
        root.attributes("-fullscreen", True)
        root.bind("<Escape>", lambda _event: root.destroy())
        root.bind("<Control-Alt-q>", lambda _event: root.destroy())
        self.hosts = []
        try:
            self.hosts = self.api.get("/api/kiosk/hosts")
        except ApiError as exc:
            messagebox.showerror("VisitFlow Kiosk", str(exc))
        outer = tk.Frame(root, bg="#EEF3F8", padx=30, pady=24)
        outer.pack(fill="both", expand=True)
        title = tk.Frame(outer, bg="#112A46", padx=22, pady=16)
        title.pack(fill="x", pady=(0, 14))
        tk.Label(title, text="V", bg="#E7EFFF", fg="#3159B7", font=("Segoe UI", 15, "bold"), width=3, height=2).pack(side="left", padx=(0, 12))
        brand = tk.Frame(title, bg="#112A46")
        brand.pack(side="left")
        tk.Label(brand, text="VISITFLOW", bg="#112A46", fg="white", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(brand, text="ĐĂNG KÝ VÀ KIỂM SOÁT KHÁCH", bg="#112A46", fg="#B8C8D9", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(title, text="Chào mừng quý khách", bg="#112A46", fg="white", font=("Segoe UI", 15, "bold")).pack(side="right")
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.registration = KioskRegistrationTab(self.tabs, self.api)
        self.tabs.add(self.registration, text="Đăng ký cuộc hẹn")
        self.check_page = KioskCheckPage(self.tabs, self.api)
        self.tabs.add(self.check_page, text="Quét QR vào / ra")
        tk.Label(outer, text="Nhấn Esc để đóng kiosk · Dữ liệu được lưu vào VisitFlow SQLite", bg="#EEF3F8", fg="#7B8798", font=("Segoe UI", 8)).pack(anchor="e", pady=(8, 0))


class KioskCheckPage(ttk.Frame):
    def __init__(self, parent, api):
        super().__init__(parent, padding=24, style="Page.TFrame")
        BaseTab.heading(self, "QR & Camera", "Chọn cách quét mã phù hợp với vị trí kiosk.")
        self.access_panel = QRAccessPanel(self, api, kiosk=True)
        self.access_panel.pack(fill="both", expand=True)


def main():
    parser = argparse.ArgumentParser(description="VisitFlow Windows desktop client")
    parser.add_argument("--kiosk", action="store_true", help="Mở chế độ kiosk toàn màn hình")
    args = parser.parse_args()
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("TFrame", background="#F3F6FA")
        style.configure("Page.TFrame", background="#F3F6FA")
        style.configure("TLabel", background="#F3F6FA", foreground="#34495E", font=("Segoe UI", 10))
        style.configure("Title.TLabel", background="#F3F6FA", font=("Segoe UI", 21, "bold"), foreground="#102A43")
        style.configure("Muted.TLabel", background="#F3F6FA", foreground="#718198", font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=(13, 8), background="white", foreground="#24415E", borderwidth=1)
        style.map("TButton", background=[("pressed", "#DCEAF8"), ("active", "#EAF3FF")], foreground=[("disabled", "#94A3B8")])
        style.configure("Primary.TButton", background="#2878D0", foreground="white", borderwidth=0)
        style.map("Primary.TButton", background=[("pressed", "#165FAE"), ("active", "#1F6FBE")], foreground=[("disabled", "#D5DFEA")])
        style.configure("Quiet.TButton", background="#F3F6FA", foreground="#42566F", borderwidth=0, padding=(8, 6))
        style.map("Quiet.TButton", background=[("pressed", "#DFE9F6"), ("active", "#EAF1FF")])
        style.configure("Header.TButton", background="#193B58", foreground="white", borderwidth=0, padding=(12, 8))
        style.map("Header.TButton", background=[("pressed", "#0C2034"), ("active", "#274C6B")])
        style.configure("TEntry", padding=(10, 7), fieldbackground="white", foreground="#243B53", bordercolor="#D5DFE9")
        style.configure("Search.TEntry", padding=(7, 3), fieldbackground="white", foreground="#243B53", bordercolor="white")
        style.configure("TCombobox", padding=(9, 6), fieldbackground="white", foreground="#243B53", bordercolor="#D5DFE9")
        style.configure("TCheckbutton", background="white", foreground="#34495E", font=("Segoe UI", 9))
        style.configure("Treeview", rowheight=36, font=("Segoe UI", 9), background="white", fieldbackground="white", foreground="#34495E", bordercolor="#E2EAF2")
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#EAF0F6", foreground="#40566D", padding=(9, 9), bordercolor="#E2EAF2")
        style.map("Treeview", background=[("selected", "#2878D0")], foreground=[("selected", "white")])
        style.configure("TNotebook", background="#F3F6FA", borderwidth=0, tabmargins=(0, 8, 0, 0))
        style.configure("TNotebook.Tab", font=("Segoe UI", 9, "bold"), padding=(17, 10), background="#E8EEF5", foreground="#536579")
        style.map("TNotebook.Tab", background=[("selected", "white"), ("active", "#DCEAF8")], foreground=[("selected", "#1767B1")])
    except tk.TclError:
        pass
    if args.kiosk:
        KioskApp(root)
    else:
        VisitFlowApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
