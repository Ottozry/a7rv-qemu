/* SPDX-License-Identifier: GPL-2.0-only
 * 4.00 GRP03_TDLLV -> GRP04_DSTLV{0,1}. Test-signal resampler, only
 * the observed R0 FIFO -> W1 SRAM path. No application state is read.
 * Ratios are in bytes. No assumption about factory colour packing.
 * RC table e613ac / e613f0. AIF tuple list 1115490, stride 12.
 */
#include "live-span.h"
static bool dst_lane_c(unsigned i,TdlSpanB *b,AifB *a,uint32_t *c,unsigned rows)
{
    RcBankB *s=dstlv_c[i];
    if(!s)return false;
    uint32_t *in=s->aif.channel[0],*out=s->aif.channel[3];
    uint32_t *split=a->channel[2+i],*slice=c+21+2*i;
    /* Coherent launch, two different encodings for the 34-bit
     * address (300:fe...... vs 3fe:00......). Validate the full
     * address, including the two inaccessible SRAM holes. */
    if(split[0]!=(i?0x21803:0x1803) || in[0]!=0x1803 || out[0]!=3 ||
       (s->aif.channel[1][0]&1) || (s->aif.channel[2][0]&1) ||
       !(s->params[0]&1) || (s->controls[9]&0x10001)!=0x10001 ||
       !(s->stream[0][0x104/4]&1) || !s->stream[3][0x54/4] ||
       !slice[1] || slice[0]>c[14] || slice[1]>c[14]-slice[0] ||
       slice[1]*8!=split[9] || in[9]!=split[9] ||
       !out[9] || out[9]>in[9] || out[10]>65535 ||
       s->params[0x2c/4]!=(out[9]<<16|rows) ||
       s->stream[3][10]!=out[9] || s->stream[3][11]!=rows)return false;
    for(unsigned k=0;k<3;k++){
        const uint32_t *p=k==0?split:k==1?in:out;
        if(p[11]!=rows-1 || p[13] || p[15] || p[17] ||
           (k!=2 && (p[6] || p[8] || p[10])))return false;
    }
    uint64_t addr=((uint64_t)out[6]<<24)+out[8];
    uint64_t end=addr+(uint64_t)(out[9]+out[10])*(rows-1)+out[9];
    uint32_t phys;
    if(!live_range_c(addr,end,&phys))return false;
    *b=(TdlSpanB){.dst=phys,.stop=phys+(end-addr),
            .pitch=out[9]+out[10],.cols=out[9],.rows=rows,.offset=slice[0]*8};
    return true;
}

static bool dst_live_c(AifB *a,uint32_t *c,unsigned frame,unsigned rows,
                        uint32_t dst,uint32_t stride,uint32_t src,uint32_t spitch,
                        unsigned w,unsigned h)
{
    TdlSpanB lane[2];
    uint32_t *r=a->channel[0];
    if(r[0]!=0x40803 || r[6] || r[8] || r[10] || !h || !w ||
       !dst_lane_c(0,lane,a,c,rows) || !dst_lane_c(1,lane+1,a,c,rows))return false;
    unsigned width=c[14]*8,cols=lane[0].cols+lane[1].cols;
    if(lane[1].dst!=lane[0].dst+lane[0].cols || lane[0].pitch!=lane[1].pitch ||
       cols>lane[0].pitch || cols>width)return false;
    for(unsigned i=0;i<2;i++){
        const TdlSpanB *b=lane+i;
        if((dst<b->stop && b->dst<dst+(uint64_t)stride*(h-1)+w) ||
           (src && src<b->stop && b->dst<src+(uint64_t)spitch*(h-1)+w))return false;
    }
    /* Use one line from the sensor per pair. Bound each tap to its
     * OWN slice; overlap is a halo, not a duplicate image. */
    uint8_t fifo[8192],out[8192];
    uint16_t taps[8192];
    for(unsigned x=0;x<cols;x++){
        unsigned i=x>=lane[0].cols;
        unsigned t=((2*x+1)*width)/(2*cols);
        if(t<lane[i].offset || t-lane[i].offset>=a->channel[2+i][9])return false;
        taps[x]=t;
    }
    uint32_t input=0;
    for(unsigned y=0;y<rows;y++){
        for(unsigned x=0;x<width;x++){
            fifo[x]=light_c(c[15]*8+x,y,frame,a->channel[0][9],rows)>>4;
            input=input*33+fifo[x];
        }
        for(unsigned i=0;i<2;i++){
            TdlSpanB *b=lane+i;
            unsigned start=i?lane[0].cols:0;
            for(unsigned x=0;x<b->cols;x++){
                out[x]=fifo[taps[start+x]];
                b->hash=b->hash*33+out[x];
            }
            if(address_space_write(&address_space_memory,b->dst+y*b->pitch,
                  MEMTXATTRS_UNSPECIFIED,out,b->cols)!=MEMTX_OK)return false;
        }
    }
    /* Only a completed transfer deasserts arms and raises the two
     * success bits. Error nibbles and RTOS callbacks are firmware-owned. */
    for(unsigned i=0;i<2;i++){
        RcBankB *s=dstlv_c[i];
        TdlSpanB *b=lane+i;
        s->aif.channel[0][0]&=~1u;
        s->aif.channel[3][0]&=~1u;
        s->params[0]&=~1u;
        s->aif.common[0]|=0x1001;
        rc_notify_c(s);
        unsigned n=++s->transfers;
        fprintf(stderr,
            "R5CP9 DSTLV frame=%u lane=%u in=%08x slice=%u,%u dst=%x cols=%u pitch=%u rows=%u sig=%08x status=%x mask=%x n=%u time=%"PRId64" host_us=%"PRId64"\n",
            frame,i,input,b->offset,a->channel[2+i][9],b->dst,b->cols,b->pitch,b->rows,
            b->hash,s->aif.common[0],s->aif.common[2],n,now9(),g_get_monotonic_time());
    }
    return true;
}
