/* Battery-backed memory and physical controls for the isolated 4.00 guest.
 * No device on the Windows or WSL host is opened by this ARM program. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <fcntl.h>
#include <unistd.h>
#include <dlfcn.h>
#include <string.h>
#include <sys/mman.h>
#include <errno.h>
#include <stdlib.h>
#include <sys/stat.h>
#include "device/rotary.h"
#include "device/contacts.h"
#include "device/touch.h"
#ifndef __aarch64__
#error Guest only
#endif
#define SIZE 0x243375
#define BAK "/setting/Backup.bin"
static volatile uint32_t *box;
static unsigned char *image;
static int prepare(void){
    char path[64]={0},compat[64]={0};
    int f=open("/proc/device-tree/compatible",O_RDONLY);
    if(f<0||read(f,compat,63)<1||!strstr(compat,"linux,dummy-virt"))return 1;
    close(f);
    if(readlink("/dev/pnflasha2",path,63)<1||strcmp(path,"/dev/loop6")||
       access("/simulation/body",X_OK)||!access("/dev/mmcblk0",F_OK))return 2;
    f=open("/dev/mem",O_RDWR|O_SYNC);
    if(f<0){printf("R5_BODY_DEV error=%d\n",errno);return 3;}
    void *mem=mmap(NULL,0x400000,PROT_READ|PROT_WRITE,MAP_SHARED,f,0x5e0000000UL);
    close(f);
    if(mem==MAP_FAILED){printf("R5_BODY_MAP error=%d\n",errno);return 4;}
    box=mem;
    image=(unsigned char*)mem+65536;
    if(box[0]!=0x52355635)return 5;
    return 0;
}
/* Guest device memory requires naturally aligned accesses, including tails. */
enum {SPAN=(SIZE+63)&~63};
static unsigned char other[SPAN] __attribute__((aligned(64)));
static unsigned char primary[SPAN] __attribute__((aligned(64)));
static int load(void){
    if(box[1]){
        memcpy(primary,image,SPAN);
        if(box[1]!=SIZE||memcmp(primary+12,"BK4",4)||memcmp(primary+0xef00c,"BK4",4))return 6;
        for(int which=0;which<2;which++){
            int f=open(which?"/setting/Backup.bak":BAK,O_WRONLY|O_NOFOLLOW);
            if(f<0||write(f,primary,SIZE)!=SIZE||fsync(f)||close(f))return 7;
        }
    }
    int token=open("/tmp/r5-body",O_CREAT|O_EXCL|O_WRONLY,0600);
    if(token<0)return 8;
    close(token);
    printf("R5_BODY_LOAD bytes=%u\n",box[1]);
    return 0;
}
static unsigned value(const unsigned char *p){
    unsigned v;
    memcpy(&v,p,4);
    return v;
}
static int valid(const unsigned char *p,unsigned n){
    if(value(p+4)!=0xaaaaaaaa||memcmp(p+12,"BK4",4)||
       (unsigned long)value(p+24)+value(p+28)!=n)return 0;
    unsigned sum=0;
    for(unsigned i=0;i<n;i++)if(i<32||i>=36)sum+=p[i];
    return value(p+32)==sum;
}
static int read_image(const char *path,unsigned char *dst){
    int fd=open(path,O_RDONLY|O_NOFOLLOW);
    if(fd<0)return 0;
    int ok=lseek(fd,0,SEEK_END)==SIZE&&lseek(fd,0,SEEK_SET)==0&&read(fd,dst,SIZE)==SIZE;
    close(fd);
    return ok&&valid(dst,976988)&&valid(dst+0xef000,1393525);
}
static int snapshot(int final,int date_ok){
    void *lib=dlopen("/usr/lib/libbackup.so",RTLD_NOW|RTLD_LOCAL);
    if(!lib){printf("R5_BODY_BACKUP %s\n",dlerror());return 9;}
    int (*store)(unsigned,unsigned,const void*)=dlsym(lib,"Backup_write");
    int (*flush)(void)=dlsym(lib,"Backup_sync_all");
    int (*fetch)(unsigned,void*,int)=dlsym(lib,"Backup_nread");
    if(!store||!flush||!fetch)return 10;
    unsigned v=0;
    int n=fetch(0x2cf027d,&v,4);
    printf("R5_BODY_CROP n=%d value=%u final=%d\n",n,v,final);
    if(final){
        /* The virtual board has no battery-backed "initial setup finished"
         * notification. Mirror 4.00 appFw's paired write (+0x35b8b5c) only
         * after confirmed date entry AND completion of the in-camera setup.
         * Leave the user date, language, consent and date status untouched. */
        if(date_ok==1){
            const unsigned id[2]={0x02cf0014,0x01070140};
            unsigned flags[2]={0},zero=0;
            for(int j=0;j<2;j++)
                if(fetch(id[j],flags+j,4)!=1||flags[j]>1)return 16;
            printf("R5_SETUP_CONFIRMED app=%u upm=%u\n",flags[0],flags[1]);
            for(int j=0;j<2;j++)if(flags[j]&&
                (store(id[j]>>16,id[j],&zero)<0||
                 fetch(id[j],flags+j,4)!=1||flags[j]))return 17;
            puts("R5_SETUP_RETAINED app=0 upm=0");
        }
        unsigned original[1190];
        int fd=open("/tmp/r5-board",O_RDONLY);
        if(fd<0||read(fd,original,sizeof original)!=sizeof original)return 11;
        close(fd);
        if(store(0x112,0x1120000,original+32)<0||store(0x51,0x51004a,original)<0)return 12;
        puts("R5_BODY_SYNC begin");
        int rc=flush();
        printf("R5_BODY_SYNC rc=%d\n",rc);
        if(rc)return 13;
    }
    sync();
    int first=read_image(BAK,primary);
    int second=read_image("/setting/Backup.bak",other);
    printf("R5_BODY_FILES bin=%d:%u bak=%d:%u\n",first,value(primary+44),second,value(other+44));
    if(!first&&!second)return 14;
    memcpy(image,second&&(!first||(int)(value(other+44)-value(primary+44))>0)?other:primary,SPAN);
    printf("R5_BODY_FILE seq=%u keys=%x\n",value(image+44),value(image+0x71d08));
    if(final&&value(image+0x71d08)!=0x348)return 15;
    dlclose(lib);
    box[5]=SIZE;
    return 0;
}
static int run(int argc,char **argv){
    setvbuf(stdout,NULL,_IONBF,0);
    int rc=prepare();
    if(rc||argc!=2){printf("R5_BODY_INIT rc=%d\n",rc);return rc?rc:22;}
    if(!strcmp(argv[1],"load"))return load();
    if(strcmp(argv[1],"serve")||r5_input_init())return 20;
    puts("R5_BODY_READY");
    box[7]=1;
    for(;;){
        unsigned i=box[3];
        if(i==box[2]){usleep(12000);continue;}
        __sync_synchronize();
        volatile int *ev=(volatile int *)(box+64+(i%256)*4);
        int op=ev[0],a=ev[1],b=ev[2],c=ev[3];
        switch(op){
        case 1:rc=r5_rotary(a,b);break;
        case 2:rc=r5_shutter(a);break;
        case 3:rc=r5_touch(a,b,c);break;
        case 4:rc=r5_touch_cancel();if(!rc)rc=r5_off();break;
        case 5:case 6:
            rc=snapshot(op==5,a);
            box[6]=rc;
            __sync_synchronize();
            box[4]=i+1;
            break;
        default:rc=21;break;
        }
        printf("R5_BODY_EVENT seq=%u op=%d rc=%d\n",i+1,op,rc);
        __sync_synchronize();
        box[3]=i+1;
        if(op==5&&!rc)for(;;)sleep(1000);
        if(op==1)usleep(50000);
    }
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
