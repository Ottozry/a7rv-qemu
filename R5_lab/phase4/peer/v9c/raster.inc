/* SPDX-License-Identifier: GPL-2.0-only
 * Physical row source and ZPD write port. CP4 25d530..25d562 splits
 * the address (24+10), pitch, line width and count-minus-one. Bits 0/4
 * of 751318 go to 257e34 (start), 257f54 (end) on the installed masks.
 * All actual addresses and dimensions come from the AIF. No task APIs.
 */
typedef struct {
    SlvsB *link;
    FrontB *iif,*zpd;
    QEMUTimer *expose,*end;
    uint32_t addr,bytes,skip,rows,frame,first,ticks,gate;
    uint32_t serial,done,late,declined,held;
    uint8_t pixels[16384];
    bool running;
} RasterB;

/* A reproducible moving optical target in native sensor coordinates.
 * 12-bit linear monochrome for timing/continuity tests. Absolute gain,
 * phase geometry and black level have not been calibrated. */
static inline uint16_t sample_b(unsigned x,unsigned y,unsigned frame)
{
    unsigned u=(x+frame*23)&4095, v=(y+frame*3)&4095;
    unsigned ramp=(u*5+v*3)>>4;
    unsigned bars=((u>>6)^(v>>5))&1;
    unsigned fine=((u>>2)^(v>>2))&1;
    return 96+ramp+bars*1024+fine*384;
}
#include "optics.inc"
static bool active_link_b(SlvsB *l)
{
    for(unsigned i=0;i<2;i++){
        uint32_t *r=l->receiver;
        if(!r[0x6f0/4+i*2] || !r[0x6f4/4+i*2] || now9()<l->change[i])continue;
        for(unsigned j=0;j<4;j++)if(locked_b(l,i,j))return true;
    }
    return false;
}
static bool zpd_armed_b(RasterB *s)
{
    uint32_t *r=s->zpd->slots,*w=s->iif->slots;
    return (r[0xc00/4]&1)&&(r[0xc10/4]&1)&&(r[0x280/4]&1)&&
        (w[0x1b00/4]&1)&&(w[0x1b10/4]&1)&&(w[0x1f00/4]&1)&&(w[0x1f10/4]&1);
}
static bool zpd_extent_b(RasterB *s)
{
    uint32_t *r=s->zpd->slots;
    uint64_t addr=((uint64_t)r[0x298/4]<<24)+r[0x2a0/4];
    uint32_t bytes=r[0x2a4/4],skip=r[0x2a8/4],last=r[0x2ac/4];
    /* Only uncompressed 16-bit single extents and the two CP banks
     * from e52230. Never let a descriptor target MMIO or cross banks. */
    if((r[0x280/4]&0x1807)!=3 || r[0x2a0/4]>0xffffff ||
       !bytes || bytes>sizeof s->pixels || ((addr|bytes|skip)&1) ||
       skip>0x100000 || last>=4096 || r[0x2b4/4] || r[0x2bc/4] || r[0x2c4/4])return false;
    uint64_t end=addr+(uint64_t)(bytes+skip)*last+bytes;
    if(addr<0xf8200000 || end>0xf8400000 || (addr>>20)!=((end-1)>>20))return false;
    s->addr=addr;s->bytes=bytes;s->skip=skip;s->rows=last+1;
    return true;
}

static void zpd_finish_b(void *opaque)
{
    RasterB *s=opaque;
    if(!s->running)return;
    s->running=false;
    uint32_t *r=s->zpd->slots;
    if(s->gate!=s->zpd->zpd_generation){++s->late;return;}
    r[0x284/4]&=~(1u<<31);
    r[0xc10/4]&=~0x10000u;
    if(!(r[0x280/4]&1) ||
       !(r[0xc00/4]&1) || !active_link_b(s->link)){
        ++s->late;
        return;
    }
    uint32_t sig=0;
    for(unsigned row=0;row<s->rows;row++){
        for(unsigned x=0;x<s->bytes/2;x++){
            unsigned v=light_c(x+s->first,row*32,s->frame,s->bytes/2+s->first,s->rows*32);
            s->pixels[2*x]=v;
            s->pixels[2*x+1]=v>>8;
            sig=sig*33+v;
        }
        if(address_space_write(&address_space_memory,s->addr+row*(s->bytes+s->skip),
                        MEMTXATTRS_UNSPECIFIED,s->pixels,s->bytes)!=MEMTX_OK){
            ++s->declined;
            fprintf(stderr,"R5CP9 ZPD bus error dst=%x row=%u\n",s->addr,row);
            return;
        }
    }
    r[0x280/4]&=~1u;
    r[0]|=1u<<4; /* ZpdAif port 1 complete, independent of pre IRQ */
    r[0x904/4]|=16;
    zpd_irq_b(s->zpd);
    if(++s->done<=24 || !(s->done&(s->done-1)))
        fprintf(stderr,"R5CP9 ZPD end frame=%u addr=%x line=%u rows=%u skip=%u sig=%08x n=%u time=%"PRId64"\n",
             s->frame,s->addr,s->bytes,s->rows,s->skip,sig,s->done,now9());
}

static void zpd_start_b(void *opaque)
{
    RasterB *s=opaque;
    uint32_t *r=s->zpd->slots,*w=s->iif->slots;
    if(s->running || !zpd_armed_b(s) || !active_link_b(s->link) ||
       !(w[0x1010/4]&0x10000)){
        if(++s->held<=10)
            fprintf(stderr,"R5CP9 ZPD hold port=%x pre=%x/%x iif=%x/%x/%x/%x vd=%x link=%d busy=%d time=%"PRId64"\n",
                r[0x280/4],r[0xc00/4],r[0xc10/4],w[0x1b00/4],w[0x1b10/4],
                w[0x1f00/4],w[0x1f10/4],w[0x1010/4],active_link_b(s->link),s->running,now9());
        return;
    }
    if(!zpd_extent_b(s)){
        if(++s->declined<=8)
            fprintf(stderr,"R5CP9 ZPD extent rejected %x:%x bytes=%x gap=%x last=%x\n",
                r[0x298/4],r[0x2a0/4],r[0x2a4/4],r[0x2a8/4],r[0x2ac/4]);
        return;
    }
    s->first=r[0xf04/4]&0x3fff;
    s->running=true;s->gate=s->zpd->zpd_generation;
    s->frame=s->iif->sgc.frames;
    r[0x284/4]|=1u<<31;
    r[0xc10/4]=0x10000;
    r[0x904/4]|=1;
    zpd_irq_b(s->zpd);
    if(++s->serial<=24 || !(s->serial&(s->serial-1)))
        fprintf(stderr,"R5CP9 ZPD begin frame=%u mask=%x n=%u time=%"PRId64"\n",
                s->frame,r[0x908/4],s->serial,now9());
    timer_mod(s->end,now9()+sgc_ns_b((uint64_t)s->ticks*s->rows));
}
static void raster_edge_b(void *opaque)
{
    RasterB *s=opaque;
    uint32_t *w=s->iif->slots;
    if(!s->running && (s->zpd->slots[0xc10/4]&1) && (w[0x1010/4]&0x10000)){
        /* The guest provides the line period and front porch. VD and
         * control writes can be just a few ticks apart at startup. */
        s->ticks=((w[0x1b20/4]>>16)&0x3fff)+1;
        unsigned porch=w[0x1b30/4]&0x3fff;
        if(s->ticks>=16 && porch)
            timer_mod(s->expose,now9()+sgc_ns_b((uint64_t)s->ticks*porch));
    }
}
#include "pig.inc"
#ifndef R5_RASTER_TEST
static void raster_vd_c(void *opaque)
{
    RasterB *s=opaque;
    optics_vd_c(s->iif->sgc.frames+1);
    raster_edge_b(opaque);
}
static void r5_raster_b(MachineState *m,DeviceState *dist,SlvsB *link)
{
    RasterB *s=g_new0(RasterB,1);
    optics_init_c();
    s->iif=capture_iif_b;
    s->zpd=capture_zpd_b;
    s->link=link;
    s->zpd->zpd_irq=qdev_get_gpio_in(dist,162-32);
    s->expose=timer_new_ns(QEMU_CLOCK_VIRTUAL,zpd_start_b,s);
    s->end=timer_new_ns(QEMU_CLOCK_VIRTUAL,zpd_finish_b,s);
    s->zpd->arm=raster_edge_b;
    s->zpd->opaque=s;
    s->iif->sgc.vd=raster_vd_c;
    s->iif->sgc.opaque=s;
    pig_init_b(s,dist);
}
#endif
