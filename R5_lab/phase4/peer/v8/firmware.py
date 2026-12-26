"""Each firmware has its own v8 camera and card."""
from dataclasses import dataclass
import re,json
from v7 import firmware as source

def prior_body(slot):
    """Look for the same image only, before this v8 body has been used."""
    root=slot.parent
    if (not re.fullmatch(r'v8_[0-9a-f]{20}',root.name) or root.is_symlink()
            or slot.exists() or slot.is_symlink() or slot.with_suffix('.prev').exists()
            or any(root.glob('before-reset-*.bin'))):return None
    for version in ('v7_','v6_'):
        old=root.with_name(version+root.name[3:])/'body.bin'
        if not old.parent.is_symlink() and not old.is_symlink() and old.is_file():return old
    return None

def inherit(slot):
    old=prior_body(slot)
    if old and source.copy_settings(slot,old):return old.parent.name[:2]
    return None

@dataclass(frozen=True)
class Boot(source.Boot):
    @property
    def user(self):
        return 'v8_'+self.sha[:20]
    def check_body(self,name):
        if name!=self.user and not re.fullmatch('q8_'+self.sha[:8]+'_[a-z0-9]{1,12}',name):
            raise ValueError('v0.8 firmware and body identifiers do not match')
    def record(self):
        return dict(super().record(),version='0.8')

def choose(key):
    return Boot(**vars(source.choose(key)))

def selected(folder,instance):
    data=json.loads((folder/'firmware.json').read_bytes())
    obj=choose(data['key'])
    obj.check_body(instance)
    if data!=obj.record():raise ValueError('changed v0.8 boot selection')
    if obj.key.startswith('local-'):
        from v6.library import inspect_image
        if inspect_image(obj.path)!=obj.ap:raise ValueError('导入的应用已变化')
    return obj
