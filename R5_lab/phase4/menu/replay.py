"""Windows entry. Rebuild and match a recorded menu experiment before booting."""
import argparse, subprocess, json, sys
from check import ROOT, NAMES, analyze, audit, sha, require

def replay(name,prepare_only=False):
    from make import make
    saved=json.loads((ROOT/'runs'/name/'guest.json').read_bytes())
    profile=saved['build']
    for key,field in [('plugin','perf.so'),('emulator_sha256',None)]:
        if key in saved:
            binary=ROOT/'out'/(field or saved['command'][0].split('/')[-1])
            require(sha(binary)==saved[key],binary)
    make(profile['profile'],expected=profile)
    if prepare_only:return 0
    cmd=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec','python3','-B',
         'R5_lab/phase4/menu/launch.py',name]
    status=subprocess.run(cmd,cwd=ROOT.parents[2]).returncode
    if status not in (0,2,3):return status
    fresh=ROOT/'latest'/name
    report=analyze(fresh)
    require(report['ramfs']==saved['ramfs'],'replayed RAM disk')
    (fresh/'result.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    print('guest_fault',report['guest_fault'],'irq54',report['gpe']['irq54'],
          'frame_verified',report['menu_frame'],'interaction_verified',report['interaction'])
    print(fresh/'result.json')
    return 2 if report['guest_fault'] else status
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('profile',choices=('verify',)+NAMES)
    p.add_argument('--prepare-only',action='store_true')
    a=p.parse_args()
    if a.profile=='verify':audit()
    else:sys.exit(replay(a.profile,a.prepare_only))
