"""Sparse snapshots of the private 1 GiB FAT32 card. Never open a host disk.

Records contain only non-zero 4 KiB pages from the guest block device.
The DCF tree is read back independently, without asking the guest or opening
an exported JPEG. Guest strings never form part of a host pathname.
"""
import hashlib,os,re,struct,zlib
from pathlib import Path
from .formats import MAX_RAW,MAX_JPEG

CAP=1<<30
PAGE=4096
EMPTY=bytes(PAGE)
MAGIC=b'R5SD8\r\n\x1a'
HEAD=struct.Struct('<8sII32s')
REC=struct.Struct('<III')
BUFSIZE=1<<20

def blank():
    # 1 GiB FAT32 superfloppy, 4 KiB clusters. FSInfo and its backup.
    raw=bytearray((32+2048*2+8)*512)
    raw[:11]=b'\xeb\x58\x90MSDOS5.0'
    struct.pack_into('<HBHBHHBHHHII',raw,11,512,8,32,2,0,0,248,0,63,255,0,2097152)
    struct.pack_into('<IHHIHH',raw,36,2048,0,0,2,1,6)
    struct.pack_into('<BBBI11s8s',raw,64,128,0,41,0x074d3508,b'NO NAME    ',b'FAT32   ')
    raw[510:512]=b'\x55\xaa'
    raw[512:516]=b'RRaA'
    struct.pack_into('<4sII',raw,512+484,b'rrAa',261627,3)
    raw[1022:1024]=b'\x55\xaa'
    raw[3072:4096]=raw[:1024]
    for sector in (32,2080):
        struct.pack_into('<III',raw,sector*512,0xffffff8,0xfffffff,0xfffffff)
    return bytes(raw)

def check(ok,why='corrupt virtual card'):
    if not ok:raise ValueError(why)

class Image:
    def __init__(self):
        self.pages={}
    def put(self,offset,data):
        size=len(data)
        check(not (size%PAGE or offset%PAGE) and 0<=offset<=CAP-size,'card DMA range')
        for i in range(0,size,PAGE):
            page=bytes(data[i:i+PAGE])
            n=(offset+i)//PAGE
            if page!=EMPTY:self.pages[n]=page
            else:self.pages.pop(n,None)
    def get(self,offset,size):
        check(0<=size<=32*BUFSIZE and 0<=offset<=CAP-size,'read range')
        blocks=range(offset//PAGE,(offset+size+PAGE-1)//PAGE)
        i=offset%PAGE
        return b''.join(self.pages.get(k,EMPTY) for k in blocks)[i:i+size]
    def extents(self):
        first=prev=-1
        data=bytearray()
        for k in sorted(self.pages):
            if data and (k!=prev+1 or len(data)==BUFSIZE):
                yield first*PAGE,bytes(data)
                data.clear()
            if not data:first=k
            data.extend(self.pages[k])
            prev=k
        if data:yield first*PAGE,bytes(data)
    def digest(self):
        sha=hashlib.sha256(struct.pack('<I',CAP))
        for offset,block in self.extents():
            sha.update(struct.pack('<II',offset,len(block)))
            sha.update(block)
        return sha.hexdigest()
    def check(self):
        b=self.get(0,512)
        check(b[510:]==b'\x55\xaa' and b[82:90]==b'FAT32   ','invalid FAT32 boot sector')
        check(struct.unpack_from('<HBHB',b,11)==(512,8,32,2) and
              struct.unpack_from('<II',b,32)==(CAP//512,2048) and
              struct.unpack_from('<I',b,44)[0]==2,'unsupported virtual SD geometry')
        check(self.get(32*512,2048*512)==self.get(2080*512,2048*512),'FAT mirrors disagree')
        return self
    def save(self,dst):
        self.check()
        digest=self.digest()
        dst=Path(dst)
        backup=dst.with_suffix('.prev')
        if dst.is_symlink() or dst.parent.is_symlink() or backup.is_symlink():
            raise ValueError('invalid card path')
        previous=dst.exists()
        if previous:
            # Validate the committed generation before replacing anything.
            old=self.load(dst)
            if old.pages==self.pages:return digest
            del old
        import tempfile
        # The body lock covers all writers. Both candidates are created on
        # the same volume, flushed and independently reopened before rename.
        def install(path,copy=False):
            tmp=None
            try:
                with tempfile.NamedTemporaryFile('w+b',dir=dst.parent,delete=False,
                        prefix='slot1-',suffix='.part') as out:
                    tmp=Path(out.name)
                    if copy:
                        # Stream the original compressed bytes, keeping an
                        # independent backup without recompressing every ARW.
                        saved=hashlib.sha256()
                        with dst.open('rb') as src:
                            while part:=src.read(BUFSIZE):
                                out.write(part)
                                saved.update(part)
                    else:
                        out.write(HEAD.pack(MAGIC,CAP,len(self.pages),bytes.fromhex(digest)))
                        for offset,block in self.extents():
                            content=zlib.compress(block,1)
                            out.write(REC.pack(offset,len(block),len(content)))
                            out.write(content)
                    out.flush()
                    os.fsync(out.fileno())
                if copy:
                    actual=hashlib.sha256()
                    with tmp.open('rb') as src:
                        while part:=src.read(BUFSIZE):actual.update(part)
                    if saved.digest()!=actual.digest():raise IOError('backup verification failed')
                elif self.load(tmp).pages!=self.pages:raise IOError('card verification failed')
                os.replace(tmp,path)
            finally:
                if tmp is not None:tmp.unlink(missing_ok=True)
        if previous:install(backup,True)
        install(dst)
        return digest
    @classmethod
    def load(cls,path):
        check(path.is_file() and not path.is_symlink() and not path.parent.is_symlink(),'invalid card file')
        card=cls()
        with path.open('rb') as f:
            def take(n):
                data=f.read(n)
                check(len(data)==n,'truncated card')
                return data
            magic,size,pages,digest=HEAD.unpack(take(HEAD.size))
            check(magic==MAGIC and size==CAP and 0<pages<=CAP//PAGE,'invalid card header')
            end=0
            while (header:=f.read(REC.size)):
                check(len(header)==REC.size)
                offset,n,compressed=REC.unpack(header)
                check(offset>=end and 0<n<=BUFSIZE and 0<compressed<=BUFSIZE+4096)
                stream=zlib.decompressobj()
                part=stream.decompress(take(compressed),n+1)
                check(len(part)==n and stream.eof and not stream.unused_data,'invalid card extent')
                card.put(offset,part)
                end=offset+n
        check(len(card.pages)==pages and card.digest()==digest.hex(),'card checksum mismatch')
        return card.check()
    def export(self,path):
        # The caller supplies a new regular file in a chosen directory.
        with path.open('xb') as out:
            for pos,data in self.extents():
                out.seek(pos)
                out.write(data)
            out.truncate(CAP)

class Fat:
    """Read-only verifier of the FAT chains and short DCF names."""
    def __init__(self,image):
        self.disk=image.check()
        self.files={}
        self.fat=self.disk.get(32*512,2048*512)
        self.allocated=set()
        self.walk(2,'')
    def chain(self,first):
        while first<0xffffff8:
            check(2<=first<261630 and first not in self.allocated,'invalid or cross-linked cluster')
            self.allocated.add(first)
            yield (first-2)*PAGE+4128*512
            first=struct.unpack_from('<I',self.fat,first*4)[0]&0xfffffff
    def walk(self,cluster,parent):
        check(parent.count('/')<32,'directory depth')
        ended=False
        for offset in self.chain(cluster):
            if ended:continue
            buf=self.disk.get(offset,PAGE)
            for i in range(0,PAGE,32):
                d=buf[i:i+32]
                if not d[0]:
                    ended=True
                    break
                if d[0] in (0xe5,46) or d[11]&8:continue
                base=d[:8].rstrip(b' ')
                ext=d[8:11].rstrip(b' ')
                path=parent+'/'+(base+(b'.'+ext if ext else b'')).decode('ascii','replace')
                index=struct.unpack_from('<H',d,20)[0]<<16|struct.unpack_from('<H',d,26)[0]
                if d[11]&16:self.walk(index,path)
                else:
                    length=struct.unpack_from('<I',d,28)[0]
                    segments=list(self.chain(index)) if index else []
                    check(length<=len(segments)*PAGE,'short chain '+path)
                    self.files[path]=(length,segments)
    def chunks(self,path):
        n,offsets=self.files[path]
        check(n<=(MAX_RAW if path.endswith('.ARW') else MAX_JPEG),'oversized camera file')
        for o in offsets:
            if n<=0:break
            length=min(n,PAGE)
            yield self.disk.pages.get(o//PAGE,EMPTY)[:length]
            n-=length
        check(n==0,'truncated file')
    def read(self,path):
        return b''.join(self.chunks(path))
    def file_hash(self,path):
        sha=hashlib.sha256()
        for part in self.chunks(path):sha.update(part)
        return sha.hexdigest()
    def originals(self):
        return sorted(p for p in self.files if re.fullmatch('/DCIM/100MSDCF/DSC[0-9]{5}[.](JPG|ARW)',p))
    def pictures(self):
        return sorted(p for p in self.files if re.fullmatch('/DCIM/[0-9]{3}[A-Z0-9_]{5}/[A-Z0-9_]{8}[.]JPG',p))
    def summary(self):
        return dict(digest=self.disk.digest(),capacity=CAP,allocated=len(self.allocated),
                    files={p:n for p,(n,_) in sorted(self.files.items())},
                    photos={p:self.file_hash(p) for p in self.pictures()},
                    raw={p:self.file_hash(p) for p in self.originals() if p.endswith('.ARW')})
