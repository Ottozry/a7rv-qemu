/* SPDX-License-Identifier: GPL-2.0-or-later
 * Observe only the LDEC input descriptor, and its bus address on the two
 * sides of the PL330 driver. No dereference and no writes to guest memory. */
#include <qemu-plugin.h>
#include <stdio.h>
#include <string.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
static struct{uint32_t off,ins[3];} const phases[]={
    {0xb8,{0x910103b6,0x290b07b4,0x29060fa4}}, /* w2=to w3=from w4=bytes */
    {0xc8,{0xf90033a0,0x58000aa1,0x910163a0}}, /* descriptor entire PA */
    {0x9d8,{0xaa0003f7,0xf9404fa8,0xb4005500}}, /* round-trip KVA */
    {0xa00,{0x52901001,0x72a01001,0x51000402}} /* size recalled */
};
static FILE *trace;
static GMutex mutex;
static const char *regs[]={"x0","x2","x3","x4","x29"};
static unsigned count[4];
static struct {struct qemu_plugin_register *h[5]; unsigned valid; GByteArray *b;} cpu[8];
static void on_init(unsigned c,void *u){
    if(c>=8)return;
    GArray *a=qemu_plugin_get_registers();
    if(!a)return;
    for(unsigned i=0;i<a->len;i++){
        qemu_plugin_reg_descriptor r=g_array_index(a,qemu_plugin_reg_descriptor,i);
        for(unsigned j=0;j<5;j++)if(!strcmp(regs[j],r.name)){
            cpu[c].h[j]=r.handle;
            cpu[c].valid|=1U<<j;
        }
    }
    g_array_free(a,TRUE);
    cpu[c].b=g_byte_array_new();
}
static uint64_t read_reg(unsigned c,unsigned j){
    uint64_t v=0;
    GByteArray *b=cpu[c].b;
    g_byte_array_set_size(b,0);
    if(qemu_plugin_read_register(cpu[c].h[j],b) && b->len==8)memcpy(&v,b->data,8);
    return GUINT64_FROM_LE(v);
}
static void on_ins(unsigned c,void *tag){
    if(c>=8||cpu[c].valid!=31)return;
    unsigned k=GPOINTER_TO_UINT(tag);
    g_mutex_lock(&mutex);
    if(count[k]++<128){
        if(k==0)fprintf(trace,"LDEC%u desc=%016"PRIx64" from=%08x to=%08x len=%u\n",
          c,read_reg(c,4)+48,(uint32_t)read_reg(c,2),(uint32_t)read_reg(c,1),(uint32_t)read_reg(c,3));
        if(k==1)fprintf(trace,"PHY%u pa=%09"PRIx64"\n",c,read_reg(c,0));
        if(k==2)fprintf(trace,"DMA%u desc=%016"PRIx64"\n",c,read_reg(c,0));
        if(k==3)fprintf(trace,"LEN%u len=%u\n",c,(uint32_t)read_reg(c,0));
    }
    g_mutex_unlock(&mutex);
}
static void translate(struct qemu_plugin_tb *tb,void *data){
    uint64_t first=qemu_plugin_tb_vaddr(tb);
    if(first<UINT64_C(0xffffff8000000000)||first>=UINT64_C(0xffffff8008000000))return;
    size_t n=qemu_plugin_tb_n_insns(tb);
    for(unsigned k=0;k<G_N_ELEMENTS(phases);k++){
        size_t i=((phases[k].off-first)&4095)/4;
        if(i+3>n)continue;
        unsigned j=0;
        for(;j<3;j++){
            uint32_t v;
            if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(tb,i+j),&v,4)!=4||
               GUINT32_FROM_LE(v)!=phases[k].ins[j])break;
        }
        if(j==3)qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(tb,i),
            on_ins,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
    }
}
static void finish(void *u){
    fprintf(trace,"counts %u %u %u %u\n",count[0],count[1],count[2],count[3]);
    for(unsigned i=0;i<8;i++)if(cpu[i].b)g_byte_array_unref(cpu[i].b);
    fclose(trace);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *inf,int argc,char **argv){
    const char *file=getenv("R5_DMA_WATCH");
    if(!inf->system_emulation||!file||!file[0]||!(trace=fopen(file,"w")))return -1;
    setvbuf(trace,NULL,_IOLBF,0);
    qemu_plugin_register_vcpu_init_cb(id,on_init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
