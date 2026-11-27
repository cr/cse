"""test_m65_display.py — the display on the m65 PRG.

Owner: doc/modules/screen.md

Contract source: [doc/modules/screen.md § Interface](../../doc/modules/screen.md#interface)
(*On m65*) and [doc/platform_layer.md § Display](../../doc/platform_layer.md#display).

The debug m65 PRG installed on each post-boot snapshot.  A mode is set
as screen_mode_set sets it; screen.s's routines are called with
B = CSE_BP.

- vic_reset writes the mode's recorded VIC-IV register set back
  (tests/fixtures/golden/m65_editor.json, vic_modes) and keeps the
  screen's content; the character set stays the lower/upper-case one.
- restore_colors: border and background, the colour RAM of the mode
  (width x height at the colour RAM), the KERNAL's text colour.
- reset_screen, scroll_up, newline, cursor_show in each mode's bank.
- kernal_screen_reset ends a program's quote mode and window and
  drops the keys typed meanwhile.
- screen_mode_set round trips 4 -> 5 -> 8.
- hygiene_after_userland: the SID gates off, CSE's SYSFLAGS bits set.
"""

import json
import pathlib

import pytest

from m65emu import M65Emu
from m65emu.harness import CSE_BP, TEXT_MODES as MODES, flat

ROOT = pathlib.Path(__file__).resolve().parents[2]
EDITOR = json.loads((ROOT / "tests" / "fixtures" / "golden"
                     / "m65_editor.json").read_text())
BSOUT, PLOT, SCRORG, SYSFLAGS = 0xFFD2, 0xFFF0, 0xFFED, 0xFF47
ESC = 0x1B
COLOUR = 0xFF80000
@pytest.fixture
def emu(cse_m65_prg, m65_snapshot):
    emu = M65Emu(m65_snapshot)
    emu.install_prg(*cse_m65_prg)
    emu.rom = m65_snapshot["state"]["rom"]
    return emu


def call(emu, name, **regs):
    emu.jsr(emu.sym(name), b=CSE_BP, **regs)


def kernal(emu, entry, **regs):
    emu.jsr(entry, b=0, **regs)


def set_mode(emu, name):
    call(emu, "screen_mode_set", a=ord(MODES[name][0]))


def screen(emu, name):
    _, width, height, bank = MODES[name]
    return bytes(emu.memory.read_flat(flat(bank, 0x0800 + k)) for k in range(width * height))


def fill_screen(emu, name, pattern):
    _, width, height, bank = MODES[name]
    for k in range(width * height):
        emu.memory.write_flat(flat(bank, 0x0800 + k), pattern(k))


def vic(emu, regs):
    return {r: emu.memory[0xD000 + int(r[2:], 16)] for r in regs}


def recorded_vic(emu, name):
    for rom in EDITOR["roms"]:
        if rom["rom"] == emu.rom:
            return rom["vic_modes"][name]
    pytest.skip(f"no editor recording for {emu.rom}")


# ── screen_mode_set and vic_reset ──────────────────────────────────

@pytest.mark.parametrize("name", list(MODES))
def test_screen_mode_set_switches_and_reads_the_geometry(emu, name):
    set_mode(emu, name)
    _, width, height, bank = MODES[name]
    m = emu.memory
    assert (m[emu.cell("scr_width")], m[emu.cell("scr_height")]) == (width, height)
    assert m[emu.cell("scr_bank")] == bank
    want = recorded_vic(emu, name)
    assert vic(emu, want) == want


def test_screen_mode_set_round_trip(emu):
    for name in ("40x25", "80x50", "80x25"):
        set_mode(emu, name)
        assert emu.memory[emu.cell("scr_width")] == MODES[name][1]


@pytest.mark.parametrize("name", list(MODES))
def test_vic_reset_writes_the_modes_set_and_keeps_the_screen(emu, name):
    set_mode(emu, name)
    fill_screen(emu, name, lambda k: (k * 7) & 0x7F)
    before = screen(emu, name)
    m = emu.memory
    m[0xD031], m[0xD016], m[0xD011] = 0x00, 0x18, 0x3B   # 40 cols, multicolour, bitmap
    m[0xD01A], m[0xD015] = 0x00, 0xFF                    # raster IRQ off, sprites on
    call(emu, "vic_reset")
    want = recorded_vic(emu, name)
    assert vic(emu, want) == want
    assert m[0xD015] == 0
    assert m[0xD069] == 0x18                             # lower/upper-case set
    assert screen(emu, name) == before


# ── colours, clear, scroll, newline, cursor ────────────────────────

@pytest.mark.parametrize("name", list(MODES))
def test_restore_colors_fills_the_modes_colour_ram(emu, name):
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    m = emu.memory
    for k in range(width * height + 8):
        m.write_flat(COLOUR + k, 0x0F)
    m[emu.cell("theme_border")], m[emu.cell("theme_bg")], m[emu.cell("theme_fg")] = 2, 6, 7
    call(emu, "restore_colors")
    assert (m[0xD020] & 0x0F, m[0xD021] & 0x0F) == (2, 6)
    assert all(m.read_flat(COLOUR + k) & 0x0F == 7 for k in range(width * height))
    assert m.read_flat(COLOUR + width * height) == 0x0F  # nothing past the screen
    kernal(emu, PLOT, x=3, y=4, carry=False)
    kernal(emu, BSOUT, a=ord("Q"))                       # the KERNAL's colour is the theme's
    assert m.read_flat(COLOUR + 3 * width + 4) & 0x0F == 7


@pytest.mark.parametrize("name", list(MODES))
def test_reset_screen_clears_the_mode_and_homes(emu, name):
    set_mode(emu, name)
    fill_screen(emu, name, lambda k: 0x41)
    m = emu.memory
    m[emu.cell("io_cx")], m[emu.cell("io_cy")] = 9, 9
    call(emu, "reset_screen")
    assert set(screen(emu, name)) == {0x20}
    assert (m[emu.cell("io_cx")], m[emu.cell("io_cy")]) == (0, 0)


@pytest.mark.parametrize("name", list(MODES))
def test_scroll_up_moves_the_rows_in_the_modes_bank(emu, name):
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    fill_screen(emu, name, lambda k: 1 + (k // width) % 60)  # row r holds 1 + r
    m = emu.memory
    m[emu.cell("io_cy")] = height - 1
    call(emu, "scroll_up")
    s = screen(emu, name)
    for row in range(height - 1):
        assert set(s[row * width:(row + 1) * width]) == {1 + (row + 1) % 60}, row
    assert set(s[(height - 1) * width:]) == {0x20}
    assert m[emu.cell("io_cy")] == height - 1       # the cursor: newline's


@pytest.mark.parametrize("name", list(MODES))
def test_newline_at_the_last_row_scrolls(emu, name):
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    fill_screen(emu, name, lambda k: 1 + (k // width) % 60)
    m = emu.memory
    m[emu.cell("io_cy")], m[emu.cell("io_cx")] = height - 1, 5
    call(emu, "newline")
    assert (m[emu.cell("io_cy")], m[emu.cell("io_cx")]) == (height - 1, 0)
    assert set(screen(emu, name)[(height - 1) * width:]) == {0x20}


@pytest.mark.parametrize("name", list(MODES))
def test_cursor_show_inverts_the_cell_in_the_modes_bank(emu, name):
    set_mode(emu, name)
    _, width, height, bank = MODES[name]
    m = emu.memory
    row, col = height - 1, width - 1
    cell = flat(bank, 0x0800 + row * width + col)
    m.write_flat(cell, 0x01)
    m[emu.cell("io_cy")], m[emu.cell("io_cx")] = row, col
    call(emu, "cursor_show")
    assert m.read_flat(cell) == 0x81
    call(emu, "cursor_hide")
    assert m.read_flat(cell) == 0x01


# ── kernal_screen_reset ────────────────────────────────────────────

def test_kernal_screen_reset_ends_quote_mode_and_the_window(emu):
    set_mode(emu, "80x25")
    for row, col, key in ((2, 3, "T"), (10, 40, "B")):   # a program's window
        kernal(emu, PLOT, x=row, y=col, carry=False)
        kernal(emu, BSOUT, a=ESC)
        kernal(emu, BSOUT, a=ord(key))
    kernal(emu, BSOUT, a=0x22)                           # and quote mode
    emu.inject_key(ord("K"))                             # typed while the program ran
    call(emu, "kernal_screen_reset")
    call(emu, "io_kbhit")
    assert emu.a == 0                                    # dropped, as the c64's $C6 = 0
    kernal(emu, SCRORG)
    assert (emu.x, emu.y) == (79, 24)                    # the full screen
    kernal(emu, PLOT, x=12, y=5, carry=False)
    kernal(emu, BSOUT, a=0x1D)                           # cursor right: moves
    assert emu.memory.read_flat(0x0800 + 12 * 80 + 5) == 0x20


# ── hygiene_after_userland ─────────────────────────────────────────

def test_hygiene_gates_the_sid_and_sets_cses_sysflags(emu):
    set_mode(emu, "80x25")
    m = emu.memory
    kernal(emu, SYSFLAGS, a=0x00, carry=False)           # the run premise's
    for reg in (0xD404, 0xD40B, 0xD412):
        m[reg] = 0x11
    call(emu, "hygiene_after_userland")
    assert all(m[reg] == 0 for reg in (0xD404, 0xD40B, 0xD412))
    kernal(emu, SYSFLAGS, carry=True)
    assert emu.a & 0xA0 == 0xA0                          # raw F-keys, Mega+Shift locked


# ── the default theme ──────────────────────────────────────────────

def test_the_default_theme_is_concrete(emu):
    """The m65's default THEME is CONCRETE, fbf: light grey on dark grey,
    where the highlighting reads best (screen.md § Theme System)."""
    call(emu, "theme_init")
    m = emu.memory
    assert (m[emu.cell("theme_border")], m[emu.cell("theme_bg")],
            m[emu.cell("theme_fg")]) == (0xF, 0xB, 0xF)


# ── colour per cell (cse_io.md § Colour on m65; Phase H1) ──────────

def colours(emu, name):
    _, width, height, _ = MODES[name]
    return bytes(emu.memory.read_flat(COLOUR + k) for k in range(width * height))


def fill_colours(emu, name, pattern):
    _, width, height, _ = MODES[name]
    for k in range(width * height):
        emu.memory.write_flat(COLOUR + k, pattern(k))


def at(emu, name, row, col):
    m = emu.memory
    m[emu.cell("io_cx")], m[emu.cell("io_cy")] = col, row
    return row * MODES[name][1] + col


@pytest.mark.parametrize("name", list(MODES))
def test_the_terminal_writes_io_colour_with_each_cell(emu, name):
    """io_putc, io_puthex2's digits and io_clear_eol's spaces store
    io_colour into the cell's colour RAM byte; nothing else changes."""
    set_mode(emu, name)
    width = MODES[name][1]
    m = emu.memory
    fill_colours(emu, name, lambda k: 0x0E)
    m[emu.cell("io_colour")] = 0x05
    k = at(emu, name, 3, 5)
    call(emu, "io_putc", a=0x41)
    call(emu, "io_puthex2", a=0x3C)
    got = colours(emu, name)
    assert got[k:k + 3] == bytes([5, 5, 5])
    assert got[k - 1] == 0x0E and got[k + 3] == 0x0E
    k = at(emu, name, 7, width - 4)
    call(emu, "io_clear_eol")
    got = colours(emu, name)
    assert got[k:k + 4] == bytes([5] * 4) and got[k - 1] == 0x0E


@pytest.mark.parametrize("name", list(MODES))
def test_colour_fill_and_restore_colors_set_the_colour(emu, name):
    set_mode(emu, name)
    m = emu.memory
    call(emu, "colour_fill", a=0x03)
    assert set(colours(emu, name)) == {0x03}
    m[emu.cell("theme_fg")], m[emu.cell("io_colour")] = 0x07, 0x02
    call(emu, "restore_colors")
    assert m[emu.cell("io_colour")] == 0x07


@pytest.mark.parametrize("name", list(MODES))
def test_scroll_up_moves_the_colour_rows(emu, name):
    """The rows' colours move with their text; the new row gets
    io_colour."""
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    m = emu.memory
    fill_colours(emu, name, lambda k: 1 + (k // width) % 14)    # row r: 1 + r % 14
    m[emu.cell("io_colour")] = 0x0F
    call(emu, "scroll_up")
    got = colours(emu, name)
    for row in range(height - 1):
        assert set(got[row * width:(row + 1) * width]) == {1 + (row + 1) % 14}, row
    assert set(got[(height - 1) * width:]) == {0x0F}


@pytest.mark.parametrize("save,restore", [("screen_save", "screen_restore"),
                                          ("screen_stash", "screen_unstash")])
@pytest.mark.parametrize("name", list(MODES))
def test_the_screen_saves_carry_the_colour(emu, name, save, restore):
    set_mode(emu, name)
    pattern = lambda k: k % 15                                   # noqa: E731
    fill_colours(emu, name, pattern)
    call(emu, save)
    call(emu, "colour_fill", a=0x01)
    call(emu, restore)
    _, width, height, _ = MODES[name]
    assert colours(emu, name) == bytes(pattern(k) for k in range(width * height))


# ── the highlighting palette (screen.md § The highlighting palette; H2) ──

# the MEGA65 default palette (xmega65, 920413 and 920421), four bits a
# channel
RGB = ["000", "FFF", "F00", "0FF", "F0F", "0F0", "00F", "FF0",
       "F60", "A40", "F77", "555", "888", "9F9", "99F", "BBB",
       "E00", "F50", "FB0", "EE0", "7F0", "6E6", "0E3", "0F9",
       "0DD", "09F", "03F", "00E", "70F", "C0F", "F0B", "F36"]
ACCENTS = {1: 14, 2: 24, 3: 18, 4: 20, 6: 14, 7: 10, 8: 18}   # class: colour
GREYS = (5, 9)                                  # comments, info lines
LUMA = [0, 32, 10, 22, 13, 19, 4, 28, 17, 11, 20, 11, 17, 27, 21, 23]


def stored(c):
    """A colour as the colour RAM holds it: 16-31 bold + (c - 16)."""
    return c if c < 16 else 0x40 | (c - 16)


def apart(a, b):
    return sum((int(x, 16) - int(y, 16)) ** 2 for x, y in zip(RGB[a], RGB[b])) > 25


def grey_model(bg, fg):
    """screen.md § The highlighting palette, the comments' grey: by the
    foreground's brightness against the background's, the first grey
    that is not the foreground and stands apart from the background."""
    order = (15, 12, 11) if LUMA[fg] >= LUMA[bg] else (11, 12, 15)
    return next((g for g in order if g != fg and apart(g, bg)), fg)


def test_the_luma_table_is_rec601_of_the_rgb():
    assert LUMA == [round(sum(w * int(x, 16) for w, x in zip((299, 587, 114), RGB[c]))
                          / 1000 / 15 * 32) for c in range(16)]


def palette_model(bg, fg):
    """The documented rule: an accent where its squared RGB distance to
    the background is more than 25, else the foreground; the greys by
    grey_model."""
    return [grey_model(bg, fg) if k in GREYS else
            stored(ACCENTS[k]) if k in ACCENTS and apart(ACCENTS[k], bg) else fg
            for k in range(10)]


def test_the_default_theme_is_the_operators_palette(emu):
    """screen.md § The highlighting palette: on CONCRETE (fbf, the
    m65's default) every accent is taken."""
    call(emu, "theme_init")
    call(emu, "restore_colors")
    pal = emu.cell("hl_pal")
    assert [emu.memory[pal + k] for k in range(10)] == \
        [15, 14, 0x48, 0x42, 0x44, 12, 14, 10, 0x42, 12]


@pytest.mark.parametrize("bg", range(16))
def test_restore_colors_computes_the_palette(emu, bg):
    """Every foreground on this background (the greys depend on both);
    no colour of the user's (hl_user all $FF, as theme_init leaves it)."""
    m = emu.memory
    for k in range(9):
        m[emu.cell("hl_user") + k] = 0xFF
    for fg in range(16):
        m[emu.cell("theme_bg")], m[emu.cell("theme_fg")] = bg, fg
        call(emu, "restore_colors")
        pal = emu.cell("hl_pal")
        assert [m[pal + k] for k in range(10)] == palette_model(bg, fg), fg
