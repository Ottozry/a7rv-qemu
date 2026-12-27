"""Offline tests for notifier throttling and AppFw queue object identity."""
import unittest
from delivery import cp_reports, delivered, link_sender
from off_reason import local_codes


def ap(t,label,obj="3000",x0="0",x1="0"):
    return f"{t} 0 ex_{label} {x0} {x1} 0 0 0 {obj} 0 0 0 0"


class DeliveryTests(unittest.TestCase):
    def test_data_match_object_return_and_blocked_iso(self):
        tv=dict(t=2,seq=4,key="tv",consume=3,free=5,queue="80020002",
                numerator=1,denominator=320)
        iso=dict(t=6,seq=7,key="iso",consume=7,free=9,queue="80020002")
        lines=[ap(4,"tv_post",x0="3000"),ap(8,"iso_drop",x0="4000"),
               ap(10,"tv_take"),ap(11,"tv_data",x0="14000000001"),ap(12,"tv_done")]
        t,i=delivered([tv,iso],lines)
        self.assertTrue(t["matches"])
        self.assertEqual(i["filtered"],8)
        self.assertNotIn("done",i)
        lines[-1]=ap(12,"tv_done","4000")
        self.assertEqual(delivered([tv],lines)[0]["gap"],"no_unique_model_return")

    def test_reused_object_stops_match(self):
        iso=dict(t=6,seq=7,key="iso",consume=7,free=9,queue="80020002")
        lines=[ap(8,"iso_post",x0="3000"),ap(9,"tv_post",x0="3000"),
               ap(10,"iso_index",x1="1a"),ap(12,"iso_done")]
        self.assertNotIn("done",delivered([iso],lines)[0])

    def test_model_call_matches_stack_or_is_not_credited(self):
        tv=dict(t=2,seq=4,key="tv",consume=3,free=5,queue="80020002",
                numerator=1,denominator=800)
        lines=["4 0 ex_tv_post 3000 0 35552f4 1100 0 3000 0 0 0 0",
               "6 1 ex_tv_data 32000000001 0 25c0a0c 2000 2080 21b0 0 0 0 0",
               "8 1 ex_tv_done 0 0 2e337e8 20a0 0 3000 0 0 0 0"]
        self.assertTrue(delivered([tv],lines)[0]["matches"])
        lines[1]=lines[1].replace("21b0","21b4")
        self.assertEqual(delivered([tv],lines)[0]["gap"],"model_stack_mismatch")

    def test_sender_limits(self):
        rows=cp_reports([f"3 1 19d9af4 rep_{rw} {pc} 1000 {n:x} {t} 200e 2 1"
                         for t,(rw,pc,n) in enumerate([
                             ("R","892f66",77),("R","893240",11),("R","893242",15),
                             ("R","892f66",77),("R","893240",11),("R","893242",23),
                             ("W","893250",23),("W","8932d0",1),("W","8932dc",320)])])
        n=dict(seq=8,queue="80020002",key="tv",t=10,numerator=1,denominator=320)
        link_sender(rows,[n],[])
        self.assertEqual(rows[0]["delta"],4)
        self.assertNotIn("seq",rows[0])
        self.assertEqual(rows[1]["delta"],12)
        self.assertTrue(rows[1]["matches"])

    def test_upm_reason_mapping(self):
        codes,mapping,_=local_codes()
        self.assertEqual(mapping[codes["OFF_BY_KEY"]["value"]],0x0e)
        self.assertEqual(mapping[codes["OFF_BY_APO1"]["value"]],0x11)


if __name__=="__main__":
    unittest.main()
