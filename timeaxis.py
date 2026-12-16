"""Tính các mốc thời gian 'chẵn' cho trục X, tự thích ứng theo mức zoom."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta

SECONDS_PER_DAY = 86_400

# Các bước chia đẹp, đều chia hết cho ngày (trừ bội số ngày).
CANDIDATE_STEPS_SECONDS: tuple[int, ...] = (
    1,
    2,
    5,
    10,
    15,
    30,
    60,
    120,
    300,
    600,
    900,
    1800,
    3600,
    7200,
    10800,
    21600,
    43200,
    86400,
    2 * 86400,
    7 * 86400,
    14 * 86400,
    28 * 86400,
)

FULL_VIEW_STEP_SECONDS = 6 * 3600
_EPOCH_DATE = date(1970, 1, 1)


def _align_floor_seconds(value: datetime, step_seconds: int) -> datetime:
    """Làm tròn xuống mốc bội số của step (step < 1 ngày và chia hết ngày)."""

    midnight = value.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = value - midnight
    elapsed_us = (elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds
    step_us = step_seconds * 1_000_000
    return midnight + timedelta(seconds=(elapsed_us // step_us) * step_seconds)


def _align_ceil_seconds(value: datetime, step_seconds: int) -> datetime:
    floored = _align_floor_seconds(value, step_seconds)
    return floored if floored == value else floored + timedelta(seconds=step_seconds)


def align_floor(value: datetime, step_seconds: int) -> datetime:
    """Làm tròn thời điểm xuống mốc chẵn gần nhất theo bước cho trước."""

    if step_seconds < SECONDS_PER_DAY:
        return _align_floor_seconds(value, step_seconds)

    days = max(1, step_seconds // SECONDS_PER_DAY)
    day = value.date()
    offset = (day - _EPOCH_DATE).days
    multiple = offset // days
    if date.fromordinal(_EPOCH_DATE.toordinal() + multiple * days) == day:
        return datetime.combine(day, time.min)
    next_day = date.fromordinal(_EPOCH_DATE.toordinal() + (multiple + 1) * days)
    return datetime.combine(next_day, time.min)


def align_ceil(value: datetime, step_seconds: int) -> datetime:
    """Làm tròn thời điểm lên mốc chẵn gần nhất theo bước cho trước."""

    floored = align_floor(value, step_seconds)
    if floored == value:
        return floored
    if step_seconds < SECONDS_PER_DAY:
        return floored + timedelta(seconds=step_seconds)
    days = max(1, step_seconds // SECONDS_PER_DAY)
    return floored + timedelta(days=days)


def generate_ticks(start: datetime, end: datetime, step_seconds: int) -> list[datetime]:
    """Sinh các mốc thời gian nằm trong [start, end], căn theo giờ đồng hồ."""

    if end < start:
        start, end = end, start

    ticks: list[datetime] = []
    if step_seconds < SECONDS_PER_DAY:
        tick = _align_ceil_seconds(start, step_seconds)
        while tick <= end:
            ticks.append(tick)
            tick += timedelta(seconds=step_seconds)
        return ticks

    days = max(1, step_seconds // SECONDS_PER_DAY)
    offset = (start.date() - _EPOCH_DATE).days
    multiple = offset // days
    candidate = datetime.combine(
        date.fromordinal(_EPOCH_DATE.toordinal() + multiple * days), time.min
    )
    if candidate < start:
        multiple += 1
        candidate = datetime.combine(
            date.fromordinal(_EPOCH_DATE.toordinal() + multiple * days), time.min
        )
    while candidate <= end:
        ticks.append(candidate)
        candidate += timedelta(days=days)
    return ticks


def nice_time_ticks(
    start: datetime,
    end: datetime,
    width_px: float,
    force_step_seconds: int | None = None,
) -> tuple[list[datetime], int]:
    """Chọn bước chia đẹp và trả về (danh sách mốc, bước tính bằng giây).

    - Ở mức xem toàn bộ, ưu tiên bước 6 giờ nếu nhãn còn đủ chỗ.
    - Khi zoom, bước được chọn lại để có khoảng 6-16 nhãn, không chồng chữ.
    """

    if end < start:
        start, end = end, start

    width = max(float(width_px), 200.0)
    max_dense_ticks = max(4, int(width / 30.0))

    if force_step_seconds is not None and force_step_seconds > 0:
        forced_ticks = generate_ticks(start, end, force_step_seconds)
        if 2 <= len(forced_ticks) <= max_dense_ticks:
            return forced_ticks, force_step_seconds

    target_ticks = max(6, min(16, int(round(width / 56.0))))

    for step in CANDIDATE_STEPS_SECONDS:
        ticks = generate_ticks(start, end, step)
        if len(ticks) <= target_ticks:
            return ticks, step

    # Dữ liệu trải rất dài: dùng bước lớn nhất hiện có.
    last_step = CANDIDATE_STEPS_SECONDS[-1]
    return generate_ticks(start, end, last_step), last_step


def nice_numeric_ticks(low: float, high: float, target_ticks: int = 8) -> tuple[list[float], float, int]:
    """Chọn mốc số đẹp (bước 1, 2, 5 × 10^k) cho trục tung sau khi zoom.

    Trả về (danh sách mốc, bước, số chữ số thập phân cần hiển thị).
    """

    if high < low:
        low, high = high, low
    if high - low <= 1e-12:
        high = low + 1.0

    span = high - low
    target = max(2, int(target_ticks))
    rough = span / target
    exponent = math.floor(math.log10(rough))
    magnitude = 10.0 ** exponent
    step = magnitude
    for multiple in (1.0, 2.0, 5.0, 10.0):
        step = multiple * magnitude
        if step >= rough * (1.0 - 1e-12):
            break

    decimals = 0
    if step < 1.0:
        decimals = max(0, -int(math.floor(math.log10(step) + 1e-9)))

    first_index = math.ceil(low / step - 1e-9)
    last_index = math.floor(high / step + 1e-9)
    ticks: list[float] = []
    for index in range(first_index, last_index + 1):
        value = round(index * step, decimals + 4)
        if abs(value) < 1e-12:
            value = 0.0
        ticks.append(float(value))
    return ticks, float(step), decimals


def format_numeric_tick(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}°C"


def view_crosses_days(start: datetime, end: datetime) -> bool:
    return start.date() != end.date()


def format_tick_label(tick: datetime, step_seconds: int, multi_day: bool) -> str:
    """Nhãn giờ chẵn; mốc nửa đêm hiển thị thêm ngày khi khung nhìn qua nhiều ngày."""

    if step_seconds >= SECONDS_PER_DAY:
        return f"{tick:%d/%m}\n{tick:%H:%M}"

    if step_seconds >= 60:
        time_text = f"{tick:%H:%M}"
    else:
        time_text = f"{tick:%H:%M:%S}"

    if multi_day:
        # Mọi nhãn giờ nằm cùng một dòng; ngày chỉ hiện phía trên mốc nửa đêm.
        if tick.hour == 0 and tick.minute == 0 and tick.second == 0:
            return f"{tick:%d/%m}\n{time_text}"
        return f"\n{time_text}"
    return time_text
