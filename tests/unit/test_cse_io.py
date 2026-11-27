"""
test_cse_io.py — Tier-I unit tests for cse_io.s.

Owner: doc/modules/cse_io.md

Contract source: [doc/modules/cse_io.md](../../doc/modules/cse_io.md).

Each entry point at its documented behaviour and its edges: the two
codec tables in full (the table is the contract), the output calls'
cursor advance and clamp at column 39, rows 0 and 24, the decimal
conversions at their digit-count transitions, io_sync's four KERNAL
pointers, $D6 never moved by output, io_init's $CC = 1, io_getc /
io_kbhit, io_blip's tone and gate, and the exported row tables and
`_io_scr_setup`.  What py65 cannot observe (the KERNAL IRQ, the SID's
sound) is cse_io.md § IRQ Safety's.

Bundle: `zp.s + strings.s + cse_io.s + dev/cse_io_test_stub.s`; the
KERNAL PLOT at $FFF0 is a py65 stand-in over cse_io's own row tables.
"""

import pytest
from py65.devices.mpu6502 import MPU
from conftest import SymbolTable, Bundle, PROD_DEFS, SRC, DEV

SCREEN = 0x0400
COLS   = 40
ROWS   = 25

# ── Build ────────────────────────────────────────────────────────────────────

_SOURCES = [SRC / "zp.s", SRC / "strings.s", SRC / "cse_io.s", DEV / "cse_io_test_stub.s"]

_BUNDLE = Bundle("cse_io_test", _SOURCES, PROD_DEFS["6510"], tag="io",
                 ca65=["-t", "c64"])


class IoSymbols:
    _NAMES = ("io_init io_sync io_putc pet_to_scr scr_to_pet io_puts io_puthex4 "
              "io_puthex2 io_putdec io_putdec_pd io_utoa io_repc io_clear_eol "
              "io_kbhit io_getc io_is_blank io_is_tab io_blip dec_buf scr_lo "
              "scr_hi _io_scr_setup _io_scr").split()

    def __init__(self):
        self._bundle = _BUNDLE.ensure()
        s = SymbolTable(self._bundle.lbl)
        for name in self._NAMES:
            setattr(self, name, s[name])

    def load_into(self, memory):
        self._bundle.load_into(memory)


@pytest.fixture(scope="session")
def io():
    return IoSymbols()


# ── CPU helpers ──────────────────────────────────────────────────────────────

RTS_ADDR = 0x01F0
PLOT_STUB = 0xFE00


def row_addr(row):
    return SCREEN + row * COLS


def make_cpu(io):
    cpu = MPU()
    mem = bytearray(0x10000)
    io.load_into(mem)
    mem[RTS_ADDR] = 0x60
    mem[SCREEN:SCREEN + 1000] = b"\x20" * 1000

    # KERNAL PLOT stub
    tbl = PLOT_STUB + 0x30
    stub = [
        0xB0, 0x16,             # BCS +22 (@get)
        0x86, 0xD6, 0x84, 0xD3,
        0xBD, tbl & 0xFF, tbl >> 8,
        0x85, 0xD1, 0x85, 0xF3,
        0xBD, (tbl+25) & 0xFF, (tbl+25) >> 8,
        0x85, 0xD2, 0x18, 0x69, 0xD4, 0x85, 0xF4,
        0x60,                   # RTS (SET path, 23 bytes)
        0xA6, 0xD6, 0xA4, 0xD3, 0x60,  # @get: LDX $D6, LDY $D3, RTS
    ]
    mem[PLOT_STUB:PLOT_STUB + len(stub)] = bytes(stub)
    for r in range(ROWS):
        mem[tbl + r] = row_addr(r) & 0xFF
        mem[tbl + 25 + r] = row_addr(r) >> 8
    mem[0xFFF0:0xFFF3] = bytes([0x4C, PLOT_STUB & 0xFF, PLOT_STUB >> 8])

    cpu.memory = mem
    cpu.memory[0xD3] = 0
    cpu.memory[0xD6] = 0
    jsr(cpu, io.io_sync)
    return cpu


def jsr(cpu, addr, a=0, x=0, y=0, max_steps=10000, carry=None):
    """Call `addr` and run to its RTS; `carry` sets C first (io_utoa and
    io_putdec_pd select their mode by it)."""
    cpu.a = a; cpu.x = x; cpu.y = y
    if carry is not None:
        cpu.p = (cpu.p | 1) if carry else (cpu.p & ~1)
    cpu.pc = addr
    cpu.memory[0x01FF] = (RTS_ADDR - 1) >> 8
    cpu.memory[0x01FE] = (RTS_ADDR - 1) & 0xFF
    cpu.sp = 0xFD
    steps = 0
    while cpu.pc != RTS_ADDR and steps < max_steps:
        cpu.step(); steps += 1
    assert steps < max_steps, f"JSR ${addr:04X} hung after {max_steps} steps"


def read_line_py(cpu, row):
    """Python implementation of read_line: screen code → PETSCII."""
    buf = []
    for col in range(COLS):
        sc = cpu.memory[row_addr(row) + col] & 0x7F
        buf.append(sc + 0x40 if sc < 0x20 else sc)
    while buf and buf[-1] == 0x20:
        buf.pop()
    return buf


def screen_digits(cpu, n, col=0):
    """n screen cells as text: digits and spaces, anything else as [xx]."""
    return "".join(chr(sc) if sc == 0x20 or 0x30 <= sc <= 0x39 else f"[{sc:02X}]"
                   for sc in cpu.memory[SCREEN + col:SCREEN + col + n])


def put_string(cpu, data, at=0x1000):
    cpu.memory[at:at + len(data) + 1] = bytes(data) + b"\x00"


# ═══════════════════════════════════════════════════════════════════════════════
# PETSCII ↔ screen code (cse_io.md § Character Encoding Reference)
# ═══════════════════════════════════════════════════════════════════════════════

def _build_pet_to_scr():
    t = bytearray(256)
    for p in range(256):
        if   p < 0x20: t[p] = p | 0x80        # $00-$1F → $80-$9F
        elif p < 0x40: t[p] = p                # $20-$3F → identity
        elif p < 0x60: t[p] = p - 0x40         # $40-$5F → $00-$1F
        elif p < 0x80: t[p] = p - 0x20         # $60-$7F → $40-$5F
        elif p < 0xA0: t[p] = p                # $80-$9F → identity
        elif p < 0xC0: t[p] = p - 0x40         # $A0-$BF → $60-$7F
        else:          t[p] = p - 0x80         # $C0-$FF → $40-$7F
    return bytes(t)


def _build_scr_to_pet():
    t = bytearray(128)
    for sc in range(128):
        if   sc < 0x20: t[sc] = sc + 0x40     # $00-$1F → $40-$5F (lowercase)
        elif sc < 0x40: t[sc] = sc             # $20-$3F → identity (digits/punct)
        elif sc < 0x60: t[sc] = sc | 0x80      # $40-$5F → $C0-$DF (uppercase)
        else:           t[sc] = sc ^ 0xC0      # $60-$7F → $A0-$BF (as typed: SHIFT+SPACE $A0)
    return bytes(t)


PET_TO_SCR = _build_pet_to_scr()
SCR_TO_PET = _build_scr_to_pet()


@pytest.mark.parametrize("name,table", [("pet_to_scr", PET_TO_SCR),
                                        ("scr_to_pet", SCR_TO_PET)])
def test_codec_matches_its_table(io, name, table):
    cpu = make_cpu(io)
    got = []
    for val in range(len(table)):
        jsr(cpu, getattr(io, name), a=val)
        got.append(cpu.a)
    assert bytes(got) == table


@pytest.mark.parametrize("name,members", [("io_is_blank", {0x20, 0xA0, 0x09}),
                                          ("io_is_tab", {0xA0, 0x09})])
def test_white_space(io, name, members):
    """cse_io.md § io_is_blank / io_is_tab: Z = 1 for the source's white
    space (space, $A0, $09) / its tabs ($A0, $09); A, X, Y kept."""
    cpu = make_cpu(io)
    for val in (0x20, 0xA0, 0x09, 0x08, 0x0A, 0x21, 0x00, 0xFF):
        jsr(cpu, getattr(io, name), a=val, x=0x5A, y=0xA5)
        assert bool(cpu.p & 0x02) == (val in members), f"${val:02X}"
        assert (cpu.a, cpu.x, cpu.y) == (val, 0x5A, 0xA5), f"${val:02X}"


# ═══════════════════════════════════════════════════════════════════════════════
# io_putc / io_puts
# ═══════════════════════════════════════════════════════════════════════════════

def test_putc_advances_the_cursor_by_one(io):
    cpu = make_cpu(io)
    for col in (0, 20):
        cpu.memory[0xD3] = col
        jsr(cpu, io.io_putc, a=0x41)
        assert cpu.memory[0xD3] == col + 1


def test_putc_clamps_at_39_and_overwrites_there(io):
    cpu = make_cpu(io)
    cpu.memory[0xD3] = 39
    jsr(cpu, io.io_putc, a=0x41)     # 'a' → screen $01
    assert cpu.memory[0xD3] == 39
    assert cpu.memory[SCREEN + 39] == 0x01
    jsr(cpu, io.io_putc, a=0x42)     # 'b' → screen $02
    assert cpu.memory[0xD3] == 39
    assert cpu.memory[SCREEN + 39] == 0x02


def test_putc_converts_the_control_range_and_ff(io):
    """$00 → $80, $1F → $9F (ORA #$80); $FF → $7F (A - $80)."""
    cpu = make_cpu(io)
    for pet, scr in ((0x00, 0x80), (0x1F, 0x9F), (0xFF, 0x7F)):
        cpu.memory[0xD3] = 0
        jsr(cpu, io.io_putc, a=pet)
        assert cpu.memory[SCREEN] == scr, f"${pet:02X}"


@pytest.mark.parametrize("row", [0, 24])
def test_putc_writes_the_row_of_d6(io, row):
    cpu = make_cpu(io)
    cpu.memory[0xD6] = row
    jsr(cpu, io.io_sync)
    jsr(cpu, io.io_putc, a=0x41)  # 'a' → screen $01
    assert cpu.memory[row_addr(row)] == 0x01
    assert cpu.memory[row_addr(24 - row)] == 0x20, "another row written"


def test_puts_short_string(io):
    cpu = make_cpu(io)
    put_string(cpu, b"HI")
    jsr(cpu, io.io_puts, a=0x00, x=0x10)
    assert cpu.memory[SCREEN:SCREEN + 2] == b"\x08\x09"
    assert cpu.memory[0xD3] == 2


def test_puts_empty_string_does_not_advance_the_cursor(io):
    cpu = make_cpu(io)
    put_string(cpu, b"")
    cpu.memory[0xD3] = 12
    jsr(cpu, io.io_puts, a=0x00, x=0x10)
    assert cpu.memory[0xD3] == 12


def test_puts_over_length_string_clamps_at_39(io):
    """A 50-character string fills cols 0-39 of its row, no wrap."""
    cpu = make_cpu(io)
    put_string(cpu, b"0123456789" * 5)
    jsr(cpu, io.io_puts, a=0x00, x=0x10)
    assert cpu.memory[0xD3] == 39
    assert cpu.memory[SCREEN:SCREEN + 39] == (b"0123456789" * 4)[:39]
    assert cpu.memory[SCREEN + 40] == 0x20     # row 1 untouched


# ═══════════════════════════════════════════════════════════════════════════════
# io_puthex2 / io_puthex4 / io_putdec / io_putdec_pd / io_utoa
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("val,scr", [(0x00, b"00"), (0xA9, b"\x019"), (0xFF, b"\x06\x06")])
def test_puthex2(io, val, scr):
    """a-f are screen codes $01-$06."""
    cpu = make_cpu(io)
    jsr(cpu, io.io_puthex2, a=val)
    assert cpu.memory[SCREEN:SCREEN + 2] == scr
    assert cpu.memory[0xD3] == 2


@pytest.mark.parametrize("val,text", [(0x1234, b"1234"), (0xABCD, b"ABCD")])
def test_puthex4(io, val, text):
    cpu = make_cpu(io)
    jsr(cpu, io.io_puthex4, a=val & 0xFF, x=val >> 8)
    assert bytes(read_line_py(cpu, 0)) == text
    assert cpu.memory[0xD3] == 4


@pytest.mark.parametrize("val", [0, 10, 65535])
def test_putdec(io, val):
    cpu = make_cpu(io)
    jsr(cpu, io.io_putdec, a=val & 0xFF, x=val >> 8)
    assert screen_digits(cpu, len(str(val))) == str(val)
    assert cpu.memory[0xD3] == len(str(val))


@pytest.mark.parametrize("val", [0, 1000, 65535])
def test_putdec_pd_sec_is_a_5_char_space_padded_field(io, val):
    cpu = make_cpu(io)
    jsr(cpu, io.io_putdec_pd, a=val & 0xFF, x=val >> 8, carry=True)
    assert screen_digits(cpu, 5) == f"{val:5d}"
    assert cpu.memory[0xD3] == 5


def test_putdec_pd_clc_is_zero_suppressed_like_putdec(io):
    cpu = make_cpu(io)
    jsr(cpu, io.io_putdec_pd, a=42, x=0, carry=False)
    assert screen_digits(cpu, 3) == "42 "
    assert cpu.memory[0xD3] == 2


@pytest.mark.parametrize("val,offset", [(9, 4), (10, 3), (9999, 1), (10000, 0)])
def test_utoa_clc_returns_the_first_significant_digit(io, val, offset):
    cpu = make_cpu(io)
    jsr(cpu, io.io_utoa, a=val & 0xFF, x=val >> 8, carry=False)
    assert cpu.a == offset
    assert cpu.memory[io.dec_buf + offset:io.dec_buf + 5] == b"%d" % val


def test_utoa_sec_pads_leading_zeros_with_spaces(io):
    """A = 0; the value 0 keeps its last '0'."""
    cpu = make_cpu(io)
    for val, want in ((0, b"    0"), (99, b"   99"), (12345, b"12345")):
        jsr(cpu, io.io_utoa, a=val & 0xFF, x=val >> 8, carry=True)
        assert cpu.a == 0, val
        assert cpu.memory[io.dec_buf:io.dec_buf + 5] == want


def test_utoa_leaves_dec_buf_5_nul(io):
    """dec_buf[5] is a permanent NUL (asm_src.s reads dec_buf directly)."""
    cpu = make_cpu(io)
    jsr(cpu, io.io_utoa, a=0x34, x=0x12, carry=False)
    assert cpu.memory[io.dec_buf + 5] == 0


# ═══════════════════════════════════════════════════════════════════════════════
# io_repc / io_clear_eol
# ═══════════════════════════════════════════════════════════════════════════════

def test_repc_zero_count_writes_nothing(io):
    cpu = make_cpu(io)
    cpu.memory[0xD3] = 5
    jsr(cpu, io.io_repc, a=0x41, x=0)
    assert cpu.memory[0xD3] == 5
    assert cpu.memory[SCREEN + 5] == 0x20


def test_repc_writes_n_times(io):
    cpu = make_cpu(io)
    jsr(cpu, io.io_repc, a=0x41, x=3)
    assert cpu.memory[SCREEN:SCREEN + 4] == b"\x01\x01\x01\x20"
    assert cpu.memory[0xD3] == 3


def test_repc_255_clamps_at_39(io):
    """X = 255, the maximum, from col 38: cols 38 and 39, cursor at 39."""
    cpu = make_cpu(io)
    cpu.memory[0xD3] = 38
    jsr(cpu, io.io_repc, a=0x42, x=255)
    assert cpu.memory[SCREEN + 37:SCREEN + 41] == b"\x20\x02\x02\x20"
    assert cpu.memory[0xD3] == 39


@pytest.mark.parametrize("col", [20, 39])
def test_clear_eol_from_the_cursor(io, col):
    cpu = make_cpu(io)
    cpu.memory[SCREEN:SCREEN + COLS] = b"\x01" * COLS
    cpu.memory[0xD3] = col
    jsr(cpu, io.io_clear_eol)
    assert cpu.memory[SCREEN:SCREEN + COLS] == b"\x01" * col + b"\x20" * (COLS - col)
    assert cpu.memory[0xD3] == col


# ═══════════════════════════════════════════════════════════════════════════════
# io_getc / io_kbhit
# ═══════════════════════════════════════════════════════════════════════════════

# A stand-in GETIN at $FFE4: counts its calls at $3000 and returns 0
# until the count reaches $3001, then the byte at $3002.
_GETC_STUB = bytes([
    0xEE, 0x00, 0x30,           # INC $3000      ; bump counter
    0xAD, 0x00, 0x30,           # LDA $3000
    0xCD, 0x01, 0x30,           # CMP $3001      ; threshold
    0x90, 0x04,                 # BCC +4 → @zero
    0xAD, 0x02, 0x30,           # LDA $3002      ; the key
    0x60,                       # RTS
    0xA9, 0x00,                 # @zero: LDA #$00
    0x60,                       # RTS
])


def _install_getc_stub(cpu, threshold, key):
    cpu.memory[0xFFE4:0xFFE4 + len(_GETC_STUB)] = _GETC_STUB
    cpu.memory[0x3000] = 0                # counter
    cpu.memory[0x3001] = threshold & 0xFF # threshold
    cpu.memory[0x3002] = key & 0xFF       # returned key


def test_getc_loops_past_zero_and_returns_the_raw_byte(io):
    cpu = make_cpu(io)
    _install_getc_stub(cpu, threshold=5, key=0x91)   # CURSOR UP, unconverted
    jsr(cpu, io.io_getc)
    assert cpu.a == 0x91
    assert cpu.memory[0x3000] == 5


@pytest.mark.parametrize("count", [0, 255])
def test_kbhit_returns_c6_verbatim(io, count):
    cpu = make_cpu(io)
    cpu.memory[0xC6] = count
    jsr(cpu, io.io_kbhit)
    assert (cpu.a, cpu.x) == (count, 0)


# ═══════════════════════════════════════════════════════════════════════════════
# io_sync, io_init and the KERNAL's cells (cse_io.md § KERNAL Locations Used)
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("row", [0, 24])
def test_sync_sets_the_four_line_pointers(io, row):
    """$D1/$D2 the screen row, $F3/$F4 its colour row; $D3 kept."""
    cpu = make_cpu(io)
    cpu.memory[0xD3] = 15
    cpu.memory[0xD6] = row
    jsr(cpu, io.io_sync)
    lo, hi = row_addr(row) & 0xFF, row_addr(row) >> 8
    assert [cpu.memory[a] for a in (0xD1, 0xD2, 0xF3, 0xF4)] == [lo, hi, lo, hi + 0xD4]
    assert cpu.memory[0xD3] == 15


def test_no_output_call_moves_d6(io):
    cpu = make_cpu(io)
    cpu.memory[0xD6] = 12
    jsr(cpu, io.io_sync)
    put_string(cpu, b"HI")
    for addr, a, x in ((io.io_putc, 0x41, 0), (io.io_puts, 0x00, 0x10),
                       (io.io_puthex4, 0x34, 0x12), (io.io_putdec, 0xFF, 0xFF)):
        jsr(cpu, addr, a=a, x=x)
        assert cpu.memory[0xD6] == 12, f"${addr:04X}"


def test_io_init_sets_cc(io):
    """$CC = 1 (KERNAL cursor off): cse_io.md § IRQ Safety rests on it."""
    cpu = make_cpu(io)
    cpu.memory[0xCC] = 0
    jsr(cpu, io.io_init)
    assert cpu.memory[0xCC] == 1


# ═══════════════════════════════════════════════════════════════════════════════
# io_blip
# ═══════════════════════════════════════════════════════════════════════════════

def test_blip_sounds_and_ends_with_the_gate_off(io):
    """A tone (a non-zero frequency and volume), the gate off at the end;
    Y kept (Clobbers: A, X)."""
    cpu = make_cpu(io)
    cpu.memory[0xD418] = 0
    jsr(cpu, io.io_blip, y=0x5A)
    freq = cpu.memory[0xD400] | cpu.memory[0xD401] << 8
    assert freq != 0 and cpu.memory[0xD418] & 0x0F != 0, "silent"
    assert cpu.memory[0xD404] == 0x00, "gate not cleared"
    assert cpu.y == 0x5A


# ═══════════════════════════════════════════════════════════════════════════════
# The exported row tables and _io_scr_setup (screen.s, log.s, editor.s, …)
# ═══════════════════════════════════════════════════════════════════════════════

def test_scr_lo_hi_hold_the_25_row_addresses(io):
    cpu = make_cpu(io)
    got = [cpu.memory[io.scr_lo + r] | cpu.memory[io.scr_hi + r] << 8 for r in range(ROWS)]
    assert got == [row_addr(r) for r in range(ROWS)]


def test_io_scr_setup_points_io_scr_at_the_row(io):
    cpu = make_cpu(io)
    cpu.memory[0xD6] = 24
    jsr(cpu, io._io_scr_setup)
    assert cpu.memory[io._io_scr] | cpu.memory[io._io_scr + 1] << 8 == row_addr(24)
    assert cpu.memory[0xD6] == 24
