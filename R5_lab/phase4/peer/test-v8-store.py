"""Offline v8 invariants. No live camera, networking, physical block devices or user files."""
import hashlib,json,struct,tempfile,zlib,io
from pathlib import Path
from PIL import Image as Picture
from v8.disk import Image,Fat,blank,PAGE,CAP,BUFSIZE
from v8.codec import encode,decode,describe,SHAPES,SENSOR
from v8.firmware import choose,inherit,prior_body
from body_store import directory,decode as body_bytes
from v7.firmware import choose as version7

def invalid(fn,*args):
    try:fn(*args)
    except (ValueError,OSError,zlib.error):return
    raise AssertionError('accepted invalid data')

def migration(root):
    fw=choose('stock')
    old=version7('stock')
    slot=root/fw.user/'body.bin'
    prev=root/old.user/'body.bin'
    earlier=root/('v6_'+old.user[3:])/'body.bin'
    for f in (slot,prev,earlier):f.parent.mkdir()
    sample=(directory('qa_414532e4')/'body.bin').read_bytes()
    earlier.write_bytes(sample)
    assert prior_body(slot)==earlier
    prev.write_bytes(sample)
    prev.with_name('lens.json').write_text(json.dumps(dict(av_tv=0x10203,
        body=hashlib.sha256(body_bytes(sample)).hexdigest())))
    assert prior_body(slot)==prev and inherit(slot)=='v7'
    assert body_bytes(slot.read_bytes())==body_bytes(sample)
    assert json.loads(slot.with_name('lens.json').read_text())['av_tv']==0x10203
    assert not inherit(slot)
    assert not prior_body(root/choose('ha483fix').user/'body.bin')
    for key in (old.user,choose('ha483fix').user,'q8_00000000_test'):invalid(fw.check_body,key)
    slot.rename(slot.with_name('before-reset-test.bin'))
    assert not inherit(slot)
    assert prev.read_bytes()==earlier.read_bytes()==sample

def codec():
    rgb=bytes([23,112,207])*(SENSOR//3)
    crc=zlib.crc32(rgb)
    for w,h in sorted(SHAPES):
        meta=(w,h,560,125,320,13,47,crc,1,0,77,0,0)
        data,record=encode(rgb,meta,1798101000,480)
        assert record['sensor']==describe(rgb)
        assert data[:2]==b'\xff\xd8' and data[-2:]==b'\xff\xd9'
        with Picture.open(io.BytesIO(data)) as pic:
            assert pic.size==(w,h)
            fields=pic.getexif().get_ifd(34665)
            assert fields[34855]==320 and float(fields[33437])==5.6 and float(fields[33434])==1/125
        panel,result=decode(data)
        assert record['jpeg']==result['jpeg']==describe(data)
        assert result['image']['size']==w*h*3 and len(panel)==SENSOR
        assert panel[:3]==bytes(3)
        invalid(decode,data[:-5])
        invalid(encode,bytes(SENSOR),meta,1798101000,0)

def card(root):
    f=root/'slot1.r5sd'
    d=Image()
    d.put(0,blank())
    assert not Fat(d).pictures()
    d.save(f)
    first=f.read_bytes()
    d.put(CAP-PAGE,b'x'*PAGE)
    d.save(f)
    assert f.with_suffix('.prev').read_bytes()==first
    assert Image.load(f).pages==d.pages
    second=f.read_bytes()
    d.save(f)
    assert f.read_bytes()==second and f.with_suffix('.prev').read_bytes()==first
    damaged=root/'corrupt.r5sd'
    for data in (second[:-1],second[:23],second[:18]+bytes(32)+second[50:],second+b'0',second[:80]+bytes(16)+second[96:]):
        damaged.write_bytes(data)
        invalid(Image.load,damaged)
    invalid(d.save,damaged)
    invalid(d.put,CAP,bytes(PAGE))
    invalid(d.get,0,64*BUFSIZE)
    invalid(d.put,1,bytes(PAGE))
    d.put(512*32,bytes(PAGE))
    invalid(d.save,f)
    assert f.read_bytes()==second
    cyc=Image()
    cyc.put(0,blank())
    for n in (32,2080):
        block=bytearray(cyc.get(512*n,PAGE))
        struct.pack_into('<I',block,8,2)
        cyc.put(512*n,block)
    invalid(Fat,cyc)

if __name__=='__main__':
    if not __debug__:raise ValueError('assertions required')
    with tempfile.TemporaryDirectory() as t:
        migration(Path(t))
        card(Path(t))
    codec()
    print('PASS v8 migration, isolation, FAT mirrors, loop, range and damage checks, snapshots, JPEG/EXIF, 8 crops')

