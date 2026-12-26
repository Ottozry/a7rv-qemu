/* AArch64 QEMU board only. No host virtual address or host filename. */
#ifndef __aarch64__
#error Guest only
#endif
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
#include <string.h>
#include <unistd.h>
#include <time.h>

#define IMAGE "/tmp_wbshd/card8.img"
#define CAPACITY (1UL<<30)
#define UNIT (1UL<<20)
static uint8_t *media;
static volatile uint32_t *port;
static int attach_card(void){
    if(port)return 0;
    char path[64]={0},machine[80]={0};
    int fd=open("/proc/device-tree/compatible",O_RDONLY);
    if(fd<0)return 1;
    ssize_t n=read(fd,machine,sizeof machine-1);
    close(fd);
    if(n<1||!strstr(machine,"linux,dummy-virt")||
       readlink("/dev/pnflasha2",path,sizeof path-1)<1||strcmp(path,"/dev/loop6")||
       access("/nmnt/sd8",X_OK)||!access("/dev/mmcblk0",F_OK))return 2;
    fd=open("/dev/mem",O_RDWR|O_SYNC|O_CLOEXEC);
    if(fd<0)return 3;
    uint8_t *m=mmap(NULL,8*UNIT,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0x5e1000000UL);
    close(fd);
    if(m==MAP_FAILED)return 4;
    if(*(volatile uint32_t*)m!=0x38534452u){munmap(m,8*UNIT);return 5;}
    media=m;
    port=(volatile uint32_t*)m;
    return 0;
}
static inline void fence8(void){__asm__ volatile("dmb sy":::"memory");}
/* Every command has one producer and one consumer. Publish the ticket last. */
static int dma8(unsigned cmd,unsigned off,unsigned n){
    uint32_t sn=port[64]+1;
    if(sn-1!=port[65])return -1;
    port[66]=cmd;
    port[67]=off;
    port[68]=n;
    fence8();
    port[64]=sn;
    /* A nearly full card can take longer to seal than one DMA block. */
    unsigned timeout=cmd==4?45000:6000;
    for(unsigned i=0;i<timeout;i++){
        if(port[65]==sn){fence8();return port[69]?-2:0;}
        usleep(2000);
    }
    return -3;
}
/* DMA memory is mapped as ARM device memory. Use naturally aligned accesses
 * throughout, including the last partial block of a compressed photograph. */
static inline void to_card8(unsigned offset,const void *data,unsigned bytes){
    volatile uint64_t *to=(volatile uint64_t*)(media+offset);
    const uint8_t *from=data;
    unsigned i=0;
    for(;i+8<=bytes;i+=8){
        uint64_t word;
        memcpy(&word,from+i,8);
        to[i/8]=word;
    }
    if(i<bytes){
        uint64_t word=0;
        memcpy(&word,from+i,bytes-i);
        to[i/8]=word;
    }
    fence8();
}
static inline void from_card8(void *data,unsigned offset,unsigned bytes){
    const volatile uint64_t *from=(const volatile uint64_t*)(media+offset);
    uint8_t *to=data;
    fence8();
    for(unsigned i=0;i<bytes;i+=8){
        uint64_t word=from[i/8];
        memcpy(to+i,&word,bytes-i<8?bytes-i:8);
    }
}
