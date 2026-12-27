/* SPDX-License-Identifier: GPL-2.0-only
 * CP 4.00 54c884..54c92a. The command memory, addresses and operation
 * all come from the guest. CP uses its own DDR mapping (no AP alias).
 * Keep the AP layers read-only and exclude both descriptor rings. */
static int gpe_rw_c(void *ctx,uint32_t addr,void *buf,size_t n,int write)
{
    uint64_t end=(uint64_t)addr+n;
    if(!n || !( (addr>=0x3d2a1000u && end<=0x3d625000ull) ||
                 (!write && addr>=0x3d000000u && end<=0x3d280000ull) ||
                 (!write && addr>=0x917c460u && end<=0x9321980ull)))return 1;
    if(write)return address_space_write(&address_space_memory,addr,
                          MEMTXATTRS_UNSPECIFIED,buf,n)!=MEMTX_OK;
    return address_space_read(&address_space_memory,addr,
                          MEMTXATTRS_UNSPECIFIED,buf,n)!=MEMTX_OK;
}
static int gpe_paint_c(void *opaque,const R5Paint *p,unsigned op)
{
    GpeB *s=opaque;
    int error=r5_raster(p,gpe_rw_c,s);
    if(++s->draws<=24 || error || !(s->draws&(s->draws-1)) ||
       (s->draws<2048 && p->src.addr>=0x917c460 && p->src.addr<0x9321980))
        fprintf(stderr,"R5CP9 GPE%u draw=%u op=%x dst=%x src=%x area=%ux%u pitch=%u,%u mode=%u fac=%x rc=%d time=%"PRId64"\n",
               s->unit,s->draws,op,p->dst.addr,p->src.addr,p->width,p->height,
               p->src.pitch,p->dst.pitch,p->mix.mode,p->mix.fac,error,now9());
    return error;
}
static bool gpe_submit_c(GpeB *s,uint32_t n)
{
    uint32_t base=s->r[0x70/4],mask=s->r[0x74/4];
    if(!n)return true;
    if(s->refused || base<0x3d280000u || base>0x3d280400u || (base&7) ||
       mask>127 || (mask&(mask+1)) || n>mask+1 ||
       s->offered-s->consumed>mask+1-n)return false;
    s->offered+=n;
    s->r[0x78/4]+=n;
    while(s->consumed!=s->offered){
        unsigned pos=s->consumed&mask,bad=0;
        uint32_t pair[2];
        if(address_space_read(&address_space_memory,base+8*pos,MEMTXATTRS_UNSPECIFIED,
                              pair,sizeof(pair))!=MEMTX_OK)return false;
        uint32_t h=le32_to_cpu(pair[0]),w=le32_to_cpu(pair[1]);
        unsigned count=r5_cmf_size(h,w);
        uint64_t addr=(uint64_t)w<<2;
        if(!count || addr<0x3d280800u || addr+4*count>0x3d2a1000ull){
            fprintf(stderr,"R5CP9 GPE%u rejected list hdr=%08x addr=%"PRIx64" n=%u\n",
                    s->unit,h,addr,count);
            return false;
        }
        g_autofree uint32_t *data=g_new(uint32_t,count);
        if(address_space_read(&address_space_memory,addr,MEMTXATTRS_UNSPECIFIED,
                              data,count*4)!=MEMTX_OK)return false;
        for(unsigned k=0;k<count;k++)data[k]=le32_to_cpu(data[k]);
        if(s->consumed<768 && count<=128){
            fprintf(stderr,"R5CP9 GPE%u list=%u slot=%u hdr=%x addr=%"PRIx64" count=%u time=%"PRId64" words=",
                    s->unit,s->consumed+1,pos,h,addr,count,now9());
            for(unsigned k=0;k<count;k++)fprintf(stderr,"%s%08x",k?",":"",data[k]);
            fputc('\n',stderr);
        }
        int rc=r5_macro(&s->engine,&s->clip,data,count,gpe_paint_c,s,&bad);
        if(rc){
            fprintf(stderr,"R5CP9 GPE%u rejected list=%u index=%u n=%u rc=%d\n",
                    s->unit,s->consumed+1,bad,count,rc);
            s->refused=1;
            return false;
        }
        s->consumed++;
        --s->r[0x78/4];
        /* Only the actual PE[0] sync packet asserts the status bit. */
        if(s->engine.pending&R5_PE_BIT){
            s->r[0x14/4]|=R5_PE_BIT;
            s->engine.pending&=~R5_PE_BIT;
            if(s->engine.syncs<=24 || !(s->engine.syncs&(s->engine.syncs-1)))
                fprintf(stderr,"R5CP9 GPE%u retired=%u sync=%u enable=%x time=%"PRId64"\n",
                        s->unit,s->consumed,s->engine.syncs,s->r[3],now9());
        }
    }
    return true;
}
