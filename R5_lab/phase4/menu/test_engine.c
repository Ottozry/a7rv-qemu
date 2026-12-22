/* Host-only tests of the two command queues. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define R5_SP 1
#include "pe.h"
static void pe_sync(R5Engine *e) {
    r5_cword(e,0x48000001);
    r5_cword(e,1);
    if (!e->compact) r5_cword(e,R5_PAD);
}
static void tests(void) {
    R5Engine e={0};
    r5_cword(&e,0x48022001); r5_cword(&e,7); r5_engine_drain(&e);
    assert(!e.pe[0x22] && !r5_level(&e));
    r5_cword(&e,R5_PAD);
    assert(e.pe[0x22]==7 && !e.pending && !e.status);
    pe_sync(&e);
    assert(!e.status && e.pending==R5_PE_BIT);
    r5_engine_drain(&e); assert(e.status==R5_PE_BIT && !r5_level(&e));
    e.enable=R5_PE_BIT; assert(r5_level(&e));
    e.status&=~R5_PE_BIT; assert(!r5_level(&e));
    r5_sword(&e,0x1b000);r5_sword(&e,0x1fff1fff);r5_sword(&e,R5_PAD);
    r5_engine_drain(&e);assert(e.sp[1]==0x1fff1fff && !e.status);
    r5_sword(&e,0xd000);r5_engine_drain(&e);assert(!e.status);
    r5_sword(&e,R5_PAD);r5_engine_drain(&e);
    assert(e.status==R5_SP_BIT && !r5_level(&e));
    e.enable=R5_SP_BIT;assert(r5_level(&e));
    memset(&e,0,sizeof(e)); e.compact=1;pe_sync(&e);r5_engine_drain(&e);
    assert(e.status==R5_PE_BIT && e.committed==1);
    memset(&e,0,sizeof(e)); r5_cword(&e,0x48000002);pe_sync(&e);r5_engine_drain(&e);
    assert(e.fault==1 && !e.status);
    memset(&e,0,sizeof(e));r5_cword(&e,0x48000001);r5_cword(&e,1);r5_cword(&e,2);
    r5_engine_drain(&e);assert(e.fault==2 && !e.status && !e.syncs);
    memset(&e,0,sizeof(e));r5_sword(&e,0xd000);r5_sword(&e,R5_PAD);r5_engine_drain(&e);
    assert(e.fault==4 && !e.status);
}
static void replay(char *path) {
    FILE *f=fopen(path,"r");assert(f);
    char line[250];
    R5Engine e={0};
    unsigned addr,size,v,packets=0,assertions=0;
    while (fgets(line,sizeof(line),f)) {
        if (sscanf(line,"W %x %u %x",&addr,&size,&v)==3) {
            assert(size==4);
            if (!addr) {r5_cword(&e,v); packets++;}
            if (addr==0x60) r5_sword(&e,v);
            if (addr==0x18) e.compact=(v==6);
            if (addr==0x0c) e.enable=v;
            if (addr==0x10) e.status&=~v;
            r5_engine_drain(&e);
        } else if (!strncmp(line,"IRQ 1 ",6)) {
            assert(r5_level(&e));assertions++;
        } else if (!strncmp(line,"IRQ 0 ",6)) assert(!r5_level(&e));
    }
    fclose(f);
    assert(!e.fault && !e.phase && !e.sphase && !e.status);
    assert(e.committed==78 && e.swrites==7 && e.syncs==3 && e.ssyncs==8);
    assert(packets==229 && assertions==10);
    printf("OK %s PE=%u SP=%u IRQ=%u\n",path,e.committed,e.swrites,assertions);
}
int main(int argc,char **argv) {
    tests();puts("OK command, framing, drain, IRQ gating and malformed-input tests");
    for (int i=1;i<argc;i++) replay(argv[i]);
    return 0;
}
