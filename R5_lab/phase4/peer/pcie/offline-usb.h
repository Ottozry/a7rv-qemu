/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_OFFLINE_USB_H
#define R5_OFFLINE_USB_H
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
/* 7RM5 4.00: /soc/usbs, /soc/usbs/usb@0. No host or cable.
 * DWC3 reset constants from QEMU 11.1.2 hw/usb/hcd-dwc3.c. The
 * controller role is dual, no VBUS and no ID-ground contact. This
 * models controller *registers*, no USB endpoints, IRQ or DMA. */
enum { R5_SS=0, R5_CR=0x20000, R5_OTG=0x40000, R5_TCA=0x50000,
       R5_U31=0x20, R5_PARA=1u<<20,R5_INIT=1u<<18,R5_BYPASS=1u<<16,
       R5_URST=1u<<30 };
typedef struct {
    uint32_t ss[1024],cr[0x1c000/4],otg[0x11000/4];
    uint64_t init_at,reset_at;
    unsigned phy_start,phy_done,tca_acks,softreset;
} R5Disconnected;

static inline uint32_t *r5_usb_reg(R5Disconnected *s,uint32_t addr)
{
    if(addr&3)return NULL;
    if(addr<0x1000)return &s->ss[addr/4];
    if(addr>=R5_CR&&addr<R5_CR+0x1c000)return &s->cr[(addr-R5_CR)/4];
    if(addr>=R5_OTG&&addr<R5_OTG+0x11000)return &s->otg[(addr-R5_OTG)/4];
    return NULL;
}

static inline void r5_usb_default(R5Disconnected *s)
{
    memset(s,0,sizeof(*s));
    /* Stand-in xHCI capability window, only needed for offsets in
     * usb_otg_control_register_core. No connected ports. */
    s->otg[0]=0x01000040;
    s->otg[0xc110/4]=0x30c13004;
    s->otg[0xc120/4]=0x5533330a;
    const uint32_t hw[]={0x4020404a,0x222493b,0x12345678,0x618c088,
                         0x47822004,0x4202088,0x7850c20,0};
    memcpy(&s->otg[0xc140/4],hw,sizeof(hw));
    s->otg[0xc600/4]=0x478;
    s->otg[0xcc0c/4]=1; /* no A plug, no B-session */
    s->otg[0xc70c/4]=1u<<22; /* device controller halted */
}
static inline bool r5_usb_get(R5Disconnected *s,uint32_t a,unsigned sz,uint32_t *v,uint64_t now)
{
    uint32_t *p=r5_usb_reg(s,a&~3u);
    if(!p||(sz!=4&&sz!=2&&sz!=1)||(a&(sz-1)))return false;
    if(a==R5_U31&&s->init_at&&now>=s->init_at){
        *p|=R5_INIT;
        s->init_at=0;
        s->phy_done++;
    }
    if(a==R5_OTG+0xc704&&s->reset_at&&now>=s->reset_at){
        *p&=~R5_URST;
        s->reset_at=0;
    }
    *v=(*p>>((a&3u)*8u))&(0xffffffffu>>((4-sz)*8u));
    return true;
}

static inline bool r5_usb_put(R5Disconnected *s,uint32_t a,unsigned sz,uint32_t v,uint64_t now)
{
    uint32_t *p=r5_usb_reg(s,a&~3u);
    if(!p||(sz!=4&&sz!=2&&sz!=1)||(a&(sz-1)))return false;
    unsigned bit=(a&3)*8;
    uint32_t mask=(0xffffffffu>>((4-sz)*8u))<<bit;
    uint32_t val=(*p&~mask)|((v<<bit)&mask);
    a&=~3u;
    if(a==R5_OTG+0xc70c||a==R5_OTG+0xcc0c||a==R5_OTG||a==R5_OTG+0xc120||a==R5_OTG+0xc600||
       (a>=R5_OTG+0xc140&&a<R5_OTG+0xc160))return true;
    if(a==R5_U31){
        val=(val&~R5_INIT)|(*p&R5_INIT);
        if((val&R5_PARA)&&!(*p&R5_PARA)&&!(val&R5_INIT)){
            s->init_at=now+40000;
            s->phy_start++;
        }
    }
    if(a==R5_TCA+8){*p&=~((v<<bit)&mask);return true;}
    if(a==R5_TCA+0x14&&(val&16)){
        s->otg[0x10008/4]|=1;
        s->tca_acks++;
    }
    if(a==R5_OTG+0xc704&&(val&R5_URST)){
        s->reset_at=now+40000;
        s->softreset++;
    }
    *p=val;
    return true;
}
#endif
