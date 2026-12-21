/* Library replacements for the missing low-level code of the HP 39gII firmware. */
typedef unsigned int u32;
typedef unsigned char u8;
static void media_setup(void);

static u32 heap_ptr = 0x01000000;

void *hp_malloc(u32 n)
{
    u32 p = heap_ptr;
    heap_ptr += (n + 15) & ~15u;
    heap_ptr += 16;
    return (void *)p;
}
void hp_free(void *p) { (void)p; }

void *hp_memcpy(void *d, const void *s, u32 n)
{
    u8 *dd = d; const u8 *ss = s;
    if (dd < ss) { while (n--) *dd++ = *ss++; }
    else { dd += n; ss += n; while (n--) *--dd = *--ss; }
    return d;
}
void *hp_memset(void *d, int v, u32 n)
{
    u8 *dd = d;
    while (n--) *dd++ = (u8)v;
    return d;
}
int raise(int s) { (void)s; for (;;) ; }

/* 0x2A014: look a virtual address up in the translation tables the firmware built itself
 * (first level at 0x800C0000). Returns 1 and the descriptor type (in *kind) when found. */
/* 0x2A014: find the page-table entry for a virtual address. Returns a pointer to the entry
 * (second-level tables are created on demand), kind 2 = small page. */
u32 mmu_query(u32 va, u32 *kind)
{
    volatile u32 *l1p = (volatile u32 *)(0x800C0000 + ((va >> 20) << 2));
    u32 l1 = *l1p;
    if ((l1 & 3) == 0) {
        static u32 pool = 0x01D00000;               /* second-level tables: 1 KiB each */
        u32 tbl = pool; pool += 0x400;
        for (u32 i = 0; i < 256; i++) ((volatile u32 *)tbl)[i] = 0;
        *l1p = l1 = tbl | 1;
    }
    if ((l1 & 3) != 1) { *kind = l1 & 3; return 0; }
    *kind = 2;
    return (l1 & 0xFFFFFC00) + (((va >> 12) & 0xFF) << 2);
}

/* 0x2E6B4: size of the SDRAM in KiB (the firmware only tests it against 0x8000 and 0x10000) */
u32 dram_size_kib(void) { return 0x10000; }


/* Static tables the original low-level code carried in its data: thread/object slots. Every
 * pointer the firmware reads from them gets a zeroed block of its own. */
/* ---- the data drive -------------------------------------------------------------------------------------
 * The firmware keeps its files (application settings, programs, notes) on a FAT drive in NAND flash.  The
 * flash driver needs tables from the part of the firmware that is not readable, so this replacement offers
 * the same two layers the rest of the firmware talks to: one "media" and one logical drive (tag 0), whose
 * sectors the emulator stores in its own disk device (a sparse 16 MB drive, empty at the start; the
 * firmware formats it itself). */
#define DISK ((volatile u32 *)0x800F0200)
#define MEDIA_TABLE 0x5420
#define MEDIA_COUNT ((volatile u32 *)0x24074)
#define ERR_NOT_HANDLED 0xF0208005u        /* the generic layer then answers from the drive record itself */
#define ERR_NOT_SUPPORTED 0xF020801Fu

static u32 drive0[32];
static u32 media_api[11], drive_api[12];

static u32 disk_rw(u32 sector, void *buf, u32 cmd)
{
    DISK[0] = sector; DISK[1] = (u32)buf; DISK[2] = cmd;
    return DISK[3] ? 0xF0208020u : 0;
}
u32 hp_drive_read(u32 *drv, u32 sector, void *buf) { (void)drv; return disk_rw(sector, buf, 1); }
u32 hp_drive_write(u32 *drv, u32 sector, void *buf) { (void)drv; return disk_rw(sector, buf, 2); }
/* 0x2ECE0(tag, sector, buffer): write one sector of the drive with this tag */
u32 hp_drive_write_tag(u32 tag, u32 sector, void *buf) { (void)tag; return disk_rw(sector, buf, 2); }
static u32 api_ok(void) { return 0; }
static u32 api_notsup(void) { return ERR_NOT_SUPPORTED; }
static u32 api_notrec(void) { return ERR_NOT_HANDLED; }
static u32 media_init(u32 *m) { ((volatile u8 *)m)[8] = 1; return 0; }
u32 hp_media_lookup(u32 n) { return n < *MEDIA_COUNT ? MEDIA_TABLE + 0x2c * n : 0; }
u32 hp_drive_lookup(u32 tag) { if (tag == 0) return (u32)drive0; return 0; }

static void media_setup(void)
{
    media_api[0] = (u32)media_init;           /* init */
    for (int i = 1; i < 11; i++) media_api[i] = (u32)api_ok;
    media_api[3] = (u32)api_notrec;           /* get info */
    media_api[4] = (u32)api_notsup;           /* set info */
    drive_api[0] = (u32)api_ok;               /* init */
    for (int i = 1; i < 12; i++) drive_api[i] = (u32)api_ok;
    drive_api[3] = (u32)api_notrec;           /* get info: answered by the generic layer from the record */
    drive_api[4] = (u32)api_notsup;           /* set info */
    drive_api[6] = (u32)hp_drive_read;        /* read sector (drive, sector, buffer) */
    drive_api[7] = (u32)hp_drive_write;       /* write sector */
    volatile u32 *m = (volatile u32 *)MEDIA_TABLE;
    for (int i = 0; i < 11; i++) m[i] = 0;
    m[0] = (u32)media_api;
    *MEDIA_COUNT = 1;
    *(volatile u32 *)0x24064 = 1;         /* number of drives the file system manages */
    u8 *d = (u8 *)drive0;
    drive0[0] = (u32)drive_api;
    d[4] = 1; d[5] = 0; d[8] = 0;
    drive0[3] = 32768; drive0[4] = 512; d[0x14] = 0;
    drive0[6] = 32768 * 512; drive0[7] = 0;
    drive0[8] = 512; drive0[9] = 512; drive0[10] = 32768; drive0[11] = 0;   // +0x20 bytes per sector, +0x24 bytes per read block, +0x28 blocks, +0x2c log2 of sectors per block
    drive0[13] = MEDIA_TABLE; drive0[16] = 0;
}

/* The firmware's list of C++ static constructors (39 Thumb function pointers at the end of its image); the
 * start-up code that is missing normally runs them before the C start-up function. */
void hp_log(u32 level, const char *fmt, u32 a, u32 b);
static void run_static_constructors(void)
{
    const u32 *p = (const u32 *)0x6B8508, *end = (const u32 *)0x6B85A4;
    for (; p < end; p++) { hp_log(0, "ctor %x", (u32)*p, 0); ((void (*)(void))*p)(); }
}

void host_init(void)
{
    static const char name[] = "hp";
    /* clock set-up record the missing start-up code leaves at 0x53DC: CPU clock and bus clock in kHz */
    ((volatile u32 *)0x53DC)[0] = 360000;
    ((volatile u32 *)0x53DC)[1] = 120000;
    /* media registry (normally filled by the missing start-up code): one media, the SDK NAND media driver */
    media_setup();
    /* control block pointers of the 0x57F4 driver state (thread, queue, event and mutex storage) */
    { static const u32 offs[] = {0x48, 0x4c, 0x50, 0x58}; for (int k = 0; k < 4; k++) { volatile u32 *q = (volatile u32 *)(0x57F4 + offs[k]); if (*q == 0) *q = (u32)hp_malloc(0x200); } }
    volatile u32 *t = (volatile u32 *)0x57B0;
    for (int i = 0; i < 12; i++) {
        if (t[i] == 0) t[i] = (u32)hp_malloc(0x200);
    }
    /* global state block the firmware reaches through 0x91A4 (language settings and the like) */
    u32 *gs = (u32 *)hp_malloc(0x1000);
    *(volatile u32 *)0x91A4 = (u32)gs;
    gs[0x580 / 4 - 0x1b4 / 4 - 0x3cc / 4 + 0x1b4 / 4 + 0x3cc / 4] = 1;   /* offset 0x580: language index + 1 */
    /* the three page-pool descriptors (stride 8) */
    volatile u32 *pools = (volatile u32 *)0x57D8;
    for (int i = 0; i < 3; i++) pools[i * 2] = (u32)hp_malloc(0x100);
    (void)name;
    /* a static the real start-up fills: the name of the app the Data Streamer's STATS key opens (a wide string in the
       firmware's app-name table, "Statistics 2Var"). Left 0, the key looks up an app named by whatever is at address 0,
       finds none, and the next string lookup walks memory forever. */
    *(volatile u32 *)0x4880 = 0x3e9de0;
    /* the engine's small-object pool (256 objects of 16 bytes at 0x933C): one bit per object in the eight words at
       0x414C, set while the object is free. All zero would send every object to the general heap. */
    for (int i = 0; i < 8; i++) ((volatile u32 *)0x414C)[i] = 0xFFFFFFFFu;
    run_static_constructors();
    /* long-integer multiplication thresholds (the multiply function switches algorithm by operand size; zero made it
       recurse forever); results do not depend on them, so use the plain algorithm */
    for (u32 a = 0x5398; a <= 0x53a4; a += 4) *(volatile u32 *)a = 0x7FFFFFFFu;
    /* the engine's constant references (zero, ...) are pointers held in statics */
    { u32 *g = (u32 *)hp_malloc(16); g[0] = 0; g[1] = 0; *(volatile u32 *)0x4d80 = (u32)g; }   /* zero */
    /* the engine's constants one and two (pointers held in statics; found by trying values in the integral's constant slots) */
    { u32 *g = (u32 *)hp_malloc(16); g[0] = 0; g[1] = 1; *(volatile u32 *)0x4d84 = (u32)g; }   /* one */
    { u32 *g = (u32 *)hp_malloc(16); g[0] = 0; g[1] = 2; *(volatile u32 *)0x4d90 = (u32)g; }   /* two */
    /* the C library's locale record: decimal_point is a pointer to a one-character string, which strtod
       compares with; the function at 0x3D6B44 stores '.' at 0x22C34 and returns the record's address */
    *(volatile u32 *)0x910c = 0x22c34;
    /* the digit-character table used by the big-integer to text conversion: a static pointer to the string
       "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabc..." in the firmware's read-only data */
    *(volatile u32 *)0x53a8 = 0x593698;
    /* the string-to-double routine's two power-of-ten tables (writable data in the firmware, copied to its stack on each call):
       10^0 .. 10^7 and 10^8, 10^16, 10^32, 10^64, 10^128 */
    { volatile double *t1 = (volatile double *)0x90a4, *t2 = (volatile double *)0x90e4;
      double p = 1.0; for (int i = 0; i < 8; i++) { t1[i] = p; p *= 10.0; }
      t2[0] = 1e8; t2[1] = 1e16; t2[2] = 1e32; t2[3] = 1e64; t2[4] = 1e128; }
    *(volatile u32 *)0x5de0 = 0xFFFFFFFFu;   /* std::string::npos */
    /* the three separators of the plot's coordinate readout (the table at 0x4610: before the first number, between the two, after the
       second), pointers to wide strings the firmware keeps in static data: " (", ",", ")" as in "T: 0 (0,0)" */
    {
        static const unsigned short sep0[] = { ' ', '(', 0 }, sep1[] = { ',', 0 }, sep2[] = { ')', 0 };
        volatile u32 *t = (volatile u32 *)0x4610;
        t[0] = (u32)sep0; t[1] = (u32)sep1; t[2] = (u32)sep2;
    }
    /* the reference-count cell of the C++ locale registry (0x22894); statically initialised data in the real machine */
    *(volatile u32 *)0x228bc = (u32)hp_malloc(16);
}

/* 0x2E7F4(0, ?, ?, ?, a5, a6, &out): the low 12 bits of a small-page entry (type, cache bits,
 * access permissions); the emulator gives full access and ignores the caches. */
u32 pte_flags(u32 r0, u32 r1, u32 r2, u32 r3, u32 a5, u32 a6, u32 *out)
{
    (void)r0; (void)r1; (void)r2; (void)r3; (void)a5; (void)a6;
    *out = 0xFFE;                    /* AP=3 in all four, C+B set, small page */
    return 0;
}

/* identity-map what the replacement code itself needs: the blob and its stacks, the heap, and the
 * register window (1 MiB sections) */
void mmu_prepare(u32 ttb)
{
    volatile u32 *l1 = (volatile u32 *)ttb;
    for (u32 mb = 0x7; mb <= 0x7; mb++) if (!l1[mb]) l1[mb] = (mb << 20) | 0xC0E;
    for (u32 mb = 0x10; mb < 0x40; mb++) if (!l1[mb]) l1[mb] = (mb << 20) | 0xC0E;
    for (u32 mb = 0x800; mb < 0x810; mb++) if (!l1[mb]) l1[mb] = (mb << 20) | 0xC02;
}

/* ---------- interrupt posture, page frames, address translation ---------- */

/* 0x2E7AC(posture): 1 = interrupts enabled, 0 = disabled; returns the previous posture */
u32 hp_int_control(u32 enable)
{
    u32 cpsr;
    __asm__ volatile ("mrs %0, cpsr" : "=r"(cpsr));
    u32 old = (cpsr & 0x80) ? 0 : 1;
    if (enable) __asm__ volatile ("mrs r1, cpsr\n bic r1, r1, #0x80\n msr cpsr_c, r1" ::: "r1", "memory");
    else        __asm__ volatile ("mrs r1, cpsr\n orr r1, r1, #0x80\n msr cpsr_c, r1" ::: "r1", "memory");
    return old;
}

/* 0x29E64(&index, count, class, mode): find `count` free consecutive entries in a class's page bitmap and take
 * them. mode 0 = virtual address window (classes 2 and 3: the first window of region 0 and 1; 4 and 5: the second),
 * mode 1 = physical frames (regions 0 and 1).
 * The first window runs from its base up to the start of the firmware image, so that is how many entries it has;
 * the second window is not used. Entries come back through 0x2B846 (one) and 0x2B850 (several); frames are not
 * counted, there are always enough. */
#define WINDOW_PAGES 128
#define WINDOW2_PAGES 512
static u32 bm_bits[6][WINDOW2_PAGES / 32];
static u32 window_pages(u32 cls) { return cls >= 4 ? WINDOW2_PAGES : WINDOW_PAGES; }
/* The firmware's second window of region 0 sits at 0x80000, on top of the first window and the firmware image, which
   a flat address space cannot honour; move it to free RAM (the firmware reads the row each time it uses the window). */
static void place_second_window(void)
{
    volatile u32 *row = (volatile u32 *)0x1D0B4;
    if (row[4] != 0x1800000u) { row[4] = 0x1800000u; row[5] = WINDOW2_PAGES; row[6] = 0; }
}
/* Physical frames: region 0's frames are the RAM from the window base (0x35000) up to the firmware image at 0xE8000, so a
   frame index is only valid below FRAME_PAGES0; they come back through the same two entry points as the window entries.
   (They used to be handed out from a counter and never taken back: after about 180 allocations, freed or not, the
   heap's pages landed inside the firmware image and the calculator stopped.) Region 1's frames live in the second RAM
   (plenty of room). */
#define FRAME_PAGES0 179
#define FRAME_PAGES1 4096
static u32 frame_bits0[(FRAME_PAGES0 + 31) / 32], frame_bits1[FRAME_PAGES1 / 32];
static u32 frame_pages(u32 cls) { return cls ? FRAME_PAGES1 : FRAME_PAGES0; }
static u32 *frame_bits(u32 cls) { return cls ? frame_bits1 : frame_bits0; }

u32 hp_bitmap_alloc(u32 *idx, u32 count, u32 cls, u32 mode)
{
    if (mode == 1) {
        if (cls > 1 || count == 0 || count > frame_pages(cls)) return 1;
        u32 *fb = frame_bits(cls);
        for (u32 start = 0; start + count <= frame_pages(cls); start++) {
            u32 n = 0;
            while (n < count && !(fb[(start + n) >> 5] & (1u << ((start + n) & 31)))) n++;
            if (n == count) {
                for (n = 0; n < count; n++) fb[(start + n) >> 5] |= 1u << ((start + n) & 31);
                *idx = start;
                return 0;
            }
            start += n;
        }
        return 1;
    }
    if (cls < 2 || cls > 5 || count == 0 || count > window_pages(cls)) return 1;
    if (cls == 4) place_second_window();
    u32 *bm = bm_bits[cls];
    for (u32 start = 0; start + count <= window_pages(cls); start++) {
        u32 n = 0;
        while (n < count && !(bm[(start + n) >> 5] & (1u << ((start + n) & 31)))) n++;
        if (n == count) {
            for (n = 0; n < count; n++) bm[(start + n) >> 5] |= 1u << ((start + n) & 31);
            *idx = start;
            return 0;
        }
        start += n;                  /* skip past the taken entry that stopped the run */
    }
    return 1;
}
/* 0x2B850(class, index, count): give entries back; 0x2B846(class, index): one entry */
void hp_bitmap_free(u32 cls, u32 idx, u32 count)
{
    if (cls < 2) { u32 *fb = frame_bits(cls); for (u32 i = idx; i < idx + count && i < frame_pages(cls); i++) fb[i >> 5] &= ~(1u << (i & 31)); return; }
    if (cls > 5) return;
    for (u32 i = idx; i < idx + count && i < window_pages(cls); i++) bm_bits[cls][i >> 5] &= ~(1u << (i & 31));
}
void hp_bitmap_free1(u32 cls, u32 idx) { hp_bitmap_free(cls, idx, 1); }

/* 0x2A15C(va, window, 1, bytes, &row, &region, &index): which window page a virtual address is. The firmware keeps
 * one 28-byte row per region at 0x1D0B4: the first window starts at row[1] + row[2], the second at row[4] + row[6].
 * Returns 0 and fills in the row, the region and the page's index in the window; 1 when the address is in neither. */
u32 hp_window_page(u32 va, u32 window, u32 one, u32 bytes, u32 *row_out, u32 *region_out, u32 *index_out)
{
    (void)one; (void)bytes;
    if (window != 1 && window != 3) return 1;
    for (u32 region = 0; region < 2; region++) {
        const u32 *row = (const u32 *)(0x1D0B4 + region * 28);
        u32 base = window == 1 ? row[1] + row[2] : row[4] + row[6];
        u32 pages = window == 1 ? WINDOW_PAGES : (region == 0 ? WINDOW2_PAGES : 0);
        if (va >= base && va - base < pages * 4096u) {
            *row_out = (u32)row; *region_out = region; *index_out = (va - base) >> 12;
            return 0;
        }
    }
    return 1;
}
u32 hp_frame_pool(u32 kind) { (void)kind; return 1000; }   /* 0x2BA6E: free frames left in the class */
u32 hp_frame_count(u32 kind, u32 n) { (void)kind; (void)n; return 0; }  /* 0x2B962, 0x2B846 */

/* 0x29F9A(va, &pa): virtual to physical through the firmware's own tables; 0 = found */
u32 hp_va_to_pa(u32 va, u32 *pa)
{
    u32 l1 = *(volatile u32 *)(0x800C0000 + ((va >> 20) << 2));
    if ((l1 & 3) == 2) { *pa = (l1 & 0xFFF00000) | (va & 0xFFFFF); return 0; }
    if ((l1 & 3) != 1) return 1;
    u32 l2 = *(volatile u32 *)((l1 & 0xFFFFFC00) + (((va >> 12) & 0xFF) << 2));
    if ((l2 & 3) == 0) return 1;
    *pa = (l2 & 0xFFFFF000) | (va & 0xFFF);
    return 0;
}
u32 hp_nop0(void) { return 0; }

/* ---------- LCD panel interface and time ---------- */
static u32 vt_us;
u32 hp_time_us(void) { vt_us += 3; return vt_us; }                       /* 0x2E89C */
u32 hp_time_elapsed(u32 start, u32 delta) { vt_us += 25; return (u32)(vt_us - start) >= delta; }   /* 0x2E8A2 */
u32 hp_ret0(void) { return 0; }
/* 0x2DCD6(&handle): create a lock; the firmware only compares the handle with -1 */
u32 hp_lock_create(u32 *h) { *h = 1; return 0; }
/* 0x2D18E(rs, buf, count): one write of 32-bit values to the panel: rs 0 = command, 1 = data */
u32 hp_lcd_write(u32 rs, const u32 *buf, u32 count)
{
    volatile u32 *dev = (volatile u32 *)(0x800F0100 + (rs ? 4 : 0));
    for (u32 i = 0; i < count; i++) *dev = buf[i];
    return 0;
}

/* patch at 0x1A38DA in the readable image: font index from the language setting (defaults to the first font) */
void font_index(u32 *p)
{
    /* the original: a zero index takes the interface mode field (+0x580) as its default; every index is stored one less */
    if (*p == 0) { u32 ui = *(volatile u32 *)0x91A4; u32 mode = ui ? *(volatile u32 *)(ui + 0x1B4 + 0x3CC) : 0; *p = mode ? mode - 1 : 1; }   /* mode 0 = not set yet: the large font, as in a fresh calculator */
    else *p = *p - 1;
}

/* 0x24B38(id, u16 *out): platform status query. id 6 = power key state: 2 means held after the long-press delay */
u32 hp_status_query(u32 id, unsigned short *out)
{
    *out = (id == 6) ? 2 : 0;
    return 0;
}

/* 0x2D8FA(id): post an event word to the primary thread's queue */
extern u32 tx_queue_send(u32 queue, const void *msg, u32 wait);
u32 hp_post_event(u32 id)
{
    u32 m = id;
    return tx_queue_send(0xA38C, &m, 0);
}

/* 0x24274(source): frequency in kHz of a clock source (0 = the CPU PLL after its fractional divider) */
u32 hp_clock_source(u32 src) { (void)src; return 360000; }

/* 0x26E68: 64-bit microsecond counter (virtual time: every call advances it) */
unsigned long long hp_time64(void) { vt_us += 3; return vt_us; }

/* 0x294F0 / 0x294C4(ms): milliseconds to ThreadX ticks (10 ms each, rounded up) */
u32 hp_ms_to_ticks(u32 ms) { return ms == 0 ? 0 : (ms + 9) / 10; }

/* 0x13A7BE (application): wait for a key code on the primary queue; the very first call reports the ON key,
   which is what woke the calculator */
extern u32 tx_queue_receive(u32 queue, u32 dest, u32 wait);
static int boot_key_pending = 1;
u32 hp_key_get(u32 timeout)
{
    static u32 calls;
    if (timeout == 500) *(volatile u32 *)0x01EFE0F0 = (u32)__builtin_return_address(0);
    if (boot_key_pending) {
        boot_key_pending = 0;
        /* The platform layer tells the interface which display it runs on; the firmware keeps that in a mode field of its interface
           object (+0x580). Mode 2, the 256x127 panel, makes the list editors start with BIG on and gives the text cursor its shape;
           left at 0 there is no cursor at all. */
        u32 ui = *(volatile u32 *)0x91A4;
        if (ui) {
            *(volatile u32 *)(ui + 0x1B4 + 0x3CC) = 2;
            *(volatile u8 *)(ui + 0x1B4 + 0x1C4) = 1;      /* Home Modes "Textbook display" (set by 0x157D96): on in a fresh calculator */
        }
        return 0x2E;
    }
    calls++;
    if (calls == *(volatile u32 *)0x1EFE004) return *(volatile u32 *)0x1EFE000;   /* harness-injected test key */
    /* wait in one-tick slices so that keys from the emulator's keypad (0x800F0020) are seen promptly */
    u32 wait = timeout == 0xFFFFFFFFu ? 0xFFFFFFFFu : hp_ms_to_ticks(timeout);
    for (;;) {
        u32 k = *(volatile u32 *)0x800F0020;
        if (k) return k & 0xFF;        /* the register gives 0x100 | code, 0 = none (code 0 is F1) */
        u32 msg = 0;
        if (tx_queue_receive(0xA38C, (u32)&msg, 1) == 0) return msg & 0xFF;
        if (wait != 0xFFFFFFFFu && wait-- <= 1) {
            /* -1 = timeout, as the original returns (the editor blinks its cursor on it). The start-up key poll (the loop at 0x10BAF8,
               a zero wait repeated with 25 ms sleeps) must keep getting an immediate "no key" instead: given -1 it sleeps and polls
               for about 0.6 s while the hourglass shows, and a key pressed then is eaten by that poll. */
            if (timeout == 0 && (u32)__builtin_return_address(0) == 0x10bb11) return 0xFF;
            return 0xFFFFFFFFu;
        }
    }
}

/* Persistent fields of the firmware (0x26CE6 get, 0x26D00 set): small numbered values that survive a restart on
   the real calculator (battery-backed RTC bits in the SDK).  They live at a fixed address so that the page can
   save and restore them together with the rest of the memory. */
#define SETTINGS ((volatile u32 *)0x01E80000)
u32 hp_setting_get(u32 id, u32 *out)
{
    if (id >= 64) return 1;
    if (out) *out = SETTINGS[1 + id];
    return 0;
}
u32 hp_setting_set(u32 id, u32 value)
{
    if (id >= 64) return 1;
    SETTINGS[1 + id] = value;
    return 0;
}

/* 0xF5EDA(level, format, a, b, ...): send the format string and the first two arguments to the debug port
   (the emulator prints them when asked to; otherwise they vanish). */
void hp_log(u32 level, const char *fmt, u32 a, u32 b)
{
    volatile u32 *port = (volatile u32 *)0x800F0300;
    if (fmt < (const char *)0x1000) return;
    for (const char *p = fmt; *p && p - fmt < 200; p++) *port = (u8)*p;
    *port = 1000 + (a & 0xFFFF);  *port = 2000; *port = a; *port = b; *port = 3000; *port = level;
}

/* Byte-order helpers of the file system code: little-endian fields of a buffer, any alignment.
   get8/16/32 (buffer, offset); put8/16/32 (buffer, value, offset). */
u32 hp_get8(const u8 *b, u32 o) { return b[o]; }
u32 hp_get16(const u8 *b, u32 o) { return b[o] | (u32)b[o + 1] << 8; }
u32 hp_get32(const u8 *b, u32 o) { return b[o] | (u32)b[o + 1] << 8 | (u32)b[o + 2] << 16 | (u32)b[o + 3] << 24; }
void hp_put8(u8 *b, u32 v, u32 o) { b[o] = (u8)v; }
void hp_put16(u8 *b, u32 v, u32 o) { b[o] = (u8)v; b[o + 1] = (u8)(v >> 8); }
void hp_put32(u8 *b, u32 v, u32 o) { b[o] = (u8)v; b[o + 1] = (u8)(v >> 8); b[o + 2] = (u8)(v >> 16); b[o + 3] = (u8)(v >> 24); }

/* strlen (0x29430) and the wide-string append (0x2D158: dst, src, UTF-16) of the C library */
u32 hp_strlen(const char *s) { u32 n = 0; while (s[n]) n++; return n; }
unsigned short *hp_wcscat(unsigned short *d, const unsigned short *s)
{
    unsigned short *p = d;
    while (*p) p++;
    while ((*p++ = *s++)) ;
    return d;
}

/* 0x29504(n): n % 10 in r0 and n / 10 in r1 (digit extraction of the number printer) */
unsigned long long hp_divmod10(u32 n)
{
    u32 q = n / 10;
    return (unsigned long long)(n - q * 10) | (unsigned long long)q << 32;
}

/* 0x29374(a, b, n): memcmp */
int hp_memcmp(const void *a, const void *b, u32 n)
{
    const u8 *x = a, *y = b;
    for (; n; n--, x++, y++) if (*x != *y) return *x - *y;
    return 0;
}

/* 0x294C4, 0x294F0(n): n / 10 (the number printer computes the digit as n - 10 * quotient) */
u32 hp_div10(u32 n) { return n / 10; }

/* 0x2980C(): address of the C library's errno */
static int errno_value;
int *hp_errno_addr(void) { return &errno_value; }

/* division by zero: the firmware's own library carries on with a zero result instead of stopping the program */
int __aeabi_idiv0(int r) { return r; }
long long __aeabi_ldiv0(long long r) { return r; }

/* 0x294B4: remainder of a signed division; r0 = divisor, r1 = dividend */
int hp_srem(int divisor, int dividend) { return divisor == 0 ? 0 : dividend % divisor; }
