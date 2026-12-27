/* SPDX-License-Identifier: GPL-2.0-only */
#define main front_other_main
#include "test-front.c"
#undef main
#define R5_SLVS_SELFTEST
#include "slvs.inc"
#include <string.h>
#define R5_RASTER_TEST
#define MEMTXATTRS_UNSPECIFIED 0
static uint8_t image[0x200000];
static int address_space_memory;
static int address_space_read(int *m,hwaddr a,int attrs,uint8_t *data,unsigned n)
{
    if(a<0xfe800000 || a+n>0xfea00000)return MEMTX_ERROR;
    memcpy(data,image+(a-0xfe800000),n);
    return MEMTX_OK;
}
static int address_space_write(int *m,hwaddr a,int attrs,uint8_t *data,unsigned n)
{
    if(a>=0xfe800000 && a+n<=0xfea00000){
        memcpy(image+(a-0xfe800000),data,n);
        return MEMTX_OK;
    }
    if(a<0xf8200000 || a+n>0xf8400000)return MEMTX_ERROR;
    memcpy(image+(a-0xf8200000),data,n);
    return MEMTX_OK;
}
#include "raster.inc"
#include "rc.inc"
int main(void)
{
    RcBankB dest={.base=0xf3c90000,.dst=true};
    uint64_t read=0;
    assert(!rc_write_b(&dest,8,0x600000,4,0));
    assert(!rc_write_b(&dest,12,0x600000,4,0));
    assert(!rc_read_b(&dest,8,&read,4,0)&&!read);
    assert(!rc_write_b(&dest,0x41ec,0x123456789abcdef0ULL,8,0));
    assert(!rc_read_b(&dest,0x41ec,&read,8,0)&&read==0x123456789abcdef0ULL);
    assert(rc_write_b(&dest,0x41f0,0,8,0)==MEMTX_ERROR);
    assert(rc_write_b(&dest,0x9004,0,4,0)==MEMTX_ERROR);
    puts("PASS RC destination gate pair and coefficient boundaries");
    r5_front_b(NULL,NULL);
    int64_t next=0,end=0;
    SlvsB l={0};
    RasterB s={.link=&l,.iif=capture_iif_b,.zpd=capture_zpd_b,.expose=&next,.end=&end};
    int line=0;
    s.zpd->zpd_irq=&line;
    int local=0;
    s.zpd->zpd_local=&local;
    assert(write32(0xf5800008,0x110)&&!local);
    s.zpd->arm=raster_edge_b;s.zpd->opaque=&s;
    uint32_t *w=s.iif->slots,*r=s.zpd->slots;
    w[0x1010/4]=0x10000;w[0x1b20/4]=0x2600059;w[0x1b30/4]=24;
    w[0x1b00/4]=w[0x1b10/4]=w[0x1f00/4]=w[0x1f10/4]=1;
    r[0x280/4]=3;r[0x298/4]=0xf8;r[0x2a0/4]=0x3023e0;
    r[0x2a4/4]=0x23e0;r[0x2ac/4]=56;
    r[0x908/4]=0x11;r[0xc00/4]=1;
    assert(write32(0xf5800c10,1)&&next>0&&!line);
    ns=next;zpd_start_b(&s);
    assert(!s.running&&!line);
    l.receiver[0x6f0/4]=1;l.receiver[0x6f4/4]=1;
    l.group[0].calibrated=true;l.group[0].started=1;
    l.group[0].reg[0]=0x8000;l.group[0].reg[0xfc/4]=1;
    l.group[0].reg[0x48/4]=0x50000200;
    memset(image,0xa5,sizeof image);
    s.iif->sgc.frames=10;
    zpd_start_b(&s);
    assert(s.running&&line&&end>ns&&image[0x1023e0]==0xa5);
    assert(write32(0xf5800904,1)&&!line);
    ns=end;zpd_finish_b(&s);
    assert(local&&line&&s.done==1&&read32(0xf5800904)==16);
    assert(write32(0xf5800904,16)&&!line);
    assert(local&&read32(0xf5800000)==16);
    assert(write32(0xf5800008,0)&&!local&&read32(0xf5800000)==16);
    assert(write32(0xf5800008,0x110)&&local);
    assert(write32(0xf5800000,0x100)&&local);
    assert(write32(0xf5800000,0x10)&&!local);
    assert(image[0x1023df]==0xa5&&image[0x1023e0+57*0x23e0]==0xa5);
    assert(image[0x1023e0]==(uint8_t)sample_b(0,0,10));
    r[0x280/4]=3;r[0x2a0/4]=0x3ff000;
    assert(!zpd_extent_b(&s));
    r[0x2a0/4]=0x3023e0;r[0x298/4]=0;
    assert(!zpd_extent_b(&s));
    r[0x298/4]=0xf8;
    assert(write32(0xf5800c10,1));zpd_start_b(&s);
    assert(s.running&&write32(0xf5800284,0x40000000));
    zpd_finish_b(&s);
    assert(s.done==1&&s.late==1&&!local);
    int64_t step=0;
    PigB pig={.sensor=&s,.step=&step,.irq=&line};
    const unsigned paths[]={0x50803,0x11803,0x1803,0x21803,0x1803,3};
    line=0;
    for(unsigned i=0;i<3;i++){
        FrontB *c=pig_ctrl_b[i];
        c->client=&pig;c->notify=pig_irq_b;
        c->slots[5]=12;c->slots[8]=1;c->slots[9]=1;
        for(unsigned j=0;j<2;j++){
            uint32_t *ch=pig_ports_b[i]->aif.channel[j?(i==1?4:5):(i?0:4)];
            unsigned k=2*i+j;
            ch[0]=paths[k];ch[9]=k==5?392:k<3?3184:3144;ch[11]=k==5?225:907;
        }
    }
    uint32_t *o=pig_ports_b[2]->aif.channel[5],*p=pig_ctrl_b[2]->slots;
    p[0x810/4]=p[0x800/4]=1;p[0xa34/4]=0x18700e1;
    o[6]=0x3fe;o[8]=0xcff000;
    assert(!pig_geometry_b(&pig));
    o[8]=0x9ae000;o[10]=2;
    w[0x1a00/4]=w[0x1e00/4]=1;w[0x1a20/4]=0x26e041e;w[0x1a30/4]=142;
    s.iif->arm=pig_arm_b;s.iif->opaque=&pig;
    assert(write32(0xf3481e10,1)&&!step);
    assert(write32(0xf3481a10,1)&&step>ns);
    memset(image,0xa5,sizeof image);
    for(unsigned i=0;i<6;i++){
        ns=step;pig_edge_b(&pig);
        if(!i){
            assert(!(o[0]&1)&&(o[1]>>31));
            /* Subsequent descriptor is for another buffer. */
            assert(write32(0xf3c324a0,0x980000));
            assert(write32(0xf3c32480,3));
        }
        unsigned reg=pig_ctrl_b[i%3]->base,flag=i<3?0x04000000:0x08000000;
        assert(read32(reg+0x68)==flag);
        if(i<3)assert(!line&&write32(reg+0x70,0xc000000));
        assert(line&&write32(reg+0x68,flag)&&!line);
    }
    assert(pig.done==1&&pig.hash&&image[0x1ae000]==sample_b(20,0,10)>>4);
    assert(image[0x1ae000+392]==0xa5&&image[0x1ae000+394]==sample_b(20,4,10)>>4);
    assert(!pig.next&&(o[0]&1)&&!(o[1]>>31)&&image[0x180000]==0xa5);
    puts("PASS active descriptor snapshot, next-arm survives previous completion");
    for(unsigned k=0;k<3;k++){
        AifB *a=&pig_ports_b[k]->aif;
        a->channel[k?0:4][0]|=1;
        a->channel[k==1?4:5][0]|=1;
        pig_ctrl_b[k]->slots[0x410/4]=1;
    }
    p[0x810/4]=p[0xa00/4]=p[0xa10/4]=1;
    uint32_t *ref=pig_ports_b[2]->aif.channel[2],prev=pig.hash;
    memcpy(ref,o,32*sizeof *ref);
    assert(!pig_geometry_b(&pig)); /* overlapping buffers */
    ref[8]=0x9ae000;
    s.iif->sgc.frames=11;
    assert(write32(0xf3481e10,1)&&write32(0xf3481a10,1));
    for(unsigned k=0;k<6;k++){
        ns=step;pig_edge_b(&pig);
        if(!k)assert(p[0x410/4]==0x10000 && !(ref[0]&1));
    }
    assert(pig.done==2 && pig.source_hash==prev && pig.hash!=pig.raw_hash && !p[0x410/4]);
    assert(image[0x180000]==(3*(sample_b(20,0,11)>>4)+image[0x1ae000]+2)/4);
    puts("PASS armed previous image readback, changed output, overlapping ranges rejected");
    uint32_t config[30]={0};
    tdl_live_b=config;
    assert(write32(0xf3c80268,0x321)&&write32(0xf3c8026c,0x123));
    assert(read32(0xf3c80268)==0x321&&read32(0xf3c8026c)==0x123);
    assert(!write32(0xf3c80280,1));
    config[2]=0x11;config[12]=3;config[13]=7;config[14]=8;
    config[21]=1;config[22]=4;config[23]=6;config[24]=2;
    uint32_t *in=tdl_ports_b->aif.channel[0],*left=tdl_ports_b->aif.channel[2];
    uint32_t *right=tdl_ports_b->aif.channel[3];
    in[0]=0x1803;in[9]=64;in[11]=2;
    left[0]=right[0]=3;left[6]=right[6]=0x3fe;
    left[8]=right[8]=0x821000;left[9]=32;right[9]=16;
    left[10]=right[10]=16;left[11]=right[11]=2;
    assert(!tdl_feed_b(7,64,3,0xfe980000,392,0,0,392,226));
    assert(in[0]&1);assert(!tdl_ports_b->aif.common[0]);
    right[8]=0x822000;
    assert(tdl_feed_b(7,64,3,0xfe980000,392,0,0,392,226));
    assert(read32(0xf3c80000)==0x1101);
    assert(write32(0xf3c80000,0x101)&&read32(0xf3c80000)==0x1000);
    assert(image[0x21000]==sample_b(8,0,7)>>4&&image[0x21020]==0xa5);
    assert(image[0x22000+32]==sample_b(48,1,7)>>4);
    assert(!(in[0]&1)&&!(left[0]&1)&&!(right[0]&1));
    puts("PASS TDLLV 3-port descriptor tail, overlap rejection, two slices, pitch, W1C");
    puts("PASS PIG CLV six ports, window bounds, 392x226 pitch padding, 3 masked starts and 3 ends");
    puts("PASS no link, gated start, 523488 bytes, bounds, W1C, abort, no false completion");
    return 0;
}
