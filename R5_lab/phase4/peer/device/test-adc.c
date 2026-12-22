/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define R5_ADC_TEST
#include "adc.h"
#include "../dial.h"
int main(void){
    struct r5_sample msg;
    memset(&msg,0xab,sizeof(msg));msg.cmd=0xfff1;msg.unit=0;
    struct r5_sample original=msg;
    assert(!r5_adc_sample(NULL,40,R5_INPUT_SOURCE,0));
    assert(!r5_adc_sample(&msg,39,R5_INPUT_SOURCE,0));
    assert(!r5_adc_sample(&msg,40,R5_INPUT_SOURCE+1,0));
    assert(!memcmp(&msg,&original,sizeof msg));
    msg.unit=2;assert(!r5_adc_sample(&msg,40,R5_INPUT_SOURCE,0));
    msg.unit=0;msg.cmd=0;assert(!r5_adc_sample(&msg,40,R5_INPUT_SOURCE,0));
    msg.cmd=0xfff1;
    uint32_t pins=0;
    unsigned lo[]={0,256,768,0,92,274,440,440},hi[]={255,767,1023,91,273,439,599,599};
    for(unsigned i=0;i<r5_dial_count;i++){
        const struct r5_contact *d=r5_dials+i;
        assert(r5_set_dial(&pins,d->command));
        msg.unit=i<3?0:1;
        assert(r5_adc_sample(&msg,sizeof msg,R5_INPUT_SOURCE,pins));
        unsigned v=msg.ports[i<3?11:i<7?4:5];
        assert(v>=lo[i] && v<=hi[i]);
        assert(msg.pad==0xab && !memcmp(msg.spare,original.spare,sizeof msg.spare));
        if(i>=3)assert(msg.ports[i<7?5:4]==1023);
    }
    msg.unit=0;
    unsigned keys[]={45,182,356,519,686};
    for(unsigned i=0;i<5;i++){
        assert(r5_adc_sample(&msg,40,R5_INPUT_SOURCE,pins|(1u<<(i+1))));
        assert(msg.ports[0]==keys[i]);
    }
    puts("PASS ADC 2 x 12 channels, keys, dial voltages, request bounds");
    return 0;
}
