/* SPDX-License-Identifier: GPL-2.0-or-later
 * Read-only TCG diagnostic of pthread/OSAL waits in the disposable ARM guest.
 * Read two ABI frame-chain words. The opt-in loop trace also checks
 * fixed fields in three identified OSD controller messages.
 * Record virtual code addresses, not absolute stack pointers or wait objects. */
#include <qemu-plugin.h>
#include <stdio.h>
#include <string.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;

static FILE *logfile;
static GMutex lock;
static GHashTable *latest;
static unsigned long events, omitted;
enum { SP, FP, LR, SYS, ARG1, ARG0, PC, TLS, CODE, VALUE, NR };
static const char *names[]={"sp","x29","x30","x8","x1","x0","pc","tpidr_el0","x21","x22"};
#ifdef R5_LOOP
static FILE *loop;
static unsigned lines;
static gint64 origin;
#endif
static struct regs {
    struct qemu_plugin_register *r[NR];
    bool seen[NR];
    GByteArray *buf;
} cpus[8];
static void init(unsigned c,void *ptr){
    (void)ptr;
    if(c>=G_N_ELEMENTS(cpus))return;
    struct regs *rs=cpus+c;
    GArray *list=qemu_plugin_get_registers();
    if(!list)return;
    for(guint i=0;i<list->len;i++){
        qemu_plugin_reg_descriptor r=g_array_index(list,qemu_plugin_reg_descriptor,i);
        for(unsigned k=0;k<NR;k++)if(!g_ascii_strcasecmp(r.name,names[k])){
            rs->r[k]=r.handle;
            rs->seen[k]=1;
        }
    }
    g_array_free(list,TRUE);
    rs->buf=g_byte_array_new();
    if(!c)for(unsigned k=0;k<NR;k++)if(!rs->seen[k])
        fprintf(logfile,"# unavailable=%s\n",names[k]);
}
static uint64_t reg(struct regs *rs,unsigned k){
    if(!rs->seen[k])return 0;
    g_byte_array_set_size(rs->buf,0);
    uint64_t v;
    if(!qemu_plugin_read_register(rs->r[k],rs->buf)||rs->buf->len!=8)return 0;
    memcpy(&v,rs->buf->data,8);
    return GUINT64_FROM_LE(v);
}
static bool user(uint64_t v){return v>=UINT64_C(0x7c00000000)&&v<UINT64_C(0x8000000000);}
static uint32_t tag(uint64_t addr){return (uint32_t)((addr>>4)*2654435761U);}
struct row {
    uint32_t token,thread,op,q,object;
    unsigned long event,count;
    uint64_t ret[22];
    unsigned n;
};
static GHashTable *queues;
static void trace(unsigned c,void *ud){
    if(c>=G_N_ELEMENTS(cpus))return;
    struct regs *rs=&cpus[c];
    unsigned is_queue=GPOINTER_TO_UINT(ud);
    uint64_t nr=is_queue?0:reg(rs,SYS);
    if(!is_queue&&nr!=29&&nr!=98&&nr!=101&&nr!=115&&nr!=73)return;
    uint32_t arg1=reg(rs,ARG1);
    if(nr==29&&arg1!=0x80000007U&&arg1!=0x80000004U&&arg1!=0x80000005U&&arg1!=0x80000001U)return;
    if(nr==98&&(arg1&127)!=0&&(arg1&127)!=9)return;
    uint64_t sp=reg(rs,SP);
    if(!user(sp)||sp%16)return;
    uint64_t tls=reg(rs,TLS);
    uint32_t thread=tag(tls?tls:sp&~UINT64_C(0xffff));
    uint32_t arg0=reg(rs,ARG0);
    g_mutex_lock(&lock);
    if(is_queue){
        g_hash_table_insert(queues,GUINT_TO_POINTER(thread),GUINT_TO_POINTER(arg0));
        g_mutex_unlock(&lock);
        return;
    }
    uint32_t token=tag(sp);
    struct row *rec=g_hash_table_lookup(latest,GUINT_TO_POINTER(token));
    if(!rec){
        if(g_hash_table_size(latest)>=32768){omitted++;g_mutex_unlock(&lock);return;}
        rec=g_new0(struct row,1);
        rec->token=token;
        g_hash_table_insert(latest,GUINT_TO_POINTER(token),rec);
    }
    rec->thread=thread;
    rec->op=nr==29?arg1:nr;
    rec->q=nr==29&&(arg1==0x80000007U||arg1==0x80000001U)?GPOINTER_TO_UINT(g_hash_table_lookup(queues,GUINT_TO_POINTER(thread))):0;
    rec->object=nr==98?tag(reg(rs,ARG0)):0;
    rec->event=++events;
    rec->count++;
    rec->n=0;
    uint64_t fp=reg(rs,FP),lr=reg(rs,LR),pc=reg(rs,PC);
    if(user(pc))rec->ret[rec->n++]=pc;
    if(user(lr))rec->ret[rec->n++]=lr;
    for(unsigned i=0;i<20;i++){
        if(fp<sp||fp-sp>65536||fp%16||!user(fp))break;
        g_byte_array_set_size(rs->buf,0);
        if(!qemu_plugin_read_memory_vaddr(fp,rs->buf,16)||rs->buf->len!=16)break;
        uint64_t data[2];
        memcpy(data,rs->buf->data,16);
        uint64_t next=GUINT64_FROM_LE(data[0]),ret=GUINT64_FROM_LE(data[1]);
        if(!user(ret)||ret%4)break;
        if(!rec->n||rec->ret[rec->n-1]!=ret)rec->ret[rec->n++]=ret;
        if(next<=fp)break;
        fp=next;
    }
    g_mutex_unlock(&lock);
}
#ifdef R5_LOOP
/* No button message or image contents. Check the command and geometry
 * in the A7RV libObj OSD swap control structs (8, 12 and 36 bytes). */
static void track(unsigned c,void *ud){
    if(c>=G_N_ELEMENTS(cpus))return;
    struct regs *rs=cpus+c;
    unsigned k=GPOINTER_TO_UINT(ud);
#ifdef R5_SENSOR_TRACE
    if(k>=4){
        /* Identify the setting that follows a deliberate user change.
           Record only key identifiers or the two small frame-mode enums.
           Never dereference the write buffer. */
        uint32_t key=reg(rs,ARG0),mode=(k==12||k==4)?(uint32_t)reg(rs,ARG1):0;
        if(k==11)key=0;
        if(k==12&&(key>2||mode>2))return;
        g_mutex_lock(&lock);
        fprintf(loop,"%"G_GINT64_FORMAT" T api=%u id=%08x mode=%u\n",
            g_get_monotonic_time()-origin,k,key,mode);
        g_mutex_unlock(&lock);
        return;
    }
#endif
    if(k==0)trace(c,GUINT_TO_POINTER(1));
    uint32_t id=reg(rs,k==3?CODE:ARG0);
    if(k==2&&!(id>>28==9||(id>>16)==0x55||(id>>16)==0x8288||(id>>16)==0x8280||(id>>16)==0x7a))return;
    uint64_t lr=reg(rs,LR);
    if(k!=3&&!user(lr))return;
    g_mutex_lock(&lock);
    if(k==2&&(id==0x8280084dU||id==0x8280084eU||id==0x8280074dU)&&lines<18000){
        uint64_t a=reg(rs,ARG1);
        unsigned len=id==0x8280084dU?36:id==0x8280084eU?8:12;
        g_byte_array_set_size(rs->buf,0);
        if(user(a)&&qemu_plugin_read_memory_vaddr(a,rs->buf,len)&&rs->buf->len==len){
            uint32_t data[9]={0};
            memcpy(data,rs->buf->data,len);
            fprintf(loop,"%"G_GINT64_FORMAT" D id=%08x",g_get_monotonic_time()-origin,id);
            for(unsigned i=0;i<len/4;i++)fprintf(loop," %08x",GUINT32_FROM_LE(data[i]));
            fputc('\n',loop);
        }
    }
    if(k==3||lines++<18000)
        fprintf(loop,"%"G_GINT64_FORMAT" %c id=%08x val=%08x lr=%"PRIx64" cpu=%u\n",
           g_get_monotonic_time()-origin,"WSPK"[k],id,
           (uint32_t)(k==3?reg(rs,VALUE):k==0?reg(rs,ARG1):0),k==3?0:lr,c);
    g_mutex_unlock(&lock);
}
static void candidates(struct qemu_plugin_tb *tb,uint64_t first,size_t n){
    static const uint32_t sites[][4]={
        {0x858,0xa9aa7bfd,0x528ee822,0x72a00362},
        {0xa70,0xa9be7bfd,0x910003fd,0xf9000bf3},
        {0xe60,0xa9ab7bfd,0x910003fd,0xa90363f7},
        {0x3d0,0x29007c55,0x29015c56,0xf9402ba1},
#ifdef R5_SENSOR_TRACE
        {0xff0,0xa9be7bfd,0x12800003,0xaa0203e6}, /* Backup_write */
        {0x108,0xd100c3ff,0x12800005,0xaa0303e7},
        {0x0c4,0xa9be7bfd,0x12800003,0xaa0203e6},
        {0x204,0xd100c3ff,0x12800005,0xaa0303e7},
        {0x034,0xa9be7bfd,0x12800004,0x93407c67},
        {0x15c,0xd100c3ff,0x12800006,0xaa0303e7},
        {0x780,0xa9be7bfd,0x12800004,0x2a0303e7},
        {0xc90,0xa9bc7bfd,0x528000a2,0x910003fd}, /* send 40a2 */
        {0x8ec,0x7100041f,0x540000c0,0}, /* convert APS-C enum */
#endif
    };
    int kernel=first>=UINT64_C(0xffffff8000000000)&&first<UINT64_C(0xffffff8008000000);
    if(!kernel&&!user(first))return;
    for(unsigned k=kernel?3u:0u;k<(kernel?4u:G_N_ELEMENTS(sites));k++){
        if(k==3&&!kernel)continue;
        unsigned j=(sites[k][0]-(first&4095))&4095;
        j/=4;
        unsigned nwords=sites[k][3]?3:2;
        if(j+nwords>n)continue;
        unsigned i=0;
        for(;i<nwords;i++){
            struct qemu_plugin_insn *p=qemu_plugin_tb_get_insn(tb,i+j);
            uint32_t ins;
            if(qemu_plugin_insn_data(p,&ins,4)!=4||GUINT32_FROM_LE(ins)!=sites[k][i+1])break;
        }
        if(i==nwords)qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(tb,j),track,
                                     QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
    }
}
#endif
static void translate(struct qemu_plugin_tb *tb,void *opaque){
    (void)opaque;
    uint64_t first=qemu_plugin_tb_vaddr(tb);
    size_t n=qemu_plugin_tb_n_insns(tb);
#ifdef R5_LOOP
    candidates(tb,first,n);
#endif
    if(!user(first)||!n)return;
    struct qemu_plugin_insn *last=qemu_plugin_tb_get_insn(tb,n-1);
    uint32_t word=0;
    if(qemu_plugin_insn_data(last,&word,4)==4&&GUINT32_FROM_LE(word)==0xd4000001u)
        qemu_plugin_register_vcpu_insn_exec_cb(last,trace,QEMU_PLUGIN_CB_R_REGS,NULL);
    static const struct key{const char *name;uint32_t off,lib,n,words[4];} plan[]={
#include "out/events.h"
    };
    const struct key *k=&plan[14];
    if((first&4095)!=(k->off&4095)||n<2)return;
    for(int i=0;i<2;i++)if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(tb,i),&word,4)!=4||
                            GUINT32_FROM_LE(word)!=k->words[i])return;
    qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(tb,0),trace,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(1));
}
static void finish(void *unused){
    (void)unused;
#ifdef R5_LOOP
    fclose(loop);
#endif
    GHashTableIter it;
    gpointer key,val;
    g_hash_table_iter_init(&it,latest);
    while(g_hash_table_iter_next(&it,&key,&val)){
        struct row *r=val;
        fprintf(logfile,"%08x %08x %lx %lx %x %x %x",r->token,r->thread,r->event,r->count,r->op,r->q,r->object);
        for(unsigned i=0;i<r->n;i++)fprintf(logfile," %" PRIx64,r->ret[i]);
        fputc('\n',logfile);
    }
    fprintf(logfile,"# total=%lu keys=%u omitted=%lu\n",events,g_hash_table_size(latest),omitted);
    g_hash_table_destroy(queues);g_hash_table_destroy(latest);
    for(unsigned i=0;i<G_N_ELEMENTS(cpus);i++)if(cpus[i].buf)g_byte_array_unref(cpus[i].buf);
    fclose(logfile);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,int argc,char **argv){
    (void)argc;(void)argv;
    const char *file=getenv("R5_STALLS");
#ifdef R5_LOOP
    const char *path=getenv("R5_LOOP_LOG");
    if(!path||!(loop=fopen(path,"w")))return -1;
    setvbuf(loop,NULL,_IOLBF,0);
    origin=g_get_monotonic_time();
#endif
    if(!info->system_emulation||!file||!(logfile=fopen(file,"w")))return -1;
    latest=g_hash_table_new_full(g_direct_hash,g_direct_equal,NULL,g_free);
    queues=g_hash_table_new(g_direct_hash,g_direct_equal);
    qemu_plugin_register_vcpu_init_cb(id,init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
