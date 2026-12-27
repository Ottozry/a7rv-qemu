"""Verify raw display output. Never synthesize or replay a missing field.
Use Windows python -B -X utf8 v9c/lcd_audit.py 152 --save from peer.
"""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import argparse,json,re,struct
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent
DEST=B.parent/'proof/v9c/frames'
FIELDS=re.compile(r'(\w+)=([a-zA-Z0-9]+)')
def wire_hash(data):
    h=2166136261
    for b in data:h=((h^b)*16777619)&0xffffffff
    return f'{h:08x}'
def subframes(rows):
    out=[]
    for f in rows:
        typ='before' if int(f['live'])==0 else 'opaque' if not int(f['open']) else 'open'
        if not out or out[-1]['kind']!=typ:
            out.append(dict(kind=typ,first=int(f['n']),first_us=int(f['host_us']),images=[],osd=set(),changes=0))
        s=out[-1]
        s.update(last=int(f['n']),last_us=int(f['host_us']))
        s['osd'].add(f['r5'])
        if typ=='open' and f['r4'] not in ('00000000','182651c5'):
            if s['images'] and f['r4']!=s['images'][-1]:s['changes']+=1
            s['images'].append(f['r4'])
    for s in out:
        s.update(osd=len(s['osd']),valid_images=len(s['images']),
                 distinct=len(set(s['images'])),head=s['images'][:4])
        del s['images']
    return out
def verify(i,save):
    (p,)=sorted((B/'runs').glob(str(int(i))+'-*'))
    r=json.loads((p/'result.json').read_text())
    lines=(p/'exceptions.log').read_text().splitlines()
    frames=[]
    scan={}
    light=False
    for number,line in enumerate(lines,1):
        if line.startswith('R5CP9 DSI packet='):
            row=dict(FIELDS.findall(line))
            light=row['awake']==row['on']=='1'
        if line.startswith('R5CP9 SCAN i='):
            row=dict(FIELDS.findall(line));scan[row['i'],row['field']]=row['hash']
        if line.startswith('R5CP9 LCD field='):
            row=dict(FIELDS.findall(line));row['line']=number
            if not light:raise ValueError('LCD while DCS off')
            row['observed_planes']=[k for k in ['4','5'] if (k,row['field']) in scan]
            for k in row['observed_planes']:
                if scan[k,row['field']]!=row['r'+k]:raise ValueError('inconsistent plane')
            if frames and int(row['field'])<=int(frames[-1]['field']):raise ValueError('timing')
            frames.append(row)
    if not frames:raise ValueError('no LCD')
    if save:DEST.mkdir(parents=True,exist_ok=True)
    items=[]
    for f in sorted(p.glob('lcd-*.bin')):
        n=int(f.stem.split('-')[1])
        row=frames[n-1] if n else frames[-1]
        blob=f.read_bytes()
        if len(blob)!=1024*682*3 or wire_hash(blob)!=row['rgb']:raise ValueError(str(f))
        pix=np.frombuffer(blob,np.uint8).reshape(682,1024,3)
        center=pix[160:525,186:838].copy()
        pt=dict(file=f.name,n=int(row['n']),field=int(row['field']),line=row['line'],
            digest=sha256(blob).hexdigest(),center=sha256(center).hexdigest(),host=int(row['host_us']),
            open=int(row['open']),r4=row['r4'],r5=row['r5'],observed_planes=row['observed_planes'])
        if save and (row['live']=='1' or n==0):
            output=DEST/f"{p.name}-lcd-{n}.png"
            im=Image.frombytes('RGB',(1024,682),blob)
            if output.exists():
                with Image.open(output)as prior:
                    if prior.tobytes()!=blob:raise ValueError('altered preview')
            else:im.save(output)
            pt.update(preview=output.name,png_sha256=sha256(output.read_bytes()).hexdigest())
        items.append(pt)
    segments=subframes(frames)
    # Opaque and open describe only physical layer coverage.
    # A camera menu also needs its input + original UI identity.
    proof=dict(run=p.name,build=r['executable'],inputs=r['inputs'].get('0x9179000'),
        source=sha256((p/'exceptions.log').read_bytes()).hexdigest(),
        sizes=[1024,682,3],packing='RGB888',fields=len(frames),
        observations=dict(Counter(''.join(a['observed_planes'])or 'sampled_out' for a in frames)),
        segments=segments,captures=items)
    if save:
        path=DEST/(p.name+'-lcd.json')
        text=json.dumps(proof,ensure_ascii=False,indent=2)+'\n'
        if path.exists() and path.read_text(encoding='utf8')!=text:raise ValueError('proof already exists')
        if not path.exists():path.write_text(text,encoding='utf8')
    print(p.name,len(frames),'fields',[(s['kind'],s['first'],s['last'],s['distinct'])for s in segments][:12],
          len(items),'verified stills')
    return proof
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('ids',nargs='+',type=int)
    ap.add_argument('--save',action='store_true')
    args=ap.parse_args()
    for i in args.ids:verify(i,args.save)
