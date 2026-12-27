"""Independent synthetic negatives for the one-run exposure report."""
import unittest
import joint_exposure as je
import meter_chain as mc


def histogram_sample():
    values=[0]*40
    values[13],values[20]=980,42412
    v=dict(frame=7,host_us=1)
    v["count"],v["moment"],v["hash"]=mc.moments(values)
    points=dict(mc.norms(values))[5]
    def channel(t,bank,q,all_bins=False):
        return [(t,bank+4*i,u) for i,u in enumerate(q) if u or all_bins]
    rows=dict(hw=channel(2,0xf3c3a700,values,True),
              buffer_W=channel(3,0x18d2724,values),
              buffer_R=channel(4,0x18d2724,values),
              normalized=channel(5,0x172aa00,points),
              ae_W=channel(6,0x172a734,points),
              ae_R=channel(7,0x172a734,points[:14]),
              ae_out=channel(8,0x1f37b6c,points[:32]))
    return v,rows


def staged():
    call=dict(t=10,wire_matches=True,shadow_matches=True)
    w=dict(tx=23,t=11,svr_predicts_slot=True,
           main=dict(shr=1011,svr=1,spl=1,agd0=2053,agd1=2053),
           exp=dict(call,c6=1144,packer_matches=True),gain=dict(call,agc=3839))
    common=dict(tx=23,agd=2053,lines=133,ns=3879167,q16=63727)
    g=dict(common,frame=77,host_us=12,H=525,V=2288,shr=1011,svr=1,spl=1,ok=1,conv=12)
    a=dict(common,frame=79,host_us=34,valid=1,staged=77,lux_q12=4096,pan=75)
    return w,g,a


class EvidenceTest(unittest.TestCase):
    def test_histogram(self):
        v,rows=histogram_sample()
        r=mc.associate(rows,[v])[0]
        self.assertNotIn("gap",r)
        self.assertEqual(r["cam_ae_845a4a"]["end"],7)
        self.assertEqual(r["cam_ae_86955e"]["end"],8)

    def test_incomplete_hw(self):
        v,rows=histogram_sample()
        del rows["hw"][1]
        self.assertIn("gap",mc.associate(rows,[v])[0])

    def test_copy_not_use(self):
        v,rows=histogram_sample()
        rows["ae_R"]=[]
        q=mc.associate(rows,[v])[0]
        self.assertIn("gap",q)
        self.assertIn("cam_ae_86955e",q)
        self.assertNotIn("cam_ae_845a4a",q)

    def test_clipped_between_samples(self):
        v,rows=histogram_sample()
        q=mc.associate(rows,[v,dict(v,host_us=5,frame=9)])[0]
        self.assertNotIn("cam_ae_86955e",q)
        self.assertNotIn("normalized",q)

    def test_wrong_buffer(self):
        v,rows=histogram_sample()
        rows["buffer_R"]=[(t,a-0x148,x) for t,a,x in rows["buffer_R"]]
        self.assertEqual(mc.associate(rows,[v])[0]["gap"],"no_driver_read")

    def test_good_tx_and_next_adc(self):
        w,g,a=staged()
        q=je.physical([w],[g],[a])[0]
        self.assertNotIn("gap",q)
        self.assertEqual(q["adc"],79)

    def test_no_cross_frame(self):
        w,g,a=staged()
        a["staged"]=75
        self.assertIn("gap",je.physical([w],[g],[a])[0])

    def test_bad_packer(self):
        w,g,a=staged()
        w["exp"]["packer_matches"]=False
        self.assertIn("gap",je.physical([w],[g],[a])[0])

    def test_bad_wire_and_duplicate(self):
        w,g,a=staged()
        self.assertIn("gap",je.physical([w,w],[g],[a])[0])
        w["main"]["agd1"]=2054
        self.assertIn("gap",je.physical([w],[g],[a])[0])

    def test_no_competing_change(self):
        changes=[dict(t=4,store=5,num=1,den=320),dict(t=9,store=11,num=1,den=100)]
        row=je.response(7,9,changes,[],[],[])
        self.assertEqual(row["gap"],"no_new_tv")
        row=je.response(7,17,changes,[],[],[])
        self.assertEqual(row["converted"]["den"],100)
        self.assertNotIn("ap_done",row)

    def test_timer_and_osd_are_not_built_in(self):
        with self.assertRaises(FileNotFoundError):
            je.analyze("missing-result-record")

if __name__=="__main__":
    unittest.main()
