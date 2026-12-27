/* SPDX-License-Identifier: GPL-2.0-only
 * Fields clocked by MTG -> slot 24. Real AIF reads, no GIC bit inferred
 * from host state, no caller on the input side. Only the cold 4.00
 * format is understood. Store tightly packed unconverted active bytes.
 */
typedef struct {
    uint8_t *raw;
    unsigned jobs,changed,fail;
    uint32_t previous;
} VphReaderC;
static VphReaderC readers_c[2];
#include "lcd-path.h"
static void lcd_field_c(uint64_t field,bool fresh)
{
    static uint8_t rgb[LCD_C_LEN];
    static unsigned kind,segment,count,pictures,skip;
    DsiB *link=lcd_dsi_c;
    VphReaderC *v=readers_c,*a=v+1;
    if(!link || !link->visible || !link->awake || !(link->r[1]&1) ||
       (link->r[0x34/4]&1) || link->r[0x3c/4]!=LCD_C_W ||
       link->r[0x60/4]!=LCD_C_H || !a->jobs || !lcd_config_c)return;
    const uint32_t *r=lcd_config_c->reg;
    if(!lcd_mode_c(r,fresh)){
        if(++skip<=4)fprintf(stderr,"R5CP9 LCD pending live=%u in=%x dim=%x,%x step=%x,%x out=%x,%x\n",
            fresh,r[0xe220/4],r[0xe228/4],r[0xe22c/4],r[0xe118/4],r[0xe11c/4],r[0xe230/4],r[0xe234/4]);
        return;
    }
    unsigned open=lcd_rgb_c(rgb,a->raw,fresh?v->raw:NULL,r);
    unsigned mode=fresh?(open?2:3):1;
    if(kind!=mode){kind=mode;segment++;count=0;}
    count++;
    pictures++;
    /* Preserve the light pulse, switch, settings and return, then sample
     * the sink sparsely. All scans keep independent field/hash records. */
    bool keep=segment<=12 && (mode==2?(count<=96 || !(count%60)):
                             mode==3?count<=52:count<=3);
    uint32_t hash=mix_stamp_c(2166136261u,rgb,sizeof rgb);
    /* Stills of the actual DSI sink. Publish a latest frame atomically. */
    char path[64];
    for(unsigned k=0;k<=(unsigned)keep;k++){
        snprintf(path,sizeof path,"lcd-%06u.bin",k?pictures:0);
        FILE *f=fopen("lcd.part","wb");
        if(!f){error_report("R5CP9 LCD file");break;}
        bool ok=fwrite(rgb,1,sizeof rgb,f)==sizeof rgb;
        if(fclose(f) || !ok || rename("lcd.part",path)){
            error_report("R5CP9 LCD storage");break;
        }
    }
    fprintf(stderr,"R5CP9 LCD field=%"PRIu64" n=%u live=%u open=%u r4=%08x r5=%08x rgb=%08x saved=%u time=%"PRId64" host_us=%"PRId64"\n",
         field,pictures,fresh,open,fresh?v->previous:0,a->previous,hash,keep,now9(),g_get_monotonic_time());
}
static bool scan_read_c(unsigned i,uint32_t *d,uint64_t field,VphReaderC *r)
{
    MixPlaneC p;
    if(!mix_plane_c(d,true,&p)){
        /* The OSD pool is upper SRAM. Video can use either bank. */
        if(i!=4 || d[0]!=3 || d[3] || d[5] || d[9]!=1568 ||
           d[10]!=32 || d[11]!=903)return false;
        uint64_t addr=((uint64_t)d[6]<<24)+d[8];
        uint32_t phys;
        if(!live_range_c(addr,addr+1600u*904u,&phys))return false;
        p=(MixPlaneC){phys,d[9],d[9]+d[10],d[11]+1};
    }
    if(i==4?(p.bytes!=1568 || p.pitch!=1600 || p.rows!=904):
            (p.bytes!=1280 || p.pitch!=1280 || p.rows!=480))return false;
    size_t len=p.bytes*p.rows;
    if(!r->raw)r->raw=g_malloc(len);
    uint32_t hash=2166136261u;
    for(unsigned y=0;y<p.rows;y++){
        uint8_t *line=r->raw+y*p.bytes;
        if(address_space_read(&address_space_memory,p.addr+y*p.pitch,
                   MEMTXATTRS_UNSPECIFIED,line,p.bytes)!=MEMTX_OK)return false;
        hash=mix_stamp_c(hash,line,p.bytes);
    }
    d[0]&=~1u;
    bool changed=!r->jobs || hash!=r->previous;
    r->jobs++;
    if(changed){
        r->previous=hash;
        r->changed++;
        char path[64];
        snprintf(path,sizeof path,"scan-%u-%03u.bin",i,r->changed<=6?r->changed:0);
        FILE *f=fopen(path,"wb");
        if(!f || fwrite(r->raw,1,len,f)!=len)error_report("R5CP9 capture error %s",path);
        if(f)fclose(f);
    }
    if(changed || i==4 || r->jobs<=30 || !(r->jobs&(r->jobs-1)))
        fprintf(stderr,"R5CP9 SCAN i=%u n=%u rev=%u field=%"PRIu64" src=%"PRIx64" bytes=%u pitch=%u rows=%u hash=%08x time=%"PRId64" host_us=%"PRId64"\n",
          i,r->jobs,r->changed,field,p.addr,p.bytes,p.pitch,p.rows,hash,now9(),g_get_monotonic_time());
    return true;
}
static void panel_due_c(void *opaque)
{
    PanelPortC *p=opaque;
    uint64_t frame=p->latched.field;
    if(!p->mtg || !panel_delay_ns_c(p->mtg)){p->latched.pending=0;return;}
    unsigned before=readers_c[0].jobs,ui=readers_c[1].jobs;
    for(unsigned i=4;i<=5;i++){
        uint32_t *d=p->regs.channel[i];
        VphReaderC *r=readers_c+i-4;
        if(!(p->latched.pending&(1u<<(i-4))))continue;
        if(!panel_same_c(&p->latched,i-4,d,p->generation[i-4])){
            if(++p->canceled<=8)
                fprintf(stderr,"R5CP9 VPH canceled i=%u field=%"PRIu64" old=%u now=%u time=%"PRId64"\n",
                        i,frame,p->latched.arm[i-4],p->generation[i-4],now9());
            continue;
        }
        if(!scan_read_c(i,d,frame,r) && ++r->fail<=3)
            fprintf(stderr,"R5CP9 SCAN blocked i=%u ctrl=%x src=%x:%x size=%x,%x,%x\n",
                    i,d[0],d[6],d[8],d[9],d[10],d[11]);
    }
    p->latched.pending=0;
    if(readers_c[1].jobs!=ui || readers_c[0].jobs!=before)
        lcd_field_c(frame,readers_c[0].jobs!=before);
}
static void panel_queue_c(uint64_t frame,const uint32_t *mtg)
{
    PanelPortC *p=panel_ports_c[0];
    if(!p || !p->scan)return;
    uint64_t delay=panel_delay_ns_c(mtg);
    if(p->latched.pending){
        timer_del(p->scan);
        p->latched.pending=0;
        fprintf(stderr,"R5CP9 VPH rollover field=%"PRIu64"\n",frame);
    }
    if(!delay)return;
    p->mtg=mtg;
    p->latched.field=frame;
    for(unsigned i=0;i<2;i++)
        panel_capture_c(&p->latched,i,p->regs.channel[4+i],p->generation[i]);
    if(!p->latched.pending)return;
    if(frame<200 || frame%120==0)fprintf(stderr,
        "R5CP9 VPH latch field=%"PRIu64" lanes=%x delay=%"PRIu64" time=%"PRId64"\n",
        frame,p->latched.pending,delay,now9());
    timer_mod(p->scan,now9()+delay);
}
