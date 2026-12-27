/* SPDX-License-Identifier: GPL-2.0-only
 * Single-input, linear TDLLV datapath. The CLV_L2_W0 FIFO is not the
 * 392 byte PFR port. The two use the same optical target and clock.
 * Source bytes are a changing diagnostic signal, not a claim of the
 * factory color or packing format. Unsupported routes remain pending.
 */
typedef struct {
    uint32_t dst,pitch,cols,rows,offset,hash;
    uint64_t stop;
} TdlSpanB;
#include "dst-live.inc"

static bool tdl_span_b(TdlSpanB *s,uint32_t *port,uint32_t *select,
                       unsigned width,unsigned rows)
{
    if((port[0]&0x1807)!=3 || port[6]>0x3ff || port[8]>0xffffff ||
       port[10]>0x10000 || !port[9] || port[9]>width ||
       port[11]+1!=rows || port[13] || port[15] || port[17] ||
       select[0]>width/8 || select[1]*8ull!=port[9] ||
       (select[0]+select[1])*8ull>width)return false;
    uint64_t start=((uint64_t)port[6]<<24)+port[8];
    uint64_t end=start+(uint64_t)(port[9]+port[10])*(rows-1)+port[9];
    /* Only the upper part of private CP DDR or the two documented
     * SRAM apertures. Do not let any descriptor reach MMIO, firmware
     * storage, AP memory, an unimplemented address translator or PFR. */
    if(start>=0x3fe000000ull && end<=0x3fe500000ull){
        start-=0x300000000ull;end-=0x300000000ull;
    }else if(start>=0x3fe800000ull && end<=0x3fed00000ull){
        start-=0x300000000ull;end-=0x300000000ull;
    }else if(start<0x10000000ull || end>0x80000000ull)return false;
    *s=(TdlSpanB){.dst=start,.stop=end,.pitch=port[9]+port[10],
                   .cols=port[9],.rows=rows,.offset=select[0]*8};
    return true;
}

/* 132: b6f490..4ac switches from synchronous to explicit trigger
 * while a scan is already in flight. Only sample the trigger mode
 * on the input edge. Keep channel cancellation and re-arm visible. */
typedef struct {
    uint32_t ctl[30];
    unsigned gen[3];
    uint32_t port[3][32],rc[2][2][32];
    bool captured;
} TdlActiveC;
static void tdl_capture_c(TdlActiveC *s)
{
    s->captured=false;
    if(!tdl_live_b || !tdl_ports_b || !dstlv_c[0] || !dstlv_c[1])return;
    memcpy(s->ctl,tdl_live_b,sizeof s->ctl);
    AifB *in=&tdl_ports_b->aif;
    s->gen[0]=in->arms;
    memcpy(s->port[0],in->channel[0],sizeof s->port[0]);
    for(unsigned i=0;i<2;i++){
        AifB *out=&dstlv_c[i]->aif;
        memcpy(s->port[i+1],in->channel[2+i],sizeof s->port[0]);
        memcpy(s->rc[i][0],out->channel[0],sizeof s->port[0]);
        memcpy(s->rc[i][1],out->channel[3],sizeof s->port[0]);
        s->gen[i+1]=out->arms;
    }
    s->captured=true;
}
static bool tdl_same_c(TdlActiveC *s)
{
    if(!s->captured)return false;
    AifB *in=&tdl_ports_b->aif;
    if(in->arms!=s->gen[0] || memcmp(s->port[0],in->channel[0],sizeof s->port[0]))return false;
    for(unsigned i=0;i<2;i++){
        AifB *out=&dstlv_c[i]->aif;
        if(out->arms!=s->gen[i+1] ||
           memcmp(s->port[i+1],in->channel[2+i],sizeof s->port[0]) ||
           memcmp(s->rc[i][0],out->channel[0],sizeof s->port[0]) ||
           memcmp(s->rc[i][1],out->channel[3],sizeof s->port[0]))return false;
    }
    return true;
}
static bool tdl_feed_b(uint32_t *c,unsigned frame,unsigned expected_width,unsigned expected_rows,
                       uint32_t dst,uint32_t stride,uint32_t src,uint32_t spitch,
                       unsigned w,unsigned h)
{
    if(!c || !tdl_ports_b)return false;
    AifB *a=&tdl_ports_b->aif;
    uint32_t *r=a->channel[0],*p=a->channel[2],*q=a->channel[3];
    unsigned cols=expected_width,rows=expected_rows;
    TdlSpanB bank[2];
    unsigned count=(q[0]&1)?2:1;
    /* b6f646/656 and 668/66c are the sync and explicit starts.
     * b6f90e..92a and b6fa06..26 use units of eight bytes. */
    if(!(((c[2]&17)==17 && !((c[6]|c[10])&1)) || (c[5]&c[9]&1)) ||
       (r[0]&0x807)!=0x803 || r[9]!=cols || r[11]+1!=rows ||
       !cols || cols>8192 || !rows || rows>2048 ||
       c[0x30/4]!=rows || c[0x34/4]+1!=cols/8 || cols%8 ||
       !c[0x38/4] || c[0x38/4]>cols/8 ||
       c[0x3c/4] > cols/8-c[0x38/4])goto unsupported;
    if((p[0]|q[0])&0x1800){
        if(count!=2 || !dst_live_c(a,c,frame,rows,dst,stride,src,spitch,w,h))goto unsupported;
        goto accepted;
    }
    if(!tdl_span_b(&bank[0],p,c+0x54/4,c[0x38/4]*8,rows) ||
       (count==2 && (!tdl_span_b(&bank[1],q,c+0x5c/4,c[0x38/4]*8,rows) ||
        (bank[0].dst<bank[1].stop && bank[1].dst<bank[0].stop))))goto unsupported;
    for(unsigned i=0;i<count;i++){
        TdlSpanB *b=&bank[i];
        for(unsigned j=0;j<2;j++){
            if(j && !src)continue;
            uint64_t start=j?src:dst;
            uint64_t stop=start+(uint64_t)(j?spitch:stride)*(h-1)+w;
            if(start<b->stop && b->dst<stop)goto unsupported;
        }
    }
    for(unsigned i=0;i<count;i++){
        TdlSpanB *b=&bank[i];
        uint8_t line[8192];
        for(unsigned y=0;y<rows;y++){
            for(unsigned x=0;x<b->cols;x++){
                unsigned u=c[0x3c/4]*8+b->offset+x;
                line[x]=light_c(u,y,frame,cols,rows)>>4;
                b->hash=b->hash*33+line[x];
            }
            if(address_space_write(&address_space_memory,b->dst+y*b->pitch,
                        MEMTXATTRS_UNSPECIFIED,line,b->cols)!=MEMTX_OK)goto unsupported;
        }
    }
    for(unsigned i=0;i<count;i++){
        TdlSpanB *b=&bank[i];
        fprintf(stderr,"R5CP9 TDLLV write frame=%u lane=%u dst=%x cols=%u pitch=%u rows=%u x=%u sig=%08x time=%"PRId64"\n",
                frame,i,b->dst,b->cols,b->pitch,rows,c[0x3c/4]*8+b->offset,b->hash,now9());
    }
accepted:
    for(unsigned i=0;i<count;i++){
        a->channel[2+i][0]&=~1u;
        a->common[0]|=1u<<(8+4*i);
    }
    r[0]&=~1u;
    a->common[0]|=1;
    if(c[5]&c[9]&1){tdl_live_b[5]&=~1u;tdl_live_b[9]&=~1u;}
    /* No separate interrupt has been confirmed for this AIF. */
    return true;
unsupported:
    fprintf(stderr,"R5CP9 TDLLV hold frame=%u input=%x,%x,%x gate=%x,%x,%x,%x,%x shape=%x,%x,%x,%x span=%x,%x,%x,%x w0=%x:%x:%x,%x,%x,%x w1=%x:%x:%x,%x,%x,%x time=%"PRId64"\n",
            frame,r[0],r[9],r[11],c[2],c[5],c[6],c[9],c[10],c[12],c[13],c[14],c[15],
            c[21],c[22],c[23],c[24],p[0],p[6],p[8],p[9],p[10],p[11],
            q[0],q[6],q[8],q[9],q[10],q[11],now9());
    return false;
}
