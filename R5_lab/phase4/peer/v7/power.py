"""Anonymous CP mailbox. Only the local virtual devices share this page."""
import hashlib, json, struct, threading, time, traceback, zlib
from v6.power import ImagingPower
from .boot import devices
from .native import Task
from .widgets import Widgets

OFFSET=0x304000
class ArmPower(ImagingPower):
    native_widgets=True
    def prepare_body(self):
        from .firmware import inherit
        if not (self.path/'factory').exists() and inherit(self.slot):
            self.mark('copied verified v6 settings')
        # A wake request belongs to exactly the commit that went to sleep.
        # If another window saved a newer body, leave it alone.
        wake=self.path/'wake-body'
        if wake.exists():
            from body_store import decode
            if hashlib.sha256(decode(self.slot.read_bytes())).hexdigest()!=wake.read_text('ascii'):
                raise ValueError('saved camera changed since sleep')
            self.mark('wake body verified')
    def start(self,args,target):
        ident=(self.path/'instance').read_text('ascii')
        self.control=(self.path/'control-cp-off').is_file()
        if self.control and not ident.startswith('q7_'):
            raise ValueError('control test requires a disposable camera')
        self.last_request=0
        self.waiting_since=None
        process=super().start(args,target)
        t=threading.Thread(target=self._run_cp,name='cp7',daemon=True)
        self.threads.append(t)
        t.start()
        return process
    def _run_cp(self):
        try:
            pages=devices(self.path,self.finished)
            task=Task(pages)
            widgets=Widgets(task,pages)
            (self.path/'cp-graphics.json').write_text(json.dumps(widgets.boot,indent=2)+'\n')
            if self.finished.is_set():return
            self.mark('cp7 RTOS initialized, ARM jobs ready')
            v=self.video
            with (self.path/'cp.jsonl').open('w',encoding='ascii',buffering=1) as log:
                while not self.finished.wait(.003):
                    seq,ack=struct.unpack_from('<II',v,OFFSET)
                    if seq==ack:continue
                    if seq!=ack+1 or ack!=self.last_request:raise ValueError('exposure mailbox sequence')
                    req=struct.unpack_from('<7i',v,OFFSET+8)
                    if self.control:
                        self.mark('cp7 negative control, ARM exposure suppressed')
                        log.write(json.dumps(dict(seq=seq,request=req,control=True))+'\n')
                        return
                    started=time.perf_counter()
                    payload,record=task.run(*req)
                    state=bytes(v[OFFSET+256:OFFSET+308])
                    layouts=bytes(v[OFFSET+320:OFFSET+584])
                    pixels,record['widgets']=widgets.render(state,layouts,payload)
                    if self.finished.is_set():return
                    if len(payload)!=88 or record['seq']!=seq:raise ValueError('invalid exposure response')
                    ms=round((time.perf_counter()-started)*1000,3)
                    record.update(request=req,ms=ms,crc=f'{zlib.crc32(payload):08x}',payload=payload.hex())
                    log.write(json.dumps(record,separators=(',',':'))+'\n')
                    v[OFFSET+64:OFFSET+64+88]=payload
                    v[0x200000:0x200000+len(pixels)]=pixels
                    struct.pack_into('<III',v,OFFSET+36,len(pixels),
                                     int(record['widgets']['auto']),zlib.crc32(pixels))
                    self.last_request=seq
                    # The AP board owns seq. Publish the acknowledgement last.
                    struct.pack_into('<I',v,OFFSET+4,seq)
        except Exception:
            if not self.finished.is_set():
                (self.path/'cp-fault.log').write_text(traceback.format_exc(),encoding='utf8')
                self.mark('cp7 failed')
    def tick(self):
        super().tick()
        if self.control:return
        seq,ack=struct.unpack_from('<II',self.video,OFFSET)
        if seq==ack:self.waiting_since=None
        elif self.waiting_since is None:self.waiting_since=time.monotonic()
        elif time.monotonic()-self.waiting_since>5 and not (self.path/'cp-fault.log').exists():
            (self.path/'cp-fault.log').write_text(f'CP timeout seq={seq} ack={ack}\n')
            self.mark('cp7 failed')

