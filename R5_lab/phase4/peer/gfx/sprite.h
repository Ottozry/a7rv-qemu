/* SPDX-License-Identifier: GPL-2.0-or-later
 * Command lengths, clipping, texture masks and 11-bit sample positions
 * follow the public ILCE-6700 libgpe notes E9445, E9449 and E9451. The
 * register values and stream are provided by the ILCE-7RM5 guest. */
#ifndef R5_SPRITE_H
#define R5_SPRITE_H
#include "raster.h"
#include "pe.h"
typedef int (*R5Draw)(void *,const R5Paint *,unsigned);
typedef struct {unsigned set;} R5Clip;

static inline int r5_cme(R5Engine *e,R5Draw submit,void *ctx){
    uint32_t *r=&e->pe[0xb00];
    R5Paint p={.width=1+(r[19]&65535),.height=1+(r[19]>>16),.wrap_x=8191,.wrap_y=8191};
    p.dst=(R5Plane){.addr=r[18],.pitch=p.width+(r[20]>>16)};
    p.src=(R5Plane){.addr=r[17],.pitch=p.width+(r[20]&65535)};
    p.mix=(R5Mix){r[1],r[2],r[4],r[5],r[6]&255};
    unsigned op=r[16];
    switch(op){
    case 0xe0:p.dst.depth=4;p.rgba=r[7];break;
    case 0xe1:case 0xe3:p.dst.depth=2;p.rgba=r5_unpack16(r[7]);break;
    case 0xe2:p.dst.depth=1;p.rgba=r[7]&255;break;
    case 0x00:p.src.depth=p.dst.depth=4;break;
    /* R5 libgpe +d2ac,d450: 0 -> 0 BitBlit emits 01. Format 0
     * takes b5d0 (offset*2), including for the 6x6 patch corners. */
    case 0x01:case 0x03:p.src.depth=p.dst.depth=2;break;
    case 0x08:p.src.depth=4;p.dst.depth=2;break;
    case 0x18:p.src.depth=2;p.dst.depth=4;break;
    default:return 10;
    }
    if(!p.src.depth&&op!=0xe3&&p.mix.mode)return 11;
    return submit(ctx,&p,op);
}
static inline int r5_spc(R5Engine *e,R5Clip *clip,unsigned op,
                          const uint32_t *s,R5Draw submit,void *ctx){
    uint32_t *r=e->pe;
    unsigned x=s[1]&16383,y=(s[1]>>16)&16383;
    unsigned endx=x+(s[2]&8191)+1,endy=y+((s[2]>>16)&8191)+1;
    unsigned x0=x,y0=y;
    if((clip->set&24)==24){
        unsigned a=e->sp[3],b=e->sp[4];
        if(x0<(a&16383))x0=a&16383;
        if(y0<((a>>16)&16383))y0=(a>>16)&16383;
        if(endx>1+(b&16383))endx=1+(b&16383);
        if(endy>1+((b>>16)&16383))endy=1+((b>>16)&16383);
    }
    if(x0>=endx||y0>=endy)return 0;
    R5Paint p={.width=endx-x0,.height=endy-y0,.wrap_x=8191,.wrap_y=8191};
    p.mix=(R5Mix){r[0x760],r[0x770],r[0x772]&255,r[0x773]&255,r[0x774]&255};
    p.dst=(R5Plane){r[32],(r[33]>>16)&0x3ff8,r5_byte_depth(r[33]),x0,y0};
    if(p.dst.depth!=2&&p.dst.depth!=4)return 12;
    if(op==9){
        if(p.dst.depth==2&&(s[0]&224)==96)p.rgba=r5_unpack16(s[3]);
        else if(p.dst.depth==4&&!(s[0]&224))p.rgba=s[3];
        else return 13;
    }else{
        p.src=(R5Plane){r[0x462],r[0x463],r5_byte_depth(r[0x464]),s[3]&8191,(s[3]>>16)&8191};
        if(!p.src.depth||r[0x461]!=1||(p.src.depth==1&&(r[0x730]&15)))return 14;
        p.rgba=r[0x741];
        p.channel_mask=r5_mask_rgba(r[0x740]);
        if(op==2){
            if(s[0]&32)return 15;
            p.sample_w=1+(s[4]&8191);p.sample_h=1+((s[4]>>16)&8191);
            p.step_x=s[9]&0x1ffffff;p.step_y=s[6]&0x1ffffff;
            p.first_x=(int32_t)s[7]+(int64_t)(x0-x)*p.step_x;
            p.first_y=(int32_t)s[8]+(int64_t)(y0-y)*p.step_y;
        }else{
            p.src.x+=x0-x;p.src.y+=y0-y;
            if(clip->set&2){
                p.wrap_x=e->sp[1]&8191;
                p.wrap_y=(e->sp[1]>>16)&8191;
            }
        }
    }
    return submit(ctx,&p,op<<4);
}
/* One command may carry both SPC and PE operations. Only guest PE[0]=1
 * can arm the completion. Unknown opcodes and incomplete packets stop it. */
static int r5_macro(R5Engine *e,R5Clip *clip,const uint32_t *w,unsigned n,
                    R5Draw submit,void *ctx,unsigned *bad){
    if(e->phase||e->sphase||e->fault)return 20;
    unsigned sync=0,go=0;
    for(unsigned pos=0;pos<n;){
        *bad=pos;
        uint32_t hdr=w[pos];
        unsigned op=(hdr>>12)&15;
        if(hdr==R5_PAD||!hdr){pos++;continue;}
        if(op==14||op==11){
            unsigned pairs=(hdr&7)+1;
            if(2*pairs>n-pos)return 21;
            for(unsigned i=0;i<pairs;i++,pos+=2){
                uint32_t reg=w[pos]>>16,v=w[pos+1];
                if(op==14){
                    if(reg>4095||(!reg&&v>1)||(reg==0xb00&&v>1))return 22;
                    e->pe[reg]=v;
                    e->committed++;
                    if(reg==0)sync=v;
                    if(reg==0xb00)go=v;
                }else{
                    if(reg>15)return 23;
                    e->sp[reg]=v;
                    clip->set|=1u<<reg;
                    e->swrites++;
                }
            }
        }else if(op==1||op==9||op==2){
            unsigned count=op==2?11:4;
            if(count>n-pos)return 24;
            int err=r5_spc(e,clip,op,w+pos,submit,ctx);
            if(err)return err;
            pos+=count;
        }else return 25;
    }
    if(go){
        e->pe[0xb00]=0;
        int err=r5_cme(e,submit,ctx);
        if(err)return err;
    }
    if(sync){e->pe[0]=0;e->pending|=R5_PE_BIT;e->syncs++;}
    return 0;
}
#endif
