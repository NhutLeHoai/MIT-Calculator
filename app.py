"""MIT Calculator – phân tích nhiệt độ các khoang từ file Historical data.xlsx."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from chart import TemperatureChart
from file_drop import FileDropTarget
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

        self._configure_window()
        self._load_logo()
        self._configure_styles()
        self._build_layout()
        if self.dataset is not None:
            self._bind_events()
            self._recalculate()
        self.root.update_idletasks()
        self._drop_target = FileDropTarget(self.root, self._on_files_dropped)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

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
        self.root.minsize(1200, min(910, screen_h - 40))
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
            background=[("selected", ACCENT_SOFT)],
            foreground=[("selected", ACCENT_DARK)],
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

        self.daily_tree = ttk.Treeview(
            table_wrap,
            columns=("day", "minutes", "mass"),
            show="headings",
            style="Days.Treeview",
            height=min(max(len(self._days), 1), max_visible_rows),
            selectmode="none",
            takefocus=0,
        )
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
