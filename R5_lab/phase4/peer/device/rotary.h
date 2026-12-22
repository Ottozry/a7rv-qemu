/* 4.00 guest input service. One caller in the virtual board's event loop.
 * Local AppFw key records are 32 bytes, unlike the lower InfraInput records.
 * Source and destination are the same AP queue (appFw.so +0x1800af0).
 * Input IDs from appFw.so +0x371d0b0..0x371d108, +0x4afe9c8.
 * The 4.00 calibration differs from a7c2-qemu menu_live.py. In particular
 * 22 on the front dial dispatches step 0. Thirty dispatches step 1.
 * Only the guest can decide how/if this dial operates on a given screen. */
#ifndef R5_GUEST_ROTARY_H
#define R5_GUEST_ROTARY_H
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

struct r5_input_ops {
    int (*alloc)(unsigned,void **,unsigned,unsigned);
    void (*source)(void *,unsigned);
    int (*send)(unsigned,void *);
    int (*release)(unsigned,void *);
};

static struct r5_input_ops r5_app_ops;

static int r5_input_init(void){
    if(r5_app_ops.send)return 0;
    void *lib=dlopen("/usr/lib/libosal_uipc.so", RTLD_NOW|RTLD_GLOBAL);
    if(!lib){printf("R5_INPUT_OSAL missing_library %s\n",dlerror());return -1;}
    struct r5_input_ops api={
        .alloc=dlsym(lib,"osal_valloc_msg_wait"),
        .source=dlsym(lib,"osal_set_msg_src"),
        .send=dlsym(lib,"osal_snd_msg"),
        .release=dlsym(lib,"osal_free_msg")
    };
    if(!api.alloc||!api.source||!api.send||!api.release){
        puts("R5_INPUT_OSAL missing_symbols");
        dlclose(lib);
        return -2;
    }
    r5_app_ops=api;
    return 0;
}

static int r5_send_app_input(const unsigned *w){
    _Static_assert(sizeof(unsigned)==4,"App32 word width");
    const unsigned q=0x005503e0u;
    int rc=r5_input_init();
    if(rc)return rc;
    void *msg=NULL;
    rc=r5_app_ops.alloc(q,&msg,32,1);
    if(rc||!msg){
        printf("R5_INPUT_OSAL alloc key=%x rc=%d\n",w[0],rc);
        return rc?rc:-3;
    }
    memcpy(msg,w,32);
    r5_app_ops.source(msg,q);
    rc=r5_app_ops.send(q,msg);
    if(rc){
        /* Successful sends transfer ownership. Failed sends do not. */
        int freed=r5_app_ops.release(q,msg);
        printf("R5_INPUT_OSAL send key=%x rc=%d free_rc=%d\n",w[0],rc,freed);
    }
    return rc;
}

static int r5_rotary(int id,int step){
    /* Order is front, rear left, rear right, rear control wheel.
     * M-mode AppFw dispatch types are 0, 1, 3, 4 in this order.
     * The left rear dispatch carries direction only, one event per detent. */
    static const unsigned code[4]={0x1000001c,0x10000013,0x10000016,0x1000001d};
    static const int unit[4]={30,1024,30,24};
    if((unsigned)id>=4||(step!=-1&&step!=1))return -4;
    const int delta=step*unit[id];
    const unsigned words[8]={code[id],0,(unsigned)delta};
    int rc=r5_send_app_input(words);
    printf("R5_ROTARY id=%d step=%d key=%08x delta=%d rc=%d\n",
           id,step,code[id],delta,rc);
    return rc;
}
#endif
