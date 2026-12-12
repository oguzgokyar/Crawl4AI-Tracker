import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class SchedulingTests(unittest.TestCase):
    def test_fixed_activation_is_future_istanbul_slot(self):
        from seo_rank_tracker.scheduling import normalize_settings, next_due
        now = datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
        sched = normalize_settings({'schedule_mode': 'fixed_time', 'enabled': True})
        self.assertEqual(next_due(sched, now).isoformat(), '2026-10-09T00:00:00+00:00')


class SettingsTests(unittest.TestCase):
    def test_validation_and_interval_compatibility(self):
        from seo_rank_tracker.scheduling import normalize_settings, next_due
        for data in [{'run_time':'25:00'}, {'timezone':'Bad/Zone'}, {'weekdays':[]},
                     {'weekdays':[True]}, {'interval_hours':0}, {'schedule_mode':'bad'},
                     {'schedule_mode':'fixed_time','run_time':'12:00','window_enabled':True}]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                normalize_settings(data)
        now = datetime(2026,10,8,12,tzinfo=timezone.utc)
        self.assertEqual(next_due(normalize_settings({}), now), now)
        s = normalize_settings({'last_run':'2026-10-08 10:00:00','interval_hours':6})
        self.assertEqual(next_due(s, now).isoformat(), '2026-10-08T16:00:00+00:00')

    def test_weekdays_dst_and_wrapping_window(self):
        from seo_rank_tracker.scheduling import normalize_settings, next_due, in_window
        s = normalize_settings({'schedule_mode':'fixed_time','weekdays':[0]})
        self.assertEqual(next_due(s,datetime(2026,10,8,12,tzinfo=timezone.utc)).day,12)
        s = normalize_settings({'schedule_mode':'fixed_time','timezone':'Europe/Berlin','run_time':'02:30'})
        # Spring gap skipped, autumn overlap executed once (first fold).
        self.assertEqual(next_due(s,datetime(2026,3,28,23,tzinfo=timezone.utc)).isoformat(),'2026-03-30T00:30:00+00:00')
        self.assertEqual(next_due(s,datetime(2026,10,24,23,tzinfo=timezone.utc)).isoformat(),'2026-10-25T00:30:00+00:00')
        s = normalize_settings({'window_enabled':True,'window_start':'22:00','window_end':'06:00'})
        self.assertTrue(in_window(s,datetime(2026,10,8,22,tzinfo=timezone.utc)))
        self.assertFalse(in_window(s,datetime(2026,10,9,3,tzinfo=timezone.utc)))