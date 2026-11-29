"""test_m65_source_editor.py — the source editor and LINE_MAX on the m65 PRG.

Owner: doc/modules/editor.md

Contract source: [doc/modules/editor.md § On m65: the layout follows the mode](../../doc/modules/editor.md#on-m65-the-layout-follows-the-mode),
[doc/modules/gap_buffer.md](../../doc/modules/gap_buffer.md) (*On m65*: the
source region, `LINE_MAX`), [doc/modules/asm_src.md § Caveats](../../doc/modules/asm_src.md#caveats),
[doc/platform_layer.md § Screen save](../../doc/platform_layer.md#screen-save).

The debug m65 PRG, cold-started and driven through main_loop as in
test_m65_repl.py; RUN/STOP ($03 in the typing queue) enters and leaves
the editor.  The editor's logic is one source for both platforms: the
contract matrices (editor_cap.py, editor_clip.py) and the key sequences
run in full on the c64 (test_editor.py); here run what m65 changes —
the layout per mode, the source in bank 2, the 79 cap, the 47-row view,
the colour RAM and the DMA screen save, a mode change between visits —
and matrix representatives that cross the bank-2 far pointers.  One ROM:
the editor reads keys through GETIN, which test_m65_editor.py pins on
both.
"""

import re

import pytest

import editor_clip
from editor_cap import Ed, cases
from m65emu.harness import TEXT_MODES as MODES, flat
from test_m65_repl import M65Session

STOP, ESC = 0x03, 0x1B
ST_REPL, ST_EDIT = 1, 2
SRC_LO, SRC_HI = 0x4000, 0xC000          # the source region's offsets, bank 2
COLOUR = 0xFF80000                       # colour RAM, flat


@pytest.fixture
def s(cse_m65_prg, m65_snapshot):
    return M65Session(cse_m65_prg, m65_snapshot)


def in_mode(s, name):
    key, width, height, _ = MODES[name]
    if name != "80x25":
        s.mode(key)
    assert (s.width, s.height) == (width, height)
    return width, height


def raw(s, r):
    width = s.width
    base = flat(s.v("scr_bank"), 0x0800 + r * width)
    return [s.e.memory.read_flat(base + c) for c in range(width)]


def edit(s):
    s.keys(bytes([STOP]))
    assert s.v("state") == ST_EDIT


def leave(s):
    s.keys(bytes([STOP]))
    assert s.v("state") == ST_REPL


def source(s):
    """The buffer's text, pre-gap then post-gap, read in bank 2."""
    m = s.e.memory

    def span(a, b):
        return bytes(m.read_flat(flat(2, k)) for k in range(a, b))
    return span(s.w("buf_base"), s.w("gap_lo")) + span(s.w("gap_hi"), SRC_HI)


def put_source(s, text):
    """Lines into the buffer as a load inserts them (gb_insert), cursor at the end."""
    s.call("ed_ensure_init")
    for ch in text:
        s.call("gb_insert", a=ch)


def load_source(s, text):
    """put_source, then rewound as ed_load_source leaves it: the gap at
    the start, the view at the top."""
    put_source(s, text)
    for _ in text:
        s.call("gb_cursor_left")
    top = s.cell("ed_top_ptr")
    s.e.memory[top], s.e.memory[top + 1] = s.e.memory[s.cell("buf_base")], \
        s.e.memory[s.cell("buf_base") + 1]


class M65Ed(Ed):
    """The m65 editor: M65Emu, keys through main_loop, in a mode."""

    def __init__(self, s, name, cap):
        in_mode(s, name)
        self.s, self.cap, self.last_col = s, cap, cap

    def load(self, text):
        load_source(self.s, text)
        self.s.e.memory[self.s.cell("ed_dirty")] = 0
        edit(self.s)

    def press(self, keys):
        s = self.s
        cpu, blip, n = s.e.cpu, s.e.sym("io_blip"), [0]
        step = cpu.step

        def watched():
            if cpu.pc == blip:
                n[0] += 1
            step()
        cpu.step = watched
        try:
            for k in keys:
                s.keys(bytes([k]))
        finally:
            del cpu.step
        return n[0]

    def buffer(self):
        return source(self.s)

    def cell(self, name):
        return self.s.v(name)

    def word(self, name):
        return self.s.w(name)

    def row(self, r):
        return raw(self.s, r)

    def cursor(self):
        return self.s.v("io_cy"), self.s.v("io_cx")

    def status(self):
        return raw(self.s, self.s.height - 3)


# ── the layout ─────────────────────────────────────────────────────

@pytest.mark.parametrize("name", list(MODES))
def test_layout_status_bar_and_context_rows(s, name):
    width, height = in_mode(s, name)
    s.type("? 1")
    s.type("? 2")
    cy = s.v("io_cy")
    above = [s.row(cy - 2), s.row(cy - 1)]
    edit(s)
    assert s.v("scr_ed_rows") == height - 3
    bar = raw(s, height - 3)
    assert all(c & 0x80 for c in bar), "the status bar is reversed"
    text = s.row(height - 3)
    assert text[width - 21:width - 7] == "free:2000-bfff"
    assert text[width - 7:] == "   1,09"            # line 1, the seeded tab's col 9
    assert text[:width - 21].strip() == ""
    assert [s.row(height - 2), s.row(height - 1)] == above
    assert s.v("io_cy") == 0 and s.v("io_cx") == 8   # the cursor after the seed tab


def test_typed_text_lands_in_bank_2_and_renders(s):
    """The smart colon strips the seed tab and RETURN indents (editor.md
    § Tab character), in bank 2."""
    for k in range(SRC_LO, SRC_HI, 0x0400):          # bank 0's program region: a pattern
        s.e.memory.write_flat(flat(0, k), 0xA5)
    edit(s)
    s.keys(b"START:\rRTS")
    assert source(s) == b"START:\r\xa0RTS"
    assert s.row(0) == "start:"
    assert s.row(1) == "        rts"
    assert all(s.e.memory.read_flat(flat(0, k)) == 0xA5 for k in range(SRC_LO, SRC_HI, 0x0400))
    assert SRC_LO <= s.w("buf_base") < SRC_HI


def test_workend_is_the_program_regions_end(s):
    edit(s)
    s.keys(b"NOP")
    leave(s)
    s.type("? workend")
    s.find(r'^; \$bfff  49151  %1011111111111111  "\.\."$')


# ── the 79 cap and the matrices' representatives ──────────────────

CAP_CASES = [c for c in cases(79) if c.name in (
    "printable at the end, would pass",              # RIGHT stops at 79, the refusal there
    "TAB before text, would pass",                   # the tab stop's jump past 79
    "DEL join under a long line",                    # the cursor clamped at 79
    "find a hidden match rests on the '>'")]         # the capped column at 79, bank 2


@pytest.mark.parametrize("case", CAP_CASES, ids=[c.name for c in CAP_CASES])
def test_the_line_cap(s, case):
    M65Ed(s, "80x25", 79).check(case)


CLIP_CASES = [c for c in editor_clip.CASES if c.name in (
    "the selection runs down to the cursor",         # 80-column row inversion
    "cut a block, then paste it two lines down",
    "copy, then swap up",                            # the clipboard below the text, bank 2
    "copy the last line adds its CR",                # the CR written below the text
    "undo a block move up brings the mark back",     # the undo record
    "find wraps to the start",                       # the match before the cursor
    "a find below the view scrolls it")]             # the prompt field, the search in bank 2


@pytest.mark.parametrize("case", CLIP_CASES, ids=[c.name for c in CLIP_CASES])
def test_the_clipboard(s, case):
    """editor.md § Clipboard and line moves, MEGA + the letters."""
    editor_clip.check(M65Ed(s, "80x25", 79), case)


def test_return_on_the_bottom_row_of_47(s):
    """80 x 50: ED_ROWS 47, the only m65 row count that is not 22.  The
    row scrolls (`row_copy`'s DMA) keep the status bar and the context
    rows, and UP past the top scrolls back."""
    editor_clip.return_on_the_bottom_row(M65Ed(s, "80x50", 79), 47, 80, 3)


# ── a long line in 40 columns, and a mode change between visits ────

def test_a_long_line_in_40_columns(s):
    """A 68-column line, the cursor at its end in 80 columns: in 40 the
    cursor comes back at the line's start, `>` (not reversed) in col 39,
    and the line cannot grow (editor.md § On m65, *Line length*,
    *Entering after a mode change*)."""
    line = b"\xa0" + b"Y" * 60
    load_source(s, line)
    edit(s)
    s.keys(bytes([editor_clip.END]))
    assert s.v("ed_cur_col") == 68
    leave(s)
    s.mode("4")
    edit(s)
    assert (s.v("ed_cur_col"), s.v("io_cy"), s.v("io_cx")) == (0, 0, 0)
    assert raw(s, 0)[39] == 0x3E
    s.keys(b"\x11Z")                                  # DOWN: stays on line 1; Z refused
    assert source(s) == line


def test_a_cursor_below_the_last_row_comes_back_on_entry(s):
    """A cursor on row 40 (80 x 50) makes its line the top when the
    editor opens in 80 x 25."""
    s.mode("5")
    load_source(s, b"\r".join(b"L%d" % k for k in range(41)))
    edit(s)
    s.keys(b"\x11" * 40)
    assert s.w("ed_cur_line") == 40 and s.w("ed_top_line") == 0
    leave(s)
    s.mode("8")
    edit(s)
    assert s.w("ed_top_line") == 40
    assert s.v("io_cy") == 0
    assert s.row(0).strip() == "l40"
    s.keys(b"\x91")                                   # up: scrolls one line back
    assert s.w("ed_top_line") == 39 and s.row(0).strip() == "l39"


# ── the screen save, the mode keys ────────────────────────────────

@pytest.mark.parametrize("name", ["40x25", "80x50"])
def test_the_repl_screen_and_colours_are_saved_and_restored(s, name):
    """platform_layer.md § Screen save; editor.md § Caveats: the save
    carries the colour RAM; the editor's screen starts in the foreground
    colour, but for the context strip's two rows, the REPL rows'
    colours; leaving restores every cell, colour and the cursor."""
    width, height = in_mode(s, name)
    m, n = s.e.memory, width * height
    scr = flat(s.v("scr_bank"), 0x0800)
    for k in range(n):
        m.write_flat(scr + k, (k * 7 + 3) & 0x7F)
        m.write_flat(COLOUR + k, k % 15)
    cy, cx = height // 2, 5
    m[s.cell("io_cy")], m[s.cell("io_cx")] = cy, cx
    s.call("cursor_show")                             # as main_loop shows it, idle
    chars = [m.read_flat(scr + k) for k in range(n)]
    edit(s)
    fg = s.v("theme_fg")
    strip = (height - 2) * width
    assert all(m.read_flat(COLOUR + k) == fg for k in range(strip))
    top = (cy - 2) * width                            # the REPL rows shown
    assert [m.read_flat(COLOUR + strip + k) for k in range(2 * width)] == \
        [(top + k) % 15 for k in range(2 * width)]
    s.keys(b"X")
    leave(s)
    assert [m.read_flat(scr + k) for k in range(n)] == chars
    assert [m.read_flat(COLOUR + k) for k in range(n)] == [k % 15 for k in range(n)]
    assert (s.v("io_cy"), s.v("io_cx")) == (cy, cx)


def test_esc_mode_keys_switch_nothing_in_the_editor(s):
    edit(s)
    s.keys(bytes([ESC]) + b"4")
    assert (s.width, s.height) == (80, 25)
    assert s.v("state") == ST_EDIT
    leave(s)
    s.mode("5")                                       # the REPL still switches
    assert s.height == 50


# ── the assembler and warn_long_lines at LINE_MAX ─────────────────

def test_the_assembler_reads_79_characters(s):
    put_source(s, b"\xa0NOP ;" + b"C" * 73 + b"\r")   # 79 bytes: read whole
    put_source(s, b"\xa0NOP ;" + b"D" * 74 + b"\r")   # 80: truncated
    s.type("a")
    rows = s.screen()
    assert ";!2: truncated" in rows
    assert ";!1: truncated" not in rows


@pytest.mark.parametrize("tab", [0xA0, 0x09], ids=["a0", "09"])
def test_warn_long_lines_past_79(s, tab):
    put_source(s, bytes([tab]) + b"E" * 71 + b"\r")    # 79 columns: no warning
    put_source(s, bytes([tab]) + b"F" * 72 + b"\r")    # 80
    s.call("warn_long_lines")
    text = s.screen()
    assert re.search(r";!long L2\b", text)
    assert not re.search(r";!long L1\b", text)


# ── the MEGA65's TAB key (TODO § Bugs › m65, fixed 2026-11-20) ──────

def test_the_mega65_tab_key_inserts_the_real_tab(s):
    """TAB reaches GETIN as $09 (m65_keys.json) and the editor stores
    it; SHIFT+SPACE stores $A0; both are tabs (editor.md § Tab
    character)."""
    edit(s)
    s.keys(bytes([0x09]) + b"A" + bytes([0xA0]) + b"B")
    assert source(s) == b"\xa0\x09A\xa0B"             # the seed tab, TAB's, SHIFT+SPACE's
    assert s.v("ed_cur_col") == 25


def test_the_tab_key_does_nothing_at_the_prompt(s):
    """main.md § REPL mode keys: $09 is not a printable character in
    the REPL; SHIFT+SPACE types $A0 there as before."""
    cy = s.v("io_cy")
    s.keys(b"XY")
    plain = raw(s, cy)
    s.keys(bytes([0x14] * 2) + b"X" + bytes([0x09]) + b"Y")    # DEL x2, with TAB
    assert raw(s, cy) == plain
