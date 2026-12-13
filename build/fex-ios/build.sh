#!/bin/bash
# Configure (first time) and build the FEXCore static libraries the app links
# (FEX/build-ios/FEXCore/Source/*.a and External/*). Options mirror the
# development build's CMakeCache.
#
# `MADEIRA_IOS_MIN` sets the deployment target, as in every other native script:
#
#     MADEIRA_IOS_MIN=14.4 bash build/fex-ios/build.sh
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
B="$R/FEX/build-ios"
MIN="${MADEIRA_IOS_MIN:-17.0}"

# A tree configured for another target keeps its cache, and the app would link
# newer libraries without a word. Stop and say so.
if [ -f "$B/CMakeCache.txt" ]; then
    HAVE="$(sed -n 's/^CMAKE_OSX_DEPLOYMENT_TARGET:[A-Z]*=//p' "$B/CMakeCache.txt")"
    if [ "$HAVE" != "$MIN" ]; then
        echo "FEX/build-ios is configured for '${HAVE:-unknown}', not '$MIN'." >&2
        echo "Remove FEX/build-ios and run this script again." >&2
        exit 1
    fi
fi

if [ ! -f "$B/CMakeCache.txt" ]; then
    # TUNE_CPU=native reads /proc/cpuinfo, which macOS does not have, and its
    # helper script needs Python modules the runner lacks. Build for generic
    # arm64 instead.
    # FEX picks its architecture from CMAKE_SYSTEM_PROCESSOR, which CMake
    # leaves empty for an iOS target. Name the device architecture here, or
    # the configure stops with "Unsupported processor type".
    cmake -S "$R/FEX" -B "$B" -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_SYSTEM_PROCESSOR=arm64 \
        -DCMAKE_OSX_ARCHITECTURES=arm64 \
        -DCMAKE_OSX_SYSROOT=iphoneos "-DCMAKE_OSX_DEPLOYMENT_TARGET=$MIN" -DCMAKE_BUILD_TYPE=Release \
        -DBUILD_TESTING=OFF -DBUILD_THUNKS=OFF -DBUILD_FEXCONFIG=OFF -DBUILD_FEX_LINUX_TESTS=OFF \
        -DTUNE_CPU=none \
        -DENABLE_FEX_ALLOCATOR=OFF -DENABLE_ASSERTIONS=OFF -DENABLE_CLANG_THUNKS=ON -DENABLE_CCACHE=ON
fi
cmake --build "$B" --target FEXCore FEXCore_Base
ls "$B/FEXCore/Source/"*.a
