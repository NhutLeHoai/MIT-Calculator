"""Đọc dữ liệu lịch sử và tính toán số phút / khối lượng đạt yêu cầu."""

from __future__ import annotations

import math
import re
import warnings
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

SAMPLE_INTERVAL_SECONDS = 60
THRESHOLD_C = 60.0
PERIOD_MINUTES = 60.0

_CHAMBER_RE = re.compile(r"^C(\d+)$", re.IGNORECASE)
_MAX_HEADER_SCAN_ROWS = 20


class DataError(Exception):
    """Lỗi cấu trúc hoặc nội dung file dữ liệu."""


@dataclass(frozen=True)
class Dataset:
    """Dữ liệu hợp lệ đã được sắp xếp theo thời gian."""

    timestamps: tuple[datetime, ...]
    series_names: tuple[str, ...]
    values: np.ndarray  # shape: (số mẫu, số khoang)
    sheet_name: str
    skipped_rows: int = 0
    source: str = ""

    def __post_init__(self) -> None:
        if self.values.ndim != 2:
            raise ValueError("values phải là mảng 2 chiều")
        if self.values.shape != (len(self.timestamps), len(self.series_names)):
            raise ValueError("Kích thước dữ liệu không khớp với thời gian / tên khoang")

    @property
    def sample_count(self) -> int:
        return len(self.timestamps)

    @property
    def chamber_count(self) -> int:
        return len(self.series_names)


def _clean_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _match_header(row: tuple[Any, ...]) -> tuple[int, list[tuple[int, int]]] | None:
    """Tìm cột thời gian và các cột C1, C2... trong một dòng tiêu đề."""

    time_index: int | None = None
    chambers: list[tuple[int, int]] = []

    for index, cell in enumerate(row):
        text = _clean_text(cell)
        if not text:
            continue
        if text.casefold() == "time" and time_index is None:
            time_index = index
            continue
        match = _CHAMBER_RE.fullmatch(text)
        if match:
            chambers.append((int(match.group(1)), index))

    if time_index is None or not chambers:
        return None

    # Loại bỏ cột trùng số hiệu, giữ cột xuất hiện đầu tiên; sắp xếp theo số khoang.
    seen: set[int] = set()
    unique: list[tuple[int, int]] = []
    for number, col_index in sorted(chambers, key=lambda item: item[0]):
        if number not in seen:
            seen.add(number)
            unique.append((number, col_index))
    return time_index, unique


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        try:
            parsed = from_excel(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return parsed.replace(tzinfo=None) if isinstance(parsed, datetime) else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed
    return None


def _parse_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        text = value.strip().replace(",", ".")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _read_sheet(ws: Any) -> tuple[list[datetime], list[str], list[list[float]], int] | None:
    header: tuple[int, list[tuple[int, int]]] | None = None
    timestamps: list[datetime] = []
    rows: list[list[float]] = []
    skipped = 0
    required_index = 0

    for row_number, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if header is None:
            if row_number > _MAX_HEADER_SCAN_ROWS:
                return None
            matched = _match_header(row)
            if matched is not None:
                header = matched
                required_index = max(matched[0], max(col for _, col in matched[1]))
            continue

        if row is None or all(cell is None or (isinstance(cell, str) and not cell.strip()) for cell in row):
            continue

        # Một số file có cột thừa không liên quan sau C11; chỉ cần đủ các cột đã nhận diện.
        if len(row) <= required_index:
            skipped += 1
            continue

        time_index, chambers = header
        timestamp = _parse_timestamp(row[time_index])
        values: list[float] = []
        for _, col_index in chambers:
            number = _parse_float(row[col_index])
            if number is None:
                break
            values.append(number)

        if timestamp is None or len(values) != len(chambers):
            skipped += 1
            continue

        timestamps.append(timestamp)
        rows.append(values)

    if header is None or not timestamps:
        return None

    _, chambers = header
    series_names = [f"C{number}" for number, _ in chambers]
    return timestamps, series_names, rows, skipped


def load_dataset(path: str | Path) -> Dataset:
    """Đọc sheet đầu tiên có bảng dữ liệu hợp lệ (Time + C1..Cn)."""

    file_path = Path(path)
    if not file_path.exists():
        raise DataError(f"Không tìm thấy file dữ liệu: {file_path}")
    if not file_path.is_file():
        raise DataError(f"Đường dẫn không phải là file: {file_path}")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            workbook = load_workbook(file_path, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - hiển thị lỗi thân thiện trên UI
        raise DataError(f"Không thể mở file Excel: {exc}") from exc

    try:
        for ws in workbook.worksheets:
            parsed = _read_sheet(ws)
            if parsed is None:
                continue
            timestamps, names, rows, skipped = parsed
            order = sorted(range(len(timestamps)), key=lambda i: timestamps[i])
            sorted_times = tuple(timestamps[i] for i in order)
            values = np.asarray([rows[i] for i in order], dtype=float)
            return Dataset(
                timestamps=sorted_times,
                series_names=tuple(names),
                values=values,
                sheet_name=ws.title,
                skipped_rows=skipped,
                source=str(file_path),
            )
    finally:
        workbook.close()

    raise DataError(
        "Không tìm thấy bảng dữ liệu hợp lệ. File cần có dòng tiêu đề gồm cột "
        "'Time' và các cột 'C1', 'C2'... cùng ít nhất một dòng giá trị."
    )


def validate_chamber_count(dataset: Dataset, chamber_count: int) -> int:
    if isinstance(chamber_count, bool) or not isinstance(chamber_count, (int, np.integer)):
        raise ValueError("Số khoang yêu cầu phải là số nguyên.")
    count = int(chamber_count)
    if count < 1 or count > dataset.chamber_count:
        raise ValueError(f"Số khoang yêu cầu phải từ 1 đến {dataset.chamber_count}.")
    return count


def selected_series_names(dataset: Dataset, chamber_count: int) -> tuple[str, ...]:
    """Tên các khoang cuối được xét, ví dụ n=3 -> (C9, C10, C11)."""

    count = validate_chamber_count(dataset, chamber_count)
    return dataset.series_names[-count:]


def qualifying_mask(dataset: Dataset, chamber_count: int, threshold: float = THRESHOLD_C) -> np.ndarray:
    """Mảng bool: mẫu đạt khi TẤT CẢ n khoang cuối đều >= ngưỡng."""

    count = validate_chamber_count(dataset, chamber_count)
    selected = dataset.values[:, -count:]
    return np.all(selected >= float(threshold), axis=1)


def count_qualifying_minutes(dataset: Dataset, chamber_count: int, threshold: float = THRESHOLD_C) -> int:
    """Cách A: mỗi dòng dữ liệu đạt điều kiện được tính đúng 1 phút."""

    return int(np.count_nonzero(qualifying_mask(dataset, chamber_count, threshold)))


@dataclass(frozen=True)
class DailyResult:
    """Kết quả của một ngày có dữ liệu."""

    day: date
    sample_count: int
    minutes: int
    mass: float


def daily_breakdown(
    dataset: Dataset,
    chamber_count: int,
    coefficient: float,
    threshold: float = THRESHOLD_C,
) -> list[DailyResult]:
    """Tính số phút và khối lượng riêng cho từng ngày có dữ liệu.

    Chỉ gồm những ngày xuất hiện trong dữ liệu; ngày không có dòng nào không được tính.
    """

    mask = qualifying_mask(dataset, chamber_count, threshold)
    samples_by_day: dict[date, int] = {}
    minutes_by_day: dict[date, int] = {}

    for timestamp, qualifies in zip(dataset.timestamps, mask):
        day = timestamp.date()
        samples_by_day[day] = samples_by_day.get(day, 0) + 1
        if qualifies:
            minutes_by_day[day] = minutes_by_day.get(day, 0) + 1

    results: list[DailyResult] = []
    for day in sorted(samples_by_day):
        minutes = minutes_by_day.get(day, 0)
        results.append(
            DailyResult(
                day=day,
                sample_count=samples_by_day[day],
                minutes=minutes,
                mass=calculate_mass(coefficient, minutes),
            )
        )
    return results


def calculate_mass(coefficient: float, minutes: int, period_minutes: float = PERIOD_MINUTES) -> float:
    """Khối lượng = Hệ số * Số phút đạt yêu cầu / 60."""

    if isinstance(coefficient, bool) or not math.isfinite(float(coefficient)):
        raise ValueError("Hệ số phải là một số hữu hạn.")
    if float(coefficient) < 0:
        raise ValueError("Hệ số không được âm.")
    if period_minutes <= 0:
        raise ValueError("Khoảng thời gian quy đổi phải lớn hơn 0.")
    return float(coefficient) * int(minutes) / float(period_minutes)


def parse_coefficient(text: str) -> float:
    """Đọc hệ số theo cách viết Việt Nam: 2.000 = 2000; 1.500,5 = 1500,5."""

    cleaned = text.strip().replace(" ", "").replace("_", "")
    if not cleaned:
        raise ValueError("Vui lòng nhập hệ số.")

    invalid_message = "Hệ số không hợp lệ. Ví dụ hợp lệ: 2000 hoặc 1.500,5."
    if "," in cleaned:
        if re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+,\d+", cleaned):  # 1.500,5
            normalized = cleaned.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"[+-]?\d+,\d+", cleaned):  # 1500,5
            normalized = cleaned.replace(",", ".")
        else:
            raise ValueError(invalid_message)
    elif re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+", cleaned):  # 2.000
        normalized = cleaned.replace(".", "")
    elif cleaned.count(".") <= 1:
        normalized = cleaned
    else:
        raise ValueError(invalid_message)

    try:
        value = float(normalized)
    except ValueError as exc:
        raise ValueError("Hệ số phải là một số. Ví dụ: 2000.") from exc
    if not math.isfinite(value):
        raise ValueError("Hệ số phải là một số hữu hạn.")
    if value <= 0:
        raise ValueError("Hệ số phải lớn hơn 0.")
    return value


def parse_chamber_count(text: str, max_count: int) -> int:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Vui lòng nhập số khoang yêu cầu.")
    try:
        value = int(cleaned)
    except ValueError as exc:
        raise ValueError("Số khoang yêu cầu phải là số nguyên.") from exc
    if value < 1 or value > max_count:
        raise ValueError(f"Số khoang yêu cầu phải từ 1 đến {max_count}.")
    return value


def format_vn(value: float, decimals: int = 2, trim: bool = False) -> str:
    """Định dạng số kiểu Việt Nam: 1.234,56."""

    text = f"{float(value):,.{decimals}f}"
    text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
    if trim and "," in text:
        text = text.rstrip("0").rstrip(",")
    return text


def format_minutes_vn(minutes: int) -> str:
    return f"{int(minutes):,}".replace(",", ".")
