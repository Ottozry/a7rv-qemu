/* SPDX-License-Identifier: GPL-2.0-only
 * ABB controls, stock path b333a0..b335ea. Explicit independent words
 * for the reset lines, serial link, filters, and clock selection.
 * No PCM producer, stream status or job completion. +1014 is a read-only
 * access pointer (4f49fc), still zero before the first transfer.
 */
typedef struct {
    MemoryRegion bar;
    unsigned base;
    uint32_t data[0x400/4];
    int64_t released;
} AbbB;
/* b335b4..b335c8 pulses BE00 with BE04 enabled. Model as reset
 * and enable. BE14 is sampled once per REFV5 by b373a4. Reading it
 * does not advance time. b373ce/4f8d06 check 800,801,801,801,801
 * for 48 kHz and 60000/1001 Hz. No samples or ADF state supplied. */
static void abb_edge_b(AbbB *s,int64_t ns)
{
    if(!s || s->data[0] || !s->data[1] || ns<s->released)return;
    uint64_t elapsed=ns-s->released;
    s->data[5]=(uint32_t)((elapsed/1000000)*48+(elapsed%1000000)*48/1000000);
}
static uint32_t abb_mask_b(unsigned a)
{
    /* Packed coefficient and mix matrices. b2c73c and 4f4b20
     * load the exact banks at e56060, e56180, e561a4 and e561e4.
     * 4f5198 updates the gains per frame. Holes stay unmapped.
     * Preserve coefficient bit patterns including signed/floating
     * words, without deriving any stream or status from them. */
    if((a<=8) || (a>=0xc30 && a<=0xc58) ||
       (a>=0x2000 && a<=0x2018) || (a>=0x2020 && a<=0x202c) ||
       (a>=0x2060 && a<=0x209c) || (a>=0x2100 && a<=0x21b4) ||
       (a>=0x21c0 && a<=0x2224) || (a>=0x2240 && a<=0x22a0) ||
       (a>=0x22c0 && a<=0x233c) || (a>=0x2360 && a<=0x23ac))
        return UINT32_MAX;
    /* 4f49fc, 4f4aea, b2c498. Three serial channel windows. */
    if(a>=0x1000 && a<0x1c00){
        switch(a&0x3ff){
        case 0:case 4:case 0xc:case 0x18:case 0x1c:
        case 0x2c:case 0x30:case 0x38:case 0x3c:return UINT32_MAX;
        }
    }
    if(a>=0x300c && a<=0x305c)return 0xffff;
    /* b355b4 -> b35a3e, b35a6c, b35a70. Shared ABB reset bits
     * and a bank of sixteen 14-bit parameters. */
    if(a>=0x3c00 && a<=0x3c28)return 1;
    if(a>=0x3800 && a<=0x383c)return 0x3fff;
    switch(a){
    case 0x400:return 1;
    case 0x410:return 0x1010000;
    case 0xc10:case 0xc14:case 0xc20:case 0xc24:
    case 0x23c0:case 0x23e0:case 0x2c10:case 0x2c14:
    case 0xc008:case 0xc00c:case 0xc018:case 0xc01c:
    case 0xa000:case 0xa004:case 0xa008:case 0xa100:case 0xa114:
    case 0xa118:case 0xa124:case 0xa128:return UINT32_MAX;
    case 0x1c04:return UINT32_MAX;
    case 0x1c08:case 0x1c2c:case 0x3908:return 1;
    case 0x1c1c:return 3;
    case 0x1c30:return 0xff;
    case 0x1c34:return 7;
    case 0x1c60:return 0x10001;
    case 0x3400:return 0xffff; /* b35528 ORs the last input into bit 15. */
    case 0x3900:return 0x101;
    case 0x3904:return 0x01107011;
    case 0x800:case 0x810:case 0xc00:case 0x2400:case 0x3004:case 0x3008:
    case 0xbe00:case 0xbe04:return 1;
    case 0xbe14:return UINT32_MAX;
    case 0x814:return 0x3ff0000;
    case 0xc50:case 0xc54:case 0xc58:case 0x1014:case 0x1414:case 0x1814:
    case 0x2408:case 0x2440:case 0x2444:case 0x2c04:return UINT32_MAX;
    case 0x2404:return 0x100;
    case 0x2c00:return 0x13;
    case 0x3000:return 0xff;
    case 0x4800:case 0xbc00:return 3;
    default:return 0;
    }
}
static MemTxResult abb_read_b(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{
    AbbB *s=o;
    if(n!=4 || (a&3) || !abb_mask_b(s->base+a))return MEMTX_ERROR;
    *v=s->data[a/4];
    return MEMTX_OK;
}
static MemTxResult abb_write_b(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{
    AbbB *s=o;
    unsigned p=s->base+a;
    uint32_t mask=abb_mask_b(p);
    if(n!=4 || (a&3) || !mask || (v&~mask) || p==0x400 || p==0x410 || p==0xbe14 || p==0x1014 || p==0x1414 || p==0x1814){
        fprintf(stderr,"R5CP9 ABB unsupported offset=%x value=%x\n",p,(unsigned)v);
        return MEMTX_ERROR;
    }
    if(s->base==0xbe00 && s->data[a/4]!=v){
        s->released=now9();s->data[5]=0;
    }
    s->data[a/4]=v;
    return MEMTX_OK;
}
BUS9(abb_ops_b,abb_read_b,abb_write_b);
static AbbB *r5_abb_b(MachineState *m)
{
    AbbB *sample=NULL;
    static const uint16_t windows[][2]={
        {0,12},{0x400,0x14},{0x800,0x18},{0xc00,0x5c},
        {0x1000,0x40},{0x1400,0x40},{0x1800,0x40},{0x2000,0x3e4},
        {0x1c04,0x34},{0x1c60,4},{0x2400,0x48},{0x2c00,0x18},{0x3000,0x60},
        {0x3400,4},{0x3800,0x40},{0x3900,12},{0x3c00,0x2c},
        {0x4800,4},{0xa000,12},{0xa100,0x2c},{0xbc00,4},{0xbe00,0x18},
        {0xc008,0x18}
    };
    for(unsigned i=0;i<G_N_ELEMENTS(windows);i++){
        AbbB *s=g_new0(AbbB,1);
        s->base=windows[i][0];
        if(s->base==0xbe00)sample=s;
        memory_region_init_io(&s->bar,OBJECT(m),&abb_ops_b,s,"r5-abb",windows[i][1]);
        memory_region_add_subregion(get_system_memory(),0xf48a0000+s->base,&s->bar);
    }
    return sample;
}
