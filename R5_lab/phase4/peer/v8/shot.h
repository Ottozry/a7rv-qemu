/* SPDX-License-Identifier: GPL-2.0-only
 * Camera controller for the AP's S2 contact. Freeze the exposed, demosaiced
 * frame before compositing either the AP panel or the CP's exposure glyphs. */
#include "sdf.h"
static void r5_shot_gate(void)
{
    uint32_t *q=(uint32_t*)(card_port+512);
    unsigned ready=lv.mem && lv.initialized && lv.visible && lv.valid &&
        lv.gate==1 && lv.source!=4 && lv.medium==1 && cp.frames && cp.revision;
    __atomic_store_n(q+4,ready,__ATOMIC_RELEASE);
    if(!ready){
        unsigned seq=__atomic_load_n(q,__ATOMIC_ACQUIRE);
        if(seq!=q[1]){
            q[5]=1;
            __atomic_store_n(q+1,seq,__ATOMIC_RELEASE);
        }
    }
}
static void r5_expose(struct r5_peer *p,uint32_t crc)
{
    uint32_t *q=(uint32_t*)(card_port+512);
    unsigned seq=__atomic_load_n(q,__ATOMIC_ACQUIRE);
    if(!q[4]||seq==q[1])return;
    int w,h;
    active_area(&w,&h);
    q[5]=0;
    uint32_t meta[]={w,h,cp.av,cp.tv,sensitivity[cp.iso-8],lv.bias+15,
                     cp.frames+1,crc,lv.source,lv.aspect,lv.epoch,lv.mode,lv.crop||lv.native_crop};
    memcpy(q+9,meta,sizeof(meta));
    memcpy(card_port+0x200000,sensor.rgb,LC_BYTES);
    /* The still imager and the preview use the very same frozen exposure. */
    memcpy(card_port+0x1000,sensor.scale,sizeof(sensor.scale));
    memcpy(card_port+0x2000,sensor.tone,sizeof(sensor.tone));
    /* Use the same exposure but sample the scene directly in the RAW
       domain. The 14-bit code includes 512 levels of black pedestal. */
    double gain=exp2(lv.ev);
    uint16_t *raw=(uint16_t*)(card_port+0x3000);
    for(unsigned i=0;i<256;i++){
        double v=i/255.;
        double linear=v<=.04045?v/12.92:pow((v+.055)/1.055,2.4);
        raw[i]=512+(uint16_t)fmin(15871.,linear*gain*15871.+.5);
    }
    q[25]=((uint32_t*)card_port)[2];
    fprintf(p->log,"SD8_EXPOSE seq=%u frame=%u %dx%d sensor=%08x ap=%u av=%u tv=%u iso=%u\n",
        seq,cp.frames+1,w,h,crc,lv.serial,cp.av,cp.tv,meta[4]);
    __atomic_store_n(q+1,seq,__ATOMIC_RELEASE);
}
static int r5_replay(struct r5_peer *p)
{
    static uint32_t shown;
    if(!scanout8.seq)return 0;
    unsigned left=monitor.still_xy&65535,top=monitor.still_xy>>16;
    unsigned width=monitor.still_wh&65535,height=monitor.still_wh>>16;
    if(width && width<640 && height && left+width<=640 && top+height<=480){
        memset(sensor.rgb,0,LC_BYTES);
        for(unsigned y=0;y<height;y++)for(unsigned x=0;x<width;x++){
            unsigned sx=640*x/width,sy=27+426*y/height;
            memcpy(sensor.rgb+3*((top+y)*640+left+x),scanout8.rgb+3*(640*sy+sx),3);
        }
    }else memcpy(sensor.rgb,scanout8.rgb,LC_BYTES);
    if(scanout8.seq!=shown){
        fprintf(p->log,"SD8_REPLAY seq=%u handle=%x image=%08x serial=%u layout=%u visible=%u\n",
            scanout8.seq,scanout8.handle,scanout8.crc,lv.serial,lv.layout,lv.visible);
        shown=scanout8.seq;
    }
    return 1;
}
