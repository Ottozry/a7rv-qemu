/* SPDX-License-Identifier: GPL-2.0-or-later
 * First submission only. Refuse non-aligned or out-of-pool command addresses.
 * No register state changes and no completion in this observation build. */
static void r5_door(R5Gfx *g,uint32_t index){
    uint32_t q=g->regs[0x70/4];
    uint32_t mask=g->regs[0x74/4];
    uint32_t run=g->regs[0x80/4];
    uint32_t words[32];
    if(g->writes[0x78/4]>3)return;
    fprintf(g->trace,"CMF q=%08x mask=%x index=%x run=%u\n",q,mask,index,run);
    if(!run || mask!=0x7f || (q&63) || q<0x31600000 ||
       (uint64_t)q+sizeof words>UINT64_C(0x100000000))return;
    if(address_space_read(&address_space_memory,UINT64_C(0x400000000)+q,
                          MEMTXATTRS_UNSPECIFIED,words,sizeof words)!=MEMTX_OK)return;
    for(unsigned i=0;i<32;i+=4)
        fprintf(g->trace,"CMF_ROW %02x %08x %08x %08x %08x\n",
            i*4,le32_to_cpu(words[i]),le32_to_cpu(words[i+1]),le32_to_cpu(words[i+2]),le32_to_cpu(words[i+3]));
#ifdef R5_WORDS
    for(unsigned i=0;i<2;++i){
        uint32_t header=le32_to_cpu(words[2*i]);
        uint64_t off=(uint64_t)le32_to_cpu(words[2*i+1])<<2;
        unsigned n=header&0xffff;
        if((header>>16)!=0x4000 || off<q+1024 || off>=q+8192 || !n || n>128 ||
           off+4*n>UINT64_C(0x100000000))continue;
        uint32_t cmd[128]={0};
        if(address_space_read(&address_space_memory,UINT64_C(0x400000000)+off,
               MEMTXATTRS_UNSPECIFIED,cmd,n*4)!=MEMTX_OK)continue;
        for(unsigned j=0;j<n;++j)
            fprintf(g->trace,"PACKET %u %u %08x\n",i,j,le32_to_cpu(cmd[j]));
    }
#endif
}
