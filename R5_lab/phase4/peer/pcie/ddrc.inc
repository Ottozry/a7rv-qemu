/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "ddrc.h"
typedef struct {
    MemoryRegion io;
    R5Ddr controller[4];
    unsigned rejected;
} R5DdrBlock;

static MemTxResult r5_ddr_read(void *opaque,hwaddr off,uint64_t *v,unsigned size,MemTxAttrs attrs)
{
    R5DdrBlock *block=opaque;
    unsigned id=off>>12;
    uint32_t word=0;
    *v=0;
    if(id<4 && size==4 && r5_ddr_get(&block->controller[id],off&4095,&word,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL))){
        R5Ddr *s=block->controller+id;
        *v=word;
        if((off&4095)==0x44c && word==R5_DDRC_DONE && s->completed<=8)
            fprintf(stderr,"\nR5_DDR_DONE unit=%u lane=%u mode=%x cmd=%x n=%u\n",
                    id,s->selected,s->mode[s->selected],s->command,s->completed);
        return MEMTX_OK;
    }
    if(++block->rejected<=12)fprintf(stderr,"\nR5_DDR_REJECT read=%x size=%u\n",(unsigned)off,size);
    return MEMTX_DECODE_ERROR;
}

static MemTxResult r5_ddr_write(void *opaque,hwaddr off,uint64_t v,unsigned size,MemTxAttrs attrs)
{
    R5DdrBlock *block=opaque;
    unsigned id=off>>12;
    if(id<4 && size==4 && r5_ddr_put(&block->controller[id],off&4095,v,
                                    qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)))return MEMTX_OK;
    if(++block->rejected<=12)
        fprintf(stderr,"\nR5_DDR_REJECT write=%x size=%u value=%x\n",(unsigned)off,size,(unsigned)v);
    return MEMTX_DECODE_ERROR;
}
static const MemoryRegionOps r5_ddr_ops={
    .read_with_attrs=r5_ddr_read,.write_with_attrs=r5_ddr_write,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=4,.max_access_size=4},
    .impl={.min_access_size=4,.max_access_size=4},
};
static void r5_ddr_wire(Object *owner,MemoryRegion *sysmem){
    R5DdrBlock *b=g_new0(R5DdrBlock,1);
    memory_region_init_io(&b->io,owner,&r5_ddr_ops,b,"r5-ddr-controllers",0x4000);
    memory_region_add_subregion_overlap(sysmem,R5_DDRC_BASE,&b->io,5);
}
