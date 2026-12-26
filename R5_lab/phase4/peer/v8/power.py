"""Local, bounded DMA channel. The guest only sees a RAM aperture."""
from v7.power import ArmPower
from .disk import Image,Fat,BUFSIZE,blank,check
import mmap,os,json,struct,time,threading,traceback,hashlib

from .formats import MAX_JPEG
SDF_STRIDE=MAX_JPEG+BUFSIZE
PORT_SIZE=8*BUFSIZE+2*SDF_STRIDE

class CardPower(ArmPower):
    max_gate=4
    def upload_original(self,packet):
        from .scene import STILL_PACKET,MAX_BYTES
        magic,kind,epoch,crop,iso,options,gate,count=struct.unpack('<8I',packet)
        check((magic,kind,crop,iso,options,gate)==(STILL_PACKET,1,0,0,0,0)
              and epoch and 0<count<=MAX_BYTES,'invalid still packet')
        original=self._read(count)
        # The sender transmits the matching preview only after the complete
        # original. Keep the previous scene available to an in-flight S2.
        self.scenes={**dict(list(self.scenes.items())[-1:]),epoch:original}
    def start(self,args,target):
        self.scenes={}
        self.sdf_cache={}
        with os.fdopen(os.memfd_create('r5-private-media'),'r+b') as ram:
            ram.truncate(PORT_SIZE)
            self.media=mmap.mmap(ram.fileno(),PORT_SIZE)
            self.board_fds={'R5_CARD_FD':ram.fileno()}
            proc=super().start(args,target)
        thread=threading.Thread(target=self._media,name='sd8',daemon=True)
        self.threads.append(thread)
        thread.start()
        return proc
    def prepare_body(self):
        if not (self.path/'factory').exists():
            from .firmware import inherit
            previous=inherit(self.slot)
            if previous:self.mark('copied verified '+previous+' settings')
        super().prepare_body()
        self.card_file=self.slot.with_name('slot1.r5sd')
        self.absent=(self.path/'no-card').is_file()
        if self.absent and not self.slot.parent.name.startswith('q8_'):
            raise ValueError('card control test needs an isolated body')
        zone=int((self.path/'clock-zone').read_text('ascii'))
        check(-720<=zone<=840,'invalid virtual clock')
        self.card=Image()
        if not self.absent and self.card_file.exists():
            self.card=Image.load(self.card_file)
            self.mark('slot1 loaded '+self.card.digest())
        else:
            self.card.put(0,blank())
            self.mark('slot1 '+('absent' if self.absent else 'blank'))
        self.restore=iter(self.card.extents())
        self.staging=None
        self.stills8=(b'',b'')
        self.capture_ticket=None
        self.off_sent=False
        self.drain_since=None
        self.pending_ticket=0
        self.denied=0
        self.last_pos=0
        struct.pack_into('<IIIi',self.media,0,0x38534452,int(not self.absent),int(time.time()),zone)
    def _transaction(self,op,pos,n):
        m=self.media
        if op==1:
            check(self.restore is not None,'card already started')
            extent=next(self.restore,None)
            if extent is None:
                self.restore=None
                self.card=None
                return 0,0
            pos,data=extent
            m[BUFSIZE:BUFSIZE+len(data)]=data
            return pos,len(data)
        if op==2:
            check(self.restore is None and self.staging is None and not self.absent)
            self.staging=Image()
            self.last_pos=0
        elif op==3:
            check(self.staging is not None and 0<n<=BUFSIZE and pos>=self.last_pos)
            self.staging.put(pos,m[BUFSIZE:BUFSIZE+n])
            self.last_pos=pos+n
        elif op==4:
            check(self.staging is not None)
            report=Fat(self.staging).summary()
            if pos==2:
                from .codec import describe
                number,=struct.unpack_from('<I',m,620)
                key=f'/DCIM/100MSDCF/DSC{number:05d}'
                if self.stills8[0]:
                    check(report['photos'].get(key+'.JPG')==describe(self.stills8[0])['sha256'],'JPEG readback')
                if self.stills8[1]:
                    check(report['raw'].get(key+'.ARW')==describe(self.stills8[1])['sha256'],'ARW readback')
                report.update(verified=key,seq=self.capture_ticket)
            digest=self.staging.save(self.card_file)
            self.staging=None
            with (self.path/'card.jsonl').open('a',encoding='ascii') as f:
                f.write(json.dumps(dict(report,reason=pos),sort_keys=True)+'\n')
            self.mark(f"slot1 saved {digest} photos={len(report['photos'])}")
            if pos==2:self.stills8=(b'',b'')
        elif op==5:self.staging=None
        elif op in (6,7):
            data=self.stills8[op-6]
            check(self.staging is None and 0<n<=BUFSIZE and pos+n<=len(data),'invalid still transfer')
            m[3*BUFSIZE:3*BUFSIZE+n]=memoryview(data)[pos:pos+n]
        else:raise ValueError('unknown media request')
        return 0,0
    def _decode_sdf(self,lane,req):
        from .codec import decode,describe
        m=self.media
        pos=1024+lane*64
        off=8*BUFSIZE+lane*SDF_STRIDE
        n,handle=struct.unpack_from('<II',m,pos+8)
        state=dict(lane=lane,seq=req,handle=handle)
        try:
            check(8<=n<=MAX_JPEG,'invalid SDF length')
            # Read and authenticate every DMA payload independently of the
            # filename. Repeated native look-ahead and DISP see the same
            # pixels. Keep at most eight LCD-size images for this boot.
            data=m[off:off+n]
            digest=hashlib.sha256(data).digest()
            item=self.sdf_cache.pop(digest,None)
            if item is None:
                rgb,report=decode(data)
                report.update(panel=describe(rgb))
            else:rgb,report=item
            self.sdf_cache[digest]=(rgb,report)
            if len(self.sdf_cache)>8:del self.sdf_cache[next(iter(self.sdf_cache))]
            state.update(report,cached=item is not None)
            m[off+MAX_JPEG:off+MAX_JPEG+len(rgb)]=rgb
            ret,crc=0,state['panel']['crc']
        except (OSError,SyntaxError,ValueError) as error:
            state['error']=str(error)
            ret,crc=1,0
        with (self.path/'sdf.jsonl').open('a',encoding='ascii') as f:
            f.write(json.dumps(state,sort_keys=True)+'\n')
        struct.pack_into('<II',m,pos+16,ret,crc)
        struct.pack_into('<I',m,pos+4,req)
    def _media(self):
        m=self.media
        try:
            from .engine import expose
            done=0
            while not self.finished.wait(.002):
                for lane in range(2):
                    req,ack=struct.unpack_from('<II',m,1024+64*lane)
                    if req!=ack:self._decode_sdf(lane,req)
                seq,ack=struct.unpack_from('<II',m,256)
                if seq!=ack:
                    check(seq==ack+1,'SD sequence')
                    req=struct.unpack_from('<III',m,264)
                    pos,n=self._transaction(*req)
                    struct.pack_into('<III',m,276,0,pos,n)
                    struct.pack_into('<I',m,260,seq)
                raw,encoded=struct.unpack_from('<II',m,516)
                if raw!=encoded:
                    check(raw==encoded+1,'photo ticket')
                    rejected,=struct.unpack_from('<I',m,532)
                    self.stills8=(b'',b'')
                    self.capture_ticket=raw
                    started=time.monotonic()
                    try:
                        check(not rejected,'camera is not in still mode')
                        jpeg,original,meta=expose(m,raw,self.scenes)
                        self.stills8=(jpeg,original or b'')
                        struct.pack_into('<I',m,616,len(self.stills8[1]))
                        struct.pack_into('<III',m,536,0,len(jpeg),meta['jpeg']['crc'])
                        del jpeg,original
                    except Exception as e:
                        (self.path/'capture-fault.log').write_text(traceback.format_exc(),encoding='utf8')
                        meta=dict(seq=raw,error=str(e))
                        struct.pack_into('<III',m,536,1,0,0)
                    meta['seconds']=round(time.monotonic()-started,3)
                    with (self.path/'capture.jsonl').open('a',encoding='ascii') as f:
                        f.write(json.dumps(meta,sort_keys=True)+'\n')
                    struct.pack_into('<I',m,520,raw)
                saved,=struct.unpack_from('<I',m,524)
                if done!=saved:
                    done=saved
                    status,=struct.unpack_from('<I',m,600)
                    with (self.path/'storage.jsonl').open('a',encoding='ascii') as f:
                        f.write(json.dumps(dict(seq=done,status=status))+'\n')
                    if done==self.capture_ticket:self.stills8=(b'',b'')
        except Exception:
            if not self.finished.is_set():
                (self.path/'card-fault.log').write_text(traceback.format_exc(),encoding='utf8')
                self.mark('card failed')
                struct.pack_into('<I',m,276,1)
                struct.pack_into('<I',m,260,struct.unpack_from('<I',m,256)[0])
    def tick(self):
        struct.pack_into('<I',self.media,8,int(time.time()))
        pending,=struct.unpack_from('<I',self.media,512)
        blocked,why=struct.unpack_from('<II',self.media,664)
        if pending!=self.pending_ticket or blocked!=self.denied:
            with (self.path/'shutter.jsonl').open('a',encoding='ascii') as log:
                if pending!=self.pending_ticket:
                    log.write(json.dumps(dict(seq=pending))+'\n')
                if blocked!=self.denied:
                    log.write(json.dumps(dict(blocked=why))+'\n')
            self.pending_ticket,self.denied=pending,blocked
        if not self.off_sent and (self.path/'off').exists():
            consumed,=struct.unpack_from('<I',self.mem,12)
            if 16*consumed!=os.fstat(self.inputs.fileno()).st_size:
                self.drain_since=None
            elif self.drain_since is None:
                self.drain_since=time.monotonic()
            elif time.monotonic()-self.drain_since>=.35:
                self.off_sent=True
                self.mark('slot1 draining')
                struct.pack_into('<I',self.media,320,1)
        if self.off_sent==1:
            ack,status=struct.unpack_from('<II',self.media,324)
            if ack==1 or (self.path/'card-fault.log').exists():
                if status or not ack:
                    (self.path/'save-failed').write_text('card sync failed')
                else:
                    self.mark('slot1 synced')
                    (self.path/'sd-synced').touch()
                self.off_sent=2
        super().tick()
    def close(self):
        super().close()
        if not any(t.is_alive() for t in self.threads):self.media.close()
