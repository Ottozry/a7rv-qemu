/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 bb:f6f6..f710 initializes the endpoint at 019493e4.
 * Element size selector 0 -> e6abf4 -> 11839fc -> bcab84 / bcab8a.
 * bcaa80..bcaaa0 indexes 8-bit values with a 4-byte stride.
 * Only the low byte exists. No fabricated busy edges or frame output.
 * 0x190 is the logical bound from the descriptor, not PCI DMA space.
 */
typedef struct {
    MemoryRegion bar;
    uint8_t value[0x190];
    uint32_t reads,writes;
} StrideB;
static MemTxResult stride_read_b(void *opaque,hwaddr a,uint64_t *v,
                                 unsigned n,MemTxAttrs attrs)
{
    StrideB *s=opaque;
    if(n!=1 || (a&3) || a/4>=G_N_ELEMENTS(s->value))return MEMTX_ERROR;
    *v=s->value[a/4];
    if(++s->reads<=4)fprintf(stderr,"R5CP9 byte read index=%x v=%x\n",
                              (unsigned)a/4,(unsigned)*v);
    return MEMTX_OK;
}
static MemTxResult stride_write_b(void *opaque,hwaddr a,uint64_t v,
                                  unsigned n,MemTxAttrs attrs)
{
    StrideB *s=opaque;
    if(n!=1 || (a&3) || a/4>=G_N_ELEMENTS(s->value))return MEMTX_ERROR;
    s->value[a/4]=v;
    if(++s->writes<=4)fprintf(stderr,"R5CP9 byte store index=%x v=%x\n",
                               (unsigned)a/4,(unsigned)v);
    return MEMTX_OK;
}
static const MemoryRegionOps stride_ops_b={
    .read_with_attrs=stride_read_b,.write_with_attrs=stride_write_b,
    .endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=1},
    .impl={.min_access_size=1,.max_access_size=1}
};
static void r5_stride_b(MachineState *m)
{
    StrideB *s=g_new0(StrideB,1);
    memory_region_init_io(&s->bar,OBJECT(m),&stride_ops_b,s,"r5-f481-bytes",
                          G_N_ELEMENTS(s->value)*4);
    memory_region_add_subregion(get_system_memory(),0xf4810000,&s->bar);
}
