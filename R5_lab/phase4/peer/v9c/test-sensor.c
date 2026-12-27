/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "sensor-response.h"
static void put(uint8_t *r,unsigned i,unsigned v){r[i]=v&255;r[i+1]=v>>8;}
int main(void)
{
    uint8_t r[256]={0},wr[256]={0};ImxGateC a,b,c;
    put(r,0x12,1);put(r,0x14,1);put(r,0x16,1011);
    put(r,0x2e,2059);put(r,0x30,2059);r[0x2d]=12;
    assert(!imx_gate_c(&c,r,wr,23,77,525,2288));
    memset(wr,1,sizeof wr);
    assert(imx_gate_c(&a,r,wr,23,77,525,2288));
    assert(a.lines==133 && a.exposure_ns==3879167);
    put(r,0x16,1039);put(r,0x23,1000);
    assert(imx_gate_c(&b,r,wr,25,79,525,2288));
    assert(b.lines==105 && b.exposure_ns==3062500);
    assert(imx_adc_c(1500,&b)<imx_adc_c(1500,&a));
    put(r,0x2e,3072);put(r,0x30,3072);
    assert(imx_gate_c(&c,r,wr,26,80,525,2288));
    assert(imx_adc_c(1500,&c)>imx_adc_c(1500,&b) && imx_adc_c(4095,&c)==4095);
    r[0x2d]|=1;
    assert(!imx_gate_c(&c,r,wr,27,81,525,2288) && !imx_adc_c(4095,&c));
    r[0x2d]=12;
    assert(!imx_gate_c(&c,r,wr,27,81,525,1144));
    put(r,0x16,1144);
    assert(!imx_gate_c(&c,r,wr,27,81,525,2288));
    printf("PASS main SHR, independent auxiliary, AGD, limits; q16=%u/%u\n",a.response_q16,b.response_q16);
}
