"""Real aiohttp routes; isolate import-time SQLite and unavailable browser dependency."""
import subprocess
import sys
import unittest


class HTTPIntegrationTests(unittest.TestCase):
    def test_real_dashboard_routes_roundtrip_without_production_writes(self):
        script = r'''
import asyncio, importlib.util, pathlib, sys, tempfile, types
sys.path.insert(0,'/opt/data')
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
with tempfile.TemporaryDirectory() as directory:
    # db_storage constructs a singleton on import. Redirect its constant before execution.
    path=pathlib.Path('/opt/data/seo_rank_tracker/db_storage.py')
    spec=importlib.util.spec_from_file_location('seo_rank_tracker.db_storage',path)
    db=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=db
    source=path.read_text().replace('DB_PATH = "/opt/data/seo_rank_tracker/seo_tracker.db"',f'DB_PATH = {str(pathlib.Path(directory)/"test.db")!r}')
    exec(compile(source,str(path),'exec'),db.__dict__)
    # No crawler runs in these tests; optional production browser library is not installed here.
    crawl=types.ModuleType('crawl4ai')
    for name in ['AsyncWebCrawler','BrowserConfig','CrawlerRunConfig','CacheMode']:
        setattr(crawl,name,type(name,(),{}))
    sys.modules['crawl4ai']=crawl
    bs4=types.ModuleType('bs4'); bs4.BeautifulSoup=type('BeautifulSoup',(),{})
    sys.modules['bs4']=bs4
    from seo_rank_tracker import dashboard
    dashboard.storage=dashboard.StorageManager(str(pathlib.Path(directory)/'reports'))
    async def check():
        app=web.Application()
        app.router.add_get('/api/schedule/{domain}',dashboard.get_schedule_handler)
        app.router.add_post('/api/schedule/{domain}',dashboard.save_schedule_handler)
        app.router.add_post('/api/scan',dashboard.scan_handler)
        app.router.add_get('/api/scan/status',dashboard.scan_status_handler)
        app.router.add_post('/api/scan/stop',dashboard.scan_stop_handler)
        async with TestClient(TestServer(app)) as client:
            response=await client.post('/api/schedule/example.com',json={'enabled':True,'schedule_mode':'fixed_time','weekdays':[0,2,4],'last_run':'FORGED'})
            assert response.status==200, await response.text()
            saved=(await response.json())['schedule']
            assert saved['next_run'] and saved['last_run'] is None
            assert saved['timezone']=='Europe/Istanbul' and saved['window_enabled']
            response=await client.get('/api/schedule/example.com')
            assert await response.json()==saved
            response=await client.post('/api/schedule/example.com',json={'timezone':'Invalid/Zone'})
            assert response.status==400
            response=await client.get('/api/schedule/example.com')
            assert await response.json()==saved
            dashboard.storage=dashboard.StorageManager(str(pathlib.Path(directory)/'reports'))
            response=await client.get('/api/schedule/example.com')
            assert await response.json()==saved
            assert not dashboard.is_scanning
            entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
            calls = []
            class WaitingTracker:
                def __init__(self, **kwargs): calls.append(kwargs)
                async def run_scan(self, on_progress=None, should_stop=None, on_acquired=None):
                    entered.set()
                    await release.wait()
                    if should_stop(): return []
                    if await on_acquired() is False: return []
                    return []
            dashboard.SeoRankTracker = WaitingTracker
            original_scan = dashboard.execute_scan_background
            async def scan(*args, **kwargs):
                try: return await original_scan(*args, **kwargs)
                finally: finished.set()
            dashboard.execute_scan_background = scan
            responses = await asyncio.gather(*[
                client.post('/api/scan', json={'domain':'example.com','keywords':['one']})
                for _ in range(2)])
            accepted = [(await response.json())['success'] for response in responses]
            assert sorted(accepted) == [False, True], accepted
            await asyncio.wait_for(entered.wait(), 2)
            response = await client.get('/api/scan/status')
            status = await response.json()
            assert status['is_scanning'] and status['scan_state'] == 'queued'
            assert status['started_at'] is None
            response = await client.post('/api/scan/stop')
            assert (await response.json())['success']
            release.set()
            await asyncio.wait_for(finished.wait(), 2)
            assert len(calls) == 1 and not dashboard.is_scanning
            response = await client.get('/api/scan/status')
            status = await response.json()
            assert status['scan_state'] == 'idle' and status['started_at'] is None
    asyncio.run(check())
print('real aiohttp GET/POST validation + restart persistence: OK')
'''
        result=subprocess.run([sys.executable,'-c',script],text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)