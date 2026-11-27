"""test_asm_line.py — Tier-U unit tests for asm_line.s on the C64 sets.

Owner: doc/modules/asm_line.md

Contract source: [doc/modules/asm_line.md](../../doc/modules/asm_line.md),
[asm_err.md § Error categories](../../doc/modules/asm_err.md),
[addr_mode.md § ACC vs label disambiguation](../../doc/modules/addr_mode.md).

That every row of every C64 view assembles to its bytes is test_dasm's
instruction-set sweep (each listing assembled again); the operand
spellings are test_addr_mode's.  Here: the gate's refusal side (the gate
matrix cell by cell, and every row a lower CPU lacks refused there) and
the rules a sweep of valid rows cannot show — word ends, immediate
range, branch reach, the accumulator against a label `A`, the bit-op
digit.

Bundles: asm_core per set — `asm_syms` (the CMOS mode), `asm_6510_syms`
(c64-6510), `asm_6502_syms` (c64-6502, -DUSE_MN6).
"""

import pytest

import asm_dasm_runner as R
from conftest import AsmCoreSymbols, push_rts_sentinel, step_until_pc

I = R.I
SYNTAX, EXPR, CPU = R.SYNTAX, R.EXPR, R.CPU
_asm = R.asm_result


# ── the gate (asm_line.md § asm_cpu × category gate matrix) ──────────────────
#
# One key per (set, category, asm_cpu) cell.  A category the set has no key
# of is no word (`;?syntax`) whatever asm_cpu holds; a key of the set the
# current asm_cpu lacks is `;?cpu`; an undefined symbol on pass 1 `;?expr`.

@pytest.mark.parametrize("config,source,cpu,want", [
    ("65c02", "PHY", 0, CPU), ("65c02", "PHY", 2, "ok"), ("65c02", "LAX $42", 2, SYNTAX),
    ("6510", "SLO $42", 0, CPU), ("6510", "SLO $42", 1, "ok"), ("6510", "PHY", 1, SYNTAX),
    ("6502", "PHY", 0, SYNTAX), ("6502", "SLO $42", 0, SYNTAX),
])
def test_gate_matrix(config, source, cpu, want):
    got = _asm(AsmCoreSymbols(config), source, cpu)
    assert (got if isinstance(got, tuple) else "ok") == (want if want == "ok" else ("E", want))


def test_an_undefined_symbol_on_pass_1_is_expr(asm_syms):
    assert _asm(asm_syms, "LDA NOWHERE", 2, asm_pass=1) == ("E", EXPR)


def _rows(view):
    """Each row of `view` as its listing at DASM_INSN_ADDR, and its bytes."""
    out = {}
    for r in I.instructions(view):
        b = list(R.DASM_OPERANDS)[:I.MODE_OPERAND_BYTES[r.mode]]
        out[f"{r.mnemonic} {R.operand_text(r.mode, b)}".rstrip()] = bytes([r.opcode] + b)
    return out


@pytest.mark.parametrize("config,upper", [("6510", "6510"), ("65c02", "65c02")])
def test_a_row_the_lower_cpu_lacks_is_refused_there(config, upper):
    """Every row of the upper view the 6502 view lacks is refused at asm_cpu
    0, not assembled: the gate's "exactly".  (On pass 1, so that `INC A`
    at the 6502 — the label A — is refused as undefined.)"""
    syms, have = AsmCoreSymbols(config), _rows("6502")
    bad = [(src, got) for src in _rows(upper) if src not in have
           for got in [_asm(syms, src, 0, pc=R.DASM_INSN_ADDR, asm_pass=1)]
           if not isinstance(got, tuple)]
    assert not bad, bad[:10]


# ── the mnemonic word (asm_line.md § Mnemonic word) ──────────────────────────

@pytest.mark.parametrize("source,want", [
    ("NOP;c", b"\xea"), ("NOP ;c", b"\xea"), ("LDA\x09#1", b"\xa9\x01"),
    (" \x09\xa0LDA #1", b"\xa9\x01"),               # any blank before the key
    ("lda #1", b"\xa9\x01"),                        # lowercase letters
    ("RTS GARBAGE", ("E", SYNTAX)), ("NOP $1234", ("E", SYNTAX)), ("INXY", ("E", SYNTAX)),
    ("LDA#1", ("E", SYNTAX)), ("RTS // done", ("E", SYNTAX)),
    ("4AX", ("E", SYNTAX)), ("B@A", ("E", SYNTAX)), ("", ("E", SYNTAX)),   # no letter
])
def test_word_ends(asm_syms, source, want):
    assert _asm(asm_syms, source, 2) == want


def test_a_non_letter_key_on_mn6(asm_6502_syms):
    assert _asm(asm_6502_syms, "[AD", 0) == ("E", SYNTAX)


# ── immediate range and branch reach ─────────────────────────────────────────

@pytest.mark.parametrize("config,source,cpu,want", [
    ("65c02", "LDA #$FF", 2, b"\xa9\xff"), ("65c02", "LDA #-128", 2, b"\xa9\x80"),
    ("65c02", "LDA #<$1234", 2, b"\xa9\x34"),
    ("65c02", "LDA #256", 2, ("E", EXPR)), ("65c02", "LDA #-129", 2, ("E", EXPR)),
    ("6510", "ANC #$100", 1, ("E", EXPR)),          # an immediate-only key
    ("65c02", "JSR #$1234", 2, ("E", EXPR)),        # no IMM: the range is judged first
])
def test_immediate_range(config, source, cpu, want):
    """asm_line.md § Immediate range."""
    assert _asm(AsmCoreSymbols(config), source, cpu) == want


def test_a_narrow_branch_operand_is_a_target(asm_syms):
    """asm_line.md § Branches: at asm_pc 0, `$81` is offset $7F; `$82` is out of reach."""
    assert _asm(asm_syms, "BCC $81", 2) == b"\x90\x7f"
    assert _asm(asm_syms, "BNE $82", 2) == ("E", SYNTAX)


# ── the accumulator and a label `A` (asm_line.md § ACC mode handling) ────────

_NAME_BUF = 0x3500


def _call(syms, mem, mpu, entry):
    push_rts_sentinel(mpu, sentinel=0xFFFE)
    mpu.pc = entry
    step_until_pc(mpu, 0xFFFE, what=f"${entry:04X}")


def _assemble(syms, source, asm_cpu=2, asm_pass=1, labels=None):
    """Assemble `source` with `labels` ({name: (value, wide)}) defined.
    Returns (bytes or None, the stub's log_warn count)."""
    from conftest import make_cpu
    mpu, mem = make_cpu(syms)
    if labels:
        _call(syms, mem, mpu, syms.sym_clear)
        for name, (value, wide) in labels.items():
            mem[_NAME_BUF:_NAME_BUF + len(name) + 1] = name.encode() + b"\0"
            mem[syms.sym_name:syms.sym_name + 2] = bytes([_NAME_BUF & 0xFF, _NAME_BUF >> 8])
            mem[syms.sym_val:syms.sym_val + 2] = value.to_bytes(2, "little")
            mem[syms.sym_wide] = wide
            _call(syms, mem, mpu, syms.sym_define)
    mem[syms.asm_pass] = asm_pass
    mem[syms._warn_witness] = 0
    src = source.encode("latin-1") + b"\0"
    mem[R.ASM_IN_BUF:R.ASM_IN_BUF + len(src)] = src
    mem[syms.asm_ptr:syms.asm_ptr + 2] = bytes([R.ASM_IN_BUF & 0xFF, R.ASM_IN_BUF >> 8])
    mem[syms.asm_pc:syms.asm_pc + 2] = bytes([0, 0])
    mem[syms.asm_out:syms.asm_out + 2] = bytes([R.ASM_OUT_BUF & 0xFF, R.ASM_OUT_BUF >> 8])
    mem[syms.asm_cpu] = asm_cpu
    sentinel = push_rts_sentinel(mpu, sentinel=0xFFFF)
    mem[syms._asm_saved_sp] = mpu.sp
    mpu.pc, mpu.y = syms._asm_line_core, 0
    step_until_pc(mpu, sentinel, what=repr(source))
    n = mem[syms.asm_len]
    return (bytes(mem[R.ASM_OUT_BUF:R.ASM_OUT_BUF + n]) if n else None), mem[syms._warn_witness]


def test_a_bare_shift_is_the_accumulator(asm_syms):
    assert _assemble(asm_syms, "ASL") == (b"\x0a", 0)
    assert _assemble(asm_syms, "INC") == (b"\x1a", 0)          # the 65C02's


def test_bare_inc_dec_are_refused_on_nmos(asm_syms):
    assert _assemble(asm_syms, "INC", asm_cpu=0)[0] is None
    assert _assemble(asm_syms, "DEC", asm_cpu=0)[0] is None


def test_a_is_a_label_where_the_key_has_no_accumulator(asm_syms):
    """`a: jmp a` — a single-letter label A on a key without ACC."""
    assert _assemble(asm_syms, "LDA A", labels={"A": (0x42, 0)})[0] == b"\xa5\x42"
    assert _assemble(asm_syms, "JMP A", labels={"A": (0x1234, 1)})[0] == b"\x4c\x34\x12"
    assert _assemble(asm_syms, "JMP A")[0] is None             # undefined on pass 1


@pytest.mark.parametrize("source,labels,asm_pass,want", [
    ("ASL A", {"A": (0x1234, 1)}, 1, (b"\x0a", 1)),   # ACC wins, one warning
    ("ASL A", None, 1, (b"\x0a", 0)),                  # no label: no warning
    ("ASL A", {"A": (0x1234, 1)}, 0, (b"\x0a", 0)),   # pass 0 warns not
    ("ASL AB", {"AB": (0x50, 0)}, 1, (b"\x06\x50", 0)),   # two letters: a label
])
def test_the_accumulator_shadows_a_label_a(asm_syms, source, labels, asm_pass, want):
    """addr_mode.md § ACC vs label: one `;!a shadow` per site, on pass 1."""
    assert _assemble(asm_syms, source, asm_pass=asm_pass, labels=labels) == want


# ── bit ops: the digit suffix (asm_line.md § Mnemonic word) ──────────────────
#
# Each RMB/SMB/BBR/BBS digit row is a row of the 65C02 view (test_dasm's
# sweep).  Here the ZPREL offset's reach and the misspellings.

@pytest.mark.parametrize("target,want", [
    (0x0082, b"\xff\xfe\x7f"), (0xFF83, b"\xff\xfe\x80"),
    (0x0083, ("E", SYNTAX)), (0xFF82, ("E", SYNTAX))])
def test_a_zone_e_offset_counts_from_the_next_instruction(asm_syms, target, want):
    assert _asm(asm_syms, f"BBS7 $FE,${target:04X}", 2) == want


@pytest.mark.parametrize("source", [
    "RMB $12",          # a digit-zone key without its digit
    "RMB8 $12",         # not a bit number
    "RMB0X $12",        # a fifth character
    "LDA3 #$01",        # a digit on another key
    "BBR0 $12",         # zone E needs the target
])
def test_misspelt_bit_ops_are_syntax(asm_syms, source):
    assert _asm(asm_syms, source, 2) == ("E", SYNTAX)


def test_bit_ops_need_the_65c02(asm_syms, asm_6510_syms):
    assert _asm(asm_syms, "RMB3 $12", 0) == ("E", CPU)
    assert _asm(asm_6510_syms, "RMB0 $12", 1) == ("E", SYNTAX)     # no key of the 6510 set
