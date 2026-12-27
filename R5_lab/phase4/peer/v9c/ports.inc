/* SPDX-License-Identifier: GPL-2.0-only
 * Common image ports. +b29f32/+b29fc8 control a nibble per slot;
 * +b29f70/+b29f98 read and acknowledge the corresponding status.
 * +b29d4a..+b2a50a configure an independent 128-byte channel page.
 * These are control latches; actual engine starts must not auto-complete.
 */
typedef struct {
    MemoryRegion bar;
    uint32_t base,mask,channels,status[2],enable[2],regs[8][26];
} ImagePortB;
static uint32_t *chan_reg_b(ImagePortB *s,hwaddr a)
{
    if(a<0x200 || a>=0x600 || (a&127)>0x64)return NULL;
    unsigned i=(a-0x200)>>7;
    if(!(s->channels&(1u<<i)))return NULL;
    return &s->regs[i][(a&127)>>2];
}
static MemTxResult port_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    ImagePortB *s=o;
    if(a&(n-1))return MEMTX_ERROR;
    uint32_t *reg=chan_reg_b(s,a);
    if(reg)*v=extract32(*reg,8*(a&3),8*n);
    else if(a<32 && (a&7)<4){
        uint32_t x=(a&8)?s->enable[a>>4]:s->status[a>>4];
        *v=extract32(x,8*(a&3),8*n);
    }else return MEMTX_ERROR;
    return MEMTX_OK;
}
static MemTxResult port_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    ImagePortB *s=o;
    if(n!=4 || (a&3))return MEMTX_ERROR;
    uint32_t *reg=chan_reg_b(s,a);
    if(reg){
        if((a&127)==0 && (v&1)){
            fprintf(stderr,"R5CP9 image port pending start base=%x off=%x value=%x\n",
                    s->base,(unsigned)a,(unsigned)v);
            return MEMTX_ERROR;
        }
        if(a==0x214 && s->base>=0xf55a1000u && s->base<=0xf55e1000u)
            fprintf(stderr,"R5CP9 JPEG cfg unit=%u mode=%x time=%"PRId64"\n",
                    (s->base-0xf55a1000u)>>16,(unsigned)v,now9());
        *reg=v;
    }else if(a<32 && !(a&7)){
        if(a&8)s->enable[a>>4]=v&s->mask;
        else s->status[a>>4]&=~v;
    }else return MEMTX_ERROR;
    return MEMTX_OK;
}
static const MemoryRegionOps port_ops_b={
    .read_with_attrs=port_read_b,.write_with_attrs=port_write_b,.endianness=DEVICE_LITTLE_ENDIAN,
    .valid={.min_access_size=1,.max_access_size=4},
    .impl={.min_access_size=1,.max_access_size=4}};
static void r5_ports_b(MachineState *m)
{
    for(unsigned i=0;i<G_N_ELEMENTS(media_bases_b);i++){
        /* Owned by front.inc. A generic 0x600-sized window would
         * also shadow the FOPD controls at 0x400..0x5ff. */
        switch(media_bases_b[i][0]){
        case 0xf5540000:case 0xf5550000:case 0xf5560000: /* VFXMIX PBL 190..198 */
        case 0xf42a1000:case 0xf42a4000: /* VPH AIF, slots 233..240 */
        case 0xf3c91000:case 0xf3d91000: /* DSTLV endpoints belong to rc.inc. */
        case 0xf35a1000: /* PRC G9 R0/W0 +1000 and +1280, see prc.inc */
        case 0xf3c80000: /* TDLLV, 111585c..111587f, needs +68/+6c */
        case 0xf3580000:case 0xf3582000:
        case 0xf3411000:case 0xf3511000:case 0xf3c11000:
        case 0xf3822000:case 0xf3922000:case 0xf3c22000:
        case 0xf3832000:case 0xf3932000:case 0xf3c32000:continue;
        }
        ImagePortB *s=g_new0(ImagePortB,1);
        s->base=media_bases_b[i][0];
        s->mask=media_bases_b[i][1];
        s->channels=media_bases_b[i][2];
        memory_region_init_io(&s->bar,OBJECT(m),&port_ops_b,s,"r5-image-channels",0x600);
        memory_region_add_subregion(get_system_memory(),s->base,&s->bar);
    }
}
