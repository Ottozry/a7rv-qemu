"""Small reproducible receipts for the original single-boot display traces.

Only metadata, sample counts and hashes are emitted. Never rewrites an
archived receipt. Without --save this command verifies an existing copy,
or prints the digest of the in-memory summary when no copy exists.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

import audit
import glyphs
import panel
import phase
import readstart
import restore
import tv_pixels

DEST = audit.PEER/'proof'/'v9c'/'display'
UI = {128:(14,15),133:(18,),137:(17,18),151:(19,21)}
FILES = ['result.json','actions.tsv','ap.log','gpe.log','osal.tsv','cp.tsv',
         'blocks.tsv','exceptions.log','ap-bus.tsv','cp-bus.tsv']


def digest(path):
    h=sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):
            h.update(block)
    return h.hexdigest()


def summary(n):
    folder=audit.load_run(str(n))
    meta=json.loads((folder/'result.json').read_text(encoding='utf8'))
    timing=phase.verify(folder) if n>=157 else None
    out=dict(run=folder.name,
        build={k:meta.get(k) for k in ('image','executable','observer','harness',
                              'launcher','target','external_exposure','service_emulator')})
    if n in UI:
        doc=audit.ap_layers(folder)
        out.update(pages=doc['pages'][-7:],layers=[
            layer for layer in doc['archived_layers'] if
            layer['name'] in {f'layer-{i:03d}.bin' for i in UI[n]}],
            preview_sha256={p.name:digest(p) for p in sorted(DEST.glob(f'{n}-*.png'))})
    if 145<=n<=148:
        doc=panel.panel(folder)
        out.update(cp_markers=doc['cp_markers'],dsi_last=doc['dsi_packets'][-2:],
            lists=len(doc['observed_lists']),
            complete_lists=sum(bool(m['complete']) for m in doc['observed_lists']),
            mix_completions=len(doc['mix_completions']),pages=doc['pages'][-5:])
    if n>=152:
        doc=glyphs.verify(folder)
        keep=set()
        fields=[]
        for f in doc['fields']:
            # Keep one sample per text, provenance and video state.
            if not f['tv']:
                continue
            key=(f['tv'],f['proof'],f['live'])
            if key in keep:
                continue
            keep.add(key)
            fields.append(f)
        out['cpir']=dict(sha256=doc['cpir_sha256'],fields=fields,
            parameters=[x for x in doc['parameters'] if x.get('pc')=='6212ce'
                        or x['via'].startswith('AP_')])
        if n>=166:
            out['cpir']['retained']=[
                {k:f[k] for k in ('lcd','field','host_us','tv','tv_ids','tv_opaque_checked',
                     'tv_opaque_different','proof','r5','rgb','lcd_sha256')}
                for f in doc['fields'] if f.get('tv') and 'lcd_sha256' in f]
    if n in (154,161) or n>161:
        doc=restore.verify(folder,timing=timing)
        out.update(vdf=doc['requests'],keys=doc['keys'],result=doc['result'],
                   display_witness=doc['display_witness'],
                   captures=[{k:f[k] for k in ('n','field','us','r4','r5','rgb','open','file',
                      'sha256','center','center_different','source_frame','scene') if k in f}
                      for f in doc['lcd'] if 'file' in f])
        if n>=162:
            out['pairs']=doc['pairs']
            out['sample_box_xyxy']=doc['sample_box_xyxy']
            out['live']=[{k:f[k] for k in ('n','us','field','open','r4','r5','rgb',
                      'source_frame','center_mean','error') if k in f} for f in doc['lcd']]
            out['strict_switches']=doc['strict_switches']
        if 'refresh' in doc:
            out['refresh']=doc['refresh']
            if n>=166:
                out['cpir']['pixel_audit']=tv_pixels.verify(folder,doc['lcd'],out['cpir'])
            for ref,f in zip(out['live'],doc['lcd'],strict=True):
                ref.update({k:f[k] for k in ('scan_match','scene','center_different') if k in f})
    elif n>=155:
        d=readstart.verify(folder)
        out.update(vdf=d['requests'],prefix=d['summary'])
        if n==160:
            out['keys']=restore.key_path(folder)
    if n>=157:
        d=timing
        out['timing']=dict(mode=d['mode'],summary=d['summary'],blocked=d['blocked'],
            collisions=[v['field'] for v in d['scans'] if 'lead_ns' in v])
        if n>=162:
            out['timing'].update(ordering=d['ordering'],registers=d['registers'],scans=d['scans'])
    out['sources']={name:digest(folder/name) for name in FILES if (folder/name).is_file()}
    return out


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('--save',action='store_true')
    ap.add_argument('ids',nargs='+',type=int)
    for_run=ap.parse_args()
    if for_run.save:
        DEST.mkdir(parents=True,exist_ok=True)
    for n in for_run.ids:
        doc=summary(n)
        text=(json.dumps(doc,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
        # The old #161 extract omitted CPIR x=141 (fourth digit).
        # Preserve it as the superseded diagnostic rather than overwriting it.
        path=DEST/(doc['run']+('-r2' if n==161 else '')+'.json')
        if path.exists():
            if path.read_bytes()!=text:
                raise ValueError('receipt differs: '+path.name)
            state='verified'
        elif for_run.save:
            with path.open('xb') as stream:
                stream.write(text)
            state='saved'
        else:
            state='in memory'
        print(path.name,sha256(text).hexdigest(),state,flush=True)


if __name__=='__main__':
    main()

