/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional TCG evidence for a disposable ILCE-7RM5 4.00 guest. Reads only
 * scalar input arguments at known instructions. No guest state changes.
 * The stock dispatch and exposure branch visits are distinct from guest
 * enqueue logs. Neither proves a lens response or recorded image. */
#include <qemu-plugin.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
static struct registers {
    struct qemu_plugin_register *x[4];
    GByteArray *buffer;
} cpus[4];
static GMutex gate;
static FILE *logfile;
static uint64_t app;
static unsigned seq;
static const struct site {
    unsigned off;
    const char *name;
    uint32_t words[4];
} points[]={
    /* AppFw input mapper, used only to identify the relocated module. */
    {0x17fd3c8,"input",{0xa9be7bfd,0xaa0003e1,0x910003fd,0xa90153f3}},
    /* execute_dial_function(item, step, type) */
    {0x1ba8df0,"assign",{0xa9b97bfd,0x910003fd,0xa90363f7,0x910183b7}},
    {0x1b706a0,"av_m",{0xa9ba7bfd,0x910003fd,0xa90363f7,0x910143b7}},
    {0x1b708b0,"tv_m",{0xa9ba7bfd,0x910003fd,0xa90363f7,0x910143b7}},
    {0x1b70ac0,"av",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
    {0x1b70c30,"tv",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
    {0x1b70314,"tv_step",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
};
static void init(unsigned cpu,void *opaque){
    (void)opaque;
    if(cpu>=G_N_ELEMENTS(cpus))return;
    struct registers *r=&cpus[cpu];
    static const char *names[]={"x0","x1","x2","x3"};
    GArray *list=qemu_plugin_get_registers();
    if(!list)return;
    for(guint i=0;i<list->len;i++){
        qemu_plugin_reg_descriptor d=g_array_index(list,qemu_plugin_reg_descriptor,i);
        for(guint k=0;k<G_N_ELEMENTS(names);k++)
            if(!g_ascii_strcasecmp(d.name,names[k]))r->x[k]=d.handle;
    }
    g_array_free(list,TRUE);
    r->buffer=g_byte_array_new();
}
static int get_word(struct registers *r,unsigned i,uint32_t *out){
    if(!r->x[i]||!r->buffer)return 0;
    g_byte_array_set_size(r->buffer,0);
    if(!qemu_plugin_read_register(r->x[i],r->buffer)||r->buffer->len!=8)return 0;
    memcpy(out,r->buffer->data,4);
    *out=GUINT32_FROM_LE(*out);
    return 1;
}
static void record(unsigned cpu,void *opaque){
    if(cpu>=G_N_ELEMENTS(cpus))return;
    unsigned k=GPOINTER_TO_UINT(opaque);
    struct registers *r=&cpus[cpu];
    uint32_t a,b,c;
    if(!get_word(r,1,&b))return;
    if(k==1){
        if(!get_word(r,2,&a)||!get_word(r,3,&c))return;
        g_mutex_lock(&gate);
        fprintf(logfile,"%u assign item=%x step=%d type=%u\n",++seq,b,(int32_t)a,c);
    }else{
        g_mutex_lock(&gate);
        fprintf(logfile,"%u branch=%s step=%d\n",++seq,points[k].name,(int32_t)b);
    }
    g_mutex_unlock(&gate);
}
static void translate(struct qemu_plugin_tb *tb,void *opaque){
    (void)opaque;
    uint64_t first=qemu_plugin_tb_vaddr(tb);
    if(first<UINT64_C(0x7c00000000)||first>=UINT64_C(0x8000000000))return;
    size_t n=qemu_plugin_tb_n_insns(tb);
    for(unsigned k=0;k<G_N_ELEMENTS(points);k++){
        unsigned j=((points[k].off-first)&4095u)/4;
        if(j+4>n)continue;
        unsigned w=0;
        for(;w<4;w++){
            uint32_t raw;
            if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(tb,j+w),&raw,4)!=4||
               GUINT32_FROM_LE(raw)!=points[k].words[w])break;
        }
        if(w!=4)continue;
        uint64_t base=first+j*4-points[k].off;
        g_mutex_lock(&gate);
        if(k==0&&!app)app=base;
        int match=app==base;
        g_mutex_unlock(&gate);
        if(k&&match)qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(tb,j),
               record,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
    }
}
static void finish(void *opaque){
    (void)opaque;
    fclose(logfile);
    for(unsigned i=0;i<G_N_ELEMENTS(cpus);i++)
        if(cpus[i].buffer)g_byte_array_unref(cpus[i].buffer);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,
                                           int argc,char **argv){
    (void)argc;(void)argv;
    const char *file=getenv("R5_DIAL_LOG");
    if(!info->system_emulation||!file||!(logfile=fopen(file,"wx")))return -1;
    setvbuf(logfile,NULL,_IOLBF,0);
    qemu_plugin_register_vcpu_init_cb(id,init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
