"""test_makefile_guards.py — the Makefile builds what it can, refuses the rest.

Owner: doc/build_system.md

Contract source: [build_system.md § Builds and CPU sets](../../doc/build_system.md#builds-and-cpu-sets)
and [§ The m65 builds](../../doc/build_system.md#the-m65-builds) (T4 of
TODO § M65 slice 2, P0): `make release` / `make debug` with
`PLATFORM=m65` build the m65-45gs02 PRG into build/<profile>/m65/ through
src/m65_cse.cfg in one link (the release also writes the D81) and ignore
`CPU`; `run` with `TARGET=m65` builds the release PRG and the D81 and
starts $(XMEGA65) with both, never VICE; an unknown platform is refused
for every PRG target — it never silently builds the C64 PRGs; each region
of the m65 config stays below what lies above it.  (The D64, the D81 and
the bundle themselves are test_release_bundle.py's.)
[build_system.md § Introspection builds](../../doc/build_system.md#introspection-builds-introspect1):
only `INTROSPECT=1` passes `-DINTROSPECT`.
"""

import os
import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
M65_CFG = ROOT / "src" / "m65_cse.cfg"


def _make_n(*args):
    """`make -n -B`.  A dry run still rewrites a build's flags stamp
    (a parse-time `$(shell)`), which would make the next real make
    rebuild that build from scratch: the stamps are put back after."""
    stamps = {p: (p.read_bytes(), p.stat().st_mtime_ns)
              for p in (ROOT / "build").glob("*/*/.build_flags")}
    try:
        return subprocess.run(["make", "-n", "-B", "--no-print-directory", *args],
                              cwd=ROOT, capture_output=True, text=True)
    finally:
        for p, (data, mtime) in stamps.items():
            if not p.exists() or p.read_bytes() != data:
                p.write_bytes(data)
                os.utime(p, ns=(mtime, mtime))


# ── PLATFORM=m65 ──────────────────────────────────────────────────

@pytest.mark.parametrize("profile", ["release", "debug"])
def test_m65_prg_targets_build_the_m65_45gs02_prg(profile):
    # `all` and the bare target are aliases of release; CPU is ignored
    r = _make_n(profile, "PLATFORM=m65", "CPU=65c02")
    assert r.returncode == 0, r.stderr
    ca65 = [ln for ln in r.stdout.splitlines() if ln.startswith("ca65 ")]
    assert ca65 and all("-DPLATFORM_M65" in ln and "-DCPU_45GS02" in ln
                        and "-DMEGA_SUPPORT" in ln and "-DDEFAULT_CPU=4" in ln
                        and "-DCPU_CEIL=4" in ln and "-DUSE_MN6" not in ln
                        and "-DPLATFORM_C64" not in ln
                        and "-DCPU_65C02" not in ln for ln in ca65)
    assert all((" -g " in ln) == (profile == "debug") for ln in ca65)
    ld65 = [ln for ln in r.stdout.splitlines() if ln.startswith("ld65 ")]
    assert len(ld65) == 1, "one link, no trial pass"
    assert f"-C {M65_CFG}" in ld65[0]
    assert f"build/{profile}/m65/cse-m65.prg" in ld65[0]
    for tool in ("exomizer", "compute_layout"):
        assert tool not in r.stdout
    assert ("c1541" in r.stdout) == (profile == "release")      # the D81


def test_m65_run_starts_xmega65_with_the_release_prg():
    r = _make_n("run", "TARGET=m65", "XMEGA65=/opt/xm65")
    assert r.returncode == 0, r.stderr
    assert "-DPLATFORM_M65" in r.stdout                  # the m65 PRG is built
    start = [ln for ln in r.stdout.splitlines() if ln.startswith("/opt/xm65 ")]
    assert len(start) == 1, r.stdout
    assert "build/release/m65/cse-m65.prg" in start[0]
    assert "-prgmode 65" in start[0] and "-headless" not in start[0]
    assert "-8 " in start[0] and start[0].endswith("build/cse-m65.d81")
    assert "x64" not in r.stdout and "-autostart" not in r.stdout   # not VICE


def test_target_and_platform_must_agree():
    r = _make_n("run", "TARGET=m65", "PLATFORM=c64")
    assert r.returncode != 0
    assert "TARGET" in r.stderr and "PLATFORM" in r.stderr


@pytest.mark.parametrize("target", ["release", "run"])     # the two guard sites
def test_unknown_platform_prg_targets_are_refused(target):
    r = _make_n(target, "PLATFORM=c128")
    assert r.returncode != 0
    assert "PLATFORM=c128" in r.stderr
    assert "ca65" not in r.stdout


def test_non_prg_targets_work_on_every_platform():
    """The guard is not over-broad: `clean` works on an unknown platform."""
    assert _make_n("clean", "PLATFORM=c128").returncode == 0


# ── the C64 configs and the RAM under the KERNAL (memory_design.md
# § Banked layout): KDATA then KCODE in one area, KHIGH, after the
# KBSS blocks, up to the vectors ────────────────────────────────────

def _const(name):
    """A C64 address constant from platform.inc (its first, C64, value)."""
    m = re.search(rf"^{name}\s*=\s*\$([0-9A-Fa-f]+)",
                  (ROOT / "src" / "platform.inc").read_text(), re.M)
    return int(m.group(1), 16)


def test_c64_config_puts_kdata_and_kcode_in_khigh():
    """KHIGH holds KDATA then KCODE, ends at or below the vectors ($FFFA)
    and starts above the KBSS blocks, which do not overlap: the name
    heap's end, the cold-init ZP snapshot ($01-$7F), the editor's prompt
    (16 B), the undo's record (4 B)."""
    text = (ROOT / "src" / "c64_cse.cfg.in").read_text()
    areas = _areas(text)
    start, size = areas["KHIGH"]
    assert start + size <= 0xFFFA
    assert "KDATA" not in areas and "KCODE" not in areas
    for seg in ("KDATA", "KCODE"):
        assert re.search(rf"^\s*{seg}:.*run\s*=\s*KHIGH", text, re.M), seg
    assert text.index("KDATA:", text.index("SEGMENTS")) < \
        text.index("KCODE:", text.index("SEGMENTS"))
    blocks = [("SYM_HEAP_END", 0), ("COLD_ZP", 0x7F), ("ED_PROMPT", 16),
              ("UNDO_REC", 4)]
    ends = [_const(name) + n for name, n in blocks]
    assert all(end <= _const(nxt) for end, (nxt, _) in zip(ends, blocks[1:]))
    assert ends[-1] <= start


def test_c64_repl_screen_save_is_under_the_io():
    """The REPL screen save (1000 B) is the RAM under $D000-$D3E7
    (memory_design.md § Banked layout); the user keeps $D3E8-$DFFF."""
    assert _const("REPL_SCREEN") == 0xD000
    assert _const("REPL_SCREEN") + 1000 == 0xD3E8


# ── src/m65_cse.cfg: each region below what lies above it ─────────

def _areas(text):
    out = {}
    for m in re.finditer(r"^\s*(\w+):[^;]*?start\s*=\s*\$([0-9A-Fa-f]+)\s*,"
                         r"\s*size\s*=\s*\$([0-9A-Fa-f]+)\s*;", text, re.M):
        out[m.group(1)] = (int(m.group(2), 16), int(m.group(3), 16))
    return out


def test_m65_config_bounds_each_region():
    """build_system.md § The m65 builds: CSE's base page ends below the
    resident stub's offset in the page, CSEWIN below SYM_TABLE ($9F00),
    RESERVE within $C000-$CFFF."""
    areas = _areas(M65_CFG.read_text())
    inc = (ROOT / "src" / "platform.inc").read_text()
    m65 = inc[inc.index(".ifdef PLATFORM_M65"):]
    def const(name):
        return int(re.search(rf"^{name}\s*=\s*\$([0-9A-Fa-f]+)", m65, re.M).group(1), 16)
    zp, stub, win, res = (areas[k] for k in ("ZP", "STUB", "CSEWIN", "RESERVE"))
    assert sum(zp) <= const("STUB_BASE") & 0xFF
    assert stub[0] == const("STUB_BASE") and sum(stub) <= 0x2000 <= win[0]
    assert sum(win) <= const("SYM_TABLE")
    assert 0xC000 <= res[0] and sum(res) <= 0xD000


# ── INTROSPECT ────────────────────────────────────────────────────

@pytest.mark.parametrize("value, on", [("1", True), ("yes", False)])
def test_introspect_only_when_1(value, on):
    r = _make_n("-B", "debug", f"INTROSPECT={value}")
    assert r.returncode == 0, r.stderr
    assert ("-DINTROSPECT" in r.stdout) == on


# ── PLATFORM=c64: the 6502 and 6510 builds (D-P4b-1) ───────────────

def test_an_unknown_c64_cpu_is_refused():
    """No c64 build has the 65C02: the CMOS mode has no build (D-P4b-1)."""
    r = _make_n("disk", "CPU=65c02")
    assert r.returncode != 0
    assert "CPU=65c02" in r.stderr


def test_c64_builds_are_the_6502_and_the_6510():
    r = _make_n("release")
    assert r.returncode == 0, r.stderr
    assert "-DPLATFORM_C64" in r.stdout and "-DPLATFORM_M65" not in r.stdout
    prgs = set(re.findall(r"build/\w+/(\w+)/cse[\w-]*\.prg", r.stdout))
    assert prgs == {"6510", "6502"}
    assert "CMOS_SUPPORT" not in r.stdout and "cse-cmos" not in r.stdout
