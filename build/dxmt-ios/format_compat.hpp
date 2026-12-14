// std::format cannot be used in a build whose deployment target is iOS 14.4.
// libc++'s <format> instantiates the floating-point to_chars overload, and the
// SDK marks that overload unavailable before iOS 16.3, so every std::format
// call fails to compile:
//
//   error: 'to_chars' is unavailable: introduced in iOS 16.3
//
// airconv uses std::format only to put one integer into "{}". build.sh replaces
// std::format( with madeira::format( in the three files that do, and restores
// them when it exits, so the pinned dxmt submodule stays unchanged.
#pragma once

#include <string>

namespace madeira
{
template <typename T>
inline std::string format( const char *text, T value )
{
    std::string out( text );
    const std::string::size_type pos = out.find( "{}" );
    if (pos != std::string::npos) out.replace( pos, 2, std::to_string( +value ) );
    return out;
}
}
