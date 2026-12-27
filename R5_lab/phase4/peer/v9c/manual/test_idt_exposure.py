"""In-memory checks. Neither the original traces nor the reports are changed."""
import copy
import json
import unittest
import idt_exposure as x


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.final=json.loads((x.MANUAL/"166-idt-exposure.json").read_bytes())
        cls.tour=json.loads((x.PROOF/"irq"/"tour-166.json").read_bytes())
        cls.joint=json.loads((x.MANUAL/"166-joint.json").read_bytes())
        _,cls.slow,cls.fast=x.tv_result.check_firmware()
        p=x.PEER/"v9c"/"runs"/cls.final["run"]
        with (p/"exceptions.log").open() as f:
            gates,adc,_=x.je.parse_optics(f)
        wire=json.loads((x.MANUAL/"166-imager.json").read_bytes())
        cls.adc=[e for e in x.je.physical(wire["packets"],gates,adc) if "gap" not in e]

    def setUp(self):
        self.up,self.down=copy.deepcopy(self.final["automatic"])

    def test_distinct_idt_and_ydet(self):
        for q in (self.up,self.down):
            self.assertGreater(q["ydet_late"]["after_tv_us"],0)
            self.assertEqual(q["cam_ae"],x.verify_partition(
                q["idt"]["step"],[q["cam_ae"]],self.slow,self.fast))
        later=self.up["further_reports"][0]
        self.assertTrue(later["sent_after_next_light_step"])
        self.assertLess(later["ap_receipt"]["event"]["done"],self.down["idt"]["step"]["pick_us"])
        self.assertNotEqual(later["ap_receipt"]["event"]["seq"],self.down["ap_receipt"]["event"]["seq"])

    def test_no_mixed_run(self):
        with self.assertRaises(ValueError):
            x.check_identity(x.PEER/"different",self.joint,{},self.tour)

    def test_no_wrong_task_operand(self):
        for k in ("correction","result_read","copied","component1","converted_input","denominator"):
            row=copy.deepcopy(self.up["cam_ae"])
            row["values"][k]^=1
            with self.assertRaises(ValueError):
                x.verify_partition(self.up["idt"]["step"],[row],self.slow,self.fast)

    def test_two_incompatible_decisions(self):
        row=self.down["cam_ae"]
        with self.assertRaises(ValueError):
            x.verify_partition(self.down["idt"]["step"],[row,row],self.slow,self.fast)

    def test_missed_ap_consumer(self):
        event=self.up["ap_receipt"]
        event["sender_and_model"]=False
        with self.assertRaises(ValueError):
            x.report_for(self.up["cam_ae"],[event],[event["vd"]])

    def test_no_late_reply_across_publication(self):
        event=self.down["ap_receipt"]
        second={**event["vd"],"t":event["sender"]["t"]-1,"den":100}
        with self.assertRaises(ValueError):
            x.report_for(self.down["cam_ae"],[event],[event["vd"],second])

    def test_program_before_decision_is_not_effect(self):
        for i,step in enumerate(self.tour["lighting"]):
            r=x.verify_sensors(step,self.adc)
            self.assertEqual(r,self.final["automatic"][i]["device"])
            self.assertTrue(all(q["exp_t"]<=step["step"]["decision_us"]
                                for q in r["already_programmed"]))
        self.assertNotEqual(self.down["device"]["first_post_decision"]["adc"],
                            self.down["device"]["first_response_past_initial"]["adc"])

    def test_no_wrong_sensor_or_gate(self):
        for k in ("tx","pan","q16","gate_us"):
            q=copy.deepcopy(self.tour["lighting"][0])
            q["following"][2][k]+=1
            with self.assertRaises(ValueError):
                x.verify_sensors(q,self.adc)

if __name__=="__main__":
    unittest.main()
