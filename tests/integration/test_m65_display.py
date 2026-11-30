"""test_m65_display.py — the display on the m65 PRG.

Owner: doc/modules/screen.md

Contract source: [doc/modules/screen.md § Interface](../../doc/modules/screen.md#interface)
(*On m65*) and [doc/platform_layer.md § Display](../../doc/platform_layer.md#display).

The debug m65 PRG installed on the newest post-boot snapshot; the VIC
set, kernal_screen_reset and SYSFLAGS on every ROM's.  A mode is set
as screen_mode_set sets it; screen.s's routines are called with
B = CSE_BP, after theme_init (cold init's order: it writes the DMA
job's constant options).

- vic_reset writes the mode's recorded VIC-IV register set back
  (tests/fixtures/golden/m65_editor.json, vic_modes; 80 x 50's $D05B
  the hardware's 0, HARDWARE below) and keeps the screen's content; the character set stays the lower/upper-case one;
  $D054's SMTH and PALEMU (the user's) are kept, $D053 not written.
- restore_colors: border and background, the colour RAM of the mode
  (width x height at the colour RAM), the KERNAL's text colour.
- reset_screen, scroll_up, newline, cursor_show in the mode's bank.
- The palette rule: test_m65_theme.py.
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
def _emu(prg, snapshot):
    """The PRG installed, then theme_init as cold init runs it before any
    screen routine: the theme, and the DMA job's constant options."""
    emu = M65Emu(snapshot)
    emu.install_prg(*prg)
    emu.rom = snapshot["state"]["rom"]
    call(emu, "theme_init")
    return emu


@pytest.fixture
def emu(cse_m65_prg, m65_snapshot):
    return _emu(cse_m65_prg, m65_snapshot)


@pytest.fixture
def emu_each(cse_m65_prg, m65_snapshot_each):
    """Every ROM: the VIC set is the per-ROM recording; the KERNAL's
    window, quote mode and SYSFLAGS are the ROM's."""
    return _emu(cse_m65_prg, m65_snapshot_each)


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


def colours(emu, name):
    _, width, height, _ = MODES[name]
    return bytes(emu.memory.read_flat(COLOUR + k) for k in range(width * height))


def fill_colours(emu, name, pattern):
    _, width, height, _ = MODES[name]
    for k in range(width * height):
        emu.memory.write_flat(COLOUR + k, pattern(k))


def vic(emu, regs):
    return {r: emu.memory[0xD000 + int(r[2:], 16)] for r in regs}


# The hardware's corrections to the xemu recording (screen.md §
# vic_reset): in 80 x 50 a real VIC-IV needs the character Y scale 0
# (a text row $D05B + 1 raster lines a character line; with xemu's 1 a
# MEGA65 showed 25 of the 50 rows, operator 2026-11-28); xemu ignores it.
HARDWARE = {"80x50": {"D05B": 0x00}}


def recorded_vic(emu, name):
    for rom in EDITOR["roms"]:
        if rom["rom"] == emu.rom:
            return {**rom["vic_modes"][name], **HARDWARE.get(name, {})}
    pytest.skip(f"no editor recording for {emu.rom}")


# ── screen_mode_set and vic_reset ──────────────────────────────────

@pytest.mark.parametrize("name", list(MODES))
def test_screen_mode_set_switches_and_reads_the_geometry(emu_each, name):
    emu = emu_each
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
def test_vic_reset_writes_the_modes_set_and_keeps_the_screen(emu_each, name):
    emu = emu_each
    set_mode(emu, name)
    fill_screen(emu, name, lambda k: (k * 7) & 0x7F)
    before = screen(emu, name)
    m = emu.memory
    m[0xD031], m[0xD016], m[0xD011] = 0x00, 0x18, 0x3B   # 40 cols, multicolour, bitmap
    m[0xD01A], m[0xD015] = 0x00, 0xFF                    # raster IRQ off, sprites on
    m[0xD070] = 0x1B                                     # text in palette bank 0: black
    call(emu, "vic_reset")
    want = recorded_vic(emu, name)
    assert vic(emu, want) == want
    assert m[0xD070] == 0xFF                             # every palette select bank 3
    assert m[0xD015] == 0
    assert m[0xD069] == 0x18                             # lower/upper-case set
    assert screen(emu, name) == before


@pytest.mark.parametrize("name", list(MODES))
def test_vic_reset_keeps_the_users_crt_emulation_and_smoothing(emu_each, name):
    """screen.md § vic_reset: $D054 read-modify-write — SMTH (bit 3) and
    PALEMU (bit 5), the configuration's and the freezer's, kept; the rest
    the recorded $40.  $D053 (the shadow mask, bit 6) is not written."""
    emu = emu_each
    set_mode(emu, name)
    m = emu.memory
    for live, want in ((0xFF, 0x68), (0x00, 0x40), (0x20, 0x60), (0x08, 0x48)):
        m[0xD054], m[0xD053] = live, 0x40
        call(emu, "vic_reset")
        assert (m[0xD054], m[0xD053]) == (want, 0x40), f"$D054 {live:02X}"


DERIVED = (0xD068, 0xD069, 0xD06A, 0xD06C, 0xD06D, 0xD06E)   # charset, sprite pointers


def test_vic_reset_turns_hotreg_on_before_the_hot_registers(emu):
    """screen.md § vic_reset: $D05D first, so a program that turned
    HOTREG off still gets the layout the hot writes re-derive (M65Emu
    gates the re-derivation on HOTREG, as the book describes it)."""
    set_mode(emu, "80x25")
    m = emu.memory
    call(emu, "vic_reset")
    want = {r: m[r] for r in DERIVED}
    m[0xD05D] = 0x40                                     # the program: HOTREG off
    for r in DERIVED:
        m[r] = 0x5A
    call(emu, "vic_reset")
    assert {r: m[r] for r in DERIVED} == want
    assert m[0xD05D] & 0x80


# ── colours, clear, scroll, newline, cursor ────────────────────────

@pytest.mark.parametrize("name", ["40x25", "80x50"])
def test_restore_colors_fills_the_modes_colour_ram(emu, name):
    """restore_colors: border, background, the mode's colour RAM and
    nothing past it, the KERNAL's colour, io_colour; colour_fill fills
    the mode in the foreground."""
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    m = emu.memory
    m[emu.cell("theme_fg")] = 0x03
    call(emu, "colour_fill")
    assert set(colours(emu, name)) == {0x03}
    for k in range(width * height + 8):
        m.write_flat(COLOUR + k, 0x0F)
    m[emu.cell("theme_border")], m[emu.cell("theme_bg")], m[emu.cell("theme_fg")] = 2, 6, 7
    m[emu.cell("io_colour")] = 0x02
    call(emu, "restore_colors")
    assert (m[0xD020] & 0x0F, m[0xD021] & 0x0F) == (2, 6)
    assert set(colours(emu, name)) == {7}
    assert m.read_flat(COLOUR + width * height) == 0x0F  # nothing past the screen
    assert m[emu.cell("io_colour")] == 7
    kernal(emu, PLOT, x=3, y=4, carry=False)
    kernal(emu, BSOUT, a=ord("Q"))                       # the KERNAL's colour is the theme's
    assert m.read_flat(COLOUR + 3 * width + 4) & 0x0F == 7


def test_reset_screen_clears_the_mode_and_homes(emu):
    name = "80x50"                                       # bank 4; the others are subsets
    set_mode(emu, name)
    fill_screen(emu, name, lambda k: 0x41)
    m = emu.memory
    m[emu.cell("io_cx")], m[emu.cell("io_cy")] = 9, 9
    call(emu, "reset_screen")
    assert set(screen(emu, name)) == {0x20}
    assert (m[emu.cell("io_cx")], m[emu.cell("io_cy")]) == (0, 0)


@pytest.mark.parametrize("name", ["40x25", "80x50"])
def test_scroll_up_moves_the_rows_in_the_modes_bank(emu, name):
    """The rows and their colours move up; the new row is blank in
    io_colour.  newline at the last row scrolls."""
    set_mode(emu, name)
    _, width, height, _ = MODES[name]
    fill_screen(emu, name, lambda k: 1 + (k // width) % 60)  # row r holds 1 + r
    fill_colours(emu, name, lambda k: 1 + (k // width) % 14)
    m = emu.memory
    m[emu.cell("io_colour")] = 0x0F
    m[emu.cell("io_cy")] = height - 1
    call(emu, "scroll_up")
    s, c = screen(emu, name), colours(emu, name)
    for row in range(height - 1):
        assert set(s[row * width:(row + 1) * width]) == {1 + (row + 1) % 60}, row
        assert set(c[row * width:(row + 1) * width]) == {1 + (row + 1) % 14}, row
    assert set(s[(height - 1) * width:]) == {0x20}
    assert set(c[(height - 1) * width:]) == {0x0F}
    assert m[emu.cell("io_cy")] == height - 1       # the cursor: newline's
    fill_screen(emu, name, lambda k: 0x41)
    m[emu.cell("io_cx")] = 5
    call(emu, "newline")
    assert (m[emu.cell("io_cy")], m[emu.cell("io_cx")]) == (height - 1, 0)
    assert set(screen(emu, name)[(height - 1) * width:]) == {0x20}


def test_cursor_show_inverts_the_cell_in_the_modes_bank(emu):
    name = "80x50"                                       # the last row and column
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

def test_kernal_screen_reset_ends_quote_mode_and_the_window(emu_each):
    emu = emu_each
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

def test_hygiene_gates_the_sid_and_sets_cses_sysflags(emu_each):
    emu = emu_each
    set_mode(emu, "80x25")
    m = emu.memory
    kernal(emu, SYSFLAGS, a=0x00, carry=False)           # the run premise's
    voices = [sid + v for sid in (0xD400, 0xD420, 0xD440, 0xD460)   # SIDs 1-4
              for v in (0x04, 0x0B, 0x12)]
    for reg in voices:
        m[reg] = 0x11
    call(emu, "hygiene_after_userland")
    assert all(m[reg] == 0 for reg in voices)
    kernal(emu, SYSFLAGS, carry=True)
    assert emu.a & 0xA0 == 0xA0                          # raw F-keys, Mega+Shift locked


# ── colour per cell (cse_io.md § Colour on m65) ────────────────────

def at(emu, name, row, col):
    m = emu.memory
    m[emu.cell("io_cx")], m[emu.cell("io_cy")] = col, row
    return row * MODES[name][1] + col


def test_the_terminal_writes_io_colour_with_each_cell(emu):
    """io_putc, io_puthex2's digits and io_clear_eol's spaces store
    io_colour into the cell's colour RAM byte; nothing else changes."""
    name = "80x25"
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


@pytest.mark.parametrize("save,restore", [("screen_save", "screen_restore"),
                                          ("screen_stash", "screen_unstash")])
def test_the_screen_saves_carry_the_colour(emu, save, restore):
    name = "80x50"
    set_mode(emu, name)
    pattern = lambda k: k % 15                                   # noqa: E731
    fill_colours(emu, name, pattern)
    call(emu, save)
    emu.memory[emu.cell("theme_fg")] = 0x01
    call(emu, "colour_fill")
    call(emu, restore)
    _, width, height, _ = MODES[name]
    assert colours(emu, name) == bytes(pattern(k) for k in range(width * height))
