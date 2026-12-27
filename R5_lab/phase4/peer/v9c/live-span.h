/* SPDX-License-Identifier: GPL-2.0-only
 * CP AXI live video only. Physical DDR and the two noncontiguous
 * 34-bit bus aliases of local SRAM must not be interchanged.
 */
#ifndef R5_LIVE_SPAN_C
#define R5_LIVE_SPAN_C
#include <stdint.h>
#include <stdbool.h>
static inline bool live_range_c(uint64_t start,uint64_t end,uint32_t *phys)
{
    if(end<=start || (start&31))return false;
    if((start>=0x3fe000000ull && end<=0x3fe500000ull) ||
       (start>=0x3fe800000ull && end<=0x3fed00000ull)){
        *phys=start-0x300000000ull;
        return true;
    }
    /* 4.00 local image DDR pool. 4ae3de -> b29e58. Consecutive
     * slots in 160 were 3e2bd200,3e567200,3e811200. Extrapolate
     * only the same stride in this 32 MiB section. Both channels
     * must stay inside a single surface, never an inter-slot gap. */
    const uint64_t pool=0x3e2bd200ull,spacing=0x2aa000ull;
    if(start>=pool && end<=0x40000000ull){
        uint64_t base=start-(start-pool)%spacing;
        if(base+1600*904<=0x40000000ull && end<=base+1600*904){
            *phys=start;
            return true;
        }
    }
    return false;
}
#endif
