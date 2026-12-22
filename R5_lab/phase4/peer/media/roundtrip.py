"""Read the first original-root launch, including 60M -> 15M -> 60M.
Only preloaded diagnostic inputs. Desktop test cases wait for a stable home.
"""
import json
from pathlib import Path
import sys
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import check_os as os4, liro, camera, verify
from verify import read, lines, path
from stock import HERE, check, digest

PREFIX={15:'c3effc9fa9cd4714',17:'3350e3f722aec7ca',21:'b0b99560f7b112c5',
        24:'9fa978cfd81e1236',26:'d3aaba1fc8db7c88',27:'da81299ca31ed06b',
        31:'229dddcd052b264f',34:'c7202e861a43366f',37:'c3effc9fa9cd4714'}
KEYS='dddddeexdeemldrdedddeddedeedddeuuedeu'

def verify_trial(publish=False):
    n='disks1'
    d=path(n)
    j,t=os4.base.history(n)
    check(j['peer_profile']=='pivot1' and not j.get('stream') and
          j['ramfs']==os4.inputs('volumes')['ramfs'],'same production images')
    # The first LEFT was preloaded and landed just before the first home
    # readback. Preserve the strict test result in the report. Check the
    # actual UI transitions and every selection separately below.
    base=os4.body.vm(n,boot_only=True)
    base.update(controllers=os4.controllers(n,j,t,d),launch=os4.launch(n,j,t))
    check(base['menu_frame_verified'] and base['display_proof']['archive_ok'] and
          base['display_proof']['pressed']==37 and lines(d/'keys.in')==KEYS,'preloaded keys')
    g=lines(d/'gpe.log')
    packets=liro.receipts(d,g)
    check(not any(not r['seen'] or not r['current'] for r in packets),'coherent AP/PCI')
    observed=os4.base.imager_proof.frames(d)
    check(any(press==13 and i==base['display_proof']['home_frame']
          and h[:16] in camera.HOME_CODES['cn'] for (press,h),i in observed.items()),'home overlap')
    os4.req_index(t,['rep_menu -> scr7001_1003','scr7001_1003 -> scr7001_1002',
          'scr7001_1002 -> scr7001_1003',*(2*['scr7001_1003 -> scr7223_1001',
          'scr7223_1001 -> scr7001_1005','scr7223_1001 -> rep_menu','rep_menu -> scr7001_1003'])],
          'open, change, reopen, restore')
    seen={}
    press=0
    for s in g.splitlines():
        if s.startswith('KEY_DOWN '):press+=1
        if m:=liro.LAYER.fullmatch(s):seen[press,m[4]]=int(m[1])
    frames={}
    prior=0
    for k,pin in PREFIX.items():
        file,=list((d/'captures').glob(f'{k:03}_*.raw'))
        h=digest(file)
        raw=file.read_bytes()
        frame=observed[k,h]
        check(h.startswith(pin) and frame>prior and (k,h) in seen,'reviewed screen '+str(k))
        archive,=(d/'frames').glob(f'{frame:03}-*.raw')
        check(archive.read_bytes()==raw,'archived AP bytes')
        with Image.open(file.with_suffix('.png')) as im:
            check(im.size==(640,480) and im.mode=='RGBA' and im.tobytes()==camera.rgba(raw),'image')
        frames[k]=dict(sha256=h,source=file.relative_to(HERE).as_posix(),scanout=frame,
                       pci_transfer=seen[k,h],keys=k)
        if publish:verify.export(raw,'pivot-jpeg/%02d'%k,True)
        prior=frame
    check(frames[15]['sha256']==frames[37]['sha256'] and frames[21]['sha256']!=frames[31]['sha256'],
          'original restored after different resolution')
    result=dict(session=n,guest=base,frames=frames,readback=True,restored=True,
                preloaded_left_before_home=True,desktop_test=False)
    if publish:
        (os4.OUT/'pivot-jpeg.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    return result

if __name__=='__main__':
    result=verify_trial('--publish' in sys.argv)
    print('PASS',result['session'],len(result['frames']),'verified JPEG settings, restored',result['restored'])
