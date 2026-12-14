#!/usr/bin/env python3
"""Give Madeira's spin hints an x86_64 form so host Wine builds on Intel.

The pinned Wine fork writes two ARM instructions as raw asm with no arch guard
in dlls/ntdll/unix/sync.c:

  __asm__ __volatile__( "isb" ::: "memory" );   the wait-cell spin, twice
  __asm__ __volatile__( "yield" );              the alert spin

The native job builds host Wine for x86_64 macOS to produce the prefix
snapshot, and clang cannot assemble either one there ("invalid instruction
mnemonic 'isb'"). This replaces them with two macros: the ARM instruction on
aarch64 and arm64ec, the x86_64 hint elsewhere. The app's iOS ntdll takes the
same ARM branch as before, so its behaviour does not change.

    python3 build/wine-host/patch-spin-hints.py          patch wine/
    python3 build/wine-host/patch-spin-hints.py --check   exit 1 when unpatched
    WINE_DIR=/tmp/wine python3 ...                        patch another tree

The script is idempotent, and it fails if the two statements it knows are gone,
so a Wine update that changes them shows up as an error and not as a silent
no-op.
"""

import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WINE = os.path.join(os.path.dirname(os.path.dirname(HERE)), 'wine')
SOURCE = os.path.join('dlls', 'ntdll', 'unix', 'sync.c')

ANCHOR = '#include "config.h"'
BARRIER = '__asm__ __volatile__( "isb" ::: "memory" );'
SPIN = '__asm__ __volatile__( "yield" );'

MACROS = '''/* Madeira: the spin hints below are ARM instructions and the Wine fork writes
 * them with no arch guard, so the x86_64 host build cannot assemble them (it
 * makes the prefix snapshot). Take the x86_64 hint there instead; aarch64 and
 * arm64ec, including the app's iOS ntdll, keep the same instructions as
 * before. build/wine-host/patch-spin-hints.py applies this. */
#ifndef MADEIRA_SPIN_HINT
# if defined(__aarch64__) || defined(__arm64ec__)
#  define MADEIRA_BARRIER_HINT() __asm__ __volatile__( "isb" ::: "memory" )
#  define MADEIRA_SPIN_HINT() __asm__ __volatile__( "yield" )
# else
#  define MADEIRA_BARRIER_HINT() __asm__ __volatile__( "" ::: "memory" )
#  define MADEIRA_SPIN_HINT() __asm__ __volatile__( "pause" ::: "memory" )
# endif
#endif'''


def main():
    check = '--check' in sys.argv[1:]
    wine = os.environ.get('WINE_DIR', DEFAULT_WINE)
    path = os.path.join(wine, SOURCE)
    if not os.path.isfile(path):
        sys.exit('error: no %s (set WINE_DIR)' % path)

    text = io.open(path, newline='').read()
    nl = '\r\n' if '\r\n' in text else '\n'

    if 'MADEIRA_SPIN_HINT' in text:
        print('%s already has the portable spin hints' % path)
        return 0
    if check:
        print('%s has no portable spin hints' % path)
        return 1

    barriers = text.count(BARRIER)
    spins = text.count(SPIN)
    if barriers != 2 or spins != 1:
        sys.exit('error: %s has %d "%s" and %d "%s"; the script expects 2 and 1'
                 % (path, barriers, BARRIER, spins, SPIN))
    if text.count(ANCHOR) == 0:
        sys.exit('error: %s has no %s to put the macros after' % (path, ANCHOR))

    text = text.replace(ANCHOR, ANCHOR + nl + MACROS.replace('\n', nl), 1)
    text = text.replace(BARRIER, 'MADEIRA_BARRIER_HINT();')
    text = text.replace(SPIN, 'MADEIRA_SPIN_HINT();')
    io.open(path, 'w', newline='').write(text)
    print('patched the spin hints in %s' % path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
