"""Summarize only service health markers from a QEMU serial log. No payload parsing."""
import argparse
import json
import re
from pathlib import Path

def read_status(text):
    rows=text.splitlines()
    reg=[int(m[1]) for line in rows if (m:=re.search(r'VIRTUAL_CP_TRANSPORT_REGISTER rc=(-?\d+)\b',line))]
    left=next((i for i,l in enumerate(rows) if 'VIRTUAL_CP_TRANSPORT_REGISTER rc=0 ' in l),None)
    async_markers={int(m[1]) for line in rows
                   if 'VIRTUAL_CP_SKIPPED' in line and (m:=re.search(r'\bsequence=(\d+) released=1 CP_business_complete=0',line))}
    sync_markers={int(m[1]) for line in rows
                  if 'VIRTUAL_CP_SYNC_UNAVAILABLE' in line and (m:=re.search(r'\bcount=(\d+) caller_owns=1 CP_business_complete=0',line))}
    return {'registration_returns':reg,
            'module_listed':bool(re.search(r'^sony_virtual_cp_transport\s+\d+\s',text,re.M)),
            'release_error_markers':text.count('VIRTUAL_CP_RELEASE_FAILED'),
            'async_release_markers':len(async_markers),
            'async_highest_sequence_seen':max(async_markers,default=None),
            'sync_rejections_lower_bound':max(sync_markers,default=None),
            'missing_sender_all':text.count('No snd_msg registered'),
            'missing_sender_after_registration':None if left is None else sum('No snd_msg registered' in line for line in rows[left+1:]),
            'original_cp_executed_by_this_module':False,
            'business_replies_by_this_module':False}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log',type=Path)
    args=parser.parse_args()
    print(json.dumps(read_status(args.log.read_text(encoding='utf-8',errors='replace')),indent=2))
