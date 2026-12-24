"""Resolve one versioned boot selection. Never accept a command or an arbitrary host path in a session."""
from pathlib import Path
from dataclasses import dataclass
import json,re
from community.images import select,V5

BASE=Path(__file__).resolve().parents[1]
LIB=BASE/'v6/images'
KERNEL='bdb129ad6806e3e33f1a1b9c094c0c97c4940bdea7aa9c09cef18f02e4012e66'
STOCK_AP='41bd8f4cda1f44c7038912837737e1ce6a650065f2108061ada30e5c7f9ce7c7'
TITLES={'stock':'原厂 4.00','ha483':'Hearts-Ace 4.83 · 上游应用','ha483fix':'Hearts-Ace 4.83 · 画幅修正'}
@dataclass(frozen=True)
class Boot:
    key:str
    title:str
    path:Path
    sha:str
    ap:str
    @property
    def user(self):
        return 'v6_'+self.sha[:20]
    def check_body(self,name):
        if name!=self.user and not re.fullmatch('q6_'+self.sha[:8]+'_[a-z0-9]{1,12}',name):
            raise ValueError('firmware and body identifiers do not match')
    def record(self):
        return dict(key=self.key,sha256=self.sha,ap=self.ap,kernel=KERNEL)
def choose(key):
    if key=='stock':
        path=BASE/'build/v5.cpio'
        if json.loads(path.with_suffix('.json').read_bytes())['sha256']!=V5:raise ValueError('stock carrier identity')
        return Boot(key,TITLES[key],path,V5,STOCK_AP)
    if key in ('ha483','ha483fix'):
        path,info=select(BASE/'community','ha483_fixmain' if key=='ha483fix' else 'ha483_main')
        return Boot(key,TITLES[key],path,info['sha256'],info['ap'])
    if isinstance(key,str) and re.fullmatch('local-[a-f0-9]{64}',key):
        sha=key[6:]
        path=LIB/(sha+'.cpio')
        meta=path.with_suffix('.json')
        if (not path.is_file() or not meta.is_file() or path.is_symlink() or meta.is_symlink()
            or meta.stat().st_size>4096):raise ValueError('导入镜像缺失或元数据异常')
        info=json.loads(meta.read_bytes())
        if (info['base']!=V5 or info['sha256']!=sha or not re.fullmatch('[a-f0-9]{64}',info['ap'])
            or not re.fullmatch(r'[\w .·()（）+\-]{1,42}',info['title'])):raise ValueError('镜像清单不匹配')
        return Boot(key,info['title'],path,sha,info['ap'])
    raise ValueError('unknown profile')
def selected(folder,instance):
    data=json.loads((folder/'firmware.json').read_bytes())
    boot=choose(data['key'])
    if boot.record()!=data:raise ValueError('boot selection changed')
    boot.check_body(instance)
    if boot.key.startswith('local-'):
        from v6.library import inspect_image
        if inspect_image(boot.path)!=boot.ap:raise ValueError('导入的应用已变化')
    return boot
