"""Correlate a single first-destination notification with independent per-task observations."""
import hashlib,json,re,sys
from pathlib import Path

def scan(text):
    hits=[]
    classes=[]
    snapshots=[]
    uncertain=False
    for i,line in enumerate(text.split("\n"),1):
        line=line.rstrip("\r")
        if "R5_CP_CALLER" in line:
            m=re.search(r"R5_CP_CALLER dst=0x912503d0 seq=([1-9][0-9]*) tid=([1-9][0-9]*) comm=([ -~]{1,15})$",line)
            if not m:
                uncertain=True
            else:
                hits.append(dict(line=i,sequence=int(m[1]),tid=int(m[2]),name=m[3]))
        m=re.search(r"R5_CP_CLASS bin=\d+ src=(?:0|0x[0-9a-f]+) dst=0x912503d0 cmd=(?:0|0x[0-9a-f]+) bytes=\d+ seq=(\d+) hits=1$",line)
        if m: classes.append((int(m[1]),i))
        m=re.search(r"R5_TS_ROW tid=(\d+) g=([A-Za-z]+) name=([^ ]+) s=",line)
        if m and m[3]=="AppFw":
            snapshots.append(dict(line=i,tid=int(m[1]),group=m[2],name=m[3]))
    status="uncertain"
    if not uncertain and len(hits)==1 and classes and hits[0]["sequence"]==min(classes)[0]:
        hit=hits[0]
        ids={item["tid"] for item in snapshots if item["group"]=="app"}
        if ids=={hit["tid"]} and hit["name"]=="AppFw": status="AppFw_callback_context"
        elif len(ids)==1 and hit["tid"] not in ids and hit["name"]!="AppFw": status="other_callback_context"
    return dict(status=status,caller=hits,first_class_line=min(classes)[1] if classes else None,
                appfw_snapshots=snapshots,uncertain_marker_or_incomplete_line=uncertain,
                business_origin_proven=False,cp_reply_proven=False)

if __name__=="__main__":
    for file in sys.argv[1:]:
        data=Path(file).read_bytes()
        print(json.dumps(dict(file=file,sha256=hashlib.sha256(data).hexdigest(),
                             **scan(data.decode("utf-8","replace"))),indent=2))
