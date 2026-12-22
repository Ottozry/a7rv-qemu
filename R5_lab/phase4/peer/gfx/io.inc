/* SPDX-License-Identifier: GPL-2.0-or-later
 * First observe the driver probes under the same zero-read behavior as virt.
 * No DMA, interrupts, guest writes, or host I/O beyond the log. */
typedef struct R5IO {
    MemoryRegion mr;
    uint64_t n[2][3072];
    FILE *log;
} R5IO;
static uint64_t r5_io_read(void *opaque,hwaddr off,unsigned size){
    R5IO *s=opaque;
    if(off<0x3000 && ++s->n[0][off>>2]<=4)
        fprintf(s->log,"IO R %03x %u\n",(unsigned)off,size);
    return 0;
}
static void r5_io_write(void *opaque,hwaddr off,uint64_t val,unsigned size){
    R5IO *s=opaque;
    if(off<0x3000 && ++s->n[1][off>>2]<=120)
        fprintf(s->log,"IO W %03x %u %08x\n",(unsigned)off,size,(unsigned)val);
}
static const MemoryRegionOps r5_io_ops={
    .read=r5_io_read,.write=r5_io_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=4},
};
static void r5_io_install(MemoryRegion *sysmem,Object *owner){
    if(!r5_gfx)return;
    R5IO *s=g_new0(R5IO,1);
    s->log=r5_gfx->trace;
    memory_region_init_io(&s->mr,owner,&r5_io_ops,s,"r5-lcd-observer",0x3000);
    memory_region_add_subregion_overlap(sysmem,0xf1055000,&s->mr,3);
}
