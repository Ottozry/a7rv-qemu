/* Called only in the virtual storage worker. The media library owns all
 * filesystem state. Let it drain its caches first, then copy allocated
 * extents of the guest tmpfs block image in ascending order. */
static B scratch[UNIT];
static int snapshot(U reason){
    if(!port[1])return 0;
    if(drive8){
        int rc=Fsys_FlushVolume(drive8);
        if(rc)return 1;
    }
    int fd=open(IMAGE,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0)return 2;
    if(dma8(2,0,0)){close(fd);return 3;}
    int rc=0;
    off_t pos=0;
    U total=0;
    while((uint64_t)pos<CAPACITY){
        off_t start=lseek(fd,pos,SEEK_DATA);
        if(start==-1){if(errno!=ENXIO)rc=4;break;}
        off_t end=lseek(fd,start,SEEK_HOLE);
        if(end<=start||(uint64_t)end>CAPACITY||(start|end)%4096){rc=5;break;}
        for(pos=start;pos<end;){
            U n=end-pos;
            if(n>UNIT)n=UNIT;
            if(pread(fd,scratch,n,pos)!=n){rc=6;break;}
            to_card8(UNIT,scratch,n);
            if(dma8(3,pos,n)){rc=7;break;}
            total+=n;
            pos+=n;
        }
        if(rc)break;
    }
    close(fd);
    if(dma8(rc?5:4,reason,0))rc=8;
    trace("snapshot bytes=%u reason=%u rc=%d",total,reason,rc);
    return rc;
}
#include "capture.h"
static void *storage(void *arg){
    (void)arg;
    for(;;){
        volatile U *q=port+128;
        U shot=q[2];
        if(shot!=q[3]){
            fence8();
            int rc=shoot(shot,q);
            trace("capture seq=%u status=%d",shot,rc);
            q[22]=rc;
            fence8();
            q[3]=shot;
        }
        U request=port[80];
        if(request!=port[81]&&q[0]==q[3]){
            port[82]=snapshot(1);
            fence8();
            port[81]=request;
        }
        usleep(10000);
    }
    return NULL;
}
