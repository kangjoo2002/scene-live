import unittest
from report import attempts,outcome,recovery

class ReportTest(unittest.TestCase):
    ok={'correct':True}
    line=['','','','200','node2','200','0.01']
    def test_success(self):
        self.assertEqual('first',outcome(self.ok,self.line))
        self.assertIsNone(recovery([self.ok]*6))
    def test_failure(self):
        self.assertEqual('failed',outcome({'error':'timeout'},None))
        self.assertEqual('wrong',outcome({'correct':False},self.line))
    def test_missing(self):
        self.assertEqual('unmatched',outcome(self.ok,None))
        self.assertEqual([],attempts(None))
        with self.assertRaises(ValueError):attempts(self.line[:4]+['a,b','502','0'])
    def test_multiple(self):
        line=self.line[:4]+['node2, node1','504, 200','0.35, 0.02']
        self.assertEqual('retry',outcome(self.ok,line))
        self.assertEqual([('node2','504','0.35'),('node1','200','0.02')],attempts(line))
    def test_interrupted(self):
        rows=[{},dict(self.ok,end=2)]+[self.ok]*3
        self.assertIsNone(recovery(rows))
        self.assertEqual(2,recovery(rows+[self.ok]))
        self.assertEqual('cancelled',outcome({'cancelled':True},None))
