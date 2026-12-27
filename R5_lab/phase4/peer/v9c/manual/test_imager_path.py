"""Offline tests with synthetic serial segments and local firmware signatures."""
import unittest
from imager_path import auxiliary, encode_agd, registers, segments, serial, setup, verify


def write(addr, data):
    return bytes((0x81, len(data)+3, 0x81, addr >> 8, addr & 255))+bytes(data)


class TestImager(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lut = verify()

    def test_wire_prefix_and_read_segment(self):
        frame = write(0x12,[1,0,1,0,0xf3,3])+bytes.fromhex("81078200030000000000")
        reg, cut = segments(frame.hex())
        self.assertFalse(cut)
        self.assertEqual(registers(reg), {"svr":1,"spl":1,"shr":1011})
        self.assertNotIn(3,reg)
        reg, cut = segments(frame.hex()[:-9])
        self.assertTrue(cut)
        self.assertEqual(registers(reg)["shr"],1011)
        self.assertEqual(segments(frame.hex()[:18]), ({},True))

    def test_wrong_wire(self):
        for wire in ("00","81048000001100","810481ffff001000","810682000000000000"):
            with self.assertRaises(ValueError):
                segments(wire)

    def test_independent_zaf_channel(self):
        reg, _ = segments((write(0x16,[0xf3,0xc3])+write(0x23,[15,4])+b"\0").hex())
        self.assertEqual(registers(reg)["shr"],1011)
        self.assertEqual(auxiliary(reg)["shr"],1039)

    def test_agc_limits_and_values(self):
        for a, b in ((4096,0),(3834,2080),(3816,2176)):
            self.assertEqual(encode_agd(a,2821,4096,self.lut),b)
        self.assertEqual(encode_agd(0,2821,4096,self.lut),encode_agd(2821,2821,4096,self.lut))
        self.assertIsNone(encode_agd(4000,4096,2821,self.lut))

    def test_cadence_is_derived_from_wire(self):
        lines = []
        for i,svr in enumerate([0,1,0,1,0,0],1):
            data = (write(0x12,[svr,0,svr,0,1,4])+b"\0").hex()
            lines.append(f"SENSOR tx={i} time={i} host_us={i} wire={data}")
        report = serial(lines, [], self.lut)
        self.assertEqual([q["tx"] for q in report["packets"] if q["svr_predicts_slot"]],
                         [1,2,4,6])
        self.assertEqual(len(report["unresolved"]),4)  # no fabricated CP calls

    def test_mode_setup(self):
        mock = [(0x1312b2,1),(0x1312b8,2),(0x13137e,3),(0x131382,0),
                (0x13138e,2288),(0x13139a,1),(0x1313b4,1144),(0x1313b8,1144),
                (0x13148a,1)]
        rows = [dict(cpu=1,task="x",pc=pc,data=value,t=i,va=0x1000+i*2,
                     store=i>=6) for i,(pc,value) in enumerate(mock)]
        self.assertTrue(setup(rows)[0]["matches"])
        rows[3]["data"] = 1
        self.assertFalse(setup(rows)[0]["matches"])


if __name__ == "__main__":
    unittest.main()
