#!/bin/bash
# Build the aarch64 wow64.dll from the pinned Wine submodule after applying
# the current-window init-block patch.  Requires the llvm-mingw toolchain
# (docs/BUILDING.md), bison 3 for the Wine tools and a macOS host.
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TC="$R/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin"
export PATH="$TC:$PATH"
B="$R/wine/build-aarch64"
DEST="${DEST:-$R/app/Madeira/aarch64-windows}"
JOBS="${JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || echo 8)}"
STRIP="$TC/aarch64-w64-mingw32-strip"
PATCH="$R/build/wine-wow64/wow-window-ntdll-handle.patch"

[ -x "$STRIP" ] || { echo "llvm-mingw not found at $TC (docs/BUILDING.md)" >&2; exit 1; }

if ! grep -q 'PROCESSINFOCLASS)1011' "$R/wine/dlls/wow64/syscall.c"; then
    (cd "$R/wine" && git apply "$PATCH")
fi

if [ ! -f "$B/config.status" ]; then
    mkdir -p "$B"
    (cd "$B" && ../configure --enable-archs=aarch64 \
        --without-x --without-freetype --without-gnutls --without-vulkan \
        --disable-tests --enable-winegstreamer)
fi

(cd "$B" && make -j"$JOBS" dlls/wow64/aarch64-windows/wow64.dll)
mkdir -p "$DEST"
"$STRIP" --strip-debug -o "$DEST/wow64.dll" "$B/dlls/wow64/aarch64-windows/wow64.dll"
ls -l "$DEST/wow64.dll"
