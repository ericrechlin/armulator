/* A small ThreadX-compatible kernel for the HP 39gII firmware's own object layouts
 * (thread control blocks, queues, timers). The firmware creates and manages most objects
 * in its readable part; this file provides the services that lived in the unreadable
 * low-level region: scheduling, suspension, timers, queues, and the interrupt layer. */
typedef unsigned int u32;
#define F(t, off) (*(volatile u32 *)((u32)(t) + (off)))

/* thread control block offsets (from the firmware's thread creation code) */
#define TCB_SP        0x08
#define TCB_STACK_END 0x10
#define TCB_NAME      0x2C
#define TCB_PRIO      0x30
#define TCB_STATE     0x34
#define TCB_SUSPENDING 0x3C
#define TCB_ENTRY     0x48
#define TCB_PARAM     0x4C
#define TCB_TIMER     0x50
#define TCB_CLEANUP   0x7C
#define TCB_STATUS    0x88

enum { ST_READY = 0, ST_COMPLETED = 1, ST_TERMINATED = 2, ST_SUSPENDED = 3, ST_SLEEP = 4, ST_QUEUE = 5 };
#define MAX_THREADS 64
#define MAX_TIMERS 128
#define FOREVER 0xFFFFFFFFu

static u32 threads[MAX_THREADS];
static u32 blocked_on[MAX_THREADS];
static u32 timed_out[MAX_THREADS];
int nthreads;
u32 current_thread;
u32 sched_sp;
static u32 rr;
static u32 timer_thread;
volatile u32 now_ticks;
volatile u32 wake_gen;
volatile u32 need_resched;

extern void ctx_switch(u32 *save_sp, u32 new_sp);
extern u32 tx_int_disable(void);
extern void tx_int_restore(u32 f);
extern void hw_wait(void);
void thread_shell_entry(void);
void tx_yield(void);

static int thread_index(u32 t)
{
    for (int i = 0; i < nthreads; i++) if (threads[i] == t) return i;
    return -1;
}

/* ---------- threads ---------- */

/* 0x27EBC: build the first stack frame of a thread (type 0 = solicited frame) */
void tx_stack_build(u32 tcb, u32 shell)
{
    (void)shell;
    if (!tcb) return;
    u32 top = (F(tcb, 0x10) + 1) & ~7u;
    u32 *sp = (u32 *)(top - 11 * 4);
    sp[0] = 0;                       /* frame type */
    sp[1] = 0x13;                    /* CPSR: SVC, interrupts enabled */
    for (int i = 2; i <= 9; i++) sp[i] = 0;
    sp[10] = (u32)thread_shell_entry;
    F(tcb, TCB_SP) = (u32)sp;
    if (thread_index(tcb) < 0 && nthreads < MAX_THREADS) threads[nthreads++] = tcb;
    if (F(tcb, TCB_ENTRY) == 0x2814D) timer_thread = tcb;
}

void thread_shell_entry(void)
{
    u32 t = current_thread;
    void (*entry)(u32) = (void (*)(u32))F(t, TCB_ENTRY);
    entry(F(t, TCB_PARAM));
    F(t, TCB_STATE) = ST_COMPLETED;
    for (;;) tx_yield();
}

#define TX_THREAD_ID 0x54485244u   /* "THRD": the first word of a live thread control block; the firmware clears it when it deletes the thread */

/* A deleted thread's control block is freed memory the firmware reuses (a typed 25th digit landed in one), so it must leave our table:
 * its words would otherwise look like a ready thread to the scheduler. */
static void reap_threads(void)
{
    for (int i = 0; i < nthreads; ) {
        if (F(threads[i], 0) == TX_THREAD_ID) { i++; continue; }
        nthreads--;
        threads[i] = threads[nthreads]; blocked_on[i] = blocked_on[nthreads]; timed_out[i] = timed_out[nthreads];
        blocked_on[nthreads] = 0; timed_out[nthreads] = 0;
    }
}

static u32 pick_ready(void)
{
    reap_threads();
    u32 best = 0, bp = 0xFFFFFFFF;
    for (int k = 0; k < nthreads; k++) {
        u32 t = threads[(rr + k) % nthreads];
        if (F(t, TCB_STATE) == ST_READY && F(t, TCB_PRIO) < bp) { best = t; bp = F(t, TCB_PRIO); }
    }
    return best;
}

/* 0x27E18: the scheduler; never returns */
void tx_thread_schedule(void)
{
    tx_int_disable();                     /* for good: see ctx_switch (the firmware's start-up comes here with them on) */
    for (;;) {
        u32 t = pick_ready();
        if (!t) {
            u32 g = wake_gen;
            while (g == wake_gen) hw_wait();
            continue;
        }
        current_thread = t;
        int i = thread_index(t);
        if (i >= 0) rr = (i + 1) % nthreads;
        ctx_switch(&sched_sp, F(t, TCB_SP));
        current_thread = 0;
    }
}

void tx_yield(void)
{
    u32 t = current_thread;
    if (!t) return;
    ctx_switch((u32 *)(t + TCB_SP), sched_sp);
}

/* 0x2796C */
u32 tx_system_resume(u32 tcb)
{
    u32 f = tx_int_disable();
    F(tcb, TCB_SUSPENDING) = 0;
    F(tcb, TCB_STATE) = ST_READY;
    wake_gen++;
    u32 cur = current_thread;
    u32 pre = cur && tcb != cur && F(tcb, TCB_PRIO) < F(cur, TCB_PRIO);
    tx_int_restore(f);
    return pre;
}

/* 0x27DC8 */
void tx_preempt_check(void) { tx_yield(); }

/* 0x27AE8: the calling thread has marked itself suspended; give up the processor */
u32 tx_system_suspend(u32 tcb)
{
    F(tcb, TCB_SUSPENDING) = 0;
    if (F(tcb, TCB_STATE) != ST_READY && tcb == current_thread) tx_yield();
    return 0;
}

/* 0x27884 */
u32 tx_thread_identify(void) { return current_thread; }

/* 0x27A44: tx_thread_resume */
u32 tx_thread_resume(u32 t)
{
    u32 f = tx_int_disable();
    u32 rc = 0x12;
    if (F(t, TCB_STATE) == ST_SUSPENDED) { F(t, TCB_STATE) = ST_READY; wake_gen++; rc = 0; }
    tx_int_restore(f);
    if (!rc && current_thread && F(t, TCB_PRIO) < F(current_thread, TCB_PRIO)) tx_yield();
    return rc;
}

/* 0x27A90: tx_thread_suspend */
u32 tx_thread_suspend(u32 t)
{
    if (F(t, TCB_STATE) != ST_READY) return 0x14;
    F(t, TCB_STATE) = ST_SUSPENDED;
    if (t == current_thread) tx_yield();
    return 0;
}

/* ---------- timers ---------- */

struct timer { u32 key, kind, expiry, resched, fn, input, active; };
enum { TK_NONE = 0, TK_THREAD = 1, TK_APP = 2 };
struct timer timers[MAX_TIMERS];

static struct timer *timer_find(u32 key, u32 kind)
{
    for (int i = 0; i < MAX_TIMERS; i++) if (timers[i].kind == kind && timers[i].key == key) return &timers[i];
    return 0;
}
static struct timer *timer_get(u32 key, u32 kind)
{
    struct timer *t = timer_find(key, kind);
    if (t) return t;
    for (int i = 0; i < MAX_TIMERS; i++) if (timers[i].kind == TK_NONE) { timers[i].key = key; timers[i].kind = kind; timers[i].active = 0; return &timers[i]; }
    return 0;
}

/* internal timers: the firmware's thread timers at TCB+0x50, remaining ticks first */
u32 tx_timer_activate_internal(u32 p)
{
    u32 f = tx_int_disable();
    struct timer *t = timer_get(p - TCB_TIMER, TK_THREAD);
    if (t) { u32 n = F(p, 0); t->expiry = now_ticks + (n ? n : 1); t->resched = 0; t->active = 1; }
    tx_int_restore(f);
    return 0;
}
u32 tx_timer_deactivate_internal(u32 p)
{
    u32 f = tx_int_disable();
    struct timer *t = timer_find(p - TCB_TIMER, TK_THREAD);
    if (t) t->active = 0;
    tx_int_restore(f);
    return 0;
}

/* 0x27788: tx_timer_create(timer, name, fn, input, initial, resched, auto_activate) */
u32 tx_timer_create(u32 tp, u32 name, u32 fn, u32 input, u32 initial, u32 resched, u32 act)
{
    (void)name;
    u32 f = tx_int_disable();
    struct timer *t = timer_get(tp, TK_APP);
    if (!t) { tx_int_restore(f); return 0x16; }
    t->fn = fn; t->input = input; t->expiry = now_ticks + (initial ? initial : 1); t->resched = resched; t->active = act != 0;
    tx_int_restore(f);
    return 0;
}
/* 0x276C8: tx_timer_change(timer, initial, resched) */
u32 tx_timer_change(u32 tp, u32 initial, u32 resched)
{
    struct timer *t = timer_find(tp, TK_APP);
    if (!t) return 0x15;
    u32 f = tx_int_disable();
    t->expiry = now_ticks + (initial ? initial : 1); t->resched = resched;
    tx_int_restore(f);
    return 0;
}
/* 0x2776C */
u32 tx_timer_activate(u32 tp)
{
    struct timer *t = timer_find(tp, TK_APP);
    if (!t) return 0x15;
    t->active = 1;
    return 0;
}
/* 0x276E8 */
u32 tx_timer_deactivate(u32 tp)
{
    struct timer *t = timer_find(tp, TK_APP);
    if (!t) return 0x15;
    t->active = 0;
    return 0;
}
/* 0x2782C */
u32 tx_timer_delete(u32 tp)
{
    struct timer *t = timer_find(tp, TK_APP);
    if (!t) return 0x15;
    t->active = 0; t->kind = TK_NONE;
    return 0;
}
/* 0x276B0 */
u32 tx_time_get(void) { return now_ticks; }

static void thread_timeout(u32 t)
{
    int i = thread_index(t);
    u32 st = F(t, TCB_STATE);
    if (st == ST_SLEEP) { F(t, TCB_STATUS) = 0; F(t, TCB_STATE) = ST_READY; wake_gen++; }
    else if (i >= 0 && blocked_on[i]) { blocked_on[i] = 0; timed_out[i] = 1; F(t, TCB_STATE) = ST_READY; wake_gen++; }
    else if (F(t, TCB_CLEANUP)) ((void (*)(u32))F(t, TCB_CLEANUP))(t);
}

/* called by the tick interrupt: marks the timer thread ready when something expired */
static void tick_expire_check(void)
{
    for (int i = 0; i < MAX_TIMERS; i++)
        if (timers[i].kind && timers[i].active && (int)(timers[i].expiry - now_ticks) <= 0) {
            if (timer_thread) { F(timer_thread, TCB_STATE) = ST_READY; wake_gen++; }
            if (timer_thread && current_thread && F(timer_thread, TCB_PRIO) < F(current_thread, TCB_PRIO)) need_resched = 1;
            return;
        }
}

static int process_due(void)
{
    int did = 0;
    for (int i = 0; i < MAX_TIMERS; i++) {
        struct timer *t = &timers[i];
        if (!(t->kind && t->active && (int)(t->expiry - now_ticks) <= 0)) continue;
        u32 key = t->key, kind = t->kind, fn = t->fn, input = t->input;
        if (kind == TK_APP && t->resched) t->expiry += t->resched; else t->active = 0;
        if (kind == TK_THREAD) thread_timeout(key);
        else if (fn) ((void (*)(u32))fn)(input);
        did = 1;
    }
    return did;
}

/* 0x2814C: the system timer thread: expired timers run here */
void timer_thread_entry(u32 in)
{
    (void)in;
    for (;;) {
        u32 f = tx_int_disable();
        int due = 0;
        for (int i = 0; i < MAX_TIMERS; i++)
            if (timers[i].kind && timers[i].active && (int)(timers[i].expiry - now_ticks) <= 0) due = 1;
        if (!due) F(current_thread, TCB_STATE) = ST_SUSPENDED;
        tx_int_restore(f);
        if (!due) { tx_yield(); continue; }
        process_due();
    }
}

/* ---------- waiting ---------- */

/* suspend the running thread on an object until woken or until `wait` ticks pass; 1 = timed out */
static int wait_on(u32 obj, u32 wait)
{
    u32 t = current_thread;
    int i = thread_index(t);
    u32 f = tx_int_disable();
    blocked_on[i] = obj; timed_out[i] = 0;
    F(t, TCB_STATE) = ST_QUEUE;
    if (wait != FOREVER) {
        struct timer *tm = timer_get(t, TK_THREAD);
        if (tm) { tm->expiry = now_ticks + (wait ? wait : 1); tm->resched = 0; tm->active = 1; }
    }
    tx_int_restore(f);
    tx_yield();
    f = tx_int_disable();
    struct timer *tm = timer_find(t, TK_THREAD);
    if (tm) tm->active = 0;
    int to = timed_out[i];
    timed_out[i] = 0; blocked_on[i] = 0;
    tx_int_restore(f);
    return to;
}

static void wake_waiters(u32 obj)
{
    u32 best_prio = 0xFFFFFFFF;
    for (int i = 0; i < nthreads; i++)
        if (blocked_on[i] == obj) {
            blocked_on[i] = 0;
            F(threads[i], TCB_STATE) = ST_READY;
            if (F(threads[i], TCB_PRIO) < best_prio) best_prio = F(threads[i], TCB_PRIO);
            wake_gen++;
        }
    if (current_thread && best_prio < F(current_thread, TCB_PRIO)) tx_yield();
}

/* thread sleep, 0x27890 */
u32 tx_thread_sleep(u32 ticks)
{
    u32 t = current_thread;
    if (!t || !ticks) return 0;
    u32 f = tx_int_disable();
    struct timer *tm = timer_get(t, TK_THREAD);
    if (tm) { tm->expiry = now_ticks + ticks; tm->resched = 0; tm->active = 1; }
    F(t, TCB_STATE) = ST_SLEEP;
    tx_int_restore(f);
    tx_yield();
    return 0;
}

/* ---------- queues (the firmware's queue control block layout) ---------- */
#define Q_MSGSIZE 0x08
#define Q_ENQUEUED 0x10
#define Q_AVAIL 0x14
#define Q_START 0x18
#define Q_END 0x1C
#define Q_READ 0x20
#define Q_WRITE 0x24

/* 0x272E8: tx_queue_receive(queue, dest, wait) */
u32 tx_queue_receive(u32 q, u32 dest, u32 wait)
{
    for (;;) {
        u32 f = tx_int_disable();
        if (F(q, Q_ENQUEUED)) {
            u32 n = F(q, Q_MSGSIZE), rp = F(q, Q_READ);
            for (u32 i = 0; i < n; i++) ((u32 *)dest)[i] = ((u32 *)rp)[i];
            rp += n * 4;
            if (rp >= F(q, Q_END)) rp = F(q, Q_START);
            F(q, Q_READ) = rp;
            F(q, Q_ENQUEUED)--; F(q, Q_AVAIL)++;
            tx_int_restore(f);
            wake_waiters(q + 1);          /* senders waiting for space */
            return 0;
        }
        tx_int_restore(f);
        if (!wait) return 0x0A;           /* TX_QUEUE_EMPTY */
        if (wait_on(q, wait)) return 0x0A;
    }
}

/* tx_queue_send(queue, source, wait): address to be found */
u32 tx_queue_send(u32 q, u32 src, u32 wait)
{
    for (;;) {
        u32 f = tx_int_disable();
        if (F(q, Q_AVAIL)) {
            u32 n = F(q, Q_MSGSIZE), wp = F(q, Q_WRITE);
            for (u32 i = 0; i < n; i++) ((u32 *)wp)[i] = ((u32 *)src)[i];
            wp += n * 4;
            if (wp >= F(q, Q_END)) wp = F(q, Q_START);
            F(q, Q_WRITE) = wp;
            F(q, Q_ENQUEUED)++; F(q, Q_AVAIL)--;
            tx_int_restore(f);
            wake_waiters(q);              /* receivers waiting for a message */
            return 0;
        }
        tx_int_restore(f);
        if (!wait) return 0x0B;           /* TX_QUEUE_FULL */
        if (wait_on(q + 1, wait)) return 0x0B;
    }
}

/* ---------- worker threads (queue consumers; body inferred from the queue layout) ---------- */
volatile u32 worker_log_n;
u32 worker_log[16];
void worker_thread(u32 q)
{
    u32 msg[8];
    for (;;) {
        if (tx_queue_receive(q, (u32)msg, FOREVER)) continue;
        if (worker_log_n < 16) worker_log[worker_log_n++] = msg[0];
        if (msg[0]) ((void (*)(u32))msg[0])(msg[1]);
    }
}

void blocked_thread(u32 in)
{
    (void)in;
    for (;;) { F(current_thread, TCB_STATE) = ST_SUSPENDED; tx_yield(); }
}

/* ---------- interrupts ---------- */
#define MAX_IRQ 64
u32 isr_fn[MAX_IRQ], isr_arg[MAX_IRQ];
extern volatile u32 emu_ctl_tick;     /* 0x800F0000: read clears a pending tick */

/* 0x240C0 */
u32 hp_isr_register(u32 irq, u32 fn, u32 arg, u32 flag)
{
    (void)flag;
    if (irq < MAX_IRQ) { isr_fn[irq] = fn; isr_arg[irq] = arg; }
    return 0;
}
/* 0x2412C */
u32 hp_isr_unregister(u32 irq) { if (irq < MAX_IRQ) { isr_fn[irq] = 0; isr_arg[irq] = 0; } return 0; }
/* 0x2E8F4(irq, enable) */
u32 hp_irq_enable(u32 irq, u32 en)
{
    volatile u32 *r = (volatile u32 *)(0x80000120 + irq * 0x10 + (en ? 4 : 8));
    *r = 4;
    return 0;
}
/* 0x2E914(irq): address of the interrupt's controller register */
u32 hp_irq_reg(u32 irq) { return 0x80000120 + irq * 0x10; }
/* 0x2E8D8(ms): delay */
u32 hp_delay_ms(u32 ms)
{
    if (current_thread) tx_thread_sleep((ms + 9) / 10);
    return 0;
}

void irq_dispatch(void)
{
    if (*(volatile u32 *)0x800F0000) {
        now_ticks++;
        tick_expire_check();
        wake_gen++;
    }
    for (int guard = 0; guard < 8; guard++) {
        u32 st = *(volatile u32 *)0x80000070;     /* ICOLL STAT: vector number of the pending source */
        u32 irq = st & 0x7F;
        if (irq >= MAX_IRQ) break;
        if (isr_fn[irq]) ((void (*)(u32))isr_fn[irq])(isr_arg[irq]);
        *(volatile u32 *)0x80000050 = 1;          /* LEVELACK */
    }
}

/* 0x26EEE (unknown name): defer a call to a worker thread: (kind, function, argument, flag).
   The two worker queues are 0x18194 (priority 5) and 0x189fc (priority 15); which kind goes where is a guess. */
u32 hp_defer(u32 kind, u32 fn, u32 arg, u32 flag)
{
    u32 msg[8] = { fn, arg, flag, kind, 0, 0, 0, 0 };
    u32 q = kind == 2 ? 0x189FC : 0x18194;
    return tx_queue_send(q, (u32)msg, 0);
}
