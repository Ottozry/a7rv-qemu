"""Offline check of individual joint runs. No boot, input, firmware or device access."""
import hashlib,sys,json,re,argparse
from collections import Counter
from pathlib import Path
B=Path(__file__).resolve().parent
sys.path[:0]=[str(B/'pair'),str(B/'pair/offline')]
import trials,dst_flow,manual_flow,timing,traffic
import panel_flow

def sha(f):
    with f.open('rb') as h:
        return hashlib.file_digest(h,'sha256').hexdigest()

def inspect_run(name):
    trials.number(name)
    folder=B/'runs'/name
    info=trials.read(folder/'result.json')
    boot=trials.read(trials.path(name,'boot'))
    plan=trials.read(trials.path(name,'plan'))
    if plan['name']!=name or boot['name']!=name:raise ValueError('plan')
    if (boot['cp'],boot['ap'])!=(info['executable'],info['ap_boot']['executable']):
        raise ValueError('build')
    ep=trials.path(name,'result')
    if ep.exists() and sha(folder/'result.json')!=trials.read(ep)['sha256']:
        raise ValueError('result digest')
    log=(folder/'exceptions.log').read_text(errors='replace')
    cp=[]
    fault=None
    with (folder/'cp.tsv').open() as f:
        for line in f:
            a=line.split()
            if len(a)<5:continue
            if a[3]=='exception' and a[5] in ('128190','12818c'):
                fault=a
                break
            cp.append(a)
    _,stats=timing.measure(name,cp)
    dst=dst_flow.transfer(folder,info,cp,log)
    manual=manual_flow.manual(folder,log)
    msgs,counts=traffic.decode(folder)
    turns=manual['actions']
    first=next((t for t,b in turns if b in '[]+-><'),None)
    commands=[]
    for m in msgs:
        sig=int.from_bytes(bytes.fromhex(m['data'])[:4],'little')
        if m['dst']==0x90030001 and sig in (0x401c0005,0x40280005,0x40290005,0x403c0005):
            commands.append(dict(us=m['t'],command=f'{sig:08x}',words=m['data'],
                after_turn=(m['t']>first if first else None),transport_read=m['read']))
    ap=(folder/'osal.tsv').read_text(errors='replace').splitlines()
    ui=[a for a in ap if ' ui ' in a and re.search(r' 020100(0f|10) ',a)]
    fields=[a for a in ap if ' dial_fields ' in a]
    meta=info['ap_boot']
    files={f.name:sha(f) for f in folder.iterdir() if f.is_file() and
            (f.name in ('result.json','exceptions.log','ap.log') or f.suffix in ('.tsv','.in','.bin'))}
    return dict(name=name,cp=boot['cp'],ap=boot['ap'],observed_files=files,
            requested_s=info['requested_seconds'],elapsed_s=info['elapsed'],
            ap_s=round((meta['end_us']-meta['start_us'])/1e6,4) if 'start_us'in meta else None,
            cp_clock_shift=info['shift'],tcb_starts=len(set(a[5] for a in cp if a[3]=='start')),
            irq=info['irq'],early_stop=info.get('early_stop'),exception=fault,
            faults=re.findall(r'(?:DFAR|IFAR) 0x[0-9a-f]+',log)[:3],
            external_exposure=info['external_exposure'] or meta['external_exposure'],
            cp_emulator=info['service_emulator'],ap_proxy=meta['service_proxy'],
            virtual_lens_injection=meta['lens_injection'],vd_intervals=stats['intervals'],
            vd_with_cam_ae=stats['with_event']['85'],dst=dst,
            rc_counts=[a[4:8] for a in cp if a[3]=='pig_W' and a[5]=='1918a58'][-32:],
            manual=manual,manual_commands=commands,manual_fields=fields,
            fg=[a for a in log.splitlines() if ' FG ' in a],menu=ui,
            fb_events=Counter(a[4]for a in cp if a[3]=='ui'),
            panel=panel_flow.measure(cp,log),full_chain='unverified')
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('runs',nargs='+')
    ap.add_argument('--save',action='store_true',help='save or check frozen observation file hashes')
    args=ap.parse_args()
    for arg in args.runs:
        label=trials.read(trials.STATE/(arg+'.plan.json'))['name'] if arg.isdigit() and 129<=int(arg)<=328 else arg
        result=inspect_run(label)
        if args.save:
            folder=trials.PROOF/'audit'
            folder.mkdir(exist_ok=True)
            out=folder/(label+'.json')
            if out.is_file():
                if trials.read(out)['observed_files']!=result['observed_files']:raise ValueError('changed files '+label)
            else:trials.write(out,result)
        d=result['dst']
        print(label,result['cp'][:12],result['elapsed_s'],'s',result['faults'],
              'AE',result['vd_with_cam_ae'],'/',result['vd_intervals'],
              'DST starts',d['starts'],'transfers',d['logged_lanes'],'ack',d['w1c'],
              'sampled_cb',d['callbacks'],'test',d.get('test_pattern_last',{}).get('consistent'),
              'SRAM',d.get('test_pattern_last',{}).get('matching_bytes'),
              'dial',dict(result['manual']['stock_calls']),'MENU',len(result['menu']))
if __name__=='__main__':main()
