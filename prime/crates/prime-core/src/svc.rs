// SPDX-License-Identifier: GPL-2.0-or-later
//! BESTA service layer — high-level emulation of the firmware's SVC boundary.
//!
//! `Cpu::svc` delegates here and stores our return value in `r0`. Ownership:
//! this file belongs to the services workstream; the CPU decoder workstream
//! must not edit it.
//!
//! # The call ABI (evidence: the veneer table itself)
//!
//! The firmware never issues a bare `svc` at a call site. Every SDKLIB entry
//! point is a 12-byte veneer in one contiguous table. For
//! HP's `armfir.elf` (firmware 2.4.2) that table starts at `0x307fbbe4` and holds 742
//! entries, one per service `0x10000 ..= 0x102e5`, stride 12:
//!
//! ```text
//!   +0  e92d0001   push {r0}      ; spare word (arg-marshalling slot)
//!   +4  e92d4000   push {lr}      ; [sp] = return address
//!   +8  ef0100f8   svc  #0x100f8  ; the service number, ARM encoding
//! ```
//!
//! So at `svc` time `sp` is `caller_sp - 8`, `[sp]` is the return address,
//! `[sp+4]` is the saved `r0`, and stack arguments of the service live at
//! `[sp+8]`, `[sp+12]`, …
//!
//! Therefore a service does **not** return to `svc+4`: it returns straight to
//! the caller ("exception return"). We detect the veneer by its two prologue
//! words so that a hypothetical inline `svc` still falls through to `svc+4`.
//! This is the only CPU state we touch, and we touch it through the public
//! `Cpu` fields the seam already hands us (no changes to `cpu.rs`). `Soc` models
//! the same convention behind its own `besta_gates` switch and explicitly gives
//! way when the dispatcher has already redirected `pc`, so the frame is popped
//! exactly once. Ownership can be handed back with [`set_gate_return`]; the
//! service layer keeps it because only a service knows whether it returns at
//! all.
//!
//! # Object model
//!
//! Descriptors are allocated from a bump arena carved out of DRAM below the
//! firmware stack, and handed to the guest as plain pointers (the handle *is*
//! the address, so repeat calls with the same handle always find the same
//! object). Kinds and magics follow the reversed structures:
//!
//! | object           | size | +0  dispatch | magic       | other fields                    |
//! |------------------|------|--------------|-------------|---------------------------------|
//! | `thread_t`       | 0x54 | stub\|1      | +0x04 0x100 | +0x0c exit, +0x10 last error, +0x18 start fn, +0x24 stack, +0x20 flags, +0x22 priority |
//! | `semaphore_t`    | 0x14 | stub\|1      | +0x04 0x200 | +0x08 count (u16)               |
//! | `event_t`        | 0x10 | stub\|1      | +0x0c 0x201 | +0x04 flag, +0x08 latch_on (u16) |
//! | `critical_section_t` | 0x14 | stub\|1  | +0x04 0x202 | +0x08 entered count, +0x0c owner |
//! | `msgque_t`       | 0x20 | stub\|1      | +0x0c 0x202 | +0x04 depth, +0x08 capacity      |
//!
//! **The first word is a real, executable address**, not a magic constant: it
//! points at a 16-byte cell of the stub page (see `State::stub`) holding
//! `movs r0,#0 ; bx lr`, so `blx [object]` returns 0 instead of jumping to
//! `0x201` and faulting. Each kind gets its own cell so a debugger can tell
//! them apart, and every slot the layer fills is journalled ([`slots`]) so
//! "who left this pointer zero?" is answerable. The reversed magic is preserved
//! in its own field because the firmware compares against it.

//! ## What the measurements said about zero callback slots
//!
//! A bring-up measurement once ended at a wall of `blx r2` with `r2 = 0` inside the
//! firmware's dispatcher. Two facts pin it down, both reproducible from
//! `crates/prime-core/tests/svc_blx_probe.rs` (which finds the call site by its
//! encoding rather than by an address):
//!
//! * the `blx` that reaches that dispatcher has `H = 1`, so its Thumb target is
//!   the dispatcher's prologue, but the interpreter used to land two bytes lower, on the
//!   previous function's loop back edge, so the prologue never ran and `[sp,#40]`
//!   was not the argument slot the body thinks it is;
//! * entering correctly (the "shadow run") moved the wall on, and the
//!   `[sp,#40]` slot then read `0x345ff000` — the initial
//!   top of DRAM, i.e. the word *above* the outermost frame, which nothing has
//!   ever written: the firmware's `_start` expects an OS-provided initial stack
//!   frame that the HLE boot does not build.
//!
//! Both are outside this file (decoder and SoC boot respectively); the service
//! layer's part is to make every pointer it hands out real, which it now does.
//!
//! # The mask state and the blocked waits (spec §8.4)
//!
//! The timer's delivery gate is set by `InterruptInitialize`/`Enable` and
//! cleared by `InterruptDisable`. This layer's contract: the delivery site honours the firmware's mask state — the irq
//! disabled **or** a critical section held ([`critical_depth`]) — and the
//! suppression is *reported*, never silently dropped. The same honesty
//! covers waits: a serial core answers every wait at once (`WAIT_RESULT_TIMEOUT`
//! when the object cannot satisfy it), so an unsatisfiable wait is
//! *reported as a block* ([`wait_blocks`]) instead of burning budget
//! invisibly.

//! # Service table implemented here (number → name → behaviour)
//!
//! Everything below is real; anything else returns 0, is counted, and is
//! reported through [`unimplemented`] so the next gap is always named.
//!
//! ```text
//! 0x10000 OSCreateThread      (fn,arg,stack,defer) → thread_t* (magic 0x100, flags/prio filled)
//! 0x10001 OSTerminateThread   (thr,code) → 0, records exit code at +0x0c
//! 0x10002 OSSetThreadPriority (thr,prio) → 1, stores prio at +0x22
//! 0x10003 OSGetThreadPriority (thr) → prio (+0x22), 0 if handle invalid
//! 0x10004 OSSuspendThread     (thr) → 1, sets suspended flag
//! 0x10005 OSResumeThread      (thr) → 1, clears suspended flag
//! 0x10006 OSWakeUpThread      (thr) → 1, no-op (nothing is ever blocked)
//! 0x10007 OSExitThread        () → 0; the calling thread cannot be unwound here
//! 0x10008 OSSleep             (ms) → ms, advances the virtual clock
//! 0x10009 OSCreateSemaphore   (init) → semaphore_t* (magic 0x200, count at +8)
//! 0x1000a OSWaitForSemaphore  (sem,timeout) → 0x83 resolved (count--), 0x82 if
//!                              the count is 0 (cannot block in a serial core)
//! 0x1000b OSReleaseSemaphore  (sem) → 1, count++ (saturating at 0x7fff)
//! 0x1000c OSCloseSemaphore    (sem) → 1, release slot
//! 0x1000d OSCreateEvent       (latch_on,flag) → event_t* (magic 0x201)
//! 0x1000e OSWaitForEvent      (ev,timeout) → 0x83 resolved + auto-reset unless
//!                              latch_on; 0x82 when clear; 0x84 bad handle
//! 0x1000f OSSetEvent          (ev) → 1, flag=1
//! 0x10010 OSResetEvent        (ev) → 1, flag=0
//! 0x10011 OSCloseEvent        (ev) → 1, release slot
//! 0x10012 OSInitCriticalSection (cs) → 0, magic 0x202 + zeroed counters
//! 0x10013/14/15 Enter/Leave/DeleteCriticalSection → 0, nesting counter only
//! 0x10016 OSSetLastError      (err) → 0
//! 0x10017 OSGetLastError      () → last error (0 = success)
//! 0x10018 OSCreateMsgQue      (depth) → msgque_t* (magic 0x202, real ring)
//! 0x10019 OSPostMsgQue        (q,msg) → 1 queued / 0 full
//! 0x1001a OSSendMsgQue        (q,msg) → same as post (never blocks)
//! 0x1001b OSPeekMsgQue        (q) → 1 if a message is waiting, else 0
//! 0x1001c OSGetMsgQue         (q,out) → 1 and *out = msg, 0 if empty
//! 0x1001d OSCloseMsgQue       (q) → 1
//! 0x1001e InterruptInitialize (irq,arg,fn) → 1, remembers fn per irq and
//!                              enables the timer's irq
//! 0x1001f InterruptEnable      (irq) → 1, opens the timer's delivery mask
//! 0x10020 InterruptDisable    (irq) → 1, closes it
//! 0x10021/22 Interrupt Done/SetMode → 1 (no-ops)
//! 0x10023/24 Disable/EnableAutoSync → 0
//! 0x10025 getvect             (vec) → callable "return 0" stub | 1, stable per
//!                              vector (the firmware installs it as a default
//!                              handler and must not land in zeroed RAM)
//! 0x10026 setvect             (vec,handler) → 0
//! 0x10027 GetLCDContrast      () → remembered contrast (default 0x40)
//! 0x10028 SetLCDContrast      (value) → 0, remembered
//! 0x10029 LCDOn               () → 0, lcd_on = true
//! 0x1002a LCDOff              () → 0, lcd_on = false
//! 0x1002b CheckLCDOn          () → 1 while the panel is on, else 0
//! 0x1002e SetTimer1IntHandler (fn) → 0, remembered
//! 0x10030 GetTimer1IntHandler () → remembered fn (0 before any set)
//! 0x10037 lmalloc             (size) → zeroed arena block, 8-byte aligned
//! 0x10038 lcalloc             (n,size) → n*size zeroed bytes
//! 0x10039 lrealloc            (ptr,size) → resized block, old bytes preserved
//! 0x1003a _lfree              (ptr) → ptr; last block rolls the bump pointer back
//! 0x1003f GetEvent             (event*) → writes the 124-byte UI packet; key/touch
//!                              packets come from the deterministic input queue
//! 0x100a5 GetSysTime          (struct*) → struct*, 8 consecutive u16 fields
//!                              (2-byte stride), from the feed's rtc_epoch_secs
//!                              (see below)
//! 0x100a9 GetLanguageType     () → 1 (English), a plain setting
//! 0x100c1 GetMasterIDInfo     (info*) → 0; the 172-byte identity block: version
//!                              at +0x28, the feed's serial as a string at +0x3a,
//!                              u16 1s at +0x6e/+0x70
//! 0x100eb FSGetDiskRoomState  (unk0, info*) → 0; the free u32 at info+52 is
//!                              the attached workspace's measurement (0 with none)
//! 0x10119 GetCurrentPathA     () → `\\.\ARMFIR.ROM`, the running program
//! 0x10145 AllocBlock          (size) → same as lmalloc (name-only evidence:
//!                              the reversed prototype is unknown)
//! ```
//!
//! ## Boot-path services (found by measuring, then implemented)
//!
//! The order below is the order the 2025 firmware actually calls them during its
//! early boot; each one was added because a measurement showed it as the next
//! unimplemented number.
//!
//! ```text
//! 0x102a1 WriteComDebugMsg    (fmt,…) → 0; the format string is kept (max 8) so
//!                              an HLE boot log can be inspected
//! 0x10286 _LoadLibraryA       R5: see the spec
//! 0x10287 _GetModuleFileNameA (handle,buf,len) → 0 and writes
//!                              "A:\WINDOW\SYSTEM\SDKLIB.DLL" for the magic handle
//! 0x10293 _FindResourceW      (module,name,type) → 0: an HLE image carries no
//!                              resource section, so nothing is ever found
//! 0x10297 _FreeLibrary        (handle) → 1 for the magic handle, else 0
//! 0x102cb GetApplicationHeadInfoA (path,info) → 0 and zeroes the 0x84-byte
//!                              loader_applet_info_t (no applet ROM spec exists)
//! 0x1011a ProgramIsRunningA   (path) → 152-byte process descriptor with
//!                              +0x58 = 1 (running) and +0x70 = the dummy.DAT
//!                              stream; stable for the whole boot
//! 0x100c5 _afnsplit           (path,drive*,dir*,base*,suffix*) → FNSPLIT_* mask
//!                              (0x01 drive, 0x02 dir, 0x04 name, 0x08 suffix) and
//!                              writes the four DOS 8.3 parts into guest RAM
//! 0x100c6 _afnmerge           (path*,drive,dir,base,suffix) → mask, rebuilds
//!                              the path (adds the `:` a bare drive lacks)
//! 0x100ec _OpenFile           (path,mode) → address of a 32-byte guest descriptor,
//!                              0 (and last error 0x02) when there is no such file
//! 0x100ef _CloseFile          (handle) → 1, releases the handle
//! 0x100cb _filesize           (handle) → the open file's size (real bytes for
//!                              workspace files, 0 for built-in entries)
//! 0x100f0 _ReadFile           (handle,buf,n) → n bytes copied from the cursor,
//!                              which advances; 0 at EOF
//! 0x102a7 CreateFile          R5: see the spec
//! 0x102ac DeviceIoControl      R5: see the spec
//! 0x102ad CloseHandle          R5: see the spec
//! 0x100e3 _agetcurdir         (buf,len) → writes "A:\", returns the length
//! 0x10270 _wfindfirst         (UTF16 pattern, ctx*, attrib_mask) → 0 when the
//!                              first match was written into the context, -1
//!                              when the directory or pattern yields nothing.
//!                              The context's opaque word (+0x00) carries an
//!                              emulator-side index, never a host pointer.
//! 0x10271 _wfindnext          (ctx*) → 0 on the next match, -1 when the
//!                              enumeration is exhausted. Names are reported
//!                              through guest buffers the layer owns: a
//!                              generated 8.3 short name plus the full long
//!                              name in UTF-16, so what the guest reads back
//!                              is always a name `Vfs::resolve` accepts.
//! 0x100da _findclose          (ctx*) → 0, frees the scan slot the context's
//!                              opaque word names and zeroes the 0x28-byte
//!                              context; -1 for a NULL ctx, and an unknown id
//!                              is a no-op 0.
//! 0x10277 _wmkdir             (wide path) → 0 / -1: one level in the attached
//!                              workspace, so the OS's own directory writes
//!                              survive within a boot
//! ```
//!
//! ## The file table, honestly
//!
//! `prime-core` compiles for wasm, so the service layer cannot read host files
//! at *runtime*: the byte source is the workspace, loaded once by the driver
//! ([`attach_workspace`], `Vfs::from_dir` at attach time) and owned by the
//! service layer from then on. `_OpenFile` and `CreateFile` resolve the path
//! against it and keep the real bytes in an emulator-side [`OpenFile`]; with
//! no workspace attached, `_OpenFile` falls back to a tiny in-RAM table (the
//! drive root, `DUMMY.DAT`, `WINDOW`, `WINDOW\SYSTEM`, `SDKLIB.DLL`) whose
//! entries all have length 0, which is enough for the firmware's probes to
//! take its "opened it, it is empty" paths instead of dereferencing a NULL
//! handle — and keeps a no-workspace boot on exactly the paths it always
//! took. The find services answer their error contract (`-1`) instead.
//!
//! `GetSysTime` fills the 16-byte struct `{Year,Month,DayOfWeek,Day,Hour,
//! Minute,Second,Milliseconds}` — eight *consecutive* `u16` fields, 2-byte
//! stride — from a deterministic virtual
//! clock: the feed's `rtc_epoch_secs` (the firmware build date 2025-01-31
//! 12:00:00 by default) plus one millisecond per 1000 executed instructions
//! plus accumulated `OSSleep` time. Deterministic output keeps traces
//! reproducible; nothing reads the host clock.
//!
//! # Reporting
//!
//! Every distinct number is counted with its first call site. [`usage`] returns
//! the list in first-hit order, [`report`] renders it, [`unimplemented`] lists
//! only the gaps. A driver prints it with:
//!
//! ```ignore
//! println!("{}", prime_core::svc::report());
//! ```

use crate::cpu::Cpu;
use crate::vfs::{Entry, Vfs};
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::sync::atomic::{AtomicBool, Ordering};

// ---------------------------------------------------------------------------
// ABI / encoding constants
// ---------------------------------------------------------------------------

/// First SDKLIB service number (`SDKLIB_OSCreateThread`).
pub const SYS_FIRST: u32 = 0x1_0000;
/// Last SDKLIB service number in the veneer table.
pub const SYS_LAST: u32 = 0x1_02e5;

/// `push {r0}` — first word of every SDKLIB veneer.
const VENEER_PUSH_R0: u32 = 0xe92d_0001;
/// `push {lr}` — second word of every SDKLIB veneer.
const VENEER_PUSH_LR: u32 = 0xe92d_4000;

/// Kind codes of the runtime threading descriptors (Muteki `threading.h`,
/// `bxc_threading_kind_e`). The firmware compares them, so the values are
/// fixed. Muteki gives one code, `0x202`, to both critical sections and
/// queues; where in the descriptor the code sits depends on the object (see
/// the object table in the module documentation).
const KIND_THREAD: u32 = 0x100;
const KIND_SEMAPHORE: u32 = 0x200;
const KIND_EVENT: u32 = 0x201;
const KIND_CRITICAL_SECTION: u32 = 0x202;
const KIND_MESSAGE_QUEUE: u32 = 0x202;

/// Results of the waiting services (Muteki `threading.h`,
/// `bxc_wait_result_e`): timeout 0x82, then resolved and error in order.
const WAIT_RESULT_TIMEOUT: u32 = 0x82;
const WAIT_RESULT_RESOLVED: u32 = 0x83;
const WAIT_RESULT_ERROR: u32 = 0x84;

/// Last-error codes this layer sets. Muteki does not list the OS's own codes
/// (`errno.h` has none of these), so the values are our own choice; the
/// guest only tells them apart from zero.
const LAST_ERROR_NONE: u32 = 0;
const LAST_ERROR_NO_MEMORY: u32 = 0x66;
const LAST_ERROR_INVALID_HANDLE: u32 = 0x6e;
const LAST_ERROR_INVALID_FUNCTION: u32 = 1;

/// Sizes in bytes of the descriptors this layer allocates (the field offsets
/// it uses are in the module documentation).
const THREAD_BYTES: u32 = 0x54;
const SEMAPHORE_BYTES: u32 = 0x14;
const EVENT_BYTES: u32 = 0x10;
const CRITICAL_SECTION_BYTES: u32 = 0x14;
const MESSAGE_QUEUE_BYTES: u32 = 0x20;
/// Module handle `_LoadLibraryA` returns for `SDKLIB.DLL`.
const SDKLIB_MODULE: u32 = 0x4c49_4201;
/// `loader_applet_info_t` size.
const APPLET_INFO_SIZE: u32 = 0x84;
/// `PROGRAM_IS_RUNNINGA`'s process descriptor size.
const PROCESS_DESC_SIZE: u32 = 152;
/// The last error a failed file open reports: file not found (our own choice).
const LAST_ERROR_FILE_NOT_FOUND: u32 = 0x02;
/// The last error for an argument the service refuses (a null thread function,
/// a handle that is not ours): our own choice, 22.
const LAST_ERROR_INVALID_PARAMETER: u32 = 22;

/// The `\\?\` device-handle domain base. This layer's file handles live far
/// below (`0x1000 + index` for built-in entries, `0x2000 + n` upward for
/// workspace files) and its find handles are ids inside guest contexts, never
/// raw handle values, so the ranges cannot meet.
const DEVICE_HANDLE_BASE: u32 = 0x00d0_0000;
/// BACK `0x109`'s answer: the maximum backlight level.
const BACKLIGHT_MAX_LEVEL: u32 = 3;
/// BAT's answer: four float voltages. Our own choice: 3.9 V, a well-charged
/// lithium-ion cell (such a cell runs from about 3.0 V empty to 4.2 V full). The
/// home screen draws the same full battery for every value tried (2.0 to 4.1 V), so
/// the icon does not depend on this answer.
const BATTERY_VOLTS: f32 = 3.9;

/// `find_context_t` size in bytes: opaque words +0x00/+0x04, `filename_lfn`
/// +0x08, `filename` +0x0c, `filename2_alt` +0x10, `size` +0x14,
/// mtime/btime/atime +0x18/+0x1c/+0x20, `attrib_mask` +0x24, `attrib` +0x25.
const FIND_CONTEXT_SIZE: u32 = 0x28;
/// FAT attribute: the entry is a directory.
const ATTR_DIR: u32 = 0x10;
/// Live `_wfindfirst` enumerations allowed. `_findclose` frees a slot, so a
/// boot that closes what it opens stays small; the cap bounds a boot that
/// hammers `_wfindfirst` without closing.
const FIND_HANDLE_CAP: usize = 32;
/// Guest bytes reserved per find handle for the generated 8.3 short name.
const FIND_SFN_BYTES: u32 = 16;
/// Guest bytes reserved per find handle for the UTF-16 long name and its
/// `char*` mirror: `DOS_PATHNAME_MAX` leaves room for any single component
/// twice over, so the longest workspace name (26 characters) fits easily.
const FIND_LFN_BYTES: u32 = (DOS_PATHNAME_MAX * 2) as u32;
/// `MASTER_ID_INFO` block size: 172 bytes.
const MASTER_ID_SIZE: u32 = 172;
/// Offset of the version string inside the identity block.
const MASTER_ID_VERSION_AT: u32 = 0x28;
/// Offset of the serial string inside the identity block.
const MASTER_ID_SERIAL_AT: u32 = 0x3a;
/// The version string the identity block carries.
const MASTER_ID_VERSION: &str = "V0.050.640";

/// `THREAD_PRIORITY_NORMAL`.
const THREAD_PRIORITY_NORMAL: u32 = 8;
/// Flag bit in `thread_t::flags` meaning "created but not started".
const THREAD_FLAG_DEFERRED: u32 = 0x08;

/// Size of the rolling "most recent calls" window.
pub const RECENT_LEN: usize = 8;

/// Bump arena reserved for HLE objects, below the firmware stack.
/// Raised from 4 MiB to 16 MiB so virtual LCD panes (`~309 KB` each) and
/// interactive heap allocations have ample room inside the 64 MiB DRAM window.
const ARENA_BYTES: u32 = 16 * 1024 * 1024;
/// Stack headroom kept free above the arena (soc.rs puts sp at `ram_end - 0x1000`).
const STACK_RESERVE: u32 = 0x0004_0000;

/// The screen: its size and the layout of the screen header the firmware reads
/// (Muteki `draw/types/surface.h`, `lcd_surface_t`).
pub const LCD_WIDTH: u16 = 320;
pub const LCD_HEIGHT: u16 = 240;
pub const SCREEN_BITS_PER_PIXEL: u16 = 32;
pub const SCREEN_ROW_BYTES: u16 = 1280;
pub const SCREEN_HEADER_TAG: u16 = 0x5850;
/// Muteki `lcd_surface_encoding_e`: the pixels are stored as they are.
const SCREEN_ENCODING_RAW: u16 = 2;
pub const SCREEN_HEADER_BYTES: u32 = 0x14;
/// The cell that holds the header's address, padded to the header's alignment.
const SCREEN_CELL_BYTES: u32 = 0x10;
const LCD_DEFAULT_BK_COLOR: u32 = 0x00ff_ffff;
const LCD_DEFAULT_FG_COLOR: u32 = 0x0000_0000;
const LCD_DEFAULT_TRANSPARENT_COLOR: u32 = 0x00ff_00ff;

/// The active screen's geometry, read from the screen header in guest RAM.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ActiveLcdInfo {
    /// Guest address of the 4-byte cell that `GetActiveLCD` returns the address of.
    pub cell_va: u32,
    /// Guest address of the active screen's 20-byte header.
    pub header_va: u32,
    /// Guest address of the screen's pixel buffer (the header's buffer address).
    pub buffer_va: u32,
    pub width: u16,
    pub height: u16,
    pub bits_per_pixel: u16,
    pub row_bytes: u16,
    /// How the pixel buffer is encoded: 2 is raw pixels (Muteki `lcd_surface_encoding_e`).
    pub encoding: u16,
}
/// Bytes of the executable window reserved for the "return 0" stub page.
const STUB_MARGIN: u32 = 0x100;
/// Bytes per stub cell (two words used, room for a Thumb tail).
const STUB_CELL: u32 = 16;
/// Stub cells: 0 = generic (`getvect`), 1..=5 = one per object kind.
const STUB_PAGE_SLOTS: usize = 6;
/// How many object-slot fills the journal keeps.
const SLOT_JOURNAL: usize = 32;

/// Token stored in `Cpu::svc_heap` identifying *this* boot of the service layer.
///
/// The seam gives us one spare `u32` on the CPU. We use it as a generation
/// stamp instead of an allocator cursor: the allocator state lives in [`State`]
/// and needs to be dropped when a new CPU starts (`Soc::boot`), which is what a
/// generation mismatch means. Reading 0x0005e4c1 in a register dump therefore
/// says "service layer initialised for this boot".
const GENERATION: u32 = 0x0005_e4c1;

// ---------------------------------------------------------------------------
// Public reporting surface
// ---------------------------------------------------------------------------

/// One row of the service-usage table.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ServiceUse {
    /// SDKLIB number as issued by the firmware (`0x10008` …).
    pub number: u32,
    /// Symbol name of the service.
    pub name: &'static str,
    /// How many times the firmware called it.
    pub count: u32,
    /// `pc` of the first call (the veneer, i.e. the `svc` instruction).
    pub first_pc: u32,
    /// False when we only counted the call and returned 0.
    pub implemented: bool,
}

impl std::fmt::Display for ServiceUse {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "0x{:05x} {:<32} x{:<6} first@0x{:08x}{}",
            self.number,
            self.name,
            self.count,
            self.first_pc,
            if self.implemented { "" } else { "  <-- UNIMPLEMENTED" }
        )
    }
}

/// One entry of the rolling "most recent calls" window.
///
/// Kept because every wall this layer has hit so far was explained by the two
/// or three calls *immediately before* the fault, not by the aggregate table.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct RecentCall {
    /// `pc` of the `svc` instruction (the veneer).
    pub pc: u32,
    pub number: u32,
    /// `r0..r3` as the caller supplied them.
    pub args: [u32; 4],
    /// What we returned in `r0`.
    pub ret: u32,
    /// First-hit services only: index in [`usage`] order.
    pub ordinal: u32,
}

impl std::fmt::Display for RecentCall {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "svc 0x{:05x} {:<32} pc=0x{:08x} (0x{:08x},0x{:08x},0x{:08x},0x{:08x}) -> 0x{:08x}",
            self.number,
            name(self.number),
            self.pc,
            self.args[0],
            self.args[1],
            self.args[2],
            self.args[3],
            self.ret
        )
    }
}

/// One word we placed inside a guest struct, and which service did it.
///
/// The journal exists because the only way to answer "who left this slot zero?"
/// is to know who fills it: every object word with a pointer or a magic in it
/// is recorded here, addressable as `object + offset`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SlotFill {
    /// Guest address of the struct.
    pub object: u32,
    /// Byte offset inside the struct.
    pub offset: u32,
    pub value: u32,
    /// Which service/fill wrote it (`"dispatch"`, `"magic"`, `"getvect"`, …).
    pub service: &'static str,
}

impl std::fmt::Display for SlotFill {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "0x{:08x}+0x{:<3x} = 0x{:08x}  ({})",
            self.object, self.offset, self.value, self.service
        )
    }
}

/// One OS object's wait/set accounting row (spec §8.4's blocked waits).
///
/// A serial core answers every wait at once — `WAIT_RESULT_TIMEOUT` when the
/// object cannot satisfy it — so an unsatisfiable wait cannot *block*; it
/// is **reported** here instead of burning budget invisibly. A row becomes
/// a block when the object was waited on (`waits > 0`) and nothing ever set
/// or released it (`sets == 0`); see [`wait_blocks`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct WaitStat {
    /// The guest object (event or semaphore descriptor address).
    pub object: u32,
    /// `"event"` or `"semaphore"`.
    pub kind: &'static str,
    /// Timeout-path waits on the object.
    pub waits: u64,
    /// Sets (`OS_SET_EVENT`) / releases (`OS_RELEASE_SEMAPHORE`) on it.
    pub sets: u64,
    /// Executed-instruction count at the first wait (`cpu.instructions`).
    pub first_step: u64,
    /// The dispatcher's call-site pc at the first wait — a real gate call's
    /// `svc` pc; 0 through the direct-call test ABI (below the veneer guard).
    pub waiter_pc: u32,
}

/// Every object slot the layer has filled, oldest first (bounded).
pub fn slots() -> Vec<SlotFill> {
    STATE.with(|cell| cell.borrow().slots.clone())
}

/// The last [`RECENT_LEN`] service calls, oldest first.
pub fn recent() -> Vec<RecentCall> {
    STATE.with(|cell| {
        let st = cell.borrow();
        let mut out: Vec<RecentCall> = st.recent.iter().copied().collect();
        out.sort_by_key(|c| c.ordinal);
        out
    })
}

/// The last `n` service calls, oldest first — the "what was the firmware doing
/// right before it died" window.
pub fn recent_tail(n: usize) -> Vec<RecentCall> {
    let mut all = recent();
    let cut = all.len().saturating_sub(n);
    all.split_off(cut)
}

/// Symbol name for a service number, or `"unknown"` outside the map.
pub fn name(number: u32) -> &'static str {
    let idx = number.wrapping_sub(SYS_FIRST) as usize;
    NAMES.get(idx).copied().unwrap_or("unknown")
}

/// Every distinct service the firmware has called, in first-hit order.
pub fn usage() -> Vec<ServiceUse> {
    STATE.with(|cell| cell.borrow().usage())
}

/// Only the services we have not implemented yet, in first-hit order.
pub fn unimplemented() -> Vec<ServiceUse> {
    usage().into_iter().filter(|u| !u.implemented).collect()
}

/// Human-readable "services used" table plus the next gap.
pub fn report() -> String {
    let all = usage();
    if all.is_empty() {
        return "BESTA services: none called yet".to_string();
    }
    let calls: u32 = all.iter().map(|u| u.count).sum();
    let mut out = format!(
        "BESTA services: {} distinct numbers, {} calls, in first-hit order:\n",
        all.len(),
        calls
    );
    for row in &all {
        out.push_str("  ");
        out.push_str(&row.to_string());
        out.push('\n');
    }
    out.push_str("last calls (oldest first):\n");
    for call in recent_tail(8) {
        out.push_str("  ");
        out.push_str(&call.to_string());
        out.push('\n');
    }
    if !slots().is_empty() {
        out.push_str("object slots filled (oldest first):
");
        for slot in slots().iter().rev().take(6).collect::<Vec<_>>().iter().rev() {
            out.push_str("  ");
            out.push_str(&slot.to_string());
            out.push('\n');
        }
    }
    match all.iter().find(|u| !u.implemented) {
        Some(first) => out.push_str(&format!(
            "next unimplemented: 0x{:05x} {} (first seen at 0x{:08x})\n",
            first.number, first.name, first.first_pc
        )),
        None => out.push_str("next unimplemented: none — every number hit so far is modelled\n"),
    }
    out
}

// ---------------------------------------------------------------------------
// Service state census
// ---------------------------------------------------------------------------

/// Where a service's behavior comes from, as the parity gate counts it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ServiceState {
    /// Taken from the firmware's own behavior (a trace of what it calls and
    /// receives), with the evidence named.
    Derived { evidence: &'static str },
    /// A public source describes the service (the Muteki headers) or the
    /// firmware's golden runs call it; `source` says which.
    Specified { source: &'static str },
    /// Our own answer: nothing public or observed fixes it; `source` says so.
    Chosen { source: &'static str },
    /// Counted by [`dispatch`] but not implemented in `invoke` yet.
    Unimplemented { reason: &'static str },
    /// The firmware has not called this number in this boot. [`usage`] only
    /// records called numbers, so [`census`] never emits this state; it
    /// exists so the model can name every number (the wasm ABI exposes it).
    Unreached,
}

impl std::fmt::Display for ServiceState {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            ServiceState::Derived { evidence } => write!(f, "Derived({evidence})"),
            ServiceState::Specified { source } => write!(f, "Specified({source})"),
            ServiceState::Chosen { source } => write!(f, "Chosen({source})"),
            ServiceState::Unimplemented { reason } => write!(f, "Unimplemented({reason})"),
            ServiceState::Unreached => write!(f, "Unreached"),
        }
    }
}

/// One row of the service census: a reached number, its provenance, and how
/// hard the firmware leaned on it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CensusRow {
    /// SDKLIB number as issued by the firmware (`0x10008` …).
    pub number: u32,
    /// Symbol name of the service.
    pub name: &'static str,
    /// Where the behaviour comes from ([`state`]).
    pub state: ServiceState,
    /// Times the firmware called it in this boot.
    pub count: u32,
    /// `pc` of the first call (the veneer, i.e. the `svc` instruction).
    pub first_pc: u32,
}

impl std::fmt::Display for CensusRow {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "0x{:05x} {:<32} x{:<6} first@0x{:08x}  {}",
            self.number, self.name, self.count, self.first_pc, self.state
        )
    }
}

/// The parity gate over a census: what the firmware reached, and how much of
/// that is in each provenance state.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct GateStatus {
    /// Distinct services the firmware called.
    pub reached: usize,
    /// Reached but only counted — the wall list. The gate target is zero.
    pub unimplemented: usize,
    pub specified: usize,
    pub chosen: usize,
    /// Taken from the firmware's own behavior.
    pub derived: usize,
}

/// Every service the firmware has called in this boot, joined with its
/// [`ServiceState`], in first-hit order (the same order as [`usage`]).
pub fn census() -> Vec<CensusRow> {
    usage()
        .into_iter()
        .map(|u| CensusRow {
            number: u.number,
            name: u.name,
            state: state(u.number),
            count: u.count,
            first_pc: u.first_pc,
        })
        .collect()
}

/// Count a census into the parity gate.
fn gate_of(rows: &[CensusRow]) -> GateStatus {
    let mut g = GateStatus { reached: rows.len(), ..GateStatus::default() };
    for row in rows {
        match row.state {
            ServiceState::Derived { .. } => g.derived += 1,
            ServiceState::Specified { .. } => g.specified += 1,
            ServiceState::Chosen { .. } => g.chosen += 1,
            ServiceState::Unimplemented { .. } => g.unimplemented += 1,
            ServiceState::Unreached => {}
        }
    }
    g
}

/// The parity gate over the current boot: how many services the firmware
/// reached, how many are still unimplemented, and the provenance distribution.
/// The gate is zero `unimplemented` among `reached`.
pub fn gate() -> GateStatus {
    gate_of(&census())
}

/// Human census table plus the parity gate line.
///
/// ```ignore
/// println!("{}", prime_core::svc::census_report());
/// ```
pub fn census_report() -> String {
    let rows = census();
    let g = gate_of(&rows);
    let mut out = format!("BESTA service census: {} reached, in first-hit order:\n", g.reached);
    for row in &rows {
        out.push_str("  ");
        out.push_str(&row.to_string());
        out.push('\n');
    }
    out.push_str(&format!(
        "parity gate: {} reached, {} unimplemented, {} specified, {} chosen, {} derived\n",
        g.reached, g.unimplemented, g.specified, g.chosen, g.derived
    ));
    out
}

/// Forget all service state (counters, objects, arena) and every identity the
/// caller pushed ([`set_settings`], [`attach_workspace`]). Call this when a
/// driver boots a second image in the same process without a fresh `Cpu`.
pub fn reset() {
    STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.clear();
        st.settings = Settings::default();
    });
    INPUT_QUEUE.with(|queue| queue.borrow_mut().clear());
    WORKSPACE.with(|cell| *cell.borrow_mut() = None);
}

// ---------------------------------------------------------------------------
// Machine identity (the feed's half of the service state)
// ---------------------------------------------------------------------------

/// The machine identity a feed drives: the clock's starting instant, the
/// master-ID serial, the working directory, and the timer ratio.
///
/// Everything here is *input*, pushed before the first instruction
/// (`Feed::apply_to_svc` → [`set_settings`]); the layer never invents it and
/// never reads the host for it. [`Default`] is the pinned set
/// `Feed::default_for_boot()` records, so an unflagged boot and a default-feed
/// boot answer identically.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Settings {
    /// RTC epoch the guest's clock starts at (epoch seconds, UTC).
    pub rtc_epoch_secs: u32,
    /// Master-ID serial the guest reads back.
    pub serial: u32,
    /// The guest's working directory: the drive `FSGetDiskRoomState` reports.
    pub current_path: &'static str,
    /// Instructions per tick — the recorded timer ratio, the same number the
    /// CLI pushes into the timer block for the same run
    /// (`soc.cpu.bus.timer.set_steps_per_tick`), so the feed records one ratio
    /// rather than two.
    pub ticks_per_step: u32,
}

impl Default for Settings {
    /// The pinned constants `Feed::default_for_boot()` records: one definition
    /// (`feed.rs`) or the module that owns it (`timer.rs`), reused here, so the
    /// defaults and the feed cannot drift.
    fn default() -> Self {
        Settings {
            rtc_epoch_secs: crate::feed::RTC_EPOCH_SECS,
            serial: crate::feed::SERIAL,
            current_path: crate::feed::CURRENT_PATH,
            // 80 executed instructions per tick — the timer block's pinned
            // ratio and the value the feed records (Task 5).
            ticks_per_step: crate::timer::DEFAULT_STEPS_PER_TICK,
        }
    }
}

/// Set the machine identity the service layer answers with.
///
/// Cheap and idempotent. Survives the per-boot wipe [`State::sync`] performs —
/// it is an input to a boot, not output of one, and callers push it before
/// the first instruction. [`reset`] puts it back to [`Settings::default`].
pub fn set_settings(s: Settings) {
    STATE.with(|cell| cell.borrow_mut().settings = s);
}

/// Does the attached workspace contain directory `dos_path`? False when no
/// tree is attached — the same honest answer the arms give.
///
/// Answered through the public `Vfs` surface only (the parent's listing), so
/// this adds no new `Vfs` method.
pub fn workspace_contains_dir(dos_path: &str) -> bool {
    let Some((parent, name)) = dos_path.rsplit_once('\\') else {
        return false;
    };
    if name.is_empty() {
        return false;
    }
    WORKSPACE.with(|cell| {
        cell.borrow()
            .as_ref()
            .map_or(false, |vfs| {
                vfs.list(&format!("{parent}\\"), name)
                    .iter()
                    .any(|entry| entry.is_dir && entry.name_str().eq_ignore_ascii_case(name))
            })
    })
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

/// The UI event ABI has a 28-byte header and eight 12-byte entries.
pub const UI_EVENT_PACKET_BYTES: usize = 124;
/// Room for what a user types while a slow screen opens (see [`KeyGate`]);
/// the newest packet is dropped when it is full.
const UI_EVENT_QUEUE_CAPACITY: usize = 32;

/// How long a key waits for the firmware to notice the one before it, counting
/// idle steps: two seconds of a 100 MIPS host, and over twice what the slowest
/// screen (the character table) takes to open.
const KEY_HOLD_STEPS: u64 = 200_000_000;
/// How often a held key looks again when nothing signals.
const KEY_HOLD_POLL_MS: u64 = 50;

/// Holds keys back while the firmware's UI is behind.
///
/// The thread that calls `GetEvent` addresses each key to whichever window has
/// the focus at that moment, queues it for the UI thread and sets an event. A
/// key read while a dialog is still opening therefore goes to the window under
/// the dialog, which takes the focus back and leaves the dialog deaf. So the
/// next key stays in the host queue until the UI has waited on that event.
#[derive(Default)]
struct KeyGate {
    /// The thread that last asked for input, and the event it last set.
    reader: u32,
    event: u32,
    /// The instruction count when the key now held started waiting.
    since: Option<u64>,
    /// An event nothing waited on in time; it gates nothing until consumed.
    ignored: u32,
}
const UI_EVENT_KEY_BATCH: u32 = 0x0010_0010;
const UI_EVENT_TOUCH: u32 = 0x0000_000f;
const UI_EVENT_INDICATOR_TIMER: u32 = 0x0000_0020;
const UI_EVENT_KEY: u32 = 0x0000_0010;
const UI_EVENT_KEY_UP: u32 = 0x0010_0000;
const UI_EVENT_TOUCH_BEGIN: u32 = 1;
const UI_EVENT_TOUCH_MOVE: u32 = 2;
const UI_EVENT_TOUCH_END: u32 = 8;
const UI_EVENT_SYSTEM: u32 = 0x100;
const UI_EVENT_SYS_TIMER: u32 = 0x4000;
/// The firmware's code for the On key.
const KEY_ON: u16 = 131;
/// System event codes (`on_ready` and `on_plug_out`).
const USB_INSERTION: [u16; 2] = [45, 47];
const USB_EJECTION: [u16; 1] = [36];
/// Most bytes the firmware may send in one USB request.
const USB_MAX_SEND: u32 = 1 << 16;

/// Touch phase encoded in a GetEvent multipress entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TouchPhase {
    Begin,
    Move,
    End,
}

#[derive(Debug, Clone, Copy)]
struct UiEventPacket {
    bytes: [u8; UI_EVENT_PACKET_BYTES],
}

impl UiEventPacket {
    fn zeroed(event_type: u32) -> Self {
        let mut packet = Self { bytes: [0; UI_EVENT_PACKET_BYTES] };
        packet.put_u32(4, event_type);
        packet
    }

    fn put_u16(&mut self, offset: usize, value: u16) {
        self.bytes[offset..offset + 2].copy_from_slice(&value.to_le_bytes());
    }

    fn put_u32(&mut self, offset: usize, value: u32) {
        self.bytes[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
    }

    fn key(code: u16, down: bool) -> Self {
        let mut packet = Self::zeroed(UI_EVENT_KEY_BATCH);
        packet.put_u16(24, 1); // available_multipress_events
        packet.put_u32(28, if down { UI_EVENT_KEY } else { UI_EVENT_KEY_UP });
        packet.put_u16(34, code); // first entry's key_code0 (+6)
        packet
    }

    fn touch(events: &[(u16, u16, u16, TouchPhase)]) -> Self {
        let mut packet = Self::zeroed(UI_EVENT_TOUCH);
        packet.put_u16(24, events.len() as u16);
        for (i, &(finger_id, x, y, phase)) in events.iter().enumerate() {
            let base = 28 + i * 12;
            packet.put_u32(base, match phase {
                TouchPhase::Begin => UI_EVENT_TOUCH_BEGIN,
                TouchPhase::Move => UI_EVENT_TOUCH_MOVE,
                TouchPhase::End => UI_EVENT_TOUCH_END,
            });
            packet.put_u16(base + 4, finger_id);
            packet.put_u16(base + 6, x);
            packet.put_u16(base + 8, y);
        }
        packet
    }
}

/// Enqueue one key press/release for the guest's `SDKLIB_GetEvent` pump.
///
/// `true` means accepted. A full queue drops the new event rather than
/// evicting an older, already-recorded input.
pub fn queue_key_event(code: u16, down: bool) -> bool {
    enqueue_input_packet(UiEventPacket::key(code, down))
}

/// Enqueue one packet containing one to eight touch updates.
pub fn queue_touch_events(events: &[(u16, u16, u16, TouchPhase)]) -> bool {
    if events.is_empty() || events.len() > 8 {
        return false;
    }
    enqueue_input_packet(UiEventPacket::touch(events))
}

/// Connect or disconnect the USB cable and tell the firmware. `false` when its
/// event queue has no room: nothing happened, try again later.
pub fn plug_usb(cpu: &mut Cpu, plugged: bool) -> bool {
    if cpu.usb.plugged() == plugged {
        return true;
    }
    let codes: &[u16] = if plugged { &USB_INSERTION } else { &USB_EJECTION };
    if INPUT_QUEUE.with(|queue| queue.borrow().len()) + 2 * codes.len() > UI_EVENT_QUEUE_CAPACITY {
        return false;
    }
    cpu.usb.set_plugged(plugged);
    for &code in codes {
        let mut packet = UiEventPacket::zeroed(UI_EVENT_SYSTEM);
        packet.put_u16(8, code);
        enqueue_input_packet(packet);
        enqueue_input_packet(UiEventPacket::zeroed(UI_EVENT_SYS_TIMER));
    }
    true
}

fn enqueue_input_packet(packet: UiEventPacket) -> bool {
    INPUT_QUEUE.with(|queue| {
        let mut queue = queue.borrow_mut();
        if queue.len() >= UI_EVENT_QUEUE_CAPACITY {
            return false;
        }
        queue.push_back(packet);
        STATE.with(|cell| cell.borrow_mut().off = false);
        signal();
        true
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Kind {
    Thread,
    Semaphore,
    Event,
    CritSec,
    MsgQue,
}

/// An object living in guest RAM.
#[derive(Debug, Clone, Copy)]
struct Obj {
    addr: u32,
    kind: Kind,
}

/// One message queue: the descriptor lives in guest RAM, the ring beside it.
struct Queue {
    addr: u32,
    msgs: Vec<u32>,
    capacity: u32,
}

/// One live directory enumeration, kept emulator side. The guest context
/// holds only this handle's index — never a host pointer, the ruling that
/// keeps `prime-core` wasm-clean and the guest RAM honest.
///
/// `entries` carries the **full** long name next to each [`Entry`]:
/// `Entry::name` truncates at 12 bytes, but the context must report the whole
/// name or the guest could never resolve the file it was told about (Batch
/// B's review minor 8 — the truncated field is never fed back to
/// `Vfs::resolve`).
struct FindHandle {
    /// The handle's identity: what the guest context's opaque word (+0x00)
    /// carries, what `_wfindnext` advances and `_findclose` closes by.
    /// Monotonic per boot, never a position: a close must not renumber the
    /// survivors.
    slot: u32,
    /// The matched entries with their full long names, in list order.
    entries: Vec<(String, Entry)>,
    /// Index of the next entry to report (`_wfindnext` advances by one).
    next: usize,
    /// The directory that was listed, DOS form. Not read yet, hence the allow
    /// below.
    #[allow(dead_code)]
    dir: String,
    /// Every long name of that directory in listing order, whatever the
    /// pattern: the short names' numeric tails depend on all of them.
    siblings: Vec<String>,
    /// Guest buffer for the 8.3 short name of the current match. Allocated
    /// once per handle and rewritten per match, which keeps a long boot
    /// bounded.
    sfn_buf: u32,
    /// Guest buffer for the UTF-16 long name of the current match.
    lfn_buf: u32,
    /// Guest buffer for the long-name mirror (`filename2_alt`).
    alt_buf: u32,
    /// The caller's attribute mask, echoed into the context at +0x24.
    attrib_mask: u32,
}

/// One open file, emulator side: the guest holds `handle`, the bytes live
/// here. `bytes` came either from the attached workspace ([`attach_workspace`])
/// or from the byte-less built-in table; `pos` is the read cursor (`_ReadFile`
/// copies from it and advances it).
pub struct OpenFile {
    /// The handle: the address of the file's 32-byte descriptor in guest RAM.
    pub handle: u32,
    /// The whole file's contents, shared with every sub-file opened on it;
    /// empty for built-in table entries.
    pub bytes: std::rc::Rc<Vec<u8>>,
}

/// `loader_file_descriptor_t`. The window and cursor live in guest memory
/// because the firmware edits them: it skips its resource container's header by
/// moving base and size itself (0x30615a0c).
mod descriptor {
    pub const SIZE: u32 = 0x20;
    pub const PARENT: u32 = 0x04;
    pub const BASE: u32 = 0x08;
    pub const LEN: u32 = 0x0c;
    pub const POS: u32 = 0x10;
    pub const IS_SUB_FILE: u32 = 0x14;
}

/// The five `\\?\` kernel devices the boot opens: ARCH, BACK, FACTORY, BAT, USB.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DeviceKind {
    Arch,
    Back,
    Bat,
    Factory,
    Usb,
}


/// Zero-fill `out[0..out_size]`.
fn device_zero_fill(cpu: &mut Cpu, out: u32, out_size: u32) {
    if out != 0 {
        for i in 0..out_size {
            cpu.bus.write8(out + i, 0);
        }
    }
}

/// The answers of the five `\\?\` kernel devices. Request numbers are per
/// device. Every answer is a constant (no host state, no wall clock). Returns
/// the value for `r0`.
///
/// Firmware trace: BACK 0x109, FACTORY 0x100/0x101/0x102, ARCH 0x104, BAT 0x100
/// and the four USB requests are the only ones it ever sends (see
/// `golden/service-trace-details.txt`). For any other request on a device our
/// own choice is to fail with a last error and leave the output buffer alone. The firmware
/// passes a null `retlen` for the table requests, and a valid one it never
/// reads back for the USB requests, so `retlen` is never written.
fn device_request(
    st: &mut State,
    cpu: &mut Cpu,
    kind: DeviceKind,
    request: u32,
    (input, input_size): (u32, u32),
    out: u32,
    out_size: u32,
) -> u32 {
    match (kind, request) {
        (DeviceKind::Back, 0x109) => {
            if out != 0 && out_size >= 4 {
                cpu.bus.write32(out, BACKLIGHT_MAX_LEVEL);
            }
            1
        }
        (DeviceKind::Factory, 0x100 | 0x101) => 1,
        (DeviceKind::Factory, 0x102) => {
            device_zero_fill(cpu, out, out_size);
            1
        }
        (DeviceKind::Arch, 0x104) => {
            if out != 0 && out_size >= 4 {
                cpu.bus.write32(out, 0);
            }
            1
        }
        (DeviceKind::Bat, 0x100) => {
            if out != 0 {
                for i in 0..(out_size / 4).min(4) {
                    cpu.bus.write32(out + 4 * i, BATTERY_VOLTS.to_bits());
                }
            }
            1
        }
        // USB: the cable. The queues live in `Usb`; `Soc::deliver_usb` hands
        // received reports to the registered callback.
        (DeviceKind::Usb, 4) => {
            cpu.usb.enabled = true;
            1
        }
        (DeviceKind::Usb, 259) => {
            // `input` is the receive callback's address; `input_size` (0x100)
            // is not a length. The callback reads each report from one
            // 64-byte guest buffer, allocated once.
            if cpu.usb.buffer == 0 {
                match st.alloc(cpu, crate::usb::REPORT_BYTES as u32) {
                    Some(buffer) => cpu.usb.buffer = buffer,
                    None => return 0,
                }
            }
            cpu.usb.register(input);
            1
        }
        (DeviceKind::Usb, 258) => {
            if input == 0 || input_size == 0 || input_size > USB_MAX_SEND {
                return 0;
            }
            let report: Vec<u8> = (0..input_size).map(|i| cpu.bus.read8(input + i) as u8).collect();
            cpu.usb.guest_send(&report) as u32
        }
        (DeviceKind::Usb, 263) => 0,
        // Our own choice for a request the firmware never sends: it fails, and the
        // last error says the function is not supported. Nothing is written.
        _ => {
            st.last_error = LAST_ERROR_INVALID_FUNCTION;
            0
        }
    }
}




/// What the host needs to find the screen. R1: add whatever drawing state the
/// screen services need.
#[derive(Debug, Clone)]
struct LcdState {
    /// Guest address of the 4-byte cell `GetActiveLCD` returns.
    cell_va: u32,
    /// Guest address of the real 320x240 screen object.
    real_pane_va: u32,
    bk_color: u32,
    fg_color: u32,
    transparent_color: u32,
}

impl Default for LcdState {
    fn default() -> Self {
        Self {
            cell_va: 0,
            real_pane_va: 0,
            bk_color: LCD_DEFAULT_BK_COLOR,
            fg_color: LCD_DEFAULT_FG_COLOR,
            transparent_color: LCD_DEFAULT_TRANSPARENT_COLOR,
        }
    }
}

struct State {
    generation: u32,
    arena_start: u32,
    arena_end: u32,
    heap: crate::heap::Heap,
    objects: Vec<Obj>,
    queues: Vec<Queue>,
    lcd: LcdState,
    /// First-hit order and per-entry counters.
    order: Vec<u32>,
    counts: Vec<u32>,
    first_pc: Vec<u32>,
    implemented: Vec<bool>,
    /// irq → handler, vector → handler.
    irq_handlers: Vec<(u32, u32)>,
    vectors: Vec<(u32, u32)>,
    /// The timer irq's enable mask: `InterruptInitialize` and
    /// `InterruptEnable` set it, `InterruptDisable` clears it. Delivery consults
    /// it at every step boundary; a closed mask suppresses and *reports*.
    timer_enabled: bool,
    /// How many critical sections the firmware currently holds: the second
    /// half of the delivery mask. `OSEnterCriticalSection` +1,
    /// `OSLeaveCriticalSection` saturating-sub-1, mirroring the guest-visible
    /// entered count the arms maintain. A tick inside a held section is
    /// suppressed and reported.
    cs_depth: u32,
    /// Per-object wait/set accounting, first-hit order ([`wait_blocks`]
    /// filters it).
    wait_stats: Vec<WaitStat>,
    timer1_handler: u32,
    lcd_on: bool,
    contrast: u32,
    last_error: u32,
    /// Address of the dual-state "return 0" handler stub, 0 until built.
    stub: u32,
    /// Idempotent strings handed to the guest: (tag, addr).
    strings: Vec<(u32, u32)>,
    /// Virtual milliseconds accumulated by `OSSleep`.
    slept_ms: u64,
    /// The firmware powered the machine off; the next input turns it on.
    off: bool,
    key_gate: KeyGate,
    /// Open files: the guest's handle, the path it was opened by, its bytes
    /// (empty for built-in table entries), and the read cursor.
    open_files: Vec<OpenFile>,
    /// Open `\\?\` kernel devices: (handle, kind). The boot opens three
    /// (ARCH, BACK, FACTORY — the audit's §3.2 side-discovery 3), so the
    /// table stays small; there is no cap to exhaust.
    device_handles: Vec<(u32, DeviceKind)>,
    /// Next device handle to mint: the device domain, one above the base,
    /// ([`DEVICE_HANDLE_BASE`]).
    next_device_handle: u32,
    /// Live directory enumerations (`_wfindfirst`), bounded by
    /// [`FIND_HANDLE_CAP`].
    find_handles: Vec<FindHandle>,
    /// Next find-handle id to mint (`_findclose` closes by it). Starts at 1,
    /// because 0 is what a fresh context holds after `_wfindfirst`'s memset.
    next_find_slot: u32,
    /// Format strings seen by `WriteComDebugMsg`, newest last (max 8).
    debug_log: Vec<String>,
    /// Stable 152-byte process descriptor from `ProgramIsRunningA`.
    process_desc: u32,
    /// Rolling window of the most recent calls, oldest first.
    recent: VecDeque<RecentCall>,
    /// Journal of pointer/word fills inside guest structs, oldest first.
    slots: Vec<SlotFill>,
    /// Monotonic call counter, used to order `recent`.
    call_seq: u32,
    /// Machine identity pushed before the boot (`set_settings`).
    settings: Settings,
    /// Next virtual millisecond at which an idle indicator event may be emitted.
    next_indicator_ms: u64,
    /// `SetEventType` mask; everything enabled at boot.
    event_mask: u32,
    /// Open `FILE*` streams.
    streams: Vec<Stream>,
    next_stream: u32,
}

impl State {
    /// Park this `GetEvent` call while the key at the head of the queue has to
    /// wait for the UI thread (see [`KeyGate`]).
    fn hold_key(&mut self, cpu: &mut Cpu, clock: u64) -> bool {
        let event = self.key_gate.event;
        // Set (+0x04) and auto-reset (+0x08): nothing has waited on it yet.
        let behind = key_may_wait()
            && event != self.key_gate.ignored
            && self.is_object(event, Kind::Event)
            && cpu.bus.read32(event + 0x04) != 0
            && cpu.bus.read16(event + 0x08) == 0;
        if behind && cpu.wait.thread != 0 {
            let since = *self.key_gate.since.get_or_insert(cpu.instructions);
            if cpu.instructions - since < KEY_HOLD_STEPS {
                cpu.wait.deadline = None; // not an earlier attempt's
                return cpu.wait.park(clock, KEY_HOLD_POLL_MS);
            }
            self.key_gate.ignored = event;
        }
        if self.key_gate.since.take().is_some() {
            cpu.wait.deadline = None;
        }
        false
    }

    fn new() -> Self {
        Self {
            generation: 0,
            arena_start: 0,
            arena_end: 0,
            heap: Default::default(),
            objects: Vec::new(),
            queues: Vec::new(),
            lcd: LcdState::default(),
            order: Vec::new(),
            counts: Vec::new(),
            first_pc: Vec::new(),
            implemented: Vec::new(),
            irq_handlers: Vec::new(),
            vectors: Vec::new(),
            timer_enabled: false,
            cs_depth: 0,
            wait_stats: Vec::new(),
            timer1_handler: 0,
            lcd_on: true,
            contrast: 0x40,
            last_error: 0,
            stub: 0,
            strings: Vec::new(),
            slept_ms: 0,
            off: false,
            key_gate: KeyGate::default(),
            open_files: Vec::new(),
            device_handles: Vec::new(),
            next_device_handle: DEVICE_HANDLE_BASE + 1,
            find_handles: Vec::new(),
            next_find_slot: 1,
            debug_log: Vec::new(),
            process_desc: 0,
            recent: VecDeque::new(),
            slots: Vec::new(),
            call_seq: 0,
            settings: Settings::default(),
            next_indicator_ms: 1000,
            event_mask: u32::MAX,
            streams: Vec::new(),
            next_stream: 0x0100_0000,
        }
    }

    fn clear(&mut self) {
        // The identity inputs — the settings here, the attached workspace in
        // its own thread-local this type never touches — are pushed *before*
        // a boot, so a new `Cpu` in the same process must not forget them
        // (`sync` runs this on the first dispatch, which is exactly when
        // `Feed::apply_to_svc` has already run). Everything else is per-boot
        // output and starts empty.
        let generation = self.generation;
        let settings = self.settings;
        *self = State::new();
        self.generation = generation;
        self.settings = settings;
    }

    fn take_indicator_if_due(&mut self, now_ms: u64) -> Option<UiEventPacket> {
        if now_ms >= self.next_indicator_ms {
            // One catch-up heartbeat, then schedule from this virtual instant;
            // a long sleep does not produce a burst of stale indicators.
            self.next_indicator_ms = now_ms.saturating_add(1000);
            return Some(UiEventPacket::zeroed(UI_EVENT_INDICATOR_TIMER));
        }
        None
    }

    fn usage(&self) -> Vec<ServiceUse> {
        self.order
            .iter()
            .enumerate()
            .map(|(i, &n)| ServiceUse {
                number: n,
                name: name(n),
                count: self.counts[i],
                first_pc: self.first_pc[i],
                implemented: self.implemented[i],
            })
            .collect()
    }

    /// Initialise (or re-initialise) the state for the CPU we are dispatching
    /// on. Cheap on the hot path: one comparison when the generation matches.
    fn sync(&mut self, cpu: &mut Cpu) {
        if self.generation == GENERATION && cpu.svc_heap == GENERATION {
            return;
        }
        self.clear();
        self.generation = GENERATION;
        // Stamp the CPU so the *next* boot (a fresh `Soc`, hence `svc_heap`
        // back to 0) is detectable as a new machine.
        cpu.svc_heap = GENERATION;
        let (start, end) = arena_bounds(cpu);
        self.arena_start = start;
        self.arena_end = end;
        self.heap = crate::heap::Heap::new(start, end);
    }

    // -- allocation ---------------------------------------------------------

    /// Allocate `size` zeroed bytes, 8-byte aligned. `None` when the
    /// arena is exhausted (reported as a NULL handle, the guest's own OOM path).
    fn alloc(&mut self, cpu: &mut Cpu, size: u32) -> Option<u32> {
        let (addr, size) = self.heap.alloc(size)?;
        let off = addr.wrapping_sub(cpu.bus.base) as usize;
        if let Some(bytes) = cpu.bus.ram.get_mut(off..off + size as usize) {
            bytes.fill(0);
        }
        Some(addr)
    }

    /// Allocate a descriptor and give it a callable first word plus its magic.
    ///
    /// Object layout (each object is a real RAM struct, not a fake handle):
    ///
    /// | object      | +0x00                | magic slot | other fields |
    /// |-------------|----------------------|------------|--------------|
    /// | thread      | dispatch stub \| 1    | +0x04 0x100 | +0x0c exit, +0x10 err, +0x18 fn, +0x24 stack, +0x20 flags, +0x22 prio |
    /// | semaphore   | dispatch stub \| 1    | +0x04 0x200 | +0x08 count  |
    /// | event       | dispatch stub \| 1    | +0x0c 0x201 | +0x04 flag, +0x08 latch_on |
    /// | message q   | dispatch stub \| 1    | +0x0c 0x202 | +0x04 depth, +0x08 capacity |
    /// | critical s. | dispatch stub \| 1    | +0x04 0x202 | +0x08 depth, +0x0c owner |
    ///
    /// The magic is what the firmware compares against, but it does not occupy
    /// the first word: a branch through `0x201` would fault, a branch through
    /// this stub returns 0. Every slot filled here is journalled by [`slots`].
    fn object(&mut self, cpu: &mut Cpu, kind: Kind, size: u32, magic: u32) -> Option<u32> {
        let addr = self.alloc(cpu, size)?;
        let dispatch = self.dispatch(cpu, kind);
        if dispatch == 0 {
            return None;
        }
        let magic_at = match kind {
            Kind::Thread | Kind::Semaphore => 0x04,
            Kind::Event | Kind::MsgQue => 0x0c,
            Kind::CritSec => 0x04,
        };
        cpu.bus.write32(addr, dispatch);
        cpu.bus.write32(addr + magic_at, magic);
        self.journal(addr, 0, dispatch, "dispatch");
        self.journal(addr, magic_at, magic, "magic");
        self.objects.push(Obj { addr, kind });
        Some(addr)
    }

    /// Record one pointer/word we placed inside a guest struct.
    fn journal(&mut self, object: u32, offset: u32, value: u32, service: &'static str) {
        if self.slots.len() == SLOT_JOURNAL {
            self.slots.remove(0);
        }
        self.slots.push(SlotFill { object, offset, value, service });
    }

    /// Record one timeout-path wait on `object` (spec §8.4's blocked waits):
    /// the first hit fixes the row's kind, first step and waiter pc, every
    /// hit adds one wait.
    fn note_wait(&mut self, object: u32, kind: &'static str, pc: u32, step: u64) {
        match self.wait_stats.iter_mut().find(|w| w.object == object) {
            Some(row) => row.waits += 1,
            None => self.wait_stats.push(WaitStat {
                object,
                kind,
                waits: 1,
                sets: 0,
                first_step: step,
                waiter_pc: pc,
            }),
        }
    }

    /// Record one set/release on `object`. A set before any wait creates a
    /// sets-only row — never a block ([`wait_blocks`] requires `waits > 0`).
    fn note_set(&mut self, object: u32, kind: &'static str) {
        match self.wait_stats.iter_mut().find(|w| w.object == object) {
            Some(row) => row.sets += 1,
            None => self.wait_stats.push(WaitStat {
                object,
                kind,
                waits: 0,
                sets: 1,
                first_step: 0,
                waiter_pc: 0,
            }),
        }
    }


    /// Lazily initialise the real 320x240 pane and the 4-byte `GetActiveLCD`
    /// pointer cell on first LCD service call.
    ///
    /// One allocation holds, in order: the cell, the screen header (20 bytes, Muteki
    /// `draw/types/surface.h` `lcd_surface_t`: tag `"PX"` = 0x5850, width, height,
    /// bits per pixel, row bytes, encoding, palette address, buffer address) and the
    /// pixel buffer right behind it. Pixels are blue, green, red, unused bytes.
    /// The encoding is 2 (raw pixels) and the palette address is 0, as Muteki
    /// describes a 32-bit surface; the firmware reads neither (our own check: the
    /// golden and calculator tests give the same screens with other values).
    fn ensure_lcd(&mut self, cpu: &mut Cpu) -> bool {
        if self.lcd.cell_va != 0 {
            return true;
        }
        let pixels = SCREEN_ROW_BYTES as u32 * LCD_HEIGHT as u32;
        let Some(block) = self.alloc(cpu, SCREEN_CELL_BYTES + SCREEN_HEADER_BYTES + pixels) else {
            self.last_error = LAST_ERROR_NO_MEMORY;
            return false;
        };
        let cell = block;
        let pane = block + SCREEN_CELL_BYTES;
        let buffer = pane + SCREEN_HEADER_BYTES;
        cpu.bus.write16(pane, SCREEN_HEADER_TAG as u32);
        cpu.bus.write16(pane + 0x02, LCD_WIDTH as u32);
        cpu.bus.write16(pane + 0x04, LCD_HEIGHT as u32);
        cpu.bus.write16(pane + 0x06, SCREEN_BITS_PER_PIXEL as u32);
        cpu.bus.write16(pane + 0x08, SCREEN_ROW_BYTES as u32);
        cpu.bus.write16(pane + 0x0a, SCREEN_ENCODING_RAW as u32);
        cpu.bus.write32(pane + 0x0c, 0);
        cpu.bus.write32(pane + 0x10, buffer);
        cpu.bus.write32(cell, pane);
        self.journal(pane, 0x10, buffer, "lcd buffer");
        self.journal(cell, 0, pane, "lcd cell");
        self.lcd.cell_va = cell;
        self.lcd.real_pane_va = pane;
        true
    }




    /// Synchronise `*cell_va` (`GetActiveLCD` pointer cell) with `active_handle`
    /// so guest code that re-reads `*GetActiveLCD()` observes pane switches.
    fn sync_active_lcd_cell(&self, cpu: &mut Cpu) {
        if self.lcd.cell_va == 0 {
            return;
        }
        // Only the real screen exists (the firmware never creates another),
        // so the active screen is the real one.
        cpu.bus.write32(self.lcd.cell_va, self.lcd.real_pane_va);
    }



    /// Snapshot the active LCD descriptor from guest DRAM without generating
    /// MMIO/bus read side effects.
    fn active_lcd_info(&self, cpu: &Cpu) -> Option<ActiveLcdInfo> {
        if self.lcd.cell_va == 0 {
            return None;
        }
        let base = cpu.bus.base;
        let ram = &cpu.bus.ram;
        let cell_off = self.lcd.cell_va.checked_sub(base)? as usize;
        if cell_off.checked_add(4)? > ram.len() {
            return None;
        }
        let header_va = u32::from_le_bytes([
            ram[cell_off],
            ram[cell_off + 1],
            ram[cell_off + 2],
            ram[cell_off + 3],
        ]);
        let m_off = header_va.checked_sub(base)? as usize;
        if m_off.checked_add(SCREEN_HEADER_BYTES as usize)? > ram.len() {
            return None;
        }
        let tag = u16::from_le_bytes([ram[m_off], ram[m_off + 1]]);
        if tag != SCREEN_HEADER_TAG {
            return None;
        }
        let width = u16::from_le_bytes([ram[m_off + 2], ram[m_off + 3]]);
        let height = u16::from_le_bytes([ram[m_off + 4], ram[m_off + 5]]);
        let bits_per_pixel = u16::from_le_bytes([ram[m_off + 6], ram[m_off + 7]]);
        let row_bytes = u16::from_le_bytes([ram[m_off + 8], ram[m_off + 9]]);
        let encoding = u16::from_le_bytes([ram[m_off + 10], ram[m_off + 11]]);
        let buffer_va = u32::from_le_bytes([
            ram[m_off + 16],
            ram[m_off + 17],
            ram[m_off + 18],
            ram[m_off + 19],
        ]);
        Some(ActiveLcdInfo {
            cell_va: self.lcd.cell_va,
            header_va,
            buffer_va,
            width,
            height,
            bits_per_pixel,
            row_bytes,
            encoding,
        })
    }

    fn find(&self, addr: u32, kind: Kind) -> Option<usize> {
        self.objects.iter().position(|o| o.addr == addr && o.kind == kind)
    }

    fn is_object(&self, addr: u32, kind: Kind) -> bool {
        self.find(addr, kind).is_some()
    }

    /// Stable string in guest RAM (idempotent per `tag`).
    fn cstr(&mut self, cpu: &mut Cpu, tag: u32, text: &str) -> u32 {
        if let Some((_, addr)) = self.strings.iter().find(|(t, _)| *t == tag) {
            return *addr;
        }
        let size = (text.len() as u32 + 8) & !7;
        let addr = match self.alloc(cpu, size) {
            Some(a) => a,
            None => return 0,
        };
        for (i, b) in text.as_bytes().iter().enumerate() {
            cpu.bus.write8(addr + i as u32, *b as u32);
        }
        cpu.bus.write8(addr + text.len() as u32, 0);
        self.strings.push((tag, addr));
        addr
    }

    /// Look up (or lazily open) a file: the attached workspace first, then the
    /// byte-less built-in table.
    ///
    /// With a workspace attached the VFS is the byte source. Without one, the
    /// built-in table makes the entry exist with length 0, so the no-workspace
    /// boot takes the same paths it always did.
    fn open_file(&mut self, cpu: &mut Cpu, name: &str) -> u32 {
        // The firmware needs these to exist so that "file not found" paths are
        // not taken before they have to be.
        const BUILTIN: [&str; 5] = [
            "A:\\",
            "A:\\DUMMY.DAT",
            "A:\\WINDOW",
            "A:\\WINDOW\\SYSTEM",
            "A:\\WINDOW\\SYSTEM\\SDKLIB.DLL",
        ];
        let bytes = match with_vfs(None, |vfs| vfs.resolve(name)) {
            Some(bytes) => bytes,
            None if BUILTIN.contains(&normalise_path(name).as_str()) => Vec::new(),
            None => return 0,
        };
        let len = bytes.len() as u32;
        self.open_window(cpu, bytes.into(), 0, 0, len)
    }

    /// Mint a descriptor for `len` bytes at `base`; 0 when the heap is full.
    fn open_window(
        &mut self,
        cpu: &mut Cpu,
        bytes: std::rc::Rc<Vec<u8>>,
        parent: u32,
        base: u32,
        len: u32,
    ) -> u32 {
        let Some(handle) = self.alloc(cpu, descriptor::SIZE) else {
            return 0;
        };
        cpu.bus.write32(handle + descriptor::PARENT, parent);
        cpu.bus.write32(handle + descriptor::BASE, base);
        cpu.bus.write32(handle + descriptor::LEN, len);
        cpu.bus.write16(handle + descriptor::IS_SUB_FILE, (parent != 0) as u32);
        self.open_files.push(OpenFile { handle, bytes });
        handle
    }

    /// Close a file handle; `false` when it is not one of ours.
    fn close_file(&mut self, handle: u32) -> bool {
        let Some(pos) = self.open_files.iter().position(|f| f.handle == handle) else {
            return false;
        };
        self.open_files.remove(pos);
        self.heap.free(handle);
        true
    }

    fn file_bytes(&self, handle: u32) -> Option<std::rc::Rc<Vec<u8>>> {
        self.open_files.iter().find(|f| f.handle == handle).map(|f| f.bytes.clone())
    }

    /// The open file's size: the real byte count for workspace files, 0 for
    /// built-in entries.
    fn file_size(&self, cpu: &mut Cpu, handle: u32) -> u32 {
        match self.file_bytes(handle) {
            Some(_) => cpu.bus.read32(handle + descriptor::LEN),
            None => 0,
        }
    }

    /// The handler stub the firmware may install as a default vector and call.
    ///
    /// Two words that behave as "return 0" in *both* instruction sets:
    /// ARM reads `47702000` (`andmi r2, r0, r0`, a no-op unless the MI flag is
    /// set) then `e12fff1e` (`bx lr`); Thumb reads `2000` (`movs r0, #0`) then
    /// `4770` (`bx lr`). We prefer an address inside the executable window
    /// (just past the loaded payload) and fall back to the arena.
    /// Where the "return 0" stubs live: `STUB_PAGE_SLOTS` 16-byte cells, one
    /// per callback kind (plus one generic cell for `getvect`).
    ///
    /// Preferred location is the slack between the loaded payload and the end of
    /// the executable window, because the interpreter only executes addresses
    /// inside that window; the arena is the fallback. Each cell is two words
    /// that behave as "return 0" in *both* instruction sets:
    ///
    /// ```text
    ///   word 0  0x47702000   ARM: andmi r2,r0,r0 (no-op)  |  Thumb: movs r0,#0 ; bx lr
    ///   word 1  0xe12fff1e   ARM: bx lr
    /// ```
    ///
    /// The address handed to the guest has bit 0 set so `blx` enters Thumb.
    fn stub(&mut self, cpu: &mut Cpu, slot: usize) -> u32 {
        if self.stub == 0 {
            let base = cpu.bus.base;
            let window = cpu.image_end.saturating_sub(STUB_MARGIN) & !0xf;
            let ram_end = base.wrapping_add(cpu.bus.ram.len() as u32);
            let span = (STUB_PAGE_SLOTS as u32) * STUB_CELL;
            // Only use the window when the bytes are untouched RAM: the loader
            // leaves the tail of the executable window zero, while a loaded
            // payload or live BSS would show data here.
            // Walk down from the top of the window looking for `span` untouched
            // (all-zero) bytes: a stub has to be *executable*, so it must live
            // inside the window the interpreter allows, and it must not clobber
            // loaded data or live BSS. 256 probes (4 KiB) is plenty for the
            // images seen so far; the arena is the fallback.
            let mut page = 0u32;
            let mut addr = window;
            let mut probes = 0;
            while addr >= base && addr + span <= ram_end && addr + span > addr && probes < 256 {
                if (0..span).step_by(4).all(|off| cpu.bus.read32(addr + off) == 0) {
                    page = addr;
                    break;
                }
                addr = addr.saturating_sub(16);
                probes += 1;
            }
            let page = if page != 0 {
                page
            } else {
                // No slack past the payload: keep the stub page in the arena
                // (callable only once execution is allowed outside the window).
                match self.alloc(cpu, span) {
                    Some(a) => a,
                    None => return 0,
                }
            };
            for slot in 0..STUB_PAGE_SLOTS as u32 {
                let cell = page + slot * STUB_CELL;
                cpu.bus.write32(cell, 0x4770_2000);
                cpu.bus.write32(cell + 4, 0xe12f_ff1e);
                cpu.bus.write32(cell + 8, 0x0000_4770);
                cpu.bus.write32(cell + 12, 0x0000_2000);
            }
            self.stub = page;
        }
        (self.stub + (slot as u32 % STUB_PAGE_SLOTS as u32) * STUB_CELL) | 1
    }

    /// Dispatch pointer stored in an object's first word: a real, executable
    /// address for that kind, so a `blx [object]` lands in Thumb code that
    /// returns 0 instead of jumping to a magic constant like 0x201.
    fn dispatch(&mut self, cpu: &mut Cpu, kind: Kind) -> u32 {
        let slot = match kind {
            Kind::Thread => 1,
            Kind::Semaphore => 2,
            Kind::Event => 3,
            Kind::CritSec => 4,
            Kind::MsgQue => 5,
        };
        self.stub(cpu, slot)
    }

    // -- call accounting ----------------------------------------------------

    fn record(&mut self, call: RecentCall) {
        if self.recent.len() == RECENT_LEN {
            self.recent.pop_front();
        }
        self.call_seq = self.call_seq.wrapping_add(1);
        self.recent.push_back(RecentCall { ordinal: self.call_seq, ..call });
    }

    fn note_call(&mut self, pc: u32, number: u32, implemented: bool) {
        if let Some(i) = self.order.iter().position(|n| *n == number) {
            self.counts[i] = self.counts[i].saturating_add(1);
            // A number may gain an implementation while a run is in flight
            // (hot-reload of behaviour during development); keep the latest.
            self.implemented[i] = implemented;
            return;
        }
        self.order.push(number);
        self.counts.push(1);
        self.first_pc.push(pc);
        self.implemented.push(implemented);
    }
}

thread_local! {
    static STATE: RefCell<State> = RefCell::new(State::new());
}

thread_local! {
    /// Host/feed input is staged independently of the lazy per-CPU service-state
    /// reset, so events queued before the first guest SVC are not lost.
    static INPUT_QUEUE: RefCell<VecDeque<UiEventPacket>> = RefCell::new(VecDeque::new());
}

thread_local! {
    /// Counts everything that could satisfy a blocked wait; a parked guest
    /// thread retries its service when this moved since it parked.
    static SIGNALS: Cell<u64> = const { Cell::new(0) };
}

fn signal() {
    SIGNALS.with(|c| c.set(c.get().wrapping_add(1)));
}

pub(crate) fn signals() -> u64 {
    SIGNALS.with(Cell::get)
}

/// Make the guest's clock read `epoch_secs` now; it runs on from there. The
/// browser page calls this with the computer's local time.
pub fn set_clock(cpu: &Cpu, epoch_secs: u32) {
    let ran = STATE.with(|cell| cell.borrow().slept_ms) + clock_ms(cpu);
    let before = STATE.with(|cell| cell.borrow().settings.rtc_epoch_secs) as i64 + (ran / 1000) as i64;
    STATE.with(|cell| {
        cell.borrow_mut().settings.rtc_epoch_secs = epoch_secs.saturating_sub((ran / 1000) as u32);
    });
    // The title bar only reads the time when the firmware's own minute turns, so a
    // jump (a start, a laptop waking up) would show the old time for up to a
    // minute. The system timer event makes it look again.
    if (epoch_secs as i64 - before).abs() >= 2 && !powered_off() {
        enqueue_input_packet(UiEventPacket::zeroed(UI_EVENT_SYS_TIMER));
    }
}

/// Whether the machine is powered off, waiting for input.
pub fn powered_off() -> bool {
    STATE.with(|cell| cell.borrow().off)
}

/// Milliseconds of virtual time since boot. Executed instructions are the only
/// clock, scaled by the speed (`TimerBlock::steps_per_tick`, the steps in 80 µs); the
/// timer block counts its own, shorter ticks by the same steps.
pub fn clock_ms(cpu: &Cpu) -> u64 {
    clock_us(cpu) / 1000
}

/// The same clock in µs.
pub(crate) fn clock_us(cpu: &Cpu) -> u64 {
    let (since, us) = cpu.clock_anchor;
    us + (cpu.instructions - since) * 80 / cpu.bus.timer.steps_per_tick() as u64
}

/// The instruction count at which [`clock_ms`] reaches `ms`.
pub(crate) fn steps_at_ms(cpu: &Cpu, ms: u64) -> u64 {
    let (since, us) = cpu.clock_anchor;
    let wait = ms.saturating_mul(1000).saturating_sub(us);
    since.saturating_add(wait.saturating_mul(cpu.bus.timer.steps_per_tick() as u64).div_ceil(80))
}

/// Swap in the resuming guest thread's `OSGetLastError` value; each thread has
/// its own.
pub(crate) fn replace_last_error(value: u32) -> u32 {
    STATE.with(|cell| std::mem::replace(&mut cell.borrow_mut().last_error, value))
}

/// A `short` timeout in ms; -1 waits forever.
fn wait_timeout(raw: u32) -> u64 {
    match raw & 0xffff {
        0xffff => crate::sched::FOREVER,
        ms => ms as u64,
    }
}

/// The next packet is a key that may be held back (see [`KeyGate`]). On never
/// is, nor what is ahead of it: it has to stop a program that is running.
fn key_may_wait() -> bool {
    let is_key = |p: &UiEventPacket| p.bytes[4..8] == UI_EVENT_KEY_BATCH.to_le_bytes();
    INPUT_QUEUE.with(|queue| {
        let queue = queue.borrow();
        queue.front().is_some_and(is_key)
            && !queue.iter().any(|p| is_key(p) && p.bytes[34..36] == KEY_ON.to_le_bytes())
    })
}

/// Input packets the firmware has not read yet.
pub fn queued_input() -> usize {
    INPUT_QUEUE.with(|queue| queue.borrow().len())
}

fn take_queued_input() -> Option<UiEventPacket> {
    INPUT_QUEUE.with(|queue| queue.borrow_mut().pop_front())
}

thread_local! {
    /// The workspace the filesystem services serve: loaded once by the driver
    /// ([`Vfs::from_dir`]) and owned by the service layer from
    /// [`attach_workspace`] on. `None` means no disks are attached and every
    /// filesystem service answers its error contract — never the host.
    static WORKSPACE: RefCell<Option<Vfs>> = RefCell::new(None);
}

/// Attach (or replace) the workspace the filesystem services serve.
///
/// The walk into the host tree happens once, here, at attach time; from this
/// point on the service arms only ever read the loaded value. A boot does not
/// clear it (it is the machine's disks, not per-boot accounting), so a driver
/// attaches once and boots.
pub fn attach_workspace(vfs: Vfs) {
    WORKSPACE.with(|cell| *cell.borrow_mut() = Some(vfs));
}

/// Look at (or change) the attached workspace; `None` when there is none.
pub fn with_workspace<R>(f: impl FnOnce(&mut Vfs) -> R) -> Option<R> {
    WORKSPACE.with(|cell| cell.borrow_mut().as_mut().map(f))
}

/// The HLE object arena `[start, end)` for this CPU's memory map.
///
/// A pure function of the map: the scheduler places guest stacks below `start`
/// while the machine is still being built, and must not touch the per-boot
/// service state (which initialises lazily, on the first dispatch) to learn it.
pub(crate) fn arena_bounds(cpu: &Cpu) -> (u32, u32) {
    let base = cpu.bus.base;
    let ram_end = base.wrapping_add(cpu.bus.ram.len() as u32);
    // Keep the arena below the firmware stack and above the image, so an
    // object pointer can never alias code or the guest's own stack.
    let mut end = ram_end.saturating_sub(STACK_RESERVE);
    let start = end.saturating_sub(ARENA_BYTES).max(cpu.image_end.max(base));
    if end <= start {
        end = start.saturating_add(ARENA_BYTES);
    }
    (start, end)
}

/// Live directory enumerations (`_wfindfirst` handles), for tests and reports.
pub fn find_handles() -> usize {
    STATE.with(|cell| cell.borrow().find_handles.len())
}

/// Files currently open through the service layer, for tests and reports.
pub fn open_file_count() -> usize {
    STATE.with(|cell| cell.borrow().open_files.len())
}

/// The handler registered for the timer's irq (`InterruptInitialize`'s `fn`),
/// the delivery site's ordinary-call target.
///
/// `None` while nothing (or a NULL `fn`) is registered. Like the rest of this
/// layer's accessors, the value reflects the last dispatch's state: a boot that
/// never dispatched has registered nothing.
pub fn timer_handler() -> Option<u32> {
    STATE.with(|cell| {
        cell.borrow()
            .irq_handlers
            .iter()
            .find(|(irq, _)| *irq == crate::timer::TIMER_IRQ)
            .and_then(|&(_, handler)| (handler != 0).then_some(handler))
    })
}

/// Whether the timer's irq may deliver its callback: `InterruptInitialize`
/// and `InterruptEnable` set the mask, `InterruptDisable` clears it.
pub fn timer_enabled() -> bool {
    STATE.with(|cell| cell.borrow().timer_enabled)
}

/// How many critical sections the firmware currently holds: the delivery
/// mask's second half. A tick inside a held section is suppressed and
/// reported.
pub fn critical_depth() -> u32 {
    STATE.with(|cell| cell.borrow().cs_depth)
}

/// The blocked waits of the current boot, first-hit order: objects the
/// firmware waited on (timeout path) that nothing ever set or released —
/// the serial core's honest report of a wait it cannot satisfy (spec §8.4).
pub fn wait_blocks() -> Vec<WaitStat> {
    STATE.with(|cell| {
        cell.borrow()
            .wait_stats
            .iter()
            .filter(|w| w.waits > 0 && w.sets == 0)
            .copied()
            .collect()
    })
}

/// Active LCD pane geometry read from the guest's `GetActiveLCD` cell and
/// screen header (`None` until the firmware or a test initialises an LCD
/// service on `cpu`).
pub fn active_lcd(cpu: &Cpu) -> Option<ActiveLcdInfo> {
    STATE.with(|cell| {
        let st = cell.borrow();
        if st.generation != GENERATION || cpu.svc_heap != GENERATION {
            return None;
        }
        st.active_lcd_info(cpu)
    })
}

// ---------------------------------------------------------------------------
// Dispatch
// ---------------------------------------------------------------------------

/// Whether the service layer owns the BESTA gate return.
///
/// `true` (default) means [`dispatch`] tears down the `push {r0} ; push {lr}`
/// frame and continues at the pushed return address. A driver that models the
/// same convention itself (`Soc::besta_gates`) can hand ownership back:
///
/// ```ignore
/// prime_core::svc::set_gate_return(false);
/// ```
///
/// The service layer should normally keep it, because only a service knows
/// whether it returns at all (`OSExitThread`, `SysPowerOff`, a future blocking
/// wait). `Soc::gate_return` already defers to a dispatcher that redirected
/// `pc`, so the two models never double-pop the frame.
static GATE_RETURN: AtomicBool = AtomicBool::new(true);

/// Hand the BESTA gate return to (or take it back from) the driver.
pub fn set_gate_return(on: bool) {
    GATE_RETURN.store(on, Ordering::Relaxed);
}

/// Dispatch one service call. Returns the value for `r0`.
///
/// The CPU sets `r0` from our return value; on the way out we may also perform
/// the veneer's exception return (pop 2 words, `pc = [sp]`), which is what the
/// firmware's call ABI requires.
pub fn dispatch(cpu: &mut Cpu, pc: u32, number: u32) -> u32 {
    if cpu.svc_calls.len() < 4096 {
        cpu.svc_calls.push((pc, number));
    }
    STATE.with(|cell| {
        let mut st = cell.borrow_mut();
        st.sync(cpu);
        let args = [cpu.r[0], cpu.r[1], cpu.r[2], cpu.r[3]];
        let (value, implemented) = invoke(&mut st, cpu, pc, number);
        if cpu.wait.parked {
            // The call blocks: it has not happened yet, so it is neither
            // counted nor returned from. The scheduler re-executes the `svc`.
            return args[0];
        }
        st.note_call(pc, number, implemented);
        st.record(RecentCall { pc, number, args, ret: value, ordinal: 0 });
        if GATE_RETURN.load(Ordering::Relaxed) && veneer_returns_to_caller(cpu, pc) {
            let sp = cpu.r[13];
            let ret = cpu.bus.read32(sp);
            cpu.r[13] = sp.wrapping_add(8);
            cpu.set_pc_and_state(ret);
        }
        value
    })
}

/// True when the `svc` at `pc` sits in a `push {r0} ; push {lr} ; svc` veneer,
/// in which case the service must return to `[sp]` instead of `pc + 4`.
fn veneer_returns_to_caller(cpu: &mut Cpu, pc: u32) -> bool {
    if pc < 8 {
        return false;
    }
    let sp = cpu.r[13];
    if sp < cpu.bus.base || sp.wrapping_add(8) > cpu.bus.base.wrapping_add(cpu.bus.ram.len() as u32) {
        return false;
    }
    cpu.bus.read32(pc - 4) == VENEER_PUSH_LR && cpu.bus.read32(pc - 8) == VENEER_PUSH_R0
}

impl Cpu {
    /// Set `pc` from an exception-return address, honouring the interworking
    /// bit. The interpreter derives the instruction set from CPSR.T.
    fn set_pc_and_state(&mut self, target: u32) {
        const T_BIT: u32 = 1 << 5;
        if target & 1 != 0 {
            self.cpsr |= T_BIT;
            self.r[15] = target & !1;
        } else {
            self.cpsr &= !T_BIT;
            self.r[15] = target & !1;
        }
    }
}

/// Service arguments: `r0..r3`, then the caller's stack above the 8-byte
/// veneer frame (`[sp+8]`, `[sp+12]`, …).
fn arg(cpu: &mut Cpu, sp: u32, index: u32) -> u32 {
    match index {
        0..=3 => cpu.r[index as usize],
        n => cpu.bus.read32(sp.wrapping_add(8 + 4 * (n - 4))),
    }
}

// ---------------------------------------------------------------------------
// The service implementations
// ---------------------------------------------------------------------------


/// Service numbers.
mod s {
    pub const OS_CREATE_THREAD: u32 = 0x10000;
    pub const OS_TERMINATE_THREAD: u32 = 0x10001;
    pub const OS_SET_THREAD_PRIORITY: u32 = 0x10002;
    pub const OS_GET_THREAD_PRIORITY: u32 = 0x10003;
    pub const OS_SUSPEND_THREAD: u32 = 0x10004;
    pub const OS_RESUME_THREAD: u32 = 0x10005;
    pub const OS_WAKEUP_THREAD: u32 = 0x10006;
    pub const OS_EXIT_THREAD: u32 = 0x10007;
    pub const OS_SLEEP: u32 = 0x10008;
    pub const OS_CREATE_SEMAPHORE: u32 = 0x10009;
    pub const OS_WAIT_SEMAPHORE: u32 = 0x1000a;
    pub const OS_RELEASE_SEMAPHORE: u32 = 0x1000b;
    pub const OS_CLOSE_SEMAPHORE: u32 = 0x1000c;
    pub const OS_CREATE_EVENT: u32 = 0x1000d;
    pub const OS_WAIT_EVENT: u32 = 0x1000e;
    pub const OS_SET_EVENT: u32 = 0x1000f;
    pub const OS_RESET_EVENT: u32 = 0x10010;
    pub const OS_CLOSE_EVENT: u32 = 0x10011;
    pub const OS_INIT_CRITICAL: u32 = 0x10012;
    pub const OS_ENTER_CRITICAL: u32 = 0x10013;
    pub const OS_LEAVE_CRITICAL: u32 = 0x10014;
    pub const OS_DELETE_CRITICAL: u32 = 0x10015;
    pub const OS_SET_LAST_ERROR: u32 = 0x10016;
    pub const OS_GET_LAST_ERROR: u32 = 0x10017;
    pub const OS_CREATE_MSGQUE: u32 = 0x10018;
    pub const OS_POST_MSGQUE: u32 = 0x10019;
    pub const OS_SEND_MSGQUE: u32 = 0x1001a;
    pub const OS_PEEK_MSGQUE: u32 = 0x1001b;
    pub const OS_GET_MSGQUE: u32 = 0x1001c;
    pub const OS_CLOSE_MSGQUE: u32 = 0x1001d;
    pub const INTERRUPT_INITIALIZE: u32 = 0x1001e;
    pub const INTERRUPT_ENABLE: u32 = 0x1001f;
    pub const INTERRUPT_DISABLE: u32 = 0x10020;
    pub const INTERRUPT_DONE: u32 = 0x10021;
    pub const INTERRUPT_SET_MODE: u32 = 0x10022;
    pub const DISABLE_AUTOSYNC: u32 = 0x10023;
    pub const ENABLE_AUTOSYNC: u32 = 0x10024;
    pub const GETVECT: u32 = 0x10025;
    pub const SETVECT: u32 = 0x10026;
    pub const GET_LCD_CONTRAST: u32 = 0x10027;
    pub const SET_LCD_CONTRAST: u32 = 0x10028;
    pub const LCD_ON: u32 = 0x10029;
    pub const LCD_OFF: u32 = 0x1002a;
    pub const CHECK_LCD_ON: u32 = 0x1002b;
    pub const SET_TIMER1_HANDLER: u32 = 0x1002e;
    pub const GET_TIMER1_HANDLER: u32 = 0x10030;
    pub const LMALLOC: u32 = 0x10037;
    pub const LCALLOC: u32 = 0x10038;
    pub const LREALLOC: u32 = 0x10039;
    pub const LFREE: u32 = 0x1003a;
    pub const SET_AUTO_POWER_OFF: u32 = 0x1002f;
    pub const SYS_POWER_OFF: u32 = 0x10032;
    pub const BATTERY_LOW_CHECK: u32 = 0x10036;
    pub const SET_SYSTEM_VARIABLE: u32 = 0x1004c;
    pub const FCLOSE: u32 = 0x100ca;
    pub const FFLUSHALL: u32 = 0x100cd;
    pub const FSEEK: u32 = 0x100cf;
    pub const FTELL: u32 = 0x100d0;
    pub const FREAD: u32 = 0x100d4;
    pub const FWRITE: u32 = 0x100d7;
    pub const GET_PROFILE_STRING: u32 = 0x10111;
    pub const WRITE_PROFILE_STRING: u32 = 0x10112;
    pub const WFOPEN: u32 = 0x1026f;
    pub const WREMOVE: u32 = 0x10274;
    pub const WRENAME: u32 = 0x10275;
    pub const WRMDIR: u32 = 0x10278;
    pub const WCHDIR: u32 = 0x10279;
    pub const GET_EVENT: u32 = 0x1003f;
    pub const SET_EVENT_TYPE: u32 = 0x10041;
    pub const GET_EVENT_TYPE: u32 = 0x10042;
    // Display and GDI pane services
    pub const SET_TRANSPARENT_COLOR: u32 = 0x10065;
    pub const GET_TRANSPARENT_COLOR: u32 = 0x10066;
    pub const RGB_SET_BK_COLOR: u32 = 0x10067;
    pub const RGB_SET_COLOR: u32 = 0x10068;
    pub const RGB_GET_BK_COLOR: u32 = 0x10069;
    pub const RGB_GET_COLOR: u32 = 0x1006a;
    pub const GET_ACTIVE_LCD: u32 = 0x1008d;
    pub const DELETE_LCD_OBJECT: u32 = 0x10092;
    pub const GET_MAX_SCR_X: u32 = 0x10190;
    pub const GET_MAX_SCR_Y: u32 = 0x10191;
    pub const GET_SYS_TIME: u32 = 0x100a5;
    pub const GET_LANGUAGE_TYPE: u32 = 0x100a9;
    pub const GET_MASTER_ID_INFO: u32 = 0x100c1;
    pub const GET_CURRENT_PATH_A: u32 = 0x10119;
    pub const ALLOC_BLOCK: u32 = 0x10145;
    // boot-path services discovered by measurement (see the module docs)
    pub const PROGRAM_IS_RUNNING_A: u32 = 0x1011a;
    pub const AFN_SPLIT: u32 = 0x100c5;
    pub const AFN_MERGE: u32 = 0x100c6;
    pub const AGETCURDIR: u32 = 0x100e3;
    pub const FS_GET_DISK_ROOM_STATE: u32 = 0x100eb;
    pub const OPEN_FILE: u32 = 0x100ec;
    pub const CLOSE_FILE: u32 = 0x100ef;
    pub const READ_FILE: u32 = 0x100f0;
    pub const FSEEK_FILE: u32 = 0x100f1;
    pub const FILE_SIZE: u32 = 0x100f2;
    pub const OPEN_SUB_FILE: u32 = 0x100f3;
    pub const FILESIZE: u32 = 0x100cb;
    pub const GET_MODULE_FILE_NAME_A: u32 = 0x10287;
    pub const LOAD_LIBRARY_A: u32 = 0x10286;
    pub const GET_APPLICATION_HEAD_INFO_A: u32 = 0x102cb;
    pub const WRITE_COM_DEBUG_MSG: u32 = 0x102a1;
    pub const FIND_RESOURCE_W: u32 = 0x10293;
    pub const FREE_LIBRARY: u32 = 0x10297;
    // directory enumeration over the attached workspace VFS
    pub const FIND_FIRST: u32 = 0x10270;
    pub const FIND_NEXT: u32 = 0x10271;
    pub const FIND_CLOSE: u32 = 0x100da;
    // stream I/O over the attached workspace VFS
    pub const CREATE_FILE: u32 = 0x102a7;
    pub const DEVICE_IO_CONTROL: u32 = 0x102ac;
    pub const CLOSE_HANDLE: u32 = 0x102ad;
    pub const WMKDIR: u32 = 0x10277;
}

// ---- guest memory helpers ------------------------------------------------

/// Copy bytes only into the mapped RAM window, never into the MMIO/low-register
/// regions. Returns false for NULL, overflowing, or out-of-range pointers.
fn write_guest_bytes(cpu: &mut Cpu, addr: u32, bytes: &[u8]) -> bool {
    let Some(end) = addr.checked_add(bytes.len() as u32) else {
        return false;
    };
    let ram_end = cpu.bus.base.wrapping_add(cpu.bus.ram.len() as u32);
    if addr < cpu.bus.base || end > ram_end {
        return false;
    }
    let offset = (addr - cpu.bus.base) as usize;
    cpu.bus.ram[offset..offset + bytes.len()].copy_from_slice(bytes);
    true
}

// ---- files ---------------------------------------------------------------

/// Run `f` on the attached workspace, or answer `absent` when there is none.
fn with_vfs<R>(absent: R, f: impl FnOnce(&mut Vfs) -> R) -> R {
    WORKSPACE.with(|cell| match cell.borrow_mut().as_mut() {
        Some(vfs) => f(vfs),
        None => absent,
    })
}

/// A `FILE*`: a cursor over a workspace file. The bytes stay in the [`Vfs`], so
/// every stream on a path sees the same contents.
struct Stream {
    handle: u32,
    path: String,
    pos: usize,
    readable: bool,
    writable: bool,
    append: bool,
}

impl Stream {
    /// C `fopen` semantics for `r`/`w`/`a` with optional `+`.
    fn open(path: &str, mode: &str, handle: u32) -> Option<Self> {
        let plus = mode.contains('+');
        let kind = mode.chars().next()?;
        let opened = with_vfs(false, |vfs| match kind {
            'r' => vfs.file(path).is_some(),
            'w' => vfs.create(path),
            'a' => vfs.file(path).is_some() || vfs.create(path),
            _ => false,
        });
        opened.then(|| Self {
            handle,
            path: path.to_string(),
            pos: 0,
            readable: kind == 'r' || plus,
            writable: kind != 'r' || plus,
            append: kind == 'a',
        })
    }

    fn read(&mut self, out: &mut [u8]) -> usize {
        if !self.readable {
            return 0;
        }
        let n = with_vfs(0, |vfs| {
            let rest = vfs.file(&self.path).and_then(|b| b.get(self.pos..)).unwrap_or_default();
            let n = out.len().min(rest.len());
            out[..n].copy_from_slice(&rest[..n]);
            n
        });
        self.pos += n;
        n
    }

    /// Writing past the end zero-fills the gap, like a sparse seek in C.
    fn write(&mut self, data: &[u8]) -> usize {
        if !self.writable {
            return 0;
        }
        let end = with_vfs(None, |vfs| {
            let bytes = vfs.file_mut(&self.path)?;
            let pos = if self.append { bytes.len() } else { self.pos };
            let end = pos.checked_add(data.len())?;
            if bytes.len() < end {
                bytes.resize(end, 0);
            }
            bytes[pos..end].copy_from_slice(data);
            Some(end)
        });
        match end {
            Some(end) => {
                self.pos = end;
                data.len()
            }
            None => 0,
        }
    }

    /// `whence`: 0 from the start, 1 from here, 2 from the end.
    fn seek(&mut self, offset: i32, whence: u32) -> Option<()> {
        let from = match whence & 0xffff {
            0 => 0,
            1 => self.pos,
            2 => with_vfs(None, |vfs| vfs.file(&self.path).map(Vec::len))?,
            _ => return None,
        };
        self.pos = from.checked_add_signed(offset as isize)?;
        Some(())
    }
}

/// The `[section]` a line opens, if it is a section header.
fn ini_section(line: &str) -> Option<&str> {
    Some(line.trim().strip_prefix('[')?.split(']').next()?.trim())
}

/// `key=value`, trimmed; `None` for comments and anything else.
fn ini_entry(line: &str) -> Option<(&str, &str)> {
    let line = line.trim();
    if line.starts_with([';', '#']) {
        return None;
    }
    line.split_once('=').map(|(k, v)| (k.trim(), v.trim()))
}

fn ini_get(text: &str, section: &str, key: &str) -> Option<String> {
    text.lines()
        .skip_while(|l| ini_section(l) != Some(section))
        .skip(1)
        .take_while(|l| ini_section(l).is_none())
        .filter_map(ini_entry)
        .find(|(k, _)| *k == key)
        .map(|(_, v)| v.to_string())
}

/// `text` with `key` set in `section` (added if missing), or removed.
fn ini_set(text: &str, section: &str, key: &str, value: Option<&str>) -> String {
    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();
    let start = match lines.iter().position(|l| ini_section(l) == Some(section)) {
        Some(at) => at + 1,
        None => {
            lines.push(format!("[{section}]"));
            lines.len()
        }
    };
    let end = lines[start..].iter().position(|l| ini_section(l).is_some()).map_or(lines.len(), |n| start + n);
    let at = (start..end).find(|&i| ini_entry(&lines[i]).is_some_and(|(k, _)| k == key));
    match (at, value) {
        (Some(i), Some(v)) => lines[i] = format!("{key}={v}"),
        (Some(i), None) => drop(lines.remove(i)),
        (None, Some(v)) => lines.insert(end, format!("{key}={v}")),
        (None, None) => {}
    }
    lines.iter().map(|l| format!("{l}\r\n")).collect()
}

// ---- guest strings ------------------------------------------------------

/// Read a NUL-terminated guest string, bounded by `max` bytes.
fn read_cstr(cpu: &mut Cpu, addr: u32, max: usize) -> String {
    if addr == 0 {
        return String::new();
    }
    let mut out = String::new();
    for i in 0..max {
        let b = cpu.bus.read8(addr + i as u32) & 0xff;
        if b == 0 {
            break;
        }
        out.push(b as u8 as char);
    }
    out
}

/// Write a NUL-terminated guest string, never past `cap` bytes (including the
/// terminator). Returns the number of characters stored.
fn write_cstr(cpu: &mut Cpu, addr: u32, text: &str, cap: usize) -> usize {
    if addr == 0 || cap == 0 {
        return 0;
    }
    let bytes = text.as_bytes();
    let n = bytes.len().min(cap - 1);
    for (i, b) in bytes[..n].iter().enumerate() {
        cpu.bus.write8(addr + i as u32, *b as u32);
    }
    cpu.bus.write8(addr + n as u32, 0);
    n
}

/// DOS path normalisation: upper case, `/` → `\`, no trailing separator except
/// for a bare drive root (`A:\`).
fn normalise_path(path: &str) -> String {
    let mut out = String::new();
    let mut last_sep = false;
    for ch in path.chars() {
        let ch = if ch == '/' { '\\' } else { ch };
        if ch == '\\' {
            if last_sep {
                continue;
            }
            last_sep = true;
        } else {
            last_sep = false;
        }
        out.push(ch.to_ascii_uppercase());
    }
    if out.len() > 3 && out.ends_with('\\') {
        out.pop();
    }
    out
}

// ---- UTF-16 paths and the virtual clock -----------------------------

/// Read a NUL-terminated UTF-16LE guest string (a DOS wide path), bounded by
/// `max_units` code units. The `_w*` services take wide strings; lossy
/// decoding is deterministic, whereas an error on unpaired surrogates would be
/// a panic vector the guest should not hold.
fn read_utf16(cpu: &mut Cpu, addr: u32, max_units: usize) -> String {
    if addr == 0 {
        return String::new();
    }
    let mut units = Vec::new();
    for i in 0..max_units {
        let unit = (cpu.bus.read16(addr + 2 * i as u32) & 0xffff) as u16;
        if unit == 0 {
            break;
        }
        units.push(unit);
    }
    String::from_utf16_lossy(&units)
}

/// The 8 `SystemTime` fields for `epoch_ms` milliseconds since 1970-01-01 UTC.
///
/// Pure integer arithmetic (Howard Hinnant's `civil_from_days`), because the
/// crate allows no calendar crate and no host clock: the same feed must give
/// the same answers on every host. Day of week follows `tm_wday`
/// (Sunday = 0).
fn system_time_fields(epoch_ms: u64) -> [u16; 8] {
    let days = (epoch_ms / 86_400_000) as i64;
    let secs_of_day = epoch_ms % 86_400_000 / 1000;
    // civil_from_days: days since 1970-01-01 → (year, month 1..=12, day 1..=31).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);                                  // [0, 146_096]
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365; // [0, 399]
    let year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);                // [0, 365]
    let mp = (5 * doy + 2) / 153;                                     // [0, 11]
    let day = doy - (153 * mp + 2) / 5 + 1;                           // [1, 31]
    let month = if mp < 10 { mp + 3 } else { mp - 9 };                // [1, 12]
    let year = year + i64::from(month <= 2);
    // 1970-01-01 was a Thursday; `tm_wday` numbers Sunday 0.
    let dow = (days + 4).rem_euclid(7);
    [
        year as u16,
        month as u16,
        dow as u16,
        day as u16,
        (secs_of_day / 3600) as u16,
        (secs_of_day / 60 % 60) as u16,
        (secs_of_day % 60) as u16,
        (epoch_ms % 1000) as u16,
    ]
}

// ---- DOS 8.3 name split / merge -----------------------------------------

const FNSPLIT_DRIVE: u32 = 0x01;
const FNSPLIT_DIR: u32 = 0x02;
const FNSPLIT_FILENAME: u32 = 0x04;
const FNSPLIT_SUFFIX: u32 = 0x08;
const DOS_PATHNAME_MAX: usize = 260;
const DOS_DIRNAME_MAX: usize = 256;
const DOS_BASENAME_MAX: usize = 9;
const DOS_SUFFIX_MAX: usize = 4;

/// Split `path` into drive / directory / basename / suffix, writing whichever
/// of the four guest buffers are non-NULL. Returns the `FNSPLIT_*` mask of the
/// parts that were found — the firmware uses it to decide what it got.
fn afn_split(
    cpu: &mut Cpu,
    path: &str,
    drive: u32,
    dirname: u32,
    basename: u32,
    suffix: u32,
) -> u32 {
    let mut result = 0u32;
    let mut rest = path;
    if rest.len() >= 2 && rest.as_bytes()[1] == b':' {
        if drive != 0 {
            write_cstr(cpu, drive, &rest[..2], 3);
        }
        result |= FNSPLIT_DRIVE;
        rest = &rest[2..];
    }
    let last_slash = rest.rfind(['\\', '/']);
    let last_dot = rest.rfind('.');
    let stem_end = match last_dot {
        Some(dot) if last_slash.map_or(true, |slash| dot > slash) => Some(dot),
        _ => None,
    };
    let stem_start = last_slash.map_or(0, |slash| slash + 1);
    if basename != 0 {
        let end = stem_end.unwrap_or(rest.len());
        if end > stem_start {
            write_cstr(cpu, basename, &rest[stem_start..end], DOS_BASENAME_MAX);
            result |= FNSPLIT_FILENAME;
        } else {
            write_cstr(cpu, basename, "", DOS_BASENAME_MAX);
        }
    }
    if let Some(dot) = stem_end {
        if suffix != 0 {
            write_cstr(cpu, suffix, &rest[dot..], DOS_SUFFIX_MAX);
        }
        result |= FNSPLIT_SUFFIX;
    } else if suffix != 0 {
        write_cstr(cpu, suffix, "", DOS_SUFFIX_MAX);
    }
    if let Some(slash) = last_slash {
        if dirname != 0 {
            write_cstr(cpu, dirname, &rest[..=slash], DOS_DIRNAME_MAX);
        }
        result |= FNSPLIT_DIR;
    } else if dirname != 0 {
        write_cstr(cpu, dirname, "", DOS_DIRNAME_MAX);
    }
    result
}

/// Rebuild a DOS path from its parts; a drive without `:` gains one.
fn afn_merge(cpu: &mut Cpu, path: u32, drive: &str, dirname: &str, basename: &str, suffix: &str) -> u32 {
    if path == 0 {
        return 0;
    }
    let mut out = String::new();
    let mut result = 0u32;
    if !drive.is_empty() {
        out.push_str(drive);
        if !out.ends_with(':') {
            out.push(':');
        }
        result |= FNSPLIT_DRIVE;
    }
    if !dirname.is_empty() {
        out.push_str(dirname);
        result |= FNSPLIT_DIR;
    }
    if !basename.is_empty() {
        out.push_str(basename);
        result |= FNSPLIT_FILENAME;
    }
    if !suffix.is_empty() {
        out.push_str(suffix);
        result |= FNSPLIT_SUFFIX;
    }
    write_cstr(cpu, path, &out, DOS_PATHNAME_MAX);
    result
}

/// A long file name reduced to the pieces of a DOS short name.
struct ShortParts {
    base: String,
    ext: String,
    /// Characters were dropped, the base or extension was cut, or the base is
    /// a placeholder: the short name cannot equal the long name, so it gets a
    /// numeric tail.
    lossy: bool,
}

/// The base used when nothing legal is left of a name. Our own choice.
const SHORT_PLACEHOLDER: &str = "NONAME";

/// Characters other than letters and digits that a DOS short name may hold.
const SHORT_PUNCTUATION: &str = "$%'-_@~!(){}^#&";

/// Reduce `lfn` by the FAT specification's basis-name steps (Microsoft, "FAT:
/// General Overview of On-Disk Format", Basis-Name Generation Algorithm):
/// upper-case; a character that is not valid in an 8.3 name (anything but
/// ASCII letters, digits and [`SHORT_PUNCTUATION`]) becomes `_` and the
/// conversion is lossy; spaces and leading dots are stripped; the last dot
/// separates the extension; base cut to 8 and extension to 3. Our own
/// choices: dots inside the base are dropped (as Windows does), and a
/// non-ASCII letter counts as invalid because no OEM code page is defined
/// here.
fn short_parts(lfn: &str) -> ShortParts {
    let mut lossy = false;
    let keep = |text: &str, lossy: &mut bool| -> String {
        let mut out = String::new();
        for c in text.chars() {
            if c.is_ascii_alphanumeric() || SHORT_PUNCTUATION.contains(c) {
                out.push(c.to_ascii_uppercase());
            } else {
                out.push('_');
                *lossy = true;
            }
        }
        out
    };
    let squeezed: String = lfn.chars().filter(|c| *c != ' ').collect();
    lossy |= squeezed.len() != lfn.len();
    let trimmed = squeezed.trim_start_matches('.');
    lossy |= trimmed.len() != squeezed.len();
    let (base_raw, ext_raw) = match trimmed.rfind('.') {
        Some(i) => (&trimmed[..i], &trimmed[i + 1..]),
        None => (trimmed, ""),
    };
    if base_raw.contains('.') || (trimmed.ends_with('.') && !trimmed.is_empty()) {
        lossy = true;
    }
    let mut base = keep(&base_raw.replace('.', ""), &mut lossy);
    let mut ext = keep(ext_raw, &mut lossy);
    if base.len() > 8 {
        base.truncate(8);
        lossy = true;
    }
    if ext.len() > 3 {
        ext.truncate(3);
        lossy = true;
    }
    if base.is_empty() {
        base = SHORT_PLACEHOLDER.to_string();
        lossy = true;
    }
    ShortParts { base, ext, lossy }
}

fn short_join(base: &str, ext: &str) -> String {
    if ext.is_empty() { base.to_string() } else { format!("{base}.{ext}") }
}

/// The DOS 8.3 short name of `lfn`, one of the names `dir` lists (the
/// directory's long names in listing order; `lfn` is appended when it is not
/// among them).
///
/// A name that already fits keeps its upper-cased form in compact form, no
/// interior padding (`SDKLIB.DLL`). Any other name gets a numeric tail:
/// `~1` after as much of the base as leaves room, or `~2`, `~3`, and so on
/// when another name of the directory already has the short name. Names that
/// fit are never moved; the others take their tails in listing order, so the
/// answer depends only on the directory's contents, not on which pattern the
/// caller scanned with.
fn dos_short_name(lfn: &str, dir: &[String]) -> String {
    let parts: Vec<ShortParts> = dir.iter().map(|n| short_parts(n)).collect();
    let mut taken: std::collections::HashSet<String> = parts
        .iter()
        .filter(|p| !p.lossy)
        .map(|p| short_join(&p.base, &p.ext))
        .collect();
    let mut result = None;
    let own = short_parts(lfn);
    let appended = !dir.iter().any(|n| n == lfn);
    for (i, name) in dir.iter().map(String::as_str).chain(appended.then_some(lfn)).enumerate() {
        let part = if i < parts.len() { &parts[i] } else { &own };
        let short = if !part.lossy {
            short_join(&part.base, &part.ext)
        } else {
            let mut n = 1u32;
            loop {
                let tail = format!("~{n}");
                let keep = part.base.len().min(8 - tail.len());
                let candidate = short_join(&format!("{}{tail}", &part.base[..keep]), &part.ext);
                if taken.insert(candidate.clone()) {
                    break candidate;
                }
                n += 1;
            }
        };
        if name == lfn {
            result = Some(short);
            break;
        }
    }
    result.unwrap_or_default()
}

/// Populate the guest find context for `handle`'s next entry, without ever
/// writing a host pointer into guest RAM:
///
/// ```text
///   +0x00  u32   the emulator-side index
///   +0x04  u32   the 8.3 short name buffer (the same pointer as `filename`,
///                which is what the tests read)
///   +0x08  u32   filename_lfn : UTF-16 long name
///   +0x0c  u32   filename     : generated 8.3 short name
///   +0x10  u32   filename2_alt: the long name
///   +0x14  u32   size
///   +0x18/+0x1c/+0x20  mtime/btime/atime: 0 (prime-core has no host clock, so
///          the findfirst memset's zeroes stand)
///   +0x24  u8    attrib_mask (the caller's mask)
///   +0x25  u8    attrib: ATTR_DIR for directories, else 0 (all workspace
///          files are writable)
/// ```
fn fill_find_match(cpu: &mut Cpu, ctx: u32, h: &mut FindHandle) {
    let (long, entry) = &h.entries[h.next];
    let sfn = dos_short_name(long, &h.siblings);
    // 8.3 short name: written once, pointed at from both slots that name it.
    write_cstr(cpu, h.sfn_buf, &sfn, FIND_SFN_BYTES as usize);
    // UTF-16 long name (filename_lfn), NUL-terminated.
    let mut off = 0u32;
    for unit in long.encode_utf16().take((FIND_LFN_BYTES as usize / 2).saturating_sub(1)) {
        cpu.bus.write16(h.lfn_buf + off, unit as u32);
        off += 2;
    }
    cpu.bus.write16(h.lfn_buf + off, 0);
    // Long-name mirror (filename2_alt): the ASCII form.
    write_cstr(cpu, h.alt_buf, long, FIND_LFN_BYTES as usize);
    cpu.bus.write32(ctx + 0x04, h.sfn_buf);
    cpu.bus.write32(ctx + 0x08, h.lfn_buf);
    cpu.bus.write32(ctx + 0x0c, h.sfn_buf);
    cpu.bus.write32(ctx + 0x10, h.alt_buf);
    cpu.bus.write32(ctx + 0x14, entry.size);
    cpu.bus.write32(ctx + 0x18, 0); // mtime
    cpu.bus.write32(ctx + 0x1c, 0); // btime
    cpu.bus.write32(ctx + 0x20, 0); // atime
    cpu.bus.write8(ctx + 0x24, h.attrib_mask & 0xff);
    cpu.bus.write8(ctx + 0x25, if entry.is_dir { ATTR_DIR } else { 0 });
}





/// Run one service. Returns `(value_for_r0, implemented)`.
fn invoke(st: &mut State, cpu: &mut Cpu, pc: u32, number: u32) -> (u32, bool) {
    let sp = cpu.r[13];
    let a0 = arg(cpu, sp, 0);
    let a1 = arg(cpu, sp, 1);
    let a2 = arg(cpu, sp, 2);
    let a3 = arg(cpu, sp, 3);

    match number {
        // ---- threads ------------------------------------------------------
        s::OS_CREATE_THREAD => {
            // OSCreateThread(fn, arg, stack_size, defer_start). Fills the
            // thread object (field list in the module documentation);
            // `Scheduler::on_service` starts a guest thread from it. A null
            // entry function fails. `stack_size` 0 selects the scheduler's
            // default stack; a nonzero `defer_start` creates it suspended.
            if a0 == 0 {
                st.last_error = LAST_ERROR_INVALID_PARAMETER;
                return (0, true);
            }
            let Some(addr) = st.object(cpu, Kind::Thread, THREAD_BYTES, KIND_THREAD) else {
                st.last_error = LAST_ERROR_NO_MEMORY;
                return (0, true);
            };
            cpu.bus.write32(addr + 0x18, a0);
            cpu.bus.write32(addr + 0x1c, a1);
            cpu.bus.write16(addr + 0x20, if a3 != 0 { THREAD_FLAG_DEFERRED } else { 0 });
            cpu.bus.write16(addr + 0x22, THREAD_PRIORITY_NORMAL);
            cpu.bus.write32(addr + 0x24, a2);
            st.last_error = LAST_ERROR_NONE;
            (addr, true)
        }
        s::OS_TERMINATE_THREAD => {
            if st.is_object(a0, Kind::Thread) {
                cpu.bus.write32(a0 + 0x0c, a1); // exit code
                st.last_error = LAST_ERROR_NONE;
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
            }
            (0, true)
        }
        s::OS_SET_THREAD_PRIORITY => {
            if st.is_object(a0, Kind::Thread) {
                cpu.bus.write16(a0 + 0x22, a1 & 0xffff);
                (1, true)
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        }
        s::OS_GET_THREAD_PRIORITY => {
            if st.is_object(a0, Kind::Thread) {
                (cpu.bus.read16(a0 + 0x22) & 0xffff, true)
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        }
        s::OS_SUSPEND_THREAD => {
            if st.is_object(a0, Kind::Thread) {
                let flags = cpu.bus.read16(a0 + 0x20) | 0x08;
                cpu.bus.write16(a0 + 0x20, flags & 0xffff);
                (1, true)
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        }
        s::OS_RESUME_THREAD => {
            if st.is_object(a0, Kind::Thread) {
                let flags = cpu.bus.read16(a0 + 0x20) & !0x08;
                cpu.bus.write16(a0 + 0x20, flags & 0xffff);
                (1, true)
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        }
        s::OS_WAKEUP_THREAD => {
            // `Scheduler::on_service` ends the target's sleep.
            st.last_error = LAST_ERROR_NONE;
            (1, true)
        }
        s::OS_EXIT_THREAD => {
            // `Scheduler::on_service` retires the calling thread.
            st.last_error = LAST_ERROR_NONE;
            (0, true)
        }
        s::OS_SLEEP => {
            if cpu.wait.park(clock_ms(cpu), a0 as u64) || cpu.wait.thread != 0 {
                return (a0, true);
            }
            // No scheduler behind the call: advance the virtual clock instead.
            st.slept_ms = st.slept_ms.saturating_add(a0 as u64);
            (a0, true)
        }

        // ---- semaphores ---------------------------------------------------
        s::OS_CREATE_SEMAPHORE => {
            let addr = match st.object(cpu, Kind::Semaphore, SEMAPHORE_BYTES, KIND_SEMAPHORE) {
                Some(addr) => addr,
                None => return (0, true),
            };
            cpu.bus.write16(addr + 0x08, a0 & 0x7fff);
            st.last_error = LAST_ERROR_NONE;
            (addr, true)
        }
        s::OS_WAIT_SEMAPHORE => {
            if !st.is_object(a0, Kind::Semaphore) {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (WAIT_RESULT_ERROR, true);
            }
            let count = cpu.bus.read16(a0 + 0x08) & 0xffff;
            if count == 0 {
                // The unsatisfied wait is *reported* (spec §8.4): one row per
                // object, one wait per call. Then it blocks, or times out.
                if cpu.wait.first_attempt() {
                    st.note_wait(a0, "semaphore", pc, cpu.instructions);
                }
                cpu.wait.park(clock_ms(cpu), wait_timeout(a1));
                (WAIT_RESULT_TIMEOUT, true)
            } else {
                cpu.bus.write16(a0 + 0x08, count - 1);
                (WAIT_RESULT_RESOLVED, true)
            }
        }
        s::OS_RELEASE_SEMAPHORE => {
            if !st.is_object(a0, Kind::Semaphore) {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (0, true);
            }
            let count = cpu.bus.read16(a0 + 0x08) & 0xffff;
            cpu.bus.write16(a0 + 0x08, (count + 1).min(0x7fff));
            st.note_set(a0, "semaphore");
            signal();
            (1, true)
        }
        s::OS_CLOSE_SEMAPHORE => {
            if st.is_object(a0, Kind::Semaphore) {
                cpu.bus.write32(a0, 0);
                st.objects.retain(|o| !(o.addr == a0 && o.kind == Kind::Semaphore));
            }
            (1, true)
        }

        // ---- events -------------------------------------------------------
        s::OS_CREATE_EVENT => {
            let addr = match st.object(cpu, Kind::Event, EVENT_BYTES, KIND_EVENT) {
                Some(addr) => addr,
                None => return (0, true),
            };
            cpu.bus.write32(addr + 0x04, if a1 != 0 { 1 } else { 0 });
            cpu.bus.write16(addr + 0x08, if a0 != 0 { 1 } else { 0 });
            (addr, true)
        }
        s::OS_WAIT_EVENT => {
            if !st.is_object(a0, Kind::Event) {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (WAIT_RESULT_ERROR, true);
            }
            let flag = cpu.bus.read32(a0 + 0x04);
            if flag == 0 {
                // The wait is *reported* (spec §8.4): one row per object, one
                // wait per call — `OS_SET_EVENT` closes it. Then it blocks, or
                // times out.
                if cpu.wait.first_attempt() {
                    st.note_wait(a0, "event", pc, cpu.instructions);
                }
                cpu.wait.park(clock_ms(cpu), wait_timeout(a1));
                return (WAIT_RESULT_TIMEOUT, true);
            }
            let latch = cpu.bus.read16(a0 + 0x08);
            if latch == 0 {
                cpu.bus.write32(a0 + 0x04, 0); // auto-reset
            }
            if st.key_gate.event == a0 {
                st.key_gate.ignored = 0;
                if st.key_gate.since.is_some() {
                    signal(); // wake the reader that is holding a key
                }
            }
            (WAIT_RESULT_RESOLVED, true)
        }
        s::OS_SET_EVENT => {
            if !st.is_object(a0, Kind::Event) {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (0, true);
            }
            cpu.bus.write32(a0 + 0x04, 1);
            st.note_set(a0, "event");
            if cpu.wait.thread != 0 && cpu.wait.thread == st.key_gate.reader {
                st.key_gate.event = a0;
            }
            signal();
            (1, true)
        }
        s::OS_RESET_EVENT => {
            if !st.is_object(a0, Kind::Event) {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (0, true);
            }
            cpu.bus.write32(a0 + 0x04, 0);
            (1, true)
        }
        s::OS_CLOSE_EVENT => {
            if st.is_object(a0, Kind::Event) {
                cpu.bus.write32(a0, 0);
                st.objects.retain(|o| !(o.addr == a0 && o.kind == Kind::Event));
            }
            (1, true)
        }

        // ---- critical sections --------------------------------------------
        s::OS_INIT_CRITICAL => {
            let ram_end = cpu.bus.base.wrapping_add(cpu.bus.ram.len() as u32);
            if a0 == 0 || a0 < cpu.bus.base || a0.wrapping_add(CRITICAL_SECTION_BYTES) > ram_end {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                return (0, true);
            }
            let dispatch = st.dispatch(cpu, Kind::CritSec);
            cpu.bus.write32(a0, dispatch); // callable: returns 0
            cpu.bus.write32(a0 + 0x04, KIND_CRITICAL_SECTION);
            cpu.bus.write32(a0 + 0x08, 0); // entered count
            cpu.bus.write32(a0 + 0x0c, 0); // owner
            st.journal(a0, 0, dispatch, "dispatch");
            st.journal(a0, 0x04, KIND_CRITICAL_SECTION, "magic");
            st.objects.push(Obj { addr: a0, kind: Kind::CritSec });
            (0, true)
        }
        s::OS_ENTER_CRITICAL | s::OS_LEAVE_CRITICAL | s::OS_DELETE_CRITICAL => {
            if number != s::OS_DELETE_CRITICAL && st.is_object(a0, Kind::CritSec) {
                let depth = cpu.bus.read32(a0 + 0x08);
                let me = cpu.wait.thread;
                if number == s::OS_ENTER_CRITICAL {
                    // Recursive for its owner, blocking for everyone else.
                    let owner = cpu.bus.read32(a0 + 0x0c);
                    if depth > 0 && owner != me && cpu.wait.park(0, crate::sched::FOREVER) {
                        return (0, true);
                    }
                    // The emulator-side depth mirrors the guest's entered
                    // count (the delivery mask's second half, spec §8.4).
                    st.cs_depth = st.cs_depth.wrapping_add(1);
                    cpu.bus.write32(a0 + 0x08, depth.wrapping_add(1));
                    cpu.bus.write32(a0 + 0x0c, me);
                } else {
                    st.cs_depth = st.cs_depth.saturating_sub(1);
                    cpu.bus.write32(a0 + 0x08, depth.saturating_sub(1));
                    if depth <= 1 {
                        cpu.bus.write32(a0 + 0x0c, 0);
                        signal();
                    }
                }
            }
            (0, true)
        }

        // ---- error state --------------------------------------------------
        s::OS_SET_LAST_ERROR => {
            st.last_error = a0;
            (0, true)
        }
        s::OS_GET_LAST_ERROR => (st.last_error, true),

        // ---- message queues ----------------------------------------------
        s::OS_CREATE_MSGQUE => {
            let addr = match st.object(cpu, Kind::MsgQue, MESSAGE_QUEUE_BYTES, KIND_MESSAGE_QUEUE) {
                Some(addr) => addr,
                None => return (0, true),
            };
            let capacity = if a0 == 0 { 8 } else { a0.min(64) };
            cpu.bus.write32(addr + 0x04, 0);
            cpu.bus.write32(addr + 0x08, capacity);
            st.queues.push(Queue { addr, msgs: Vec::new(), capacity });
            (addr, true)
        }
        s::OS_POST_MSGQUE | s::OS_SEND_MSGQUE => {
            match st.queues.iter_mut().find(|q| q.addr == a0) {
                Some(q) => {
                    if q.msgs.len() as u32 >= q.capacity {
                        return (0, true);
                    }
                    q.msgs.push(a1);
                    let depth = q.msgs.len() as u32;
                    cpu.bus.write32(a0 + 0x04, depth);
                    (1, true)
                }
                None => {
                    st.last_error = LAST_ERROR_INVALID_HANDLE;
                    (0, true)
                }
            }
        }
        s::OS_PEEK_MSGQUE => match st.queues.iter().find(|q| q.addr == a0) {
            Some(q) => (if q.msgs.is_empty() { 0 } else { 1 }, true),
            None => {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        },
        s::OS_GET_MSGQUE => {
            let popped = match st.queues.iter_mut().find(|q| q.addr == a0) {
                Some(q) => {
                    let v = if q.msgs.is_empty() { None } else { Some(q.msgs.remove(0)) };
                    let depth = q.msgs.len() as u32;
                    cpu.bus.write32(a0 + 0x04, depth);
                    v
                }
                None => {
                    st.last_error = LAST_ERROR_INVALID_HANDLE;
                    return (0, true);
                }
            };
            match popped {
                Some(v) => {
                    if a1 != 0 {
                        cpu.bus.write32(a1, v);
                    }
                    (1, true)
                }
                None => (0, true),
            }
        }
        s::OS_CLOSE_MSGQUE => {
            st.queues.retain(|q| q.addr != a0);
            if st.is_object(a0, Kind::MsgQue) {
                cpu.bus.write32(a0, 0);
                st.objects.retain(|o| !(o.addr == a0 && o.kind == Kind::MsgQue));
            }
            (1, true)
        }

        // ---- interrupts ---------------------------------------------------
        s::INTERRUPT_INITIALIZE => {
            // InterruptInitialize(irq, arg, handler): remember the handler so
            // GetVector-style chaining sees a real value, and, for the timer's
            // irq, open the delivery mask. Only `TIMER_IRQ` moves the mask.
            let handler = a2;
            match st.irq_handlers.iter_mut().find(|(irq, _)| *irq == a0) {
                Some(entry) => entry.1 = handler,
                None => st.irq_handlers.push((a0, handler)),
            }
            if a0 == crate::timer::TIMER_IRQ {
                st.timer_enabled = true;
            }
            (1, true)
        }
        s::INTERRUPT_ENABLE => {
            // InterruptEnable opens the mask, for the timer's irq only.
            if a0 == crate::timer::TIMER_IRQ {
                st.timer_enabled = true;
            }
            (1, true)
        }
        s::INTERRUPT_DISABLE => {
            // InterruptDisable closes the mask.
            if a0 == crate::timer::TIMER_IRQ {
                st.timer_enabled = false;
            }
            (1, true)
        }
        // InterruptDone is a no-op; SetMode returns 0.
        s::INTERRUPT_DONE | s::INTERRUPT_SET_MODE => {
            (1, true)
        }
        s::DISABLE_AUTOSYNC | s::ENABLE_AUTOSYNC => (0, true),

        // ---- vectors ------------------------------------------------------
        s::GETVECT => {
            if let Some((_, handler)) = st.vectors.iter().find(|(v, _)| *v == a0) {
                return (*handler, true);
            }
            let handler = st.stub(cpu, 0);
            if handler == 0 {
                return (0, true);
            }
            // Thumb bit already set: the firmware installs this as a default
            // handler and branches to it with bx/blx, so it returns 0 safely.
            st.vectors.push((a0, handler));
            st.journal(0, a0, handler, "getvect");
            (handler, true)
        }
        s::SETVECT => {
            match st.vectors.iter_mut().find(|(v, _)| *v == a0) {
                Some(entry) => entry.1 = a1,
                None => st.vectors.push((a0, a1)),
            }
            (0, true)
        }

        // ---- LCD ----------------------------------------------------------
        s::GET_LCD_CONTRAST => (st.contrast, true),
        s::SET_LCD_CONTRAST => {
            st.contrast = a0;
            (0, true)
        }
        s::LCD_ON => {
            st.lcd_on = true;
            (0, true)
        }
        s::LCD_OFF => {
            st.lcd_on = false;
            (0, true)
        }
        s::CHECK_LCD_ON => (if st.lcd_on { 1 } else { 0 }, true),

        // ---- P3 LCD panes & GDI pixel path --------------------------------
        s::GET_ACTIVE_LCD => {
            if !st.ensure_lcd(cpu) {
                return (0, true);
            }
            st.sync_active_lcd_cell(cpu);
            st.lcd_on = true;
            (st.lcd.cell_va, true)
        }
        s::DELETE_LCD_OBJECT => (0, true),
        s::GET_MAX_SCR_X => ((LCD_WIDTH - 1) as u32, true),
        s::GET_MAX_SCR_Y => ((LCD_HEIGHT - 1) as u32, true),
        s::SET_TRANSPARENT_COLOR => {
            let prev = st.lcd.transparent_color;
            st.lcd.transparent_color = a0;
            (prev, true)
        }
        s::GET_TRANSPARENT_COLOR => (st.lcd.transparent_color, true),
        s::RGB_SET_BK_COLOR => {
            let prev = st.lcd.bk_color;
            st.lcd.bk_color = a0;
            (prev, true)
        }
        s::RGB_SET_COLOR => {
            let prev = st.lcd.fg_color;
            st.lcd.fg_color = a0;
            (prev, true)
        }
        s::RGB_GET_BK_COLOR => (st.lcd.bk_color, true),
        s::RGB_GET_COLOR => (st.lcd.fg_color, true),

        // ---- timers -------------------------------------------------------
        s::SET_TIMER1_HANDLER => {
            st.timer1_handler = a0;
            (0, true)
        }
        s::GET_TIMER1_HANDLER => (st.timer1_handler, true),

        // ---- heap ---------------------------------------------------------
        s::LMALLOC | s::ALLOC_BLOCK | s::LCALLOC => {
            let size = match number {
                s::LCALLOC => a0.saturating_mul(a1.max(1)),
                _ => a0,
            };
            match st.alloc(cpu, size) {
                Some(addr) => {
                    st.last_error = LAST_ERROR_NONE;
                    (addr, true)
                }
                None => {
                    st.last_error = LAST_ERROR_NO_MEMORY;
                    (0, true)
                }
            }
        }
        s::LREALLOC => {
            // realloc(NULL, n) behaves like malloc(n); a shrink keeps its place.
            let old_size = st.heap.size(a0).unwrap_or(0);
            if a0 != 0 && a1 <= old_size {
                return (a0, true);
            }
            let Some(new_addr) = st.alloc(cpu, a1) else {
                st.last_error = LAST_ERROR_NO_MEMORY;
                return (0, true);
            };
            for off in (0..old_size).step_by(4) {
                let v = cpu.bus.read32(a0 + off);
                cpu.bus.write32(new_addr + off, v);
            }
            st.heap.free(a0);
            st.last_error = LAST_ERROR_NONE;
            (new_addr, true)
        }
        s::LFREE => {
            st.heap.free(a0);
            // `_lfree` returns the pointer it was given.
            (a0, true)
        }
        s::GET_EVENT => {
            let clock = clock_ms(cpu);
            st.key_gate.reader = cpu.wait.thread;
            if st.hold_key(cpu, clock) {
                return (0, true);
            }
            let packet = match take_queued_input()
                .or_else(|| st.take_indicator_if_due(st.slept_ms + clock))
            {
                Some(packet) => packet,
                // Idle: block until input arrives or the next 1 Hz heartbeat is
                // due. A caller that cannot block gets an INVALID packet.
                None => {
                    let next = st.next_indicator_ms.saturating_sub(st.slept_ms + clock);
                    if cpu.wait.park(clock, next) {
                        return (0, true);
                    }
                    UiEventPacket::zeroed(0)
                }
            };
            write_guest_bytes(cpu, a0, &packet.bytes);
            (0, true)
        }
        s::SET_EVENT_TYPE => (std::mem::replace(&mut st.event_mask, a0), true),
        s::GET_EVENT_TYPE => (st.event_mask, true),

        // ---- time ---------------------------------------------------------
        s::GET_SYS_TIME => {
            if a0 == 0 {
                return (0, true);
            }
            // Deterministic virtual clock, driven by the feed's identity: the
            // pinned start instant plus one millisecond per 1000 executed
            // instructions plus everything spent in OSSleep. Never the host
            // clock — the same feed gives the same answers on every host.
            let epoch_ms = st.settings.rtc_epoch_secs as u64 * 1000
                + st.slept_ms
                + clock_ms(cpu);
            let fields = system_time_fields(epoch_ms);
            // `SystemTime` is eight consecutive u16 fields: a 2-byte stride. Writing
            // them at a 4-byte stride used to hand the firmware a garbage
            // month (0x345f) and a 12,328-word walk of unmapped MMIO.
            for (i, v) in fields.iter().enumerate() {
                cpu.bus.write16(a0 + 2 * i as u32, *v as u32);
            }
            (a0, true)
        }
        s::GET_LANGUAGE_TYPE => (1, true), // English

        // ---- machine identity: what GetMasterIDInfo answers ---------------
        s::GET_MASTER_ID_INFO => {
            // The 172-byte packed block: zeroed, then the version string at
            // +0x28, the serial as a string at +0x3a, and u16 1s at +0x6e/+0x70;
            // the call returns 0. The serial is the feed's, so a feed edit
            // changes the identity a replay reproduces.
            if a0 == 0 {
                return (0, true);
            }
            for off in (0..MASTER_ID_SIZE).step_by(4) {
                cpu.bus.write32(a0 + off, 0);
            }
            write_cstr(cpu, a0 + MASTER_ID_VERSION_AT, MASTER_ID_VERSION, 16);
            write_cstr(cpu, a0 + MASTER_ID_SERIAL_AT, &st.settings.serial.to_string(), 16);
            cpu.bus.write16(a0 + 0x6e, 1);
            cpu.bus.write16(a0 + 0x70, 1);
            (0, true)
        }

        // ---- filesystem-adjacent path queries -----------------------------
        s::GET_CURRENT_PATH_A => {
            // The path of the running *program*, not a directory: the firmware
            // opens its resource container (fonts, strings, bitmaps) only when
            // this starts with `\\.\` (0x3061530c).
            let addr = st.cstr(cpu, 0x119, "\\\\.\\ARMFIR.ROM");
            (addr, true)
        }

        // ---- drive state: the attached workspace ---------------------------
        s::FS_GET_DISK_ROOM_STATE => {
            // FSGetDiskRoomState(unk0, info): the free-space u32 lands at
            // info+52 and the call returns 0. The answer is the attached
            // workspace's own measurement, and 0 when no tree is attached: a
            // census boot attaches nothing and must not panic.
            if a1 != 0 {
                let drive = st
                    .settings
                    .current_path
                    .as_bytes()
                    .first()
                    .copied()
                    .unwrap_or(b'A');
                let free =
                    WORKSPACE.with(|cell| cell.borrow().as_ref().map_or(0, |vfs| vfs.free_space(drive)));
                cpu.bus.write32(a1 + 52, free);
            }
            (0, true)
        }
        s::WMKDIR => {
            // _wmkdir(wide path): create one directory level in the attached
            // workspace, so the OS's own directory writes survive within the
            // boot. DOS one level, as `Vfs::mkdir` defines; answers 0 on
            // success, -1 on failure. No tree attached: failure, not a panic.
            let path = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            let created = WORKSPACE.with(|cell| {
                let mut ws = cell.borrow_mut();
                ws.as_mut().map_or(false, |vfs| vfs.mkdir(&path))
            });
            (if created { 0 } else { u32::MAX }, true)
        }

        // ---- boot-path services, found by measurement ----------------------
        s::WRITE_COM_DEBUG_MSG => {
            // The firmware's debug printf: no console in the HLE, but keeping
            // the format string makes the boot log inspectable.
            let msg = read_cstr(cpu, a0, 128);
            if !msg.is_empty() {
                if st.debug_log.len() == 8 {
                    st.debug_log.remove(0);
                }
                st.debug_log.push(msg);
            }
            (0, true)
        }
        s::LOAD_LIBRARY_A => {
            // The only library the firmware loads is `sdklib.dll`; any other
            // name is not one of ours.
            let name = read_cstr(cpu, a0, DOS_PATHNAME_MAX + 1);
            (if name.eq_ignore_ascii_case("sdklib.dll") { SDKLIB_MODULE } else { 0 }, true)
        }
        s::GET_MODULE_FILE_NAME_A => {
            if a0 == SDKLIB_MODULE {
                write_cstr(cpu, a1, "A:\\WINDOW\\SYSTEM\\SDKLIB.DLL", a2 as usize);
            } else if a1 != 0 && a2 != 0 {
                write_cstr(cpu, a1, "", a2 as usize);
            }
            (0, true)
        }
        s::FIND_RESOURCE_W => {
            // `_FindResourceW(module, name, type)` looks up a resource inside a
            // loaded PE. Our image table carries no bytes, so nothing is found
            // and the caller must fall back.
            (0, true)
        }
        s::FREE_LIBRARY => {
            // Unloading the magic SDKLIB handle always succeeds; the table is
            // owned by the service layer and stays valid for the whole boot.
            if a0 == SDKLIB_MODULE || a0 == 0 {
                st.last_error = LAST_ERROR_NONE;
                (1, true)
            } else {
                st.last_error = LAST_ERROR_INVALID_HANDLE;
                (0, true)
            }
        }
        s::GET_APPLICATION_HEAD_INFO_A => {
            // loader_applet_info_t (0x84 bytes, rom_magic at +0). There is no
            // applet ROM spec to describe, so report "empty" rather than stale
            // RAM, and let the caller's error path run.
            if a1 != 0 {
                for off in (0..APPLET_INFO_SIZE).step_by(4) {
                    cpu.bus.write32(a1 + off, 0);
                }
            }
            (0, true)
        }
        s::PROGRAM_IS_RUNNING_A => {
            // A 152-byte process descriptor: +0x58 = "is running", +0x70 = the
            // stream of the running program's data file (system_shim.c).
            let path = read_cstr(cpu, a0, DOS_PATHNAME_MAX);
            if path.is_empty() {
                return (0, true);
            }
            if st.process_desc == 0 {
                match st.alloc(cpu, PROCESS_DESC_SIZE) {
                    Some(addr) => st.process_desc = addr,
                    None => return (0, true),
                }
                cpu.bus.write32(st.process_desc + 0x58, 1);
                let datfile = st.open_file(cpu, "A:\\DUMMY.DAT");
                cpu.bus.write32(st.process_desc + 0x70, datfile);
            }
            (st.process_desc, true)
        }
        s::AFN_SPLIT => {
            let path = read_cstr(cpu, a0, DOS_PATHNAME_MAX + 1);
            let drive = arg(cpu, sp, 1);
            let dirname = arg(cpu, sp, 2);
            let basename = arg(cpu, sp, 3);
            let suffix = arg(cpu, sp, 4);
            (afn_split(cpu, &path, drive, dirname, basename, suffix), true)
        }
        s::AFN_MERGE => {
            let drive = read_cstr(cpu, a1, 8);
            let dirname = read_cstr(cpu, a2, DOS_DIRNAME_MAX);
            let basename = read_cstr(cpu, a3, DOS_BASENAME_MAX);
            let suffix_ptr = arg(cpu, sp, 4);
            let suffix = read_cstr(cpu, suffix_ptr, DOS_SUFFIX_MAX);
            (afn_merge(cpu, a0, &drive, &dirname, &basename, &suffix), true)
        }
        s::AGETCURDIR => {
            let n = write_cstr(cpu, a0, "A:\\", a1 as usize);
            (n as u32, true)
        }
        s::OPEN_FILE => {
            let path = read_cstr(cpu, a0, DOS_PATHNAME_MAX + 1);
            let handle = st.open_file(cpu, &path);
            if handle == 0 {
                st.last_error = LAST_ERROR_FILE_NOT_FOUND;
            }
            (handle, true)
        }
        s::CLOSE_FILE => {
            // _CloseFile answers 1 for a handle this layer held and 0 for
            // anyone else's.
            (st.close_file(a0) as u32, true)
        }
        s::FILESIZE => match st.streams.iter().find(|f| f.handle == a0) {
            Some(f) => (with_vfs(0, |vfs| vfs.file(&f.path).map_or(0, |b| b.len() as u32)), true),
            None => (st.file_size(cpu, a0), true),
        },

        // ---- the resource container: files within `A:\dummy.DAT` ------------
        s::FILE_SIZE => (st.file_size(cpu, a0), true),
        s::FSEEK_FILE => {
            if st.file_bytes(a0).is_none() {
                return (u32::MAX, true);
            }
            let len = cpu.bus.read32(a0 + descriptor::LEN);
            let from = match a2 {
                0 => 0,
                1 => cpu.bus.read32(a0 + descriptor::POS),
                2 => len,
                _ => return (u32::MAX, true),
            };
            match from.checked_add_signed(a1 as i32) {
                Some(pos) if pos <= len => {
                    cpu.bus.write32(a0 + descriptor::POS, pos);
                    (0, true)
                }
                _ => (u32::MAX, true),
            }
        }
        s::OPEN_SUB_FILE => {
            // (parent, offset, size): a handle on that slice of the parent. It
            // outlives the parent, which the firmware closes straight away.
            let Some(bytes) = st.file_bytes(a0) else {
                return (0, true);
            };
            if a1.saturating_add(a2) > cpu.bus.read32(a0 + descriptor::LEN) {
                return (0, true);
            }
            let base = cpu.bus.read32(a0 + descriptor::BASE).wrapping_add(a1);
            (st.open_window(cpu, bytes, a0, base, a2), true)
        }

        // ---- stdio streams ------------------------------------------------
        s::WFOPEN => {
            let path = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            let mode = read_utf16(cpu, a1, 8);
            match Stream::open(&path, &mode, st.next_stream) {
                Some(stream) => {
                    st.next_stream += 1;
                    let handle = stream.handle;
                    st.streams.push(stream);
                    st.last_error = LAST_ERROR_NONE;
                    (handle, true)
                }
                None => {
                    st.last_error = LAST_ERROR_FILE_NOT_FOUND;
                    (0, true)
                }
            }
        }
        // fread/fwrite(ptr, size, count, stream) → whole items transferred.
        s::FREAD | s::FWRITE => {
            let Some(f) = st.streams.iter_mut().find(|f| f.handle == a3) else {
                return (0, true);
            };
            let off = a0.wrapping_sub(cpu.bus.base) as usize;
            let len = (a1 as usize).saturating_mul(a2 as usize);
            let Some(guest) = cpu.bus.ram.get_mut(off..off.saturating_add(len)) else {
                return (0, true);
            };
            let done = if number == s::FREAD { f.read(guest) } else { f.write(guest) };
            (done.checked_div(a1 as usize).unwrap_or(0) as u32, true)
        }
        s::FSEEK => {
            let moved = st.streams.iter_mut().find(|f| f.handle == a0).and_then(|f| f.seek(a1 as i32, a2));
            (if moved.is_some() { 0 } else { u32::MAX }, true)
        }
        s::FTELL => {
            (st.streams.iter().find(|f| f.handle == a0).map_or(u32::MAX, |f| f.pos as u32), true)
        }
        s::FCLOSE => {
            let held = st.streams.len();
            st.streams.retain(|f| f.handle != a0);
            (if st.streams.len() < held { 0 } else { u32::MAX }, true)
        }
        // Writes reach the VFS at once; there is nothing to flush.
        s::FFLUSHALL => (0, true),
        s::WREMOVE => {
            let path = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            (with_vfs(false, |vfs| vfs.remove(&path)) as u32, true)
        }
        s::WRENAME => {
            let from = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            let to = read_utf16(cpu, a1, DOS_PATHNAME_MAX);
            (if with_vfs(false, |vfs| vfs.rename(&from, &to)) { 0 } else { u32::MAX }, true)
        }
        s::WRMDIR => {
            let path = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            (if with_vfs(false, |vfs| vfs.rmdir(&path)) { 0 } else { u32::MAX }, true)
        }
        // The firmware only ever uses absolute paths, so there is no current
        // directory to track; the answer is whether the target exists.
        s::WCHDIR => {
            let path = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            (if with_vfs(false, |vfs| vfs.is_dir(&path)) { 0 } else { u32::MAX }, true)
        }
        s::GET_PROFILE_STRING => {
            // (section, key, default, out, size, file) → characters copied.
            let section = read_cstr(cpu, a0, 64);
            let key = read_cstr(cpu, a1, 64);
            let size = arg(cpu, sp, 4) as usize;
            let file = arg(cpu, sp, 5);
            let file = read_cstr(cpu, file, DOS_PATHNAME_MAX);
            let value = with_vfs(None, |vfs| {
                ini_get(&String::from_utf8_lossy(vfs.file(&file)?), &section, &key)
            });
            let mut value = match value {
                Some(value) => value,
                None => read_cstr(cpu, a2, 1024),
            };
            value.truncate(size.saturating_sub(1));
            if a3 == 0 || size == 0 {
                return (0, true);
            }
            write_cstr(cpu, a3, &value, size);
            (value.len() as u32, true)
        }
        s::WRITE_PROFILE_STRING => {
            // (section, key, value, file); a NULL value deletes the key.
            let section = read_cstr(cpu, a0, 64);
            let key = read_cstr(cpu, a1, 64);
            let value = (a2 != 0).then(|| read_cstr(cpu, a2, 1024));
            let file = read_cstr(cpu, a3, DOS_PATHNAME_MAX);
            let written = !section.is_empty()
                && !key.is_empty()
                && with_vfs(false, |vfs| {
                    let old = vfs.file(&file).map(|b| String::from_utf8_lossy(b).into_owned());
                    let new = ini_set(&old.unwrap_or_default(), &section, &key, value.as_deref());
                    if !vfs.create(&file) {
                        return false;
                    }
                    vfs.file_mut(&file).map(|b| *b = new.into_bytes()).is_some()
                });
            (written as u32, true)
        }

        // ---- power --------------------------------------------------------
        // The machine is off until the user touches it: the caller sleeps until
        // input is queued, which its resumed event thread then reads.
        s::SYS_POWER_OFF => {
            if INPUT_QUEUE.with(|q| q.borrow().is_empty()) {
                cpu.wait.park(0, crate::sched::FOREVER);
                st.off = true;
            }
            (0, true)
        }
        s::SET_AUTO_POWER_OFF | s::SET_SYSTEM_VARIABLE | s::BATTERY_LOW_CHECK => (0, true),
        s::READ_FILE => {
            // _ReadFile(stream, ptr, size): copy from the current position,
            // advance it, answer the bytes read (0 at EOF). Workspace-backed
            // files carry real bytes; built-in table entries are empty, so they
            // answer EOF at once.
            if a1 == 0 {
                return (0, true); // a NULL buffer is refused
            }
            let Some(bytes) = st.file_bytes(a0) else {
                return (0, true);
            };
            let pos = cpu.bus.read32(a0 + descriptor::POS);
            let want = a2.min(cpu.bus.read32(a0 + descriptor::LEN).saturating_sub(pos));
            let start = cpu.bus.read32(a0 + descriptor::BASE).wrapping_add(pos) as usize;
            // The window is guest-writable, so it may point past the file.
            let rest = bytes.get(start..).unwrap_or_default();
            let n = rest.len().min(want as usize);
            for (addr, byte) in (a1..).zip(&rest[..n]) {
                cpu.bus.write8(addr, *byte as u32);
            }
            cpu.bus.write32(a0 + descriptor::POS, pos + n as u32);
            (n as u32, true)
        }
        s::CREATE_FILE => {
            // CreateFile(name, access, share, disposition). A `\\?\` kernel
            // device gets a fresh handle from the device range on every
            // open; any other `\\?\` name (the firmware probes
            // `\\?\INDICATOR`) is not ours and fails. Anything else is a file
            // of the attached workspace, 0 when it or the workspace is absent.
            let name = read_cstr(cpu, a0, DOS_PATHNAME_MAX + 1);
            if name.starts_with("\\\\?\\") {
                let kind = match name.to_ascii_uppercase().as_str() {
                    "\\\\?\\ARCH" => Some(DeviceKind::Arch),
                    "\\\\?\\BACK" => Some(DeviceKind::Back),
                    "\\\\?\\FACTORY" => Some(DeviceKind::Factory),
                    "\\\\?\\BAT" => Some(DeviceKind::Bat),
                    "\\\\?\\USB" => Some(DeviceKind::Usb),
                    _ => None,
                };
                let Some(kind) = kind else {
                    st.last_error = LAST_ERROR_FILE_NOT_FOUND;
                    return (0, true);
                };
                let handle = st.next_device_handle;
                st.next_device_handle += 1;
                st.device_handles.push((handle, kind));
                return (handle, true);
            }
            let Some(bytes) = with_vfs(None, |vfs| vfs.resolve(&name)) else {
                st.last_error = LAST_ERROR_FILE_NOT_FOUND;
                return (0, true);
            };
            let len = bytes.len() as u32;
            (st.open_window(cpu, bytes.into(), 0, 0, len), true)
        }
        s::DEVICE_IO_CONTROL => {
            // DeviceIoControl(handle, request, in, in_size, out, out_size,
            // retlen, overlapped). A handle that is not a device we handed
            // out fails.
            let Some(&(_, kind)) = st.device_handles.iter().find(|(h, _)| *h == a0) else {
                st.last_error = LAST_ERROR_INVALID_PARAMETER;
                return (0, true);
            };
            let (out, out_size) = (arg(cpu, sp, 4), arg(cpu, sp, 5));
            (device_request(st, cpu, kind, a1, (a2, a3), out, out_size), true)
        }
        s::CLOSE_HANDLE => {
            // 1 for a device or file handle we gave out (freed), 0 otherwise.
            if let Some(i) = st.device_handles.iter().position(|(h, _)| *h == a0) {
                st.device_handles.remove(i);
                return (1, true);
            }
            if st.close_file(a0) {
                return (1, true);
            }
            st.last_error = LAST_ERROR_INVALID_HANDLE;
            (0, true)
        }

        // ---- directory enumeration over the attached workspace -----------
        s::FIND_FIRST => {
            // _wfindfirst(const UTF16 *fnmatch, find_context_t *ctx,
            //             int attrib_mask): the pattern is UTF-16, the context is
            // 0x28 bytes, and the answer is 0 on a match, -1 when there is none.
            if a1 == 0 {
                return (u32::MAX, true);
            }
            // Read the pattern before touching the context: a caller may pass
            // buffers that alias (the plan's own find test does), and inputs
            // are consumed before outputs are initialised.
            let pattern = read_utf16(cpu, a0, DOS_PATHNAME_MAX);
            // The memset leaves a zeroed context on every failure path, so a
            // failed find's next findnext is exhausted (index 0 = no handle).
            for off in (0..FIND_CONTEXT_SIZE).step_by(4) {
                cpu.bus.write32(a1 + off, 0);
            }
            // Split the last component off as the pattern. A bare pattern is
            // looked up in the current directory, which this layer always
            // answers as A:\ (AGETCURDIR's pinned answer).
            let (dir, pat) = match pattern.rfind(['\\', '/']) {
                Some(i) => (pattern[..=i].to_string(), pattern[i + 1..].to_string()),
                None => ("A:\\".to_string(), pattern),
            };
            // No workspace attached: the error contract, never the host
            // (the census boots hit this arm with no workspace attached).
            let entries = WORKSPACE.with(|cell| {
                cell.borrow()
                    .as_ref()
                    .map(|vfs| vfs.list_named(&dir, &pat))
                    .unwrap_or_default()
            });
            // The whole directory, for the numeric tails of the short names.
            let siblings: Vec<String> = with_vfs(Vec::new(), |vfs| {
                vfs.list_named(&dir, "*").into_iter().map(|(name, _)| name).collect()
            });
            // A missing directory, a file where a directory was asked for, or
            // a pattern that matches nothing: no handle is created, and the
            // caller sees "no more files" (-1).
            if entries.is_empty() {
                return (u32::MAX, true);
            }
            if st.find_handles.len() >= FIND_HANDLE_CAP {
                return (u32::MAX, true);
            }
            // One guest scratch block per handle, carved into the three name
            // buffers; it is rewritten (never re-grown) on every match.
            let block = match st.alloc(cpu, FIND_SFN_BYTES + 2 * FIND_LFN_BYTES) {
                Some(addr) => addr,
                None => return (u32::MAX, true),
            };
            // The handle's id: monotonic per boot, so `_findclose` can free a
            // slot without renumbering the survivors.
            let slot = st.next_find_slot;
            st.next_find_slot = st.next_find_slot.wrapping_add(1);
            st.find_handles.push(FindHandle {
                slot,
                entries,
                next: 0,
                dir,
                siblings,
                sfn_buf: block,
                lfn_buf: block + FIND_SFN_BYTES,
                alt_buf: block + FIND_SFN_BYTES + FIND_LFN_BYTES,
                attrib_mask: a2,
            });
            // The opaque field (unk0) holds the handle's id: 1-based, because 0
            // is what a fresh context holds after the memset above.
            cpu.bus.write32(a1 + 0x00, slot);
            let handle = st.find_handles.last_mut().expect("just pushed");
            fill_find_match(cpu, a1, handle);
            handle.next = 1;
            (0, true)
        }
        s::FIND_NEXT => {
            // _wfindnext(find_context_t *ctx): advances by the emulator-side
            // index and answers 0 on a match, -1 when exhausted.
            if a0 == 0 {
                return (u32::MAX, true);
            }
            let id = cpu.bus.read32(a0 + 0x00);
            let handle = match st.find_handles.iter().position(|h| h.slot == id) {
                // `position` only answers inside the vec, so the index is in
                // range by construction.
                Some(pos) => &mut st.find_handles[pos],
                None => return (u32::MAX, true),
            };
            if handle.next >= handle.entries.len() {
                return (u32::MAX, true);
            }
            fill_find_match(cpu, a0, handle);
            handle.next += 1;
            (0, true)
        }
        s::FIND_CLOSE => {
            // _findclose(find_context_t *ctx): a NULL ctx is the one error (-1);
            // anything else frees the slot the context's opaque word names,
            // zeroes the 0x28-byte context and answers 0. An unknown id (0,
            // stale, or another boot's) is a no-op success, freeing nothing.
            if a0 == 0 {
                return (u32::MAX, true);
            }
            let id = cpu.bus.read32(a0 + 0x00);
            if let Some(pos) = st.find_handles.iter().position(|h| h.slot == id) {
                st.find_handles.remove(pos);
            }
            for off in (0..FIND_CONTEXT_SIZE).step_by(4) {
                cpu.bus.write32(a0 + off, 0);
            }
            (0, true)
        }

        _ => (0, false),
    }
}

// ---------------------------------------------------------------------------
// Service state table (the census's provenance)
// ---------------------------------------------------------------------------

/// Provenance of service `number`: one arm per number `invoke` implements.
/// Every other number (including ones the firmware reaches, like `__wfopen`
/// `0x1026f`) falls to `Unimplemented`, which is exactly the wall list the
/// parity gate counts. R7: the `reference:` strings are being replaced; see
/// the spec.
pub fn state(number: u32) -> ServiceState {
    use ServiceState::*;
    match number {
        // ---- threads: thread_t descriptors
        s::OS_CREATE_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h; called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_TERMINATE_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_SET_THREAD_PRIORITY => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_GET_THREAD_PRIORITY => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_SUSPEND_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_RESUME_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_WAKEUP_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_EXIT_THREAD => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_SLEEP => Specified { source: "declared in Muteki include/muteki/threading.h" },

        // ---- semaphores
        s::OS_CREATE_SEMAPHORE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_WAIT_SEMAPHORE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_RELEASE_SEMAPHORE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_CLOSE_SEMAPHORE => Specified { source: "declared in Muteki include/muteki/threading.h" },

        // ---- events
        s::OS_CREATE_EVENT => Specified { source: "declared in Muteki include/muteki/threading.h; called 18 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_WAIT_EVENT => Specified { source: "declared in Muteki include/muteki/threading.h; called 325 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_SET_EVENT => Specified { source: "declared in Muteki include/muteki/threading.h; called 344 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_RESET_EVENT => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_CLOSE_EVENT => Specified { source: "declared in Muteki include/muteki/threading.h" },

        // ---- critical sections
        s::OS_INIT_CRITICAL => Specified { source: "declared in Muteki include/muteki/threading.h; called 27 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_ENTER_CRITICAL => Specified { source: "declared in Muteki include/muteki/threading.h; called 1724 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_LEAVE_CRITICAL => Specified { source: "declared in Muteki include/muteki/threading.h; called 1724 times in the golden runs (golden/service-trace.tsv)" },
        s::OS_DELETE_CRITICAL => Specified { source: "declared in Muteki include/muteki/threading.h" },

        // ---- error state
        s::OS_SET_LAST_ERROR => Specified { source: "declared in Muteki include/muteki/errno.h" },
        s::OS_GET_LAST_ERROR => Specified { source: "declared in Muteki include/muteki/errno.h" },

        // ---- message queues: emulator-side rings of single words
        s::OS_CREATE_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_POST_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_SEND_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_PEEK_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_GET_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },
        s::OS_CLOSE_MSGQUE => Specified { source: "declared in Muteki include/muteki/threading.h" },

        // ---- files, profiles, power
        s::SET_AUTO_POWER_OFF => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::SYS_POWER_OFF => Specified { source: "declared in Muteki include/muteki/system.h" },
        s::BATTERY_LOW_CHECK => Specified { source: "called 299 times in the golden runs (golden/service-trace.tsv)" },
        s::SET_SYSTEM_VARIABLE => Specified { source: "called 27 times in the golden runs (golden/service-trace.tsv)" },
        s::FCLOSE => Specified { source: "declared in Muteki include/muteki/fs/file.h; called 568 times in the golden runs (golden/service-trace.tsv)" },
        s::FFLUSHALL => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::FSEEK => Specified { source: "declared in Muteki include/muteki/fs/file.h" },
        s::FTELL => Specified { source: "declared in Muteki include/muteki/fs/file.h" },
        s::FREAD => Specified { source: "declared in Muteki include/muteki/fs/file.h; called 4328 times in the golden runs (golden/service-trace.tsv)" },
        s::FWRITE => Specified { source: "declared in Muteki include/muteki/fs/file.h; called 657 times in the golden runs (golden/service-trace.tsv)" },
        s::GET_PROFILE_STRING => Specified { source: "declared in Muteki include/muteki/ini.h; called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::WRITE_PROFILE_STRING => Specified { source: "declared in Muteki include/muteki/ini.h; called 27 times in the golden runs (golden/service-trace.tsv)" },
        s::WFOPEN => Specified { source: "declared in Muteki include/muteki/fs/file.h, include/muteki/loader.h; called 1045 times in the golden runs (golden/service-trace.tsv)" },
        s::WREMOVE => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 54 times in the golden runs (golden/service-trace.tsv)" },
        s::WRENAME => Specified { source: "declared in Muteki include/muteki/fs/path.h" },
        s::WRMDIR => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 18 times in the golden runs (golden/service-trace.tsv)" },
        s::WCHDIR => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 27 times in the golden runs (golden/service-trace.tsv)" },

        // ---- input events
        s::GET_EVENT => Specified { source: "declared in Muteki include/muteki/ui/framework/event.h, include/muteki/ui/framework/group.h; called 617 times in the golden runs (golden/service-trace.tsv)" },
        s::SET_EVENT_TYPE => Specified { source: "declared in Muteki include/muteki/ui/framework/event.h; called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::GET_EVENT_TYPE => Specified { source: "declared in Muteki include/muteki/ui/framework/event.h; called 9 times in the golden runs (golden/service-trace.tsv)" },

        // ---- interrupts
        s::INTERRUPT_INITIALIZE => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::INTERRUPT_ENABLE => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::INTERRUPT_DISABLE => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::INTERRUPT_DONE => Specified { source: "called 13585 times in the golden runs (golden/service-trace.tsv)" },
        s::INTERRUPT_SET_MODE => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::DISABLE_AUTOSYNC => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::ENABLE_AUTOSYNC => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },

        // ---- vectors
        s::GETVECT => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::SETVECT => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },

        // ---- LCD
        s::GET_LCD_CONTRAST => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::SET_LCD_CONTRAST => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::LCD_ON => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::LCD_OFF => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::CHECK_LCD_ON => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },

        // ---- P3 LCD panes & GDI pixel path
        s::GET_ACTIVE_LCD => Derived { evidence: "firmware trace: called 27 times in the golden runs (golden/service-trace.tsv); also declared in Muteki include/muteki/draw/lcd.h, include/muteki/utils.h" },
        s::DELETE_LCD_OBJECT => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::GET_MAX_SCR_X => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::GET_MAX_SCR_Y => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::SET_TRANSPARENT_COLOR => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::GET_TRANSPARENT_COLOR => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::RGB_SET_BK_COLOR => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::RGB_SET_COLOR => Specified { source: "declared in Muteki include/muteki/draw/lcd.h" },
        s::RGB_GET_BK_COLOR => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::RGB_GET_COLOR => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },

        // ---- timers
        s::SET_TIMER1_HANDLER => Specified { source: "declared in Muteki include/muteki/system.h" },
        s::GET_TIMER1_HANDLER => Specified { source: "declared in Muteki include/muteki/system.h" },

        // ---- heap: guest-RAM bump arena (no host pointer may enter guest RAM)
        s::LMALLOC => Specified { source: "declared in Muteki include/muteki/draw/surface.h, include/muteki/memory.h; called 26354 times in the golden runs (golden/service-trace.tsv)" },
        s::LCALLOC => Specified { source: "declared in Muteki include/muteki/draw/surface.h, include/muteki/memory.h; called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::LREALLOC => Specified { source: "declared in Muteki include/muteki/draw/surface.h, include/muteki/memory.h; called 2306 times in the golden runs (golden/service-trace.tsv)" },
        s::LFREE => Specified { source: "declared in Muteki include/muteki/memory.h; called 13141 times in the golden runs (golden/service-trace.tsv)" },
        s::ALLOC_BLOCK => Specified { source: "declared in Muteki include/muteki/ui/framework/arena.h" },

        // ---- time & identity: the clock is virtual, the identity is the feed's
        s::GET_SYS_TIME => Specified { source: "declared in Muteki include/muteki/datetime.h; called 412 times in the golden runs (golden/service-trace.tsv)" },
        s::GET_LANGUAGE_TYPE => Chosen { source: "our own answer; no declaration by that name in the Muteki headers (name search) and the golden runs never call it" },
        s::GET_MASTER_ID_INFO => Specified { source: "declared in Muteki include/muteki/id.h; called 27 times in the golden runs (golden/service-trace.tsv)" },

        // ---- path queries
        s::GET_CURRENT_PATH_A => Specified { source: "declared in Muteki include/muteki/loader.h; called 9 times in the golden runs (golden/service-trace.tsv)" },

        // ---- drive state: the attached workspace's measurement
        s::FS_GET_DISK_ROOM_STATE => Specified { source: "declared in Muteki include/muteki/fs/path.h" },
        s::WMKDIR => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 1883 times in the golden runs (golden/service-trace.tsv)" },

        // ---- boot-path services, found by measurement
        s::WRITE_COM_DEBUG_MSG => Specified { source: "declared in Muteki include/muteki/utils.h; called 27 times in the golden runs (golden/service-trace.tsv)" },
        s::LOAD_LIBRARY_A => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::GET_MODULE_FILE_NAME_A => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::FIND_RESOURCE_W => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::FREE_LIBRARY => Specified { source: "called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::GET_APPLICATION_HEAD_INFO_A => Specified { source: "declared in Muteki include/muteki/loader.h" },
        s::PROGRAM_IS_RUNNING_A => Specified { source: "declared in Muteki include/muteki/loader.h; called 18 times in the golden runs (golden/service-trace.tsv)" },

        // ---- DOS path helpers and the built-in file table
        s::AFN_SPLIT => Specified { source: "declared in Muteki include/muteki/fs/path.h" },
        s::AFN_MERGE => Specified { source: "declared in Muteki include/muteki/fs/path.h" },
        s::AGETCURDIR => Specified { source: "declared in Muteki include/muteki/fs/path.h" },
        s::FIND_FIRST => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 54 times in the golden runs (golden/service-trace.tsv)" },
        s::FIND_NEXT => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 189 times in the golden runs (golden/service-trace.tsv)" },
        s::FIND_CLOSE => Specified { source: "declared in Muteki include/muteki/fs/path.h; called 36 times in the golden runs (golden/service-trace.tsv)" },
        s::OPEN_FILE => Specified { source: "declared in Muteki include/muteki/loader.h; called 9 times in the golden runs (golden/service-trace.tsv)" },
        s::CLOSE_FILE => Specified { source: "declared in Muteki include/muteki/loader.h; called 613 times in the golden runs (golden/service-trace.tsv)" },
        s::FSEEK_FILE => Specified { source: "declared in Muteki include/muteki/loader.h; called 19893 times in the golden runs (golden/service-trace.tsv)" },
        s::FILE_SIZE => Specified { source: "declared in Muteki include/muteki/loader.h; called 316 times in the golden runs (golden/service-trace.tsv)" },
        s::OPEN_SUB_FILE => Specified { source: "declared in Muteki include/muteki/loader.h; called 623 times in the golden runs (golden/service-trace.tsv)" },
        s::READ_FILE => Specified { source: "declared in Muteki include/muteki/loader.h; called 19929 times in the golden runs (golden/service-trace.tsv)" },
        s::FILESIZE => Specified { source: "called 180 times in the golden runs (golden/service-trace.tsv)" },
        s::CREATE_FILE => Specified { source: "declared in Muteki include/muteki/audio.h, include/muteki/devio.h; called 209 times in the golden runs (golden/service-trace.tsv)" },
        s::DEVICE_IO_CONTROL => Specified { source: "declared in Muteki include/muteki/audio.h, include/muteki/devio.h; called 517 times in the golden runs (golden/service-trace.tsv)" },
        s::CLOSE_HANDLE => Specified { source: "declared in Muteki include/muteki/audio.h, include/muteki/devio.h; called 27 times in the golden runs (golden/service-trace.tsv)" },

        _ => Unimplemented { reason: "no implementation yet" },
    }
}

// ---------------------------------------------------------------------------
// Service names
// ---------------------------------------------------------------------------

use crate::svc_names::NAMES;

#[cfg(test)]
mod short_name_tests {
    use super::{dos_short_name, short_parts};

    fn short(name: &str) -> String {
        dos_short_name(name, &[name.to_string()])
    }

    fn dir(names: &[&str]) -> Vec<String> {
        names.iter().map(|n| n.to_string()).collect()
    }

    #[test]
    fn a_name_that_fits_is_upper_cased_and_has_no_tail() {
        assert_eq!(short("README.TXT"), "README.TXT");
        assert_eq!(short("readme.txt"), "README.TXT");
        assert_eq!(short("SDKLIB.DLL"), "SDKLIB.DLL");
        assert_eq!(short("settings"), "SETTINGS");
        assert_eq!(short("M0.hpmat"), "M0~1.HPM", "an extension of more than 3 characters is cut, so it is lossy");
    }

    #[test]
    fn a_name_of_exactly_eight_and_three_fits() {
        assert_eq!(short("abcdefgh.xyz"), "ABCDEFGH.XYZ");
        assert!(!short_parts("abcdefgh.xyz").lossy);
        assert_eq!(short("a-b_c$d%.e&f"), "A-B_C$D%.E&F");
    }

    #[test]
    fn a_long_name_gets_a_tail_that_fits_in_eight_characters() {
        assert_eq!(short("a very long name.txt"), "AVERYL~1.TXT");
        assert_eq!(short("xabcdefghijklmnopqrst"), "XABCDE~1");
        assert_eq!(short("abcdefghi"), "ABCDEF~1");
    }

    #[test]
    fn dots_and_spaces() {
        assert_eq!(short(".hidden"), "HIDDEN~1", "a leading dot is not an extension separator");
        assert_eq!(short("a.b.c"), "AB~1.C", "the last dot separates the extension");
        assert_eq!(short("a b.txt"), "AB~1.TXT", "spaces are dropped");
        assert_eq!(short("abc."), "ABC~1", "a trailing dot is dropped");
    }

    #[test]
    fn characters_that_are_not_legal_become_underscores() {
        assert_eq!(short("caf\u{e9}.txt"), "CAF_~1.TXT");
        assert_eq!(short("a+b=c.txt"), "A_B_C~1.TXT");
        assert_eq!(short("&Solve.hpappdir"), "&SOLVE~1.HPA");
    }

    #[test]
    fn a_name_with_nothing_legal_left_gets_the_placeholder_base() {
        assert_eq!(short("  . . "), "NONAME~1");
        assert_eq!(short("\u{e9}.txt"), "_~1.TXT");
        assert_eq!(short(" .txt"), "TXT~1", "the leading dot is stripped, so there is no extension");
    }

    #[test]
    fn two_long_names_of_one_directory_get_tails_in_listing_order() {
        let names = dir(&["a very long name.txt", "a very long name2.txt", "a very long other.txt"]);
        let all: Vec<String> = names.iter().map(|n| dos_short_name(n, &names)).collect();
        assert_eq!(all, ["AVERYL~1.TXT", "AVERYL~2.TXT", "AVERYL~3.TXT"]);
    }

    #[test]
    fn the_tail_shrinks_the_base_when_it_grows_a_digit() {
        let names: Vec<String> = (0..11).map(|i| format!("a very long name{i}.txt")).collect();
        let all: Vec<String> = names.iter().map(|n| dos_short_name(n, &names)).collect();
        assert_eq!(all[8], "AVERYL~9.TXT");
        assert_eq!(all[9], "AVERY~10.TXT");
        assert_eq!(all[10], "AVERY~11.TXT");
    }

    #[test]
    fn a_name_that_fits_is_never_moved_by_a_long_one() {
        let names = dir(&["a very long name.txt", "AVERYL~1.TXT"]);
        assert_eq!(dos_short_name(&names[0], &names), "AVERYL~2.TXT");
        assert_eq!(dos_short_name(&names[1], &names), "AVERYL~1.TXT");
    }

    /// Every name of the real workspace: a valid DOS name, unique within its
    /// directory, and the one that already fits is the name itself, which
    /// `Vfs::resolve` finds. (`Vfs` knows no aliases for the others: the
    /// guest gets their long names in the find context.)
    #[test]
    fn every_name_of_the_real_workspace_has_a_valid_unique_short_name() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../workspace");
        let vfs = crate::Vfs::from_dir(&root).expect("workspace");
        let mut dirs = vec!["A:\\".to_string(), "C:\\".to_string()];
        let mut checked = 0;
        while let Some(d) = dirs.pop() {
            let listing = vfs.list_named(&d, "*");
            let names: Vec<String> = listing.iter().map(|(n, _)| n.clone()).collect();
            let mut seen = std::collections::HashSet::new();
            for (long, entry) in &listing {
                let sfn = dos_short_name(long, &names);
                let (base, ext) = sfn.split_once('.').unwrap_or((&sfn, ""));
                assert!((1..=8).contains(&base.len()) && ext.len() <= 3, "{long} -> {sfn}");
                assert!(
                    sfn.chars().all(|c| {
                        c == '.' || c.is_ascii_uppercase() || c.is_ascii_digit() || super::SHORT_PUNCTUATION.contains(c)
                    }),
                    "{long} -> {sfn}"
                );
                assert!(seen.insert(sfn.clone()), "{long} -> {sfn} is not unique in {d}");
                if !short_parts(long).lossy && !entry.is_dir {
                    assert_eq!(
                        vfs.resolve(&format!("{d}{sfn}")),
                        vfs.resolve(&format!("{d}{long}")),
                        "{d}{sfn}"
                    );
                    assert!(vfs.resolve(&format!("{d}{sfn}")).is_some());
                }
                if entry.is_dir {
                    dirs.push(format!("{d}{long}\\"));
                }
                checked += 1;
            }
        }
        assert!(checked > 3, "walked the whole workspace ({checked} names)");
    }
}
