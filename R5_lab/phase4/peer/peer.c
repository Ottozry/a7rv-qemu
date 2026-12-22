/* Local guest service for an isolated QEMU /init only. No network, no files
 * on a camera, no external input, no arbitrary destinations, no retry on send. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
#include <errno.h>
#include <limits.h>
#include <fcntl.h>
#include "model.h"

#if !defined(__aarch64__)
#error guest only
#endif
#define ROOT "/sys/kernel/debug/r5_cp_counts/"
static uint64_t ms(void){
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t))return 0;
    return (uint64_t)t.tv_sec*1000+t.tv_nsec/1000000;
}
static int read_line(const char *p,char *b,size_t size){
    int fd=open(p,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0)return 0;
    ssize_t n=read(fd,b,size-1);
    close(fd);
    if(n<1||n>=(ssize_t)size-1)return 0;
    b[n]=0;b[strcspn(b,"\r\n")]=0;
    return 1;
}
static int isolated(void){
    char b[4096];
    ssize_t n=readlink("/proc/self/exe",b,sizeof(b)-1);
    if(n<=0)return 0;
    b[n]=0;
    return !strcmp(b,"/simulation/peer") && !access("/simulation/sony_virtual_cp_transport.ko",R_OK)
        && read_line("/version.txt",b,sizeof b) && !strcmp(b,"31180_08.2025103103")
        && read_line("/proc/cmdline",b,sizeof b) && strstr(b,"root=/dev/ram0 ")
        && strstr(b,"rdinit=/init ") && strstr(b,"console=ttyAMA0 ")
        && !access(ROOT"groups",R_OK) && access("/dev/mmcblk0",F_OK) && access("/dev/sda",F_OK);
}
static unsigned scalar(const char *path){
    char b[48];
    if(!read_line(path,b,sizeof b)||!*b)return UINT_MAX;
    unsigned long x=0;
    for(char *p=b;*p;p++){
        if(*p<'0'||*p>'9')return UINT_MAX;
        x=10*x+(*p-'0');
        if(x>=UINT_MAX)return UINT_MAX;
    }
    return (unsigned)x;
}
static unsigned field(unsigned bin,char what){
    char p[128];
    snprintf(p,sizeof p,ROOT"g%02u%c",bin,what);
    return scalar(p);
}
static struct request lookup(unsigned i){
    return (struct request){field(i,'s'),field(i,'d'),field(i,'c'),field(i,'b'),field(i,'h')};
}
static int stable(void){
    unsigned a=scalar(ROOT"accepted");
    return a!=UINT_MAX && !scalar(ROOT"faulted") && !scalar(ROOT"retained") &&
        !scalar(ROOT"inflight") && scalar(ROOT"released")==a &&
        scalar(ROOT"recorded")==a && scalar(ROOT"accepted")==a;
}
static int send_answer(const struct answer *r){
    void *lib=dlopen("/usr/lib/libosal_uipc.so",RTLD_NOW|RTLD_GLOBAL);
    if(!lib){printf("R5_PEER_LOAD_ERROR %s\n",dlerror());return 10;}
    int (*alloc_msg)(uint32_t,void**,uint32_t,uint32_t)=dlsym(lib,"osal_valloc_msg_wait");
    void (*set_src)(void*,uint32_t)=dlsym(lib,"osal_set_msg_src");
    int (*send_msg)(uint32_t,void*)=dlsym(lib,"osal_snd_msg");
    int (*free_msg)(uint32_t,void*)=dlsym(lib,"osal_free_msg");
    if(!alloc_msg||!set_src||!send_msg||!free_msg)return 11;
    void *p=NULL;
    int rc=alloc_msg(r->dst,&p,r->bytes,1);
    if(rc||!p){printf("R5_PEER_ALLOCATION rc=%d\n",rc);return 12;}
    memcpy(p,r->words,r->bytes);
    set_src(p,r->src);
    rc=send_msg(r->dst,p);
    int release=rc?free_msg(r->dst,p):0;
    printf("R5_PEER_DELIVERY t_ms=%lu src=0x%08x dst=0x%08x cmd=%u status=%u bytes=%u rc=%d returned=%d free_rc=%d\n",
        (unsigned long)ms(),r->src,r->dst,r->words[0],r->words[1],r->bytes,rc,!!rc,release);
    return rc?13:0;
}
static int run(int argc,char **argv){
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=2||!isolated()){puts("R5_PEER_UNAVAILABLE isolation");return 2;}
    unsigned delay;
    if(!strcmp(argv[1],"delayed"))delay=3000;
    else if(!strcmp(argv[1],"prompt"))delay=0;
    else if(!strcmp(argv[1],"control"))delay=UINT_MAX;
    else return 3;
    printf("R5_PEER_ARMED mode=%s t_ms=%lu\n",argv[1],(unsigned long)ms());
    unsigned cursor=0;
    for(unsigned iteration=0;iteration<2400;iteration++){
        usleep(20000);
        unsigned n=scalar(ROOT"groups");
        if(n>32 || n<cursor)return 4;
        while(cursor<n){
            unsigned bin=cursor;
            struct request x=lookup(bin);
            if(!x.hits||x.hits==UINT_MAX||x.src==UINT_MAX||x.dst==UINT_MAX||x.bytes==UINT_MAX)break;
            struct answer a;
            if(plan(&x,&a,1,0)!=IDLE_CLOSE){cursor++;continue;}
            if(!stable())break;
            uint64_t start=ms();
            printf("R5_PEER_MATCH t_ms=%lu bin=%u src=0x%08x dst=0x%08x cmd=%u bytes=%u mode=%s\n",
                (unsigned long)start,bin,x.src,x.dst,x.cmd,x.bytes,argv[1]);
            if(delay==UINT_MAX)return 0;
            if(delay)usleep(delay*1000);
            for(unsigned tries=0;tries<100;tries++){
                struct request y=lookup(bin);
                if(memcmp(&x,&y,sizeof x)||!isolated())return 5;
                if(stable()){
#ifdef R5_EACH
                    /* Each newly created reply queue is a distinct request. */
                    int rc=send_answer(&a);
                    if(rc)return rc;
                    cursor++;
                    break;
#else
                    return send_answer(&a);
#endif
                }
                usleep(5000);
            }
#ifdef R5_EACH
            if(cursor>bin)continue;
#endif
            return 6;
        }
    }
    puts("R5_PEER_WINDOW_END");
    return 7;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
