"""Synthetic numeric rows only. No camera frames and no image files."""
import unittest
from dataclasses import replace
import zlib
from frame import Layout,rows,inspect

class Frames(unittest.TestCase):
    def setUp(self):
        self.layout=Layout(2,1,4,(0,0,2,1),"RGB565","little")

    def test_565(self):
        self.assertEqual(list(rows(b"\x00\xf8\xe0\x07",self.layout)),
                         [bytes([255,0,0,255,0,255,0,255])])
        cfg=replace(self.layout,endian="big",format="BGR565")
        self.assertEqual(list(rows(b"\x00\x1f\xf8\x00",cfg)),
                         [bytes([255,0,0,255,0,0,255,255])])

    def test_4444(self):
        cfg=replace(self.layout,format="RGBA4444",endian="big")
        self.assertEqual(list(rows(bytes.fromhex("1a3f bcd7"),cfg)),
                         [bytes([17,170,51,255,187,204,221,119])])
        self.assertTrue(inspect(bytes.fromhex("1a3f bcd7"),cfg)[0]["visible_variation"])

    def test_32(self):
        for word,layout in (("11223344","RGBA8888"),("44112233","ARGB8888"),
                            ("33221144","BGRA8888"),("44332211","ABGR8888")):
            cfg=replace(self.layout,stride=8,format=layout)
            raw=bytes.fromhex(word)[::-1]+bytes(4)
            self.assertEqual(list(rows(raw,cfg))[0][:4],bytes.fromhex("11223344"))
            result,_=inspect(raw,cfg)
            self.assertEqual(result["nontransparent_pixels"],1)
            self.assertFalse(result["menu_verified"])

    def test_padding_offset_crop(self):
        cfg=Layout(4,3,10,(1,1,2,2),"RGB565","little")
        raw=bytes(10)+bytes.fromhex("1111 00f8 e007 2222 aabb 3333 1f00 ffff 4444 ccee")
        a=bytes([255,0,0,255,0,255,0,255])
        b=bytes([0,0,255,255,255,255,255,255])
        self.assertEqual(list(rows(raw,cfg)),[a,b])
        report,compressed=inspect(raw,cfg,compress=True)
        self.assertEqual(report["nontransparent_pixels"],4)
        self.assertEqual(zlib.decompress(compressed),b"\x00"+a+b"\x00"+b)

    def test_invalid_lengths_and_geometry(self):
        for sample in (b"",bytes(3),bytes(5)):
            with self.assertRaises(ValueError):inspect(sample,self.layout)
        for kwargs in (dict(stride=3),dict(stride=2**40),dict(visible=(1,0,2,1)),
                       dict(visible=(0,0,0,1)),dict(visible=(-1,0,2,1)),dict(visible=(0,1,2,1)),
                       dict(format="RRR565"),dict(endian="auto")):
            with self.assertRaises(ValueError):inspect(bytes(4),replace(self.layout,**kwargs))

    def test_invisible_or_uniform(self):
        for raw in (bytes(4),bytes.fromhex("ffff ffff"),bytes.fromhex("3367 3367")):
            with self.assertRaisesRegex(ValueError,"uniform"):inspect(raw,self.layout)
        cfg=replace(self.layout,format="RGBA4444",endian="big")
        with self.assertRaisesRegex(ValueError,"transparent"):
            inspect(bytes.fromhex("ffe0 ee20"),cfg)
        cfg=replace(self.layout,format="XRGB8888",endian="big",stride=8)
        with self.assertRaisesRegex(ValueError,"uniform"):
            inspect(bytes.fromhex("00112233 ff112233"),cfg)
        cfg=replace(self.layout,width=3,stride=8,visible=(1,0,2,1))
        with self.assertRaisesRegex(ValueError,"uniform"):
            inspect(bytes.fromhex("aaaa 00f8 00f8 55ff"),cfg)

if __name__=="__main__":
    unittest.main()
