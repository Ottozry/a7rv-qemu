/* SPDX-License-Identifier: GPL-2.0-only
 * CP-local physical DMA for the IDT profile. No AP aliases or MMIO.
 * Both DMA slots and program addresses originate in the CP driver.
 */
#include "irq/idt_grid.h"
static IdtB *image_idt_c;
static IdtGridC grid_c;
/* The PIG scan and the IDT command engine have distinct clocks.
 * A completed scan remains available for one subsequent GO, including
 * when the next VD has no new image. Never route by VD parity or TCB. */
static IdtGridC integrating_c;
static uint16_t grid_input_c[904][1568];
static uint16_t idt_pixel_c(unsigned x,unsigned y,unsigned frame,unsigned w,unsigned h)
{
    if(frame!=grid_c.frame || w!=grid_c.width || h!=grid_c.height ||
       x>=1568 || y>=904)return 4096; /* invalidate the DMA */
    return grid_input_c[y][x];
}
static void idt_collect_c(unsigned frame,const uint32_t *l2,size_t words)
{
    integrating_c=grid_c;
    if(!idt_grid_begin_c(&integrating_c,frame,l2,words) ||
        integrating_c.width>1568 || integrating_c.height>904)
        integrating_c.active=false;
}
static void idt_snapshot_c(unsigned frame,IdtGridLightC light)
{
    IdtB *s=image_idt_c;
    IdtGridC *g=&integrating_c;
    if(!s || !g->loaded || !g->active || frame!=g->frame ||
       !idt_grid_enabled_c(s->reg) || g->program!=s->reg[0x30/4])return;
    if(grid_c.active)
        fprintf(stderr,"R5CP9 IDT superseded frame=%u next=%u time=%"PRId64"\n",grid_c.frame,frame,now9());
    for(unsigned y=0;y<g->height;y++)
        for(unsigned x=0;x<g->width;x++)
            grid_input_c[y][x]=light(x,y,frame,g->width,g->height);
    grid_c=*g;
    g->active=false;
    fprintf(stderr,"R5CP9 IDT captured frame=%u time=%"PRId64" host_us=%"PRId64"\n",
            frame,now9(),g_get_monotonic_time());
}
static bool idt_local_read_c(void *opaque,uint32_t addr,uint8_t *p,size_t n)
{
    return (uint64_t)addr+n<=0x40000000ull &&
        address_space_read(&address_space_memory,addr,MEMTXATTRS_UNSPECIFIED,p,n)==MEMTX_OK;
}
static bool idt_local_write_c(void *opaque,uint32_t addr,const uint8_t *p,size_t n)
{
    if(addr<0x30000000 || (uint64_t)addr+n>0x40000000ull || n!=IDT_GRID_BYTES_C)return false;
    if(address_space_write(&address_space_memory,addr,MEMTXATTRS_UNSPECIFIED,p,n)!=MEMTX_OK)
        return false;
    uint64_t total=0;
    uint32_t hash=0,samples=0;
    for(unsigned i=0;i<n;i+=12){
        uint32_t v=idt_grid_le_c(p+i+4);
        hash=hash*33+v;
        total+=v;
        samples+=idt_grid_le_c(p+i)&65535;
    }
    fprintf(stderr,"R5CP9 GRID dma=%08x frame=%u cols=%u rows=%u n=%u total=%"PRIu64" hash=%08x time=%"PRId64" us=%"PRId64"\n",
            addr,grid_c.frame,grid_c.width,grid_c.height,samples,total,hash,now9(),g_get_monotonic_time());
    return true;
}
static void idt_bell_c(IdtB *s,unsigned cmd)
{
    bool ok=idt_grid_request_c(&grid_c,s->reg,G_N_ELEMENTS(s->reg),cmd,idt_local_read_c,NULL);
    if(cmd==1)integrating_c.active=false;
    if(s->commands<=16 || cmd==4 || (!ok && !(s->commands&31)))
        fprintf(stderr,"R5CP9 GRID cmd=%u ok=%u loaded=%u active=%u cfg=%x,%x,%x,%x,%x,%x,%x,%x time=%"PRId64"\n",
                cmd,ok,grid_c.loaded,grid_c.active,s->reg[0],s->reg[1],s->reg[0x60/4],
                s->reg[0x110/4],s->reg[0x310/4],s->reg[0x30/4],
                s->reg[0x109c/4],s->reg[0x17dc/4],now9());
    if(cmd!=4 || !ok || !grid_c.pending)return;
    unsigned frame=grid_c.frame;
    bool done=idt_grid_finish_c(&grid_c,s->reg,G_N_ELEMENTS(s->reg),frame,idt_pixel_c,
                     idt_local_read_c,idt_local_write_c,NULL);
    fprintf(stderr,"R5CP9 GRID done=%u frame=%u status=%x time=%"PRId64"\n",
                done,frame,s->reg[IDT_GRID_STATUS_C],now9());
}
