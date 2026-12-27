/* SPDX-License-Identifier: GPL-2.0-only
 * MTG_REG_VFC_CONTROL, EN, RESET and the ten SUB/MAIN_L/MAIN_H
 * triplets. Jump tables at 510b40 and 510ca4 skip a hole after
 * VFC3 and VFC7. The internal reference output feeds REFV.
 * External inputs, rendering and alarm interrupts are separate.
 */
typedef struct {
    MemoryRegion bar,status;
    R5System9 *scu;
    QEMUTimer *edge;
    qemu_irq ref,ref5;
    Counter9 *counter;
    AbbB *abb;
    uint64_t period,dispatched;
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
        /* CAM_INIT +499448 registers +4b7df0 for input 22 / slot 0.
         * Hypothesis: the camera's internal VD source follows MTG VFC0.
         * The counter hardware still routes, masks and acknowledges it.
         * Log elapsed guest and host time separately, even on long runs. */
        /* Keep the reference and the camera field rates separate.
         * In the 4.00 cold mode the guest schedules up to seven
         * quarter-field comparisons (+4bd78e, +4bd7c8) separated
         * by about 4170 us. A camera frame spans two 59.94 Hz
         * reference periods. The assumed 2:1 ratio is mode specific. */
        if((en&1) && !(frame&1))epoch_input_b(s->counter,22);
        if(frame==1 || frame%120==0)
            fprintf(stderr,"R5CP9 MTG frame=%"PRIu64" en=%x vd=%x guest_ns=%"PRId64" host_us=%"PRId64"\n",
                    frame,en,s->counter->bank[0].input_status,time,g_get_monotonic_time());
        /* REFV0: cdf9f0 selects VFC2. 68f2cc -> slot 22,
         * source 0x4f (bank 2, line 15), not a dedicated SPI.
         * Driver controls the capture enable, IRQ mask and ack. */
        if(en&4)epoch_input_b(s->counter,15);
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
static void r5_vfc_b(MachineState *m,R5System9 *scu,DeviceState *dist,Counter9 *counter,AbbB *abb)
{
    VfcB *s=g_new0(VfcB,1);
    s->scu=scu;
    s->counter=counter;
    s->abb=abb;
    s->ref=qdev_get_gpio_in(dist,202-32);
    s->ref5=qdev_get_gpio_in(dist,251-32);
    s->edge=timer_new_ns(QEMU_CLOCK_VIRTUAL,vfc_ref_b,s);
    memory_region_init_io(&s->status,OBJECT(m),&mtg_status_ops_b,s,"r5-mtg-status",12);
    memory_region_add_subregion_overlap(get_system_memory(),0xf541001c,&s->status,3);
    memory_region_init_io(&s->bar,OBJECT(m),&vfc_ops_b,s,"r5-vfc",0x254);
    memory_region_add_subregion_overlap(get_system_memory(),0xf5411400,&s->bar,1);
}
