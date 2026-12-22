/* Isolated aarch64 guest probe. Standard Android HAL discovery only.
   Public layout reference (LP64) android-7.1.2_r39/include/hardware/
   hardware.h and bluetooth.h from platform/hardware/libhardware.
   Require --init and exactly one provider strategy, --lazy or --obj.
   Forward the entire unmodified callback table supplied by the stock core.
   No enable, pairing, radio, or remote operations. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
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
struct iface_prefix { size_t size; int (*init)(bt_callbacks_t *); };
_Static_assert(sizeof(bt_callbacks_t)==144,"R5 stock callback table");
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


/* No substitute providers. Preserve and print dynamic loader diagnostics. */
static int probe_module(void) {
    dlerror();
    void *module=dlopen("/usr/lib/libbluetoothdefault.so",RTLD_NOW|RTLD_LOCAL);
    if (!module) { printf("R5_HAL_LOAD_BT ok=0 error=%s\n",dlerror()); return 20; }
    puts("R5_HAL_LOAD_BT ok=1");
    return 0;
}
static int stock_init(const struct iface_prefix *iface,int load_obj) {
    if (!iface || iface->size!=320 || !iface->init || !isolated_pty()) return 21;
    if (load_obj) {
        puts("R5_HAL_PROVIDER_BEGIN library=libObj.so binding=now");
        void *obj=dlopen("/usr/lib/libObj.so",RTLD_NOW|RTLD_GLOBAL);
        if (!obj) { printf("R5_HAL_PROVIDER ok=0 error=%s\n",dlerror()); return 26; }
        puts("R5_HAL_PROVIDER ok=1");
    }
    printf("R5_HAL_CORE_BEGIN binding=%s\n",load_obj?"now":"lazy");
    void *core=dlopen("/usr/lib/libInfraBluetoothCore.so",(load_obj?RTLD_NOW:RTLD_LAZY)|RTLD_LOCAL);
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
    return status?25:0;
}
static int run(int argc,char **argv) {
    setvbuf(stdout,NULL,_IONBF,0);
    if (argc!=3 || strcmp(argv[1],"--init")) return 64;
    const int load_obj=!strcmp(argv[2],"--obj");
    if (!load_obj && strcmp(argv[2],"--lazy")) return 64;
    if (!isolated_pty()) { puts("R5_HAL_REFUSE no_guest_pty"); return 65; }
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
    const int result=stock_init(iface,load_obj);
    if (dev->close) {
        rc=dev->close(dev);
        printf("R5_HAL_CLOSE rc=%d\n",rc);
        if (rc) return 18;
    }
    printf("R5_HAL_DONE init_requested=1 result=%d\n",result);
    return result;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
