/* SPDX-License-Identifier: GPL-2.0-or-later
 * Software path for R5 GPE. The address and stride are both from guest
 * commands. Only display reservations may be written. The source may also
 * be a decompressed image, or a RAM texture supplied by the application. */
#ifndef R5_RASTER_H
#define R5_RASTER_H
#include <stdlib.h>
#include <stddef.h>
#include <string.h>
#include "pixels.h"
typedef struct {
    uint32_t addr,pitch,depth,x,y;
} R5Plane;
typedef struct {
    R5Plane dst,src;
    uint32_t width,height,rgba,channel_mask,wrap_x,wrap_y;
    uint32_t sample_w,sample_h,step_x,step_y;
    int64_t first_x,first_y;
    R5Mix mix;
} R5Paint;
typedef int (*R5Access)(void *,uint32_t,void *,size_t,int);

static inline int r5_region(uint64_t addr,uint64_t n,int write){
    if(!n||addr>=UINT64_C(0x100000000)||n>(16u<<20))return 0;
    if(addr>=0x31600000 && addr+n<=0x40000000)return 1;
    /* UxEngine also generates small textures in the resource arena.
       This subrange excludes DMA instructions and the rest of AP RAM. */
    if(addr>=0x10500000 && addr+n<=0x11000000)return 1;
    if(write)return 0;
    if(addr>=0x10200000 && addr+n<=0x1a000000)return 1;
    return addr>=0x40000000 && addr+n<=0xc0000000;
}
static inline uint64_t r5_addr(R5Plane a,uint32_t x,uint32_t y){
    return a.addr+((uint64_t)a.pitch*y+x)*a.depth;
}
static inline int r5_plane_ok(R5Plane a,unsigned x,unsigned y,
                              unsigned w,unsigned h,int write){
    if(!w||!h||!a.pitch||a.pitch>16384||x>=a.pitch||w>a.pitch-x||
       y>=16384||h>16384-y||(a.depth!=2&&a.depth!=4&&a.depth!=1))return 0;
    uint64_t n=((uint64_t)a.pitch*(h-1)+w)*a.depth;
    return r5_region(r5_addr(a,x,y),n,write);
}
static inline uint32_t r5_nearest(int64_t first,uint32_t step,uint32_t i,uint32_t size){
    int64_t v=(first+(int64_t)step*i)>>11;
    return v<=0?0:(v>=size?size-1:(uint32_t)v);
}
static inline int r5_raster(const R5Paint *p,R5Access rw,void *ctx){
    R5Plane d=p->dst,t=p->src;
    uint32_t w=p->width,h=p->height;
    if(!w||!h||w>4096||h>4096||w*h>4194304||
       !r5_plane_ok(d,d.x,d.y,w,h,1)||!r5_mix_supported(p->mix)||
       (d.depth==1&&(t.depth||p->mix.mode)))return 1;
    unsigned mx=p->wrap_x,my=p->wrap_y;
    if(((mx+1)&mx)||((my+1)&my)||mx>8191||my>8191)return 2;
    uint32_t tx=mx==8191?t.x:0,ty=my==8191?t.y:0;
    uint32_t tw=mx==8191?w:mx+1,th=my==8191?h:my+1;
    if(p->sample_w){
        if(!t.depth||!p->sample_h||mx!=8191||my!=8191)return 2;
        tw=p->sample_w;th=p->sample_h;
    }
    /* Stage the complete sampled rectangle so overlapping blits work. */
    if(t.depth&&(!r5_plane_ok(t,tx,ty,tw,th,0)||tw*th>4194304||
                 t.x>=8192||t.y>=8192))return 3;
    size_t sn=tw*t.depth,dn=w*d.depth;
    uint8_t *buf=malloc(dn+(t.depth?th*sn:0));
    if(!buf)return 4;
    uint8_t *tex=buf+dn;
    int rc=5;
    if(t.depth)for(unsigned r=0;r<th;r++)
        if(rw(ctx,r5_addr(t,tx,ty+r),tex+r*sn,sn,0))goto done;
    for(unsigned j=0;j<h;j++){
        uint32_t off=r5_addr(d,d.x,d.y+j);
        if(p->mix.mode && rw(ctx,off,buf,dn,0))goto done;
        uint32_t row=my==8191?j:(t.y+j)&my;
        if(p->sample_w)row=r5_nearest(p->first_y,p->step_y,j,th);
        if(d.depth==1)memset(buf,p->rgba,w);
        else for(unsigned i=0;i<w;i++){
            uint8_t *to=buf+i*d.depth;
            uint32_t v=p->rgba;
            if(t.depth){
                uint32_t u=mx==8191?i:(t.x+i)&mx;
                if(p->sample_w)u=r5_nearest(p->first_x,p->step_x,i,tw);
                uint8_t *from=tex+row*sn+u*t.depth;
                if(t.depth==1){
                    uint32_t v8=(uint32_t)*from*0x01010101u;
                    v=(p->rgba&p->channel_mask)|(v8&~p->channel_mask);
                }else v=r5_unpack(from,t.depth);
            }
            if(p->mix.mode)v=r5_mix(p->mix,v,r5_unpack(to,d.depth));
            r5_put(to,d.depth,v);
        }
        if(rw(ctx,off,buf,dn,1))goto done;
    }
    rc=0;
done:
    free(buf);
    return rc;
}
#endif
