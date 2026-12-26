"""Recheck the five retained exposures. No VM, card access or new captures."""
import hashlib,json,re,zlib
from PIL import Image
from .accept import ROOT,verify,session,records,describe
from .arw import read_preview
from .disk import check

class Originals:
    """Read-only DCF file view of the exported samples."""
    def __init__(self,path):
        self.paths={'/DCIM/100MSDCF/'+f.name:f for f in path.iterdir() if
            re.fullmatch('DSC[0-9]{5}[.](JPG|ARW)',f.name) and f.is_file() and not f.is_symlink()}
        self.items=sorted(self.paths)
        self.card=self
    def data(self,key):
        return self.paths[key].read_bytes()
    def file_hash(self,key):
        return hashlib.sha256(self.data(key)).hexdigest()
    def preview(self,key):
        if not key.endswith('.ARW'):return self.data(key),None
        with self.paths[key].open('rb') as f:
            return read_preview(iter(lambda:f.read(65536),b''))

def check_return(folder,prior):
    # Retained, independent post-DISP shutter test. The test body was a
    # clone, so its new photo cannot change the original five exposures.
    name=(folder/'events/return.txt').read_text('utf8').splitlines()[0]
    check(re.fullmatch('r5_[0-9]{6}_[0-9]{6}_[a-f0-9]{6}',name),'return session')
    d=folder/'replay-data'/name
    body,guest,card=session(d)
    check('_ret' in body and 'slot1 loaded '+prior['digest'] in (d/'power.tsv').read_text('utf8'),'different initial card')
    steps=json.loads((d/'steps.json').read_bytes())
    check([s['label'] for s in steps]==['live','disp-3','disp-2','disp-1','play-2','play-1','return','halfpress','captured'],'interaction order')
    for i,s in enumerate(steps):
        check(s['lcd']==s['label']+'.png','frame name')
        with Image.open(d/'lcd'/s['lcd']) as pic:
            check(zlib.crc32(pic.convert('RGB').tobytes())==s['words'][31],'composite checksum')
        if 1<=i<=5:
            check(s['screen']=='scr7102_000'+('32111'[i-1]) and s['words'][15]==4,'DISP screen')
        else:check(s['screen']=='scr0132_0001' and s['words'][15]==1,'live view')
    for step,page in zip(steps[4:6],prior['pages']):
        check(step['words'][24]==int(page['panel_crc'],16),'foreground changed by prefetch')
    check('YC prefetch h=' in guest and 'YC cache transfer failed' not in guest and
          'bytes=614400 verified=1 result=0' in guest and 'S2 AP state=1 gate=1' in guest and
          'AP clock state=0 shutter_inhibit=0' in guest and 'capture seq=1 status=0' in guest,'shutter sequence')
    trace=(d/'gpe.log').read_text('utf8',errors='replace')
    check('LINK_DECLINED' not in trace and 'SD8_DMM_FAILED' not in trace and
          re.search(r'LINK_DMA_SUM .* fault=0',trace),'media device failure')
    check(records(d/'storage.jsonl')==[dict(seq=1,status=0)],'write receipt')
    shot,=records(d/'capture.jsonl')
    path=folder/'samples/return/DSC00003.ARW'
    check(shot['scene']['kind']=='chart' and shot['scene']['arw']==describe(path.read_bytes()) and
          card['raw']['/DCIM/100MSDCF/'+path.name]==shot['scene']['arw']['sha256'],'new ARW')
    import rawpy
    with rawpy.imread(str(path)) as dev:
        s=dev.sizes
        raw=dev.raw_image[s.crop_top_margin:s.crop_top_margin+s.crop_height,
                          s.crop_left_margin:s.crop_left_margin+s.crop_width]
        check(raw.shape==(6336,9504) and describe(raw.tobytes())==shot['scene']['rggb14'],'new raw pixels')
    print('PASS | DISP x3, page, return, H + J | DSC00003.ARW | 9504 x 6336 | verified RGGB14')

def main():
    folder=ROOT/'proof/v8'
    expected=json.loads((folder/'result.json').read_bytes())
    samples=folder/'samples'
    a,b=expected['lms_playback'],expected['raw_playback']
    names=[a['capture'],a['reboot'],expected['raw']['files'][0]['session'],b['capture'],b['reboot']]
    check(len(set(names))==5 and all(re.fullmatch('r5_[0-9]{6}_[0-9]{6}_[a-f0-9]{6}',n) for n in names),'recording IDs')
    actual=verify(*(folder/'replay-data'/s for s in names),samples/'scene8.png',archive=samples)
    check(json.loads(json.dumps(actual))==expected,'sample or trace mismatch')
    print('PASS | 5 exposures | JPEG L/M/S + RAW/JPEG + RAW | 6 exports | 5 native playback frames')
    print('LibRaw',actual['raw']['libraw'],'RGGB14',actual['raw']['files'][1]['effective_rggb14']['sha256'])
    print('OFF',actual['raw']['files'][1]['off_seconds'])
    check_return(folder,b)

if __name__=='__main__':main()
