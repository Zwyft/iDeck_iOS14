// std::format cannot be used in a build whose deployment target is iOS 14.4.
// libc++'s <format> instantiates the floating-point to_chars overload, and the
// SDK marks that overload unavailable before iOS 16.3, so every std::format
// call fails to compile:
//
//   error: 'to_chars' is unavailable: introduced in iOS 16.3
//
// build.sh builds staged copies of the three airconv files that call
// std::format, puts MADEIRA_FORMAT in place of it, and leaves the pinned dxmt
// submodule unchanged. The copies include this header and no other file does,
// so no other object can pick up the smaller formatter by accident.
//
// The format string is a template argument, so an unsupported one stops the
// compile instead of producing a wrong string: exactly one "{}" and no other
// brace may appear. The check is a static_assert, not a throw, because this
// archive is compiled with -fno-exceptions.
#pragma once

#include <string>
#include <type_traits>

namespace madeira
{

template <std::size_t N>
struct format_string
{
    char text[N] = {};
    int placeholders = 0;
    bool supported = false;

    consteval format_string( const char (&s)[N] )
    {
        for (std::size_t i = 0; i < N; ++i) text[i] = s[i];
        for (std::size_t i = 0; i + 1 < N; ++i) {
            if (s[i] == '{') {
                if (s[i + 1] != '}') return;
                ++placeholders;
                ++i;
            } else if (s[i] == '}') {
                return;
            }
        }
        supported = true;
    }
};

template <std::size_t N>
format_string( const char (&)[N] ) -> format_string<N>;

template <format_string Text, typename T>
inline std::string format( const T &value )
{
    static_assert( Text.supported, "only {} can appear in a format string" );
    static_assert( Text.placeholders == 1, "a format string must hold exactly one {}" );

    std::string out( Text.text );
    std::string arg;

    if constexpr (std::is_arithmetic_v<T>) arg = std::to_string( +value );
    else arg = std::string( value );
    out.replace( out.find( "{}" ), 2, arg );
    return out;
}

}

// std::format( becomes MADEIRA_FORMAT( in the staged sources. The macro hands
// the literal to the template as a compile-time value, so the checks above run
// while the file compiles.
#define MADEIRA_FORMAT( text, ... ) ::madeira::format<text>( __VA_ARGS__ )
