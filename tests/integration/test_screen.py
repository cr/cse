"""test_screen.py — Tier-I contract tests for screen.s.

Owner: doc/modules/screen.md

Contract source: [doc/modules/screen.md](../../doc/modules/screen.md).

One test per entry point: restore_colors (and the default theme),
reset_screen, kernal_screen_reset, newline, scroll_up, cursor_show /
cursor_hide, vic_reset.  C64Emu treats the VIC-II registers as flat RAM:
vic_reset's values are checked, the VIC's response is the VICE
checklist's (screen.md § vic_reset).

Requires: build/debug/6510/cse.prg (auto-built by the cse_prg fixture).
"""

from c64emu import C64Emu, SCREEN, COLS, ROWS, COLOR_RAM

USER_ZP = range(0xFB, 0xFF)      # the C64's free user ZP (userland_contract.md § 2)


def make_emu(cse_prg):
    """Fresh C64Emu with the 6510 PRG loaded + screen initialized."""
    prg, map_path = cse_prg
    emu = C64Emu()
    emu.load_prg(prg, map_path)
    emu.init_cse()
    return emu


def fill_row(emu, row, sc):
    base = SCREEN + row * COLS
    for c in range(COLS):
        emu.memory[base + c] = sc


def row_is(emu, row, sc):
    base = SCREEN + row * COLS
    return all(emu.memory[base + c] == sc for c in range(COLS))


# ── the default theme, restore_colors ──────────────────────────────────────

def test_the_default_theme_is_cloudy(cse_prg):
    """The default THEME is CLOUDY, fc1: light grey, grey, white
    (screen.md § Theme System)."""
    emu = make_emu(cse_prg)
    assert [emu.memory[emu.sym(n)] for n in ("theme_border", "theme_bg", "theme_fg")] \
        == [0xF, 0xC, 0x1]


def test_restore_colors(cse_prg):
    """Border, background, the KERNAL's character colour and the colour
    RAM from the theme (init_cse runs it)."""
    emu = make_emu(cse_prg)
    fg = emu.memory[emu.sym("theme_fg")]
    assert emu.memory[0xD020] == emu.memory[emu.sym("theme_border")]
    assert emu.memory[0xD021] == emu.memory[emu.sym("theme_bg")]
    assert emu.memory[0x0286] == fg
    assert (emu.memory[COLOR_RAM], emu.memory[COLOR_RAM + 999]) == (fg, fg)


# ── reset_screen ────────────────────────────────────────────────────────────

def test_reset_screen_clears_and_homes_the_cursor(cse_prg):
    emu = make_emu(cse_prg)
    fill_row(emu, 0, 0x01)
    fill_row(emu, 24, 0x01)
    emu.set_cursor(10, 20)
    emu.jsr(emu.sym("reset_screen"))
    assert row_is(emu, 0, 0x20) and row_is(emu, 24, 0x20)
    assert (emu.memory[0xD6], emu.memory[0xD3]) == (0, 0)


# ── kernal_screen_reset ─────────────────────────────────────────────────────

class TestKernalScreenReset:
    """screen.md § kernal_screen_reset: the KERNAL's screen-edit ZP back
    to its post-init state (user code or an NMI inside CHROUT can leave
    it mid-update; PLOT does not touch it).  hygiene_after_userland runs
    it on every return from user code; it is not on the reset_screen
    path, where the line-link state must survive (an rc2 candidate that
    called it there broke CHROUT after a cold init or `x`)."""

    @staticmethod
    def _poison(emu):
        emu.memory[0xC6] = 0x05         # NDX: 5 buffered keys
        emu.memory[0xD4] = 0x01         # QTSW: quote mode
        emu.memory[0xD5] = 0x4F         # LNMX: a 2-row logical line
        emu.memory[0xD8] = 0x02         # INSRT: 2 inserts pending
        emu.memory[0xCE] = 0x41         # GDBLN: a stale char under the cursor
        for r in range(25):             # LDTB1: half the rows continuations, no pages
            emu.memory[0xD9 + r] = 0x00 if r & 1 else 0x80

    def test_it_resets_the_screen_editor_state(self, cse_prg):
        emu = make_emu(cse_prg)
        self._poison(emu)
        emu.jsr(emu.sym("kernal_screen_reset"))
        assert [emu.memory[a] for a in (0xC6, 0xD4, 0xD5, 0xD8, 0xCE)] == [0, 0, 39, 0, 0]
        assert [emu.memory[0xD9 + r] for r in range(25)] == \
            [0x80 | (SCREEN + r * COLS) >> 8 for r in range(25)]   # start, the row's page

    def test_then_plot_lands_on_the_row(self, cse_prg):
        """The guarantee hygiene_after_userland relies on: after it,
        PLOT(10, 5) lands on row 10's address, col 5."""
        emu = make_emu(cse_prg)
        self._poison(emu)
        emu.jsr(emu.sym("kernal_screen_reset"))
        emu._cpu.x, emu._cpu.y, emu.carry = 10, 5, False
        emu.jsr(0xFFF0)                                  # PLOT, set
        assert (emu.memory[0xD1], emu.memory[0xD2]) == (0x90, 0x05)
        assert emu.memory[0xD3] == 5

    def test_reset_screen_does_NOT_touch_kernal_zp(self, cse_prg):
        """reset_screen keeps the KERNAL's line-link state: cold init and
        `x` rely on it for the CHROUT that follows."""
        emu = make_emu(cse_prg)
        self._poison(emu)
        emu.jsr(emu.sym("reset_screen"))
        assert [emu.memory[a] for a in (0xC6, 0xD4, 0xD5, 0xD8, 0xCE)] == \
            [0x05, 0x01, 0x4F, 0x02, 0x41]
        assert [emu.memory[0xD9 + r] for r in range(25)] == \
            [0x00 if r & 1 else 0x80 for r in range(25)]


# ── newline, scroll_up ──────────────────────────────────────────────────────

def test_newline_advances_a_row(cse_prg):
    emu = make_emu(cse_prg)
    fill_row(emu, 0, 0x02)
    emu.set_cursor(5, 10)
    emu.jsr(emu.sym("newline"))
    assert (emu.memory[0xD6], emu.memory[0xD3]) == (6, 0)
    assert row_is(emu, 0, 0x02), "no scroll mid-screen"


def test_newline_scrolls_at_the_bottom(cse_prg):
    """The scroll keeps the user's $FB–$FE (userland_contract.md § 2)."""
    emu = make_emu(cse_prg)
    fill_row(emu, 1, 0x01)
    for a in USER_ZP:
        emu.memory[a] = 0x55
    emu.set_cursor(24, 0)
    emu.jsr(emu.sym("newline"))
    assert (emu.memory[0xD6], emu.memory[0xD3]) == (24, 0)
    assert row_is(emu, 0, 0x01)                  # row 1 scrolled to row 0
    assert [emu.memory[a] for a in USER_ZP] == [0x55] * 4


def test_scroll_up_one_row(cse_prg):
    """screen.md § scroll_up: one row up, the last cleared; the cursor
    and the user's $FB–$FE untouched."""
    emu = make_emu(cse_prg)
    for r in range(ROWS):
        fill_row(emu, r, r + 1)
    for a in USER_ZP:
        emu.memory[a] = 0x55
    emu.set_cursor(10, 5)
    emu.jsr(emu.sym("scroll_up"))
    for r in range(ROWS - 1):
        assert row_is(emu, r, r + 2), f"row {r} should hold row {r + 1}"
    assert row_is(emu, 24, 0x20)
    assert (emu.memory[0xD6], emu.memory[0xD3]) == (10, 5)
    assert [emu.memory[a] for a in USER_ZP] == [0x55] * 4


# ── cursor_show / cursor_hide ──────────────────────────────────────────────

def test_cursor_show_inverts_the_cell_and_hide_restores_it(cse_prg):
    emu = make_emu(cse_prg)
    emu.set_cursor(5, 10)
    addr = SCREEN + 5 * COLS + 10
    emu.memory[addr] = 0x04
    emu.jsr(emu.sym("cursor_show"))
    assert [emu.memory[addr + d] for d in (-1, 0, 1)] == [0x20, 0x84, 0x20]
    emu.jsr(emu.sym("cursor_hide"))
    assert emu.memory[addr] == 0x04


# ── vic_reset ───────────────────────────────────────────────────────────────

def test_vic_reset(cse_prg):
    """screen.md § vic_reset: $D011 = $1B (display on, 25 rows, text),
    $D016 = $C8 (40 columns, no MCM), $D018 = $16 (screen $0400, the ROM
    font), $D015 = 0 (sprites off), $D01A = 0 (VIC IRQs off), $D019 =
    $0F (the latches acked), $DD00 bits 1-0 = %11 (VIC bank 0) with the
    serial and RS-232 lines in bits 2-5 kept."""
    emu = make_emu(cse_prg)
    regs = (0xD011, 0xD016, 0xD018, 0xD015, 0xD01A)
    for r, v in zip(regs, (0x00, 0x00, 0x00, 0xFF, 0xFF)):
        emu.memory[r] = v                                # as user code left them
    emu.memory[0xDD00] = 0x1A                            # VIC bank 1, ATN and CLK out
    emu.jsr(emu.sym("vic_reset"))
    assert [emu.memory[r] for r in regs + (0xD019,)] == [0x1B, 0xC8, 0x16, 0x00, 0x00, 0x0F]
    assert emu.memory[0xDD00] & 0x3F == 0x1B             # bits 6-7: the bus's inputs
