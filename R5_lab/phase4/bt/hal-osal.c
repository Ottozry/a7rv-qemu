/* Isolated aarch64 guest probe. Standard Android HAL discovery only.
   Public layout reference (LP64) android-7.1.2_r39/include/hardware/
   hardware.h and bluetooth.h from platform/hardware/libhardware.
   Require an isolated QEMU guest with the owned userspace PTY.
   Forward the entire unmodified callback table supplied by the stock core.
   No scan, pairing, authentication, physical adapters or remote operations. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#if !defined(__aarch64__)
#error Only use the isolated AArch64 guest
#endif
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

struct hw_module_t;
struct hw_device_t;
struct hw_module_methods_t {
    int (*open)(const struct hw_module_t *, const char *, struct hw_device_t **);
};
struct hw_module_t {
    uint32_t tag;
    uint16_t api, hal;
    const char *id, *name, *author;
    struct hw_module_methods_t *methods;
    void *dso;
    uint64_t reserved[25];
};
struct hw_device_t {
    uint32_t tag, version;
    struct hw_module_t *module;
    uint64_t reserved[12];
    int (*close)(struct hw_device_t *);
};
typedef struct bt_callbacks_t { size_t size; void (*opaque[17])(void); } bt_callbacks_t;
struct iface_prefix {
    size_t size;
    int (*init)(bt_callbacks_t *);
    int (*enable)(bool guest_mode);
    int (*disable)(void);
};
_Static_assert(offsetof(struct iface_prefix,enable)==16 && offsetof(struct iface_prefix,disable)==24, "AOSP LP64");
_Static_assert(sizeof(bt_callbacks_t)==144,"R5 stock callback table");
typedef const struct iface_prefix *(*getter_t)(void);
struct bluetooth_device_t { struct hw_device_t common; getter_t get; };
_Static_assert(sizeof(struct hw_module_t)==248, "LP64 HAL module");
_Static_assert(offsetof(struct bluetooth_device_t,get)==120, "LP64 Bluetooth getter");


static int read_file(const char *file,char *buf,size_t cap) {
    int fd=open(file,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) return 0;
    ssize_t n=read(fd,buf,cap-1);
    close(fd);
    if (n<1 || n>=(ssize_t)cap-1) return 0;
    buf[n]=0;
    buf[strcspn(buf,"\r\n")]=0;
    return 1;
}
static int link_eq(const char *path,const char *expected) {
    char target[96];
    ssize_t n=readlink(path,target,sizeof target);
    return n==(ssize_t)strlen(expected) && !memcmp(target,expected,(size_t)n);
}
/* The stock kernel creates GRE/IPIP virtual interfaces at boot. No driver,
   physical device or active tunnel is allowed. Require the exact sysfs paths
   observed in the isolated QEMU baseline and IFF_UP clear for all tunnels. */
static int inactive_virtual(const char *name) {
    if (strcmp(name,"lo") && strcmp(name,"gre0") && strcmp(name,"gretap0") && strcmp(name,"tunl0")) return 0;
    char path[96],expected[96],buf[40];
    if (strlen(name)>8) return 0;
    snprintf(path,sizeof path,"/sys/class/net/%.8s",name);
    snprintf(expected,sizeof expected,"../../devices/virtual/net/%.8s",name);
    if (!link_eq(path,expected)) return 0;
    if (!strcmp(name,"lo")) return 1;
    snprintf(path,sizeof path,"/sys/class/net/%.8s/flags",name);
    if (!read_file(path,buf,sizeof buf)) return 0;
    if (strncmp(buf,"0x",2) || !buf[2] || buf[2+strspn(buf+2,"0123456789abcdefABCDEF")]) return 0;
    if (!strchr("02468aceACE",buf[strlen(buf)-1])) return 0;
    printf("R5_POWER_KERNEL_TUNNEL name=%s up=0\n",name);
    return 1;
}
static int no_adapters(const char *path,int require_net) {
    DIR *d=opendir(path);
    if (!d) return !require_net && errno==ENOENT;
    struct dirent *item;
    int ok=1;
    errno=0;
    while ((item=readdir(d))) {
        const char *n=item->d_name;
        if (!strcmp(n,".") || !strcmp(n,"..") || (require_net && inactive_virtual(n))) { errno=0; continue; }
        ok=0;
        break;
    }
    if (errno) ok=0;
    closedir(d);
    return ok;
}
static int isolated_pty(void) {
    char boot[4096],pid[32],exe[80],port[40];
    if (!link_eq("/proc/self/exe","/simulation/hal-osal") ||
        !read_file("/proc/cmdline",boot,sizeof boot) || !strstr(boot,"root=/dev/ram0") ||
        !strstr(boot,"rdinit=/init") || !strstr(boot,"earlycon=pl011,0x09000000")) {
        puts("R5_POWER_REFUSE stage=guest"); return 0;
    }
    if (!no_adapters("/sys/class/net",1) || !no_adapters("/sys/class/bluetooth",0)) {
        puts("R5_POWER_REFUSE stage=adapters"); return 0;
    }
    if (!read_file("/tmp/r5-hci.pid",pid,sizeof pid) || !pid[0] || pid[strspn(pid,"0123456789")]) return 0;
    snprintf(exe,sizeof exe,"/proc/%s/exe",pid);
    if (!link_eq(exe,"/simulation/virtual-hci") || !read_file("/tmp/r5-hci.port",port,sizeof port) ||
        strncmp(port,"/dev/pts/",9) || !port[9] || port[9+strspn(port+9,"0123456789")] ||
        !link_eq("/dev/ttyAMA3",port)) return 0;
    int fd=open(port,O_RDWR|O_NOCTTY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    if (fd<0) return 0;
    struct stat st;
    int good=!syscall(SYS_fstat,fd,&st) && S_ISCHR(st.st_mode) && major(st.st_rdev)==136 && isatty(fd);
    close(fd);
    return good;
}
/* No substitute providers. Preserve and print dynamic loader diagnostics. */
static int vendor_lookup(const char *stage) {
    dlerror();
    void *vendor=dlopen("/usr/lib/libbt-vendor.so",RTLD_NOW|RTLD_LOCAL);
    if (!vendor) {
        printf("R5_VENDOR_LOAD stage=%s ok=0 error=%s\n",stage,dlerror());
        return 0;
    }
    const int present=dlsym(vendor,"BLUETOOTH_VENDOR_LIB_INTERFACE")!=NULL;
    printf("R5_VENDOR_LOAD stage=%s ok=1 interface=%d\n",stage,present);
    return dlclose(vendor)==0 && present;
}
static int probe_module(void) {
    dlerror();
    void *module=dlopen("/usr/lib/libbluetoothdefault.so",RTLD_NOW|RTLD_LOCAL);
    if (!module) { printf("R5_HAL_LOAD_BT ok=0 error=%s\n",dlerror()); return 20; }
    puts("R5_HAL_LOAD_BT ok=1");
    return 0;
}
static int stock_init(const struct iface_prefix *iface) {
    if (!iface || iface->size!=320 || !iface->init || !isolated_pty()) return 21;
    puts("R5_HAL_CORE_BEGIN binding=lazy");
    void *core=dlopen("/usr/lib/libInfraBluetoothCore.so",RTLD_LAZY|RTLD_LOCAL);
    if (!core) { printf("R5_HAL_CORE ok=0 error=%s\n",dlerror()); return 22; }
    dlerror();
    bt_callbacks_t *table=dlsym(core,"wrapper_server_dm_callbacks");
    if (!table) { printf("R5_HAL_CALLBACKS ok=0 error=%s\n",dlerror()); return 23; }
    Dl_info desc={0};
    void *extra=NULL;
    if (!dladdr1(table,&desc,&extra,RTLD_DL_SYMENT) || !extra ||
        !desc.dli_sname || strcmp(desc.dli_sname,"wrapper_server_dm_callbacks") ||
        desc.dli_saddr!=(void *)table || ((ElfW(Sym) *)extra)->st_size!=sizeof *table ||
        table->size!=sizeof *table) return 24;
    printf("R5_HAL_CALLBACKS stock=1 size=%zu\n",table->size);
    puts("R5_HAL_INIT_BEGIN enable_called=0");
    int status=iface->init(table);
    printf("R5_HAL_INIT rc=%d enable_called=0\n",status);
    if (status) return 25;
    if (!iface->enable || !iface->disable || !isolated_pty()) return 27;
    puts("R5_POWER_BEGIN virtual_pty=1");
    int rc=iface->enable(false);
    printf("R5_POWER_REQUEST rc=%d\n",rc);
    if (rc) return 28;
    for (int tick=1;tick<=3;tick++) {
        sleep(1);
        printf("R5_POWER_SAMPLE tick=%d bt_sock=%d ctrl=%d\n",tick,
            access("/tmp_bt/bt_sock",F_OK)==0,access("/tmp_bt/wcnssfilter_ctrl",F_OK)==0);
    }
    puts("R5_POWER_DISABLE_BEGIN");
    rc=iface->disable();
    printf("R5_POWER_DISABLE rc=%d\n",rc);
    sleep(1);
    /* The stock device close method performs the corresponding cleanup. */
    return rc?29:0;
}
static int run(int argc,char **argv) {
    setvbuf(stdout,NULL,_IONBF,0);
    if (argc!=2 || strcmp(argv[1],"--qemu-pty")) return 64;
    alarm(15);
    if (!isolated_pty()) { puts("R5_HAL_REFUSE no_guest_pty"); return 65; }
    /* Lookup only. No direct invocation of any vendor method. Verify the
       provider separately before asking the normal HAL to own the library. */
    vendor_lookup("before_osal");
    void *osal=dlopen("/usr/lib/libosal_uipc.so",RTLD_NOW|RTLD_GLOBAL);
    if (!osal) { printf("R5_VENDOR_OSAL ok=0 error=%s\n",dlerror()); return 30; }
    puts("R5_VENDOR_OSAL ok=1");
    if (!vendor_lookup("after_osal")) return 31;
    puts("R5_HAL_BEGIN api=hw_get_module id=bluetooth");
    void *lib=dlopen("/usr/lib/libhardware.so",RTLD_NOW|RTLD_GLOBAL);
    if (!lib) { printf("R5_HAL_FAIL stage=dlopen error=%s\n",dlerror()); return 10; }
    typedef int (*lookup_t)(const char *,const struct hw_module_t **);
    lookup_t lookup=(lookup_t)dlsym(lib,"hw_get_module");
    if (!lookup) { printf("R5_HAL_FAIL stage=dlsym error=%s\n",dlerror()); return 11; }
    const struct hw_module_t *mod=NULL;
    dlerror();
    int rc=lookup("bluetooth",&mod);
    printf("R5_HAL_LOOKUP rc=%d module=%d\n",rc,mod!=NULL);
    if (rc || !mod) {
        const char *e=dlerror();
        if (e) printf("R5_HAL_LOOKUP_ERROR %s\n",e);
        probe_module();
        return 12;
    }
    if (mod->tag!=0x48574d54 || !mod->id || strcmp(mod->id,"bluetooth")) return 12;
    printf("R5_HAL_MODULE id=bluetooth api=%u hal=%u open=%d dso=%d\n",
        mod->api,mod->hal,mod->methods && mod->methods->open,mod->dso!=NULL);
    if (mod->api!=1 || mod->hal!=0 || !mod->methods || !mod->methods->open || !mod->dso) return 13;
    getter_t exported=(getter_t)dlsym(mod->dso,"bluetooth__get_bluetooth_interface");
    if (!exported) { printf("R5_HAL_FAIL stage=getter_export error=%s\n",dlerror()); return 14; }
    struct hw_device_t *dev=NULL;
    rc=mod->methods->open(mod,"bluetooth",&dev);
    printf("R5_HAL_OPEN rc=%d device=%d\n",rc,dev!=NULL);
    if (rc || !dev || dev->tag!=0x48574454 || dev->module!=mod) return 15;
    getter_t get=((struct bluetooth_device_t *)dev)->get;
    printf("R5_HAL_DEVICE version=%u getter_match=%d close=%d\n",
        dev->version,get==exported,dev->close!=NULL);
    if (get!=exported) return 16;
    const struct iface_prefix *iface=get();
    printf("R5_HAL_INTERFACE present=%d size=%zu init_requested=1 enable_called=0\n",
        iface!=NULL,iface?iface->size:0);
    if (!iface || iface->size<sizeof(size_t)) return 17;
    const int result=stock_init(iface);
    if (dev->close) {
        rc=dev->close(dev);
        printf("R5_HAL_CLOSE rc=%d\n",rc);
        if (rc) return 18;
    }
    printf("R5_HAL_DONE init_requested=1 result=%d\n",result);
    alarm(0);
    return result;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
