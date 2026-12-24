"""Offline cross-checks against original CPIR pixels, AP reads and guest traces.
Data is read from *finished* local tests, never from the user's saved body.
"""
from pathlib import Path
import hashlib,json,re,struct,zlib
import numpy as np
from PIL import Image
from .boot import RESOURCE,IMAGE

BASE=Path(__file__).resolve().parents[1]
PROOF=BASE/'proof/v7'
VERSION=json.loads((BASE/'v7/version.json').read_bytes())
ORDERS=(('201b',0,20),('200e',20,60),('2036',60,72),('201d',72,88))
REQUIRED='0xb0e026 0x851b28 0x84c30e 0x85f910 0x865438 0x85f9c4 0x33aa30 0x85a0a2 0x30e314 0x31a970 0x31b3ac 0x95f430 0x893636 0x892f4a 0x893f12 0x89392c'.split()

def read(p):return json.loads(p.read_bytes())
def sha(d):return hashlib.sha256(d).hexdigest()
def crc(d):return '%08x'%zlib.crc32(d)
def check(v,msg):
    if not v:raise ValueError(str(msg))

def assets():
    for f in (BASE/'out/qemu-r5-v7',BASE/'out/qemu-r5-cp7',BASE/'out/cp-observer.so',
              BASE/'v7/_linux/unicorn/lib/libunicorn.so.2',RESOURCE,IMAGE):
        check(sha(f.read_bytes())==VERSION[f.name],f)
    d=RESOURCE.read_bytes()
    check(struct.unpack_from('<4s6I',d)==(b'CPIR',1,len(d),28,20,668,20),'catalog')
    result=[]
    offset=0x3460
    for n,w,h,fmt,*_ in struct.iter_unpack('<IHHI4H',d[28:28+20*668]):
        stride=(w+7)&~7
        result.append((d[offset:offset+2*h*stride],w,h,stride))
        offset+=n
    check(offset==len(d),'CPIR length')
    return result

def startup(obj):
    check(obj['sha256']==VERSION['cpapp-b.bin'] and obj['board']==VERSION['qemu-r5-cp7'],'CP digest')
    check(obj['rtos_idle'] and not obj['faults'] and not obj['full_device_boot'],'RTOS')
    check(all(obj['milestones'].get(hex(k)) for k in (0x108000,0x108398,0x5f0a50)),'boot PCs')
    check(len(obj['idle_samples'])>=2 and len(obj['pages'])==5,'CP sample count')
    irq=[]
    for i in range(4):
        irq.append(obj['exceptions'][f'5 [IRQ] on CPU {i}'])
        check(irq[-1]>0 and all(obj['samples'][j][i]['R15']=='005cc278' for j in obj['idle_samples'][-2:]),'CPU'+str(i))
    return dict(irq=irq,seconds=obj['seconds'],translated=obj['translated_addresses'],idle_samples=len(obj['idle_samples']))

def graphics(g):
    check(g['cpImg']==VERSION['cpImg.dat'] and g['count']==g['pcs']['0x545d88']==668,'CpIrmInitialize')
    check(all(g['pcs'][hex(k)] for k in (0x546c1c,0x547280,0x61f0f2,0x61b1f6,0x620d32)),'widget constructors')

def dma(w,catalog):
    cmds=w['commands']
    check(len(cmds)==w['pcs']['0x546520']==w['pcs']['0x546e70'],'blitter count')
    check(w['pcs']['0x626c2a']==3 and all(w['pcs'][key]==1 for key in ['0x1673a8','0x166534','0x167e80']),'views')
    b=bytearray(struct.pack('<I',len(cmds)))
    for op in cmds:
        group,idx,x,y,width,height,stride,size=op
        data,bw,bh,pitch=catalog[idx]
        check((width,height,stride,size)==(bw,bh,pitch,len(data)),('bitmap',idx))
        b.extend(struct.pack('<HHhhHHHH',*op))
        b.extend(data)
    check(len(b)==w['bytes'] and crc(b)==w['crc'],'native bitmap CRC')
    return len(cmds)

def verify_session(p,catalog,*,control=False):
    check(not (p/'lcd.font').exists() and not (p/'cp-fault.log').exists(),(p,'font or fault'))
    boot=startup(read(p/'cp-boot.json'))
    graphics(read(p/'cp-graphics.json'))
    guest=read(p/'guest.json')
    meta=guest['v7']
    for k,f in [('cp','cpapp-b.bin'),('cpImg','cpImg.dat'),('observer','cp-observer.so'),('board','qemu-r5-v7')]:
        check(meta[k]==VERSION[f],(p,k))
    check(not guest['panic'] and not guest['observations']['exception'] and meta['sha256']==guest['ramfs'],'AP')
    log=(p/'gpe.log').read_text('utf8',errors='replace')
    rows=[json.loads(x) for x in (p/'cp.jsonl').read_text('ascii').splitlines()]
    stats,=re.findall(r'^IM_SUM (.*)$',log,re.M)
    stats={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',stats)}
    screen=(p/'dial.log').read_text('ascii')
    actual=[(k,int(a),int(b)) for k,a,b in re.findall(r'^AP_NOTIFY op=(201b|200e|2036|201d) arg=(-?\d+) extra=(-?\d+)',screen,re.M)]
    applied=re.findall(r'^CP7_APPLY seq=(\d+) av=(\d+) tv=(\d+) iso=(\d+) mm=(-?\d+) crc=([0-9a-f]+)',log,re.M)
    displays=re.findall(r'^CP7_OSD seq=(\d+) commands=(\d+) bytes=(\d+) crc=([0-9a-f]+) auto=(\d+)',log,re.M)
    check(stats['sent']==stats['ack']==stats['ap_read']==screen.count('AP_NOTIFY op=') and
          stats['fail']==stats['warnings']==stats['drops']==0,(p,'transport',stats))
    common=dict(id=p.name,firmware=meta['key'],ap=meta['ap'],kernel=meta['kernel'],boot=boot,stats=stats)
    if control:
        check(len(rows)==1 and rows[0].get('control') and not actual and not applied and not displays and
              stats['sent']==stats['frames']==0,'negative control')
        return dict(**common,jobs=0,reads=0)
    check(len(applied)==len(displays)==len(rows)>0 and stats['pending']==0,(p,'jobs',len(applied),len(displays),len(rows)))
    prev=b''
    expected=[]
    count=0
    for seq,(r,cp,draw) in enumerate(zip(rows,applied,displays),1):
        pkt=bytes.fromhex(r['payload'])
        check(len(pkt)==88 and r['seq']==seq and all(r['pcs'].get(k) for k in REQUIRED),'ARM code execution')
        mm=struct.unpack_from('<b',pkt,82)[0]
        av=struct.unpack_from('<I',pkt,8)[0]
        num,tv=struct.unpack_from('<II',pkt,28)
        iso=pkt[68]
        check((av,num,tv,iso,mm,crc(pkt))==(r['av'],1,r['tv'],r['iso_code'],r['mm'],r['crc']),'payload semantics')
        check(tuple(map(str,(seq,av,tv,iso,mm,crc(pkt))))==cp,(p,seq,'board CRC'))
        check(mm==int(3*r['error']/256),'signed meter')
        w=r['widgets']
        n=dma(w,catalog)
        count+=n
        check(tuple(map(str,(seq,n,w['bytes'],w['crc'],int(w['auto']))))==draw,'bitmap receipt')
        for (op,a,b),v in zip(ORDERS,[(av,0),(num,tv),(iso,0),(mm,1)]):
            check(struct.unpack_from('<I',pkt,a)[0]==(int(op,16)<<16)|6,'op')
            if pkt[a:b]!=prev[a:b]:expected.append((op,*v))
        prev=pkt
    check(actual==expected,(p,'independent AP ordered reads',len(actual),len(expected),
                          [(a,b) for a,b in zip(actual,expected) if a!=b][:3]))
    check(all(any(e[0]==key for e in actual) for key,*_ in ORDERS),'notifications')
    return dict(**common,jobs=len(rows),reads=len(actual),blits=count,widgets=rows[0]['widgets']['messages'])

def pixels(p,index,catalog):
    step=read(p/'steps.json')[index]
    row=[json.loads(x) for x in (p/'cp.jsonl').read_text('ascii').splitlines()][step['words'][29]-1]
    lcd=np.asarray(Image.open(p/'lcd'/step['lcd']).convert('RGB'))
    check(crc(lcd.tobytes())=='%08x'%step['words'][31],'frame CRC')
    check(step['words'][6:9]==[row['av'],row['tv'],row['iso']],'exposure on LCD')
    count=[0,0,0]
    wrong=[0,0,0]
    for group,idx,x,y,w,h,pitch,size in row['widgets']['commands']:
        raw=catalog[idx][0]
        src=np.frombuffer(raw,dtype='<u2').reshape(h,pitch)[:,:w]
        mask=(src&15)==15
        rgb=np.stack([((src>>shift)&15)*17 for shift in (12,8,4)],axis=2)
        count[group]+=int(mask.sum())
        wrong[group]+=int(np.any(rgb[mask]!=lcd[y:y+h,x:x+w][mask],axis=1).sum())
    check(min(count)>0 and sum(wrong)==0,(index,count,wrong))
    return dict(frame=step['lcd'],seq=row['seq'],iso=row['iso'],av=row['av'],tv=row['tv'],
                mm=row['mm'],auto=row['widgets']['auto'],opaque=count,wrong=wrong,op_crc=row['widgets']['crc'],
                crc=row['crc'],frame_crc=crc(lcd.tobytes()))

def meter(raw):
    # Compare the main processor's own transparent layer, before any CP blit.
    with Image.open(raw) as im:
        check(im.mode=='RGBA' and im.size==(640,480),'native AP plane')
        return sha(im.crop((300,440,405,477)).tobytes())

def pair(yes,no,catalog):
    def experiment(p,control):
        summary=verify_session(p,catalog,control=control)
        steps=read(p/'steps.json')
        check(len(steps)==10 and not any(s['bad'] or s['error'] for s in steps),'experiment')
        mm=[meter(p/'captures'/steps[k]['capture']) for k in (5,6,9)]
        summary.update(meter=mm,steps=[x['label'] for x in steps],
                       keys=(p/'keys.in').read_text('ascii'),controls=sha((p/'controls.bin').read_bytes()),
                       initial=re.search(r'\tloaded ([a-f0-9]{64})',(p/'power.tsv').read_text())[1])
        return summary
    a=experiment(yes,False)
    b=experiment(no,True)
    for k in ('firmware','kernel','ap','initial','steps','keys','controls'):
        check(a[k]==b[k],'control mismatch '+k)
    check(a['meter'][0]==a['meter'][2]!=a['meter'][1] and b['meter']==a['meter'][:1]*3,'M.M. response')
    check([x[:16] for x in a['meter'][:2]]==['155f7e6cacbd8bb5','14e4898562e61ddc'],'reference AP glyphs')
    frames=[pixels(yes,i,catalog) for i in (0,4,5,6,7,8,9)]
    check([(x['av'],x['tv'],x['iso'],x['mm']) for x in (frames[2],frames[3],frames[-1])]==
          [(400,125,100,0),(560,125,100,-3),(560,60,100,0)],'manual sequence')
    check(frames[0]['auto'] and not frames[-1]['auto'],'ISO AUTO')
    return dict(enabled=a,disabled=b,pixels=frames,opaque=sum(sum(x['opaque']) for x in frames),
                differences=sum(sum(x['wrong']) for x in frames))

def benchmark():
    runs=[]
    for name in ('bench','bench-repeat'):
        obj=read(PROOF/(name+'.json'))
        graphics(obj['graphics'])
        summary=obj['summary']
        check(summary['count']==summary['duplicates_suppressed']==summary['lcd_jobs']>=562 and
              all(k in summary['pc'] for k in REQUIRED),'sweep')
        runs.append(dict(boot=startup(obj['boot']),**summary))
    for key in ('bitmaps','count','sha256','lcd_sha256'):
        check(runs[0][key]==runs[1][key],key)
    return runs

