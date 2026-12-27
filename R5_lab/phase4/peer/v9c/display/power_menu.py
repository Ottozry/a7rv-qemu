"""Read-only checks for the one 4.00 Power Save Start Time menu detour.

These are image and event observations. They verify the selection and
confirmation, never an internal timer value or persistence across reboot.
"""
from hashlib import sha256
import struct
import re
import numpy as np
from audit import lines, packet, PEER

ROUTE = ["scr0132_0001 -> rep_menu", "rep_menu -> scr7001_1003",
         "scr7001_1003 -> scr7001_1002", "scr7001_1002 -> scr7001_1003",
         "scr7001_1003 -> scr7001_1005", "scr7001_1005 -> dlg_uud018",
         "dlg_uud018 -> rep_menu", "rep_menu -> scr7001_1003",
         "scr7001_1003 -> rep_shooting", "rep_shooting -> scr0132_0001"]
BUTTONS = 'ml'+'u'*6+'rde'+'u'*3+'euem'
# Left category icons and exact orange focus extent on completed RGBA4444
# transfers. Entry 0 is the live view and is verified separately on LCD.
TABS = {"4910d60b1968":"main", "8b37028480b5":"my", "2b3b188552f6":"setup",
        "9e685f9418e1":"list", "3d2c42706365":"confirm"}
STEPS = [
    None, ("main",44,117), ("main",47,97), ("my",47,97),
    ("setup",312,362), ("setup",259,309), ("setup",206,256),
    ("setup",153,203), ("setup",100,150), ("setup",44,94), ("setup",97,147),
    ("list",296,342), ("list",246,292), ("list",196,242), ("list",146,192),
    ("confirm",341,394), ("confirm",275,328), ("setup",97,147)]
INPUT = {"l":"15", "u":"3", "d":"30", "r":"1af", "e":"1ac", "m":"1ab"}
UI_KEY = {"l":0x04, "u":0x02, "d":0x06, "r":0x16, "e":0x14, "m":0x13}
PAGE_53 = "3e326fa0f9c55d2e"  # English 53/57 from the #166 menu capture.


def reference():
    """Check the localized 4.00 timer entries and the original warning path."""
    fw=next(PEER.parents[2].glob("*_A7R5_4.00/fs/nflasha15"))
    image=(fw/"lib/appFw.so").read_bytes()
    labels=(fw/"share/app/string_english.uxc").read_bytes()
    fingerprints=[sha256(x).hexdigest() for x in (image,labels)]
    if fingerprints!=[
            "41bd8f4cda1f44c7038912837737e1ce6a650065f2108061ada30e5c7f9ce7c7",
            "3e805056864865a816080d371a493ee6c2c4ca44999332d7dcfdca85037c5705"]:
        raise ValueError("unexpected 4.00 menu build")
    # 128-byte entries. Name, destination and model value are independent.
    rows=[struct.unpack_from("<32I",image,0x3f86480+128*i) for i in range(7)]
    if [r[0] for r in rows]!=list(range(0xd03,0xd0a)) or [r[13] for r in rows]!=list(range(7)):
        raise ValueError("timer indices")
    if [r[6] for r in rows]!=[0x442,0x442]+[0x4cf]*5:
        raise ValueError("warning destination")
    visible=[]
    for i,offset in [(4,0x15dc),(2,0x15e8),(1,0x15f4)]:
        key=struct.unpack_from("<I",labels,offset)[0]
        if (key&0xffffff)!=(rows[i][2]&0xffffff):
            raise ValueError("timer label")
        text=labels[offset+4:labels.index(0,offset+4)].decode("ascii")
        visible.append(dict(index=i,label=text,entry=hex(rows[i][0]),
                            offset=hex(0x3f86480+128*i),next_screen=hex(rows[i][6])))
    if [x["label"] for x in visible]!=["1 Min","5 Min","30 Min"]:
        raise ValueError("English timer options")
    if (struct.unpack_from("<Q",image,0x5845f40)[0]!=0x3f86480 or
            struct.unpack_from("<Q",image,0x5845f70)[0]!=0x1c9d60c):
        raise ValueError("different menu callback")
    # The direct apply callback skips d03/d04. The dialog submits the
    # current value only after confirmation (6), then reopens rep_menu.
    for pc,op in [(0x1c9d60c,"01781c12210c34513f04007129020054"),
                  (0x1b20400,"7c43ff971f140071400100541f18007121020054"),
                  (0x1b20420,"e103152ac4eb2e94")]:
        if image[pc:pc+len(op)//2].hex()!=op:
            raise ValueError("different confirmation path")
    return dict(app_sha256=fingerprints[0],labels_sha256=fingerprints[1],
                options=visible,dialog="dlg_uud018",confirm_call="1b20424")


def inspect(raw):
    v=np.frombuffer(raw,"<u2").reshape(480,640)
    tab=sha256(v[42:425,:48].tobytes()).hexdigest()[:12]
    y=np.flatnonzero((v==0xa30f).sum(axis=1)>40)
    out=dict(tab=tab,category=TABS.get(tab),focus=[int(y[0]),int(y[-1])] if y.size else [],
             marker=sha256(((v[2:36,560:640]>>12)>=6).tobytes()).hexdigest()[:16])
    if out["category"]=="list":
        dots=v[118:369:50,102]
        out["preselected_radio"]=[i+1 for i,x in enumerate(dots) if x==0xb30f]
    if out["category"]=="setup" and out["focus"]==[97,147]:
        out["text_value"]=sha256(v[98:147,455:634].tobytes()).hexdigest()
    return out


def audit(folder, actions, screens):
    """Bind each actual control to its immediately preceding AP layer."""
    result={"buttons":"".join(x[2] for x in actions),"pages":screens,"observations":[],"checked":False}
    if result["buttons"]!=BUTTONS or screens!=ROUTE:
        return result
    traces=[s.split() for s in lines(folder/"osal.tsv") if " input " in s or " ui key " in s]
    frames=[s.split() for s in lines(folder/"actions.tsv") if "\tframe\t" in s]
    for i,(act,expected) in enumerate(zip(actions,STEPS,strict=True)):
        start=int(act[0])
        stop=int(actions[i+1][0]) if i+1<len(actions) else 1<<63
        row=dict(us=start,channel=act[1],button=act[2])
        result["observations"].append(row)
        v=next((v for v in traces if v[2:7]==["input",INPUT[act[2]],"0","1","0"]
                and start<=int(v[0])<stop),None)
        if v:
            row["input_us"]=int(v[0])
            k=next((k for k in traces if k[2:4]==["ui","key"] and k[5:7]==["1","0"]
                    and row["input_us"]<=int(k[0])<stop),None)
            if k and k[4]==f"{UI_KEY[act[2]]:08x}":
                row.update(key_us=int(k[0]),code=k[4])
        if expected is None:
            continue
        prev=next((v for v in reversed(frames) if int(v[0])<=start),None)
        if not prev or len(prev)!=4 or not re.fullmatch(r"layer-\d{3}\.bin",prev[2]) or prev[3]!=act[3]:
            continue
        raw=packet((folder/prev[2]).read_bytes())[1]
        digest=sha256(raw).hexdigest()
        if digest!=prev[3]:
            raise ValueError("mismatched AP payload")
        row.update(layer=prev[2],layer_us=int(prev[0]),sha256=digest,**inspect(raw))
        row["matched"]=((row["category"],*row["focus"])==expected and
                        (row["category"]!="list" or row["preselected_radio"]==[5]))
    obs=result["observations"]
    result["changed_value"]=bool(obs[10].get("text_value") and obs[17].get("text_value") and
                                  obs[10]["text_value"]!=obs[17]["text_value"])
    result["page_53"]=all(obs[i].get("marker")==PAGE_53 for i in (8,9,10,17))
    result["reference"]=reference()
    result["checked"]=bool(result["page_53"] and result["changed_value"] and
                           all(x.get("matched") for x in obs[1:]) and
                           all(x.get("key_us") for x in obs) and all(
                           a["key_us"]<=b["layer_us"] for a,b in zip(obs,obs[1:])))
    return result


def panel_matches(folder, proof, lcd):
    """Direct optical-plane comparison against retained RGB, not AP-only UI."""
    obs=proof["observations"]
    if len(obs)!=len(STEPS):
        return
    pixels={}
    for f in lcd:
        if (f["open"] or not f.get("mode") or "file" not in f or "i5" not in f or
                not f.get("live")):
            continue
        buf=(folder/f["file"]).read_bytes()
        if sha256(buf).hexdigest()!=f["sha256"]:
            raise ValueError("changed LCD receipt")
        pixels[f["n"]]=(f,np.frombuffer(buf,np.uint8).reshape(682,1024,3))
    x=((2*np.arange(1024)+1)*640//2048)[None,:]
    y=((2*np.arange(682)+1)*480//1364)[:,None]
    for i,step in enumerate(obs[1:],1):
        if not step.get("matched") or not obs[i-1].get("key_us"):
            continue
        raw=packet((folder/step["layer"]).read_bytes())[1]
        if sha256(raw).hexdigest()!=step["sha256"]:
            raise ValueError("changed AP transfer")
        words=np.frombuffer(raw,"<u2").reshape(480,640)[y,x]
        # Do not infer hidden or partially transparent pixels.
        opaque=(words&15)==15
        step["opaque_samples"]=int(opaque.sum())
        step["lcd"]=[]
        if not step["opaque_samples"]:
            continue
        low=obs[i-1]["key_us"]
        high=obs[i+1].get("key_us",1<<63) if i+1<len(obs) else 1<<63
        for n,(f,rgb) in pixels.items():
            if not low<=f["us"]<high:
                continue
            diff=sum(int(np.count_nonzero(opaque&((((words>>shift)&15)*17)!=rgb[:,:,c])))
                     for c,shift in enumerate((12,8,4)))
            if not diff:
                step["lcd"].append(n)
    # Completion of the complete AP route is still required. The screen
    # tags identify what arrived at the physical display, not the timer.
    proof["lcd_steps"]=[i for i,s in enumerate(obs) if s.get("lcd")]
    stages=(10,11,14,15,16,17)
    last=0
    trace=[]
    for step in stages:
        n=next((q for q in obs[step].get("lcd",[]) if q>last),None)
        if n is None:
            break
        trace.append(n)
        last=n
    proof["lcd_timer_samples"]=trace
    proof["lcd_timer_complete"]=bool(proof["checked"] and len(trace)==len(stages))

