"""An opt-in local preference for one visible menu choice in this VM."""
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

SLOT=Path(__file__).resolve().parent/'preferences'/'ILCE-7RM5_400.json'
LABELS=('开','自动','关')

class CropSlot:
    def __init__(self,path=SLOT):
        self.path=Path(path)
        self.value=None
        self.error=''
        self.snapshot=None
        try:
            self.snapshot=self.read_slot()
            if self.snapshot is None:return
            content=json.loads(self.snapshot)
            if not isinstance(content,dict) or set(content)!={'aps_c','schema'} or content['schema']!='7rm5-400-v1':
                raise ValueError('schema')
            self.value=self.validate(content['aps_c'])
        except (OSError,ValueError):
            self.error='未读到有效的画幅设置，本次按默认值启动'
    def read_slot(self):
        if self.path.is_symlink():raise ValueError('unexpected link')
        try:
            with self.path.open('rb') as f:data=f.read(257)
        except FileNotFoundError:return None
        if len(data)>256:raise ValueError('oversized')
        return data
    @staticmethod
    def validate(value):
        if value is None or type(value) is int and value in (0,1,2):return value
        raise ValueError('unknown APS-C mode')
    def store(self,value):
        """Null disables recall. Never replace a damaged or unfamiliar file."""
        self.validate(value)
        if self.error:raise ValueError(self.error)
        if self.value==value:return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=None
        try:
            with NamedTemporaryFile('w',encoding='utf8',dir=self.path.parent,delete=False) as f:
                tmp=Path(f.name)
                json.dump(dict(schema='7rm5-400-v1',aps_c=value),f)
                f.write('\n')
            raw=tmp.read_bytes()
            if self.read_slot()!=self.snapshot:raise ValueError('settings changed in another window')
            tmp.replace(self.path)
            self.snapshot=raw
            self.value=value
        finally:
            if tmp:tmp.unlink(missing_ok=True)
