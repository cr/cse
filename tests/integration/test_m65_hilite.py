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

from m65emu.harness import flat
from test_m65_repl import M65Session
from test_m65_source_editor import edit, leave, load_source

COLOUR = 0xFF80000
DEFAULT, LABEL, KEYWORD, NUMBER, STRING, COMMENT, SYMBOL = 0, 1, 2, 3, 4, 5, 6
LOG_ERR, LOG_WARN, LOG_INFO = 7, 8, 9
CLASSES = 10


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
        s = y                                     # a run of # < > joins the
        while y < n and row[y] in (0x23, 0x3C, 0x3E):   # token after it
            y += 1
        if y == n:
            out += [DEFAULT] * (y - s)
            break
        c = row[y]
        if c == 0x3B:
            out += [COMMENT] * (n - s)
            break
        if c == 0x22:
            e = y + 1
            while e < n and row[e] != 0x22:
                e += 1
            e = min(e + 1, n)
            cls = STRING
        elif c in (0x24, 0x25) or is_digit(c):
            e = y + 1
            while e < n and (is_letter(row[e]) or is_digit(row[e])):
                e += 1
            cls = NUMBER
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
                cls = SYMBOL if e - s > 1 else DEFAULT     # one cell: a register
        else:
            e, cls = y + 1, DEFAULT
        out += [cls] * (e - s)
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
          b"\xa0lda #<$2233\xa0+ #>msg\r"
          b"\xa0// note\r"
          b"\xa0lda #%1010+3*(4)\r"
          b"\xa0\"unclosed\r")


def test_the_editors_rows_are_coloured_by_the_grammar(s):
    load_source(s, SOURCE)
    edit(s)
    check_rows(s, range(s.v("scr_ed_rows")))


def test_the_model_reads_hilite_mds_examples():
    """The oracle pinned to the doc (else the emulator tests could agree
    with a wrong model).  hilite.md's example: `main: lda #$01 ; go`."""
    text = [0x0D, 0x01, 0x09, 0x0E, 0x3A, 0x20, 0x0C, 0x04, 0x01, 0x20,
            0x23, 0x24, 0x30, 0x31, 0x20, 0x3B, 0x20, 0x07, 0x0F]
    assert classes(text) == ([LABEL] * 5 + [DEFAULT] + [KEYWORD] * 3 + [DEFAULT]
                             + [NUMBER] * 4 + [DEFAULT] + [COMMENT] * 4)
    # assembler_syntax.md: `;` is the only comment; `//` is two `/`, the
    # rest, wherever it stands
    after = [0x0C, 0x04, 0x01, 0x20, 0x2F, 0x2F, 0x20, 0x0F, 0x0E]   # lda // on
    assert classes(after) == [KEYWORD] * 3 + [DEFAULT] * 4 + [SYMBOL] * 2
    alone = [0x2F, 0x2F, 0x20, 0x0E, 0x0F]                           # // no
    assert classes(alone) == [DEFAULT] * 3 + [KEYWORD] * 2
    # `#<$2233` a number, `#>foo` a symbol, whole
    num = [0x0C, 0x04, 0x01, 0x20, 0x23, 0x3C, 0x24, 0x32, 0x32, 0x33, 0x33]
    assert classes(num) == [KEYWORD] * 3 + [DEFAULT] + [NUMBER] * 7
    sym = [0x0C, 0x04, 0x01, 0x20, 0x23, 0x3E, 0x06, 0x0F, 0x0F]
    assert classes(sym) == [KEYWORD] * 3 + [DEFAULT] + [SYMBOL] * 5
    # `jmp main.loop`'s operand a symbol, `sta $d020,x`'s `x` the rest (a
    # one-cell word: a register)
    jmp = [0x0A, 0x0D, 0x10, 0x20, 0x0D, 0x01, 0x09, 0x0E, 0x2E, 0x0C, 0x0F, 0x0F, 0x10]
    assert classes(jmp) == [KEYWORD] * 3 + [DEFAULT] + [SYMBOL] * 9
    sta = [0x13, 0x14, 0x01, 0x20, 0x24, 0x04, 0x30, 0x32, 0x30, 0x2C, 0x18]
    assert classes(sta) == [KEYWORD] * 3 + [DEFAULT] + [NUMBER] * 5 + [DEFAULT] * 2


def test_typing_recolours_the_row(s):
    load_source(s, SOURCE)
    edit(s)
    s.keys(b"\x11" * 10)                           # to the last line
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


MNEMONIC_COL = 24                              # repl.md § emit_dot (m65)


def fg(s):
    return s.v("theme_fg")


BYTE_COLS = 3 * 5 + 1                          # INSN_MAX columns and their blanks


def check_dot_row(s, r, col=MNEMONIC_COL):
    """repl.md § `d`: the address in the foreground, the byte columns
    in the comment colour, the instruction by the grammar from its
    column."""
    pal = [s.e.memory[s.cell("hl_pal") + k] for k in range(CLASSES)]
    got = colours(s, r)
    hex_ = col - BYTE_COLS
    assert got[:hex_] == [fg(s)] * hex_, f"row {r}: the address"
    assert got[hex_:col] == [pal[CL_COMMENT]] * BYTE_COLS, f"row {r}: the bytes"
    want = [pal[c] for c in classes(row(s, r), col)]
    assert got[col:] == want, f"row {r}: the instruction"


def dot_rows(s, prefix):
    return [r for r in range(s.height)
            if bytes(c & 0x7F for c in row(s, r)[:len(prefix)]) == prefix]


def test_the_disassemblers_rows_are_coloured(s):
    """repl.md § emit_dot_hl: `d`'s rows, and the `.` echo (which
    rewrites its row highlighted, as `d`)."""
    s.type(". lda #$01")
    s.type(". sta $d020,x")
    s.type(". jmp ($2000)")
    s.type("@ $2000")
    s.type("d")
    rows = dot_rows(s, b"\x32\x30\x30\x30\x3a\x2e")         # 2000:.
    assert len(rows) == 2, "the . echo's 2000:. row and d's"
    for r in [rows[0]] + list(range(rows[-1], rows[-1] + 3)):
        check_dot_row(s, r)
    assert colours(s, rows[0])[MNEMONIC_COL] != fg(s)   # the echo's mnemonic
    assert s.v("io_colour") == fg(s)


def rows_below(s, text):
    """The `AAAA:.` rows below the last row that reads `text`."""
    rows = [r.rstrip() for r in s.rows()]
    k = max(i for i, r in enumerate(rows) if r.endswith(text))
    return [i for i in range(k + 1, s.height)
            if rows[i][4:6] == ":." and rows[i][:4].isalnum()]


def test_the_trace_is_coloured(s):
    """repl.md § emit_dot, § hygiene_after_userland: the step panel's
    rows are highlighted, and keep it across the next steps; the `.`
    echo rows above keep theirs (screen.md `theme_apply`: the return
    from the program does not refill the colour RAM)."""
    s.call("theme_apply")                          # the palette a run returns to
    s.type("@ $3000")
    s.type(". ldx #$01")
    s.type(". inx")
    s.type(". inx")
    s.type(". rts")
    s.type("@ $3000")
    for _ in range(4):
        s.type("t")
    trace = rows_below(s, "3000:t")
    assert len(trace) >= 3
    for r in trace:
        check_dot_row(s, r)
    echoes = [r for r in range(s.height) if s.row(r).startswith("3000:.  a2")]
    assert echoes
    check_dot_row(s, echoes[-1])


def test_a_flat_rows_instruction_is_coloured_from_its_column(s):
    from test_m65_asm_src import assemble
    assert assemble(s, "\t.org 4.2000\rmain:\tlda main\r\trts\r") == 0
    s.type("d")
    col = MNEMONIC_COL + len("4.2000:.") - len("2000:.")   # `4.2000:.` is wider
    rows = dot_rows(s, b"\x34\x2e\x32\x30\x30\x30\x3a\x2e")   # 4.2000:.
    assert row(s, rows[-1])[col] & 0x7F == 0x0C            # the mnemonic's `l`
    check_dot_row(s, rows[-1], col)


def test_the_context_strip_keeps_the_repls_colours(s):
    """editor.md, the m65 bodies: the two REPL rows above the prompt,
    shown under the editor, with their colours (d's highlighting)."""
    s.type("@ $2000")
    s.type("d")
    rows = s.height
    edit(s)
    top = max(0, s.v("repl_cur_y") - 2)           # the REPL rows shown
    leave(s)
    want = [colours(s, r) for r in (top, top + 1)]
    assert any(c != fg(s) for c in want[0] + want[1]), "d's rows highlighted"
    edit(s)
    assert [colours(s, r) for r in (rows - 2, rows - 1)] == want


def log_rows(s, head):
    """The screen rows starting with `head` (screen codes, bit 7 masked)."""
    return [r for r in range(s.height)
            if bytes(c & 0x7F for c in row(s, r)[:len(head)]) == head]


def test_the_log_lines_take_their_levels_colour(s):
    """log.md § log_open: a `;?` row in the error class, `;!` in the
    warning class, `;` in the info class, the whole row; the prompt
    after each in the foreground (repl.md § show_prompt)."""
    s.type("x")                                    # a clear screen (the splash's
    spread(s)                                      #   rows were in the real palette)
    pal = [s.e.memory[s.cell("hl_pal") + k] for k in range(CLASSES)]
    s.type("zz")                                   # ;?cmd
    s.type("? 1")                                  # ; $01 ...
    s.e.memory[s.cell("ed_dirty")] = 1             # k warns, then asks
    s.start("k")                                   # ;!unsaved, ;!del src? y/n
    s.keys(b"N")
    for head, cls in ((b"\x3b\x3f", LOG_ERR), (b"\x3b\x21", LOG_WARN), (b"\x3b\x20", LOG_INFO)):
        rows = log_rows(s, head)
        assert rows, head
        for r in rows:
            assert colours(s, r) == [pal[cls]] * s.width, f"row {r}"
    r = s.v("io_cy")
    assert colours(s, r)[:5] == [fg(s)] * 5, "the prompt"


CL_STRING, CL_COMMENT = 4, 5


def check_m_row(s, r, prompt, chars):
    """repl.md § `m`: the address and `m` in the foreground, the bytes
    and the `;` in the comment colour, `chars` characters after it in
    the string colour (none: a flat row in 40 columns)."""
    pal = [s.e.memory[s.cell("hl_pal") + k] for k in range(CLASSES)]
    text = [c & 0x7F for c in row(s, r)]
    got = colours(s, r)
    n = len(prompt)
    end = text.index(0x3B) + 1 if chars else len(bytes(text).rstrip(b"\x20"))
    assert got[:n] == [fg(s)] * n, f"row {r}: the address"
    assert got[n:end] == [pal[CL_COMMENT]] * (end - n), f"row {r}: the bytes"
    assert got[end:end + chars] == [pal[CL_STRING]] * chars, f"row {r}: the characters"


@pytest.mark.parametrize("key, cols", [(None, 16), ("4", 8)])
def test_the_m_rows_are_coloured(s, key, cols):
    """An `m` row in 80 and in 40 columns (hilite.md § hl_comment /
    hl_string)."""
    if key:
        s.mode(key)
        spread(s)
    s.poke(0x3000, b"ABCDEFGHIJKLMNOP")
    s.type("m $3000")
    rows = [r for r in range(s.height) if s.row(r).startswith("3000:m")]
    assert rows
    check_m_row(s, rows[-1], "3000:m", cols)


def test_a_flat_m_row_in_40_columns_colours_its_bytes(s):
    """repl.md § Banks: no character column; the bytes in the comment
    colour."""
    s.mode("4")
    spread(s)
    s.type("m 4.2000")
    rows = [r for r in range(s.height) if s.row(r).startswith("4.2000:m")]
    assert rows
    check_m_row(s, rows[-1], "4.2000:m", 0)
