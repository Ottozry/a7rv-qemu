"""One separate, blank, isolated body. Test native framing, AE and cold load."""
from pathlib import Path
import runpy,tempfile,sys
d=runpy.run_path(str(Path(__file__).with_name('test-v6.py')))
Trial,QTest,application,Image,np=[d[k] for k in ('Trial','QTest','application','Image','np')]

class Optics(Trial):
    def tap(self,x,y):
        assert self.w.touch_event(1,x,y)
        QTest.qWait(180)
        assert self.w.touch_event(0,x,y)
        QTest.qWait(1050)
    def bounds(self,label,aspect,crop=0):
        w=self.w
        self.wait(lambda:w.shown and w.shown.aspect==aspect and w.shown.words[12]==crop,
                  condition='aspect or APS-C')
        self.wait(lambda:w.shown and w.shown.words[25]==w.native_crc,condition='matching plane')
        f=self.mark(label)
        assert self.data['steps'][-1]['match']
        width,height=((640,426),(568,426),(640,360),(426,426))[aspect]
        # Ignore every pixel covered by the AP layer or the MP text.
        rgba=np.array(Image.open(self.out/(label+'-raw.png')))
        empty=rgba[:,:,3]==0
        rgb=np.frombuffer(f.rgb,np.uint8).reshape(480,640,3)
        y,x=np.ogrid[:480,:640]
        valid=empty & (y>39) & (y<434)
        inside=(x>=(640-width)//2)&(x<(640+width)//2)&(y>=(480-height)//2)&(y<(480+height)//2)
        assert np.all(rgb[valid&~inside]==0)
        assert np.mean(rgb[valid&inside])>45
        self.data.setdefault('bounds',[]).append(dict(title=label,active=[width,height],
                        black=int((valid&~inside).sum()),crop=crop))
    def ae(self):
        self.key('4',1600)  # internal detent for A
        self.live()
        with tempfile.TemporaryDirectory(dir=self.folder,prefix='light_') as tmp:
            results=[]
            for value in (55,176):
                p=Path(tmp)/('grey%d.png'%value)
                Image.new('RGB',(640,480),(value,)*3).save(p)
                self.w.source.select(1,p)
                self.live(1)
                QTest.qWait(1300)
                f=self.mark('ae-'+str(value))
                av,tv,iso,_=f.exposure
                amp=125/tv*(400/av)**2*(iso/100)
                out=np.frombuffer(f.rgb,np.uint8).reshape(480,640,3)[185:265,255:385].mean()
                results.append(dict(input=value,av=av,tv=tv,iso=iso,gain=round(amp,3),mean=round(out,2)))
            self.data['ae']=results
            self.write()
            print('METER',results,flush=True)
            assert results[0]['gain']>results[1]['gain']*5
            assert all(95<r['mean']<145 for r in results)
            self.w.source.select(0)
            self.live()
    def execute(self):
        w=self.w
        try:
            self.guide()
            for c in 'ldr':self.key(c)
            assert w.vm.code=='c3effc9fa9cd4714'
            self.tap(282,176)
            for i,(value,title,y) in enumerate([(3,'square',268),(1,'four-three',169),
                                                (2,'wide',217),(0,'full',118)]):
                if i:
                    self.key('m')
                    self.key('e')
                self.tap(235,y)
                self.shutter()
                self.bounds(title,value)
            self.key('m')
            for c in 'dddeue':self.key(c)
            self.shutter()
            self.bounds('aps',0,1)
            self.ae()
            self.off()
            saved=(self.folder/'body.bin').read_bytes()
            self.click(w.restart)
            first=w.vm
            if '--recovery' in sys.argv:
                # Drop only this one readiness line in the test reader.
                # Do not alter the guest, virtual device, logs or body.
                reader=first.read_lines
                def simulate_missing(name):
                    return [line for line in reader(name) if not line.startswith('ADC_START unit=1 n=2 ')]
                first.read_lines=simulate_missing
            self.wait(lambda:w.vm.ready,130,'cold load')
            if '--recovery' in sys.argv:
                assert w.vm is not first and not w.vm.allow_adc_retry and first.adc_mask==1
                assert not first.armed and not (first.folder/'committed').is_file() and not first.running
                assert w.vm.instance==first.instance and saved==(self.folder/'body.bin').read_bytes()
                self.data['recovery']=dict(simulated_missing_adc=first.name,recovered=w.vm.name,body_unchanged=True)
            self.live()
            QTest.qWait(2200)
            self.bounds('aps-loaded',0,1)
            self.off()
            self.data['pass']=True
            self.write()
            print('PASS',self.out,flush=True)
        finally:
            if w.vm and w.vm.running:
                w.vm.stop()
                w.vm.proc.wait(35)
            w.close()

if __name__=='__main__':
    app=application()
    Optics('stock','framing').execute()
