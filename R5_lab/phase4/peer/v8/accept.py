"""Read-only verification of v0.8 camera output. Run from peer, with -m v8.accept."""
from pathlib import Path
from io import BytesIO
from statistics import mean
import hashlib,json,re
from PIL import Image
from .disk import check
from .photos import Photos
from .calibration import SIZE,LINES,SWATCHES
from .scene import preview
from .codec import describe,decode
from body_store import directory

ROOT=Path(__file__).resolve().parents[1]
def records(path):
    return [json.loads(line) for line in path.read_text('utf8').splitlines() if line]

def contrast(im):
    """Measure in-phase bright minus dark pixel values in the three line pairs.
    Frequencies are specified in original coordinates, including fractional
    output positions. Avoid all edges, aliases and OSD areas in the windows."""
    w,h=im.size
    result=[]
    for top,period in LINES:
        y=round((top+191.5)*h/SIZE[1])
        left=round(3510*w/SIZE[0])
        samples=im.crop((left,y-2,round(5994*w/SIZE[0]),y+3)).convert('L')
        lo,hi=[],[]
        for i in range(samples.width):
            phase=((i+left+.5)*SIZE[0]/w-3456)%period/period
            if .10<phase<.40 or .60<phase<.90:
                (lo if phase<.5 else hi).append(mean(samples.getpixel((i,k)) for k in range(5)))
        result.append(round(mean(hi)-mean(lo),2))
    return result

def swatches(im):
    w,h=im.size
    return [im.getpixel((round((1312+i*1376)*w/SIZE[0]),round(1000*h/SIZE[1]))) for i in range(6)]

def lms(card,folder,source):
    data=source.read_bytes()
    with Image.open(BytesIO(data)) as ref:
        check(ref.size==SIZE,'wrong chart')
        ref=ref.convert('RGB')
        pixels=describe(ref.tobytes())
        colors=swatches(ref)
        bars=contrast(ref)
    small=Image.frombytes('RGB',(640,480),preview(data)).crop((0,27,640,453))
    details=[]
    shots=records(folder/'capture.jsonl')
    written=records(folder/'storage.jsonl')
    commits=[r for r in records(folder/'card.jsonl') if r['reason']==2]
    check(len(written)==len(shots)==len(commits)==3,'expected exactly three shutter releases')
    for i,(shot,ack,commit,expected) in enumerate(zip(shots,written,commits,[(9504,6336),(6240,4160),(4752,3168)])):
        check(shot['seq']==commit['seq']==i+1 and ack=={'seq':i+1,'status':0},'write failed')
        src=shot['scene']
        check(src['file']==describe(data) and src['box']==[0,0,*SIZE] and not src['upsampled'],'source switched or cropped')
        if i==0:check(src['sampled']==pixels,'L samples do not match original')
        check(shot['model']['size']==i and shot['model']['format']==3 and shot['source']==1 and
              shot['aspect']==shot['crop']==shot['model']['aspect']==0,'unexpected menu state')
        check(shot['epoch']==shots[0]['epoch'] and shot['sensor']==shots[0]['sensor'],'preview or scene changed')
        key=commit['verified']+'.JPG'
        buf=card.data(key)
        check(describe(buf)==shot['jpeg'] and shot['jpeg']['sha256']==commit['photos'][key],'card hash')
        with Image.open(BytesIO(buf)) as pic:
            pic.load()
            check(pic.format=='JPEG' and pic.size==expected,'JPEG mismatch')
            ex=pic.getexif().get_ifd(34665)
            check((ex[40962],ex[40963])==expected and ex[34855]==shot['iso'] and
                  float(ex[33437])==shot['aperture']/100 and float(ex[33434])==1/shot['shutter'],'Exif mismatch')
            delta=max(abs(a-b) for c,t in zip(swatches(pic),colors) for a,b in zip(c,t))
            check(delta<=12,'framing or exposure drift')
            bands=contrast(pic)
            control=contrast(small.resize(expected,Image.Resampling.LANCZOS))
            check(min(bands)>40 and all(a-abs(b)>40 for a,b in zip(bands,control)),'lost high frequency detail')
            details.append(dict(selection='LMS'[i],size=expected,file=key,bytes=len(buf),sha256=commit['photos'][key],
                     rgb_max_error=delta,bars=bands,preview_bars=control,quality=shot['quality']))
    return dict(test='LMS',source=describe(data),periods=[p for _,p in LINES],original_bars=bars,
                sensor=shots[0]['sensor'],files=details)

def session(folder):
    instance=(folder/'instance').read_text('ascii').strip()
    check(re.fullmatch(r'q8_[0-9a-f]{8}_[a-z0-9]{1,12}',instance),'test body required')
    firmware=json.loads((folder/'firmware.json').read_bytes())
    from v8.firmware import choose
    check(firmware==choose('stock').record(),'unexpected AP or CP')
    guest=(folder/'guest.log').read_text('utf8',errors='replace')
    check('Fsys_Mount /nondev/rm3 0x300 drive=0x41 rc=0' in guest,'guest mount')
    check((folder/'sd-synced').is_file() and (folder/'off').is_file()
        and re.fullmatch('[a-f0-9]{64}',(folder/'committed').read_text('ascii'))
        and not any((folder/f).exists() for f in ('card-fault.log','capture-fault.log','save-failed','cp-fault.log')),
        'incomplete power-off')
    cards=records(folder/'card.jsonl')
    check(cards[-1]['reason']==1 and cards[-1]['capacity']==1<<30,'card not synchronized')
    return instance,guest,cards[-1]

def exposure_session(folder):
    instance,guest,card=session(folder)
    shots=records(folder/'capture.jsonl')
    stored=records(folder/'storage.jsonl')
    snapshots=[r for r in records(folder/'card.jsonl') if r['reason']==2]
    n=len(shots)
    check(n and len(stored)==len(snapshots)==n and 'Caution [INVALID_THIS_FUNCTION]' not in guest,
          'invalid capture session')
    for event in ['S1 AP state=1','S2 AP state=1 gate=1 drive=65 pending=0',
          'AP clock state=0 shutter_inhibit=0','sidb update rc=0','sidb flush rc=0','sidb select rc=0']:
        check(guest.count(event)==n,'missing AP event '+event)
    for i,(shot,ack,snap) in enumerate(zip(shots,stored,snapshots),1):
        check(shot['seq']==snap['seq']==i and ack==dict(seq=i,status=0),'uncommitted exposure')
        for ext,field,log,section in [('.JPG',shot['jpeg'],'photo','photos'),('.ARW',shot['scene'].get('arw'),'raw','raw')]:
            name=snap['verified']+ext
            if field and field['size']:
                check(f'{log} seq={i} file=A:{name} bytes={field["size"]} verified=1' in guest,'Fsys readback')
                check(snap[section][name]==card[section][name]==field['sha256'],'snapshot mismatch')
            else:check(name not in card[section],'unexpected alternative file')
    return instance,card

def replay(before,after,card,files,steps):
    """Match cold boot, MPR selections, real guest bitstreams, decoded planes
       and actual composite pixels. A prefetch alone cannot pass."""
    import zlib
    inst,prior=exposure_session(before)
    same,guest,last=session(after)
    check(inst==same and before!=after,'cold boot must be a new session of the same body')
    power=(after/'power.tsv').read_text('utf8')
    check('slot1 loaded '+prior['digest'] in power and 'loaded '+(before/'committed').read_text('ascii') in power,'session handoff')
    check(prior['raw']==last['raw'] and prior['photos']==last['photos'],'card changed')
    check('rep_single_playback -> scr7102_0001_still' in guest,'native playback screen')
    frames=json.loads((after/'steps.json').read_bytes())
    trace=(after/'gpe.log').read_text('utf8',errors='replace')
    sdf=records(after/'sdf.jsonl')
    check(not any('error' in x for x in sdf) and not re.search(r'LINK_DECLINED [^\n]*dst=(9056000f|9061003c|92840747) ',trace),'decoder or device fault')
    check(len(files)==len(steps)>0,'missing displays')
    other=re.findall(r'LINK_DECLINED [^\n]+',trace)
    pages=[]
    for key,k in zip(files,steps):
        raw=key.endswith('.ARW')
        data,_=card.preview(key)
        stream=describe(data)
        check(('A:'+key) in guest and 'playback ReadStillImage' in guest,'native read')
        if raw:
            check(f'ARW view playback A:{key} rc=0' in guest and
                  f'ARW view source=A:{key}' in guest,'embedded ARW preview')
        step=frames[k]
        words=step['words']
        check(step['screen']=='scr7102_0001' and words[15]==4 and not step['bad'],'wrong display gate')
        requests=[x for x in sdf if x['jpeg']==stream and x['panel']['crc']==words[24] and
            f'SD8_REPLAY seq={x["seq"]} handle={x["handle"]:x} image={words[24]:08x} ' in trace]
        check(requests,'no exact decode-to-display chain for '+key)
        req=requests[0]
        with Image.open(after/'lcd'/step['lcd']) as panel:
            check(panel.size==(640,480) and zlib.crc32(panel.convert('RGB').tobytes())==words[31],'LCD integrity')
        pages.append(dict(file=key,source='ARW IFD0' if raw else 'JPEG',bytes=stream['size'],sha256=stream['sha256'],
            size=(req['width'],req['height']),job=req['seq'],handle=hex(req['handle']),
            panel_crc='%08x'%words[24],lcd_crc='%08x'%words[31],screen=step['screen'],frame=step['lcd']))
    return dict(body=inst,capture=before.name,reboot=after.name,digest=prior['digest'],pages=pages,other_declines=other)

def raw_check(card,pair,pure,source):
    import sys,struct
    sys.path.insert(0,str(ROOT/'v8/_check'))
    import rawpy
    result=[]
    for session_dir,fmt in ((pair,1),(pure,0)):
        inst,report=exposure_session(session_dir)
        shot,=records(session_dir/'capture.jsonl')
        check((shot['model']['format'],shot['model']['raw_type'])==(fmt,0),'expected uncompressed RAW')
        check(shot['scene']['file']==describe(source.read_bytes()) and not shot['scene']['upsampled'],'wrong input')
        commit,=[x for x in records(session_dir/'card.jsonl') if x['reason']==2]
        key=commit['verified']+'.ARW'
        check(report['raw'][key]==card.card.file_hash(key),'RAW round trip')
        data=card.data(key)
        check(describe(data)==shot['scene']['arw'],'ARW digest')
        view,dims=card.preview(key)
        check(dims==SIZE,'active ARW size')
        with Image.open(BytesIO(view)) as small:
            small.load()
            check(small.size==(1620,1080) and small.getexif().get_ifd(34665)[34855]==shot['iso'],'embedded JPEG')
        with rawpy.imread(BytesIO(data)) as dev:
            s=dev.sizes
            check((s.raw_width,s.raw_height,s.crop_left_margin,s.crop_top_margin,s.crop_width,s.crop_height)
                  ==(9600,6376,32,20,*SIZE),'Sony CFA geometry')
            check(dev.white_level==16383 and dev.black_level_per_channel==[512]*4 and
                  bytes(dev.color_desc[n] for n in dev.raw_pattern.flat)==b'RGGB','levels or CFA')
            raw=dev.raw_image[s.crop_top_margin:s.crop_top_margin+s.crop_height,
                              s.crop_left_margin:s.crop_left_margin+s.crop_width]
            pixels=describe(raw.tobytes())
            check(pixels==shot['scene']['rggb14'] and 512<=raw.min()<raw.max()<=16383,'RAW pixel mismatch')
            developed=dev.postprocess(half_size=True,use_camera_wb=True)
            check(developed.shape==(3188,4784,3) and int(developed.max())-int(developed.min())>100,'LibRaw development')
            sample=dict(session=session_dir.name,mode=('RAW + JPEG' if fmt else 'RAW'),file=key,
                    arw=describe(data),preview=describe(view),crop=SIZE,raw=[s.raw_width,s.raw_height],
                    effective_rggb14=pixels,half_size=developed.shape,developed=describe(developed.tobytes()))
            del raw,developed
        del data
        if fmt:
            jpeg=card.data(commit['verified']+'.JPG')
            check(describe(jpeg)==shot['jpeg'] and len(jpeg)>4<<20,'large paired JPEG')
            with Image.open(BytesIO(jpeg)) as image:
                image.load()
                check(image.size==SIZE,'paired JPEG dimension')
            sample['jpeg']=describe(jpeg)
        else:
            check(commit['verified']+'.JPG' not in card.items,'extra JPEG on pure RAW')
            power=(session_dir/'power.tsv').read_text()
            events=(session_dir/'events.tsv').read_text()
            def stamp(text,word):return float(next(l.split()[0] for l in text.splitlines() if word in l))
            times=dict(drain=stamp(power,'slot1 draining'),commit=stamp(power,'slot1 saved'),
                       synced=stamp(power,'slot1 synced'),shutdown=stamp(events,'-> scr0039_shutdown'))
            check(times['drain']<times['commit']<times['synced']<=times['shutdown'],'OFF did not drain media')
            sample['off_seconds']=times
        result.append(sample)
    check(result[0]['effective_rggb14']==result[1]['effective_rggb14'],'source changed')
    return dict(files=result,rawpy=rawpy.__version__,libraw=rawpy.libraw_version)

def verify(lms_capture,lms_play,pair,pure,raw_play,source,*,archive=None):
    def open_card(s):
        if archive is not None:
            from .audit import Originals
            return Originals(archive/('LMS' if s==lms_capture else 'ARW'))
        inst=(s/'instance').read_text('ascii').strip()
        check(re.fullmatch(r'q8_[0-9a-f]{8}_[a-z0-9]{1,12}',inst),'isolated body')
        return Photos(directory(inst)/'slot1.r5sd')
    j=open_card(lms_capture)
    check(len(j.items)==3 and all(k.endswith('.JPG') for k in j.items),'unexpected DCF files')
    sizes=lms(j,lms_capture,source)
    playback=replay(lms_capture,lms_play,j,j.items[::-1],[3,5,7])
    del j
    a=open_card(pure)
    check(len(a.items)==3 and sum(k.endswith('.ARW') for k in a.items)==2,'ARW files')
    raw=raw_check(a,pair,pure,source)
    played=replay(pure,raw_play,a,[a.items[2],a.items[1]],[1,2])
    check(a.items[0][:-4]==a.items[1][:-4] and a.items[1].endswith('JPG'),'unpaired')
    check('unit=40d ' in (raw_play/'gpe.log').read_text(errors='replace'),'large pool unused')
    state=re.findall(r'AP8 capture_inhibit=(\d+)',(raw_play/'dial.log').read_text(errors='ignore'))
    check(state[-2:]==['1','0'],'capture did not resume')
    return dict(firmware=json.loads((pure/'firmware.json').read_bytes()),sizes=sizes,
                lms_playback=playback,raw=raw,raw_playback=played)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('sessions',nargs=5,metavar='SESSION',help='LMS, LMS PLAY, pair, RAW, RAW PLAY')
    p.add_argument('--source',type=Path,default=ROOT/'out/scene8.png')
    args=p.parse_args()
    if not all(re.fullmatch('r5_[0-9]{6}_[0-9]{6}_[a-f0-9]{6}',k) for k in args.sessions):
        p.error('expected session names')
    print(json.dumps(verify(*(ROOT/'sessions'/k for k in args.sessions),args.source),indent=2))
