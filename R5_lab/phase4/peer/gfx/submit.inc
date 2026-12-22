/* SPDX-License-Identifier: GPL-2.0-or-later */
static int r5_pixels_rw(void *ctx,uint32_t addr,void *pixels,size_t n,int write){
    R5Gfx *g=ctx;
    R5Cmf *m=&g->cm;
    if(!r5_region(addr,n,write))return 1;
    if(write){
        if(addr<m->base+1024 && (uint64_t)addr+n>m->base)return 1;
        if(addr<R5_LO)return address_space_write(&address_space_memory,R5_BUS_BASE+addr,
                            MEMTXATTRS_UNSPECIFIED,pixels,n)!=MEMTX_OK;
        return r5_bus_write(addr,pixels,n);
    }
    return address_space_read(&address_space_memory,R5_BUS_BASE+addr,
                        MEMTXATTRS_UNSPECIFIED,pixels,n)!=MEMTX_OK;
}
#if defined(R5_CAPTURE_BATCH) && !defined(R5_SCREEN)
static QEMUTimer *r5_present;
static void r5_capture(void *opaque){
    R5Gfx *g=opaque;
    if(g->cm.dirty)r5_frame(g);
    g->cm.dirty=0;
}
static void r5_plan_capture(R5Gfx *g){
    if(!r5_present)r5_present=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_capture,g);
    if(!timer_pending(r5_present))timer_mod(r5_present,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+90000000);
}
#endif
static int r5_paint(void *ctx,const R5Paint *p,unsigned op){
    R5Gfx *g=ctx;
    R5Cmf *m=&g->cm;
    R5Plane d=p->dst,s=p->src;
    int rc=r5_raster(p,r5_pixels_rw,g);
    if(rc || m->draws<1200 || !(m->draws&255))
        fprintf(g->trace,"DRAW n=%u op=%02x dst=%08x xy=%u,%u wh=%ux%u pitch=%u depth=%u src=%08x uv=%u,%u pitch=%u depth=%u mix=%u/%08x rgba=%08x rc=%d\n",
           m->draws,op,d.addr,d.x,d.y,p->width,p->height,d.pitch,d.depth,s.addr,s.x,s.y,
           s.pitch,s.depth,p->mix.mode,p->mix.fac,p->rgba,rc);
    if(rc)return rc;
    ++m->draws;
    if(d.depth==2 && d.pitch==640){
        if(p->width==640 && p->height==480 && !d.x && !d.y){
#ifdef R5_SCREEN
            /* A7RV: both full clears precede partial redraws. Keep both
             * framebuffer bases, as later commands can point inside one. */
            if(!m->screen[0])m->screen[0]=d.addr;
            else if(d.addr!=m->screen[0])m->screen[1]=d.addr;
#endif
            m->surface=d.addr;
            m->width=m->stride=640;
            m->height=480;
        }
#ifdef R5_SCREEN
        for(unsigned i=0;i<2;i++){
            uint32_t base=m->screen[i];
            if(base && d.addr>=base &&
               r5_addr(d,d.x+p->width,d.y+p->height-1)<=(uint64_t)base+614400){
                m->surface=base;
                m->dirty=1;
                break;
            }
        }
#else
        if(m->surface && d.addr>=m->surface && d.addr<m->surface+614400)m->dirty=1;
#endif
    }
    return 0;
}
static void r5_draw_failure(R5Gfx *g){
    const unsigned regs[]={0x20,0x21,0x461,0x462,0x463,0x464,0x474,0x730,0x740,
        0x741,0x760,0x770,0x772,0x773,0x774,0xb00,0xb01,0xb02,0xb07,0xb10,0xb11,0xb12,0xb13,0xb14};
    fprintf(g->trace,"PE_STOP");
    for(unsigned j=0;j<G_N_ELEMENTS(regs);j++)
        fprintf(g->trace," %x=%x",regs[j],g->engine.pe[regs[j]]);
    fprintf(g->trace," clip=%x/%x/%x\n",g->engine.sp[1],g->engine.sp[3],g->engine.sp[4]);
}
