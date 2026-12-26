/* SPDX-License-Identifier: GPL-2.0-or-later
 * Optional TCG evidence for a disposable ILCE-7RM5 4.00 guest. Reads only
 * scalar input arguments at known instructions. No guest state changes.
 * The stock dispatch and exposure branch visits are distinct from guest
 * enqueue logs. Neither proves a lens response or recorded image. */
#include <qemu-plugin.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifdef R5_LIVE
#include "observer.h"
#endif

QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
static struct registers {
    struct qemu_plugin_register *x[9];
    uint8_t seen[9];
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
#ifdef R5_LIVE
    {0x3555664,"2044",{0xd2801c00,0x97e33c17,0xaa0003f4,0x52800f60}},
    {0x355532c,"201b",{0xd2800180,0x97e33ce5,0x52801342,0x79401264}},
    {0x35552d4,"200e",{0xd2800580,0x97e33cfb,0xaa0003f4,0x528004c0}},
    {0x3556a0c,"2036",{0xd2800100,0x97e3372d,0xaa0003f4,0x528004a0}},
    {0x35556b4,"204a",{0xd2800200,0x97e33c03,0xaa0003f4,0x52800f80}},
    {0x1ff0,"Backup_write",{0xa9be7bfd,0x12800003,0xaa0203e6,0x2a0103e5}},
    {0x3557d74,"201d",{0xd2800200,0x97e33253,0xaa0003f4,0x528020e0}},
#endif
};
static void init(unsigned cpu,void *opaque){
    (void)opaque;
    if(cpu>=G_N_ELEMENTS(cpus))return;
    struct registers *r=&cpus[cpu];
    static const char *names[]={"x0","x1","x2","x3","x19","x4","x5","x6","x7"};
    GArray *list=qemu_plugin_get_registers();
    if(!list)return;
    for(guint i=0;i<list->len;i++){
        qemu_plugin_reg_descriptor d=g_array_index(list,qemu_plugin_reg_descriptor,i);
        for(guint k=0;k<G_N_ELEMENTS(names);k++)
            if(!g_ascii_strcasecmp(d.name,names[k])){r->x[k]=d.handle;r->seen[k]=1;}
    }
    g_array_free(list,TRUE);
    r->buffer=g_byte_array_new();
}
static int get_word(struct registers *r,unsigned i,uint32_t *out){
    if(!r->seen[i]||!r->buffer)return 0;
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
#ifdef R5_LIVE
    if(k==12){
        if(get_word(r,0,&a)&&a==0x2cf&&get_word(r,1,&b)){
            g_mutex_lock(&gate);
            if(b==0x2cf032d||b==0x2cf0339||b==0x2cf027d||b==0x2cf0050||
               b==0x2cf01f5||b==0x2cf0349)
                observed_setting(logfile,b,r->x[2],r->buffer);
            g_mutex_unlock(&gate);
        }
        return;
    }
    if(k>=7){
        g_mutex_lock(&gate);
        observed_status(logfile,points[k].name,r->x[4],r->buffer);
        g_mutex_unlock(&gate);
        return;
    }
#endif
    if(!get_word(r,1,&b))return;
    if(k==1){
        if(!get_word(r,2,&a)||!get_word(r,3,&c))return;
        g_mutex_lock(&gate);
        fprintf(logfile,"%u assign item=%x step=%d type=%u\n",++seq,b,(int32_t)a,c);
#ifdef R5_LIVE
        observed_dial(1,b,a,c);
#endif
    }else{
        g_mutex_lock(&gate);
        fprintf(logfile,"%u branch=%s step=%d\n",++seq,points[k].name,(int32_t)b);
#ifdef R5_LIVE
        observed_dial(k,0,b,0);
#endif
    }
    g_mutex_unlock(&gate);
}
#ifdef R5_CARD
#include "observe.h"
#endif
static void translate(struct qemu_plugin_tb *tb,void *opaque){
    (void)opaque;
    uint64_t first=qemu_plugin_tb_vaddr(tb);
    if(first<UINT64_C(0x7c00000000)||first>=UINT64_C(0x8000000000))return;
    size_t n=qemu_plugin_tb_n_insns(tb);
#ifdef R5_CARD
    play_follow(tb,first,n);
#endif
    for(unsigned k=0;k<G_N_ELEMENTS(points);k++){
        unsigned j=((points[k].off-first)&4095u)/4;
        unsigned length=k==12?3:k>=7?2:4; /* notification blocks terminate at BL */
        if(j+length>n)continue;
        unsigned w=0;
        for(;w<length;w++){
            uint32_t raw;
            if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(tb,j+w),&raw,4)!=4||
               GUINT32_FROM_LE(raw)!=points[k].words[w])break;
        }
        if(w!=length)continue;
        uint64_t base=first+j*4-points[k].off;
        g_mutex_lock(&gate);
        if(k==0&&!app)app=base;
#ifdef R5_LIVE
        if(!app && k>=7&&k!=12)app=base;
#endif
        int match=app==base||k==12;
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
#ifdef R5_LIVE
    if(!observe_init())return -1;
#ifdef R5_CARD
    const char *extra=getenv("R5_CARD_FD");
    if(!extra||atoi(extra)<3)return -1;
    media_info=mmap(NULL,4096,PROT_READ,MAP_SHARED,atoi(extra),0);
    if(media_info==MAP_FAILED)return -1;
#endif
#endif
    if(!info->system_emulation||!file||!(logfile=fopen(file,"wx")))return -1;
    setvbuf(logfile,NULL,_IOLBF,0);
    qemu_plugin_register_vcpu_init_cb(id,init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
