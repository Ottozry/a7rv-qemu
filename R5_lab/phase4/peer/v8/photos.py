"""Read-only card browser backend. No access to the running guest or LCD."""
import hashlib,os
from pathlib import Path
from .disk import Image,Fat,BUFSIZE,check

class Photos:
    def __init__(self,path):
        self.card=Fat(Image.load(path))
        self.items=self.card.originals()
        self.used=len(self.card.allocated)*4096

    def data(self,key):
        check(key in self.items,'unknown file')
        data=self.card.read(key)
        if key.endswith('.ARW'):check(data[:4]==b'II*\0','bad ARW')
        else:check(data[:2]==b'\xff\xd8' and data[-2:]==b'\xff\xd9','bad JPEG')
        return data

    def preview(self,key):
        check(key in self.items,'unknown file')
        if key.endswith('.ARW'):
            from .arw import read_preview
            return read_preview(self.card.chunks(key))
        return self.data(key),None

    def export(self,key,directory):
        # A DCF basename is whitelisted by the constructor, no arbitrary
        # card filenames or subdirectories may be materialized on the PC.
        check(key in self.items,'unknown file')
        signature=self.card.file_hash(key)
        def matches(path):
            if path.is_symlink() or not path.is_file():return False
            if path.stat().st_size!=self.card.files[key][0]:return False
            sha=hashlib.sha256()
            with path.open('rb') as f:
                while part:=f.read(BUFSIZE):sha.update(part)
            return sha.hexdigest()==signature
        target=Path(directory)
        check(target.is_dir() and not target.is_symlink(),'invalid export directory')
        name=key.rsplit('/',1)[-1]
        dest=target/name
        for i in range(1,10001):
            try:
                f=dest.open('xb')
            except FileExistsError:
                if matches(dest):return dest
                dest=target/(name[:-4]+'-'+str(i)+name[-4:])
                continue
            with f:
                for part in self.card.chunks(key):f.write(part)
                f.flush()
                os.fsync(f.fileno())
            if not matches(dest):raise OSError('export verification failed')
            return dest
        raise FileExistsError(name)

