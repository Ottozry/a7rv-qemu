/* SPDX-License-Identifier: GPL-2.0-only
 * Shared by two separate emulators. Only the opposite DDR is mapped.
 * The socket carries exactly four pin bits plus a sequence number. No
 * protocol decoder, ACK, message producer or service handler lives here.
 * Wiring based on the A7C II profiles in reference/a372... and the R5
 * records at 0xe75708, 0xe75724. CP16.2 remains gated by real INEN.
 */
#include "qemu/main-loop.h"
#include "system/runstate.h"
#include "hw/core/irq.h"
#include <sys/socket.h>
#include <sys/mman.h>
#include <sys/stat.h>
typedef struct {
    int fd;
    uint8_t *peer;
    uint32_t *dir[2], *inen[2], *out, *mux, *odir;
    qemu_irq irq[2];
    uint8_t tx, rx, known, levels, seq, expected;
    unsigned edges[2], records;
    FILE *log;
} Wire9;
static Wire9 wire9;
#ifdef R5_PAIR_AP
#define SIDE9 "ap"
#define SIDE_AP9 1
#else
#define SIDE9 "cp"
#define SIDE_AP9 0
#endif
static void update9(Wire9 *w)
{
    for(unsigned i=0;i<2;i++){
        unsigned bit=1u<<i, mask=SIDE_AP9?(16u>>i):4u;
        bool active=(*w->inen[i]&mask) && !(*w->dir[i]&mask) && (w->rx&(bit<<2));
        bool level=(w->rx&bit)!=0;
        bool edge=active && (w->known&bit) && (((w->levels&bit)!=0)!=level);
        if(edge){
            unsigned n=++w->edges[i];
            if(n<=131072 || !(n&(n-1)))
                fprintf(w->log,"%"PRId64" edge %u %u %u\n",g_get_monotonic_time(),i,level,n);
            qemu_irq_pulse(w->irq[i]);
        }
        w->known=(w->known&~bit)|(active?bit:0);
        w->levels=(w->levels&~bit)|(level?bit:0);
    }
}
static void send9(Wire9 *w)
{
    unsigned bits=0;
    for(unsigned i=0;i<2;i++){
        unsigned mask=(SIDE_AP9?512u:8u)>>i;
        if(*w->odir&*w->mux&mask)
            bits|=(4u|!!(*w->out&mask))<<i;
    }
    if(bits!=w->tx){
        uint8_t packet[2]={++w->seq,bits};
        if(send(w->fd,packet,sizeof packet,MSG_NOSIGNAL|MSG_DONTWAIT)!=sizeof packet){
            error_report("R5 " SIDE9 " sideband send failed");exit(2);
        }
        w->tx=bits;
        if(w->records++<262144)fprintf(w->log,"%"PRId64" tx %u %x\n",
                                       g_get_monotonic_time(),w->seq,bits);
    }
}
static void receive9(void *opaque)
{
    Wire9 *w=opaque;
    uint8_t packet[3];
    for(;;){
        ssize_t n=recv(w->fd,packet,sizeof packet,MSG_DONTWAIT);
        if(n<0 && errno==EINTR)continue;
        if(n<0 && (errno==EAGAIN || errno==EWOULDBLOCK))break;
        /* A peer terminated by the harness before draining its input
         * can produce ECONNRESET. Only accept this after QMP stop.
         * Never mask a wire failure in a running guest. */
        if(n==0 || (n<0 && errno==ECONNRESET && !runstate_is_running())){
            qemu_set_fd_handler(w->fd,NULL,NULL,NULL);
            w->rx=0;update9(w);
            fprintf(w->log,"%"PRId64" disconnect\n",g_get_monotonic_time());
            return;
        }
        if(n!=2 || packet[0]!=++w->expected || packet[1]>15 ||
           ((packet[1]&3)&~(packet[1]>>2))){
            error_report("R5 " SIDE9 " bad pin snapshot");exit(2);
        }
        w->rx=packet[1];
        if(w->records++<262144)fprintf(w->log,"%"PRId64" rx %u %x\n",
                                       g_get_monotonic_time(),packet[0],w->rx);
        update9(w);
    }
}
static int fd9(const char *name)
{
    char *end=NULL;
    const char *v=g_getenv(name);
    long n=v?strtol(v,&end,10):-1;
    if(n<3 || n>INT_MAX || !end || *end || fcntl(n,F_GETFD)<0){
        error_report("R5 " SIDE9 " needs %s",name);exit(2);
    }
    return n;
}
static void init_wire9(DeviceState *gic)
{
    Wire9 *w=&wire9;
    int fd=fd9("R5_REMOTE_DDR");
    size_t bytes=(SIDE_AP9?2ull:24ull)<<30;
    struct stat st;
    if(fstat(fd,&st)!=0 || st.st_size!=bytes || !S_ISREG(st.st_mode) ||
       st.st_uid!=geteuid() || (st.st_mode&077) || st.st_nlink!=1){
        error_report("R5 " SIDE9 " invalid private DDR");exit(2);
    }
    w->peer=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    w->fd=fd9("R5_GPIO_FD");
    w->log=fopen(SIDE9 "-bus.tsv","wx");
    if(w->peer==MAP_FAILED || !w->log){
        error_report("R5 " SIDE9 " wiring unavailable");exit(2);
    }
    setvbuf(w->log,NULL,_IOLBF,0);
    for(unsigned i=0;i<2;i++)w->irq[i]=qdev_get_gpio_in(gic,(SIDE_AP9?92:0x122)-32-i);
    fprintf(w->log,"%"PRId64" init %zu %x %x %x %x %x\n",g_get_monotonic_time(),bytes,
            *w->inen[0],*w->inen[1],*w->odir,*w->mux,*w->out);
    w->tx=0xff;
    qemu_set_fd_handler(w->fd,receive9,NULL,w);
    send9(w);
}
/* Trace the wire side of DMA in both processes. Read-only payload samples
 * are restricted to the ring range. No backing overlap or record overlays. */
static void trace9(bool write,uint64_t addr,const void *p,size_t n)
{
    static unsigned count,kept;
    uint32_t low=(uint32_t)addr;
    bool ring=low>=0x3f80000 && low<0x4000000;
    bool payload=!write && !ring && n<=4096;
    /* One display transfer alone can spend 5120 slots. Count only
     * retained samples against the ring and payload evidence limit. */
    if(++count>32000 && (count&(count-1)) && !payload && !(ring && n==32))return;
    if(++kept>600000 && (kept&(kept-1)))return;
    unsigned k=ring?MIN((size_t)32,n):payload?MIN((size_t)16,n):0;
    char sample[65]="";
    for(unsigned j=0;j<k;j++)snprintf(sample+2*j,3,"%02x",((const uint8_t *)p)[j]);
    fprintf(wire9.log,"%"PRId64" %c %"PRIx64" %zu %u %s\n",
            g_get_monotonic_time(),write?'W':'R',addr,n,count,sample);
}
