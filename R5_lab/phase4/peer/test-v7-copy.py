"""Optional local wake check using a temporary, isolated copy of saved v0.6 settings.
Only transient q7_ slots are booted. The two ordinary user slots never get opened
for writing. No saved body or user metadata is included in the report.
"""
import sys,runpy,tempfile,hashlib,contextlib,time,json,re
from pathlib import Path
if '--v7' not in sys.argv:sys.argv.append('--v7')
d=runpy.run_path(str(Path(__file__).with_name('test-v6.py')))
Trial,CameraWindow,Qt,QTest,app_init=[d[k] for k in ('Trial','CameraWindow','Qt','QTest','application')]
from v6.firmware import choose as previous
from v7.firmware import choose,inherit
from body_store import directory,decode,commit
from v6.power import preferences
from v7.evidence import PROOF,verify_session,assets

def run():
    if not __debug__:raise RuntimeError('run with assertions')
    c=choose('stock')
    a=previous('stock')
    saved=directory(a.user)/'body.bin'
    user=directory(c.user)/'body.bin'
    lens=saved.with_name('lens.json')
    def identity(p):
        if p.is_file():return (p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).digest())
    before=list(map(identity,(saved,lens,user)))
    raw=saved.read_bytes()
    data=decode(raw)
    prefs=preferences(data)
    if prefs[3]!=4:raise ValueError('test uses 1 minute auto power off')
    with contextlib.ExitStack() as ctx:
        base=Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        origin=base/a.user/'body.bin'
        slot=base/c.user/'body.bin'
        origin.parent.mkdir()
        slot.parent.mkdir()
        origin.write_bytes(raw)
        if lens.is_file():origin.with_name('lens.json').write_bytes(lens.read_bytes())
        assert inherit(slot) and decode(slot.read_bytes())==data
        basepath=directory(c.user).parent
        for _ in range(12):
            folder=Path(ctx.enter_context(tempfile.TemporaryDirectory(prefix='q7_'+c.sha[:8]+'_',dir=basepath)))
            if re.fullmatch(r'q7_[a-f0-9]{8}_[a-z0-9]{8}',folder.name):break
        c.check_body(folder.name)
        assert folder.name.startswith('q7_') and folder.parent==basepath
        commit(folder/'body.bin',decode(slot.read_bytes()))
        if slot.with_name('lens.json').exists():
            (folder/'lens.json').write_bytes(slot.with_name('lens.json').read_bytes())
        trial=Trial.__new__(Trial)
        trial.errors=[]
        w=trial.w=CameraWindow(c,body=lambda b:folder.name)
        w.setAttribute(Qt.WA_DontShowOnScreen,True)
        w.resize(1210,728)
        w.show()
        w.launch()
        print('TEST copy',w.vm.name,flush=True)
        try:
            trial.wait(lambda:w.vm.ready,130,'first boot')
            trial.live()
            old=w.vm
            assert old.instance==folder.name and not old.pressed and old.power_save==4
            assert 'loaded '+hashlib.sha256(data).hexdigest() in (old.folder/'power.tsv').read_text()
            trial.key('5',1800)
            trial.live()
            exposure=w.shown.exposure
            assert w.shown.mode==5
            print('READY',old.name,flush=True)
            trial.wait(lambda:w.sleeping and not w.vm.running and w.powered_down,138,'automatic power down')
            assert old.commit_digest and old.committed and not old.save_error and not old.fault
            assert old.shutdown_from=='scr0132_0001'
            assert not w.wake_pending
            started=time.monotonic()
            trial.click(w.restart)
            trial.wait(lambda:w.vm is not old,10,'wake button')
            print('WAKE',w.vm.name,flush=True)
            trial.wait(lambda:w.vm.ready and w.shown and w.shown.mode==5,140,'resume')
            trial.wait(lambda:w.shown and w.shown.exposure==exposure,9,'restored exposure')
            trial.live()
            elapsed=round(time.monotonic()-started,2)
            new=w.vm
            assert new.instance==folder.name and new.power_save==4 and old.detents==new.detents
            assert 'loaded '+old.commit_digest in (new.folder/'power.tsv').read_text()
            assert not (new.folder/'controls.bin').stat().st_size and not w.last_depth
            trial.key('m')
            trial.wait(lambda:new.screen.startswith('scr7001'),12,'menu')
            trial.shutter()
            trial.click(w.restart)
            trial.wait(lambda:not new.running and w.powered_down,65,'manual off')
            assert new.committed and not new.save_error and not new.fault
            assert preferences(decode((folder/'body.bin').read_bytes()))==prefs
            catalog=assets()
            for camera in (old,new):verify_session(camera.folder,catalog)
            print('MENU and re-save OK',flush=True)
        finally:
            if w.vm.running:
                w.vm.stop()
                w.vm.proc.wait(35)
            w.close()
    assert not folder.exists() and not slot.exists()
    assert before==list(map(identity,(saved,lens,user)))
    result=dict(passed=True,copy_only=True,old_unchanged=True,new_slot_unchanged=True,
                restored=True,button_seconds=elapsed,temporary_slot_removed=True)
    print('PASS',result)
    (PROOF/'copy-check.json').write_text(json.dumps(result,indent=2)+'\n',encoding='ascii')
if __name__=='__main__':
    app=app_init()
    run()
