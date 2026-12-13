#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fail when the Madeira and Madeira-iPad14 targets compile different sources.

The iPadOS 14 target (`Madeira-iPad14`, configuration `Debug-iPad14` /
`Release-iPad14`) is a second target, not a build configuration: Xcode cannot
make a target dependency conditional per configuration, so it has its own copy
of the app's build phases. That copy does not update itself. This check fails
when a file is added to, or removed from, one target's Sources phase without
the other.

Usage: python3 tools/check-ipad14-target.py
Exit status: 0 when both lists match, 1 when they differ or cannot be read.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJ = Path(__file__).resolve().parent.parent / "app" / "Madeira.xcodeproj" / "project.pbxproj"
APP = "Madeira"
IPAD = "Madeira-iPad14"


def fail(message: str) -> None:
    print("error: " + message, file=sys.stderr)
    sys.exit(1)


def depth(line: str) -> int:
    return len(line) - len(line.lstrip("\t"))


def block_range(lines: list[str], start: int) -> int:
    """Index of the brace that closes the object opened at `start`."""
    level = depth(lines[start])
    for i in range(start + 1, len(lines)):
        if lines[i].strip() == "};" and depth(lines[i]) == level:
            return i
    fail("unterminated object at line %d" % (start + 1))


def target_block(lines: list[str], name: str) -> tuple[int, int]:
    # A group can carry the same name as a target, so require the target's ISA.
    for i, line in enumerate(lines):
        if not line.strip().endswith("/* %s */ = {" % name):
            continue
        end = block_range(lines, i)
        if any("isa = PBXNativeTarget;" in text for text in lines[i:end + 1]):
            return i, end
    fail("target not found: " + name)


def list_values(block: list[str], key: str) -> list[str]:
    """Values of `key = ( a, b, );` in one object block."""
    values: list[str] = []
    inside = False
    for line in block:
        s = line.strip()
        if s == key + " = (":
            inside = True
            continue
        if not inside:
            continue
        if s == ");":
            return values
        if s:
            values.append(s.rstrip(","))
    fail("unterminated list: " + key)


def source_paths(lines: list[str], name: str) -> list[str]:
    a, b = target_block(lines, name)
    phases = list_values(lines[a:b + 1], "buildPhases")
    if not phases:
        fail(name + " has no build phases")

    sources_phase = None
    for entry in phases:
        phase_id = entry.split(" ")[0]
        i = next((n for n, line in enumerate(lines)
                  if line.strip().startswith(phase_id + " /*")
                  and line.strip().endswith("= {")), None)
        if i is None:
            fail("phase not found: " + entry)
        if any("isa = PBXSourcesBuildPhase;" in text for text in lines[i:i + 4]):
            sources_phase = i
            break
    if sources_phase is None:
        fail(name + " has no Sources phase")

    close = block_range(lines, sources_phase)
    files = list_values(lines[sources_phase:close + 1], "files")

    # Build file -> fileRef.
    ref_of: dict[str, str] = {}
    for line in lines:
        s = line.strip()
        if "isa = PBXBuildFile;" not in s or "fileRef = " not in s:
            continue
        ref_of[s.split(" /* ")[0]] = s.split("fileRef = ")[1][:8]

    # FileRef -> path (the path the project shows, relative to its group).
    path_of: dict[str, str] = {}
    for line in lines:
        s = line.strip()
        if "isa = PBXFileReference;" not in s or "path = " not in s:
            continue
        path = s.split("path = ", 1)[1].split(";", 1)[0].strip().strip('"')
        path_of[s.split(" /* ")[0]] = path

    out: list[str] = []
    for entry in files:
        build_file = entry.split(" ")[0]
        ref = ref_of.get(build_file)
        if ref is None:
            fail("build file not found: " + entry)
        path = path_of.get(ref)
        if path is None:
            fail("file reference has no path: " + ref)
        out.append(path)
    return out


def main() -> None:
    # Read with universal newlines: the project file is CRLF in the repo, and a
    # checkout with core.autocrlf may hand it over as LF.
    text = PROJ.read_text(encoding="utf-8")
    lines = text.split("\n")

    app = source_paths(lines, APP)
    ipad = source_paths(lines, IPAD)

    only_app = sorted(set(app) - set(ipad))
    only_ipad = sorted(set(ipad) - set(app))

    print("%s: %d sources, %s: %d sources" % (APP, len(app), IPAD, len(ipad)))
    if not only_app and not only_ipad:
        print("ok: both targets compile the same sources")
        return

    for path in only_app:
        print("  only in %s: %s" % (APP, path))
    for path in only_ipad:
        print("  only in %s: %s" % (IPAD, path))
    print("error: the %s and %s source lists differ; add or remove the file in "
          "both targets" % (APP, IPAD), file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
