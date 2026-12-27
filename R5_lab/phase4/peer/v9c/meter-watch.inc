/* Passive sampling at actual YDET and AE memory accesses, no extra loads. */
    const bool meterbuf=(va>=0x1f37b6c && va<=0x1f37c70) ||
        (va>=0x1f38468 && va<=0x1f3856c) || va==0x1f37dae || va==0x1f37db0 ||
        va==0x1f386aa || va==0x1f386ac;
    if(meterbuf || (va>=0x172a734 && va<0x172acd0) || (va>=0x18d25d8 && va<0x18d286c) ||
        va==0x1f6a844 || va==0x1f6aa18 || va==0x1f6aabc || va==0x1f6aac2 ||
        pc==0x869562 || pc==0x869572 || pc==0x86964c || pc==0x869654 ||
        (va>=0xf3c3a700 && va<0xf3c3a7a0) || (va>=0xf3c3a800 && va<=0xf3c3a854)){
        unsigned j=meterbuf?7+qemu_plugin_mem_is_store(mi):
                   (va==0x172aaa0 || va==0x172a7d4 || pc==0x869562 ||
                    pc==0x869572 || pc==0x86964c || pc==0x869654)?6:
                   va>=0xf3c3a800?4:va>=0xf3c3a700?0:va>=0x1f6a844?1:va>=0x18d25d8?2:va>=0x172aa00?3:5;
        static unsigned seen[9][2];
        unsigned z=qemu_plugin_mem_size_shift(mi);
        qemu_plugin_mem_value q=qemu_plugin_mem_get_value(mi);
        uint64_t u=z==0?q.data.u8:z==1?q.data.u16:z==2?q.data.u32:q.data.u64;
        unsigned seq=++seen[j][u!=0];
        if(seq<=4096 || !(seq&(seq-1)))
            fprintf(out,"%u %u %x meter_%c %x %"PRIx64" %"PRIx64" %"PRId64" %u %u\n",
               stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,u,g_get_monotonic_time(),z,seq);
    }
