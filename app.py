"""MIT Calculator – phân tích nhiệt độ các khoang từ file Historical data.xlsx."""

from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

import updater
from chart import TemperatureChart
from file_drop import FileDropTarget
from version import __version__
from core import (
    THRESHOLD_C,
    DataError,
    Dataset,
    DailyResult,
    calculate_mass,
    count_qualifying_minutes,
    daily_breakdown,
    format_minutes_vn,
    format_vn,
    load_dataset,
    parse_chamber_count,
    parse_coefficient,
    selected_series_names,
)

# ---- Bảng màu giao diện ------------------------------------------------------
BG = "#eef2f6"
CARD = "#ffffff"
BORDER = "#dbe3ec"
TEXT = "#0f172a"
MUTED = "#64748b"
ACCENT = "#0f766e"
ACCENT_HOVER = "#0d6962"
ACCENT_DARK = "#115e59"
ACCENT_SOFT = "#e8f5f3"
DANGER = "#dc2626"
SOFT_BG = "#f8fafc"

FONT = "Segoe UI"
FONT_MONO = "Consolas"

APP_NAME = "MIT Calculator"
SUPPORTED_EXTENSIONS = {".xlsx", ".xlsm"}


def _resource_dir() -> Path:
    """Thư mục chứa tài nguyên: cạnh mã nguồn hoặc thư mục giải nén của file exe."""

    bundle_dir = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle_dir:
        return Path(bundle_dir)
    return Path(__file__).resolve().parent


ICON_PATH = _resource_dir() / "Icon.png"

DEFAULT_READOUT = "Di chuột trên biểu đồ để xem giá trị thời gian và nhiệt độ."
DEFAULT_READOUT_VALUES = "Giá trị C1 … C11 tại mẫu gần nhất sẽ hiển thị ở đây."


def _selected_chambers_text(names: tuple[str, ...], total: int) -> str:
    if len(names) == 1:
        return f"Khoang đang xét: {names[0]} (khoang cuối)"
    if len(names) == total:
        return f"Khoang đang xét: {names[0]} – {names[-1]} (toàn bộ {total} khoang)"
    return f"Khoang đang xét: {names[0]} – {names[-1]} ({len(names)} khoang cuối)"


class AnalysisApp:
    def __init__(
        self,
        root: tk.Tk,
        dataset: Dataset | None = None,
        file_path: Path | None = None,
    ) -> None:
        self.root = root
        self.dataset = dataset
        self.file_path = Path(file_path) if file_path is not None else None
        self.max_chambers = dataset.chamber_count if dataset is not None else 0
        self._update_job: str | None = None
        self._last_chamber_count: int | None = None
        self._logo_photo: tk.PhotoImage | None = None
        self.chart: TemperatureChart | None = None
        self._drop_target: FileDropTarget | None = None

        # Trạng thái cập nhật tự động.
        self._update_events: queue.Queue[tuple[Any, ...]] = queue.Queue()
        self._update_check_running = False
        self._update_download_running = False
        self._available_update: updater.UpdateInfo | None = None
        self._downloaded_update: tuple[str, Path] | None = None
        self._update_cancel_event: threading.Event | None = None
        self._update_button: ttk.Button | None = None
        self._prompt_dialog: tk.Toplevel | None = None
        self._progress_dialog: tk.Toplevel | None = None
        self._progress_bar: ttk.Progressbar | None = None
        self._progress_label: tk.Label | None = None
        self._cancel_button: ttk.Button | None = None

        self._configure_window()
        self._load_logo()
        self._configure_styles()
        self._build_layout()
        if self.dataset is not None:
            self._bind_events()
            self._recalculate()
        self.root.update_idletasks()
        self._drop_target = FileDropTarget(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._poll_update_events()
        self.root.after(1200, self._auto_check_updates)

    # --------------------------------------------------------------- cửa sổ
    def _configure_window(self) -> None:
        self.root.title(APP_NAME)
        self.root.configure(bg=BG)
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(1580, max(1200, screen_w - 100))
        height = min(980, max(880, screen_h - 110))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 10)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(1200, min(940, screen_h - 40))
        self.root.option_add("*Font", (FONT, 10))

    def _load_logo(self) -> None:
        """Dùng Icon.png làm biểu tượng cửa sổ và logo ở đầu chương trình."""

        if not ICON_PATH.is_file():
            return
        try:
            self._logo_photo = tk.PhotoImage(file=str(ICON_PATH))
        except tk.TclError:
            self._logo_photo = None
            return
        try:
            self.root.iconphoto(True, self._logo_photo)
        except tk.TclError:
            pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            "App.TEntry",
            fieldbackground=CARD,
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            insertcolor=TEXT,
            padding=(10, 5),
            font=(FONT, 12, "bold"),
        )
        style.map(
            "App.TEntry",
            bordercolor=[("focus", ACCENT)],
            lightcolor=[("focus", ACCENT)],
            darkcolor=[("focus", ACCENT)],
            fieldbackground=[("disabled", SOFT_BG)],
        )

        style.configure(
            "App.TSpinbox",
            fieldbackground=CARD,
            foreground=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            insertcolor=TEXT,
            arrowcolor="#475569",
            arrowsize=15,
            padding=(10, 5),
            font=(FONT, 12, "bold"),
        )
        style.map(
            "App.TSpinbox",
            bordercolor=[("focus", ACCENT)],
            lightcolor=[("focus", ACCENT)],
            darkcolor=[("focus", ACCENT)],
            arrowcolor=[("active", ACCENT)],
        )

        style.configure(
            "Ghost.TButton",
            background=ACCENT_SOFT,
            foreground=ACCENT_DARK,
            bordercolor="#b6dcd7",
            lightcolor="#b6dcd7",
            darkcolor="#b6dcd7",
            focuscolor=ACCENT_SOFT,
            padding=(12, 6),
            font=(FONT, 9, "bold"),
            relief="flat",
        )
        style.map(
            "Ghost.TButton",
            background=[("active", "#d5eeea"), ("pressed", "#c3e6e0")],
            bordercolor=[("active", ACCENT), ("pressed", ACCENT)],
            lightcolor=[("active", ACCENT)],
            darkcolor=[("active", ACCENT)],
            foreground=[("active", ACCENT_DARK)],
        )

        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="#ffffff",
            bordercolor=ACCENT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            focuscolor=ACCENT,
            padding=(14, 8),
            font=(FONT, 9, "bold"),
            relief="flat",
        )
        style.map(
            "Primary.TButton",
            background=[("active", ACCENT_HOVER), ("pressed", ACCENT_DARK)],
            foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
            bordercolor=[("active", ACCENT_HOVER), ("pressed", ACCENT_DARK)],
            lightcolor=[("active", ACCENT_HOVER), ("pressed", ACCENT_DARK)],
            darkcolor=[("active", ACCENT_HOVER), ("pressed", ACCENT_DARK)],
        )

        style.configure(
            "Accent.Horizontal.TProgressbar",
            troughcolor="#e2e8f0",
            background=ACCENT,
            bordercolor="#e2e8f0",
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=12,
        )

        style.configure(
            "Days.Treeview",
            background=CARD,
            fieldbackground=CARD,
            foreground=TEXT,
            rowheight=22,
            font=(FONT, 9),
            borderwidth=0,
            relief="flat",
        )
        style.map(
            "Days.Treeview",
            background=[("selected", "#000000")],
            foreground=[("selected", "#ffffff")],
        )
        style.configure(
            "Days.Treeview.Heading",
            background="#f1f5f9",
            foreground="#475569",
            font=(FONT, 8, "bold"),
            relief="flat",
            padding=(6, 3),
            borderwidth=0,
            lightcolor="#e2e8f0",
            darkcolor="#e2e8f0",
            bordercolor="#e2e8f0",
        )
        style.map(
            "Days.Treeview.Heading",
            background=[("active", "#e2e8f0")],
        )

    # --------------------------------------------------------------- giao diện
    def _build_layout(self) -> None:
        self._build_header()
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        self.body = body
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        if self.dataset is None:
            self._build_empty_state(body)
        else:
            body.grid_columnconfigure(1, weight=0, minsize=342)
            self._build_chart_card(body)
            self._build_sidebar(body)

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        header.pack(fill="x")
        inner = tk.Frame(header, bg=CARD)
        inner.pack(fill="x", padx=22, pady=12)

        if self._logo_photo is not None:
            logo = tk.Label(inner, image=self._logo_photo, bg=CARD, bd=0, highlightthickness=0)
            logo.pack(side="left", padx=(0, 13))
        else:
            accent = tk.Frame(inner, bg=ACCENT, width=5, height=42)
            accent.pack(side="left", padx=(0, 13))
            accent.pack_propagate(False)

        title_box = tk.Frame(inner, bg=CARD)
        title_box.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_box,
            text=APP_NAME,
            font=(FONT, 18, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack(anchor="w")

        if self.dataset is None or self.file_path is None:
            info = (
                "Phân tích nhiệt độ khoang   •   Chưa có dữ liệu   •   "
                "Kéo & thả file Excel hoặc nhấn Nhập dữ liệu"
            )
        else:
            first = self.dataset.timestamps[0]
            last = self.dataset.timestamps[-1]
            info = (
                f"Phân tích nhiệt độ khoang   •   {self.file_path.name}"
                f"   •   {format_minutes_vn(self.dataset.sample_count)} mẫu"
                f"   •   {first:%d/%m/%Y %H:%M} – {last:%d/%m/%Y %H:%M}"
                f"   •   {self.max_chambers} khoang (C1–C{self.max_chambers})"
            )
            if self.dataset.skipped_rows:
                info += f"   •   bỏ qua {self.dataset.skipped_rows} dòng lỗi"
        tk.Label(
            title_box,
            text=info,
            font=(FONT, 9),
            fg=MUTED,
            bg=CARD,
        ).pack(anchor="w", pady=(3, 0))

        ttk.Button(
            inner,
            text="Nhập dữ liệu",
            style="Primary.TButton",
            command=self._choose_file,
        ).pack(side="right", padx=(12, 0))
        self._update_button = ttk.Button(
            inner,
            text="Kiểm tra cập nhật",
            style="Ghost.TButton",
            command=self._manual_check_updates,
        )
        self._update_button.pack(side="right")
        self._refresh_update_button()

    def _on_daily_press(self, event: Any) -> str | None:
        """Bắt đầu chọn dòng trong bảng theo ngày; kéo chuột để chọn hàng loạt."""

        self._daily_drag_anchor = None
        row = self.daily_tree.identify_row(event.y)
        if not row:
            return None
        # Shift/Ctrl-click: để Treeview tự xử lý chọn vùng / bật tắt từng dòng.
        if int(getattr(event, "state", 0)) & 0x0005:
            return None
        self.daily_tree.selection_set(row)
        self.daily_tree.focus(row)
        self.daily_tree.focus_set()
        self._daily_drag_anchor = row
        return "break"

    def _on_daily_motion(self, event: Any) -> str | None:
        anchor = getattr(self, "_daily_drag_anchor", None)
        if anchor is None:
            return None
        row = self.daily_tree.identify_row(event.y)
        if not row:
            return "break"
        children = list(self.daily_tree.get_children())
        if anchor not in children or row not in children:
            return "break"
        first, last = sorted((children.index(anchor), children.index(row)))
        selected = tuple(children[first : last + 1])
        if tuple(self.daily_tree.selection()) != selected:
            self.daily_tree.selection_set(selected)
            self.daily_tree.focus(row)
        return "break"

    def _on_daily_release(self, _event: Any) -> str | None:
        if getattr(self, "_daily_drag_anchor", None) is not None:
            self._daily_drag_anchor = None
            return "break"
        return None

    def _select_all_daily(self, _event: Any = None) -> str:
        children = self.daily_tree.get_children()
        if children:
            self.daily_tree.selection_set(children)
            self.daily_tree.focus(children[-1])
        self.daily_tree.focus_set()
        return "break"

    def _copy_daily_selection(self, _event: Any = None) -> str:
        """Ctrl+C: sao chép các dòng đang chọn thành 2 cột Số phút và Khối lượng."""

        selected = set(self.daily_tree.selection())
        if not selected:
            return "break"
        lines: list[str] = []
        for item_id in self.daily_tree.get_children():
            if item_id not in selected:
                continue
            values = self.daily_tree.item(item_id, "values")
            if len(values) >= 3:
                lines.append(f"{values[1]}\t{values[2]}")
        if lines:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines))
            self.root.update_idletasks()
        return "break"

    def _build_empty_state(self, parent: tk.Frame) -> None:
        card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        card.grid(row=0, column=0, sticky="nsew")
        card.grid_rowconfigure(0, weight=1)
        card.grid_columnconfigure(0, weight=1)

        canvas = tk.Canvas(card, bg=CARD, highlightthickness=0, bd=0)
        canvas.grid(row=0, column=0, sticky="nsew", padx=22, pady=22)

        content = tk.Frame(canvas, bg=SOFT_BG)
        canvas.create_rectangle(
            0,
            0,
            10,
            10,
            fill=SOFT_BG,
            outline="#8bcfc7",
            width=2,
            dash=(9, 6),
            tags="zone",
        )

        def on_resize(event: Any) -> None:
            width = max(int(event.width), 1)
            height = max(int(event.height), 1)
            canvas.coords("zone", 14, 14, width - 14, height - 14)
            canvas.coords("content", width / 2.0, height / 2.0)

        canvas.bind("<Configure>", on_resize)

        if self._logo_photo is not None:
            tk.Label(content, image=self._logo_photo, bg=SOFT_BG, bd=0).pack(pady=(0, 12))
        tk.Label(
            content,
            text="Kéo & thả file Excel vào đây",
            font=(FONT, 20, "bold"),
            fg=TEXT,
            bg=SOFT_BG,
        ).pack()
        tk.Label(
            content,
            text="hoặc chọn file từ máy để bắt đầu phân tích",
            font=(FONT, 10),
            fg=MUTED,
            bg=SOFT_BG,
        ).pack(pady=(6, 0))
        ttk.Button(
            content,
            text="Chọn file Excel",
            style="Primary.TButton",
            command=self._choose_file,
        ).pack(pady=(20, 0), ipadx=6, ipady=2)
        tk.Label(
            content,
            text="Hỗ trợ .xlsx, .xlsm   •   File cần có cột Time và các cột C1, C2, …",
            font=(FONT, 9),
            fg=MUTED,
            bg=SOFT_BG,
        ).pack(pady=(16, 0))

        canvas.create_window(0, 0, window=content, tags="content", anchor="center")

    def _build_chart_card(self, parent: tk.Frame) -> None:
        card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        card.grid_rowconfigure(1, weight=1)
        card.grid_columnconfigure(0, weight=1)

        head = tk.Frame(card, bg=CARD)
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 4))
        head.grid_columnconfigure(0, weight=1)
        text_box = tk.Frame(head, bg=CARD)
        text_box.grid(row=0, column=0, sticky="w")
        tk.Label(
            text_box,
            text="Biểu đồ nhiệt độ",
            font=(FONT, 13, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack(anchor="w")
        tk.Label(
            text_box,
            text="Di chuột để xem giá trị  •  Kéo chuột chọn vùng để zoom 2 trục  •  Nháy đúp để xem toàn bộ",
            font=(FONT, 9),
            fg=MUTED,
            bg=CARD,
        ).pack(anchor="w", pady=(2, 0))
        ttk.Button(
            head,
            text="Xem toàn bộ",
            style="Ghost.TButton",
            command=self._reset_view,
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))

        holder = tk.Frame(card, bg=CARD)
        holder.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 0))
        self.chart = TemperatureChart(holder, self.dataset, on_hover=self._on_hover)
        self.chart.widget.pack(fill="both", expand=True)

        readout = tk.Frame(card, bg=SOFT_BG, highlightthickness=1, highlightbackground="#e2e8f0")
        readout.grid(row=2, column=0, sticky="ew", padx=14, pady=(2, 14))
        self.readout_main = tk.Label(
            readout,
            text=DEFAULT_READOUT,
            font=(FONT_MONO, 9),
            fg=MUTED,
            bg=SOFT_BG,
            anchor="w",
            justify="left",
        )
        self.readout_main.pack(fill="x", padx=12, pady=(7, 1))
        self.readout_values = tk.Label(
            readout,
            text=DEFAULT_READOUT_VALUES,
            font=(FONT_MONO, 9),
            fg=MUTED,
            bg=SOFT_BG,
            anchor="w",
            justify="left",
        )
        self.readout_values.pack(fill="x", padx=12, pady=(0, 7))

    def _make_card(
        self,
        parent: tk.Frame,
        title: str,
        right_text: str = "",
        *,
        badge: str = "warn",
    ) -> tk.Frame:
        card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill="x", pady=(0, 8))
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="x", padx=16, pady=10)

        head = tk.Frame(inner, bg=CARD)
        head.pack(fill="x")
        tk.Label(
            head,
            text=title,
            font=(FONT, 11, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack(side="left")
        if right_text:
            if badge == "warn":
                fg, bg = "#b91c1c", "#fef2f2"
            elif badge == "accent":
                fg, bg = ACCENT_DARK, ACCENT_SOFT
            else:
                fg, bg = MUTED, "#f1f5f9"
            tk.Label(
                head,
                text=right_text,
                font=(FONT, 8, "bold"),
                fg=fg,
                bg=bg,
                padx=8,
                pady=3,
            ).pack(side="right")
        return inner

    def _build_sidebar(self, parent: tk.Frame) -> None:
        sidebar = tk.Frame(parent, bg=BG, width=342)
        sidebar.grid(row=0, column=1, sticky="nsew")
        sidebar.grid_propagate(False)

        # ---- Thông số --------------------------------------------------------
        inner = self._make_card(sidebar, "Thông số tính toán")

        def label_row(text: str, hint: str = "") -> tk.Frame:
            row = tk.Frame(inner, bg=CARD)
            row.pack(fill="x")
            tk.Label(row, text=text, font=(FONT, 9), fg="#334155", bg=CARD).pack(side="left")
            if hint:
                tk.Label(row, text=hint, font=(FONT, 8), fg="#94a3b8", bg=CARD).pack(side="right")
            return row

        label_row("Hệ số", "Ví dụ: 2000").pack_configure(pady=(8, 4))
        self.coeff_var = tk.StringVar(value="2000")
        self.coeff_entry = ttk.Entry(
            inner,
            textvariable=self.coeff_var,
            style="App.TEntry",
            justify="left",
        )
        self.coeff_entry.pack(fill="x", ipady=1)

        label_row("Số khoang yêu cầu", f"Từ 1 đến {self.max_chambers}").pack_configure(pady=(7, 4))
        self.chamber_var = tk.StringVar(value=str(min(3, self.max_chambers)))
        self.chamber_spin = ttk.Spinbox(
            inner,
            from_=1,
            to=self.max_chambers,
            increment=1,
            textvariable=self.chamber_var,
            style="App.TSpinbox",
            justify="left",
            wrap=False,
        )
        self.chamber_spin.pack(fill="x", ipady=1)

        self.chamber_helper = tk.Label(
            inner,
            text="",
            font=(FONT, 9, "bold"),
            fg=ACCENT,
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=304,
        )
        self.chamber_helper.pack(fill="x", pady=(6, 0))

        self.error_label = tk.Label(
            inner,
            text="",
            font=(FONT, 9),
            fg=DANGER,
            bg="#fef2f2",
            anchor="w",
            justify="left",
            wraplength=290,
            padx=8,
            pady=5,
        )

        # ---- Kết quả ---------------------------------------------------------
        inner = self._make_card(sidebar, "Kết quả", "Tự động cập nhật", badge="neutral")

        minutes_box = tk.Frame(
            inner, bg=SOFT_BG, highlightthickness=1, highlightbackground="#e2e8f0"
        )
        minutes_box.pack(fill="x", pady=(9, 7))
        tk.Label(
            minutes_box,
            text="SỐ PHÚT ĐẠT YÊU CẦU",
            font=(FONT, 8, "bold"),
            fg=MUTED,
            bg=SOFT_BG,
        ).pack(anchor="w", padx=12, pady=(8, 0))
        row = tk.Frame(minutes_box, bg=SOFT_BG)
        row.pack(fill="x", padx=12, pady=(0, 7))
        self.minutes_value = tk.Label(
            row,
            text="—",
            font=(FONT, 27, "bold"),
            fg=TEXT,
            bg=SOFT_BG,
        )
        self.minutes_value.pack(side="left")
        tk.Label(
            row,
            text="phút",
            font=(FONT, 10),
            fg=MUTED,
            bg=SOFT_BG,
        ).pack(side="left", anchor="s", padx=(7, 0), pady=(0, 7))

        mass_box = tk.Frame(inner, bg=ACCENT)
        mass_box.pack(fill="x", pady=(0, 0))
        tk.Label(
            mass_box,
            text="KHỐI LƯỢNG",
            font=(FONT, 8, "bold"),
            fg="#ccfbf1",
            bg=ACCENT,
        ).pack(anchor="w", padx=12, pady=(8, 0))
        self.mass_value = tk.Label(
            mass_box,
            text="—",
            font=(FONT, 27, "bold"),
            fg="#ffffff",
            bg=ACCENT,
        )
        self.mass_value.pack(anchor="w", padx=12, pady=(0, 8))

        self.formula_label = tk.Label(
            inner,
            text="",
            font=(FONT_MONO, 9),
            fg="#475569",
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=304,
        )
        self.formula_label.pack(fill="x", pady=(7, 0))

        # ---- Theo từng ngày --------------------------------------------------
        self._days = sorted({timestamp.date() for timestamp in self.dataset.timestamps})
        max_visible_rows = 7
        inner = self._make_card(
            sidebar,
            "Theo từng ngày",
            f"{len(self._days)} ngày có dữ liệu",
            badge="neutral",
        )

        table_wrap = tk.Frame(
            inner, bg=CARD, highlightthickness=1, highlightbackground="#e2e8f0"
        )
        table_wrap.pack(fill="x", pady=(8, 0))
        table_wrap.grid_rowconfigure(0, weight=1)
        table_wrap.grid_columnconfigure(0, weight=1)

        self._daily_drag_anchor: str | None = None
        self.daily_tree = ttk.Treeview(
            table_wrap,
            columns=("day", "minutes", "mass"),
            show="headings",
            style="Days.Treeview",
            height=min(max(len(self._days), 1), max_visible_rows),
            selectmode="extended",
            takefocus=True,
        )
        self.daily_tree.bind("<ButtonPress-1>", self._on_daily_press)
        self.daily_tree.bind("<B1-Motion>", self._on_daily_motion)
        self.daily_tree.bind("<ButtonRelease-1>", self._on_daily_release)
        self.daily_tree.bind("<Control-c>", self._copy_daily_selection)
        self.daily_tree.bind("<Control-C>", self._copy_daily_selection)
        self.daily_tree.bind("<Control-a>", self._select_all_daily)
        self.daily_tree.bind("<Control-A>", self._select_all_daily)
        self.daily_tree.heading("day", text="Ngày", anchor="w")
        self.daily_tree.heading("minutes", text="Số phút", anchor="e")
        self.daily_tree.heading("mass", text="Khối lượng", anchor="e")
        self.daily_tree.column("day", width=88, minwidth=84, anchor="w", stretch=False)
        self.daily_tree.column("minutes", width=72, minwidth=64, anchor="e", stretch=True)
        self.daily_tree.column("mass", width=112, minwidth=92, anchor="e", stretch=True)
        self.daily_tree.grid(row=0, column=0, sticky="nsew")
        self.daily_tree.tag_configure("even", background=CARD)
        self.daily_tree.tag_configure("odd", background="#f8fafc")

        if len(self._days) > max_visible_rows:
            scrollbar = ttk.Scrollbar(
                table_wrap, orient="vertical", command=self.daily_tree.yview
            )
            self.daily_tree.configure(yscrollcommand=scrollbar.set)
            scrollbar.grid(row=0, column=1, sticky="ns")

        self._day_item_ids: dict[Any, str] = {}
        for index, day in enumerate(self._days):
            item_id = f"day-{index}"
            self._day_item_ids[day] = item_id
            self.daily_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(day.strftime("%d/%m/%Y"), "—", "—"),
                tags=("even" if index % 2 == 0 else "odd",),
            )

        footer = tk.Frame(inner, bg=CARD)
        footer.pack(fill="x", pady=(6, 0))
        tk.Label(
            footer,
            text="Tổng cộng",
            font=(FONT, 9, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack(side="left")
        self.daily_total_label = tk.Label(
            footer,
            text="—",
            font=(FONT, 9, "bold"),
            fg=ACCENT_DARK,
            bg=CARD,
        )
        self.daily_total_label.pack(side="right")

        tk.Label(
            inner,
            text="Kéo chọn dòng  •  Ctrl+A chọn tất cả  •  Ctrl+C copy Số phút & Khối lượng",
            font=(FONT, 8),
            fg="#94a3b8",
            bg=CARD,
            anchor="w",
            justify="left",
            wraplength=306,
        ).pack(fill="x", pady=(4, 0))

    # --------------------------------------------------------------- nhập dữ liệu
    def _choose_file(self) -> None:
        initial_dir = self.file_path.parent if self.file_path is not None else _resource_dir()
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn file dữ liệu",
            initialdir=str(initial_dir),
            filetypes=[("File Excel", "*.xlsx *.xlsm"), ("Tất cả các file", "*.*")],
        )
        if selected:
            self._import_file(selected)

    def _on_files_dropped(self, paths: list[str]) -> None:
        if not paths:
            return
        supported = [p for p in paths if Path(p).suffix.lower() in SUPPORTED_EXTENSIONS]
        self._import_file(supported[0] if supported else paths[0])

    def _cancel_pending_update(self) -> None:
        if self._update_job is not None:
            try:
                self.root.after_cancel(self._update_job)
            except tk.TclError:
                pass
            self._update_job = None

    def _import_file(self, path: str | Path) -> bool:
        """Đọc file Excel; thành công thì dựng giao diện dữ liệu, lỗi thì báo hộp thoại."""

        target = Path(path)
        try:
            self.root.configure(cursor="watch")
            self.root.update_idletasks()
        except tk.TclError:
            pass
        try:
            dataset = load_dataset(target)
        except DataError as exc:
            messagebox.showerror("Không thể đọc dữ liệu", str(exc), parent=self.root)
            return False
        finally:
            try:
                self.root.configure(cursor="")
            except tk.TclError:
                pass

        self._cancel_pending_update()
        self.dataset = dataset
        self.file_path = target
        self.max_chambers = dataset.chamber_count
        self._last_chamber_count = None
        self.chart = None
        for child in list(self.root.winfo_children()):
            child.destroy()
        self._build_layout()
        self._bind_events()
        self._recalculate()
        return True

    def _on_close(self) -> None:
        if self._update_cancel_event is not None:
            self._update_cancel_event.set()
        if self._drop_target is not None:
            self._drop_target.close()
        self.root.destroy()

    # --------------------------------------------------------------- sự kiện
    def _bind_events(self) -> None:
        self.coeff_var.trace_add("write", self._schedule_recalculation)
        self.chamber_var.trace_add("write", self._schedule_recalculation)
        self.root.bind("<Escape>", lambda _event: self._reset_view())

    def _schedule_recalculation(self, *_args: Any) -> None:
        self._cancel_pending_update()
        self._update_job = self.root.after(70, self._recalculate)

    def _recalculate(self) -> None:
        self._update_job = None
        n: int | None = None
        errors: list[str] = []

        try:
            n = parse_chamber_count(self.chamber_var.get(), self.max_chambers)
        except ValueError as exc:
            errors.append(str(exc))

        if n is not None:
            names = selected_series_names(self.dataset, n)
            self.chamber_helper.configure(text=_selected_chambers_text(names, self.max_chambers))
            if n != self._last_chamber_count:
                self.chart.set_chamber_count(n)
                self._last_chamber_count = n
        else:
            self.chamber_helper.configure(text="Khoang đang xét: —")

        coefficient: float | None = None
        try:
            coefficient = parse_coefficient(self.coeff_var.get())
        except ValueError as exc:
            errors.append(str(exc))

        if errors:
            self._show_error(errors[0])
            self._clear_results()
            return

        assert n is not None and coefficient is not None
        self._hide_error()

        minutes = count_qualifying_minutes(self.dataset, n, THRESHOLD_C)
        mass = calculate_mass(coefficient, minutes)
        self.minutes_value.configure(text=format_minutes_vn(minutes))
        self.mass_value.configure(text=format_vn(mass, 2))
        coefficient_text = format_vn(coefficient, 3, trim=True)
        self.formula_label.configure(
            text=f"{coefficient_text} × {format_minutes_vn(minutes)} / 60 = {format_vn(mass, 2)}"
        )
        daily_rows = daily_breakdown(self.dataset, n, coefficient, THRESHOLD_C)
        self._update_daily_table(daily_rows, minutes, mass)

    def _update_daily_table(
        self,
        rows: list[DailyResult] | None,
        total_minutes: int = 0,
        total_mass: float = 0.0,
    ) -> None:
        by_day = {row.day: row for row in rows} if rows is not None else {}
        for day in self._days:
            item_id = self._day_item_ids[day]
            row = by_day.get(day)
            if row is None:
                values = (day.strftime("%d/%m/%Y"), "—", "—")
            else:
                values = (
                    day.strftime("%d/%m/%Y"),
                    format_minutes_vn(row.minutes),
                    format_vn(row.mass, 2),
                )
            self.daily_tree.item(item_id, values=values)

        if rows is None:
            self.daily_total_label.configure(text="—")
        else:
            self.daily_total_label.configure(
                text=(
                    f"{format_minutes_vn(total_minutes)} phút  •  "
                    f"{format_vn(total_mass, 2)}"
                )
            )

    def _show_error(self, message: str) -> None:
        self.error_label.configure(text=message)
        if self.error_label.winfo_manager() != "pack":
            self.error_label.pack(fill="x", pady=(8, 0))

    def _hide_error(self) -> None:
        if self.error_label.winfo_manager() == "pack":
            self.error_label.pack_forget()

    def _clear_results(self) -> None:
        self.minutes_value.configure(text="—")
        self.mass_value.configure(text="—")
        self.formula_label.configure(text="—")
        self._update_daily_table(None)

    def _reset_view(self) -> None:
        if self.chart is not None:
            self.chart.reset_view()

    # --------------------------------------------------------------- crosshair
    def _on_hover(self, info: dict[str, Any] | None) -> None:
        if info is None:
            self.readout_main.configure(text=DEFAULT_READOUT, fg=MUTED)
            self.readout_values.configure(text=DEFAULT_READOUT_VALUES, fg=MUTED)
            return

        names: tuple[str, ...] = info["names"]
        values: tuple[float, ...] = info["values"]
        nearest: int = info["nearest"]
        timestamp = info["time"]
        cursor_y = float(info["cursor_y"])

        main_text = (
            f"Thời điểm: {timestamp:%d/%m/%Y %H:%M:%S}     "
            f"Y tại con trỏ: {format_vn(cursor_y, 1)}°C     "
            f"Gần nhất: {names[nearest]} = {format_vn(values[nearest], 1)}°C"
        )
        values_text = "   ".join(
            f"{name} {format_vn(value, 1)}" for name, value in zip(names, values)
        )
        self.readout_main.configure(text=main_text, fg=TEXT)
        self.readout_values.configure(text=values_text, fg="#334155")

    # --------------------------------------------------------------- cập nhật
    @staticmethod
    def _window_exists(window: tk.Toplevel | None) -> bool:
        if window is None:
            return False
        try:
            return bool(window.winfo_exists())
        except tk.TclError:
            return False

    def _refresh_update_button(self) -> None:
        button = self._update_button
        if button is None:
            return
        try:
            if self._available_update is not None:
                button.configure(text=f"Cập nhật v{self._available_update.version}")
            else:
                button.configure(text="Kiểm tra cập nhật")
        except tk.TclError:
            pass

    def _set_update_button_busy(self, busy: bool, text: str | None = None) -> None:
        button = self._update_button
        if button is None:
            return
        try:
            if busy:
                if text is None:
                    text = (
                        f"Cập nhật v{self._available_update.version}"
                        if self._available_update is not None
                        else "Kiểm tra cập nhật"
                    )
                button.configure(state="disabled", text=text)
            else:
                button.configure(state="normal")
                self._refresh_update_button()
        except tk.TclError:
            pass

    def _poll_update_events(self) -> None:
        # WndProc kéo-thả chỉ ghi bộ đệm; xử lý file ở đây, trong luồng Tk bình thường.
        if self._drop_target is not None:
            dropped_paths = self._drop_target.take_pending()
            if dropped_paths:
                self._on_files_dropped(dropped_paths)
        try:
            while True:
                event = self._update_events.get_nowait()
                self._handle_update_event(event)
        except queue.Empty:
            pass
        try:
            self.root.after(80, self._poll_update_events)
        except tk.TclError:
            pass

    def _auto_check_updates(self) -> None:
        if (
            self._update_check_running
            or self._update_download_running
            or self._available_update is not None
        ):
            return
        self._start_update_check(silent=True)

    def _manual_check_updates(self) -> None:
        if self._window_exists(self._progress_dialog):
            self._progress_dialog.lift()
            return
        if self._window_exists(self._prompt_dialog):
            self._prompt_dialog.lift()
            return
        if self._available_update is not None:
            self._prompt_update(self._available_update)
            return
        if self._update_check_running:
            return
        self._start_update_check(silent=False)

    def _start_update_check(self, silent: bool) -> None:
        self._update_check_running = True
        self._set_update_button_busy(True, None if silent else "Đang kiểm tra...")

        def worker() -> None:
            try:
                updater.cleanup_stale_update_dirs()
                info = updater.check_for_update(__version__)
            except updater.UpdateError as exc:
                self._update_events.put(("check_done", silent, None, str(exc)))
                return
            except Exception as exc:  # noqa: BLE001
                self._update_events.put(("check_done", silent, None, f"Lỗi không xác định: {exc}"))
                return
            self._update_events.put(("check_done", silent, info, None))

        threading.Thread(target=worker, name="update-check", daemon=True).start()

    def _handle_update_event(self, event: tuple[Any, ...]) -> None:
        kind = event[0]
        if kind == "check_done":
            _, silent, info, error = event
            self._update_check_running = False
            self._set_update_button_busy(False)
            if error:
                if not silent:
                    messagebox.showwarning("Kiểm tra cập nhật", str(error), parent=self.root)
                return
            if info is None:
                self._available_update = None
                self._refresh_update_button()
                if not silent:
                    messagebox.showinfo(
                        "Kiểm tra cập nhật",
                        f"Bạn đang dùng phiên bản mới nhất (v{__version__}).",
                        parent=self.root,
                    )
                return
            self._available_update = info
            self._refresh_update_button()
            self._prompt_update(info)
        elif kind == "download_progress":
            _, downloaded, total = event
            self._update_download_progress(int(downloaded), int(total))
        elif kind == "download_done":
            _, info, path, error, cancelled = event
            self._finish_download(info, path, error, cancelled)

    def _center_dialog(self, dialog: tk.Toplevel) -> None:
        dialog.update_idletasks()
        width = dialog.winfo_reqwidth()
        height = dialog.winfo_reqheight()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 2)
        dialog.geometry(f"+{x}+{y}")

    def _close_prompt(self) -> None:
        dialog = self._prompt_dialog
        self._prompt_dialog = None
        if self._window_exists(dialog):
            dialog.destroy()

    def _prompt_update(self, info: updater.UpdateInfo) -> None:
        if self._window_exists(self._prompt_dialog):
            self._prompt_dialog.lift()
            self._prompt_dialog.focus_force()
            return

        frozen = updater.is_frozen_app()
        dialog = tk.Toplevel(self.root)
        self._prompt_dialog = dialog
        dialog.title("Có bản cập nhật mới")
        dialog.configure(bg=CARD)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.protocol("WM_DELETE_WINDOW", self._close_prompt)

        body = tk.Frame(dialog, bg=CARD)
        body.pack(padx=26, pady=20)
        if self._logo_photo is not None:
            tk.Label(body, image=self._logo_photo, bg=CARD, bd=0).pack(pady=(0, 8))
        tk.Label(
            body,
            text=f"Đã có phiên bản mới v{info.version}",
            font=(FONT, 15, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack()
        if frozen:
            message = (
                f"Bạn đang dùng phiên bản v{__version__}.\n"
                f"Bạn có muốn cập nhật lên v{info.version} không?"
            )
        else:
            message = (
                f"Bạn đang dùng phiên bản v{__version__} (chạy từ mã nguồn).\n"
                "Chương trình chỉ tự cập nhật khi chạy bằng file exe.\n"
                "Bạn có thể tải bản mới từ trang Releases."
            )
        tk.Label(
            body,
            text=message,
            font=(FONT, 10),
            fg="#334155",
            bg=CARD,
            justify="center",
        ).pack(pady=(8, 0))
        if info.release_url:
            link = tk.Label(
                body,
                text="Xem thông tin bản phát hành",
                font=(FONT, 9, "underline"),
                fg=ACCENT,
                bg=CARD,
                cursor="hand2",
            )
            link.pack(pady=(7, 0))
            link.bind("<Button-1>", lambda _event, url=info.release_url: webbrowser.open(url))

        buttons = tk.Frame(body, bg=CARD)
        buttons.pack(pady=(18, 0))
        if frozen:
            ttk.Button(
                buttons, text="Để sau", style="Ghost.TButton", command=self._close_prompt
            ).pack(side="left", padx=(0, 8))
            ttk.Button(
                buttons,
                text="Cập nhật ngay",
                style="Primary.TButton",
                command=lambda: self._accept_update(info),
            ).pack(side="left")
        else:
            ttk.Button(
                buttons, text="Đóng", style="Ghost.TButton", command=self._close_prompt
            ).pack(side="left", padx=(0, 8))
            ttk.Button(
                buttons,
                text="Mở trang Releases",
                style="Primary.TButton",
                command=lambda: self._open_release(info),
            ).pack(side="left")

        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.focus_set()

    def _open_release(self, info: updater.UpdateInfo) -> None:
        self._close_prompt()
        if info.release_url:
            webbrowser.open(info.release_url)

    def _accept_update(self, info: updater.UpdateInfo) -> None:
        self._close_prompt()
        self._start_download(info)

    def _start_download(self, info: updater.UpdateInfo) -> None:
        if self._update_download_running:
            return

        if self._downloaded_update is not None:
            cached_version, cached_path = self._downloaded_update
            if cached_version == info.version and cached_path.is_file():
                self._confirm_restart(info, cached_path)
                return

        target_exe = Path(sys.executable)
        if not updater.can_write_directory(target_exe.parent):
            open_page = messagebox.askyesno(
                "Không thể tự cập nhật",
                "Thư mục chứa chương trình không cho phép ghi đè file exe.\n\n"
                "Bạn có muốn mở trang Releases để tải bản mới thủ công không?",
                parent=self.root,
            )
            if open_page and info.release_url:
                webbrowser.open(info.release_url)
            return

        try:
            work_dir = updater.make_update_work_dir(info.version)
        except OSError as exc:
            messagebox.showerror(
                "Cập nhật thất bại",
                f"Không thể tạo thư mục tải tạm.\n{exc}",
                parent=self.root,
            )
            return

        self._update_cancel_event = threading.Event()
        self._update_download_running = True
        self._set_update_button_busy(True, "Đang cập nhật...")
        self._show_progress_dialog(info)
        cancel_event = self._update_cancel_event

        def on_progress(downloaded: int, total: int) -> None:
            self._update_events.put(("download_progress", downloaded, total))

        def worker() -> None:
            try:
                path = updater.download_update(
                    info,
                    work_dir,
                    on_progress=on_progress,
                    cancel_event=cancel_event,
                )
            except updater.UpdateCancelled:
                self._update_events.put(("download_done", info, None, None, True))
                return
            except updater.UpdateError as exc:
                self._update_events.put(("download_done", info, None, str(exc), False))
                return
            except Exception as exc:  # noqa: BLE001
                self._update_events.put(
                    ("download_done", info, None, f"Lỗi không xác định: {exc}", False)
                )
                return
            self._update_events.put(("download_done", info, path, None, False))

        threading.Thread(target=worker, name="update-download", daemon=True).start()

    def _show_progress_dialog(self, info: updater.UpdateInfo) -> None:
        self._close_progress_dialog()
        dialog = tk.Toplevel(self.root)
        self._progress_dialog = dialog
        dialog.title("Đang cập nhật MIT Calculator")
        dialog.configure(bg=CARD)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.protocol("WM_DELETE_WINDOW", self._cancel_download)

        body = tk.Frame(dialog, bg=CARD)
        body.pack(padx=26, pady=20)
        tk.Label(
            body,
            text=f"Đang tải phiên bản v{info.version}...",
            font=(FONT, 12, "bold"),
            fg=TEXT,
            bg=CARD,
        ).pack(anchor="w")
        tk.Label(
            body,
            text=f"Phiên bản hiện tại: v{__version__}",
            font=(FONT, 9),
            fg=MUTED,
            bg=CARD,
        ).pack(anchor="w", pady=(4, 0))
        self._progress_bar = ttk.Progressbar(
            body,
            mode="determinate",
            maximum=100.0,
            length=380,
            style="Accent.Horizontal.TProgressbar",
        )
        self._progress_bar.pack(fill="x", pady=(14, 6))
        self._progress_label = tk.Label(
            body, text="Chuẩn bị tải...", font=(FONT, 9), fg="#475569", bg=CARD
        )
        self._progress_label.pack(anchor="w")
        self._cancel_button = ttk.Button(
            body, text="Hủy", style="Ghost.TButton", command=self._cancel_download
        )
        self._cancel_button.pack(anchor="e", pady=(14, 0))

        self._center_dialog(dialog)
        dialog.grab_set()
        dialog.focus_set()

    def _update_download_progress(self, downloaded: int, total: int) -> None:
        if not self._window_exists(self._progress_dialog):
            return
        percent = min(100.0, (downloaded / total) * 100.0) if total > 0 else 0.0
        if self._progress_bar is not None:
            self._progress_bar.configure(value=percent)
        if self._progress_label is not None:
            done_mb = format_vn(downloaded / (1024 * 1024), 1)
            total_mb = format_vn(total / (1024 * 1024), 1)
            self._progress_label.configure(
                text=f"Đã tải {percent:.0f}%  ({done_mb} / {total_mb} MB)"
            )

    def _cancel_download(self) -> None:
        if self._update_cancel_event is not None:
            self._update_cancel_event.set()
        if self._cancel_button is not None:
            try:
                self._cancel_button.configure(state="disabled", text="Đang hủy...")
            except tk.TclError:
                pass
        if self._progress_label is not None:
            try:
                self._progress_label.configure(text="Đang hủy tải...")
            except tk.TclError:
                pass

    def _close_progress_dialog(self) -> None:
        dialog = self._progress_dialog
        self._progress_dialog = None
        self._progress_bar = None
        self._progress_label = None
        self._cancel_button = None
        if self._window_exists(dialog):
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()

    def _finish_download(
        self,
        info: updater.UpdateInfo,
        path: Path | None,
        error: str | None,
        cancelled: bool,
    ) -> None:
        self._update_download_running = False
        self._update_cancel_event = None
        self._close_progress_dialog()
        self._set_update_button_busy(False)

        if cancelled:
            return
        if error or path is None:
            messagebox.showerror(
                "Cập nhật thất bại",
                f"Không thể tải bản cập nhật v{info.version}.\n"
                f"{error or 'Không rõ nguyên nhân.'}\n\n"
                "Bạn có thể thử lại hoặc tải thủ công từ trang Releases.",
                parent=self.root,
            )
            return

        downloaded = Path(path)
        self._downloaded_update = (info.version, downloaded)
        self._confirm_restart(info, downloaded)

    def _confirm_restart(self, info: updater.UpdateInfo, downloaded_path: Path) -> None:
        restart = messagebox.askyesno(
            "Sẵn sàng cập nhật",
            f"Đã tải và kiểm tra thành công phiên bản v{info.version}.\n\n"
            "Khởi động lại MIT Calculator để áp dụng cập nhật?",
            parent=self.root,
        )
        if not restart:
            return

        target_exe = Path(sys.executable)
        try:
            updater.start_update_install(
                downloaded_path,
                target_exe,
                downloaded_path.parent,
                parent_pid=os.getpid(),
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(
                "Không thể cập nhật",
                "Không thể khởi chạy tiến trình cập nhật.\n"
                f"{exc}\n\nBạn có thể tải bản mới thủ công từ trang Releases.",
                parent=self.root,
            )
            return

        self._on_close()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = tk.Tk()

    # Mặc định khởi động không có dữ liệu. Nếu người dùng truyền sẵn đường dẫn
    # (hoặc thả file lên biểu tượng exe) thì mở luôn file đó.
    dataset: Dataset | None = None
    file_path: Path | None = None
    if args:
        candidate = Path(args[0]).expanduser()
        try:
            dataset = load_dataset(candidate)
            file_path = candidate
        except DataError as exc:
            root.withdraw()
            messagebox.showerror("Không thể đọc dữ liệu", str(exc), parent=root)
            root.deiconify()

    AnalysisApp(root, dataset, file_path)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
