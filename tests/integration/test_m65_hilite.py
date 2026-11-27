"""test_m65_hilite.py — syntax highlighting on the m65 PRG.

Owner: doc/modules/hilite.md

Contract source: [hilite.md § The grammar](../../doc/modules/hilite.md#the-grammar)
and [screen.md § The highlighting palette](../../doc/modules/screen.md#the-highlighting-palette-m65).

The real editor and REPL on M65Emu.  For each row the expected classes
come from a model of the grammar run on the row's own screen codes (the
lexer's input is the screen), and every colour cell is checked against
hl_pal: after a load, after typing, after the view scrolls both ways
(the editor), and for `d`'s rows (the disassembler, Phase H4).
"""

import pytest

from m65emu.harness import TEXT_MODES as MODES, flat
from test_m65_repl import M65Session
from test_m65_source_editor import in_mode as _in_mode, edit, load_source

COLOUR = 0xFF80000
DEFAULT, LABEL, KEYWORD, NUMBER, STRING, COMMENT, SYMBOL = 0, 1, 2, 3, 4, 5, 8
CLASSES = 9


def is_letter(c):
    return 0x01 <= c <= 0x1A or 0x41 <= c <= 0x5A


def is_digit(c):
    return 0x30 <= c <= 0x39


def classes(row, start=0):
    """hilite.md § The grammar on a row of screen codes (bit 7 masked),
    from column `start`: one class per cell from there.  The text ends at
    the last non-blank cell (the editor's sources here have no trailing
    blanks); the padding after it is the default class."""
    row = [c & 0x7F for c in row]
    width = len(row)
    n = width
    while n > start and row[n - 1] == 0x20:
        n -= 1
    out, y, kw = [], start, False
    while y < n:
        c = row[y]
        if c == 0x3B or (c == 0x2F and y + 1 < n and row[y + 1] == 0x2F):
            out += [COMMENT] * (n - y)
            break
        if c == 0x22:
            e = y + 1
            while e < n and row[e] != 0x22:
                e += 1
            e = min(e + 1, n)
            out += [STRING] * (e - y)
        elif c in (0x24, 0x25) or is_digit(c):
            e = y + 1
            while e < n and (is_letter(row[e]) or is_digit(row[e])):
                e += 1
            out += [NUMBER] * (e - y)
        elif is_letter(c) or c == 0x2E:
            e = y + 1
            while e < n and (is_letter(row[e]) or is_digit(row[e]) or row[e] == 0x2E):
                e += 1
            if e < n and row[e] == 0x3A:
                e += 1
                cls = LABEL
            elif not kw:
                cls, kw = KEYWORD, True
            else:
                cls = SYMBOL if e - y > 1 else DEFAULT     # one cell: a register
            out += [cls] * (e - y)
        else:
            e = y + 1
            out.append(DEFAULT)
        y = e
    return out + [DEFAULT] * (width - max(n, start))


def spread(s):
    """Nine distinct colours in hl_pal, so a wrong class shows as a wrong
    colour (the real palette has six classes in the foreground).  Every
    restore_colors (a mode switch) recomputes it: spread again after."""
    for k in range(CLASSES):
        s.e.memory[s.cell("hl_pal") + k] = 2 + k


@pytest.fixture
def s(cse_m65_prg, m65_snapshot):
    s = M65Session(cse_m65_prg, m65_snapshot)
    spread(s)
    return s


def in_mode(s, name):
    _in_mode(s, name)
    spread(s)


def row(s, r):
    base = flat(s.v("scr_bank"), 0x0800 + r * s.width)
    return [s.e.memory.read_flat(base + c) for c in range(s.width)]


def colours(s, r):
    return [s.e.memory.read_flat(COLOUR + r * s.width + c) for c in range(s.width)]


def check_rows(s, rows, start=0):
    pal = [s.e.memory[s.cell("hl_pal") + k] for k in range(CLASSES)]
    for r in rows:
        want = [pal[c] for c in classes(row(s, r), start)]
        assert colours(s, r)[start:] == want, f"row {r}"


SOURCE = (b"main:\xa0lda #$01\xa0; a comment\r"
          b".loop:\xa0sta $d020,x\r"
          b"\xa0.org $c000\r"
          b"msg:\xa0.str \"hi; there\"\xa0// two\r"
          b"\xa0jmp main.loop\r"
          b"\xa0lda msg,y\xa0; sym, reg\r"
          b"\xa0lda #%1010+3*(4)\r"
          b"\xa0\"unclosed\r")


@pytest.mark.parametrize("name", list(MODES))
def test_the_editors_rows_are_coloured_by_the_grammar(s, name):
    in_mode(s, name)
    load_source(s, SOURCE)
    edit(s)
    check_rows(s, range(s.v("scr_ed_rows")))


def test_the_model_reads_the_example_as_documented():
    """hilite.md's example: `main: lda #$01 ; go`."""
    text = [0x0D, 0x01, 0x09, 0x0E, 0x3A, 0x20, 0x0C, 0x04, 0x01, 0x20,
            0x23, 0x24, 0x30, 0x31, 0x20, 0x3B, 0x20, 0x07, 0x0F]
    assert classes(text) == ([LABEL] * 5 + [DEFAULT] + [KEYWORD] * 3 + [DEFAULT] * 2
                             + [NUMBER] * 3 + [DEFAULT] + [COMMENT] * 4)


def test_the_model_reads_symbols_and_registers():
    """hilite.md: `jmp main.loop`'s operand a symbol, `sta $d020,x`'s `x`
    the rest (a one-cell word: a register)."""
    jmp = [0x0A, 0x0D, 0x10, 0x20, 0x0D, 0x01, 0x09, 0x0E, 0x2E, 0x0C, 0x0F, 0x0F, 0x10]
    assert classes(jmp) == [KEYWORD] * 3 + [DEFAULT] + [SYMBOL] * 9
    sta = [0x13, 0x14, 0x01, 0x20, 0x24, 0x04, 0x30, 0x32, 0x30, 0x2C, 0x18]
    assert classes(sta) == [KEYWORD] * 3 + [DEFAULT] + [NUMBER] * 5 + [DEFAULT] * 2


def test_typing_recolours_the_row(s):
    load_source(s, SOURCE)
    edit(s)
    s.keys(b"\x11" * 8)                            # to the last line
    s.keys(b"\xa0rts ;x")
    check_rows(s, range(s.v("scr_ed_rows")))


def test_the_scrolls_keep_the_colours_with_the_rows(s):
    lines = b"".join(b"\xa0lda #$%02x\xa0; %d\r" % (k, k) for k in range(40))
    load_source(s, b".org $2000\r" + lines)
    edit(s)
    rows = s.v("scr_ed_rows")
    s.keys(b"\x11" * (rows + 3))                   # down past the view: scrolls up
    check_rows(s, range(rows))
    s.keys(b"\x91" * (rows + 2))                   # back up: scrolls down
    check_rows(s, range(rows))


ADDR, BYTES = 6, 7
MNEMONIC_COL = 24                              # repl.md § emit_dot (m65)


def check_dot_row(s, r):
    """repl.md § emit_dot: `AAAA:.` in the address class, the byte
    columns in the bytes class, the instruction by the grammar from the
    mnemonic's column."""
    pal = [s.e.memory[s.cell("hl_pal") + k] for k in range(CLASSES)]
    got = colours(s, r)
    assert got[:6] == [pal[ADDR]] * 6, f"row {r}: the address"
    assert got[6:MNEMONIC_COL] == [pal[BYTES]] * (MNEMONIC_COL - 6), f"row {r}: the bytes"
    want = [pal[c] for c in classes(row(s, r), MNEMONIC_COL)]
    assert got[MNEMONIC_COL:] == want, f"row {r}: the instruction"


@pytest.mark.parametrize("name", list(MODES))
def test_the_disassemblers_rows_are_coloured(s, name):
    in_mode(s, name)
    s.type(". lda #$01")
    s.type(". sta $d020,x")
    s.type(". jmp ($2000)")
    s.type("@ $2000")
    s.type("d")
    rows = [r for r in range(s.height)
            if bytes(c & 0x7F for c in row(s, r)[:6]) == b"\x32\x30\x30\x30\x3a\x2e"]
    assert rows, "no 2000:. row"
    first = rows[-1]
    for r in range(first, first + 3):
        check_dot_row(s, r)
    assert s.v("io_colour") == s.v("theme_fg")
