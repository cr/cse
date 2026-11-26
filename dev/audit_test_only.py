#!/usr/bin/env python3
"""dev/audit_test_only.py — exported surface no product source names
(CDD Maintenance item 7, *test-only surface*).

Owner: doc/build_system.md

An exported routine, cell or table that no source in src/ names besides
its own definition and export is reachable only from the tests (or from
nothing).  testing.md § Test-only surface: it is not a contract; it is
retired with the tests that pin it, or justified here in EXEMPT.

The search is textual over src/*.s, src/*.inc and the linker configs,
comments stripped, the export directives and the definition itself
(`name:`, `name =`, `.proc name`) not counted.  Names a macro builds
(`.ident`) are invisible to it; they are exempt with their reason.

Run:  python3 dev/audit_test_only.py      (exit 1 on a finding)
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# name or prefix → why it stays exported with no product reference
EXEMPT = {
    "kc_": "the m65 KERNAL-call thunks: KCALL / KJMP build the name "
           "with .ident (platform.inc); test_platform_audit fails on an "
           "unused one",
    "ed_insert_string": "PENDING: retired by the commit after the "
                        "amendments land (A14's first finding)",
    "stub_nmi_target": "a slot of the stub's three-entry target table, "
                       "written through stub_brk_target,x (main.s); the "
                       "tests name the slot",
}

EXPORT = re.compile(r"^\s*\.(?:export|exportzp|global|globalzp)\s+(.*)$",
                    re.IGNORECASE)


def sources():
    src = ROOT / "src"
    return sorted(list(src.glob("*.s")) + list(src.glob("*.inc")) +
                  list(src.glob("*.cfg")) + list(src.glob("*.cfg.in")))


def strip_comment(line):
    return line.split(";", 1)[0]


def exported(files):
    """{name: file} for every exported symbol."""
    out = {}
    for p in files:
        for line in p.read_text(errors="replace").splitlines():
            m = EXPORT.match(strip_comment(line))
            if not m:
                continue
            for part in m.group(1).split(","):
                name = re.split(r"\s*:?=\s*", part.strip())[0].strip()
                if re.fullmatch(r"[A-Za-z_]\w*", name):
                    out.setdefault(name, p.name)
    return out


def references(files, names):
    """{name: count} of uses outside exports and the definition."""
    count = dict.fromkeys(names, 0)
    word = re.compile(r"[A-Za-z_@.][\w]*")
    for p in files:
        for line in p.read_text(errors="replace").splitlines():
            code = strip_comment(line)
            if EXPORT.match(code) or re.match(r"\s*\.import", code, re.I):
                continue
            # a definition: `name:` / `name =` / `name :=` / `.proc name`
            d = (re.match(r"\s*\.proc\s+([A-Za-z_]\w*)", code, re.I) or
                 re.match(r"\s*([A-Za-z_]\w*)\s*(?::(?!=)|:?=)", code))
            defined = d.group(1) if d else None
            for i, tok in enumerate(word.findall(code)):
                if tok in count and not (tok == defined and i <= 1):
                    count[tok] += 1
    return count


def exempt(name):
    for key, why in EXEMPT.items():
        if name == key or (key.endswith("_") and name.startswith(key)):
            return why
    return None


def main():
    files = sources()
    names = exported(files)
    refs = references(files, names)
    found = sorted(n for n, c in refs.items() if c == 0 and not exempt(n))
    print(f"Audited {len(names)} exported symbols in src/.")
    if not found:
        print("✓ No test-only surface.")
        return 0
    print(f"✗ {len(found)} exported symbols no product source names:")
    for n in found:
        print(f"   {n:<28s} {names[n]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
