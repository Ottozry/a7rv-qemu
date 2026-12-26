/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual CameraBackground service, on the isolated RAM camera only.
 * libObj: +e9cc0 sets the header byte and the 16-bit operation, not
 * byte one. The response handler consumes the return code at +8.
 * A separate command family accepted by CamUserIf has header byte 5. */
#define CAM_BACKGROUND 0x90030001U
#define CP_BACKUP_Q 0x903e0811U
/* The RAM board has no remote media. backup.ko: 2ba8 and 2c1c request
 * a snapshot and release it, respectively. 1550 consumes the status at
 * offset four. Explicitly signal -ENODEV rather than claiming persistence.
 * Reject other operations, lengths, targets, argument counts and channels. */
static int snapshot_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||!p||len!=40||(src&0xfffff000U)!=0x803e6000U||!(src&0xfff)||
       get32(p)!=0x30||get32(p+4)||get32(p+8)!=CP_BACKUP_Q||get32(p+12)!=src)return 0;
    for(u32 k=16;k<=28;k+=4)if(get32(p+k)!=1)return 0;
    if((get32(p+32)!=3 && get32(p+32))||get32(p+36))return 0;
    r->op=0x30;r->n=len;
    for(u32 k=0;k<10;k++)r->w[k]=get32(p+k*4);
    r->w[1]=(u32)-19;
    return 1;
}
#ifdef R5_CARD
#include "mode.h"
#endif
static int imager_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||!p||len<4)return 0;
    u32 head=get32(p),op=head>>16;
#ifdef R5_CARD
    if(src==IMAGE_CLIENT)return mode_register8(r,p,len,head);
#endif
    /* 7RM5 libObj calls the same function at 0xea6e8 and 0xeaa1c.
       Only the first byte and the 16-bit opcode are initialized. */
    int supported=op==0x3007;
#ifdef R5_BACKGROUND
    supported|=op==0x3006;
#endif
    if((src&0xfffff000U)==0x81026000U && (src&0xfffU) && supported && !(head&255) && len==24){
        r->op=op;
        r->n=24;
        r->w[0]=(op<<16)|1;
        r->w[1]=0;
        r->w[2]=0xf000;
        r->w[3]=r->w[4]=r->w[5]=0;
        return 1;
    }
    return 0;
}
