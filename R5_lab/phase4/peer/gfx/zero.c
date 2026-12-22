/* SPDX-License-Identifier: GPL-2.0-or-later
 * Limited, read-only diagnostic. The architecture helper in this guest
 * branches here for an empty translation request. Record the instruction
 * locations of its kernel callers to distinguish drivers. Never save the
 * stack, translated addresses or contents of mapped buffers.
 * The optional cache build records pool name, capacity, allocation sizes
 * and counts only. It does not modify the allocator or mapped images.
 */
#include <qemu-plugin.h>
#include <stdio.h>
#include <string.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
enum {LR,FP,SP,P0,P1,P2,S19,NR};
static const char *names[]={"x30","x29","sp","x0","x1","x2","x19"};
struct state {struct qemu_plugin_register *r[NR];bool present[NR];GByteArray *b;};
static struct state cpus[8];
static FILE *trace;
static GMutex lock;
static unsigned calls;
static void init(unsigned c,void *opaque) {
    (void)opaque;
    if(c>=G_N_ELEMENTS(cpus))return;
    GArray *a=qemu_plugin_get_registers();
    if(!a)return;
    for(unsigned i=0;i<a->len;i++) {
        qemu_plugin_reg_descriptor r=g_array_index(a,qemu_plugin_reg_descriptor,i);
        for(unsigned j=0;j<NR;j++)if(!strcmp(r.name,names[j])){
            cpus[c].r[j]=r.handle;
            cpus[c].present[j]=true; /* x0 may have handle zero */
        }
    }
    g_array_free(a,TRUE);
    cpus[c].b=g_byte_array_new();
}
static uint64_t read_reg(struct state *s,unsigned k){
    uint64_t v=0;
    g_byte_array_set_size(s->b,0);
    if(s->present[k] && qemu_plugin_read_register(s->r[k],s->b) && s->b->len==8)
        memcpy(&v,s->b->data,8);
    return GUINT64_FROM_LE(v);
}
static bool code(uint64_t a){
    return a>=UINT64_C(0xffffff8000000000) && a<UINT64_C(0xffffff8010000000) && !(a&3);
}
static void observe(unsigned c,void *tag){
    (void)tag;
    if(c>=G_N_ELEMENTS(cpus) || !cpus[c].b)return;
    struct state *s=cpus+c;
    uint64_t ret[7]={read_reg(s,LR)},fp=read_reg(s,FP),sp=read_reg(s,SP);
    unsigned n=1;
    while(n<G_N_ELEMENTS(ret) && sp>=UINT64_C(0xffffff8000000000) && fp>=sp &&
          fp-sp<16384 && !(fp&15)) {
        uint64_t pair[2];
        g_byte_array_set_size(s->b,0);
        if(!qemu_plugin_read_memory_vaddr(fp,s->b,16)||s->b->len!=16)break;
        memcpy(pair,s->b->data,16);
        uint64_t next=GUINT64_FROM_LE(pair[0]),pc=GUINT64_FROM_LE(pair[1]);
        if(!code(pc))break;
        ret[n++]=pc;
        if(next<=fp)break;
        fp=next;
    }
    g_mutex_lock(&lock);
    if(++calls<=600) {
        fprintf(trace,"EMPTY %u",calls);
        for(unsigned i=0;i<n;i++)if(code(ret[i]))fprintf(trace," %"PRIx64,ret[i]);
        fputc('\n',trace);
    }
    g_mutex_unlock(&lock);
}
#ifdef R5_CACHE
static unsigned events;
static void pool(unsigned c,void *tag){
    if(c>=G_N_ELEMENTS(cpus)||!cpus[c].b)return;
    struct state *s=cpus+c;
    unsigned step=GPOINTER_TO_UINT(tag);
    uint64_t ptr=read_reg(s,step==2 ? S19 : P0);
    if(ptr<UINT64_C(0xffffff8000000000)||ptr>UINT64_MAX-80||(ptr&7))return;
    g_byte_array_set_size(s->b,0);
    if(!qemu_plugin_read_memory_vaddr(ptr,s->b,72)||s->b->len!=72)return;
    char name[17]={0};
    uint32_t count,capacity;
    memcpy(&count,s->b->data+8,4);
    memcpy(&capacity,s->b->data+24,4);
    for(unsigned i=0;i<16&&s->b->data[56+i];i++) {
        unsigned b=s->b->data[56+i];
        name[i]=g_ascii_isalnum(b)||b=='-'||b=='_'?b:'_';
    }
    if(!name[0])name[0]='?';
    uint64_t size=step==1?read_reg(s,P2):0,alignment=step==1?read_reg(s,P1):0;
    if(step==2 && read_reg(s,P0)!=0)return;
    g_mutex_lock(&lock);
    if(++events<=100000)
        fprintf(trace,"POOL %u %s %u %u %"PRIu64" %"PRIu64"\n",
                step,name,GUINT32_FROM_LE(capacity),GUINT32_FROM_LE(count),size,alignment);
    g_mutex_unlock(&lock);
}
static void trace_pools(struct qemu_plugin_tb *tb){
    uint64_t pc=qemu_plugin_tb_vaddr(tb);
    if(pc<UINT64_C(0xffffff8000100000)||pc>=UINT64_C(0xffffff8008000000))return;
    if((pc&0xfff)!=0x9f8&&(pc&0xfff)!=0xa10&&(pc&0xfff)!=0xb10&&(pc&0xfff)!=0xbf0)return;
    struct qemu_plugin_insn *p=qemu_plugin_tb_get_insn(tb,0);
    uint32_t v;
    if(qemu_plugin_insn_data(p,&v,4)!=4)return;
    v=GUINT32_FROM_LE(v);
    unsigned k=0;
    if((pc&0xfff)==0x9f8 && v==0xa9be7bfd)k=1;
    if((pc&0xfff)==0xa10 && v==0xb4000080)k=2;
    if((pc&0xfff)==0xb10 && v==0xa9be7bfd)k=3;
    if((pc&0xfff)==0xbf0 && v==0x39412001)k=4;
    if(k && (pc&~UINT64_C(4095))==UINT64_C(0xffffff8000a25000))
        qemu_plugin_register_vcpu_insn_exec_cb(p,pool,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
}
#endif
static void translate(struct qemu_plugin_tb *tb,void *opaque){
    (void)opaque;
#ifdef R5_CACHE
    trace_pools(tb);
#endif
    if(qemu_plugin_tb_vaddr(tb)!=UINT64_C(0xffffff800839c058))return;
    uint32_t v;
    struct qemu_plugin_insn *p=qemu_plugin_tb_get_insn(tb,0);
    if(qemu_plugin_insn_data(p,&v,4)!=4||GUINT32_FROM_LE(v)!=0xd0001c21u)return;
    qemu_plugin_register_vcpu_insn_exec_cb(p,observe,QEMU_PLUGIN_CB_R_REGS,NULL);
}
static void finish(void *opaque) {
    (void)opaque;
    fprintf(trace,"END %u\n",calls);
    for(unsigned i=0;i<G_N_ELEMENTS(cpus);i++)if(cpus[i].b)g_byte_array_unref(cpus[i].b);
    fclose(trace);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *inf,int argc,char **argv){
    (void)argc;(void)argv;
    const char *p=getenv("R5_EMPTY_LOG");
    if(!inf->system_emulation||!p||!p[0]||!(trace=fopen(p,"w")))return -1;
    setvbuf(trace,NULL,_IOLBF,0);
    qemu_plugin_register_vcpu_init_cb(id,init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
