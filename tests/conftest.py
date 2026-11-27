"""
conftest.py – build test binaries and provide session-scoped fixtures.

Owner: doc/build_system.md

Bundles (class Bundle, cached in build/) rebuild when the binary is
missing, older than a source, a src/*.inc include, a listed dependency or
the linker config, or built with another -D set (a .flags stamp).  The
PRG fixtures run `make` once per session, unconditionally (make is
incremental).  All test binaries are assembled with -g (debug symbols)
and linked with -Ln (VICE label file) so that ALL symbols — exported,
internal, and @local — are available at absolute addresses via
SymbolTable.

Fixtures provided
-----------------
asm_syms        — asm_core bundle, the CMOS mode (65c02 PROD_DEFS, CMOS_SUPPORT)
asm_6510_syms   — asm_core bundle, 6510 PROD_DEFS (no CMOS_SUPPORT)
asm_6502_syms   — asm_core bundle, 6502 PROD_DEFS (USE_MN6)
dasm_bundle(c)  — dasm bundle per CPU set (c ∈ PROD_DEFS)
dasm_syms       — dasm bundle, the CMOS mode (test_dasm.py)
mn6_syms        — mn6 hash test binary  (test_mn_classify.py)
mn7_syms        — mn7 hash test binary, the CMOS mode  (test_mn_classify.py)
mn7_6510_syms   — mn7 hash test binary, the 6510 set  (test_mn_classify.py)
as_syms         — asm_src bundle        (test_asm_src.py)
mem_syms        — zp + mem bundle       (test_mem.py)
log_syms        — log bundle            (test_log.py)
gb_syms         — gap_buffer bundle     (test_gap_buffer.py)
cse_prg         — debug 6510 PRG (prg, map) for C64Emu
cse_release_prg — release 6510 PRG (prg, map)
cse_prg_per_cpu — each debug C64 PRG in turn (6510, 6502)

Test bundle architecture
------------------------
Interdependent modules are linked into a single "bundle" test binary
rather than per-module binaries with expanding stubs.  The asm_core
bundle links the full assembler pipeline; the mn6/mn7 binaries are
true leaf modules with zero cross-module imports.
"""

import re
import subprocess
import pathlib
import pytest
from py65.devices.mpu6502 import MPU

ROOT  = pathlib.Path(__file__).parent.parent
BUILD = ROOT / "build"
SRC   = ROOT / "src"
DEV   = ROOT / "dev"

# test.cfg constants (must match dev/test.cfg)
_ZP_START   = 0x0000
_CODE_START = 0x4000
_ZP_SIZE    = 0x0100

# version.inc — strings.s does `.include "version.inc"` and
# picks it up via `-I <build>`.  Tests build their own bundles
# so they need a version.inc under the root build/ dir.
BUILD.mkdir(exist_ok=True)
_VERSION_INC = BUILD / "version.inc"
_VERSION_INC_BODY = '.define VERSION_STRING "test"\n'
if not _VERSION_INC.exists() or _VERSION_INC.read_text() != _VERSION_INC_BODY:
    _VERSION_INC.write_text(_VERSION_INC_BODY)


# ── Shared harness helpers ───────────────────────────────────────────────────
#
# Every unit-tier test file that drives a bundle through py65 does the
# same three things: build a fresh MPU with the bundle loaded, push a
# fake JSR return address so the subroutine's RTS halts, and step the
# CPU until PC reaches that sentinel.  These helpers consolidate the
# pattern so each test file can focus on its own setup and output
# extraction.

def make_cpu(syms):
    """Return (cpu, mem) — a fresh py65 MPU with `syms` loaded via
    `.load_into(mem)`.  Caller is responsible for any further
    memory pre-seeding (source strings, ZP values, operand bytes)."""
    cpu = MPU()
    syms.load_into(cpu.memory)
    return cpu, cpu.memory


def push_rts_sentinel(cpu, sentinel=0x01F0):
    """Push `sentinel-1` to the stack as the JSR-style return address
    and stage a NOP at `sentinel` so nothing unexpected executes if
    the step loop races past the check.  Sets SP=$FD (matching a
    normal post-JSR state).  Returns `sentinel` for the caller to
    pass to `step_until_pc`."""
    mem = cpu.memory
    mem[sentinel] = 0xEA                        # NOP
    cpu.sp = 0xFF
    mem[0x01FF] = (sentinel - 1) >> 8
    mem[0x01FE] = (sentinel - 1) & 0xFF
    cpu.sp = 0xFD
    return sentinel


def step_until_pc(cpu, target_pc, *, max_steps=50_000, what="test"):
    """Step `cpu` until `cpu.pc == target_pc` or `max_steps` is
    exceeded.  Raises TimeoutError with the current PC on overflow."""
    for _ in range(max_steps):
        if cpu.pc == target_pc:
            return
        cpu.step()
    raise TimeoutError(
        f"{what}: did not reach ${target_pc:04X} after {max_steps} "
        f"steps (PC=${cpu.pc:04X})"
    )


def step_until_any_pc(cpu, targets, *, max_steps=50_000, what="test"):
    """Step `cpu` until `cpu.pc` reaches any address in `targets`
    (an iterable).  Returns the first-matched target.  Raises
    TimeoutError with the current PC on overflow.  Useful when a
    test needs to distinguish success return vs. error-exit paths."""
    target_set = set(targets)
    for _ in range(max_steps):
        if cpu.pc in target_set:
            return cpu.pc
        cpu.step()
    raise TimeoutError(
        f"{what}: did not reach any of " +
        ", ".join(f"${t:04X}" for t in sorted(target_set)) +
        f" after {max_steps} steps (PC=${cpu.pc:04X})"
    )


# ── Symbol resolution ───────────────────────────────────────────────────────
#
# All test bundles are assembled with ca65 -g and linked with ld65 -Ln.
# The .lbl file (VICE label format) contains every label — exported,
# module-internal, and @local — at its absolute address.
#
# SymbolTable encapsulates the file format so test code never touches
# paths, regexes, or file formats directly.

class SymbolTable:
    """Resolved symbol addresses from a debug-built .lbl file.

    Test code accesses symbols by name; the file format and location
    are encapsulated.  Usage::

        syms = SymbolTable(lbl_path)
        addr = syms["mode_parse"]    # __getitem__
        addr = syms.get("foo", 0)    # .get() with default
        "bar" in syms                # __contains__
    """

    def __init__(self, lbl_path):
        self._syms = {}
        for line in pathlib.Path(lbl_path).read_text().splitlines():
            m = re.match(r"al\s+([0-9a-fA-F]+)\s+\.(\S+)", line)
            if m:
                self._syms[m.group(2)] = int(m.group(1), 16)

    def __getitem__(self, name):
        try:
            return self._syms[name]
        except KeyError:
            avail = ", ".join(sorted(self._syms)[:20])
            raise KeyError(
                f"Symbol {name!r} not found. "
                f"Available: {avail}..."
            ) from None

    def __contains__(self, name):
        return name in self._syms

    def get(self, name, default=None):
        return self._syms.get(name, default)

    def __len__(self):
        return len(self._syms)

    def keys(self):
        return self._syms.keys()


# ── asm_core bundle ──────────────────────────────────────────────────────────
#
# Links the full single-line assembler pipeline as one test binary.
# Shared by test_asm_line.py, test_addr_mode.py, test_opcode_lookup.py,
# test_expr.py, and test_asm_err.py.
# The stub supplies linker symbols and one recorded mock, `log_warn`
# (a call counter; log.s is not linked) — testing.md § Shared slim mocks.

# One variant per C64 CPU set (PROD_DEFS below), each built with its
# production `-D` set:
#
#   "65c02" — the CMOS mode (CMOS_SUPPORT + mn7): no build has it, so
#             these bundles are what keeps it supported.  Default for
#             most asm_core tests.
#   "6510"  — c64-6510 (mn7, legal + illegal keys).
#   "6502"  — USE_MN6 + mn6: only the 56 legal NMOS mnemonics classify.

# Common sources across the asm_core bundle configs.
_AC_COMMON_SOURCES = [
    SRC / "zp.s",
    SRC / "strings.s",
    SRC / "cse_io.s",        # io_is_blank, pet_to_scr
    SRC / "opcode_lookup.s",
    SRC / "asm_line.s",
    SRC / "asm_err.s",
    SRC / "addr_mode.s",
    SRC / "expr.s",
    SRC / "symtab.s",
    SRC / "mem.s",
    SRC / "mn_modes.s",
    SRC / "mn_asm_tables.s",
    SRC / "mn_classify.s",
    DEV / "asm_core_test_stub.s",
]

# Per-config additions: the classifier (mn7 or mn6) + its tables.
_AC_CLASSIFIER_SOURCES = {
    "65c02": [SRC / "mn7.s", SRC / "mn7_tables.s"],
    "6510": [SRC / "mn7.s", SRC / "mn7_tables.s"],
    "6502": [SRC / "mn6.s", SRC / "mn6_tables.s"],
    "45gs02": [SRC / "mn7.s", SRC / "mn7_tables.s"],
}


def _ac_sources(config):
    # m65: cse_io.s's KCALLs go through kc_thunks.s's thunks
    thunks = [SRC / "kc_thunks.s"] if config in M65_CONFIGS else []
    return _AC_COMMON_SOURCES + _AC_CLASSIFIER_SOURCES[config] + thunks


# Production `-D` sets per CPU set, mirroring the Makefile's
# `_<cpu>_DEFS` minus TAB_WIDTH (build_system.md § Builds and CPU sets;
# testing.md Principle 10).  Keys are the generator's CPU-set names
# (dev/mnemonic_tables.py CPU_SETS).  Pinned against the Makefile by
# tests/unit/test_build_parity.py.
# The platform define every test bundle is assembled with, mirroring
# the Makefile's PLATFORM_DEFS (doc/platform_layer.md § Platforms and
# defines); test_build_parity.py holds the two equal.
PLATFORM_DEFS = {"c64": ["-DPLATFORM_C64"], "m65": ["-DPLATFORM_M65"]}

PROD_DEFS = {
    "6502":  ["-DCPU_6502", "-DUSE_MN6", "-DDEFAULT_CPU=0", "-DCPU_CEIL=0"],
    "6510":  ["-DCPU_6510", "-DDEFAULT_CPU=0", "-DCPU_CEIL=1"],
    "65c02": ["-DCPU_65C02", "-DCMOS_SUPPORT", "-DDEFAULT_CPU=2", "-DCPU_CEIL=2"],
    "45gs02": ["-DCPU_45GS02", "-DMEGA_SUPPORT", "-DDEFAULT_CPU=4", "-DCPU_CEIL=4"],
}

# The m65 set's bundles are assembled for the m65 platform and linked by
# dev/m65_test.cfg — CSE's base page ($A8 bytes, loaded at 0.1F00, B =
# CSE_BP), then the code at $4000 — and run on M65Emu (testing.md
# § Tier U, *m65 bundles*): their far stores need the 45GS02.
M65_CONFIGS = frozenset({"45gs02"})
_M65_BP_SIZE = int(re.search(r"^\s*ZP:.*size = \$([0-9A-F]+)",
                             (DEV / "m65_test.cfg").read_text(), re.M).group(1), 16)


def _bundle_layout(config):
    """(platform, linker config, base-page bytes) of a config's bundles."""
    if config in M65_CONFIGS:
        return "m65", DEV / "m65_test.cfg", _M65_BP_SIZE
    return "c64", None, _ZP_SIZE


class _BundleImage:
    """Load a bundle's binary: on c64 into a 64 KB memory (ZP page at $0000,
    the rest at $4000); on m65 into an M65Emu (base page at 0.1F00)."""

    def _split(self, bundle, config):
        self.config = config
        self.platform, _cfg, bp = _bundle_layout(config)
        raw = bundle.bin.read_bytes()
        self._zp_blob, self._code_blob = raw[:bp], raw[bp:]

    def load_into(self, memory):
        """Write the test binary into a 64 KB memory bytearray (c64)."""
        memory[_ZP_START   : _ZP_START   + _ZP_SIZE]              = self._zp_blob
        memory[_CODE_START : _CODE_START + len(self._code_blob)]   = self._code_blob

    def load_into_emu(self, emu):
        """Write the test binary into an M65Emu: the base page at 0.1F00."""
        from m65emu.harness import CSE_BP
        emu.memory.load(CSE_BP << 8, self._zp_blob)
        emu.memory.load(_CODE_START, self._code_blob)


# Files the sources `.include` (besides generated tables named per
# bundle in `deps`): a change to one must rebuild every test binary.
_INC_DEPS = sorted(SRC.glob("*.inc"))


class Bundle:
    """One py65 test binary: sources, `-D` flags, linker config.

    ensure() rebuilds it when the binary is missing or older than a
    source, an included file (`src/*.inc`) or the linker config, or when it was built with other flags
    (recorded in a `.flags` stamp beside the binary — mtimes alone miss
    a flag change).  Every bundle is assembled with the production
    `-D` set of its CPU set (PROD_DEFS) — and `-t c64` where its
    modules use PETSCII literals, as the production build does."""

    def __init__(self, stem, sources, flags, *, tag, cfg=None, ca65=(), deps=(),
                 ld65=(), platform="c64"):
        self.bin = BUILD / f"{stem}.bin"
        self.map = BUILD / f"{stem}.map"
        self.lbl = BUILD / f"{stem}.lbl"
        self.sources, self.flags, self.tag = list(sources), list(flags), tag
        self.cfg = cfg or DEV / "test.cfg"
        # Every bundle also depends on the shared include files
        # (`src/*.inc`): a changed macro rebuilds the bundle.
        self.ca65 = PLATFORM_DEFS[platform] + list(ca65)
        self.deps = list(deps) + _INC_DEPS
        self.ld65 = list(ld65)          # e.g. -D for linker-provided symbols

    def _stamp(self):
        return " ".join(self.ca65 + self.flags + self.ld65)

    def _stale(self):
        stamp = self.bin.with_suffix(".flags")
        if not (self.bin.exists() and self.lbl.exists() and stamp.exists()):
            return True
        if stamp.read_text() != self._stamp():
            return True
        built = self.bin.stat().st_mtime
        return any(f.stat().st_mtime > built
                   for f in self.sources + self.deps + [self.cfg] if f.exists())

    def ensure(self):
        if not self._stale():
            return self
        BUILD.mkdir(exist_ok=True)
        objs = []
        for src in self.sources:
            obj = BUILD / f"{src.stem}_{self.tag}.o"
            subprocess.run(["ca65", "-g", "--cpu", "6502", *self.ca65, *self.flags,
                            "-I", str(SRC), "-I", str(BUILD), str(src), "-o", str(obj)],
                           check=True)
            objs.append(str(obj))
        subprocess.run(["ld65", "-C", str(self.cfg), *self.ld65, *objs, "-o", str(self.bin),
                        "-m", str(self.map), "-Ln", str(self.lbl)], check=True)
        self.bin.with_suffix(".flags").write_text(self._stamp())
        return self

    def load_into(self, memory):
        """Write the binary into a 64 KB memory: ZP page at $0000, the
        rest at dev/test.cfg's CODE start ($4000)."""
        raw = self.bin.read_bytes()
        memory[_ZP_START:_ZP_START + _ZP_SIZE] = raw[:_ZP_SIZE]
        memory[_CODE_START:_CODE_START + len(raw) - _ZP_SIZE] = raw[_ZP_SIZE:]


def _variant_stem(base, config):
    """The CMOS mode's variant (65c02) keeps the historical un-suffixed file names."""
    return f"{base}_test" if config == "65c02" else f"{base}_{config}_test"


_AC = {c: Bundle(_variant_stem("asm_core", c), _ac_sources(c), PROD_DEFS[c], tag=f"ac_{c}",
                 platform=_bundle_layout(c)[0], cfg=_bundle_layout(c)[1])
       for c in PROD_DEFS}


class AsmCoreSymbols(_BundleImage):
    """Resolved symbol addresses + binary loader for the asm_core bundle.

    Provides addresses for both addr_mode tests (mode_parse, asm_ptr, asm_opr)
    and asm_line tests (_asm_line_core, asm_pc, asm_out, asm_cpu, etc.).
    All symbols resolved from .lbl file (debug build).

    Parameter `config`:
      "65c02" — the CMOS mode (-DCMOS_SUPPORT; no production build).
               The default.
      "6510", "6502" — the C64 builds' sets (c64-6502 on mn6).
      "45gs02" — the m65 build's set, run on M65Emu.
    """

    def __init__(self, config="65c02"):
        self.config = config
        bundle = _AC[config].ensure()

        s = SymbolTable(bundle.lbl)
        self.symbols = s                # every label, for an entry not named below

        # addr_mode entry points
        self.mode_parse       = s["mode_parse"]
        self.asm_skip_ws      = s["asm_skip_ws"]
        self.asm_syntax_error = s["asm_syntax_error"]
        self.asm_expr_error   = s["asm_expr_error"]
        self.asm_cpu_error    = s["asm_cpu_error"]

        # asm_line entry points
        self._asm_line_core   = s["_asm_line_core"]
        self.asm_line         = s["asm_line"]
        if config in M65_CONFIGS:
            self.asm_rel16    = s["asm_rel16"]    # the width request (m65)
        self.asm_error        = s["asm_error"]

        # ZP variable addresses
        self.asm_ptr          = s["asm_ptr"]
        self.asm_opr          = s["asm_opr"]
        self.asm_pc           = s["asm_pc"]
        self.asm_out          = s["asm_out"]
        self.asm_len          = s["asm_len"]
        self.asm_cpu          = s["asm_cpu"]
        self._asm_saved_sp    = s["_asm_saved_sp"]
        self.asm_pass         = s["asm_pass"]
        self.asm_err_code     = s["asm_err_code"]
        self.asm_tmp2         = s["asm_tmp2"]         # ZPREL's zero-page byte

        # expr.s + symtab.s entry points (linked into asm_core; used
        # by test_expr.py after Tranche 3 folded it into this bundle).
        self.expr_eval        = s["expr_eval"]
        self.expr_eval_nb     = s["expr_eval_nb"]
        self.expr_error_str   = s["expr_error_str"]
        self.expr_ptr         = s["expr_ptr"]
        self.expr_val         = s["expr_val"]
        self.expr_wide        = s["expr_wide"]
        self.last_err         = s["last_err"]
        self.sym_define       = s["sym_define"]
        self.sym_lookup       = s["sym_lookup"]
        self.sym_clear        = s["sym_clear"]
        self.sym_name         = s["sym_name"]
        self.sym_val          = s["sym_val"]
        self.sym_wide         = s["sym_wide"]

        # asm_line.s: user-register BSS shadows (asm_line.md § Memory)
        self.reg_a            = s["reg_a"]
        self.reg_x            = s["reg_x"]
        self.reg_y            = s["reg_y"]
        self.reg_sp           = s["reg_sp"]
        self.reg_p            = s["reg_p"]

        # opcode_lookup.s entry points (linked into asm_core)
        self.asm_opcode_lookup = s["asm_opcode_lookup"]
        self.asm_mode         = s["asm_mode"]
        self.asm_pidx         = s["asm_pidx"]
        self.asm_base         = s["asm_base"]

        # addr_mode.s extra entry point for isolated testing
        self.asm_skip_ws      = s["asm_skip_ws"]

        # addr_mode.s ACC-vs-label disambiguation flag (BSS).  See
        # addr_mode.md § ACC vs label disambiguation.
        self._au_no_acc       = s["_au_no_acc"]
        # asm_core test bundle's stub log_warn witness — incremented
        # on each call.  Tests assert the count to verify mode_parse
        # emitted the ACC label-shadow warning.
        self._warn_witness    = s["_warn_witness"]

        self._split(bundle, config)


@pytest.fixture(scope="session")
def asm_syms():
    """Session-scoped asm_core binary, the CMOS mode (-DCMOS_SUPPORT)."""
    return AsmCoreSymbols()


@pytest.fixture(scope="session")
def asm_6510_syms():
    """Session-scoped asm_core binary of c64-6510's set: mn7 over the
    legal and illegal keys, no CMOS key (D-P4b-4)."""
    return AsmCoreSymbols(config="6510")


@pytest.fixture(scope="session")
def asm_6502_syms():
    """Session-scoped asm_core binary built with -DUSE_MN6, mirroring
    the 6502 production build config.  mn6 is linked instead of mn7 —
    only 56 legal NMOS mnemonics are recognized.  CMOS and illegal
    inputs are rejected by the classifier (the asm_line gate is never
    reached for them).  Used to exercise code paths guarded by
    `.ifdef USE_MN6`."""
    return AsmCoreSymbols(config="6502")


# ── mn6 / mn7 hash test binaries ──────────────────────────────────────────────
#
# Each binary is built from:
#   mn6:  zp, mn6, mn6_tables, mn_classify
#   mn7:  zp, mn7, mn7_tables, mn_classify
#
# Linked with dev/test.cfg (ZP at $0000, CODE/RODATA at $4000); symbols
# from the .lbl file through SymbolTable.

_MN_SOURCES = {
    'mn6': [SRC / "zp.s", SRC / "mn6.s", SRC / "mn6_tables.s",
            SRC / "mn_classify.s"],
    'mn7': [SRC / "zp.s", SRC / "mn7.s", SRC / "mn7_tables.s",
            SRC / "mn_classify.s"],
}

# mn6 is the classifier of CPU set {6502}; mn7's of the 6510 set and of
# the CMOS mode (one T, each block its set's keys) — a variant each, the
# CMOS mode's un-suffixed.
_MN = {(v, c): Bundle(f"{v}_test" if c in ('6502', '65c02') else f"{v}_{c}_test",
                      _MN_SOURCES[v], PROD_DEFS[c], tag=f"{v}_{c}")
       for v, c in (('mn6', '6502'), ('mn7', '65c02'), ('mn7', '6510'))}


class MnHashBinary:
    """Compiled mn6 or mn7 test binary with resolved symbol addresses."""

    def __init__(self, variant, config=None):
        config = config or {'mn6': '6502', 'mn7': '65c02'}[variant]
        self.config = config
        bundle = _MN[(variant, config)].ensure()

        s = SymbolTable(bundle.lbl)

        self.variant  = variant
        self.mn_c1    = s['mn_c1']
        self.mn_c2    = s['mn_c2']
        self.mn_c3    = s['mn_c3']
        self.classify    = s[f'{variant}_classify']
        self.mn_classify = s['mn_classify']
        # Table re-exports (mn_classify aliases them to the selected variant).
        self.mn_base_op = s['mn_base_op']
        self.mn_profile = s['mn_profile']
        # Internal tables — documented in mn_classify.md, exposed via @local
        # labels in the debug-build .lbl file.
        self.fp_table   = s[f'{variant}_fp']
        self.hash_t     = s[f'{variant}_hash_t']

        raw = bundle.bin.read_bytes()
        self._zp_blob   = raw[:_ZP_SIZE]
        self._code_blob = raw[_ZP_SIZE:]

    def load_into(self, memory):
        """Write the test binary into a 64 KB memory bytearray."""
        memory[_ZP_START   : _ZP_START   + _ZP_SIZE]              = self._zp_blob
        memory[_CODE_START : _CODE_START + len(self._code_blob)]   = self._code_blob


@pytest.fixture(scope="session")
def mn6_syms():
    """Session-scoped mn6 hash binary + symbol addresses."""
    return MnHashBinary('mn6')


@pytest.fixture(scope="session")
def mn7_syms():
    """Session-scoped mn7 hash binary + symbol addresses (the CMOS mode)."""
    return MnHashBinary('mn7')


@pytest.fixture(scope="session")
def mn7_6510_syms():
    """Session-scoped mn7 hash binary of the 6510 set."""
    return MnHashBinary('mn7', '6510')


# ── asm_src test binary ───────────────────────────────────────────────────────
#
# Links the full two-pass assembler pipeline:
#   zp + opcode_lookup + asm_line
#   + addr_mode + mn7 + mn7_tables + mn_modes + mn_asm_tables
#   + mn_classify + expr + symtab + asm_src
#   + asm_src_test_stub  (provides ed_read_line, etc.)
#
# Linked with asm_src_test.cfg (adds DATA segment for asm_src.s).


_AS_SOURCES = [
    SRC / "zp.s",
    SRC / "strings.s",
    SRC / "cse_io.s",        # io_is_blank, pet_to_scr
    SRC / "opcode_lookup.s",
    SRC / "asm_line.s",
    SRC / "asm_err.s",
    SRC / "addr_mode.s",
    SRC / "mn7.s",
    SRC / "mn7_tables.s",
    SRC / "mn_modes.s",
    SRC / "mn_asm_tables.s",
    SRC / "mn_classify.s",
    SRC / "expr.s",
    SRC / "symtab.s",
    SRC / "mem.s",
    SRC / "asm_src.s",
    DEV / "asm_src_test_stub.s",
]


_AS = Bundle("asm_src_test", _AS_SOURCES, PROD_DEFS["65c02"], tag="as",
             cfg=DEV / "asm_src_test.cfg", ca65=["-t", "c64"])


class AsmSrcSymbols:
    """Resolved symbol addresses + binary loader for the asm_src test.

    All symbols resolved from .lbl file (debug build) — no more BSS
    offset arithmetic or module-offset parsing from the map file.
    """

    def __init__(self):
        bundle = _AS.ensure()

        s = SymbolTable(bundle.lbl)

        # Stub entry points and BSS vars
        self.asm_src_test_entry = s['asm_src_test_entry']
        self.test_src_buf       = s['_test_src_buf']
        self.bank_witness       = s['_bank_witness']
        self.warn_witness       = s['_warn_witness']

        # asm_src BSS vars
        self.asm_org    = s['asm_org']
        self.asm_size   = s['asm_size']
        self.asm_errors = s['asm_errors']

        # Exported symbols
        self.asm_line   = s['asm_line']
        self.asm_ptr    = s['asm_ptr']
        self.asm_pc     = s['asm_pc']
        self.asm_out    = s['asm_out']
        self.asm_len    = s['asm_len']
        self.kernal_out = s['kernal_out']
        self.min_pc     = s['_min_pc']
        self.max_pc     = s['_max_pc']

        raw = bundle.bin.read_bytes()
        self._zp_blob   = raw[:_ZP_SIZE]
        self._code_blob = raw[_ZP_SIZE:]

    def load_into(self, memory):
        memory[_ZP_START   : _ZP_START   + _ZP_SIZE]              = self._zp_blob
        memory[_CODE_START : _CODE_START + len(self._code_blob)]   = self._code_blob


@pytest.fixture(scope="session")
def as_syms():
    """Session-scoped asm_src test binary + symbol addresses."""
    return AsmSrcSymbols()


# ── dasm test binaries ───────────────────────────────────────────────────────
#
# Links: dasm.s + dasm_tables.s + dasm_test_stub.s
# The stub provides banking helpers; ZP comes from zp.s.
# One binary per CPU set (Principle 10), built with the set's PROD_DEFS
# (the CMOS mode's among them).

_DASM_SOURCES = [
    SRC / "zp.s",
    SRC / "dasm.s",
    SRC / "dasm_tables.s",
    SRC / "mem.s",                 # provides real kernal_bank_out/in
    DEV / "dasm_test_stub.s",
]

_DASM = {c: Bundle(_variant_stem("dasm", c), _DASM_SOURCES, PROD_DEFS[c],
                   tag=f"dasm_{c}", deps=[SRC / "dasm_mne_idx.s"],
                   platform=_bundle_layout(c)[0], cfg=_bundle_layout(c)[1])
         for c in PROD_DEFS}


class DasmSymbols(_BundleImage):
    """Resolved symbol addresses + binary loader for one dasm variant.

    All symbols resolved from .lbl file (debug build).
    """

    def __init__(self, config="65c02"):
        self.config = config
        bundle = _DASM[config].ensure()

        s = SymbolTable(bundle.lbl)

        self.dasm_test_entry = s["dasm_test_entry"]
        self.asm_cpu         = s["asm_cpu"]
        self.dasm_buf        = s["dasm_buf"]

        self._split(bundle, config)


_DASM_CACHE = {}

def dasm_bundle(config):
    """Session-cached dasm variant (one build per config per session)."""
    if config not in _DASM_CACHE:
        _DASM_CACHE[config] = DasmSymbols(config)
    return _DASM_CACHE[config]


@pytest.fixture(scope="session")
def dasm_syms():
    """Session-scoped dasm test binary, the CMOS mode."""
    return dasm_bundle("65c02")


# ── mem test binary ──────────────────────────────────────────────────────────
#
# Links: zp.s + mem.s.  No stub needed — mem.s has no external code
# dependencies (just the linker-provided __ZP_LAST__ and __CODE_RUN__
# symbols plus the `kernal_out` ZP byte from zp.s).

_MEM_SOURCES = [
    SRC / "zp.s",
    SRC / "mem.s",
]

# mem.s imports __CODE_RUN__ from the production link config; test.cfg
# doesn't generate it, so a placeholder is defined for cse_start.
_MEM = Bundle("mem_test", _MEM_SOURCES, PROD_DEFS["6510"], tag="mem",
              ca65=["-t", "c64"], ld65=["-D", "__CODE_RUN__=$4000"])


class MemSymbols:
    """Resolved symbol addresses + binary loader for the mem.s test bundle."""

    def __init__(self):
        self._bundle = _MEM.ensure()

        s = SymbolTable(self._bundle.lbl)

        # Entry points
        self.kernal_bank_out     = s["kernal_bank_out"]
        self.kernal_bank_in      = s["kernal_bank_in"]
        self.save_userland_zp    = s["save_userland_zp"]
        self.restore_userland_zp = s["restore_userland_zp"]
        self.save_kernel_zp      = s["save_kernel_zp"]
        self.restore_kernel_zp   = s["restore_kernel_zp"]
        self.cse_start           = s["cse_start"]
        self.cse_end             = s["cse_end"]
        self.cse_zp_end          = s["cse_zp_end"]

        # BSS
        self.userland_zp_buf = s["userland_zp_buf"]
        self.kernel_zp_buf   = s["kernel_zp_buf"]

        # ZP flag from zp.s
        self.kernal_out = s["kernal_out"]

        # Linker-defined segments (for assertions about cse_start/end)
        self.code_run = s["__CODE_RUN__"]
        self.zp_last  = s["__ZP_LAST__"]

        # _zp_end_val is a local RODATA byte but we can read it via the
        # lbl file (debug build exports @local labels too).
        self._zp_end_val = s.get("_zp_end_val")

    def load_into(self, memory):
        self._bundle.load_into(memory)


@pytest.fixture(scope="session")
def mem_syms():
    """Session-scoped mem.s test binary + symbol addresses."""
    return MemSymbols()


# ── log test bundle ──────────────────────────────────────────────────────────
#
# Links: zp + strings + cse_io + screen + log + cse_io_test_stub.
# The stub provides the shared `kplot_stub` symbol (KERNAL PLOT
# replacement using cse_io's own scr_lo/scr_hi tables).  The bundle
# is a downward slice through the L2 DAG: log (L2) uses screen (L2)
# and cse_io (L1); cse_io's one KERNAL dependency is PLOT, which the
# shared stub handles.  No behavioural mocks beyond PLOT.

_LOG_SOURCES = [
    SRC / "zp.s",
    SRC / "strings.s",
    SRC / "cse_io.s",
    SRC / "screen.s",
    SRC / "log.s",
    DEV / "cse_io_test_stub.s",     # shared kplot_stub
]

# -t c64: PETSCII char literals as in production (log.s's 'b' size
# suffix must reach pet_to_scr as $42).
_LOG = Bundle("log_test", _LOG_SOURCES, PROD_DEFS["6510"], tag="log",
              ca65=["-t", "c64"])


class LogSymbols:
    """Resolved symbols + binary loader for the log test bundle.

    Pre-resolves the documented log.s entry points and the ZP state
    that test cases prime before calling the range-line formatters.
    Access to RODATA strings and sibling exports (io_sync, scr_lo/hi,
    newline, str_*) is via `.s[name]` — the bundled SymbolTable.
    """

    def __init__(self):
        self._bundle = _LOG.ensure()

        self.s = SymbolTable(self._bundle.lbl)
        s = self.s

        # log.s entry points
        self.log_open        = s["log_open"]
        self.log_close       = s["log_close"]
        self.log_open_puts   = s["log_open_puts"]
        self.log_line        = s["log_line"]
        self.log_err         = s["log_err"]
        self.log_warn        = s["log_warn"]
        self.log_info        = s["log_info"]
        self.puts_imm        = s["puts_imm"]
        self.seg_line        = s["seg_line"]
        self.prg_line        = s["prg_line"]
        self.free_line       = s["free_line"]
        self.info_line       = s["info_line"]
        self.info_line_head  = s["info_line_head"]
        self.info_line_tail  = s["info_line_tail"]

        # ZP inputs consumed by range-line formatters (zp.s)
        self.rp_ptr2         = s["rp_ptr2"]
        self.rp_addr         = s["rp_addr"]
        self.rp_cnt          = s["rp_cnt"]
        self.rp_save2        = s["rp_save2"]
        self._info_mode      = s["_info_mode"]

        # Sibling hooks used by setup helpers
        self.io_sync         = s["io_sync"]
        self.io_init         = s["io_init"]
        self.newline         = s["newline"]
        self.kplot_stub      = s["kplot_stub"]

    def load_into(self, memory):
        self._bundle.load_into(memory)


@pytest.fixture(scope="session")
def log_syms():
    """Session-scoped log test binary + symbol addresses."""
    return LogSymbols()


# ── gap_buffer test bundle ──────────────────────────────────────────────────
#
# Links: zp + strings + mem + symtab + gap_buffer.  No stub file —
# the bundle is pure source + linker-provided __CODE_RUN__ /
# __BUF_FLOOR__ (passed via ld65 -D).  gap_buffer.s is a pure
# L3 data-structure module (no KERNAL calls, no screen RAM, no
# BRK vectors); the mem + symtab modules come along because
# gap_buffer's `define_ws_syms` / `update_workend` call
# `sym_define`, which calls `kernal_bank_out/in` from mem.
# sym_table at $E000 is writable RAM in the bare-py65 harness,
# so the real symtab code runs without any mocking.

_GB_SOURCES = [
    SRC / "zp.s",
    SRC / "strings.s",
    SRC / "mem.s",
    SRC / "symtab.s",
    SRC / "gap_buffer.s",
]

# gap_buffer.s defines BUF_END := __CODE_RUN__ and BUF_FLOOR :=
# __BUF_FLOOR__.  Production-representative values: CODE_RUN at the
# $4000 test code area (leaving $1500..$3FFF as workspace), BUF_FLOOR
# at $1500.
_GB = Bundle("gap_buffer_test", _GB_SOURCES, PROD_DEFS["6510"], tag="gb",
             ca65=["-t", "c64"],
             ld65=["-D", "__CODE_RUN__=$4000", "-D", "__BUF_FLOOR__=$1500"])


class GapBufferSymbols:
    """Resolved symbols + binary loader for the gap_buffer bundle.

    Pre-resolves gap_buffer.s's public entry points and the BSS / ZP
    state tests inspect (ed_total_lines, read_ptr, ed_dirty,
    buf_base, gap_lo, gap_hi).
    """

    def __init__(self):
        self._bundle = _GB.ensure()

        self.s = SymbolTable(self._bundle.lbl)
        s = self.s

        # gap_buffer.s entry points
        self.gb_init            = s["gb_init"]
        self.ed_ensure_init     = s["ed_ensure_init"]
        self.gb_insert          = s["gb_insert"]
        self.gb_backspace       = s["gb_backspace"]
        self.gb_cursor_left     = s["gb_cursor_left"]
        self.gb_cursor_right    = s["gb_cursor_right"]
        self.gb_home            = s["gb_home"]
        self.gb_ensure_room     = s["gb_ensure_room"]
        self.ed_read_rewind     = s["ed_read_rewind"]
        self.ed_read_byte       = s["ed_read_byte"]
        self.ed_read_line       = s["ed_read_line"]
        self.check_buf_end      = s["check_buf_end"]
        self.define_ws_syms     = s["define_ws_syms"]
        self.update_workend     = s["update_workend"]

        # BSS owned by gap_buffer.s
        self.ed_total_lines     = s["ed_total_lines"]
        self.clip_base          = s["clip_base"]

        # ZP state tests inspect
        self.read_ptr           = s["read_ptr"]
        self.ed_dirty           = s["ed_dirty"]
        self.gap_lo             = s["gap_lo"]
        self.gap_hi             = s["gap_hi"]
        self.buf_base           = s["buf_base"]
        self.ed_top_ptr         = s["ed_top_ptr"]

        # Linker-provided workspace bounds
        self.BUF_END   = s["__CODE_RUN__"]
        self.BUF_FLOOR = s["__BUF_FLOOR__"]

        # From symtab.s — needed to verify define_ws_syms /
        # update_workend registered the workspace symbols correctly.
        self.sym_lookup = s["sym_lookup"]
        self.sym_clear  = s["sym_clear"]
        self.sym_name   = s["sym_name"]
        self.sym_val    = s["sym_val"]
        self.sym_wide   = s["sym_wide"]
        self._st_heap   = s["_st_heap"]   # ZP — symtab heap pointer

        # From strings.s — workspace symbol-name pointers used by
        # define_ws_syms / update_workend.
        self.s_workstart = s["s_workstart"]
        self.s_workend   = s["s_workend"]

    def load_into(self, memory):
        self._bundle.load_into(memory)


@pytest.fixture(scope="session")
def gb_syms():
    """Session-scoped gap_buffer test binary + symbol addresses."""
    return GapBufferSymbols()


# ── C64Emu-based fixtures ──────────────────────────────────────────────────
#
# These fixtures load the 6510 PRG into C64Emu and provide symbol
# resolution via the .map/.lbl file.  Two profiles are available:
#
#   cse_prg         — debug build (full .lbl with all symbols)
#   cse_release_prg — release build (for E2E integration tests)
#
# Most tests should use cse_prg (debug).  The richer symbol table
# (~2040 symbols vs ~410) makes debugging test failures much easier.

import subprocess

# Debug 6510 PRG, the default build (default for most tests)
_DBG_PRG = ROOT / "build" / "debug" / "6510" / "cse.prg"
_DBG_MAP = ROOT / "build" / "debug" / "6510" / "cse.map"

# Release 6510 PRG (for E2E integration tests)
_REL_PRG = ROOT / "build" / "release" / "6510" / "cse.prg"
_REL_MAP = ROOT / "build" / "release" / "6510" / "cse.map"


# Profiles brought up to date in this session.  `make` is incremental
# (object prerequisites include every `.include`d file, build_system.md
# § Main build pipeline), so running it once per session costs ~0.2 s
# when nothing changed and rebuilds exactly what a changed source
# touched — a test never runs against a PRG older than its sources.
_MADE = set()


def _make(profile, platform="c64"):
    """Run `make <profile> PLATFORM=<platform>` once per session
    (unconditionally: an existing PRG may be stale)."""
    if (platform, profile) not in _MADE:
        subprocess.run(["make", profile, f"PLATFORM={platform}"], cwd=ROOT,
                       check=True, capture_output=True)
        _MADE.add((platform, profile))


def _ensure_debug_built():
    """Bring the debug PRGs up to date."""
    _make("debug")


def _ensure_release_built():
    """Bring the release PRGs up to date."""
    _make("release")


@pytest.fixture(scope="session")
def cse_prg():
    """Session-scoped: debug 6510 PRG — used by most C64Emu tests."""
    _ensure_debug_built()
    return _DBG_PRG, _DBG_MAP


@pytest.fixture(scope="session")
def cse_release_prg():
    """Session-scoped: release 6510 PRG — for E2E integration tests."""
    _ensure_release_built()
    return _REL_PRG, _REL_MAP


# Per-CPU-build PRG fixture for multi-CPU integration-test parity
# (testing.md Principle 18).  Yields the (prg, map) tuple for each C64
# build in turn — pytest expands a consuming test 2× under the parameter
# id "6510" / "6502".  Reuses `make debug`'s output.
#
# Use this for COARSE smoke checks of the boot path on each build
# (e.g. "cold init reaches main_loop_top").  Detailed per-target
# contract assertions stay on the canonical `cse_prg` fixture (the 6510
# build) — see Principle 18 for the division of labour.

_PER_CPU_PRG = {
    "6510": (_DBG_PRG, _DBG_MAP),
    "6502": (ROOT / "build" / "debug" / "6502" / "cse-6502.prg",
             ROOT / "build" / "debug" / "6502" / "cse.map"),
}


def _ensure_all_debug_built():
    """Bring both debug C64 PRGs up to date (one `make debug`)."""
    _make("debug")


@pytest.fixture(scope="session", params=["6510", "6502"])
def cse_prg_per_cpu(request):
    """Session-scoped: yields each C64 debug PRG in turn.
    Pytest parametrises the consuming test once per build."""
    _ensure_all_debug_built()
    return _PER_CPU_PRG[request.param]


# ── The m65 PRG (testing.md § The m65 PRG on M65Emu, *Fixtures*) ──────────
# `make debug PLATFORM=m65` / `make release PLATFORM=m65`, once per
# session, as the C64 fixtures.

_M65_DIR = {p: ROOT / "build" / p / "m65" for p in ("debug", "release")}


def _m65_prg(profile):
    _make(profile, "m65")
    return _M65_DIR[profile] / "cse-m65.prg", _M65_DIR[profile] / "cse.map"


@pytest.fixture(scope="session")
def cse_m65_prg():
    """Session-scoped: the debug m65 PRG (prg, map), full labels."""
    return _m65_prg("debug")


@pytest.fixture(scope="session")
def cse_m65_release_prg():
    """Session-scoped: the release m65 PRG (prg, map)."""
    return _m65_prg("release")


# ── M65Emu's post-boot snapshots, one per ROM ─────────────────────────────
# testing.md § The m65 PRG on M65Emu, *ROMs*: a test taking
# `m65_snapshot` runs on the newest snapshot under build/m65_state/; one
# taking `m65_snapshot_each` runs once per snapshot (ids: the ROM
# versions), for what differs between ROM versions.  Both are skipped,
# with the command that records one, when there is none.

from m65emu.harness import CAPTURE, SnapshotMissing, load_snapshot, snapshot_dirs  # noqa: E402

_M65_SNAPSHOTS = snapshot_dirs()
_M65_LOADED = {}


def _m65_load(d):
    if d is None:
        pytest.skip(f"no M65Emu post-boot snapshot in build/m65_state/; run: {CAPTURE}")
    if d not in _M65_LOADED:
        try:
            _M65_LOADED[d] = load_snapshot(d)
        except SnapshotMissing as e:
            pytest.skip(str(e))
    return _M65_LOADED[d]


@pytest.fixture(scope="session")
def m65_snapshot():
    """The newest ROM's snapshot."""
    return _m65_load(_M65_SNAPSHOTS[-1] if _M65_SNAPSHOTS else None)


@pytest.fixture(scope="session",
                params=_M65_SNAPSHOTS or [None],
                ids=[d.name for d in _M65_SNAPSHOTS] or ["no-snapshot"])
def m65_snapshot_each(request):
    """Every ROM's snapshot in turn."""
    return _m65_load(request.param)
