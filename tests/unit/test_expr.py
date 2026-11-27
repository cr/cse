"""test_expr.py — Tier-U unit tests for expr.s.

Owner: doc/modules/expr.md

Contract source: [doc/modules/expr.md](../../doc/modules/expr.md).

Coverage of the documented contract
-----------------------------------
  expr_eval          — test_positive (per family its boundary: hex
                        widths, quoted characters, decimal, binary, width
                        propagation, `<` `>`, parens, `*`, labels, each
                        operator once, shifts, precedence) + test_negative
                        (one per error code, the quoted-character limits,
                        errors under a unary) + test_negative_any;
                        TestNestingDepth, TestStopContract,
                        TestUndefinedParsesOn
  expr_eval banking  — TestExprEvalBankContract: $01 bit 1 set and I
                        clear on return (a plain value; a lookup that
                        misses, the error exit)
  expr_error_str     — TestExprErrorStr: codes 2..6 distinct and
                        NUL-terminated; out-of-range (≥7) clamps to slot 0

test_expr_m65.py imports POSITIVE / NEGATIVE / NEGATIVE_ANY / SYMBOLS /
_petscii and the return codes.

Return codes (from expr.md):
  0 = RC_ZP         (valid, 8-bit / ZP-eligible)
  1 = RC_ABS        (valid, 16-bit / forced wide)
  2 = ERR_EXPECTED  (expected value)
  3 = ERR_OVERFLOW  (value too large)
  4 = ERR_PAREN     (mismatched parentheses)
  5 = ERR_UNDEFINED (undefined symbol)
  6 = ERR_DIVZERO   (division by zero)

Width rule: 3+ hex digits force ABS. Labels inherit width from definition.
< and > at expression start force ZP. Result > $FF forces ABS.

Symbol fixture (used by label-resolution tests):
  zero=$0000(zp), one=$0001(zp), page=$0100(abs), screen=$0400(abs),
  start=$0800(abs), table=$C000(abs), top=$FFFF(abs),
  loval=$0042(zp), zpaddr=$0042(abs — defined as $0042 with 4 digits),
  port=$D020(abs).

Bundle: asm_core (expr.s + symtab.s + mem.s + rest of asm pipeline).
"""

import pytest

_STR_BUF  = 0x1000   # must be above BSS end (sym_table ~768B + other)
_NAME_BUF = 0x1100
_RETURN   = 0x0F00

# Return codes (must match expr.s)
RC_ZP        = 0   # valid, 8-bit / ZP-eligible
RC_ABS       = 1   # valid, 16-bit / force ABS
ERR_EXPECTED = 2   # expected value
ERR_OVERFLOW = 3   # value too large
ERR_PAREN    = 4   # mismatched parens
ERR_UNDEFINED = 5  # undefined symbol
ERR_DIVZERO  = 6   # division by zero

# Symbols: (value, wide_flag)
# loval is defined with 2-digit hex ($42) → ZP
# zpaddr is defined with 4-digit hex ($0042) → ABS (same value, different width)
SYMBOLS = {
    "zero":    (0x0000, 0),  # $00 → ZP
    "one":     (0x0001, 0),  # $01 → ZP
    "page":    (0x0100, 1),  # $0100 → ABS
    "screen":  (0x0400, 1),  # $0400 → ABS
    "start":   (0x0800, 1),  # $0800 → ABS
    "table":   (0xC000, 1),  # $c000 → ABS
    "top":     (0xFFFF, 1),  # $ffff → ABS
    "loval":  (0x0042, 0),  # $42 → ZP
    "zpaddr": (0x0042, 1),  # $0042 → ABS (forced wide by 4-digit definition)
    "port":    (0xD020, 1),  # $d020 → ABS
}

# ═══════════════════════════════════════════════════════════════════
# (expression, expected_value, expected_rc, needs_symbols, pc, purpose)
#   rc: RC_ZP=0, RC_ABS=1
# ═══════════════════════════════════════════════════════════════════
POSITIVE = [
    # ── hex: width from digit count ──────────────────────────────
    ("$f",              0x000F, RC_ZP,  False, 0x1000, "hex 1 digit → ZP"),
    ("$ff",             0x00FF, RC_ZP,  False, 0x1000, "hex 2 digits → ZP"),
    ("$042",            0x0042, RC_ABS, False, 0x1000, "hex 3 digits → ABS (forced)"),
    ("$0042",           0x0042, RC_ABS, False, 0x1000, "hex 4 digits ≤$FF → ABS (forced)"),
    ("$ffff",           0xFFFF, RC_ABS, False, 0x1000, "hex 4 digits max → ABS"),
    # ── quoted characters (assembler_syntax.md § Numeric formats) ──
    ('"a"',             0x0041, RC_ZP,  False, 0x1000, "one char: its PETSCII → ZP"),
    ('"A"',             0x00C1, RC_ZP,  False, 0x1000, "one shifted char: $c1"),
    ('"""',             0x0022, RC_ZP,  False, 0x1000, "one char: the quote itself"),
    ('"ab"',            0x4241, RC_ABS, False, 0x1000, "two chars: the first the low byte → ABS"),
    # ── leading blanks: space, $A0, the MEGA65's TAB $09 ─────────
    ("  $42",           0x0042, RC_ZP,  False, 0x1000, "hex leading spaces → ZP"),
    ("\xa0$42",          0x0042, RC_ZP,  False, 0x1000, "hex leading $A0 → ZP"),
    ("\x09$42",          0x0042, RC_ZP,  False, 0x1000, "hex leading $09 → ZP"),
    # ── decimal / binary: width from value ───────────────────────
    ("255",             255,    RC_ZP,  False, 0x1000, "decimal 255 → ZP"),
    ("256",             256,    RC_ABS, False, 0x1000, "decimal 256 → ABS"),
    ("65535",           65535,  RC_ABS, False, 0x1000, "decimal max → ABS"),
    ("%11111111",       0xFF,   RC_ZP,  False, 0x1000, "binary $FF → ZP"),
    ("%100000000",      0x100,  RC_ABS, False, 0x1000, "binary 9-bit → ABS"),
    # ── arithmetic: wide propagates ──────────────────────────────
    ("$10+$20",         0x0030, RC_ZP,  False, 0x1000, "ZP + ZP → ZP"),
    ("$ff+1",           0x0100, RC_ABS, False, 0x1000, "ZP+ZP but result>$FF → ABS"),
    ("$100-$10-$1",     0x00EF, RC_ABS, False, 0x1000, "ABS chain result ≤$FF → still ABS"),
    ("$ffff+1",         0x0000, RC_ABS, False, 0x1000, "16-bit wrap → ABS"),
    ("0-1",             0xFFFF, RC_ABS, False, 0x1000, "underflow → ABS"),
    ("$10 + $20",       0x0030, RC_ZP,  False, 0x1000, "spaces around + → ZP"),
    # ── lo/hi: always ZP; parentheses inherit width ──────────────
    ("<$1234",          0x0034, RC_ZP,  False, 0x1000, "lo byte → ZP"),
    (">$1234",          0x0012, RC_ZP,  False, 0x1000, "hi byte → ZP"),
    ("($0100-$10)+$5",  0x00F5, RC_ABS, False, 0x1000, "parens ABS+ZP → ABS"),
    # ── program counter: width from PC value ─────────────────────
    ("*",               0x1000, RC_ABS, False, 0x1000, "star $1000 → ABS"),
    ("*",               0x0042, RC_ZP,  False, 0x0042, "star $42 → ZP"),
    # ── labels: inherit width; shifted PETSCII folds ─────────────
    ("loval",           0x0042, RC_ZP,  True, 0x1000, "label ZP → ZP"),
    ("zpaddr",          0x0042, RC_ABS, True, 0x1000, "label forced ABS → ABS"),
    ("start+$10",       0x0810, RC_ABS, True, 0x1000, "ABS label + ZP → ABS"),
    ("START",           0x0800, RC_ABS, True, 0x1000, "uppercase first char → fold"),
    # ── each operator once (£ = OR, ^ = XOR/↑, & = AND, ! = NOT) ─
    ("3*4",             12,     RC_ZP,  False, 0x1000, "3*4 = 12"),
    ("$100/4",          0x0040, RC_ABS, False, 0x1000, "$100/4 = $40"),
    ("1<<4",            0x0010, RC_ZP,  False, 0x1000, "1<<4 = $10"),
    ("$8000>>8",        0x0080, RC_ABS, False, 0x1000, "$8000>>8 = $80"),
    ("$ff&$0f",         0x000F, RC_ZP,  False, 0x1000, "AND ZP"),
    ("$f0\\$0f",         0x00FF, RC_ZP,  False, 0x1000, "OR ZP"),
    ("$ff^$0f",         0x00F0, RC_ZP,  False, 0x1000, "XOR ZP"),
    ("!$ff",            0xFF00, RC_ABS, False, 0x1000, "NOT $FF → $FF00"),
    ("-1",              0xFFFF, RC_ABS, False, 0x1000, "negate 1 → $FFFF"),
    ("-$ffff",          0x0001, RC_ABS, False, 0x1000, "negate $FFFF → 1 (still ABS)"),
    # ── shift counts use all 16 bits; 16 or more → 0 ─────────────
    ("1<<16",           0x0000, RC_ZP,  False, 0x1000, "shl by 16 → 0"),
    ("$ffff>>16",       0x0000, RC_ABS, False, 0x1000, "shr by 16 → 0"),
    ("1<<256",          0x0000, RC_ABS, False, 0x1000, "shl by 256 → 0"),
    # ── precedence: mul/div/shift over +/-, boolean loosest ──────
    ("2+3*4",           14,     RC_ZP,  False, 0x1000, "2+(3*4) = 14 not (2+3)*4=20"),
    ("1<<4+1",          17,     RC_ZP,  False, 0x1000, "(1<<4)+1 = 17"),
    ("$ff&$0f+$10",     0x001F, RC_ZP,  False, 0x1000, "AND lower prec than +"),
    # ── the left operand's width survives a nested operator (stacked) ──
    ("$0000+(<$12+1)",  0x0013, RC_ABS, False, 0x1000, "wide left, nested < and +"),
    ("$0001*(1+(<$1234))", 0x0035, RC_ABS, False, 0x1000, "wide left, two levels"),
]

# ═══════════════════════════════════════════════════════════════════
# (expression, expected_error, needs_symbols, purpose)
# ═══════════════════════════════════════════════════════════════════

NEGATIVE = [
    ("",                ERR_EXPECTED,  False, "empty string"),
    ("$12345",          ERR_OVERFLOW,  False, "hex 5 digits"),
    ("65536",           ERR_OVERFLOW,  False, "decimal > 65535"),
    ("%11111111111111111", ERR_OVERFLOW, False, "binary 17 bits"),
    ("($10+$20",        ERR_PAREN,     False, "unclosed paren"),
    ("nosuch",          ERR_UNDEFINED, True,  "undefined label"),
    ("10/0",            ERR_DIVZERO,   False, "division by zero"),
    ('""',              ERR_EXPECTED,  False, "no char between the quotes"),
    ('"abc"',           ERR_EXPECTED,  False, "three chars"),
    ('"a',              ERR_EXPECTED,  False, "no closing quote"),
    ('"abcd"',          ERR_OVERFLOW,  False, "four chars: 32 bits, c64 values are 16"),
    # an error under a unary `-` / `!` propagates (it used to be cleared)
    ("-nosuch",         ERR_UNDEFINED, True,  "undefined under negate"),
    ("-(1",             ERR_PAREN,     False, "paren error under negate"),
]

NEGATIVE_ANY = [
    ("1 // c",  False, "// is no comment: the second / a divisor that is not one (assembler_syntax.md)"),
    ("$10++$20",        False, "double operator"),
]

# ═══════════════════════════════════════════════════════════════════
# Infrastructure
#
# expr_eval / sym_define / sym_clear are called directly through the
# asm_core `asm_syms` fixture — no separate binary, no per-entry
# trampolines, no stub.
# ═══════════════════════════════════════════════════════════════════

def _petscii(s):
    """Convert ASCII test string to PETSCII bytes.
    Operators: # ($23), & ($26), ^ ($5E=↑), ! ($21) are same in ASCII/PETSCII.
    << and >> use < ($3C) and > ($3E) which are also same."""
    SPECIAL = {'\\': 0x5C}  # backslash in test string → £ ($5C) in PETSCII
    out = []
    for c in s:
        if c in SPECIAL: out.append(SPECIAL[c])
        elif 'a' <= c <= 'z': out.append(ord(c) - ord('a') + 0x41)
        elif 'A' <= c <= 'Z': out.append(ord(c) - ord('A') + 0xC1)
        else: out.append(ord(c))
    out.append(0)
    return bytes(out)


from conftest import make_cpu, push_rts_sentinel, step_until_pc


def _call(mpu, mem, entry):
    """JSR-like: push sentinel to stack, set PC=entry, step to return."""
    push_rts_sentinel(mpu, sentinel=_RETURN)
    mpu.pc = entry
    step_until_pc(mpu, _RETURN, max_steps=100_000, what=f"call ${entry:04X}")


def _setup(asm_syms):
    """Fresh MPU with the asm_core bundle loaded."""
    return make_cpu(asm_syms)


def _define_symbols(asm_syms, mpu, mem):
    """Define all test symbols with their wide flags."""
    _call(mpu, mem, asm_syms.sym_clear)
    addr = _NAME_BUF
    for name, (value, wide) in SYMBOLS.items():
        enc = _petscii(name)
        for i, b in enumerate(enc): mem[addr+i] = b
        mem[asm_syms.sym_name]     = addr & 0xFF
        mem[asm_syms.sym_name + 1] = (addr >> 8) & 0xFF
        mem[asm_syms.sym_val]      = value & 0xFF
        mem[asm_syms.sym_val + 1]  = (value >> 8) & 0xFF
        mem[asm_syms.sym_wide]     = wide
        _call(mpu, mem, asm_syms.sym_define)
        addr += len(enc)


def _eval(asm_syms, mpu, mem, input_str, pc=0x1000):
    """Evaluate expression. Returns (rc, value).
    rc: 0=ZP, 1=ABS, 2+=error code."""
    enc = _petscii(input_str)
    for i, b in enumerate(enc): mem[_STR_BUF + i] = b
    mem[asm_syms.expr_ptr]     = _STR_BUF & 0xFF
    mem[asm_syms.expr_ptr + 1] = (_STR_BUF >> 8) & 0xFF
    mem[asm_syms.asm_pc]       = pc & 0xFF
    mem[asm_syms.asm_pc + 1]   = (pc >> 8) & 0xFF
    _call(mpu, mem, asm_syms.expr_eval)
    rc = mpu.a   # 0=ZP, 1=ABS, 2+=error
    val = mem[asm_syms.expr_val] | (mem[asm_syms.expr_val + 1] << 8)
    return rc, val

# ═══════════════════════════════════════════════════════════════════
# Parametrized tests
# ═══════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "input_str, expected, exp_rc, needs_sym, pc, purpose",
    POSITIVE,
    ids=[t[5] for t in POSITIVE],
)
def test_positive(asm_syms, input_str, expected, exp_rc, needs_sym, pc, purpose):
    mpu, mem = _setup(asm_syms)
    if needs_sym:
        _define_symbols(asm_syms, mpu, mem)
    rc, val = _eval(asm_syms, mpu, mem, input_str, pc=pc)
    assert rc <= 1, f"{purpose}: '{input_str}' should succeed, got error {rc}"
    assert val == expected, f"{purpose}: '{input_str}' expected ${expected:04X}, got ${val:04X}"
    assert rc == exp_rc, f"{purpose}: '{input_str}' expected rc={exp_rc} ({'ZP' if exp_rc==0 else 'ABS'}), got rc={rc}"


@pytest.mark.parametrize(
    "input_str, err_code, needs_sym, purpose",
    NEGATIVE,
    ids=[t[3] for t in NEGATIVE],
)
def test_negative(asm_syms, input_str, err_code, needs_sym, purpose):
    mpu, mem = _setup(asm_syms)
    if needs_sym:
        _define_symbols(asm_syms, mpu, mem)
    rc, _ = _eval(asm_syms, mpu, mem, input_str)
    assert rc >= 2, f"{purpose}: '{input_str}' should fail, got rc={rc}"
    assert rc == err_code, f"{purpose}: '{input_str}' expected err={err_code}, got err={rc}"


@pytest.mark.parametrize(
    "input_str, needs_sym, purpose",
    NEGATIVE_ANY,
    ids=[t[2] for t in NEGATIVE_ANY],
)
def test_negative_any(asm_syms, input_str, needs_sym, purpose):
    mpu, mem = _setup(asm_syms)
    if needs_sym:
        _define_symbols(asm_syms, mpu, mem)
    rc, _ = _eval(asm_syms, mpu, mem, input_str)
    assert rc >= 2, f"{purpose}: '{input_str}' should fail, got rc={rc}"


# ── Nesting depth (expr.md § Caveats) ───────────────────────────────────────
#
# At most EXPR_MAX_DEPTH = 10 nested factor levels — each `(` and each
# unary prefix `-` `!` `<` `>` is one level.  The eleventh returns
# ERR_OVERFLOW without recursing, so ~30 `(` no longer wrap the
# hardware stack.

class TestNestingDepth:

    def test_ten_levels_evaluate(self, asm_syms):
        mpu, mem = _setup(asm_syms)
        rc, _ = _eval(asm_syms, mpu, mem, "(" * 10 + "1" + ")" * 10)
        assert rc <= 1

    @pytest.mark.parametrize("opener", ["(", "-"])
    def test_eleven_levels_overflow(self, asm_syms, opener):
        mpu, mem = _setup(asm_syms)
        closer = ")" if opener == "(" else ""
        rc, _ = _eval(asm_syms, mpu, mem, opener * 11 + "1" + closer * 11)
        assert rc == ERR_OVERFLOW

    def test_mixed_prefixes_count_together(self, asm_syms):
        mpu, mem = _setup(asm_syms)
        rc, _ = _eval(asm_syms, mpu, mem, "<(" * 5 + "1" + ")" * 5)
        assert rc <= 1
        rc, _ = _eval(asm_syms, mpu, mem, "<(" * 5 + "-1" + ")" * 5)
        assert rc == ERR_OVERFLOW

    def test_deep_input_keeps_the_stack(self, asm_syms):
        """40 `(` stop at the limit: SP stays far above the page bottom."""
        mpu, mem = _setup(asm_syms)
        low = [0xFF]
        step = mpu.step
        def tracked():
            step()
            low[0] = min(low[0], mpu.sp)
        mpu.step = tracked
        rc, _ = _eval(asm_syms, mpu, mem, "(" * 40 + "1")
        assert rc == ERR_OVERFLOW
        assert low[0] > 0x80, f"expr used the stack down to ${low[0]:02X}"

    def test_depth_resets_between_calls(self, asm_syms):
        mpu, mem = _setup(asm_syms)
        _eval(asm_syms, mpu, mem, "(" * 11 + "1")
        rc, val = _eval(asm_syms, mpu, mem, "(" * 10 + "7" + ")" * 10)
        assert rc == 0 and val == 7


# ── expr_eval bank-state contract (expr.md § expr_eval banking) ────────────
#
# expr_eval owns its KERNAL banking — same wrapper as asm_line and
# dasm_insn: $01 bit 1 set (KERNAL banked back in) and I clear on return.

def _eval_with_bank_witness(asm_syms, mpu, mem, input_str, pc=0x1000):
    """Like _eval, but also captures $01 and the I flag at exit."""
    mem[0x01] = 0x37
    mpu.p &= ~0x04
    rc, val = _eval(asm_syms, mpu, mem, input_str, pc)
    return rc, val, mem[0x01], mpu.p


class TestExprEvalBankContract:
    """expr_eval must restore $01 bit 1 = 1 and clear I after every call."""

    def test_bank_restored_simple_zp(self, asm_syms):
        mpu, mem = _setup(asm_syms)
        rc, val, port01, p = _eval_with_bank_witness(asm_syms, mpu, mem, "$10")
        assert (rc, val, port01 & 0x02, p & 0x04) == (0, 0x10, 0x02, 0)

    def test_bank_restored_after_undefined_sym(self, asm_syms):
        """A sym_lookup miss (sym_lookup banks itself) and the error exit."""
        mpu, mem = _setup(asm_syms)
        _define_symbols(asm_syms, mpu, mem)
        rc, _, port01, p = _eval_with_bank_witness(asm_syms, mpu, mem, "no_such_label_xyz")
        assert (rc, port01 & 0x02, p & 0x04) == (ERR_UNDEFINED, 0x02, 0)


# ─── expr_error_str — error-message pointer accessor ────────────────────────
#
# expr_error_str returns A/X = pointer to the NUL-terminated error
# message matching last_err (set by the preceding expr_eval call).
# Out-of-range last_err values (≥7) clamp to slot 0.

def _run_error_str(asm_syms, last_err_value):
    """Set last_err, call expr_error_str; return (pointer A/X, memory)."""
    cpu, mem = make_cpu(asm_syms)
    mem[asm_syms.last_err] = last_err_value
    sentinel = push_rts_sentinel(cpu)
    cpu.pc = asm_syms.expr_error_str
    step_until_pc(cpu, sentinel, max_steps=100, what="expr_error_str")
    return cpu.a | cpu.x << 8, mem


class TestStopContract:
    """expr_eval is a partial-mode parser: on success it consumes as
    much of the input as forms a valid expression and leaves `expr_ptr`
    at the first unparsed byte.  This partial-mode contract is relied
    on by every assembler-operand caller (addr_mode, asm_src,
    try_expr) to parse prefixes like `$10,X` or `AAAA:`.

    Pinned by this test class so callers (and any future strict-mode
    wrapper) can reason about what the parser stops on.

    Added by Escape Analysis 2026-04-20 (`? 1x` silently accepted 1):
    the contract was implicit in expr.md § Caveats but had no
    executable witness.
    """

    # (input, expected_val, expected_ptr_offset, note)
    STOP_CASES = [
        ("1x",          0x0001, 1,  "decimal stops at non-digit"),
        ("$10gzz",      0x0010, 3,  "hex stops at non-hex-digit"),
        ("1,2",         0x0001, 1,  "comma is not an operator"),
        ("1  x",        0x0001, 3,  "inter-token blanks consumed; 'x' remains"),
        ("1 1",         0x0001, 2,  "second operand without operator stops there"),
        ("42)",         42,     2,  "unmatched ')' stops parsing"),
    ]

    @pytest.mark.parametrize("input_str,val,offset,note", STOP_CASES,
                             ids=[c[3] for c in STOP_CASES])
    def test_stop_position(self, asm_syms, input_str, val, offset, note):
        """expr_ptr points at the first unparsed byte after a successful
        partial parse.  The byte at that offset is either the offending
        non-operator character or the NUL terminator."""
        mpu, mem = _setup(asm_syms)
        rc, got_val = _eval(asm_syms, mpu, mem, input_str)
        assert rc <= 1, f"{note}: {input_str!r} should succeed, got rc={rc}"
        assert got_val == val, \
            f"{note}: {input_str!r} value ${got_val:04X}, expected ${val:04X}"
        final_ptr = (mem[asm_syms.expr_ptr] |
                     (mem[asm_syms.expr_ptr + 1] << 8))
        actual_offset = final_ptr - _STR_BUF
        assert actual_offset == offset, \
            f"{note}: {input_str!r} expr_ptr at offset {actual_offset}, " \
            f"expected {offset}"


class TestUndefinedParsesOn:
    """expr.md § Undefined symbols: an undefined symbol reads as 0 and
    the parse continues, so expr_ptr ends after the whole expression
    (pass 0 of the assembler relies on it to size `tbl+1`)."""

    # (input, expected_ptr_offset, expected rc)
    CASES = [
        ("nosuch+1,x",     8, ERR_UNDEFINED),
        ("(nosuch+1),y",  10, ERR_UNDEFINED),
    ]

    @pytest.mark.parametrize("text,offset,rc_want", CASES,
                             ids=[c[0] for c in CASES])
    def test_parse_continues(self, asm_syms, text, offset, rc_want):
        mpu, mem = _setup(asm_syms)
        _define_symbols(asm_syms, mpu, mem)
        rc, _ = _eval(asm_syms, mpu, mem, text)
        assert rc == rc_want
        ptr = mem[asm_syms.expr_ptr] | (mem[asm_syms.expr_ptr + 1] << 8)
        assert ptr - _STR_BUF == offset

    def test_hard_error_after_undefined_wins(self, asm_syms):
        mpu, mem = _setup(asm_syms)
        _define_symbols(asm_syms, mpu, mem)
        rc, _ = _eval(asm_syms, mpu, mem, "nosuch+(1")
        assert rc == ERR_PAREN

    def test_expr_fwd_flag(self, asm_syms):
        from conftest import SymbolTable, _AC
        fwd = SymbolTable(_AC[asm_syms.config].ensure().lbl)["expr_fwd"]
        mpu, mem = _setup(asm_syms)
        _define_symbols(asm_syms, mpu, mem)
        _eval(asm_syms, mpu, mem, "start+1")
        assert mem[fwd] == 0
        _eval(asm_syms, mpu, mem, "start+nosuch")
        assert mem[fwd] != 0


class TestExprErrorStr:
    """expr_error_str: returns A/X = pointer to err_str[last_err]."""

    def test_error_codes_return_distinct_nul_terminated_strings(self, asm_syms):
        """Each ERROR code (2..6) maps to its own message, NUL-terminated.
        Codes 0 (RC_ZP) and 1 (RC_ABS) are success returns."""
        ptrs = []
        for code in range(2, 7):   # ERR_EXPECTED .. ERR_DIVZERO
            ptr, mem = _run_error_str(asm_syms, code)
            assert 0 in mem[ptr:ptr + 64], f"code {code}: no NUL at ${ptr:04X}"
            ptrs.append(ptr)
        assert len(set(ptrs)) == 5, f"error-string pointers collide: {list(map(hex, ptrs))}"

    def test_out_of_range_clamps_to_zero(self, asm_syms):
        """last_err ≥ 7 clamps to slot 0 (doc § expr_error_str)."""
        assert _run_error_str(asm_syms, 0xFF)[0] == _run_error_str(asm_syms, 0)[0]
