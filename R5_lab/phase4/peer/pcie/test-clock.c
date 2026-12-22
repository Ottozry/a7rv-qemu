/* SPDX-License-Identifier: GPL-2.0-or-later */
#include <assert.h>
#include <stdio.h>
#include "image_clock.h"
int main(void){
    R5ImageClock c={0};
    assert(!r5_clock_read(&c,5));
    r5_clock_write(&c,R5_PLL_LOCK|1,10);
    assert(r5_clock_read(&c,1000000)==1);
    r5_clock_write(&c,1|R5_PLL_REQUEST,1000001);
    assert(r5_clock_read(&c,1000000)==(1|R5_PLL_REQUEST));
    assert(r5_clock_read(&c,1000001+R5_PLL_NS-1)==(1|R5_PLL_REQUEST));
    assert(r5_clock_read(&c,1000001+R5_PLL_NS)==(1|R5_PLL_REQUEST|R5_PLL_LOCK));
    r5_clock_write(&c,R5_PLL_REQUEST|R5_PLL_LOCK|1,2000001);
    assert(r5_clock_read(&c,2000002)==(1|R5_PLL_REQUEST|R5_PLL_LOCK));
    r5_clock_write(&c,R5_PLL_LOCK|1,2000010);
    assert(r5_clock_read(&c,2000011)==1 && !c.active);
    r5_clock_write(&c,R5_PLL_REQUEST|4,2100011);
    r5_clock_write(&c,R5_PLL_REQUEST|5,2100011+R5_PLL_NS/2);
    assert(r5_clock_read(&c,2100011+R5_PLL_NS)==(5|R5_PLL_REQUEST));
    assert(r5_clock_read(&c,2100011+2*R5_PLL_NS)==(5|R5_PLL_REQUEST|R5_PLL_LOCK));
    puts("SCU request, settling, read-only status, release, reconfigure OK");
    return 0;
}
