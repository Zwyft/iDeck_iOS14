#!/usr/bin/env python3
"""Lazy WoW64 guest windows (virtual_ios.c); no Wine runs.

Compiles the production guest-window registry and placement code against a fake address map
(stubbed task_info / mach_vm_region / fixed mmap) and checks:
  - a 64-bit-only session reserves nothing at virtual_init: no mmap, no TASK_VM_INFO query,
    not armed, and map_view's top-down bias never consults the candidate slot;
  - a 32-bit main image published by the app arms the session and reserves exactly ONE window
    ahead of time, which the main thread then adopts without another mapping;
  - on a 63 GB map each 32-bit process gets exactly one window, adjacent windows share one
    guard page, at most seven are alive at once, and an eighth is refused cleanly with
    STATUS_NO_MEMORY;
  - an exited process's window is reused by the next 32-bit process without a new mapping;
  - a 40 GB map refuses the first window cleanly;
  - MADEIRA_WOW_PLACEHOLDERS=1 restores ahead-of-time placeholders (bounded on a small map);
  - once armed, the top-down bias keeps furniture below the free candidate slot;
  - a 4 GB guest ceiling translates while >4 GB and host ranges stay unchanged;
  - each window has its own 32-bit LdrSystemDllInitBlock; a child's write does not
    change its parent's block;
  - the extracted 32-bit ntdll loader fills the current window's block and leaves the
    shared native LdrSystemDllInitBlock (read by FEX on other hosts) untouched.
Also checks the call sites: virtual_init only calls ios_wow_session_start, and map_view skips
all window code when the session has no window, no placeholder and is not armed.
"""
from pathlib import Path
import os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/ntdll-unix/virtual_ios.c").read_text()
a = src.index("/* ==== WoW64 guest windows: registry and placement ==== */")
b = src.index("/* ==== end of WoW64 guest windows ==== */")
block = src[a:b]
loader_src = (root / "build/ntdll-unix/loader_ios.c").read_text()
la = loader_src.index("static void load_ntdll_wow64_functions( HMODULE module )")
lb = loader_src.index("\n}\n", la) + 3
loader_fn = loader_src[la:lb]
assert "pLdrSystemDllInitBlock->" not in loader_fn, \
    "the loader must not write the shared native LdrSystemDllInitBlock"
# the 32-bit image-ceiling policy lives in the same block but needs Wine's image types
if " *           ios_laa_forced / ios_wow_ceiling_for_charact" in block:
    la = block.index("/***********************************************************************\n *           ios_laa_forced")
    lb = block.index("/* Clamp [*start, *end) off the reserved slot [wb, we).")
    block = block[:la] + block[lb:]

# ---- call-site invariants
init = src[src.index("void virtual_init(void)\n{"):]
init = init[:init.index("\n}\n")]
assert re.findall(r"ios_wow_\w+\(", init) == ["ios_wow_session_start("], "virtual_init reserves nothing itself"
mv = src[src.index("static NTSTATUS map_view( struct file_view **view_ret, void *base, size_t size,"):]
mv = mv[:mv.index("\ndone:\n")]
assert "if ((ios_wow_window_count || ios_wow_placeholder_count) &&\n            !ios_wow_limits_in_window( limit_low, limit_high ))" in mv
assert "if (top_down && ceiling_relaxable) end = ios_wow_bias_end( start, end );" in mv
assert "ios_wow_candidate_slot(" not in mv, "map_view reaches the candidate slot only through ios_wow_bias_end"
bias = block[block.index("static void *ios_wow_bias_end("):]
bias = bias[:bias.index("\n}\n")]
assert bias.index("if (!ios_wow_session_armed()) return end;") < bias.index("ios_wow_candidate_slot()")
print("PASS: virtual_init and map_view only reach the window code through the lazy gates")

harness = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stddef.h>
#include <errno.h>
#include <pthread.h>
#include <time.h>
#include <sys/mman.h>
typedef uintptr_t ULONG_PTR; typedef unsigned int ULONG; typedef int NTSTATUS; typedef struct { int x; } PEB;
#define STATUS_SUCCESS 0
#define STATUS_NO_MEMORY ((NTSTATUS)0xc0000017)
#define PtrToUlong(p) ((ULONG)(ULONG_PTR)(p))
typedef int kern_return_t; typedef unsigned int mach_msg_type_number_t; typedef int task_t; typedef int *task_info_t;
/* Darwin's pthread headers already declare this port as unsigned int. */
typedef uint64_t mach_vm_address_t, mach_vm_size_t; typedef unsigned int mach_port_t; typedef int *vm_region_info_t;
typedef struct { int protection; } vm_region_basic_info_data_64_t;
#define KERN_SUCCESS 0
#define TASK_VM_INFO 22
#define TASK_VM_INFO_COUNT 1
#define VM_REGION_BASIC_INFO_64 9
#define VM_REGION_BASIC_INFO_COUNT_64 1
#define VM_PROT_NONE 0
#define MACH_PORT_NULL 0
typedef struct { unsigned long long max_address; } task_vm_info_data_t;
#define IOS_WOW_WINDOW_SIZE ((ULONG_PTR)1 << 32)
typedef struct { unsigned int version, unknown1[3]; unsigned long long unknown2,
    pLdrInitializeThunk, pKiUserExceptionDispatcher, pKiUserApcDispatcher,
    pKiUserCallbackDispatcher, pRtlUserThreadStart,
    pRtlpQueryProcessDebugInformationRemote, ntdll_handle,
    pLdrSystemDllInitBlock, pRtlpFreezeTimeBias; } SYSTEM_DLL_INIT_BLOCK;
#define IOS_CAGE_BASE      0x7200000000ULL
#define IOS_CAGE_REAL_SIZE 0x1ffff0000ULL
#define ERR(...) fprintf( stderr, __VA_ARGS__ )
#define dprintf(fd, ...) fprintf( stderr, __VA_ARGS__ )

/* ---- fake address map: sorted, non-overlapping regions */
struct region { ULONG_PTR lo, hi; int prot; };
static struct region map[256]; static int nmap;
static unsigned long long fake_max;
static int mmap_calls, task_info_calls;
static int ios_cage_holdback_live, ios_cage_window_tail_live;
static const ULONG_PTR host_page_size = 0x4000;
static ULONG_PTR ios_usable_va_floor = 0x7038000000ULL, ios_furniture_ceiling = 0x73ffff0000ULL;
static void *user_space_limit = (void *)0x7fffffff0000ULL;
static void add_region( ULONG_PTR lo, ULONG_PTR hi, int prot ) {
    int i = 0, j;
    while (i < nmap && map[i].lo < lo) i++;
    for (j = nmap; j > i; j--) map[j] = map[j - 1];
    map[i].lo = lo; map[i].hi = hi; map[i].prot = prot; nmap++;
}
static int overlaps( ULONG_PTR lo, ULONG_PTR hi ) {
    int i; for (i = 0; i < nmap; i++) if (map[i].lo < hi && lo < map[i].hi) return 1; return 0; }
static task_t mach_task_self( void ) { return 1; }
static kern_return_t task_info( task_t t, int flavor, task_info_t out, mach_msg_type_number_t *cnt ) {
    (void)t; (void)flavor; (void)cnt; task_info_calls++;
    ((task_vm_info_data_t *)out)->max_address = fake_max; return KERN_SUCCESS; }
static kern_return_t mach_vm_region( task_t t, mach_vm_address_t *a, mach_vm_size_t *s, int f, vm_region_info_t info,
                                     mach_msg_type_number_t *c, mach_port_t *o ) {
    int i; (void)t; (void)f; (void)c; (void)o;
    for (i = 0; i < nmap; i++) if (map[i].hi > *a) {
        if (*a < map[i].lo) *a = map[i].lo;
        *s = map[i].hi - *a; ((vm_region_basic_info_data_64_t *)info)->protection = map[i].prot; return KERN_SUCCESS; }
    return 1; }
static void *anon_mmap_tryfixed( void *start, size_t size, int prot, int flags ) {
    ULONG_PTR lo = (ULONG_PTR)start, hi = lo + size; (void)flags;
    if (hi > fake_max || overlaps( lo, hi )) { errno = EEXIST; return MAP_FAILED; }
    mmap_calls++; add_region( lo, hi, prot ); return start; }
static void *anon_mmap_fixed( void *start, size_t size, int prot, int flags ) {
    ULONG_PTR lo = (ULONG_PTR)start; (void)flags; mmap_calls++;
    if (!overlaps( lo, lo + size )) add_region( lo, lo + size, prot );
    return start; }
/* The split guard fallback may acquire and release a temporary page. Model
 * that release instead of calling the real host munmap on a fake address;
 * new_mappings counts reservations left standing after each attempt. */
static int fake_munmap( void *addr, size_t size ) {
    int i;
    for (i = 0; i < nmap; i++)
        if (map[i].lo == (ULONG_PTR)addr && map[i].hi == (ULONG_PTR)addr + size) {
            memmove( &map[i], &map[i + 1], (nmap - i - 1) * sizeof(map[0]) );
            nmap--; mmap_calls--; return 0;
        }
    errno = EINVAL; return -1;
}
#define munmap fake_munmap
static int reserved_areas;
static void mmap_add_reserved_area( void *addr, size_t size ) { (void)addr; (void)size; reserved_areas++; }
static void ios_va_describe_range( void *addr, ULONG_PTR len, char *buf, size_t n ) { (void)addr; (void)len; snprintf( buf, n, "-" ); }
static void *current_teb;
static void *NtCurrentTeb( void ) { return current_teb; }
static void *fake_current_peb;
static void *ios_jit_current_peb( void ) { return fake_current_peb; }
""" + block + r"""
static int teardowns;
static int range_busy;
static int range_end_fails;
static int socket_dead, proc_releases, server_dead_mode, bind_on_release;
static uintptr_t next_teb = 0x1000;
static int reuse_busy;
static ULONG_PTR reuse_first, reuse_second;
static NTSTATUS reuse_status;
static int reuse_new_mappings;
static int dead_owner, dead_owner_runs;
static ULONG_PTR dead_owner_first, dead_owner_after;
static int child_window;
static ULONG_PTR child_parent, child_new;
static NTSTATUS child_status;
static int translate_mode, ldr_init_mode;
static ULONG_PTR failed_owner_base, failed_seen_base, failed_next_base;
static NTSTATUS failed_next_status;
static int failed_next_new;
static ULONG_PTR tr_low, tr_high, tr_big_low, tr_big_high;
static ULONG_PTR tr_zero_low, tr_zero_high, tr_host_low, tr_host_high;
static ULONG_PTR ldr_parent_base, ldr_child_base, ldr_parent_block, ldr_child_block;
static ULONG_PTR ldr_parent_val, ldr_child_val, ldr_parent_lookup, ldr_child_lookup;
static ULONG_PTR ldr_child_start;
static NTSTATUS ldr_child_status;
int ios_thread_registry_range_busy( uintptr_t base, uintptr_t size ) { (void)base; (void)size; return range_busy; }
int ios_thread_registry_end_range( uintptr_t base, uintptr_t size ) {
    (void)base; (void)size;
    if (!range_busy || range_end_fails) return 0;
    range_busy = 0; return 1;
}
int ios_proc_socket_dead( void *peb ) { (void)peb; return socket_dead; }
void ios_proc_socket_release( void *peb ) { if (peb) proc_releases++; }
static int ios_wow_window_teardown( ULONG_PTR base, void *dead_peb, unsigned guard_owned )
{ (void)base; (void)dead_peb; (void)guard_owned; teardowns++; return 1; }

static NTSTATUS last_status; static ULONG_PTR last_base;
static pthread_mutex_t gate = PTHREAD_MUTEX_INITIALIZER; static pthread_cond_t cond = PTHREAD_COND_INITIALIZER;
static int done, quit;
static void *proc( void *arg ) {                /* one 32-bit pseudo-process boot thread */
    int release = arg != NULL; ULONG_PTR b;
    current_teb = (void *)(next_teb += 0x1000);
    last_status = ios_wow_window_reserve();
    b = ios_wow_base();
    if (child_window) {
        ios_wow_window_bind( (void *)0x12345000 );
        fake_current_peb = (void *)0x12345000;
        current_teb = (void *)(b + 0x1000);       /* the parent's live window */
        child_parent = b;
        child_status = ios_wow_window_reserve_child();
        child_new = ios_wow_base();
        last_status = child_status; last_base = child_new;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (translate_mode) {
        ULONG_PTR lo, hi;
        tr_low = 0; tr_high = IOS_WOW_WINDOW_SIZE;
        ios_wow_translate_limits( &tr_low, &tr_high );
        lo = 0; hi = IOS_WOW_WINDOW_SIZE + 1;
        ios_wow_translate_limits( &lo, &hi );
        tr_big_low = lo; tr_big_high = hi;
        lo = 0; hi = 0;
        ios_wow_translate_limits( &lo, &hi );
        tr_zero_low = lo; tr_zero_high = hi;
        lo = IOS_WOW_WINDOW_SIZE; hi = IOS_WOW_WINDOW_SIZE;
        ios_wow_translate_limits( &lo, &hi );
        tr_host_low = lo; tr_host_high = hi;
        last_status = 0; last_base = b;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (ldr_init_mode) {
        SYSTEM_DLL_INIT_BLOCK *pb, *cb, *p2, *c2;
        ldr_parent_base = b;
        ios_wow_window_bind( (void *)0x1111 );
        fake_current_peb = (void *)0x1111;
        pb = ios_wow_ldr_init_block();
        ldr_parent_block = (ULONG_PTR)pb;
        if (pb) pb->pRtlUserThreadStart = 0x11110000ULL;
        current_teb = (void *)(b + 0x1000);
        ldr_child_status = ios_wow_window_reserve_child();
        ldr_child_base = ios_wow_base();
        ios_wow_window_bind( (void *)0x2222 );
        fake_current_peb = (void *)0x2222;
        cb = ios_wow_ldr_init_block();
        ldr_child_block = (ULONG_PTR)cb;
        ldr_child_start = cb ? cb->pRtlUserThreadStart : 1;
        if (cb) cb->pRtlUserThreadStart = 0x22220000ULL;
        p2 = ios_wow_ldr_init_block_for_peb( (void *)0x1111 );
        c2 = ios_wow_ldr_init_block_for_peb( (void *)0x2222 );
        ldr_parent_lookup = (ULONG_PTR)p2;
        ldr_child_lookup = (ULONG_PTR)c2;
        ldr_parent_val = p2 ? p2->pRtlUserThreadStart : 0;
        ldr_child_val = c2 ? c2->pRtlUserThreadStart : 0;
        last_status = ldr_child_status; last_base = ldr_child_base;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (dead_owner && dead_owner_runs++ == 0) {
        ios_wow_window_bind( (void *)0x12345000 );
        fake_current_peb = (void *)0x12345000;
        current_teb = (void *)(b + 0x1000);       /* a TEB inside the window */
        ios_wow_window_release_current();
        dead_owner_first = b;
        dead_owner_after = ios_wow_base();
        last_status = dead_owner_after ? 0 : 1;
        last_base = dead_owner_after;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (reuse_busy) {
        int before = mmap_calls;
        reuse_first = b;
        ios_wow_window_bind( (void *)0x12345000 );
        fake_current_peb = (void *)0x12345000;
        current_teb = (void *)(b + 0x1000);       /* a TEB inside the old window */
        range_busy = 1;
        reuse_status = ios_wow_window_reserve();
        reuse_second = ios_wow_base();
        reuse_new_mappings = mmap_calls - before;
        last_status = reuse_status; last_base = reuse_second;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (server_dead_mode) {
        ios_wow_window_bind( (void *)0x12345000 );
        fake_current_peb = (void *)0x12345000;
        current_teb = (void *)(b + 0x1000);
        last_status = 0; last_base = b;
        pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
        pthread_mutex_unlock( &gate );
        return NULL;
    }
    if (!last_status) {
        int before = mmap_calls;
        if (ios_wow_window_reserve() || ios_wow_base() != b || mmap_calls != before) { puts( "not idempotent" ); exit( 3 ); }
    }
    last_base = b;
    if (release) {
        if (bind_on_release) {
            ios_wow_window_bind( (void *)0x12345000 );
            fake_current_peb = (void *)0x12345000;
            ios_wow_window_release_terminated( (void *)0x12345000 );
            range_busy = 1;                         /* the next dead window has parked workers */
        } else ios_wow_window_release_current();
    }
    pthread_mutex_lock( &gate ); done = 1; pthread_cond_broadcast( &cond );
    while (!quit) pthread_cond_wait( &cond, &gate );          /* the process lives on: its */
    pthread_mutex_unlock( &gate );                            /* pthread_t is never reused */
    return NULL; }
static void run_proc( int release ) {
    pthread_t t;
    done = 0;
    pthread_create( &t, NULL, proc, release ? (void *)1 : NULL );
    pthread_mutex_lock( &gate ); while (!done) pthread_cond_wait( &cond, &gate ); pthread_mutex_unlock( &gate ); }
static void *failed_owner_proc( void *arg ) {
    (void)arg;
    current_teb = NULL;                       /* boot gap: no TEB yet */
    last_status = ios_wow_window_reserve();
    failed_owner_base = ios_wow_base();
    ios_wow_window_bind( (void *)0x55aa0000 );
    fake_current_peb = (void *)0x55aa0000;
    return NULL;
}
static void *failed_boot_proc( void *arg ) {
    (void)arg;
    current_teb = NULL;                       /* child TEB never published */
    fake_current_peb = (void *)0x55aa0000;    /* stale parent PEB */
    ios_wow_window_release_current();
    failed_seen_base = ios_wow_base();
    return NULL;
}

int main( int argc, char **argv ) {
    const char *mode = argv[1];
    fake_max = strtoull( argv[2], NULL, 0 );
    add_region( 0x100000000ULL, 0x300000000ULL, 1 );          /* image, malloc zones, shared cache */
    add_region( 0x7000000000ULL, 0x7038000000ULL, 1 );        /* JIT pool RW alias */
    if (!strcmp( mode, "tablet-occ" )) add_region( 0x400000000ULL, 0x480000000ULL, 0 );  /* the iPad's 128 MB region */
    if (fake_max > IOS_CAGE_BASE + IOS_CAGE_REAL_SIZE && strcmp( mode, "bias" )) { add_region( IOS_CAGE_BASE, IOS_CAGE_BASE + IOS_CAGE_REAL_SIZE, 0 ); ios_cage_holdback_live = 1; }
    if (!strcmp( mode, "main-i386" )) ios_main_image_i386 = 1;
    ios_wow_session_start();                                   /* the virtual_init hook */
    printf( "start armed=%d mmap=%d taskinfo=%d windows=%u placeholders=%u\n", ios_wow_session_armed(),
            mmap_calls, task_info_calls, ios_wow_window_count, ios_wow_placeholder_count );
    if (!strcmp( mode, "64bit" )) {
        void *end = ios_wow_bias_end( (void *)0x7038000000ULL, (void *)0x73ffff0000ULL );
        printf( "bias end=%llx taskinfo=%d base=%llx\n", (unsigned long long)(ULONG_PTR)end, task_info_calls,
                (unsigned long long)ios_wow_base() );
        return 0;
    }
    if (!strcmp( mode, "dead-busy" )) {
        ULONG_PTR first;
        int before;
        range_busy = 1;
        range_end_fails = 1;                            /* the worker cannot be ended */
        run_proc( 1 );                                  /* reserve, then release: dead but busy */
        first = last_base;
        before = mmap_calls;
        run_proc( 0 );                                  /* the dead slot must not use the live cap */
        printf( "dead-busy first=%llx second_status=%x second=%llx new_mappings=%d teardowns=%d\n",
                (unsigned long long)first, (unsigned)last_status, (unsigned long long)last_base,
                mmap_calls - before, teardowns );
        return 0;
    }
    if (!strcmp( mode, "server-dead" )) {
        int r1, p1, t1, r2, p2, t2;
        ULONG_PTR base;
        server_dead_mode = 1;
        run_proc( 0 );
        base = last_base;
        socket_dead = 1;
        range_busy = 1;
        range_end_fails = 1;   /* first try cannot end the worker: slot is kept */
        r1 = ios_wow_reclaim_dead_windows();
        p1 = proc_releases; t1 = teardowns;
        range_end_fails = 0;   /* second try ends the worker before teardown */
        r2 = ios_wow_reclaim_dead_windows();
        p2 = proc_releases; t2 = teardowns;
        run_proc( 0 );
        printf( "server-dead base=%llx r1=%d p1=%d t1=%d r2=%d p2=%d t2=%d reused=%llx\n",
                (unsigned long long)base, r1, p1, t1, r2, p2, t2,
                (unsigned long long)last_base );
        return 0;
    }
    if (!strcmp( mode, "parked-registry" )) {
        int i, diff = 0, last_reclaimed;
        ULONG_PTR first = 0;
        range_busy = 1;
        bind_on_release = 1;
        for (i = 0; i < 9; i++) {
            run_proc( 1 );
            if (!first) first = last_base;
            else if (last_base != first) diff++;
        }
        last_reclaimed = ios_wow_reclaim_dead_windows();
        printf( "parked-registry base=%llx diff=%d teardowns=%d proc_releases=%d reclaimed=%d status=%x\n",
                (unsigned long long)first, diff, teardowns, proc_releases, last_reclaimed,
                (unsigned)last_status );
        return 0;
    }
    if (!strcmp( mode, "reuse-busy" )) {
        reuse_busy = 1;
        run_proc( 0 );
        printf( "reuse-busy first=%llx second_status=%x second=%llx new_mappings=%d\n",
                (unsigned long long)reuse_first, (unsigned)reuse_status,
                (unsigned long long)reuse_second, reuse_new_mappings );
        return 0;
    }
    if (!strcmp( mode, "dead-owner" )) {
        dead_owner = 1;
        range_busy = 1;
        range_end_fails = 1;
        run_proc( 0 );
        run_proc( 0 );
        printf( "dead-owner first=%llx after_release=%llx second=%llx\n",
                (unsigned long long)dead_owner_first, (unsigned long long)dead_owner_after,
                (unsigned long long)last_base );
        return 0;
    }
    if (!strcmp( mode, "child-window" )) {
        child_window = 1;
        run_proc( 0 );
        printf( "child-window parent=%llx status=%x child=%llx\n",
                (unsigned long long)child_parent, (unsigned)child_status,
                (unsigned long long)child_new );
        return 0;
    }
    if (!strcmp( mode, "failed-release" )) {
        pthread_t t;
        int before;
        pthread_create( &t, NULL, failed_owner_proc, NULL );
        pthread_join( t, NULL );
        pthread_create( &t, NULL, failed_boot_proc, NULL );
        pthread_join( t, NULL );
        before = mmap_calls;
        run_proc( 0 );
        failed_next_base = last_base;
        failed_next_status = last_status;
        failed_next_new = mmap_calls - before;
        printf( "failed-release owner=%llx seen=%llx next_status=%x next=%llx new_mappings=%d\n",
                (unsigned long long)failed_owner_base, (unsigned long long)failed_seen_base,
                (unsigned)failed_next_status, (unsigned long long)failed_next_base,
                failed_next_new );
        return 0;
    }
    if (!strcmp( mode, "translate" )) {
        translate_mode = 1;
        run_proc( 0 );
        printf( "translate base=%llx low=%llx high=%llx big_low=%llx big_high=%llx "
                "zero_low=%llx zero_high=%llx host_low=%llx host_high=%llx\n",
                (unsigned long long)last_base, (unsigned long long)tr_low,
                (unsigned long long)tr_high, (unsigned long long)tr_big_low,
                (unsigned long long)tr_big_high, (unsigned long long)tr_zero_low,
                (unsigned long long)tr_zero_high, (unsigned long long)tr_host_low,
                (unsigned long long)tr_host_high );
        return 0;
    }
    if (!strcmp( mode, "ldr-init" )) {
        ldr_init_mode = 1;
        run_proc( 0 );
        printf( "ldr-init parent_base=%llx child_base=%llx status=%x pblock=%llx "
                "cblock=%llx pval=%llx cval=%llx p2=%llx c2=%llx cstart=%llx\n",
                (unsigned long long)ldr_parent_base, (unsigned long long)ldr_child_base,
                (unsigned)ldr_child_status, (unsigned long long)ldr_parent_block,
                (unsigned long long)ldr_child_block, (unsigned long long)ldr_parent_val,
                (unsigned long long)ldr_child_val, (unsigned long long)ldr_parent_lookup,
                (unsigned long long)ldr_child_lookup, (unsigned long long)ldr_child_start );
        return 0;
    }
    if (!strcmp( mode, "procs" ) || !strcmp( mode, "tablet-occ" )) {
        int i, n = atoi( argv[3] );
        for (i = 0; i < n; i++) {
            int before = mmap_calls;
            run_proc( argc > 4 && atoi( argv[4] ) == i );
            printf( "proc%d status=%x base=%llx new_mappings=%d\n", i, (unsigned)last_status,
                    (unsigned long long)last_base, mmap_calls - before );
        }
        printf( "teardowns=%d\n", teardowns );
        return 0;
    }
    if (!strcmp( mode, "main-i386" )) {
        int before = mmap_calls;
        run_proc( 0 );
        printf( "main status=%x base=%llx new_mappings=%d\n", (unsigned)last_status, (unsigned long long)last_base,
                mmap_calls - before );
        return 0;
    }
    if (!strcmp( mode, "bias" )) {
        void *end;
        run_proc( 0 );                                          /* arms, takes the lowest slot */
        end = ios_wow_bias_end( (void *)0x7038000000ULL, (void *)0x73ffff0000ULL );
        printf( "bias end=%llx\n", (unsigned long long)(ULONG_PTR)end );
        return 0;
    }
    return 2;
}
"""

loader_harness = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uintptr_t ULONG_PTR; typedef unsigned int ULONG; typedef int BOOL;
typedef void *HMODULE; typedef void *HANDLE; typedef uint64_t UINT_PTR;
typedef struct { unsigned int version, unknown1[3]; unsigned long long unknown2,
  pLdrInitializeThunk, pKiUserExceptionDispatcher, pKiUserApcDispatcher,
  pKiUserCallbackDispatcher, pRtlUserThreadStart,
  pRtlpQueryProcessDebugInformationRemote, ntdll_handle,
  pLdrSystemDllInitBlock, pRtlpFreezeTimeBias; } SYSTEM_DLL_INIT_BLOCK;
typedef struct { int dummy; } IMAGE_EXPORT_DIRECTORY;
typedef uint64_t unixlib_handle_t;
#define IMAGE_FILE_EXPORT_DIRECTORY 0
#define IMAGE_DIRECTORY_ENTRY_EXPORT 0
#define ERR(...) do { } while (0)
static void unix_call_wow64_funcs(void) { }
static void *p__wine_ctrl_routine;
static SYSTEM_DLL_INIT_BLOCK *pLdrSystemDllInitBlock;
static SYSTEM_DLL_INIT_BLOCK *wow_block;
static ULONG_PTR wow_base;
static SYSTEM_DLL_INIT_BLOCK *wow_guest_copy;
static unixlib_handle_t fake_unixlib_handle;
static const IMAGE_EXPORT_DIRECTORY fake_exports;

void *ios_wow_ldr_init_block(void) { return wow_block; }
ULONG_PTR ios_wow_base(void) { return wow_base; }

static const IMAGE_EXPORT_DIRECTORY *get_module_data_dir(HMODULE module, ULONG dir, ULONG *size)
{
    (void)module; (void)dir;
    if (size) *size = 0;
    return &fake_exports;
}
static void *find_named_export(HMODULE module, const IMAGE_EXPORT_DIRECTORY *exports, const char *name)
{
    (void)module; (void)exports;
    if (!strcmp(name, "__wine_ctrl_routine")) return &p__wine_ctrl_routine;
    if (!strcmp(name, "__wine_unixlib_handle")) return &fake_unixlib_handle;
    if (!strcmp(name, "LdrSystemDllInitBlock")) return wow_guest_copy;
    if (!strcmp(name, "KiUserApcDispatcher")) return (void *)(wow_base + 0x1010);
    if (!strcmp(name, "KiUserCallbackDispatcher")) return (void *)(wow_base + 0x1020);
    if (!strcmp(name, "KiUserExceptionDispatcher")) return (void *)(wow_base + 0x1030);
    if (!strcmp(name, "LdrInitializeThunk")) return (void *)(wow_base + 0x1111);
    if (!strcmp(name, "RtlUserThreadStart")) return (void *)(wow_base + 0x11110000);
    return 0;   /* RtlpFreezeTimeBias and RtlpQueryProcessDebugInformationRemote */
}
""" + loader_fn + r"""
static void check_shared_untouched(const SYSTEM_DLL_INIT_BLOCK *shared, const SYSTEM_DLL_INIT_BLOCK *snapshot)
{
    assert(!memcmp(shared, snapshot, sizeof(*shared)));
}
int main(void)
{
    SYSTEM_DLL_INIT_BLOCK shared, snapshot;
    SYSTEM_DLL_INIT_BLOCK parent_block, parent_copy, child_block, child_copy;
    HMODULE parent_module, child_module;

    memset(&shared, 0xa5, sizeof(shared));
    shared.ntdll_handle = 0xdeadbeefULL;
    shared.pRtlUserThreadStart = 0xfeedfaceULL;
    snapshot = shared;
    pLdrSystemDllInitBlock = &shared;

    memset(&parent_block, 0, sizeof(parent_block));
    memset(&parent_copy, 0, sizeof(parent_copy));
    wow_base = 0x400000000ULL;
    wow_block = &parent_block;
    wow_guest_copy = &parent_copy;
    parent_module = (HMODULE)(wow_base + 0x33330000ULL);
    load_ntdll_wow64_functions(parent_module);
    assert(parent_block.ntdll_handle == 0x33330000ULL);
    assert(parent_block.pLdrInitializeThunk == 0x1111ULL);
    assert(parent_block.pRtlUserThreadStart == 0x11110000ULL);
    assert(parent_block.pKiUserExceptionDispatcher == 0x1030ULL);
    assert(parent_block.pRtlpFreezeTimeBias == 0);
    assert(parent_block.pRtlpQueryProcessDebugInformationRemote == 0);
    assert(!memcmp(&parent_copy, &parent_block, sizeof(parent_block)));
    check_shared_untouched(&shared, &snapshot);

    memset(&child_block, 0, sizeof(child_block));
    memset(&child_copy, 0, sizeof(child_copy));
    wow_base = 0x500000000ULL;
    wow_block = &child_block;
    wow_guest_copy = &child_copy;
    child_module = (HMODULE)(wow_base + 0xfff40000ULL);
    load_ntdll_wow64_functions(child_module);
    assert(child_block.ntdll_handle == 0xfff40000ULL);
    assert(child_block.pLdrInitializeThunk == 0x1111ULL);
    assert(!memcmp(&child_copy, &child_block, sizeof(child_block)));
    assert(parent_block.ntdll_handle == 0x33330000ULL);
    assert(!memcmp(&parent_copy, &parent_block, sizeof(parent_block)));
    check_shared_untouched(&shared, &snapshot);

    printf("loader-publish parent=%llx child=%llx shared=%llx\n",
           (unsigned long long)parent_block.ntdll_handle,
           (unsigned long long)child_block.ntdll_handle,
           (unsigned long long)shared.ntdll_handle);
    return 0;
}
"""

def run(exe, *args, env=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_")}
    e.update(env or {})
    out = subprocess.run([str(exe), *args], env=e, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout, out.stderr

BIG, TABLET, SMALL = "0x8000000000", "0xfc0000000", "0xa00000000"
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "lazy.c"; c.write_text(harness)
    exe = Path(t) / "lazy"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-Wno-unused-variable",
                    "-Wno-unused-but-set-variable", "-pthread", "-fsanitize=address,undefined",
                    str(c), "-o", str(exe)], check=True)
    lc = Path(t) / "loader.c"; lc.write_text(loader_harness)
    lexe = Path(t) / "loader"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-Wno-unused-variable",
                    "-Wno-unused-but-set-variable", str(lc), "-o", str(lexe)], check=True)

    for m in (BIG, TABLET):
        out, err = run(exe, "64bit", m)
        assert "start armed=0 mmap=0 taskinfo=0 windows=0 placeholders=0" in out, out + err
        assert "bias end=73ffff0000 taskinfo=0 base=0" in out, out
        assert "[wow-window]" not in err, err
    print("PASS: a 64-bit-only session reserves nothing, asks nothing and biases nothing (512 GB and 63 GB maps)")

    out, err = run(exe, "main-i386", BIG)
    assert "start armed=1 mmap=1 taskinfo=1 windows=0 placeholders=1" in out, out + err
    assert re.search(r"main status=0 base=7100000000 new_mappings=0", out), out + err
    print("PASS: a published 32-bit main image reserves exactly one window at virtual_init, then adopts it")

    out, err = run(exe, "tablet-occ", TABLET, "8")
    for i in range(7):
        base = 0x500000000 + i * 0x100000000
        assert re.search(r"proc%d status=0 base=%x new_mappings=1\n" % (i, base), out), out + err
    assert "proc7 status=c0000017 base=0 new_mappings=0" in out, out + err
    assert "refused: map too small" in err and "7 of at most 7 live" in err, err
    assert "600000000: reserved 4GB sharing" in err, err
    print("PASS: iPad 63 GB map (0x400000000 occupied): seven adjacent guard-shared windows 0x500000000..0xb00000000, the eighth refused cleanly")

    out, err = run(exe, "dead-busy", TABLET)
    m = re.search(r"dead-busy first=(\w+) second_status=0 second=(\w+) new_mappings=1 teardowns=0\n", out)
    assert m and m.group(1) != m.group(2), out + err
    assert "kept dead slot" in err, err
    print("PASS: a dead slot with a live worker thread is logged, kept, and does not use the live cap")

    out, err = run(exe, "server-dead", TABLET)
    m = re.search(r"server-dead base=(\w+) r1=(\d+) p1=(\d+) t1=(\d+) r2=(\d+) p2=(\d+) t2=(\d+) reused=(\w+)\n", out)
    assert m and m.group(2) == "0" and m.group(3) == "0" and m.group(4) == "0", out + err
    assert m.group(5) == "1" and m.group(6) == "1" and m.group(7) == "1", out + err
    assert m.group(8) == m.group(1), out + err
    assert "server closed its master socket" in err and "kept dead slot" in err, err
    assert "ended 1 parked worker thread(s)" in err, err
    print("PASS: a server-terminated live window is released; its parked workers are ended before teardown, releases its proc socket and window slot, and the slot is reused")

    out, err = run(exe, "parked-registry", TABLET)
    m = re.search(r"parked-registry base=(\w+) diff=(\d+) teardowns=(\d+) proc_releases=(\d+) reclaimed=(\d+) status=(\w+)\n", out)
    assert m and m.group(2) == "0" and m.group(3) == "9" and m.group(4) == "9" and m.group(5) == "1" and m.group(6) == "0", out + err
    assert "registry full" not in err, err
    assert err.count("ended 1 parked worker thread(s)") == 9, err
    print("PASS: nine parked dead windows with parked workers each end their workers and release their slot instead of exhausting the registry")

    out, err = run(exe, "reuse-busy", TABLET)
    m = re.search(r"reuse-busy first=(\w+) second_status=0 second=(\w+) new_mappings=1\n", out)
    assert m and m.group(1) != m.group(2), out + err
    assert "REFUSING reuse" in err, err
    print("PASS: a live window with a worker thread is refused and the new process takes a different slot")

    out, err = run(exe, "dead-owner", TABLET)
    m = re.search(r"dead-owner first=(\w+) after_release=(\w+) second=(\w+)\n", out)
    assert m and m.group(1) == m.group(2) and m.group(1) != m.group(3), out + err
    assert "dead slot" in err and "still serves TEB" in err, err
    print("PASS: a released window still serves its own worker thread, and the next process takes another slot")

    out, err = run(exe, "child-window", TABLET)
    m = re.search(r"child-window parent=(\w+) status=0 child=(\w+)\n", out)
    assert m and m.group(1) != m.group(2), out + err
    assert "(child)" in err, err
    print("PASS: a 32-bit child boot with the parent's live TEB/PEB gets its own window")

    out, err = run(exe, "failed-release", TABLET)
    m = re.search(r"failed-release owner=(\w+) seen=(\w+) next_status=(\w+) next=(\w+) new_mappings=(\d+)\n", out)
    assert m, out + err
    assert int(m.group(2), 16) == 0, out + err
    assert m.group(3) == "0", out + err
    assert m.group(1) != m.group(4), out + err
    assert m.group(5) == "1", out + err
    assert "released (owner" not in err, err
    print("PASS: a failed child boot cannot release another live window's slot")

    out, err = run(exe, "translate", TABLET)
    m = re.search(r"translate base=(\w+) low=(\w+) high=(\w+) big_low=(\w+) big_high=(\w+) "
                  r"zero_low=(\w+) zero_high=(\w+) host_low=(\w+) host_high=(\w+)\n", out)
    assert m, out + err
    base = int(m.group(1), 16)
    assert int(m.group(2), 16) == base + 0x110000, out
    assert int(m.group(3), 16) == base + 0x100000000, out
    assert int(m.group(4), 16) == 0 and int(m.group(5), 16) == 0x100000001, out
    assert int(m.group(6), 16) == 0 and int(m.group(7), 16) == 0, out
    assert int(m.group(8), 16) == 0x100000000 and int(m.group(9), 16) == 0x100000000, out
    print("PASS: a 4 GB guest limit is translated; >4 GB, unconstrained and host ranges stay unchanged")

    out, err = run(exe, "ldr-init", TABLET)
    m = re.search(r"ldr-init parent_base=(\w+) child_base=(\w+) status=(\w+) pblock=(\w+) "
                  r"cblock=(\w+) pval=(\w+) cval=(\w+) p2=(\w+) c2=(\w+) cstart=(\w+)\n", out)
    assert m, out + err
    assert m.group(1) != m.group(2), out
    assert m.group(3) == "0", out
    pblock, cblock = int(m.group(4), 16), int(m.group(5), 16)
    assert pblock and cblock and pblock != cblock, out
    assert int(m.group(6), 16) == 0x11110000, out
    assert int(m.group(7), 16) == 0x22220000, out
    assert int(m.group(8), 16) == pblock and int(m.group(9), 16) == cblock, out
    assert int(m.group(10), 16) == 0, out
    print("PASS: per-window LdrSystemDllInitBlock: a child's ntdll load does not change the parent's block")

    out, err = run(lexe)
    m = re.search(r"loader-publish parent=(\w+) child=(\w+) shared=(\w+)\n", out)
    assert m, out + err
    assert int(m.group(1), 16) == 0x33330000, out
    assert int(m.group(2), 16) == 0xfff40000, out
    assert int(m.group(3), 16) == 0xdeadbeef, out
    print("PASS: the 32-bit ntdll loader fills only the current window's block and leaves the shared native block unchanged")

    out, err = run(exe, "procs", TABLET, "3", "0")
    b0 = re.search(r"proc0 status=0 base=(\w+) new_mappings=1\n", out)
    b1 = re.search(r"proc1 status=0 base=(\w+) new_mappings=0\n", out)
    assert b0 and b1 and b0.group(1) == b1.group(1), out + err
    assert re.search(r"proc2 status=0 base=[4-9a]00000000 new_mappings=1\n", out), out + err
    assert "teardowns=1" in out, out
    print("PASS: an exited process's window is torn down and reused by the next one without a new mapping")

    out, err = run(exe, "procs", SMALL, "1")
    assert "proc0 status=c0000017 base=0 new_mappings=0" in out and "refused: map too small" in err, out + err
    print("PASS: 40 GB map: the first window is refused cleanly")

    out, err = run(exe, "64bit", TABLET, env={"MADEIRA_WOW_PLACEHOLDERS": "1"})
    assert "start armed=1 mmap=7 taskinfo=1 windows=0 placeholders=7" in out, out + err
    out, err = run(exe, "64bit", BIG, env={"MADEIRA_WOW_PLACEHOLDERS": "1"})
    assert "start armed=1" in out and "placeholders=1" in out, out + err   # 0x72 is the holdback
    print("PASS: MADEIRA_WOW_PLACEHOLDERS=1 restores ahead-of-time placeholders, bounded on a small map")

    out, err = run(exe, "bias", BIG)      # no holdback: 0x71 is taken by the first process, 0x72 is the candidate
    assert "bias end=7200000000" in out, out + err
    print("PASS: once armed, top-down furniture is kept below the free candidate slot")
