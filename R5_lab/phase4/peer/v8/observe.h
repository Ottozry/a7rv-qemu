/* Read-only diagnostic sites, ILCE-7RM5 4.00. No writes to AP state. */
static const uint32_t *media_info;
static uint64_t observed_base8(void){
    uint64_t base=__atomic_load_n(&app,__ATOMIC_RELAXED);
    if(!base&&media_info&&__atomic_load_n(media_info+102,__ATOMIC_ACQUIRE))
        base=((uint64_t)media_info[101]<<32)|media_info[100];
    return base;
}
static void site8(unsigned cpu,void *id){
    if(cpu>=G_N_ELEMENTS(cpus))return;
    struct registers *r=&cpus[cpu];
    uint32_t a=0,b=0,pc=GPOINTER_TO_UINT(id);
    if(!get_word(r,0,&a)||!get_word(r,1,&b))return;
    if(pc==0x24911d0){
        uint32_t target=0,on=0,entry=0;
        if(!get_word(r,2,&target)||target!=0xd2b)return;
        if(!get_word(r,3,&on)||!get_word(r,7,&entry))return;
        g_mutex_lock(&gate);
        fprintf(logfile,"AP8 capture_rule=%x on=%u\n",entry-(unsigned)observed_base8(),on);
        g_mutex_unlock(&gate);
        return;
    }
    if(pc==0x2904b2c&&a!=0x3fff)return;
    g_mutex_lock(&gate);
    if(pc==0x2904b2c)fprintf(logfile,"AP8 capture_inhibit=%u\n",b);
    else if(pc==0x1b5a238)fprintf(logfile,"AP8 shutter_inhibit=%u\n",a);
    else if(pc==0x2602980)fprintf(logfile,"AP8 set_jpeg_size=%u\n",b);
    else fprintf(logfile,"AP8 read_still_result=%x\n",a);
    g_mutex_unlock(&gate);
}
static void play_follow(struct qemu_plugin_tb *tb,uint64_t first,size_t n){
    uint64_t base=observed_base8();
    if(!base||first<base+0x1b50000||first>base+0x35909b4)return;
    static const uint32_t sites[]={0x2904b2c,0x1b5a238,0x2602980,0x35909b4,0x24911d0};
    for(size_t i=0;i<G_N_ELEMENTS(sites);i++){
        uint64_t offset=base+sites[i]-first;
        if(offset>=4*n||offset%4)continue;
        struct qemu_plugin_insn *insn=qemu_plugin_tb_get_insn(tb,offset/4);
        qemu_plugin_register_vcpu_insn_exec_cb(insn,site8,QEMU_PLUGIN_CB_R_REGS,GUINT_TO_POINTER(sites[i]));
    }
}
