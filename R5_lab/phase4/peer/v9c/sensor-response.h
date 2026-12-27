/* SPDX-License-Identifier: GPL-2.0-only
 * Monochrome charge model for the observed rolling read mode only.
 * P2S physical registers, hardware raster timing and an incident optical
 * sample are the only inputs. No exposure instruction or AP data.
 */
#ifndef R5_SENSOR_RESPONSE_H
#define R5_SENSOR_RESPONSE_H
#include <stdint.h>
#include <stdbool.h>
typedef struct {
    unsigned tx,frame,shutter,svr,spl,gain,rows,lines,exposure_ns;
    uint32_t response_q16;
    bool valid;
} ImxGateC;
static inline unsigned imx_pair_c(const uint8_t *p,unsigned index,unsigned mask)
{
    return (p[index]|(p[index+1]<<8))&mask;
}
static inline bool imx_gate_c(ImxGateC *g,const uint8_t *r,const uint8_t *written,
                              unsigned tx,unsigned frame,unsigned h,unsigned v)
{
    *g=(ImxGateC){.tx=tx,.frame=frame};
    if(!r || !written || !tx || h!=525 || v!=2288)return false;
    for(unsigned i=0x12;i<0x18;i++)if(!written[i])return false;
    for(unsigned i=0x2d;i<=0x31;i++)if(!written[i])return false;
    g->svr=imx_pair_c(r,0x12,4095);
    g->spl=imx_pair_c(r,0x14,4095);
    g->shutter=imx_pair_c(r,0x16,16383);
    g->gain=imx_pair_c(r,0x2e,4095);
    /* One charge row spans two H periods for this drive. The camera
     * chooses matching SPL and SVR for short exposures in 1/2-VD modes.
     * Other conversions and multi-gain paths are not calibrated. */
    g->rows=v/2;
    if(g->gain!=imx_pair_c(r,0x30,4095) || g->gain>=4095 ||
       (r[0x2d]&1) || !g->shutter || g->shutter>=g->rows ||
       g->spl>g->svr || g->svr>15)return false;
    g->lines=g->rows*(g->svr+1-g->spl)-g->shutter;
    uint64_t time=(uint64_t)g->lines*2*h*1000;
    g->exposure_ns=(time+18)/36;
    /* Define an optical unit at unity gain and 8 ms integration.
     * The ADC code saturates at 12 bits. No automatic brightness
     * normalization. AGD inversion from driver 38367e and 960342. */
    uint64_t base=8000000ull*(4095-g->gain);
    uint64_t scale=((uint64_t)g->exposure_ns*4095*65536+base/2)/base;
    if(scale>UINT32_MAX || !scale)return false;
    g->response_q16=scale;
    g->valid=true;
    return true;
}
static inline uint16_t imx_adc_c(uint16_t energy,const ImxGateC *g)
{
    if(!g->valid)return 0;
    uint64_t q=((uint64_t)energy*g->response_q16+32768)>>16;
    return q<4095?q:4095;
}
#endif
