/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include "../dial.h"
int main(void){
    uint32_t v=0;
    for(unsigned i=0;i<r5_dial_count;i++){
        uint32_t bit=1u<<r5_dials[i].pin;
        assert(!(v&bit));
        assert(r5_dials[i].pin>=10 && r5_dials[i].pin<=17);
        v|=bit;
    }
    v=0;
    for(unsigned i=0;i<3;i++){
        assert(r5_set_dial(&v,r5_dials[i].command));
        for(int j=1;j<=5;j++){
            assert(r5_set_dial(&v,'0'+j));
            unsigned lower=0,upper=0;
            for(unsigned k=0;k<r5_dial_count;k++){
                const struct r5_contact *d=r5_dials+k;
                if(v&(1u<<d->pin)){
                    if(d->code==0x71c9)lower+=d->position;
                    else if(d->code==0x71ca)upper+=d->position;
                    else assert(0);
                }
            }
            assert(lower==r5_dials[i].position && upper==(unsigned)j);
            uint32_t before=v;
            assert(!r5_set_dial(&v,'m')&&!r5_set_dial(&v,0)&&v==before);
        }
    }
    puts("PASS 15 rotary combinations, GPIO isolation");
    return 0;
}
