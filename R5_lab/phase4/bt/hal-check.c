/* Isolated aarch64 guest probe. Standard Android HAL discovery only.
   Public layout reference (LP64) android-7.1.2_r39/include/hardware/
   hardware.h and bluetooth.h from platform/hardware/libhardware.
   No callbacks, init, enable, or remote operations. */
#define _GNU_SOURCE
#include <dlfcn.h>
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
struct iface_prefix { size_t size; };
typedef const struct iface_prefix *(*getter_t)(void);
struct bluetooth_device_t { struct hw_device_t common; getter_t get; };
_Static_assert(sizeof(struct hw_module_t)==248, "LP64 HAL module");
_Static_assert(offsetof(struct bluetooth_device_t,get)==120, "LP64 Bluetooth getter");

static int isolated_pty(void) {
    char path[40];
    ssize_t count=readlink("/dev/ttyAMA3",path,sizeof path-1);
    if (count<10 || count>11) return 0;
    path[count]=0;
    return !strncmp(path,"/dev/pts/",9) && strspn(path+9,"0123456789")==((size_t)count-9)
        && access("/simulation/virtual-hci",X_OK)==0 && access("/tmp/r5-hci.pid",R_OK)==0;
}

static int run(int argc,char **argv) {
    setvbuf(stdout,NULL,_IONBF,0);
    const int enumerate=argc==2 && !strcmp(argv[1],"--enumerate");
    if (argc!=1 && !enumerate) return 64;
    if (!isolated_pty()) { puts("R5_HAL_REFUSE no_guest_pty"); return 65; }
    puts("R5_HAL_BEGIN api=hw_get_module id=bluetooth");
    void *lib=dlopen("/usr/lib/libhardware.so",RTLD_NOW|RTLD_LOCAL);
    if (!lib) { printf("R5_HAL_FAIL stage=dlopen error=%s\n",dlerror()); return 10; }
    typedef int (*lookup_t)(const char *,const struct hw_module_t **);
    lookup_t lookup=(lookup_t)dlsym(lib,"hw_get_module");
    if (!lookup) { printf("R5_HAL_FAIL stage=dlsym error=%s\n",dlerror()); return 11; }
    const struct hw_module_t *mod=NULL;
    int rc=lookup("bluetooth",&mod);
    printf("R5_HAL_LOOKUP rc=%d module=%d\n",rc,mod!=NULL);
    if (rc || !mod || mod->tag!=0x48574d54 || !mod->id || strcmp(mod->id,"bluetooth")) return 12;
    printf("R5_HAL_MODULE id=bluetooth api=%u hal=%u open=%d dso=%d\n",
        mod->api,mod->hal,mod->methods && mod->methods->open,mod->dso!=NULL);
    if (enumerate) return 0;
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
    printf("R5_HAL_INTERFACE present=%d size=%zu init_called=0 enable_called=0\n",
        iface!=NULL,iface?iface->size:0);
    if (!iface || iface->size<sizeof(size_t)) return 17;
    if (dev->close) {
        rc=dev->close(dev);
        printf("R5_HAL_CLOSE rc=%d\n",rc);
        if (rc) return 18;
    }
    puts("R5_HAL_DONE stage=get_bluetooth_interface");
    return 0;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
