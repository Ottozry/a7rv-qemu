"""Isolated checks for AppFw timer observations, no virtual board."""
import unittest
from timer_path import trace, seconds_table

BASE=0x7fe0000000
TABLE={1:1800,4:60}
def row(t,stage,sp,x0=0,x1=0,lr=0,x19=0,x21=0,x23=0,x25=0):
    args=[x0,x1,BASE+lr,sp,x19,0,x21,x23,x25,0]
    return f"{t} 1 off_{stage} "+" ".join(f"{x:x}" for x in args)

def valid(a=1800):
    return [row(1,"pref",0x1040,x19=1),row(2,"apply",0x1040,x19=1),
            row(3,"commit",0x1000,x0=0x1080,x1=1,x19=0x1088,lr=0x35166e8),
            row(4,"upm",0xf70,lr=0x35ade1c,x21=0x80924220,x23=a,x25=0x920118),
            row(5,"ack",0xf70,lr=0x35ade30),row(6,"handle",0xfd0,x1=0x3000),
            row(7,"done",0x1000,lr=0x35b1888)]

class TimerTest(unittest.TestCase):
    def test_table(self):
        self.assertEqual(seconds_table(),{1:1800,2:300,3:120,4:60,5:20,6:10,8:15,9:30,10:180,11:600})

    def test_happy(self):
        result=trace(valid(),TABLE,BASE)
        self.assertEqual(result["verified_seconds"],[1800])
        self.assertTrue(result["commits"][0]["matches_choice"])

    def test_no_cross_stack(self):
        v=valid()
        v[5]=row(6,"handle",0xef0,x1=0x3000)
        self.assertFalse(trace(v,TABLE,BASE)["verified_seconds"])

    def test_mismatch(self):
        self.assertFalse(trace(valid(60),TABLE,BASE)["verified_seconds"])
        self.assertFalse(trace(valid(),TABLE,BASE+0x1000)["verified_seconds"])

    def test_partial(self):
        for k in range(2,7):
            v=valid()
            del v[k]
            self.assertFalse(trace(v,TABLE,BASE)["verified_seconds"])

    def test_other_timer(self):
        v=[row(0,"timer_ms",0x1000,x0=2,x1=1800000)]
        self.assertFalse(trace(v,TABLE,BASE)["verified_seconds"])

    def test_ignored(self):
        v=valid()[:3]+[row(4,"ignored",0x1000)]
        r=trace(v,TABLE,BASE)
        self.assertEqual(r["commits"][0]["ignored"],4)
        self.assertFalse(r["verified_seconds"])

if __name__=="__main__":
    unittest.main()
