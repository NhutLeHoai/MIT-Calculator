"""Biểu đồ nhiệt độ tương tác: trục thời gian chẵn, gap-aware, crosshair, kéo để zoom 2 trục."""

from __future__ import annotations

import bisect
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import matplotlib as mpl
import matplotlib.dates as mdates
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import FixedLocator, FuncFormatter

from core import Dataset, SAMPLE_INTERVAL_SECONDS, THRESHOLD_C, format_vn
from timeaxis import (
    FULL_VIEW_STEP_SECONDS,
    align_ceil,
    align_floor,
    format_numeric_tick,
    format_tick_label,
    nice_numeric_ticks,
    nice_time_ticks,
    view_crosses_days,
)

CARD_BG = "#ffffff"
TEXT_COLOR = "#0f172a"
MUTED_COLOR = "#64748b"
GRID_COLOR = "#e2e8f0"
SPINE_COLOR = "#cbd5e1"
ACCENT = "#0f766e"
THRESHOLD_COLOR = "#dc2626"

SERIES_COLORS: tuple[str, ...] = (
    "#2563eb",  # C1  xanh dương
    "#f97316",  # C2  cam
    "#16a34a",  # C3  xanh lá
    "#dc2626",  # C4  đỏ
    "#9333ea",  # C5  tím
    "#b45309",  # C6  nâu
    "#db2777",  # C7  hồng
    "#64748b",  # C8  xám
    "#65a30d",  # C9  xanh olive
    "#0891b2",  # C10 xanh ngọc
    "#0f172a",  # C11 đen xanh
)

MIN_ZOOM_SPAN_DAYS = 60.0 / 86_400.0  # tối thiểu 1 phút
MIN_ZOOM_Y_SPAN = 1.0  # tối thiểu 1°C
_DRAG_THRESHOLD_PX = 5


def _dt_to_num(value: datetime) -> float:
    return float(mdates.date2num(value))


def _num_to_dt(num: float) -> datetime:
    """Chuyển số ngày Matplotlib về datetime naive, làm sạch sai số dấu phẩy động."""

    value = mdates.num2date(num, tz=timezone.utc).replace(tzinfo=None)
    # Các mốc dữ liệu và mốc trục đều nằm ở giây nguyên; khử lệch vài micro-giây.
    return (value + timedelta(microseconds=500)).replace(microsecond=0)


class TemperatureChart:
    """Bọc Figure Matplotlib trong Tk và xử lý toàn bộ tương tác chuột."""

    def __init__(
        self,
        parent: Any,
        dataset: Dataset,
        threshold: float = THRESHOLD_C,
        on_hover: Callable[[dict[str, Any] | None], None] | None = None,
    ) -> None:
        self.dataset = dataset
        self.threshold = float(threshold)
        self.on_hover = on_hover

        self._names = tuple(dataset.series_names)
        self._chamber_total = len(self._names)
        self._times = list(dataset.timestamps)
        self._values = np.asarray(dataset.values, dtype=float)
        self._raw_x = np.asarray([_dt_to_num(t) for t in self._times], dtype=float)
        self._raw_x_list = [float(v) for v in self._raw_x]
        self._sample_count = len(self._times)

        # Gaps: chỉ nối hai mẫu liên tiếp khi chúng cách nhau đúng 1 phút.
        if self._sample_count > 1:
            deltas = np.asarray(
                [(b - a).total_seconds() for a, b in zip(self._times, self._times[1:])],
                dtype=float,
            )
            self._gaps = deltas > float(SAMPLE_INTERVAL_SECONDS) + 1e-9
        else:
            self._gaps = np.zeros(0, dtype=bool)

        insert_at = np.flatnonzero(self._gaps) + 1
        self._plot_x = np.insert(self._raw_x, insert_at, np.nan)
        self._plot_y = [
            np.insert(self._values[:, column], insert_at, np.nan)
            for column in range(self._chamber_total)
        ]

        isolated = np.ones(self._sample_count, dtype=bool)
        if self._sample_count > 1:
            isolated[1:] &= self._gaps
            isolated[:-1] &= self._gaps
        self._isolated_x = self._raw_x[isolated]
        self._isolated_values = self._values[isolated, :]
        self._has_isolated = bool(np.any(isolated))

        # ---- Figure / canvas -------------------------------------------------
        mpl.rcParams["font.family"] = "sans-serif"
        mpl.rcParams["font.sans-serif"] = ["Segoe UI", "DejaVu Sans", "Arial"]
        mpl.rcParams["axes.unicode_minus"] = False

        self.figure = Figure(figsize=(9.6, 6.2), dpi=100, facecolor=CARD_BG)
        self.canvas = FigureCanvasTkAgg(self.figure, master=parent)
        self.widget = self.canvas.get_tk_widget()
        self.widget.configure(bg=CARD_BG, highlightthickness=0, cursor="cross")

        self.figure.subplots_adjust(left=0.064, right=0.972, top=0.972, bottom=0.255)
        self.ax = self.figure.add_subplot(111)
        self.ax.set_facecolor(CARD_BG)

        # ---- Giới hạn trục ---------------------------------------------------
        low_value = min(float(np.min(self._values)), self.threshold)
        high_value = max(float(np.max(self._values)), self.threshold)
        self._y_low = math.floor((low_value - 2.0) / 10.0) * 10.0
        self._y_high = math.ceil((high_value + 2.0) / 10.0) * 10.0
        if self._y_high - self._y_low < 10.0:
            self._y_high = self._y_low + 10.0
        self._full_ylim = (self._y_low, self._y_high)

        full_start = align_floor(self._times[0], FULL_VIEW_STEP_SECONDS)
        full_end = align_ceil(self._times[-1], FULL_VIEW_STEP_SECONDS)
        if full_end <= full_start:
            full_end = full_start + timedelta(seconds=FULL_VIEW_STEP_SECONDS)
        self._full_xlim = (_dt_to_num(full_start), _dt_to_num(full_end))

        self.ax.set_ylim(*self._full_ylim)
        self.ax.yaxis.set_major_formatter(FuncFormatter(self._format_y_tick))
        self.ax.set_xlim(*self._full_xlim)
        self.ax.set_axisbelow(True)
        self.ax.grid(True, which="major", axis="both", color=GRID_COLOR, linewidth=0.8)
        self.ax.tick_params(axis="x", labelsize=8.4, colors="#475569", length=4, pad=5)
        self.ax.tick_params(axis="y", labelsize=9.0, colors="#475569", length=0, pad=8)
        self.ax.set_ylabel("Nhiệt độ (°C)", color="#334155", fontsize=9.5, labelpad=8, fontweight="bold")
        for side in ("top", "right"):
            self.ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            self.ax.spines[side].set_color(SPINE_COLOR)
            self.ax.spines[side].set_linewidth(0.9)

        # ---- Các đường dữ liệu ----------------------------------------------
        self.lines: list[Any] = []
        self.scatters: list[Any | None] = []
        for column, name in enumerate(self._names):
            color = SERIES_COLORS[column % len(SERIES_COLORS)]
            (line,) = self.ax.plot(
                self._plot_x,
                self._plot_y[column],
                color=color,
                linewidth=1.8,
                label=name,
                solid_capstyle="round",
                solid_joinstyle="round",
                zorder=3,
            )
            self.lines.append(line)

            scatter = None
            if self._has_isolated:
                scatter = self.ax.scatter(
                    self._isolated_x,
                    self._isolated_values[:, column],
                    s=16,
                    color=color,
                    edgecolors="none",
                    zorder=3.4,
                )
            self.scatters.append(scatter)

        # Đường đứt ngưỡng 60°C (không ghi chữ trên giao diện).
        self.ax.axhline(
            self.threshold,
            color=THRESHOLD_COLOR,
            linestyle=(0, (5, 4)),
            linewidth=1.15,
            zorder=4.2,
        )

        # ---- Legend (xếp hàng ngang, 6 cột) ---------------------------------
        self._ncols_legend = min(6, self._chamber_total)
        nrows = math.ceil(self._chamber_total / self._ncols_legend)
        self._legend_order: list[int] = []
        for col in range(self._ncols_legend):
            for row in range(nrows):
                index = row * self._ncols_legend + col
                if index < self._chamber_total:
                    self._legend_order.append(index)
        self._legend = self.ax.legend(
            handles=[self.lines[i] for i in self._legend_order],
            labels=[self._names[i] for i in self._legend_order],
            loc="upper center",
            bbox_to_anchor=(0.5, -0.145),
            ncol=self._ncols_legend,
            frameon=False,
            fontsize=8.6,
            handlelength=1.7,
            handletextpad=0.45,
            columnspacing=1.35,
            borderaxespad=0.0,
        )

        # ---- Crosshair & tooltip (animated + blitting) -----------------------
        self._vline = self.ax.axvline(
            np.nan,
            color="#334155",
            linewidth=0.9,
            linestyle=(0, (4, 3)),
            zorder=9,
            visible=False,
            animated=True,
        )
        self._hline = self.ax.axhline(
            np.nan,
            color="#334155",
            linewidth=0.9,
            linestyle=(0, (4, 3)),
            zorder=9,
            visible=False,
            animated=True,
        )
        self._tooltip = self.ax.annotate(
            "",
            xy=(0.0, 0.0),
            xytext=(12, 12),
            textcoords="offset points",
            fontsize=8.7,
            color=TEXT_COLOR,
            zorder=12,
            visible=False,
            animated=True,
            annotation_clip=False,
            bbox={
                "boxstyle": "round,pad=0.5",
                "facecolor": "#ffffff",
                "edgecolor": "#94a3b8",
                "linewidth": 0.8,
                "alpha": 0.98,
            },
        )
        self._animated_artists = (self._vline, self._hline, self._tooltip)
        self._background: Any = None
        self._crosshair_visible = False
        self._last_hover_key: tuple[int, float, int] | None = None

        # ---- Trạng thái tương tác --------------------------------------------
        self._selected_count: int | None = None
        self._suppress_xlim = False
        self._drag_start: tuple[float, float, float, float] | None = None
        self._drag_rect: Rectangle | None = None
        self._tick_step: int = 3600
        self._multi_day = True
        self._ticks: list[datetime] = []
        self._y_tick_decimals: int = 0
        self._y_ticks: list[float] = []

        self.ax.xaxis.set_major_formatter(FuncFormatter(self._format_x_tick))
        self._refresh_time_ticks()
        self._refresh_y_ticks()
        self.set_chamber_count(min(3, self._chamber_total))

        # ---- Kết nối sự kiện -------------------------------------------------
        self.ax.callbacks.connect("xlim_changed", self._on_xlim_changed)
        self.canvas.mpl_connect("draw_event", self._on_draw)
        self.canvas.mpl_connect("resize_event", self._on_resize)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        self.canvas.mpl_connect("motion_notify_event", self._on_motion)
        self.canvas.mpl_connect("button_release_event", self._on_release)
        self.canvas.mpl_connect("axes_leave_event", self._on_axes_leave)
        self.canvas.mpl_connect("figure_leave_event", self._on_figure_leave)
        self.canvas.draw_idle()

    # ------------------------------------------------------------------ tiện ích
    @property
    def selected_count(self) -> int:
        return self._selected_count or 0

    @property
    def current_ticks(self) -> list[datetime]:
        return list(self._ticks)

    @property
    def tick_step_seconds(self) -> int:
        return self._tick_step

    @property
    def current_y_ticks(self) -> list[float]:
        return list(self._y_ticks)

    def _is_full_view(self) -> bool:
        x0, x1 = self.ax.get_xlim()
        return bool(
            np.isclose(x0, self._full_xlim[0], rtol=0.0, atol=1e-7)
            and np.isclose(x1, self._full_xlim[1], rtol=0.0, atol=1e-7)
        )

    def _canvas_width(self, fallback_width: float | None = None) -> float:
        if fallback_width is not None and fallback_width > 1:
            return float(fallback_width)
        width = float(self.widget.winfo_width())
        if width <= 1:
            width = self.figure.get_size_inches()[0] * self.figure.dpi * 0.85
        return width

    def _canvas_height(self, fallback_height: float | None = None) -> float:
        if fallback_height is not None and fallback_height > 1:
            return float(fallback_height)
        height = float(self.widget.winfo_height())
        if height <= 1:
            height = self.figure.get_size_inches()[1] * self.figure.dpi * 0.72
        return height

    # ---------------------------------------------------------- trục thời gian
    def _format_x_tick(self, x: float, _pos: int | None) -> str:
        return format_tick_label(_num_to_dt(x), self._tick_step, self._multi_day)

    def _format_y_tick(self, value: float, _pos: int | None) -> str:
        return format_numeric_tick(value, self._y_tick_decimals)

    def _refresh_time_ticks(self, width_px: float | None = None) -> None:
        x0, x1 = self.ax.get_xlim()
        start = _num_to_dt(x0)
        end = _num_to_dt(x1)
        full_view = self._is_full_view()
        ticks, step = nice_time_ticks(
            start,
            end,
            self._canvas_width(width_px),
            force_step_seconds=FULL_VIEW_STEP_SECONDS if full_view else None,
        )
        if not ticks:
            ticks, step = [start], 1
        self._ticks = ticks
        self._tick_step = step
        self._multi_day = view_crosses_days(start, end) or step >= 86_400
        self.ax.xaxis.set_major_locator(FixedLocator([_dt_to_num(tick) for tick in ticks]))
        self.ax.xaxis.set_major_formatter(FuncFormatter(self._format_x_tick))

    # ------------------------------------------------------------- trục nhiệt độ
    def _refresh_y_ticks(self, height_px: float | None = None) -> None:
        y0, y1 = self.ax.get_ylim()
        target = max(4, min(9, int(round(self._canvas_height(height_px) / 70.0))))
        ticks, _step, decimals = nice_numeric_ticks(y0, y1, target_ticks=target)
        self._y_ticks = ticks
        self._y_tick_decimals = decimals
        self.ax.yaxis.set_major_locator(FixedLocator(ticks))
        self.ax.yaxis.set_major_formatter(FuncFormatter(self._format_y_tick))

    def _refresh_axis_ticks(
        self, width_px: float | None = None, height_px: float | None = None
    ) -> None:
        self._refresh_time_ticks(width_px=width_px)
        self._refresh_y_ticks(height_px=height_px)

    def _on_xlim_changed(self, _ax: Any) -> None:
        if self._suppress_xlim:
            return
        self._clear_crosshair(notify=True, restore=False)
        self._background = None
        self._refresh_time_ticks()
        self.canvas.draw_idle()

    # ----------------------------------------------------------- làm nổi bật
    def set_chamber_count(self, chamber_count: int) -> None:
        count = int(chamber_count)
        if count < 1 or count > self._chamber_total:
            return
        if self._selected_count == count:
            return
        self._selected_count = count
        first_selected = self._chamber_total - count

        for column, line in enumerate(self.lines):
            selected = column >= first_selected
            line.set_alpha(1.0 if selected else 0.17)
            line.set_linewidth(1.85 if selected else 1.0)
            line.set_zorder(3.0 if selected else 2.0)
            scatter = self.scatters[column]
            if scatter is not None:
                scatter.set_alpha(1.0 if selected else 0.2)
                scatter.set_sizes([20 if selected else 12])

        legend_handles = getattr(self._legend, "legend_handles", None)
        if legend_handles is None:  # Matplotlib cũ
            legend_handles = getattr(self._legend, "legendHandles", [])
        for handle, text, column in zip(
            legend_handles, self._legend.get_texts(), self._legend_order
        ):
            selected = column >= first_selected
            handle.set_alpha(1.0 if selected else 0.35)
            handle.set_linewidth(2.0 if selected else 1.0)
            text.set_color(TEXT_COLOR if selected else "#94a3b8")
            text.set_fontweight("bold" if selected else "normal")

        self._legend.set_zorder(15)
        self.canvas.draw_idle()

    # ------------------------------------------------------------- crosshair
    def _on_draw(self, event: Any) -> None:
        if event.canvas is not self.canvas:
            return
        self._background = self.canvas.copy_from_bbox(self.ax.bbox)
        if self._crosshair_visible:
            self._blit_crosshair()
        elif self._drag_rect is not None and self._drag_rect.get_visible():
            self._blit_drag_preview()

    def _blit_crosshair(self) -> None:
        if self._background is None:
            return
        self.canvas.restore_region(self._background)
        for artist in self._animated_artists:
            if artist.get_visible():
                self.ax.draw_artist(artist)
        self.canvas.blit(self.ax.bbox)

    def _blit_drag_preview(self) -> None:
        """Vẽ lại mỗi khung chọn khi kéo chuột mà không vẽ lại toàn bộ biểu đồ."""

        if self._background is None:
            return
        self.canvas.restore_region(self._background)
        if self._drag_rect is not None and self._drag_rect.get_visible():
            self.ax.draw_artist(self._drag_rect)
        self.canvas.blit(self.ax.bbox)

    def _restore_plot_background(self) -> None:
        if self._background is not None:
            self.canvas.restore_region(self._background)
            self.canvas.blit(self.ax.bbox)

    def _nearest_sample_index(self, x: float) -> int:
        index = bisect.bisect_left(self._raw_x_list, x)
        if index >= self._sample_count:
            index = self._sample_count - 1
        elif index > 0 and abs(self._raw_x_list[index - 1] - x) <= abs(
            self._raw_x_list[index] - x
        ):
            index -= 1
        return index

    def _update_crosshair(self, event: Any) -> None:
        if self._sample_count == 0:
            return
        x = float(event.xdata)
        y = float(event.ydata)
        x0, x1 = self.ax.get_xlim()
        y0, y1 = self.ax.get_ylim()

        index = self._nearest_sample_index(x)
        sample_x = self._raw_x_list[index]
        if sample_x < x0 - 1e-9 or sample_x > x1 + 1e-9:
            self._clear_crosshair(notify=True, restore=True)
            return

        cursor_y = min(max(y, y0 + 1e-6), y1 - 1e-6)
        values = self._values[index]
        nearest_column = int(np.argmin(np.abs(values - cursor_y)))

        timestamp = self._times[index]
        time_text = timestamp.strftime("%d/%m/%Y %H:%M:%S")
        tooltip_text = (
            f"{time_text}\n"
            f"Y: {format_vn(cursor_y, 1)}°C   |   "
            f"{self._names[nearest_column]}: {format_vn(values[nearest_column], 1)}°C"
        )

        bbox = self.ax.bbox
        flip_x = event.x > bbox.x1 - 285
        flip_y = event.y > bbox.y1 - 72
        self._tooltip.xy = (sample_x, cursor_y)
        self._tooltip.xytext = (-12 if flip_x else 12, -12 if flip_y else 12)
        self._tooltip.set_ha("right" if flip_x else "left")
        self._tooltip.set_va("top" if flip_y else "bottom")
        self._tooltip.set_text(tooltip_text)

        self._vline.set_xdata((sample_x, sample_x))
        self._hline.set_ydata((cursor_y, cursor_y))
        for artist in self._animated_artists:
            artist.set_visible(True)
        self._crosshair_visible = True

        if self._background is not None:
            self._blit_crosshair()
        else:
            self.canvas.draw_idle()

        hover_key = (index, round(cursor_y, 1), nearest_column)
        if hover_key != self._last_hover_key:
            self._last_hover_key = hover_key
            if self.on_hover is not None:
                self.on_hover(
                    {
                        "index": index,
                        "time": timestamp,
                        "cursor_y": cursor_y,
                        "nearest": nearest_column,
                        "names": self._names,
                        "values": tuple(float(v) for v in values),
                    }
                )

    def _clear_crosshair(self, *, notify: bool = True, restore: bool = True) -> None:
        was_visible = self._crosshair_visible
        self._crosshair_visible = False
        for artist in self._animated_artists:
            artist.set_visible(False)
        if restore and was_visible and self._background is not None:
            self.canvas.restore_region(self._background)
            self.canvas.blit(self.ax.bbox)
        if notify and (was_visible or self._last_hover_key is not None):
            self._last_hover_key = None
            if self.on_hover is not None:
                self.on_hover(None)

    def _on_axes_leave(self, _event: Any) -> None:
        if self._drag_start is None:
            self._clear_crosshair(notify=True, restore=True)

    def _on_figure_leave(self, _event: Any) -> None:
        if self._drag_start is None:
            self._clear_crosshair(notify=True, restore=True)

    # ----------------------------------------------------------- kéo để zoom
    def _data_from_pixel(self, px: float, py: float) -> tuple[float, float]:
        """Đổi toạ độ pixel (đã kẹp trong vùng vẽ) sang toạ độ dữ liệu (x, y)."""

        bbox = self.ax.bbox
        px_clamped = min(max(float(px), bbox.x0), bbox.x1)
        py_clamped = min(max(float(py), bbox.y0), bbox.y1)
        x, y = self.ax.transData.inverted().transform((px_clamped, py_clamped))
        return float(x), float(y)

    def _on_press(self, event: Any) -> None:
        if event.inaxes is not self.ax or event.button != 1:
            return
        if (
            event.x is None
            or event.y is None
            or event.xdata is None
            or event.ydata is None
        ):
            return
        if event.dblclick:
            self._cancel_drag()
            self.reset_view()
            return

        self._drag_start = (
            float(event.x),
            float(event.y),
            float(event.xdata),
            float(event.ydata),
        )
        self._clear_crosshair(notify=True, restore=True)

    def _on_motion(self, event: Any) -> None:
        if self._drag_start is not None:
            if event.x is None or event.y is None:
                return
            start_px, start_py, start_xdata, start_ydata = self._drag_start
            if max(
                abs(float(event.x) - start_px), abs(float(event.y) - start_py)
            ) < _DRAG_THRESHOLD_PX:
                return

            current_x, current_y = self._data_from_pixel(event.x, event.y)
            x0, x1 = self.ax.get_xlim()
            y0, y1 = self.ax.get_ylim()
            left = max(min(start_xdata, current_x), x0)
            right = min(max(start_xdata, current_x), x1)
            bottom = max(min(start_ydata, current_y), y0)
            top = min(max(start_ydata, current_y), y1)
            width = max(right - left, 1e-9)
            height = max(top - bottom, 1e-9)

            if self._background is None:
                # Trường hợp hiếm: chưa có ảnh nền thì vẽ một lần để tạo ảnh nền.
                self.canvas.draw()

            if self._drag_rect is None:
                self._drag_rect = Rectangle(
                    (left, bottom),
                    width,
                    height,
                    facecolor=(0.059, 0.463, 0.431, 0.14),
                    edgecolor=ACCENT,
                    linewidth=1.1,
                    linestyle=(0, (4, 3)),
                    zorder=8,
                    animated=True,
                    visible=False,
                )
                self.ax.add_patch(self._drag_rect)
            self._drag_rect.set_bounds(left, bottom, width, height)
            self._drag_rect.set_visible(True)
            # Chỉ blit khung chọn đè lên ảnh nền (nhanh hơn nhiều so với draw_idle).
            self._blit_drag_preview()
            return

        if event.inaxes is not self.ax:
            return
        if event.x is None or event.y is None or event.xdata is None or event.ydata is None:
            return
        self._update_crosshair(event)

    def _remove_drag_rect(self) -> None:
        if self._drag_rect is not None:
            try:
                self._drag_rect.remove()
            except Exception:  # noqa: BLE001 - patch đã bị xoá
                pass
            self._drag_rect = None

    def _cancel_drag(self) -> None:
        self._drag_start = None
        self._remove_drag_rect()

    def _on_release(self, event: Any) -> None:
        if self._drag_start is None:
            return
        if event.button not in (None, 1):
            return

        start_px, start_py, start_xdata, start_ydata = self._drag_start
        if event.x is not None and event.y is not None:
            end_px = float(event.x)
            end_py = float(event.y)
            end_xdata, end_ydata = self._data_from_pixel(end_px, end_py)
        else:
            end_px, end_py = start_px, start_py
            end_xdata, end_ydata = start_xdata, start_ydata

        moved = max(abs(end_px - start_px), abs(end_py - start_py))
        had_preview = self._drag_rect is not None
        self._cancel_drag()

        if moved >= _DRAG_THRESHOLD_PX:
            x_left, x_right = sorted((start_xdata, end_xdata))
            y_bottom, y_top = sorted((start_ydata, end_ydata))
            self._zoom_to_range(x_left, x_right, y_bottom, y_top)
        elif had_preview:
            # Xoá khung chọn bằng ảnh nền đã lưu, không cần vẽ lại biểu đồ.
            self._restore_plot_background()

    @staticmethod
    def _expand_span(
        low: float,
        high: float,
        bound_low: float,
        bound_high: float,
        min_span: float,
    ) -> tuple[float, float]:
        """Mở rộng vùng chọn nhỏ hơn mức tối thiểu, vẫn giữ trong giới hạn hiện tại."""

        if high - low >= min_span:
            return low, high
        center = (low + high) / 2.0
        low = center - min_span / 2.0
        high = center + min_span / 2.0
        if low < bound_low:
            high += bound_low - low
            low = bound_low
        if high > bound_high:
            low -= high - bound_high
            high = bound_high
        low = max(low, bound_low)
        high = min(high, bound_high)
        return low, high

    def _zoom_to_range(
        self, left: float, right: float, bottom: float, top: float
    ) -> None:
        """Zoom đồng thời trục thời gian và trục nhiệt độ vào hình chữ nhật đã chọn."""

        x0, x1 = self.ax.get_xlim()
        y0, y1 = self.ax.get_ylim()
        left, right = sorted((left, right))
        bottom, top = sorted((bottom, top))
        left = max(left, x0)
        right = min(right, x1)
        bottom = max(bottom, y0)
        top = min(top, y1)
        if right <= left or top <= bottom:
            return

        # Giữ vùng zoom tối thiểu 1 phút (X) và 1°C (Y) để trục luôn đủ mốc đẹp.
        left, right = self._expand_span(left, right, x0, x1, MIN_ZOOM_SPAN_DAYS)
        bottom, top = self._expand_span(bottom, top, y0, y1, MIN_ZOOM_Y_SPAN)

        self._clear_crosshair(notify=True, restore=False)
        self._background = None
        self._suppress_xlim = True
        try:
            self.ax.set_xlim(left, right)
            self.ax.set_ylim(bottom, top)
        finally:
            self._suppress_xlim = False
        self._refresh_axis_ticks()
        self.canvas.draw_idle()

    def reset_view(self) -> None:
        """Trở về toàn bộ dữ liệu trên cả trục thời gian và trục nhiệt độ."""
        self._cancel_drag()
        self._clear_crosshair(notify=True, restore=False)
        self._background = None
        self._suppress_xlim = True
        try:
            self.ax.set_xlim(*self._full_xlim)
            self.ax.set_ylim(*self._full_ylim)
        finally:
            self._suppress_xlim = False
        self._refresh_axis_ticks()
        self.canvas.draw_idle()

    def _on_resize(self, event: Any) -> None:
        if event.canvas is not self.canvas:
            return
        self._clear_crosshair(notify=True, restore=False)
        self._background = None
        width = getattr(event, "width", None)
        height = getattr(event, "height", None)
        self._refresh_axis_ticks(
            width_px=float(width) if width else None,
            height_px=float(height) if height else None,
        )
        self.canvas.draw_idle()
