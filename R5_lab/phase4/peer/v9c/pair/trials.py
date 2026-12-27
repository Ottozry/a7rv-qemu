"""Plan and account for the finite continuation, without starting either board."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib,json,re

B=Path(__file__).resolve().parents[1]
PEER=B.parent
PROOF=PEER/'proof/v9c'
STATE=PROOF/'trials'
BASE=128
LIMIT=328
PREVIOUS_BOOTS=137

def number(name):
    match=re.fullmatch(r'([1-3][0-9]{2})-[a-z0-9-]{2,36}',name)
    if not match or not BASE<int(match[1])<=LIMIT:
        raise ValueError("not in groups 129-328: "+name)
    return int(match[1])

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def write(f,obj):
    with f.open('x',encoding='utf8',newline='\n') as stream:
        print(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2),file=stream)

def read(f):return json.loads(f.read_bytes())
def path(name,tag):return STATE/(str(number(name))+'.'+tag+'.json')

def plan(name,question,change,criterion):
    i=number(name)
    STATE.mkdir(parents=True,exist_ok=True)
    if i>BASE+1 and not (STATE/(str(i-1)+'.result.json')).exists():
        raise ValueError("previous investigation has no record")
    if not all(x.strip() for x in (question,change,criterion)):raise ValueError("empty field")
    write(path(name,'plan'),dict(name=name,utc=now(),hypothesis=question,change=change,criterion=criterion))

def ready(name):
    if read(path(name,'plan'))['name']!=name or path(name,'boot').exists() or (B/'runs'/name).exists():
        raise ValueError("duplicate or different plan "+name)

def started(name,meta,args):
    write(path(name,'boot'),dict(name=name,utc=now(),cp=meta['executable'],ap=meta['ap_boot']['executable'],
                                 harness=meta['harness'],args=vars(args)))

def finish(name,observation,novel=True):
    i=number(name)
    if read(path(name,'boot'))['name']!=name:raise ValueError(name)
    f=B/'runs'/name/'result.json'
    write(path(name,'result'),dict(name=name,utc=now(),observation=observation,novel=novel,
                    sha256=hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None))
    render()

def render():
    items=[]
    for f in sorted(STATE.glob('*.plan.json')):
        a=read(f);name=a['name'];i=number(name)
        if i!=BASE+len(items)+1:raise ValueError(name)
        b=path(name,'boot');c=path(name,'result')
        done=read(c) if c.exists() else {}
        items.append([name,a['hypothesis'],a['change'],a['criterion'],int(b.exists()),
                      done.get('observation',''),done.get('novel',''),done.get('sha256','')])
    count=sum(a[4]for a in items)
    status=dict(target="v0.9 L4",budget=LIMIT,previous_groups=BASE,groups_used=BASE+count,
                actual_boots=PREVIOUS_BOOTS+count,remaining=LIMIT-BASE-count,
                next_review=min(LIMIT,BASE+(count//16+1)*16),last=items[-1][0] if items else None)
    (PROOF/'budget.json').write_text(json.dumps(status,indent=2)+'\n',encoding='utf8')
    header=['run','hypothesis','change','criterion','boots','observation','new_evidence','result_sha256']
    (PROOF/'ledger.tsv').write_text(''.join('\t'.join(str(x).replace('\n',' ').replace('\t',' ')
         for x in line)+'\n' for line in [header,*items]),encoding='utf8')
    return status
