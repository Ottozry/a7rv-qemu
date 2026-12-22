/* SPDX-License-Identifier: GPL-2.0-or-later
 * Read-only QEMU plugin. Never inspect guest buffers. Record only queue IDs,
 * timeouts, API results and code locations. SP is used for matching, never logged. */
#include <qemu-plugin.h>
#include <stdio.h>
#include <string.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version = QEMU_PLUGIN_VERSION;
static struct site { const char *name; uint32_t off,lib,n,words[4]; } const sites[]={
#include "out/events.h"
};
enum { BEGIN,LOCAL_RESULT,COMMAND,SOURCE,SEND,SENT,RECEIVE,RECEIVED,MATCH,OK,
       RELEASED,CLOSE_RESULT,FREE_QUEUE,END,WAIT_API,SEND_API,SYNC_API };
static GMutex lock;
static FILE *logfile;
static gint64 start;
static uint64_t ufbase,top;
static unsigned done,calls;
static struct regset {
    struct qemu_plugin_register *reg[5];
    bool present[5]; /* QEMU 11 may encode index 0 (x0) as a null handle. */
    GByteArray *buf;
} cpu[8];
static const char *names[]={"x0","x1","x2","sp","x30"};

static void init_cpu(unsigned int c,void *unused){
    (void)unused;
    if(c>=G_N_ELEMENTS(cpu))return;
    GArray *regs=qemu_plugin_get_registers();
    if(!regs)return;
    for(guint i=0;i<regs->len;i++){
        qemu_plugin_reg_descriptor r=g_array_index(regs,qemu_plugin_reg_descriptor,i);
        for(unsigned j=0;j<G_N_ELEMENTS(names);j++)
            if(!strcmp(names[j],r.name)){cpu[c].reg[j]=r.handle;cpu[c].present[j]=true;}
    }
    g_array_free(regs,TRUE);
    cpu[c].buf=g_byte_array_new();
    for(unsigned j=0;j<G_N_ELEMENTS(names);j++)if(!cpu[c].present[j])
        fprintf(logfile,"# unavailable=%s cpu=%u\n",names[j],c);
}
static uint64_t readreg(unsigned c,unsigned i){
    struct regset *r=&cpu[c];
    if(!r->present[i]||!r->buf)return 0;
    g_byte_array_set_size(r->buf,0);
    if(!qemu_plugin_read_register(r->reg[i],r->buf)||r->buf->len!=8)return 0;
    uint64_t v;
    memcpy(&v,r->buf->data,8);
    return GUINT64_FROM_LE(v);
}
static void observe(unsigned int c,void *tag){
    if(c>=G_N_ELEMENTS(cpu))return;
    uint64_t packed=GPOINTER_TO_SIZE(tag), pc=packed>>8;
    unsigned k=packed&255;
    g_mutex_lock(&lock);
    uint64_t sp=readreg(c,3);
    if(k==BEGIN&&sp){
        ufbase=pc-sites[k].off;
        top=sp;
        done=0;
    }
    if(!ufbase || !sp)goto leave;
    if(!sites[k].lib){
        if(ufbase+sites[k].off!=pc || sp>top || top-sp>0x1000 || done)goto leave;
    }else{
        /* Match the one application stack without logging its addresses. */
        if((sp>top ? sp-top : top-sp)>0x10000 || calls++>=2048)goto leave;
    }
    uint32_t a=readreg(c,0),b=readreg(c,1),d=readreg(c,2);
    fprintf(logfile,"t_us=%" G_GINT64_FORMAT " ev=%s pc=0x%" PRIx64,
            g_get_monotonic_time()-start,sites[k].name,pc);
    switch(k){
        case SOURCE:fprintf(logfile," src=0x%08x",b);break;
        case COMMAND:fprintf(logfile," cmd=0x%x",a);break;
        case SEND:case RECEIVE:case WAIT_API:case SEND_API:case SYNC_API:
            fprintf(logfile," q=0x%08x",a);
            if(k==RECEIVE||k==WAIT_API)fprintf(logfile," timeout=0x%08x",d);
            if(sites[k].lib)fprintf(logfile," caller=0x%" PRIx64 " after=%u",readreg(c,4),done);
            break;
        case FREE_QUEUE:fprintf(logfile," q=0x%08x",d);break;
        case LOCAL_RESULT:case SENT:case RECEIVED:case RELEASED:case CLOSE_RESULT:case END:
            fprintf(logfile," rc=%d",(int32_t)a);
            if(k==END)done=1;
            break;
        default:break;
    }
    fputc('\n',logfile);
leave:
    g_mutex_unlock(&lock);
}
static void translate(struct qemu_plugin_tb *tb,void *unused){
    (void)unused;
    uint64_t first=qemu_plugin_tb_vaddr(tb);
    if(first<UINT64_C(0x7c00000000)||first>=UINT64_C(0x8000000000))return;
    size_t n=qemu_plugin_tb_n_insns(tb);
    for(unsigned k=0;k<G_N_ELEMENTS(sites);k++){
        const struct site *p=&sites[k];
        size_t delta=(p->off-first)&4095;
        if(delta%4 || delta/4+p->n>n)continue;
        uint64_t pc=first+delta;
        unsigned j=0;
        struct qemu_plugin_insn *at=NULL;
        for(;j<p->n;j++){
            struct qemu_plugin_insn *ins=qemu_plugin_tb_get_insn(tb,delta/4+j);
            uint32_t v;
            if(qemu_plugin_insn_vaddr(ins)!=pc+4*j || qemu_plugin_insn_data(ins,&v,4)!=4 ||
               GUINT32_FROM_LE(v)!=p->words[j])break;
            if(!j)at=ins;
        }
        if(j==p->n)qemu_plugin_register_vcpu_insn_exec_cb(at,observe,QEMU_PLUGIN_CB_R_REGS,
                                                   GSIZE_TO_POINTER((pc<<8)|k));
    }
}
static void finish(void *unused){
    (void)unused;
    for(unsigned c=0;c<G_N_ELEMENTS(cpu);c++)if(cpu[c].buf)g_byte_array_unref(cpu[c].buf);
    fprintf(logfile,"# complete=1 end=%u calls=%u\n",done,calls);
    fclose(logfile);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                          int argc,char **argv){
    (void)argc;(void)argv;
    const char *file=getenv("R5_PEER_TRACE");
    if(!info->system_emulation || !file || !*file || !(logfile=fopen(file,"w")))return -1;
    setvbuf(logfile,NULL,_IOLBF,0);
    start=g_get_monotonic_time();
    qemu_plugin_register_vcpu_init_cb(id,init_cpu,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
