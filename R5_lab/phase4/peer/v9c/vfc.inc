/* SPDX-License-Identifier: GPL-2.0-only
 * MTG_REG_VFC_CONTROL, EN, RESET and the ten SUB/MAIN_L/MAIN_H
 * triplets. Jump tables at 510b40 and 510ca4 skip a hole after
 * VFC3 and VFC7. The internal reference output feeds REFV.
 * External inputs, rendering and alarm interrupts are separate.
 */
typedef struct {
    QEMUTimer *edge;
    Counter9 *counter;
    uint32_t *reg;
    unsigned port,source,emitted;
} CamOutC;
/* PANEL unit 0 chooses MTG slot 0, selector 1. 5247b4 and 52491c
 * use a 54 MHz timebase. The only verified route is the 1:1 clock
 * with no fractional divider. GIC masking is handled by the guest. */
typedef struct {
    QEMUTimer *timer;
    qemu_irq line;
    uint32_t *r;
    unsigned edges;
} MixSyncC;
static bool mix_sync_enabled_c(MixSyncC *s)
{
    uint32_t *r=s->r;
    unsigned gen=r[0x940/4],period=(gen&0x3ffffff)+1;
    return (r[0x1000/4]&1) && (r[0x1404/4]&4) && (gen>>31) &&
        (r[0x188/4]&15)==1 && (r[0x18c/4]&0x3ffffff)<period &&
        (r[0x944/4]&0x3ffffff)==1 && !(r[0x948/4]&0x3f003f) &&
        (r[0x94c/4]&0x3ffffff)==period-1 && 2*period==r[0x1010/4]+1;
}
static void mix_sync_edge_c(void *o)
{
    MixSyncC *s=o;
    if(!mix_sync_enabled_c(s))return;
    qemu_irq_pulse(s->line);
    if(++s->edges<=4 || !(s->edges&(s->edges-1)))
        fprintf(stderr,"R5CP9 MTG mixer=0 irq=239 offset=%x n=%u time=%"PRId64"\n",
                s->r[0x18c/4],s->edges,now9());
}
/* CAMLV and DMYCAMLV are programmed separately by the guest.
 * 4b7e14/40, b44fee, b45782, b4cb34/b4d9bc, adbe5c.
 * 54 ticks/us for the offset. Test the CDC selector 1 as a VD
 * follower. Level, mask and time capture belong to the counter. */
static bool camout_enabled_c(CamOutC *s)
{
    uint32_t *r=s->reg;
    unsigned a=s->port?0x150:0x128,k=s->port?0x8c8:0x878;
    return (r[0x1000/4]&1) && (r[0x1404/4]&1) && r[a/4]==1 &&
           (r[k/4]>>31) && (r[a/4+1]&0x3ffffff)<=(r[k/4]&0x3ffffff);
}
static void camout_edge_c(void *opaque)
{
    CamOutC *s=opaque;
    if(!camout_enabled_c(s))return;
    epoch_input_b(s->counter,s->source);
    if(++s->emitted<=6 || !(s->emitted&31))
        fprintf(stderr,"R5CP9 CAMOUT source=%u offset=%x n=%u time=%"PRId64"\n",
                s->source,s->reg[(s->port?0x154:0x12c)/4],s->emitted,now9());
}
typedef struct {
    MemoryRegion bar,status,field;
    CamOutC cam[2];
    MixSyncC mix;
    R5System9 *scu;
    QEMUTimer *edge;
    qemu_irq ref,ref5;
    Counter9 *counter;
    AbbB *abb;
    uint64_t period,dispatched;
    /* SYN_FLD_STATUS[14] is the camera clock domain, separate from
     * bit 28 (RECV). Latched until the next active CAM input edge. */
    bool cam_fld;
    int64_t epoch;
    struct {
        int64_t origin,elapsed;
        uint64_t main;
        uint32_t sub,reads;
        bool latched;
    } ch[10];
} VfcB;
static const uint16_t vfc_offset_b[]={0x10,0x48,0x80,0xb8,0x110,0x148,0x180,0x1b8,0x210,0x248};
/* 4.00: e74bfc INTID 202 -> 68ecb0 -> 1def04 (reference 7).
 * Use the same 108 MHz timebase for reads and edges. The phase and
 * output wiring are hypotheses, not a measured hardware calibration.
 * cdf9f0: (VFC7,REFV5),(VFC9,REFV7). REFV5 -> 68eca4
 * (INTID 251), reads timestamp 19: bank 2, slot 3 selects input
 * 20 at f485004c. REFV7 -> 68ecb0, bank 1 slot 6 selects input 30.
 * Both source dividers currently use +1010 for internal reference.
 * No access to queues, guest memory or CPU state. */
static void panel_queue_c(uint64_t frame,const uint32_t *mtg);
static void vfc_ref_b(void *opaque)
{
    VfcB *s=opaque;
    uint32_t *reg=s->scu->signal;
    uint64_t p=(uint64_t)reg[0x1010/4]+1;
    int64_t time=now9();
    if(!(reg[0x1000/4]&1) || !(reg[0x1404/4]&(1|4|128|512)) || p<1080){
        timer_del(s->edge);s->period=0;
        return;
    }
    if(p!=s->period){
        s->period=p;s->epoch=time;s->dispatched=0;
    }
    uint64_t ns=time-s->epoch;
    uint64_t cycles=(ns/1000)*108+((ns%1000)*108)/1000;
    uint64_t frame=cycles/p;
    if(frame>s->dispatched){
        s->dispatched=frame;
        uint32_t en=reg[0x1404/4];
        if(mix_sync_enabled_c(&s->mix)){
            uint64_t delay=reg[0x18c/4]&0x3ffffff;
            timer_mod(s->mix.timer,time+(delay*1000+53)/54);
        }
        /* CAM_INIT +499448 registers +4b7df0 for input 22 / slot 0.
         * Hypothesis: the camera's internal VD source follows MTG VFC0.
         * The counter hardware still routes, masks and acknowledges it.
         * Log elapsed guest and host time separately, even on long runs. */
        /* Keep the reference and the camera field rates separate.
         * In the 4.00 cold mode the guest schedules up to seven
         * quarter-field comparisons (+4bd78e, +4bd7c8) separated
         * by about 4170 us. A camera frame spans two 59.94 Hz
         * reference periods. The assumed 2:1 ratio is mode specific. */
        if((en&1) && !(frame&1)){
            if((reg[0x858/4]>>31) && (reg[0x128/4]&15)==1)
                s->cam_fld=!s->cam_fld;
            epoch_input_b(s->counter,22);
            for(unsigned i=0;i<2;i++){
                CamOutC *out=s->cam+i;
                if(!camout_enabled_c(out))continue;
                uint64_t delay=reg[(i?0x154:0x12c)/4]&0x3ffffff;
                if(delay)timer_mod(out->edge,time+(delay*1000+53)/54);
                else camout_edge_c(out);
            }
        }
        if(frame==1 || frame%120==0)
            fprintf(stderr,"R5CP9 MTG frame=%"PRIu64" en=%x vd=%x guest_ns=%"PRId64" host_us=%"PRId64"\n",
                    frame,en,s->counter->bank[0].input_status,time,g_get_monotonic_time());
        /* REFV0: cdf9f0 selects VFC2. 68f2cc -> slot 22,
         * source 0x4f (bank 2, line 15), not a dedicated SPI.
         * Driver controls the capture enable, IRQ mask and ack. */
        if(en&4)epoch_input_b(s->counter,15);
        /* ba244e..2470: input 24 routed to bank 2 slot 2; 77390a
         * calls the registered ba2186. 137 confirmed that the guest
         * opens this slot. Use the panel's half-rate clock pending
         * calibration. No direct pulse to an ISR or event flag. */
        if((en&4) && !(frame&1)){
            panel_queue_c(frame,reg);
            epoch_input_b(s->counter,24);
        }
        if(en&128){
            uint64_t tick=frame*p;
            abb_edge_b(s->abb,s->epoch+(tick/108)*1000+(tick%108*1000+107)/108);
            epoch_input_b(s->counter,20);
        }
        if(en&512)epoch_input_b(s->counter,30);
        for(unsigned i=0;i<2;i++){
            if(!(en&(i?512:128)))continue;
            if(frame<=4 || !(frame&(frame-1)))
                fprintf(stderr,"R5CP9 REFV line=%u period=%"PRIu64" frame=%"PRIu64" time=%"PRId64"\n",
                        i?202:251,p,frame,time);
            qemu_irq_pulse(i?s->ref:s->ref5);
        }
    }
    uint64_t target=(frame+1)*p;
    timer_mod(s->edge,s->epoch+(target/108)*1000+(target%108*1000+107)/108);
}
static void vfc_sample_b(VfcB *s,unsigned i)
{
    /* Provisional shared internal HD reference. R5 programs +1010
     * with 1801799 for a 108 MHz / 1,801,800 period. 960 kHz sub
     * timebase inferred from AudioIP's sub960kHz fields. External
     * sync, source selection and actual hardware rates unverified. */
    int64_t ns=s->ch[i].elapsed;
    uint32_t *reg=s->scu->signal;
    uint64_t period=(uint64_t)reg[0x1010/4]+1;
    if(i==0 && period>1)period*=2;
    if((reg[0x1404/4]>>i)&1)ns+=now9()-s->ch[i].origin;
    uint64_t cycles=(ns/1000)*108+((ns%1000)*108)/1000;
    s->ch[i].main=period>1?cycles/period:0;
    s->ch[i].sub=period>1?((cycles%period)*2/225)&65535:0;
    s->ch[i].latched=true;
    if(++s->ch[i].reads<=3)
        fprintf(stderr,"R5CP9 VFC%u main=%"PRIu64" sub=%u enable=%x time=%"PRId64"\n",
                i,s->ch[i].main,s->ch[i].sub,reg[0x1404/4],now9());
}
static MemTxResult vfc_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    VfcB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if(a<=8)return sync_read9(s->scu,0x1400+a,v,n,attrs);
    for(unsigned i=0;i<G_N_ELEMENTS(vfc_offset_b);i++){
        if(a<vfc_offset_b[i] || a>vfc_offset_b[i]+8u)continue;
        unsigned off=a-vfc_offset_b[i];
        if(!off || !s->ch[i].latched)vfc_sample_b(s,i);
        if(!off)*v=s->ch[i].sub;
        else if(off==4)*v=(uint32_t)s->ch[i].main;
        else {
            *v=s->ch[i].main>>32;
            s->ch[i].latched=false;
        }
        return MEMTX_OK;
    }
    return MEMTX_ERROR;
}
static MemTxResult vfc_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    VfcB *s=o;
    if(n!=4 || (a&3) || a>8)return MEMTX_ERROR;
    uint32_t en=s->scu->signal[0x1404/4];
    int64_t now=now9();
    for(unsigned i=0;i<10;i++){
        uint32_t mask=1u<<i;
        if(a==4 && ((v^en)&mask)){
            if(en&mask)s->ch[i].elapsed+=now-s->ch[i].origin;
            s->ch[i].origin=now;
            s->ch[i].latched=false;
        }
        if(a==8 && (v&mask)){
            s->ch[i].origin=now;
            s->ch[i].elapsed=0;
            s->ch[i].latched=false;
        }
    }
    MemTxResult rc=sync_write9(s->scu,0x1400+a,v,n,attrs);
    if(rc==MEMTX_OK){
        if(a==8 && (v&(128|512)))s->period=0;
        vfc_ref_b(s);
    }
    return rc;
}
BUS9(vfc_ops_b,vfc_read_b,vfc_write_b);
/* MTG source/status, 4.00 +b5bbce, +b5bc18, +b5bc26.
 * The board has no external reference, no source change in progress.
 * These are read-only reset values, not writable timing configuration. */
static MemTxResult mtg_status_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    if(n!=4 || (a&3) || a>8)return MEMTX_ERROR;
    *v=0;
    return MEMTX_OK;
}
static MemTxResult mtg_readonly_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    return MEMTX_ERROR;
}
BUS9(mtg_status_ops_b,mtg_status_b,mtg_readonly_b);
/* 209db4 and bee5ec sample MTG SYN_FLD_STATUS (b5bfa0, bit 28).
 * Model the progressive RECV field while its generator is clocked
 * and enabled. 4.00 b5f2e6 controls the generator at +a30. Physical
 * interpretation is provisional, cf. reference A6700 E9606/7. */
static MemTxResult mtg_field_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    VfcB *s=o;
    if(n!=4 || a)return MEMTX_ERROR;
    uint32_t *r=s->scu->signal;
    uint32_t gen=r[0xa30/4];
    bool active=(r[0x1000/4]&1) && (r[0x1404/4]&128) && s->dispatched &&
                (gen>>31) && (gen&0x3ffffff);
    /* af6bf2..af6c08 samples bit 14 alongside VFC0. Start phase
     * and divider provisional for this mode. No firmware state inputs. */
    bool cam=(r[0x1000/4]&1) && (r[0x1404/4]&1) && (r[0x858/4]>>31);
    *v=(r[0x800/4]&~((1u<<28)|(1u<<14))) | (active?1u<<28:0)
       | ((cam && s->cam_fld)?1u<<14:0);
    return MEMTX_OK;
}
BUS9(mtg_field_ops_c,mtg_field_c,mtg_readonly_b);
static void r5_vfc_b(MachineState *m,R5System9 *scu,DeviceState *dist,Counter9 *counter,AbbB *abb)
{
    VfcB *s=g_new0(VfcB,1);
    s->scu=scu;
    s->counter=counter;
    s->abb=abb;
    s->ref=qdev_get_gpio_in(dist,202-32);
    s->ref5=qdev_get_gpio_in(dist,251-32);
    s->edge=timer_new_ns(QEMU_CLOCK_VIRTUAL,vfc_ref_b,s);
    s->mix.r=scu->signal;
    s->mix.line=qdev_get_gpio_in(dist,239-32);
    s->mix.timer=timer_new_ns(QEMU_CLOCK_VIRTUAL,mix_sync_edge_c,&s->mix);
    for(unsigned i=0;i<2;i++){
        CamOutC *out=s->cam+i;
        out->counter=counter;out->port=i;out->source=i?25:23;
        out->reg=scu->signal;
        out->edge=timer_new_ns(QEMU_CLOCK_VIRTUAL,camout_edge_c,out);
    }
    memory_region_init_io(&s->status,OBJECT(m),&mtg_status_ops_b,s,"r5-mtg-status",12);
    memory_region_add_subregion_overlap(get_system_memory(),0xf541001c,&s->status,3);
    memory_region_init_io(&s->field,OBJECT(m),&mtg_field_ops_c,s,"r5-mtg-field",4);
    memory_region_add_subregion_overlap(get_system_memory(),0xf5410800,&s->field,3);
    memory_region_init_io(&s->bar,OBJECT(m),&vfc_ops_b,s,"r5-vfc",0x254);
    memory_region_add_subregion_overlap(get_system_memory(),0xf5411400,&s->bar,1);
}
