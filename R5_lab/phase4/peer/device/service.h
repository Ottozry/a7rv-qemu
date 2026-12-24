/* SPDX-License-Identifier: GPL-2.0-only
 * Type-checked public OSAL envelopes only. No user pointers or physical access. */
static u32 get32(const u8 *p){
    return (u32)p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);
}
struct response {
#ifdef R5_LIVE
    u32 op,n,w[64];
#else
    u32 op,n,w[16];
#endif
};
#include "capture.h"
#include "display.h"
#include "pool.h"
#include "flow.h"
#include "pins.h"
#define IDLE_QUEUE 0x912503d0u
#define IMAGE_AGENT 0x90040193u
#define IMAGE_CLIENT 0x80020002u
#ifdef R5_IMAGER
#include "imager.h"
#endif
#ifdef R5_PANEL_CP
#include "remote.h"
#endif
static struct {u32 seq,mode,enable,writes;} image_route;
static int business(struct response *r,u32 task,u32 dest,u32 src,const u8 *p,u32 len){
#ifdef R5_PANEL_CP
    if(dest==PANEL_REMOTE)return remote_panel(r,task,src,p,len);
#endif
#ifdef R5_PANEL_HANDLE
    if(dest==POOL_QUEUE && (src&0xfffff000u)==0x82826000u)
        return panel_extent(r,task,src,p,len);
#endif
#ifdef R5_IMAGER
    if(dest==CAM_BACKGROUND)return imager_request(r,task,src,p,len);
    if(dest==CP_BACKUP_Q)return snapshot_request(r,task,src,p,len);
#endif
    if(graph_envelope(dest,src,p,len))return pins_request(r,task,dest,src,p,len);
    if(dest==VDF_SERVICE)return vdf_request(r,task,src,p,len);
    if(dest==IMAGE_AGENT){
        /* 355c704 has a reply buffer, length 12. 3554edc selects the
           future by pid. Other setters without a future get no completion. */
        if(!task||src!=IMAGE_CLIENT||len!=16||get32(p)!=0x403d0005u)return 0;
        if(p[12]>1)return -45;
        image_route.seq=get32(p+4);image_route.mode=get32(p+8);
        image_route.enable=p[12];image_route.writes++;
        r->op=0x403d;r->n=12;
        r->w[0]=0x403d0001u;r->w[1]=image_route.seq;r->w[2]=0xf000u;
        return 1;
    }
    /* The kernel delivers each envelope once. A released OSAL queue number may
       be reused by a later caller, so a histogram bin is not a request ID. */
    if(dest==IDLE_QUEUE){
        if(!task||(src&0xfffff000u)!=0x811d6000u)return 0;
        if(len==20 && !get32(p)){
            /* The local display-info client invokes service 7. At
               libupdaterufp+3230 the sender initializes the opcode only.
               +3288 consumes /8 u16 and /10, /14 u32. Nominal board data
               matches the RAM volume. No removable media or update action. */
            r->op=0;r->n=20;r->w[0]=0;r->w[1]=0;
            r->w[2]=0x00800400u;r->w[3]=0x00001103u;r->w[4]=0;
            return 1;
        }
        if(len==12&&get32(p)==1){
            /* Auxiliary 32-bit version-info value, not used to select an
               installed feature. No additional payload on the RAM board. */
            r->op=1;r->n=12;r->w[0]=1;r->w[1]=0;r->w[2]=0;
            return 1;
        }
        if(len!=8||get32(p)!=4)return 0;
        r->w[0]=r->op=4;r->w[1]=0;r->n=8;
        return 1;
    }
    if(dest==CAP_CTL||dest==CAP_DATA)return capture_request(&camera,r,task,dest,src,p,len);
    if(dest==POOL_QUEUE)return pool_request(r,dest,src,p,len);
    return display_request(&monitor,r,task,dest,src,p,len);
}
#ifndef DEVICE_TEST
extern int osal_valloc_msg_wait(u32,void **,u32,u32);
extern int osal_snd_msg(u32,void *);
extern void osal_set_msg_src(void *,u32);
static int deliver(u32 service,u32 queue,const struct response *r){
    if(!r->n)return 0;
    if(r->n>sizeof(r->w) || (queue&0x70000000u) || !(queue&0x7fffu) || r5_depth())return -2001;
    void *msg=0;
    int rc=osal_valloc_msg_wait(queue,&msg,r->n,0);
    if(rc||!msg)return rc?rc:-2002;
    u8 *to=msg;
    for(u32 i=0;i<r->n;i++)to[i]=((const u8 *)r->w)[i];
    osal_set_msg_src(msg,service);
    rc=osal_snd_msg(queue,msg);
    if(rc){
        int release=osal_free_msg(queue,msg);
        if(release)printk("\0013R5_REPLY_RELEASE_ERROR rc=%d\n",release);
    }
    return rc;
}
#endif
