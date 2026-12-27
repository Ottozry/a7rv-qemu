/* Bound first-use comparisons on the original VDF and CLV descriptors. */
    unsigned pathid=0;
    if(pc==0x6b5f50 || pc==0x6b5f46 || pc==0x69cb82 || pc==0x6a7e72 ||
       pc==0x6aa7c0 || pc==0x69cba6 || pc==0x1bf3ce || pc==0x673aaa ||
       pc==0x69cb3a)pathid=1;
    else if(va==0x1f11908 || va==0x1f1190c || va==0x1f10a58 ||
            va==0x1f0b6e8 || va==0x1f0b6ec ||
            (va>=0x1729f90 && va<=0x1729fd2 && qemu_plugin_mem_is_store(mi)) ||
            pc==0x31ef82 || pc==0x865364 ||
            pc==0x85e900 || pc==0x85e908 || pc==0x85e904 || pc==0x85e910 ||
            pc==0x85efd0 || pc==0x893094 || pc==0x893096)pathid=2;
    else if(va>=0x16bc3bc && va<=0x16bc534 &&
            (qemu_plugin_mem_is_store(mi) || (va>=0x16bc510 && va<=0x16bc520)))pathid=3;
    else if(va>=0x1916398 && va<0x1917558 && qemu_plugin_mem_is_store(mi))pathid=4;
    else if(pc>=0x4ae300 && pc<0x4ae480)pathid=5;
    else if(va==0x1f0bb6a || (va>=0x1f0bc44 && va<0x1f0bc4c) ||
        va==0x1f0bc7a || pc==0x8555c4 || pc==0x8555ce || pc==0x30e398 ||
        pc==0x30e3a6 || pc==0x30e3b6 || pc==0x30b064 || pc==0x30b07c ||
        pc==0x86d602 || pc==0x86d6e8 ||
        pc==0x86d582 || pc==0x86d57e || pc==0x86d4c2 || pc==0x86d4c8 ||
        pc==0x86d51e || pc==0x859b94 || pc==0x30b09e || pc==0x30e454 ||
        pc==0x86d58e)pathid=6;
    else if((va>=0x1114798 && va<0x11147d0) || (va>=0x192b2fc && va<0x192b30c)
          || pc==0x4b508c || pc==0x4b5092 || pc==0x4b5094 || pc==0x4b5084)pathid=7;
    else if(pc==0x82d426 || pc==0x82d42a || pc==0x32bb2c || pc==0x32bb34 ||
            pc==0x32b87a || pc==0x32b87e || (pc>=0x86d400 && pc<=0x86d406) ||
            pc==0x86d41c || pc==0x86d418)pathid=8;
    else if((pc>=0x4ad980 && pc<0x4ae0c0) ||
            (pc>=0x4b4f18 && pc<=0x4b51c0) ||
            (pc>=0x4b27b0 && pc<0x4b2850))pathid=9;
    else if((pc>=0x2e831c && pc<=0x2e850c) || pc==0x775de8 || pc==0x2ee298 ||
            va==0x172cca0 || va==0x172cca4 || va==0xf35910b8 || va==0xf3591578)pathid=10;
    else if((pc>=0x4b9c54 && pc<=0x4b9d00) || pc==0xaf6c08 || pc==0xaf6bee ||
            ((va==0x16507f8 || va==0x164fe60 || va==0x164fcbc) && qemu_plugin_mem_is_store(mi))
            || (va>=0x165d75c && va<=0x165d760 && qemu_plugin_mem_is_store(mi)))pathid=11;
    else if(pc>=0x5f51bc && pc<0x5f5500 &&
            ((va>=0x33284000 && va<0x332844a4) || (va>=0x3328e000 && va<0x3328e4a4)))pathid=12;
    else if((va>=0x1f0a838 && va<=0x1f0a83b) || (va>=0x1f10a59 && va<=0x1f10a5b) ||
            pc==0x885e78 || pc==0x885ec8 || pc==0x885ed0 || pc==0x885ed6 ||
            pc==0x885eda || pc==0x886984 || pc==0x886994 || pc==0x8869de)pathid=13;
    if(pathid){
        static unsigned ord[14];
        unsigned seq=++ord[pathid];
        if(seq<(pathid==6?40000:pathid==8?65536:pathid>=7?24576:pathid==2?32768:8192) || !(seq&(seq-1))){
            qemu_plugin_mem_value q=qemu_plugin_mem_get_value(mi);
            unsigned z=qemu_plugin_mem_size_shift(mi);
            uint64_t u=z==0?q.data.u8:z==1?q.data.u16:z==2?q.data.u32:q.data.u64;
            fprintf(out,"%u %u %x edge_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u %u %u\n",
                    stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,u,
                    g_get_monotonic_time(),pathid,z,seq);
        }
    }
