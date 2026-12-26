"""Same verified AP packages as v6, separate v7 bodies and board identity."""
import re,json
from dataclasses import dataclass
from v6 import firmware as source
from .boot import SHA,RESOURCE_SHA

def prior_body(slot):
    """Only the matching v6 body, only before first use. Never revive a reset."""
    root=slot.parent
    name=root.name
    if (not re.fullmatch(r'v7_[0-9a-f]{20}',name) or slot.exists()
            or slot.with_suffix('.prev').exists() or any(root.glob('before-reset-*.bin'))):return None
    old=root.with_name('v6_'+name[3:])/'body.bin'
    if old.parent.is_symlink() or old.is_symlink() or not old.is_file():return None
    return old

def inherit(slot):
    """Run with the new slot locked. Source is a read-only committed snapshot."""
    return copy_settings(slot,prior_body(slot))

def copy_settings(slot,old):
    import hashlib
    from body_store import commit,decode
    if not old:return False
    data=decode(old.read_bytes())
    commit(slot,data)
    # The lens file is optional and refers to one precise body commit.
    try:
        obj=json.loads(old.with_name('lens.json').read_bytes())
        word=obj['av_tv']
        if (obj['body']==hashlib.sha256(data).hexdigest() and type(word) is int and
                word>>16==1 and (word>>8)&255<=12 and word&255<=32):
            slot.with_name('lens.json').write_text(json.dumps(dict(body=obj['body'],av_tv=word)),encoding='ascii')
    except (ValueError,OSError,TypeError,KeyError):pass
    return True

@dataclass(frozen=True)
class Boot(source.Boot):
    @property
    def user(self):
        return 'v7_'+self.sha[:20]
    def check_body(self,name):
        if name!=self.user and not re.fullmatch('q7_'+self.sha[:8]+'_[a-z0-9]{1,12}',name):
            raise ValueError('v0.7 firmware and body identifiers do not match')
    def record(self):
        return dict(super().record(),cp=SHA,cpImg=RESOURCE_SHA,version='0.7')
def choose(key):
    return Boot(**vars(source.choose(key)))
def selected(folder,instance):
    data=json.loads((folder/'firmware.json').read_bytes())
    obj=choose(data['key'])
    obj.check_body(instance)
    if data!=obj.record():raise ValueError('changed v0.7 boot selection')
    if obj.key.startswith('local-'):
        from v6.library import inspect_image
        if inspect_image(obj.path)!=obj.ap:raise ValueError('导入的应用已变化')
    return obj
