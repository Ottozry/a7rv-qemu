/* Guest board cold-start record using the original transient settings service.
 * This program has no path or numeric argument accepting an arbitrary record. */
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <fcntl.h>
#include <unistd.h>
#include <dlfcn.h>
#include <string.h>
#if !defined(__aarch64__)
#error AArch64 virtual board only
#endif

static int has(const char *path,const char *needle){
    char buf[4096];
    int fd=open(path,O_RDONLY|O_CLOEXEC);
    if(fd<0)return 0;
    ssize_t n=read(fd,buf,sizeof buf-1);
    close(fd);
    if(n<1)return 0;
    buf[n]=0;
    return strstr(buf,needle)!=NULL;
}
#ifdef R5_ORIGINAL_INIT
#include "ancestry.h"
#ifdef R5_KEEP
#define R5_VOLATILE_BACKUP() (has("/sbin/initrc/insmod_drv2","Backup_load=1 Backup_save=1") && has("/proc/mounts","/dev/nflasha2 /setting vfat rw,") && !access("/tmp/r5-body",F_OK))
#else
#define R5_VOLATILE_BACKUP() has("/sbin/initrc/insmod_drv2","load_module \"$1\" Backup_load=1 Backup_save=0")
#endif
#else
#define R5_CALLER_OK() (getppid()==1)
#define R5_VOLATILE_BACKUP() has("/init","backup.ko Backup_load=1 Backup_save=0")
#endif
static int is_board(void){
    char name[96];
    ssize_t n=readlink("/proc/self/exe",name,sizeof(name)-1);
    if(n<1)return 0;
    name[n]=0;
    return !strcmp(name,"/simulation/power") && R5_CALLER_OK() &&
        has("/proc/cmdline","root=/dev/ram0 ") && has("/proc/cmdline","rdinit=/init ") &&
        has("/proc/cmdline","console=ttyAMA0 ") && has("/version.txt","31180_08.2025103103") &&
#ifdef R5_PCIE_PEER
        has("/proc/modules","pcie_if ") && has("/proc/modules","pci_ep_cp ") &&
        !has("/proc/modules","sony_virtual_cp_transport ") && has("/proc/modules","backup ") &&
#else
        has("/proc/modules","sony_virtual_cp_transport ") && has("/proc/modules","backup ") &&
#endif
        !has("/proc/modules","upm ") && R5_VOLATILE_BACKUP() &&
        (has("/proc/device-tree/compatible","linux,dummy-virt") ||
         has("/sys/firmware/devicetree/base/compatible","linux,dummy-virt")) &&
        access("/dev/mmcblk0",F_OK) && access("/dev/sda",F_OK) && access("/dev/vda",F_OK);
}
#ifdef R5_BOARD_BUTTONS
#include "boardkeys.h"
#endif
#ifdef R5_RECALL
#include "device/recall.h"
#endif
static int run(int argc,char **argv){
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=2||!is_board()){puts("R5_POWER_NO_VIRTUAL_BOARD");return 2;}
    int full=!strcmp(argv[1],"board");
    if(!full && strcmp(argv[1],"cold") && strcmp(argv[1],"read"))return 3;
    if(!dlopen("/usr/lib/libosal_uipc.so",RTLD_NOW|RTLD_GLOBAL)){
        printf("R5_POWER_OSAL %s\n",dlerror());return 4;
    }
    void *lib=dlopen("/usr/lib/libbackup.so",RTLD_NOW|RTLD_LOCAL);
    if(!lib){printf("R5_POWER_BACKUP %s\n",dlerror());return 5;}
    int (*fetch)(uint32_t,void*,int)=dlsym(lib,"Backup_nread");
    int (*store)(uint32_t,uint32_t,const void*)=dlsym(lib,"Backup_write");
    if(!fetch||!store)return 6;
    uint32_t before[32]={0},state[32],check[32]={0};
    const uint32_t id=0x0051004a;
    int count=fetch(id,before,sizeof before);
    printf("R5_POWER_ORIGINAL n=%d mode=%u type=%u eecap=%u bis=%u\n",count,before[1],before[2],before[3],before[5]);
    if(count!=sizeof before)return 7;
#ifdef R5_KEEP
    unsigned original[1158];
    if(fetch(0x1120000,original,sizeof original)!=sizeof original)return 20;
    int fd=open("/tmp/r5-board",O_CREAT|O_EXCL|O_WRONLY,0600);
    if(fd<0||write(fd,before,128)!=128||write(fd,original,4632)!=4632||close(fd))return 21;
#endif
    if(!strcmp(argv[1],"read"))return 0;
    if(before[2] && before[2]!=1)return 8;
    memcpy(state,before,sizeof state);
    if(!state[1])state[1]=2; /* Native k_upm_setup_boot_factor_default */
    state[2]=1; /* Ordinary cold power-on */
    if(full){
        if(!state[3])state[3]=1;
        if(!state[5])state[5]=1;
    }
    int rc=store(0x51,id,state);
    if(rc<0){printf("R5_POWER_ERROR rc=%d\n",rc);return 9;}
    if(fetch(id,check,sizeof check)!=sizeof check || memcmp(state,check,sizeof state))return 10;
    printf("R5_POWER_VERIFIED profile=%s mode=%u type=%u eecap=%u bis=%u bytes=%zu save=0\n",
        argv[1],check[1],check[2],check[3],check[5],sizeof state);
#ifdef R5_BOARD_BUTTONS
#ifdef R5_RECALL
    if(recall_settings(fetch,store))return 19;
#endif
    return wire_keys(fetch,store);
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
