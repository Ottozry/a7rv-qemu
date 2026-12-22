/* Only probe the slave matching the guest's own running virtual-hci process. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <unistd.h>
#if !defined(__aarch64__)
#error "Only run this program in the AArch64 lab guest"
#endif
static int expect(int fd, const uint8_t *cmd, size_t n, const uint8_t *expected, size_t count) {
    uint8_t buf[24];
    if (count > sizeof buf || write(fd,cmd,n)!=(ssize_t)n) return 1;
    size_t actual=0;
    while (actual<count) {
        struct pollfd d={fd,POLLIN,0};
        if (poll(&d,1,2000)!=1 || !(d.revents & POLLIN)) return 2;
        ssize_t rc=read(fd,buf+actual,count-actual);
        if (rc<=0) return 3;
        actual+=(size_t)rc;
    }
    return memcmp(expected,buf,count)?4:0;
}
static int run(int argc,char **argv){
    struct stat st;
    if (argc!=3 || strncmp(argv[1],"/dev/pts/",9) || !argv[1][9] ||
        argv[1][9+strspn(argv[1]+9,"0123456789")] || !*argv[2] || argv[2][strspn(argv[2],"0123456789")]) return 1;
    char exe[96],link[128];
    int n=snprintf(exe,sizeof exe,"/proc/%s/exe",argv[2]);
    if(n<=0 || n>=(int)sizeof exe)return 1;
    ssize_t z=readlink(exe,link,sizeof link-1);
    if(z<1)return 1;
    link[z]=0;
    if(strcmp(link,"/simulation/virtual-hci"))return 1;
    int fd=open(argv[1],O_RDWR|O_NOCTTY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if(fd<0 || syscall(SYS_fstat,fd,&st) || !S_ISCHR(st.st_mode) || major(st.st_rdev)!=136 || !isatty(fd))return 2;
    const uint8_t reset[]={1,3,12,0};
    const uint8_t reset_reply[]={4,14,4,1,3,12,0};
    const uint8_t version[]={1,1,16,0};
    const uint8_t version_reply[]={4,14,12,1,1,16,0,9,1,0,9,255,255,1,0};
    int rc=expect(fd,reset,sizeof reset,reset_reply,sizeof reset_reply);
    if(!rc)rc=expect(fd,version,sizeof version,version_reply,sizeof version_reply);
    if(close(fd)<0)return 5;
    if(rc)return 10+rc;
    puts("R5_HCI_LOOP_OK source=lab-only reset=1 read_local_version=1");
    return 0;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
