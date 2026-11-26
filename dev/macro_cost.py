#!/usr/bin/env python3
"""dev/macro_cost.py — each macro's expansions summed per release build
(the Code Review's *what does this cost at its sites?* lens).

Owner: doc/platform_layer.md

A macro's bytes are invisible to `make size`, which stops at modules:
`KCALL` expanded to 13 B at every m65 site until the 2026-11 code
review made it a 3-byte call of a thunk (−497 B in one commit).  This
tool assembles every source of each release build with the build's own
flags (`make _print-asm`) and a listing, and attributes to each macro
invocation the bytes ca65 lists on its line and the continuation lines
below it (a nested macro's bytes count to the outermost invocation).

It prints, per build, each macro's sites (those that emit bytes), its
total bytes and its
smallest and largest expansion; a macro whose expansions total more
than THUNK_AT (128 B) on a build, where a thunk would still save bytes
(each site a 3-byte call, one body added), is marked as a thunk candidate (platform_layer.md § Gates, *Macro cost*).

Run after the release builds exist (`make macro-cost` builds them).
"""

import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
THUNK_AT = 128

BUILDS = {
    "c64-6510":   ["CPU=6510"],
    "c64-6502":   ["CPU=6502"],
    "m65-45gs02": ["PLATFORM=m65"],
}

MACRO_DEF = re.compile(r"^\s*\.macro\s+(\w+)", re.IGNORECASE)
LABEL = re.compile(r"^(?:[@\w]+:\s*)+")


def macro_names():
    names = set()
    for p in sorted((ROOT / "src").glob("*.s")) + sorted((ROOT / "src").glob("*.inc")):
        for line in p.read_text(errors="replace").splitlines():
            m = MACRO_DEF.match(line)
            if m:
                names.add(m.group(1))
    return names


def build_flags(args):
    out = subprocess.run(["make", "-s", "--no-print-directory", "_print-asm",
                          "_PROFILE=release"] + args,
                         cwd=ROOT, capture_output=True, text=True, check=True)
    aflags, srcs = out.stdout.strip().splitlines()[:2]
    return aflags.split(), srcs.split()


def listing_bytes(line):
    """The bytes ca65 lists on one listing line (ca65's fixed columns:
    the address 0-6, the bytes 11-23, the source from 24)."""
    return len(re.findall(r"[0-9A-F]{2}|rr", line[11:24]))


def listing_costs(lst_text, names):
    """[(macro, bytes)] for each invocation in one ca65 listing."""
    sites = []
    cur = None
    in_def = False      # inside a .macro body: text, not an expansion
    for line in lst_text.splitlines():
        if not re.match(r"[0-9A-F]{6}r", line):
            continue
        nbytes = listing_bytes(line)
        src = line[24:].split(";")[0].strip()
        if not src:
            if cur is not None:
                sites[-1][1] += nbytes
            continue
        word = LABEL.sub("", src).split()
        word = word[0] if word else ""
        if word.lower() == ".macro":
            in_def = True
        if in_def:
            if word.lower() == ".endmacro":
                in_def = False
            cur = None
            continue
        if word in names:
            sites.append([word, nbytes])
            cur = word
        else:
            cur = None
    return sites


def measure(args, names):
    aflags, srcs = build_flags(args)
    per = {}
    with tempfile.TemporaryDirectory() as tmp:
        for src in srcs:
            lst = os.path.join(tmp, src + ".lst")
            subprocess.run(["ca65"] + aflags + ["-l", lst, "--list-bytes", "0",
                            "-o", os.path.join(tmp, src + ".o"),
                            str(ROOT / "src" / (src + ".s"))],
                           cwd=ROOT, check=True, capture_output=True)
            # A site of 0 bytes is a line in a false conditional (ca65
            # lists it) or an expansion empty on this build: no cost.
            for name, n in listing_costs(open(lst).read(), names):
                if n:
                    per.setdefault(name, []).append(n)
    return per


def main():
    names = macro_names()
    for build, args in BUILDS.items():
        per = measure(args, names)
        print(f"\n{build}:  macro            sites  bytes  min  max")
        for name, sizes in sorted(per.items(), key=lambda kv: -sum(kv[1])):
            total = sum(sizes)
            if total == 0:
                continue
            # A thunk turns each site into a 3-byte call and adds one
            # body (the largest expansion and an rts): the most it saves.
            saves = total - 3 * len(sizes) - (max(sizes) + 1)
            mark = (f"  <- thunk candidate, saves <= {saves} B"
                    if total > THUNK_AT and saves > 0 else "")
            print(f"  {name:<24s} {len(sizes):5d} {total:6d} {min(sizes):4d} "
                  f"{max(sizes):4d}{mark}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
