"""Small offline checks for the 4.00 screen and optional local preference."""
import json
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from crop_slot import CropSlot
import liro

class SlotTests(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'prefs'/'slot.json'

    def test_all(self):
        slot=CropSlot(self.path)
        self.assertFalse(self.path.exists())
        self.assertIsNone(slot.value)
        for n in (0,1,2,None):
            slot.store(n)
            self.assertEqual(CropSlot(self.path).value,n)
            self.assertEqual(json.loads(self.path.read_bytes()),dict(schema='7rm5-400-v1',aps_c=n))
        for bad in (-1,3,False,True,1.,'0',[],{}):
            self.assertRaises(ValueError,slot.store,bad)

    def test_malformed(self):
        self.path.parent.mkdir()
        for raw in (b'{',b'[]',b'{}',b' '*257,b'{"schema":"7rm5-400-v1","aps_c":false}',
                    b'{"schema":"7rm5-401-v1","aps_c":2}',b'{"schema":"7rm5-400-v1","aps_c":0,"other":7}'):
            self.path.write_bytes(raw)
            slot=CropSlot(self.path)
            self.assertIsNone(slot.value)
            self.assertTrue(slot.error)
            self.assertRaises(ValueError,slot.store,1)
            self.assertEqual(self.path.read_bytes(),raw)

    def test_stale(self):
        slot=CropSlot(self.path)
        other=CropSlot(self.path)
        slot.store(1)
        self.assertRaises(ValueError,other.store,0)
        self.assertEqual(CropSlot(self.path).value,1)
        self.path.write_bytes(b'changed')
        self.assertRaises(ValueError,slot.store,None)
        self.assertEqual(self.path.read_bytes(),b'changed')
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

class PanelTests(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.file=self.root/'frames'/'panel.r5'
        self.file.parent.mkdir()
        self.blob=bytearray(0x140000)
        struct.pack_into('<5I',self.blob,0,0,128,256,0x96000,0x96100)
        self.blob[256:0x96100]=bytes(range(256))*2400
        self.file.write_bytes(self.blob)
        self.fingerprint=liro.sha(self.blob[256:0x96100])
        self.draw='READBACK id=0 sha256='+self.fingerprint
        self.dma=('PANEL_DMA n=1 src=43b9a8000 fragmented=0 bytes=1310720 entries=1 result=0 '
                  'match=1 published=1 sha256='+liro.sha(self.blob))
        self.output='LAYER n=1 valid=1 serial=0 last_draw=1 sha256='+self.fingerprint
        self.g='\n'.join((self.draw,self.dma,self.output))

    def test_layout(self):
        for alt in (0,0x10000):
            struct.pack_into('<I',self.blob,0,alt)
            self.assertEqual(liro.sha(liro.layer(self.blob)),self.fingerprint)
        self.assertRaises(ValueError,liro.layer,self.blob[:-1])
        for i in range(5):
            b=self.blob.copy()
            b[i*4]^=1
            self.assertRaises(ValueError,liro.layer,b)

    def test_transfers(self):
        rows=liro.receipts(self.root,self.g)
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]['seen'] and rows[0]['current'])
        for bad in ('',self.draw,self.dma,self.output,self.output+'\n'+self.dma,
                    self.dma+'\n'+self.g,self.g+'\n'+self.output,
                    self.g.replace('n=1','n=2'),self.g.replace('serial=0','serial=1'),
                    self.g.replace('entries=1','entries=2'),self.g.replace('match=1','match=0'),
                    self.g.replace('result=0','result=1'),self.g.replace('published=1','published=0'),
                    self.g.replace('bytes=1310720','bytes=614400'),self.g.replace('valid=1','valid=0'),
                    self.g.replace(self.fingerprint,'f'*64)):
            self.assertRaises(ValueError,liro.receipts,self.root,bad)
        self.blob[-1]^=1
        self.file.write_bytes(self.blob)
        self.assertRaises(ValueError,liro.receipts,self.root,self.g)

if __name__=='__main__':unittest.main()
