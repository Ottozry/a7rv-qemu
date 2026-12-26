/* Virtual removable-media peripheral. Only loaded inside the QEMU guest.
 * The OSAL request format follows the public A7C II RM interface. Sony's
 * own file-backed block driver, FAT/DCF and media services remain in charge. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <stdarg.h>
#include <sys/syscall.h>
#include <sys/mman.h>
#include <dlfcn.h>
#include <link.h>
#include <pthread.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <sys/uio.h>
#include <time.h>

#include "port.h"
#define RM 0x80d9016eu
#define SLOT 2
typedef unsigned U;
typedef unsigned char B;
static _Atomic B drive8;
static void *storage(void*);
static void trace(const char *fmt,...) __attribute__((format(printf,1,2)));
static void trace(const char *fmt,...){
    char buf[380];
    int saved=errno,fd=syscall(SYS_openat,AT_FDCWD,"/dev/console",O_WRONLY|O_NOCTTY|O_CLOEXEC,0);
    if(fd>=0){
        int n=snprintf(buf,sizeof buf,"R5_SD8 %d ",getpid());
        va_list ap;
        va_start(ap,fmt);
        vsnprintf(buf+n,sizeof buf-n-1,fmt,ap);
        va_end(ap);
        strcat(buf,"\n");
        syscall(SYS_write,fd,buf,strlen(buf));
        close(fd);
    }
    errno=saved;
}
int open64(const char *name,int flags,...){
    int mode=0;
    if((flags&O_CREAT) || (flags&O_TMPFILE)==O_TMPFILE){
        va_list ap;
        va_start(ap,flags);
        mode=va_arg(ap,int);
        va_end(ap);
    }
    if(!strncmp(name,"/image_",7))trace("request image %s",name);
    if(!strcmp(name,"/image_mmca")&&port&&port[1]){
        trace("media open path=%s flags=%#x",name,flags);
        name=IMAGE;
    }
    int fd=syscall(SYS_openat,AT_FDCWD,name,flags,mode);
    if(!strcmp(name,IMAGE)&&fd>=0){
        B buf[512]={0};
        long n=pread(fd,buf,sizeof buf,0);
        trace("image fd=%d len=%ld signature=%02x%02x FAT=%.8s",fd,n,buf[510],buf[511],buf+82);
    }
    return fd;
}
struct msg {
    U op;
    uint16_t version,size;
    U dst,status,tag[2],body[28];
};
_Static_assert(sizeof(struct msg)==136,"RM packet layout");
static U (*msgsize)(void*);
static int (*reserve)(U,void**,U,U),(*submit)(U,void*),(*release)(U,void*);
static void (*sender)(void*,U);
static int sendtoqueue(U endpoint,U src,const void *p,U bytes){
    void *m=NULL;
    int rc=reserve(endpoint,&m,bytes,1);
    if(rc||!m)return rc?rc:-1;
    sender(m,src);
    memcpy(m,p,bytes);
    rc=submit(endpoint,m);
    if(rc)release(endpoint,m);
    return rc;
}
static void process(void *m){
    U n=msgsize(m),update=0;
    struct msg in={0},out={0};
    if(n>=24 && n<=sizeof in){
        memcpy(&in,m,n);
        memcpy(&out,m,24);
        out.size=0;
        out.status=0x80000002;
        if(in.version!=1||n!=24u+in.size)out.status=0x80000001;
        else if(in.op==9&&in.size==112){
            out.body[0]=1;
            for(int i=0;i<3;i++){
                out.body[1+i*9]=i;
                out.body[2+i*9]=1u<<i;
            }
            U *r=out.body+1+SLOT*9;
            r[1]=1u<<SLOT;
            r[2]=port[1]?2:0;
            r[4]=32;
            out.size=112;
        }else if(in.op==2&&in.size==8&&in.body[0]==0x101+SLOT&&port[1]){
            out.body[0]=in.body[0];
            out.body[1]=3;
            out.size=8;
        }else if(in.op==3&&in.size==4){
            update=out.body[0]=in.body[0];
            out.size=4;
        }
        if(out.size)out.status=0;
        int rc=sendtoqueue(out.dst,RM,&out,24+out.size);
        trace("RM op=%u size=%u id=%#x dst=%#x status=%#x sent=%d",in.op,in.size,in.body[0],out.dst,out.status,rc);
        if(!rc&&update){
            B message[]={2,0,0,6,0,0,0};
            message[4+SLOT]=port[1]?2:0;
            trace("card channel=%d present=%u rc=%d",SLOT,port[1],sendtoqueue(update,update,message,sizeof message));
        }
    }
    int rc=release(RM,m);
    if(rc)trace("RM release error %d",rc);
}
static pthread_mutex_t lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed=PTHREAD_COND_INITIALIZER;
static void *pending[16],*ticket;
static U head,tail;
static void receive(void *m,unsigned long arg){
    (void)arg;
    trace("receive %p size=%u",m,m?msgsize(m):0);
    pthread_mutex_lock(&lock);
    if(tail-head<16){
        pending[tail++%16]=m;
        pthread_cond_signal(&changed);
        m=NULL;
    }
    pthread_mutex_unlock(&lock);
    if(m){trace("RM busy");release(RM,m);}
}
static void *worker(void *arg){
    (void)arg;
    for(;;){
        pthread_mutex_lock(&lock);
        while(tail==head)pthread_cond_wait(&changed,&lock);
        void *m=pending[head++%16];
        pthread_mutex_unlock(&lock);
        process(m);
    }
    return NULL;
}
static void *common,*fsys,*mpr;
static int (*statq)(U,void*);
int osal_stat_msgq(U id,void *buf){
    if(!statq)statq=dlsym(RTLD_NEXT,"osal_stat_msgq");
    int rc=statq(id,buf);
    U *w=buf;
    if(id==RM)trace("RM stat rc=%d %u %u %u %u",rc,w[0],w[1],w[2],w[3]);
    return rc;
}
int _ZN24InfraMediaDetectThreadRM4InitEv(void *ctx){
    int (*init)(void*)=dlsym(RTLD_NEXT,"_ZN24InfraMediaDetectThreadRM4InitEv");
    trace("RM Init %p",init);
    return init?init(ctx):-1;
}
int mcmn_drv_open(const char *path,U flags,void **result){
    int (*op)(const char*,U,void**)=dlsym(common?common:RTLD_NEXT,"mcmn_drv_open");
    int rc=op?op(path,flags,result):-1;
    trace("mcmn_drv_open path=%s flag=%#x rc=%#x",path,flags,rc);
    return rc;
}
#include "rtc.h"
static void *(*load)(const char*,int);
static void start(void){
    if(attach_card()){trace("port attach failed");_exit(125);}
    void *h=load("libosal_uipc.so",RTLD_NOW|RTLD_NOLOAD);
    if(!h){trace("missing OSAL");return;}
    int (*reg)(U,void**,void*,unsigned long)=dlsym(h,"osal_reg_msg_queue_cb");
    direct8=dlsym(h,"osal_snd_sync_direct");
    msgsize=dlsym(h,"osal_msg_size");
    reserve=dlsym(h,"osal_valloc_msg_wait");
    submit=dlsym(h,"osal_snd_msg");
    release=dlsym(h,"osal_free_msg");
    sender=dlsym(h,"osal_set_msg_src");
    if(!msgsize||!reserve||!submit||!release||!sender||!reg){
        trace("incomplete OSAL");
        return;
    }
    pthread_t t;
    int rc=pthread_create(&t,NULL,worker,NULL);
    if(!rc){
        pthread_detach(t);
        rc=reg(RM,&ticket,receive,0);
    }
    trace("RM bind=%#x",rc);
    if(!rc&&!pthread_create(&t,NULL,storage,NULL))pthread_detach(t);
    else _exit(125);
    U stats[64]={0};
    osal_stat_msgq(RM,stats);
}
void *dlopen(const char *lib,int flags){
    if(!load)load=dlvsym(RTLD_NEXT,"dlopen","GLIBC_2.17");
    void *h=load(lib,flags);
    if(!h||!lib)return h;
    if(strstr(lib,"Media")||strstr(lib,"libInfraFsys")||strstr(lib,"libmpr.")||strstr(lib,"appFw"))
        trace("load %s flags=%#x",lib,flags);
    if(strstr(lib,"libInfraFsys.so"))fsys=h;
    if(strstr(lib,"libmpr.so"))mpr=h;
    if(strstr(lib,"appFw.so")&&port){
        struct link_map *map=NULL;
        if(!dlinfo(h,RTLD_DI_LINKMAP,&map)&&map){
            port[100]=(U)map->l_addr;
            port[101]=map->l_addr>>32;
            fence8();
            port[102]=1;
        }
    }
    if(!common&&strstr(lib,"libInfraMediaCommon.so")){
        common=h;
        start();
    }
    return h;
}
void mcmn_param_init(void){
    void *h=common?common:RTLD_NEXT;
    void (*init)(void)=dlsym(h,"mcmn_param_init");
    void (*set)(U,U)=dlsym(h,"mcmn_param_setul");
    U (*get)(U)=dlsym(h,"mcmn_param_getul");
    if(!init||!set||!get)_exit(125);
    init();
    set(0x69,0);
    trace("parameters EXISTMEDIADRIVER=%u OMIT_WRITE=%u",get(0x69),get(0xf9));
}
int Fsys_Mount(const char *path,U flags,B *drive,void *extra){
    int (*mount)(const char*,U,B*,void*)=dlsym(fsys?fsys:RTLD_NEXT,"Fsys_Mount");
    int rc=mount?mount(path,flags,drive,extra):-1;
    if(!rc&&drive&&!strcmp(path,"/nondev/rm3"))drive8=*drive;
    trace("Fsys_Mount %s %#x drive=%#x rc=%#x",path,flags,drive?*drive:0,rc);
    return rc;
}
#define FS_FN(name) __typeof__(&name) next=dlsym(fsys?fsys:RTLD_NEXT,#name)
int Fsys_Open(const char *path,uint64_t *handle,U flags){
    FS_FN(Fsys_Open);
    int rc=next(path,handle,flags);
    if(strstr(path,"/DSC")||strstr(path,"/R5VIEW"))
        trace("open %.64s flags=%#x rc=%#x",path,flags,rc);
    return rc;
}
int Fsys_Mkdir(const char *path){
    FS_FN(Fsys_Mkdir);
    int rc=next(path);
    return rc;
}
int Fsys_GetFreeSpace(B drive,U *out){
    FS_FN(Fsys_GetFreeSpace);
    int rc=next(drive,out);
    if(rc)trace("space %c error=%#x",drive,rc);
    return rc;
}
int Fsys_Unmount(B drive,U flags){
    FS_FN(Fsys_Unmount);
    int rc=next(drive,flags);
    if(!rc&&drive8==drive)drive8=0;
    trace("unmount %c rc=%#x",drive,rc);
    return rc;
}
int Fsys_Write(uint64_t h,const void *p,int n){
    FS_FN(Fsys_Write);
    int rc=next(h,p,n);
    if(rc!=n)trace("write h=%lx size=%d rc=%#x",h,n,rc);
    return rc;
}
int Fsys_FlushVolume(B drive){
    FS_FN(Fsys_FlushVolume);
    int rc=next(drive);
    if(rc)trace("flush %c rc=%#x",drive,rc);
    return rc;
}
int Fsys_Close(uint64_t h){
    FS_FN(Fsys_Close);
    int rc=next(h);
    if(rc)trace("close h=%lx rc=%#x",h,rc);
    return rc;
}
#define MP_FN(name) __typeof__(&name) next=dlsym(RTLD_NEXT,#name)
int _ZN3mpr12MakeMediaProEjNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE(U id,void *s){
    MP_FN(_ZN3mpr12MakeMediaProEjNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE);
    int rc=next(id,s);
    trace("MakeMediaPro id=%u rc=%#x",id,rc);
    return rc;
}
int _ZN3mpr4time6GetLTMEPN9DefStruct9LocalTimeE(B *t){
    MP_FN(_ZN3mpr4time6GetLTMEPN9DefStruct9LocalTimeE);
    int rc=next(t);
    if(!rc && !t[2] && !t[3] && port){
        struct tm tm={0};
        int16_t zone=(int16_t)port[3];
        time_t boot=(time_t)port[2]+60*zone;
        gmtime_r(&boot,&tm);
        uint16_t year=1900+tm.tm_year;
        memcpy(t,&zone,2);
        memcpy(t+2,&year,2);
        t[4]=1+tm.tm_mon;t[5]=tm.tm_mday;t[6]=tm.tm_hour;t[7]=tm.tm_min;t[8]=tm.tm_sec;
    }
    static U seen;
    if(seen++<10)trace("GetLTM rc=%d date=%u-%u-%u %u:%u",rc,t[2]+256*t[3],t[4],t[5],t[6],t[7]);
    return rc;
}
int _ZN3mpr4UMID15CreateBasicUMIDENS0_23_MATERIAL_NO_GEN_METHODE(void *obj,U mode){
    MP_FN(_ZN3mpr4UMID15CreateBasicUMIDENS0_23_MATERIAL_NO_GEN_METHODE);
    int rc=next(obj,mode);
    trace("M4ROOT metadata rc=%#x",rc);
    return rc;
}
#include "arw_view.h"
#include "playback.h"
#include "sync.h"
__attribute__((constructor)) static void init_card(void){
    char s[128]={0};
    if(readlink("/proc/self/exe",s,sizeof s-1)>0){
        if(strstr(s,"im.elf"))unsetenv("LD_PRELOAD");
        if(strstr(s,".elf"))trace("driver %s",s);
    }
}
