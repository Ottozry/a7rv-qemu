"""Join the 4.00 IDT trial, native exposure tasks and AP receipt.

Inputs are independently collected evidence for ONE run. The YDET report
is retained for comparison. YDET is not used to start an AE decision.
"""
import argparse
from collections import Counter
from pathlib import Path
import json
import joint_exposure as je
import tv_result

PEER=Path(__file__).resolve().parents[2]
PROOF=PEER/"proof/v9c"
MANUAL=PROOF/"manual"
INF=1<<63


def need(test,reason):
    if not test:
        raise ValueError(reason)


# Read the CP values at their original instructions. Address is part of
# the key because the common conversion loop writes three pairs.
SITES={
    ("859b94","1f0bb6a"):("edge_W","publish"),
    ("855416","1f0bb6a"):("edge_R","correction"),
    ("855446","1f0bc4a"):("edge_W","result"),
    ("854d64","1f0bc4a"):("edge_R","result_read"),
    ("30e454","1729f9e"):("edge_W","decision"),
    ("30f682","1729fd2"):("edge_W","component2"),
    ("30f686","1729fd0"):("edge_W","tv"),
    ("30f68a","1729fce"):("edge_W","component1"),
    ("30f68e","1729fcc"):("edge_W","component0"),
    ("31b1e8","1f0bc7a"):("edge_R","copied"),
    ("31ef82","1729fd0"):("edge_R","converted_input"),
    ("865360","1f0b6e8"):("edge_W","numerator"),
    ("865364","1f0b6ec"):("edge_W","denominator"),
}


def partitions(lines):
    current={}
    for ln in lines:
        if " 19d82e4 edge_" not in ln:
            continue
        v=ln.split()
        if len(v)<11:
            continue
        rw,name=SITES.get((v[4],v[5]),(None,None))
        if v[3]!=rw:
            continue
        t=int(v[7])
        raw=int(v[6],16)
        if name=="publish":
            current={"cpu":int(v[1]),"task":v[2],"values":{},"us":{}}
        if not current:
            continue
        if current["cpu"]!=int(v[1]):
            current=None
            continue
        if name in current["values"]:
            if name=="result_read" and raw==current["values"][name]:
                continue
            current=None
            continue
        current["values"][name]=raw
        current["us"][name]=t
        if name=="denominator":
            yield current
            current=None


def verify_partition(step,entries,slow,fast):
    rows=[e for e in entries if abs(e["us"]["publish"]-step["published_us"])<=250 and
          abs(e["us"].get("decision",-1000)-step["decision_us"])<=250]
    need(len(rows)==1,f'frame {step["frame"]}: no unique original CAM_AE invocation')
    e=rows[0]
    t=e["us"]
    vals=e["values"]
    missing={name for _,name in SITES.values()}-vals.keys()
    need(not missing,f'frame {step["frame"]}: missing CP sites {sorted(missing)}')
    need(list(t.values())==sorted(t.values()),"out-of-order task samples")
    need(t["publish"]<=t["correction"]<=t["result"]<=t["result_read"]
         <=t["decision"]<=t["tv"]<=t["converted_input"]<=t["denominator"],
         "out-of-order AE values")
    need(vals["publish"]==vals["correction"]==(step["correction"]&0xffff),
         "correction not read as published")
    need(vals["result"]==step["result"]==vals["result_read"]==vals["copied"],
         "AE result does not survive the observed reads")
    need(vals["tv"]==vals["converted_input"],"different shutter input")
    need(sum(vals[k] for k in ("tv","component0","component1","component2"))==step["result"],
         "four-component decomposition differs")
    lookup=tv_result.decode_time(vals["tv"],slow,fast)
    need(lookup and all(vals[k]==lookup[k] for k in ("numerator","denominator")),
         "original Tv conversion table differs")
    return dict(e,table=lookup,signed_correction=step["correction"])


def report_for(row,signals,publications):
    t=row["us"]["denominator"]
    pair=row["table"]
    vd=next((v for v in publications if v["t"]>=t),None)
    need(vd and vd["num"]==pair["numerator"] and vd["den"]==pair["denominator"],
         "no matching next VD publication")
    until=next((v["t"] for v in publications if v["t"]>vd["t"]),INF)
    msgs=[r for r in signals if r.get("sender_and_model") and r["event"]["key"]=="tv"
          and vd["t"]<=r["sender"]["t"]<until and r["event"].get("matches")
          and r["event"]["numerator"]==vd["num"] and r["event"]["denominator"]==vd["den"]]
    need(len(msgs)==1,"missing or ambiguous AP receipt before the next VD value")
    r=msgs[0]
    need(r["sender"]["t"]<=r["wire"]["t"]<=r["wire"]["read"]<=r["event"]["entered"]
         <=r["event"]["post"]<=r["event"]["done"],"impossible AP order")
    return dict(r,vd=vd)


def verify_sensors(step,rows):
    """Compare against the first eligible *subsequent* physical exposure.

    A readout may have been gated before the calculation. Keep those
    readouts visible and never attribute their settings to this update.
    """
    a=step["step"]
    delta=step["incident_delta"]
    need(delta!=0 and step["pan_equal"] and step["weight_response"],"uncontrolled step")
    need(a["gate"]==1 and a["tag_ok"] is True,"grid gate not proven")
    need(a["adc_us"]<a["dma_us"]<=a["pick_us"]<=a["published_us"]<=a["decision_us"],
         "out of order IDT decision")
    sample=[r for r in rows if r["adc"]==a["frame"]]
    need(len(sample)==1 and sample[0]["tx"]==a["tx"]
         and sample[0]["adc_t"]==a["adc_us"] and sample[0]["q16"]==a["q16"],
         "no unambiguous source")
    follow=[]
    for frame in step["following"]:
        linked=[r for r in rows if r["adc"]==frame["frame"]]
        need(len(linked)==1,"ADC link is not unique")
        q=linked[0]
        for key in ("q16","tx","pan","lines","agd","lux_q12"):
            need(q[key]==frame[key],"ADC differs: "+key)
        need(q["gate"]==frame["staged"] and q["gate_t"]==frame["gate_us"]
             and q["adc_t"]==frame["adc_us"],"different integration")
        need(q["pan"]==a["pan"] and q["lux_q12"]==a["lux_q12"],"changed scene")
        follow.append(q)
    fresh=next((i for i,q in enumerate(follow) if q["exp_t"]>a["decision_us"]),None)
    need(fresh is not None,"no post-decision exposure")
    new=follow[fresh]
    old=follow[fresh-1] if fresh else sample[0]
    need(new["tx"]==step["applied"]["tx"] and new["adc"]==step["applied"]["frame"],
         "first exposure and observed slope differ")
    need((new["q16"]-old["q16"])*delta<0 and (new["lines"]-old["lines"])*delta<0,
         "no change in expected direction")
    net=next((v for v in follow[fresh:] if (v["q16"]-a["q16"])*delta<0),None)
    return dict(source=sample[0],already_programmed=follow[:fresh],
                first_post_decision=new,next_gate_opposes_previous=True,
                first_response_past_initial=net,
                first_post_decision_offset=fresh+1,
                fixed_scene_adc_sequence=[v["adc"] for v in follow])

def check_identity(folder,joint,imager,tour):
    for obj in (joint,imager,tour):
        need(obj["run"]==folder.name,"reports have different run numbers")
    for name in ("result.json","exceptions.log","cp.tsv","actions.tsv"):
        need(joint["sha256"].get(name)==tour["inputs"][name],"IDT input differs at "+name)
    for name in ("result.json","exceptions.log","cp.tsv"):
        need(joint["sha256"].get(name)==imager["sha256"][name],"P2S source differs at "+name)
    for name in ("executable","observer","target","service_emulator","external_exposure"):
        need(joint["build"][name]==tour["build"][name],"build differs at "+name)
    need(joint["cp_input_sha256"]==tour["build"]["image"],"different CP binary")
    for name,sha in joint["sha256"].items():
        need(je.digest(folder/name)==sha,"retained file changed: "+name)
    for settings,key in ((joint["build"],"service_emulator"),
                         (joint["build"],"external_exposure"),
                         (joint["ap_boot"],"external_exposure"),
                         (joint["ap_boot"],"service_proxy"),
                         (joint["ap_boot"],"power_write"),
                         (joint["ap_boot"],"external_init")):
        need(settings[key] is False,"helper enabled or unknown: "+key)


def compose(n):
    dirs=list((PEER/"v9c"/"runs").glob(f"{n}-*"))
    need(len(dirs)==1,"missing or ambiguous run")
    folder=dirs[0]
    source=[MANUAL/f"{n}-joint.json",MANUAL/f"{n}-imager.json",PROOF/"irq"/f"tour-{n}.json"]
    if any(not p.exists() for p in source[:2]):
        joint,imager=je.analyze(folder)
    else:
        joint,imager=[json.loads(p.read_bytes()) for p in source[:2]]
    tour=json.loads(source[2].read_bytes())
    check_identity(folder,joint,imager,tour)
    _,slow,fast=tv_result.check_firmware()
    with (folder/"cp.tsv").open() as f:
        entries=list(partitions(f))
    with (folder/"cp.tsv").open() as f:
        tv=tv_result.observations(f,(slow,fast))
    conversions,vd=je.changes(tv)
    with (folder/"exceptions.log").open(errors="replace") as f:
        gates,adc,_=je.parse_optics(f)
    samples=[q for q in je.physical(imager["packets"],gates,adc) if "gap" not in q]
    signals=joint["cp_sender_and_ap"]
    auto=[]
    for i,step in enumerate(tour["lighting"]):
        a=step["step"]
        sample=verify_partition(a,entries,slow,fast)
        receipt=report_for(sample,signals,vd)
        y=next((x for x in joint["automatic"] if x["current"]["frame"]==a["frame"]),None)
        need(y and y["current"]["host_us"]==a["adc_us"],"different ADC timestamps")
        meter=y.get("meter",{})
        prior=[c for c in conversions if c["store"]<a["decision_us"]][-1]
        new=sample["table"]
        need((new["denominator"]*prior["num"]-prior["den"]*new["numerator"])*
             step["incident_delta"]>0,"unexpected direction")
        need(not y["first_competing_input"] or receipt["sender"]["t"]<y["first_competing_input"],
             "manual input preceded first AP report")
        result=dict(idt=dict(before=step["before"],step=a,incident_delta=step["incident_delta"]),
                    previous_tv=prior,cam_ae=sample,ap_receipt=receipt,
                    device=verify_sensors(step,samples),
                    ydet_late=dict(first_frame=meter.get("frame"),us=meter.get("t"),
                       after_tv_us=meter["t"]-sample["us"]["denominator"] if "t" in meter else None),
                    further_reports=[])
        auto.append(result)
        # A report may follow another irradiance step while still preceding
        # the next IDT decision. State its original publication interval.
        den=new["denominator"]
        next_us=tour["lighting"][i+1]["step"]["adc_us"] if i+1<len(tour["lighting"]) else INF
        for more in step["following"]:
            if not more.get("decision_us") or more["decision_us"]>=next_us:
                break
            later=verify_partition(more,entries,slow,fast)
            later_den=later["table"]["denominator"]
            if later_den==den:
                continue
            den=later_den
            ret=report_for(later,signals,vd)
            result["further_reports"].append(dict(idt=more,cam_ae=later,ap_receipt=ret,
                        sent_after_next_light_step=ret["sender"]["t"]>=next_us))
    need(auto,"no observed change in incident light")
    manual=[]
    for m in joint["manual"]:
        response=m.get("response",{})
        rec=next((s for s in signals if s["event"]["seq"]==response.get("ap_seq")
                  and s.get("sender_and_model")),None)
        row=dict(m,ap_receipt=rec)
        if rec and m.get("direction_matches_dial") and response.get("exposure_direction_matches"):
            settings=[response["prior_settings"],response["next_settings"]]
            need(all(v in samples for v in settings),"different manual transaction")
            matches=[c for c in tour["controls"] if c["event"]["data"] in ("]","[")
                     and c["event"]["us"]<=m["contact"]["start"]<(c["until_us"] or INF)]
            if len(matches)==1:
                frames=matches[0]["following"]
                row["readouts"]=[v for v in frames if any((v["tx"],v["frame"],v["q16"])==
                           (p["tx"],p["adc"],p["q16"]) for p in settings)]
        manual.append(row)
    upm=joint["timer"]
    registered=[v for v in upm["commits"] if v.get("registration_verified")]
    osd=joint["osd_2001_7001_2002"]
    return dict(run=folder.name,build=joint["build"],ap_boot=joint["ap_boot"],
      inputs=joint["sha256"],reports={p.name:je.digest(p) for p in source if p.is_file()},
      cp_image_sha256=joint["cp_input_sha256"],
      trace_sites={v[1]:dict(pc=k[0],address=k[1],kind=v[0]) for k,v in SITES.items()},
      automatic=auto,manual=manual,iso_av_commands=joint["iso_av_commands"],
      timer=dict(registered_seconds=Counter(q["seconds"] for q in registered),
                 requests_1800=[x for x in registered if x["seconds"]==1800],
                 last_accepted=registered[-1] if registered else None,
                 shutdown=joint["shutdown"]["events"]),
      osd=osd,sensor=joint["sensor"],
      limits=[
       "IDT and later YDET are independent. A late histogram cannot explain an earlier Tv.",
       "A CP result, its four programmed components and the native table match within one invocation.",
       "The earliest eligible program is after the decision. Earlier charges are kept visible.",
       "Device response is linked by wire transaction and gate, not by an invented end-to-end stamp.",
       "The q16 value, ADC acquisition and response lag are virtual, not real-camera calibration.",
       "ISO, optical aperture, video and full-system acceptance are separate checks."])
      

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=int)
    parser.add_argument("--write",action="store_true",help="save one JSON under proof/v9c/manual")
    args=parser.parse_args()
    report=compose(args.run)
    rendered=json.dumps(report,indent=2)+"\n"
    if args.write:
        path=MANUAL/f"{args.run}-idt-exposure.json"
        path.write_text(rendered,encoding="utf-8")
        print(path.name)
        for row in report["automatic"]:
            print("light",row["idt"]["step"]["frame"],
                  "Tv",row["cam_ae"]["table"]["denominator"],
                  "AP",row["ap_receipt"]["event"]["seq"],
                  "tx",row["device"]["first_post_decision"]["tx"],
                  "ADC",row["device"]["first_post_decision"]["adc"],
                  "YDET delay",row["ydet_late"]["after_tv_us"])
        print("M",[(m.get("response",{}).get("ap_seq"),len(m.get("readouts",[])))
                   for m in report["manual"]],"timer",dict(report["timer"]["registered_seconds"]),
                   "OSD",report["osd"]["all_read_and_returned"])
    else:
        print(rendered,end="")
