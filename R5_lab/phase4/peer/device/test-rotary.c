/* Host-only contract check. No vendor binaries or camera required.
   cc -std=gnu11 -Wall -Wextra -Werror test-rotary.c -ldl -o test-rotary */
#include "rotary.h"
#include <assert.h>

static unsigned transfer[8],sent,freed,allocated,set;
static int fail_alloc,fail_send;
static int alloc_msg(unsigned dst,void **p,unsigned n,unsigned blocks){
    assert(dst==0x5503e0u&&n==sizeof transfer&&blocks==1);
    ++allocated;
    if(fail_alloc)return -10;
    memset(transfer,0xa5,sizeof transfer);
    *p=transfer;
    return 0;
}
static void src_msg(void *p,unsigned q){
    assert(p==transfer&&q==0x5503e0u);
    ++set;
}
static int send_msg(unsigned dst,void *p){
    assert(dst==0x5503e0u&&p==transfer);
    ++sent;
    return fail_send?-20:0;
}
static int free_msg(unsigned q,void *p){
    assert(q==0x5503e0u&&p==transfer);
    ++freed;
    return 0;
}
int main(void){
    r5_app_ops=(struct r5_input_ops){alloc_msg,src_msg,send_msg,free_msg};
    assert(r5_rotary(-1,1)&&r5_rotary(4,1)&&r5_rotary(2,0)&&r5_rotary(1,-2));
    assert(!allocated&&!sent&&!freed);
    static const unsigned ids[4]={0x1000001c,0x10000013,0x10000016,0x1000001d};
    static const int ticks[4]={30,1024,30,24};
    for(int i=0;i<4;i++){
        for(int dir=1;dir>=-1;dir-=2){
            assert(!r5_rotary(i,dir));
            unsigned expected[8]={ids[i],0,(unsigned)(ticks[i]*dir)};
            assert(!memcmp(transfer,expected,sizeof expected));
        }
    }
    assert(allocated==8&&set==8&&sent==8&&!freed);
    fail_alloc=1;
    assert(r5_rotary(0,1)==-10&&sent==8&&set==8&&!freed);
    fail_alloc=0;
    fail_send=1;
    assert(r5_rotary(1,-1)==-20&&set==9&&sent==9&&freed==1);
    puts("PASS four encoders, direction, bounds, ownership");
}
