"""Closed desktop sessions only. Tests, historical material and incomplete runs are opt-out."""
from pathlib import Path
import json, os, re, stat

HERE=Path(__file__).resolve().parent
ROOT=HERE/'sessions'
SHOTS=HERE/'screenshots'
POLICY=HERE/'preferences'/'log-mode.txt'
MODES={'normal':'普通','debug':'调试','archive':'验收'}
LIMIT=500_000_000
NAME=re.compile(r'r5_\d{6}_\d{6}_[a-f0-9]{6}')
MARK='.desktop-closed'
# Explicit allowlists. No screenshots, raw test pages, body files or recursive removals.
TEMP=set('active continuous displayed pause resume initial.dtb guest.dtb gpe.log guest.log launcher.log video.log controls.bin keys.in off lcd.font dial.log'.split())
TEMP.update(('cp.jsonl','wake-body'))
FRAMES={'frames/panel.r5','frames/preview.r5'}
SUMMARY={'guest.json','events.tsv','power.tsv','stop','instance','committed','firmware.json','preview.json'}
SUMMARY.update(('cp-boot.json','cp-graphics.json'))
def mode():
    try:
        v=POLICY.read_text('ascii').strip()
        return v if v in MODES else 'normal'
    except (OSError,UnicodeError):return 'normal'

def set_mode(value):
    if value not in MODES:raise ValueError(value)
    POLICY.parent.mkdir(exist_ok=True)
    tmp=POLICY.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(value,encoding='ascii')
    os.replace(tmp,POLICY)

def link(p):
    st=p.lstat()
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0)&0x400)

def valid(d):
    return (d.parent==ROOT and NAME.fullmatch(d.name) and not link(ROOT) and
            not link(d) and d.is_dir() and d.resolve().parent==ROOT.resolve())

def good(d):
    if not valid(d) or not (d/'stop').is_file() or (d/'save-failed').exists():return False
    if (d/'instance').exists() and not (d/'committed').is_file():return False
    try:
        j=json.loads((d/'guest.json').read_bytes())
        return (j['exit_code']==0 and j['stop_requested'] is True and j['panic'] is False
                and j['observations']['exception'] is False)
    except (KeyError,ValueError,TypeError,OSError):return False

def inventory(d):
    files={}
    for p in d.iterdir():
        if link(p):return None
        if p.is_file():files[p.name]=p.stat().st_size
        elif p.name=='frames' and p.is_dir():
            for f in p.iterdir():
                if link(f) or not f.is_file():return None
                files['frames/'+f.name]=f.stat().st_size
        else:return None
    return files

def status(d):
    if not valid(d) or not (d/MARK).is_file() or link(d/MARK):return None
    v=(d/MARK).read_text('ascii').strip()
    if v not in ('normal','debug') or not good(d):return None
    files=inventory(d)
    if files is None or set(files)-(TEMP|FRAMES|SUMMARY|{MARK}):return None
    return v,files

def plan(manual=False):
    items=[]
    if ROOT.is_dir() and not link(ROOT):
        for d in sorted(ROOT.iterdir(),reverse=True):
            try:
                state=status(d)
                if state:items.append((d,*state))
            except (OSError,UnicodeError):continue
    count=used=0
    actions=[]
    for d,v,files in items:
        full=sum(files.values())
        if v=='normal':
            count+=1
            names=set(files)&(TEMP|FRAMES)
            size=full-sum(files[n] for n in names)
            if count>5 or manual or used+size>LIMIT:names=set(files)
            else:used+=size
        elif used+full>LIMIT or manual:names=set(files)
        else:
            used+=full
            continue
        if names:actions.append((d,v,names,sum(files[n] for n in names)))
    return actions,used

def remove_files(d,names):
    if not valid(d) or names-(TEMP|FRAMES|SUMMARY|{MARK}):raise ValueError('unexpected file')
    freed=0
    for name in sorted(names,key=lambda n:(n in SUMMARY,n==MARK)):
        f=d/name
        if link(f.parent) or link(f) or not f.is_file() or f.resolve()!=f.absolute():
            raise ValueError('unsafe session path')
        size=f.stat().st_size
        f.unlink()
        freed+=size
    frames=d/'frames'
    if frames.is_dir() and not link(frames) and not any(frames.iterdir()):frames.rmdir()
    if MARK in names and not any(d.iterdir()):d.rmdir()
    return freed

def apply(actions):
    freed=skipped=0
    for d,v,names,_ in actions:
        try:
            state=status(d)
            if not state or state[0]!=v or not names<=set(state[1]):
                skipped+=1
                continue
            freed+=remove_files(d,names)
        except (OSError,ValueError):skipped+=1
    return freed,skipped

def finish(a,value):
    if a.running or not valid(a.folder):return
    if (a.fault or a.power_warning or a.save_error or not a.stopping or
        a.proc is None or a.proc.returncode!=0 or not good(a.folder)):
        value='error'
    with (a.folder/MARK).open('x',encoding='ascii') as f:f.write(value)
    if value in ('normal','debug'):apply(plan()[0])

def size(root):
    if not root.is_dir() or link(root):return 0
    total=0
    for p in root.iterdir():
        try:
            if not link(p):total+=size(p) if p.is_dir() else p.stat().st_size
        except OSError:continue
    return total

