"""Offline isolation and first-boot migration tests, in a disposable directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,hashlib
from v7.firmware import choose,inherit,prior_body
from v7.power import ArmPower
from body_store import directory,decode
from v6.firmware import choose as old_profile

def test():
    if not __debug__:raise ValueError('run with assertions')
    raw=(directory('qa_414532e4')/'body.bin').read_bytes()
    data=decode(raw)
    sig=hashlib.sha256(data).hexdigest()
    b=choose('stock')
    old=old_profile('stock')
    assert b.sha==old.sha and b.user!=old.user
    with TemporaryDirectory() as d:
        base=Path(d)
        oldfile=base/old.user/'body.bin'
        newfile=base/b.user/'body.bin'
        other=base/choose('ha483fix').user/'body.bin'
        for f in (oldfile,newfile,other):f.parent.mkdir()
        oldfile.write_bytes(raw)
        lens=dict(body=sig,av_tv=0x10311)
        oldfile.with_name('lens.json').write_text(json.dumps(lens))
        stamp=oldfile.stat().st_mtime_ns
        assert prior_body(newfile)==oldfile and not inherit(other)
        assert inherit(newfile) and decode(newfile.read_bytes())==data
        assert json.loads(newfile.with_name('lens.json').read_text())==lens
        assert not inherit(newfile) and not newfile.with_suffix('.prev').exists()
        assert oldfile.read_bytes()==raw and oldfile.stat().st_mtime_ns==stamp
        # If a second window has committed settings after sleep, refuse the
        # automatic restore. A normal start can still use the new commit.
        class Trial:
            path=base
            slot=newfile
            def mark(self,msg):self.note=msg
        machine=Trial()
        wake=base/'wake-body'
        wake.write_text(sig)
        ArmPower.prepare_body(machine)
        assert machine.note=='wake body verified'
        wake.write_text('0'*64)
        try:ArmPower.prepare_body(machine)
        except ValueError:pass
        else:raise AssertionError('stale wake accepted')
        assert newfile.read_bytes()==raw
        for name in ('before-reset-test.bin','body.prev'):
            saved=newfile.with_name(name)
            newfile.rename(saved)
            assert not inherit(newfile)
            saved.rename(newfile)
        for key in (old.user,other.parent.name,'q7_00000000_any'):
            try:b.check_body(key)
            except ValueError:continue
            raise AssertionError(key)
        for n,bad in enumerate(('mismatch','out-of-range','corrupt')):
            src=base/bad/old.user/'body.bin'
            dst=base/bad/b.user/'body.bin'
            src.parent.mkdir(parents=True)
            dst.parent.mkdir()
            src.write_bytes(raw[:-1] if n==2 else raw)
            invalid=dict(lens,body='0'*64) if n==0 else dict(lens,av_tv=0x10D21)
            src.with_name('lens.json').write_text(json.dumps(invalid))
            if n==2:
                try:inherit(dst)
                except ValueError:pass
                else:raise AssertionError('corrupt source accepted')
                assert not dst.exists()
            else:
                assert inherit(dst) and not dst.with_name('lens.json').exists()
    print('PASS | v6 source retained | v7 copy and lens | firmware isolation | reset | bad records | stale wake')
if __name__=='__main__':test()
