import asyncio
import json
import unittest
from aiohttp import web
from test_scheduler_worker import load_functions


class ManualReservationTests(unittest.TestCase):
    def test_two_requests_before_worker_runs_reserve_only_one_scan(self):
        async def scenario():
            calls = []
            tasks = []
            async def scan(*args, **kwargs):
                calls.append((args, kwargs))
            class Tasks:
                @staticmethod
                def create_task(coro):
                    tasks.append(coro)
            class Request:
                async def json(self):
                    return {'domain': 'example.com', 'keywords': ['one']}
            ns = load_functions(['scan_handler'], {
                'is_scanning': False, 'is_background_scheduled_scan': False,
                'stop_requested': False, 'current_scan_status': {},
                'DEFAULT_MAX_RESULTS': 30, 'web': web, 'asyncio': Tasks,
                'execute_scan_background': scan,
            })
            try:
                first = json.loads((await ns['scan_handler'](Request())).text)
                second = json.loads((await ns['scan_handler'](Request())).text)
                self.assertTrue(first['success'])
                self.assertFalse(second['success'])
                self.assertTrue(ns['is_scanning'])
                self.assertEqual(len(tasks), 1)
                self.assertIsNone(ns['current_scan_status']['started_at'])
                self.assertEqual(ns['current_scan_status']['scan_state'], 'queued')
                await tasks[0]
            finally:
                for coro in tasks:
                    coro.close()
        asyncio.run(scenario())


class ActualStartTests(unittest.TestCase):
    def run_waiting_scan(self, close_window=False, stop=False):
        from datetime import datetime
        from types import SimpleNamespace
        from seo_rank_tracker.scheduling import UTC, in_window
        async def scenario():
            entered, release = asyncio.Event(), asyncio.Event()
            started, messages = [], []
            now = datetime(2026, 10, 9, 2, 59, tzinfo=UTC)
            class Tracker:
                def __init__(self, **kwargs): pass
                async def run_scan(self, on_progress, should_stop, on_acquired=None):
                    entered.set()
                    await release.wait()
                    if should_stop():
                        return []
                    if on_acquired and await on_acquired() is False:
                        return []
                    return [SimpleNamespace(title='', found=False)]
            class Storage:
                def get_keywords(self, domain): return []
                def save_keywords(self, *args): pass
                def save_run_results(self, **kwargs): pass
            async def broadcast(message): messages.append(dict(message))
            ns = load_functions(['execute_scan_background'], {
                'DEFAULT_MAX_RESULTS': 30, 'DEFAULT_DELAY_SECONDS': 1,
                'datetime': datetime, 'UTC': UTC, 'in_window': in_window,
                'get_engine': lambda name: SimpleNamespace(display_name=name),
                'SeoRankTracker': Tracker, 'storage': Storage(),
                'broadcast_ws': broadcast, 'asyncio': asyncio,
                'is_scanning': False, 'stop_requested': False,
            })
            task = asyncio.create_task(ns['execute_scan_background'](
                'example.com', 'google', 'desktop', 'tr', 'tr', ['one'],
                scheduled_settings={'window_enabled': True, 'window_start': '02:00',
                                    'window_end': '06:00', 'timezone': 'Europe/Istanbul'},
                clock=lambda: now, on_started=lambda: started.append(now)))
            try:
                await entered.wait()
                self.assertEqual(started, [], 'queued scans must not record an actual start')
                self.assertIsNone(ns['current_scan_status']['started_at'])
                self.assertEqual(ns['current_scan_status']['scan_state'], 'queued')
                self.assertNotIn('start', [m['type'] for m in messages])
                if close_window:
                    now = datetime(2026, 10, 9, 3, tzinfo=UTC)
                if stop:
                    ns['stop_requested'] = True
                release.set()
                result = await task
                if close_window or stop:
                    self.assertEqual(started, [])
                    self.assertEqual(result['outcome'], 'stopped' if stop else 'paused_window')
                else:
                    self.assertEqual(started, [now])
                    self.assertEqual(result['outcome'], 'completed')
                    self.assertEqual([m['type'] for m in messages].count('start'), 1)
                self.assertFalse(ns['is_scanning'])
                self.assertEqual(ns['current_scan_status']['scan_state'], 'idle')
            finally:
                release.set()
                await task
        asyncio.run(scenario())

    def test_reserved_stop_before_worker_start_is_preserved(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        class Tracker:
            def __init__(self, **kwargs):
                raise AssertionError('stopped reservation must not construct tracker')
        class Storage:
            def get_keywords(self, domain): return []
            def save_keywords(self, *args): pass
        async def broadcast(*args): pass
        ns = load_functions(['execute_scan_background'], {
            'DEFAULT_MAX_RESULTS': 30, 'DEFAULT_DELAY_SECONDS': 1,
            'datetime': datetime, 'UTC': timezone.utc, 'asyncio': asyncio,
            'storage': Storage(), 'broadcast_ws': broadcast, 'SeoRankTracker': Tracker,
            'is_scanning': True, 'stop_requested': True,
        })
        result = asyncio.run(ns['execute_scan_background'](
            'example.com', 'google', 'desktop', 'tr', 'tr', ['one'], reserved=True))
        self.assertEqual(result['outcome'], 'stopped')
        self.assertFalse(ns['is_scanning'])
        self.assertIsNone(ns['current_scan_status']['started_at'])

    def test_actual_start_is_after_shared_acquisition(self):
        self.run_waiting_scan()

    def test_window_closing_while_waiting_never_reports_start(self):
        self.run_waiting_scan(close_window=True)

    def test_stop_while_waiting_never_reports_start(self):
        self.run_waiting_scan(stop=True)
