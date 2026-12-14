#!/usr/bin/env python3
"""Make the pinned Wine fork build as the x86_64 host Wine (prefix snapshot).

The fork carries iOS code that the macOS host build also compiles, and two
places in it are iOS-only:

  dlls/ntdll/unix/sync.c    "isb" (twice) and "yield" are ARM instructions with
                            no arch guard, so clang stops with "invalid
                            instruction mnemonic". They become macros: the ARM
                            instruction on aarch64/arm64ec, the x86_64 hint
                            elsewhere. The app's iOS ntdll takes the ARM branch
                            as before.
  dlls/ntdll/unix/system.c  calls ios_avail_phys(), which the app's ntdll gets
                            from build/ntdll-unix/virtual_ios.c, a file the host
                            build does not compile, so ntdll.so fails to link
                            ("Undefined symbols: _ios_avail_phys"). The call is
                            guarded with WINE_IOS, which the iOS build defines
                            (build/ntdll-unix/build.sh) and the host build does
                            not.

    python3 build/wine-host/patch-wine.py          patch wine/
    python3 build/wine-host/patch-wine.py --check   exit 1 when unpatched
    WINE_DIR=/tmp/wine python3 ...                  patch another tree

The script is idempotent, and it fails if the text it knows is gone, so a Wine
update that changes it shows up as an error and not as a silent no-op.
"""

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WINE = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'wine')

SYNC = os.path.join('dlls', 'ntdll', 'unix', 'sync.c')
SYSTEM = os.path.join('dlls', 'ntdll', 'unix', 'system.c')

SYNC_MARKER = 'MADEIRA_SPIN_HINT'
SYNC_ANCHOR = '#include "config.h"'
SYNC_BARRIER = '__asm__ __volatile__( "isb" ::: "memory" );'
SYNC_SPIN = '__asm__ __volatile__( "yield" );'
SYNC_MACROS = '''/* Madeira: the spin hints below are ARM instructions and the Wine fork writes
 * them with no arch guard, so the x86_64 host build cannot assemble them (it
 * makes the prefix snapshot). Take the x86_64 hint there instead; aarch64 and
 * arm64ec, including the app's iOS ntdll, keep the same instructions as
 * before. build/wine-host/patch-wine.py applies this. */
#ifndef MADEIRA_SPIN_HINT
# if defined(__aarch64__) || defined(__arm64ec__)
#  define MADEIRA_BARRIER_HINT() __asm__ __volatile__( "isb" ::: "memory" )
#  define MADEIRA_SPIN_HINT() __asm__ __volatile__( "yield" )
# else
#  define MADEIRA_BARRIER_HINT() __asm__ __volatile__( "" ::: "memory" )
#  define MADEIRA_SPIN_HINT() __asm__ __volatile__( "pause" ::: "memory" )
# endif
#endif'''

SYSTEM_MARKER = 'WINE_IOS   /* ios_avail_phys'
SYSTEM_OLD = '''        extern unsigned long long ios_avail_phys( unsigned long long host_free );
        freeram = ios_avail_phys( freeram );'''
SYSTEM_NEW = '''#ifdef WINE_IOS   /* ios_avail_phys lives in the app's ntdll (virtual_ios.c) */
        extern unsigned long long ios_avail_phys( unsigned long long host_free );
        freeram = ios_avail_phys( freeram );
#endif'''


def patch_sync(text, nl):
    barriers = text.count(SYNC_BARRIER)
    spins = text.count(SYNC_SPIN)
    if barriers != 2 or spins != 1:
        raise SystemExit('error: sync.c has %d "%s" and %d "%s"; expected 2 and 1'
                         % (barriers, SYNC_BARRIER, spins, SYNC_SPIN))
    if text.count(SYNC_ANCHOR) == 0:
        raise SystemExit('error: sync.c has no %s to put the macros after' % SYNC_ANCHOR)
    text = text.replace(SYNC_ANCHOR, SYNC_ANCHOR + nl + SYNC_MACROS.replace('\n', nl), 1)
    text = text.replace(SYNC_BARRIER, 'MADEIRA_BARRIER_HINT();')
    text = text.replace(SYNC_SPIN, 'MADEIRA_SPIN_HINT();')
    return text


def patch_system(text, nl):
    old = SYSTEM_OLD.replace('\n', nl)
    if text.count(old) != 1:
        raise SystemExit('error: system.c has %d copies of the ios_avail_phys call; expected 1'
                         % text.count(old))
    return text.replace(old, SYSTEM_NEW.replace('\n', nl))


PATCHES = (
    (SYNC, SYNC_MARKER, patch_sync),
    (SYSTEM, SYSTEM_MARKER, patch_system),
)


def main():
    check = '--check' in sys.argv[1:]
    wine = os.environ.get('WINE_DIR', DEFAULT_WINE)
    unpatched = 0

    for rel, marker, apply_patch in PATCHES:
        path = os.path.join(wine, rel)
        if not os.path.isfile(path):
            sys.exit('error: no %s (set WINE_DIR)' % path)
        text = io.open(path, newline='').read()
        if marker in text:
            print('%s is already patched for the host build' % rel)
            continue
        if check:
            print('%s is not patched for the host build' % rel)
            unpatched += 1
            continue
        nl = '\r\n' if '\r\n' in text else '\n'
        io.open(path, 'w', newline='').write(apply_patch(text, nl))
        print('patched %s for the host build' % rel)

    return 1 if unpatched else 0


if __name__ == '__main__':
    sys.exit(main())
