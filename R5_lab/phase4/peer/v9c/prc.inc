/* SPDX-License-Identifier: GPL-2.0-only
 * G9 PRC. 77813c..778296, 26e93c..26ece8. The driver enables
 * this block independently of the DSTLV readback. No substitute for
 * an actual PRC output: a launch stays pending without a producer.
 * A disabled pipeline drops pending strobes without reporting success. */
typedef struct {
    MemoryRegion bar;
    uint32_t reg[0x140/4];
    AifB aif;
    unsigned starts,canceled;
} PrcC;
static MemTxResult prc_access_c(PrcC *s,hwaddr a,uint64_t *v,unsigned n,bool wr)
{
    if(n!=4 || (a&3))goto bad;
    if(a>=0x1000){
        if(aif_access_b(&s->aif,0xf35a1000,2,a-0x1000,v,wr))return MEMTX_OK;
        goto bad;
    }
    switch(a){
    case 0:case 4:case 8:case 0x100:case 0x108:case 0x110:case 0x11c:
    /* 26ece0..26ee7e: up to five decimation planes and enable mask. */
    case 0x120:case 0x124:case 0x128:case 0x12c:case 0x130:
    case 0x134:case 0x138:case 0x13c:break;
    default:goto bad;
    }
    if(!wr){*v=s->reg[a/4];return MEMTX_OK;}
    if(a==0x100 && !*v && s->reg[0x100/4]){
        /* 7781aa explicitly disables the engine; 7781ca polls run.
         * Pending command, no active DMA. Drop it. Neither channel
         * has read or written a byte. No W1C flag or IRQ is raised. */
        if((s->reg[0x110/4]&1) && !(s->aif.channel[0][1]>>31) &&
           !(s->aif.channel[1][1]>>31)){
            s->reg[0x110/4]&=~1u;
            for(unsigned i=0;i<2;i++)s->aif.channel[i][0]&=~1u;
            if(++s->canceled<=8)
                fprintf(stderr,"R5CP9 PRC cancel n=%u pending=%u input=%x status=%x time=%"PRId64"\n",
                        s->canceled,s->starts,s->aif.channel[0][9],s->reg[1],now9());
        }
    }
    if(a==4)s->reg[1]&=~(*v&15); /* 778256/778264 */
    else if(a==8)s->reg[2]=*v&15;
    else s->reg[a/4]=*v;
    if(a==0x110 && (*v&1) && ++s->starts<=6){
        uint32_t *p=s->aif.channel[1];
        uint32_t *r=s->aif.channel[0];
        fprintf(stderr,"R5CP9 PRC stream input=%x:%x:%x,%x,%x,%x mask=%x planes=%x,%x,%x,%x,%x time=%"PRId64"\n",
                r[0],r[6],r[8],r[9],r[10],r[11],s->reg[79],
                s->reg[74],s->reg[75],s->reg[76],s->reg[77],s->reg[78],now9());
        fprintf(stderr,"R5CP9 PRC start mode=%x ctl=%x params=%x,%x,%x w=%x:%x:%x,%x,%x,%x time=%"PRId64"\n",
                s->reg[0x100/4],s->reg[0x108/4],s->reg[0x120/4],s->reg[0x124/4],
                s->reg[0x128/4],p[0],p[6],p[8],p[9],p[10],p[11],now9());
    }
    return MEMTX_OK;
bad:
    fprintf(stderr,"R5CP9 PRC unhandled %c off=%x n=%u\n",wr?'W':'R',(unsigned)a,n);
    return MEMTX_ERROR;
}
static MemTxResult prc_rd_c(void *o,hwaddr a,uint64_t *v,unsigned n,MemTxAttrs attrs)
{ return prc_access_c(o,a,v,n,false); }
static MemTxResult prc_wr_c(void *o,hwaddr a,uint64_t v,unsigned n,MemTxAttrs attrs)
{ return prc_access_c(o,a,&v,n,true); }
BUS9(prc_ops_c,prc_rd_c,prc_wr_c);
static void r5_prc_c(MachineState *m)
{
    PrcC *s=g_new0(PrcC,1);
    memory_region_init_io(&s->bar,OBJECT(m),&prc_ops_c,s,"r5-prc",0x1300);
    memory_region_add_subregion(get_system_memory(),0xf35a0000,&s->bar);
}
