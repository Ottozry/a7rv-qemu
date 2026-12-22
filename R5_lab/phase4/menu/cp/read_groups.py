"""Check complete R5_CP_GROUPS and R5_CP_BIN serial records. No payload handling."""
import json, re, sys
from pathlib import Path

LABEL=r"([A-Za-z0-9_.+-]+)"
INTEGER=r"([0-9]{1,20})"
NAMES="accepted groups ungrouped bytes1504 channel1504 observed1504".split()
KEYS="bin src dst cmd bytes hits".split()
def pattern(marker, names):
    return re.compile("R5_CP_"+marker+" "+LABEL+"".join(f" {key}={INTEGER}" for key in names)+"$")
SAMPLE=pattern("GROUPS", NAMES)
BIN=pattern("BIN", KEYS)
END=pattern("TABLE_OK", NAMES[:3])
MATCH=(0x92b4086f, 0x2300, 1504)
SRC=0xa1e053

def values(match, names):
    return dict(zip(names,map(int,match.groups()[1:])))

def audit(s,bins):
    if len(bins)!=s["groups"]: return False
    if len({(r["src"],r["dst"],r["cmd"],r["bytes"]) for r in bins})!=len(bins): return False
    sums=[0,0,0,0]
    for i,r in enumerate(bins):
        if r["bin"]!=i or not r["hits"] or r["bytes"]>4096: return False
        if max(r[k] for k in ["src","dst","cmd"])>=2**32: return False
        if not r["dst"]&0x70000000: return False
        sums[0]+=r["hits"]
        if r["bytes"]==1504: sums[1]+=r["hits"]
        if (r["dst"],r["cmd"],r["bytes"])==MATCH:
            sums[2]+=r["hits"]
            if r["src"]==SRC: sums[3]+=r["hits"]
    diffs=[s[k]-v for k,v in zip(["accepted",*NAMES[3:]],sums)]
    return diffs[0]==s["ungrouped"] and diffs[0]>=diffs[1]>=diffs[2]>=diffs[3]>=0

def scan(text):
    samples, tables, rejected = [],[],[]
    current=None
    for line,row in enumerate(text.splitlines(),1):
        if 'R5_CP_GROUPS ' in row:
            current=None
            m=SAMPLE.search(row)
            if not m:
                rejected.append([line,"fragmented sample"])
                continue
            s=dict(line=line,label=m[1],**values(m,NAMES))
            if (not 0<=s["observed1504"]<=s["channel1504"]<=s["bytes1504"]<=s["accepted"]<2**64 or
                s["groups"]>32 or s["groups"]+s["ungrouped"]>s["accepted"] or
                (s["ungrouped"] and s["groups"]!=32) or bool(s["groups"])!=bool(s["accepted"]) or
                (samples and any(s[k]<samples[-1][k] for k in NAMES))):
                rejected.append([line,"implausible or regressed counters"])
                continue
            samples.append(s)
            current=dict(sample=s, bins=[])
        elif 'R5_CP_BIN ' in row:
            m=BIN.search(row)
            if not m or not current or m[1]!=current["sample"]["label"] or len(current["bins"])>=32:
                rejected.append([line,"fragmented or unmatched bin"])
                current=None
                continue
            current["bins"].append(values(m,KEYS))
        elif 'R5_CP_TABLE_OK ' in row:
            m=END.search(row)
            if not m or not current or m[1]!=current["sample"]["label"] or any(
                current["sample"][k]!=v for k,v in values(m,NAMES[:3]).items()) or not audit(current["sample"], current["bins"]):
                rejected.append([line,"inconsistent or incomplete table"])
            else:
                for b in current["bins"]:
                    for k in ("src","dst","cmd"): b[k]=hex(b[k])
                tables.append(current)
            current=None
    if current and current["bins"]: rejected.append([current["sample"]["line"],"no table footer"])
    return dict(samples=samples,verified_tables=tables,discarded=rejected,
                unstable=text.count('R5_CP_GROUPS_MOVING '), unavailable=text.count('R5_CP_GROUPS_UNAVAILABLE '))

if __name__=='__main__':
    for name in sys.argv[1:]:
        print(json.dumps(dict(file=name,**scan(Path(name).read_text(encoding='utf-8',errors='replace'))),indent=2))
