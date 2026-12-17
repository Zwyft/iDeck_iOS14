#!/usr/bin/env python3
"""ios_master_fd_closed detects a closed server master socket with poll().

Compiles the production function from build/ntdll-unix/server_ios.c and tests
it with a real AF_UNIX socketpair: an open peer is not closed, a closed peer
gives POLLHUP, and a closed local descriptor gives POLLNVAL.  Windows' WSAPoll
reports a closed peer as POLLIN instead of POLLHUP, so that one check is
skipped on Windows; POSIX hosts (Linux and Darwin) must assert POLLHUP
directly.  Darwin also reports POLLHUP/POLLNVAL only when an event such as
POLLIN is requested.
"""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/ntdll-unix/server_ios.c").read_text()
sig = "static int ios_master_fd_closed( int fd )"
start = src.index(sig)
end = src.index("\n}\n", start) + 3
fn = src[start:end]
assert "POLLHUP | POLLERR | POLLNVAL" in fn

harness = r'''
#include <assert.h>
#include <poll.h>
#include <stdio.h>
#include <sys/socket.h>
#include <unistd.h>
''' + fn + r'''
int main(void)
{
    int sv[2];
    struct pollfd pfd;

    assert(socketpair(AF_UNIX, SOCK_STREAM, 0, sv) == 0);
    assert(ios_master_fd_closed(sv[0]) == 0);
    assert(ios_master_fd_closed(-1) == 0);

    assert(close(sv[1]) == 0);
    pfd.fd = sv[0];
    pfd.events = POLLIN;   /* Darwin reports POLLHUP only for a requested event */
    pfd.revents = 0;
#if defined(_WIN32) || defined(__MSYS__)
    /* Windows' WSAPoll only reports a closed peer through POLLIN. */
    assert(poll(&pfd, 1, 0) == 1 && (pfd.revents & POLLIN));
    close(sv[0]);
    assert(ios_master_fd_closed(sv[0]) != 0);
    puts("SKIP: Windows reports a closed socket peer as POLLIN, not POLLHUP (POLLNVAL still covered)");
#else
    assert(poll(&pfd, 1, 0) == 1 && (pfd.revents & POLLHUP));
    assert(ios_master_fd_closed(sv[0]) != 0);
    assert(close(sv[0]) == 0);
    assert(ios_master_fd_closed(sv[0]) != 0);
    puts("PASS: ios_master_fd_closed sees a peer close (POLLHUP) and an invalid fd (POLLNVAL)");
#endif
    return 0;
}
'''

with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / "master.c"
    c.write_text(harness)
    exe = Path(tmp) / "master"
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
