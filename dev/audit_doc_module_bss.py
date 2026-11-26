"""Audit module-doc BSS claims — extends the doc-numerical audit

Owner: doc/build_system.md

to catch per-module BSS byte-count drift like the dasm.md "BSS
(24 bytes)" miss after the rc5 _dasm_in addition.

For each `doc/modules/*.md`:
  - Find the `**BSS (N bytes)**` claim, or `**BSS (N bytes; M on
    m65)**` where the m65 build's count differs.
  - Look up the corresponding `<module>.o` BSS size in both linker maps
    (build/debug/6510/cse.map and build/debug/m65/cse.map): N is the
    c64 count, M (or N, when no M is stated) the m65 count.  A module
    only one platform links is checked against that platform's map.
  - Report mismatch.

Linker-map source-of-truth handles `.res EXPR` cases that simple
parsing of src/*.s cannot evaluate (e.g. `.res FILENAME_MAX + 2`
or `.res (BP_SLOTS + STEP_SLOTS) * SLOT_SIZE`).

Run:

    /Users/cr/.local/share/virtualenvs/cse-rXGMsE9U/bin/python \
        dev/audit_doc_module_bss.py
"""

import re
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent

MODULES_DIR = ROOT / "doc" / "modules"
MAPS = {
    "c64": ROOT / "build" / "debug" / "6510" / "cse.map",
    "m65": ROOT / "build" / "debug" / "m65" / "cse.map",
}
MAP_PATH = MAPS["c64"]

# Match `**BSS (N bytes)**`, `**BSS (N B)**`, `**BSS (N bytes; M on m65)**`.
BSS_CLAIM_RE = re.compile(
    r"\*\*BSS\s*\((\d+)\s*(?:bytes?|B)(?:;\s*(\d+)\s+on\s+m65)?\)[:*]+",
    re.IGNORECASE)


def parse_module_bss_sizes(map_path=None):
    """Parse cse.map's "Modules list" section for per-object BSS sizes.

    Returns dict { module_name: bss_size_in_bytes }.

    The map format is:

        modulename.o:
            CODE              Offs=NNNNNN  Size=NNNNNN  Align=N  Fill=NN
            BSS               Offs=NNNNNN  Size=NNNNNN  ...
            ...
    """
    map_path = map_path or MAP_PATH
    if not map_path.exists():
        return None
    sizes = {}
    cur = None
    in_modules = False
    modules = set()
    for line in map_path.read_text().splitlines():
        if line.startswith("Modules list:"):
            in_modules = True
            continue
        if not in_modules:
            continue
        if line and not line.startswith((" ", "\t")) and line.endswith(":"):
            # New module header.
            cur = line[:-1].rstrip()
            if cur.endswith(".o"):
                cur = cur[:-2]
            sizes.setdefault(cur, 0)        # linked, BSS 0 unless listed
            continue
        if cur is None:
            continue
        m = re.match(
            r"\s+(\w+)\s+Offs=([0-9A-Fa-f]+)\s+Size=([0-9A-Fa-f]+)", line)
        if m and m.group(1) == "BSS":
            sizes[cur] = int(m.group(3), 16)
    return sizes


def main():
    if not MODULES_DIR.exists():
        print(f"Error: {MODULES_DIR} not found")
        return 2

    per = {plat: parse_module_bss_sizes(path) for plat, path in MAPS.items()}
    for plat, sizes in per.items():
        if sizes is None:
            print(f"Error: {MAPS[plat]} not found — run `make debug`"
                  f"{' PLATFORM=m65' if plat == 'm65' else ''} first")
            return 2

    findings = []
    audited = 0
    for doc in sorted(MODULES_DIR.glob("*.md")):
        try:
            text = doc.read_text()
        except (OSError, UnicodeDecodeError):
            continue
        match = BSS_CLAIM_RE.search(text)
        if not match:
            continue
        module = doc.stem
        lineno = text[:match.start()].count("\n") + 1
        claims = {"c64": int(match.group(1)),
                  "m65": int(match.group(2) or match.group(1))}
        if module not in per["c64"]:          # an m65-only module
            claims["m65"] = int(match.group(2) or match.group(1))
        checked = False
        for plat, claimed in claims.items():
            if module not in per[plat]:
                continue
            checked = True
            actual = per[plat][module]
            if claimed != actual:
                findings.append({
                    "doc": str(doc.relative_to(ROOT)),
                    "line": lineno,
                    "module": f"{module} ({plat})",
                    "claimed": claimed,
                    "actual": actual,
                })
        audited += checked

    print(f"Audited {audited} module docs with BSS claims "
          f"(against the c64 and m65 debug maps).")
    print()
    if not findings:
        print("✓ All BSS byte counts match the linker map.")
        return 0

    findings.sort(key=lambda f: -abs(f["claimed"] - f["actual"]))
    print(f"✗ {len(findings)} BSS drift findings:")
    print()
    for f in findings:
        print(f"── {f['doc']}:{f['line']}  [{f['module']}]")
        print(f"   claimed: {f['claimed']} bytes")
        print(f"   actual:  {f['actual']} bytes  (linker map)")
        print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
