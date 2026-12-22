"""Test guest shell sampler with regular fixture files and injected malformed logs."""
import tempfile, subprocess
from pathlib import Path
from read_groups import scan,MATCH,SRC
here=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=here/'out') as tmp:
    def emit(**kw):
        for key,v in kw.items(): (Path(tmp)/key).write_text(f'{v}\n')
    def run(ok=True):
        script=(here/'groups.sh').read_text().replace('c=/sys/kernel/debug/r5_cp_counts','c=.')+'\nr5_cp_table end\n'
        ret=subprocess.run(['sh','-c',script],cwd=tmp,text=True,capture_output=True)
        assert (ret.returncode==0)==ok,ret
        return ret.stdout
    assert scan(run(False))['unavailable']==1
    emit(accepted=0,groups=0,recorded=0,bytes1504=0,channel1504=0,observed1504=0,ungrouped=0)
    assert scan(run())['verified_tables'][0]['bins']==[]
    for i in range(32):
        src=SRC if i==0 else 0xa1e000
        emit(**{f'g{i:02}{k}':v for k,v in zip('sdcbh',[src,MATCH[0],MATCH[1]+max(0,i-1),MATCH[2],1])})
    emit(accepted=33,recorded=33,groups=32,bytes1504=33,channel1504=3,observed1504=1,ungrouped=1)
    good=run()
    report=scan(good)
    assert not report['discarded'] and report['verified_tables'][0]['bins'][31]['cmd']==hex(MATCH[1]+30)
    assert not scan(good.replace('hits=1','hits=2',1))['verified_tables']
    assert not scan(good.replace('bin=3 ','bin=2 ',1))['verified_tables']
    assert not scan(good.replace('src=','src=broken',1))['verified_tables']
    assert not scan(good.replace('R5_CP_TABLE_OK','broken',1))['verified_tables']
    assert len(scan(good+good.replace('channel1504=3','channel1504=2',1))['samples'])==1
    emit(recorded=32)
    assert scan(run(False))['unstable']==1
    emit(recorded=33,g30h=0)
    assert scan(run(False))['unstable']==1
    print("CP_GROUP_SHELL_PASS empty=1 full=1 overflow=1 moving=1 unavailable=1 truncated=1 duplicate=1 bad_total=1 regressed=1")
