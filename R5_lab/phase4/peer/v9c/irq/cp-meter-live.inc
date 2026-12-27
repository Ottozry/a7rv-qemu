/* CP 4.00 passive IDT metering trace. Include inside event() after the
 * non-CP return and the PC definition, before any address/verbosity cap.
 * No extra guest accesses. Keep one cell in each active slot every VD,
 * including empty VD and any later period of a long continuous run.
 * Columns match edge_R/W, path=0, size is log2(bytes), seq per CPU. */
{
    bool ml=false;
    switch(task[cpu]){
    case 0x19d9784: /* CAM_VD_HS */
        ml=(pc==0x775e90 && (va==0xf3591098 || va==0xf359109c)) ||
           ((pc==0x776d24 || pc==0x776d30) && va==0xf359000c);
        break;
    case 0x19d9b4c: /* CAM_VD_POST */
        ml=pc==0x2e8352 || (pc==0x775de8 && va==0xf35910b8) ||
           pc==0x2e8452 || pc==0x2e8476 || pc==0x2ee298 ||
           (pc==0x2ee290 && (va==0x1f347c8 || va==0x1f35030)) ||
           ((pc==0x5f51ec || pc==0x5f51f4) &&
            ((va>=0x3328424c && va<=0x33284254) ||
             (va>=0x3328e24c && va<=0x3328e254)));
        break;
    case 0x19d82e4: /* CAM_AE */
        ml=(pc==0x5f51ec && va==0x1f10a58) || pc==0x82d426 ||
           (pc==0x32b87e && (va==0x1f341c8 || va==0x1f34a30)) ||
           (pc==0x32b87a && (va==0x1f341cc || va==0x1f34a34)) ||
           pc==0x85914a || pc==0x85915e || pc==0x859168 || pc==0x85916c ||
           (va==0x1f0a83b && qemu_plugin_mem_is_store(mi)) ||
           pc==0x885e78 || pc==0x885ec8 || pc==0x885ed0 ||
           pc==0x885ed6 || pc==0x885eda || pc==0x886984 ||
           pc==0x886994 || pc==0x8869de ||
           (pc==0x86d418 && va==0x1f0f75c) ||
           pc==0x86d602 || pc==0x86d6e8 || pc==0x86d51e ||
           pc==0x859b94 || pc==0x8552b4 || pc==0x855416 ||
           pc==0x855446 || pc==0x8555ce || pc==0x30e398 ||
           pc==0x30e3a6 || pc==0x30e3b6 || pc==0x30e454;
        break;
    }
    if(ml){
        static unsigned mlseq[4];
        qemu_plugin_mem_value q=qemu_plugin_mem_get_value(mi);
        unsigned z=qemu_plugin_mem_size_shift(mi);
        uint64_t u=z==0?q.data.u8:z==1?q.data.u16:z==2?q.data.u32:q.data.u64;
        fprintf(out,"%u %u %x meter_live_%c %x %"PRIx64" %"PRIx64" %"PRId64" 0 %u %u\n",
                stamp(),cpu,task[cpu],qemu_plugin_mem_is_store(mi)?'W':'R',pc,va,u,
                g_get_monotonic_time(),z,++mlseq[cpu]);
    }
}
