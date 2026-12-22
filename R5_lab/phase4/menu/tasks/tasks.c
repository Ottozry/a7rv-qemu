/* Read-only im.elf scheduler and device metadata in the disposable R5 guest.
 * No process control, memory access, raw map printing or device opens. */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

typedef unsigned long long num;
enum { MAX_THREADS=2048, MAX_ROWS=18, MAX_DEV=64, MAX_NAME=48 };
enum group { GPE, APP, MENU, INPUT, DISPLAY, GRAPHICS, MSG, BT, OTHER, NG };
static const char *labels[NG]={"gpe","app","menu","input","display","gfx","msg","bt","other"};
struct task {
    unsigned id;
    unsigned ctx_valid;
    char name[17], state, wait[34];
    num start,cpu,vcs,ics;
};
struct sample {
    int count,skipped,over;
    num at,elapsed;
    struct task t[MAX_THREADS];
};
struct delta {
    struct task *a,*b;
    num ticks;
    enum group group;
    int shown;
};
static struct sample before,after;
static struct delta paired[MAX_THREADS];
static char root[48];

static num millis(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) return 0;
    return (num)t.tv_sec*1000+t.tv_nsec/1000000;
}
static int number(const char *s,num *out) {
    num value=0;
    if (!s || *s<'0' || *s>'9') return 0;
    while (*s>='0' && *s<='9') {
        unsigned d=(unsigned)(*s++-'0');
        if (value>(ULLONG_MAX-d)/10) return 0;
        value=value*10+d;
    }
    if (*s && *s!='\n') return 0;
    *out=value; return 1;
}
static void clean(char *text) {
    for (;*text;text++) {
        char c=*text;
        if (!((c>='a'&&c<='z') || (c>='A'&&c<='Z') || (c>='0'&&c<='9') || strchr("_./-+",c))) *text='_';
    }
}
static int same_app(void) {
    char path[88],dest[160];
    snprintf(path,sizeof path,"%s/exe",root);
    ssize_t n=readlink(path,dest,sizeof dest-1);
    if (n<1 || n>=(ssize_t)sizeof dest-1) return 0;
    dest[n]=0;
    const char *base=strrchr(dest,'/');
    return base && !strcmp(base,"/im.elf");
}
static int parse_stat(char *s,struct task *task) {
    char *l=strchr(s,'('),*r=strrchr(s,')');
    if (!l || !r || l>=r || r-l>17 || r[1]!=' ' || !r[2] || r[3]!=' ') return 0;
    memcpy(task->name,l+1,(size_t)(r-l-1)); task->name[r-l-1]=0;
    clean(task->name); task->state=r[2];
    char *save=NULL,*word=strtok_r(r+4," \n",&save);
    num user=0,sys=0;
    for (int i=4;i<=22;i++,word=strtok_r(NULL," \n",&save)) {
        if (!word) return 0;
        if (i==14 && !number(word,&user)) return 0;
        if (i==15 && !number(word,&sys)) return 0;
        if (i==22 && !number(word,&task->start)) return 0;
    }
    task->cpu=user+sys;
    return 1;
}
static int read_task(unsigned id,struct task *task) {
    char path[96],buf[1024];
    task->id=id;
    snprintf(path,sizeof path,"%s/task/%u/stat",root,id);
    FILE *f=fopen(path,"r");
    if (!f) return 0;
    int ok=fgets(buf,sizeof buf,f) && parse_stat(buf,task);
    fclose(f);
    if (!ok) return 0;
    snprintf(path,sizeof path,"%s/task/%u/wchan",root,id);
    f=fopen(path,"r");
    if (!f || !fgets(task->wait,sizeof task->wait,f)) strcpy(task->wait,"?");
    if (f) fclose(f);
    task->wait[strcspn(task->wait,"\r\n")]=0;
    clean(task->wait);
    snprintf(path,sizeof path,"%s/task/%u/status",root,id);
    f=fopen(path,"r");
    if (f) {
        const char *keys[]={"voluntary_ctxt_switches:","nonvoluntary_ctxt_switches:"};
        while (fgets(buf,sizeof buf,f)) {
            for (int k=0;k<2;k++) {
                size_t n=strlen(keys[k]);
                if (!strncmp(buf,keys[k],n) && number(buf+n+strspn(buf+n," \t"),k?&task->ics:&task->vcs))
                    task->ctx_valid|=1u<<k;
            }
        }
        fclose(f);
    }
    return 1;
}
static int sample(struct sample *s) {
    char path[96];
    if (!same_app()) return 0;
    snprintf(path,sizeof path,"%s/task",root);
    DIR *dir=opendir(path);
    if (!dir) return 0;
    num begin=millis();
    struct dirent *e;
    while ((e=readdir(dir))) {
        num id;
        if (!number(e->d_name,&id) || id>INT_MAX || !id) continue;
        if (s->count==MAX_THREADS) { s->over++; continue; }
        struct task *t=&s->t[s->count];
        memset(t,0,sizeof *t);
        if (read_task((unsigned)id,t)) s->count++;
        else s->skipped++;
    }
    closedir(dir);
    s->elapsed=millis()-begin;
    s->at=begin+s->elapsed/2;
    return s->count>0 && same_app();
}

static enum group classify(const char *name) {
    static const char *const hints[OTHER][12]={
        {"gpe"},
        {"appfw","appmain","application","im.elf"},
        {"menu","dialog","widget","gui","screen"},
        {"key","input","touch","dial","button","lever","panelkey","jog","switch"},
        {"display","disp","osd","lcd","hdmi","output","evf","panel","viewfinder","monitor"},
        {"gfx","grm","graph","render","draw","font","blit","canvas","layer","compos","framebuf"},
        {"message","msg","ipc","event","evt","notify","queue","mail","dispatch","mbox"},
        {"bluetooth","btcore","btif","ble_"}
    };
    for (int g=0;g<OTHER;g++) for (int k=0;hints[g][k];k++)
        if (strcasestr(name,hints[g][k])) return (enum group)g;
    return OTHER;
}
static int compare(const void *x,const void *y) {
    const struct delta *a=x,*b=y;
    if (a->ticks!=b->ticks) return a->ticks>b->ticks?-1:1;
    return (a->b->id>b->b->id)-(a->b->id<b->b->id);
}
static int row(struct delta *d) {
    if (d->shown) return 0;
    struct task *a=d->a,*b=d->b;
    d->shown=1;
    char ctx[56]="?/?";
    if (a->ctx_valid==3 && b->ctx_valid==3 && b->vcs>=a->vcs && b->ics>=a->ics)
        snprintf(ctx,sizeof ctx,"%llu/%llu",b->vcs-a->vcs,b->ics-a->ics);
    printf("R5_TS_ROW tid=%u g=%s name=%s s=%c>%c cpu=%llu>%llu d=%llu cs=%s w=%s>%s\n",
           b->id,labels[d->group],b->name,a->state,b->state,a->cpu,b->cpu,d->ticks,ctx,a->wait,b->wait);
    return 1;
}
static int report(void) {
    int n=0,seen[NG]={0},active[NG]={0},unknown=0,renamed=0;
    num ticks[NG]={0},all=0;
    for (int j=0;j<after.count;j++) {
        struct task *b=&after.t[j];
        for (int i=0;i<before.count;i++) {
            struct task *a=&before.t[i];
            if (a->id!=b->id || a->start!=b->start || b->cpu<a->cpu) continue;
            enum group g=classify(b->name);
            num dt=b->cpu-a->cpu;
            paired[n++]=(struct delta){a,b,dt,g,0};
            seen[g]++;active[g]+=(dt>0);ticks[g]+=dt; all+=dt;
            unknown+=(a->ctx_valid!=3 || b->ctx_valid!=3);
            renamed+=strcmp(a->name,b->name)!=0;
            break;
        }
    }
    printf("R5_TS_TOTAL n=%d/%d paired=%d skip=%d/%d cap=%d/%d rename=%d no_cs=%d ms=%llu scan=%llu/%llu hz=%ld d=%llu non_gpe=%llu\n",
           before.count,after.count,n,before.skipped,after.skipped,before.over,after.over,renamed,unknown,
           after.at-before.at,before.elapsed,after.elapsed,sysconf(_SC_CLK_TCK),all,all-ticks[GPE]);
    if (!n) return 0;
    qsort(paired,(size_t)n,sizeof *paired,compare);
    int printed=0;
    for (int g=0;g<NG;g++) if (seen[g])
        printf("R5_TS_GROUP g=%s n=%d active=%d d=%llu\n",labels[g],seen[g],active[g],ticks[g]);
    for (int i=0,top=0;i<n && top<7;i++) {
        if (paired[i].group==GPE || !paired[i].ticks) continue;
        printed+=row(&paired[i]); top++;
    }
    for (int g=0;g<OTHER;g++) {
        for (int i=0;i<n;i++) if ((int)paired[i].group==g) {
            printed+=row(&paired[i]);break;
        }
    }
    for (int i=0;i<n && printed<MAX_ROWS;i++) if (paired[i].group!=OTHER) printed+=row(&paired[i]);
    printf("R5_TS_ROWS printed=%d omitted=%d\n",printed,n-printed);
    return 1;
}

static struct dev { char name[MAX_NAME]; unsigned fds,maps; } devs[MAX_DEV];
static int used,dropped;
static void device(char *target,int mapped) {
    if (strncmp(target,"/dev/",5) || !strncmp(target,"/dev/shm/",9)) return;
    target+=5;
    target[strcspn(target," \t\r\n")]=0;
    if (!target[0] || strlen(target)>=MAX_NAME) { dropped++; return; }
    clean(target);
    int i=0;
    for (;i<used;i++) if (!strcmp(devs[i].name,target)) break;
    if (i==used) {
        if (used==MAX_DEV) { dropped++; return; }
        strcpy(devs[used++].name,target);
    }
    if (mapped) devs[i].maps++; else devs[i].fds++;
}
static void devices(void) {
    char path[112],buf[1024];
    snprintf(path,sizeof path,"%s/fd",root);
    DIR *dir=opendir(path);
    int fdok=(dir!=NULL);
    if (dir) {
        struct dirent *e;
        while ((e=readdir(dir))) {
            num id;
            if (!number(e->d_name,&id) || id>INT_MAX) continue;
            snprintf(path,sizeof path,"%s/fd/%u",root,(unsigned)id);
            ssize_t len=readlink(path,buf,sizeof buf-1);
            if (len>0 && len<(ssize_t)sizeof buf-1) {buf[len]=0;device(buf,0);}
        }
        closedir(dir);
    }
    snprintf(path,sizeof path,"%s/maps",root);
    FILE *f=fopen(path,"r");
    int mapok=f!=NULL;
    if (f) {
        while (fgets(buf,sizeof buf,f)) {
            char *name=strchr(buf,'/');
            if (name) device(name,1);
        }
        fclose(f);
    }
    printf("R5_TS_DEVICES fd_ok=%d maps_ok=%d n=%d omit=%d format=name:fd/maps\n",fdok,mapok,used,dropped);
    char line[177]="";
    for (int i=0;i<used;i++) {
        char token[80];
        snprintf(token,sizeof token," %.47s:%u/%u",devs[i].name,devs[i].fds,devs[i].maps);
        if (strlen(line)+strlen(token)>=sizeof line) {printf("R5_TS_DEV%s\n",line);line[0]=0;}
        strcat(line,token);
    }
    if (line[0]) printf("R5_TS_DEV%s\n",line);
}
static int run(int argc,char **argv) {
    num pid=0,seconds=2;
    if ((argc!=2 && argc!=3) || !number(argv[1],&pid) || pid<2 || pid>INT_MAX ||
        (argc==3 && (!number(argv[2],&seconds) || seconds<1 || seconds>5))) return 64;
    snprintf(root,sizeof root,"/proc/%u",(unsigned)pid);
    if (access("/simulation/tasks",X_OK) || !sample(&before)) {puts("R5_TS_SKIP first");return 2;}
    unsigned delay=(unsigned)seconds;
    while (delay) delay=sleep(delay);
    if (!sample(&after)) {puts("R5_TS_SKIP second");return 3;}
    int ok=report();
    if (same_app()) devices();
    puts("R5_TS_END");
    return ok?0:4;
}
#ifndef UNIT_TEST
#if !defined(__aarch64__)
#error use only the isolated AArch64 guest
#endif
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack) {
    __libc_start_main(run,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
#endif
