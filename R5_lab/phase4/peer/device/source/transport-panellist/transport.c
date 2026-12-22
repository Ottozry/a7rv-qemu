#define R5_CONTACT_LOG 1
/* SPDX-License-Identifier: GPL-2.0-only */
/* Discard unimplemented asynchronous CP traffic; selectively model declared cold-start messages in RAM. */
typedef unsigned int u32;
typedef unsigned char u8;
typedef unsigned long u64;
extern int osal_reg_public(long);
extern int osal_free_msg(u32, void *);
extern u32 osal_get_msg_src(void *);
extern int printk(const char *, ...);
extern unsigned long _raw_spin_lock_irqsave(u32 *);
extern void _raw_spin_unlock_irqrestore(u32 *, unsigned long);

#ifndef RETAIN_LIMIT
#define RETAIN_LIMIT 256u
#endif
static u32 lock_word, retained_count, inflight_count, faulted;
static u64 accepted, released, rejected;
/* Volatile keeps the production ownership and diagnostic records observable. */
static volatile struct { u32 destination, bytes; void *message; long release_error; } retained[RETAIN_LIMIT];
static volatile struct {
    u64 sequence, reserved;
    u32 destination, source, bytes, command;
    u8 padding[64];
} history[16];
static struct {
    int (*async)(u32, void *);
    int (*sync)(u32, void *);
} sender_handle;

/* SPDX-License-Identifier: GPL-2.0-only */
/* QEMU guest only. The caller owns lock_word. No allocation, payload copy or replies. */
#define GROUP_LIMIT 96u
static u32 groups;
static u64 ungrouped, bytes1504, observed1504, channel1504, recorded;
static struct group { u32 source, destination, command, bytes; u64 hits; } bins[GROUP_LIMIT];
struct sample { u32 bin; u64 hits; };
static struct sample record_group(u32 source, u32 destination, u32 command, u32 bytes)
{
    u32 i;
    if (bytes == 1504) {
        ++bytes1504;
        if (destination == 0x92b4086fu && command == 0x2300u) {
            ++channel1504;
            if (source == 0x00a1e053u) ++observed1504;
        }
    }
    for (i = 0; i < groups; ++i)
        if (bins[i].source == source && bins[i].destination == destination &&
            bins[i].command == command && bins[i].bytes == bytes)
            break;
    if (i == GROUP_LIMIT) {
        ++ungrouped;
        ++recorded;
        return (struct sample){ GROUP_LIMIT, 0 };
    }
    if (i == groups) {
        bins[i].source = source;
        bins[i].destination = destination;
        bins[i].command = command;
        bins[i].bytes = bytes;
        ++groups;
    }
    u64 hits = ++bins[i].hits;
    ++recorded;
    return (struct sample){ i, hits };
}

/* SPDX-License-Identifier: GPL-2.0-only */
#define TASK_COMM_LEN 16
#define PREEMPT_NEED_RESCHED	0x80000000
enum pid_type
{
	PIDTYPE_PID,
	PIDTYPE_PGID,
	PIDTYPE_SID,
	PIDTYPE_MAX,
	/* only valid to __task_pid_nr_ns() */
	__PIDTYPE_TGID
};
#ifdef __aarch64__
typedef unsigned long mm_segment_t;
struct thread_info {
	unsigned long		flags;		/* low level flags */
	mm_segment_t		addr_limit;	/* address limit */
	int			preempt_count;	/* 0 => preemptable, <0 => bug */
};
#endif
/* SPDX-License-Identifier: GPL-2.0-only */
/* Only for the 4.9.337-scel isolated arm64 guest. No message argument. */
#define WATCH_DEST 0x912503d0u

#ifdef __aarch64__
struct task_struct;
struct pid_namespace;
extern char *__get_task_comm(char *, unsigned long, struct task_struct *);
extern int __task_pid_nr_ns(struct task_struct *, enum pid_type, struct pid_namespace *);
static struct task_struct *r5_current(void)
{
    /* asm/current.h: read_sysreg(sp_el0) is the task pointer on this ABI. */
    struct task_struct *p;
    __asm__ volatile("mrs %0, sp_el0" : "=r"(p) : : "memory");
    return p;
}
static u32 r5_depth(void)
{
    /* Derived directly from the published asm/thread_info.h definition.
       sched.h makes thread_info the first member with THREAD_INFO_IN_TASK. */
    const volatile struct thread_info *t=(const volatile struct thread_info *)r5_current();
    return (u32)t->preempt_count & ~PREEMPT_NEED_RESCHED;
}
#else
/* Userspace fixture only. */
static _Thread_local u32 fake_depth;
static _Thread_local int fake_task;
static int *r5_current(void) { return &fake_task; }
static u32 r5_depth(void) { return fake_depth; }
static int __task_pid_nr_ns(int *t,enum pid_type type,void *ns)
{
    assert(t==&fake_task && type==PIDTYPE_PID && !ns);
    return 123;
}
static char *__get_task_comm(char *p, unsigned long size, int *t)
{
    assert(t==&fake_task && size==TASK_COMM_LEN);
    return strcpy(p,"Fixture Thread");
}
#endif

static void r5_report_context(u64 sequence, u32 depth, u32 id)
{
    /* Require clean task context before querying comm. A mismatch in
       thread_info layout or interrupt nesting suppresses identification. */
    const char *why="depth";
    if (depth == 1 && r5_depth() == 0) {
        int tid=__task_pid_nr_ns(r5_current(),PIDTYPE_PID,0);
        char name[TASK_COMM_LEN]={0};
        why="identity";
        if (tid>0 && __get_task_comm(name,sizeof(name),r5_current()) && name[0]) {
            name[sizeof(name)-1]=0;
            for (u32 i=0; name[i]; ++i)
                if ((u8)name[i] < 32 || (u8)name[i] == 127) name[i]='?';
            printk("\0016R5_CP_CALLER dst=%#x seq=%lu tid=%d comm=%s\n",
                   id,sequence,tid,name);
            return;
        }
    }
    printk("\0016R5_CP_CALLER_UNCERTAIN dst=%#x seq=%lu reason=%s\n",
           id,sequence,why);
}

#define R5_PANEL_HANDLE 1
#define R5_PANEL_CP 1
#define R5_BACKGROUND 1
#define R5_IMAGER 1
/* SPDX-License-Identifier: GPL-2.0-only
 * Type-checked public OSAL envelopes only. No user pointers or physical access. */
static u32 get32(const u8 *p){
    return (u32)p[0]|((u32)p[1]<<8)|((u32)p[2]<<16)|((u32)p[3]<<24);
}
struct response {
    u32 op,n,w[16];
};
/* SPDX-License-Identifier: GPL-2.0-only
 * R5 ARM64 guest. No images and no physical address dereference. One opaque
 * table ID is exchanged by libmpr and this model. Only the table owns bytes.
 */
#define CAP_CTL 0x9004015eu
#define CAP_DATA 0x92850750u
#define CAP_CLIENT 0x8285074fu
#define CAP_ID_LO 0x00000000u
#define CAP_ID_HI 0x00000005u
struct cap_table {
    u32 header[5];
    u8 items[1024][16];
};
_Static_assert(sizeof(struct cap_table)==0x4014,"R5 capture table");
struct cap_model {
    struct cap_table table;
    u32 active,owner,ready,writes,reads;
};
static struct cap_model camera;
static int capture_request(struct cap_model *s,struct response *r,
                           u32 task,u32 dest,u32 src,const u8 *p,u32 len){
    if(dest==CAP_CTL){
        if(!task || (src&0xfffff000u)!=0x80306000u || len!=24 || get32(p))return -1;
        const u32 op=get32(p+4);
        r->op=op;
        for(u32 i=8;i<24;i++)if(p[i])return -2;
        r->n=8;
        switch(op){
        case 0x1000:
            s->active=1;
            r->n=16;
            r->w[2]=CAP_ID_LO;
            r->w[3]=CAP_ID_HI;
            break;
        case 0x1001:
            if(!s->active||s->owner)return -3;
            s->owner=task;
            break;
        case 0x1002:
            if(!s->active||task!=s->owner)return -4;
            s->owner=0;
            break;
        case 0x1003:
            if(s->owner||!s->active||s->table.header[0]!=1024||!s->writes)return -5;
            s->ready=1;
            r->n=0; /* init complete is a one-way notification */
            return 1;
        default:return -6;
        }
        r->w[0]=1;
        r->w[1]=op;
        return 1;
    }
    if(dest!=CAP_DATA)return 0;
    if(!task||src!=CAP_CLIENT||len<16||len>4096||!s->active||
       get32(p)!=CAP_ID_LO||get32(p+4)!=CAP_ID_HI)return -7;
    if(s->owner&&s->owner!=task)return -8;
    r->op=get32(p+8);
    struct cap_table *t=&s->table;
    if(r->op==1||r->op==3){
        if(len!=4096)return -9;
        u32 h[5];
        for(u32 i=0;i<5;i++)h[i]=get32(p+16+4*i);
        if(h[0]!=1024 || h[1]>1023 || h[2]>1023 || h[3]>1023)return -10;
        if(r->op==3){
            u32 slice=get32(p+12), first=slice&65535, last=slice>>16;
            u32 count=1+((last-first)&1023);
            if(first>1023||last>1023||count>(len-36)/16||!s->ready)return -11;
            for(u32 i=0;i<count;i++)
                for(u32 j=0;j<16;j++)t->items[(first+i)&1023][j]=p[36+16*i+j];
            /* The producer cannot move the reader's cursor. */
            h[1]=t->header[1];
        }else if(get32(p+12))return -12;
        for(u32 i=0;i<5;i++)t->header[i]=h[i];
        s->writes++;
    }else if(r->op==2 && len==16 && !get32(p+12) && s->writes){
        s->reads++;
    }else return -13;
    for(u32 i=0;i<5;i++)r->w[i]=t->header[i];
    r->w[5]=0;
    r->n=24;
    return 1;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated settings for a display transmitter without a connected cable.
 * A request changes the transmitter configuration only, never its link state.
 */
#define ADF_QUEUE 0x92840747u
#define HDMI_QUEUE 0x909a015au
#define PORT_QUEUE 0x909c015bu
#define LEVEL_QUEUE 0x912f0335u
struct monitor {
    u32 format_set,format,premium_set,premium,cable,route,device;
    u32 output_count,mask,output[4],layout[8],brightness[2];
    u8 page147[576],switch429,switch500;
    u32 port,hdmi109,gamma;
    u32 level,hdmi127,sound_queries;
    u32 settings[5],extra[4],sound[8],out_mode;
    u32 msg150[3],beep_option,hdmi10a,hdmi101[2],hdmi117[2];
    u32 path,signals[2],level_enabled,panel119;
#ifdef R5_IMAGER
    u8 switch146;
#endif
};
static struct monitor monitor;
static int display_request(struct monitor *m,struct response *r,u32 task,
                           u32 dest,u32 src,const u8 *p,u32 len){
    if(dest!=ADF_QUEUE && dest!=HDMI_QUEUE && dest!=PORT_QUEUE && dest!=LEVEL_QUEUE)return 0;
    if(!task || len<8 || (src&0xfffff000u)!=0x81cf6000u)return 0;
    const u32 word=get32(p),meta=get32(p+4);
    r->op=word>>16;
#ifdef R5_IMAGER
    /* appFw.so 3522a2c..3522a9c. The sender explicitly limits this
       two-byte payload to 0 and 1 and consumes the reply status at +8. */
    if(dest==ADF_QUEUE && word==0x0146200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9])return -71;
        m->switch146=p[8];
        r->w[0]=0x1146200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
#endif
    if(dest==ADF_QUEUE && word==0x0119200du){
        if(len!=28||meta!=0x8001001cu||p[8]>1||p[9]>1||p[10]>1)return -70;
        m->panel119=get32(p+8)&0xffffffu;
        r->w[0]=0x1119200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==LEVEL_QUEUE && (word==3 || word==4)){
        if(len!=24)return -65;
        for(u32 i=4;i<24;i++)if(p[i])return -66;
        r->op=word;m->level_enabled=word==3;
        /* Setup only, no fabricated IMU samples. */
        r->w[0]=word;
        for(u32 i=1;i<6;i++)r->w[i]=0;
        r->n=24;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0328200du){
        if(len!=10||meta!=0x8001000au||p[9])return -67;
        m->path=p[8];
        r->w[0]=0x1328200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0329200du){
        if(len!=16||meta!=0x80010010u||p[8]!=1)return -68;
        m->signals[0]=get32(p+8);m->signals[1]=get32(p+12);
        /* 352a5a8 consumes +8 on a scoped qid. 352aaa0 handles code
           1329 on the permanent qid. Both go to the supplied source. */
        r->w[0]=0x1329200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01172500u){
        /* Two selector/value pairs at 352b4a4..352b4cc. The reply layout
           comes from the R5 template at 352b444. */
        if(len!=12||meta!=0x1000cu)return -64;
        m->hdmi117[0]=p[8]|p[9]<<8;m->hdmi117[1]=p[10]|p[11]<<8;
        r->w[0]=0x81172500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01012500u){
        if(len!=16||meta!=0x10010u)return -63;
        m->hdmi101[0]=get32(p+8);m->hdmi101[1]=get32(p+12);
        /* Accept transmitter setup with no receiver connected. */
        r->w[0]=0x81012500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x010a2500u){
        if(len!=12||meta!=0x1000cu||p[8]>1)return -59;
        m->hdmi10a=p[8];
        r->w[0]=0x810a2500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0325200du){
        /* Status and 16 capability bytes. No optional audio/display
           endpoints are attached to this profile (3523fd0, 3524020). */
        if(len!=8||meta!=0x80010008u)return -60;
        r->w[0]=0x1325200du;r->w[1]=0x1001cu;
        for(u32 i=2;i<7;i++)r->w[i]=0;
        r->n=28;return 1;
    }
    if(dest==ADF_QUEUE && word==0x032a200du){
        if(len!=10||meta!=0x8001000au)return -61;
        m->beep_option=p[8]|p[9]<<8;
        r->w[0]=0x132a200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0150200du){
        if(len!=20||meta!=0x80010014u)return -62;
        for(u32 i=0;i<3;i++)m->msg150[i]=get32(p+8+i*4);
        r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0142200du||word==0x015a200du||word==0x0145200du||
       word==0x011b200du||word==0x0160200du||word==0x0165200du||word==0x0327200du)){
        if(meta!=(0x80010000u|len))return -54;
        if(r->op==0x327){
            if(len!=40)return -55;
            for(u32 i=0;i<8;i++)m->sound[i]=get32(p+8+i*4);
        }else if(r->op==0x165){
            if(len!=10||p[8]!=2||p[9])return -56;
            m->out_mode=p[8];
        }else{
            if(r->op==0x145){
                if(len!=24)return -57;
                for(u32 i=0;i<4;i++)m->extra[i]=get32(p+8+i*4);
            }else{
                if(len!=10)return -58;
                u32 idx=r->op==0x142?0:r->op==0x15a?1:r->op==0x11b?2:3;
                m->settings[idx]=p[8]|p[9]<<8;
            }
            r->n=0;return 1;
        }
        r->w[0]=word|0x10000000u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && word==0x032e200du){
        if(len!=10||meta!=0x8001000au||p[8]>16||p[9])return -46;
        m->level=p[8];
        r->w[0]=0x132e200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01272500u){
        if(len!=12||meta!=0x1000cu)return -47;
        m->hdmi127=get32(p+8);r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && word==0x033d200du){
        /* 35255a4 expects 24 bytes, status at +8 and a u64 at +16.
           No separate system sound resource mapped in the virtual board. */
        if(len!=8||meta!=0x80010008u)return -48;
        m->sound_queries++;
        r->w[0]=0x133d200du;r->w[1]=0x10018u;
        r->w[2]=r->w[3]=r->w[4]=r->w[5]=0;r->n=24;return 1;
    }
    if(dest==PORT_QUEUE && word==0x01010000u){
        if(len!=12||meta!=0x1000cu||get32(p+8)>1)return -42;
        m->port=get32(p+8);
        /* The receiver explicitly compares the echoed bit at 3527e98. */
        r->w[0]=0x81010000u;r->w[1]=0x10010u;r->w[2]=0;r->w[3]=m->port;
        r->n=16;return 1;
    }
    if(dest==HDMI_QUEUE && word==0x01092500u){
        if(len!=12||meta!=0x1000cu||get32(p+8)>1)return -43;
        m->hdmi109=get32(p+8);
        r->w[0]=0x81092500u;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0161200du){
        if(len!=10||meta!=0x8001000au||p[8]>4||p[9])return -44;
        m->gamma=p[8];
        r->w[0]=0x1161200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0429200du||word==0x0500200du)){
        if(len!=10||meta!=0x8001000au||p[9]||p[8]>1)return -40;
        if(r->op==0x429)m->switch429=p[8];else m->switch500=p[8];
        r->n=0;return 1;
    }
    if(dest==ADF_QUEUE && word==0x0147200du){
        /* R5 3523178: 584 in, 12 out. Hold only the configuration,
           without attempting to transform camera image data. */
        if(len!=584||meta!=0x80010248u||p[8]!=1||p[10]||p[11]!=2)return -41;
        for(u32 i=0;i<sizeof(m->page147);i++)m->page147[i]=p[8+i];
        r->w[0]=0x1147200du;r->w[1]=0x1000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && (word==0x0118200du || word==0x011a200du ||
                          word==0x014c200du || word==0x0159200du)){
        if(meta!=(0x80010000u|len))return -35;
        if(r->op==0x118){
            if(len!=22)return -36;
            /* Send-only with asynchronous notification. The actual R5
               dispatcher at 352a994 handles class 200d code 1118, consumes
               status at byte 8, and generates R5 event d2 on its own. */
            for(u32 i=0;i<3;i++)m->output[i]=get32(p+8+4*i);
            m->output[3]=p[20]|p[21]<<8;
            m->output_count++;
        }else if(r->op==0x11a){
            if(len!=14)return -37;
            m->brightness[0]=get32(p+8);m->brightness[1]=p[12]|p[13]<<8;
        }else if(r->op==0x14c){
            if(len!=40)return -38;
            for(u32 i=0;i<8;i++)m->layout[i]=get32(p+8+4*i);
        }else{
            if(len!=10 || (p[8]&16) || p[9])return -39;
            m->mask=p[8];
            r->n=0;return 1;
        }
        r->w[0]=word|0x10000000u;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
        return 1;
    }
    if(dest==ADF_QUEUE && word==0x016a200du){
        if(len!=8||meta!=0x80010008u)return -33;
        /* R5 appFw 3523d0c copies exactly 18 bytes. The nominal dimensions
           are inferred from Sony RGB dot counts, not a panel trace. */
        r->w[0]=0x116a200du;r->w[1]=0x00010012u;
        r->w[2]=1024u|(682u<<16);
        r->w[3]=2048u|(1536u<<16);
        r->w[4]=3u|(1u<<8);
        r->n=18;
        return 1;
    }else if(dest==ADF_QUEUE && word==0x013d200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9]>2)return -34;
        m->route=p[9];m->device=p[8];
        r->w[0]=0x113d200du;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
        return 1;
    }else if(dest==ADF_QUEUE && word==0x032d200du){
        if(len!=10||meta!=0x8001000au||p[8]>1||p[9])return -31;
        m->format=p[8];m->format_set=1;
    }else if(dest==HDMI_QUEUE && word==0x01022500u){
        if(len!=12||meta!=0x0001000cu||p[8]>1||p[9]||p[10]||p[11])return -32;
        m->premium=p[8];m->premium_set=1;
    }else return 0;
    /* The AP uses only the 32-bit result at +8. The virtual completion
       header follows the request family; no claim of a physical CP trace. */
    r->w[0]=word|0x80000000u;r->w[1]=0x0001000cu;r->w[2]=0;r->n=12;
    return 1;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Ephemeral DMM unit 0x63a. Two distinct 0x700 extents in reserved virtual DDR.
 * CPU 0x41e000000 -> bus 0x1e000000. No raw access or external DMA.
 */
#define POOL_QUEUE 0x9061003cu
#define BUS_START 0x1e000000u
#define UNIT_SIZE 0x80000u
struct slot { u32 handle,generation,live,opens; };
static struct slot slots[2];
static int pool_request(struct response *r,u32 dest,u32 src,const u8 *p,u32 len){
    if(dest!=POOL_QUEUE||len!=40||get32(p)>0xffff||(src&0x70000000u)||!(src&0x7fffu))return 0;
    const u32 op=get32(p),unit=get32(p+4),h=get32(p+8),opt=get32(p+20)>>16;
    r->op=op;
    if(op==0x18){
        if(unit!=0x50b58 || (src&0xfffff000u)!=0x81cf6000u)return 0;
        for(u32 i=8;i<40;i++)if(p[i])return -69;
        /* Boot query only, no lease. appFw+356fe64 reads +16. CP DmmCfg
           at 96b4 -> f0 -> size at 4e90, checked by launch.py. */
        r->w[0]=0x8018;r->w[1]=get32(p+20)<<16;r->w[4]=0x09600000u;
        r->n=40;return 1;
    }
    if(op!=0x20&&op!=0x21&&op!=0x22&&op!=0x23&&op!=0x2a)return 0;
    if(op==0x20 && (unit!=0x63a || h!=0 || get32(p+12)!=0xffffffffu || (src&0xfffff000u)!=0x81cf6000u))return -40;
    u32 index=h&1023u;
    int rc=0;
    r->n=40;
    r->w[3]=op==0x20?0xffffffffu:h;
    if(op==0x20){
        if(opt>1)rc=-4;
        else{
            for(index=0;index<2&&slots[index].live;index++){}
            if(index>=2)rc=-0x201;
            else{
                struct slot *s=slots+index;
                s->generation=s->generation%31u+1;
                s->handle=0x8000u|(s->generation<<10)|index;
                s->opens=opt;s->live=1;
                r->w[3]=s->handle;
            }
        }
    }else if(index>=2)rc=-0x105;
    else if(!slots[index].generation||slots[index].handle!=h)rc=-0x205;
    else if(!slots[index].live)rc=-1;
    else{
        struct slot *s=slots+index;
        if(op==0x21){
            if(opt>1)rc=-4;
            else if(s->opens==255)rc=-1;
            else s->opens++;
        }else if(op==0x22){
            if(opt)rc=-4;
            else if(s->opens)s->opens--;
            else rc=1;
        }else if(op==0x23){
            if(opt!=0&&opt!=2)rc=-4;
            else{
                if(opt==2&&s->opens)s->opens--;
                rc=s->opens?3:0;
                s->live=0;s->opens=0;
            }
        }
    }
    if(!rc&&((op==0x20&&opt==1)||op==0x21||op==0x2a)){
        r->w[2]=1;
        r->w[6]=BUS_START+index*UNIT_SIZE;
        r->w[8]=UNIT_SIZE;
    }
    int converted=rc==-0x201?-1:((rc==-0x105||rc==-0x205)?-5:rc);
    r->w[0]=0x8000u|op|((u32)converted<<16);
    r->w[2]|=(u32)rc<<16;
    return 1;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * R5 DataflowInfraFramework, single item in a 24-byte envelope. */
#define VDF_SERVICE 0x9059000eu
static struct {u32 writes; u8 timecode[20],setting[8];} vdf;
static int vdf_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||len<32||len>384||(src&0xfffff000u)!=0x81cf6000u||get32(p)!=src)return 0;
    u32 id=get32(p+24);
    r->op=id>>16;
    if(id==0x020b2001u){
        if(len!=40||get32(p+8)!=(1u|len<<16)||get32(p+12)!=24||get32(p+16)!=len||
           get32(p+28)!=0x10010u)return -53;
        for(u32 i=0;i<8;i++)vdf.setting[i]=p[32+i];
        r->n=0;return 1; /* 352384c followed by queue deletion */
    }
    if(id!=0x02052001u)return 0;
    if(len!=52||get32(p+8)!=(1u|len<<16)||get32(p+12)!=24||get32(p+16)!=len||
       get32(p+28)!=0x0001001cu)return -51;
    if(p[32]!=1||p[33]||p[40]>1)return -52;
    for(u32 i=0;i<20;i++)vdf.timecode[i]=p[32+i];
    ++vdf.writes;
    r->n=36;r->w[0]=0;r->w[1]=0xa0a0a0a0u;r->w[2]=1u|(36u<<16);
    r->w[3]=24;r->w[4]=36;r->w[5]=0;
    r->w[6]=0x12052001u;r->w[7]=0x0001000cu;r->w[8]=0;
    return 1;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual data-flow endpoints. Keys are OSAL IDs and logical pin numbers.
 * No payload pointers, no video samples and no access to physical devices. */
#define R5_PINS 128
struct pin_key {u32 q,a,b,c;};
struct graph_pin {struct pin_key key;u32 link;};
static struct {struct graph_pin pin[R5_PINS];u32 n,queries,connects,disconnects;} graph;
static int graph_envelope(u32 q,u32 src,const u8 *p,u32 len){
    /* Pin numbers come from the AP topology. Recognise its specific
       Dataflow item, regardless of which CP graph node owns the port. */
    return q>=0x90000000u && q<0x93000000u && (src&0xfffff000u)==0x81cf6000u &&
       (len==48||len==64) && get32(p)==src && get32(p+4)==0xa0a0a0a0u &&
       (get32(p+24)&0xffffu)==0x1000 && (get32(p+28)>>16)==2;
}
static u32 pin_lookup(struct pin_key key,int create){
    for(u32 i=0;i<graph.n;i++){
        struct pin_key *v=&graph.pin[i].key;
        if(v->q==key.q&&v->a==key.a&&v->b==key.b&&v->c==key.c)return i+1;
    }
    if(!create||graph.n>=R5_PINS)return 0;
    graph.pin[graph.n++].key=key;
    return graph.n;
}
static int pins_request(struct response *r,u32 task,u32 dest,u32 src,const u8 *p,u32 len){
    if(!task || !graph_envelope(dest,src,p,len))return 0;
    u32 op=get32(p+24)>>16;
    if(op>2)return 0;
    if(len!=(op==1?64u:48u)||get32(p+4)!=0xa0a0a0a0u||get32(p+8)!=(len<<16|1u)||
       get32(p+12)!=24||get32(p+16)!=len||get32(p+28)!=(0x20000u+len-24))return -81;
    struct pin_key key={dest,get32(p+32),get32(p+36),get32(p+40)};
    if((op==1&&get32(p+44)!=dest)||(op!=1&&get32(p+44)))return -82;
    u32 id=pin_lookup(key,op==0);
    if(!id)return -83;
    struct graph_pin *a=&graph.pin[id-1];
    if(op==0){
        graph.queries++;
    }else if(op==1){
        struct pin_key other={get32(p+60),get32(p+48),get32(p+52),get32(p+56)};
        u32 j=pin_lookup(other,0);
        if(!j||id==j)return -84;
        struct graph_pin *b=&graph.pin[j-1];
        if((a->link&&a->link!=j)||(b->link&&b->link!=id))return -85;
        a->link=j;b->link=id;graph.connects++;
    }else{
        if(a->link)graph.pin[a->link-1].link=0;
        a->link=0;graph.disconnects++;
    }
    r->n=56;r->op=op;
    r->w[0]=0;r->w[1]=0xa0a0a0a0u;r->w[2]=0x380001u;
    r->w[3]=24;r->w[4]=56;r->w[5]=0;
    r->w[6]=0x80001000u|(op<<16);r->w[7]=0x20020u;
    r->w[8]=key.a;r->w[9]=key.b;r->w[10]=key.c;
    /* 3542d30 skips the connection only when both endpoints are connected. */
    r->w[11]=op?dest:!a->link;
    r->w[12]=op?0:dest;r->w[13]=0;
    return 1;
}

#define IDLE_QUEUE 0x912503d0u
#define IMAGE_AGENT 0x90040193u
#define IMAGE_CLIENT 0x80020002u
#ifdef R5_IMAGER
/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual CameraBackground service, on the isolated RAM camera only.
 * libObj: +e9cc0 sets the header byte and the 16-bit operation, not
 * byte one. The response handler consumes the return code at +8.
 * A separate command family accepted by CamUserIf has header byte 5. */
#define CAM_BACKGROUND 0x90030001U
#define CP_BACKUP_Q 0x903e0811U
/* The RAM board has no remote media. backup.ko: 2ba8 and 2c1c request
 * a snapshot and release it, respectively. 1550 consumes the status at
 * offset four. Explicitly signal -ENODEV rather than claiming persistence.
 * Reject other operations, lengths, targets, argument counts and channels. */
static int snapshot_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||!p||len!=40||(src&0xfffff000U)!=0x803e6000U||!(src&0xfff)||
       get32(p)!=0x30||get32(p+4)||get32(p+8)!=CP_BACKUP_Q||get32(p+12)!=src)return 0;
    for(u32 k=16;k<=28;k+=4)if(get32(p+k)!=1)return 0;
    if((get32(p+32)!=3 && get32(p+32))||get32(p+36))return 0;
    r->op=0x30;r->n=len;
    for(u32 k=0;k<10;k++)r->w[k]=get32(p+k*4);
    r->w[1]=(u32)-19;
    return 1;
}
static int imager_request(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task||!p||len<4)return 0;
    u32 head=get32(p),op=head>>16;
    /* 7RM5 libObj calls the same function at 0xea6e8 and 0xeaa1c.
       Only the first byte and the 16-bit opcode are initialized. */
    int supported=op==0x3007;
#ifdef R5_BACKGROUND
    supported|=op==0x3006;
#endif
    if((src&0xfffff000U)==0x81026000U && (src&0xfffU) && supported && !(head&255) && len==24){
        r->op=op;
        r->n=24;
        r->w[0]=(op<<16)|1;
        r->w[1]=0;
        r->w[2]=0xf000;
        r->w[3]=r->w[4]=r->w[5]=0;
        return 1;
    }
    return 0;
}

#endif
#ifdef R5_PANEL_CP
/* SPDX-License-Identifier: GPL-2.0-only
 * Virtual remote screen. The original LIRO service owns 0x8280074d.
 * The AV client consumes the remote DMM handle at +8 and reads through
 * +27. The other reply fields are hypotheses. BAR0 is volatile here.
 */
#define PANEL_REMOTE 0x9281074eu
#define PANEL_LOCAL  0x8280074du
#define PANEL_BAR    0xe0000000u
/* Fixed, independent of the two 512 KiB media leases at 0x8400/1.
 * icdt.ko +0x2c8 distinguishes remote handles by bit 15 then calls
 * DMM 0x2a with a temporary queue in group 0x282 for a 64-bit extent. */
#define PANEL_ID     0x8402u
#define PANEL_CAP    0x1000000u
#ifdef R5_PANEL_HANDLE
static int panel_extent(struct response *r,u32 task,u32 src,const u8 *p,u32 len){
    if(!task || !p || (src&0xfffff000u)!=0x82826000u || !(src&0xfffu) ||
       len!=40 || get32(p)!=0x2a || get32(p+8)!=PANEL_ID)return 0;
    r->op=0x2a;
    r->n=40;
    r->w[0]=0x802a;
    r->w[2]=1;
    r->w[3]=PANEL_ID;
    r->w[6]=PANEL_BAR;
    r->w[8]=PANEL_CAP;
    return 1;
}
#endif
static int remote_panel(struct response *r,u32 task,u32 src,const u8 *p,u32 len) {
    if(!task || !p || len!=8 || get32(p+4))return 0;
    u32 op=get32(p);
    if(op==0x2001 && (src&0xfffff000u)==0x82806000u && (src&0xfffu)){
        r->op=op;
        r->n=32;
        r->w[0]=0x6001;
#ifdef R5_PANEL_HANDLE
        r->w[2]=PANEL_ID;
#else
        r->w[2]=PANEL_BAR; /* Negative control. ICDT must reject this. */
#endif
        return 1;
    }
    /* Presentation notification is one-way. It is not a DMA receipt. */
    if(op==0x2002 && src==PANEL_LOCAL){r->op=op;return 1;}
    return 0;
}

#endif
static struct {u32 seq,mode,enable,writes;} image_route;
static int business(struct response *r,u32 task,u32 dest,u32 src,const u8 *p,u32 len){
#ifdef R5_PANEL_CP
    if(dest==PANEL_REMOTE)return remote_panel(r,task,src,p,len);
#endif
#ifdef R5_PANEL_HANDLE
    if(dest==POOL_QUEUE && panel_extent(r,task,src,p,len))return 1;
#endif
#ifdef R5_IMAGER
    if(dest==CAM_BACKGROUND)return imager_request(r,task,src,p,len);
    if(dest==CP_BACKUP_Q)return snapshot_request(r,task,src,p,len);
#endif
    if(graph_envelope(dest,src,p,len))return pins_request(r,task,dest,src,p,len);
    if(dest==VDF_SERVICE)return vdf_request(r,task,src,p,len);
    if(dest==IMAGE_AGENT){
        /* 355c704 has a reply buffer, length 12. 3554edc selects the
           future by pid. Other setters without a future get no completion. */
        if(!task||src!=IMAGE_CLIENT||len!=16||get32(p)!=0x403d0005u)return 0;
        if(p[12]>1)return -45;
        image_route.seq=get32(p+4);image_route.mode=get32(p+8);
        image_route.enable=p[12];image_route.writes++;
        r->op=0x403d;r->n=12;
        r->w[0]=0x403d0001u;r->w[1]=image_route.seq;r->w[2]=0xf000u;
        return 1;
    }
    /* The kernel delivers each envelope once. A released OSAL queue number may
       be reused by a later caller, so a histogram bin is not a request ID. */
    if(dest==IDLE_QUEUE){
        if(!task||(src&0xfffff000u)!=0x811d6000u)return 0;
        if(len==20 && !get32(p)){
            /* The local display-info client invokes service 7. At
               libupdaterufp+3230 the sender initializes the opcode only.
               +3288 consumes /8 u16 and /10, /14 u32. Nominal board data
               matches the RAM volume. No removable media or update action. */
            r->op=0;r->n=20;r->w[0]=0;r->w[1]=0;
            r->w[2]=0x00800400u;r->w[3]=0x00001103u;r->w[4]=0;
            return 1;
        }
        if(len==12&&get32(p)==1){
            /* Auxiliary 32-bit version-info value, not used to select an
               installed feature. No additional payload on the RAM board. */
            r->op=1;r->n=12;r->w[0]=1;r->w[1]=0;r->w[2]=0;
            return 1;
        }
        if(len!=8||get32(p)!=4)return 0;
        r->w[0]=r->op=4;r->w[1]=0;r->n=8;
        return 1;
    }
    if(dest==CAP_CTL||dest==CAP_DATA)return capture_request(&camera,r,task,dest,src,p,len);
    if(dest==POOL_QUEUE)return pool_request(r,dest,src,p,len);
    return display_request(&monitor,r,task,dest,src,p,len);
}
#ifndef DEVICE_TEST
extern int osal_valloc_msg_wait(u32,void **,u32,u32);
extern int osal_snd_msg(u32,void *);
extern void osal_set_msg_src(void *,u32);
static int deliver(u32 service,u32 queue,const struct response *r){
    if(!r->n)return 0;
    if(r->n>sizeof(r->w) || (queue&0x70000000u) || !(queue&0x7fffu) || r5_depth())return -2001;
    void *msg=0;
    int rc=osal_valloc_msg_wait(queue,&msg,r->n,0);
    if(rc||!msg)return rc?rc:-2002;
    u8 *to=msg;
    for(u32 i=0;i<r->n;i++)to[i]=((const u8 *)r->w)[i];
    osal_set_msg_src(msg,service);
    rc=osal_snd_msg(queue,msg);
    if(rc){
        int release=osal_free_msg(queue,msg);
        if(release)printk("\0013R5_REPLY_RELEASE_ERROR rc=%d\n",release);
    }
    return rc;
}
#endif

/* SPDX-License-Identifier: GPL-2.0-only
 * A lease on a pinned, immutable PCI record. Only the matching owner can
 * close it. The reply queue is transient, so use the sender's task ID.
 * Call while holding the virtual transport's existing serialization lock.
 * No physical media or persistent writes are modeled here. */
#define R5_RECORD_INITIAL 0x72560000U
struct r5_reader {
    u32 owner,ticket;
};
static int r5_record_result(struct r5_reader *s,u32 task,u32 phase,u32 ticket){
    if(!task || (phase!=3 && phase!=0))return -22;
    if((ticket & 0xffff0000U)!=R5_RECORD_INITIAL)return -19;
    if(phase==3) {
        if(s->owner)return -16;
        s->owner=task;
        s->ticket=ticket;
        return 0;
    }
    if(!s->owner || s->owner!=task)return -22;
    /* One and only one subsequent channel-4 operation must have completed
       with exact length, correct direction, destinations and readback. */
    u32 expected=R5_RECORD_INITIAL | (((s->ticket>>1)+1U)&0x7fffU)<<1 | 1U;
    s->owner=0;
    s->ticket=0;
    return ticket==expected?0:-5;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Private, non-hotpluggable virtual endpoint. Use only normal exported
 * kernel PCI APIs. No test pattern, and no writes to the settings bank.
 */
extern void *pci_find_bus(int, int);
extern void *pci_get_domain_bus_and_slot(int, unsigned, unsigned);
extern int pci_bus_read_config_dword(void *, unsigned, int, u32 *);
extern int pci_enable_device(void *);
extern void pci_dev_put(void *);
extern void pci_set_master(void *);
extern void pcidma_connect(u32, u32);
static void *r5_settings_bus;
static struct r5_reader r5_settings_reader;
static u32 r5_peer_ticket(void) {
    u32 word=0;
    if(!r5_settings_bus ||
       pci_bus_read_config_dword(r5_settings_bus,0,0xe0,&word))return 0;
    return word;
}
static int r5_pci_start(void) {
    u32 id=0,bar=0,word=0;
    void *bus=pci_find_bus(0,1);
    if (!bus || pci_bus_read_config_dword(bus,0,0,&id) || id!=0x00051b36 ||
        pci_bus_read_config_dword(bus,0,16,&bar) || bar!=0xe0000000 ||
        pci_bus_read_config_dword(bus,0,0xe0,&word) || word!=R5_RECORD_INITIAL)
        return -19;
    void *test=pci_get_domain_bus_and_slot(0,1,0);
    if(!test)return -19;
    int rc=pci_enable_device(test);
    if(!rc)pci_set_master(test);
    pci_dev_put(test);
    if(rc)return rc;
    pcidma_connect(0,1);
    r5_settings_bus=bus;
    printk("\0016R5_ROM_READY id=%x bar=%x ticket=%x\n",id,bar,word);
    return 0;
}

static int receive(u32 id, void *message) {
    if (!message) return -1024;
    if (!(id & 0x70000000U)) return -1020; /* This slot owns only remote asynchronous sends. */
    const u8 *body = message;
    u32 bytes = ((const u32 *)message)[-2];
    if (bytes > 4096) return -1024;
    u32 source = osal_get_msg_src(message);
    struct response answer={0};
    u32 ticket=(id==CP_BACKUP_Q && bytes==40)?r5_peer_ticket():0;
    int task=0;
    if (r5_depth()==0) task=__task_pid_nr_ns(r5_current(),PIDTYPE_PID,0);
    unsigned long flags = _raw_spin_lock_irqsave(&lock_word);
    if (faulted || retained_count + inflight_count == RETAIN_LIMIT || accepted == ~(u64)0) {
        _raw_spin_unlock_irqrestore(&lock_word, flags);
        return -1020; /* Rejected before ownership transfer; original sender owns it. */
    }
    u32 lease = 0;
    while (retained[lease].message) ++lease;
    retained[lease].destination = id;
    retained[lease].bytes = bytes;
    retained[lease].message = message;
    retained[lease].release_error = 0;
    ++inflight_count; /* Capacity includes a possible failed release of every accepted send. */
    u64 sequence = ++accepted;
    const int sample_caller = sequence<=1000 && id!=0x9088076bu && (id!=PANEL_REMOTE || sequence<350) && bytes!=1504 && id!=0x92a208fcu;
    const u32 depth = sample_caller ? r5_depth() : 0;
    
    u32 command = 0;
    if (bytes >= 4)
        for (u32 i = 0; i < 4; ++i) command |= (u32)body[i] << (8 * i);
    struct sample event = record_group(source, id, command, bytes);
    /* Validate and take a bounded local copy before releasing the request. */
    int handled=business(&answer,task>0?(u32)task:0,id,source,body,bytes);
    u32 ready=camera.ready;
    int snapshot=(id==CP_BACKUP_Q && handled==1 && answer.op==0x30 && answer.n==40);
    if(snapshot) {
        u32 phase=answer.w[8];
        answer.w[1]=(u32)r5_record_result(&r5_settings_reader,task,phase,ticket);
        if(!answer.w[1] && phase==3)answer.w[8]=1;
        printk("\0016R5_ROM_STATUS task=%d phase=%u ticket=%x status=%d\n",
            task,phase,ticket,(int)answer.w[1]);
    }
    if (sequence<10000 && id==CP_BACKUP_Q && command==0x30 && bytes==40)
        printk("\0016R5_VOLATILE src=%x meta=%x/%x/%x ctl=%x/%x/%x/%x phase=%x aux=%x status=%d\n",
            source,get32(body+4),get32(body+8),get32(body+12),get32(body+16),get32(body+20),
            get32(body+24),get32(body+28),get32(body+32),get32(body+36),handled?(int)answer.w[1]:1);
    if ((sequence<10000 || (source&0xfffff000u)==0x81026000u) && bytes>=4 && (id==CAM_BACKGROUND||id==IMAGE_AGENT||(source&0xfffff000u)==0x81026000u))
        printk("\0016R5_IMAGE_IO seq=%lu task=%d src=%x dst=%x cmd=%x size=%u tag=%x arg=%x\n",
            sequence,task,source,id,command,bytes,bytes>=8?get32(body+4):0,
            (command==0x40a20005 || command==0x40a30005) && bytes==12?body[8]:0);
    u32 slot = (u32)(sequence - 1) & 15;
    history[slot].sequence = sequence;
    history[slot].destination = id;
    history[slot].source = source;
    history[slot].bytes = bytes;
    history[slot].command = command;
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (sample_caller) r5_report_context(sequence,depth,id);
    if (sequence<2000 && id!=0x9088076bu && event.bin>=GROUP_LIMIT && !handled && id!=0x92a208fcu && bytes!=1504)
        printk("\0016R5_EXTRA seq=%lu src=%#x dst=%#x cmd=%#x bytes=%u\n",sequence,source,id,command,bytes);
    if (sequence<2000 && (source&0xfffff000u)==0x81cf6000u && command==source && bytes>=32)
        printk("\0016R5_FLOW seq=%lu size=%u meta=%x/%x/%x/%x/%x id=%x spec=%x\n",
           sequence,bytes,get32(body+4),get32(body+8),get32(body+12),get32(body+16),
           get32(body+20),get32(body+24),get32(body+28));
    if(sequence<2000 && (source&0xfffff000u)==0x81cf6000u && command==source &&
       (bytes==48||bytes==64) && (get32(body+24)&0xffffu)==0x1000u)
        printk("\0016R5_PIN seq=%lu q=%x code=%x unit=%x/%x/%x/%x\n",
             sequence,id,get32(body+24),get32(body+32),get32(body+36),get32(body+40),get32(body+44));
    if (sequence<1000 && bytes>=8 && (id==ADF_QUEUE || id==HDMI_QUEUE || id==PORT_QUEUE))
        printk("\0016R5_PANEL seq=%lu word=%#x meta=%#x v=%#x size=%u\n",
             sequence,command,get32(body+4),bytes>=12?get32(body+8):bytes>=10?(u32)(body[8]|body[9]<<8):0u,bytes);
    /* Sender success used to discard this envelope without releasing it. Never touch pointees. */
    if(snapshot) {
        int posted=deliver(id,source,&answer);
        if(posted) {
            flags=_raw_spin_lock_irqsave(&lock_word);
            retained[lease].message=0;
            --inflight_count;
            faulted=1;
            _raw_spin_unlock_irqrestore(&lock_word,flags);
            printk("\0013R5_ROM_FAILED reply=%d stopped=1\n",posted);
            return posted;
        }
    }
    long rc = osal_free_msg(id, message);
    flags = _raw_spin_lock_irqsave(&lock_word);
    --inflight_count;
    if (rc) {
        faulted = 1;
        ++retained_count;
        retained[lease].release_error = rc;
    } else {
        retained[lease].message = 0;
        ++released;
    }
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (rc) {
        printk("\0013VIRTUAL_CP_RELEASE_FAILED id=%#x rc=%ld faulted=1 no_retry=1\n", id, rc);
        return 0; /* Already accepted; never induce a second free by the original sender. */
    }
    /* Only use stack snapshots after unlock and release. At most 11 logs per bin. */
    if (event.hits && event.hits <= 1024 && !(event.hits & (event.hits-1)))
        printk("\0016R5_CP_CLASS bin=%u src=%#x dst=%#x cmd=%#x bytes=%u seq=%lu hits=%lu\n",
               event.bin, source, id, command, bytes, sequence, event.hits);
    if (handled) {
        int rc2=snapshot?0:(handled>0?deliver(id,source,&answer):handled);
        if(id==POOL_QUEUE)printk("\0016R5_DMM op=%#x handle=%#x status=%d bytes=%u bus=%#x\n",answer.op,answer.w[3],(int)answer.w[0]>>16,answer.op==0x18?answer.w[4]:answer.w[8],answer.w[6]);
        if(id!=PANEL_REMOTE || sequence<=380 || !(sequence&255)) printk("\0016R5_BUSINESS seq=%lu task=%d service=%#x client=%#x op=%#x size=%u answer=%u ready=%u rc=%d\n",
            sequence,task,id,source,answer.op,bytes,handled>0?answer.n:0,ready,rc2);
    } else if (sequence <= 16 || !(sequence & (sequence - 1)))
        printk("\0016VIRTUAL_CP_SKIPPED id=%#x source=%#x bytes=%u command=%#x sequence=%lu released=1 CP_business_complete=0\n",
               id, source, bytes, command, sequence);
    return 0;
}
static int reject_sync(u32 id, void *message) {
    if (!message) return -1024;
    unsigned long flags = _raw_spin_lock_irqsave(&lock_word);
    if (rejected != ~(u64)0) ++rejected;
    u64 count = rejected;
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (count <= 16 || !(count & (count - 1)))
        printk("\0016VIRTUAL_CP_SYNC_UNAVAILABLE id=%#x count=%lu caller_owns=1 CP_business_complete=0\n", id, count);
    return -1020; /* The synchronous caller still owns the unchanged request and output. */
}
/* SPDX-License-Identifier: GPL-2.0-only */
/* Observability for a QEMU-only, permanent ARM64 guest transport.
 * Public prototypes from linux/v4.9/include/linux/debugfs.h.
 * Only aggregate counters. No requests or response generation. */
struct dentry;
extern struct dentry *debugfs_create_dir(const char *, struct dentry *);
extern struct dentry *debugfs_create_u64(const char *, unsigned short, struct dentry *, u64 *);
extern struct dentry *debugfs_create_u32(const char *, unsigned short, struct dentry *, u32 *);

static int ok_node(struct dentry *d)
{
    return d != 0 && (unsigned long)d < (unsigned long)-4095;
}
static void r5_export_counts(void)
{
    struct dentry *dir = debugfs_create_dir("r5_cp_counts", 0);
    if (!ok_node(dir)) {
        printk("\0014R5_CP_COUNTERS ready=0\n");
        return;
    }
    int ok = 1;
    ok &= ok_node(debugfs_create_u64("accepted", 0400, dir, &accepted));
    ok &= ok_node(debugfs_create_u64("released", 0400, dir, &released));
    ok &= ok_node(debugfs_create_u64("sync_rejected", 0400, dir, &rejected));
    ok &= ok_node(debugfs_create_u32("retained", 0400, dir, &retained_count));
    ok &= ok_node(debugfs_create_u32("inflight", 0400, dir, &inflight_count));
    ok &= ok_node(debugfs_create_u32("faulted", 0400, dir, &faulted));
/* Imported scalar debugfs helpers use permanent, naturally-aligned storage. */
    ok &= ok_node(debugfs_create_u32("groups", 0400, dir, &groups));
    ok &= ok_node(debugfs_create_u64("ungrouped", 0400, dir, &ungrouped));
    ok &= ok_node(debugfs_create_u64("bytes1504", 0400, dir, &bytes1504));
    ok &= ok_node(debugfs_create_u64("observed1504", 0400, dir, &observed1504));
    ok &= ok_node(debugfs_create_u64("channel1504", 0400, dir, &channel1504));
    ok &= ok_node(debugfs_create_u64("recorded", 0400, dir, &recorded));
    for (u32 i = 0; i < GROUP_LIMIT; ++i) {
        char name[] = "g00s";
        name[1] += i / 10;
        name[2] += i % 10;
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].source));
        name[3] = 'd';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].destination));
        name[3] = 'c';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].command));
        name[3] = 'b';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].bytes));
        name[3] = 'h';
        ok &= ok_node(debugfs_create_u64(name, 0400, dir, &bins[i].hits));
    }

    printk("\0016R5_CP_COUNTERS ready=%d aggregate_only=1 bins=96 metadata_only=1\n", ok);
}

/* SPDX-License-Identifier: GPL-2.0-only
 * In-guest adapter for two 12-channel ADC units. GPIO17 is a bank of
 * virtual contacts in this specific dummy-virt machine. No file I/O.
 * input.ko +0x00..0xbc: msg[0]=0xfff1, byte[4]=unit, results at +6.
 * The caller holds its synchronous message throughout both requests.
 */
#define R5_ADC_REQUEST 0x00720018U
#define R5_INPUT_SOURCE 0x00410025U
typedef unsigned short r5_u16;
struct r5_sample {u32 cmd; u8 unit,pad; r5_u16 ports[12];u8 spare[10];};
_Static_assert(sizeof(struct r5_sample)==40,"ADC sample layout");

static int r5_adc_sample(struct r5_sample *request,u32 len,u32 owner,u32 contacts)
{
    if(!request||len!=40||owner!=R5_INPUT_SOURCE||request->cmd!=0xfff1||request->unit>1)return 0;
    for(unsigned k=0;k<12;k++)request->ports[k]=1023;
    if(request->unit==0){
        static const r5_u16 ladder[5]={45,182,356,519,686};
        for(unsigned i=0;i<5;i++)if(contacts&(1U<<(i+1)))request->ports[0]=ladder[i];
        if(contacts&(1U<<10))request->ports[11]=128;     /* 3 */
        if(contacts&(1U<<11))request->ports[11]=512;     /* 1 */
        if(contacts&(1U<<12))request->ports[11]=896;     /* 2 */
    } else {
        if(contacts&(1U<<13))request->ports[4]=45;       /* 3 */
        if(contacts&(1U<<14))request->ports[4]=182;      /* 4 */
        if(contacts&(1U<<15))request->ports[4]=356;      /* 2 */
        if(contacts&(1U<<16))request->ports[4]=519;      /* 1 */
        if(contacts&(1U<<17))request->ports[5]=519;      /* 5 */
    }
    return 1;
}
#ifndef R5_ADC_TEST
extern int osal_reg_sync_msg_queue_cb(u32,void **,void (*)(void *,unsigned long),unsigned long);
extern int gpio_get_data_bit(unsigned int,unsigned int,unsigned int *);
static void *adc_queue;
static unsigned adc_seen[2],adc_skip;
static void r5_sample_cb(void *msg,unsigned long service)
{
    struct r5_sample *packet=msg;
    if(!msg||service!=R5_ADC_REQUEST)return;
    u32 size=((const u32 *)msg)[-2],owner=osal_get_msg_src(msg);
    if(size!=40||owner!=R5_INPUT_SOURCE||packet->cmd!=0xfff1||packet->unit>1){
        if(adc_skip++<3)printk("\0016R5_ADC_SKIP source=%x size=%u\n",owner,size);
        return;
    }
    unsigned contacts=0;
    for(unsigned pin=packet->unit?13:1;pin<=(packet->unit?17u:12u);pin++){
        unsigned value=0;
        if(pin>5&&pin<10)continue;
        if(gpio_get_data_bit(17,pin,&value)>=0&&value)contacts|=1u<<pin;
    }
    if(!r5_adc_sample(packet,size,owner,contacts))return;
#ifdef R5_CONTACT_LOG
    if(!packet->unit) {
        static unsigned mask,held,edges;
        u32 keys=contacts&0x3eu;
        if(keys!=mask){
            if(mask && ++edges<=800)
                printk("\0016R5_ADCKEY n=%u mask=%x samples=%u\n",edges,mask,held);
            held=0;
            mask=keys;
        }
        if(keys)++held;
    }
#endif
    if(!adc_seen[packet->unit]++)
        printk("\0016R5_ADC_SAMPLE source=%x unit=%u size=%u dpad=%u lower=%u upper=%u/%u\n",
             owner,packet->unit,size,packet->ports[0],packet->ports[11],packet->ports[4],packet->ports[5]);
}
static void r5_register_adc(void)
{
    int rc=osal_reg_sync_msg_queue_cb(R5_ADC_REQUEST,&adc_queue,r5_sample_cb,R5_ADC_REQUEST);
    printk("\0016R5_ADC_REGISTER id=%x rc=%d\n",R5_ADC_REQUEST,rc);
}
#endif

int __attribute__((section(".init.text"))) init_module(void) {
    int result=r5_pci_start();
    if(result){printk("\0013R5_ROM_FAILED rc=%d\n",result);return result;}
    sender_handle.async = receive;
    sender_handle.sync = reject_sync;
    long rc = osal_reg_public((long)&sender_handle);
    printk("\0016VIRTUAL_CP_TRANSPORT_REGISTER rc=%ld typed_device=1 discard_unimplemented_async=1 sync_unavailable=1 original_CP_executed=0\n", rc);
    if (!rc) {r5_export_counts(); r5_register_adc();}
    return (int)rc;
}
