"""Run stock RTOS constructors and a repeatable sweep of native AE jobs."""
from pathlib import Path
import sys,time,json,random,itertools,tempfile,statistics,struct,hashlib,argparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from v7 import boot
from v7.native import Task,REQUIRED
from v7.widgets import Widgets
# Observed inputs from stock 4.00 in the finder. No glyph IDs, coordinates
# or character sets are supplied other than each native panel's LIRO record.
MP_AUTO=bytes.fromhex('00010000000000000100000000000000000100000200000000010000000000000001000000000000000000000000000001000000')
MP_FIXED=bytes.fromhex('00000000000000000000000064000000000100000100000000010000000000000001000000000000000000000000000001000000')
LAYOUT=b''.join(bytes.fromhex(s).ljust(88,b'\0') for s in (
    '0100030001000100a501b901120020000b0000000100000000000000',
    '0100040001000100c700bd01120020000b0000000100000000000000',
    '01000500010001003900bd01120020000b0000000100000000000000'))
IRIS=[400,450,500,560,630,710,800,900,1000,1100,1300,1400,1600]
SHUTTER=[2,3,4,5,6,8,10,13,15,20,25,30,40,50,60,80,100,125,160,200,250,320,400,500,640,800,1000,1250,1600,2000,2500,3200,4000]
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--report',type=Path)
    p.add_argument('--samples',type=int,default=360)
    opt=p.parse_args()
    if not __debug__:raise RuntimeError('run with assertions')
    with tempfile.TemporaryDirectory() as tmp:
        state=boot.devices(Path(tmp))
        info=json.loads((Path(tmp)/'cp-boot.json').read_text())
    print('boot',info['seconds'],info['rtos_idle'],info['translated_addresses'],flush=True)
    c=Task(state)
    widgets=Widgets(c,state)
    glyphs=hashlib.sha256()
    seen=[set(),set(),set()]
    draws=[]
    elapsed=[]
    cases={}
    hashes=hashlib.sha256()
    def run(*args):
        m,i,t,s,iso,b,light=args
        st=time.perf_counter()
        try:
            packet,r=c.run(*args)
            elapsed.append((time.perf_counter()-st)*1000)
            assert len(packet)==88 and all(r['pcs'][hex(x)] for x in REQUIRED)
            assert [struct.unpack_from('<I',packet,n)[0]>>16 for n in (0,20,60,72)]==[0x201b,0x200e,0x2036,0x201d]
            assert struct.unpack_from('<b',packet,82)[0]==r['mm'] and r['mm']==int(3*r['error']/256)
            assert all(not x for x in c.notify(False)), 'duplicate CP publication'
            assert r['av'] in IRIS and r['tv'] in SHUTTER
            if m in (4,5):assert r['av']==IRIS[i]
            if m in (3,5):assert r['tv']==SHUTTER[t]
            if iso:assert r['iso_code']==iso
            else:assert 100<=r['iso']<=12800
            hashes.update(packet)
            panel=bytearray(MP_FIXED if iso else MP_AUTO)
            if iso:struct.pack_into('<I',panel,12,r['iso'])
            b,w=widgets.render(bytes(panel),LAYOUT,packet)
            assert w['auto']==(not iso) and {v[0] for v in w['commands']}=={0,1,2}
            assert len(w['commands'])==w['pcs']['0x546520']==w['pcs']['0x546e70']
            assert all(w['pcs'][hex(pc)]==1 for pc in (0x1673a8,0x166534,0x167e80))
            for group,idx,*_ in w['commands']:seen[group].add(idx)
            draws.append(len(w['commands']))
            glyphs.update(b)
            return {k:r[k] for k in ('av','tv','iso','mm','error','light','selected','line','bias')}
        except Exception:
            print('fail',c.seq,args,locals().get('r',{}),flush=True)
            raise
    cases['meter']=[run(5,0,17,0,11,0,k) for k in (32768,65536,131072)]
    assert [x['mm'] for x in cases['meter']]==[-3,0,3]
    for i in range(13):run(5,i,17,0,11,0,65536)
    for i in range(33):run(5,0,i,0,11,0,65536)
    for iso in range(8,42):run(5,0,17,0,iso,0,65536)
    cases['bias']=[run(4,0,17,0,11,b,65536) for b in (-6,0,6)]
    assert [x['tv'] for x in cases['bias']]==[250,125,60]
    cases['modes']={}
    for mode in range(1,6):
        line=[run(mode,3,17,0,0,0,2**n) for n in range(8,19)]
        cases['modes'][mode]=line
        assert len({(r['av'],r['tv'],r['iso']) for r in line})>=4
        energy=[sum(r['selected']) for r in line]
        assert energy==sorted(energy)
    for m,idx,v,l in itertools.product(range(1,6),(0,1),(0,8,41),(256,364089)):
        run(m,12*idx,32*idx,12*idx-3,v,60*idx-30,l)
    rng=random.Random(700)
    for _ in range(opt.samples):
        run(rng.randint(1,5),rng.randrange(13),rng.randrange(33),rng.randrange(-3,10),
            rng.choice((0,rng.randint(8,41))),rng.randint(-30,30),rng.randint(256,364089))
    assert run(5,0,17,0,11,0,65536)==cases['meter'][1]
    for idx,x in enumerate((0,13,33,-4,42,31,0)):
        req=[1,0,17,0,11,0,65536]
        req[idx]=x
        try:c.run(*req)
        except ValueError:continue
        raise AssertionError('invalid input accepted')
    for addr,_ in boot.PAGES[:3]:
        obj=state.copy()
        obj[addr]=bytes(len(obj[addr]))
        try:Task(obj)
        except RuntimeError:continue
        raise AssertionError('uninitialized device accepted')
    summary=dict(count=c.seq,invalid_inputs_rejected=7,missing_devices_rejected=3,
                 lcd_jobs=len(draws),bitmaps=sum(draws),unique_bitmaps=list(map(len,seen)),lcd_sha256=glyphs.hexdigest(),
                 median_ms=round(statistics.median(elapsed),3),p95_ms=round(sorted(elapsed)[int(.95*len(elapsed))],3),
                 sha256=hashes.hexdigest(),pc=[hex(a) for a in REQUIRED],duplicates_suppressed=c.seq)
    print('PASS',summary)
    if opt.report:
        opt.report.parent.mkdir(exist_ok=True,parents=True)
        opt.report.write_text(json.dumps(dict(summary=summary,cases=cases,boot=info,graphics=widgets.boot),indent=2)+'\n')
if __name__=='__main__':main()
