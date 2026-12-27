/* SPDX-License-Identifier: GPL-2.0-only
 * VPH R4 + R5, DSI RGB888. Register-selected cold mode only. No
 * generated icons, text, frame source, or AP-side layer lookup.
 * Nearest tap + premultiplied-alpha blend are provisional. R4 packing
 * is the same test monochrome approximation used by the DST writer.
 */
#ifndef R5C_LCD_PATH_H
#define R5C_LCD_PATH_H
#include <stdint.h>
#include <stdbool.h>
#define LCD_C_W 1024u
#define LCD_C_H 682u
#define LCD_C_LEN (LCD_C_W*LCD_C_H*3u)
static inline bool lcd_mode_c(const uint32_t *r,bool video)
{
    if(r[0xe228/4]!=640 || r[0xe22c/4]!=480 ||
       r[0xe230/4]!=0x02aa0400 || r[0xe234/4]!=0x02aa0400)return false;
    if(!video)return true;
    return r[0xe220/4]==0x03880620 && r[0xc028/4]==1568 &&
        r[0xc02c/4]==904 && r[0xe118/4]==0x18820 && r[0xe11c/4]==0x15370;
}
static inline unsigned lcd_rgb_c(uint8_t *out,const uint8_t *layer,const uint8_t *y8,
                                 const uint32_t *r)
{
    /* E118/E11c bits 19:3 are Q13, left-aligned to Q16. At most ~0.04 px
     * error at the far edge of 1568x904 for the observed coefficients.
     * R5 coordinates use the programmed source and output extents. */
    unsigned open=0;
    uint16_t sx[LCD_C_W],ox[LCD_C_W];
    for(unsigned x=0;x<LCD_C_W;x++){
        sx[x]=y8?(x*r[0xe118/4]+32768)>>16:0;
        ox[x]=((2*x+1)*r[0xe228/4])/(2*LCD_C_W);
    }
    for(unsigned y=0;y<LCD_C_H;y++){
        unsigned sy=y8?(y*r[0xe11c/4]+32768)>>16:0;
        unsigned oy=((2*y+1)*r[0xe22c/4])/(2*LCD_C_H);
        const uint8_t *row=layer+oy*640*2;
        for(unsigned x=0;x<LCD_C_W;x++){
            const uint8_t *t=row+2*ox[x];
            unsigned w=t[0]|(t[1]<<8),alpha=w&15;
            unsigned l=y8?y8[sy*1568+sx[x]]:0;
            open+=alpha<15;
            for(unsigned c=0;c<3;c++){
                unsigned u=(w>>(12-4*c))&15;
                unsigned result=u*17+(l*(15-alpha)+7)/15;
                *out++=(uint8_t)(result>255?255:result);
            }
        }
    }
    return open;
}
#endif
