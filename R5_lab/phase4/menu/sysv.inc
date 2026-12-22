/* SPDX-License-Identifier: GPL-2.0-or-later
 * Experimental video timing source. No generated pixel data or CP acknowledgements.
 * Rate is a test setting. Only an enabled source can raise its IRQ.
 */
typedef struct R5Video {
    MemoryRegion mr;
    QEMUTimer *timer;
    uint32_t reg[1024];
    uint64_t r[1024], w[1024],ticks,edges;
    int64_t period;
    FILE *trace;
    qemu_irq irq;
    bool high;
} R5Video;
static R5Video *r5_video;
static void r5_video_irq(R5Video *v) {
    bool up=!!(v->reg[0]&v->reg[2]&0x100u);
    if (up!=v->high) {
        v->high=up;
        if (up) v->edges++;
        if (v->edges<10) fprintf(v->trace,"EDGE %d tick=%"PRIu64"\n",up,v->ticks);
        qemu_set_irq(v->irq,up);
    }
}
static void r5_video_tick(void *opaque) {
    R5Video *v=opaque;
    ++v->ticks;
    v->reg[0]|=0x100;
    r5_video_irq(v);
    timer_mod(v->timer,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+v->period);
}
static uint64_t r5_video_read(void *opaque,hwaddr addr,unsigned size) {
    R5Video *v=opaque;
    unsigned idx=(addr>>2)&1023;
    uint32_t val=v->reg[idx];
    if (v->period && addr==0x108) val=(uint32_t)v->ticks;
    if (v->period && addr==0x10c) val=(uint32_t)(v->ticks>>32);
    if (++v->r[idx]<=2) fprintf(v->trace,"R %03x %u %08x\n",(unsigned)addr,size,val);
    return val;
}
static void r5_video_write(void *opaque,hwaddr addr,uint64_t value,unsigned size) {
    R5Video *v=opaque;
    unsigned idx=(addr>>2)&1023;
    if (++v->w[idx]<=6) fprintf(v->trace,"W %03x %u %08x\n",(unsigned)addr,size,(uint32_t)value);
    if (!addr) v->reg[0]&=~(uint32_t)value;
    else v->reg[idx]=(uint32_t)value;
    if (!addr || addr==8) r5_video_irq(v);
}
static const MemoryRegionOps r5_video_ops={
    .read=r5_video_read,.write=r5_video_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4,.unaligned=false},
    .impl={.min_access_size=4,.max_access_size=4}
};
static void r5_video_end(void) {
    R5Video *v=r5_video;
    for (unsigned i=0;i<1024;i++) if (v->r[i]||v->w[i])
        fprintf(v->trace,"COUNT %03x %"PRIu64" %"PRIu64"\n",4*i,v->r[i],v->w[i]);
    fprintf(v->trace,"END ticks=%"PRIu64" edges=%"PRIu64"\n",v->ticks,v->edges);
    fclose(v->trace);
}
static void r5_video_install(MemoryRegion *sysmem,Object *owner,qemu_irq irq) {
    const char *path=g_getenv("R5_VIDEO_TRACE");
    if (!path) return;
    R5Video *v=g_new0(R5Video,1);
    v->trace=fopen(path,"w");
    if (!v->trace) {perror("video trace");exit(1);}
    setvbuf(v->trace,NULL,_IOLBF,0);
    v->irq=irq;
    if (g_getenv("R5_VIDEO_EXPERIMENT")) {
        v->period=16666667;
        v->timer=timer_new_ns(QEMU_CLOCK_VIRTUAL,r5_video_tick,v);
        timer_mod(v->timer,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+v->period);
    }
    fprintf(v->trace,"R5_VIDEO 0xf3402000 period_ns=%"PRId64" spi=37\n",v->period);
    memory_region_init_io(&v->mr,owner,&r5_video_ops,v,"r5-video-timing",0x1000);
    memory_region_add_subregion_overlap(sysmem,0xf3402000,&v->mr,3);
    r5_video=v;
    atexit(r5_video_end);
}
