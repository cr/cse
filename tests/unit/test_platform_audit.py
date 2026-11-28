"""test_platform_audit.py — the platform layer's gates.

Owner: doc/platform_layer.md

Contract source: [platform_layer.md § Gates](../../doc/platform_layer.md#gates).

Tier U, static.
"""

import importlib.util as _ilu
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]


# ── the literal audit (platform_layer.md § The rule) ──

_spec = _ilu.spec_from_file_location(
    "audit_platform_literals", ROOT / "dev" / "audit_platform_literals.py")
AUDIT = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(AUDIT)


def test_no_platform_literal_outside_the_seams():
    """No ROM address, KERNAL cell, I/O register, screen base or BASIC
    address outside platform.inc and the `.ifdef PLATFORM_*` blocks."""
    assert AUDIT.counts() == {}


def _audit_source(tmp_path, name, text):
    (tmp_path / name).write_text(text)
    return [(cls, n) for n, cls, _ in AUDIT.sites(tmp_path / name)]


@pytest.mark.parametrize("text,site", [
    ("        jsr $FFD2\n", ("rom", 1)),
    ("        sta $D020\n", ("io", 1)),
    ("        lda $C6\n", ("zpcell", 1)),
    (".ifdef DEBUG\n        sta $D020\n.endif\n", ("io", 2)),   # no shelter
])
def test_audit_flags_a_platform_literal(tmp_path, text, site):
    assert _audit_source(tmp_path, "m.s", text) == [site]


@pytest.mark.parametrize("text", [
    "        lda #$C6\n",                       # an immediate value
    "        nop                     ; jsr $FFD2\n",  # a comment
    ".ifdef PLATFORM_C64\n        jsr $FFD2\n.endif\n",
])
def test_audit_passes_what_is_not_a_platform_literal(tmp_path, text):
    assert _audit_source(tmp_path, "m.s", text) == []


# ── the base-page check (platform_layer.md § Base page) ──

def test_no_base_page_symbol_in_an_absolute_mode():
    """An absolute-mode access to a CSE base-page symbol, or a pointer
    to one, is written BP_ABS(sym) — on m65 CSE's zero page is the
    page CSE_BP, which a bare `$00xx` misses."""
    assert AUDIT.base_page_count() == {}


@pytest.mark.parametrize("line,flagged", [
    ("        sta bp_buf,y", True),
    ("        sta alias,y", True),            # an alias of a base-page symbol
    ("        sta BP_ABS(bp_buf),y", False),
    ("        lda bp_buf,x", False),           # zero-page,x
])
def test_base_page_check(tmp_path, line, flagged):
    (tmp_path / "zp.s").write_text(
        "        .exportzp bp_ptr, bp_buf\n")
    (tmp_path / "m.s").write_text("alias = bp_buf\n" + line + "\n")
    names = AUDIT.base_page_symbols(tmp_path)
    assert bool(AUDIT.base_page_sites(tmp_path / "m.s", names)) == flagged


# ── the stack-top check (platform_layer.md § Stack) ──

def test_no_literal_stack_top():
    """A stack reset and `reg_sp`'s seeds use STACK_TOP — `$F1` on m65,
    where a literal `$FF` would hand the program the wrong SP."""
    assert AUDIT.stack_top_count() == {}


@pytest.mark.parametrize("text,flagged", [
    ("        ldx #$FF\n        txs\n", True),
    ("        lda #$FF\n        sta reg_sp\n", True),
    ("        ldx #STACK_TOP\n        txs\n", False),
])
def test_stack_top_check(tmp_path, text, flagged):
    (tmp_path / "m.s").write_text(text)
    assert bool(AUDIT.stack_top_sites(tmp_path / "m.s")) == flagged


# ── the raw-byte audit (platform_layer.md § Raw-byte instructions) ──

def test_no_raw_45gs02_opcode_outside_m45_ops():
    """Every `.byte` in an opcode position starts with a literal 6502
    opcode; 45GS02-only instructions come from src/m45_ops.inc."""
    assert AUDIT.raw_byte_count() == {}


@pytest.mark.parametrize("text,flagged", [
    ("        lda #1\n        .byte $5C\n", True),          # MAP
    ("        lda #1\n        .byte $2C       ; BIT skip\n", False),
    ("        rts\ntbl:    .byte $5C, $D2\n", False),       # data
    ("        bne @x\n        .byte $D2\n", True),          # a branch falls through
    ("        brk\n        .byte $42       ; signature\n", False),
])
def test_raw_byte_audit(tmp_path, text, flagged):
    (tmp_path / "m.s").write_text(text)
    assert bool(AUDIT.raw_byte_sites(tmp_path / "m.s")) == flagged


# ── the KERNAL-call check (platform_layer.md § KERNAL calls) ──

def test_no_bare_kernal_call():
    """Every call of a KERNAL jump-table entry is a KCALL / KJMP; a bare
    `jsr` would run the entry with B = CSE_BP on m65.  loader.s, whose
    bodies run before CSE's base page exists, is exempt."""
    assert AUDIT.kernal_call_count() == {}


def test_kernal_call_check(tmp_path):
    (tmp_path / "platform.inc").write_text(
        "CHROUT          = $FFD2         ; c\n"
        "KERNAL_JUMP_PAGE = $FF00\n"
        "VIC_BRD         = $D020\n")
    assert AUDIT.kernal_entries(tmp_path) == {"CHROUT"}
    (tmp_path / "m.s").write_text(
        "        jsr CHROUT\n"
        "@l:     jmp CHROUT      ; c\n"
        "        KCALL CHROUT\n"
        "        jsr chrout_wrapper\n"
        "        jsr VIC_BRD\n"
        "        lda KERNAL_JUMP_PAGE,x\n")
    (tmp_path / "loader.s").write_text("        jsr CHROUT\n")
    assert [n for n, _ in AUDIT.kernal_call_sites(tmp_path / "m.s", {"CHROUT"})] == [1, 2]
    assert AUDIT.kernal_call_count(tmp_path) == {"m.s": 2}


def _m65_thunk_importers(map_path):
    """{thunk: [importing modules]} from an ld65 map's imports list: the
    kc_<entry> symbols kc_thunks.o exports that a module imports."""
    text = map_path.read_text()
    out, cur = {}, None
    for line in text[text.index("Imports list:"):].splitlines()[1:]:
        m = re.match(r"^(\S+) \((\S+)\):$", line)
        if m:
            cur = m.group(1) if m.group(2) == "kc_thunks.o" else None
            if cur:
                out[cur] = []
        elif cur and line.startswith(" ") and line.strip():
            out[cur].append(line.split()[0])
    return out


def test_m65_every_kernal_thunk_is_called(cse_m65_release_prg):
    """platform_layer.md § KERNAL calls: kc_thunks.s has one thunk per
    entry the m65 build calls — a missing one fails the link, an unused
    one (9 bytes) fails here."""
    _, map_path = cse_m65_release_prg
    thunks = ["kc_" + e for e in re.findall(
        r"^\s*KC_THUNK\s+(\w+)", (ROOT / "src" / "kc_thunks.s").read_text(), re.M)]
    importers = _m65_thunk_importers(map_path)
    assert len(thunks) == len(set(thunks))
    assert sorted(n for n in thunks if not importers.get(n)) == []
    assert sorted(importers) == sorted(thunks)

# ── the m65 base page (zp.md § The m65 base page) ──

def _stub_page_offset():
    """The resident stub's first byte in CSE's page: platform.inc's
    STUB_BASE, low byte."""
    text = (ROOT / "src" / "platform.inc").read_text()
    return int(re.search(r"^STUB_BASE\s*=\s*\$([0-9A-Fa-f]+)", text, re.M).group(1), 16) & 0xFF


def _m65_exports(map_path):
    """{symbol: (value, type)} from an ld65 map's exports list."""
    out = {}
    for line in map_path.read_text().splitlines():
        for name, value, kind in re.findall(r"(\S+)\s+([0-9A-F]{6})\s+(\w+)", line):
            out[name] = (int(value, 16), kind)
    return out


def test_m65_base_page_has_3_free_bytes(cse_m65_release_prg):
    """zp.md § The m65 base page: at least 3 bytes free between the
    last base-page cell and the stub (15 before the terminal's colour,
    _io_col and io_colour, took five; 10 before the stub grew down by
    four for its VIC-IV knock, 6 before three for its miss marker, 5
    after the C64's $3F-$40 hole left the page, 3 since the stub keeps
    its entry index in `stub_x` instead of on the stack)."""
    _, map_path = cse_m65_release_prg
    last = _m65_exports(map_path)["__ZP_LAST__"][0]
    assert _stub_page_offset() - last >= 3, f"__ZP_LAST__ = ${last:02X}"


# ── the border's code below $A000 (build_system.md § Main build) ─────

BORDER_SYMBOLS = ("cse_brk_handler", "cse_nmi_handler", "handler_finalize",
                  "cse_brk_handler_early", "bank_out_stub", "save_userland_state",
                  "return_to_userland", "restore_userland_state", "brk_stub",
                  "save_userland_zp", "restore_kernel_zp", "save_kernel_zp",
                  "restore_userland_zp")


def test_c64_border_code_lies_below_basic_rom(cse_prg_per_cpu):
    """userland_contract.md § 5.3: every routine that runs while the
    program's $01 is live is in the BORDER segment, which the linker
    places first in the runtime and asserts below $A000; here each one
    is checked against the map on both C64 builds."""
    _, map_path = cse_prg_per_cpu
    exports = {}
    for line in pathlib.Path(map_path).read_text().splitlines():
        parts = line.split()
        for k in range(0, len(parts) - 2, 3):
            if parts[k + 2] in ("RLA", "RLZ"):
                exports.setdefault(parts[k], int(parts[k + 1], 16))
    lbl = {}
    for line in pathlib.Path(map_path).with_suffix(".lbl").read_text().splitlines():
        p = line.split()
        if len(p) == 3:
            lbl.setdefault(p[2][1:], int(p[1], 16))
    high = {n: a for n in BORDER_SYMBOLS
            if (a := lbl.get(n, exports.get(n))) is None or not 0x8000 <= a < 0xA000}
    assert not high, {n: (f"${a:04X}" if a else None) for n, a in high.items()}
