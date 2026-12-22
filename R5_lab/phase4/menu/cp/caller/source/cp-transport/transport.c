/* SPDX-License-Identifier: GPL-2.0-only */
/* Discard unimplemented asynchronous CP traffic; no CP execution or business replies. */
typedef unsigned int u32;
typedef unsigned char u8;
typedef unsigned long u64;
extern int osal_reg_public(long);
extern int osal_free_msg(u32, void *);
extern u32 osal_get_msg_src(void *);
extern int printk(const char *, ...);
extern unsigned long _raw_spin_lock_irqsave(u32 *);
extern void _raw_spin_unlock_irqrestore(u32 *, unsigned long);

#ifndef RETAIN_LIMIT
#define RETAIN_LIMIT 256u
#endif
static u32 lock_word, retained_count, inflight_count, faulted;
static u64 accepted, released, rejected;
/* Volatile keeps the production ownership and diagnostic records observable. */
static volatile struct { u32 destination, bytes; void *message; long release_error; } retained[RETAIN_LIMIT];
static volatile struct {
    u64 sequence, reserved;
    u32 destination, source, bytes, command;
    u8 padding[64];
} history[16];
static struct {
    int (*async)(u32, void *);
    int (*sync)(u32, void *);
} sender_handle;

/* SPDX-License-Identifier: GPL-2.0-only */
/* QEMU guest only. The caller owns lock_word. No allocation, payload copy or replies. */
#define GROUP_LIMIT 32u
static u32 groups;
static u64 ungrouped, bytes1504, observed1504, channel1504, recorded;
static struct group { u32 source, destination, command, bytes; u64 hits; } bins[GROUP_LIMIT];
struct sample { u32 bin; u64 hits; };
static struct sample record_group(u32 source, u32 destination, u32 command, u32 bytes)
{
    u32 i;
    if (bytes == 1504) {
        ++bytes1504;
        if (destination == 0x92b4086fu && command == 0x2300u) {
            ++channel1504;
            if (source == 0x00a1e053u) ++observed1504;
        }
    }
    for (i = 0; i < groups; ++i)
        if (bins[i].source == source && bins[i].destination == destination &&
            bins[i].command == command && bins[i].bytes == bytes)
            break;
    if (i == GROUP_LIMIT) {
        ++ungrouped;
        ++recorded;
        return (struct sample){ GROUP_LIMIT, 0 };
    }
    if (i == groups) {
        bins[i].source = source;
        bins[i].destination = destination;
        bins[i].command = command;
        bins[i].bytes = bytes;
        ++groups;
    }
    u64 hits = ++bins[i].hits;
    ++recorded;
    return (struct sample){ i, hits };
}

/* SPDX-License-Identifier: GPL-2.0-only */
#define TASK_COMM_LEN 16
#define PREEMPT_NEED_RESCHED	0x80000000
enum pid_type
{
	PIDTYPE_PID,
	PIDTYPE_PGID,
	PIDTYPE_SID,
	PIDTYPE_MAX,
	/* only valid to __task_pid_nr_ns() */
	__PIDTYPE_TGID
};
#ifdef __aarch64__
typedef unsigned long mm_segment_t;
struct thread_info {
	unsigned long		flags;		/* low level flags */
	mm_segment_t		addr_limit;	/* address limit */
	int			preempt_count;	/* 0 => preemptable, <0 => bug */
};
#endif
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

static int receive(u32 id, void *message) {
    if (!message) return -1024;
    if (!(id & 0x70000000U)) return -1020; /* This slot owns only remote asynchronous sends. */
    const u8 *body = message;
    u32 bytes = ((const u32 *)message)[-2];
    if (bytes > 4096) return -1024;
    u32 source = osal_get_msg_src(message);
    unsigned long flags = _raw_spin_lock_irqsave(&lock_word);
    if (faulted || retained_count + inflight_count == RETAIN_LIMIT || accepted == ~(u64)0) {
        _raw_spin_unlock_irqrestore(&lock_word, flags);
        return -1020; /* Rejected before ownership transfer; original sender owns it. */
    }
    u32 lease = 0;
    while (retained[lease].message) ++lease;
    retained[lease].destination = id;
    retained[lease].bytes = bytes;
    retained[lease].message = message;
    retained[lease].release_error = 0;
    ++inflight_count; /* Capacity includes a possible failed release of every accepted send. */
    u64 sequence = ++accepted;
    const int sample_caller = id==WATCH_DEST && !caller_seen;
    const u32 depth = sample_caller ? r5_depth() : 0;
    if (sample_caller) caller_seen=1;
    u32 command = 0;
    if (bytes >= 4)
        for (u32 i = 0; i < 4; ++i) command |= (u32)body[i] << (8 * i);
    struct sample event = record_group(source, id, command, bytes);
    u32 slot = (u32)(sequence - 1) & 15;
    history[slot].sequence = sequence;
    history[slot].destination = id;
    history[slot].source = source;
    history[slot].bytes = bytes;
    history[slot].command = command;
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (sample_caller) r5_report_context(sequence,depth);
    /* Sender success used to discard this envelope without releasing it. Never touch pointees. */
    long rc = osal_free_msg(id, message);
    flags = _raw_spin_lock_irqsave(&lock_word);
    --inflight_count;
    if (rc) {
        faulted = 1;
        ++retained_count;
        retained[lease].release_error = rc;
    } else {
        retained[lease].message = 0;
        ++released;
    }
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (rc) {
        printk("\0013VIRTUAL_CP_RELEASE_FAILED id=%#x rc=%ld faulted=1 no_retry=1\n", id, rc);
        return 0; /* Already accepted; never induce a second free by the original sender. */
    }
    /* Only use stack snapshots after unlock and release. At most 11 logs per bin. */
    if (event.hits && event.hits <= 1024 && !(event.hits & (event.hits-1)))
        printk("\0016R5_CP_CLASS bin=%u src=%#x dst=%#x cmd=%#x bytes=%u seq=%lu hits=%lu\n",
               event.bin, source, id, command, bytes, sequence, event.hits);
    if (sequence <= 16 || !(sequence & (sequence - 1)))
        printk("\0016VIRTUAL_CP_SKIPPED id=%#x source=%#x bytes=%u command=%#x sequence=%lu released=1 CP_business_complete=0\n",
               id, source, bytes, command, sequence);
    return 0;
}
static int reject_sync(u32 id, void *message) {
    if (!message) return -1024;
    unsigned long flags = _raw_spin_lock_irqsave(&lock_word);
    if (rejected != ~(u64)0) ++rejected;
    u64 count = rejected;
    _raw_spin_unlock_irqrestore(&lock_word, flags);
    if (count <= 16 || !(count & (count - 1)))
        printk("\0016VIRTUAL_CP_SYNC_UNAVAILABLE id=%#x count=%lu caller_owns=1 CP_business_complete=0\n", id, count);
    return -1020; /* The synchronous caller still owns the unchanged request and output. */
}
/* SPDX-License-Identifier: GPL-2.0-only */
/* Observability for a QEMU-only, permanent ARM64 guest transport.
 * Public prototypes from linux/v4.9/include/linux/debugfs.h.
 * Only aggregate counters. No requests or response generation. */
struct dentry;
extern struct dentry *debugfs_create_dir(const char *, struct dentry *);
extern struct dentry *debugfs_create_u64(const char *, unsigned short, struct dentry *, u64 *);
extern struct dentry *debugfs_create_u32(const char *, unsigned short, struct dentry *, u32 *);

static int ok_node(struct dentry *d)
{
    return d != 0 && (unsigned long)d < (unsigned long)-4095;
}
static void r5_export_counts(void)
{
    struct dentry *dir = debugfs_create_dir("r5_cp_counts", 0);
    if (!ok_node(dir)) {
        printk("\0014R5_CP_COUNTERS ready=0\n");
        return;
    }
    int ok = 1;
    ok &= ok_node(debugfs_create_u64("accepted", 0400, dir, &accepted));
    ok &= ok_node(debugfs_create_u64("released", 0400, dir, &released));
    ok &= ok_node(debugfs_create_u64("sync_rejected", 0400, dir, &rejected));
    ok &= ok_node(debugfs_create_u32("retained", 0400, dir, &retained_count));
    ok &= ok_node(debugfs_create_u32("inflight", 0400, dir, &inflight_count));
    ok &= ok_node(debugfs_create_u32("faulted", 0400, dir, &faulted));
/* Imported scalar debugfs helpers use permanent, naturally-aligned storage. */
    ok &= ok_node(debugfs_create_u32("groups", 0400, dir, &groups));
    ok &= ok_node(debugfs_create_u64("ungrouped", 0400, dir, &ungrouped));
    ok &= ok_node(debugfs_create_u64("bytes1504", 0400, dir, &bytes1504));
    ok &= ok_node(debugfs_create_u64("observed1504", 0400, dir, &observed1504));
    ok &= ok_node(debugfs_create_u64("channel1504", 0400, dir, &channel1504));
    ok &= ok_node(debugfs_create_u64("recorded", 0400, dir, &recorded));
    for (u32 i = 0; i < GROUP_LIMIT; ++i) {
        char name[] = "g00s";
        name[1] += i / 10;
        name[2] += i % 10;
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].source));
        name[3] = 'd';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].destination));
        name[3] = 'c';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].command));
        name[3] = 'b';
        ok &= ok_node(debugfs_create_u32(name, 0400, dir, &bins[i].bytes));
        name[3] = 'h';
        ok &= ok_node(debugfs_create_u64(name, 0400, dir, &bins[i].hits));
    }

    printk("\0016R5_CP_COUNTERS ready=%d aggregate_only=1 bins=32 metadata_only=1\n", ok);
}

int __attribute__((section(".init.text"))) init_module(void) {
    sender_handle.async = receive;
    sender_handle.sync = reject_sync;
    long rc = osal_reg_public((long)&sender_handle);
    printk("\0016VIRTUAL_CP_TRANSPORT_REGISTER rc=%ld discard_unimplemented_async=1 sync_unavailable=1 original_CP_executed=0\n", rc);
    if (!rc) r5_export_counts();
    return (int)rc;
}
