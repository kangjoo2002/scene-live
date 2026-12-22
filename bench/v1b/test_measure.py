import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import measure as m

class Checks(unittest.TestCase):
    def test_abort(self):
        d = json.loads(Path('results/summary/aborted-B-100-1.json').read_text())
        r = m.summarize(d,100,15,6)
        self.assertEqual((r['ok'],r['failed'],r['dropped']),(585,0,15))
        self.assertIn('dropped_iterations',r['reason'])
        self.assertIn('missing-summary',m.summarize({},10,30,2)['reason'])

    def test_nodes(self):
        old = {str(i):dict(gc=i,boot=1) for i in range(3)}
        new = {str(i):dict(gc=i*3,boot=1) for i in reversed(range(3))}
        new['2']['boot']=2
        self.assertEqual(m.gc_delta(old,new),{'0':0,'1':2,'2':None})

    def test_trials(self):
        rows = [dict(phase='main',reason='',p95=v) for v in (2,1,3)]
        rows += [dict(phase='warm',reason='',p95=9),dict(phase='main',reason='short',p95=10)]
        self.assertEqual(m.complete(rows),2)
        self.assertIsNone(m.complete(rows[1:]))

    def test_preserve(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m,'ROOT',Path(d)):
            first = m.new_run('same')
            self.assertNotEqual(first,m.new_run('same'))
            self.assertTrue(first.exists())
