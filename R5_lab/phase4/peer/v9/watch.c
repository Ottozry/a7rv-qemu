/* SPDX-License-Identifier: GPL-2.0-or-later
 * Read-only TCG probe for the stock 4.00 CP. Single TCG thread only.
 * Records retired memory accesses. Does not set the PC, inject task calls,
 * write memory, change task state, or act as a message peer. */
#include <qemu-plugin.h>
#include <glib.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
QEMU_PLUGIN_EXPORT int qemu_plugin_version=QEMU_PLUGIN_VERSION;
static FILE *out,*flow;
static gint64 origin;
static uint32_t task[4],last[4][16],pos[4],entries[4];
static unsigned core_count,level;
static unsigned hit[0xc00000/2];
static unsigned events,flows;
struct reg {uint64_t address;uint32_t read,write;};
static struct reg regs[16384];
static unsigned stamp(void){return (g_get_monotonic_time()-origin)/1000;}
/* Discontinuities include the original PC even if a faulting load/store
 * never retired. Record the first failures separately from guest logging. */
static void transition(unsigned cpu,enum qemu_plugin_discon_type kind,
                       uint64_t from,uint64_t to,void *opaque){
    (void)opaque;
    static unsigned irqs[4],faults;
    if(cpu>=core_count)return;
    unsigned n;
    if(kind==QEMU_PLUGIN_DISCON_INTERRUPT){
        n=++irqs[cpu];
        if(n>16 && (n&(n-1)))return;
    }else if((n=++faults)>128 && to!=0x128190 && to!=0x12818c)return;
    if(n>512 && kind!=QEMU_PLUGIN_DISCON_INTERRUPT)return;
    fprintf(out,"%u %u %x %s %"PRIx64" %"PRIx64" %u\n",stamp(),cpu,task[cpu],
            kind==QEMU_PLUGIN_DISCON_INTERRUPT?"irq":"exception",from,to,n);
}
static void tb(unsigned cpu,void *opaque){
    uint32_t pc=GPOINTER_TO_UINT(opaque);
    if(cpu>=core_count)return;
    last[cpu][pos[cpu]++%16]=pc;
    if(pc>=0xc00000)return;
    unsigned n=++hit[pc>>1];
    if(flow && n==1 && flows<220000){
        fprintf(flow,"%u %u %x %x\n",stamp(),cpu,task[cpu],pc);
        flows++;
    }
}
static void event(unsigned cpu,qemu_plugin_meminfo_t mi,uint64_t va,void *opaque){
    if(cpu>=core_count)return;
    uint32_t pc=GPOINTER_TO_UINT(opaque);
    const char *what=NULL;
    if(pc==0x5cc220)what="pick";
    else if(pc==0x5cc244)what="resume";
    else if(pc==0x5cc2d4)what="start";
    else if(pc==0x5cc1bc)what="save";
    else if(pc==0x60b7a4)what="init_arg";
    else if(pc==0x60b7ac)what="init_ret";
    else if(pc==0x60b1fc)what="group";
    else if(pc==0x534f08||pc==0x534f80)what="bk4";
    else if(pc==0x574ef4)what="dmm_source";
    else if(pc==0xbdefe2)what="dmm_index";
    else if(pc==0xbdd6dc)what="dmm_lookup";
    if(!what&&va<0x10000000 && (va<0x03f80000||va>=0x04000000))return;
    qemu_plugin_mem_value val=qemu_plugin_mem_get_value(mi);
    unsigned size=qemu_plugin_mem_size_shift(mi);
    uint32_t v=size==0?val.data.u8:size==1?val.data.u16:size==2?val.data.u32:(uint32_t)val.data.u64;
    if(what){
        if(pc==0x5cc220)task[cpu]=v;
        if(pc==0x5cc2d4)entries[cpu]++;
        if(events++<120000)
            fprintf(out,"%u %u %x %s %x %"PRIx64" %x\n",stamp(),cpu,task[cpu],what,pc,va,v);
        if(!task[cpu]&&pc==0x5cc220&&events<2048){
            fprintf(out,"%u %u 0 path",stamp(),cpu);
            for(unsigned i=0;i<16;i++)fprintf(out," %x",last[cpu][(pos[cpu]+i)%16]);
            fputc('\n',out);
        }
        return;
    }
    struct qemu_plugin_hwaddr *ha=qemu_plugin_get_hwaddr(mi,va);
    uint64_t pa=ha?qemu_plugin_hwaddr_phys_addr(ha):va;
    if(pa<0x10000000 && (pa<0x03f80000||pa>=0x04000000))return;
    if(pa>=0x03f80000 && pa<0x04000000 && (pa&0x1ffff)>0x4000)return;
    unsigned idx=((pa>>2)^(pa>>10)^(pa>>17))&16383;
    for(int j=0;regs[idx].address && regs[idx].address!=pa;j++){
        if(j>32)return;
        idx=(idx+1)&16383;
    }
    regs[idx].address=pa;
    unsigned store=qemu_plugin_mem_is_store(mi);
    unsigned n=store?++regs[idx].write:++regs[idx].read;
    if(n<=4||!(n&(n-1))){
        fprintf(out,"%u %u %x %c %x %"PRIx64" %x %u %u\n",stamp(),cpu,task[cpu],store?'W':'R',pc,pa,v,n,1u<<size);
    }
}
static void trans(struct qemu_plugin_tb *b,void *opaque){
    (void)opaque;
    uint64_t pc=qemu_plugin_tb_vaddr(b);
    if(pc>UINT32_MAX)return;
    if(level)qemu_plugin_register_vcpu_tb_exec_cb(b,tb,QEMU_PLUGIN_CB_NO_REGS,GUINT_TO_POINTER((unsigned)pc));
    for(size_t i=0;i<qemu_plugin_tb_n_insns(b);i++){
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(b,i);
        uint64_t addr=qemu_plugin_insn_vaddr(insn);
        if(level>=2 || addr==0x5cc220 || addr==0x5cc244 || addr==0x5cc2d4 || addr==0x5cc1bc ||
           addr==0x60b7a4 || addr==0x60b7ac || addr==0x60b1fc || addr==0x534f08 || addr==0x534f80 ||
           addr==0x574ef4 || addr==0xbdefe2 || addr==0xbdd6dc)
            qemu_plugin_register_vcpu_mem_cb(insn,event,QEMU_PLUGIN_CB_NO_REGS,QEMU_PLUGIN_MEM_RW,GUINT_TO_POINTER((unsigned)addr));
    }
}
static void finish(void *opaque){
    (void)opaque;
    if(flow)fclose(flow);
    for(unsigned i=0;i<core_count;i++)
        fprintf(out,"%u %u %x core %u %u\n",stamp(),i,task[i],entries[i],pos[i]);
    for(unsigned i=0;i<16384;i++)if(regs[i].address)
        fprintf(out,"%u 0 0 total %"PRIx64" %u %u\n",stamp(),regs[i].address,regs[i].read,regs[i].write);
    if(level){
        for(unsigned i=0;i<G_N_ELEMENTS(hit);i++)
            if(hit[i]>=50)fprintf(out,"%u 0 0 block %x %u\n",stamp(),2*i,hit[i]);
    }
    fclose(out);
}
QEMU_PLUGIN_EXPORT int qemu_plugin_install(qemu_plugin_id_t id,const qemu_info_t *info,int argc,char **argv){
    if(argc!=1 || !info->system_emulation || strcmp(info->target_name,"aarch64") ||
       !(out=fopen("cp.tsv","wx")))return -1;
    core_count=4;level=atoi(argv[0]);
    if(level&&!(flow=fopen("blocks.tsv","wx")))return -1;
    setvbuf(out,NULL,_IOLBF,0);
    origin=g_get_monotonic_time();
    qemu_plugin_register_vcpu_discon_cb(id,QEMU_PLUGIN_DISCON_ALL,transition,NULL);
    qemu_plugin_register_vcpu_tb_trans_cb(id,trans,NULL);
    qemu_plugin_register_atexit_cb(id,finish,NULL);
    return 0;
}
