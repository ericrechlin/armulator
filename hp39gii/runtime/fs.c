/* A small RAM file store behind the file functions the applications call.
 *
 * The firmware's own FAT code reaches the data drive through functions that live in the part of the
 * firmware that cannot be read, so the calls the applications make (open, read, write, close, size, find
 * first / next, delete) are answered here, from files kept in memory.  The files are part of the machine
 * state, so they stay as long as the calculator's memory does.  File names are UTF-16 strings, compared
 * without regard to case. */
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define MAXFILES 96
#define MAXHANDLES 24
#define NAMELEN 64
#define STORE_BASE 0x40100000u
/* The memory from here on belongs to the firmware: the core puts the pool the firmware keeps at 0xEE000000 there
   (DEMAND_BASE in core/src/bus.rs). */
#define STORE_END  0x41000000u
#define ERR_NOTFOUND 0xF0305004u
#define ERR_PARAM    0xF0305001u
#define ERR_FULL     0xF0305010u

struct file { u16 name[NAMELEN]; u32 size, cap, data; u8 used; };
struct handle { u8 kind; u8 write; u32 file, pos; };      /* kind: 0 free, 1 file, 2 directory search */

static struct file files[MAXFILES];
static struct handle handles[MAXHANDLES];
static u32 store_top = STORE_BASE;

static int lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static int same_name(const u16 *a, const u16 *b)
{
    for (int i = 0; i < NAMELEN; i++) {
        if (lower(a[i]) != lower(b[i])) return 0;
        if (!a[i]) return 1;
    }
    return 1;
}
static int find_file(const u16 *name)
{
    for (int i = 0; i < MAXFILES; i++) if (files[i].used && same_name(files[i].name, name)) return i;
    return -1;
}
static void copy_name(u16 *d, const u16 *s)
{
    int i;
    for (i = 0; i < NAMELEN - 1 && s[i]; i++) d[i] = s[i];
    d[i] = 0;
}
static int new_handle(void)
{
    for (int i = 0; i < MAXHANDLES; i++) if (!handles[i].kind) return i;
    return -1;
}
static void fs_copy(void *d, const void *s, u32 n)
{
    u8 *a = d; const u8 *b = s;
    if (!(((u32)a | (u32)b) & 3)) for (; n >= 4; n -= 4, a += 4, b += 4) *(u32 *)a = *(const u32 *)b;
    while (n--) *a++ = *b++;
}

/* Close the gaps that deleted files and files that had to move left behind: every file slides down to the end of
   the one before it, in the order they lie in.  Nothing outside this file holds an address in the store. */
static void compact(void)
{
    u32 cursor = STORE_BASE;
    for (;;) {
        struct file *next = 0;
        for (int i = 0; i < MAXFILES; i++) {
            struct file *f = &files[i];
            if (f->used && f->cap && f->data >= cursor && (!next || f->data < next->data)) next = f;
        }
        if (!next) break;
        if (next->data != cursor) { fs_copy((void *)cursor, (void *)next->data, next->size); next->data = cursor; }
        cursor += next->cap;
    }
    store_top = cursor;
}

/* make room for `need` bytes in the file; returns 0 when it worked */
static int reserve(struct file *f, u32 need)
{
    if (need <= f->cap) return 0;
    if (need > STORE_END - STORE_BASE) return -1;
    u32 cap = f->cap ? f->cap : 256;
    while (cap < need) cap *= 2;
    if (f->cap && f->data + f->cap == store_top) {              /* the last file grows where it is */
        if (f->data + cap > STORE_END) compact();               /* (it stays the last one) */
        if (f->data + cap > STORE_END) return -1;
        store_top = f->data + cap; f->cap = cap;
        return 0;
    }
    if (store_top + cap > STORE_END) compact();
    if (store_top + cap > STORE_END) return -1;
    u32 nd = store_top; store_top += cap;
    if (f->size) fs_copy((void *)nd, (void *)f->data, f->size);
    f->data = nd; f->cap = cap;
    return 0;
}

/* 0x3B0944(path, mode): "r", "w", "a", each with an optional "+" and "b"; returns a handle (>= 0) or an error code */
int hp_fopen(const u16 *path, const char *mode)
{
    int rd = mode[0] == 'r', wr = mode[0] == 'w', ap = mode[0] == 'a';
    if (!rd && !wr && !ap) return ERR_PARAM;
    int h = new_handle();
    if (h < 0) return ERR_FULL;
    int i = find_file(path);
    if (i < 0) {
        if (rd) return ERR_NOTFOUND;
        for (i = 0; i < MAXFILES && files[i].used; i++) ;
        if (i == MAXFILES) return ERR_FULL;
        files[i].used = 1; files[i].size = 0; files[i].cap = 0; files[i].data = 0;
        copy_name(files[i].name, path);
    } else if (wr) files[i].size = 0;
    handles[h].kind = 1; handles[h].file = i; handles[h].pos = ap ? files[i].size : 0;
    handles[h].write = wr || ap || mode[1] == '+' || mode[2] == '+';
    return h + 3;
}
static struct handle *hnd(int h, int kind)
{
    h -= 3;
    if (h < 0 || h >= MAXHANDLES || handles[h].kind != kind) return 0;
    if (kind == 1 && handles[h].file == MAXFILES) return 0;     /* deleted while it was open */
    return &handles[h];
}
/* 0x29000(handle, buffer, count): bytes read */
int hp_fread(int h, void *buf, u32 n)
{
    struct handle *p = hnd(h, 1);
    if (!p) return -1;
    struct file *f = &files[p->file];
    if (p->pos >= f->size) return 0;
    if (n > f->size - p->pos) n = f->size - p->pos;
    fs_copy(buf, (void *)(f->data + p->pos), n);
    p->pos += n;
    return n;
}
/* 0x28F76(handle, buffer, count): bytes written */
int hp_fwrite(int h, const void *buf, u32 n)
{
    struct handle *p = hnd(h, 1);
    if (!p || !p->write) return -1;
    struct file *f = &files[p->file];
    if (n > STORE_END - STORE_BASE || reserve(f, p->pos + n)) return -1;
    fs_copy((void *)(f->data + p->pos), buf, n);
    p->pos += n;
    if (p->pos > f->size) f->size = p->pos;
    return n;
}
/* 0x28F58(handle): close a file or a directory search */
int hp_fclose(int h)
{
    h -= 3;
    if (h < 0 || h >= MAXHANDLES || !handles[h].kind) return ERR_PARAM;
    handles[h].kind = 0;
    return 0;
}
/* 0x1089D4(handle): size of the open file */
int hp_fsize(int h)
{
    struct handle *p = hnd(h, 1);
    return p ? (int)files[p->file].size : -1;
}
/* 0x3B0828(path): delete */
int hp_fremove(const u16 *path)
{
    int i = find_file(path);
    if (i < 0) return ERR_NOTFOUND;
    files[i].used = 0;
    /* a handle still open on it can only be closed: the entry and the room may soon be another file's */
    for (int h = 0; h < MAXHANDLES; h++) if (handles[h].kind == 1 && handles[h].file == (u32)i) handles[h].file = MAXFILES;
    if (files[i].cap && files[i].data + files[i].cap == store_top) store_top = files[i].data;
    return 0;
}

/* directory search: 0x3B0D58(result record, pattern) starts it at the first file; 0x3B0BA8(handle, record)
   moves on (0 = there is another file); 0x3B0728(handle, size, buffer) gives the current name.  The record's
   word at +0xC is the capacity of the name buffer in characters. */
static int next_used(int from)
{
    while (from < MAXFILES && !files[from].used) from++;
    return from;
}
int hp_findfirst(u32 *rec, const char *pattern)
{
    (void)pattern;
    int h = new_handle();
    if (h < 0) return ERR_FULL;
    int i = next_used(0);
    if (i >= MAXFILES) return ERR_NOTFOUND;
    handles[h].kind = 2; handles[h].file = i; handles[h].pos = 0;
    rec[3] = NAMELEN;
    return h + 3;
}
int hp_findnext(int h, u32 *rec)
{
    struct handle *p = hnd(h, 2);
    (void)rec;
    if (!p) return ERR_PARAM;
    int i = next_used(p->file + 1);
    if (i >= MAXFILES) return ERR_NOTFOUND;
    p->file = i;
    return 0;
}
int hp_findname(int h, u32 size, u16 *buf)
{
    struct handle *p = hnd(h, 2);
    u32 i = 0;
    if (!p) return ERR_PARAM;
    for (; i + 1 < size && files[p->file].name[i]; i++) buf[i] = files[p->file].name[i];
    buf[i] = 0;
    return 0;
}
/* directory creation and the one-time set-up of the data folder: nothing to do */
int hp_mkdir(void) { return 0; }
