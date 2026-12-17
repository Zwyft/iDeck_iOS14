#!/usr/bin/env python3
"""Compile the actual failure census; verify clipping, protection accounting,
alignment, bounded output and its failure-only integration."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'build/ntdll-unix/virtual_ios.c').read_text()
signature = 'static void ios_fex_arena_census( void *start, void *end, size_t request, size_t align_mask )'
start = source.index(signature)
body = source[start:source.index('\n}', start) + 2]
call = 'if (!ptr) ios_fex_arena_census( start, end, size, align_mask );'
assert source.count(call) == 1
assert source.index('static BYTE get_page_vprot(') < start < source.index(call)
site = source[source.index(call) - 120:source.index(call) + 230]
assert '#ifdef WINE_IOS' in site and 'got mem with map_free_area' in site
assert 'get_page_vprot( (void *)p )' in body
assert 'ios_fex_host_request( req_lo, req_hi )' in body
assert 'published_arena=%p..%p' in body
for mutation in ('mprotect(', 'munmap(', 'VirtualFree(', 'malloc(', 'calloc(', 'mach_vm_read', '->base['):
    assert mutation not in body

# FEX host views in the arena/band are owned by the pseudo-process that asked
# for them and freed when its dead window is torn down.
view_def = source[source.index('struct file_view\n{'):]
view_def = view_def[:view_def.index('\n};')]
assert 'void         *ios_owner;' in view_def
create = source[source.index('static NTSTATUS create_view('):]
create = create[:create.index('\n}\n')]
assert 'view->ios_owner = NULL;' in create
split = source[source.index('static NTSTATUS remove_pages_from_view('):]
split = split[:split.index('\n}\n')]
assert 'new_view->ios_owner = view->ios_owner;' in split
mv = source[source.index('static NTSTATUS map_view('):]
mv = mv[:mv.index('\n}\n')]
assert 'ios_fex_host_request( limit_low, limit_high )' in mv
assert 'fex_arena_covers( (void *)limit_low, (void *)limit_high )' not in mv
assert '(*view_ret)->ios_owner = owner;' in mv
teardown = source[source.index('static int ios_wow_window_teardown( ULONG_PTR base, void *dead_peb, unsigned guard_owned )\n{'):]
teardown = teardown[:teardown.index('\n}\n')]
assert 'ios_fex_reclaim_dead_views( dead_peb, &fex_bytes )' in teardown
assert 'freed %u FEX host view(s)' in teardown
fex_views = source[source.index('static unsigned ios_fex_reclaim_dead_views( void *dead_peb, size_t *bytes_out )\n{'):]
fex_views = fex_views[:fex_views.index('\n}\n') + 2]
assert 'view->ios_owner != dead_peb' in fex_views and 'delete_view( batch[i] );' in fex_views
host_fn = source[source.index('static int ios_fex_host_request('):]
host_fn = host_fn[:host_fn.index('\n}\n') + 2]
assert 'return fex_deleted;' in fex_views
reclaim = source[source.index('static int ios_wow_reclaim_dead_windows('):]
reclaim = reclaim[:reclaim.index('\n}\n')]
assert 'ios_proc_socket_release( dead_peb )' in reclaim
assert 'return reclaimed;' in reclaim
assert 'ios_proc_socket_dead( candidate_peb )' in reclaim
assert 'ios_thread_registry_end_range( base, IOS_WOW_WINDOW_SIZE )' in reclaim
assert 'ended %d parked worker thread(s)' in reclaim
signal_source = (root / 'build/ntdll-unix/signal_arm64_ios.c').read_text()
assert 'int ios_thread_registry_end_range( uintptr_t base, uintptr_t size )' in signal_source
assert 'thread_terminate( port )' in signal_source
assert 'ios_teb_lock_free( refs[i].teb )' in signal_source
assert 'thread_resume( port )' in signal_source
assert 'TH_STATE_STOPPED' in signal_source
server_source = (root / 'build/ntdll-unix/server_ios.c').read_text()
assert 'ios_master_fd_closed( int fd )' in server_source
assert 'POLLHUP | POLLERR | POLLNVAL' in server_source
assert 'ios_section_stamp_teb' in server_source
assert source.count('mutex_lock( &virtual_mutex )') == 5 == source.count('ios_lock_stamp_enter()') == source.count('ios_lock_stamp_leave( lock_stamp )')
assert 'uintptr_t ios_lock_stamp_enter( void )' in server_source
assert 'void ios_lock_stamp_leave( uintptr_t previous )' in server_source
assert 'int ios_proc_socket_dead( void *peb )' in server_source
assert 'void ios_proc_socket_release( void *peb )' in server_source
assert 'ios_cleanup_terminated_process( peb, fd, child_slot )' in server_source
assert 'ios_master_fd_closed( fd )' in server_source
build_source = (root / 'build/wineserver/build.sh').read_text()
assert 'process-terminate-ios.patch' in build_source
assert '"process_ios:$PROCESS_SRC:process.o"' in build_source
patch_source = (root / 'build/wineserver/process-terminate-ios.patch').read_text()
assert 'terminate_process(' in patch_source and 'process->msg_fd' in patch_source
assert 'release_object( process->msg_fd )' in patch_source
assert 'current->process == process' in patch_source
alloc = source[source.index('static NTSTATUS allocate_virtual_memory('):]
alloc = alloc[:alloc.index('\n}\n')]
assert 'ios_wow_reclaim_dead_windows() > 0' in alloc and 'return allocate_virtual_memory(' in alloc

owner = source[source.index('static int ios_fex_host_request('):]
owner = owner[:owner.index('\n}\n') + 2]
owner_harness = r'''
#include <stdint.h>
#include <stdio.h>
typedef uintptr_t ULONG_PTR;
static ULONG_PTR ios_fex_arena_base_unix, ios_fex_arena_end_unix;
''' + owner + r'''
int main(void)
{
    ios_fex_arena_base_unix = 0xc59000000ULL;
    ios_fex_arena_end_unix  = 0xe59000000ULL;
    if (!ios_fex_host_request(0xc00000000ULL, 0xeffffffffULL)) return 1;
    if (!ios_fex_host_request(0xc00000000ULL, 0xf00000000ULL)) return 2;
    if (!ios_fex_host_request(0xc59000000ULL, 0xe58ffffffULL)) return 3;
    if (!ios_fex_host_request(0xc59000000ULL, 0xe59000000ULL)) return 4;
    if (ios_fex_host_request(0x500000000ULL, 0x5ffffffffULL)) return 5;
    if (ios_fex_host_request(0, 0xeffffffffULL)) return 6;
    if (ios_fex_host_request(0x100000000ULL, 0xfffffffffULL)) return 7;
    ios_fex_arena_base_unix = 0x7d00000000ULL;
    ios_fex_arena_end_unix  = 0x7e00000000ULL;
    if (!ios_fex_host_request(0x7c00000000ULL, 0x7fffffffffULL)) return 8;
    if (ios_fex_host_request(0x7c00000000ULL, 0x7c00000000ULL)) return 9;
    puts("PASS: FEX host request classification");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='fex-host-owner-') as temp:
    temp = Path(temp)
    path = temp / 'owner.c'
    path.write_text(owner_harness)
    exe = temp / 'owner'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                    str(path), '-o', str(exe)], check=True)
    result = subprocess.check_output([str(exe)], text=True)
    assert 'PASS: FEX host request classification' in result

views_harness = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct rb_entry { int unused; };
struct file_view { struct rb_entry entry; void *base; size_t size; void *ios_owner; int deleted; };
#define VIEWS_MAX 400
static struct { struct file_view *entries[VIEWS_MAX]; unsigned count; } views_tree;
#define WINE_RB_FOR_EACH_ENTRY(v,t,type,field) \
 for (unsigned iter = 0; iter < (t)->count && ((v) = (t)->entries[iter], 1); ++iter)
static struct file_view view_pool[VIEWS_MAX];
static unsigned delete_calls;
static void delete_view(struct file_view *v)
{
    assert(!v->deleted);
    v->deleted = 1;
    delete_calls++;
    unsigned idx = 0;
    while (idx < views_tree.count && views_tree.entries[idx] != v) idx++;
    assert(idx < views_tree.count);
    for (; idx + 1 < views_tree.count; idx++) views_tree.entries[idx] = views_tree.entries[idx + 1];
    views_tree.count--;
}
''' + fex_views + r'''
static void add_view(unsigned idx, void *owner, size_t size)
{
    struct file_view *v = &view_pool[idx];
    *v = (struct file_view){ .size = size, .ios_owner = owner };
    views_tree.entries[views_tree.count++] = v;
}
int main(void)
{
    void *dead = (void *)0x900310000ULL;
    void *live = (void *)0xa00310000ULL;
    for (unsigned i = 0; i < 300; i++) add_view(i, dead, 0x100000 + (size_t)i * 4096);
    for (unsigned i = 300; i < 310; i++) add_view(i, (i % 2) ? live : NULL, 0x800000 + i);
    size_t bytes = 123;
    unsigned n = ios_fex_reclaim_dead_views(dead, &bytes);
    if (n != 300) return 1;
    size_t want = 0;
    for (unsigned i = 0; i < 300; i++) want += 0x100000 + (size_t)i * 4096;
    if (bytes != want) return 2;
    if (delete_calls != 300) return 3;
    if (views_tree.count != 10) return 4;
    for (unsigned i = 0; i < views_tree.count; i++)
    {
        if (views_tree.entries[i]->ios_owner == dead) return 5;
        if (views_tree.entries[i]->deleted) return 6;
    }
    if (ios_fex_reclaim_dead_views(NULL, NULL) != 0) return 7;
    if (delete_calls != 300 || views_tree.count != 10) return 8;
    bytes = 123;
    if (ios_fex_reclaim_dead_views(dead, &bytes) != 0 || bytes != 0) return 9;
    puts("PASS: dead-PEB FEX view reclaim");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='fex-view-reclaim-') as temp:
    temp = Path(temp)
    path = temp / 'views.c'
    path.write_text(views_harness)
    exe = temp / 'views'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                    str(path), '-o', str(exe)], check=True)
    result = subprocess.check_output([str(exe)], text=True)
    assert 'PASS: dead-PEB FEX view reclaim' in result

harness = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uintptr_t ULONG_PTR;
typedef unsigned char BYTE;
#define VPROT_COMMITTED 0x20
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
struct file_view { void *base; size_t size; unsigned protect; };
static struct { struct file_view entries[48]; unsigned count; } views_tree;
#define WINE_RB_FOR_EACH_ENTRY(v,t,type,field) \
 for (unsigned iter = 0; iter < (t)->count && ((v) = &(t)->entries[iter], 1); ++iter)
static ULONG_PTR ios_fex_arena_base_unix, ios_fex_arena_end_unix;
static size_t page_size = 4096;
static struct { uintptr_t lo, hi; } committed_ranges[4];
static unsigned nranges, reads;
static uintptr_t prot_lo, prot_hi;
static char output[32768];
static size_t length;
static BYTE get_page_vprot(const void *p)
{
    uintptr_t a = (uintptr_t)p;
    assert(a >= prot_lo && a < prot_hi);
    reads++;
    for (unsigned i = 0; i < nranges; ++i)
        if (a >= committed_ranges[i].lo && a < committed_ranges[i].hi) return VPROT_COMMITTED;
    return 0;
}
static int capture(int fd, const char *format, ...)
{
    assert(fd == 2);
    va_list args;
    va_start(args, format);
    int n = vsnprintf(output + length, sizeof(output) - length, format, args);
    va_end(args);
    assert(n > 0 && length + (size_t)n < sizeof(output));
    length += (size_t)n;
    return n;
}
#define dprintf(...) 0
''' + host_fn + r'''
#undef dprintf
#define dprintf capture
''' + body + r'''
#undef dprintf
static void view(uintptr_t base, size_t size, unsigned flags)
{
    assert(views_tree.count < ARRAY_SIZE(views_tree.entries));
    views_tree.entries[views_tree.count++] = (struct file_view){(void *)base, size, flags};
}
static void commit(uintptr_t lo, uintptr_t hi)
{
    assert(nranges < ARRAY_SIZE(committed_ranges));
    committed_ranges[nranges].lo = lo;
    committed_ranges[nranges++].hi = hi;
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    unsigned which = (unsigned)strtoul(argv[1], NULL, 10);
    uintptr_t lo = 0x7d00000000ULL, hi = lo + 0x10000;
    uintptr_t call_lo, call_hi;
    size_t mask = 0x3fff, call_mask;
    if (which == 3) hi = lo + 0x400000;
    ios_fex_arena_base_unix = lo;
    ios_fex_arena_end_unix = hi;
    prot_lo = lo; prot_hi = hi;
    /* Rejected calls must neither read protections nor consume the cap. */
    ios_fex_arena_census((void *)(lo - 1), (void *)hi, 4096, mask);
    ios_fex_arena_census((void *)lo, (void *)(hi + 1), 4096, mask);
    ios_fex_arena_census((void *)lo, (void *)lo, 4096, mask);
    ios_fex_arena_base_unix = 0;
    ios_fex_arena_census((void *)lo, (void *)hi, 4096, mask);
    ios_fex_arena_base_unix = lo;
    ios_fex_arena_end_unix = lo;
    ios_fex_arena_census((void *)lo, (void *)hi, 4096, mask);
    ios_fex_arena_end_unix = hi;
    page_size = 0;
    ios_fex_arena_census((void *)lo, (void *)hi, 4096, mask);
    page_size = 4096;
    assert(length == 0 && reads == 0);
    if (which == 1) { view(lo, hi - lo, 3); commit(lo, hi); }
    else if (which == 2) {
        view(lo - 0x5000, 0x1000, 3); /* outside, skipped */
        view(lo - 0x1000, 0x3000, 3);
        view(lo + 0x5000, 0x2000, 0x23);
        view(lo + 0xf000, 0x4000, 3);
        view(hi + 0x1000, 0x1000, 3); /* outside, skipped */
        commit(lo, lo + 0x1000);
        commit(lo + 0x5000, lo + 0x6000);
        commit(lo + 0xf000, hi);
    } else if (which == 3) {
        uintptr_t p = lo;
        for (unsigned i = 1; i <= 40; ++i) { view(p, i * 4096, 3); p += i * 4096; }
    } else if (which == 4) {
        /* Detect overlapping bookkeeping without negative free bytes or
         * double-counting the committed total. Real views are disjoint. */
        view(lo, 0x8000, 3); view(lo + 0x4000, 0x8000, 3); commit(lo, hi);
    } else if (which == 5) { view(lo - 0x1000, SIZE_MAX, 3); }
    else if (which == 6) { mask = SIZE_MAX; }
    else if (which == 7) { lo += 0x8000; } /* caller subrange, arena stays whole */
    else if (which == 8) {
        /* WOW64 asks for the whole 12 GB band while the published arena is
         * the 8 GB middle part; the census must cover the whole request. */
        ios_fex_arena_base_unix = 0xc59000000ULL;
        ios_fex_arena_end_unix = 0xe59000000ULL;
        prot_lo = 0xc00000000ULL; prot_hi = 0xf00000000ULL;
        view(0xc59000000ULL, 0x1000000, 3);
        commit(0xc59000000ULL, 0xc5a000000ULL);
        view(0xd59000000ULL, 0x8000000, 0x23);
    }
    call_lo = lo; call_hi = hi; call_mask = mask;
    if (which == 8) { call_lo = 0xc00000000ULL; call_hi = 0xf00000000ULL; call_mask = 0xffffff; }
    ios_fex_arena_census((void *)call_lo, (void *)call_hi, 4096, call_mask);
    assert(length && strstr(output, "(virtual bytes, not residency)"));
    unsigned read_count = reads;
    size_t saved = length;
    ios_fex_arena_census((void *)call_lo, (void *)call_hi, 8192, call_mask);
    assert(length == saved && reads == read_count);
    unsigned lines = 0;
    for (size_t i = 0; i < length; ++i) lines += output[i] == '\n';
    assert(lines <= 34);
    puts(output);
    return 0;
}
'''
expected = [
    dict(views=0, covered=0, free=0x10000, committed=0, overlap=0, holes=1, maxgap=0x10000, max_aligned_gap=0x10000),
    dict(views=1, covered=0x10000, free=0, committed=0x10000, overlap=0, holes=0, maxgap=0, max_aligned_gap=0),
    dict(views=3, covered=0x5000, free=0xb000, committed=0x3000, overlap=0, holes=2, maxgap=0x8000, max_aligned_gap=0x7000),
    dict(views=40, covered=820*4096, free=204*4096, committed=0, overlap=0, holes=1, maxgap=204*4096, max_aligned_gap=204*4096),
    dict(views=2, covered=0xc000, free=0x4000, committed=0xc000, overlap=0x4000, holes=1, maxgap=0x4000, max_aligned_gap=0x4000),
    dict(views=1, covered=0x10000, free=0, committed=0, overlap=0, holes=0, maxgap=0, max_aligned_gap=0),
    dict(views=0, covered=0, free=0x10000, committed=0, overlap=0, holes=1, maxgap=0x10000, max_aligned_gap=0),
    dict(views=0, covered=0, free=0x10000, committed=0, overlap=0, holes=1, maxgap=0x10000, max_aligned_gap=0x10000),
    dict(views=2, covered=0x9000000, free=0x2f7000000, committed=0x1000000, overlap=0, holes=3, maxgap=0x19f000000, max_aligned_gap=0x19f000000),
]
with tempfile.TemporaryDirectory(prefix='fex-arena-census-') as temp:
    temp = Path(temp)
    path = temp / 'test.c'
    path.write_text(harness)
    exe = temp / 'test'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all', str(path), '-o', str(exe)], check=True)
    for case, wanted in enumerate(expected):
        result = subprocess.check_output([str(exe), str(case)], text=True)
        summary = result.splitlines()[0]
        for name, value in wanted.items():
            found = re.search(r'\b' + name + r'=(0x[0-9a-f]+|\d+)\b', summary)
            assert found and int(found[1], 0) == value, (case, name, value, summary)
        if case == 2:
            assert 'size=0x3000 view_flags=0x3 views=1 reserved=0x2000 committed=0x1000' in result
        if case == 3:
            assert 'other_sizes views=8 reserved=0x124000 committed=0x0' in result
            assert len(result.strip().splitlines()) == 34
        if case == 7:
            m = re.search(r'failed_range=0x?([0-9a-fA-F]+)\.\.0x?([0-9a-fA-F]+)', summary)
            assert m and int(m.group(1), 16) == 0x7d00008000 and int(m.group(2), 16) == 0x7d00010000, summary
        if case == 8:
            assert re.search(r'live arena=(?:0x)?0*c00000000\.\.(?:0x)?0*f00000000', result), result
            assert re.search(r'published_arena=(?:0x)?0*c59000000\.\.(?:0x)?0*e59000000', result), result
print('PASS: live census clipping, committed accounting, alignment, overlaps, overflow, bucket/output cap and failure-only integration')
