/* 4.00 upm.ko. Observe the first few driver events only. Each exact
 * instruction sequence is unique in .text. No relocation slots included.
 * Module placement is selected by guest Linux, so record the guest PC. */
static const struct PowerWatchC {
    unsigned length;
    const char *name;
    uint32_t word[5];
} power_sites_c[]={
    {3,"publish",{0x7100001f,0x7a401824,0x54000200}},
    {4,"off_factor",{0xb9400a80,0x51006c00,0x7100041f,0x54000149}},
    {5,"off_handler",{0x528028c0,0x72a01240,0xb9400261,0x6b00003f,0x54000360}}
};
static void upm_event_c(unsigned cpu,void *tag)
{
    static unsigned hits[G_N_ELEMENTS(power_sites_c)];
    unsigned k=GPOINTER_TO_UINT(tag);
    if(cpu>=4 || __atomic_fetch_add(hits+k,1,__ATOMIC_RELAXED)>=96)return;
    struct View *v=&core[cpu];
    uint32_t data[5]={0};
    bool read=false;
    uint64_t addr=k==1?value(v,8):k==2?value(v,7):0;
    if(addr>=UINT64_C(0xffffff8000000000) && addr<UINT64_MAX-20 && v->buf){
        g_byte_array_set_size(v->buf,0);
        read=qemu_plugin_read_memory_vaddr(addr,v->buf,sizeof(data)) && v->buf->len==sizeof(data);
        if(read)memcpy(data,v->buf->data,sizeof(data));
    }
    fprintf(out,"%"PRId64" %u upm_%s %"PRIx64" %"PRIx64" %"PRIx64" %"PRIx64" lr=%"PRIx64" data=%u:%x,%x,%x,%x,%x\n",
          g_get_monotonic_time(),cpu,power_sites_c[k].name,value(v,0),value(v,1),value(v,2),value(v,13),value(v,3),
          read,data[0],data[1],data[2],data[3],data[4]);
}
static void upm_translate_c(struct qemu_plugin_tb *b,uint64_t base)
{
    unsigned n=qemu_plugin_tb_n_insns(b);
    /* First two events start a basic block. 7054 can be inside one. */
    for(unsigned k=0;k<G_N_ELEMENTS(power_sites_c);k++){
        const struct PowerWatchC *s=power_sites_c+k;
        unsigned j=k==2?5:0;
        if(j+s->length>n)continue;
        unsigned i=0;
        for(;i<s->length;i++){
            uint32_t w;
            if(qemu_plugin_insn_data(qemu_plugin_tb_get_insn(b,j+i),&w,4)!=4 ||
                GUINT32_FROM_LE(w)!=s->word[i])break;
        }
        if(i!=s->length)continue;
        fprintf(out,"# upm_matches %s addr=%"PRIx64"\n",s->name,base+4*j);
        qemu_plugin_register_vcpu_insn_exec_cb(qemu_plugin_tb_get_insn(b,j),
                    upm_event_c,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(k));
    }
}
