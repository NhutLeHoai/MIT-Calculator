from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from openpyxl import Workbook

from core import (
    DataError,
    Dataset,
    calculate_mass,
    count_qualifying_minutes,
    daily_breakdown,
    format_minutes_vn,
    format_vn,
    load_dataset,
    parse_chamber_count,
    parse_coefficient,
    qualifying_mask,
    selected_series_names,
)

ROOT = Path(__file__).resolve().parents[1]
REAL_FILE = ROOT / "Historical data.xlsx"


def make_dataset(values: list[list[float]], start: datetime | None = None, minutes: list[int] | None = None) -> Dataset:
    start = start or datetime(2026, 12, 1, 10, 0, 0)
    if minutes is None:
        minutes = list(range(len(values)))
    times = tuple(start + timedelta(minutes=offset) for offset in minutes)
    names = tuple(f"C{i}" for i in range(1, len(values[0]) + 1))
    return Dataset(
        timestamps=times,
        series_names=names,
        values=np.asarray(values, dtype=float),
        sheet_name="Test",
    )


class CalculationTests(unittest.TestCase):
    def setUp(self) -> None:
        # 3 khoang cuối ở đây là C1, C2, C3.
        self.dataset = make_dataset(
            [
                [70.0, 70.0, 70.0],  # đạt cả n=1,2,3
                [61.0, 60.0, 60.0],  # đạt cả n=1,2,3 (đúng bằng 60)
                [75.0, 75.0, 59.9],  # C3 < 60 -> không đạt n=1, 2, 3
                [40.0, 65.0, 65.0],  # đạt n=1, 2 (C2, C3), không đạt n=3
                [80.0, 59.9, 70.0],  # chỉ đạt n=1 (C3)
            ]
        )

    def test_last_chambers_are_used(self) -> None:
        self.assertEqual(selected_series_names(self.dataset, 1), ("C3",))
        self.assertEqual(selected_series_names(self.dataset, 2), ("C2", "C3"))
        self.assertEqual(selected_series_names(self.dataset, 3), ("C1", "C2", "C3"))

    def test_requires_all_selected_chambers_at_or_above_60(self) -> None:
        self.assertEqual(count_qualifying_minutes(self.dataset, 1), 4)
        self.assertEqual(count_qualifying_minutes(self.dataset, 2), 3)
        self.assertEqual(count_qualifying_minutes(self.dataset, 3), 2)
        mask = qualifying_mask(self.dataset, 3)
        self.assertEqual(mask.tolist(), [True, True, False, False, False])

    def test_row_counting_does_not_fill_time_gaps(self) -> None:
        # 3 dòng đạt, cách nhau bởi khoảng trống 30 phút -> vẫn chỉ tính 3 phút.
        dataset = make_dataset(
            [[70.0], [70.0], [70.0]],
            minutes=[0, 1, 31],
        )
        self.assertEqual(count_qualifying_minutes(dataset, 1), 3)

    def test_mass_formula(self) -> None:
        self.assertAlmostEqual(calculate_mass(2000, 3), 100.0)
        self.assertAlmostEqual(calculate_mass(2000, 4137), 137900.0)
        self.assertAlmostEqual(calculate_mass(1500.5, 10), 250.0833333333, places=6)
        self.assertAlmostEqual(calculate_mass(2000, 0), 0.0)

    def test_invalid_chamber_count(self) -> None:
        with self.assertRaises(ValueError):
            count_qualifying_minutes(self.dataset, 0)
        with self.assertRaises(ValueError):
            count_qualifying_minutes(self.dataset, 4)

    def test_daily_breakdown_by_day_with_missing_day_omitted(self) -> None:
        # Chỉ có dữ liệu ngày 01/12 và 03/12; ngày 02/12 không có dòng nào.
        dataset = make_dataset(
            [
                [70.0, 70.0, 70.0],
                [70.0, 70.0, 70.0],
                [70.0, 70.0, 59.9],
                [70.0, 70.0, 70.0],
                [40.0, 70.0, 70.0],
            ],
            minutes=[0, 1, 2, 48 * 60 - 60, 48 * 60 - 59],
        )
        rows = daily_breakdown(dataset, 3, 2000)
        self.assertEqual([row.day.isoformat() for row in rows], ["2026-12-01", "2026-12-03"])
        self.assertEqual([row.sample_count for row in rows], [3, 2])
        self.assertEqual([row.minutes for row in rows], [2, 1])
        self.assertAlmostEqual(rows[0].mass, 2000 * 2 / 60)
        self.assertAlmostEqual(rows[1].mass, 2000 * 1 / 60)
        self.assertEqual(sum(row.minutes for row in rows), count_qualifying_minutes(dataset, 3))
        self.assertAlmostEqual(sum(row.mass for row in rows), calculate_mass(2000, 3))

    def test_daily_breakdown_zero_minutes_for_day_without_qualifying_rows(self) -> None:
        dataset = make_dataset(
            [[70.0, 70.0], [40.0, 70.0]],
            minutes=[0, 24 * 60],
        )
        rows = daily_breakdown(dataset, 2, 1500)
        self.assertEqual([row.minutes for row in rows], [1, 0])
        self.assertEqual([row.mass for row in rows], [25.0, 0.0])

    def test_real_workbook_baseline(self) -> None:
        if not REAL_FILE.exists():
            self.skipTest("Không có Historical data.xlsx")
        dataset = load_dataset(REAL_FILE)
        self.assertEqual(dataset.sample_count, 4229)
        self.assertEqual(dataset.chamber_count, 11)
        self.assertEqual(dataset.series_names[0], "C1")
        self.assertEqual(dataset.series_names[-1], "C11")
        self.assertEqual(count_qualifying_minutes(dataset, 3), 4137)
        self.assertAlmostEqual(calculate_mass(2000, 4137), 137900.0)

        rows = daily_breakdown(dataset, 3, 2000)
        self.assertEqual(
            [row.day.isoformat() for row in rows],
            [
                "2026-12-01",
                "2026-12-02",
                "2026-12-03",
                "2026-12-04",
                "2026-12-05",
                "2026-12-07",
            ],
        )
        self.assertEqual([row.sample_count for row in rows], [819, 826, 615, 585, 568, 816])
        self.assertEqual([row.minutes for row in rows], [812, 813, 607, 570, 533, 802])
        self.assertEqual(sum(row.minutes for row in rows), 4137)
        self.assertAlmostEqual(sum(row.mass for row in rows), 137900.0)
        self.assertEqual([round(row.mass, 2) for row in rows], [27066.67, 27100.0, 20233.33, 19000.0, 17766.67, 26733.33])


class ParsingAndFormattingTests(unittest.TestCase):
    def test_parse_coefficient(self) -> None:
        self.assertEqual(parse_coefficient("2000"), 2000.0)
        self.assertEqual(parse_coefficient(" 1500,5 "), 1500.5)
        self.assertEqual(parse_coefficient("1500.5"), 1500.5)
        self.assertEqual(parse_coefficient("2.000"), 2000.0)
        self.assertEqual(parse_coefficient("1.500,5"), 1500.5)
        self.assertEqual(parse_coefficient("1.234.567"), 1234567.0)
        for bad in ("", "abc", "0", "-5", "1.2.3", "1,2,3", "nan", "inf"):
            with self.subTest(text=bad), self.assertRaises(ValueError):
                parse_coefficient(bad)

    def test_parse_chamber_count(self) -> None:
        self.assertEqual(parse_chamber_count("3", 11), 3)
        for bad in ("", "0", "12", "2.5", "abc", "-1"):
            with self.subTest(text=bad), self.assertRaises(ValueError):
                parse_chamber_count(bad, 11)

    def test_vietnamese_number_format(self) -> None:
        self.assertEqual(format_minutes_vn(4137), "4.137")
        self.assertEqual(format_vn(137900, 2), "137.900,00")
        self.assertEqual(format_vn(2000, 3, trim=True), "2.000")
        self.assertEqual(format_vn(1500.5, 3, trim=True), "1.500,5")


class LoaderTests(unittest.TestCase):
    def test_loads_first_valid_sheet_and_skips_bad_rows(self) -> None:
        workbook = Workbook()
        cover = workbook.active
        cover.title = "Bìa"
        cover["A1"] = "Báo cáo nhiệt độ"

        data = workbook.create_sheet("Dữ liệu 01")
        data.append(["Báo cáo", None, None, None])
        data.append(["Time", "C1", "C2", "C3"])
        base = datetime(2026, 12, 1, 7, 0, 0)
        data.append([base.strftime("%Y-%m-%d %H:%M:%S"), "61", "60.0", "70"])
        data.append([(base + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"), "50", "60", "59.9"])
        data.append(["không phải thời gian", "70", "70", "70"])
        data.append([(base + timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S"), "60", None, "70"])

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.xlsx"
            workbook.save(path)
            dataset = load_dataset(path)

        self.assertEqual(dataset.sheet_name, "Dữ liệu 01")
        self.assertEqual(dataset.series_names, ("C1", "C2", "C3"))
        self.assertEqual(dataset.sample_count, 2)
        self.assertEqual(dataset.skipped_rows, 2)
        self.assertEqual(dataset.values.tolist(), [[61.0, 60.0, 70.0], [50.0, 60.0, 59.9]])
        self.assertEqual(dataset.timestamps[0], base)

    def test_missing_or_invalid_file_raises_data_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DataError):
                load_dataset(Path(tmp) / "khong_ton_tai.xlsx")

            bad = Path(tmp) / "bad.xlsx"
            workbook = Workbook()
            workbook.active.append(["foo", "bar"])
            workbook.active.append([1, 2])
            workbook.save(bad)
            with self.assertRaises(DataError):
                load_dataset(bad)


if __name__ == "__main__":
    unittest.main()
