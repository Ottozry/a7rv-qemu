"""Freeze one campaign run locally. No boot or camera firmware included."""
import argparse,hashlib,json,sys,re
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
V=Path(__file__).resolve().parents[1]
ROOT=V.parents[3]
P=V.parent
PROOF=P/'proof/v9c'
sys.path.insert(0,str(V))
from display.panel_window import check_replay
from system_check import digest,ensure,save

def read(p):return json.loads(p.read_bytes())
def record(p,d):save(p,(json.dumps(d,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode())
def entry(p):return dict(bytes=p.stat().st_size,sha256=digest(p))
def relative(p):return p.relative_to(ROOT).as_posix()
def archive(out,paths):
    items={relative(p):entry(p)for p in sorted(paths)}
    if not out.exists():
        with ZipFile(out,'x',ZIP_DEFLATED,compresslevel=3)as z:
            for f in items:z.write(ROOT/f,f)
    with ZipFile(out)as z:
        ensure(sorted(z.namelist())==sorted(items),'different archive '+out.name)
        for key,desc in items.items():
            h=hashlib.sha256()
            with z.open(key)as s:
                for chunk in iter(lambda:s.read(2<<20),b''):h.update(chunk)
            ensure(desc['sha256']==h.hexdigest(),key)
    return items

def prepare(i):
    name=read(PROOF/'trials'/f'{i}.boot.json')['name']
    dest=PROOF/f'checkpoint-{i}'
    dest.mkdir(exist_ok=True)
    run=V/'runs'/name
    r=read(run/'result.json')
    return name,dest,run,r

def raw(i):
    name,dest,run,r=prepare(i)
    # The archive contains only local instrumentation, sampled planes,
    # screen and peripheral buffers. No system images, DDR or local saves.
    names={'ap.log','exceptions.log','video.log','gpe.log','result.json',
           'actions.tsv','ap-bus.tsv','cp-bus.tsv','cp.tsv','blocks.tsv',
           'health.tsv','osal.tsv','liro.tsv','contacts.in','switch.in',
           'keys.in','dma.r5','preview.r5','panel.r5','ap-rings.bin','cp-rings.bin'}
    paths=[f for f in run.iterdir() if f.name in names or
           re.fullmatch(r'(?:(?:layer|lcd|scan-[45])-[0-9]+|(?:clv|dst|idt)-[0-9a-f]+)\.bin',f.name)]
    require={'cp.tsv','osal.tsv','ap.log','ap-bus.tsv','cp-bus.tsv','health.tsv','result.json','actions.tsv',
             'exceptions.log','lcd-000000.bin'}
    ensure(require.issubset({p.name for p in paths}),'incomplete run')
    entries=archive(dest/'trace.zip',paths)
    record(dest/'trace.json',entries)
    print(name,'trace',len(entries),'files',flush=True)

def profile(i):
    name,dest,run,r=prepare(i)
    sysproof=read(PROOF/'system'/name/'system.json')
    ensure(sysproof['pass_system'] and sysproof['result']==digest(run/'result.json'),'single-instance proof')
    ap=r['ap_boot']
    files=['v9c/pair/interactive.py','v9c/pair/boot.py','v9c/pair/desk.py','v9c/pair/trials.py',
           'v9c/pair/seed/virtual.cnf','v9c/pair/sample.sh','v9c/ram.py','v9c/display/panel_window.py',
           'v7/boot.py','v9/factory9.py','liro.py','runs/joined/guest.json',
           'build/dualboard.board/insmod_drv2','build/dualboard.board/setup_console']
    runtime={key:digest(P/key) for key in files}
    runtime.update({'out/qemu-r5-cp9dual':r['executable'],'out/qemu-r5-ap9dual':ap['executable'],
                    'out/cp-watch9dual.so':r['observer'],'out/ap-watch9dual.so':ap['plugin'],
                    'build/dualboard.cpio':ap['ramfs'],'runs/joined/guest.dtb':ap['dtb']})
    for f,h in runtime.items():ensure(digest(P/f)==h,'runtime '+f)
    for k in ['pair/boot.py','pair/desk.py','pair/trials.py','ram.py','pair/sample.sh','pair/tour.py']:
        ensure(digest(V/k)==r['board_source'][k],k)
    n,panel=check_replay(run)
    profile=dict(run=name,ap_private_image=ap['archive'],target=r['target'],runtime=runtime,
                 result_sha256=digest(run/'result.json'),panel_sha256=panel,samples=n)
    record(V/'release.json',profile)
    print(name,'runtime',len(runtime),'LCD',n,panel)

def source(i):
    name,dest,run,r=prepare(i)
    dep=read(P/'proof/v9b/checkpoint-128/build-inputs.json')
    src=set()
    for f,d in dep['source'].items():
        if '/v9b/'in f:continue
        ensure(entry(ROOT/f)==d,'changed common source '+f)
        src.add(ROOT/f)
    ex=dict(dep['external_inputs'])
    for f,d in ex.items():ensure(entry(ROOT/f)==d,'external dependency '+f)
    fw=next(ROOT.glob('*_A7R5_4.00'))
    for p in [fw/'fs/nflasha8/cpImg.dat',V/'stimuli'/(r['target']+'.u12'),P/'proof/v8/samples/ARW/DSC00001.ARW']:
        ex[relative(p)]=entry(p)
    for h in [V,V/'display',V/'irq',V/'manual',V/'pair',V/'pair/offline',V/'release_tools']:
        src.update(p for p in h.iterdir()if p.is_file()and p.suffix in ('.py','.c','.inc','.h','.sh'))
    src.update([V/'pair/seed/virtual.cnf',V/'release.json',V/'stimuli'/(r['target']+'.json'),
                ROOT/'R5_lab/复核 A7R V v0.9.cmd',V/'manual/README_166.md',
                ROOT/'R5_lab/启动 A7R V v0.9.cmd',ROOT/'R5_lab/查看 A7R V v0.9 验收画面.cmd'])
    table=archive(dest/'source.zip',src)
    native=r['source_archive']
    save(dest/'session-source.zip',(PROOF/'sources'/native['file']).read_bytes())
    keep=read(V/'release.json')
    # Separate exact test-time source and finalized inspection tools.
    changed=[f for f,h in r['board_source'].items()if digest(V/f)!=h]
    ensure(not any(f.endswith(('.h','.inc','.c')) or f.startswith('pair/') and not f.startswith('pair/offline/') for f in changed),'hardware changed')
    record(dest/'build-inputs.json',dict(run=name,qemu=dep['qemu'],pci_source_commit=dep['pci_source_commit'],
        external_inputs=ex,observed_binaries={f:h for f,h in keep['runtime'].items()if f.startswith('out/')},
        session_source=native,changed_inspection_files=changed,source=table,session=keep,
        replay_argv=read(PROOF/'trials'/f'{i}.boot.json')['args']))
    print(name,'source',len(table),'external',len(ex),'post-analysis',changed)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=int)
    p.add_argument('part',choices=['raw','profile','source'])
    a=p.parse_args()
    {'raw':raw,'profile':profile,'source':source}[a.part](a.run)
