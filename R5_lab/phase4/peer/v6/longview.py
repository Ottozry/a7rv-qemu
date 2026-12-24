"""Optional, cancellable in-camera setup. Changes the AP preference only through its own UI."""
import time,hashlib
import numpy as np
# Hashes of the page counters in existing 4.00 captures, pages 43 through 57.
MARKERS=('eaeea9c3c46dd910','4accf1d0bfd83cde','9c7b1fcf7af0ed89','4ee25b85cd515d49',
         'af642a20b1b04553','ccdefbdf2290d8be','3067c401306b7b07','1fd40c1e6b35ed47',
         '073656d5f8294521','c346f9bf563e8ee8','519c47c398a08943','07ff399c9ab66baf',
         '7b4d2161f9eca1c1','154bf7a37afef02f','25b5d1f45f231e90')
def page(raw):
    if not raw:return
    v=np.frombuffer(raw,'<u2').reshape(480,640)
    bits=(v[2:36,560:640]>>12)>=6
    mark=hashlib.sha256(bits.tobytes()).hexdigest()[:16]
    return 43+MARKERS.index(mark) if mark in MARKERS else None

class LongView:
    completion='已通过原厂设置关闭自动关机，半按快门返回取景'
    finished=False
    steps=range(28)
    index=0
    def __init__(self,camera):
        self.a=camera
        self.start=time.monotonic()
        self.next=self.start
        self.waiting=None
        self.release=None
        self.index=0
        self.actions=self.path()
    def cancel(self):
        if self.release:
            self.a.event(*self.release)
            self.release=None
    def path(self):
        a=self.a
        off='960ceb2a2ead7ee4'
        if a.screen=='scr0132_0001':yield 'm'
        yield lambda:a.screen in ('scr7001_1002','scr7001_1003')
        if not page(a.frame):
            yield (24,403)
            yield lambda:a.screen=='scr7001_1002' and bool(page(a.frame))
        if a.screen=='scr7001_1003' and page(a.frame)!=53:yield 'l'
        if a.screen=='scr7001_1002':
            for _ in range(12):
                n=page(a.frame)
                if n==53:break
                if not n:raise TimeoutError('未识别设置页，请手动选择电源设置选项')
                delta=1 if n<53 else -1
                yield 'd' if delta==1 else 'u'
                # Two setup groups span two pages. A down stroke can
                # go from 45 to 47 or from 50 to 52 in the group column.
                yield lambda:(a.screen=='scr7001_1002' and page(a.frame) in
                              (n+delta,n+2*delta) and abs(page(a.frame)-53)<abs(n-53))
            yield lambda:page(a.frame)==53
            yield 'e'
        yield lambda:a.screen=='scr7001_1003' and page(a.frame)==53
        if a.code==off:return
        if a.code=='ada06140e0853313':yield 'd'
        yield lambda:a.code in ('2b071c23b7bf97c5',off)
        if a.code==off:return
        yield 'e'
        yield lambda:a.code=='1eebb38ddd6ef28c'
        yield (201,117)
        # Confirm only an exact match for this one power warning.
        yield lambda:a.code=='ac16588c4f8ab538'
        yield 'u'
        yield lambda:a.code=='3cd4bb8853a755fd'
        yield 'e'
        yield lambda:a.code==off
    def advance(self,code,now):
        if self.finished or now<self.next:return ''
        if self.release:
            self.cancel()
            self.next=now+.77
            return ''
        if now-self.start>37:raise TimeoutError('已停止自动操作，请手动检查原厂电源选项')
        if self.waiting:
            if not self.waiting():
                if now-self.since>3:
                    raise TimeoutError('页面与预期不符，已停止。请手动检查电源设置选项。')
                return ''
            self.waiting=None
        task=next(self.actions,None)
        if task is None:
            self.finished=True
            return ''
        if callable(task):
            self.waiting=task
            self.since=now
            return ''
        self.index+=1
        self.next=now+.87
        if isinstance(task,tuple):
            if not self.a.event(3,1,*task):raise TimeoutError('触摸操作不可用')
            self.release=(3,0,*task)
            self.next=now+.155
            return ''
        return task
    def landed(self,code,now):return self.finished and code=='960ceb2a2ead7ee4'

