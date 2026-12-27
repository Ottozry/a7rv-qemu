/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "panel-time.h"
int main(void)
{
    uint32_t r[0x1410/4]={0},a[32]={3},b[32]={3};
    r[0x1b8/4]=1;r[0x1bc/4]=0x2ea16;
    r[0x9a0/4]=0x800dbf23;r[0x9a4/4]=1;
    r[0x1010/4]=1801799;r[0x1000/4]=1;
    assert(!panel_delay_ns_c(r));
    r[0x1404/4]=4;
    assert(panel_delay_ns_c(r)==20220334);
    r[0x1bc/4]|=1u<<31;
    assert(!panel_delay_ns_c(r));
    PanelLatchC l={0};
    panel_capture_c(&l,0,a,2);panel_capture_c(&l,1,b,4);
    assert(l.pending==3 && panel_same_c(&l,0,a,2));
    assert(!panel_same_c(&l,0,a,3));
    a[8]=32;
    assert(!panel_same_c(&l,0,a,2) && panel_same_c(&l,1,b,4));
    b[0]&=~1u;
    assert(!panel_same_c(&l,1,b,4));
    puts("PASS panel phase, enable, cancellation, rearm, descriptor change, independent UI");
}
