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
from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageTk


API_URL = os.environ.get("VISITFLOW_API_URL", "http://127.0.0.1:8765").rstrip("/")
STATUS_LABELS = {
    "pending": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối",
    "cancelled": "Đã hủy", "checked_in": "Đang ở trong", "checked_out": "Đã rời đi", "expired": "Hết hạn",
}
ROLE_LABELS = {"admin": "Quản trị", "receptionist": "Lễ tân", "host": "Nhân viên chủ trì", "security": "Bảo vệ"}

# One palette for the whole app; widgets below use these values.
C = {
    "bg": "#F3F4FA", "surface": "#FFFFFF", "surface_alt": "#F8F8FC", "soft": "#EFF0F7",
    "border": "#E6E7F1", "border_strong": "#D5D7E6",
    "text": "#1C1B33", "text2": "#3E3D5C", "muted": "#6E6D8A", "subtle": "#A3A3BA",
    "primary": "#5B4DF5", "primary_hover": "#4C3FE0", "primary_pressed": "#3F33C4",
    "primary_soft": "#EFEDFF", "primary_disabled": "#BEB8FB", "select": "#E6E3FF",
    "navy": "#24205A", "navy2": "#2F2A72", "navy3": "#3B3591", "on_navy": "#C9C6F2",
    "grad1": "#5B4DF5", "grad2": "#9B5CF6", "grad3": "#3B2FB8",
    "success": "#0F8A5F", "success_soft": "#E3F7EE", "warning": "#B86A0B", "warning_soft": "#FFF3DC",
    "danger": "#D33A4E", "danger_soft": "#FFEEF0",
}
FONT = "Segoe UI"
RADIUS = 14
_IMAGES: list = []
_BG_STYLES: set = set()
FRAME_INTERIOR = {"Card.TFrame": "white", "Flat.TFrame": "white", "Pill.TFrame": "white", "Field.TFrame": "white",
                  "FieldFocus.TFrame": "white", "Soft.TFrame": C["surface_alt"], "NavOn.TFrame": C["primary_soft"],
                  "NavHover.TFrame": C["surface_alt"], "NavOff.TFrame": "white"}


def _hex_rgba(color: str, alpha: int = 255):
    return ImageColor.getrgb(color)[:3] + (alpha,)


def round_image(width, height, radius, fill, border=None, border_width=1, shadow=0, shadow_alpha=30, shadow_dy=3):
    """Anti-aliased rounded rectangle (optionally with a soft drop shadow) as a PIL RGBA image."""
    ss = 4
    W, H = width * ss, height * ss
    image = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if shadow:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(
            (shadow * ss, (shadow + shadow_dy) * ss, W - shadow * ss, H - (shadow - shadow_dy) * ss),
            radius * ss, fill=(40, 34, 110, shadow_alpha))
        image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(shadow * ss * 0.55)))
    margin = shadow * ss
    draw = ImageDraw.Draw(image)
    box = (margin, margin, W - margin - 1, H - margin - 1)
    if border:
        draw.rounded_rectangle(box, radius * ss, fill=_hex_rgba(border))
        inset = border_width * ss
        box = (box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset)
        draw.rounded_rectangle(box, max(1, (radius - border_width) * ss), fill=_hex_rgba(fill) if isinstance(fill, str) else fill)
    else:
        draw.rounded_rectangle(box, radius * ss, fill=_hex_rgba(fill) if isinstance(fill, str) else fill)
    return image.resize((width, height), Image.LANCZOS)


def tk_image(pil_image):
    photo = ImageTk.PhotoImage(pil_image)
    _IMAGES.append(photo)
    return photo


def gradient_image(width, height, start=None, end=None, blobs=True):
    """Diagonal gradient with soft translucent circles, used behind login and kiosk headers."""
    width, height = max(2, int(width)), max(2, int(height))
    small = Image.new("RGB", (2, 2))
    a, b = _hex_rgba(start or C["grad3"])[:3], _hex_rgba(end or C["grad2"])[:3]
    mid = _hex_rgba(C["grad1"])[:3]
    small.putdata([a, mid, mid, b])
    image = small.resize((width, height), Image.BILINEAR).convert("RGBA")
    if blobs:
        layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        unit = max(width, height)
        for fx, fy, fr, alpha in ((0.92, 0.08, 0.30, 38), (0.06, 0.95, 0.24, 30), (0.55, 1.05, 0.16, 22), (0.30, -0.05, 0.10, 26)):
            cx, cy, r = fx * width, fy * height, fr * unit
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, alpha))
        image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(unit * 0.01)))
    return image


def _element(style, name, base, states=(), border=16, padding=None, sticky="nsew"):
    args = [tk_image(base)]
    for state, pil in states:
        args.append((state, tk_image(pil)))
    options = {"border": border, "sticky": sticky}
    if padding is not None:
        options["padding"] = padding
    style.element_create(name, "image", args[0], *args[1:], **options)


def _fit_corner_background(event):
    """Rounded images blend their corners with the style background, so match it to the parent's colour."""
    widget = event.widget
    try:
        style_name = widget.cget("style") or widget.winfo_class()
        parent = widget.nametowidget(widget.winfo_parent())
        try:
            parent_bg = parent.cget("bg")
        except tk.TclError:
            parent_style = parent.cget("style") or parent.winfo_class()
            parent_bg = FRAME_INTERIOR.get(parent_style) or ttk.Style(widget).lookup(parent_style, "background") or C["bg"]
        base = style_name.split(".", 1)[1] if style_name.startswith("bg") else style_name
        if parent_bg.lower() == C["bg"].lower():
            target = base
        else:
            rgb = widget.winfo_rgb(parent_bg)
            key = "bg%02x%02x%02x" % (rgb[0] >> 8, rgb[1] >> 8, rgb[2] >> 8)
            target = f"{key}.{base}"
            if target not in _BG_STYLES:
                ttk.Style(widget).configure(target, background=parent_bg)
                _BG_STYLES.add(target)
        if target != style_name:
            widget.configure(style=target)
    except tk.TclError:
        pass


def apply_theme(root: tk.Tk):
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    root.option_add("*Font", (FONT, 10))
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))
    root.option_add("*TCombobox*Listbox.selectBackground", C["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", C["text"])
    root.option_add("*TCombobox*Listbox.borderWidth", 0)
    root.option_add("*Menu.font", (FONT, 10))
    root.option_add("*Menu.activeBackground", C["select"])
    root.option_add("*Menu.activeForeground", C["text"])
    root.option_add("*Menu.background", "white")
    root.option_add("*Menu.relief", "flat")

    style.configure(".", font=(FONT, 10), background=C["bg"], foreground=C["text2"],
                    bordercolor=C["border_strong"], lightcolor=C["border_strong"], darkcolor=C["border_strong"],
                    troughcolor=C["soft"], focuscolor=C["primary"], selectbackground=C["select"], selectforeground=C["text"])
    style.configure("TFrame", background=C["bg"])
    style.configure("Page.TFrame", background=C["bg"])
    style.configure("TLabel", background=C["bg"], foreground=C["text2"], font=(FONT, 10))
    style.configure("Title.TLabel", background=C["bg"], font=(FONT, 20, "bold"), foreground=C["text"])
    style.configure("Muted.TLabel", background=C["bg"], foreground=C["muted"], font=(FONT, 9))

    # Cards: white, rounded, with a soft indigo-tinted shadow.
    _element(style, "Card.bg", round_image(180, 96, RADIUS, "white", border=C["border"], shadow=7, shadow_alpha=26), border=30)
    style.layout("Card.TFrame", [("Card.bg", {"sticky": "nsew"})])
    style.configure("Card.TFrame", background=C["bg"])
    _element(style, "Flat.bg", round_image(140, 40, 12, "white", border=C["border"]), border=13)
    style.layout("Flat.TFrame", [("Flat.bg", {"sticky": "nsew"})])
    _element(style, "Soft.bg", round_image(140, 40, 12, C["surface_alt"], border=C["border"]), border=13)
    style.layout("Soft.TFrame", [("Soft.bg", {"sticky": "nsew"})])
    style.configure("Soft.TFrame", background="white")
    _element(style, "Pill.bg", round_image(64, 42, 16, "white", border=C["border"], shadow=3, shadow_alpha=18), border=20)
    style.layout("Pill.TFrame", [("Pill.bg", {"sticky": "nsew"})])
    _element(style, "Field.bg", round_image(80, 24, 9, "white", border=C["border_strong"]), border=10)
    style.layout("Field.TFrame", [("Field.bg", {"sticky": "nsew"})])
    _element(style, "FieldFocus.bg", round_image(80, 24, 9, "white", border=C["primary"], border_width=2), border=10)
    style.layout("FieldFocus.TFrame", [("FieldFocus.bg", {"sticky": "nsew"})])
    _element(style, "NavOn.bg", round_image(140, 28, 11, C["primary_soft"]), border=12)
    style.layout("NavOn.TFrame", [("NavOn.bg", {"sticky": "nsew"})])
    style.configure("NavOn.TFrame", background="white")
    _element(style, "NavHover.bg", round_image(140, 28, 11, C["surface_alt"]), border=12)
    style.layout("NavHover.TFrame", [("NavHover.bg", {"sticky": "nsew"})])
    style.configure("NavHover.TFrame", background="white")
    _element(style, "NavOff.bg", round_image(140, 28, 11, "white"), border=12)
    style.layout("NavOff.TFrame", [("NavOff.bg", {"sticky": "nsew"})])
    style.configure("NavOff.TFrame", background="white")

    # Buttons: rounded, one look per role, image per state.
    def button(name, fill, hover, pressed, disabled, border=None, hover_border=None, disabled_border=None, radius=10):
        element = f"{name}.rbg"
        size = (2 * radius + 22, 2 * radius + 4)
        _element(style, element, round_image(*size, radius, fill, border=border),
                 states=[("disabled", round_image(*size, radius, disabled, border=disabled_border or border)),
                         ("pressed", round_image(*size, radius, pressed, border=hover_border or border)),
                         ("active", round_image(*size, radius, hover, border=hover_border or border))],
                 border=radius + 1, padding=(4, 2))
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])

    style.configure("TButton", font=(FONT, 9, "bold"), padding=(16, 8), foreground=C["text2"], anchor="center", background=C["bg"])
    style.map("TButton", foreground=[("disabled", C["subtle"]), ("active", C["primary"])],
              background=[], bordercolor=[], lightcolor=[], darkcolor=[])
    button("TButton", "white", C["primary_soft"], C["select"], C["surface_alt"], border=C["border_strong"],
           hover_border="#C9C3FB", disabled_border=C["border"])
    style.configure("Primary.TButton", foreground="white")
    style.map("Primary.TButton", foreground=[("disabled", "white")])
    button("Primary.TButton", C["primary"], C["primary_hover"], C["primary_pressed"], C["primary_disabled"])
    style.configure("Quiet.TButton", foreground=C["text2"], padding=(12, 7))
    style.map("Quiet.TButton", foreground=[("disabled", C["subtle"]), ("active", C["primary"])])
    button("Quiet.TButton", C["soft"], C["primary_soft"], C["select"], C["surface_alt"])
    style.configure("Danger.TButton", foreground=C["danger"])
    style.map("Danger.TButton", foreground=[("disabled", "#EBA8B1"), ("active", C["danger"])])
    button("Danger.TButton", C["danger_soft"], "#FFE0E4", "#FFD2D8", C["surface_alt"])
    style.configure("Header.TButton", foreground="white", padding=(14, 8))
    style.map("Header.TButton", foreground=[("active", "white")])
    button("Header.TButton", "#FFFFFF", "#FFFFFF", "#FFFFFF", "#FFFFFF")
    _element(style, "Header.TButton.rbg2", round_image(46, 28, 12, (255, 255, 255, 46)),
             states=[("pressed", round_image(46, 28, 12, (255, 255, 255, 30))), ("active", round_image(46, 28, 12, (255, 255, 255, 70)))],
             border=13)
    style.layout("Header.TButton", [("Header.TButton.rbg2", {"sticky": "nsew", "children": [
        ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])

    # Chips and segmented filters: fully rounded pills.
    for name, fill, hover, fg in (("ChipPrimary", C["primary_soft"], C["select"], C["primary"]),
                                  ("ChipWarning", C["warning_soft"], "#FFE9BF", C["warning"]),
                                  ("ChipSuccess", C["success_soft"], "#CDEFDF", C["success"])):
        style.configure(f"{name}.TButton", font=(FONT, 8, "bold"), padding=(12, 5), foreground=fg)
        style.map(f"{name}.TButton", foreground=[("active", fg)])
        button(f"{name}.TButton", fill, hover, hover, fill, radius=12)
    style.configure("Seg.TButton", font=(FONT, 8), padding=(10, 4), foreground=C["muted"])
    style.map("Seg.TButton", foreground=[("active", C["primary"])])
    button("Seg.TButton", "white", C["surface_alt"], C["primary_soft"], "white", radius=11)
    style.configure("Mode.Seg.TButton", font=(FONT, 9, "bold"), padding=(16, 7))
    style.configure("Mode.SegOn.TButton", font=(FONT, 9, "bold"), padding=(16, 7))
    style.configure("SegOn.TButton", font=(FONT, 8, "bold"), padding=(10, 4), foreground="white")
    style.map("SegOn.TButton", foreground=[("active", "white")])
    button("SegOn.TButton", C["primary"], C["primary_hover"], C["primary_pressed"], C["primary"], radius=11)

    # Inputs: rounded field, indigo ring while focused.
    field_normal = round_image(64, 24, 9, "white", border=C["border_strong"])
    field_hover = round_image(64, 24, 9, "white", border=C["subtle"])
    field_focus = round_image(64, 24, 9, "white", border=C["primary"], border_width=2)
    field_disabled = round_image(64, 24, 9, C["surface_alt"], border=C["border"])
    _element(style, "Round.field", field_normal,
             states=[("disabled", field_disabled), ("focus", field_focus), ("hover", field_hover)], border=10, padding=(10, 6))
    arrow = Image.new("RGBA", (22, 16), (0, 0, 0, 0))
    ImageDraw.Draw(arrow).line((6, 6, 11, 11, 16, 6), fill=_hex_rgba(C["muted"]), width=2, joint="curve")
    arrow_on = Image.new("RGBA", (22, 16), (0, 0, 0, 0))
    ImageDraw.Draw(arrow_on).line((6, 6, 11, 11, 16, 6), fill=_hex_rgba(C["primary"]), width=2, joint="curve")
    _element(style, "Round.downarrow", arrow, states=[("active", arrow_on), ("focus", arrow_on)], border=0, sticky="")
    style.layout("TEntry", [("Round.field", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    style.layout("TCombobox", [("Round.field", {"sticky": "nswe", "children": [
        ("Round.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    style.layout("TSpinbox", [("Round.field", {"side": "top", "sticky": "we", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("Spinbox.uparrow", {"side": "top", "sticky": "e"}), ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nswe", "children": [("Spinbox.textarea", {"sticky": "nswe"})]})]})])
    for name in ("TEntry", "TSpinbox", "TCombobox"):
        style.configure(name, padding=(4, 3), fieldbackground="white", foreground=C["text"], background=C["bg"],
                        insertcolor=C["primary"], arrowcolor=C["muted"], arrowsize=12,
                        selectbackground=C["select"], selectforeground=C["text"], bordercolor="white", lightcolor="white", darkcolor="white")
        style.map(name, foreground=[("disabled", C["subtle"])], selectbackground=[("readonly", "white")],
                  selectforeground=[("readonly", C["text"])], fieldbackground=[], arrowcolor=[("active", C["primary"])])
    style.configure("Search.TEntry", padding=(6, 4))
    style.layout("Search.TEntry", [("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})])
    style.configure("TCheckbutton", background="white", foreground=C["text2"], font=(FONT, 9),
                    indicatorbackground="white", indicatorforeground=C["primary"], indicatormargin=(0, 0, 8, 0))
    style.map("TCheckbutton", background=[("active", "white")], indicatorbackground=[("selected", C["primary_soft"])])

    # Tables: airy rows, quiet header, soft selection.
    style.configure("Treeview", rowheight=38, font=(FONT, 9), background="white", fieldbackground="white",
                    foreground=C["text2"], bordercolor="white", lightcolor="white", darkcolor="white", borderwidth=0)
    style.configure("Treeview.Heading", font=(FONT, 9, "bold"), background="white", foreground=C["subtle"],
                    padding=(10, 10), relief="flat", bordercolor=C["border"], lightcolor="white", darkcolor=C["border"])
    style.map("Treeview.Heading", background=[("active", C["surface_alt"])], foreground=[("active", C["primary"])])
    style.map("Treeview", background=[("selected", C["select"])], foreground=[("selected", C["primary_pressed"])])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    # Scrollbars: slim rounded thumb on a white track.
    thumb = round_image(12, 40, 6, C["border_strong"])
    thumb_on = round_image(12, 40, 6, C["subtle"])
    _element(style, "Round.vthumb", thumb, states=[("pressed", thumb_on), ("active", thumb_on)], border=(5, 8), sticky="ns")
    hthumb, hthumb_on = thumb.rotate(90, expand=True), thumb_on.rotate(90, expand=True)
    _element(style, "Round.hthumb", hthumb, states=[("pressed", hthumb_on), ("active", hthumb_on)], border=(8, 5), sticky="we")
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [("Round.vthumb", {"expand": "1", "sticky": "nswe"})]})])
    style.layout("Horizontal.TScrollbar", [("Horizontal.Scrollbar.trough", {"sticky": "we", "children": [("Round.hthumb", {"expand": "1", "sticky": "nswe"})]})])
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", troughcolor="white", background="white", bordercolor="white",
                        lightcolor="white", darkcolor="white", gripcount=0, arrowsize=12, relief="flat", borderwidth=2)

    # Tabs: a soft rail with the selected tab lifted as a white pill.
    _element(style, "Round.tab", round_image(64, 28, 11, C["soft"]),
             states=[("selected", round_image(64, 28, 11, "white", border=C["border"])),
                     ("active", round_image(64, 28, 11, C["primary_soft"]))], border=12)
    style.layout("TNotebook.Tab", [("Round.tab", {"sticky": "nswe", "children": [
        ("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [("Notebook.label", {"side": "top", "sticky": ""})]})]})])
    style.configure("TNotebook", background=C["bg"], borderwidth=0, tabmargins=(0, 4, 0, 10),
                    lightcolor=C["bg"], darkcolor=C["bg"], bordercolor=C["bg"])
    style.layout("TNotebook", [("Notebook.client", {"sticky": "nswe"})])
    style.configure("TNotebook.Tab", font=(FONT, 10, "bold"), padding=(22, 10), background=C["bg"], foreground=C["muted"])
    style.map("TNotebook.Tab", foreground=[("selected", C["primary"]), ("active", C["primary_hover"])],
              background=[], lightcolor=[], expand=[("selected", (0, 0, 0, 0))], padding=[("selected", (22, 10))])

    for widget_class in ("TButton", "TEntry", "TCombobox", "TSpinbox", "TNotebook"):
        root.bind_class(widget_class, "<Map>", _fit_corner_background, add="+")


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


def attach_tooltip(widget, text: str):
    """Small dark tooltip shown while the pointer rests on a widget."""
    def show(event):
        hide(event)
        tip = tk.Toplevel(widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{event.x_root + 12}+{event.y_root + 14}")
        tk.Label(tip, text=text, bg=C["navy"], fg="white", font=(FONT, 8), padx=9, pady=5).pack()
        widget._visitflow_tooltip = tip

    def hide(_event=None):
        tip = getattr(widget, "_visitflow_tooltip", None)
        if tip is not None and tip.winfo_exists():
            tip.destroy()
        widget._visitflow_tooltip = None

    widget.bind("<Enter>", show, add="+")
    widget.bind("<Leave>", hide, add="+")


def draw_logo(canvas: tk.Canvas, x: float, y: float, size: float, tile="gradient", glyph="white", accent="#D9D4FF"):
    """VisitFlow mark: a rounded tile with a door-and-arrow glyph."""
    if tile:
        image = gradient_image(size, size, C["grad1"], C["grad2"], blobs=False) if tile == "gradient" else Image.new("RGBA", (int(size), int(size)), tile)
        mask = round_image(int(size), int(size), int(size * 0.3), "white").getchannel("A")
        image.putalpha(mask)
        photo = tk_image(image)
        canvas.create_image(x, y, image=photo, anchor="nw")
    s = size / 38
    canvas.create_rectangle(x + 11 * s, y + 9 * s, x + 23 * s, y + 29 * s, outline=glyph, width=max(2, int(2.2 * s)))
    canvas.create_line(x + 17 * s, y + 19 * s, x + 30 * s, y + 19 * s, fill=accent, width=max(2, int(2.2 * s)), arrow="last",
                       arrowshape=(6 * s, 7 * s, 3 * s))


def open_form_dialog(parent, title: str, subtitle: str, size: tuple[int, int] = (720, 600)):
    width, height = size
    height = min(height, parent.winfo_screenheight() - 80)
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent.winfo_toplevel())
    win.configure(bg="white")
    win.minsize(width, height)
    win.geometry(f"{width}x{height}")
    win.update_idletasks()
    owner = parent.winfo_toplevel()
    x = owner.winfo_rootx() + max(0, (owner.winfo_width() - width) // 2)
    y = max(0, min(owner.winfo_rooty() + max(0, (owner.winfo_height() - height) // 2), owner.winfo_screenheight() - height - 60))
    win.geometry(f"{width}x{height}+{x}+{y}")

    outer = tk.Frame(win, bg="white")
    outer.pack(fill="both", expand=True)
    header = tk.Frame(outer, bg="white", padx=28, pady=16)
    header.pack(fill="x")
    tk.Frame(header, bg=C["primary"], width=4).pack(side="left", fill="y", padx=(0, 14))
    title_block = tk.Frame(header, bg="white")
    title_block.pack(side="left", fill="x", expand=True)
    tk.Label(title_block, text=title, bg="white", fg=C["text"], font=(FONT, 16, "bold")).pack(anchor="w")
    tk.Label(title_block, text=subtitle, bg="white", fg=C["muted"], font=(FONT, 10), wraplength=width - 110, justify="left").pack(anchor="w", pady=(3, 0))
    tk.Frame(outer, bg=C["border"], height=1).pack(fill="x")
    card = tk.Frame(outer, bg="white", padx=28, pady=16)
    card.pack(fill="both", expand=True)
    win.grab_set()
    return win, card


def add_form_field(parent, label: str, widget_factory, *args, required: bool = False, helper: str = "", **kwargs):
    field = tk.Frame(parent, bg="white")
    label_row = tk.Frame(field, bg="white")
    label_row.pack(fill="x", pady=(0, 5))
    tk.Label(label_row, text=label, bg="white", fg=C["text2"], font=(FONT, 9, "bold")).pack(side="left")
    if required:
        tk.Label(label_row, text=" *", bg="white", fg=C["danger"], font=("Segoe UI", 9, "bold")).pack(side="left")
    widget = widget_factory(field, *args, **kwargs)
    widget.pack(fill="x")
    tk.Label(
        field, text=helper, bg="white", fg=C["subtle"], font=("Segoe UI", 8),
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
        self.root.configure(bg=C["bg"])
        self.show_auth()

    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()

    def show_auth(self):
        self.clear()
        for shortcut in ("<F5>", "<Control-f>", "<Escape>"):
            self.root.unbind(shortcut)
        backdrop = tk.Canvas(self.root, highlightthickness=0, bd=0, bg=C["grad1"])
        backdrop.pack(fill="both", expand=True)
        form = tk.Frame(backdrop, bg="white")
        self._auth_backdrop = backdrop

        def render(_event=None):
            width, height = max(backdrop.winfo_width(), 900), max(backdrop.winfo_height(), 560)
            card_w, card_h = 470, min(610, height - 60)
            card_x = max(int(width * 0.54), width - card_w - 120)
            card_y = (height - card_h) // 2
            scene = gradient_image(width, height)
            shadow = 16
            scene.alpha_composite(round_image(card_w + 2 * shadow, card_h + 2 * shadow, 24, "white", shadow=shadow, shadow_alpha=90, shadow_dy=8),
                                  (card_x - shadow, card_y - shadow))
            left = 72
            scene.alpha_composite(round_image(46, 46, 13, "white"), (left, 56))
            glass_top = card_y + card_h - 150
            scene.alpha_composite(round_image(330, 128, 20, (255, 255, 255, 34), border=None), (left, glass_top))
            for index in range(3):
                scene.alpha_composite(round_image(26, 26, 13, (255, 255, 255, 48)), (left, 316 + index * 40))
            backdrop._scene = tk_image(scene)
            backdrop.delete("all")
            backdrop.create_image(0, 0, image=backdrop._scene, anchor="nw")
            draw_logo(backdrop, left + 4, 60, 38, tile=None, glyph=C["primary"], accent=C["grad2"])
            backdrop.create_text(left + 60, 66, text="VisitFlow", fill="white", font=(FONT, 16, "bold"), anchor="nw")
            backdrop.create_text(left + 60, 92, text="Visitor management", fill=C["on_navy"], font=(FONT, 9), anchor="nw")
            backdrop.create_text(left, 150, text="Đón tiếp an tâm.\nRa vào kiểm soát.", fill="white", font=(FONT, 28, "bold"), anchor="nw")
            backdrop.create_text(left, 262, text="Một điểm chạm cho toàn bộ hành trình khách\nđến doanh nghiệp của bạn.",
                                 fill=C["on_navy"], font=(FONT, 11), anchor="nw")
            for index, text in enumerate(("Phê duyệt lịch hẹn nhanh", "Mã QR riêng cho từng lượt", "Nhật ký ra vào rõ ràng")):
                y = 316 + index * 40 + 13
                backdrop.create_text(left + 13, y, text="✓", fill="white", font=(FONT, 9, "bold"))
                backdrop.create_text(left + 40, y, text=text, fill="white", font=(FONT, 11), anchor="w")
            backdrop.create_text(left + 22, glass_top + 22, text="VISITOR PASS", fill="white", font=(FONT, 8, "bold"), anchor="nw")
            backdrop.create_text(left + 22, glass_top + 46, text="Khách: Nguyễn An", fill="white", font=(FONT, 13, "bold"), anchor="nw")
            backdrop.create_text(left + 22, glass_top + 74, text="Tầng 5 · 14:30 – 15:30", fill=C["on_navy"], font=(FONT, 9), anchor="nw")
            for col, row in ((0, 0), (2, 0), (1, 1), (0, 2), (2, 2), (3, 1), (3, 3), (1, 3)):
                x0, y0 = left + 250 + col * 13, glass_top + 30 + row * 13
                backdrop.create_rectangle(x0, y0, x0 + 10, y0 + 10, fill="white", outline="")
            form.place(x=card_x + 44, y=card_y + 38, width=card_w - 88, height=card_h - 76)

        backdrop.bind("<Configure>", render)
        form.after_idle(render)
        tk.Label(form, text="CỔNG ĐIỀU HÀNH", bg="white", fg=C["primary"], font=(FONT, 8, "bold")).pack(anchor="w")
        tk.Label(form, text="Chào mừng trở lại", bg="white", fg=C["text"], font=(FONT, 22, "bold")).pack(anchor="w", pady=(6, 4))
        tk.Label(form, text="Đăng nhập để quản lý khách, lịch hẹn và hoạt động ra vào.", bg="white", fg=C["muted"], font=(FONT, 10), wraplength=370, justify="left").pack(anchor="w", pady=(0, 14))

        try:
            setup = self.api.get("/api/setup/status")
        except ApiError as exc:
            tk.Label(form, text="API CHƯA SẴN SÀNG", bg=C["danger_soft"], fg=C["danger"], font=("Segoe UI", 9, "bold"), padx=10, pady=8).pack(anchor="w")
            tk.Label(form, text=str(exc), bg="white", fg=C["muted"], wraplength=370, justify="left").pack(anchor="w", pady=10)
            ttk.Button(form, text="Thử kết nối lại", command=self.show_auth, style="Primary.TButton").pack(anchor="w", pady=(6, 0), ipady=5)
            return

        if setup.get("needs_admin"):
            tk.Label(form, text="Thiết lập lần đầu", bg=C["warning_soft"], fg=C["warning"], font=("Segoe UI", 8, "bold"), padx=9, pady=5).pack(anchor="w", pady=(0, 4))
            self._auth_field(form, "Tên đăng nhập", "username")
            self._auth_field(form, "Họ tên quản trị viên", "full_name")
            self._auth_field(form, "Mật khẩu (ít nhất 10 ký tự)", "password", True)
            action = ttk.Button(form, text="Tạo tài khoản quản trị  →", command=self.create_first_admin, style="Primary.TButton")
            action.pack(fill="x", pady=(19, 0), ipady=7)
        else:
            self._auth_field(form, "Tên đăng nhập", "username")
            self._auth_field(form, "Mật khẩu", "password", True)
            self.auth_feedback = tk.Label(form, text="", bg="white", fg=C["danger"], font=("Segoe UI", 9), anchor="w", justify="left", wraplength=370)
            self.auth_feedback.pack(fill="x", pady=(10, 0))
            action = ttk.Button(form, text="Đăng nhập hệ thống  →", command=self.login, style="Primary.TButton")
            action.pack(fill="x", pady=(13, 0), ipady=8)
            self.root.bind("<Return>", lambda _event: self.login())
            self.auth_username.focus_set()
        tk.Frame(form, bg=C["border"], height=1).pack(fill="x", pady=(26, 13))
        security = tk.Frame(form, bg="white")
        security.pack(fill="x")
        tk.Label(security, text="●  Kết nối nội bộ", bg="white", fg=C["success"], font=(FONT, 9, "bold")).pack(side="left")
        tk.Label(security, text="Dữ liệu lưu trong SQLite", bg="white", fg=C["subtle"], font=("Segoe UI", 8)).pack(side="right")
        tk.Label(form, text="Tài khoản truy cập do quản trị viên cấp. Nếu gặp sự cố, liên hệ bộ phận IT.", bg="white", fg=C["subtle"], font=("Segoe UI", 8), wraplength=370, justify="left").pack(anchor="w", pady=(12, 0))

    def _auth_field(self, parent, label, key, secret=False):
        tk.Label(parent, text=label, bg="white", fg=C["text2"], font=(FONT, 9, "bold")).pack(anchor="w", pady=(10, 6))
        field = ttk.Frame(parent, style="Field.TFrame", padding=(4, 3))
        field.pack(fill="x")
        entry = tk.Entry(field, show="●" if secret else "", relief="flat", bd=0, bg="white", fg=C["text"], insertbackground=C["primary"], font=(FONT, 11))
        entry.pack(side="left", fill="x", expand=True, padx=(10, 3), ipady=7)
        entry.bind("<FocusIn>", lambda _event: field.configure(style="FieldFocus.TFrame"), add="+")
        entry.bind("<FocusOut>", lambda _event: field.configure(style="Field.TFrame"), add="+")
        if secret:
            def toggle_password():
                hidden = bool(entry.cget("show"))
                entry.configure(show="" if hidden else "●")
                reveal.configure(text="Ẩn" if hidden else "Hiện")
            reveal = tk.Button(field, text="Hiện", command=toggle_password, relief="flat", borderwidth=0, bg="white", fg=C["muted"], activebackground="white", font=(FONT, 9, "bold"), cursor="hand2", padx=12)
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
                feedback.configure(text=str(exc), fg=C["danger"])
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
        self.root.configure(bg=C["bg"])
        self.root.minsize(1240, 720)

        # Left: floating white navigation card with brand, pages and the signed-in user.
        sidebar_host = tk.Frame(self.root, bg=C["bg"], width=236)
        sidebar_host.pack(side="left", fill="y")
        sidebar_host.pack_propagate(False)
        sidebar = make_card(sidebar_host, padx=8, pady=10)
        sidebar.pack(fill="both", expand=True, padx=(10, 0), pady=10)
        brand = tk.Frame(sidebar, bg="white", padx=8, pady=6)
        brand.pack(fill="x")
        logo = tk.Canvas(brand, width=38, height=38, bg="white", highlightthickness=0)
        logo.pack(side="left", padx=(0, 11))
        draw_logo(logo, 0, 0, 38)
        brand_text = tk.Frame(brand, bg="white")
        brand_text.pack(side="left")
        tk.Label(brand_text, text="VisitFlow", bg="white", fg=C["text"], font=(FONT, 14, "bold")).pack(anchor="w")
        tk.Label(brand_text, text="Quản lý khách ra vào", bg="white", fg=C["muted"], font=(FONT, 8)).pack(anchor="w")
        tk.Label(sidebar, text="Menu", bg="white", fg=C["subtle"], font=(FONT, 8, "bold"), anchor="w").pack(fill="x", padx=12, pady=(18, 6))
        nav = tk.Frame(sidebar, bg="white")
        nav.pack(fill="x")

        account = make_card(sidebar, padx=8, pady=7, style="Soft.TFrame")
        account.pack(side="bottom", fill="x")
        name_parts = self.user["full_name"].split()
        initials = (name_parts[0][0] + (name_parts[-1][0] if len(name_parts) > 1 else "")).upper() if name_parts else "VF"
        avatar = tk.Canvas(account, width=36, height=36, bg=C["surface_alt"], highlightthickness=0)
        avatar.pack(side="left", padx=(0, 10))
        mask = Image.new("L", (144, 144), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 143, 143), fill=255)
        circle = gradient_image(36, 36, C["grad1"], C["grad2"], blobs=False)
        circle.putalpha(mask.resize((36, 36), Image.LANCZOS))
        avatar_img = tk_image(circle)
        avatar.create_image(18, 18, image=avatar_img)
        avatar.create_text(18, 18, text=initials, fill="white", font=(FONT, 10, "bold"))
        who = tk.Frame(account, bg=C["surface_alt"])
        who.pack(side="left", fill="x", expand=True)
        tk.Label(who, text=self.user["full_name"], bg=C["surface_alt"], fg=C["text"], font=(FONT, 9, "bold"), anchor="w").pack(fill="x")
        tk.Label(who, text=ROLE_LABELS.get(self.user["role"], self.user["role"]), bg=C["surface_alt"], fg=C["muted"], font=(FONT, 8), anchor="w").pack(fill="x")
        logout = tk.Button(account, text="⏻", command=self.logout, relief="flat", borderwidth=0, bg=C["surface_alt"], fg=C["muted"],
                           activebackground=C["surface_alt"], activeforeground=C["danger"], font=("Segoe UI Symbol", 12), cursor="hand2", padx=4)
        logout.pack(side="right")
        attach_tooltip(logout, "Đăng xuất")

        # Right: header floating on the page background.
        main = tk.Frame(self.root, bg=C["bg"])
        main.pack(side="left", fill="both", expand=True)
        header = tk.Frame(main, bg=C["bg"], height=70, padx=16)
        header.pack(fill="x")
        header.pack_propagate(False)
        header.grid_columnconfigure(0, weight=1)
        header.grid_rowconfigure(0, weight=1)

        search_area = tk.Frame(header, bg=C["bg"])
        search_area.grid(row=0, column=0, sticky="w")
        search_line = ttk.Frame(search_area, style="Pill.TFrame", padding=(12, 5))
        search_line.pack(side="left")
        tk.Label(search_line, text="⌕", bg="white", fg=C["muted"], font=("Segoe UI Symbol", 13)).pack(side="left", padx=(4, 2))
        self.search_var = tk.StringVar()
        search_entry = tk.Entry(search_line, textvariable=self.search_var, relief="flat", bd=0, bg="white", fg=C["text"],
                                insertbackground=C["primary"], font=(FONT, 10), width=32)
        search_entry.pack(side="left", ipady=6, padx=(4, 4))
        placeholder = tk.Label(search_line, text="Tìm khách, SĐT, người đón…  Ctrl+F", bg="white", fg=C["subtle"], font=(FONT, 9))
        def sync_placeholder(*_args):
            if self.search_var.get():
                placeholder.place_forget()
            else:
                placeholder.place(in_=search_entry, x=2, rely=0.5, anchor="w")
        placeholder.bind("<Button-1>", lambda _event: search_entry.focus_set())
        self.search_var.trace_add("write", sync_placeholder)
        search_line.after_idle(sync_placeholder)
        tk.Button(search_line, text="×", command=lambda: self.search_var.set(""), relief="flat", borderwidth=0, bg="white", fg=C["subtle"],
                  activebackground="white", font=(FONT, 12), cursor="hand2", padx=6).pack(side="right")
        self.search_var.trace_add("write", lambda *_args: getattr(self, "dashboard_tab", None) and self.dashboard_tab.refresh_table())
        quick = tk.Frame(search_area, bg=C["bg"])
        quick.pack(side="left", padx=(12, 0))
        self.header_filters = {}
        for label, key, chip_style in (("Hôm nay", "today", "ChipPrimary.TButton"), ("Chờ duyệt", "pending", "ChipWarning.TButton"), ("Đang ở trong", "inside", "ChipSuccess.TButton")):
            chip = ttk.Button(quick, text=label, style=chip_style, cursor="hand2",
                              command=lambda value=key: getattr(self, "dashboard_tab", None) and self.dashboard_tab.set_filter(value))
            chip.pack(side="left", padx=(0, 6))
            self.header_filters[key] = chip

        utility = tk.Frame(header, bg=C["bg"])
        utility.grid(row=0, column=1, sticky="e")
        status_pill = ttk.Frame(utility, style="Pill.TFrame", padding=(14, 9))
        status_pill.pack(side="left", padx=(0, 8))
        self.api_status = tk.Label(status_pill, text="●", bg="white", fg="#10B981", font=(FONT, 9, "bold"))
        self.api_status.pack(side="left", padx=(0, 5))
        tk.Label(status_pill, text="API nội bộ", bg="white", fg=C["text2"], font=(FONT, 8, "bold")).pack(side="left")
        pending = getattr(self, "dashboard_tab", None)
        pending_count = pending.last_data.get("pending", 0) if pending else 0
        bell = ttk.Frame(utility, style="Pill.TFrame", padding=(8, 4))
        bell.pack(side="left", padx=(0, 8))
        notice = tk.Button(bell, text=f"🔔  {pending_count}", command=lambda: getattr(self, "dashboard_tab", None) and self.dashboard_tab.set_filter("pending"),
                           bg="white", fg=C["text2"], activebackground="white", activeforeground=C["primary"], relief="flat", borderwidth=0,
                           font=("Segoe UI Symbol", 10), cursor="hand2", padx=6)
        notice.pack()
        attach_tooltip(notice, "Yêu cầu đang chờ duyệt")
        self.root.pending_button = notice
        clock = ttk.Frame(utility, style="Pill.TFrame", padding=(14, 9))
        clock.pack(side="left")
        self.clock_label = tk.Label(clock, text="", bg="white", fg=C["text2"], font=(FONT, 9, "bold"))
        self.clock_label.pack(side="left")
        self.root.api_status_label = self.api_status

        page_host = tk.Frame(main, bg=C["bg"])
        page_host.pack(fill="both", expand=True)
        page_host.rowconfigure(0, weight=1)
        page_host.columnconfigure(0, weight=1)
        self.tabs = page_host
        pages = []
        route_by_title = {}

        def paint_row(entry, mode):
            _page, row, icon_label, text_label, _marker = entry
            row.configure(style={"on": "NavOn.TFrame", "hover": "NavHover.TFrame"}.get(mode, "NavOff.TFrame"))
            bg = {"on": C["primary_soft"], "hover": C["surface_alt"]}.get(mode, "white")
            icon_label.configure(bg=bg, fg=C["primary"] if mode == "on" else C["muted"])
            text_label.configure(bg=bg, fg=C["primary"] if mode == "on" else C["text2"],
                                 font=(FONT, 10, "bold") if mode == "on" else (FONT, 10))

        def show_page(page):
            page.tkraise()
            for entry in pages:
                paint_row(entry, "on" if entry[0] is page else "off")

        def add_page(page, title, icon):
            page.grid(row=0, column=0, sticky="nsew")
            row = ttk.Frame(nav, style="NavOff.TFrame", padding=(8, 3), cursor="hand2")
            row.pack(fill="x", pady=2)
            marker = None
            icon_label = tk.Label(row, text=icon, bg="white", fg=C["muted"], font=("Segoe UI Symbol", 12), width=2, cursor="hand2")
            icon_label.pack(side="left", padx=(2, 8), pady=5)
            text_label = tk.Label(row, text=title, bg="white", fg=C["text2"], font=(FONT, 10), anchor="w", cursor="hand2")
            text_label.pack(side="left", fill="x", expand=True)
            entry = (page, row, icon_label, text_label, marker)

            def hover(_event, inside):
                if getattr(self, "_active_page", None) is page:
                    return
                paint_row(entry, "hover" if inside else "off")

            for widget in (row, icon_label, text_label):
                widget.bind("<Button-1>", lambda _event, p=page: (setattr(self, "_active_page", p), show_page(p)))
                widget.bind("<Enter>", lambda event: hover(event, True))
                widget.bind("<Leave>", lambda event: hover(event, False))
            pages.append(entry)
            route_by_title[title] = page

        def navigate(title):
            page = route_by_title.get(title)
            if page is not None:
                self._active_page = page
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
        self._navigate = navigate
        if pages:
            self._active_page = pages[0][0]
            show_page(pages[0][0])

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
        header = tk.Frame(self, bg=C["bg"])
        header.pack(fill="x", pady=(0, 18))
        text_block = tk.Frame(header, bg=C["bg"])
        text_block.pack(side="left", fill="x", expand=True)
        tk.Label(text_block, text=title, bg=C["bg"], fg=C["text"], font=(FONT, 19, "bold"), anchor="w").pack(fill="x")
        if subtitle:
            tk.Label(text_block, text=subtitle, bg=C["bg"], fg=C["muted"], font=(FONT, 10), anchor="w").pack(fill="x", pady=(2, 0))
        return header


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
        return make_card(parent, padx=padx, pady=pady)

    @staticmethod
    def _section_title(parent, text):
        return tk.Label(parent, text=text, bg="white", fg=C["text"], font=(FONT, 10, "bold"), anchor="w")

    def _make_layout(self):
        self.configure(style="Page.TFrame")
        self.grid_columnconfigure(0, minsize=220, weight=0)
        self.grid_columnconfigure(1, weight=1, minsize=520)
        self.grid_columnconfigure(2, minsize=238, weight=0)
        self.grid_rowconfigure(0, weight=1)

        self.form_panel = self._panel(self, padx=16, pady=17)
        self.form_panel.grid(row=0, column=0, sticky="nsew", padx=(14, 7), pady=14)
        self.center = tk.Frame(self, bg=C["bg"])
        self.center.grid(row=0, column=1, sticky="nsew", padx=7, pady=14)
        self.center.grid_columnconfigure(0, weight=1)
        self.center.grid_rowconfigure(2, weight=1)
        self.right = tk.Frame(self, bg=C["bg"], width=238)
        self.right.grid(row=0, column=2, sticky="nsew", padx=(7, 14), pady=14)
        self.right.grid_propagate(False)

        self._make_quick_form()
        self._make_center()
        self._make_right_rail()
        self.bind("<Configure>", self._apply_layout, add="+")

    def _make_quick_form(self):
        self._section_title(self.form_panel, "Đăng ký khách mới").pack(anchor="w")
        tk.Label(self.form_panel, text="Tạo yêu cầu tiếp đón nhanh", bg="white", fg=C["muted"], font=(FONT, 9)).pack(anchor="w", pady=(2, 10))
        self.quick_fields = {}
        if self.user["role"] not in ("admin", "receptionist"):
            tk.Label(self.form_panel, text="Tài khoản hiện tại không có quyền gửi đăng ký thay khách.", bg="white", fg=C["muted"], wraplength=185, justify="left", font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 12))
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

        self.quick_message = tk.Label(self.form_panel, text="", bg="white", fg=C["success"], justify="left", wraplength=190, font=("Segoe UI", 8))
        self.quick_message.pack(anchor="w", pady=(3, 2))
        if getattr(self, "host_error", None):
            self.quick_message.configure(text=self.host_error, fg=C["danger"])
        ttk.Button(self.form_panel, text="Tiếp nhận & gửi duyệt", command=self.submit_quick_registration, style="Primary.TButton").pack(fill="x", pady=(8, 7), ipady=3)
        ttk.Button(self.form_panel, text="▣  Mở quét QR", command=lambda: self.navigate("Check-in / Check-out")).pack(fill="x")
        if not self.host_map:
            tk.Label(self.form_panel, text="Chưa có nhân viên chủ trì hoạt động.", bg="white", fg=C["danger"], font=("Segoe UI", 8), wraplength=190, justify="left").pack(anchor="w", pady=(8, 0))

    @staticmethod
    def _host_label(host):
        department = host.get("department")
        return host["full_name"] + (f" · {department}" if department else "")

    @staticmethod
    def _field_label(parent, text):
        tk.Label(parent, text=text, bg="white", fg=C["text2"], font=(FONT, 9, "bold")).pack(anchor="w", pady=(8, 0))

    def _form_field(self, parent, label, key):
        self._field_label(parent, label)
        entry = ttk.Entry(parent)
        entry.pack(fill="x", pady=(4, 1))
        self.quick_fields[key] = entry

    def submit_quick_registration(self):
        if not self.host_map:
            self.quick_message.configure(text="Cần tạo nhân viên chủ trì trước khi đăng ký.", fg=C["danger"])
            return
        payload = {key: widget.get().strip() for key, widget in self.quick_fields.items()}
        payload["host_user_id"] = self.host_map.get(self.host_var.get())
        if not payload["host_user_id"]:
            self.quick_message.configure(text="Hãy chọn người đón tiếp.", fg=C["danger"])
            return
        try:
            result = self.api.post("/api/kiosk/visits", payload)
        except ApiError as exc:
            self.quick_message.configure(text=str(exc), fg=C["danger"])
            return
        self.quick_message.configure(text=result.get("message", "Đã gửi yêu cầu."), fg=C["success"])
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
        title_line = tk.Frame(self.center, bg=C["bg"])
        title_line.grid(row=0, column=0, sticky="ew", pady=(2, 14))
        title_text = tk.Frame(title_line, bg=C["bg"])
        title_text.pack(side="left")
        tk.Label(title_text, text="Tổng quan", bg=C["bg"], fg=C["text"], font=(FONT, 19, "bold")).pack(anchor="w")
        tk.Label(title_text, text=f"Xin chào, {self.user['full_name'].split()[-1]}", bg=C["bg"], fg=C["muted"], font=(FONT, 10)).pack(anchor="w")
        actions = tk.Frame(title_line, bg=C["bg"])
        actions.pack(side="right", anchor="s")
        self.focus_button = ttk.Button(actions, text="⛶", command=self.toggle_focus, style="Quiet.TButton", width=3)
        attach_tooltip(self.focus_button, "Chế độ tập trung: chỉ hiện bảng")
        self.focus_button.pack(side="left", padx=(0, 5))
        self.auto_button = ttk.Button(actions, text="⟳  Tự động: Tắt", command=self.toggle_auto_refresh, style="Quiet.TButton")
        attach_tooltip(self.auto_button, "Tự làm mới mỗi 60 giây")
        self.auto_button.pack(side="left", padx=(0, 5))
        ttk.Button(actions, text="⭳  CSV", command=self.export_filtered_csv, style="Quiet.TButton").pack(side="left", padx=(0, 5))
        if self.user["role"] in ("admin", "receptionist", "host"):
            ttk.Button(actions, text="＋  Tạo lịch", command=self.create_appointment, style="Primary.TButton").pack(side="left", padx=(0, 5))
        refresh_button = ttk.Button(actions, text="↻", command=self.refresh, style="Quiet.TButton", width=3)
        refresh_button.pack(side="left")
        attach_tooltip(refresh_button, "Làm mới (F5)")

        stats = tk.Frame(self.center, bg=C["bg"])
        stats.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        stat_items = (
            ("currently_inside", "Đang ở trong", "♙", "Khách trong tòa nhà", C["success"], C["success_soft"]),
            ("checkins_today", "Check-in", "→", "Lượt vào hôm nay", C["primary"], C["primary_soft"]),
            ("checkouts_today", "Check-out", "←", "Lượt ra hôm nay", "#8B5CF6", "#F3EDFF"),
            ("upcoming", "Sắp tới", "◷", "Lịch đã phê duyệt", C["warning"], C["warning_soft"]),
        )
        for index, (key, label, icon, hint, accent, accent_soft) in enumerate(stat_items):
            stats.grid_columnconfigure(index, weight=1, uniform="stat")
            card = make_card(stats, padx=14, pady=12)
            card.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 10, 0))
            top = tk.Frame(card, bg="white")
            top.pack(fill="x")
            tk.Label(top, text=label, bg="white", fg=C["muted"], font=(FONT, 9, "bold"), anchor="w").pack(side="left", fill="x", expand=True)
            tk.Label(top, text=icon, bg=accent_soft, fg=accent, font=("Segoe UI Symbol", 11, "bold"), width=2, pady=2).pack(side="right")
            value = tk.Label(card, text="—", bg="white", fg=C["text"], font=(FONT, 24, "bold"), anchor="w")
            value.pack(anchor="w", pady=(4, 0))
            hint_label = tk.Label(card, text=hint, bg="white", fg=C["subtle"], font=(FONT, 8))
            hint_label.pack(anchor="w")
            tk.Frame(card, bg=accent, height=3).pack(fill="x", pady=(10, 0))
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
        tk.Label(toolbar, text="Danh sách khách ra vào", bg="white", fg=C["text"], font=(FONT, 11, "bold")).grid(row=0, column=0, sticky="w")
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
            button = ttk.Button(filters, text=label, style="Seg.TButton", cursor="hand2", command=lambda value=key: self.set_filter(value))
            button.pack(side="left", padx=(0, 2))
            self.filter_buttons[key] = button
            self.filter_labels[key] = label

        filter_tools = tk.Frame(table_card, bg="white")
        filter_tools.grid(row=2, column=0, sticky="ew", pady=(0, 7))
        self.period_combo = ttk.Combobox(filter_tools, textvariable=self.period_var, values=("Tất cả thời gian", "Hôm nay", "7 ngày tới", "30 ngày tới"), state="readonly", width=14)
        self.period_combo.pack(side="left", padx=(0, 6))
        self.period_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        self.site_values = {"Tất cả cơ sở": None}
        for site in self.sites:
            self.site_values[site["name"]] = site["id"]
        self.site_combo = ttk.Combobox(filter_tools, textvariable=self.site_var, values=list(self.site_values), state="readonly", width=13)
        self.site_combo.pack(side="left", padx=(0, 6))
        self.site_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        self.source_values = {"Tất cả nguồn": None, "Lễ tân": "staff", "Kiosk": "kiosk"}
        self.source_combo = ttk.Combobox(filter_tools, textvariable=self.source_var, values=list(self.source_values), state="readonly", width=11)
        self.source_combo.pack(side="left")
        self.source_combo.bind("<<ComboboxSelected>>", self._filter_combo_changed)
        self.table_count = tk.Label(filter_tools, text="", bg="white", fg=C["subtle"], font=(FONT, 8))
        self.table_count.pack(side="right", padx=(7, 0))
        tk.Frame(table_card, bg=C["border"], height=1).grid(row=3, column=0, sticky="ew")

        self.action_row = tk.Frame(table_card, bg="white")
        self.action_row.grid(row=4, column=0, sticky="ew", pady=(7, 0))
        tk.Label(self.action_row, text="Lượt đã chọn", bg="white", fg=C["muted"], font=(FONT, 9)).pack(side="left")
        self.reject_button = None
        self.cancel_button = None
        if self.user["role"] in ("admin", "receptionist", "host"):
            self.reject_button = ttk.Button(self.action_row, text="Từ chối", command=lambda: self._run_visit_action("reject"), style="Danger.TButton", state="disabled")
            self.reject_button.pack(side="left", padx=(8, 3))
            self.cancel_button = ttk.Button(self.action_row, text="Hủy lịch", command=lambda: self._run_visit_action("cancel"), style="Danger.TButton", state="disabled")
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
            self.tree.heading(column, text=headings[column], anchor="w")
            self.tree.column(column, width=widths[column], minwidth=42, stretch=False, anchor="w")
        style_tree_tags(self.tree)
        self.tree._empty_label = tk.Label(table_body, text="", bg="white", fg=C["subtle"], font=(FONT, 10))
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
        self._section_title(camera_card, "Quét QR nhanh").pack(anchor="w", pady=(0, 9))
        self.camera_canvas = tk.Canvas(camera_card, width=190, height=108, bg=C["navy"], highlightthickness=0)
        self.camera_canvas.pack(fill="x")
        self.camera_canvas.bind("<Configure>", lambda _event: self.draw_camera_card())
        self.draw_camera_card()
        ttk.Button(camera_card, text="Mở màn hình quét QR", command=lambda: self.navigate("Check-in / Check-out"), style="Primary.TButton").pack(fill="x", pady=(9, 0))

        chart_card = self._panel(self.right, padx=13, pady=12)
        chart_card.pack(fill="x", pady=(0, 12))
        title_row = tk.Frame(chart_card, bg="white")
        title_row.pack(fill="x", pady=(0, 3))
        self._section_title(title_row, "Lượt khách theo giờ").pack(side="left")
        tk.Label(title_row, text="24 giờ", bg="white", fg=C["subtle"], font=("Segoe UI", 8)).pack(side="right")
        self.chart_canvas = tk.Canvas(chart_card, width=190, height=112, bg="white", highlightthickness=0)
        self.chart_canvas.pack(fill="x")
        self.chart_canvas.bind("<Configure>", lambda _event: self.draw_hourly_chart())
        legend = tk.Frame(chart_card, bg="white")
        legend.pack(anchor="center", pady=(3, 0))
        tk.Label(legend, text="● Hôm nay", bg="white", fg=C["text2"], font=("Segoe UI", 8)).pack(side="left", padx=(0, 11))
        tk.Label(legend, text="● Rời đi", bg="white", fg="#14B8A6", font=("Segoe UI", 8)).pack(side="left")

        alert_card = self._panel(self.right, padx=13, pady=12)
        alert_card.pack(fill="x")
        self._section_title(alert_card, "Cần theo dõi").pack(anchor="w", pady=(0, 7))
        self.alerts_frame = tk.Frame(alert_card, bg="white")
        self.alerts_frame.pack(fill="x")

        activity_card = self._panel(self.right, padx=13, pady=11)
        activity_card.pack(fill="x", pady=(12, 0))
        activity_head = tk.Frame(activity_card, bg="white")
        activity_head.pack(fill="x", pady=(0, 5))
        self._section_title(activity_head, "Hoạt động gần đây").pack(side="left")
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
        canvas.configure(bg=C["navy"])
        canvas.create_rectangle(0, height * 0.68, width, height, fill=C["navy2"], outline="")
        canvas.create_rectangle(width * 0.12, height * 0.39, width * 0.40, height * 0.68, fill="#718197", outline="")
        canvas.create_rectangle(width * 0.59, height * 0.34, width * 0.84, height * 0.68, fill="#40566F", outline="")
        canvas.create_rectangle(width * 0.65, height * 0.42, width * 0.78, height * 0.58, fill="#D9E3EF", outline="")
        canvas.create_text(width * 0.5, height * 0.24, text="CAMERA CHƯA MỞ", fill=C["border_strong"], font=("Segoe UI", 8, "bold"))
        cx, cy = width * 0.5, height * 0.55
        size = 25
        color = "#34D399"
        for x, y, sx, sy in ((cx-size,cy-size,1,1),(cx+size,cy-size,-1,1),(cx-size,cy+size,1,-1),(cx+size,cy+size,-1,-1)):
            canvas.create_line(x, y, x + sx * 12, y, fill=color, width=2)
            canvas.create_line(x, y, x, y + sy * 12, fill=color, width=2)
        canvas.create_oval(cx-5, cy-5, cx+5, cy+5, fill=color, outline="")
        canvas.create_text(width * 0.5, height - 9, text="Bấm nút bên dưới để bắt đầu quét", fill="white", font=("Segoe UI", 8))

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
            canvas.create_line(left, y, right, y, fill=C["border"])
            canvas.create_text(left - 5, y, text=str(int(ceiling * fraction)), fill=C["muted"], anchor="e", font=("Segoe UI", 8))
        slot = max(10, (right - left) / 8)
        bar_w = max(3, min(8, slot * 0.24))
        for index, (hour, check_in, check_out) in enumerate(bins):
            center = left + slot * (index + 0.5)
            for offset, value, color in ((-bar_w/2, check_in, C["primary"]), (bar_w/2, check_out, "#14B8A6")):
                bar_height = (value / ceiling) * plot_h
                canvas.create_rectangle(center + offset - bar_w/2, bottom - bar_height, center + offset + bar_w/2, bottom, fill=color, outline="")
            canvas.create_text(center, bottom + 12, text=f"{hour:02d}", fill=C["muted"], font=("Segoe UI", 8))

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
        alerts = [("!", f"{row['guest_name']} · Quá giờ {minutes} phút", C["danger"], C["danger_soft"]) for row, minutes in sorted(overdue, key=lambda item: item[1], reverse=True)[:2]]
        for row in pending[:2]:
            alerts.append(("○", f"{row['guest_name']} · Chờ duyệt", C["warning"], C["warning_soft"]))
        if not alerts:
            tk.Label(self.alerts_frame, text="✓  Không có cảnh báo cần xử lý", bg="white", fg=C["success"], font=("Segoe UI", 8), anchor="w", wraplength=210, justify="left").pack(fill="x", pady=3)
            return
        for icon, text, fg, bg in alerts[:2]:
            row_frame = tk.Frame(self.alerts_frame, bg="white")
            row_frame.pack(fill="x", pady=4)
            tk.Label(row_frame, text=icon, bg=bg, fg=fg, width=2, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 7))
            tk.Label(row_frame, text=text, bg="white", fg=C["text2"], font=("Segoe UI", 8), anchor="w", wraplength=180, justify="left").pack(side="left", fill="x", expand=True)
        ttk.Button(self.alerts_frame, text="Xem lịch hẹn", command=lambda: self.navigate("Lịch hẹn"), style="Quiet.TButton").pack(anchor="e", pady=(5, 0))

    def _render_activity(self, history):
        for child in self.activity_frame.winfo_children():
            child.destroy()
        if not history:
            tk.Label(self.activity_frame, text="Chưa có sự kiện ra vào.", bg="white", fg=C["subtle"], font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=3)
            return
        for event in history[:2]:
            check_in = event.get("event_type") == "check_in"
            title = "Đã check-in" if check_in else "Đã check-out"
            color = C["success"] if check_in else C["primary"]
            time_label = format_local_datetime(event.get("event_at", ""))[-5:]
            line = tk.Frame(self.activity_frame, bg="white")
            line.pack(fill="x", pady=3)
            tk.Label(line, text="●", bg="white", fg=color, font=("Segoe UI", 8)).pack(side="left", padx=(0, 6))
            text = tk.Frame(line, bg="white")
            text.pack(side="left", fill="x", expand=True)
            tk.Label(text, text=f"{title} · {event.get('guest_name', 'Khách')}", bg="white", fg=C["text2"], font=("Segoe UI", 8, "bold"), anchor="w", wraplength=155).pack(fill="x")
            tk.Label(text, text=f"{event.get('host_name', '')} · {time_label}", bg="white", fg=C["subtle"], font=("Segoe UI", 8), anchor="w").pack(fill="x")

    def _filter_combo_changed(self, _event=None):
        self.period_filter = self.period_var.get()
        self.site_filter = self.site_var.get()
        self.source_filter = self.source_var.get()
        self.refresh_table()

    def toggle_focus(self):
        self.focus_mode = not self.focus_mode
        self._apply_layout()

    def _apply_layout(self, _event=None):
        """Show side columns only when there is room; focus mode hides both."""
        width = self.winfo_width()
        show_right = not self.focus_mode and width >= 1180
        show_form = not self.focus_mode and width >= 900
        if show_right == getattr(self, "_right_shown", None) and show_form == getattr(self, "_form_shown", None):
            return
        self._right_shown, self._form_shown = show_right, show_form
        if show_form:
            self.form_panel.grid()
        else:
            self.form_panel.grid_remove()
        if show_right:
            self.right.grid()
        else:
            self.right.grid_remove()
        self.grid_columnconfigure(0, minsize=220 if show_form else 0)
        self.grid_columnconfigure(2, minsize=238 if show_right else 0)
        self.center.grid_configure(padx=(7 if show_form else 16, 7 if show_right else 16))

    def toggle_auto_refresh(self):
        self.auto_refresh_enabled = not self.auto_refresh_enabled
        if self.auto_refresh_enabled:
            self.auto_button.configure(text="⟳  Tự động: Bật")
            self.auto_refresh_id = self.after(60_000, self._auto_refresh_tick)
        else:
            self.auto_button.configure(text="⟳  Tự động: Tắt")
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
            status = row.get("status") if row else None
            if status in ("approved", "checked_in"):
                self.approve_button.configure(text="Mở lại QR", state="normal", command=lambda: self._run_visit_action("reopen_qr"))
            else:
                self.approve_button.configure(text="Duyệt & QR", state="normal" if status == "pending" else "disabled",
                                              command=lambda: self._run_visit_action("approve"))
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
                row.get("purpose", "—"), row.get("site_name", "—"), status_text(row.get("status"), status == "overdue"),
            ), tags=(status if status in ("pending", "approved", "checked_in", "expired", "overdue") else "neutral",))
        self.table_count.configure(text=f"{len(filtered)} kết quả")
        show_empty(self.tree, not filtered, "Không có lượt khách phù hợp bộ lọc")
        for key, button in self.filter_buttons.items():
            active = key == self.active_filter
            set_button_style(button, "SegOn.TButton" if active else "Seg.TButton")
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
            if row.get("status") in ("approved", "checked_in") and self.user["role"] in ("admin", "receptionist", "host"):
                menu.add_separator()
                menu.add_command(label="Mở lại mã QR", command=lambda: self._run_visit_action("reopen_qr"))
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
                status_label.configure(fg="#EF4444")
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
            status_label.configure(fg="#10B981")
        if notice is not None and notice.winfo_exists():
            notice.configure(text=f"🔔  {self.last_data.get('pending', 0)}")


def set_button_style(button, name: str):
    """Change a ttk button's style while keeping the corner-colour prefix added on map."""
    current = str(button.cget("style"))
    prefix = current.split(".", 1)[0] + "." if current.startswith("bg") else ""
    if prefix and prefix + name not in _BG_STYLES:
        ttk.Style(button).configure(prefix + name, background=ttk.Style(button).lookup(current, "background"))
        _BG_STYLES.add(prefix + name)
    if current != prefix + name:
        button.configure(style=prefix + name)


def make_card(parent, padx=0, pady=0, style="Card.TFrame"):
    """Rounded white card with a soft shadow; the padding keeps children clear of the corners."""
    inset = 7 if style == "Card.TFrame" else 1
    return ttk.Frame(parent, style=style, padding=(inset + max(padx, 6), inset + max(pady, 6)))


def make_search_field(parent, variable: tk.StringVar, placeholder: str, width=36):
    """Search box with icon, placeholder text and a clear button."""
    box = ttk.Frame(parent, style="Field.TFrame", padding=(6, 2))
    tk.Label(box, text="⌕", bg="white", fg=C["muted"], font=("Segoe UI Symbol", 12)).pack(side="left", padx=(6, 2))
    entry = tk.Entry(box, textvariable=variable, relief="flat", bd=0, bg="white", fg=C["text"], insertbackground=C["text"], font=(FONT, 10), width=width)
    entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(4, 2))
    hint = tk.Label(box, text=placeholder, bg="white", fg=C["subtle"], font=(FONT, 9))
    clear = tk.Button(box, text="×", command=lambda: variable.set(""), relief="flat", borderwidth=0, bg="white", fg=C["subtle"],
                      activebackground="white", font=(FONT, 11), cursor="hand2", padx=8)

    def sync(*_args):
        if variable.get():
            hint.place_forget()
            clear.pack(side="right")
        else:
            hint.place(in_=entry, x=1, rely=0.5, anchor="w")
            clear.pack_forget()

    hint.bind("<Button-1>", lambda _event: entry.focus_set())
    entry.bind("<FocusIn>", lambda _event: box.configure(style="FieldFocus.TFrame"), add="+")
    entry.bind("<FocusOut>", lambda _event: box.configure(style="Field.TFrame"), add="+")
    entry.bind("<Escape>", lambda _event: variable.set(""), add="+")
    variable.trace_add("write", sync)
    box.after_idle(sync)
    return box, entry


def make_list_page(tab, title, subtitle, placeholder):
    """Shared layout for list pages: heading with actions, toolbar, then a card holding filters and the table."""
    header = tab.heading(title, subtitle)
    header_actions = tk.Frame(header, bg=C["bg"])
    header_actions.pack(side="right", anchor="s")
    toolbar = tk.Frame(tab, bg=C["bg"])
    toolbar.pack(fill="x", pady=(0, 12))
    card = make_card(tab)
    card.pack(fill="both", expand=True)
    filters = tk.Frame(card, bg="white", padx=16, pady=12)
    filters.pack(fill="x")
    search, _entry = make_search_field(filters, tab.search_var, placeholder)
    search.pack(side="left")
    count = tk.Label(filters, text="", bg=C["soft"], fg=C["muted"], font=(FONT, 8, "bold"), padx=9, pady=3)
    count.pack(side="right")
    tk.Frame(card, bg=C["border"], height=1).pack(fill="x")
    body = tk.Frame(card, bg="white")
    body.pack(fill="both", expand=True)
    return header_actions, toolbar, filters, count, body


ROW_TINTS = {
    "pending": "#FFF9EE", "approved": "#F7F6FF", "checked_in": "#EFFAF5",
    "expired": "#FEF4F4", "overdue": "#FEF4F4", "even": "white", "odd": "#FAFAFD", "neutral": "white",
}


def style_tree_tags(tree: ttk.Treeview):
    for tag, color in ROW_TINTS.items():
        tree.tag_configure(tag, background=color)
    tree.tag_configure("overdue", foreground=C["danger"])
    tree.tag_configure("expired", foreground=C["danger"])


def status_text(status: str | None, overdue: bool = False) -> str:
    if overdue:
        return "●  Quá giờ"
    return "●  " + STATUS_LABELS.get(status, status or "—")


def make_tree(parent, columns, headings, widths=None):
    container = tk.Frame(parent, bg="white", padx=1, pady=1)
    container.pack(fill="both", expand=True)
    tree = ttk.Treeview(container, columns=columns, show="headings", selectmode="browse")
    vs = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    hs = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
    style_tree_tags(tree)
    for index, (column, label) in enumerate(zip(columns, headings)):
        tree.heading(column, text=label, anchor="w")
        tree.column(column, width=(widths[index] if widths else 120), minwidth=65, stretch=True, anchor="w")
    tree.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)
    tree._empty_label = tk.Label(container, text="Không có dữ liệu phù hợp", bg="white", fg=C["subtle"], font=(FONT, 10))
    return tree


def show_empty(tree: ttk.Treeview, empty: bool, text: str = "Không có dữ liệu phù hợp"):
    label = getattr(tree, "_empty_label", None)
    if label is None:
        return
    if empty:
        label.configure(text=f"∅\n{text}")
        label.place(in_=tree, relx=0.5, rely=0.45, anchor="center")
        label.lift()
    else:
        label.place_forget()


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

    summary = tk.Frame(card, bg=C["surface_alt"], padx=13, pady=11)
    summary.grid(row=0, column=0, sticky="ew", pady=(0, 12))
    tk.Label(summary, text=f"{len(rows):,}", bg=C["surface_alt"], fg=C["navy"], font=("Segoe UI", 18, "bold")).pack(side="left")
    tk.Label(summary, text="dòng sẽ xuất", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 9)).pack(side="left", padx=(7, 18))
    tk.Frame(summary, bg=C["border"], width=1, height=28).pack(side="left", padx=(0, 14))
    tk.Label(summary, text=f"{len(headers)}", bg=C["surface_alt"], fg=C["navy"], font=("Segoe UI", 18, "bold")).pack(side="left")
    tk.Label(summary, text="cột dữ liệu", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 9)).pack(side="left", padx=(7, 0))

    path_line = tk.Frame(card, bg="white")
    path_line.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    path_line.grid_columnconfigure(0, weight=1)
    path_var = tk.StringVar(value="")
    path_entry = ttk.Entry(path_line, textvariable=path_var, state="readonly")
    path_entry.grid(row=0, column=0, sticky="ew")
    status = tk.Label(card, text="", bg="white", fg=C["danger"], font=("Segoe UI", 8), anchor="w", justify="left", wraplength=780)
    export_button = ttk.Button(path_line, text="Chọn nơi lưu…", style="Quiet.TButton")
    export_button.grid(row=0, column=1, padx=(8, 0))

    options = tk.Frame(card, bg="white")
    options.grid(row=2, column=0, sticky="ew", pady=(0, 10))
    tk.Label(options, text="Mã hóa", bg="white", fg=C["muted"], font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
    encoding_var = tk.StringVar(value="Excel · UTF-8 BOM")
    ttk.Combobox(options, textvariable=encoding_var, values=("Excel · UTF-8 BOM", "UTF-8"), state="readonly", width=20).pack(side="left", padx=(0, 18))
    tk.Label(options, text="Dấu phân tách", bg="white", fg=C["muted"], font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
    delimiter_var = tk.StringVar(value="Dấu phẩy (,)")
    ttk.Combobox(options, textvariable=delimiter_var, values=("Dấu phẩy (,)", "Dấu chấm phẩy (;)"), state="readonly", width=20).pack(side="left")

    preview_title = tk.Frame(card, bg="white")
    preview_title.grid(row=3, column=0, sticky="new")
    tk.Label(preview_title, text="XEM TRƯỚC DỮ LIỆU", bg="white", fg=C["text2"], font=("Segoe UI", 8, "bold")).pack(side="left")
    tk.Label(preview_title, text="Tối đa 8 dòng", bg="white", fg=C["subtle"], font=("Segoe UI", 8)).pack(side="right")
    preview = tk.Frame(card, bg="white")
    preview.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
    preview.grid_rowconfigure(0, weight=1)
    preview.grid_columnconfigure(0, weight=1)
    preview_tree = ttk.Treeview(preview, columns=tuple(f"c{index}" for index in range(len(headers))), show="headings", height=8)
    for index, header in enumerate(headers):
        column = f"c{index}"
        preview_tree.heading(column, text=str(header), anchor="w")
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

    note = tk.Label(card, text="Chỉ các dòng đang hiển thị sau khi lọc được đưa vào tệp. Công thức CSV nguy hiểm được chuyển thành văn bản.", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), anchor="w", padx=10, pady=8, wraplength=820, justify="left")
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
            status.configure(text=f"Không thể lưu tệp: {exc}", fg=C["danger"])
            return
        status.configure(text=f"Đã xuất {len(rows):,} dòng vào {path}", fg=C["success"])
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
        header_actions, toolbar, filters, self.result_count, body = make_list_page(
            self, "Lịch hẹn", "Tạo, duyệt và tra cứu các yêu cầu đến thăm.", "Tìm khách, điện thoại, người chủ trì…")
        if user["role"] in ("admin", "receptionist", "host"):
            ttk.Button(header_actions, text="＋  Tạo lịch hẹn", command=self.create_visit, style="Primary.TButton").pack(side="right")
            tk.Label(toolbar, text="Lịch đã chọn", bg=C["bg"], fg=C["muted"], font=(FONT, 9)).pack(side="left", padx=(0, 10))
            ttk.Button(toolbar, text="✓  Duyệt & tạo QR", command=self.approve, style="Primary.TButton").pack(side="left")
            ttk.Button(toolbar, text="▣  Mở lại QR", command=self.reopen_qr).pack(side="left", padx=(6, 0))
            ttk.Button(toolbar, text="✎  Sửa lịch", command=self.edit_visit).pack(side="left", padx=(6, 0))
            ttk.Button(toolbar, text="Từ chối", command=self.reject, style="Danger.TButton").pack(side="left", padx=(6, 0))
            ttk.Button(toolbar, text="Hủy lịch", command=self.cancel, style="Danger.TButton").pack(side="left", padx=(6, 0))
        ttk.Button(header_actions, text="⭳  Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        ttk.Button(header_actions, text="↻  Làm mới", command=self.refresh, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        status_labels = ["Tất cả trạng thái", *STATUS_LABELS.values()]
        status_combo = ttk.Combobox(filters, textvariable=self.status_var, values=status_labels, state="readonly", width=18)
        status_combo.pack(side="left", padx=(10, 0))
        status_combo.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(body, ("guest", "phone", "host", "time", "status", "purpose", "location", "source"),
                              ("Khách", "Điện thoại", "Nhân viên chủ trì", "Bắt đầu", "Trạng thái", "Mục đích", "Quy mô / khu vực", "Nguồn"),
                              (170, 115, 160, 140, 130, 160, 200, 80))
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
            source = {"staff": "Lễ tân", "kiosk": "Kiosk"}.get(row["source"], row["source"])
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["guest_name"], row["guest_phone"], row["host_name"],
                format_local_datetime(row["scheduled_start"]), status_text(row["status"]), row["purpose"], scale_location, source), tags=(tag,))
        self.result_count.configure(text=f"{len(rows)} kết quả")
        show_empty(self.tree, not rows, "Không có lịch hẹn phù hợp")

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
        guest_hint = tk.Label(frame, text="", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), anchor="w", padx=10, pady=7)
        guest_hint.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        message = tk.Label(frame, text="", bg="white", fg=C["danger"], font=("Segoe UI", 9), anchor="w", justify="left", wraplength=680)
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

    def reopen_qr(self):
        visit_id = selected_id(self.tree)
        if visit_id is None:
            messagebox.showinfo("VisitFlow", "Chọn một lịch hẹn đã duyệt trước.")
            return
        row = next((item for item in self.rows if item.get("id") == visit_id), {})
        if row and row.get("status") not in ("approved", "checked_in"):
            messagebox.showinfo("VisitFlow", "Chỉ mở lại được mã QR của lịch đã duyệt hoặc khách đang ở trong tòa nhà.")
            return
        if not messagebox.askyesno(
            "Mở lại mã QR",
            "Hệ thống sẽ cấp mã QR mới cho lượt này.\nMã cũ (nếu khách đang giữ) sẽ không còn dùng được.\n\nTiếp tục?",
            parent=self.winfo_toplevel(),
        ):
            return
        try:
            result = self.api.post(f"/api/visits/{visit_id}/reissue-qr", {})
        except ApiError as exc:
            show_api_error(exc)
            return
        self.show_qr(result)
        self.refresh()

    def show_qr(self, result):
        visit = result["visit"]
        reissued = bool(result.get("reissued"))
        subtitle = ("Đã cấp lại mã mới · mã cũ không còn dùng được." if reissued
                    else "Lượt đã được phê duyệt · xuất trình mã khi đến cổng.")
        win, frame = open_form_dialog(self, "Mã QR khách", subtitle, (640, 720))
        frame.grid_columnconfigure(0, weight=1)
        valid_until = "Theo thời hạn lịch hẹn"
        try:
            valid_until = (datetime.fromisoformat(visit["scheduled_end"]) + timedelta(hours=2)).astimezone().strftime("%d/%m/%Y · %H:%M")
        except (KeyError, TypeError, ValueError):
            pass
        badge = tk.Label(frame, text="●  MÃ ĐANG CÓ HIỆU LỰC", bg=C["success_soft"], fg=C["success"], font=("Segoe UI", 8, "bold"), padx=10, pady=6)
        badge.grid(row=0, column=0, sticky="w", pady=(0, 8))
        tk.Label(frame, text=visit.get("guest_name", "Khách"), bg="white", fg=C["text"], font=("Segoe UI", 17, "bold")).grid(row=1, column=0, sticky="w")
        schedule = f"{format_local_datetime(visit.get('scheduled_start', ''))}  →  {format_local_datetime(visit.get('scheduled_end', ''))}"
        tk.Label(frame, text=f"{visit.get('host_name', 'Người chủ trì')}  ·  {schedule}", bg="white", fg=C["muted"], font=("Segoe UI", 8), anchor="w", wraplength=520).grid(row=2, column=0, sticky="w", pady=(3, 8))
        info = tk.Frame(frame, bg=C["surface_alt"], padx=10, pady=8)
        info.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        tk.Label(info, text=f"Hiệu lực đến  {valid_until}", bg=C["surface_alt"], fg=C["primary_hover"], font=("Segoe UI", 8, "bold")).pack(side="left")
        area_text = visit.get("access_area") or visit.get("site_name") or "Không có khu vực"
        tk.Label(info, text=f"{visit.get('visitor_count', 1)} khách  ·  {area_text}", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), wraplength=260).pack(side="right")
        raw = base64.b64decode(result["qr_image_data_uri"].split(",", 1)[1])
        image = Image.open(io.BytesIO(raw)).resize((232, 232), Image.Resampling.NEAREST)
        photo = ImageTk.PhotoImage(image)
        qr_card = make_card(frame, padx=6, pady=6, style="Flat.TFrame")
        qr_card.grid(row=4, column=0, sticky="n", pady=(0, 10))
        image_label = tk.Label(qr_card, image=photo, bg="white", borderwidth=0)
        image_label.image = photo
        image_label.pack()
        token = result["qr_token"]
        tk.Label(frame, text="MÃ DỰ PHÒNG", bg="white", fg=C["muted"], font=("Segoe UI", 8, "bold")).grid(row=5, column=0, sticky="w", pady=(0, 4))
        token_line = tk.Frame(frame, bg="white")
        token_line.grid(row=6, column=0, sticky="ew")
        token_line.grid_columnconfigure(0, weight=1)
        token_entry = ttk.Entry(token_line, font=("Consolas", 8))
        token_entry.grid(row=0, column=0, sticky="ew")
        token_entry.insert(0, token)
        token_entry.configure(state="readonly")
        status = tk.Label(frame, text="Giữ mã này riêng và chỉ chia sẻ với khách đã được duyệt.", bg="white", fg=C["subtle"], font=("Segoe UI", 8), anchor="w", wraplength=520)
        status.grid(row=7, column=0, sticky="ew", pady=(7, 0))

        def save():
            path = filedialog.asksaveasfilename(parent=win, defaultextension=".png", filetypes=[("PNG image", "*.png")], initialfile=f"VisitFlow_QR_{visit['id']}.png")
            if path:
                try:
                    with open(path, "wb") as file:
                        file.write(raw)
                except OSError as exc:
                    status.configure(text=f"Không thể lưu ảnh QR: {exc}", fg=C["danger"])
                    return
                status.configure(text=f"Đã lưu ảnh QR: {path}", fg=C["success"])

        def copy_token():
            win.clipboard_clear()
            win.clipboard_append(token)
            status.configure(text="Đã sao chép mã dự phòng.", fg=C["success"])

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
        header_actions, toolbar, filters, self.result_count, body = make_list_page(
            self, "Khách", "Quản lý hồ sơ khách và thông tin liên hệ.", "Tìm tên, điện thoại, email, đơn vị…")
        ttk.Button(header_actions, text="＋  Thêm khách", command=self.create_guest, style="Primary.TButton").pack(side="right")
        ttk.Button(header_actions, text="⭳  Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        ttk.Button(header_actions, text="↻  Làm mới", command=self.refresh, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        tk.Label(toolbar, text="Khách đã chọn", bg=C["bg"], fg=C["muted"], font=(FONT, 9)).pack(side="left", padx=(0, 10))
        ttk.Button(toolbar, text="✎  Sửa khách", command=self.edit_guest).pack(side="left")
        if role in ("admin", "receptionist"):
            ttk.Button(toolbar, text="Xóa khách", command=self.delete_guest, style="Danger.TButton").pack(side="left", padx=(6, 0))
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(body, ("name", "phone", "document", "email", "organization", "updated"),
                              ("Họ tên", "Điện thoại", "Giấy tờ", "Email", "Đơn vị", "Cập nhật"), (190, 130, 125, 190, 170, 150))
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
        show_empty(self.tree, not self.visible_rows, "Chưa có hồ sơ khách phù hợp")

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
            bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), anchor="w", padx=11, pady=9
        )
        note.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        message = tk.Label(frame, text="", bg="white", fg=C["danger"], font=("Segoe UI", 9), anchor="w", justify="left", wraplength=650)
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

        mode_bar = ttk.Frame(self, style="Pill.TFrame", padding=(7, 6))
        mode_bar.grid(row=0, column=0, sticky="w", pady=(0, 14))
        self.manual_mode_button = ttk.Button(mode_bar, text="▦  QR thủ công / đầu đọc", command=lambda: self.show_mode("manual"), style="Mode.Seg.TButton", cursor="hand2")
        self.manual_mode_button.pack(side="left", padx=(0, 3))
        self.camera_mode_button = ttk.Button(mode_bar, text="◉  Camera trực tiếp", command=lambda: self.show_mode("camera"), style="Mode.Seg.TButton", cursor="hand2")
        self.camera_mode_button.pack(side="left")

        self.page_host = tk.Frame(self, bg=C["bg"])
        self.page_host.grid(row=1, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)
        self.manual_page = tk.Frame(self.page_host, bg=C["bg"])
        self.camera_page = tk.Frame(self.page_host, bg=C["bg"])
        self.manual_page.grid(row=0, column=0, sticky="nsew")
        self.camera_page.grid(row=0, column=0, sticky="nsew")
        self.bind("<Destroy>", self._on_destroy, add="+")
        self.bind("<Unmap>", self._on_unmap, add="+")
        self._make_manual_page()
        self._make_camera_page()
        self.result_card = tk.Frame(self, bg=C["primary_soft"], padx=16, pady=11)
        self.result_card.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.result_mark = tk.Label(self.result_card, text="●", bg=C["primary_soft"], fg=C["primary_hover"], font=("Segoe UI", 9, "bold"))
        self.result_mark.pack(side="left", padx=(0, 9))
        self.result = tk.Label(self.result_card, text="Sẵn sàng ghi nhận lượt khách.", bg=C["primary_soft"], fg=C["primary_hover"], font=("Segoe UI", 9, "bold"), anchor="w", justify="left", wraplength=1000)
        self.result.pack(side="left", fill="x", expand=True)
        self.show_mode("manual")

    def _make_manual_page(self):
        card = make_card(self.manual_page, padx=20, pady=18)
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(0, minsize=250)
        card.grid_columnconfigure(1, weight=1)
        card.grid_rowconfigure(0, weight=1)

        controls = make_card(card, padx=15, pady=15, style="Soft.TFrame")
        controls.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        qr_mark = tk.Canvas(controls, width=72, height=72, bg=C["primary_soft"], highlightthickness=0)
        qr_mark.pack(anchor="w", pady=(0, 16))
        for x, y in ((10, 10), (42, 10), (10, 42)):
            qr_mark.create_rectangle(x, y, x + 20, y + 20, outline=C["primary"], width=3)
            qr_mark.create_rectangle(x + 6, y + 6, x + 14, y + 14, fill=C["primary"], outline="")
        qr_mark.create_rectangle(42, 42, 62, 62, fill=C["primary"], outline="")
        tk.Label(controls, text="GHI NHẬN LƯỢT KHÁCH", bg=C["surface_alt"], fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 10))
        ttk.Button(controls, text="✓  Xác nhận check-in", command=lambda: self.submit("check-in"), style="Primary.TButton").pack(fill="x", pady=(0, 8))
        ttk.Button(controls, text="↩  Xác nhận check-out", command=lambda: self.submit("check-out"), style="Quiet.TButton").pack(fill="x")
        tk.Frame(controls, bg=C["border"], height=1).pack(fill="x", pady=14)
        tk.Label(controls, text="Mã QR chứa chuỗi ngẫu nhiên và chỉ dùng cho lượt khách hợp lệ.", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), anchor="w", justify="left", wraplength=210).pack(fill="x", anchor="w")

        form = tk.Frame(card, bg="white")
        form.grid(row=0, column=1, sticky="nsew", padx=(8, 4), pady=6)
        tk.Label(form, text="ĐỌC MÃ QR", bg="white", fg=C["primary"], font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(form, text="Nhập mã hoặc dùng đầu đọc", bg="white", fg=C["text"], font=("Segoe UI", 20, "bold")).pack(anchor="w", pady=(4, 3))
        tk.Label(form, text="Đầu đọc QR USB hoạt động như bàn phím. Bạn cũng có thể dán mã vào ô bên dưới.", bg="white", fg=C["muted"], font=("Segoe UI", 9), wraplength=800, justify="left").pack(anchor="w", pady=(0, 22))
        tk.Label(form, text="MÃ QR CỦA KHÁCH", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 7))
        token_line = tk.Frame(form, bg="white")
        token_line.pack(fill="x")
        self.token = ttk.Entry(token_line, font=("Consolas", 14))
        self.token.pack(side="left", fill="x", expand=True, ipady=10)
        ttk.Button(token_line, text="Dán mã", command=self.paste_token, style="Quiet.TButton").pack(side="left", padx=(9, 0), ipady=4)
        ttk.Button(token_line, text="Xóa", command=lambda: self.token.delete(0, "end"), style="Quiet.TButton").pack(side="left", padx=(6, 0), ipady=4)
        tk.Label(form, text="Sau khi nhập mã, chọn check-in hoặc check-out ở bảng thao tác bên trái.", bg="white", fg=C["subtle"], font=("Segoe UI", 8), anchor="w", justify="left", wraplength=800).pack(anchor="w", pady=(9, 18))
        tk.Frame(form, bg=C["border"], height=1).pack(fill="x", pady=(0, 14))
        tk.Label(form, text="BẢO MẬT", bg="white", fg=C["success"], font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(form, text="VisitFlow không hiển thị hay lưu toàn bộ số giấy tờ trong mã QR. Chỉ trạng thái lượt ra vào được ghi vào lịch sử.", bg="white", fg=C["muted"], font=("Segoe UI", 8), anchor="w", justify="left", wraplength=800).pack(anchor="w", pady=(4, 0))
        self.token.bind("<Return>", lambda _event: self.submit("check-in"))

    def _make_camera_page(self):
        card = make_card(self.camera_page, padx=20, pady=18)
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(0, minsize=250)
        card.grid_columnconfigure(1, weight=1)
        card.grid_rowconfigure(1, weight=1)
        top = tk.Frame(card, bg="white")
        top.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        text_block = tk.Frame(top, bg="white")
        text_block.pack(side="left", fill="x", expand=True)
        tk.Label(text_block, text="QUÉT TỰ ĐỘNG", bg="white", fg=C["primary"], font=("Segoe UI", 8, "bold")).pack(anchor="w")
        tk.Label(text_block, text="Mở camera", bg="white", fg=C["text"], font=("Segoe UI", 20, "bold")).pack(anchor="w", pady=(3, 0))
        self.camera_status = tk.Label(top, text="●  CHƯA BẬT", bg=C["bg"], fg=C["muted"], font=("Segoe UI", 8, "bold"), padx=10, pady=6)
        self.camera_status.pack(side="right", anchor="n")
        controls = make_card(card, padx=15, pady=15, style="Soft.TFrame")
        controls.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
        tk.Label(controls, text="THAO TÁC", bg=C["surface_alt"], fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 10))
        self.camera_checkin_button = ttk.Button(controls, text="📷  Mở camera · check-in", command=lambda: self.scan("check-in"), style="Primary.TButton")
        self.camera_checkin_button.pack(fill="x", pady=(0, 8))
        self.camera_checkout_button = ttk.Button(controls, text="📷  Mở camera · check-out", command=lambda: self.scan("check-out"), style="Quiet.TButton")
        self.camera_checkout_button.pack(fill="x", pady=(0, 8))
        self.camera_stop_button = ttk.Button(controls, text="■  Dừng quét", command=self.stop_camera, style="Quiet.TButton", state="disabled")
        self.camera_stop_button.pack(fill="x")
        tk.Frame(controls, bg=C["border"], height=1).pack(fill="x", pady=14)
        tk.Label(controls, text="Camera chỉ bật sau khi chọn thao tác. Đưa QR vào giữa khung hình; quét sẽ tự dừng sau khi nhận mã.", bg=C["surface_alt"], fg=C["muted"], font=("Segoe UI", 8), anchor="w", justify="left", wraplength=210).pack(fill="x", anchor="w")
        self.camera_canvas = tk.Canvas(card, height=360, bg=C["navy"], highlightthickness=0)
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
        color = "#34D399"
        for x, y, sx, sy in ((cx-size, cy-size, 1, 1), (cx+size, cy-size, -1, 1), (cx-size, cy+size, 1, -1), (cx+size, cy+size, -1, -1)):
            canvas.create_line(x, y, x + sx * 24, y, fill=color, width=3)
            canvas.create_line(x, y, x, y + sy * 24, fill=color, width=3)
        canvas.create_text(cx, 34, text="CAMERA QR", fill=C["border_strong"], font=("Segoe UI", 9, "bold"))
        canvas.create_text(cx, height - 28, text="Chọn check-in hoặc check-out để bắt đầu quét", fill=C["border_strong"], font=("Segoe UI", 8))
        canvas.create_oval(cx-5, cy-5, cx+5, cy+5, fill=color, outline="")

    def _update_camera_controls(self):
        if self.camera_running:
            action_label = "CHECK-IN" if self.camera_action == "check-in" else "CHECK-OUT"
            self.camera_status.configure(text=f"●  ĐANG QUÉT · {action_label}", bg=C["success_soft"], fg=C["success"])
            self.camera_checkin_button.configure(state="disabled")
            self.camera_checkout_button.configure(state="disabled")
            self.camera_stop_button.configure(state="normal")
        else:
            self.camera_status.configure(text="●  CHƯA BẬT", bg=C["bg"], fg=C["muted"])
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
        for button, key in ((self.manual_mode_button, "manual"), (self.camera_mode_button, "camera")):
            active = mode == key
            set_button_style(button, "Mode.SegOn.TButton" if active else "Mode.Seg.TButton")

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
            color = "#34D399"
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
            "info": (C["primary_soft"], C["primary_hover"]),
            "success": (C["success_soft"], C["success"]),
            "error": (C["danger_soft"], C["danger"]),
        }
        background, foreground = colors.get(kind, colors["info"])
        mark = {"success": "✓", "error": "✕"}.get(kind, "●")
        self.result_card.configure(bg=background)
        self.result_mark.configure(text=mark, bg=background, fg=foreground)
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
        if len(token) < 20:
            message = "Mã QR không hợp lệ. Hãy quét lại hoặc kiểm tra mã vừa nhập."
            self._set_result(message, "error")
            title = "Check-in không thành công" if action == "check-in" else "Check-out không thành công"
            messagebox.showerror(title, message, parent=self.winfo_toplevel())
            return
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
        self._refresh_other_pages()
        title = "Check-in thành công" if action == "check-in" else "Check-out thành công"
        messagebox.showinfo(title, message, parent=self.winfo_toplevel())
        if self.token.get():
            self.token.delete(0, "end")
            if self.active_mode == "manual":
                self.token.focus_set()


    def _refresh_other_pages(self):
        """Keep the dashboard, appointments and history in step after a check-in or check-out."""
        routes = getattr(self.winfo_toplevel(), "_visitflow_routes", {})
        for title in ("Tổng quan", "Lịch hẹn", "Lịch sử ra vào"):
            page = routes.get(title)
            if page is not None and page.winfo_exists() and hasattr(page, "refresh"):
                try:
                    page.refresh(silent=True) if title == "Tổng quan" else page.refresh()
                except ApiError:
                    pass


class KioskRegistrationTab(BaseTab):
    def __init__(self, parent, api):
        super().__init__(parent, api)
        self.heading("Đăng ký tại kiosk", "Khách gửi yêu cầu đến thăm; nhân viên chủ trì cần phê duyệt.")
        self.form_frame = make_card(self, padx=24, pady=22)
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
            tk.Label(field, text=label, bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
            entry = ttk.Entry(field)
            entry.pack(fill="x")
            self.fields[key] = entry
        purpose_field = tk.Frame(self.form_frame, bg="white")
        purpose_field.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        tk.Label(purpose_field, text="Mục đích đến thăm", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        purpose_entry = ttk.Entry(purpose_field)
        purpose_entry.pack(fill="x")
        self.fields["purpose"] = purpose_entry
        area_field = tk.Frame(self.form_frame, bg="white")
        area_field.grid(row=3, column=0, sticky="ew", padx=(0, 10), pady=(8, 4))
        tk.Label(area_field, text="Tầng / khu vực", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        area_entry = ttk.Entry(area_field)
        area_entry.pack(fill="x")
        self.fields["access_area"] = area_entry
        count_field = tk.Frame(self.form_frame, bg="white")
        count_field.grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=(8, 4))
        tk.Label(count_field, text="Tổng số khách", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.visitor_count_var = tk.StringVar(value="1")
        count_entry = ttk.Spinbox(count_field, from_=1, to=1000, textvariable=self.visitor_count_var)
        count_entry.pack(fill="x")
        self.fields["visitor_count"] = count_entry
        host_field = tk.Frame(self.form_frame, bg="white")
        host_field.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        tk.Label(host_field, text="Nhân viên cần gặp", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))
        self.host_var = tk.StringVar(value=next(iter(self.host_map), ""))
        self.host_combo = ttk.Combobox(host_field, textvariable=self.host_var, values=list(self.host_map), state="readonly")
        self.host_combo.pack(fill="x")
        self.form_message = tk.Label(self.form_frame, text="Thông tin sẽ được gửi đến người chủ trì để phê duyệt.", bg="white", fg=C["muted"], font=("Segoe UI", 8), anchor="w")
        self.form_message.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(self.form_frame, text="Gửi yêu cầu đến thăm  →", command=self.submit, style="Primary.TButton").grid(row=5, column=1, sticky="e", pady=(12, 0), ipadx=8, ipady=4)
        if not self.host_map:
            self.form_message.configure(text="Chưa có nhân viên chủ trì trong hệ thống.", fg=C["danger"])

    def submit(self):
        if not self.host_map:
            self.form_message.configure(text="Chưa có nhân viên chủ trì để chọn.", fg=C["danger"])
            return
        if len(self.fields["full_name"].get().strip()) < 2:
            self.form_message.configure(text="Nhập họ tên gồm ít nhất 2 ký tự.", fg=C["danger"])
            self.fields["full_name"].focus_set()
            return
        if sum(char.isdigit() for char in self.fields["phone"].get()) < 6:
            self.form_message.configure(text="Số điện thoại cần có ít nhất 6 chữ số.", fg=C["danger"])
            self.fields["phone"].focus_set()
            return
        if len(self.fields["purpose"].get().strip()) < 2:
            self.form_message.configure(text="Nhập mục đích đến thăm.", fg=C["danger"])
            self.fields["purpose"].focus_set()
            return
        payload = {key: widget.get().strip() for key, widget in self.fields.items()}
        try:
            payload["visitor_count"] = int(payload["visitor_count"])
        except ValueError:
            self.form_message.configure(text="Số khách phải là số nguyên từ 1 đến 1000.", fg=C["danger"])
            self.fields["visitor_count"].focus_set()
            return
        if not 1 <= payload["visitor_count"] <= 1000:
            self.form_message.configure(text="Số khách phải từ 1 đến 1000.", fg=C["danger"])
            self.fields["visitor_count"].focus_set()
            return
        payload["host_user_id"] = self.host_map[self.host_var.get()]
        try:
            result = self.api.post("/api/kiosk/visits", payload)
        except ApiError as exc:
            self.form_message.configure(text=str(exc), fg=C["danger"])
            return
        self.form_message.configure(text=result["message"], fg=C["success"])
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
        header_actions, toolbar, filters, self.result_count, body = make_list_page(
            self, "Lịch sử ra vào", "Các sự kiện check-in/check-out đã ghi nhận.", "Tìm khách, chủ trì, thiết bị…")
        toolbar.pack_forget()
        ttk.Button(header_actions, text="⭳  Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right")
        ttk.Button(header_actions, text="↻  Làm mới", command=self.refresh, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        event_filter = ttk.Combobox(filters, textvariable=self.event_var, values=("Tất cả sự kiện", "Check-in", "Check-out"), state="readonly", width=16)
        event_filter.pack(side="left", padx=(10, 0))
        event_filter.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(body, ("time", "type", "guest", "phone", "host", "purpose", "device"),
                              ("Thời điểm", "Sự kiện", "Khách", "Điện thoại", "Chủ trì", "Mục đích", "Thiết bị"), (150, 120, 170, 120, 160, 200, 120))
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
            check_in = row["event_type"] == "check_in"
            event_label = "→  Check-in" if check_in else "←  Check-out"
            self.tree.insert("", "end", iid=str(row["id"]), values=(format_local_datetime(row["event_at"]), event_label, row["guest_name"], row["guest_phone"], row["host_name"], row["purpose"], row["device_name"]), tags=("even" if index % 2 == 0 else "odd",))
        self.result_count.configure(text=f"{len(self.visible_rows)} sự kiện")
        show_empty(self.tree, not self.visible_rows, "Chưa có sự kiện ra vào")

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
        header_actions, toolbar, filters, self.result_count, body = make_list_page(
            self, "Nhân viên", "Tạo tài khoản và phân quyền truy cập.", "Tìm tên, tài khoản, email, phòng ban…")
        ttk.Button(header_actions, text="＋  Tạo tài khoản", command=self.create_user, style="Primary.TButton").pack(side="right")
        ttk.Button(header_actions, text="⭳  Xuất CSV", command=self.export_csv, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        ttk.Button(header_actions, text="↻  Làm mới", command=self.refresh, style="Quiet.TButton").pack(side="right", padx=(0, 8))
        tk.Label(toolbar, text="Tài khoản đã chọn", bg=C["bg"], fg=C["muted"], font=(FONT, 9)).pack(side="left", padx=(0, 10))
        ttk.Button(toolbar, text="✎  Sửa / vô hiệu hóa", command=self.edit_user).pack(side="left")
        roles = ["Tất cả vai trò", *ROLE_LABELS.values()]
        role_filter = ttk.Combobox(filters, textvariable=self.role_var, values=roles, state="readonly", width=19)
        role_filter.pack(side="left", padx=(10, 0))
        role_filter.bind("<<ComboboxSelected>>", lambda _event: self.render_rows())
        self.search_var.trace_add("write", lambda *_args: self.render_rows())
        self.tree = make_tree(body, ("name", "username", "role", "department", "email", "active"),
                              ("Họ tên", "Tài khoản", "Vai trò", "Phòng ban", "Email", "Trạng thái"), (190, 130, 160, 150, 200, 110))
        self.tree.tag_configure("inactive", foreground=C["subtle"])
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
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["full_name"], row["username"], ROLE_LABELS.get(row["role"], row["role"]), row["department"], row["email"], "●  Hoạt động" if row["active"] else "○  Đã khóa"), tags=("even" if index % 2 == 0 else "odd",) + (() if row["active"] else ("inactive",)))
        self.result_count.configure(text=f"{len(self.visible_rows)} nhân viên")
        show_empty(self.tree, not self.visible_rows, "Không có nhân viên phù hợp")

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
        tk.Label(role_field, text="Vai trò", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 5))
        role_map = {label: value for value, label in ROLE_LABELS.items()}
        role_var = tk.StringVar(value=ROLE_LABELS[user["role"]])
        ttk.Combobox(role_field, textvariable=role_var, values=list(role_map), state="readonly").pack(fill="x")
        active_box = tk.Frame(frame, bg="white")
        active_box.grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(20, 12))
        active_var = tk.BooleanVar(value=user["active"])
        ttk.Checkbutton(active_box, text="Tài khoản đang hoạt động", variable=active_var).pack(anchor="w", pady=(8, 0))
        message = tk.Label(frame, text="", bg="white", fg=C["danger"], font=("Segoe UI", 9), anchor="w", justify="left", wraplength=600)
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
        tk.Label(role_field, text="Vai trò", bg="white", fg=C["text2"], font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 5))
        role_map = {label: value for value, label in ROLE_LABELS.items()}
        role_var = tk.StringVar(value=ROLE_LABELS["host"])
        ttk.Combobox(role_field, textvariable=role_var, values=list(role_map), state="readonly").pack(fill="x")
        show_password_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Hiện mật khẩu", variable=show_password_var, command=lambda: [fields[key].configure(show="" if show_password_var.get() else "●") for key in ("password", "confirm_password")]).grid(row=3, column=1, sticky="w", padx=(12, 0), pady=(20, 12))
        message = tk.Label(frame, text="", bg="white", fg=C["danger"], font=("Segoe UI", 9), anchor="w", justify="left", wraplength=620)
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
        root.configure(bg=C["bg"])
        root.attributes("-fullscreen", True)
        root.bind("<Escape>", lambda _event: root.destroy())
        root.bind("<Control-Alt-q>", lambda _event: root.destroy())
        self.hosts = []
        try:
            self.hosts = self.api.get("/api/kiosk/hosts")
        except ApiError as exc:
            messagebox.showerror("VisitFlow Kiosk", str(exc))
        outer = tk.Frame(root, bg=C["bg"], padx=26, pady=16)
        outer.pack(fill="both", expand=True)
        banner = tk.Canvas(outer, height=96, highlightthickness=0, bd=0, bg=C["bg"])
        banner.pack(fill="x", pady=(0, 12))
        clock_text = {"value": datetime.now().strftime("%H:%M")}

        def render_banner(_event=None):
            width, height = max(banner.winfo_width(), 400), 96
            scene = gradient_image(width, height)
            mask = round_image(width, height, 22, "white").getchannel("A")
            base = Image.new("RGBA", (width, height), C["bg"])
            base.paste(scene, (0, 0), mask)
            base.alpha_composite(round_image(60, 60, 18, (255, 255, 255, 40)), (22, 18))
            banner._scene = tk_image(base)
            banner.delete("all")
            banner.create_image(0, 0, image=banner._scene, anchor="nw")
            draw_logo(banner, 30, 26, 44, tile=None, glyph="white", accent="#E4DEFF")
            banner.create_text(100, 24, text="Chào mừng quý khách", fill="white", font=(FONT, 20, "bold"), anchor="nw")
            banner.create_text(100, 60, text="Đăng ký cuộc hẹn hoặc quét mã QR để vào / ra tòa nhà", fill=C["on_navy"], font=(FONT, 11), anchor="nw")
            banner.create_text(width - 34, 48, text=clock_text["value"], fill="white", font=(FONT, 26, "bold"), anchor="e", tags="clock")

        banner.bind("<Configure>", render_banner)

        def tick():
            if banner.winfo_exists():
                clock_text["value"] = datetime.now().strftime("%H:%M")
                banner.itemconfigure("clock", text=clock_text["value"])
                banner.after(15_000, tick)
        tick()
        style = ttk.Style(root)
        style.configure("Kiosk.TNotebook", background=C["bg"], borderwidth=0, tabmargins=(0, 6, 0, 0))
        style.configure("Kiosk.TNotebook.Tab", font=(FONT, 12, "bold"), padding=(26, 10))
        style.map("Kiosk.TNotebook.Tab", padding=[("selected", (26, 10))])
        self.tabs = ttk.Notebook(outer, style="Kiosk.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.registration = KioskRegistrationTab(self.tabs, self.api)
        self.registration.winfo_children()[0].pack_forget()  # the tab already names the page
        self.registration.configure(padding=(24, 6, 24, 12))
        self.tabs.add(self.registration, text="Đăng ký cuộc hẹn")
        self.check_page = KioskCheckPage(self.tabs, self.api)
        self.tabs.add(self.check_page, text="Quét QR vào / ra")
        tk.Label(outer, text="VisitFlow Kiosk · Nhấn Esc để đóng", bg=C["bg"], fg=C["subtle"], font=(FONT, 8)).pack(anchor="e", pady=(8, 0))


class KioskCheckPage(ttk.Frame):
    def __init__(self, parent, api):
        super().__init__(parent, padding=(24, 18), style="Page.TFrame")
        self.access_panel = QRAccessPanel(self, api, kiosk=True)
        self.access_panel.pack(fill="both", expand=True)


def main():
    parser = argparse.ArgumentParser(description="VisitFlow Windows desktop client")
    parser.add_argument("--kiosk", action="store_true", help="Mở chế độ kiosk toàn màn hình")
    args = parser.parse_args()
    root = tk.Tk()
    try:
        apply_theme(root)
    except tk.TclError:
        pass
    if args.kiosk:
        KioskApp(root)
    else:
        VisitFlowApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
