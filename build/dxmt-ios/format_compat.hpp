// std::format cannot be used in a build whose deployment target is iOS 14.4.
// libc++'s <format> instantiates the floating-point to_chars overload, and the
// SDK marks that overload unavailable before iOS 16.3, so every std::format
// call fails to compile:
//
//   error: 'to_chars' is unavailable: introduced in iOS 16.3
//
// build.sh builds staged copies of the three airconv files that call
// std::format, puts MADEIRA_FORMAT in place of it, and leaves the pinned dxmt
// submodule unchanged. Only those copies include this header, so no other
// object can pick up the smaller formatter by accident.
//
// The format string is a template argument, so an unsupported one is a compile
// error, not a wrong string: exactly one "{}" and no other brace may appear.
#pragma once

#include <string>
#include <type_traits>

namespace madeira
{

template <std::size_t N>
struct format_string
{
    char text[N] = {};

    consteval format_string( const char (&s)[N] )
    {
        int count = 0;

        for (std::size_t i = 0; i < N; ++i) text[i] = s[i];
        for (std::size_t i = 0; i + 1 < N; ++i) {
            if (text[i] == '{') {
                if (text[i + 1] != '}') throw "only {} can appear in a format string";
                ++count;
                ++i;
            } else if (text[i] == '}') {
                throw "a format string cannot hold a stray }";
            }
        }
        if (count != 1) throw "a format string must hold exactly one {}";
    }
};

template <std::size_t N>
format_string( const char (&)[N] ) -> format_string<N>;

template <format_string Text, typename T>
inline std::string format( const T &value )
{
    std::string out( Text.text );
    std::string arg;

    if constexpr (std::is_arithmetic_v<T>) arg = std::to_string( +value );
    else arg = std::string( value );
    out.replace( out.find( "{}" ), 2, arg );
    return out;
}

}

// std::format( becomes MADEIRA_FORMAT( in the staged sources. The macro hands
// the literal to the template as a compile-time value, so the check above runs
// while the file compiles.
#define MADEIRA_FORMAT( text, ... ) ::madeira::format<text>( __VA_ARGS__ )
