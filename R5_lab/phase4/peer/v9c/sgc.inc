/* SPDX-License-Identifier: GPL-2.0-only
 * SGC1 channel zero. Register names from the 4.00 dump at 252e0e.
 * HVCYC = ((H-1) << 16) | (V-1). A 36 MHz input is a hypothesis
 * from 525 x 2288 ticks and the independently observed 33366 us VD.
 * Independent of firmware tasks, app state, and the display timer.
 */
typedef struct {
    uint32_t *reg;
    uint32_t h,v;
    int64_t origin,until;
    uint64_t cycles;
    unsigned starts,frames;
    void (*vd)(void *);
    void *opaque;
    QEMUTimer *edge;
    qemu_irq irq;
} SgcB;
static void sgc_irq_b(SgcB *s)
{
    uint32_t *r=s->reg;
    qemu_set_irq(s->irq,((r[0x48/4]&r[0x50/4])|(r[0x4c/4]&r[0x54/4]))!=0);
}
static int64_t sgc_ns_b(uint64_t tick)
{
    return (tick*1000+35)/36;
}
static uint64_t sgc_ticks_b(SgcB *s)
{
    int64_t ns=now9()-s->origin;
    return ns<=0?0:(uint64_t)ns*36/1000;
}
static bool sgc_apply_b(SgcB *s)
{
    uint32_t hv=s->reg[0x1020/4];
    unsigned h=((hv>>16)&0x3fff)+1,v=(hv&0x3fff)+1;
    if(h*v<3600 || (hv&0xc000c000)){
        fprintf(stderr,"R5CP9 SGC unsupported HVCYC=%x\n",hv);
        return false;
    }
    s->h=h;s->v=v;
    s->reg[0x1010/4]=0x10000;
    return true;
}
static void sgc_edge_b(void *opaque)
{
    SgcB *s=opaque;
    uint32_t *r=s->reg;
    if(!(r[0x1010/4]&0x10000) || !r[0x1000/4])return;
    if(r[0x1010/4]&1){
        if(!sgc_apply_b(s))return;
    }
    uint64_t now=sgc_ticks_b(s),period=s->h*s->v;
    if(now>=s->cycles){
        /* +25bfa6 and +25c0ba clear the two status banks before
         * enabling. The first boundary has no prior field to end. */
        r[0x48/4]|=1;
        if(s->frames)r[0x4c/4]|=1;
        sgc_irq_b(s);
        if(s->vd)s->vd(s->opaque);
        if(++s->frames<=4 || !(s->frames%60))
            fprintf(stderr,"R5CP9 SGC frame=%u mask=%x/%x H=%u V=%u guest_ns=%"PRId64
                    " host_us=%"PRId64"\n",s->frames,r[0x50/4],r[0x54/4],s->h,s->v,
                    now9(),g_get_monotonic_time());
        s->cycles+=((now-s->cycles)/period+1)*period;
    }
    timer_mod(s->edge,s->origin+sgc_ns_b(s->cycles));
}
static void sgc_stop_b(SgcB *s)
{
    timer_del(s->edge);
    s->reg[0x1010/4]=0;
    s->frames=0;
    s->cycles=0;
}
static MemTxResult sgc_access_b(SgcB *s,unsigned off,uint64_t *v,unsigned n,bool wr)
{
    uint32_t *r=s->reg;
    if(n!=4)return MEMTX_ERROR;
    if(!wr){
        *v=off==0x1014?(now9()<s->until):r[off/4];
        return MEMTX_OK;
    }
    switch(off){
    case 0x48:case 0x4c:r[off/4]&=~*v;sgc_irq_b(s);break;
    case 0x50:case 0x54:r[off/4]=*v;sgc_irq_b(s);break;
    case 0x1000:
        if(*v>1)return MEMTX_ERROR;
        if(!*v)sgc_stop_b(s);
        r[off/4]=*v;
        break;
    case 0x1010:
        if(*v!=1)return MEMTX_ERROR;
        r[off/4]|=1;
        break;
    case 0x100c:
        if(*v!=0x10000 && *v!=0x10001)return MEMTX_ERROR;
        r[off/4]=*v;
        if(!(*v&1)){sgc_stop_b(s);break;}
        if(!r[0x1000/4] || !(r[0x1010/4]&1))return MEMTX_ERROR;
        if(r[0x1010/4]&0x10000)break;
        if(!sgc_apply_b(s))return MEMTX_ERROR;
        s->origin=now9();
        s->cycles=s->h*s->v;
        ++s->starts;
        timer_mod(s->edge,s->origin+sgc_ns_b(s->cycles));
        break;
    case 0x1014:{
        if(*v!=1 || now9()<s->until)return MEMTX_ERROR;
        uint64_t tick=sgc_ticks_b(s);
        bool active=r[0x1010/4]&0x10000;
        r[0x1018/4]=active?((tick%s->h)<<16)|((tick/s->h)%s->v):0x3fff3fff;
        r[0x101c/4]=active?s->frames:0;
        s->until=now9()+28;
        break;
    }
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
