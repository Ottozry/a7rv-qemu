"""Sequential clean boots, with real direction-key round trips on Language."""
import hashlib
import json
import sys
import time
from camera import Camera,BOOT,GUIDES,test_profile
from peer_profiles import OS

def check(condition,what):
    if not condition:raise RuntimeError(str(what))

def run():
    a=Camera(test_profile(sys.argv))
    result=dict(session=a.name,ok=False)
    def wait(test,limit):
        end=time.monotonic()+limit
        while time.monotonic()<end:
            a.poll()
            check(not a.fault and not a.shutting and a.running,(a.status,a.fault,a.screen))
            if test():return
            time.sleep(.04)
        raise TimeoutError((a.status,a.code,a.pressed,a.screen))
    try:
        a.start()
        wait(lambda:a.code==BOOT,95)
        result['language_s']=round(time.monotonic()-a.started,3)
        raw=a.frame
        time.sleep(1.25)
        for i,(k,target) in enumerate(zip('du',(GUIDES['zh'][1][1],BOOT)),1):
            check(a.key(k),'reject '+k)
            wait(lambda:a.code==target and a.pressed==i,7)
            result[k]=hashlib.sha256(a.frame).hexdigest()
            time.sleep(.6)
        check(a.frame==raw and a.cpus==4 and a.swap,'round trip')
    except Exception as exc:
        result['error']=str(exc)
    finally:
        a.stop()
        if a.proc:
            result['exit']=a.proc.wait(timeout=35)
            p=a.folder/'guest.json'
            if p.exists():
                j=json.loads(p.read_bytes())
                info=j['observations']
                result.update(qemu=j['emulator_sha256'],cpio=j['ramfs'],modules=info['modules_ok'])
                result['ok']=bool('error' not in result and not result['exit'] and j.get('stop_requested') and
                                  info['appfw_task'] and info['modules_ok']==(32 if a.profile in OS else 22)
                                  and not info['exception'])
            (a.folder/'startup.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    count=int(sys.argv[1]) if len(sys.argv)>1 else 4
    if not 1<=count<=12:raise SystemExit('1..12 boots')
    good=0
    for i in range(count):
        result=run()
        good+=result['ok']
        print(i+1,result['session'],result['ok'],result.get('language_s'),result.get('error',''),flush=True)
    print('clean VM startup and UI round trips',good,'/',count,flush=True)
    if good!=count:raise SystemExit(1)
