"""Read the stock idle sequence on a disposable v6 camera. No saved user body."""
from pathlib import Path
import sys,time,struct,secrets,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from camera import Camera
from v6.firmware import choose
from body_store import directory,commit,decode
def main():
    boot=choose('stock')
    ident='q6_'+boot.sha[:8]+'_'+secrets.token_hex(4)
    dest=directory(ident)
    dest.mkdir()
    commit(dest/'body.bin',decode((directory('qa_414532e4')/'body.bin').read_bytes()))
    a=Camera('v5',firmware=boot,instance=ident)
    print(a.name,ident,flush=True)
    t0=time.monotonic()
    def wait_for(test,limit):
        end=time.monotonic()+limit
        while not test() and time.monotonic()<end and a.running:
            a.poll()
            if a.fault:raise RuntimeError(a.fault)
            time.sleep(.035)
        print(round(time.monotonic()-t0,1),a.screen,a.shutting,a.ready,a.code,a.preview.frames,flush=True)
        return test()
    try:
        a.start();a.guard(False)
        assert wait_for(lambda:a.ready,115)
        wait_for(lambda:False,2)
        assert a.key('5')
        assert wait_for(lambda:a.shutting,102)
        wait_for(lambda:False,6)
        print('UI key result',a.event(2,1),flush=True)
        # Send just one half press and one release via the existing v5 contact
        # device even though the v6 UI has stopped accepting requests.
        for level in [1,0]:
            with (a.folder/'controls.bin').open('ab') as f:
                f.write(struct.pack('<4i',2,level,0,0))
            wait_for(lambda:False,1.3 if level else 7.)
        a.power_off()
        wait_for(lambda:not a.running,42)
        a.poll()
        print('closed',a.committed,a.save_error,flush=True)
    finally:
        if a.running:a.stop();a.proc.wait(30)
if __name__=='__main__':main()
