import unittest
import subprocess
import re
from pathlib import Path
from html.parser import HTMLParser


class ScheduleUITests(unittest.TestCase):
    def test_form_has_accessible_time_day_window_and_outcome_controls(self):
        html=(Path(__file__).resolve().parents[1]/'templates/dashboard.html').read_text()
        class Parser(HTMLParser):
            def __init__(self): super().__init__(); self.ids=set(); self.labels=set()
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if 'id' in attrs:self.ids.add(attrs['id'])
                if tag=='label' and 'for' in attrs:self.labels.add(attrs['for'])
        p=Parser();p.feed(html)
        for field in ['schedMode','schedTime','schedTimezone','schedWindowEnabled','schedWindowStart','schedWindowEnd']:
            self.assertIn(field,p.ids)
            self.assertIn(field,p.labels)
        for field in ['schedOutcome','schedError','schedStartedAt','schedFinishedAt','schedWeekdays']:
            self.assertIn(field,p.ids)
        self.assertIn('Intl.DateTimeFormat',html)
        self.assertIn('weekdays:',html)

    def test_actual_template_javascript_parses_and_displays_istanbul_time(self):
        html=(Path(__file__).resolve().parents[1]/'templates/dashboard.html').read_text()
        scripts='\n'.join(re.findall(r'<script(?:\s[^>]*)?>([\s\S]*?)</script>',html))
        result=subprocess.run(['node','--check'],input=scripts,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        function=scripts[scripts.index('function formatScheduleTime'):scripts.index('async function loadScheduleData')]
        check=function+"\nconst s=formatScheduleTime('2026-10-09T00:00:00+00:00','Europe/Istanbul'); if(!s.includes('03:00') || !s.includes('Europe/Istanbul')) throw Error(s); console.log(s);"
        result=subprocess.run(['node'],input=check,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)