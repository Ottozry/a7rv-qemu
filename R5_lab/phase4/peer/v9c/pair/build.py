"""Compile the private two-board variant. All source adaptation is on the
QEMU side. No guest patch, firmware execution helper or service dispatcher.
"""
from pathlib import Path
import argparse,hashlib,os,sys,subprocess as sp,tempfile,re,shlex
D=Path(__file__).resolve().parent
B=D.parent
P=B.parent
sys.path[:0]=[str(B),str(P),str(P/'v9')]
import board as cp
from pcie import build as pci
def change(s,old,new):
    if s.count(old)!=1:raise ValueError('source drift '+old[:70])
    return s.replace(old,new)
def cp_include(out):
    cp.include(out)
    t=out.parent
    src=(P/'v9/link.inc').read_text()
    src=change(src,'#include "pins9.h"','#include "pins9.h"\n#include "'+str(D/'wire9.inc')+
               '"\n#include "'+str(D/'cp-pad.inc')+'"')
    src=change(src,'\n    if(l->missing++<12)',r'''
    if(side==SONY_EDMA_PCI){
        uint64_t bus=addr, end=0;
        if(addr>=0x800000000ull && addr<0x900000000ull)bus-=0x400000000ull;
        /* Joined AP DT: [4:0,5:0), [5:40000000,5:c0000000).
         * Only the AXI mirror in gfx/mirror.inc moves by 4 GiB.
         * Refuse the hole, straddles, MMIO, and out-of-bank transfers. */
        if(bus>=0x400000000ull && bus<0x440000000ull)end=0x440000000ull;
        else if(bus>=0x440000000ull && bus<0x4c0000000ull){
            bus+=0x100000000ull;end=0x5c0000000ull;
        }else if(bus>=0x4c0000000ull && bus<0x500000000ull)end=0x500000000ull;
        else if(bus>=0x540000000ull && bus<0x5c0000000ull)end=0x5c0000000ull;
        if(end && len && len<=end-bus){
            uint64_t file=bus-0x40000000ull;
            if(write)memcpy(wire9.peer+file,buf,len);
            else memcpy(buf,wire9.peer+file,len);
            trace9(write,addr,buf,len);
            return 0;
        }
    }
    if(l->missing++<12)''')
    a=src.index('        if((a>>12)==17 && !b->driven)')
    b=src.index('        *v=(b->input',a)
    src=src[:a]+'''        unsigned bank=a>>12;
        if(bank==17 || bank==16){
            unsigned ch=17-bank;
            b->driven=(wire9.known&(1u<<ch))?4:0;
            b->input=(wire9.levels&(1u<<ch))?4:0;
        }
        uint32_t pins=cp_inputs9(bank);
        b->driven|=pins;
        b->input=(b->input&~pins)|cp_level9(bank,pins);
'''+src[b:]
    src=change(src,'    return MEMTX_OK;\n}\nBUS9(dma_ops9', '''    if((a>>12)>=16){
        update9(&wire9);
        if((a>>12)==18)send9(&wire9);
    }
    return MEMTX_OK;
}
BUS9(dma_ops9''')
    a=src.index('    /* The two BK4')
    b=src.index('    l->local=',a)
    src=src[:a]+'''    wire9.odir=&l->bank[18].dir;
    wire9.out=&l->bank[18].output;
    wire9.mux=&l->bank[18].mux;
    for(unsigned i=0;i<2;i++){
        wire9.dir[i]=&l->bank[17-i].dir;wire9.inen[i]=&l->bank[17-i].enable;
    }
    init_wire9(dist);
    cp_plug9();
'''+src[b:]
    (t/'pair-cp.inc').write_text(src)
    # Keep AP and v0.8 graphics sandboxes unchanged. In this build
    # the CP can read the payload (not the directory) of CPIR.
    rr=(P/'gfx/raster.h').read_text()
    rr=change(rr,'#include "pixels.h"','#include "'+str(P/'gfx/pixels.h')+'"')
    rr=change(rr,'if(write)return 0;', 'if(write)return 0;\n    if(addr>=0x917c460u && addr+n<=0x9321980u)return 1;')
    (t/'cp-raster.h').write_text(rr)
    chip=change((B/'chip.inc').read_text(),'#include "../v9/link.inc"','#include "pair-cp.inc"')
    (t/'chip.inc').write_text(change(chip,'#include "gpe.inc"','#include "cp-raster.h"\n#include "gpe.inc"'))
def build_cp():
    # The null machine temporary .c file uses the includes beside it first.
    cp.cpboard.HERE=B
    cp.cpboard.DEST=P/'out/qemu-r5-cp9dual'
    cp.cpboard.include=cp_include
    # The single-threaded four-CPU CP shares translated blocks. QEMU 11.1.2
    # folds the callback argument to the translating CPU when !CF_PARALLEL.
    # Keep the execution-time index load, in this private binary only.
    # The CP scheduler remains unmodified. Compare against MPIDR / TCB picks.
    src=(P/'v9/cpboard.py').read_text()
    src=change(src,"'-iquote',str(HERE),'-iquote',str(t)",
                   "'-iquote',str(HERE),'-iquote',str(t),'-iquote',str(HERE.parents[1]/'menu')")
    src=change(src,'        if link.count(obj)!=1:',"""        po='libsystem.a.p/accel_tcg_plugin-gen.c.o'
        if link.count(po)!=1:raise RuntimeError(po)
        pg=command(po)
        pre='../accel/tcg/plugin-gen.c'
        g=(BUILD/pre).read_text()
        fold='if (!tcg_cflags_has(current_cpu, CF_PARALLEL)) {'
        if g.count(fold)!=1:raise RuntimeError('plugin CPU load changed')
        (t/'plugin-gen.c').write_text(g.replace(fold,'if (false) {'))
        pg[pg.index(pre)]=str(t/'plugin-gen.c')
        pg+=['-iquote',str((BUILD/pre).resolve().parent)]
        for key,file in [('-o','pg.o'),('-MQ','pg.o'),('-MF','pg.d')]:
            pg[pg.index(key)+1]=str(t/file)
        sp.run(pg,cwd=BUILD,check=True)
        link[link.index(po)]=str(t/'pg.o')
        if link.count(obj)!=1:""")
    ns=vars(cp.cpboard).copy()
    exec(compile(src[src.index('def build():'):src.index("if __name__==")],
                 'pair-cp-builder','exec'),ns)
    ns['build']()
def build_watch():
    src=(B/'watch.c').read_text()
    src=change(src,'    const char *what=NULL;',
               (B/'irq/cp-meter-live.inc').read_text()+'\n    const char *what=NULL;')
    src=change(src,'    origin=g_get_monotonic_time();',r'''    origin=g_get_monotonic_time();
    fprintf(out,"0 0 0 origin %"PRId64"\n",origin);''')
    src=change(src,'    unsigned n=++hit[pc>>1];',r'''    unsigned n=++hit[pc>>1];
    /* Compare stock CAM branches across a frame boundary. Sample each
     * address once per VD in this small interval. No state changes. */
    static uint8_t epoch,visited[0x600000];
    if(pc==0x74b6f0 && !epoch)epoch=1;
    if(pc==0x4b7df0 && epoch && epoch<=20)epoch++;
    if(epoch && epoch<=20 && (task[cpu]==0x19d9784 || task[cpu]==0x19d9bfc ||
       task[cpu]==0x19d9a9c || task[cpu]==0x19d9af4 || task[cpu]==0x19d9b4c) &&
       (pc>=0x490000 && pc<0x4d0000 || pc>=0x250000 && pc<0x270000 ||
        pc>=0x740000 && pc<0x760000 || pc>=0x410000 && pc<0x420000 ||
        pc>=0x330000 && pc<0x340000 || pc>=0x880000 && pc<0x890000 ||
        pc>=0xaeeb00 && pc<0xaef200) && visited[pc>>1]!=epoch){
        visited[pc>>1]=epoch;
        fprintf(out,"%u %u %x field_path %x %u\n",stamp(),cpu,task[cpu],pc,epoch);
    }
    if(pc==0x381b0c || pc==0x381ccc || pc==0x3820a4 || pc==0x3822d0 ||
       pc==0x382346 || pc==0x381606 || pc==0x381682 || pc==0x95dfb4 ||
       pc==0xb0e026 || pc==0x851b28 || pc==0x84c30e || pc==0x893636 ||
       pc==0x892f4a || pc==0x893f12 || pc==0x89392c || pc==0x1673a8 ||
       pc==0x166534 || pc==0x167e80 || pc==0x546520 || pc==0x95e922 ||
       pc==0x382dfc || pc==0x95ecce || pc==0x75132c || pc==0x75325e || pc==0x75334c || pc==0x4b7df0 ||
       pc==0x4b87dc || pc==0x4bbdd0 || pc==0x4bd756 || pc==0xaeeb2e){
        if(n<=50000)
            fprintf(out,"%u %u %x frame %x %u %"PRId64"\n",
                    stamp(),cpu,task[cpu],pc,n,g_get_monotonic_time());
    }
    if((pc==0x512248 || pc==0x5122f0 || pc==0x5122ae || pc==0x512356 ||
        pc==0x4829c4 || pc==0x482a18 || pc==0xb65b4a || pc==0xb6937e ||
        pc==0x4b2168 || pc==0x49f954 || pc==0xb65d52 || pc==0xb65de2 ||
        pc==0x4b860e || pc==0x49f8c2 || pc==0x49f98c || pc==0x49f99a ||
        pc==0xa97d6a || pc==0xa97d8e || pc==0xa97db0 ||
        pc==0x75132c || pc==0x75325e || pc==0x75334c || pc==0x75379c ||
        pc==0x25c600 || pc==0x7533d6 || pc==0x4bd756 || pc==0x4bbdd0 || pc==0xaeeafe || pc==0xaeeb2e ||
        pc==0xaeebb2 || pc==0x4bc848 || pc==0x572dbe || pc==0xbd79ce ||
        pc==0x4b7df0 || pc==0x4b87dc || pc==0x494f3c || pc==0x494f60 ||
        pc==0x4b85b8 || pc==0x4b8760 || pc==0x4967b4 || pc==0x496cbe ||
        pc==0x497c20 || pc==0xaf21b2 || pc==0x498d0c || pc==0x494eee ||
        pc==0x68eaf6 || pc==0x773b2e || pc==0x1c61f8 || pc==0x6ad770 ||
        pc==0x6ad95a || pc==0x1c64ba || pc==0x6ad7bc || pc==0x68eca4 || pc==0x68ecb0 || pc==0x1def04 || pc==0x64ff4e || pc==0xb35e06 ||
        pc==0x192450 || pc==0x193020 || pc==0x192f28 || pc==0x1c4818 ||
        pc==0x64ff86 || pc==0x64ff0a || pc==0x192540 || pc==0x1b8f50) &&
       (n<=8 || !(n&(n-1))))
        fprintf(out,"%u %u %x reference %x %u %"PRId64"\n",
                stamp(),cpu,task[cpu],pc,n,g_get_monotonic_time());
    if((pc==0xbad20c || pc==0xbad302 || pc==0xbad328 || pc==0xbad34e ||
        pc==0x65717c || pc==0x151668) && n<1024)
        fprintf(out,"%u %u %x link_pc %x %u %"PRId64"\n",
                stamp(),cpu,task[cpu],pc,n,g_get_monotonic_time());''')
    # The selected operations are ordinary guest loads. Observe both the
    # MEMMGR_CP command decoder and the application service queue, whether
    # or not either emits a response. A TB hit alone cannot prove receipt.
    src=change(src,'    if(!what&&va<0x10000000',r'''    /* Once per second retain a count and actual TCB-slot diversity,
     * plus timer acknowledgements, beyond the individual event cap.
     * The CPU column of a window is its last trigger, not an owner. */
    if(pc==0x5cc244 || (pc==0x5e52dc && va==0xf13a200c)){
        static uint64_t previous;
        static uint32_t irqs[4],resumes[4],unique,other;
        static bool picked[277];
        static uint64_t low[5];
        if(pc==0x5cc244){
            uint64_t off=va-(0x19d6604+28);
            if(off<G_N_ELEMENTS(picked)*88 && off%88==0){
                unsigned k=off/88;
                ++resumes[cpu];
                if(k==84 || k==110 || (k>=125 && k<=129) || (k>=153 && k<=157))
                    fprintf(out,"%u %u %x schedule %u %u %"PRId64"\n",
                            stamp(),cpu,task[cpu],k+1,resumes[cpu],g_get_monotonic_time());
                if(!picked[k]){picked[k]=1;++unique;low[k/64]|=1ull<<(k%64);}
            }else ++other;
        }else if(qemu_plugin_mem_size_shift(mi)==2 &&
                 (qemu_plugin_mem_get_value(mi).data.u32&1023)==30)++irqs[cpu];
        uint64_t us=g_get_monotonic_time();
        if(!previous)previous=us;
        if(us-previous>=1000000){
            fprintf(out,"%u %u %x window %"PRIu64" %"PRIu64" %u %u %u %u %u %u %u %u %u %u"
                    " %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64"\n",
                    stamp(),cpu,task[cpu],previous,us,irqs[0],irqs[1],irqs[2],irqs[3],
                    resumes[0],resumes[1],resumes[2],resumes[3],unique,other,
                    low[0],low[1],low[2],low[3],low[4]);
            previous=us;unique=other=0;
            memset(irqs,0,sizeof irqs);memset(resumes,0,sizeof resumes);
            memset(picked,0,sizeof picked);memset(low,0,sizeof low);
        }
    }
    /* Provenance of the readiness byte at +2 in the per-frame record.
     * 5f51ec/f4 read four words before the matching STM. Retain the
     * last observed writer of byte 2 only; do not read guest memory.
     * Addresses, not values, determine the source. */
    if(cpu<4){
        static uint32_t last_word[4][4],origin[0xc00000/4];
        static unsigned nd_load[4],nd_store[4];
        static unsigned seqno;
        if(pc==0x5f51ec || pc==0x5f51f4){
            if(nd_store[cpu])nd_load[cpu]=nd_store[cpu]=0;
            if(nd_load[cpu]<4)last_word[cpu][nd_load[cpu]++]=(uint32_t)va;
        }
        uint32_t from=0;
        if(pc==0x5f51f0 || pc==0x5f51f8){
            if(nd_load[cpu]==4 && nd_store[cpu]<4)from=last_word[cpu][nd_store[cpu]];
            nd_store[cpu]++;
        }
        if(va>=0x1500000 && va<0x2100000 && qemu_plugin_mem_is_store(mi)){
            unsigned z=qemu_plugin_mem_size_shift(mi);
            if((va&3)<=2 && ((va&3)+(1u<<z)>2)){
                uint32_t src=from;
                if((pc==0x5f51f0 || pc==0x5f51f8) && va==0x16372f0 && ++seqno<=2048){
                    uint32_t p=src;
                    fprintf(out,"%u %u %x ready_src %x %"PRIx64" %x %"PRId64" %u",
                            stamp(),cpu,task[cpu],pc,va,p,g_get_monotonic_time(),seqno);
                    for(unsigned k=0;k<6 && p>=0x1500000 && p<0x2100000;k++){
                        uint32_t t=origin[(p-0x1500000)/4];
                        fprintf(out," %x",t);
                        if(p==t)break;
                        p=t;
                    }
                    fputc('\n',out);
                }
                origin[(va-0x1500000)/4]=src?src:pc;
            }
        }
    }
    /* Follow just the three DDR windows actually used by the HS
     * pointer lookups. All guest addresses stay unmodified. */
    if((va>=0x1650000 && va<0x1660000) || (va>=0x18e0000 && va<0x18f0000) ||
       (va>=0x1910000 && va<0x1920000)){
        typedef struct { uint32_t writer, nonzero; } HsWriter;
        static HsWriter hs[3*0x10000u/4];
        unsigned index=((va&65535)>>2)+(va>=0x1910000?32768:va>=0x18e0000?16384:0);
        if(qemu_plugin_mem_is_store(mi)){
            unsigned z=qemu_plugin_mem_size_shift(mi);
            qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
            uint64_t data=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:m.data.u64;
            hs[index].writer=pc;
            if((uint32_t)data)hs[index].nonzero=pc;
            if(z==3 && index+1<G_N_ELEMENTS(hs)){
                hs[index+1].writer=pc;
                if(data>>32)hs[index+1].nonzero=pc;
            }
        }
        if(pc==0xaff196 || pc==0xaff19c || pc==0xaff1a2 || pc==0xaff1a8 ||
           pc==0x4c33bc || pc==0xaacbbe || pc==0xaacbc2 || pc==0xaacbc6 ||
           pc==0xaacbd4 || pc==0x4b1e14 || pc==0x4b1e18){
            static unsigned sync_count;
            unsigned z=qemu_plugin_mem_size_shift(mi);
            qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
            uint32_t data=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:(uint32_t)m.data.u64;
            if(++sync_count<=384 || !(sync_count&(sync_count-1)))
                fprintf(out,"%u %u %x hs %x %"PRIx64" %x %x %x %"PRId64"\n",
                        stamp(),cpu,task[cpu],pc,va,data,hs[index].writer,
                        hs[index].nonzero,g_get_monotonic_time());
        }
    }
    /* 494fc0 -> aeec8c -> aeece0 -> 4950b0. Keep request, observed
     * state and barrier index transitions in guest-execution order.
     * The status source at [165d758+10] is read at 4bbe0e.
     * 64-bit values are logged as such. No completion is injected. */
    if((va>=0x191548c && va<0x19154f0) || (va>=0x16514f0 && va<0x16514f4) ||
       (va>=0x164eef4 && va<0x164ef10) || va==0x1915e22 || pc==0x4bbe0e || pc==0x4950bc){
        bool store=qemu_plugin_mem_is_store(mi);
        if(store || pc==0x4bbe0e || pc==0x4950bc){
            static uint64_t last[2][640];
            static unsigned count;
            unsigned z=qemu_plugin_mem_size_shift(mi);
            qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
            uint64_t data=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:m.data.u64;
            unsigned key=(va&127)+(pc==0x4950bc?512:(va>=0x191548c && va<0x19154f0?0:
                va>=0x16514f0 && va<0x16514f4?128:va==0x1915e22?256:384));
            if(last[store][key]!=data){
                last[store][key]=data;
                if(++count<=12000)
                    fprintf(out,"%u %u %x mode_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u\n",
                        stamp(),cpu,task[cpu],store?'W':'R',pc,va,data,g_get_monotonic_time(),1u<<z);
            }
        }
    }
    if((va==0xf13a200c || va==0xf13a2010) && qemu_plugin_mem_size_shift(mi)==2){
        uint32_t raw=qemu_plugin_mem_get_value(mi).data.u32;
        if((raw&1023)<15 || (raw&1023)==162 || ((raw&1023)>=48 && (raw&1023)<=52) ||
           ((raw&1023)>=66 && (raw&1023)<=69) || ((raw&1023)>=118 && (raw&1023)<=126) ||
           ((raw&1023)>=239 && (raw&1023)<=241))
            fprintf(out,"%u %u %x intack %x %"PRIx64" %x %"PRId64"\n",
                    stamp(),cpu,task[cpu],pc,va,raw,g_get_monotonic_time());
    }
    if(va==0xf13b1f00 || (va>=0xf1388030 && va<=0xf1388038) ||
       (va>=0xf1388330 && va<=0xf1388338) || (va>=0xf8100000 && va<0xf8120000) ||
       (va>=0xf8017fd0 && va<0xf8018000) || va==0xf8000000 || va==0xf8012468){
        static unsigned nums[3];
        unsigned k=va<0xf8000000?0:va<0xf8100000?1:2;
        unsigned n=++nums[k];
        if(n<=24000 || !(n&(n-1))){
            qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
            unsigned z=qemu_plugin_mem_size_shift(mi);
            uint32_t data=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:(uint32_t)m.data.u64;
            fprintf(out,"%u %u %x host_%c %x %"PRIx64" %x %"PRId64" %u %u %u\n",
                    stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,data,
                    g_get_monotonic_time(),k,n,z);
        }
    }
    /* CamCoreL0 frame contract. Record the guest's comparisons and
     * interrupt routing without intercepting any calls or results. */
    if(pc==0x1f5d42 || pc==0x6aa662 || pc==0x6aa66a || pc==0x6b61ac || pc==0x6b6130 ||
       pc==0x6b1064 || pc==0x6b1068 || pc==0x6b73c4 || pc==0x1f9062 ||
       pc==0x6a869a || pc==0x6a86a0 || pc==0x6a8684 ||
       (va>=0x1f11a90 && va<0x1f11a9b) || va==0x1f10a50 || pc==0x339460 ||
       pc==0x886518 || pc==0x339d54 || pc==0x886874 || pc==0x886516 ||
       pc==0x6b58c2 || pc==0x6b58c8 || pc==0x316c44 || pc==0x8851c6 ||
       pc==0x5268ba || pc==0x5268c8 || pc==0x52695e || pc==0x1f1b5e ||
       pc==0x6a23d2 || pc==0x6b4c14 || pc==0xb82726 || pc==0xb9d1f0 ||
       pc==0xb9c204 || pc==0xb89d08 || pc==0xb9d222 || pc==0xb9d22a || pc==0xb9d23e ||
       pc==0xa6784c || pc==0xa67874 || pc==0xa6789c || pc==0xa678b2 ||
       pc==0x3f1d3e || pc==0x3f29b0 || pc==0x3f2b7c ||
       pc==0xbd4740 || pc==0xbd4742 || pc==0xbd48be || pc==0x536c10 || pc==0x536c12 ||
       ((va==0x110b400 || va==0x110b402 || va==0x19ce501 || va==0x18c9b54 ||
         va==0x18b3afc || va==0x18b3b00) && qemu_plugin_mem_is_store(mi)) ||
       ((va==0x18c9ad4 || va==0x18c9b34 || va==0x19cdabd || va==0x19cdabe ||
         va==0x19ce4d6 || va==0x18bf484 || va==0x18bf488) && qemu_plugin_mem_is_store(mi)) ||
       (((va>=0x16372ec && va<0x16372fa) || (va>=0x10a0304 && va<=0x10a0310)) && qemu_plugin_mem_is_store(mi)) ||
       ((pc<0x5f51bc || pc>=0x5f5500) &&
        (va==0x164f1c4 || va==0x164f1b0 || va==0x164f1dc ||
         va==0x1653f3c || va==0x1653f28 || va==0x1653f54 ||
         va==0x1658cb4 || va==0x1658ca0 || va==0x1658ccc)) ||
       (pc>=0x1f7454 && pc<=0x1f75dc) || pc==0x6af62e || pc==0x6af67e ||
       (va>=0x11be578 && va<=0x11be5d8) || (va>=0x16a684c && va<=0x16a6884) ||
       pc==0x661914 || (pc>=0x6618ea && pc<=0x6618fc) ||
       (pc==0x66176e && (task[cpu]==0x19d7b54 || task[cpu]==0x19d7264)) ||
       va==0xf5410800 || va==0xf13a1118 || va==0xf13a1198 || va==0xf4850010 ||
       (va>=0x1099ffc && va<0x109a074) ||
       pc==0x33dfbc || pc==0x33e02e || pc==0x33e532 || pc==0x33e57e || pc==0x340ef6 ||
       (pc>=0x13daca && pc<=0x13dad6) || (va>=0x165db40 && va<0x165dcc0) ||
       ((pc==0x66176e || pc==0x45769c || pc==0x45769e) && task[cpu]==0x19d9bfc) ||
       (va>=0x18ff658 && va<0x18ff680) || pc==0x6604b0 || pc==0x65ee9a || pc==0x65eea4 ||
       (pc>=0x4ae3a2 && pc<=0x4ae3e8) || (pc>=0x4c6836 && pc<0x4c684c) ||
       (pc>=0x4c6dfc && pc<=0x4c6e36) || (pc>=0x4c6f40 && pc<=0x4c6f60) ||
       va==0x157ace4 || va==0x157acd0 || va==0x157acfc ||
       (va>=0x1918a54 && va<0x1918a64) ||
       (va>=0x192a43c && va<0x192a454) || va==0x19d19b4 || va==0x1915ca3 ||
       va==0xf13a1104 || va==0xf13a1184 || (pc>=0x4a23c8 && pc<=0x4a2402) ||
       (pc>=0xafe3a0 && pc<=0xafe3c4) || (pc>=0x250c98 && pc<0x251408) ||
       (va>=0xf5540000 && va<0xf5570000) ||
       (va>=0xfe800000 && va<0xfed00000)){
        unsigned z=qemu_plugin_mem_size_shift(mi);
        qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
        uint32_t v=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:(uint32_t)m.data.u64;
        static unsigned counts[6];
        unsigned k=(pc==0xbd4740 || pc==0xbd4742 || pc==0xbd48be ||
                    pc==0x536c10 || pc==0x536c12)?5:
                   (va>=0xf5540000 && va<0xf5570000)?3:
                   (pc==0x3e9864 || pc==0x339460 || pc==0x3f1d6c || va==0x18c9ad4 ||
                    pc==0x886516 || pc==0x316c44 || va==0x1f11a92 || pc==0x339d54)?4:
                   va>=0xfe800000?2:pc>=0x250c98 && pc<0x251408?1:0;
        unsigned seq=++counts[k];
        if(seq<16384 || !(seq&(seq-1)))
            fprintf(out,"%u %u %x pig_%c %x %"PRIx64" %x %"PRId64" %u %u\n",stamp(),cpu,
                    task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,v,g_get_monotonic_time(),z,seq);
    }
    /* CAM_HS_SMP's IDT handle and dispatch table, the actual drive
     * and the last descriptor word shared with the ZPD processor. */
    if((pc>=0x4b18ea && pc<0x4b1d24) || va==0x1651444 || va==0x1650f14 ||
       va==0x1918984 || va==0x16bc3bc || va==0x16bd804 || va==0x16bec4c ||
       (pc==0x4b1cec || pc==0x4b1cea) ||
       (va>=0xf3590000 && va<0xf3590700 && va!=0xf3590084) ||
       (pc>=0xb26000 && pc<0xb26868 && va<0x4000000)){
        static unsigned seq;
        unsigned z=qemu_plugin_mem_size_shift(mi);
        qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
        uint32_t v=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:(uint32_t)m.data.u64;
        if(++seq<32000 || pc==0x4b1cec || (pc==0x4b1cea) ||
           ((va==0x16bc3bc || va==0x16bd804 || va==0x1651444) && qemu_plugin_mem_is_store(mi)))
            fprintf(out,"%u %u %x drive_%c %x %"PRIx64" %x %"PRId64" %u\n",stamp(),cpu,
                    task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,v,g_get_monotonic_time(),seq);
    }
    /* Keep requests, completion and consumer on one monotonic clock.
     * Memory callbacks are observational. SRAM reads include CP task and
     * actual bytes. Limit sequential data but always retain a new PC. */
    if((va>=0xf5800200 && va<0xf5800380) || va==0xf5800904 || va==0xf5800908 ||
       va==0xf5800c00 || va==0xf5800c10 || va==0xf5800f04 ||
       (va>=0x16bb098 && va<0x16bb0b8) ||
       (va>=0xf8200000 && va<0xf8400000) ||
       (pc>=0x257e34 && pc<0x258004) || pc==0x8fcab0 || pc==0x8fc202 ||
       (pc>=0x763ce6 && pc<0x763d18)){
        static uint32_t n[4][2],prev[4][2];
        unsigned k=(va>=0xf8200000 && va<0xf8400000)?0:
                   (va>=0xf5800000?1:va>=0x16bb098 && va<0x16bb0b8?2:3);
        unsigned wr=qemu_plugin_mem_is_store(mi);
        unsigned seq=++n[k][wr];
        unsigned size=qemu_plugin_mem_size_shift(mi);
        if(seq<=8192 || (k==0 && (prev[k][wr]!=pc || !(seq&4095)) && seq<4000000) ||
           (k!=0 && !(seq&255))){
            qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
            uint32_t v=size==0?m.data.u8:size==1?m.data.u16:size==2?m.data.u32:(uint32_t)m.data.u64;
            fprintf(out,"%u %u %x zpd_%c %x %"PRIx64" %x %"PRId64" %u %u %u\n",
                    stamp(),cpu,task[cpu],wr?'W':'R',pc,va,v,g_get_monotonic_time(),k,seq,size);
        }
        prev[k][wr]=pc;
        if(!k)return;
    }
    /* Low-rate image transport evidence, independent of the capped
     * register sampler. Include descriptor words and status readbacks.
     * These loads and stores never inject an IRQ or supply frame data. */
    if(va>=0xf3000000 && va<0xf5000000){
        uint32_t bank=va>>16, off=va&65535, page=off>>12;
        bool head=bank==0xf341 || bank==0xf351 || bank==0xf3c1;
        bool pipe=head || bank==0xf382 || bank==0xf392 || bank==0xf3c2 ||
                  bank==0xf383 || bank==0xf393 || bank==0xf3c3;
        bool port=bank==0xf42a || (pipe && page==(head?1:2)) || (bank==0xf434 && page==1) ||
                  (bank==0xf3c8 && off<0x878) || (bank==0xf35a && off<0x1300) ||
                  ((bank==0xf3c9 || bank==0xf3d9) &&
                   (off<0x3000 || page==6 || page==9 || page>=11)) ||
                  (bank==0xf358 && (off<0x400 || (off>=0x2000 && off<0x2480)));
        bool route=pipe && ((off<=0x74 && off>=0x10) || (off>=0x100 && off<=0x174));
        bool ctrl=bank==0xf348 && (off==0x1000 || off==0x100c || off==0x1020);
        if((port || route || ctrl) && qemu_plugin_mem_size_shift(mi)==2){
            static unsigned written,read;
            bool is_write=qemu_plugin_mem_is_store(mi);
            unsigned seq=is_write?++written:++read;
            if(seq<=125000 || !(seq&(seq-1)))
                fprintf(out,"%u %u %x image_%c %x %"PRIx64" %x %"PRId64" %u\n",
                        stamp(),cpu,task[cpu],is_write?'W':'R',pc,va,
                        qemu_plugin_mem_get_value(mi).data.u32,g_get_monotonic_time(),seq);
        }
    }
    if((va>=0xf104b000 && va<0xf1052000) || (va>=0xf1248000 && va<0xf1248200) ||
       (va>=0xf5800000 && va<0xf5801000) ||
       (va>=0xf3490000 && va<0xf3491000) || (va>=0xf4800a00 && va<0xf4800e00) ||
       (va>=0xf3480000 && va<0xf3482000) || pc==0x776dfe || pc==0x4bd75a || pc==0x4bbdc8 || pc==0xaeeb40 || pc==0xaeebc0 ||
       pc==0x4b7f04 || pc==0x4b8400 || pc==0x4b8428 || pc==0x4b80e8 ||
       pc==0x2ef576 || pc==0x2ef582 || pc==0x2ef47c || pc==0x2ef616 ||
       pc==0xaf6748 || pc==0xaf6754 || va==0x172143c ||
       pc==0x494ee0 || pc==0x494ee4 || pc==0x494f46 || pc==0x494f54 ||
       pc==0x494f5a || pc==0x494f96 || pc==0x494f98 || pc==0x494fd0 ||
       pc==0x494fd2 || pc==0xaf1068 || pc==0x496ccc ||
       pc==0xbdb848 || pc==0xbdb862 || pc==0xbdb87a || pc==0xbdb642 ||
       pc==0xbdb8d0 || pc==0xbdb8d6 || pc==0x3f5416 || pc==0x3f5424 ||
       pc==0x1c4840 || pc==0x1c4868 || pc==0x1c486c || pc==0x1c4824 || pc==0x3f542a || pc==0x3f5438 || pc==0x3f5528){
        static unsigned count;
        qemu_plugin_mem_value m=qemu_plugin_mem_get_value(mi);
        unsigned z=qemu_plugin_mem_size_shift(mi);
        uint32_t data=z==0?m.data.u8:z==1?m.data.u16:z==2?m.data.u32:(uint32_t)m.data.u64;
        if(++count<=200000 || pc==0x494ee0 || pc==0xaeeb40 || pc==0xaeebc0)
            fprintf(out,"%u %u %x svc %x %"PRIx64" %x %"PRId64"\n",
                    stamp(),cpu,task[cpu],pc,va,data,g_get_monotonic_time());
    }
    if(!what&&va<0x10000000''')
    src=change(src,'        if(events++<120000)',r'''        static uint64_t seen;
        static unsigned dispatch;
        uint64_t clock=g_get_monotonic_time();
        if(pc==0x5cc244){
            dispatch++;
            if(clock-seen>=1000000){
                fprintf(out,"%u %u %x switches %u %"PRId64"\n",stamp(),cpu,task[cpu],dispatch,clock);
                seen=clock;
            }
        }
        if(events++<120000 || pc==0x5cc2d4 || pc==0x60b7ac ||
            (pc==0x5cc244 && va>=0x19d6604+28+190*88 && va<0x19d6604+28+200*88))''')
    flags=shlex.split(sp.check_output(['pkg-config','--cflags','--libs','glib-2.0'],text=True))
    src=change(src,'    if(!what&&va<0x10000000',
               (B/'display/cp-ui.inc').read_text()+'\n'+(B/'display/cp-yuv.inc').read_text()+
               '\n'+(B/'manual/cp-exposure.inc').read_text()+
               '\n'+(B/'manual/cp-imager.inc').read_text()+
               '\n'+(B/'manual/cp-agc.inc').read_text()+
               '\n'+(B/'manual/cp-lines.inc').read_text()+
               '\n'+(B/'manual/cp-report.inc').read_text()+
               '\n'+(B/'meter-watch.inc').read_text()+
               '\n'+(B/'display/cp-tv.inc').read_text()+
               '\n'+(B/'display/cp-vdf.inc').read_text()+
               '\n'+(B/'phase-watch.inc').read_text()+
               '\n    if(!what&&va<0x10000000')
    dest=P/'out/cp-watch9dual.so'
    with tempfile.TemporaryDirectory(prefix='r5-watch-') as t:
        f=Path(t)/'watch.c';f.write_text(src)
        sp.run(['cc','-O2','-fPIC','-shared','-I'+str(cp.cpboard.Q/'include/plugins'),
                str(f),'-o',str(dest.with_suffix('.next')),*flags],check=True)
    dest.with_suffix('.next').replace(dest)
    ap=P/'out/ap-watch9dual.so'
    sp.run(['cc','-O2','-fPIC','-shared','-Werror','-I'+str(cp.cpboard.Q/'include/plugins'),
            str(D/'ap-watch.c'),'-o',str(ap.with_suffix('.next')),*flags],check=True)
    ap.with_suffix('.next').replace(ap)
base_topology=pci.topology
base_instrument=pci.instrument
def topology(src):
    src=base_topology(src)
    from manual.adc_deadline import with_deadline
    src=with_deadline(src,P/'gfx/pad.inc')
    ap=cp.factory9.initial()[0]
    regs='static const uint32_t ap_reset9[19][4]={'+','.join(
        '{'+','.join(map(hex,x))+'}' for x in ap)+'};\n'
    a=src.index('static PCIDevice *r5_record_peer;')
    b=src.index('#ifdef R5_PANEL_DMA',a)
    src=src[:a]+regs+'#include "'+str(D/'ap-lines.inc')+'"\n'+src[b:]
    a=src.index('/* Virtual transport status')
    b=src.index('void r5_dma_route_info(void);',a)
    src=src[:a]+src[b:]
    a=src.index('    const char *source=g_getenv("R5_PEER_SOURCE");')
    b=src.index('    sysbus_realize_and_unref(SYS_BUS_DEVICE(dma)',a)
    src=src[:a]+'''    ap_join9(vms,sysmem);
    qdev_prop_set_uint64(dma,"max-bytes",32*MiB);
'''+src[b:]
    return change(src,'#ifdef R5_TRANSPORT\n#include "message-wire.inc"\n#endif','')
def instrument(src,name):
    src=base_instrument(src,name)
    if name=='qemu_phy_init.c':
        # The original A7C II model advances exactly one 1us step per
        # callback. Under MTTCG a late timer turns 64us of work into
        # many ms. Keep all its clock/reset, SRAM and link requirements.
        src=change(src,'    QEMUTimer *timer;', '''    QEMUTimer *timer;
    int64_t next_tick9;''')
        src=change(src,'''        if(!timer_pending(s->timer))timer_mod(s->timer,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
    } else timer_del(s->timer);''','''        if(!s->next_tick9)s->next_tick9=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000;
        timer_mod(s->timer,s->next_tick9);
    }else{
        s->next_tick9=0;
        timer_del(s->timer);
    }''')
        src=change(src,'    if(s->job.phase==SONY_CLEAR_RUNNING) {','''    int64_t now9=qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL);
    unsigned steps9=0;
    while(s->next_tick9 && now9>=s->next_tick9 && steps9<256){
    steps9++;
    s->next_tick9+=1000;
    if(s->job.phase==SONY_CLEAR_RUNNING) {''')
        src=change(src,'    sony_phy_calib_tick(&s->calib);',r'''    sony_phy_calib_tick(&s->calib);
    if(s->job.phase!=SONY_CLEAR_RUNNING && !sony_phy_calib_busy(&s->calib))break;
    }
    if(steps9>1)fprintf(stderr,"\nR5_PHY9 elapsed_steps=%u words=%u ns=%"PRId64"\n",
                        steps9,s->job.cleared,now9);''')
        src=change(src,'    if(r->index==9)return dbi_read(s,offset,value,size);',
                   '''    if(s->next_tick9 && qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)>=s->next_tick9)init_tick(s);
    if(r->index==9)return dbi_read(s,offset,value,size);''')
        src=change(src,'    sony_phy_clear_reset(&s->job);',
                   '    s->next_tick9=0;\n    sony_phy_clear_reset(&s->job);')
    if name=='test_pcie_peer.c':
        src=change(src,'#ifdef R5_TRANSPORT','#if 1')
    if 'r5_record_event(good)' in src:
        src=change(src,'if(offset==0x30 && value==4)r5_record_event(good);','(void)good;')
        src=change(src,'    static unsigned writes;',r'''    static unsigned writes;
    if((offset==0x10 || offset==0x30) && value<8){
        unsigned d=offset==0x30;
        const struct sony_edma_outcome *o=&s->state.last[d][value];
        const uint32_t *r=s->state.channel[d][value];
        static unsigned seen[2][8];
        if(++seen[d][value]<9 || rc || o->result!=SONY_EDMA_PAUSED)
            fprintf(stderr,"\nR5_DMA9 t=%"PRId64" %c%u ctrl=%x n=%x src=%x:%08x dst=%x:%08x "
                    "next=%"PRIx64" bytes=%"PRIu64" steps=%u status=%d rc=%d\n",
                    g_get_monotonic_time(),d?'R':'W',value,r[0],r[2],r[4],r[3],r[6],r[5],
                    o->next,o->bytes,o->entries,(int)o->result,rc);
    }''')
        for op,flag in [('read','false'),('write','true')]:
            token='address_space_'+op+'(as,address,MEMTXATTRS_UNSPECIFIED,bytes,size)!=MEMTX_OK;'
            src=change(src,'return '+token,
                       'extern void r5_pci_sample9(bool,uint64_t,const void *,size_t);\n'
                       '    int failed='+token+'\n'
                       '    if(failed)fprintf(stderr,"\\nR5_DMA9 reject '+op+' domain=%u addr=%"PRIx64" bytes=%zu\\n",domain,address,(size_t)size);\n'
                       '    if(!failed && domain==SONY_EDMA_PCI)r5_pci_sample9('+flag+',address,bytes,size);\n'
                       '    return failed;')
    return src
def build_ap():
    pci.topology=topology
    pci.instrument=instrument
    recipe=P/'gfx/board.py'
    s=recipe.read_bytes()
    if hashlib.sha256(s).hexdigest()!='a320f14cebe4ea7a03872bb671d66dba5a7478b693ab2fefc911d52d1f955f2d':
        raise ValueError('AP builder changed')
    # Reuse the pinned ports-only compiler function. No transport,
    # portable service, exposure worker or capture handler is compiled.
    s=s.decode().split('\ntry:compile()')[0]
    ns={'__file__':str(recipe),'__name__':'ap_recipe'}
    sys.argv=[str(recipe),'ports']
    exec(compile(s,str(recipe),'exec'),ns)
    assert ns['variant']=='ports' and not (ns['native'] or ns['live'] or ns['portable'])
    ns['dest']=P/'out/qemu-r5-ap9dual'
    try:ns['compile']()
    except sp.CalledProcessError as e:
        print((e.stderr or b'')[-2100:].decode(errors='replace'))
        raise
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('part',choices=('cp','ap','watch','cpwatch','all'),default='all',nargs='?')
    mode=a.parse_args().part
    if mode in ('watch','cpwatch','all'):build_watch()
    if mode in ('cp','cpwatch','all'):build_cp()
    if mode in ('ap','all'):build_ap()
