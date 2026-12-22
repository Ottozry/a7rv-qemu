"""Windows entry point. Frozen records are never used as output of a new boot."""
import argparse, json, subprocess, sys
from profiles import PROFILES
from audit import ROOT, inspect, report, verify

def run(name):
    from build_guest import prepare
    expected=json.loads((ROOT/'runs'/name/'guest.json').read_bytes())
    prepare(name,expected=expected['build'])
    args=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec',
          'python3','-B','R5_lab/phase4/launch.py',name]
    result=subprocess.run(args,cwd=ROOT.parents[1])
    if result.returncode not in (0,2,3):
        return result.returncode
    data=inspect(ROOT/'latest',name)
    print(json.dumps(report(data),indent=2))
    print(data['log'])
    return result.returncode

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',choices=('verify',)+PROFILES)
    name=parser.parse_args().profile
    if name=='verify':
        verify()
    else:
        sys.exit(run(name))
