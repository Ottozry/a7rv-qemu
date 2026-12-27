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
    if(cpu==4){
        static unsigned count;
        if(++count<256 || (to!=0x18 && to!=0x1c))
            fprintf(out,"%u 4 0 aux_exc %"PRIx64" %"PRIx64" %u %"PRId64"\n",
                    stamp(),from,to,count,g_get_monotonic_time());
        return;
    }
    if(cpu>=core_count)return;
    if(to==0x128190 || to==0x12818c){
        fprintf(out,"%u %u %x fault_path",stamp(),cpu,task[cpu]);
        for(unsigned i=0;i<16;i++)fprintf(out," %x",last[cpu][(pos[cpu]+i)%16]);
        fprintf(out,"\n");
    }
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
    if(cpu==4){
        static uint32_t n[0x18000/4],other;
        unsigned seq=pc<0x18000?++n[pc/4]:++other;
        if(seq<=2 || !(seq&(seq-1)))
            fprintf(out,"%u 4 0 aux_pc %x %u %"PRId64"\n",stamp(),pc,seq,g_get_monotonic_time());
        return;
    }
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
    if(cpu==4){
        static uint32_t n[5][2];
        bool wr=qemu_plugin_mem_is_store(mi);
        uint32_t pc=GPOINTER_TO_UINT(opaque);
        unsigned k=va<0x18000?0:(va>>20)==0xf81?1:va>=0xf8200000 && va<0xf8400000?2:
                   (va>>20)==0xf13?3:4;
        unsigned seq=++n[k][wr];
        if(seq<=(k==0?128:8192) || !(seq&(seq-1)) || va==0xf13a1f00 || va==0xf13b200c){
            qemu_plugin_mem_value v=qemu_plugin_mem_get_value(mi);
            unsigned z=qemu_plugin_mem_size_shift(mi);
            uint32_t data=z==0?v.data.u8:z==1?v.data.u16:z==2?v.data.u32:(uint32_t)v.data.u64;
            fprintf(out,"%u 4 0 aux_%c %x %"PRIx64" %x %"PRId64" %u %u %u\n",
                    stamp(),wr?'W':'R',pc,va,data,g_get_monotonic_time(),k,seq,z);
        }
        return;
    }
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
    /* Watch the other CP SRAM aperture including aliases. A host DMA
     * does not take this path. Record a bounded sample per direction. */
    if((pa>=0xfe000000 && pa<0xfe500000) || (pa>=0xfe9e9000 && pa<0xfeb4a200)){
        static unsigned samples[2][16];
        bool wr=qemu_plugin_mem_is_store(mi);
        unsigned seq=++samples[wr][(pa-0xfe000000)>>20];
        if(seq<=1024 || !(seq&(seq-1)))
            fprintf(out,"%u %u %x dst_%c %x %"PRIx64" %x %"PRId64" %u %u %"PRIx64"\n",
                    stamp(),cpu,task[cpu],wr?'W':'R',pc,pa,v,g_get_monotonic_time(),size,seq,va);
        return;
    }
    if(pa!=va && pa>=0xfe800000 && pa<0xfed00000){
        static unsigned aliases;
        if(++aliases<=4096 || !(aliases&(aliases-1)))
            fprintf(out,"%u %u %x pig_%c %x %"PRIx64" %x %"PRId64" %u %u %"PRIx64"\n",
                    stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',
                    pc,pa,v,g_get_monotonic_time(),size,aliases,va);
    }
    if(pa<0x10000000 && (pa<0x03f80000||pa>=0x04000000))return;
    if(pa>=0x03f80000 && pa<0x04000000 && (pa&0x1ffff)>0x4000)return;
    /* CP DDR extends up to 0x7fffffff. Keep a small witness slice in
     * the first newly reached DMM buffer. Bulk data would evict MMIO. */
    if(pa>=0x10000000 && pa<0x80000000){
        static unsigned witness;
        if(pa>=0x242d8000 && pa<0x242d8020 && witness++<24)
            fprintf(out,"%u %u %x ddr_%c %x %"PRIx64" %x\n",stamp(),cpu,task[cpu],
                    qemu_plugin_mem_is_store(mi)?'W':'R',pc,pa,v);
        return;
    }
    if(pc==0xaa2838 && qemu_plugin_mem_is_store(mi)){
        fprintf(out,"%u %u %x lut_W %x %"PRIx64" %x\n",stamp(),cpu,task[cpu],pc,pa,v);
        return;
    }
    /* Keep SRAM/program bookends and descriptors separate from MMIO.
     * Direct firmware copies can otherwise exhaust the register table. */
    if((pa>=0xf8000020 && pa<0xf8012460) ||
       (pa>=0xf8012470 && pa<0xf8017fd0) ||
       (pa>=0xf8100100 && pa<0xf811ffe0))return;
    /* Use the high bits of a multiplicative hash so neighboring DDR
     * and register windows don't create long linear runs. */
    unsigned idx=((uint32_t)(pa>>2)*2654435761u)>>18;
    for(int j=0;regs[idx].address && regs[idx].address!=pa;j++){
        if(j>128)return;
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
    /* The stock 4.00 inner delay loop is a six-op ARM block incrementing
     * [sp,#4] until 100. Omit only its host callbacks, never guest ops.
     * Keep the outer load/comparison at 5beb70 and exception tracing.
     * This is the only skipped TB, so its count cannot be compared with
     * the older observer. Exits and hardware accesses are still tracked. */
    if(pc==0x5beb58 && qemu_plugin_tb_n_insns(b)==6)return;
    if(level)qemu_plugin_register_vcpu_tb_exec_cb(b,tb,QEMU_PLUGIN_CB_NO_REGS,GUINT_TO_POINTER((unsigned)pc));
    for(size_t i=0;i<qemu_plugin_tb_n_insns(b);i++){
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(b,i);
        uint64_t addr=qemu_plugin_insn_vaddr(insn);
        if(addr>=0x5beb48 && addr<0x5beb70)continue;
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
