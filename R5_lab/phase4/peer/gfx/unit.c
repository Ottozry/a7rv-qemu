/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>
#include "codec.h"
#include "pixels.h"
int main(void){
    uint8_t output[8192]={0};
    R5Stream s={.cap=4096};
    uint8_t sample[]={15,0,3,0,'a','b','c',240,6,'X',0,1,0,0};
    for(unsigned i=0;i<sizeof sample;i++){
        int rc=r5_stream(&s,sample,i,output);
        assert(rc==(i==7));
    }
    assert(r5_stream(&s,sample,sizeof sample,output)==1);
    assert(s.made==7 && s.used==sizeof sample);
    assert(!memcmp(output,"abcXXXX",7));
    s=(R5Stream){.cap=4096};
    uint8_t bad[]={240,1,0,1};
    assert(r5_stream(&s,bad,sizeof bad,output)<0);
    s.cap=8192;
    assert(!r5_stream(&s,sample,7,output));
    assert(!r5_asset_in_ram(0x1a000000,1)&&r5_asset_in_ram(0x19fff000,4096));
    assert(!r5_asset_in_ram(0x19fff000,4097)&&!r5_asset_in_ram(0x101fffff,1));
    assert(!r5_asset_in_ram(0x11000000,SIZE_MAX));
    for(unsigned v=0;v<=65535;v++){
        uint32_t p=r5_unpack16(v);
        assert(r5_pack16(p)==v);
        r5_put(output,2,p);
        assert(r5_unpack(output,2)==p);
        r5_put(output,4,p);
        assert(r5_unpack(output,4)==p);
    }
    R5Mix over={.mode=1,.fac=0x05040501};
    assert(r5_mix_supported(over));
    assert(r5_mix(over,0xff,0x12345678)==0xff);
    assert(r5_mix(over,0xff000000,0x43210fff)==0x43210fff);
    assert(r5_mix(over,0xff000080,0x0000ffff)==0x80007fff);
    over.fac=0x02040501;
    assert(!r5_mix_supported(over));
    puts("PASS resource stream, bounds, 65536 RGBA4444 round-trips, source-over");
    return 0;
}
