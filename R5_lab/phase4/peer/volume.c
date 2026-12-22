/* Read-only loop file in the disposable RAM root. Not a host volume tool. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <fcntl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/ioctl.h>
#include <linux/loop.h>
#include <linux/fs.h>
#include <unistd.h>
#include <errno.h>
#if !defined(__aarch64__)
#error AArch64 guest only
#endif
#ifdef R5_ORIGINAL_INIT
#include "ancestry.h"
#else
#define R5_CALLER_OK() (getppid()==1)
#endif
static int contains(const char *p,const char *s){
    char buf[4096];
    int fd=open(p,O_RDONLY|O_CLOEXEC);
    if(fd<0)return 0;
    ssize_t n=read(fd,buf,sizeof buf-1);close(fd);
    if(n<=0)return 0;
    buf[n]=0;
    return strstr(buf,s)!=NULL;
}
static int check_file(const char *p,int n){
    char buf[8];
    int f=open(p,O_RDONLY|O_CLOEXEC);
    if(f<0)return 0;
    int ok=read(f,buf,sizeof buf)==n;
    close(f);
    return ok;
}
static int run(int argc,char **argv){
    (void)argv;
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=1 || !R5_CALLER_OK() || !contains("/proc/cmdline","root=/dev/ram0 ") ||
       !contains("/proc/cmdline","console=ttyAMA0 ") || !contains("/proc/cmdline","rdinit=/init ") ||
       !contains("/sys/firmware/devicetree/base/compatible","linux,dummy-virt") ||
       !contains("/version.txt","31180_08.2025103103") ||
       !access("/dev/nflasha1",F_OK) || !access("/dev/mmcblk0",F_OK) || !access("/dev/sda",F_OK))return 2;
    int image=open("/simulation/model.fat",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(image<0||lseek(image,0,SEEK_END)!=25100288||lseek(image,0,SEEK_SET)!=0)return 3;
    int drive=open("/dev/loop0",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if(drive<0){printf("R5_VOLUME_NO_LOOP errno=%d\n",errno);return 4;}
    if(ioctl(drive,LOOP_SET_FD,image)<0){printf("R5_VOLUME_BIND errno=%d\n",errno);return 5;}
    int ro=0;
    if(ioctl(drive,BLKROGET,&ro)||!ro)return 6;
    close(image);
    close(drive);
    if(symlink("/dev/loop0","/dev/nflasha1"))return 7;
    if(mkdir("/mnt",0755)&&errno!=EEXIST)return 8;
    if(mount("/dev/nflasha1","/mnt","vfat",MS_RDONLY,"posix_attr")){
        printf("R5_VOLUME_TEST_MOUNT errno=%d\n",errno);return 9;
    }
    int a=check_file("/mnt/dat2",4),b=check_file("/mnt/dat3",4),c=check_file("/mnt/dat4",2);
    int d=umount("/mnt");
    int version=check_file("/setting/updater/dat4",2);
    printf("R5_VOLUME_TEST ro=%d model=%d region=%d version=%d unmount=%d setting_version=%d\n",ro,a,b,c,d,version);
    return a&&b&&c&&version&&!d?0:10;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
