import ast
import asyncio
import json
import unittest
from pathlib import Path
from datetime import datetime, timezone
import test_schedule_storage


def load_functions(names, namespace):
    path = Path(__file__).resolve().parents[1] / 'dashboard.py'
    tree = ast.parse(path.read_text())
    tree.body = [n for n in tree.body if isinstance(n, (ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
    exec(compile(tree,str(path),'exec'),namespace)
    return namespace


class SchedulerTests(unittest.TestCase):
    setUp = test_schedule_storage.StorageTests.setUp
    def test_tick_defers_fixed_runs_and_reports_failure(self):
        calls=[]
        async def scan(*args,**kwargs):
            calls.append(args)
            return {'outcome':'failed','error':'browser unavailable'}
        ns = load_functions(['scheduler_tick'],{'storage':self.storage,'is_scanning':False,
            'paused_scan_context':None,'execute_scan_background':scan,'datetime':datetime,'UTC':timezone.utc})
        self.storage.get_keywords = lambda domain: ['one']
        self.storage.save_schedule('example.com',{'enabled':True,'schedule_mode':'fixed_time'},now=self.now)
        asyncio.run(ns['scheduler_tick'](now=self.now))
        self.assertEqual(calls,[])
        due = datetime(2026,10,9,0,tzinfo=timezone.utc)
        asyncio.run(ns['scheduler_tick'](now=due))
        asyncio.run(ns['scheduler_tick'](now=due))
        self.assertEqual(len(calls),1)
        s=self.storage.get_schedule('example.com',now=due)
        self.assertEqual(s['outcome'],'failed')
        self.assertIsNone(s['last_run'])
        self.assertFalse(ns['is_background_scheduled_scan'])

    def test_api_validation_status_and_readback(self):
        from aiohttp import web
        ns=load_functions(['save_schedule_handler','get_schedule_handler'],{'storage':self.storage,'web':web})
        class Request:
            match_info={'domain':'example.com'}
            async def json(self): return self.data
        r=Request(); r.data={'run_time':'99:00'}
        response=asyncio.run(ns['save_schedule_handler'](r))
        self.assertEqual(response.status,400)
        r.data={'enabled':True,'schedule_mode':'fixed_time'}
        response=asyncio.run(ns['save_schedule_handler'](r))
        self.assertEqual(response.status,200)
        saved=json.loads(response.text)['schedule']
        loaded=json.loads(asyncio.run(ns['get_schedule_handler'](r)).text)
        self.assertEqual(saved,loaded)
        self.assertTrue(loaded['next_run'])


class ScanCheckpointTests(unittest.TestCase):
    def test_closed_window_does_not_acquire_tracker_or_report_started(self):
        from seo_rank_tracker.scheduling import in_window, UTC
        calls=[]
        ns=load_functions(['execute_scan_background'],{'DEFAULT_MAX_RESULTS':30,'DEFAULT_DELAY_SECONDS':1,
            'datetime':datetime,'in_window':in_window,'UTC':UTC})
        result=asyncio.run(ns['execute_scan_background']('example.com','google','desktop','tr','tr',['one'],
            scheduled_settings={'window_enabled':True,'window_start':'02:00','window_end':'06:00','timezone':'Europe/Istanbul'},
            clock=lambda:datetime(2026,10,9,3,tzinfo=UTC),on_started=lambda:calls.append('started')))
        self.assertEqual(result['outcome'],'paused_window')
        self.assertEqual(calls,[])

    def test_scan_stops_at_boundary_and_returns_remaining_keywords(self):
        from seo_rank_tracker.scheduling import in_window, UTC
        import types
        times=iter([datetime(2026,10,9,2,59,tzinfo=UTC),datetime(2026,10,9,3,tzinfo=UTC)])
        class Tracker:
            def __init__(self,**kwargs): pass
            async def run_scan(self,on_progress,should_stop,on_acquired=None):
                self.assert_stopped=should_stop()
                if not self.assert_stopped: raise AssertionError('window not checked')
                return []
        class Storage:
            def get_keywords(self,d):return []
            def save_keywords(self,*a):pass
        async def broadcast(*a):pass
        ns=load_functions(['execute_scan_background'],{'DEFAULT_MAX_RESULTS':30,'DEFAULT_DELAY_SECONDS':1,
            'datetime':datetime,'in_window':in_window,'UTC':UTC,'get_engine':lambda n:types.SimpleNamespace(display_name=n),
            'SeoRankTracker':Tracker,'storage':Storage(),'broadcast_ws':broadcast,'asyncio':asyncio})
        result=asyncio.run(ns['execute_scan_background']('example.com','google','desktop','tr','tr',['one','two'],
            scheduled_settings={'window_enabled':True,'window_start':'02:00','window_end':'06:00','timezone':'Europe/Istanbul'},clock=lambda:next(times)))
        self.assertEqual(result['outcome'],'paused_window')
        self.assertEqual(result['remaining_keywords'],['one','two'])
        self.assertEqual(result['resume_context']['engine'],'google')
        self.assertEqual(result['resume_context']['device'],'desktop')

    def test_multi_phase_checkpoint_resumes_original_keywords_and_devices(self):
        from seo_rank_tracker.scheduling import in_window, UTC
        import types
        opened=datetime(2026,10,9,2,59,tzinfo=UTC)
        closed=datetime(2026,10,9,3,tzinfo=UTC)
        calls=[]
        first=True
        now=opened
        class Tracker:
            def __init__(self,**kw): self.kw=kw;calls.append((kw['engine'].display_name,kw['device'],kw['keywords']))
            async def run_scan(self,on_progress,should_stop,on_acquired=None):
                nonlocal first,now
                if on_acquired and await on_acquired() is False:
                    return []
                result=types.SimpleNamespace(title='',found=False)
                if first:
                    first=False;now=closed;should_stop();return [result]
                return [result for _ in self.kw['keywords']]
        class Storage:
            def get_keywords(self,d):return []
            def save_keywords(self,*a):pass
            def save_run_results(self,**kw):return True
        async def broadcast(*a):pass
        ns=load_functions(['execute_scan_background'],{'DEFAULT_MAX_RESULTS':30,'DEFAULT_DELAY_SECONDS':1,
            'datetime':datetime,'in_window':in_window,'UTC':UTC,'get_engine':lambda n:types.SimpleNamespace(display_name=n),
            'SeoRankTracker':Tracker,'storage':Storage(),'broadcast_ws':broadcast,'asyncio':asyncio})
        settings={'window_enabled':True,'window_start':'02:00','window_end':'06:00','timezone':'Europe/Istanbul'}
        result=asyncio.run(ns['execute_scan_background']('example.com',['google','bing'],['desktop','mobile'],'tr','tr',['one','two'],scheduled_settings=settings,clock=lambda:now))
        self.assertEqual(len(result['resume_context']['phases']),4)
        now=opened
        resumed=asyncio.run(ns['execute_scan_background']('example.com','google','desktop','tr','tr',result['remaining_keywords'],scheduled_settings=settings,clock=lambda:now,resume_context=result['resume_context']))
        self.assertEqual(resumed['outcome'],'completed')
        self.assertEqual(calls[1:], [('google','desktop',['two']),('google','mobile',['one','two']),('bing','desktop',['one','two']),('bing','mobile',['one','two'])])

    def test_keyword_error_is_not_successful_scan(self):
        from seo_rank_tracker.scheduling import UTC
        import types
        class Tracker:
            def __init__(self,**kw):pass
            async def run_scan(self,**kw):return [types.SimpleNamespace(title='Hata: network unavailable')]
        class Storage:
            def save_run_results(self,**kw):return True
            def get_keywords(self,d):return []
            def save_keywords(self,*a):pass
        async def broadcast(*a):pass
        ns=load_functions(['execute_scan_background'],{'DEFAULT_MAX_RESULTS':30,'DEFAULT_DELAY_SECONDS':1,'UTC':UTC,
            'datetime':datetime,'get_engine':lambda n:types.SimpleNamespace(display_name=n),'SeoRankTracker':Tracker,
            'storage':Storage(),'broadcast_ws':broadcast,'asyncio':asyncio})
        r=asyncio.run(ns['execute_scan_background']('example.com','google','desktop','tr','tr',['one']))
        self.assertEqual(r['outcome'],'failed')