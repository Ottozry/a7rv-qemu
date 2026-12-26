/* AP thumbnail scaler for ILCE-7RM5 4.00, virtual board only.
 *
 * AppFw +30c5ab0 allocates five local 0x64d buffers. Each is immediately
 * followed by its own 0xe0b00 metadata lease, as are the CP YC surfaces
 * at +30c04d8. The ResizeRotate request at +352d778 references metadata
 * handles, never an address. Track actual grants, not allocation order
 * across threads. Limit this device to the fixed-size read-ahead path.
 * Foreground decoding and remote-to-remote resize stay with the AP SDF
 * service. No camera settings, playback state, or AP gates are written. */
#define YC_LOCAL8 0x64du
#define YC_INFO8 0xe0b00u
#define YC_QUEUE8 0x82830752u
#define YC_SIZE8 0x96000u
#define YC_AP_BASE8 UINT64_C(0x4d2700000)
struct ycleas8 { U handle,meta; uint64_t address; };
static struct ycleas8 yc8[11]; /* five local, six remote */
static __thread struct ycleas8 candidate8;
static pthread_mutex_t cache_lock8=PTHREAD_MUTEX_INITIALIZER;

static void yc_grant8(U id,const U *w,uintptr_t pc){
    if((id&0xfffff000)!=0x81cf6000||!port[102])return;
    U h=w[3];
    if(w[0]==0x8023){
        pthread_mutex_lock(&cache_lock8);
        for(unsigned i=0;i<11;i++)
            if(h==yc8[i].handle||h==yc8[i].meta)yc8[i]=(struct ycleas8){0};
        pthread_mutex_unlock(&cache_lock8);
        return;
    }
    if(w[0]!=0x8020||pc-(((uintptr_t)port[101]<<32)|port[100])!=0x356f2bc)return;
    struct ycleas8 prev=candidate8;
    candidate8=(struct ycleas8){0};
    if(!h||h>=65536)return;
    uint64_t addr=(uint64_t)w[7]<<32|w[6];
    if(h&0x8000){
        unsigned k=h&1023;
        if(k>=6&&k<=16&&!(k&1)&&w[8]==0x4fb000&&
              addr==0x1e100000u+(k-6)/2*0x4fb000u)
            candidate8=(struct ycleas8){h,0,0};
    }else if(w[4]==YC_LOCAL8){
        /* Only the AP DMM area inside this guest's virtual DDR. Never
           accept addresses in an image request, BAR or media mailbox. */
        if(w[8]==YC_SIZE8&&addr>=YC_AP_BASE8&&addr<YC_AP_BASE8+5*YC_SIZE8&&
           !((addr-YC_AP_BASE8)%YC_SIZE8))
            candidate8=(struct ycleas8){h,0,addr};
    }else if(w[4]==YC_INFO8&&w[8]==0xf80&&prev.handle){
        prev.meta=h;
        pthread_mutex_lock(&cache_lock8);
        if(prev.address)yc8[(prev.address-YC_AP_BASE8)/YC_SIZE8]=prev;
        else yc8[5+((prev.handle&1023)-6)/2]=prev;
        pthread_mutex_unlock(&cache_lock8);
    }
}

static int cache_copy8(uint64_t dest,U slot,U handle){
    if(slot>=6||port[320+slot]!=handle)return 1;
    int fd=open("/dev/mem",O_RDWR|O_SYNC|O_CLOEXEC);
    if(fd<0)return 2;
    void *page=mmap(NULL,YC_SIZE8,PROT_READ|PROT_WRITE,MAP_SHARED,fd,dest);
    close(fd);
    if(page==MAP_FAILED)return 3;
    fence8();
    const volatile uint64_t *src=(const volatile uint64_t*)(media+4*UNIT+slot*YC_SIZE8);
    volatile uint64_t *dst=page;
    for(U i=0;i<YC_SIZE8/8;i++)dst[i]=src[i];
    fence8();
    U rc=0;
    for(U i=0;i<YC_SIZE8/8;i++)if(dst[i]!=src[i]){rc=4;break;}
    if(munmap(page,YC_SIZE8))return 5;
    return port[320+slot]==handle?(int)rc:6;
}
static int prefetch8(const U *w){
    U reply=w[0],tag=w[8]>>16;
    if((reply&0xfffff000u)!=0x81cf6000u||!tag||tag!=(reply&65535u)||
       w[1]!=0xa0a0a0a0||w[2]!=0x5c0001||w[3]!=24||w[4]!=92||
       w[6]!=0x32000||w[7]!=68||(w[8]&65535u)!=7||w[9]!=w[10]||
       w[9]!=(tag<<16|tag)||w[12]!=YC_INFO8||w[20]!=YC_INFO8||
       w[14]||w[15]!=0x100||w[16]||w[17]||w[18]!=0x80000100||w[19]!=0x80||w[22])return 0;
    U handle=0,slot=6;
    uint64_t dest=0;
    pthread_mutex_lock(&cache_lock8);
    for(unsigned k=0;k<5;k++)if(yc8[k].meta==w[21])dest=yc8[k].address;
    for(unsigned k=5;k<11;k++)if(yc8[k].meta==w[13]){
        handle=yc8[k].handle;
        slot=k-5;
    }
    if(!dest||!handle){
        pthread_mutex_unlock(&cache_lock8);
        return 0;
    }
    int rc=cache_copy8(dest,slot,handle);
    pthread_mutex_unlock(&cache_lock8);
    if(rc){
        trace("YC cache transfer failed %d",rc);
        return 0;
    }
    /* Reserve both envelopes before accepting ownership. The original
       dataflow client waits for a 16-byte acceptance and 24-byte result. */
    U ack[10]={YC_QUEUE8,0xa0a0a0a0,0x280001,24,40,0,0x10032000,16,0,tag};
    U done[12]={YC_QUEUE8,0xa0a0a0a0,0x300001,24,48,0,0x20032000,24,0,YC_INFO8,w[21],0};
    void *a=NULL,*b=NULL;
    if(reserve(reply,&a,sizeof ack,1)||!a)return 0;
    if(reserve(reply,&b,sizeof done,1)||!b){release(reply,a);return 0;}
    sender(a,YC_QUEUE8);sender(b,YC_QUEUE8);
    memcpy(a,ack,sizeof ack);memcpy(b,done,sizeof done);
    if(submit(reply,a)){release(reply,a);release(reply,b);return 0;}
    rc=submit(reply,b);
    if(rc)release(reply,b);
    trace("YC prefetch h=%x src=%x dst=%x bytes=%u verified=1 result=%d",handle,w[13],w[21],YC_SIZE8,rc);
    return 1;
}

int osal_snd_msg(U id,void *m){
    int (*real)(U,void*)=submit;
    if(!real)real=dlsym(RTLD_NEXT,"osal_snd_msg");
    if(id==YC_QUEUE8&&m&&port&&port[102]&&msgsize&&submit&&sender&&reserve&&release&&
       msgsize(m)==92&&prefetch8(m)){
        release(id,m);
        return 0;
    }
    return real(id,m);
}
