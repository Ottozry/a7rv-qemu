/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef uint32_t u32;
#include "record.h"
int main(void){
    struct r5_reader s={0};
    const u32 initial=R5_RECORD_INITIAL;
    assert(!s.owner);
    assert(r5_record_result(&s,0,3,initial)==-22);
    assert(r5_record_result(&s,1,2,initial)==-22);
    assert(r5_record_result(&s,1,0,initial)==-22);
    assert(r5_record_result(&s,1,3,0)==-19&&!s.owner);
    assert(!r5_record_result(&s,7,3,initial));
    assert(r5_record_result(&s,8,3,initial)==-16);
    assert(r5_record_result(&s,7,3,initial)==-16);
    assert(r5_record_result(&s,8,0,initial+3)==-22&&s.owner==7);
    assert(!r5_record_result(&s,7,0,initial+3)&&!s.owner);
    for(unsigned i=0;i<65536;i++) {
        const u32 now=initial+i;
        const u32 next=initial+((i+2)&0xfffeU)+1;
        assert(!r5_record_result(&s,8,3,now));
        assert(r5_record_result(&s,8,0,now)==-5); /* stale */
        assert(!r5_record_result(&s,8,3,now));
        assert(r5_record_result(&s,8,0,next-1)==-5); /* copy failed */
        assert(!r5_record_result(&s,8,3,now));
        assert(r5_record_result(&s,8,0,initial+((i+4)&0xfffeU)+1)==-5);
        assert(!r5_record_result(&s,8,3,now));
        assert(!r5_record_result(&s,8,0,next)&&!s.owner);
    }
    puts("RECORD pinned/owner/phase/epochs/stale/error/extra/rollover OK");
    return 0;
}
