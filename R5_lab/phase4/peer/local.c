/* Local OSAL peers in the RAM-only guest. No host hardware or data access. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#ifdef R5_PCIE_PEER
/* This read-only diagnostic belongs to the simulated endpoint only.
 * It never carries an OSAL packet. The kernel owns the four link rings. */
static int peer_status(unsigned *frames){
    uint32_t id=0,status=0;
    int fd=open("/sys/bus/pci/devices/0000:01:00.0/config",O_RDONLY|O_CLOEXEC);
    if(fd<0)return 0;
    int ok=read(fd,&id,4)==4 && id==0x11001556 && lseek(fd,0xe4,SEEK_SET)==0xe4 &&
        read(fd,&status,4)==4 && (status>>16)==0x5250;
    close(fd);
    if(ok && frames)*frames=status&0xffff;
    return ok;
}
#endif
#ifdef R5_OSD
#ifndef R5_AREA_ONLY
#include "device/osd.h"
#endif
#ifdef R5_AREA
#include "device/area.h"
#endif
#ifdef R5_AREA_ONLY
#define SELF "/simulation/lens"
#ifdef R5_PCIE_PEER
static unsigned panel_presents(void){
    unsigned frames=0;
    (void)peer_status(&frames);
    return frames;
}
#else
/* No display queue is consumed by this service. The debugfs counter
 * records calls by LIRO after the virtual transport accepted 0x2002. */
static unsigned panel_presents(void){
    char text[24];
    int fd=open("/sys/kernel/debug/r5_cp_counts/presents",O_RDONLY);
    if(fd<0)return 0;
    ssize_t n=read(fd,text,sizeof(text));
    close(fd);
    unsigned value=0;
    for(ssize_t i=0;i<n&&text[i]>='0'&&text[i]<='9';++i)
        value=10*value+(text[i]-'0');
    return value;
}
#endif
#else
#define SELF "/simulation/osd"
#endif
#else
#include "device/axis.h"
#define SERVICE 0x00930101u
#define SELF "/simulation/bus"
#endif
#if !defined(__aarch64__)
#error AArch64 guest only
#endif
static int available(void){
    char b[4096];
    ssize_t n=readlink("/proc/self/exe",b,sizeof(b)-1);
    if(n<1)return 0;
    b[n]=0;
#ifdef R5_PCIE_PEER
    if(strcmp(b,SELF)||!access("/dev/vda",F_OK))return 0;
    int dt=open("/sys/firmware/devicetree/base/compatible",O_RDONLY|O_CLOEXEC);
    if(dt<0)return 0;
    n=read(dt,b,sizeof b-1);
    close(dt);
    if(n<1)return 0;
    b[n]=0;
    if(strcmp(b,"linux,dummy-virt")||!peer_status(NULL))return 0;
#else
    if(strcmp(b,SELF)||access("/sys/kernel/debug/r5_cp_counts/groups",R_OK))return 0;
#endif
    int f=open("/proc/cmdline",O_RDONLY);
    if(f<0)return 0;
    n=read(f,b,sizeof b-1);
    close(f);
    if(n<1)return 0;
    b[n]=0;
    return strstr(b,"root=/dev/ram0 ") && strstr(b,"rdinit=/init ") && strstr(b,"console=ttyAMA0 ") &&
        access("/dev/mmcblk0",F_OK)&&access("/dev/sda",F_OK);
}
static int run(int argc,char **argv){
    (void)argv;
    setvbuf(stdout,NULL,_IONBF,0);
    if(argc!=1||!available())return 2;
    void *d=dlopen("/usr/lib/libosal_uipc.so",RTLD_NOW|RTLD_GLOBAL);
    if(!d){puts("R5_BUS_UNAVAILABLE");return 3;}
#ifndef R5_AREA_ONLY
    int (*receive)(uint32_t,void**,uint32_t)=dlsym(d,"osal_rcv_msg_tmo");
    int (*length)(const void*)=dlsym(d,"osal_msg_size");
#endif
    int (*alloc)(uint32_t,void**,uint32_t,uint32_t)=dlsym(d,"osal_valloc_msg_wait");
    void (*setsrc)(void*,uint32_t)=dlsym(d,"osal_set_msg_src");
    int (*send)(uint32_t,void*)=dlsym(d,"osal_snd_msg");
    int (*release)(uint32_t,void*)=dlsym(d,"osal_free_msg");
    if(!alloc||!setsrc||!send||!release)return 4;
#ifndef R5_AREA_ONLY
    if(!receive||!length)return 4;
#endif
#ifdef R5_OSD
#ifndef R5_AREA_ONLY
    uint32_t (*source)(const void*)=dlsym(d,"osal_get_msg_src");
    if(!source)return 4;
    printf("R5_OSD_READY id=0x%08x mode=local_panel\n",OSD_CTL);
    uint32_t route=OSD_CTL,phase=0;
    unsigned swaps=0,configs=0;
#else
    unsigned swaps=0;
    puts("R5_LENS_READY trigger=liro");
#endif
#ifdef R5_AREA
    void *lib=dlopen("/usr/lib/libbackup.so",RTLD_NOW|RTLD_LOCAL);
    if(!lib)return 4;
    int (*read_setting)(uint32_t,void*,int)=dlsym(lib,"Backup_nread");
    if(!read_setting)return 4;
    struct area_service imager=AREA_INITIAL;
#endif
    for(;;){
#ifndef R5_AREA_ONLY
        void *p=NULL;
        int rc=receive(route,&p,0xffffffff);
        if(rc||!p){printf("R5_OSD_RX_FAIL route=%x rc=%d\n",route,rc);return 5;}
        int n=length(p);
        uint32_t src=source(p),w[9]={0};
        if(n>0)memcpy(w,p,(size_t)n>sizeof w?sizeof w:(size_t)n);
        rc=release(route,p);
        if(rc){printf("R5_OSD_FREE_FAIL rc=%d\n",rc);return 6;}
        unsigned op=w[0]&0xffff;
        if(route==OSD_CTL){
            if(op!=0x1002){
                if(configs++<12)printf("R5_OSD_CONFIG src=%x op=%x n=%d\n",src,op,n);
                continue;
            }
            route=osd_route(src,w,n);
            if(!route){
                printf("R5_OSD_CONTROL_REJECT src=%x n=%d kind=%x\n",src,n,w[2]);
                return 7;
            }
            phase=w[2];
            continue;
        }
        uint32_t code=osd_complete(route,phase,src,w,n);
        if(!code){
            printf("R5_OSD_FRAME_REJECT route=%x src=%x n=%d kind=%x cmd=%x unit=%x wh=%x rect=%x,%x\n",
                route,src,n,phase,op,w[2],w[5],w[6],w[7]);return 8;
        }
        /* A display chip with a single local 640x480 scanout. No CP overlay.
         * libObj will release its own semaphore in ExternalOSDIF. */
        void *ans=NULL;
        rc=alloc(OSD_CLIENT,&ans,8,1);
        if(rc||!ans){printf("R5_OSD_ALLOC_FAIL rc=%d\n",rc);return 9;}
        uint32_t reply[2]={code,0};
        memcpy(ans,reply,sizeof reply);
        setsrc(ans,OSD_CTL);
        rc=send(OSD_CLIENT,ans);
        if(rc){release(OSD_CLIENT,ans);printf("R5_OSD_SEND_FAIL rc=%d\n",rc);return 10;}
        ++swaps;
#else
        usleep(160000);
        swaps=panel_presents();
#endif
#ifdef R5_AREA
#ifdef R5_AREA_ONLY
        if(swaps>=3){
#else
        if(swaps>=40 && !((swaps-40)%8)){
#endif
            uint32_t payload[8]={0};
#ifdef R5_FULL
            /* Use a larger scratch buffer to reject a changed item length.
               Never read other keys or cache a failed reply. */
            uint32_t prior=imager.value;
#endif
            int count=read_setting(AREA_SETTING,payload,sizeof payload);
            int changed=area_observe(&imager,count,payload[0]);
#ifdef R5_FULL
            if(prior!=imager.value)
                printf("\nR5_AREA_READ reg=%x width=%d value=%u\n",AREA_SETTING,count,imager.value);
#endif
            if(changed>0){
                const uint32_t service=0x90030001U,client=0x80020002U;
                uint32_t message[3];
                area_encode(&imager,message);
                void *notify=NULL;
                int result=alloc(client,&notify,sizeof message,0);
                if(!result&&notify){
                    memcpy(notify,message,sizeof message);
                    setsrc(notify,service);
                    result=send(client,notify);
                    if(result)release(client,notify);
                }else if(!result)result=-1;
                area_finish(&imager,result);
#ifdef R5_FULL
                printf("\nR5_AREA seq=%u reg=%x size=%d mode=%u event=2054 field=%u rc=%d\n",
#else
                printf("R5_AREA seq=%u reg=%x size=%d mode=%u event=2054 field=%u rc=%d\n",
#endif
                       swaps,AREA_SETTING,count,imager.value,message[2],result);
            }
        }
#endif
#ifdef R5_FIELD_TEST
        /* Diagnostic only. One mechanical imager status at display-ready.
           The P/A/S/M controls and user settings remain entirely untouched.
           CamUserIf 0x2054, size 12. AppFw receives via its own OSAL queue. */
        _Static_assert(R5_FIELD_TEST==0 || R5_FIELD_TEST==1,"frame enum");
        if(swaps==40){
            const uint32_t service=0x90030001U,client=0x80020002U;
            const uint32_t area[3]={0x20540001u,0,R5_FIELD_TEST};
            void *notify=NULL;
            int result=alloc(client,&notify,sizeof(area),0);
            if(!result&&notify){
                memcpy(notify,area,sizeof(area));
                setsrc(notify,service);
                result=send(client,notify);
                if(result)release(client,notify);
            }else if(!result)result=-1;
            printf("R5_IMAGER_PROBE src=%x dst=%x event=2054 bytes=12 value=%u rc=%d\n",
                service,client,(unsigned)R5_FIELD_TEST,result);
        }
#endif
#ifndef R5_AREA_ONLY
        if(swaps<=64||swaps%128==0)
            printf("R5_OSD_SWAP seq=%u id=%x op=%x unit=%x wh=%x ack=%x rc=%d\n",
                  swaps,route,op,w[2],w[5],code,rc);
        route=OSD_CTL;
        phase=0;
#endif
    }
#else
    printf("R5_BUS_READY id=0x%08x mode=address_only\n",SERVICE);
    void *p=NULL;
    int rc=receive(SERVICE,&p,0xffffffff);
    if(rc||!p){printf("R5_BUS_RECEIVE rc=%d\n",rc);return 5;}
    int n=length(p);
    struct media_request q={0};
    if(n==sizeof q)memcpy(&q,p,sizeof q);
    rc=release(SERVICE,p);
    if(rc||n!=sizeof q){printf("R5_BUS_UNEXPECTED bytes=%d release=%d\n",n,rc);return 6;}
    struct media_answer reply;
    if(address_service(&q,&reply)<0){
        printf("R5_BUS_OTHER op=%#x bytes=%d\n",q.opcode,n);return 7;
    }
    uint32_t dst=(uint32_t)q.reply;
    void *ans=NULL;
    rc=alloc(dst,&ans,sizeof reply,1);
    if(rc||!ans){printf("R5_BUS_ALLOC rc=%d\n",rc);return 8;}
    memcpy(ans,&reply,sizeof reply);
    setsrc(ans,SERVICE);
    rc=send(dst,ans);
    int released=rc?release(dst,ans):0;
    printf("R5_BUS_TRANSLATE bytes=%d client=0x%08x count=%u reverse=%u failed=%u reason=%u rc=%d free_rc=%d\n",
            n,dst,q.count,q.reverse,reply.failed,reply.reason,rc,released);
    return rc||reply.failed?9:0;
#endif
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
