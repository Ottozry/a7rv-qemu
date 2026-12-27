"""Independent manual, automatic and UPM evidence from ONE completed run.

All times are host monotonic microseconds. A matched change in a later
frame is temporal evidence, never a claim that firmware carried a frame ID.
The receive and release of 80830450 are not evidence of a model update.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from collections import Counter, defaultdict

import bb_wait
import cp_drive
import delivery
import imager_path
import meter_chain
import off_reason
import osd_wait
import timer_path
import trace_manual
import tv_result

INF=1<<63


def subset(obj,*names):
    return {k:obj[k] for k in names if k in obj}


def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for part in iter(lambda:f.read(1024*1024),b""):
            h.update(part)
    return h.hexdigest()


def parse_optics(lines):
    gates,adc,measure=[],[],[]
    for ln in lines:
        if "YDET measured" in ln:
            measure.append(meter_chain.parse_y(ln))
        if "R5CP9 GATE frame=" in ln or "R5CP9 ADC frame=" in ln:
            d={k:int(v,16 if k=="conv" else 10)
               for k,v in re.findall(r"(\w+)=([0-9a-f]+)",ln)}
            (gates if "GATE frame=" in ln else adc).append(d)
    return gates,adc,measure


def physical(packets,gates,adc):
    """Require a unique completed CP transaction and subsequent staged read."""
    wire=defaultdict(list)
    uses=defaultdict(list)
    for p in packets:
        wire[p["tx"]].append(p)
    for a in adc:
        if a["valid"]:
            uses[a["tx"],a["staged"]].append(a)
    result=[]
    for g in gates:
        tx=g["tx"]
        frame=g["frame"]
        row=dict(tx=tx,gate=frame,gate_t=g["host_us"],
                 **subset(g,"shr","svr","spl","agd","lines","ns","q16"))
        result.append(row)
        if not g["ok"] or len(wire[tx])!=1:
            row["gap"]="no_unique_active_wire"
            continue
        p=wire[tx][0]
        r,e,a=p["main"],p["exp"],p["gain"]
        row.update(wire_t=p["t"],exp_t=e.get("t"),gain_t=a.get("t"),agc=a.get("agc"))
        if not (p["t"]<=g["host_us"] and p["svr_predicts_slot"]
                and all(r.get(k)==g[k] for k in ("shr","svr","spl"))
                and r.get("agd0")==r.get("agd1")==g["agd"]
                and e.get("wire_matches") and e.get("shadow_matches")
                and e.get("packer_matches") and a.get("wire_matches")
                and a.get("shadow_matches") and e.get("c6")==g["V"]//2
                and 0<=g["spl"]<=g["svr"]<=15 and g["agd"]<4095
                and not (g["conv"]&1) and (g["H"],g["V"])==(525,2288)):
            row["gap"]="no_consistent_driver_to_gate"
            continue
        lines=e["c6"]*(1+g["svr"]-g["spl"])-g["shr"]
        ns=(lines*2000*g["H"]+18)//36
        divisor=8000000*(4095-g["agd"])
        q16=(ns*4095*65536+divisor//2)//divisor
        if (lines,ns,q16)!=(g["lines"],g["ns"],g["q16"]):
            row["gap"]="gate_arithmetic"
            continue
        if len(uses[tx,frame])!=1:
            row["gap"]="no_unique_active_adc"
            continue
        sample=uses[tx,frame][0]
        if not (sample["frame"]>frame and sample["host_us"]>g["host_us"]
                and all(g[k]==sample[k] for k in ("lines","ns","q16","agd"))):
            row["gap"]="adc_sample_differs"
            continue
        row.update(adc=sample["frame"],adc_t=sample["host_us"],
                   lux_q12=sample["lux_q12"],pan=sample["pan"])
    return result


def reports(d,raw):
    result=[]
    for out in d["events"]:
        seq=out["seq"]
        key=out["key"]
        receivers=[r for r in d["notifications"] if r["seq"]==seq and r["key"]==key
                   and r["queue"]=="80020002"]
        senders=[s for s in d["sender"] if s.get("seq")==seq and s["key"]==key]
        bus=[r for r in raw if r["source"]=="cp_feedback" and r["seq"]==seq
             and r["key"]==key]
        row=dict(event=out)
        result.append(row)
        if len(bus)!=1 or len(receivers)!=1:
            row["gap"]="ambiguous_transport"
            continue
        n=receivers[0]
        row["wire"]=subset(bus[0],"t","seq","op","packet","read","ret","rc")
        if len(senders)==1:
            row["sender"]=senders[0]
        if not (bus[0]["read"] and bus[0]["ret"] and bus[0]["rc"]==0 and
                n.get("consume")==out["entered"] and n.get("free") and "done" in out
                and "gap" not in out and out.get("matches") is not False):
            row["gap"]=out.get("gap","no_model_update")
            continue
        row["ap_completed"]=True
        if not (len(senders)==1 and senders[0].get("matches")):
            row["gap"]="sender_not_observed"
            continue
        row["sender_and_model"]=True
    return result


def changes(tv):
    last={}
    conversions=[]
    for row in tv["changed_conversions"]:
        if not row.get("denominator_matches"):
            continue
        task=row["task"]
        pair=(row["lookup"]["numerator"],row["denominator"])
        if last.get(task)==pair:
            continue
        last[task]=pair
        conversions.append(dict(t=row["t"],store=row["store"],task=task,
                          raw=row["raw"],num=pair[0],den=pair[1]))
    vd=[dict(t=r["t"],task=r["task"],num=r["numerator"],den=r["value"])
        for r in tv["changed"] if r["stage"]=="vd_result"]
    return conversions,vd


def response(t,end,conversions,vd,ap,samples):
    """Only credit a transition before a competing input or command."""
    before=[r for r in conversions if r["store"]<t]
    after=[r for r in conversions if t<=r["t"]<end]
    item=dict(start=t,stop=end if end<INF else None)
    if before:
        item["before"]=before[-1]
    if not after:
        item["gap"]="no_new_tv"
        return item
    current=after[0]
    item["converted"]=current
    bound=after[1]["t"] if len(after)>1 else end
    same=lambda n,d: n==current["num"] and d==current["den"]
    publication=next((r for r in vd if current["store"]<=r["t"]<bound
                      and same(r["num"],r["den"])),None)
    if publication:
        item["vd"]=publication
        notices=[r for r in ap if r["event"]["key"]=="tv"
                 and publication["t"]<=r["event"]["entered"]<end
                 and same(r["event"].get("numerator"),r["event"].get("denominator"))
                 and r.get("ap_completed")]
        matched=next((r for r in notices if r.get("sender_and_model")
                      and publication["t"]<=r["sender"]["t"]<end
                      and not any(publication["t"]<v["t"]<r["sender"]["t"]
                                  and not same(v["num"],v["den"]) for v in vd)),None)
        if matched:
            item["ap_seq"]=matched["event"]["seq"]
            item["ap_done"]=matched["event"]["done"]
        elif notices:
            item["candidate_ap_seq"]=[r["event"]["seq"] for r in notices]
    old=[a for a in samples if "gap" not in a and a["exp_t"]<current["store"]]
    new=[a for a in samples if "gap" not in a and current["store"]<=a["exp_t"]<bound]
    if old:
        item["prior_settings"]=old[-1]
    if new:
        item["next_settings"]=new[0]
    if old and new:
        a,b=old[-1],new[0]
        item["same_light"]=a["lux_q12"]==b["lux_q12"]
        if before:
            x=before[-1]
            direction=x["num"]*current["den"]-current["num"]*x["den"]
            item["exposure_direction_matches"]=(
                (a["ns"]-b["ns"])*direction>0 and (a["q16"]-b["q16"])*direction>0)
    if len(after)>1:
        item["further_changes"]=after[1:6]
    return item

def manual(raw,drv,rx):
    events=raw["events"]
    results=[]
    edges=raw["fg_to_handler"]
    for i,edge in enumerate(edges):
        row=dict(contact=edge)
        results.append(row)
        if "missing" in edge:
            row["gap"]=edge["missing"]
            continue
        stop=edges[i+1]["start"] if i+1<len(edges) else INF
        fields=[e for e in events if e["source"]=="dial_fields" and e["name"]=="tv_m"
                and edge["dial_args"]<=e["t"]<=edge["ap_handler"]]
        if len(fields)!=1:
            row["gap"]="no_unique_dial_context"
            continue
        f=fields[0]["fields"]
        row["fields"]=f
        if f.get("selector")!="4" or f.get("tv_block")!="0":
            row["gap"]="not_active_M"
            continue
        cursor=edge["ap_handler"]
        stages={}
        row["stages"]=stages
        for name in ("tv_model","tv_sequence","tv_execute","tv_pack"):
            e=next((e for e in events if e["source"]=="ap_stage" and e["name"]==name
                    and cursor<=e["t"]<stop),None)
            if not e or e.get("arg",edge["steps"])!=edge["steps"]:
                row["gap"]="no_matching_"+name
                break
            stages[name]=subset(e,"t","arg")
            cursor=e["t"]
        if "gap" in row:
            continue
        cmd=next((q for q in drv if q["key"]=="tv" and cursor<=q["t"]<stop),None)
        if not cmd or cmd["arg"]!=edge["steps"]:
            row["gap"]="no_matching_401c"
            continue
        row["command"]=cmd
        if cmd.get("gap") or not cmd.get("accepted_arg_matches"):
            row["gap"]=cmd.get("gap","no_observed_accumulator_delta")
            continue
        delta=next((q for q in cmd.get("nearby_cam_ae_stores",[]) if q["stage"]=="delta"
                    and q["value"]==cmd["arg"]),None)
        if not delta:
            row["gap"]="no_matching_cam_ae_input"
            continue
        row["response"]=response(delta["t"],stop,*rx)
        q=row["response"]
        if "before" in q and "converted" in q:
            row["raw_tv_change"]=q["converted"]["raw"]-q["before"]["raw"]
            row["direction_matches_dial"]=row["raw_tv_change"]*edge["steps"]>0
    return results


def automatic(adc,meter,raw,drv,rx):
    valid=[a for a in adc if a["valid"]]
    boundaries=[(prev,a) for prev,a in zip(valid,valid[1:]) if a["lux_q12"]!=prev["lux_q12"]]
    commands=sorted([q["t"] for q in drv if q["arg"]]+[e["t"] for e in raw["events"]
                    if (e["source"]=="ap_input" and e["key"]=="selector")
                    or e["source"] in ("ap_batch_prefix","contact")])
    result=[]
    for i,(prev,a) in enumerate(boundaries):
        t=a["host_us"]
        stop=boundaries[i+1][1]["host_us"] if i+1<len(boundaries) else INF
        end=min(stop,next((j for j in commands if j>=t),INF))
        e=dict(previous=subset(prev,"frame","host_us","lux_q12","q16","pan"),
               current=subset(a,"frame","host_us","lux_q12","q16","pan"),
               first_competing_input=end if end<stop else None)
        result.append(e)
        frames=[v for v in valid if t<=v["host_us"]<end]
        e["pan_fixed"]=bool(frames and all(v["pan"]==prev["pan"] for v in frames))
        available={v["frame"]:v["host_us"] for v in frames}
        candidates=[v for v in meter if v["frame"] in available
                    and available[v["frame"]]<=v["t"]<end]
        earlier=[v for v in meter if v["t"]<t]
        if earlier:
            e["prior_histogram"]=subset(earlier[-1],"frame","t","count","moment","hash")
        if not candidates:
            e["gap"]="no_light_interval_histogram"
            continue
        m=candidates[0]
        e["meter"]=m
        if earlier and m["count"]==earlier[-1]["count"]:
            e["histogram_direction"]=(m["moment"]-earlier[-1]["moment"])*(a["lux_q12"]-prev["lux_q12"])>0
        begin=next((m[k]["end"] for k in ("cam_ae_845a4a","cam_ae_86955e","driver")
                    if k in m),m["t"])
        e["response"]=q=response(begin,end,*rx)
        if m.get("gap"):
            e["gap"]=m["gap"]
        if "before" in q and "converted" in q:
            prior=q["before"]
            now=q["converted"]
            e["opposite_to_light"]=(prior["num"]*now["den"]-now["num"]*prior["den"])*(a["lux_q12"]-prev["lux_q12"])>0
        e["matching_ap_reports"]=[r["event"]["seq"] for r in rx[2] if
                  r["event"]["key"]=="tv" and r.get("sender_and_model")
                  and begin<=r["sender"]["t"]<end and r["event"]["done"]<end]
    return result


def osd_summary(o):
    pairs=o["exchanges"]
    complete=[e for e in pairs if all(e.get(k,{}).get("read") and e[k].get("ret")
                and e[k].get("rc")==0 for k in ("request","reply","end"))
              and e["request"]["read"]<=e["reply"]["t"]
              and e["reply"]["read"]<=e["end"]["t"]]
    out=subset(o,"requests","replies","ends","request_to_reply_p95_us",
               "max_request_to_reply_us","first_open_seq","first_missing",
               "common_trace_horizon","common_descriptor_horizon")
    out.update(all_read_and_returned=len(complete),unmatched=len(o["unmatched"]))
    if complete:
        out.update(first=complete[0],last=complete[-1],
                   span_us=complete[-1]["end"]["ret"]-complete[0]["request"]["t"])
        out["max_gap_us"]=max((b["request"]["t"]-a["request"]["t"]
                                for a,b in zip(complete,complete[1:])),default=None)
    if pairs and "missing" in pairs[-1]:
        out["open_tail"]=pairs[-1]
    return out


def analyze(folder):
    folder=Path(folder)
    info=json.loads((folder/"result.json").read_bytes())
    fs=next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00/fs"))
    cp=digest(fs/"nflasha8/cpapp-b.bin")
    if (cp!="3269bf62426339791fcfbe8529698cd4accbe6c3d2ea61cd7c368a90ab7ee7c8"
        or cp!=info["inputs"]["0x108000"]["digest"]):
        raise ValueError("unverified CP image or log belongs to another build")
    raw=trace_manual.traced(folder)
    rcp,sources=cp_drive.read_cp(folder/"cp.tsv")
    drv,_=cp_drive.correlate(raw["events"],rcp)
    d=delivery.inspect(folder)
    imager=imager_path.inspect(folder)
    timer=timer_path.inspect(folder)
    off=off_reason.inspect(folder)
    osd=osd_wait.inspect(folder)
    bb=bb_wait.inspect(folder)
    for data in (raw,d,imager,timer,off,osd,bb):
        if data["run"]!=folder.name or data.get("observer",info["observer"])!=info["observer"]:
            raise ValueError("mixed run metadata")
    _,slow,fast=tv_result.check_firmware()
    with (folder/"cp.tsv").open() as f:
        tv=tv_result.observations(f,(slow,fast))
    conversions,vd=changes(tv)
    with (folder/"exceptions.log").open(errors="replace") as f:
        gates,adc,measures=parse_optics(f)
    with (folder/"cp.tsv").open() as f:
        meter=meter_chain.associate(meter_chain.reads(f),measures)
    staged=physical(imager["packets"],gates,adc)
    ap=reports(d,raw["events"])
    rx=conversions,vd,ap,staged
    m=manual(raw,drv,rx)
    auto=automatic(adc,meter,raw,drv,rx)
    hashes=dict(imager["sha256"])
    for f in ("osal.tsv","ap-bus.tsv","cp-bus.tsv","actions.tsv","ap.log"):
        hashes[f]=digest(folder/f)
    key=[e for e in raw["events"] if e["source"]=="contact" or
         (e["source"] in ("ap_input","cp_mode_write") and e["key"] in
          ("selector","scene","right","front","control","menu","manual_exposure_mode"))]
    ap_switches=subset(info.get("ap_boot",{}),"service_proxy","external_exposure",
                       "optical_input","executable","lens_injection","external_init",
                       "power_write","start_us","end_us","exit","physical_m_test")
    if "start_us" in ap_switches and "end_us" in ap_switches:
        ap_switches["observed_us"]=ap_switches["end_us"]-ap_switches["start_us"]
    return dict(run=folder.name,
        build=subset(info,"observer","board","executable","campaign","external_exposure",
                     "service_emulator","elapsed","requested_seconds","target","exit","isolation"),
        ap_boot=ap_switches,sha256=hashes,cp_input_sha256=cp,
        local_appfw_sha256=digest(fs/"nflasha15/lib/appFw.so"),
        osd_2001_7001_2002=osd_summary(osd),bb_0141200d=bb["transactions"],
        timer=timer,shutdown=subset(off,"events","physical_power","shutdown_pages"),
        controls=key,manual=m,automatic=auto,iso_av_commands=[v for v in drv if
            v["key"] in ("av","iso") and v["arg"]],
        cam_ae=subset(tv,"counts"),cp_sender_and_ap=ap,
        report_counts=dict(d["counts"]),unmatched=d["unmatched"],
        meter_counts=Counter(q.get("gap","positive_vector_to_845a4a") for q in meter),
        exact_histogram_reads=sum("read_end" in q for q in meter),
        normalized_32bin_cam_ae_copies=sum("cam_ae_86955e" in q for q in meter),
        all_meter_samples=len(meter),
        sensor=dict(counts=imager["counts"],active_setup=imager["active_setup"],
                   pending=imager["unresolved"],total_gates=len(staged),
                   adc_by_status=Counter(q.get("gap","verified") for q in staged),
                   unique_responses=len({q["q16"] for q in staged if "gap" not in q})),
        limits=[
          "Only this run. Elapsed and exchange span do not prove four-core continuity.",
          "Source log timestamps are host monotonic microseconds. Sensor ns and q16 are virtual.",
          "Correlated subsequent settings do not imply a transported frame identifier.",
          "Meter vector checks require each nonzero bin and record candidate input shifts.",
          "Sampled-out trace values, menu visuals, lens control, physical calibration and ISO UI need separate evidence.",
          "No full-version pass is inferred by this tool."
        ]),imager


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    out,_=analyze(parser.parse_args().folder)
    print(json.dumps(out,indent=2))
