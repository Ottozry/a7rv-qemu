"""Check R5_TS summary accounting and rank sampled non-GPE work from a saved guest log."""
from pathlib import Path
import hashlib,json,re,sys

def read_runs(text):
    snapshot=None
    for raw in text.splitlines():
        if not raw.startswith('R5_TS_'):continue
        tag=raw.split()[0]
        row=dict(re.findall(r'(\w+)=([^\s]+)',raw))
        if tag=='R5_TS_TOTAL':
            if snapshot is not None:raise ValueError('truncated preceding snapshot')
            snapshot=dict(total=row,groups={},rows=[],devs=[])
        elif snapshot is not None:
            if tag=='R5_TS_GROUP':snapshot['groups'][row['g']]=row
            elif tag=='R5_TS_ROW':snapshot['rows'].append(row)
            elif tag=='R5_TS_DEV':snapshot['devs'].extend(raw.split()[1:])
            elif tag=='R5_TS_DEVICES':snapshot['devices']=row
            elif tag=='R5_TS_ROWS':snapshot['printed']=row
            elif tag=='R5_TS_END':
                yield snapshot
                snapshot=None
    if snapshot is not None:raise ValueError('truncated final snapshot')

def summarize(sample):
    total=sample['total']
    groups=sample['groups']
    rows=sample['rows']
    pairs=int(total['paired'])
    def check(test,name):
        if not test:raise ValueError(name)
    check(pairs>0 and sum(int(g['n']) for g in groups.values())==pairs,'thread count')
    check(sum(int(g['d']) for g in groups.values())==int(total['d']),'total CPU')
    check(sum(int(v['d']) for k,v in groups.items() if k!='gpe')==int(total['non_gpe']),'non-GPE CPU')
    check(len(rows)==int(sample['printed']['printed'])==pairs-int(sample['printed']['omitted']),'row count')
    for row in rows:
        a,b=map(int,row['cpu'].split('>'))
        check(b-a==int(row['d']),'CPU delta')
    if 'devices' in sample:check(len(sample['devs'])==int(sample['devices']['n']),'device count')
    best=sorted((r for r in rows if r['g']!='gpe' and int(r['d'])>0),key=lambda r:-int(r['d']))[:7]
    if not best:
        check(int(total['non_gpe'])==0,'missing non-GPE thread')
    return f"paired={pairs} ms={total['ms']} d={total['d']} non_gpe={total['non_gpe']} top="+(
        ','.join(r['name']+'='+r['d'] for r in best) or 'idle')

if __name__=='__main__':
    path=Path(sys.argv[1]) if len(sys.argv)==2 else Path(__file__).with_name('out')/'test.txt'
    if path.name=='guest.log' and path.with_suffix('.json').is_file():
        meta=json.loads(path.with_suffix('.json').read_text())
        if hashlib.sha256(path.read_bytes()).hexdigest()!=meta['log_sha256']:
            raise ValueError('log checksum mismatch')
        binary=Path(__file__).with_name('out')/'tasks'
        if hashlib.sha256(binary.read_bytes()).hexdigest()!=meta['build']['devices']['simulation/tasks']:
            raise ValueError('sampler checksum mismatch')
    text=path.read_text(errors='replace')
    if len(sys.argv)==1:text+='\nR5_TS_END\n'
    samples=list(read_runs(text))
    if not samples:raise SystemExit('No complete R5_TS samples')
    for i,sample in enumerate(samples,1):
        print(i,summarize(sample))
        if sample['devs']:print('devices',' '.join(sample['devs']))
