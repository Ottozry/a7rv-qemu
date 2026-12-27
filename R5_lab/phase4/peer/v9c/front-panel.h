/* SPDX-License-Identifier: GPL-2.0-only
 * CP CAM_CAIF -> FRONT serial interface. The camera body has no lens.
 * A sample is taken for each locally clocked 128-byte half-frame.
 * No mailbox, application policy, embedded firmware or task state.
 */
#ifndef R5_FRONT_PANEL_C_H
#define R5_FRONT_PANEL_C_H
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
typedef struct {
    unsigned halves,pairs,invalid;
    bool second;
    uint8_t key;
} FrontPanelC;
static inline uint16_t front_crc_c(const uint8_t *wire)
{
    /* bd7fd6, CRC-16/CCITT-FALSE. Stored low byte first at +126. */
    uint16_t r=0xffff;
    for(unsigned i=0;i<126;i++){
        r^=(uint16_t)wire[i]<<8;
        for(unsigned b=0;b<8;b++)r=(uint16_t)((r<<1)^((r&0x8000)?0x1021:0));
    }
    return r;
}
static inline bool front_shift_c(FrontPanelC *s,uint8_t *io,unsigned n)
{
    if(n!=128 || front_crc_c(io)!=(io[126]|(io[127]<<8)) ||
       (io[0]!=0x21 && !(io[0]==0x61 && s->second))){
        s->second=false;s->invalid++;
        return false;
    }
    /* The two transfers use the low and high page respectively. A
     * first-page access also synchronizes after a cancelled transfer. */
    bool high=io[0]==0x61;
    memset(io,0,128);
    io[0]=high?0x60:0x20;
    /* bcecaa..bced0e: valid feedback, CA logic rail off, open mount.
     * The host echoes this field at +65. The echo is not a request.
     * This minimal interface cannot switch power or operate a lens. */
    if(!high){
        io[0x7c]=2;
        /* bd4740/42 -> BK4 6000, contacts 0,9,10 active low.
         * Maintained power switch ON. All other keys released. */
        io[0x1c]=0x01 | (s->key=='m'?4:s->key=='p'?2:0);
        io[0x1d]=0x06;
    }
    uint16_t crc=front_crc_c(io);
    io[126]=(uint8_t)crc;
    io[127]=(uint8_t)(crc>>8);
    s->second=!high;
    s->halves++;
    if(high)s->pairs++;
    return true;
}
#endif
