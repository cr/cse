"""test_addr_mode.py — Tier-U unit tests for addr_mode.s.

Owner: doc/modules/addr_mode.md

Contract source: [doc/modules/addr_mode.md](../../doc/modules/addr_mode.md).

  mode_parse — test_parse_ok: one case per mode it returns (IMP, ACC,
               IMM, ZP, ZPX, ZPY, ABS, ABX, ABY, IND, INX, INY, ZPI, AIX,
               ZPREL; a branch target comes back as ZP/ABS, never REL),
               each operand spelling family once (blanks inside and
               around, `$A0` and `$09` as blanks, the digit width) and
               expression operands — the spellings the instruction-set
               sweep (test_dasm) does not repeat per mnemonic;
               test_parse_error; TestModeParseStopContract (where it
               stops).  asm_skip_ws is exercised through every blank case.

Each test calls mode_parse with an argument string and reads
  X           = mode index (0=IMP .. 15=ZPREL)
  asm_opr[0]  = first / lo operand byte
  asm_opr[1]  = second / hi operand byte (ZPREL: asm_opr is the branch
                target, both bytes)

Bundle: asm_core (`asm_syms`, the CMOS mode).
"""

import pytest

# ── PETSCII encoder ──────────────────────────────────────────────────────────
# PETSCII uppercase A-Z = $41-$5A (same as ASCII uppercase).
# Digits 0-9 = $30-$39, punctuation: same as ASCII.

def sc(s: str) -> bytes:
    """Encode an ASCII argument string to PETSCII + NUL terminator.

    Uppercase ASCII maps directly to PETSCII uppercase ($41-$5A).
    """
    out = []
    for c in s:
        out.append(ord(c))   # ASCII uppercase = PETSCII uppercase
    out.append(0x00)
    return bytes(out)


# ── Mode index constants (mirror addr_mode.s) ─────────────────────────────────
IMP   = 0
ACC   = 1
IMM   = 2
ZP    = 3
ZPX   = 4
ZPY   = 5
ABS   = 6
ABX   = 7
ABY   = 8
IND   = 9
INX   = 10
INY   = 11
REL   = 12   # never returned: a branch target parses as ZP/ABS
ZPI   = 13
AIX   = 14
ZPREL = 15


# ── Test vectors: (arg_string, mode, opr0, opr1) ─────────────────────────────
CASES = [
    ("",               IMP,   0x00, 0x00),
    ("; comment",      IMP,   0x00, 0x00),
    ("A",              ACC,   0x00, 0x00),
    ("A ; comment",    ACC,   0x00, 0x00),
    (" A",             ACC,   0x00, 0x00),  # relative to the operand start
    ("A\r",            ACC,   0x00, 0x00),
    ("#$42",           IMM,   0x42, 0x00),
    ("# $A0",          IMM,   0xA0, 0x00),  # a blank after '#'
    ("$42",            ZP,    0x42, 0x00),
    ("$42 , X",        ZPX,   0x42, 0x00),  # blanks around ','
    ("$42,Y",          ZPY,   0x42, 0x00),
    ("$1234",          ABS,   0x34, 0x12),
    ("$00FF",          ABS,   0xFF, 0x00),  # four digits: ABS, whatever the value
    ("$1234,X",        ABX,   0x34, 0x12),
    ("$1234,Y",        ABY,   0x34, 0x12),
    ("( $1234 )",      IND,   0x34, 0x12),  # blanks inside the parens
    ("( $1234 , X )",  AIX,   0x34, 0x12),
    ("( $42 , X )",    INX,   0x42, 0x00),
    ("( $42 ) , Y",    INY,   0x42, 0x00),
    ("( $42 )",        ZPI,   0x42, 0x00),
    ("$FF,$1280",      ZPREL, 0x80, 0x12),
    ("$00, $0003",     ZPREL, 0x03, 0x00),  # a blank after ','
    # $A0 (SHIFT+SPACE, the tab) and the MEGA65's TAB $09 are blanks as a space is
    ("\xa0A",          ACC,   0x00, 0x00),
    ("\xa0$1234\xa0,\xa0X", ABX, 0x34, 0x12),
    ("(\xa0$42\xa0),\xa0Y", INY, 0x42, 0x00),
    ("(\x09$42\x09),\x09Y", INY, 0x42, 0x00),
    # expression operands (expr_eval)
    ("#42",            IMM,   0x2A, 0x00),
    ("#%11111111",     IMM,   0xFF, 0x00),
    ("$40+2,X",        ZPX,   0x42, 0x00),
    ("$C000+$20",      ABS,   0x20, 0xC0),
    ("($40+2),Y",      INY,   0x42, 0x00),
]

ERROR_CASES = [
    "(",           # '(' not followed by a valid expression
    "($42,Z)",     # unknown register
    "$42,Z",       # unknown register
    "$GG",         # bad hex digit
    "// comment",  # // is no comment (assembler_syntax.md): no operand
    # `;` is the only comment marker (assembler_syntax.md; addr_mode.md § Design): `#` is
    # the IMM prefix and nothing else
    "#",           # IMM without a value
    "#$10 #c",     # after a complete operand
    "$42,X #c",
    "($42),Y #c",
    "$42 #c",
    "A #c",        # after a bare A
]


# ── CPU runner ────────────────────────────────────────────────────────────────
_TEST_BUF = 0x3000   # scratch address for encoded argument strings
_MAX_STEPS = 20_000  # safety limit


def _run(asm_syms, arg: str):
    """Call mode_parse with `arg`.  Return (mode, opr0, opr1) on clean
    exit (the mode from X); raise SyntaxError when the assembler's error
    path fires."""
    mode, opr0, opr1, _effective_off = _run_full(asm_syms, arg)
    return (mode, opr0, opr1)


def _run_full(asm_syms, arg: str):
    """Like _run but also returns the combined (asm_ptr + Y) effective
    stopping offset from the start of the input buffer."""
    from conftest import make_cpu, push_rts_sentinel, step_until_any_pc

    cpu, mem = make_cpu(asm_syms)

    for i, b in enumerate(sc(arg)):
        mem[_TEST_BUF + i] = b
    mem[asm_syms.asm_ptr]     = _TEST_BUF & 0xFF
    mem[asm_syms.asm_ptr + 1] = (_TEST_BUF >> 8) & 0xFF
    mem[asm_syms.asm_pass]    = 1   # undefined symbols → error, not fwd ref

    sentinel = push_rts_sentinel(cpu, sentinel=0xFFFF)
    targets = (sentinel, asm_syms.asm_syntax_error, asm_syms.asm_expr_error)

    cpu.pc = asm_syms.mode_parse
    cpu.y  = 0
    hit = step_until_any_pc(cpu, targets, max_steps=_MAX_STEPS, what=repr(arg))

    if hit == sentinel:
        final_ptr = (mem[asm_syms.asm_ptr] |
                     (mem[asm_syms.asm_ptr + 1] << 8))
        effective_off = (final_ptr - _TEST_BUF) + cpu.y
        return (cpu.x, mem[asm_syms.asm_opr], mem[asm_syms.asm_opr + 1],
                effective_off)
    raise SyntaxError(f"{'asm_syntax_error' if hit == asm_syms.asm_syntax_error else 'asm_expr_error'} reached for {arg!r}")


# ── Tests ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("arg,mode,opr0,opr1", CASES,
                         ids=[c[0] or "(empty)" for c in CASES])
def test_parse_ok(asm_syms, arg, mode, opr0, opr1):
    got_mode, got_opr0, got_opr1 = _run(asm_syms, arg)
    assert got_mode == mode,  f"mode (X): got {got_mode}, expected {mode}"
    assert got_opr0 == opr0,  f"opr[0]: got ${got_opr0:02X}, expected ${opr0:02X}"
    assert got_opr1 == opr1,  f"opr[1]: got ${got_opr1:02X}, expected ${opr1:02X}"


@pytest.mark.parametrize("arg", ERROR_CASES, ids=ERROR_CASES)
def test_parse_error(asm_syms, arg):
    with pytest.raises(SyntaxError):
        _run(asm_syms, arg)


# ─── mode_parse partial-result (stopping-position) contract ─────────────────

class TestModeParseStopContract:
    """mode_parse is a partial-result function per Principle 13: its
    success value depends on the combined position `asm_ptr + Y` at
    return, in addition to (mode, byte_count, operand_bytes).  This
    class pins the stopping-position contract.

    Documented in [addr_mode.md § mode_parse](../../doc/modules/addr_mode.md).

    The effective stop position points at the first byte BEYOND the
    recognised operand: NUL (end of input), ';' (comment start), or
    post-whitespace NUL for the IMP-empty case.  asm_line uses this
    to recognise end-of-instruction.
    """

    # (arg, expected_mode, expected_effective_offset, note)
    STOP_CASES = [
        ("",               IMP,    0, "empty → stop at NUL"),
        ("   ",            IMP,    3, "blanks only → past them, at NUL"),
        ("$42 ; comment",  ZP,     4, "ZP + comment → stop at ';'"),
        ("$1234,X",        ABX,    7, "ABX → past ',X' to NUL"),
        ("($42,X)",        INX,    7, "INX → past ')' to NUL"),
        ("$42,$10",        ZPREL,  7, "ZPREL → past 2nd operand to NUL"),
    ]

    @pytest.mark.parametrize("arg,mode,effective_off,note", STOP_CASES,
                             ids=[c[3] for c in STOP_CASES])
    def test_stop_position(self, asm_syms, arg, mode, effective_off, note):
        """The effective stop position (asm_ptr + Y) must land on the
        first byte beyond the operand: NUL, ';', or post-leading-ws NUL."""
        got_mode, _o0, _o1, got_off = _run_full(asm_syms, arg)
        assert got_mode == mode, \
            f"{note}: mode got {got_mode}, expected {mode}"
        assert got_off == effective_off, \
            f"{note}: effective stop offset got {got_off}, expected {effective_off}"
