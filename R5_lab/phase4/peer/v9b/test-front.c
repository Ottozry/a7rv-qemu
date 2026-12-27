/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <assert.h>
#include <stdbool.h>
typedef int MemTxResult;
typedef int *qemu_irq;
typedef int64_t QEMUTimer;
enum {MEMTX_OK,MEMTX_ERROR};
static int64_t ns;
static int64_t now9(void){return ns;}
static int64_t g_get_monotonic_time(void){return ns/1000;}
static void qemu_set_irq(int *i,int v){*i=v;}
static void timer_mod(QEMUTimer *t,int64_t v){*t=v;}
static void timer_del(QEMUTimer *t){*t=-1;}
#include <stdlib.h>
typedef int MemoryRegion,MachineState,DeviceState,MemTxAttrs;
typedef uint64_t hwaddr;
typedef struct {
    int (*read_with_attrs)(void*,hwaddr,uint64_t*,unsigned,int);
    int (*write_with_attrs)(void*,hwaddr,uint64_t,unsigned,int);
    int endianness;
    struct {unsigned min_access_size,max_access_size;} valid,impl;
} MemoryRegionOps;
enum {DEVICE_LITTLE_ENDIAN,QEMU_CLOCK_VIRTUAL};
#define G_N_ELEMENTS(a) (sizeof(a)/sizeof((a)[0]))
#define OBJECT(x) (x)
#define g_malloc0(n) calloc(1,n)
#define get_system_memory() 0
static int irq;
static int *qdev_get_gpio_in(DeviceState *d,int i){return &irq;}
static QEMUTimer *timer_new_ns(int c,void(*f)(void*),void*s){static int64_t t[4];static int n;assert(n<4);return &t[n++];}
static uint32_t extract32(uint32_t v,unsigned a,unsigned b){assert(a+b<=32&&b);return (v>>a)&(UINT32_MAX>>(32-b));}
static uint32_t deposit32(uint32_t v,unsigned a,unsigned b,uint32_t w){
    uint32_t mask=extract32(UINT32_MAX,0,b)<<a;
    return (v&~mask)|((w<<a)&mask);
}
static void memory_region_init_io(int*p,int *m,const MemoryRegionOps *ops,void *s,const char *name,unsigned n){*p=n;}
static MemoryRegion *dev[160];
static uint32_t start[160];
static unsigned count;
static void memory_region_add_subregion(int unused,uint32_t address,MemoryRegion *p){
    assert(count<G_N_ELEMENTS(dev));
    for(unsigned i=0;i<count;i++)assert(address+*p<=start[i]||start[i]+*dev[i]<=address);
    start[count]=address;dev[count++]=p;
}
#include "front.inc"
#define g_new0(t,n) calloc(n,sizeof(t))
#define BUS9(name,r,w) static const MemoryRegionOps name={.read_with_attrs=r,.write_with_attrs=w}
#include "seed.inc"
static FrontB *lookup(uint32_t a){
    for(unsigned i=0;i<count;i++)if(a-start[i]<(unsigned)*dev[i])return (FrontB *)dev[i];
    return NULL;
}
static bool write32(uint32_t addr,uint32_t value){
    FrontB *p=lookup(addr);
    return p&&front_write_b(p,addr-p->base,value,4,0)==MEMTX_OK;
}
static uint32_t read32(uint32_t addr){
    FrontB *p=lookup(addr);
    uint64_t v=0;
    assert(p&&front_read_b(p,addr-p->base,&v,4,0)==MEMTX_OK);
    return v;
}
int main(void)
{
    r5_front_b(NULL,NULL);
    for(unsigned b=0xf3c10000;b<=0xf3c30000;b+=65536){
        assert(write32(b,1)&&write32(b,0x100)&&write32(b+8,0x300));
        assert(write32(b+4,0x100)&&read32(b)==1&&read32(b+8)==0x300);
        assert(write32(b+12,0x100)&&read32(b+8)==0x200&&read32(b+12)==0);
        assert(write32(b+4,1)&&write32(b+12,0x200));
    }
    for(unsigned i=0;i<4;i++){
        unsigned a=0xf3487000+(i<<12);
        assert(!read32(a)&&write32(a,0xf0)&&read32(a)==0xf0);
        assert(write32(a,0)&&!write32(a+4,0));
        assert(write32(a+16,0xffff8001)&&read32(a+16)==0x3fff0001);
    }
    for(unsigned bank=0xf3c2;bank<=0xf3c3;bank++){
        for(unsigned k=0;k<65536;k+=4){
            if(!pipe_param_b(bank,k))continue;
            uint32_t a=(bank<<16)|k;
            unsigned expected=(k==0xab00 || k==0xabe8)?((k+7)&255):k+7;
            assert(write32(a,k+7)&&read32(a)==expected);
        }
    }
    assert(!write32(0xf3c3ab04,1)&&!write32(0xf3c3ab80,1));
    for(unsigned off=0xab80;off<=0xaba4;off+=4)
        assert(!read32(0xf3c30000+off)&&!write32(0xf3c30000+off,7));
    assert(!write32(0xf3c30810,1)&&write32(0xf3c30120,0x79));
    assert(write32(0xf3c30800,1)&&write32(0xf3c30a00,1));
    assert(write32(0xf3c30880,0x4f0003)&&write32(0xf3c30810,1));
    assert(write32(0xf3c30a10,1)&&write32(0xf3c30810,1));
    assert(*lookup(0xf3c30810)->pfr==0);
    assert(read32(0xf3c30810)==1&&read32(0xf3c30a10)==1);
    assert(write32(0xf3c30800,0)&&!read32(0xf3c30810));
    assert(write32(0xf3c30a00,0)&&!read32(0xf3c30a10));
    assert(write32(0xf3580008,0x80)&&read32(0xf3580008)==0x80);
    assert(write32(0xf3580384,1)&&write32(0xf3580400,1));
    assert(write32(0xf35805d4,1)&&read32(0xf35805d4)==1);
    assert(write32(0xf35805dc,1)&&read32(0xf35805dc)==1);
    assert(write32(0xf35805d4,0)&&!read32(0xf35805dc)&&!write32(0xf35805dc,1));
    assert(write32(0xf3582404,0x40000000)&&!read32(0xf3582404));
    assert(!write32(0xf3582480,1)&&!write32(0xf35805d0,1));
    assert(write32(0xf3580708,0x1800)&&write32(0xf358070c,0x800));
    assert(read32(0xf3580708)==0x1000&&read32(0xf3580384)==1);
    assert(write32(0xf3581500,1)&&write32(0xf3581510,1));
    assert(write32(0xf358155c,0xc70)&&!write32(0xf3581504,1));
    assert(read32(0xf3581510)==1&&write32(0xf3581500,0));
    assert(!read32(0xf3581510)&&read32(0xf358155c)==0xc70);
    r5_seed_b(NULL);
    for(unsigned i=0;i<2;i++){
        uint32_t lane=0xf3483000+i*0x2000;
        const unsigned port[]={0x604,0xa04,0xe04,0x204,0x304};
        for(unsigned j=0;j<G_N_ELEMENTS(port);j++)assert(write32(lane+port[j],1));
        assert(write32(lane+4,9)&&read32(lane+4)==9&&!write32(lane+4,6));
        assert(write32(lane+8,0x76543210)&&read32(lane+8)==0x76543210);
    }
    assert(!write32(0xf3c33004,9));
    assert(write32(0xf3c10108,0xfed)&&read32(0xf3c10108)==0xfed);
    assert(write32(0xf3c1010c,0x800)&&read32(0xf3c10108)==0x7ed);
    assert(write32(0xf3c14060,0x300)&&read32(0xf3c14060)==0x300);
    assert(!write32(0xf3c1401c,2));
    assert(!read32(0xf3c15860)&&!read32(0xf3c15898));
    assert(!write32(0xf3c15860,7)&&!write32(0xf3c3a700,7));
    for(unsigned base=0xf3c15900;base<0xf3c15c00;base+=0x100){
        for(unsigned i=0;i<0xf4;i+=4)assert(write32(base+i,base+i));
        assert(!write32(base+0xf4,1)&&read32(base+0xf0)==base+0xf0);
    }
    assert(write32(0xf5800d38,9)&&!write32(0xf5800d3c,9));
    assert(write32(0xf5800e1c,0xffffffff)&&read32(0xf5800e1c)==0xf000f);
    for(unsigned i=0;i<24;i++)assert(write32(0xf5800e20+i*4,i*32));
    assert(read32(0xf5800e7c)==23*32&&!write32(0xf5800ec8,1));
    assert(write32(0xf3c3d128,4)&&!write32(0xf3c3d12c,9));
    assert(write32(0xf3c3befc,1)&&!write32(0xf3c3bf00,1));
    for(unsigned i=0;i<12;i++)assert(write32(0xf3c3bc0c+4*i,i));
    for(unsigned i=0;i<23;i++){
        assert(write32(0xf3c3aa54+4*i,i));
        assert(write32(0xf3581a54+4*i,i));
    }
    assert(!write32(0xf3581ab4,1));
    for(unsigned a=0xf3580d00;a<=0xf3580f00;a+=256){
        assert(write32(a+0x20,a)&&write32(a+0x70,15)&&!write32(a+0x4c,1));
        assert(read32(a+0x20)==a);
    }
    assert(write32(0xf3581520,7)&&write32(0xf3581720,8)&&write32(0xf35819b8,9));
    assert(write32(0xf3c14024,1)&&write32(0xf3c14028,9));
    assert(read32(0xf3c14024)==1&&read32(0xf3c14028)==9);
    assert(write32(0xf3c10028,7)&&read32(0xf3c10028)==7);
    assert(write32(0xf3c10024,31)&&write32(0xf3c10014,8));
    assert(read32(0xf3c10014)==8&&!read32(0xf3c10068));
    assert(write32(0xf3c30b84,0x4000400)&&write32(0xf3c30b88,0x4000000));
    assert(write32(0xf3c30904,0x240)&&read32(0xf3c30b84)==0x4000400);
    assert(read32(0xf3c30b88)==0x4000000&&read32(0xf3c30904)==0x240);
    assert(!write32(0xf3c30b8c,1)&&!write32(0xf3c20b84,1));
    assert(write32(0xf3c3aa48,0x1555)&&read32(0xf3c3aa48)==0x1555);
    assert(write32(0xf3c3aa4c,0x78)&&!write32(0xf3c2aa48,1));
    assert(write32(0xf5800808,0x111)&&write32(0xf580080c,0x10));
    assert(read32(0xf5800808)==0x101&&!read32(0xf5800904));
    assert(write32(0xf580fffc,0x98765432)&&read32(0xf580fffc)==0x98765432);
    assert(front_lut_b.valid.max_access_size==8 && front_lut_b.impl.max_access_size==4);
    for(unsigned i=0;i<0x7fe0;i+=4)assert(write32(0xf5808000+i,0xffffffff));
    assert(read32(0xf580ffdc)==0xffffffff&&read32(0xf580ffe0)==0);
    assert(read32(0xf580fffc)==0x98765432);
    for(unsigned i=0;i<count;i++)free(dev[i]);
    printf("PASS %u non-overlapping windows, dual selectors, gates, head, routes, local RAM, no completion\n",count);
}
