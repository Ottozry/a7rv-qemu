/* A7RV 4.00 av-cam osdTrans local control and viewport subset.
 * Recovered from the request sites at libObj+f3050/f320c/f3250 and
 * av-cam offsets 2e6c00 (dispatch), 2e6d58, 2e6f7c (completion).
 * All fields are little endian in the AArch64 lab. No guest address
 * in the request is ever dereferenced by this model. */
#pragma once
#include <stdint.h>
#define OSD_CTL 0x8280074dU
#define OSD_SWAP 0x8280084dU
#define OSD_REUSE 0x8280084eU
#define OSD_CLIENT 0x8288076cU
static uint32_t osd_route(uint32_t src,const uint32_t *w,int n){
    if(src!=OSD_CLIENT||n!=12||w[0]!=0x1002||w[1])return 0;
    return w[2]==0x1003?OSD_SWAP:w[2]==0x1005?OSD_REUSE:0;
}
static uint32_t osd_complete(uint32_t route,uint32_t phase,uint32_t src,const uint32_t *w,int n){
    if(src!=OSD_CLIENT||n<8||w[0]!=phase||w[1])return 0;
    if(route==OSD_REUSE&&phase==0x1005&&n==8)return 0x6005;
    if(route!=OSD_SWAP||phase!=0x1003||n!=36||w[5]!=0x01e00280||w[3]!=1)return 0;
    unsigned x=w[6]&65535U,y=w[6]>>16,width=w[7]&65535U,height=w[7]>>16;
    if(x+width>640||y+height>480||!width||!height||!w[2])return 0;
    return 0x6003;
}
