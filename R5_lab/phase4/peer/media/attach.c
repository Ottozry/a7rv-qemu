/* Connect the five original filesystem images to guest RAM loop devices
 * only. There are no arguments, writable block endpoints, or host files. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/ioctl.h>
#include <linux/loop.h>
#include <linux/fs.h>
#ifndef __aarch64__
#error The only deployment target is the ARM64 VM.
#endif
static int has(const char *p,const char *s)
{
    char b[2048];
    int f=open(p,O_RDONLY|O_CLOEXEC);
    if(f<0)return 0;
    int n=read(f,b,sizeof(b)-1);
    close(f);
    if(n<=0)return 0;
    b[n]=0;
    return strstr(b,s)!=NULL;
}

struct r5_image {
    const char *file,*loop,*label;
    long bytes;
};
static const struct r5_image fs[]={
    {"/images/boot","/dev/loop1",NULL,5218304},
    {"/images/root","/dev/loop2","/dev/pnflasha7",5222400},
    {"/images/apps","/dev/loop3","/dev/pnflasha15",410652672},
    {"/images/sys","/dev/loop4","/dev/pnflasha3",31803392},
    {"/images/cp","/dev/loop5","/dev/pnflasha8",24531968},
};
static int assign(const struct r5_image *r)
{
    int f=open(r->file,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    struct stat st;
    if(f<0||syscall(SYS_fstat,f,&st)||!S_ISREG(st.st_mode)||st.st_size!=r->bytes)return 11;
    int l=open(r->loop,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(l<0||syscall(SYS_fstat,l,&st)||!S_ISBLK(st.st_mode))return 12;
    if(ioctl(l,LOOP_SET_FD,f)<0)return 13;
    uint64_t size=0;
    int ro=0;
    if(ioctl(l,BLKROGET,&ro)||!ro||ioctl(l,BLKGETSIZE64,&size)||size!=(uint64_t)r->bytes)return 14;
    close(l);
    close(f);
    if(r->label && symlink(r->loop,r->label))return 15;
    printf("R5_IMAGE_MOUNT file=%s loop=%s target=%s bytes=%ld ro=%d\n",
           r->file,r->loop,r->label?r->label:"initrd",r->bytes,ro);
    return 0;
}
#ifdef R5_GUEST_SCRATCH
#include "scratch.h"
#endif
static int run(int n,char **v)
{
    setvbuf(stdout,NULL,_IONBF,0);
    if(n!=1 || strcmp(v[0],"/nmnt/attach") || getppid()!=1 ||
       !has("/proc/cmdline","rdinit=/init ") || !has("/proc/cmdline","root=/dev/ram0 ") ||
       !has("/proc/cmdline","earlycon=pl011,0x09000000") ||
       !has("/sys/firmware/devicetree/base/compatible","linux,dummy-virt") ||
       !access("/dev/mmcblk0",F_OK)||!access("/dev/vda",F_OK)||!access("/dev/sda",F_OK)||
       !access("/dev/nflasha7",F_OK)||!access("/dev/nflasha15",F_OK))return 10;
    for(unsigned i=0;i<sizeof(fs)/sizeof(fs[0]);i++){
        int rc=assign(fs+i);
        if(rc){
            printf("R5_IMAGE_ERROR image=%u errno=%d rc=%d\n",i,errno,rc);
            return rc;
        }
    }
#ifdef R5_GUEST_SCRATCH
    return scratch_all();
#else
    return 0;
#endif
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
