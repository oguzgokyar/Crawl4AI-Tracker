"""Load the real StorageManager without initializing the production DB/browser imports."""
import ast
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def load_storage():
    path = Path(__file__).resolve().parents[1] / 'storage.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    tree.body = [n for n in tree.body if not isinstance(n, ast.ImportFrom) or n.level == 0]
    dummy_db = type('DummySqlite', (), {'get_keywords': staticmethod(lambda d: [])})()
    namespace = {'__file__': str(path), 'DEFAULT_MAX_RESULTS': 30, 'KeywordRankResult': object, 'sqlite_storage': dummy_db}
    from seo_rank_tracker import scheduling
    namespace.update({k: getattr(scheduling, k) for k in dir(scheduling) if not k.startswith('__')})
    exec(compile(tree, str(path), 'exec'), namespace)
    return namespace['StorageManager']


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = load_storage()(self.temp.name)
        self.now = datetime(2026,10,8,12,tzinfo=timezone.utc)

    def test_settings_persist_and_runtime_fields_are_protected(self):
        self.assertTrue(self.storage.save_schedule('example.com', {'enabled':True,'schedule_mode':'fixed_time','last_run':'forged'}, now=self.now))
        result = load_storage()(self.temp.name).get_schedule('example.com', now=self.now)
        self.assertEqual(result['next_run'],'2026-10-09T00:00:00+00:00')
        self.assertIsNone(result['last_run'])
        self.assertTrue(result['window_enabled'])
        with self.assertRaises(ValueError):
            self.storage.save_schedule('example.com', {'run_time':'99:00'}, now=self.now)
        self.assertEqual(self.storage.get_schedule('example.com',now=self.now)['run_time'],'03:00')

    def test_atomic_claim_deduplicates_ticks_and_restart(self):
        self.storage.save_schedule('example.com',{'enabled':True},now=self.now)
        slot = self.storage.get_schedule('example.com',now=self.now)['next_run']
        def claim(_):
            return self.storage.claim_schedule('example.com',slot,now=self.now)
        with ThreadPoolExecutor(max_workers=6) as pool:
            claims = list(pool.map(claim,range(12)))
        self.assertEqual(sum(c is not None for c in claims),1)
        token = next(c for c in claims if c)
        self.assertIsNone(load_storage()(self.temp.name).claim_schedule('example.com',slot,now=self.now))
        self.storage.finish_schedule('example.com',token,{'outcome':'failed','error':'start failed'},now=self.now)
        result = self.storage.get_schedule('example.com',now=self.now)
        self.assertIsNone(result['last_run'])
        self.assertEqual(result['outcome'],'failed')
        self.assertEqual(result['next_run'],'2026-10-09T12:00:00+00:00')

    def test_missed_fixed_slot_skips_backlog_outside_window(self):
        self.storage.save_schedule('example.com',{'enabled':True,'schedule_mode':'fixed_time'},now=self.now)
        later = datetime(2026,10,10,12,tzinfo=timezone.utc)
        result = self.storage.prepare_schedule('example.com',now=later)
        self.assertEqual(result['next_run'],'2026-10-11T00:00:00+00:00')
        self.assertEqual(result['outcome'],'missed')

    def test_window_checkpoint_is_persistent_and_resumes_next_window(self):
        self.storage.save_schedule('example.com',{'enabled':True,'schedule_mode':'fixed_time'},now=self.now)
        due = datetime(2026,10,9,0,tzinfo=timezone.utc)
        token = self.storage.claim_schedule('example.com','2026-10-09T00:00:00+00:00',now=due)
        closed = datetime(2026,10,9,3,tzinfo=timezone.utc)
        self.storage.finish_schedule('example.com',token,{'outcome':'paused_window','remaining_keywords':['two']},now=closed)
        s = load_storage()(self.temp.name).get_schedule('example.com',now=closed)
        self.assertEqual(s['remaining_keywords'],['two'])
        self.assertEqual(s['next_run'],'2026-10-09T23:00:00+00:00')
        self.assertIsNone(self.storage.claim_schedule('example.com',s['next_run'],now=closed))
        resume = datetime(2026,10,9,23,tzinfo=timezone.utc)
        token = self.storage.claim_schedule('example.com',s['next_run'],now=resume)
        self.assertIsNotNone(token)
        self.storage.finish_schedule('example.com',token,{'outcome':'completed'},now=resume)

    def test_claim_is_not_actual_start_and_checkpoint_preserves_phase(self):
        self.storage.save_schedule('example.com',{'enabled':True},now=self.now)
        slot=self.storage.get_schedule('example.com',now=self.now)['next_run']
        token=self.storage.claim_schedule('example.com',slot,now=self.now)
        self.assertIsNone(self.storage.get_schedule('example.com',now=self.now)['started_at'])
        self.assertEqual(self.storage.get_schedule('example.com',now=self.now)['outcome'],'waiting')
        self.storage.mark_schedule_started('example.com',token,now=self.now)
        phase={'engine':'google','device':'mobile','location':'tr','language':'tr'}
        self.storage.finish_schedule('example.com',token,{'outcome':'paused_window','remaining_keywords':['two'],'resume_context':phase},now=self.now)
        self.storage.save_schedule('example.com',{'engine':'bing','device':'desktop'},now=self.now)
        self.assertEqual(self.storage.get_schedule('example.com',now=self.now)['resume_context'],phase)

    def test_restart_recovers_interrupted_claim_without_duplicate_slot(self):
        self.storage.save_schedule('example.com',{'enabled':True},now=self.now)
        slot=self.storage.get_schedule('example.com',now=self.now)['next_run']
        token=self.storage.claim_schedule('example.com',slot,now=self.now)
        token['lock'].close() # OS releases lock on process exit
        s=self.storage.prepare_schedule('example.com',now=self.now)
        self.assertEqual(s['outcome'],'interrupted')
        self.assertIsNone(self.storage.claim_schedule('example.com',slot,now=self.now))

    def test_old_slot_not_caught_up_on_unselected_day(self):
        self.storage.save_schedule('example.com',{'enabled':True,'schedule_mode':'fixed_time','weekdays':[4]},now=self.now)
        saturday=datetime(2026,10,10,0,tzinfo=timezone.utc)
        s=self.storage.prepare_schedule('example.com',now=saturday)
        self.assertEqual(s['outcome'],'missed')
        self.assertEqual(s['next_run'],'2026-10-16T00:00:00+00:00')

    def test_wrapping_window_allows_previous_evening_slot_before_close(self):
        self.storage.save_schedule('example.com',{'enabled':True,'schedule_mode':'fixed_time','run_time':'23:00','window_start':'22:00','window_end':'06:00','weekdays':[3]},now=self.now)
        after_midnight=datetime(2026,10,8,22,tzinfo=timezone.utc) # Friday 01:00 local
        s=self.storage.prepare_schedule('example.com',now=after_midnight)
        self.assertEqual(s['next_run'],'2026-10-08T20:00:00+00:00')
        token=self.storage.claim_schedule('example.com',s['next_run'],now=after_midnight)
        self.assertIsNotNone(token)
        self.storage.finish_schedule('example.com',token,{'outcome':'completed'},now=after_midnight)