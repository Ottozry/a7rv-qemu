"""RAM-only VFAT representation of the three public product metadata fields.
No actual camera IDs or update payload. This file is never mounted on the host.
"""
from pathlib import Path
import hashlib,struct
D=Path(__file__).resolve().parent
R=D.parents[2]/'固件解包_A7R5_4.00'
def image():
    f=R/'decrypted_fdat.bin'
    with f.open('rb') as fp:
        hdr=fp.read(44)
        fp.seek(0)
        digest=hashlib.file_digest(fp,'sha256').hexdigest()
    if digest+'  decrypted_fdat.bin' not in (R/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
        raise ValueError('unrecognized product package')
    if hdr[:4]!=b'UDTR' or hdr[32:44]!=bytes.fromhex('00040000 80000311 00000000'):
        raise ValueError('unexpected product or version label')
    mount=R/'tar/0100_config/mount.conf'
    fields=next(l.split() for l in mount.read_text().splitlines() if l.startswith('/dev/nflasha1 '))
    if fields!=['/dev/nflasha1','none','vfat','25100288','16384']:raise ValueError('FAT volume')
    size,cluster=map(int,fields[-2:])
    data=bytearray(size)
    spc=cluster//512
    reserved=1
    nfats=2
    fatsecs=5
    rootentries=512
    data[:11]=b'\xeb\x3c\x90R5RAMFS '
    struct.pack_into('<HBHBHHBHHHII',data,11,512,spc,reserved,nfats,rootentries,size//512,0xf8,fatsecs,32,64,0,0)
    struct.pack_into('<BBBI11s8s',data,36,0x80,0,0x29,0x04000000,b'R5 OFFLINE ',b'FAT12   ')
    data[510:512]=b'\x55\xaa'
    root=(reserved+fatsecs*nfats)*512
    start=root+rootentries*32
    if (size-start)//cluster>=4085:raise ValueError('not FAT12')
    fat=bytearray(fatsecs*512)
    fat[:3]=b'\xf8\xff\xff'
    items=[('DAT2',hdr[36:40]),('DAT3',hdr[40:44]),('DAT4',hdr[32:34])]
    for i,(name,payload) in enumerate(items):
        cl=i+2
        a=cl*3//2
        v=struct.unpack_from('<H',fat,a)[0]|(0xfff<<(4 if cl%2 else 0))
        struct.pack_into('<H',fat,a,v)
        e=root+i*32
        data[e:e+11]=name.encode().ljust(11,b' ')
        data[e+11]=0x21
        struct.pack_into('<HHI',data,e+24,0x5b61,cl,len(payload))
        pos=start+i*cluster
        data[pos:pos+len(payload)]=payload
    for i in range(nfats):
        pos=(reserved+i*fatsecs)*512
        data[pos:pos+len(fat)]=fat
    for i,(name,payload) in enumerate(items):
        entry=root+i*32
        cl,n=struct.unpack_from('<HI',data,entry+26)
        begin=start+(cl-2)*cluster
        if data[entry:entry+11].rstrip()!=name.encode() or data[begin:begin+n]!=payload:raise ValueError('readback')
    if len(data)!=size:raise ValueError('size')
    return bytes(data),items[-1][1]
