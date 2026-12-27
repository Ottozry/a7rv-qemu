/* SPDX-License-Identifier: GPL-2.0-only
 * CP4 CamCore live-view (CLV) stream. 25c568 iterates the three levels
 * on SPI 52, 751368 reads and clears each status, 74e560 dispatches
 * registered 84x00000 (IntPigStart) / 88x00000 (IntPigEnd) listeners.
 * Model the observed six-port topology only. No RTOS or AP interaction.
 * 8-bit horizontal crop and thinning are a test signal, not calibrated
 * image processing. The byte stream feeds only the addressed SRAM port.
 */
#include "tdl-live.inc"
#include "irq/ydet.h"
typedef struct {
    RasterB *sensor;
    QEMUTimer *step;
    qemu_irq irq;
    unsigned next,frame,started,done,lost,refused;
    unsigned width,crop,height,cols,rows,stride,ticks;
    unsigned arm[3];
    uint32_t addr,hash,source,src_stride,source_hash,raw_hash;
    unsigned fifo_width,fifo_rows;
    TdlActiveC active;
    YdetC measurement;
    unsigned hist_ok,hist_bad;
    uint8_t line[8192],mid[8192],out[2048],prior[2048];
} PigB;
static void pig_irq_b(void *opaque)
{
    PigB *s=opaque;
    uint32_t status=0;
    for(unsigned i=0;i<3;i++){
        uint32_t *r=pig_ctrl_b[i]->slots;
        status|=r[0x68/4]&r[0x70/4];
    }
    qemu_set_irq(s->irq,!!(status&0x0c000000));
}
static bool pig_active_b(PigB *s)
{
    uint32_t *w=s->sensor->iif->slots,*p=pig_ctrl_b[2]->slots;
    return (w[0x1010/4]&0x10000) && (w[0x1a00/4]&w[0x1e00/4]&1) &&
           (p[0x800/4]&1) && (p[0x810/4]&0x10001) && !(p[0x808/4]&1) &&
           active_link_b(s->sensor->link);
}
static bool pig_geometry_b(PigB *s)
{
    uint32_t *a=pig_ports_b[0]->aif.channel[4],*b=pig_ports_b[0]->aif.channel[5];
    uint32_t *c=pig_ports_b[1]->aif.channel[0],*d=pig_ports_b[1]->aif.channel[4];
    uint32_t *e=pig_ports_b[2]->aif.channel[0],*o=pig_ports_b[2]->aif.channel[5];
    uint32_t *port[]={a,b,c,d,e,o};
    const unsigned path[]={0x50803,0x11803,0x1803,0x21803,0x1803,3};
    for(unsigned k=0;k<6;k++){
        uint32_t *x=port[k];
        if(x[0]!=path[k] || x[13] || x[15] || x[17] || (k<5 && (x[6] || x[8] || x[10] ||
           x[11]!=a[11] || x[9]!=(k<3?a[9]:d[9]))))return false;
    }
    /* b2aa8a short descriptor, cad120 / cad140 AXI -> CPU windows. */
    if(a[11]<2 || o[6]!=0x3fe || o[8]>0xffffff || o[10]>0xffff || a[11]>=4096 ||
       o[11]>=2048 || a[9]>sizeof s->line || !d[9] || d[9]>a[9] ||
       !o[9] || o[9]>sizeof s->out || o[9]>d[9] || o[11]>a[11])return false;
    unsigned win=o[8]&0x800000;
    uint64_t end=o[8]+(uint64_t)(o[9]+o[10])*o[11]+o[9];
    if(end>win+0x500000)return false;
    uint32_t extent=pig_ctrl_b[2]->slots[0xa34/4];
    if((extent>>16)+1!=o[9] || (extent&65535)!=o[11])return false;
    s->addr=0xfe000000+o[8];s->cols=o[9];s->rows=o[11]+1;
    s->stride=o[9]+o[10];s->height=a[11]+1;s->width=a[9];s->crop=d[9];
    /* On the next CLV cycle the guest can arm a second addressed
     * descriptor at +2300 AND start the second PFR unit (74b6fe).
     * Read actual SRAM. Never derive the reference from a frame id. */
    uint32_t *ref=pig_ports_b[2]->aif.channel[2];
    uint32_t *r=pig_ctrl_b[2]->slots;
    s->source=s->src_stride=0;
    uint32_t *fifo=pig_ports_b[2]->aif.channel[3];
    s->fifo_width=s->fifo_rows=0;
    if(fifo[0]&1){
        if(fifo[0]!=0x40803 || fifo[6] || fifo[8] || !fifo[9] ||
           fifo[9]>8192 || fifo[10] || fifo[11]>=2048)return false;
        s->fifo_width=fifo[9];s->fifo_rows=fifo[11]+1;
    }
    if((ref[0]&1)!=(r[0xa10/4]&1))return false;
    if(ref[0]&1){
        if(!(r[0xa00/4]&1) || ref[0]!=3 || ref[6]!=0x3fe || ref[8]>0xffffff ||
           ref[10]>65535 || ref[9]!=s->cols || ref[11]!=o[11] ||
           ref[13] || ref[15] || ref[17])return false;
        uint64_t stop=ref[8]+(uint64_t)(ref[9]+ref[10])*ref[11]+ref[9];
        if(stop>(ref[8]&0x800000)+0x500000 ||
           !(stop<=o[8] || end<=ref[8]))return false;
        s->source=0xfe000000+ref[8];s->src_stride=ref[9]+ref[10];
    }
    return true;
}
static bool pig_write_b(PigB *s)
{
    /* A line FIFO between stages. Two unaddressed links, only the
     * last AIF produces a bus write. Untouched gap bytes stay intact. */
    uint32_t hash=0,source_hash=0,raw_hash=0;
    for(unsigned y=0;y<s->rows;y++){
        unsigned row=y*s->height/s->rows;
        for(unsigned x=0;x<s->width;x++)
            s->line[x]=light_c(x,row,s->frame,s->width,s->height)>>4;
        memcpy(s->mid,s->line+(s->width-s->crop)/2,s->crop);
        if(s->source && address_space_read(&address_space_memory,s->source+y*s->src_stride,
                   MEMTXATTRS_UNSPECIFIED,s->prior,s->cols)!=MEMTX_OK)return false;
        for(unsigned x=0;x<s->cols;x++){
            unsigned pixel=s->mid[x*s->crop/s->cols];
            raw_hash=raw_hash*33+pixel;
            /* Diagnostic 3:1 temporal blend just for this topology.
             * This is not an inference about the factory PFR filter. */
            if(s->source){
                source_hash=source_hash*33+s->prior[x];
                pixel=(3*pixel+s->prior[x]+2)/4;
            }
            s->out[x]=pixel;
            hash=hash*33+s->out[x];
        }
        if(address_space_write(&address_space_memory,s->addr+y*s->stride,
                   MEMTXATTRS_UNSPECIFIED,s->out,s->cols)!=MEMTX_OK)return false;
    }
    s->hash=hash;s->source_hash=source_hash;s->raw_hash=raw_hash;
    if(s->started<=26 || !(s->started&(s->started-1)))
        fprintf(stderr,"R5CP9 PFR data n=%u src=%x pitch=%u read=%08x raw=%08x dst=%x write=%08x time=%"PRId64" host_us=%"PRId64"\n",
                s->started,s->source,s->src_stride,source_hash,raw_hash,s->addr,hash,
                now9(),g_get_monotonic_time());
    return true;
}
/* b2a184 tests the start latch, not the active transfer. CLV
 * reprograms the descriptor at the next VD before the last row is
 * emitted. Snapshot geometry into PigB and leave the register file
 * available for the next frame. Keep the byte FIFO independent. */
static void pig_latch_range_c(PigB *s,bool start,unsigned begin,unsigned limit)
{
    /* Start and busy are separate in 74b838/74b846, 74ae70/74ae82,
     * 74b998/74b9a4, 74c7de and 74b70e/74b728. Only consume
     * strobes from this path. No change to another channel's mask. */
    static const unsigned units[3][4]={{0x410},{0x410,0x510,0x610},{0x410,0x810,0xa10,0xb10}};
    for(unsigned i=begin;i<limit;i++){
        uint32_t *reg=pig_ctrl_b[i]->slots;
        for(unsigned j=0;j<4 && units[i][j];j++){
            uint32_t *strobe=&reg[units[i][j]/4];
            if(start){
                if(*strobe&1)*strobe=0x10000;
            }else *strobe&=~0x10000u;
        }
        AifB *a=&pig_ports_b[i]->aif;
        for(unsigned j=0;j<2;j++){
            uint32_t *x=a->channel[j?(i==1?4:5):(i?0:4)];
            if(start){
                x[0]&=~1u;
                x[1]|=1u<<31;
            }else x[1]&=~(1u<<31);
        }
    }
    if(limit<3)return;
    if(s->fifo_width){
        uint32_t *fifo=pig_ports_b[2]->aif.channel[3];
        if(start){fifo[0]&=~1u;fifo[1]|=1u<<31;}
        else fifo[1]&=~(1u<<31);
    }
    if(s->source){
        uint32_t *ref=pig_ports_b[2]->aif.channel[2];
        if(start){ref[0]&=~1u;ref[1]|=1u<<31;}
        else ref[1]&=~(1u<<31);
    }
}
static void pig_latch_b(PigB *s,bool start)
{
    pig_latch_range_c(s,start,0,3);
}
static void pig_edge_b(void *opaque)
{
    PigB *s=opaque;
    uint32_t *w=s->sensor->iif->slots,*p=pig_ctrl_b[2]->slots;
    unsigned phase=s->next;
    if(!phase || phase>6)return;
    unsigned level=(phase-1)%3;
    uint32_t *ctrl=pig_ctrl_b[level]->slots;
    bool start=phase<=3;
    bool valid=pig_active_b(s);
    /* An earlier stage has already handed its rows to the next FIFO.
     * 151: on L0 end 74e964 -> b2a13e stops L0 W5 before L1 end.
     * Stopping an active downstream port must still cancel delivery. */
    for(unsigned i=start?0:level;i<3;i++){
        AifB *a=&pig_ports_b[i]->aif;
        if(phase==1)valid &= s->arm[i]==a->arms;
        else valid &= !!((a->channel[i?0:4][1]&a->channel[i==1?4:5][1])>>31);
    }
    if(phase==1){
        if(!valid || !(w[0x1a10/4]&w[0x1e10/4]&1) || !pig_geometry_b(s)){
            if(++s->refused<=6)
                fprintf(stderr,"R5CP9 PIG unsupported active=%d gates=%x/%x time=%"PRId64"\n",
                        valid,w[0x1a10/4],w[0x1e10/4],now9());
            s->next=0;
            return;
        }
        s->frame=s->sensor->iif->sgc.frames;
#ifndef R5_RASTER_TEST
        optics_input_c(s->frame,s->sensor->iif->sgc.h,s->sensor->iif->sgc.v);
#endif
        pig_latch_b(s,true);
        w[0x1a10/4]=w[0x1e10/4]=0x10000;
        ++s->started;
    }
    if(!valid || !(w[0x1a10/4]&w[0x1e10/4]&0x10000) ||
       !(p[0x810/4]&0x10000) ||
       (s->source && (!(p[0xa10/4]&0x10000) || !(pig_ports_b[2]->aif.channel[2][1]>>31))) ||
       (phase==4 && !pig_write_b(s))){
        pig_latch_b(s,false);
        if(++s->lost<=8)
            fprintf(stderr,"R5CP9 PIG canceled phase=%u frame=%u valid=%d inputs=%x,%x strobes=%x,%x busy=%x,%x,%x time=%"PRId64"\n",
                 phase,s->frame,valid,w[0x1a10/4],w[0x1e10/4],p[0x810/4],p[0xa10/4],
                 pig_ports_b[0]->aif.channel[5][1],pig_ports_b[1]->aif.channel[4][1],
                 pig_ports_b[2]->aif.channel[5][1],now9());
        s->next=0;
        return;
    }
    if(phase==3 && s->fifo_width)tdl_capture_c(&s->active);
#ifndef R5_RASTER_TEST
    if(phase==3 && l2_ydet_c)
        ydet_latch_c(&s->measurement,l2_ydet_c->slots,l2_ydet_c->length/4);
    if(phase==3 && l2_ydet_c)
        idt_collect_c(s->frame,l2_ydet_c->slots,l2_ydet_c->length/4);
#endif
    if(phase==6 && s->fifo_width){
        /* With a live W0 branch the L2 completion is conditional on
         * accepting the FIFO too. A new frame must not hide a stall. */
        if(!tdl_same_c(&s->active)){
            fprintf(stderr,"R5CP9 TDLLV changed channel during scan frame=%u time=%"PRId64"\n",
                    s->frame,now9());
            ++s->lost;s->next=0;
            return;
        }
        if(!(pig_ports_b[2]->aif.channel[3][1]>>31) ||
           !tdl_feed_b(s->active.ctl,s->frame,s->fifo_width,s->fifo_rows,s->addr,s->stride,
                       s->source,s->src_stride,s->cols,s->rows)){
            ++s->lost;
            s->next=0;
            return;
        }
    }
#ifndef R5_RASTER_TEST
    /* A frame must reach the L2 end before the 40 counters are
     * published. Keep prior results stable until this edge. No
     * extra completion, caller, or attempt to drive AE from here. */
    if(phase==6 && l2_ydet_c){
        idt_snapshot_c(s->frame,light_c);
        uint32_t *reg=l2_ydet_c->slots,*bins=reg+0x700/4;
        YdetC *m=&s->measurement;
        if(ydet_count12_c(m,s->frame,light_c,&ydet_log32_hypothesis_c,bins,40)){
            uint32_t total=0,moment=0,hash=0;
            for(unsigned i=0;i<40;i++){
                total+=bins[i];moment+=bins[i]*i;hash=hash*33+bins[i];
            }
            unsigned n=++s->hist_ok;
            if(n<128 || !(n&(n-1)))
                fprintf(stderr,"R5CP9 YDET measured n=%u frame=%u x=%u y=%u cols=%u rows=%u step=%u count=%u moment=%u hash=%08x curve=log32-provisional time=%"PRId64" host_us=%"PRId64"\n",
                    n,s->frame,m->x,m->y,m->cols,m->rows,m->step,total,moment,hash,now9(),g_get_monotonic_time());
        }else{
            memset(bins,0,40*sizeof(*bins));
            if(++s->hist_bad<=6)
                fprintf(stderr,"R5CP9 YDET inactive frame=%u ctrl=%x,%x,%x,%x window=%x,%x,%x,%x time=%"PRId64"\n",
                     s->frame,reg[512],reg[517],reg[519],reg[524],reg[530],reg[531],reg[532],reg[533],now9());
        }
    }
#endif
    if(!start)pig_latch_range_c(s,false,level,level+1);
    if(phase==6){
        w[0x1a10/4]=w[0x1e10/4]=0;
        ++s->done;
    }
    /* +10 / +14 disarm and arm. Never manufacture an IRQ for
     * a disconnected source. +68 latches, +70 masks the GIC line. */
    uint32_t edge=start?0x04000000:0x08000000;
    if((ctrl[0x14/4]&(edge>>24)) && ctrl[(start?0x20:0x24)/4])
        ctrl[0x68/4]|=edge;
    pig_irq_b(s);
    if(s->started<=26 || !(s->started&(s->started-1)))
        fprintf(stderr,"R5CP9 PIG %s level=%u frame=%u addr=%x width=%u height=%u pitch=%u sig=%08x status=%x mask=%x armed=%x n=%u time=%"PRId64" host_us=%"PRId64"\n",
                start?"start":"end",level,s->frame,s->addr,s->cols,s->rows,s->stride,start?0:s->hash,
                ctrl[0x68/4],ctrl[0x70/4],ctrl[0x14/4],s->started,now9(),g_get_monotonic_time());
    s->next=phase==6?0:phase+1;
    if(s->next)timer_mod(s->step,now9()+sgc_ns_b((uint64_t)s->ticks*
                                  (phase==3?s->height-2:1)));
}
static void pig_arm_b(void *opaque)
{
    PigB *s=opaque;
    uint32_t *w=s->sensor->iif->slots;
    if(s->next || !(w[0x1a10/4]&w[0x1e10/4]&1))return;
    s->ticks=((w[0x1a20/4]>>16)&0x3fff)+1;
    unsigned porch=w[0x1a30/4]&0x3fff;
    if(s->ticks<16 || !porch)return;
    for(unsigned i=0;i<3;i++)s->arm[i]=pig_ports_b[i]->aif.arms;
    s->next=1;
    timer_mod(s->step,now9()+sgc_ns_b((uint64_t)s->ticks*porch));
}
#ifndef R5_RASTER_TEST
static void pig_init_b(RasterB *r,DeviceState *dist)
{
    PigB *s=g_new0(PigB,1);
    s->sensor=r;
    s->step=timer_new_ns(QEMU_CLOCK_VIRTUAL,pig_edge_b,s);
    s->irq=qdev_get_gpio_in(dist,52-32);
    for(unsigned i=0;i<3;i++){
        pig_ctrl_b[i]->notify=pig_irq_b;
        pig_ctrl_b[i]->client=s;
    }
    r->iif->arm=pig_arm_b;
    r->iif->opaque=s;
}
#endif
