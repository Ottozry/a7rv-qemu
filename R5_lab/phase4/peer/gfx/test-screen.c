/* SPDX-License-Identifier: GPL-2.0-or-later
 * A7RV patch corner stride and clipping regressions, entirely synthetic. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define R5_SP 1
#define R5_SPRITES 1
#define R5_SCREEN 1
#include "cm.h"

#define RAM 0x10500000U
#define OUT (RAM+8192)
static unsigned char arena[16384];
static unsigned emits;
static int pixels(void *ctx,uint32_t a,void *buf,size_t n,int wr){
    assert(ctx==arena);
    assert(a>=RAM && (uint64_t)a+n<=RAM+sizeof arena);
    if(wr)memcpy(arena+a-RAM,buf,n);
    else memcpy(buf,arena+a-RAM,n);
    return 0;
}
static int accept(void *ctx,const R5Paint *p,unsigned op){
    assert(op==1||op==3||op==0x10);
    assert(p->dst.depth==2&&p->src.depth==2);
    ++emits;
    return r5_raster(p,pixels,ctx);
}
static void blit(void){
    /* Geometry from the top left 6x6 corner of an 80-pitch menu texture.
     * A width of 6 uses 12 bytes. There must be no change in row 6. */
    uint32_t words[]={0x0b01e000,0,R5_PAD,0x0b10e000,1,R5_PAD,
        0x0b11e000,RAM,R5_PAD,0x0b12e000,OUT,R5_PAD,0x0b13e000,0x00050005,R5_PAD,
        0x0b14e000,0x004a002a,R5_PAD,0x0b00e000,1,R5_PAD,0xe000,1,R5_PAD};
    R5Engine engine={0};
    R5Clip clip={0};
    unsigned bad;
    memset(arena,0xcc,sizeof arena);
    for(int y=0;y<6;y++)memset(arena+y*96,0x10+y,12);
    unsigned count=sizeof words/sizeof words[0];
    assert(!r5_macro(&engine,&clip,words,count,accept,arena,&bad));
    assert(emits==1 && engine.pending==R5_PE_BIT);
    for(unsigned i=0;i<8192;i++){
        unsigned x=i%160,y=i/160;
        assert(arena[8192+i]==(x<12 && y<6?0x10+y:0xcc));
    }
    engine.pending=0;
    assert(r5_macro(&engine,&clip,words,count-2,accept,arena,&bad));
    assert(!engine.pending && emits==1);
    uint32_t invalid[]={0x4000,0};
    assert(r5_macro(&engine,&clip,invalid,2,accept,arena,&bad));
    assert(!engine.pending);
    R5Mix darker={.mode=1,.fac=0x000c0001,.c8=0x898989ff};
    assert(r5_mix_supported(darker));
    assert(r5_mix(darker,0xffffff77,0x11223344)==0x89898977);
    assert(r5_mix(darker,0x000000ff,0xffffffff)==0xff);
    darker.fac=0x000c0101;
    assert(!r5_mix_supported(darker));
}
static void clipped(void){
    R5Engine e={0};
    e.pe[32]=OUT;
    e.pe[33]=(16<<16)|0x14;
    e.pe[0x461]=1;e.pe[0x462]=RAM;
    e.pe[0x463]=16;e.pe[0x464]=0x14;
    e.sp[3]=(1<<16)|2;e.sp[4]=(3<<16)|4;
    R5Clip c={.set=24};
    unsigned bad;
    unsigned words[]={0x1000,0,0x00070007,0};
    memset(arena,0,sizeof arena);
    for(int i=0;i<16*16;i++)r5_put(arena+2*i,2,r5_unpack16(i+1));
    assert(!r5_macro(&e,&c,words,4,accept,arena,&bad));
    for(int j=0;j<16;j++)for(int i=0;i<16;i++){
        unsigned off=j*16+i;
        unsigned c16=r5_pack16(r5_unpack(arena+8192+off*2,2));
        assert(c16==((i>=2&&i<=4&&j>=1&&j<=3)?off+1:0));
    }
    assert(r5_nearest(-4096,2048,0,2)==0);
    assert(r5_nearest(2048,2048,2,2)==1);
    assert(!r5_region(0x10000000,32,1)&&!r5_region(0x40000000,32,1));
    assert(!r5_region(0x10fffffe,4,1)&&!r5_region(0x3ffffffe,4,1));
    assert(r5_region(0x39c16100,614400,1));
    assert(r5_region(0x3b9a8100,614400,1));
    assert(!r5_plane_ok((R5Plane){.addr=RAM,.pitch=20,.depth=2},1,0,20,1,1));
}
int main(void){
    blit();clipped();
    puts("PASS R5 16-bit corner blits, darker, clip, bounded writes, CMF completion");
    return 0;
}
