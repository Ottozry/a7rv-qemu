/* SPDX-License-Identifier: GPL-2.0-only
 * R5 virtual CP. Timer reset/restart sequence observed at 0x609cf8,
 * 0x609db4 and 0x609e04. Clock rate is an estimate following the A7C II
 * hardware notes. Unknown registers return a bus error. */
#include "../pcie/image_clock.h"
typedef struct {
    MemoryRegion sys,wdt;
    MemoryRegion video,sync;
    uint32_t signal[0x140c/4];
    R5ImageClock pll[5];
    uint32_t mux[4],tune[3],divcfg[12],imclk[256],mode[19],select;
    uint32_t clock[9],reset[6],gate,control,range,count,kicks;
    int64_t stamp;
    QEMUTimer *expire;
    DeviceState *tw[5],*dma[2];
    QEMUTimer *scaling;
    uint32_t dfs[5];
    bool prepared,latched;
} R5System9;
static inline int64_t now9(void){return qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);}
static void reload9(R5System9 *s,unsigned range)
{
    s->count=1U<<(16+(range&15));
    s->stamp=now9();
    timer_mod(s->expire,s->stamp+250LL*s->count);
}
static void expired9(void *opaque)
{
    R5System9 *s=opaque;
    if(s->control&1){
        /* Debug stop is handled by the host so evidence survives. */
        fprintf(stderr,"R5CP9 WDT EXPIRED kicks=%u time=%"PRId64"\n",s->kicks,now9());
        s->count=0;
    }
}
static MemTxResult watch_read9(void *opaque,hwaddr reg,uint64_t *value,unsigned width,MemTxAttrs attrs)
{
    R5System9 *s=opaque;
    if(width!=4 || s->reset[4]&(1<<18))return MEMTX_ERROR;
    switch(reg){
    case 0:*value=s->control;break;
    case 4:*value=s->range;break;
    case 8:*value=MAX(0LL,(int64_t)s->count-(now9()-s->stamp)/250);break;
    case 16:case 20:*value=0;break; /* supported mode uses reset, no IRQ */
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static MemTxResult watch_write9(void *opaque,hwaddr reg,uint64_t value,unsigned width,MemTxAttrs attrs)
{
    R5System9 *s=opaque;
    if(width!=4 || s->reset[4]&(1<<18))return MEMTX_ERROR;
    switch(reg){
    case 0:
        if(value>1)return MEMTX_ERROR;
        if(value && !s->control)reload9(s,s->range>>4);
        s->control|=value;
        break;
    case 4:
        if(value>255)return MEMTX_ERROR;
        s->range=value;
        break;
    case 12:
        if(value!=0x76)return MEMTX_ERROR;
        if(s->control){
            reload9(s,s->range);
            s->kicks++;
            if(!(s->kicks&(s->kicks-1)))
                fprintf(stderr,"R5CP9 WDT feed=%u top=%u time=%"PRId64"\n",s->kicks,s->range&15,now9());
        }
        break;
    default:return MEMTX_ERROR;
    }
    return MEMTX_OK;
}
static uint32_t *latch9(R5System9 *s,hwaddr addr)
{
    if(addr<0x90)return s->clock+(addr>>4);
    if(addr>=0x200 && addr<0x240)return s->mux+((addr-0x200)>>4);
    if(addr>=0x300 && addr<0x360)return s->reset+((addr-0x300)>>4);
    if(addr==0x3a0)return &s->gate;
    return NULL;
}
static void dfs_complete9(void *opaque)
{
    R5System9 *s=opaque;
    s->dfs[4]=s->dfs[3]&255;
    s->dfs[0]=1;
}
static MemTxResult dfs9(R5System9 *s,hwaddr addr,uint32_t x)
{
    /* Handshaked DFS selection only. The board clock is not calibrated. */
    if(s->dfs[4]&0x100)return MEMTX_ERROR;
    if(addr==0xf4c && x==0x101)s->dfs[1]=x;
    else if(!s->dfs[1])return MEMTX_ERROR;
    else if(addr==0xf48 && x==0x101){
        s->dfs[0]=x;s->prepared=true;s->latched=false;
    }else if(addr==0xf54 && s->prepared && (x&~0x100U)<=6){
        s->dfs[3]=x;s->latched=true;
    }else if(addr==0xf50 && x==1 && s->latched && s->prepared){
        s->dfs[2]=x;s->dfs[4]|=0x100;
        s->latched=s->prepared=false;
        timer_mod(s->scaling,now9()+1000);
    }else return MEMTX_ERROR;
    return MEMTX_OK;
}
static MemTxResult sys_read9(void *opaque,hwaddr addr,uint64_t *value,unsigned width,MemTxAttrs attrs)
{
    R5System9 *s=opaque;
    if(width!=4 || (addr&3))return MEMTX_ERROR;
    if(addr>=0x100 && addr<=0x110){
        *value=r5_clock_read(&s->pll[(addr-0x100)/4],now9());
        return MEMTX_OK;
    }
    if(addr>=0x150 && addr<=0x158){
        *value=s->tune[(addr-0x150)/4];
        return MEMTX_OK;
    }
    /* 4.00 +b3ce00..+b3cea4 call the whole-word posted-write routine
       +b39f9a. These are not SET/CLR aliases. No rate is inferred. */
    if(addr>=0x11c && addr<=0x148){
        *value=s->divcfg[(addr-0x11c)/4];
        return MEMTX_OK;
    }
    if(width==4 && addr>=0xf48 && addr<=0xf58 && !(addr&3)){
        *value=s->dfs[(addr-0xf48)>>2];
        return MEMTX_OK;
    }
    uint32_t *l=latch9(s,addr);
    /* CP +b3a062 and +b3a07e perform a drain read of SET or CLR.
       The result is discarded after a barrier. */
    if(!l || (addr&15)>8)return MEMTX_ERROR;
    *value=*l;
    return MEMTX_OK;
}
static MemTxResult sys_write9(void *opaque,hwaddr addr,uint64_t value,unsigned width,MemTxAttrs attrs)
{
    R5System9 *s=opaque;
    if(width!=4 || (addr&3))return MEMTX_ERROR;
    if(addr>=0x100 && addr<=0x110){
        r5_clock_write(&s->pll[(addr-0x100)/4],value,now9());
        return MEMTX_OK;
    }
    if(addr>=0x150 && addr<=0x158){
        s->tune[(addr-0x150)/4]=value;
        return MEMTX_OK;
    }
    if(addr>=0x11c && addr<=0x148){
        s->divcfg[(addr-0x11c)/4]=value;
        return MEMTX_OK;
    }
    if(width==4 && addr>=0xf48 && addr<=0xf58)return dfs9(s,addr,value);
    uint32_t *l=latch9(s,addr);
    if(!l || width!=4)return MEMTX_ERROR;
    uint32_t old=*l;
    switch(addr&15){
    case 0:*l=value;break;
    case 4:*l|=value;break;
    case 8:*l&=~value;break;
    default:return MEMTX_ERROR;
    }
    if(l==&s->reset[4]&&(*l&(1<<18))){
        timer_del(s->expire);
        s->control=s->range=s->count=s->kicks=0;
    }
    if(l==&s->reset[5]){
        for(unsigned i=0;i<5;i++)if(s->tw[i]&&((*l&~old)&(1u<<(24+i))))
            device_cold_reset(s->tw[i]);
    }
    if(l==&s->reset[3]){
        for(unsigned i=0;i<2;i++)if(s->dma[i]&&((*l&~old)&(1u<<(14+i))))
            device_cold_reset(s->dma[i]);
    }
    return MEMTX_OK;
}
#define BUS9(name,read9,write9) static const MemoryRegionOps name={ \
    .read_with_attrs=read9, .write_with_attrs=write9, .endianness=DEVICE_LITTLE_ENDIAN, \
    .valid={.min_access_size=4,.max_access_size=4}, \
    .impl={.min_access_size=4,.max_access_size=4} }
BUS9(sys_ops9,sys_read9,sys_write9);
BUS9(watch_ops9,watch_read9,watch_write9);
/* CP +b39fae through +b3a052 access the video clock tree with posted
 * DATA/SET/CLR. Only expose these latches and the mux configuration.
 * No image completion, light meter value, active frame or IRQ is inferred. */
static uint32_t *video_reg9(R5System9 *s,hwaddr a)
{
    if(a<0x1000 && (a&15)<=8)return &s->imclk[a/16];
    if(a==0x8000 || (a>=0x8020 && a<=0x8048))return &s->mode[(a-0x8000)/4];
    if(a==0x5000)return &s->select;
    return NULL;
}
static MemTxResult vid_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    uint32_t *x=video_reg9(o,a);
    if(!x||n!=4||(a&3))return MEMTX_ERROR;
    *v=*x;return MEMTX_OK;
}
static MemTxResult vid_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    uint32_t *x=video_reg9(o,a);
    if(!x||n!=4||(a&3))return MEMTX_ERROR;
    if(a>=0x1000 || !(a&15))*x=v;
    else if((a&15)==4)*x|=v;
    else *x&=~v;
    return MEMTX_OK;
}
BUS9(vid_ops9,vid_read9,vid_write9);
/* Signal timing. CP +e5aaf0 lists the banks. Restrict the model to
 * configuration latches used by the clock driver (+b5b8da..+b61376).
 * No external sync source is connected. Do not synthesize frame events. */
static bool signal_config9(hwaddr a)
{
    return (a<=0x14 || (a>=0x28 && a<=0x34) ||
            (a>=0x100 && a<=0x258) || (a>=0x400 && a<=0x408) ||
            (a>=0x800 && a<=0xaa4) || a==0x1000 || a==0x1004 ||
            (a>=0x1010 && a<=0x1018) || (a>=0x1400 && a<=0x1408));
}
static MemTxResult sync_read9(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    R5System9 *s=o;
    if(n!=4 || (a&3) || !signal_config9(a))return MEMTX_ERROR;
    *v=s->signal[a/4];
    return MEMTX_OK;
}
static MemTxResult sync_write9(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    R5System9 *s=o;
    if(n!=4 || (a&3) || !signal_config9(a))return MEMTX_ERROR;
    if(a==0x1000)v&=3;
    if(a==0x1004)v&=1;
    if(a==0x1408)s->signal[a/4]&=~v;
    else s->signal[a/4]=v;
    if(a>=0x1010 && a<=0x1018)
        fprintf(stderr,"R5CP9 signal counter=%u limit=%"PRIu64" time=%"PRId64"\n",
                (unsigned)((a-0x1010)/4),v,now9());
    return MEMTX_OK;
}
BUS9(sync_ops9,sync_read9,sync_write9);
static R5System9 *r5_cp_system(MachineState *m,DeviceState *dist)
{
    R5System9 *s=g_new0(R5System9,1);
    s->expire=timer_new_ns(QEMU_CLOCK_VIRTUAL,expired9,s);
    s->scaling=timer_new_ns(QEMU_CLOCK_VIRTUAL,dfs_complete9,s);
    memory_region_init_io(&s->sys,OBJECT(m),&sys_ops9,s,"r5-cp-scu",4096);
    memory_region_add_subregion(get_system_memory(),0xf1388000,&s->sys);
    memory_region_init_io(&s->wdt,OBJECT(m),&watch_ops9,s,"r5-cp-wdt",4096);
    memory_region_add_subregion(get_system_memory(),0xf1052000,&s->wdt);
    memory_region_init_io(&s->video,OBJECT(m),&vid_ops9,s,"r5-video-clock",0x9000);
    memory_region_add_subregion(get_system_memory(),0xf5400000,&s->video);
    memory_region_init_io(&s->sync,OBJECT(m),&sync_ops9,s,"r5-signal-timing",0x140c);
    memory_region_add_subregion(get_system_memory(),0xf5410000,&s->sync);
    return s;
}
