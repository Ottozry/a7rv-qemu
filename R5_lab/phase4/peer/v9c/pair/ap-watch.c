/* SPDX-License-Identifier: GPL-2.0-or-later
 * Read-only QEMU plugin. Signatures from libosal_uipc.so 4.00.
 * No call interception. No control outputs, reply buffers or state edits.
 */
#include <qemu-plugin.h>
#include <glib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <inttypes.h>
#include "av-watch.h"
QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
static struct View {
    struct qemu_plugin_register *x[14];
    bool seen[14];
    GByteArray *buf;
} core[4];
static FILE *out;
static GMutex mutex;
static unsigned count;
static const struct Probe {
    unsigned offset,length;
    const char *label;
    uint32_t words[4];
} probes[]={
    {0x5e60,4,"send",{0xa9ab7bfd,0x910003fd,0xa90363f7,0x72003817}},
    {0x6468,4,"wait",{0xa9a77bfd,0x72003805,0x910003fd,0xa90153f3}},
    {0x6970,2,"free",{0x72003804,0x54000121}},
    /* appFw.so, model_future and its posting site, 4.00 only. */
    {0x24f440c,2,"gate",{0xaa1303e0,0x97cc2088}},
    {0x2e7d560,3,"notify",{0xf902627a,0xaa1903e0,0x97a17bf2}},
    {0x2e7d56c,3,"future",{0xf9400a80,0xaa1703e1,0x97a175ef}},
    {0x2e7ca98,4,"signal",{0xa9be7bfd,0x910003fd,0xa90153f3,0x9002d373}},
    {0x26c7088,2,"posted",{0xaa1303e0,0x941ed8f6}},
    {0x1800da4,3,"input",{0xa9bb7bfd,0x52807c00,0x52800023}},
    /* Read-only 4.00 consumer sites also used by device/dial-observer.c.
     * No shared memory or other outputs to the virtual machine. */
    {0x355532c,2,"201b",{0xd2800180,0x97e33ce5}},
    {0x35552d4,2,"200e",{0xd2800580,0x97e33cfb}},
    {0x3556a0c,2,"2036",{0xd2800100,0x97e3372d}},
    {0x3557d74,2,"201d",{0xd2800200,0x97e33253}},
    {0x3555664,2,"2044",{0xd2801c00,0x97e33c17}},
    {0x35556b4,2,"204a",{0xd2800200,0x97e33c03}},
    {0x1ba8df0,4,"assign",{0xa9b97bfd,0x910003fd,0xa90363f7,0x910183b7}},
    {0x1b706a0,4,"av_m",{0xa9ba7bfd,0x910003fd,0xa90363f7,0x910143b7}},
    {0x1b708b0,4,"tv_m",{0xa9ba7bfd,0x910003fd,0xa90363f7,0x910143b7}},
    {0x1b70ac0,4,"av",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
    {0x1b70c30,4,"tv",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
    {0x1b70314,4,"tv_step",{0xa9ba7bfd,0x910003fd,0xa90153f3,0x910163b3}},
#include "../display/ui-sites.inc"
#include "../display/ui-more.inc"
    {0x1b70214,4,"tv_coarse",{0xa9bb7bfd,0x910003fd,0xf9001bf7,0x910103b7}},
    {0x2775248,4,"tv_control",{0xa9b97bfd,0x910003fd,0xf90013f5,0xaa0003f5}},
#include "../manual/ap-sites.inc"
#include "../manual/ap-lock-sites.inc"
#include "../manual/ap-sequence-sites.inc"
#include "../manual/ap-power-sites.inc"
#include "../manual/ap-queue-sites.inc"
#include "../manual/ap-notice-sites.inc"
#include "../manual/ap-deliver-sites.inc"
#include "../manual/ap-timer-sites.inc"
};
static unsigned hits[G_N_ELEMENTS(probes)],matched[G_N_ELEMENTS(probes)];
static void init(unsigned cpu,void *opaque)
{
    static const char *regs[]={"x0","x1","x2","x30","x8","x29","sp","x19","x20","x21","x23","x25","x26","x3"};
    GArray *r=qemu_plugin_get_registers();
    if(cpu>=4 || !r)return;
    for(unsigned i=0;i<r->len;i++){
        qemu_plugin_reg_descriptor d=g_array_index(r,qemu_plugin_reg_descriptor,i);
        for(unsigned j=0;j<G_N_ELEMENTS(regs);j++)
            if(!g_ascii_strcasecmp(d.name,regs[j]) || (j==3 && !g_ascii_strcasecmp(d.name,"lr")) ||
               (j==5 && !g_ascii_strcasecmp(d.name,"fp"))){
                core[cpu].x[j]=d.handle;
                core[cpu].seen[j]=true;
            }
    }
    g_array_free(r,TRUE);
    core[cpu].buf=g_byte_array_new();
    fprintf(out,"# cpu %u %d%d%d%d%d%d%d\n",cpu,core[cpu].seen[0],core[cpu].seen[1],
            core[cpu].seen[2],core[cpu].seen[3],core[cpu].seen[4],core[cpu].seen[5],core[cpu].seen[6]);
}
static uint64_t value(struct View *v,unsigned r)
{
    uint64_t x=0;
    /* QEMU 11.1.2 encodes X0 as handle 0. Existence is independent
     * of the numeric handle, cf. plugins/api.c create_register_handles. */
    if(v->seen[r] && v->buf){
        g_byte_array_set_size(v->buf,0);
        if(qemu_plugin_read_register(v->x[r],v->buf) && v->buf->len==8)
            memcpy(&x,v->buf->data,8);
    }
    return x;
}
#include "../display/ui-watch.h"
#include "../display/ui-extra.h"
static void stack9(unsigned cpu,const char *label,uint64_t address);
static void event(unsigned cpu,void *tag)
{
    if(cpu>=4)return;
    struct View *v=&core[cpu];
    unsigned k=GPOINTER_TO_UINT(tag);
    if(probes[k].label[0]=='@'){ui_event9(cpu,v,k);return;}
    if(probes[k].label[0]=='$'){menu_event9(cpu,v,k);return;}
    uint32_t q=value(v,0);
    unsigned seen=__atomic_fetch_add(&hits[k],1,__ATOMIC_RELAXED);
    if(seen<5)fprintf(out,"# probe %u cpu=%u arg=%x\n",k,cpu,q);
    if(k>=9 && k<=14){
        uint64_t a=value(v,7);
        unsigned n=k==10?16:12;
        if(a<0x10000 || a>=0x8000000000ULL-16)return;
        g_byte_array_set_size(v->buf,0);
        if(!qemu_plugin_read_memory_vaddr(a,v->buf,n) || v->buf->len!=n)return;
        uint32_t h[4]={0};
        memcpy(h,v->buf->data,n);
        if((h[0]&255)==6 && (h[0]>>16)==g_ascii_strtoull(probes[k].label,NULL,16))
            fprintf(out,"%"PRId64" %u consume %s %08x %08x %08x %08x\n",
                    g_get_monotonic_time(),cpu,probes[k].label,h[0],h[1],h[2],h[3]);
        return;
    }
    if(k==8){
        /* 4.00 App::input_infra_callback reads two register pairs
         * from X1 (+1800e88,+1800e94). Keep only event records. */
        uint64_t a=value(v,1);
        if(a<0x10000 || a>=0x8000000000ULL-32 || (a&3))return;
        uint32_t h[8];
        g_byte_array_set_size(v->buf,0);
        if(!qemu_plugin_read_memory_vaddr(a,v->buf,32) || v->buf->len!=32)return;
        memcpy(h,v->buf->data,32);
        if(seen<640 || !(seen&255) || h[0]!=0)
            if(seen<12000 || !(seen&255))
                fprintf(out,"%"PRId64" %u input %x %x %x %x %x %x %x %x %u\n",
                    g_get_monotonic_time(),cpu,h[0],h[1],h[2],h[3],h[4],h[5],h[6],h[7],seen);
        return;
    }
    if(k==15 && seen<512 && v->seen[13]){
        fprintf(out,"%"PRId64" %u dial_args %x %x %x\n",g_get_monotonic_time(),
                cpu,(unsigned)value(v,1),(unsigned)value(v,2),(unsigned)value(v,13));
    }
#include "../manual/ap-fields.inc"
    if(k>=3){
        if(seen<4096){
            uint64_t r[13];
            for(unsigned i=0;i<13;i++)r[i]=value(v,i);
            fprintf(out,"%"PRId64" %u %s %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64
                    " %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64"\n",
                    g_get_monotonic_time(),cpu,probes[k].label,r[0],r[1],r[3],r[6],
                    r[7],r[8],r[9],r[10],r[11],r[12]);
        }
        return;
    }
    /* Only remote destinations, AP return queues, and returned handles.
     * No logging of arbitrary pointers outside the virtual IPC buffers. */
    bool media=q==0x00930101 || (q&0xfffff000)==0x803c6000 ||
               q==0x8102021f || q==0x80020002 || q==0x811b02aa ||
               q==0x807a0020 || q==0x810261d1;
    if(k==0 && (q>>28)!=9 && !media)return;
    if(k && !media && (q>>28)!=8)return;
    uint64_t arg=value(v,1),lr=value(v,3);
    uint32_t arg2=value(v,2),data[5]={0};
    bool good=false;
    if(k!=1 && arg>=0x10000 && arg<0x8000000000ULL-8 && !(arg&3)){
        /* The original osal_get_msg_src at +7e28 reads [msg-12]. */
        g_byte_array_set_size(v->buf,0);
        if(qemu_plugin_read_memory_vaddr(arg-12,v->buf,20) && v->buf->len==20){
            memcpy(data,v->buf->data,20);good=true;
        }
        if(k==2 && good && !media && (data[0]>>28)!=9 && (q&0xffff0000)!=0x811d0000)return;
    }
    if(!k){
        static unsigned stacks[6];
        unsigned group=(q==0x92a208fc)?0:(q==0x9088076b)?1:
            (q==0x92840747 && data[3]==0x0154200d)?2:
            (q==0x92840747 && data[3]==0x0155200d)?3:
            (q==0x8102021f)?4:(q==0x80020002)?5:6;
        if(group<6 && __atomic_fetch_add(&stacks[group],1,__ATOMIC_RELAXED)<6)
            stack9(cpu,"caller",((uint64_t)q<<32)|data[3]);
    }
    g_mutex_lock(&mutex);
    if(++count<=320000 || q==0x912503d0 || data[0]==0x912503d0 || media)
        fprintf(out,"%"PRId64" %u %s %08x %"PRIx64" %08x %08x %08x %08x %"PRIx64" %u\n",
                g_get_monotonic_time(),cpu,probes[k].label,q,arg,arg2,data[0],data[3],data[4],lr,good);
    g_mutex_unlock(&mutex);
}
static void wait_site(unsigned cpu,void *tag)
{
    if(cpu>=4)return;
    struct View *v=&core[cpu];
    uint64_t nr=value(v,4);
    if(nr!=98 && nr!=29)return;
    uint64_t address=value(v,0);
    if(nr==98 && ((value(v,1)&0x7f)!=0 || address<0x400000 || address>=0x10000000))return;
    if(nr==29){
        uint32_t cmd=(uint32_t)value(v,1);
        if((cmd!=0x80000007 && cmd!=0x80000001) || address!=3)return;
        address=value(v,2);
        if(address<0x7c00000000ULL || address>=0x8000000000ULL)return;
        uint32_t q;
        g_byte_array_set_size(v->buf,0);
        if(!qemu_plugin_read_memory_vaddr(address,v->buf,4) || v->buf->len!=4)return;
        memcpy(&q,v->buf->data,4);
        if(cmd==0x80000001){
            static unsigned sem;
            if(__atomic_fetch_add(&sem,1,__ATOMIC_RELAXED)<2500)stack9(cpu,"semwait",q);
            return;
        }
        if(q==0x807a0020 || q==0x811b02aa)return;
        address=q;
    }
    static unsigned waits;
    if(__atomic_fetch_add(&waits,1,__ATOMIC_RELAXED)>=16000)return;
    stack9(cpu,nr==29?"recv":"futex",address);
}
static void stack9(unsigned cpu,const char *label,uint64_t address)
{
    struct View *v=&core[cpu];
    uint64_t fp=value(v,5),sp=value(v,6),lr=value(v,3);
    char text[500];
    int len=snprintf(text,sizeof text,"%"PRId64" %u %s %"PRIx64" %"PRIx64" %"PRIx64,
                     g_get_monotonic_time(),cpu,label,address,sp,lr);
    for(unsigned i=0;i<14 && fp>=sp && fp-sp<0x20000 && !(fp&15) &&
        fp<0x8000000000ULL-16;i++){
        uint64_t pair[2];
        g_byte_array_set_size(v->buf,0);
        if(!qemu_plugin_read_memory_vaddr(fp,v->buf,16) || v->buf->len!=16)break;
        memcpy(pair,v->buf->data,16);
        len+=snprintf(text+len,sizeof(text)-len," %"PRIx64,pair[1]);
        if(pair[0]<=fp)break;
        fp=pair[0];
    }
    fprintf(out,"%s\n",text);
}
#include "upm-watch.h"
static void translate(struct qemu_plugin_tb *b,void *opaque)
{
    uint64_t a=qemu_plugin_tb_vaddr(b);
    if(a>=UINT64_C(0xffffff8000000000))upm_translate_c(b,a);
    if(a>=AVBASE9){av_translate(b);return;}
    if(a<0x7c00000000ULL || a>=0x8000000000ULL)return;
    unsigned n=qemu_plugin_tb_n_insns(b);
    if(n){
        struct qemu_plugin_insn *last=qemu_plugin_tb_get_insn(b,n-1);
        uint32_t w;
        if(qemu_plugin_insn_data(last,&w,4)==4 && GUINT32_FROM_LE(w)==0xd4000001)
            qemu_plugin_register_vcpu_insn_exec_cb(last,wait_site,QEMU_PLUGIN_CB_R_REGS,NULL);
    }
    for(unsigned k=0;k<G_N_ELEMENTS(probes);k++){
        const struct Probe *s=&probes[k];
        unsigned j=((s->offset-a)&4095u)/4;
        if(j+s->length>n)continue;
        unsigned i;
        for(i=0;i<s->length;i++){
            uint32_t word;
            if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(b,j+i),&word,4)!=4 ||
               GUINT32_FROM_LE(word)!=s->words[i])break;
        }
        if(i==s->length){
            if(__atomic_fetch_add(&matched[k],1,__ATOMIC_RELAXED)<4)
                fprintf(out,"# match %s addr=%"PRIx64"\n",s->label,a+j*4);
            qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(b,j),
                     event,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
        }
    }
}
static void finish(void *p)
{
    fprintf(out,"# calls %u %u %u\n",hits[0],hits[1],hits[2]);
    fclose(out);
    fclose(avout);
    for(unsigned i=0;i<4;i++)if(core[i].buf)g_byte_array_unref(core[i].buf);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,int argc,char **argv)
{
    if(argc || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
       !(out=fopen("osal.tsv","wx")) || !(avout=fopen("liro.tsv","wx")))return -1;
    setvbuf(out,NULL,_IOLBF,0);
    qemu_plugin_register_vcpu_init_cb(id,init,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,translate,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
