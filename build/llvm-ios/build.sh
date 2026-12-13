#!/bin/bash
# Build LLVM for iOS arm64: the static libraries `build/dxmt-ios/build.sh`
# compiles against and `libdxmt_combined.a` includes.
#
# Two stages, as docs/BUILDING.md records: a macOS host `llvm-tblgen`, then the
# iOS libraries that use it. Takes hours.
#
# `MADEIRA_IOS_MIN` sets both the deployment target and the triple, so a build
# for the iPad 14 line is:
#
#     MADEIRA_IOS_MIN=14.4 bash build/llvm-ios/build.sh
#
# Inputs: `toolchains/llvm-project` (cloned here when missing).
# Outputs: `toolchains/llvm-host-build`, `toolchains/llvm-ios-build`.
set -eu

R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$R/toolchains/llvm-project"
HOST="$R/toolchains/llvm-host-build"
IOS="$R/toolchains/llvm-ios-build"
MIN="${MADEIRA_IOS_MIN:-17.0}"
COMMIT="${LLVM_COMMIT:-8dfdcc7b7}"
JOBS="${LLVM_JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || echo 4)}"
TRIPLE="arm64-apple-ios$MIN"

if [ ! -d "$SRC" ]; then
    mkdir -p "$R/toolchains"
    git clone https://github.com/llvm/llvm-project.git "$SRC"
fi
git -C "$SRC" checkout --quiet "$COMMIT"

# Apple's ld takes -dead_strip, not --gc-sections. docs/BUILDING.md and the
# DXMT README both record this one-line change as required for the iOS build.
ADDLLVM="$SRC/llvm/cmake/modules/AddLLVM.cmake"
if ! grep -q 'MATCHES "Darwin|iOS"' "$ADDLLVM"; then
    sed -i '' 's/MATCHES "Darwin"/MATCHES "Darwin|iOS"/' "$ADDLLVM"
fi

# A tree configured for another target keeps its cache and would link an app
# built for an older iPadOS against newer libraries. Stop and say so.
if [ -f "$IOS/CMakeCache.txt" ]; then
    HAVE="$(sed -n 's/^LLVM_HOST_TRIPLE:[A-Z]*=//p' "$IOS/CMakeCache.txt")"
    if [ "$HAVE" != "$TRIPLE" ]; then
        echo "toolchains/llvm-ios-build is configured for '${HAVE:-unknown}', not '$TRIPLE'." >&2
        echo "Remove the folder and run this script again to build the libraries for $TRIPLE." >&2
        exit 1
    fi
fi

echo "== host stage: llvm-tblgen =="
mkdir -p "$HOST" "$IOS"
cmake -S "$SRC/llvm" -B "$HOST" -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_TARGETS_TO_BUILD= -DLLVM_ENABLE_PROJECTS= -DLLVM_INCLUDE_TESTS=OFF \
    -DLLVM_ENABLE_ZLIB=OFF -DLLVM_BUILD_TOOLS=OFF \
    -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF \
    -DLLVM_ENABLE_TERMINFO=OFF
cmake --build "$HOST" --target llvm-tblgen -j "$JOBS"

echo "== iOS stage: $TRIPLE =="
# Three settings a cross build needs, each with its failure:
#   CMAKE_MACOSX_BUNDLE=OFF  iOS makes every executable an app bundle, and
#                            LLVM's install rule for llvm-tblgen then stops with
#                            "no BUNDLE DESTINATION for MACOSX_BUNDLE executable".
#   LLVM_ENABLE_TERMINFO=OFF LLVMSupport would find the SDK's curses and the app
#                            link would fail on _setupterm.
#   LLVM_INCLUDE_TOOLS=OFF   the remaining tools link with --gc-sections, which
#                            Apple's ld refuses; airconv needs only libLLVM*.a.
cmake -S "$SRC/llvm" -B "$IOS" -DCMAKE_SYSTEM_NAME=iOS \
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_SYSROOT=iphoneos \
    "-DCMAKE_OSX_DEPLOYMENT_TARGET=$MIN" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_MACOSX_BUNDLE=OFF \
    "-DLLVM_HOST_TRIPLE=$TRIPLE" "-DLLVM_DEFAULT_TARGET_TRIPLE=$TRIPLE" \
    -DLLVM_TARGET_ARCH=host -DLLVM_TARGETS_TO_BUILD= -DLLVM_ENABLE_PROJECTS= \
    -DLLVM_BUILD_TOOLS=OFF -DLLVM_INCLUDE_TOOLS=OFF -DLLVM_BUILD_UTILS=OFF \
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
    -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_ENABLE_ZLIB=OFF \
    -DLLVM_ENABLE_TERMINFO=OFF \
    "-DLLVM_TABLEGEN=$HOST/bin/llvm-tblgen"
cmake --build "$IOS" -j "$JOBS"

echo "-> $(ls "$IOS"/lib/*.a | wc -l) static libraries in toolchains/llvm-ios-build/lib ($TRIPLE)"
