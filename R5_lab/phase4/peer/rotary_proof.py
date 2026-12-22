"""Check recorded AP dispatches, visual menu responses and contact ordering."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from PIL import Image

def require(ok,what):
    if not ok:raise AssertionError(what)

def verify(folder):
    report=json.loads((folder/'rotary.json').read_bytes())
    notes={row['label']:row for row in report}
    trace=(folder/'dial.log').read_text('ascii')
    guest=(folder/'guest.log').read_bytes().decode('utf8','replace').replace('\r','')
    expected=[]
    assignments=[]
    branches=[]
    ids=(0x1000001c,0x10000013,0x10000016,0x1000001d)
    unit=(30,1024,30,24)
    kind=(0,1,3,4)
    binding=('527','528','1c3','575')
    def turn(index,direction,count=1,*,menu=False):
        for _ in range(count):
            expected.append((1,index,direction,0))
            if not menu:
                assignments.append((binding[index],direction,kind[index]))
                if index<2:branches.append((('av_m','tv_m')[index],direction))
    for menu in (True,False):
        for i in range(4):
            for d in (1,-1):turn(i,d,menu=menu)
    turn(0,1,3)
    turn(0,-1,3)
    expected.append((2,1,0,0))
    turn(1,1)
    turn(1,-1)
    expected.append((2,0,0,0))
    actual=list(struct.iter_unpack('<4i',(folder/'controls.bin').read_bytes()))
    require(expected==actual,'controls')
    received=[]
    for op,i,d,_ in expected:
        if op==1:received.append((ids[i],d*unit[i]))
        else:received.append((0x1f1,i))
    # The helper confirms enqueue. Independent AppFw evidence comes from
    # controller arguments and the menu/cursor changes below.
    raw=[(int(k,16),int(s)) for k,s in re.findall(
        r'(?:R5_ROTARY id=\d+ step=-?1 key=|R5_CONTACT code=)([a-f0-9]+) (?:delta|state)=(-?\d+) rc=0',guest)]
    require(raw==received,('guest input sequence',raw))
    routed=[(k,int(s),int(t)) for k,s,t in re.findall(r'assign item=(\w+) step=(-?\d+) type=(\d+)',trace)]
    require(routed==assignments,('M assignments',routed))
    calls=[(k,int(s)) for k,s in re.findall(r'branch=(\w+) step=(-?\d+)',trace)]
    require(calls==branches,('Av/Tv dispatch',calls))
    require('R5_BODY_LOAD bytes=0' in guest and 'R5_BODY_READY' in guest,'clean boot')
    require(not re.search(r'R5_INPUT_OSAL|Entering exception monitor|Kernel panic|R5_BODY_EVENT .*rc=[^0]',guest),'guest')
    # Identify the top row and the original orange focus rectangle. Do not
    # let time, NO CARD or another blinking indicator count as movement.
    def sample(key,area,n=24):
        with Image.open(folder/'captures'/notes[key]['image']) as im:
            require(im.mode=='RGBA' and im.size==(640,480),'frame')
            return hashlib.sha256(im.crop(area).tobytes()).hexdigest()[:n]
    def heading(key):return sample(key,(0,0,425,39))
    home='05101d54a7c67d77621c9d12'
    require(heading('home')==home,'menu baseline')
    for i in range(4):
        target='05d5f291c895a88406c30f1c' if i==3 else 'ba65d8de9e2b14595309b955'
        require(heading(f'menu/{i}/+1/1')==target and heading(f'menu/{i}/-1/1')==home,('menu',i))
    for i,x in enumerate((220,100,360)):
        with Image.open(folder/'captures'/notes[f'M/{i}/+1/1']['image']) as im:
            require(im.getpixel((x,438))==(221,85,51,255),('M highlight',i))
    region=(302,442,402,473)
    require(sample('M/2/+1/1',region,16)=='ec09c5f839d5f90f','+0.3 EV')
    require(sample('M/2/-1/1',region,16)=='d510304d50c366bf','return to 0 EV')
    require(heading('button m')==home,'returned to menu')
    evidence=json.loads((folder/'guest.json').read_bytes())
    result=dict(session=folder.name,ramfs=evidence['ramfs'],guest_input=len(raw),
                assignment_count=len(routed),av_tv_calls=len(calls),
                menu_roundtrips=4,types=kind,items_hex=binding,burst=[3,-3],
                rear_right_ev=[0.3,0],s1_held_tv_steps=[1,-1],
                pcie_stalls=guest.count('PCIe:STALL:'),uipc_timeouts=guest.count('uipc: warning ret = -1022'),
                av_tv_value_readback=False,capture_tested=False,passed=True)
    (folder/'rotary-proof.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS',result)

if __name__=='__main__':
    if not re.fullmatch('r5_[a-z0-9_]+',sys.argv[1]):raise ValueError('session')
    verify(Path(__file__).resolve().parent/'sessions'/sys.argv[1])
