from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from timeaxis import (
    CANDIDATE_STEPS_SECONDS,
    FULL_VIEW_STEP_SECONDS,
    align_ceil,
    align_floor,
    format_numeric_tick,
    format_tick_label,
    generate_ticks,
    nice_numeric_ticks,
    nice_time_ticks,
)


class TimeAxisTests(unittest.TestCase):
    def test_align_floor_and_ceil_to_six_hours(self) -> None:
        value = datetime(2026, 12, 1, 7, 10, 28)
        self.assertEqual(align_floor(value, FULL_VIEW_STEP_SECONDS), datetime(2026, 12, 1, 6, 0))
        self.assertEqual(align_ceil(value, FULL_VIEW_STEP_SECONDS), datetime(2026, 12, 1, 12, 0))
        exact = datetime(2026, 12, 1, 12, 0)
        self.assertEqual(align_floor(exact, FULL_VIEW_STEP_SECONDS), exact)
        self.assertEqual(align_ceil(exact, FULL_VIEW_STEP_SECONDS), exact)

    def test_full_view_uses_even_six_hour_ticks(self) -> None:
        start = datetime(2026, 12, 1, 6, 0)
        end = datetime(2026, 12, 8, 0, 0)
        ticks, step = nice_time_ticks(
            start, end, width_px=1000, force_step_seconds=FULL_VIEW_STEP_SECONDS
        )
        self.assertEqual(step, 6 * 3600)
        self.assertEqual(ticks[0], start)
        self.assertEqual(ticks[-1], end)
        self.assertEqual(len(ticks), 28)
        for tick in ticks:
            self.assertEqual(tick.minute, 0)
            self.assertEqual(tick.second, 0)
            self.assertEqual(tick.hour % 6, 0)
        self.assertIn(datetime(2026, 12, 2, 0, 0), ticks)
        self.assertIn(datetime(2026, 12, 2, 6, 0), ticks)
        self.assertIn(datetime(2026, 12, 2, 12, 0), ticks)
        self.assertIn(datetime(2026, 12, 2, 18, 0), ticks)

    def test_full_view_falls_back_to_coarser_step_when_too_narrow(self) -> None:
        start = datetime(2026, 12, 1, 6, 0)
        end = datetime(2026, 12, 8, 0, 0)
        ticks, step = nice_time_ticks(start, end, width_px=500, force_step_seconds=6 * 3600)
        self.assertGreaterEqual(step, 12 * 3600)
        self.assertLessEqual(len(ticks), 10)
        for tick in ticks:
            self.assertEqual(tick.hour % 6, 0)
            self.assertEqual(tick.minute, 0)

    def test_zoom_picks_sensible_even_steps(self) -> None:
        cases = [
            (timedelta(hours=6), 30 * 60),
            (timedelta(hours=24), 2 * 3600),
            (timedelta(days=3), 6 * 3600),
            (timedelta(hours=1), 5 * 60),
            (timedelta(minutes=10), 60),
        ]
        start = datetime(2026, 12, 2, 8, 13, 27)
        for span, expected_step in cases:
            with self.subTest(span=span):
                end = start + span
                ticks, step = nice_time_ticks(start, end, width_px=1000)
                self.assertEqual(step, expected_step)
                self.assertGreaterEqual(len(ticks), 2)
                self.assertLessEqual(len(ticks), 16)
                self.assertTrue(all(start <= tick <= end for tick in ticks))
                self.assertTrue(all(tick.second == 0 and tick.microsecond == 0 for tick in ticks))
                if step < 3600:
                    minutes = step // 60
                    self.assertTrue(all(tick.minute % minutes == 0 for tick in ticks))
                else:
                    hours = step // 3600
                    self.assertTrue(all(tick.hour % hours == 0 for tick in ticks))

    def test_ticks_are_strictly_inside_the_view(self) -> None:
        start = datetime(2026, 12, 1, 7, 10, 28)
        end = datetime(2026, 12, 7, 21, 19, 5)
        ticks, step = nice_time_ticks(start, end, width_px=1000)
        self.assertIn(step, CANDIDATE_STEPS_SECONDS)
        self.assertTrue(all(start <= tick <= end for tick in ticks))
        self.assertEqual(ticks, sorted(set(ticks)))
        self.assertLessEqual(len(ticks), 16)

    def test_tiny_zoom_uses_second_level_ticks(self) -> None:
        start = datetime(2026, 12, 2, 8, 0, 0)
        end = datetime(2026, 12, 2, 8, 0, 30)
        ticks, step = nice_time_ticks(start, end, width_px=1000)
        self.assertLess(step, 60)
        self.assertGreaterEqual(len(ticks), 2)
        self.assertTrue(all(tick.second % step == 0 for tick in ticks))

    def test_generate_ticks_day_step(self) -> None:
        ticks = generate_ticks(
            datetime(2026, 12, 1, 7, 0), datetime(2026, 12, 4, 0, 0), 2 * 86400
        )
        # Mốc 2 ngày tính từ 01/01/1970; chỉ kiểm tra tính chẵn và nằm trong khoảng.
        self.assertTrue(all(tick.hour == 0 and tick.minute == 0 for tick in ticks))
        self.assertTrue(all(datetime(2026, 12, 1, 7, 0) <= tick <= datetime(2026, 12, 4) for tick in ticks))
        for first, second in zip(ticks, ticks[1:]):
            self.assertEqual(second - first, timedelta(days=2))

    def test_numeric_ticks_full_and_zoomed_ranges(self) -> None:
        ticks, step, decimals = nice_numeric_ticks(20.0, 100.0, target_ticks=9)
        self.assertEqual(step, 10.0)
        self.assertEqual(decimals, 0)
        self.assertEqual(ticks, [20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0])

        ticks, step, decimals = nice_numeric_ticks(55.0, 70.0, target_ticks=8)
        self.assertEqual(step, 2.0)
        self.assertEqual(decimals, 0)
        self.assertEqual(ticks, [56.0, 58.0, 60.0, 62.0, 64.0, 66.0, 68.0, 70.0])

        ticks, step, decimals = nice_numeric_ticks(59.5, 60.5, target_ticks=8)
        self.assertEqual(step, 0.2)
        self.assertEqual(decimals, 1)
        self.assertEqual(ticks, [59.6, 59.8, 60.0, 60.2, 60.4])

        ticks, step, decimals = nice_numeric_ticks(60.0, 60.3, target_ticks=8)
        self.assertEqual(step, 0.05)
        self.assertEqual(decimals, 2)
        self.assertEqual(ticks[0], 60.0)
        self.assertEqual(ticks[-1], 60.3)
        self.assertTrue(all(60.0 <= tick <= 60.3 for tick in ticks))

        self.assertEqual(format_numeric_tick(60.2, 1), "60.2°C")
        self.assertEqual(format_numeric_tick(60, 0), "60°C")

    def test_tick_labels(self) -> None:
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 6, 0), 6 * 3600, True), "\n06:00"
        )
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 0, 0), 6 * 3600, True), "02/12\n00:00"
        )
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 0, 0), 6 * 3600, False), "00:00"
        )
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 0, 0), 86400, True), "02/12\n00:00"
        )
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 7, 10, 5), 5, True), "\n07:10:05"
        )
        self.assertEqual(
            format_tick_label(datetime(2026, 12, 2, 7, 10, 5), 5, False), "07:10:05"
        )


if __name__ == "__main__":
    unittest.main()
