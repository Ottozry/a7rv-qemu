/* SPDX-License-Identifier: GPL-2.0-or-later
 * Offline verification of the existing GPE macro interpreter against CP
 * packets. Compile from this directory with -I../../../menu and read a
 * complete run's exceptions.log from stdin. No VM, no drawing or writes.
 */
#define _CRT_SECURE_NO_WARNINGS
#define R5_SP
#define R5_SPRITES
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../../gfx/cm.h"

typedef struct {
    R5Engine engine;
    R5Clip clip;
    unsigned unit, last, draws;
} Scope;

static int observe_paint(void *opaque, const R5Paint *p, unsigned op)
{
    Scope *s=opaque;
    const R5Plane d=p->dst, t=p->src;
    printf("GPE%u list=%u op=%02x dst=%08x+%u,%u pitch=%u depth=%u "
           "src=%08x+%u,%u pitch=%u depth=%u wh=%ux%u mode=%u fac=%08x "
           "rgba=%08x\n",s->unit,s->last,op,d.addr,d.x,d.y,d.pitch,d.depth,
           t.addr,t.x,t.y,t.pitch,t.depth,p->width,p->height,p->mix.mode,
           p->mix.fac,p->rgba);
    ++s->draws;
    return 0;
}

int main(int argc, char **argv)
{
    static Scope lanes[2];
    char buf[8192];
    unsigned seen=0,partial=0;
    int prefix=argc==2 && !strcmp(argv[1],"--prefix");
    if(argc!=1 && !prefix){fprintf(stderr,"optional --prefix for #145 only\n");return 1;}
    while(fgets(buf,sizeof buf,stdin)){
        char *p=strstr(buf,"R5CP9 GPE");
        if(!p || !strstr(p," list="))continue;
        unsigned u,k,slot,tag,count;
        uint64_t addr;
        if(sscanf(p,"R5CP9 GPE%u list=%u slot=%u hdr=%x addr=%"SCNx64
                    " count=%u",&u,&k,&slot,&tag,&addr,&count)!=6 ||
           u>1 || count>128 || !count || (addr&3) ||
           addr<0x1000000 || addr>0x7ffffe00 ||
           (tag&0x3fffffff)+1!=count || k!=lanes[u].last+1 ||
           slot!=((k-1)&127) || !(p=strstr(p," words="))){
            fprintf(stderr,"bad or missing list header\n");return 1;
        }
        uint32_t words[128];
        size_t chars=strcspn(buf,"\r\n");
        p+=7;
        for(unsigned i=0;i<count;i++){
            char *end;
            unsigned long value=strtoul(p,&end,16);
            if(prefix && chars==340 && (*end=='\n' || *end=='\r') && i+1<count){
                /* #145 logger clipped lines at 340 chars. Use only complete
                 * PE triples, never append missing values or a fence. */
                unsigned n=(i+(end-p==8))/3*3;
                if(!n)return 2;
                if(n>i)words[i]=(uint32_t)value;
                for(unsigned j=0;j<n;j+=3){
                    if((words[j]&0xf000ffffu)!=0xe000 || words[j+2]!=R5_PAD ||
                       !(words[j]>>16))return 2;
                }
                printf("GPE%u list=%u prefix=%u/%u words\n",u,k,n,count);
                count=n;
                ++partial;
                memset(&lanes[u].engine,0,sizeof lanes[u].engine);
                memset(&lanes[u].clip,0,sizeof lanes[u].clip);
                break;
            }
            if(end-p!=8 || (i+1<count ? *end!=',' : !strchr("\r\n",*end))){
                fprintf(stderr,"bad command data\n");return 2;
            }
            words[i]=(uint32_t)value;
            p=end+1;
        }
        Scope *s=&lanes[u];
        s->unit=u;
        s->last=k;
        unsigned bad=0;
        int rc=r5_macro(&s->engine,&s->clip,words,count,observe_paint,s,&bad);
        if(rc){
            fprintf(stderr,"GPE%u list=%u rc=%d at %u word=%08x\n",u,k,rc,bad,words[bad]);
            return 3;
        }
        if(s->engine.pending){
            printf("GPE%u list=%u pending=%08x (offline only)\n",u,k,s->engine.pending);
            s->engine.pending=0;
        }
        ++seen;
    }
    if(!seen || ferror(stdin)){fprintf(stderr,"no complete command archive\n");return 4;}
    if(partial){
        printf("macros=%u partial=%u draws=%u,%u INCOMPLETE (prefix decode only)\n",
               seen,partial,lanes[0].draws,lanes[1].draws);
        return 5;
    }
    printf("macros=%u draws=%u,%u PE_sync=%u,%u PASS (decode only)\n",seen,
           lanes[0].draws,lanes[1].draws,lanes[0].engine.syncs,lanes[1].engine.syncs);
    return 0;
}
