/* SPDX-License-Identifier: GPL-2.0-or-later
 * Experimental GPE0 MMIO for a disposable 4-core virt machine.
 * No device passthrough, no CPU state changes, no edits to guest memory. */
#include "qemu/timer.h"

typedef struct R5Gfx {
    MemoryRegion mr;
    uint32_t regs[1024];
    uint64_t reads[1024], writes[1024];
    FILE *trace;
    uint64_t n;
    unsigned depth[2];
    QEMUTimer *drain;
} R5Gfx;

static R5Gfx *r5_gfx;
static void r5_finish(void) {
    R5Gfx *g=r5_gfx;
    if (!g) return;
    for (unsigned i=0;i<1024;i++) {
        if (g->reads[i]||g->writes[i])
            fprintf(g->trace,"COUNT %03x %"PRIu64" %"PRIu64"\n",4*i,g->reads[i],g->writes[i]);
    }
    fprintf(g->trace,"END %"PRIu64"\n",g->n);
    fclose(g->trace);
}
static void r5_gfx_drain(void *opaque) {
    R5Gfx *g=opaque;
    g->depth[0]=g->depth[1]=0;
}
static uint64_t r5_gfx_read(void *opaque, hwaddr addr, unsigned size) {
    R5Gfx *g=opaque;
    unsigned idx=(addr>>2)&1023;
    uint32_t v=g->regs[idx];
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
        if (g->depth[slot]<64) ++g->depth[slot];
        else fprintf(g->trace,"OVERFLOW %u\n",slot);
        if (!timer_pending(g->drain))
            timer_mod(g->drain,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
    } else if (addr!=0x14) g->regs[idx]=v;
}
static const MemoryRegionOps r5_gfx_ops={
    .read=r5_gfx_read,.write=r5_gfx_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4,.unaligned=false},
    .impl={.min_access_size=4,.max_access_size=4},
};
static void r5_gfx_install(MemoryRegion *sysmem, Object *owner) {
    const char *file=g_getenv("R5_GFX_TRACE");
    if (!file) return;
    R5Gfx *g=g_new0(R5Gfx,1);
    g->trace=fopen(file,"w");
    if (!g->trace) { perror("gfx trace"); exit(1); }
    setvbuf(g->trace,NULL,_IOLBF,0);
    fprintf(g->trace,"R5_GFX 0xf3090000 4096 observe\n");
    g->drain=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_gfx_drain,g);
    memory_region_init_io(&g->mr,owner,&r5_gfx_ops,g,"r5-gpe0",0x1000);
    memory_region_add_subregion_overlap(sysmem,0xf3090000,&g->mr,3);
    r5_gfx=g;
    atexit(r5_finish);
}
