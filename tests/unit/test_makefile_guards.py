"""test_makefile_guards.py — the Makefile builds what it can, refuses the rest.

Owner: doc/build_system.md

Contract source: [build_system.md § Builds and CPU sets](../../doc/build_system.md#builds-and-cpu-sets)
and [§ The m65 builds](../../doc/build_system.md#the-m65-builds) (T4 of
TODO § M65 slice 2, P0): `make release` / `make debug` with
`PLATFORM=m65` build the m65-6502 PRG into build/<profile>/m65/ through
src/m65_cse.cfg; `release` and `disk` with `PLATFORM=m65` write the D81
with c1541; `run` with `PLATFORM=m65` (or `TARGET=m65`) builds the
release PRG and the D81 and starts $(XMEGA65) with both, never VICE;
`size` reports the m65 PRG; [§ The release bundle](../../doc/build_system.md#the-release-bundle):
the D64 and the D81 hold their platform's default build as `cse` (the
c64's compressed), and `bundle` gathers both platforms' release files
under their release names; an unknown platform is refused for every
PRG target — it never silently builds the C64 PRGs.  Each region of the m65
config is bounded as stated, so an overflow fails the link.
[build_system.md § Introspection builds](../../doc/build_system.md#introspection-builds-introspect1):
only `INTROSPECT=1` passes `-DINTROSPECT`.
"""

import pathlib
import re
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
M65_CFG = ROOT / "src" / "m65_cse.cfg"


def _make_n(*args):
    return subprocess.run(["make", "-n", "-B", "--no-print-directory", *args],
                          cwd=ROOT, capture_output=True, text=True)


# ── PLATFORM=m65 ──────────────────────────────────────────────────

@pytest.mark.parametrize("target, profile", [("release", "release"),
                                             ("debug", "debug"),
                                             ("all", "release"),
                                             (None, "release")])
def test_m65_prg_targets_build_the_m65_45gs02_prg(target, profile):
    r = _make_n(*([target] if target else []), "PLATFORM=m65")
    assert r.returncode == 0, r.stderr
    ca65 = [ln for ln in r.stdout.splitlines() if ln.startswith("ca65 ")]
    assert ca65 and all("-DPLATFORM_M65" in ln and "-DCPU_45GS02" in ln
                        and "-DMEGA_SUPPORT" in ln and "-DDEFAULT_CPU=4" in ln
                        and "-DCPU_CEIL=4" in ln and "-DUSE_MN6" not in ln
                        and "-DPLATFORM_C64" not in ln for ln in ca65)
    assert all((" -g " in ln) == (profile == "debug") for ln in ca65)
    ld65 = [ln for ln in r.stdout.splitlines() if ln.startswith("ld65 ")]
    assert len(ld65) == 1, "one link, no trial pass"
    assert f"-C {M65_CFG}" in ld65[0]
    assert f"build/{profile}/m65/cse-m65.prg" in ld65[0]
    for tool in ("exomizer", "compute_layout"):
        assert tool not in r.stdout
    assert ("c1541" in r.stdout) == (profile == "release")      # the D81


def test_m65_ignores_cpu():
    r = _make_n("release", "PLATFORM=m65", "CPU=65c02")
    assert r.returncode == 0, r.stderr
    assert "-DCPU_65C02" not in r.stdout and "-DCPU_45GS02" in r.stdout


@pytest.mark.parametrize("platform", ["PLATFORM=m65", "TARGET=m65"])
def test_m65_run_starts_xmega65_with_the_release_prg(platform):
    r = _make_n("run", platform, "XMEGA65=/opt/xm65")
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


@pytest.mark.parametrize("target", ["release", "disk"])
def test_m65_release_and_disk_write_the_d81(target):
    """build_system.md § The m65 builds: the PRG as `cse`, the boot stub
    (dev/m65_autoboot.py for the build's THEME, tokenised by petcat
    -w65) as `autoboot.c65`, the file the MEGA65 boots."""
    r = _make_n(target, "PLATFORM=m65", "C1541=c1541x", "PETCAT=petcatx",
                "VERSION=9.9", "THEME=MATRIX")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.replace("\\\n", " ").splitlines()      # join `\` continuations
    stub = ROOT / "build/release/m65/autoboot.bas"
    gen = [ln for ln in lines if "dev/m65_autoboot.py" in ln]
    assert len(gen) == 1 and " 005 " in gen[0] + " " and str(stub) in gen[0], r.stdout
    tok = [ln for ln in lines if ln.startswith("petcatx ")]
    assert len(tok) == 1 and "-w65" in tok[0] and str(stub) in tok[0], r.stdout
    write = [ln for ln in lines if ln.startswith("c1541x ")]
    assert len(write) == 1, r.stdout
    cmd = write[0]
    assert '-format "cse 9.9,01" d81' in cmd and "build/cse-m65.d81" in cmd
    stub_w = "-write " + str(ROOT / "build/release/m65/autoboot.prg") + " autoboot.c65"
    prg_w = "-write " + str(ROOT / "build/release/m65/cse-m65.prg") + " cse"
    assert stub_w in cmd and prg_w in cmd                     # the file the MEGA65 boots,
    assert cmd.index(stub_w) < cmd.index(prg_w)               #   first: LOAD "*" takes it
    assert "d64" not in cmd and "exo" not in cmd


def test_c64_release_writes_the_d64_with_the_exo_builds_as_cse():
    """build_system.md § The release bundle: the D64 holds the exomizer
    builds, the default one (6510) as "cse", without the platform or
    `-exo` in the names on the disk."""
    r = _make_n("release", "C1541=c1541x", "VERSION=9.9")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.replace("\\\n", " ").splitlines()
    write = [ln for ln in lines if ln.startswith("c1541x -format")]
    assert len(write) == 1, r.stdout
    words = write[0].split()
    assert words[words.index("d64") + 1] == str(ROOT / "build/cse-c64.d64")
    pairs = [(words[i + 1], words[i + 2]) for i, w in enumerate(words) if w == "-write"]
    assert pairs == [(str(ROOT / "build/release/6510/cse-exo.prg"), "cse"),
                     (str(ROOT / "build/release/6502/cse-6502-exo.prg"), "cse-6502")]


# the release bundle: name → the release file it is (build_system.md
# § The release bundle)
BUNDLE = {
    "cse-c64.prg":          "build/release/6510/cse.prg",
    "cse-c64-exo.prg":      "build/release/6510/cse-exo.prg",
    "cse-c64-6502.prg":     "build/release/6502/cse-6502.prg",
    "cse-c64-6502-exo.prg": "build/release/6502/cse-6502-exo.prg",
    "cse-m65.prg":          "build/release/m65/cse-m65.prg",
    "cse-c64.d64":          "build/cse-c64.d64",
    "cse-m65.d81":          "build/cse-m65.d81",
}


def test_bundle_builds_both_platforms_and_names_every_file():
    r = _make_n("bundle")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "-DPLATFORM_C64" in out and "-DPLATFORM_M65" in out     # both releases
    got = {}
    for ln in out.splitlines():
        if ln.startswith("cp "):
            *srcs, dst = ln.split()[1:]
            to_file = dst.endswith(".prg")               # else: into the directory
            into = pathlib.Path(dst).parent if to_file else pathlib.Path(dst)
            assert into == ROOT / "build/bundle", ln
            for src in srcs:
                name = pathlib.Path(dst).name if to_file else pathlib.Path(src).name
                got[name] = str(pathlib.Path(src).relative_to(ROOT))
    assert got == BUNDLE


def test_m65_size_reports_the_m65_prg():
    r = _make_n("size", "PLATFORM=m65")
    assert r.returncode == 0, r.stderr
    report = [ln for ln in r.stdout.splitlines() if "size_report.py" in ln]
    assert report and "build/release/m65" in report[0] and "--platform m65" in report[0]


@pytest.mark.parametrize("target", ["release", "debug", "all", "disk", "run", "size"])
def test_unknown_platform_prg_targets_are_refused(target):
    r = _make_n(target, "PLATFORM=c128")
    assert r.returncode != 0
    assert "PLATFORM=c128" in r.stderr
    assert "ca65" not in r.stdout


@pytest.mark.parametrize("platform", ["m65", "c128"])
@pytest.mark.parametrize("target", ["help", "themes", "clean"])
def test_non_prg_targets_work_on_every_platform(target, platform):
    assert _make_n(target, f"PLATFORM={platform}").returncode == 0


def test_c64_platform_builds():
    r = _make_n("debug", "PLATFORM=c64")
    assert r.returncode == 0
    assert "-DPLATFORM_C64" in r.stdout and "-DPLATFORM_M65" not in r.stdout


# ── the C64 configs and the RAM under the KERNAL (memory_design.md
# § Banked layout): KDATA then KCODE in one area, KHIGH, after the
# KBSS blocks, up to the vectors ────────────────────────────────────

def _const(name):
    """A C64 address constant from platform.inc (its first, C64, value)."""
    m = re.search(rf"^{name}\s*=\s*\$([0-9A-Fa-f]+)",
                  (ROOT / "src" / "platform.inc").read_text(), re.M)
    return int(m.group(1), 16)


@pytest.mark.parametrize("cfg", ["c64_cse.cfg.in", "c64_trial.cfg"])
def test_c64_config_puts_kdata_and_kcode_in_khigh(cfg):
    text = (ROOT / "src" / cfg).read_text()
    areas = _areas(text)
    assert areas["KHIGH"] == (0xEF93, 0xFFFA - 0xEF93)
    assert "KDATA" not in areas and "KCODE" not in areas
    for seg in ("KDATA", "KCODE"):
        assert re.search(rf"^\s*{seg}:.*run\s*=\s*KHIGH", text, re.M), seg
    assert text.index("KDATA:", text.index("SEGMENTS")) < \
        text.index("KCODE:", text.index("SEGMENTS"))


def test_c64_kbss_blocks_are_packed_below_khigh():
    """The name heap's end, the cold-init ZP snapshot ($01-$7F), the
    editor's prompt (16 B), the undo's record (4 B), then KHIGH."""
    assert _const("SYM_HEAP_END") == _const("COLD_ZP") == 0xEF00
    assert _const("ED_PROMPT") == _const("COLD_ZP") + 0x7F
    assert _const("UNDO_REC") == _const("ED_PROMPT") + 16
    assert _const("UNDO_REC") + 4 == 0xEF93


def test_c64_repl_screen_save_is_under_the_io():
    """The REPL screen save (1000 B) is the RAM under $D000-$D3E7
    (memory_design.md § Banked layout); the user keeps $D3E8-$DFFF."""
    assert _const("REPL_SCREEN") == 0xD000
    assert _const("REPL_SCREEN") + 1000 == 0xD3E8


# ── src/m65_cse.cfg: each region bounded ──────────────────────────

# memory area → (start, size): build_system.md § The m65 builds
M65_AREAS = {
    "ZP":      (0x0000, 0x00A8),        # CSE's base page, below the resident stub
    "STUB":    (0x1FA8, 0x0058),        # 0.1FA8-0.1FFF
    "CSEWIN":  (0x2000, 0x7F00),        # 3.2000-3.9EFF, below SYM_TABLE ($9F00)
    "RESERVE": (0xC000, 0x1000),        # 3.C000-3.CFFF, far pointers only
}


def _areas(text):
    out = {}
    for m in re.finditer(r"^\s*(\w+):[^;]*?start\s*=\s*\$([0-9A-Fa-f]+)\s*,"
                         r"\s*size\s*=\s*\$([0-9A-Fa-f]+)\s*;", text, re.M):
        out[m.group(1)] = (int(m.group(2), 16), int(m.group(3), 16))
    return out


def test_m65_config_bounds_each_region():
    areas = _areas(M65_CFG.read_text())
    assert {k: areas.get(k) for k in M65_AREAS} == M65_AREAS


@pytest.fixture(scope="module")
def m65_objects():
    """The m65 release objects, in the Makefile's link order."""
    subprocess.run(["make", "release", "PLATFORM=m65"], cwd=ROOT,
                   check=True, capture_output=True)
    ld65 = next(ln for ln in _make_n("release", "PLATFORM=m65").stdout.splitlines()
                if ln.startswith("ld65 "))
    return [w for w in ld65.split() if w.endswith(".o")]


@pytest.mark.parametrize("area", list(M65_AREAS))
def test_an_m65_region_overflow_fails_the_link(m65_objects, tmp_path, area):
    """The config shrunk by one byte below what that region holds."""
    ok = subprocess.run(["ld65", "-C", str(M65_CFG), "-o", str(tmp_path / "ok.prg"),
                         "-m", str(tmp_path / "ok.map"), *m65_objects],
                        capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    used = _used(tmp_path / "ok.map", area)
    start, _ = M65_AREAS[area]
    cfg = tmp_path / "small.cfg"
    cfg.write_text(re.sub(rf"(^\s*{area}:[^;]*?size\s*=\s*)\$[0-9A-Fa-f]+",
                          rf"\g<1>${used - 1:04X}", M65_CFG.read_text(), flags=re.M))
    r = subprocess.run(["ld65", "-C", str(cfg), "-o", str(tmp_path / "x.prg"),
                        *m65_objects], capture_output=True, text=True)
    assert r.returncode != 0 and "overflow" in r.stderr, r.stderr


def _used(map_path, area):
    """The bytes the map's segments occupy in `area` (from its start)."""
    run_segs = {"ZP": ["ZEROPAGE"], "STUB": ["STUB"],
                "CSEWIN": ["CODE", "RODATA", "KDATA", "KCODE", "BSS"],
                "RESERVE": ["HELP"]}[area]
    text = map_path.read_text()
    ends = [int(m.group(1), 16) for seg in run_segs
            for m in [re.search(rf"^{seg}\s+[0-9A-F]+\s+([0-9A-F]+)\s", text, re.M)]]
    return max(ends) + 1 - M65_AREAS[area][0]


# ── INTROSPECT ────────────────────────────────────────────────────

@pytest.mark.parametrize("value, on", [("1", True), ("0", False), ("", False),
                                       ("yes", False)])
def test_introspect_only_when_1(value, on):
    r = _make_n("-B", "debug", f"INTROSPECT={value}")
    assert r.returncode == 0, r.stderr
    assert ("-DINTROSPECT" in r.stdout) == on


# ── PLATFORM=c64: the 6502 and 6510 builds (D-P4b-1) ───────────────

@pytest.mark.parametrize("cpu", ["65c02", "4510", "6503"])
def test_an_unknown_c64_cpu_is_refused(cpu):
    """No c64 build has the 65C02 (the CMOS mode has no build), nor any
    other CPU outside 6502 and 6510."""
    r = _make_n("disk", f"CPU={cpu}")
    assert r.returncode != 0
    assert f"CPU={cpu}" in r.stderr


@pytest.mark.parametrize("target", ["release", "debug"])
def test_c64_builds_are_the_6502_and_the_6510(target):
    r = _make_n(target)
    assert r.returncode == 0, r.stderr
    prgs = set(re.findall(r"build/\w+/(\w+)/cse[\w-]*\.prg", r.stdout))
    assert prgs == {"6510", "6502"}
    assert "CMOS_SUPPORT" not in r.stdout and "cse-cmos" not in r.stdout
