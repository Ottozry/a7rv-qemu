"""Validate raw guest records and summarize what actually ran. No boot required."""
from pathlib import Path
import re,hashlib,json,sys
from profile_counts import ROOT,FW,count
NAMES=('survey','events','fifo','links','pe','av','sysv','media','sp','compact','panel','lcd','clock','origin')
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def require(ok,error):
    if not ok:raise ValueError(str(error))
def read(p):return p.read_text(encoding='utf8',errors='replace')
def analyze(d):
    name=d.name
    m=json.loads((d/'guest.json').read_bytes())
    b=m['build']
    raw=d/'guest.log'
    require(m['experiment']==name and sha(raw)==m['log_sha256'] and sha(d/'guest.dtb')==m['dtb'],name)
    require(m['kernel']==sha(FW/'fs/nflasha3/vmlinux.bin'),name+' kernel')
    if m.get('av_camera'):require(m['av_camera']==sha(FW/'fs/nflasha3/av-cam.bin'),name+' camera')
    require(m['ramfs']==b['sha256'] and sha(ROOT/'build'/(b['profile']+'.init'))==b['init_sha256'],name+' init')
    require(m['command'][m['command'].index('-nic')+1]=='none' and '-nodefaults' in m['command'],name+' offline')
    t=read(raw)
    g=read(d/'gpe.log') if (d/'gpe.log').is_file() else ''
    v=read(d/'video.log') if (d/'video.log').is_file() else ''
    def last(expr,s=t):
        found=re.findall(expr,s,re.M)
        return found[-1] if found else None
    def irq(n):
        groups=re.findall(r'^R5_(?:FINAL_)?IRQ +'+str(n)+r': +(\d+) +(\d+) +(\d+) +(\d+) +GIC-0 +\d+ \w+ +liro-'+str(n)+r'\b',t,re.M)
        return sum(map(int,groups[-1])) if groups else None
    def props(line):
        if not line:return {}
        return {a:int(b) if b.isdecimal() and a!='status' else b for a,b in re.findall(r'(\w+)=([^ \r\n]+)',line)}
    prof=count(d,t)
    cpu=props(last(r'^R5_TS_TOTAL .+'))
    busy=last(r'^R5_TS_ROW .*?name=MPGRM_GPE0 .*?\bd=(\d+) ')
    if busy:cpu['gpe_ticks']=int(busy)
    probe=last(r'R5_TS_ROW tid=(\d+) g=app name=AppFw .+')
    caller=props(last(r'R5_CP_CALLER dst=0x912503d0 .+'))
    calls=re.findall(r'R5_CP_CLASS bin=\d+ src=(\w+) dst=0x912503d0 cmd=(\w+) bytes=(\d+) seq=(\d+) hits=(\d+)',t)
    irq54=irq(54)
    opwords=re.findall(r'^W 000 4 (\w{8})$',g,re.M)
    sw=re.findall(r'^W 060 4 (\w{8})$',g,re.M)
    pe=props(last(r'^PE .+',g));sp=props(last(r'^SP .+',g))
    if g:require(last(r'^END (\d+)$',g)==str(g.count('\nW ')),name+' truncation')
    payload=bytes.fromhex(''.join(opwords[:219]))
    error=bool(re.search(r'Internal error: Oops|Unable to handle kernel paging|Entering exception monitor|Kernel panic|^SEGV ',t,re.M))
    counts=props(last(r'^R5_CP_COUNT \w+ .+'))
    return dict(raw=raw.relative_to(ROOT).as_posix(),seconds=m['seconds'],ramfs=m['ramfs'],profile=b['profile'],
        files={q.name:sha(q) for q in sorted(d.iterdir()) if q.is_file() and q.name in ('guest.json','guest.log','guest.dtb','gpe.log','video.log','counts.tsv')},
        end_of_sampling='R5_TEST_END' in t,guest_fault=error,
        liro_missing=sorted(set(re.findall('liro: Unknown symbol (\\w+)',t))),
        liro_magic_mismatch='Magic unmatched' in t,liro_registered=len(set(re.findall(r'^R5_IRQ .*\bliro-(\d+)',t,re.M))),
        modules=re.findall(r'R5_MODULE_RESULT .*?/([^/ ]+\.ko) rc=0',t),cpu=cpu,execution=prof,
        gpe=dict(c_words=len(opwords),s_words=len(sw),pe=pe,sp=sp,first_batch=hashlib.sha256(payload).hexdigest() if payload else None,
            raised=len(re.findall(r'^IRQ 1 ',g,re.M)),deasserted=len(re.findall(r'^IRQ 0 ',g,re.M)),
            irq54=irq54,irq32=irq(32),irq69=irq(69),irq_clear_writes=len(re.findall('^W 010 ',g,re.M))),
        video=props(last(r'^END ticks=.+',v)),period_ns=m.get('period_ns'),video_enable_writes=len(re.findall('^W 008 ',v,re.M)),
        osal=dict(last_counts=counts,groups=props(last(r'^R5_CP_GROUPS end .+')),request=calls,appfw_tid=int(probe) if probe else None,caller=caller,
                  same_task=bool(caller and probe and str(caller.get('tid'))==probe and caller.get('comm')=='AppFw')),
        fbdev_missing=t.count('R5_FB_NONE reason=no_sysfs_fb0_29_0'),menu_frame=False,interaction=False)
def audit():
    rows={}
    for name in NAMES:
        r=analyze(ROOT/'runs'/name)
        rows[name]=r
        g=r['gpe'];sel=r['execution']['selected']
        print(name,'guest_fault',r['guest_fault'],'words',g['c_words'],g['s_words'],'irq',g['irq54'],'draw',sel.get('drawFramebuffer',{}).get('entry'),'fb0_absent',r['fbdev_missing'])
    for n in ('survey','events'):
        require(rows[n]['execution']['selected']['cglWaitCFifoAvailableMC']['blocks']>1000000,n)
    require(rows['events']['ramfs']==rows['fifo']['ramfs'],'FIFO control')
    require(rows['events']['cpu']['gpe_ticks']>0 and rows['fifo']['cpu']['gpe_ticks']==0,'guest CPU')
    require(rows['av']['guest_fault'] and rows['sysv']['guest_fault'],'negative controls')
    for name in ('links','pe'):
        require(rows[name]['liro_magic_mismatch'] and not rows[name]['liro_missing'],name)
    require(rows['media']['gpe']['irq54']==1 and rows['sp']['gpe']['irq54']==9,'interrupt progression')
    for name in ('compact','panel','lcd','clock','origin'):
        row=rows[name];g=row['gpe']
        require(not row['guest_fault'] and row['end_of_sampling'] and g['irq54']==g['raised']==g['deasserted']==10,name)
        require(g['pe']['committed']==78 and g['pe']['fault']==0 and g['sp']['committed']==7,name)
        require(g['first_batch']==rows['fifo']['gpe']['first_batch'],name+' initial batch')
        require(all(row['execution']['selected'][sym]['entry']==0 for sym in ('notifyDraw','drawFramebuffer','Flush')),name+' drawing state')
    require(rows['clock']['ramfs']==rows['lcd']['ramfs'] and rows['clock']['video']['ticks']>0 and rows['lcd']['video']['ticks']==0,'clock control')
    for n in ('lcd','clock','origin'):require(rows[n]['fbdev_missing']==2,n+' fbdev')
    origin=rows['origin']
    require(origin['osal']['same_task'] and
            any(int(c[3])==origin['osal']['caller']['seq'] and c[1:3]==('0x4','8') for c in origin['osal']['request']),
            'CP caller, message class and task ID')
    require(origin['execution']['selected']['udtr_ufp_exit']['entry']==1,'UFP entry')
    repeat=analyze(ROOT/'repeat/origin')
    require(repeat['ramfs']==origin['ramfs'] and repeat['osal']['same_task'] and
            repeat['osal']['caller']['seq']==origin['osal']['caller']['seq'] and
            repeat['execution']['selected']['udtr_ufp_exit']['entry']==1 and
            repeat['gpe']['irq54']==10 and repeat['gpe']['pe']['fault']==0 and
            repeat['fbdev_missing']==2 and not repeat['guest_fault'] and repeat['end_of_sampling'],
            'independent replay')
    rows['repeat_origin']=repeat
    result=ROOT/'results.json'
    if result.exists():
        previous=json.loads(result.read_bytes())
        for name,r in previous.items():require(rows[name]['files']==r['files'],name+' frozen logs')
    result.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print('Verified',len(rows),'guest records')
if __name__=='__main__':audit()
