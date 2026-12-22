/* SPDX-License-Identifier: GPL-2.0-or-later
 * Only guest DMM display buffers. No host displays or disk backends.
 * The capture path is set by the offline lab process, never by the guest. */
static int r5_bus_read(uint64_t off,void *out,size_t n){
    return !r5_range(off,n)||address_space_read(&address_space_memory,
        R5_BUS_BASE+off,MEMTXATTRS_UNSPECIFIED,out,n)!=MEMTX_OK;
}
static int r5_bus_write(uint64_t off,const void *in,size_t n){
    return !r5_range(off,n)||address_space_write(&address_space_memory,
        R5_BUS_BASE+off,MEMTXATTRS_UNSPECIFIED,in,n)!=MEMTX_OK;
}
static void r5_frame(R5Gfx *g) {
    const char *path=g_getenv("R5_RAW_PATH");
    R5Cmf *m=&g->cm;
    if(!path||!m->surface)return;
#ifdef R5_SCREEN
    if(!m->dirty||!r5_range(m->surface,614400))return;
    m->dirty=0;
    m->retry=0;
#elif defined(R5_SPRITES)
    if(m->seq>=128)return;
#else
    if(m->seq>=24)return;
#endif
    size_t n=m->height*m->stride*2;
    if(n!=614400)return;
    g_autofree uint8_t *pixels=g_malloc(n);
    if(r5_bus_read(m->surface,pixels,n))return;
#ifdef R5_SPRITES
    g_autofree char *hash=g_compute_checksum_for_data(G_CHECKSUM_SHA256,pixels,n);
    if(!strcmp(m->last,hash))return;
#endif
#ifdef R5_SCREEN
    /* The viewer sees complete buffers by atomic rename. An archive limit
       never limits scanout. Keep a small initial series for verification. */
    g_autofree char *next=g_strdup_printf("%s/.preview.new",path);
    g_autofree char *preview=g_strdup_printf("%s/preview.r5",path);
    FILE *live=fopen(next,"wb");
    if(!live){m->dirty=m->retry=1;return;}
    size_t bytes=fwrite(pixels,1,n,live);
    if(fclose(live)||bytes!=n||rename(next,preview)){
        fprintf(g->trace,"SCANOUT_IO_RETRY id=%u\n",m->seq);
        m->dirty=m->retry=1;
        return;
    }
    if(m->seq<96&&!g_getenv("R5_PANEL_STREAM")){
        g_autofree char *archive=g_strdup_printf("%s/%03u-%08x.raw",path,m->seq,m->surface);
        FILE *a=fopen(archive,"wb");
        if(a){
            if(fwrite(pixels,1,n,a)!=n)fprintf(g->trace,"SCANOUT_ARCHIVE_SHORT id=%u\n",m->seq);
            fclose(a);
        }
    }
    size_t got=n;
#else
    g_autofree char *name=g_strdup_printf("%s/%03u-%08x.raw",path,m->seq,m->surface);
    FILE *f=fopen(name,"wb");
    if(!f)return;
    size_t got=fwrite(pixels,1,n,f);
    fclose(f);
#endif
    if(got==n){
#ifndef R5_SPRITES
        g_autofree char *hash=g_compute_checksum_for_data(G_CHECKSUM_SHA256,pixels,n);
#else
        g_strlcpy(m->last,hash,sizeof(m->last));
#endif
        fprintf(g->trace,"READBACK id=%u draw=%u base=%08x width=%u height=%u stride=%u sha256=%s\n",
            m->seq++,m->draws,m->surface,m->width,m->height,m->stride,hash);
    }
}
#ifdef R5_SPRITES
#include "submit.inc"
#else
static int r5_render(void *opaque,R5Engine *e) {
    R5Gfx *g=opaque;
    R5Cmf *m=&g->cm;
    uint32_t op=e->pe[0xb10],target=e->pe[0xb12],wh=e->pe[0xb13];
    uint32_t width=(wh&0xffff)+1,height=(wh>>16)+1;
    uint32_t pads=e->pe[0xb14];
    fprintf(g->trace,"DRAW op=%08x target=%08x wh=%ux%u pads=%08x value=%08x src=%08x\n",
        op,target,width,height,pads,e->pe[0xb01],e->pe[0xb11]);
    if(op!=0xe1 || width!=640 || height!=480 || pads || (target&255) ||
       !r5_range(target,614400) || e->pe[0xb01] || e->pe[0xb11] ||
       (target<m->base+1024 && (uint64_t)target+614400>m->base))return 1;
    /* Only the observed clear to transparent 16-bit pixels. */
    static const uint8_t clear[614400];
    if(r5_bus_write(target,clear,sizeof clear))return 1;
    m->surface=target;m->width=m->stride=width;m->height=height;
    ++m->draws;
    r5_frame(g);
    return 0;
}
#endif
static void r5_door(R5Gfx *g,uint32_t increment){
    R5Cmf *m=&g->cm;
    unsigned idx=0x78/4;
    uint32_t q=g->regs[0x70/4];
    if(m->blocked || !increment)return;
    if(increment!=1 || g->regs[0x80/4]!=1 || g->regs[0x74/4]!=127 ||
       (q&63) || !r5_range(q,1024) || (m->base && m->base!=q)){
        m->blocked=1;
        fprintf(g->trace,"CMF_STOP invalid ring %08x\n",q);return;
    }
    m->base=q;
    g->regs[idx]++;
    uint32_t desc[2];
    if(r5_bus_read(q+m->head*8,desc,sizeof desc)){m->blocked=2;return;}
    uint32_t tag=le32_to_cpu(desc[0]),ptr=le32_to_cpu(desc[1]);
    unsigned n=r5_cmf_size(tag,ptr);
    if(m->completed<500)
        fprintf(g->trace,"SUBMIT slot=%u header=%08x ptr=%08x words=%u\n",m->head,tag,ptr,n);
    g_autofree uint32_t *cmd=g_new0(uint32_t,n);
    if(!n||r5_bus_read((uint64_t)ptr*4,cmd,4*n)){
        m->blocked=3;fprintf(g->trace,"CMF_STOP invalid descriptor\n");return;
    }
    for(unsigned i=0;i<n;++i)cmd[i]=le32_to_cpu(cmd[i]);
    unsigned bad=0;
#ifdef R5_SPRITES
    int rc=r5_macro(&g->engine,&m->clip,cmd,n,r5_paint,g,&bad);
    if(!rc&&m->dirty){
#ifdef R5_SCREEN
        /* The separated CMF sync packet comes after the last draw of
         * a batch. Never present the intermediate clear or every glyph. */
        if(n==3&&cmd[0]==0xe000&&cmd[1]==1&&cmd[2]==R5_PAD){
            r5_frame(g);
        }
#elif defined(R5_CAPTURE_BATCH)
        r5_plan_capture(g);
#else
        r5_frame(g);
        m->dirty=0;
#endif
    }
#else
    int rc=r5_cmf_pe(&g->engine,cmd,n,r5_render,g,&bad);
#endif
    if(m->completed<2 || rc){
        for(unsigned i=0;i<MIN(n,1024);++i)
            fprintf(g->trace,"PACKET %u %u %08x\n",m->head,i,cmd[i]);
    }
    if(rc){
        m->blocked=4;
        g->engine.pending=0;
#ifdef R5_SPRITES
        r5_draw_failure(g);
#endif
        fprintf(g->trace,"CMF_STOP error=%d at=%u word=%08x\n",rc,bad,cmd[bad]);return;
    }
    ++m->completed;
    m->head=(m->head+1)&127;
    g->regs[idx]--;
    if(m->completed<500)
        fprintf(g->trace,"CONSUMED count=%u draw=%u pending=%08x\n",m->completed,m->draws,g->engine.pending);
    if(g->engine.pending && !timer_pending(g->drain))
        timer_mod(g->drain,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000);
}
