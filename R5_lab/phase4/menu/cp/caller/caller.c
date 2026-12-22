/* SPDX-License-Identifier: GPL-2.0-only */
/* Only for the 4.9.337-scel isolated arm64 guest. No message argument. */
#define WATCH_DEST 0x912503d0u
static u32 caller_seen;
#ifdef __aarch64__
struct task_struct;
struct pid_namespace;
extern char *__get_task_comm(char *, unsigned long, struct task_struct *);
extern int __task_pid_nr_ns(struct task_struct *, enum pid_type, struct pid_namespace *);
static struct task_struct *r5_current(void)
{
    /* asm/current.h: read_sysreg(sp_el0) is the task pointer on this ABI. */
    struct task_struct *p;
    __asm__ volatile("mrs %0, sp_el0" : "=r"(p) : : "memory");
    return p;
}
static u32 r5_depth(void)
{
    /* Derived directly from the published asm/thread_info.h definition.
       sched.h makes thread_info the first member with THREAD_INFO_IN_TASK. */
    const volatile struct thread_info *t=(const volatile struct thread_info *)r5_current();
    return (u32)t->preempt_count & ~PREEMPT_NEED_RESCHED;
}
#else
/* Userspace fixture only. */
static _Thread_local u32 fake_depth;
static _Thread_local int fake_task;
static int *r5_current(void) { return &fake_task; }
static u32 r5_depth(void) { return fake_depth; }
static int __task_pid_nr_ns(int *t,enum pid_type type,void *ns)
{
    assert(t==&fake_task && type==PIDTYPE_PID && !ns);
    return 123;
}
static char *__get_task_comm(char *p, unsigned long size, int *t)
{
    assert(t==&fake_task && size==TASK_COMM_LEN);
    return strcpy(p,"Fixture Thread");
}
#endif

static void r5_report_context(u64 sequence, u32 depth)
{
    /* Require clean task context before querying comm. A mismatch in
       thread_info layout or interrupt nesting suppresses identification. */
    const char *why="depth";
    if (depth == 1 && r5_depth() == 0) {
        int tid=__task_pid_nr_ns(r5_current(),PIDTYPE_PID,0);
        char name[TASK_COMM_LEN]={0};
        why="identity";
        if (tid>0 && __get_task_comm(name,sizeof(name),r5_current()) && name[0]) {
            name[sizeof(name)-1]=0;
            for (u32 i=0; name[i]; ++i)
                if ((u8)name[i] < 32 || (u8)name[i] == 127) name[i]='?';
            printk("\0016R5_CP_CALLER dst=%#x seq=%lu tid=%d comm=%s\n",
                   WATCH_DEST,sequence,tid,name);
            return;
        }
    }
    printk("\0016R5_CP_CALLER_UNCERTAIN dst=%#x seq=%lu reason=%s\n",
           WATCH_DEST,sequence,why);
}
