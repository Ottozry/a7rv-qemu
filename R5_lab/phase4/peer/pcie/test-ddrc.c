/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>
#include "ddrc.h"

int main(void){
    R5Ddr d[4]={0};
    for(unsigned id=0;id<4;id++){
        R5Ddr *s=d+id;
        uint32_t v;
        for(unsigned i=0;i<2;i++){
            uint32_t cmd=0x02800011u|(i<<8),reg=i?0x334:0x314;
            int64_t now=10000*i;
            assert(!r5_ddr_put(s,0x2c4,cmd,now));
            assert(r5_ddr_put(s,0x454,R5_DDRC_DONE,now));
            assert(r5_ddr_get(s,0x44c,&v,now)&&!v);
            assert(!r5_ddr_put(s,0x2c4,cmd,now));
            unsigned value=0x22+id+i;
            assert(r5_ddr_put(s,reg,value<<(16*i),now));
            assert(!r5_ddr_put(s,0x2c4,cmd^0x100u,now));
            assert(!r5_ddr_put(s,0x2c4,cmd+1,now));
            assert(r5_ddr_put(s,0x2c4,cmd,now));
            assert(!r5_ddr_put(s,reg,0,now));
            assert(r5_ddr_get(s,0x44c,&v,now+R5_DDRC_NS-1)&&!v);
            assert(r5_ddr_get(s,0x44c,&v,now+R5_DDRC_NS)&&v==R5_DDRC_DONE);
            assert(s->completed==i+1&&s->submitted==i+1&&s->mode[i]==value);
        }
        if(id<3)assert(!d[id+1].completed);
    }
    puts("DDRC_CHECK units=4 lanes=2 clear=ok busy=ok mode=ok unsupported=rejected");
    return 0;
}
