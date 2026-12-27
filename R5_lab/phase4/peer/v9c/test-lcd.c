/* Unit checks on a non-camera fixture, including outside edges. */
#include "lcd-path.h"
#include "live-span.h"
#include <stdio.h>
#include <assert.h>
#include <string.h>
int main(void){
    uint32_t physical=0;
    assert(live_range_c(0x3fe1ef000ull,0x3fe1ef000ull+1600*904,&physical) && physical==0xfe1ef000);
    assert(live_range_c(0x3fe9e9000ull,0x3fe9e9000ull+1600*904,&physical) && physical==0xfe9e9000);
    assert(live_range_c(0x3e2bd520,0x3e2bd520+903*1600+768,&physical) && physical==0x3e2bd520);
    assert(!live_range_c(0x3e2bd200,0x3e2bd200+1600*904+1,&physical));
    assert(live_range_c(0x3e567200,0x3e567200+1600*904,&physical) && physical==0x3e567200);
    assert(live_range_c(0x3e567520,0x3e567520+903*1600+768,&physical) && physical==0x3e567520);
    assert(!live_range_c(0x3e567200-32,0x3e567200+1600*904,&physical));
    assert(!live_range_c(0x3e567200,0x3e567200+1600*904+1,&physical));
    for(uint64_t a=0x3e2bd200;a+1600*904<=0x40000000;a+=0x2aa000){
        assert(live_range_c(a,a+1600*904,&physical) && physical==a);
        assert(live_range_c(a+800,a+903*1600+1568,&physical) && physical==a+800);
        assert(!live_range_c(a,a+0x2aa000+32,&physical));
        assert(!live_range_c(a-32,a+32,&physical));
    }
    assert(!live_range_c(0x40000000,0x40000000+1600*904,&physical));
    assert(!live_range_c(0x3fe4ffff0ull,0x3fe800010ull,&physical));
    assert(!live_range_c(0x3fe500000ull,0x3fe500020ull,&physical));
    assert(!live_range_c(0x3e2bd520,0x3e2bd200,&physical));
    static uint32_t r[0x10000/4];
    static uint8_t y8[1568*904],osd[640*480*2],out[LCD_C_LEN];
    assert(!lcd_mode_c(r,false));
    r[0xe228/4]=640;r[0xe22c/4]=480;
    r[0xe230/4]=r[0xe234/4]=0x02aa0400;
    assert(lcd_mode_c(r,false) && !lcd_mode_c(r,true));
    r[0xe220/4]=0x03880620;r[0xc028/4]=1568;r[0xc02c/4]=904;
    r[0xe118/4]=0x18820;r[0xe11c/4]=0x15370;
    assert(lcd_mode_c(r,true));
    y8[0]=19;y8[sizeof y8-1]=237;
    assert(lcd_rgb_c(out,osd,y8,r)==LCD_C_LEN/3);
    assert(out[0]==19 && out[1]==19 && out[LCD_C_LEN-1]==237);
    osd[0]=0x0f;osd[1]=0xf0;  /* opaque red */
    osd[sizeof osd-2]=0x88;
    assert(lcd_rgb_c(out,osd,y8,r)<LCD_C_LEN/3);
    assert(out[0]==255 && out[1]==0 && out[2]==0);
    assert(out[LCD_C_LEN-1]==136+(237*7+7)/15);
    memset(osd,255,sizeof osd);
    assert(!lcd_rgb_c(out,osd,NULL,r));
    assert(out[0]==255 && out[sizeof out-1]==255);
    puts("PASS R4/R5 video edges, opaque and blended RGBA4444, RGB888 and blocked modes");
}
