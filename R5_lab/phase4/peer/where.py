"""Join the guest's thread sample to observed wait sites. No live process access."""
import sys,re,bisect
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'menu'))
from profile_counts import exports,LIB
from functools import lru_cache
@lru_cache(None)
def table(lib):
    if not (LIB/lib).is_file():return [],[]
    t=sorted((off,off+n,name) for name,off,n in exports(lib))
    return [x[0] for x in t],t
def parse(root):
    log=(root/'guest.log').read_bytes().decode('utf8','replace').replace('\r','')
    maps=sorted((int(a,16),int(b,16),int(c,16),d) for a,b,c,d in re.findall(
            r'R5_EXE ([a-f0-9]+)-([a-f0-9]+) ([a-f0-9]{8}) ([a-zA-Z0-9._+-]+)',log))
    first=[x[0] for x in maps]
    def locate(x):
        i=bisect.bisect_right(first,x)-1
        if i<0 or x>=maps[i][1]:return '?'
        a,b,c,lib=maps[i]
        offset=x-a+c
        starts,ranges=table(lib)
        i=bisect.bisect_right(starts,offset)-1
        detail=''
        if i>=0 and offset<ranges[i][1]:
            label=ranges[i][2]
            detail='@'+label[:72]
        return lib.replace('.so','')+'+'+format(offset,'x')+detail
    records={}
    for row in (root/'stalls.tsv').read_text().splitlines():
        if row.startswith('#'):continue
        fields=[int(x,16) for x in row.split()]
        records[fields[0]]=fields
    tasks=[]
    for tid,key,what,name in re.findall(r'R5_SLEEP (\d+) ([0-9a-f]{8}) (\S+) ([^\n]+)',log):
        t={'tid':int(tid),'token':key,'wait':what,'name':name.strip(),'chain':[]}
        rec=records.get(int(key,16))
        if rec and int(key,16):
            t.update(thread=rec[1],event=rec[2],n=rec[3],op=rec[4],q=rec[5],
                     obj=rec[6],chain=[locate(x) for x in rec[7:]])
        tasks.append(t)
    return tasks,maps,records,locate
def main():
    root=D/'runs'/sys.argv[1]
    tasks,maps,cache,locate=parse(root)
    print('maps',len(maps),'tasks',len(tasks),'matched',sum(bool(t['chain']) for t in tasks),'samples',len(cache))
    for t in tasks:
        if len(sys.argv)>2 and not re.search(sys.argv[2],t['name']+' '+t['wait']+' '+hex(t.get('q',0)),re.I):continue
        print(t['tid'],t['name'],t['wait'],hex(t.get('q') or t.get('obj') or 0),' '.join(t['chain'][:15]))
if __name__=='__main__':main()
