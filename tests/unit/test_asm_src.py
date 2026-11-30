"""test_asm_src.py — Two-pass source assembler integration tests.

Owner: doc/modules/asm_src.md

Contract source: [doc/modules/asm_src.md](../../doc/modules/asm_src.md),
[doc/assembler_syntax.md](../../doc/assembler_syntax.md).

Tests the full pipeline: source text → _test_src_buf → _asm_assemble → memory.
The test binary links asm_src.s with the complete assembler core (asm_line,
expr, symtab, mn7, etc.); asm_src_test_stub.s provides mock ed_read_line,
io_puts, cse_end, pushax, cse_popax.  The production-PRG tests (C64Emu)
hold what only the real memory map and banking show.

Source text is written as PETSCII: ASCII uppercase = C64 uppercase PETSCII.
Lines are NUL-terminated; a $FF sentinel marks EOF for the mock reader.
"""

import pytest
from py65.devices.mpu6502 import MPU

from conftest import _AS, _PER_CPU_PRG, SymbolTable, _ensure_all_debug_built

_MAX_STEPS = 1_000_000  # safety limit for two-pass assembly


# ── PETSCII encoding ──────────────────────────────────────────────────────────

def _petscii(text: str) -> bytes:
    """Encode Python ASCII source text to C64 PETSCII uppercase.

    Lowercase a-z → uppercase $41-$5A (same as ASCII A-Z).  Line
    separator: NUL ($00); a blank line is a lone NUL.  EOF marker: $FF
    (see asm_src_test_stub.s::ed_read_line).
    """
    result = bytearray()
    for ch in text:
        if ch == '\n':
            result.append(0x00)
        elif 'a' <= ch <= 'z':
            result.append(ord(ch) - 0x20)
        else:
            result.append(ord(ch))
    return bytes(result) + b"\x00\xff"


# ── py65 runner ───────────────────────────────────────────────────────────────

def _word(mem, addr):
    return mem[addr] | mem[addr + 1] << 8


def _assemble(as_syms, source, *, max_steps=_MAX_STEPS, before=None):
    """Run the two-pass assembler over `source`; `before(mem)` presets
    memory.  Returns (cpu, mem)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    enc = _petscii(source)
    mem[as_syms.test_src_buf:as_syms.test_src_buf + len(enc)] = enc
    if before:
        before(mem)
    mem[0x01FF], mem[0x01FE] = 0xFF, 0xFE      # RTS lands at $FFFF
    cpu.sp = 0xFD
    cpu.pc = as_syms.asm_src_test_entry
    for _ in range(max_steps):
        if cpu.pc == 0xFFFF:
            return cpu, mem
        cpu.step()
    raise TimeoutError(f"exceeded {max_steps} steps")


def _run(as_syms, source, max_steps=_MAX_STEPS):
    """(org, bytes at org, error count)."""
    _, mem = _assemble(as_syms, source, max_steps=max_steps)
    org = _word(mem, as_syms.asm_org)
    return org, list(mem[org:org + _word(mem, as_syms.asm_size)]), _word(mem, as_syms.asm_errors)


def _run_mem(as_syms, source):
    """(error count, memory); $00/$01 preset to $A5/$35 (bit 1 = banking)."""
    def before(mem):
        mem[0x00], mem[0x01] = 0xA5, 0x35
    _, mem = _assemble(as_syms, source, before=before)
    return _word(mem, as_syms.asm_errors), mem


def _segs(as_syms, mem):
    return {"min_pc": _word(mem, as_syms.min_pc), "max_pc": _word(mem, as_syms.max_pc)}


def _lookup(as_syms, cpu, mem, name):
    """sym_lookup after an assembly: the symbol's value, or None."""
    s = SymbolTable(_AS.ensure().lbl)
    enc = _petscii(name)[:-1]
    mem[0x0300:0x0300 + len(enc)] = enc
    mem[s["sym_name"]], mem[s["sym_name"] + 1] = 0x00, 0x03
    mem[0x01FF], mem[0x01FE] = 0xFF, 0xFE
    cpu.sp, cpu.pc = 0xFD, s["sym_lookup"]
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    return None if cpu.p & 1 else _word(mem, s["sym_val"])


# ── Test cases ────────────────────────────────────────────────────────────────

def _ok(name, source, org, data):
    return pytest.param(source, org, data, id=name)


MANUAL_TESTS = [
    _ok("basic instructions", ".org $c000\n  lda #0\n  sta $d020\n  rts",
        0xC000, [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0x60]),
    _ok("constants", ".const border $d020\n.org $c000\n  lda #0\n  sta border\n  rts",
        0xC000, [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0x60]),
    _ok("forward label reference", ".org $c000\n  jmp done\n  nop\ndone:\n  rts",
        0xC000, [0x4C, 0x04, 0xC0, 0xEA, 0x60]),
    _ok("branch forward", ".org $c000\n  lda #0\n  beq skip\n  nop\nskip:\n  rts",
        0xC000, [0xA9, 0x00, 0xF0, 0x01, 0xEA, 0x60]),
    _ok("local labels", ".org $c000\nmain:\n  lda #0\n.loop:\n  sta $d020\n  beq .loop\n  rts",
        0xC000, [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0xF0, 0xFB, 0x60]),
    _ok("label on same line as instruction", ".org $c000\nstart: lda #$ff\n       rts",
        0xC000, [0xA9, 0xFF, 0x60]),
    _ok(".db directive", ".org $c000\n.db $41, $42, $43, 0", 0xC000, [0x41, 0x42, 0x43, 0x00]),
    _ok(".dw directive", ".org $c000\n.dw $1234, $5678", 0xC000, [0x34, 0x12, 0x78, 0x56]),
    # pass 0 sizes a `.dw` of a forward label (it used to skip it: every later
    # label drifted)
    _ok(".dw with forward-ref label (PC advance)", ".org $c000\n.dw target\ntarget:\n  rts",
        0xC000, [0x02, 0xC0, 0x60]),
    # a forward reference with an offset sizes like pass 1 (expr.md § Undefined symbols)
    _ok("forward ref with offset (jsr, bne, abs,x)",
        ".org $c000\n jsr fwd+3\n bne fwd+2\n sta fwd+1,x\nfwd: rts",
        0xC000, [0x20, 0x0B, 0xC0, 0xD0, 0x05, 0x9D, 0x09, 0xC0, 0x60]),
    # a forward read is ABS on both passes (symtab.md § Pass stamp)
    _ok("later-defined ZP constant sized ABS on both passes",
        ".org $c000\n lda zp\nlbl: jmp lbl\n.const zp $10",
        0xC000, [0xAD, 0x10, 0x00, 0x4C, 0x03, 0xC0]),
    _ok("backward ZP constant stays ZP", ".const zp $10\n.org $c000\n lda zp\nlbl: jmp lbl",
        0xC000, [0xA5, 0x10, 0x4C, 0x02, 0xC0]),
    _ok(".const from a label", ".org $c000\nstart: nop\n.const here start+1\n jmp here",
        0xC000, [0xEA, 0x4C, 0x01, 0xC0]),
    _ok("qualified local from another scope",
        ".org $c000\nmain:\n.loop: nop\nother:\n.loop: jmp main.loop\n jmp other.loop",
        0xC000, [0xEA, 0x4C, 0x00, 0xC0, 0x4C, 0x01, 0xC0]),
    _ok(".db byte range edges", ".org $c000\n.db 255, -1, -128, 0\n.dw 256",
        0xC000, [0xFF, 0xFF, 0x80, 0x00, 0x00, 0x01]),
    _ok(".res directive", ".org $c000\n.res 4, $ea\n  rts", 0xC000, [0xEA] * 4 + [0x60]),
    _ok("zp vs abs from constant width",
        ".const zpvar $42\n.const absvar $0042\n.org $c000\n  lda zpvar\n  lda absvar",
        0xC000, [0xA5, 0x42, 0xAD, 0x42, 0x00]),
    _ok("comment only lines",
        "; this is a comment\n.org $c000\n  ; another comment\n  nop ; inline comment\n  rts",
        0xC000, [0xEA, 0x60]),
    # $A0 (SHIFT+SPACE) and the MEGA65's TAB $09 are blanks (assembler_syntax.md § Lines)
    _ok("$A0-indented instruction", ".org $c000\n\xa0lda #0\n\xa0rts", 0xC000, [0xA9, 0x00, 0x60]),
    _ok("$09 between key and operand", ".org $c000\n  lda\x09#0\n  rts", 0xC000, [0xA9, 0x00, 0x60]),
    _ok("$A0 in an expression", ".org $c000\n  lda #$10\xa0+\xa0$20\n  rts", 0xC000, [0xA9, 0x30, 0x60]),
    _ok("blank lines around label block", ".org $c000\n\nmain:\n\n  lda #$42\n\n  rts\n\nend:",
        0xC000, [0xA9, 0x42, 0x60]),
    # .bas: `0 SYS NNNNN`, always 5 characters, space-padded; with REM text
    _ok(".bas SYS only", ".org $0801\n.bas\n  nop", 0x0801,
        [0x0C, 0x08, 0x00, 0x00, 0x9E, 0x20, 0x32, 0x30, 0x36, 0x32, 0x00, 0x00, 0x00, 0xEA]),
    _ok(".bas with REM", '.org $0801\n.bas "HI"\n  nop', 0x0801,
        [0x11, 0x08, 0x00, 0x00, 0x9E, 0x20, 0x32, 0x30, 0x36, 0x37, 0x3A, 0x8F, 0x20,
         0x48, 0x49, 0x00, 0x00, 0x00, 0xEA]),
    # inside quotes both blanks are bytes (editor.md § Tab character); .scr as pet_to_scr
    _ok("tabs in a .db string are bytes", '.org $c000\n  .db "\xa0\x09"', 0xC000, [0xA0, 0x09]),
    _ok(".scr converts as pet_to_scr", '.org $c000\n  .scr "\xa0\x09\xe1\xc1@ab"',
        0xC000, [0x60, 0x89, 0x61, 0x41, 0x00, 0x01, 0x02]),
    # an operand is copied with its quotes (assembler_syntax.md § Comments,
    # § Character literals)
    _ok("a quoted ; in an operand is a character", '.org $c000\n  lda #";" ; and a comment',
        0xC000, [0xA9, 0x3B]),
    _ok("a quoted .name in an operand is no local label",
        '.org $c000\nmain:\n  jmp ".a"\n  jmp .b\n.b: rts',
        0xC000, [0x4C, 0x2E, 0x41, 0x4C, 0x06, 0xC0, 0x60]),
    # the bit-op digit; a BBR / BBS target forward and backward, both passes
    _ok("bit-ops forward and backward",
        ".cpu 65c02\n.org $c000\nl0: bbs7 $12,l1\nrmb0 $34\nl1: smb7 $56\nbbr3 $78,l0",
        0xC000, [0xFF, 0x12, 0x02, 0x07, 0x34, 0xF7, 0x56, 0x3F, 0x78, 0xF6]),
]


@pytest.mark.parametrize("source,org,data", MANUAL_TESTS)
def test_assemble(as_syms, source, org, data):
    got_org, got, errors = _run(as_syms, source)
    assert (errors, got_org, bytes(got[:len(data)]).hex()) == (0, org, bytes(data).hex())


ERROR_TESTS = [
    ("undefined symbol", ".org $c000\n  lda nowhere"),
    ("bad directive", ".org $c000\n.bogus"),
    # a count or a boundary sizes pass 0: a forward one is refused vocally
    # there (asm_src.s::emit_reserve, _vocal_fwd_err), not silently drifted
    (".res with forward-ref count", ".org $c000\n.res N\ntarget:\n  rts\n.const N $04"),
    (".align with forward-ref boundary", ".org $c000\n.align M\ntarget:\n  rts\n.const M $04"),
    (".const reading a later label", ".org $c000\n.const k later\n rts\nlater: rts"),
    ("immediate of a forward label", ".org $c000\n lda #fwd\nfwd: rts"),
    # a directive is the exact word (assembler_syntax.md § Directives)
    ("directive .o", ".org $c000\n.o $d000\n rts"),
    ("directive .orgy", ".org $c000\n.orgy $1000\n rts"),
    (".const without a value", ".org $c000\n.const k\n rts"),
    (".const with + after the name", ".org $c000\n.const k+5\n rts"),
    (".const named with a digit", ".const 5 5\n.org $c000\n rts"),
    # label grammar (assembler_syntax.md § Labels)
    ("label with underscore", ".org $c000\na_b: nop"),
    ("label starting with a digit", ".org $c000\n5x: nop"),
    ("global label with a dot", ".org $c000\na.b: nop"),
    ("lone colon", ".org $c000\n:\n rts"),      # `exp id`, not an endless re-scan
    (".db value > 255", ".org $c000\n.db 256"),
    (".db value < -128", ".org $c000\n.db -129"),
    (".str tail value > 255", '.org $c000\n.str "a", $100'),
]


@pytest.mark.parametrize("source", [pytest.param(s, id=n) for n, s in ERROR_TESTS])
def test_errors(as_syms, source):
    assert _run(as_syms, source)[2] >= 1


@pytest.mark.parametrize("line", [".res nosuch", ".res nosuch, 1", ".align nosuch"])
def test_a_directive_with_a_symbol_defined_nowhere_is_one_error(as_syms, line):
    """asm_src.md § `.res`: reported once, on pass 0 — and the rest of
    the line not a second error (`.res nosuch, 1` was `bad val` at the
    `,` too, the Maintenance pass of 2026-11-28)."""
    assert _run_mem(as_syms, ".org $c000\n" + line)[0] == 1


def test_label_after_branch(as_syms):
    """Regression: define_label clobbered Y, corrupting the line buffer when
    a label and an instruction share a line (`.l: dex`) — wrong sizes and
    wrong values for every later label."""
    cpu, mem = _assemble(as_syms, ".org $8000\nmain: ldx #20\n.l: dex\n  bne .l\n.b: rts")
    assert list(mem[0x8000:0x8006]) == [0xA2, 0x14, 0xCA, 0xD0, 0xFD, 0x60]
    assert _lookup(as_syms, cpu, mem, "main.l") == 0x8002
    assert _lookup(as_syms, cpu, mem, "main.b") == 0x8005


# ── Direct asm_line calls (single-line REPL `.` command path) ───────────────
#
# asm_line owns its own KERNAL banking: driven with kernal_out = 0 (the REPL
# `.` path, repl.s::dot_assemble) it returns the bytes, leaves $01 bit 1 set
# and I clear on every exit, and kernal_out untouched.

_AL_TEXT_BUF = 0x2400       # PETSCII text buffer (above test BSS, below heap)


def _asm_line_at(as_syms, text, addr):
    """asm_line(text) with asm_pc = asm_out = addr.  Returns (cpu, mem)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    enc = _petscii(text)[:-1]
    mem[_AL_TEXT_BUF:_AL_TEXT_BUF + len(enc)] = enc
    for zp in (as_syms.asm_pc, as_syms.asm_out):
        mem[zp], mem[zp + 1] = addr & 0xFF, addr >> 8
    mem[as_syms.kernal_out] = 0
    mem[0x01] = 0x37
    cpu.p &= ~0x04
    mem[0x01FF], mem[0x01FE] = 0xFF, 0xFE
    cpu.sp = 0xFD
    cpu.a, cpu.x = _AL_TEXT_BUF & 0xFF, _AL_TEXT_BUF >> 8
    cpu.pc = as_syms.asm_line
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            return cpu, mem
        cpu.step()
    raise TimeoutError(text)


@pytest.mark.parametrize("text,want", [("lda #$42", b"\xa9\x42"), ("xyz", b"")])
def test_asm_line_banks_in_on_every_exit(as_syms, text, want):
    cpu, mem = _asm_line_at(as_syms, text, 0xC000)
    n = mem[as_syms.asm_len]
    assert bytes(mem[0xC000:0xC000 + n]) == want
    assert (mem[0x01] & 0x02, cpu.p & 0x04, mem[as_syms.kernal_out]) == (0x02, 0, 0)


def test_asm_line_refuses_an_instruction_past_ffff(as_syms):
    """asm_src.md § Emission: no wrap into $0000/$0001, the CPU port."""
    cpu, mem = _asm_line_at(as_syms, "lda $1234", 0xFFFE)
    assert cpu.a == 0 and list(mem[0:2]) == [0, 0x37]
    cpu, mem = _asm_line_at(as_syms, "lda #$42", 0xFFFE)
    assert cpu.a == 2 and list(mem[0xFFFE:0x10000]) == [0xA9, 0x42]


def test_the_passes_run_banked_out(as_syms):
    """asm_assemble banks the KERNAL out for both passes (the stub's
    ed_read_line ORs the live $01 into _bank_witness), back in after, and
    clears kernal_out.  py65 cannot see the banking otherwise: a version
    that set kernal_out before kernal_bank_out short-circuited it and
    stayed banked in."""
    def before(mem):
        mem[0x01] = 0x35
    _, mem = _assemble(as_syms, ".org $c000\n  lda #$42\n  sta $d020\n  rts", before=before)
    assert _word(mem, as_syms.asm_errors) == 0
    assert mem[as_syms.bank_witness] & 0x02 == 0
    assert (mem[0x01] & 0x02, mem[as_syms.kernal_out]) == (0x02, 0)


# ── Segment tracking (asm_src.md § seg_print_save: _min_pc / _max_pc) ────────

def test_two_orgs_span_the_segments_from_the_first_origin(as_syms):
    _, mem = _assemble(as_syms, ".org $c000\n  nop\n.org $d000\n  lda #$42\n  rts")
    assert _word(mem, as_syms.asm_errors) == 0
    assert _segs(as_syms, mem) == {"min_pc": 0xC000, "max_pc": 0xD003}
    assert _word(mem, as_syms.asm_org) == 0xC000          # the first, not the last


def test_bas_opens_a_segment_at_0801(as_syms):
    _, mem = _assemble(as_syms, ".bas\n  nop")
    assert _segs(as_syms, mem)["min_pc"] == 0x0801


def test_an_empty_org_is_no_segment(as_syms):
    _, mem = _assemble(as_syms, ".org $c000\n.org $d000\n  nop")
    assert _segs(as_syms, mem) == {"min_pc": 0xD000, "max_pc": 0xD001}


# ── Kernel stack depth (userland_contract.md § Kernel stack budget) ────────
#
# The assembler pipeline (asm_src → asm_line → mode_parse → expr_eval,
# recursive descent) is the deepest kernel call chain.  The stack page is
# filled with a sentinel, the assembly run from a fresh SP, and the deepest
# byte touched read back.  The worst shape is a pending operator at every
# precedence level of every nesting level (8 stack bytes each on the c64).

def _stack_depth(as_syms, source):
    def before(mem):
        mem[0x0100:0x0200] = b"\xa5" * 0x100
    _, mem = _assemble(as_syms, source, before=before)
    low = next((a for a in range(0x0100, 0x0200) if mem[a] != 0xA5), 0x0200)
    return _word(mem, as_syms.asm_errors), 0x0200 - low


class TestKernelStackDepth:
    """Ceilings that catch growth: 80 B for a realistic program, 208 B for
    the deepest line a source can hold."""

    def test_realistic_program(self, as_syms):
        errors, depth = _stack_depth(as_syms, (
            ".cpu 6502\n.const chrout $ffd2\n.const border $d020\n.org $c000\n"
            "main:\n  lda #$07\n  sta border\n  ldx #0\n.lp:\n  lda msg,x\n  beq .done\n"
            "  jsr chrout\n  inx\n  bne .lp\n.done:\n  rts\nmsg:\n"
            '  .str "hello, world!", 0\n'))
        assert errors == 0 and depth < 80, depth

    def test_deepest_line(self, as_syms):
        """LINE_MAX (39) characters of nesting with an operator pending at
        each level; the lower bound guards that it is still the worst shape."""
        line = ".db 1+1*(1+1*(1*(1*(1*(1*(1*(1*(1*(1*(1"
        assert len(line) == 39
        _, depth = _stack_depth(as_syms, f".org $c000\n{line}\n rts")
        assert 180 <= depth < 208, depth


def test_truncated_lines_warn_once_each(as_syms):
    """asm_src.md § Caveats: `;!N: truncated` fires exactly for a line that
    lost characters past the 39th — not for one of exactly 39 (the stub's
    log_open counts LOG_WARN in _warn_witness)."""
    src = ".org $c000\n;" + "x" * 38 + "\n;" + "x" * 39 + "\n;" + "x" * 39 + "\n  rts"
    _, mem = _assemble(as_syms, src)
    assert mem[as_syms.warn_witness] == 2


# ── Label length bound (assembler_syntax.md § Labels: 23 characters) ────────

_G23 = "abcdefghijklmnopqrstuvw"            # 23 chars
_G24 = _G23 + "x"                           # 24 chars


def test_a_23_char_global_and_local_are_taken(as_syms):
    cpu, mem = _assemble(as_syms, f".org $c000\n{_G23}:\n.{_G23}: nop\n jmp .{_G23}")
    assert list(mem[0xC000:0xC004]) == [0xEA, 0x4C, 0x00, 0xC0]
    assert _lookup(as_syms, cpu, mem, f"{_G23}.{_G23}") == 0xC000


def test_a_24_char_global_is_too_long_and_not_defined(as_syms):
    cpu, mem = _assemble(as_syms, f".org $c000\n{_G24}:\n.l: nop\n rts")
    assert _word(mem, as_syms.asm_errors) >= 1
    assert _segs(as_syms, mem) == {"min_pc": 0xC000, "max_pc": 0xC002}
    assert _lookup(as_syms, cpu, mem, _G24) is None


def test_a_24_char_local_is_too_long(as_syms):
    _, mem = _assemble(as_syms, f".org $c000\n{_G23}:\n.{_G24}: nop\n rts")
    assert _word(mem, as_syms.asm_errors) >= 1
    assert _segs(as_syms, mem) == {"min_pc": 0xC000, "max_pc": 0xC002}


def test_an_expanded_operand_too_long_is_refused(as_syms):
    # 20-char scope, three local references: 3 × 23 + 5 > 48
    _, mem = _assemble(as_syms, f".org $c000\n{_G23[:20]}:\n.ab: lda .ab+.ab+.ab\n rts")
    assert _word(mem, as_syms.asm_errors) >= 1
    assert _segs(as_syms, mem) == {"min_pc": 0xC000, "max_pc": 0xC001}   # only the rts


# ── No emission past $FFFF, and only into the workspace (asm_src.md § Emission) ──
#
# Output past $FFFF used to wrap to $0000/$0001 — the CPU port.  Output lands
# only in $0800 <= addr < clip_base (the stub sets clip_base = $E000).

@pytest.mark.parametrize("src", [".org $fffe\n lda $1234", ".org $fffe\n.res 4, $42"])
def test_past_ffff_is_refused_and_the_cpu_port_untouched(as_syms, src):
    errors, mem = _run_mem(as_syms, src)
    assert errors >= 1
    assert [mem[0], mem[1] | 2] == [0xA5, 0x37], "wrapped into $0000/$0001"


def test_past_ffff_is_one_error_per_line_and_never_reaches_the_workspace(as_syms):
    errors, mem = _run_mem(as_syms, ".org $ffff\n.res 2051, $42")
    assert errors == 1 and mem[0x0800] != 0x42


def test_output_may_end_at_workend(as_syms):
    errors, mem = _run_mem(as_syms, ".org $dffd\n lda $1234")
    assert errors == 0 and list(mem[0xDFFD:0xE000]) == [0xAD, 0x34, 0x12]


def test_output_straddling_workend_is_refused(as_syms):
    errors, mem = _run_mem(as_syms, ".org $dffe\n lda $1234")
    assert errors == 1 and mem[0xE000] != 0x12


def test_output_from_workstart_is_taken(as_syms):
    errors, mem = _run_mem(as_syms, ".org $0800\n nop")
    assert errors == 0 and mem[0x0800] == 0xEA


def test_output_outside_the_workspace_is_refused(as_syms):
    errors, mem = _run_mem(as_syms, ".org $e000\n.db $5a")
    assert errors == 1 and mem[0xE000] != 0x5A
    # below $0800: refused, but the PC still advances (x: is $0800)
    errors, mem = _run_mem(as_syms, ".org $07ff\n nop\nx: rts\n jmp x")
    assert errors == 1 and mem[0x07FF] != 0xEA
    assert list(mem[0x0800:0x0804]) == [0x60, 0x4C, 0x00, 0x08]


def test_a_line_refused_on_pass_1_leaves_its_memory(as_syms):
    """asm_src.md § Emission: pass 0 writes no byte."""
    errors, mem = _run_mem(as_syms, ".org $1000\n lda nosuch")
    assert errors == 1 and list(mem[0x1000:0x1003]) == [0, 0, 0]


def test_each_symbol_the_table_drops_is_an_error(as_syms):
    """assembler_syntax.md § Labels: a label or constant that does not fit
    the 256 slots is `;?N: sym full` on pass 1 (it used to be reported only
    on pass 0, where errors are silent)."""
    src = "\n".join(f"l{i:03d}:" for i in range(256)) + "\n.const k 1\nextra:"
    assert _run(as_syms, src, max_steps=40_000_000)[2] == 2


@pytest.mark.parametrize("source", [
    pytest.param(".org $c000\nmain: nop\nmain: rts", id="label twice"),
    pytest.param(".org $c000\nmain: nop\nMAIN: rts", id="label in the other case"),
    pytest.param(".org $c000\nmain:\n.l: nop\n.l: rts", id="local twice in a scope"),
    pytest.param(".const k 1\n.const k 2\n.org $c000\n rts", id="const twice"),
    pytest.param(".const k 1\n.org $c000\nk: rts", id="const, then label"),
    pytest.param(".org $c000\nk: nop\n.const k 2", id="label, then const"),
])
def test_a_name_defined_twice_is_one_error(as_syms, source):
    """assembler_syntax.md § Labels, *One definition*: the second
    definition is `;?N: dup sym` — one error, on pass 1."""
    assert _run(as_syms, source)[2] == 1


def test_a_local_name_under_two_scopes_is_two_names(as_syms):
    """assembler_syntax.md § Labels, *One definition*: `.l` under two
    global labels is `a.l` and `b.l`."""
    assert _run(as_syms, ".org $c000\na:\n.l: nop\nb:\n.l: rts") == (
        0xC000, [0xEA, 0x60], 0)


def test_code_before_the_first_org_is_at_the_default_origin(as_syms):
    """asm_src.md § asm_assemble: each pass starts at $0800, so code before
    the first `.org` is laid out and emitted at the same addresses, and
    asm_org is that default segment's."""
    errors, mem = _run_mem(as_syms, " nop\nx: jmp x\n.org $c000\n jmp x")
    assert errors == 0
    assert list(mem[0x0800:0x0804]) == [0xEA, 0x4C, 0x01, 0x08]
    assert list(mem[0xC000:0xC003]) == [0x4C, 0x01, 0x08]
    assert _word(mem, as_syms.asm_org) == 0x0800


def test_a_refused_data_value_keeps_the_layout(as_syms):
    """TODO § Bugs › Both platforms (fixed 2026-11-20): pass 1 reports it
    and still lays out its bytes as pass 0 counted them; the line's later
    values and the later label follow."""
    errors, mem = _run_mem(as_syms, ".org $c000\n jmp after\n.dw $1111, nosuch, $2222\n"
                                    ".db 7, nosuch, 9\nafter:\n rts")
    assert errors == 2
    assert list(mem[0xC000:0xC003]) == [0x4C, 0x0C, 0xC0]
    assert list(mem[0xC003:0xC005]) == [0x11, 0x11]
    assert list(mem[0xC007:0xC009]) == [0x22, 0x22]
    assert (mem[0xC009], mem[0xC00B], mem[0xC00C]) == (7, 9, 0x60)


class TestForwardZeroPagePointer:
    """TODO § Bugs › Both platforms (fixed 2026-11-21): a forward reference in
    a zero-page-only form is sized narrow on both passes."""

    def test_a_forward_pointer_takes_the_zero_page_form(self, as_syms):
        errors, mem = _run_mem(as_syms, ".org $c000\n lda (ptr),y\n rts\n.const ptr $fb")
        assert errors == 0 and list(mem[0xC000:0xC003]) == [0xB1, 0xFB, 0x60]

    def test_a_forward_value_above_ff_is_still_refused(self, as_syms):
        assert _run_mem(as_syms, ".org $c000\n lda (ptr),y\n.const ptr $1234")[0] == 1

    def test_jmp_indirect_forward_stays_absolute(self, as_syms):
        errors, mem = _run_mem(as_syms, ".org $c000\n jmp (vec)\nvec: .dw $c000")
        assert errors == 0 and list(mem[0xC000:0xC003]) == [0x6C, 0x03, 0xC0]


class TestDirectiveEnd:
    """TODO § Bugs › Both platforms (fixed 2026-11-21): a directive ends its
    line — trailing text is `bad val`, an open string `exp "`; `;` is the
    only comment marker (assembler_syntax.md)."""

    @pytest.mark.parametrize("src", [
        ".org $c000\n.db 1 2", ".org $c000 junk", ".const k 5 6\n.org $c000",
        '.org $c000\n.str "ab" x', '.org $c000\n.db "ab',
        ".org $c000 // c\n rts", " lda #1 // c\n rts"])
    def test_trailing_text_is_one_error(self, as_syms, src):
        assert _run_mem(as_syms, src)[0] == 1

    def test_comments_after_a_directive_are_fine(self, as_syms):
        src = (".cpu 6502 ; set\n.const k 5 ; k\n.org $c000\n.res 2 ; gap\n"
               '.align 2 ; a\n.str "ab" ; s\n.bas ; stub\n rts')
        assert _run_mem(as_syms, src)[0] == 0


class TestCpuDirectiveScope:
    """assembler_syntax.md § .cpu: `.cpu` applies from its line on, the
    same on both passes, and asm_cpu is restored after the assembly."""

    def _run_cpu(self, as_syms, src, cpu):
        cpu_zp = SymbolTable(_AS.ensure().lbl)["asm_cpu"]

        def before(mem):
            mem[cpu_zp] = cpu
        _, mem = _assemble(as_syms, src, before=before)
        return _word(mem, as_syms.asm_errors), mem, mem[cpu_zp]

    def test_lines_above_use_the_start_cpu(self, as_syms):
        errors, mem, _ = self._run_cpu(as_syms, ".org $c000\n phy\n.cpu 65c02\n phy", cpu=0)
        assert errors == 1 and mem[0xC000] == 0x5A        # the first phy only

    @pytest.mark.parametrize("name,errors", [("65c02", 0), ("6510", 2)])
    def test_the_cmos_mode_takes_its_set(self, as_syms, name, errors):
        """The CMOS mode is {6502, 65C02} (D-P4b-2): `.cpu 6510` is an error
        and the lines after it stay at the start CPU, where `phy` is `;?cpu`;
        `lax` is no word in any of its CPUs."""
        got, _, _ = self._run_cpu(as_syms, f".cpu {name}\n.org $c000\n phy\n lax $12", cpu=0)
        assert got == errors + 1               # + the lax

    def test_cpu_restored_after_assembly(self, as_syms):
        errors, _, after = self._run_cpu(as_syms, ".cpu 65c02\n.org $c000\n phy", cpu=0)
        assert (errors, after) == (0, 0)


# ── The production PRG (C64Emu): the real memory map and banking ─────────────

def _c64_assemble(cse_prg, source):
    """Insert `source` into a fresh editor buffer and run asm_assemble.
    Returns (emu, error count)."""
    from c64emu import C64Emu
    emu = C64Emu()
    emu.load_prg(*cse_prg)
    emu.init_cse(editor=True)
    emu.insert_text([0x0D if ch == "\n" else
                     (ord(ch) - 0x20 if "a" <= ch <= "z" else ord(ch))
                     for ch in source])
    emu.jsr(emu.sym("asm_assemble"), a=0x00, x=0x08, max_cycles=20_000_000)
    return emu, emu.a | (emu.x << 8)


@pytest.mark.parametrize("build,name,taken", [
    ("6510", "6510", True), ("6502", "6510", False), ("6510", "6503", False)])
def test_cpu_directive_takes_the_build_set(build, name, taken):
    """assembler_syntax.md § .cpu: a member of the build's set is taken and
    governs the lines after it (`lax` is the 6510's); anything else is one
    error and the start CPU (the REPL's 6502) stays.  `stz` is no word on
    either C64 set, one error at any CPU."""
    _ensure_all_debug_built()
    _, errors = _c64_assemble(_PER_CPU_PRG[build], f".cpu {name}\n.org $1000\nlax $12\nstz $12")
    cpu = name if taken else "6502"
    assert errors == (not taken) + (cpu != "6510") + 1


def test_org_over_cse_code_is_refused(cse_prg):
    """CSE's code sits above the source text: `.org` at a CSE routine must
    not overwrite it (it used to, silently)."""
    from c64emu import C64Emu
    probe = C64Emu()
    probe.load_prg(*cse_prg)
    target = probe.sym("asm_assemble")
    emu, errors = _c64_assemble(cse_prg, f".org ${target:04x}\n nop\n nop\n rts")
    assert errors == 3
    assert list(emu.memory[target:target + 3]) == list(probe.memory[target:target + 3])


def test_a_repl_dot_symbol_operand_keeps_the_kernal_out(cse_prg):
    """symtab.md § KERNAL banking: on the REPL `.` path (asm_line with
    kernal_out = 0) a symbol operand must not bank the KERNAL back in — the
    opcode tables read afterwards live in RAM under it."""
    emu, errors = _c64_assemble(cse_prg, ".org $1000\nzz: rts")
    assert errors == 0
    data = [ord(c) - 0x20 if "a" <= c <= "z" else ord(c) for c in "lda zz,x"] + [0]
    emu.memory[0x3000:0x3000 + len(data)] = data
    emu.write_word(emu.sym("asm_pc"), 0x2000)
    emu.write_word(emu.sym("asm_out"), 0x2000)
    emu.memory[emu.sym("kernal_out")] = 0
    emu.jsr(emu.sym("asm_line"), a=0x00, x=0x30)
    assert emu.a == 3 and list(emu.memory[0x2000:0x2003]) == [0xBD, 0x00, 0x10]


class TestSegPrintSave:
    """asm_src.md § Interface: seg_print_save prints the executable save
    line `AAAA:s "name" $BBBB` — lowest origin, project name (or "out"),
    inclusive end — and nothing when no byte was emitted."""

    def _print(self, cse_prg, source, project=None):
        emu, errors = _c64_assemble(cse_prg, source)
        assert errors == 0
        if project:
            name = emu.sym("cur_project_name")
            data = [ord(c) - 0x20 if "a" <= c <= "z" else ord(c) for c in project]
            emu.memory[name:name + len(data) + 1] = data + [0]
        emu.set_cursor(10, 0)
        emu.jsr(emu.sym("seg_print_save"))
        return emu

    def test_default_name_spans_all_segments(self, cse_prg):
        emu = self._print(cse_prg, ".org $2000\n nop\n.org $1000\n.db 1,2")
        assert emu.screen_text(10) == '1000:s "out" $2000'
        assert emu.screen_text(11) == ""

    def test_project_name(self, cse_prg):
        emu = self._print(cse_prg, ".org $1000\n nop", project="demo")
        assert emu.screen_text(10) == '1000:s "demo" $1000'

    def test_nothing_emitted_prints_nothing(self, cse_prg):
        emu = self._print(cse_prg, "; only a comment")
        assert emu.screen_text(10) == ""


def test_a_built_ins_name_is_dup_sym_on_the_c64(cse_prg):
    """assembler_syntax.md § Labels, *One definition*: `workend` is
    defined before each pass (the unit bundle stubs define_ws_syms), so
    a label of that name is `;?2: dup sym`."""
    emu, errors = _c64_assemble(cse_prg, ".org $1000\nworkend: rts")
    assert errors == 1
    text = [emu.screen_text(r) for r in range(25)]
    assert any(t.startswith(";?2: dup sym") for t in text), text


def test_the_shadow_warning_prints_on_the_c64(cse_prg):
    """addr_mode.md § ACC vs label: `;!a shadow` is printed with the KERNAL
    banked in — printing while banked out called into the RAM under $FFF0."""
    emu, errors = _c64_assemble(cse_prg, ".org $1000\n.const a $2000\n asl a\n nop")
    assert errors == 0
    assert list(emu.memory[0x1000:0x1002]) == [0x0A, 0xEA]
    text = [emu.screen_text(r) for r in range(25)]
    assert any(t.startswith(";!") and "shadow" in t for t in text), text
