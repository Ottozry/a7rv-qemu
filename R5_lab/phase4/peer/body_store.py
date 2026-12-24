"""Per-camera internal memory. Only the launcher's anonymous RAM is guest visible."""
from pathlib import Path
import hashlib, os, mmap, struct, subprocess, socket, re, time, shutil
from lifecycle import Lifecycle
BASE=Path(__file__).resolve().parent/'bodies'/'4.00'
SIZE=0x243375
HEADER=b'ILCE-7RM5/4.00/body-v5\n'
def directory(instance):
    if not re.fullmatch(r'[a-z][a-z0-9_]{0,23}',instance):raise ValueError('invalid instance')
    return BASE/instance
def validate(data):
    if len(data)!=SIZE or any(data[o:o+4]!=b'BK4\0' for o in (12,0xef00c)):
        raise ValueError('virtual body format')
    for start,length in ((0,976988),(0xef000,1393525)):
        s=data[start:start+length]
        if (s[4:8]!=b'\xaa'*4 or sum(struct.unpack_from('<II',s,24))!=length or
            sum(s[:32])+sum(s[36:])!=struct.unpack_from('<I',s,32)[0]):
            raise ValueError('invalid Backup record')
    return data
def decode(raw):
    data=validate(raw[len(HEADER)+32:])
    if raw[:len(HEADER)+32]!=HEADER+hashlib.sha256(data).digest():raise ValueError('virtual body checksum')
    return data
def commit(path,data):
    raw=HEADER+hashlib.sha256(validate(data)).digest()+data
    tmp=path.with_suffix('.tmp')
    with tmp.open('wb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    if decode(tmp.read_bytes())!=data:raise IOError('setting verification')
    if path.exists():
        prev=path.with_suffix('.prev')
        copy=path.with_suffix('.copy')
        shutil.copyfile(path,copy)
        decode(copy.read_bytes())
        os.replace(copy,prev)
    os.replace(tmp,path)

class BodyPower(Lifecycle):
    def prepare_body(self):
        """Optional one-time initialization under this body's exclusive lock."""
        pass
    def start(self,args,target):
        import fcntl
        self.started=time.monotonic()
        root=directory((self.path/'instance').read_text('ascii'))
        root.mkdir(parents=True,exist_ok=True)
        self.lock=(root/'inuse').open('ab')
        fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        self.slot=root/'body.bin'
        self.prepare_body()
        if (self.path/'factory').exists() and self.slot.exists():
            os.replace(self.slot,root/('before-reset-'+self.path.name+'.bin'))
        data=decode(self.slot.read_bytes()) if self.slot.exists() else b''
        self.sent=self.saved=0
        self.inputs=(self.path/'controls.bin').open('rb',buffering=0)
        self.stream,control=socket.socketpair()
        with control,os.fdopen(os.memfd_create('camera-settings'),'r+b') as ram:
            ram.truncate(0x400000)
            self.mem=mmap.mmap(ram.fileno(),0x400000)
            struct.pack_into('<II',self.mem,0,0x52355635,len(data))
            self.mem[65536:65536+len(data)]=data
            fd=control.fileno()
            args+=['-chardev',f'socket,id=standby,fd={fd}','-object','monitor-qmp,id=power_control,chardev=standby']
            ports=getattr(self,'board_fds',{})
            process=subprocess.Popen(args,pass_fds=(fd,ram.fileno(),*ports.values()),stdin=subprocess.DEVNULL,stdout=target,
                stderr=subprocess.STDOUT,env=dict(os.environ,R5_BODY_FD=str(ram.fileno()),
                    **{k:str(v) for k,v in ports.items()}))
        self.stream.setblocking(False)
        self.mark('loaded '+(hashlib.sha256(data).hexdigest() if data else 'factory'))
        return process
    def tick(self):
        _,_,_,read,saved,length,error,ready=struct.unpack_from('<8I',self.mem)
        if ready and self.sent-read<240:
            raw=self.inputs.read(16*(240-self.sent+read))
            for i in range(0,len(raw)//16*16,16):
                off=256+(self.sent%256)*16
                self.mem[off:off+16]=raw[i:i+16]
                self.sent+=1
                struct.pack_into('<I',self.mem,8,self.sent)
                self.at=time.monotonic()
            if len(raw)%16:self.inputs.seek(16*self.sent)
        if saved and saved!=self.saved:
            self.saved=saved
            try:
                if error or length!=SIZE:raise ValueError(f'guest sync {error} length {length}')
                data=validate(self.mem[65536:65536+length])
                with (self.path/'controls.bin').open('rb') as f:
                    f.seek((saved-1)*16)
                    action=struct.unpack('<i',f.read(4))[0]
                dest=self.slot if action==5 and (self.path/'off').exists() else self.path/'probe.bin'
                if dest==self.slot:
                    source=Path('../固件解包_A7R5_4.00/tar/0110_backup/SYSIPSX-DSLR/GL/CX89200_UC2.bin')
                    keys=slice(0x71d04,0x71d04+4632)
                    if data[keys]!=source.read_bytes()[keys]:raise ValueError('transient wiring')
                commit(dest,data)
                digest=hashlib.sha256(data).hexdigest()
                self.mark('saved '+digest)
                (self.path/('committed' if dest==self.slot else 'probed')).write_text(digest)
            except (OSError,ValueError) as exc:
                self.mark('failed '+str(exc))
                (self.path/'save-failed').write_text(str(exc))
        super().tick()
    def close(self):
        super().close()
        self.inputs.close()
        self.mem.close()
        self.lock.close()
