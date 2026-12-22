/* SPDX-License-Identifier: GPL-2.0-or-later
 * Experimental GPE0 MMIO for a disposable 4-core virt machine.
 * No device passthrough, no CPU state changes, no edits to guest memory. */
#include "qemu/timer.h"
#include "pe.h"

typedef struct R5Gfx {
    MemoryRegion mr;
    uint32_t regs[1024];
    uint64_t reads[1024], writes[1024];
    FILE *trace;
    uint64_t n;
    unsigned depth[2];
    QEMUTimer *drain;
    R5Engine engine;
    qemu_irq irq;
    unsigned level;
} R5Gfx;

static R5Gfx *r5_gfx;
static void r5_signal(R5Gfx *g) {
    R5Engine *e=&g->engine;
    unsigned next=r5_level(e);
    if (next!=g->level) {
        g->level=next;
        fprintf(g->trace,"IRQ %u enable=%08x status=%08x\n",next,e->enable,e->status);
        qemu_set_irq(g->irq,next);
    }
}
static void r5_finish(void) {
    R5Gfx *g=r5_gfx;
    if (!g) return;
    for (unsigned i=0;i<1024;i++) {
        if (g->reads[i]||g->writes[i])
            fprintf(g->trace,"COUNT %03x %"PRIu64" %"PRIu64"\n",4*i,g->reads[i],g->writes[i]);
    }
    R5Engine *e=&g->engine;
    fprintf(g->trace,"PE committed=%u syncs=%u fault=%u phase=%u status=%08x\n",
            e->committed,e->syncs,e->fault,e->phase,e->status);
#ifdef R5_SP
    fprintf(g->trace,"SP committed=%u syncs=%u phase=%u\n",e->swrites,e->ssyncs,e->sphase);
#endif
    fprintf(g->trace,"END %"PRIu64"\n",g->n);
    fclose(g->trace);
}
static void r5_gfx_drain(void *opaque) {
    R5Gfx *g=opaque;
    g->depth[0]=g->depth[1]=0;
    r5_engine_drain(&g->engine);
    r5_signal(g);
}
static uint64_t r5_gfx_read(void *opaque, hwaddr addr, unsigned size) {
    R5Gfx *g=opaque;
    unsigned idx=(addr>>2)&1023;
    uint32_t v=g->regs[idx];
    if (addr==0x14) v=g->engine.status;
    if (addr==0 || addr==0x60) v=64-g->depth[addr!=0];
    if (++g->reads[idx]<=3) fprintf(g->trace,"R %03x %u %08x\n",(unsigned)addr,size,v);
    return v;
}
static void r5_gfx_write(void *opaque, hwaddr addr, uint64_t value, unsigned size) {
    R5Gfx *g=opaque;
    unsigned idx=(addr>>2)&1023;
    uint32_t v=(uint32_t)value;
    g->writes[idx]++;
    if (++g->n<=8192) fprintf(g->trace,"W %03x %u %08x\n",(unsigned)addr,size,v);
    if (addr==0 || addr==0x60) {
        unsigned slot=addr!=0;
        if (g->depth[slot]<64) {
            ++g->depth[slot];
            if (!slot) r5_cword(&g->engine,v);
#ifdef R5_SP
            else r5_sword(&g->engine,v);
#endif
        } else {
            g->engine.fault=3;
            fprintf(g->trace,"OVERFLOW %u\n",slot);
        }
        if (!timer_pending(g->drain))
            timer_mod(g->drain,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
    } else if (addr==0x10) {
        g->engine.status &= ~v;
        r5_signal(g);
    } else if (addr==0x0c) {
        g->regs[idx]=g->engine.enable=v;
        r5_signal(g);
    } else if (addr!=0x14) {
#ifdef R5_SHORT
        /* R5 trace switches 7->6 immediately before consecutive two-word packets.
         * This is an experimental framing hypothesis, not a complete register spec. */
        if (addr==0x18 && !g->engine.phase && (v==7 || v==6)) {
            g->engine.compact=(v==6);
            fprintf(g->trace,"COMPACT %u\n",g->engine.compact);
        }
#endif
        g->regs[idx]=v;
    }
}
static const MemoryRegionOps r5_gfx_ops={
    .read=r5_gfx_read,.write=r5_gfx_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4,.unaligned=false},
    .impl={.min_access_size=4,.max_access_size=4},
};
static void r5_gfx_install(MemoryRegion *sysmem, Object *owner, qemu_irq irq) {
    const char *file=g_getenv("R5_GFX_TRACE");
    if (!file) return;
    R5Gfx *g=g_new0(R5Gfx,1);
    g->trace=fopen(file,"w");
    if (!g->trace) { perror("gfx trace"); exit(1); }
    setvbuf(g->trace,NULL,_IOLBF,0);
    g->irq=irq;
#ifdef R5_SP
    fprintf(g->trace,"R5_GFX 0xf3090000 4096 pe+sp spi=22\n");
#else
    fprintf(g->trace,"R5_GFX 0xf3090000 4096 pe spi=22\n");
#endif
    g->drain=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_gfx_drain,g);
    memory_region_init_io(&g->mr,owner,&r5_gfx_ops,g,"r5-gpe0",0x1000);
    memory_region_add_subregion_overlap(sysmem,0xf3090000,&g->mr,3);
    r5_gfx=g;
    atexit(r5_finish);
}
