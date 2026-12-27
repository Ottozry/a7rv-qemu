"""Offline tests for AP queue ordering and CP evidence boundaries."""
import unittest
from ap_notice import correlate as notices
from bb_wait import correlate as bbwait
from cp_drive import correlate as drive
from sequence_wait import queue_events
from tv_result import check_firmware, decode_time, observations


def site(t, op, x0="0", x1="0", lr="0", sp="10000", x19="9000", x20="8000"):
    return f"{t} {t%4} {op} {x0} {x1} {lr} {sp} {x19} {x20} 0 0 0 0"


def wire(t, src, dst, *body):
    return dict(seq=t, t=t, read=t+1, ret=t+2, rc=0, src=src, dst=dst,
                data=b"".join(v.to_bytes(4, "little") for v in body).hex(), n=4*len(body))


def stage(t, name, value):
    return dict(t=t, key="tv", stage=name, value=value)


class ManualObservers(unittest.TestCase):
    def test_child_migration_and_unfinished_parent(self):
        rows = [site(1, "sequence_call", x1="33f182c"),
                site(2, "child_call", x1="59006e0", sp="20000"),
                site(3, "child_callback", x1="33d58cc", lr="34f57d4", sp="20000"),
                site(4, "child_return", sp="20000")]
        q = queue_events(rows, 0, [])
        self.assertEqual(q["open"], [1])
        self.assertEqual(q["dispatch"][1]["kind"], "bb_after_out")
        self.assertEqual(q["dispatch"][1]["ret"], 4)

    def test_sequence_wrong_object(self):
        rows = [site(1, "sequence_call", x1="348e3b4"),
                site(2, "sequence_return", x20="9000")]
        obj = dict(t=0, kind="iso", obj="8000")
        obj["arg"] = 5
        q = queue_events(rows, 0, [obj])
        self.assertEqual(obj["dispatch"], 1)
        self.assertNotIn("ret", q["dispatch"][0])
        self.assertEqual(q["unmatched"][0]["reason"], "changed_caller_object")

    def test_tv_free_does_not_imply_business_consumption(self):
        a = wire(2, 0x90030001, 0x80830450, 1, 0x60001)
        b = wire(7, 0x90030001, 0x80020002, 0x200e0006, 0, 0x60001, 0x10006)
        lines = [site(4, "tv_notice_gate"),
                 "5 0 free 80830450 0 0 90030001 00000001 00060001 3543370 1",
                 "10 1 consume 200e 200e0006 00000000 00060001 00010006"]
        n = notices([a, b], lines, 0)
        self.assertEqual(n["unmatched"], [])
        self.assertNotIn("consume", n["records"][0])
        self.assertEqual(n["records"][0]["gate_observations"][0]["w0"], 0)
        self.assertEqual(n["records"][1]["consume"], 10)
        self.assertEqual([v["denominator"] for v in n["records"]], [6, 0x10006])

    def test_bb_wait_precedes_descriptor_and_wrong_queue(self):
        req = wire(6, 0x80946195, 0x92840747, 0x0141200d, 0x80010008)
        res = wire(8, 0x92840747, 0x80946197, 0x1141200d, 0x8001000c, 0)
        lines = ["1 0 send 92840747 0 8 80946195 0141200d 80010008 3520a54 1",
                 "3 1 wait 80946195 0 ffffffff 0 0 0 351fe28 0",
                 "4 1 recv 80946195 0 351fe28 35221e0 35016b8 33d5b14 34f57d4"]
        q = bbwait([req, res], lines, 0, 20)[0]
        self.assertEqual(q["no_reply_through_us"], 16)
        self.assertNotIn("reply", q)
        res["dst"] = req["src"]
        self.assertEqual(bbwait([req, res], lines, 0, 20)[0]["duration_us"], 2)

    def test_signed_delta_clear_and_batch_boundary(self):
        command = dict(source="ap_command", t=10, seq=2, key="tv", op="0x401c",
                       arg=-1, read=11, ret=12, rc=0, packet="05001c402d000080ff000000")
        rows = [stage(1, "write", 0), stage(2, "read", 0), stage(14, "write", -1),
                stage(17, "read", -1), stage(18, "delta", -1), stage(19, "clear", 0)]
        link = drive([command], rows)[0][0]
        self.assertTrue(link["accepted_arg_matches"])
        self.assertEqual(link["nearby_cam_ae_stores"][-1]["stage"], "clear")
        batch = dict(t=15, source="ap_batch_prefix")
        self.assertEqual(drive([command, batch], rows)[0][0]["gap"],
                         "matching_cam_ae_read_not_observed")

    def test_unchanged_input_is_not_a_step(self):
        command = dict(source="ap_command", t=10, seq=2, key="tv", op="0x401c",
                       arg=0, read=11, ret=12, rc=0, packet="05001c402d00008000000000")
        rows = [stage(1, "write", 0), stage(2, "read", 0),
                stage(14, "write", 0), stage(17, "read", 0)]
        self.assertEqual(drive([command], rows)[0][0]["gap"], "no_observed_input_change")

    def test_omitted_unchanged_cam_ae_read_does_not_extend_a_frame(self):
        cmd = dict(source="ap_command", t=10, seq=1, key="tv", op="0x401c",
                   arg=1, read=11, ret=12, rc=0, packet="05001c402d00008001000000")
        rows = [stage(1,"write",0), stage(2,"read",0), stage(14,"write",1),
                stage(17,"read",1), stage(18,"delta",1), stage(19,"remember",1),
                stage(25,"delta",0), stage(26,"clear",0)]
        for r in rows:
            r.update(cpu=3, tick=110 if r["t"] < 25 else 120,
                     occurrence=16 if r["t"] < 25 else 17)
        link = drive([cmd], rows)[0][0]
        self.assertEqual([v["value"] for v in link["nearby_cam_ae_stores"]], [1,1])

    def test_converter_results_and_overlapping_store(self):
        checked, slow, fast = check_firmware()
        self.assertEqual(checked, 16)
        self.assertEqual(decode_time(0x1000, slow, fast)["denominator"], 1)
        self.assertIsNone(decode_time(0xffff, slow, fast))
        lines = ["1 0 19d82e4 edge_W 5f51f8 1729fcc 175500000000 2 2 3 1",
                 "2 0 19d82e4 edge_R 31ef82 1729fd0 1755 3 2 1 2",
                 "2 0 19d82e4 edge_W 865364 1f0b6ec a0 4 2 2 3",
                 "2 0 19d82e4 edge_W 865364 1f0b6ec 8 5 2 2 4",
                 "3 0 19d82e4 edge_R 31ef82 1729fd0 1300 6 2 1 5",
                 "3 0 19d82e4 edge_W 865364 1f0b6ec 6 7 2 2 6"]
        o = observations(lines, (slow, fast))
        self.assertEqual(o["counts"]["paired_inputs"], 2)
        self.assertEqual(o["counts"]["matched_denominator"], 1)
        self.assertEqual(o["changed"][0]["value"], 0x1755)
        self.assertEqual(o["changed_conversions"][1]["lookup"]["denominator"], 8)
        self.assertFalse(o["changed_conversions"][1]["denominator_matches"])


if __name__ == "__main__":
    unittest.main()
