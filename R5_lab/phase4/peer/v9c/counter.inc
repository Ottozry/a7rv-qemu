/* SPDX-License-Identifier: GPL-2.0-only
 * CP 4.00, addresses 7737c6..7738a4, 773a18, 267b38, d30378,
 * handlers in e75040..e750f0. One shared counter, three banks.
 * 24 MHz / (divider + 1) is a working hypothesis. The device exposes
 * routed input timestamps. The target word is written before its route.
 * +add06e programs mode 0x10 and an empty handler, while +49c692
 * and +4bdcac use the low bit with an ISR. Unconnected peripheral
 * output lines are counted separately. No sensor or frame IRQ is inferred.
 */
typedef struct Counter9 Counter9;
typedef struct {
    MemoryRegion region;
    Counter9 *parent;
    qemu_irq input_irq,compare_irq;
    uint32_t sel[8],route[32],input_mask,input_mode,input_status;
    unsigned index,hits,arms;
    uint32_t captured[8];
    uint64_t pulses[7];
    uint32_t ctrl[10],target[10],enable,pending;
    uint64_t match[10];
} EpochBank9;
struct Counter9 {
    MemoryRegion region;
    EpochBank9 bank[3];
    QEMUTimer *event;
    uint32_t base,divider,run;
    int64_t since;
};
static uint64_t cycles9(Counter9 *c)
{
    return c->run ? (uint64_t)(now9()-c->since)*3/(125*(c->divider+1)) : 0;
}
/* +773804 arms by clearing MASK and setting EN. +773834 performs
 * the inverse. IRQ37/39/41 acknowledged by the ISR at +773ad2.
 * The level vanishes immediately on W1C, masking or disable. */
static void epoch_line_b(EpochBank9 *b)
{
    qemu_set_irq(b->input_irq,(b->input_status&b->input_mode&~b->input_mask)!=0);
}
/* REFV reads capture slot 6 at 267b32 through 267cf8(14).
 * Hardware selects source 30 at +58, arms that source at +d8,
 * and requests latching with bit 6 at +10. Masking the interrupt
 * does not disable the capture. */
static void epoch_input_b(Counter9 *c,unsigned source)
{
    if(!c->run || source>=32)return;
    uint32_t ticks=(uint32_t)(c->base+cycles9(c));
    for(unsigned i=0;i<3;i++){
        EpochBank9 *b=&c->bank[i];
        if(!(b->route[source]&1))continue;
        for(unsigned j=0;j<8;j++){
            if(b->sel[j]!=source || !(b->input_mode&(1u<<j)))continue;
            b->captured[j]=ticks;
            b->input_status|=1u<<j;
        }
        epoch_line_b(b);
    }
}
static void schedule9(void *opaque)
{
    Counter9 *c=opaque;
    uint64_t ticks=cycles9(c),next=UINT64_MAX;
    timer_del(c->event);
    for(unsigned i=0;i<3;i++){
        EpochBank9 *b=&c->bank[i];
        for(unsigned j=0;j<10;j++){
            if(!b->ctrl[j])continue;
            if(c->run && b->match[j]<=ticks){
                uint32_t route=b->ctrl[j];
                if(route&1)b->pending|=1u<<j;
                for(unsigned k=0;k<7;k++)if(route&(1u<<k))b->pulses[k]++;
                if(++b->hits<=16)fprintf(stderr,"R5CP9 compare hit bank=%u channel=%u route=%x count=%x target=%x time=%"PRId64"\n",
                        i,j,route,(uint32_t)(c->base+ticks),b->target[j],now9());
                b->ctrl[j]=0;
            }else if(b->match[j]<next)next=b->match[j];
        }
        qemu_set_irq(b->compare_irq,(b->enable&b->pending)!=0);
    }
    if(c->run && next!=UINT64_MAX)
        timer_mod(c->event,c->since+(next*125*(c->divider+1)+2)/3);
}
static MemTxResult time_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    Counter9 *c=o;
    if(n!=4)return MEMTX_ERROR;
    switch(a){
    case 0:*v=(uint32_t)(c->base+cycles9(c));break;
    case 4:*v=c->divider;break;
    case 8:*v=c->run;break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult time_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    Counter9 *c=o;
    if(n!=4)return MEMTX_ERROR;
    if(!c->run && a==0)c->base=v;
    else if(!c->run && a==4 && v<=255)c->divider=v;
    else if(a==8 && v<=1){
        if(v!=c->run){
            c->base+=cycles9(c);
            c->since=now9();
            c->run=v;
        }
    }else return MEMTX_ERROR;
    for(unsigned i=0;i<3;i++){
        EpochBank9 *b=&c->bank[i];
        for(unsigned j=0;j<10;j++)
            if(b->ctrl[j])b->match[j]=(uint32_t)(b->target[j]-c->base);
    }
    schedule9(c);
    if(a==8)fprintf(stderr,"R5CP9 counter run=%u base=%u divider=%u time=%"PRId64"\n",
                    c->run,c->base,c->divider,now9());
    return MEMTX_OK;
}
static MemTxResult epoch_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    EpochBank9 *b=o;
    Counter9 *c=b->parent;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    switch(a){
    case 0x20:case 0x24:case 0x28:case 0x2c:
    case 0x30:case 0x34:case 0x38:case 0x3c:
        *v=b->captured[(a-0x20)/4];break;
    case 4:*v=b->input_status;break;
    case 12:*v=b->input_mask;break;
    case 16:*v=b->input_mode;break;
    case 0xe0:*v=(uint32_t)(c->base+cycles9(c));break;
    case 0xf4:*v=b->pending;break;
    case 0xf8:*v=b->enable;break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult epoch_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    EpochBank9 *b=o;
    Counter9 *c=b->parent;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    if(a>=0x40 && a<0x60)b->sel[(a-0x40)/4]=v;
    else if(a>=0x60 && a<0xe0)b->route[(a-0x60)/4]=v;
    else if(a>=0x110 && a<0x160){
        unsigned j=(a-0x110)/8;
        if(a&4){
            /* A period update can supersede a pending compare. */
            b->target[j]=v;
            if(b->ctrl[j]){
                uint64_t ticks=cycles9(c);
                b->match[j]=ticks+(uint32_t)(v-c->base-ticks);
            }
        }else{
            if(v&~0x7fULL)return MEMTX_ERROR;
            uint64_t ticks=cycles9(c);
            b->match[j]=ticks+(uint32_t)(b->target[j]-c->base-ticks);
            b->ctrl[j]=v;
            if(v && ++b->arms<=16)fprintf(stderr,"R5CP9 compare arm bank=%u channel=%u route=%x count=%x target=%x time=%"PRId64"\n",
                      b->index,j,(unsigned)v,(uint32_t)(c->base+ticks),b->target[j],now9());
        }
    }else switch(a){
    case 8:case 12:
        if(a==8)b->input_status&=~v;
        else b->input_mask=v;
        epoch_line_b(b);
        break;
    case 16:b->input_mode=v;epoch_line_b(b);break;
    case 0xf8:
        if(v>0x3ff)return MEMTX_ERROR;
        b->enable=v;break;
    case 0xfc:b->pending&=~v;break;
    case 0x100:
        if(v)return MEMTX_ERROR;
        /* Only the all-off startup configuration has been identified. */
        memset(b->ctrl,0,sizeof b->ctrl);
        break;
    default:return MEMTX_ERROR;
    }
    schedule9(c);
    return MEMTX_OK;
}
#ifndef R5_COUNTER_SELFTEST
BUS9(time_ops9,time_read9,time_write9);
BUS9(epoch_ops9,epoch_read9,epoch_write9);
static Counter9 *r5_cp_counter(MachineState *m,DeviceState *dist)
{
    Counter9 *c=g_new0(Counter9,1);
    c->event=timer_new_ns(QEMU_CLOCK_VIRTUAL,schedule9,c);
    memory_region_init_io(&c->region,OBJECT(m),&time_ops9,c,"r5-cp-counter",12);
    memory_region_add_subregion(get_system_memory(),0xf49300e4,&c->region);
    for(unsigned i=0;i<3;i++){
        EpochBank9 *b=&c->bank[i];
        b->parent=c;
        b->index=i;
        b->input_irq=qdev_get_gpio_in(dist,37+2*i-32);
        b->compare_irq=qdev_get_gpio_in(dist,38+2*i-32);
        memory_region_init_io(&b->region,OBJECT(m),&epoch_ops9,b,"r5-cp-compare",0x160);
        memory_region_add_subregion(get_system_memory(),0xf4830000u+i*0x10000,&b->region);
    }
    return c;
}
#endif
