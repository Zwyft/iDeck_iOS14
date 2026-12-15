// iPadOS 14.4's /usr/lib/libc++.1.dylib exports no std::pmr symbols (system
// libc++ gained them in later releases). FEXCore's fextl memory resources
// derive from std::pmr::memory_resource, so their destructors and RTTI need
// the base class's out-of-line destructor and typeinfo. Defining the
// destructor here emits both, and the object is added to the app's archive
// by the workflow's app job. On a system libc++ that has these symbols the
// app's own copy is still the one its own references bind to.
#include <memory_resource>

namespace std {
inline namespace __1 {
namespace pmr {
memory_resource::~memory_resource() {}
} // namespace pmr
} // inline namespace __1
} // namespace std
