#define _GNU_SOURCE
#include "port.h"
static uint8_t buf[UNIT];
int main(void){
    int rc=attach_card();
    if(rc){printf("R5_SD8 port error=%d\n",rc);return 1;}
    int fd=open(IMAGE,O_CREAT|O_EXCL|O_RDWR|O_NOFOLLOW,0600);
    if(fd<0||ftruncate(fd,CAPACITY))return 2;
    unsigned total=0,last=0;
    for(;;){
        if(dma8(1,0,0))return 3;
        uint32_t pos=port[70],n=port[71];
        if(!n)break;
        if(n>UNIT||pos<last||pos>CAPACITY-n||(pos|n)%4096)return 4;
        from_card8(buf,UNIT,n);
        if(pwrite(fd,buf,n,pos)!=n)return 5;
        last=pos+n;
        total+=n;
    }
    close(fd);
    printf("R5_SD8 card restore bytes=%u inserted=%u\n",total,port[1]);
    return total?0:6;
}
