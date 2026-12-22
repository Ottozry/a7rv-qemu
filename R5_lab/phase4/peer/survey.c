/* The only sampled process is the stock im.elf. Match its sleeping tasks to
   virtual CPU observations without copying syscall arguments to the host. */
#define UNIT_TEST 1
#define run old_sample
#include "../menu/tasks/tasks.c"
#undef run
static uint32_t current_token(unsigned tid){
    char path[104],line[384],*last=NULL,*word=NULL,*save=NULL;
    snprintf(path,sizeof(path),"%s/task/%u/syscall",root,tid);
    FILE *f=fopen(path,"r");
    if(!f)return 0;
    int ok=fgets(line,sizeof line,f)!=NULL;
    fclose(f);
    if(!ok)return 0;
    unsigned n=0;
    for(char *s=strtok_r(line," \n",&save);s;s=strtok_r(NULL," \n",&save)){
        last=word;word=s;n++;
    }
    if(n!=9||!last||strncmp(last,"0x",2))return 0;
    uint64_t v=0;
    for(char *s=last+2;*s;s++){
        if(*s>='0'&&*s<='9')v=v*16+(*s-'0');
        else if(*s>='a'&&*s<='f')v=v*16+(*s-'a'+10);
        else return 0;
    }
    return (uint32_t)((v>>4)*2654435761U);
}
static int observe_tasks(int argc,char **argv){
    (void)old_sample;
    num pid=0;
    if(argc!=2||!number(argv[1],&pid)||pid<2||pid>INT_MAX)return 1;
    snprintf(root,sizeof root,"/proc/%u",(unsigned)pid);
    if(access("/simulation/tasks",X_OK)||!sample(&before)||!same_app())return 2;
    char path[96],line[512];
    snprintf(path,sizeof path,"%s/maps",root);
    FILE *f=fopen(path,"r");
    if(!f)return 3;
    while(fgets(line,sizeof(line),f)){
        char *perm=strstr(line," r-xp "),*base=strrchr(line,'/');
        if(!perm||!base||base<=perm)continue;
        base[strcspn(base,"\n\r")]=0;*perm=0;
        printf("R5_EXE %s %.8s %s\n",line,perm+6,base+1);
    }
    fclose(f);
    int matched=0;
    for(int i=0;i<before.count;i++){
        const struct task *t=&before.t[i];
        uint32_t key=current_token(t->id);
        if(key)matched++;
        printf("R5_SLEEP %u %08x %s %s\n",t->id,key,t->wait,t->name);
    }
    printf("R5_SLEEP_TOTAL tasks=%d tokens=%d\n",before.count,matched);
    return 0;
}
extern int __libc_start_main(int (*)(int,char **),int,char **,void (*)(void),void (*)(void),void (*)(void),void *);
__asm__(".global _start\n.type _start, %function\n_start:\nmov x0, sp\nbl entry\nbrk #0\n");
__attribute__((noreturn)) void entry(unsigned long *stack){
    __libc_start_main(observe_tasks,(int)stack[0],(char **)(stack+1),0,0,0,stack);
    __builtin_trap();
}
