#!/bin/bash
# Build freetype static for iOS arm64 — consumed by build/win32u-unix/build.sh,
# which compiles freetype_ios.c against these headers and merges
# build/libfreetype.a into libwin32u_unix.a (no Xcode project changes).
#
# Source: shallow clone of freetype 2.13.3 in research/freetype
#   git clone --depth 1 --branch VER-2-13-3 https://github.com/freetype/freetype.git research/freetype
# All optional deps disabled — fonts are plain TTFs from wine/fonts/.
#
# `MADEIRA_IOS_MIN` sets the deployment target, as in every other native script:
#
#     MADEIRA_IOS_MIN=14.4 bash build/freetype-ios/build.sh
set -e

BUILD_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$BUILD_DIR/../.." && pwd)"
SRC="$REPO_ROOT/research/freetype"
MIN="${MADEIRA_IOS_MIN:-17.0}"

[ -d "$SRC" ] || { echo "ERROR: clone freetype first (see header)"; exit 1; }

# This tree keeps its cache and the script reconfigures it in place, so a run
# for another target would rebuild nothing and report success. Stop and say so.
if [ -f "$BUILD_DIR/build/CMakeCache.txt" ]; then
  HAVE="$(sed -n 's/^CMAKE_OSX_DEPLOYMENT_TARGET:[A-Z]*=//p' "$BUILD_DIR/build/CMakeCache.txt")"
  if [ "$HAVE" != "$MIN" ]; then
    echo "build/freetype-ios/build is configured for '${HAVE:-unknown}', not '$MIN'." >&2
    echo "Remove build/freetype-ios/build and run this script again." >&2
    exit 1
  fi
fi

cmake -S "$SRC" -B "$BUILD_DIR/build" -G "Unix Makefiles" \
  -DCMAKE_SYSTEM_NAME=iOS \
  -DCMAKE_OSX_ARCHITECTURES=arm64 \
  "-DCMAKE_OSX_DEPLOYMENT_TARGET=$MIN" \
  -DCMAKE_OSX_SYSROOT="$(xcrun --sdk iphoneos --show-sdk-path)" \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_SHARED_LIBS=OFF \
  -DFT_DISABLE_ZLIB=ON -DFT_DISABLE_BZIP2=ON -DFT_DISABLE_PNG=ON \
  -DFT_DISABLE_HARFBUZZ=ON -DFT_DISABLE_BROTLI=ON \
  -DCMAKE_C_FLAGS="-fno-stack-protector"

cmake --build "$BUILD_DIR/build" -j8
echo "Done: $BUILD_DIR/build/libfreetype.a"
