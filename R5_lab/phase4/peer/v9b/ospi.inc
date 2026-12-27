/* SPDX-License-Identifier: GPL-2.0-only
 * ADAM serial host. 15d2fa, 15d660, 15e2d0, 15f664.
 * Register field names cross-checked against spi-cadence-quadspi.c.
 * Local virtual device, no pass-through. Out-of-eye reads see a high bus.
 */
typedef struct {
    MemoryRegion bar, adam;
    QEMUTimer *shift;
    uint32_t reg[0x100/4];
    int64_t lock, program;
    uint32_t bank, control;
    unsigned count, samples, valid;
    bool busy, wel;
} OspiB;
/* A restricted direct aperture. Do not alias the CP's memory or expose
 * the rest of the ADAM bus as writable storage. */
static MemTxResult adam_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    OspiB *s=o;
    if(n!=4 || !(s->reg[0]&1))return MEMTX_ERROR;
    if(a==0x800)*v=s->bank;
    else if(a==0xc50)*v=s->control;
    else return MEMTX_ERROR;
    return MEMTX_OK;
}
static MemTxResult adam_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    OspiB *s=o;
    unsigned op=s->reg[8/4]&255;
    if(n!=4 || !(s->reg[0]&1) || op!=0x12)return MEMTX_ERROR;
    if(a==0x800 && !(v&~0x303u))s->bank=v;
    else if(a==0xc50)s->control=v;
    else return MEMTX_ERROR;
    s->program=now9()+1000;
    s->wel=false;
    fprintf(stderr,"R5CP9 ADAM direct +%03x data=%08x op=%02x\n",(unsigned)a,(unsigned)v,op);
    return MEMTX_OK;
}
BUS9(adam_ops_b,adam_read_b,adam_write_b);
static void ospi_done_b(void *o)
{
    OspiB *s=o;
    uint32_t cmd=s->reg[0x90/4];
    unsigned op=cmd>>24, tap=s->reg[0xb4/4]&127;
    bool wip=now9()<s->program;
    if(cmd&(1u<<23)){
        uint32_t data=UINT32_MAX;
        if(op==5)data=(wip?1:0)|(s->wel?2:0);
        else if(op==0x9f && !wip){
            /* 15d7e2 checks wire bytes c2 80 3a. Illustrative linear
             * sampling aperture, not measured silicon timing. The stock
             * driver scans and chooses taps on its own. */
            bool phy=(s->reg[0]&8)!=0;
            bool lock=(s->reg[0xb4/4]&(1u<<30)) && now9()>=s->lock;
            if(!phy || (lock && tap>=24 && tap<=100)){
                data=0xff3a80c2;
                s->valid++;
            }
            if(!(++s->samples%128))
                fprintf(stderr,"R5CP9 ADAM samples=%u valid=%u phy=%d lock=%d\n",
                        s->samples,s->valid,phy,lock);
        }else if(s->count<512)fprintf(stderr,"R5CP9 ADAM unsupported read=%02x\n",op);
        s->reg[0xa0/4]=data;
        s->reg[0xa4/4]=UINT32_MAX;
    }else if(op==6 && !wip)s->wel=true;
    else if(op==4)s->wel=false;
    else if(s->count<512)fprintf(stderr,"R5CP9 ADAM unsupported op=%02x data=%08x\n",op,s->reg[0xa8/4]);
    s->busy=false;
    s->reg[0x90/4]&=~3u;
    unsigned n=++s->count;
    if(n<8 || (n&(n-1))==0 || (cmd>>24)!=0x9f)
        if(n<1024)fprintf(stderr,"R5CP9 OSPI cmd=%08x addr=%08x phase=%u count=%u rx=%08x\n",
                       cmd,s->reg[0x94/4],s->reg[0xb4/4]&127,n,s->reg[0xa0/4]);
}
static bool ospi_word_b(hwaddr a)
{
    return !(a&3) && (a<=0x44 || (a>=0x50 && a<=0x58) || (a>=0x60 && a<=0x80) ||
                      a==0x90 || a==0x94 || (a>=0xa0 && a<=0xbc) || a==0xe0 || a==0xe4);
}
static MemTxResult ospi_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    OspiB *s=o;
    if(n!=4 || !ospi_word_b(a))return MEMTX_ERROR;
    *v=s->reg[a/4];
    if(!a && !s->busy)*v|=1u<<31;
    if(a==0xbc && (s->reg[0xb4/4]&(1u<<30)) && now9()>=s->lock)*v|=0x8000;
    return MEMTX_OK;
}
static MemTxResult ospi_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    OspiB *s=o;
    uint32_t *r=s->reg;
    if(n!=4 || !ospi_word_b(a) || a==0x2c || a==0xa0 || a==0xa4 ||
       a==0xbc)return MEMTX_ERROR;
    switch(a){
    case 0: v&=0x7fffffff;break;
    case 0x40:r[a/4]&=~v;return MEMTX_OK;
    /* 15e0cc..15e0d6 retains the low status bits, inserts five bits. */
    case 0xb0:v=(r[a/4]&~0x1f0000u)|(v&0x1f0000u);break;
    case 0x60:case 0x70:
        if(v&1){
            fprintf(stderr,"R5CP9 OSPI unsupported indirect op=%x\n",(unsigned)a);
            return MEMTX_ERROR;
        }
        r[a/4]&=~(v&0x20);return MEMTX_OK;
    case 0x90:
        if(s->busy)return MEMTX_ERROR;
        v&=~2u;
        if(v&1){
            if(!(r[0]&1))return MEMTX_ERROR;
            unsigned octets=1;
            if(v&(1u<<19))octets+=1+((v>>16)&3);
            if(v&(1u<<23))octets+=1+((v>>20)&7);
            if(v&(1u<<15))octets+=1+((v>>12)&7);
            unsigned cycles=8*octets+((v>>7)&31);
            unsigned div=2*(1+((r[0]>>19)&15));
            /* Provisional 96 MHz input. Completion via virtual time. */
            timer_mod(s->shift,now9()+((int64_t)cycles*div*1000+95)/96);
            s->busy=true;
            v=(v&~1u)|2;
        }
        break;
    case 0xb4:
        if((v&(1u<<30)) && !(r[a/4]&(1u<<30)))s->lock=now9()+10000;
        v&=~(1u<<31);break;
    }
    r[a/4]=v;
    return MEMTX_OK;
}
BUS9(ospi_ops_b,ospi_read_b,ospi_write_b);
static void r5_ospi_b(MachineState *m)
{
    OspiB *s=g_new0(OspiB,1);
    s->shift=timer_new_ns(QEMU_CLOCK_VIRTUAL,ospi_done_b,s);
    memory_region_init_io(&s->bar,OBJECT(m),&ospi_ops_b,s,"r5-ospi",sizeof s->reg);
    memory_region_add_subregion(get_system_memory(),0xf1054000,&s->bar);
    memory_region_init_io(&s->adam,OBJECT(m),&adam_ops_b,s,"r5-adam",0x1000);
    memory_region_add_subregion(get_system_memory(),0xd5010000,&s->adam);
}
