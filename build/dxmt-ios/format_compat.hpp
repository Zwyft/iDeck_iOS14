// std::format cannot be used in a build whose deployment target is iOS 14.4.
// libc++'s <format> instantiates the floating-point to_chars overload, and the
// SDK marks that overload unavailable before iOS 16.3, so every std::format
// call fails to compile:
//
//   error: 'to_chars' is unavailable: introduced in iOS 16.3
//
// airconv uses std::format only to put one value into "{}", an integer or a
// short name. build.sh replaces std::format( with madeira::format( in the three
// files that do, and restores them when it exits, so the pinned dxmt submodule
// stays unchanged.
#pragma once

#include <string>

namespace madeira
{
inline std::string format( const char *text )
{
    return text;
}

inline std::string replace_placeholder( const char *text, const std::string &value )
{
    std::string out( text );
    const std::string::size_type pos = out.find( "{}" );
    if (pos != std::string::npos) out.replace( pos, 2, value );
    return out;
}

inline std::string format( const char *text, const char *value )
{
    return replace_placeholder( text, value );
}

template <typename T>
inline std::string format( const char *text, T value )
{
    return replace_placeholder( text, std::to_string( +value ) );
}
}
