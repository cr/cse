# screen.s — Screen Management

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/screen.s`](../../src/screen.s) | implementation |
| [`tests/integration/test_screen.py`](../../tests/integration/test_screen.py) | test contract — Tier I (full PRG via `C64Emu`) |
| [`tests/integration/test_m65_display.py`](../../tests/integration/test_m65_display.py) | test contract — Tier I on the m65 PRG (`M65Emu`): `screen_mode_set`, `vic_reset` against the recorded register sets and over a program's HOTREG-off state and palette bank, the user's smoothing and CRT emulation kept, colours, clear, scroll, newline, cursor, `kernal_screen_reset`, the hygiene (the palette rule: `test_m65_theme.py`) |

Also in Tier X ([`tests/emulator/test_m65_break.py`](../../tests/emulator/test_m65_break.py), owned by debugger.md): a program in VIC bank 1 (`$DD00`, which M65Emu does not model) breaks, and CSE's character pointer is its own.

## Interface

**On m65** each entry below has the body of
[platform_layer.md § Display](../platform_layer.md#display)'s m65
column, summarised in the entry, and every size is the run-time
geometry (`WIDTH`, `HEIGHT`, `LAST_ROW`, `scr_size`): the c64 figures
below (40 × 25, `$0400`, row 24) are that platform's constants.  The
m65 screen is in the mode's bank (`scr_bank`), reached through far
pointers or by DMA.

### theme_init
**In:** none
**Out:** `theme_border` / `theme_bg` / `theme_fg` = the build-time
`THEME_BOR` / `THEME_BG` / `THEME_FG`, copied from `theme_defaults`.
m65: the twelve bytes from `theme_border` on — the theme, then
`hl_user` — = `theme_defaults` (§ Theme System), and the DMA job's
constant options after them (`sj_opt`: the F018B format and the two
megabyte option codes; the megabytes are each job's): cold init and
`hw_reinit_body` run it before any screen DMA.
**Clobbers:** A, X

Called by `main.s` cold init and by `hw_reinit_body` (the
`cse_recover` warmstart), each time before `restore_colors` — so a
fault recovery also drops colours set with the REPL's `C` command
back to the build default (m65: the boot stub's, when it ran).

### restore_colors
**In:** none (reads `theme_border`, `theme_bg`, `theme_fg`; m65 also
`hl_user`)
**Out:** VIC border ($D020) and background ($D021) set; the KERNAL
text colour `$0286` (the colour CHROUT writes) = `theme_fg`; all 1024
bytes of colour RAM from $D800 filled with `theme_fg`.  m65: border
and background the same; the text colour as the colour code for
`theme_fg` through `BSOUT`; `io_colour` = `theme_fg`
([cse_io.md § Colour on m65](cse_io.md#colour-on-m65)); the
highlighting palette `hl_pal` from the theme (§ The highlighting
palette); the mode's
`scr_size` bytes of colour RAM filled with `theme_fg` by one DMA job
(`colour_fill`, below).
**Clobbers:** A, X (m65: A, X, Y, `sj_tmp`, `_io_scr`, `_io_col`, the
DMA job, and what `CHROUT` clobbers)

**`theme_apply`** (m65): `restore_colors` without the colour RAM's
fill — border, background, the KERNAL's text colour, `hl_pal`,
`io_colour`.  `restore_colors` is `theme_apply`, then `colour_fill`.  The return from a program applies only this
([repl.md § hygiene_after_userland](repl.md#hygiene_after_userland)):
the rows on the screen keep their colours — a trace's rows, `d`'s —
and what CSE prints afterwards carries its own (every cell CSE writes
gets a colour, [cse_io.md § Colour on m65](cse_io.md#colour-on-m65)).
On the return from a program the border and background `theme_apply`
overwrites are the program's no longer: `bank_state_swap` took them
first, and the resume puts them back
([debugger.md § save_userland_state](debugger.md#save_userland_state)).
The colours are palette indices: what they look like is palette bank
3's entries, which CSE never writes
([userland_contract.md § 2 On m65](../userland_contract.md#on-m65)).
**Clobbers:** A, X, Y, `sj_tmp`, and what `CHROUT` clobbers.

**`row_copy`** (m65): **In:** X = a screen row; A/Y (lo/hi) the
screen address of another row.  **Out:** row X's `scr_width` cells
copied to the other row, then their colour cells likewise, one DMA job
each.  **Clobbers:** A, X, Y, `_io_scr`, `_io_col`, the DMA job.  The editor's row scrolls
([editor.md § Screen layout](editor.md#screen-layout)): a row's colours
move with it.  `scroll_up` shares its second half (`_col_copy`: two
screen addresses to their colour cells, the same copy there).

**`strip_copy`** (m65): **In:** X = a row of the saved REPL screen.
**Out:** the screen's last two rows = the saved rows X and X + 1, their
screen codes from `REPL_SCREEN` and their colours from `REPL_COLOUR`,
one DMA job each.  **Clobbers:** A, X, Y, `_io_scr`, `_io_col`, the DMA
job.  The editor's context strip ([editor.md § Screen layout](editor.md#screen-layout)):
the REPL rows keep their colours, `d`'s highlighting included.

**`colour_fill`** (m65): **In:** none (reads `theme_fg`).  **Out:** the
mode's `scr_size` bytes of colour RAM = `theme_fg`, one DMA job.
**Clobbers:** A, X, Y, `_io_scr`, `_io_col`, the DMA job.
`restore_colors`' tail; entering the editor calls it too (its screen
starts in the foreground colour).

Writing `$0286` keeps user code that prints with `jsr $FFD2` in the
theme colour instead of whatever colour BASIC left behind.

### reset_screen
**In:** none
**Out:** `restore_colors` done, screen RAM ($0400, 1024 bytes; m65:
the mode's `scr_size` bytes, one DMA fill) filled with spaces, cursor
at row 0 col 0, `io_sync` done.
**Clobbers:** A, X, Y (m65: also `sj_tmp`, `_io_scr`, `_io_col`, the DMA
job, and what `CHROUT` and `PLOT` clobber)

Callers: `main.s` cold init and `refresh_body` (the `cse_refresh`
warmstart), the REPL's `x` command and `screen_mode_set` (m65).

`reset_screen` does NOT touch KERNAL screen-edit ZP
(`$C6/$D4/$D5/$D8/$CE/$D9-$F1`).  The line-link table and `$D5`
reflect the *displayed content*; cold init and the `x` command rely
on KERNAL CHROUT continuing to position correctly relative to that
state, so sanitizing it on every `reset_screen` would corrupt later
positioning.  `kernal_screen_reset` is the dedicated sanitizer, run
only when control returns from user code.

### kernal_screen_reset

**In:** none
**Out:** c64: KERNAL screen-edit ZP reset to its post-init state (the
table below), the keyboard buffer empty (`$C6` = 0).  m65: `ESC O`
(quote and insert mode off) and `HOME HOME` (out of a program's
window) through `BSOUT`, then `io_kbd_flush`.  The typed keys are
dropped on both platforms.
**Clobbers:** A, X (m65: A, X, Y, and what `CHROUT` clobbers)

The rest of this entry is the c64 body; the m65 body's rationale (no
line-link table to repair) is
[platform_layer.md § Display](../platform_layer.md#display)'s.

Defends against userland-NMI-during-CHROUT corruption.  CSE's
*own* screen output (`io_putc`) writes screen RAM directly and
does NOT call KERNAL CHROUT — so kernel-mode NMI cannot corrupt
KERNAL screen-edit ZP.  USER programs, however, commonly use
`jsr $FFD2` for output.  When the user presses RESTORE inside a
tight `$FFD2` loop the NMI fires *inside the KERNAL CHROUT path*
(typically PC=$E9D6) and leaves transient mid-update values in
several ZP bytes that PLOT does not touch.  Without this defence,
the very next CSE-side cursor move (REPL or editor) calls
`io_sync` → KERNAL PLOT, which walks the corrupt LDTB1 to
compute the wrong screen-RAM pointer and column: the cursor
drifts off-screen or jumps by surprising amounts.

| Addr | Name | Reset to | Why |
|------|------|----------|-----|
| `$C6` | NDX | 0 | Drain key buffer; in-flight keys typed during the interrupted op have no valid consumer. |
| `$D4` | QTSW | 0 | Quote mode off (mid-string `"` may have set it). |
| `$D5` | LNMX | 39 | Single-physical-line logical line (mid-wrap may have set it to 79). |
| `$D8` | INSRT | 0 | No insert pending. |
| `$CE` | GDBLN | 0 | No char-under-cursor cached. |
| `$D9..$F1` | LDTB1 | $80 \| scr_hi[r] | Line-link table: every row is the start of its own logical line, AND the row's screen-address page is encoded in the low 7 bits (KERNAL reads this when CHROUT advances to a new row to recompute `$D1/$D2`). Rows 0-6 → $84, rows 7-12 → $85, rows 13-19 → $86, rows 20-24 → $87. |

Bytes deliberately NOT touched: `$D1/$D2/$D3/$D6/$F3/$F4` are set
by the `io_sync` (KERNAL PLOT) that follows in
`hygiene_after_userland`.

**Call-site discipline.**  Exactly one caller:
`hygiene_after_userland` in repl.s, immediately before its
tail-call to `io_sync`.  It runs on every return from user code
(`handler_finalize` in main.s: BRK, NMI, clean RTS) — the only
transition after which KERNAL screen-edit ZP can have been left
mid-update.  It is not on the `reset_screen` path (cold init, `x`,
`cse_refresh`): there the line-link state matches the displayed
content and must survive, and a kernel-mode NMI cannot interrupt a
CHROUT.

Test:
[tests/integration/test_screen.py](../../tests/integration/test_screen.py)
`TestKernalScreenReset`, against the real C64 KERNAL ROM: the reset
state, and `test_then_plot_lands_on_the_row` — PLOT recovered from one
poison carrying both corruptions: every other row a continuation
(alone, it puts PLOT(10,5) on row 9 col 45) and every row's page lost
(as a flat `$80` fill does: `$0490`).

### vic_reset
**In:** none
**Out:** VIC forced into known-readable text-mode state —
$D011=$1B (display on, 25 rows, text, no ECM/BMM),
$D016=$C8 (40 cols, no MCM, no scroll),
$D018=$16 (screen=$0400, charset=$1800 = char ROM $D800 =
lowercase/uppercase font),
$D015=0 (sprites off), $D01A=0 (no VIC IRQs),
$D019=$0F (ack pending IRQ latches), `$DD00` bits 1–0 = %11 (VIC bank
0, where `$0400` and the ROM font are; read-modify-write, bits 2–7 —
the serial bus and RS-232 out — kept; `$DD02` left: an input bank bit
reads high, bank 0 too).  m65: the current mode's
VIC-IV register set (a RODATA table per mode, recorded on both ROMs,
with one correction from the hardware: 80 × 50's character Y scale
`$D05B` is `$00` — the real VIC-IV draws a text row `$D05B` + 1 raster
lines tall per character line, so V400's 50 rows need 0; xemu leaves 1
after the KERNAL's ESC 5 and ignores the register, and with 1 a real
MEGA65 shows only the first 25 of the 50 rows, the operator's machine,
2026-11-28):
`$D05D` first — HOTREG on, so the hot registers written next (`$D031
$D018 $D016 $D011`) re-derive the text layout, the border and text
positions `$D048–$D04F` among it, even when a program turned HOTREG
off — then the derived ones, among them the character pointer
`$D068–$D06A` (written, not left to the re-derivation, which takes the
legacy VIC bank from `$DD00`) and the palette bank select
`$D070` = `$FF` (text, bitmaps, sprites and the CPU's view in bank 3,
as BASIC 65 leaves them; banks 0–2 are black after a boot); sprites
off; then `$D054`, apart from the table and read-modify-write: the
recorded `$40` (VFAST on; 16-bit characters, full colour, sprite H640
and the alpha compositor off), but its bits 3 (SMTH, the horizontal
smoothing) and 5 (PALEMU, the CRT emulation) kept as they are — the
user's display settings, which the configuration and the freezer
write, and which the KERNAL's `ESC 4` / `5` / `8` keep too (xmega65,
2026-11-30); `$D053`, which holds the shadow mask (SHDEMU, bit 6),
is not written.  Then `$0E` (the lower/upper-case set) through `BSOUT`; the
screen's content is kept and `$D01A` gets the table's recorded `$E1`
(the KERNAL's raster IRQ enabled, as it leaves it), not 0.  The
program's `$D070` is not lost: `bank_state_swap` took it before
([debugger.md § save_userland_state](debugger.md#save_userland_state)).
**Clobbers:** A (m65: A, X, Y, `sj_tmp`, and what `CHROUT` clobbers —
it tail-calls `CHROUT`)

**`set_charset`** (m65): `vic_reset`'s tail alone — `$0E` (the
lower/upper-case set) through `BSOUT`; exported for main.s, whose cold
init and `hw_reinit_body` select the set.  **Clobbers:** what `CHROUT`
clobbers.

Called on every userland → kernel transition (via
`hygiene_after_userland` in repl.s), so user code that flipped VIC
into bitmap/multicolor/extended-color mode, blanked the display,
moved the screen/charset pointer or the VIC bank, enabled sprites,
or armed a raster IRQ doesn't leave the REPL unreadable; and by
`screen_mode_set` (m65).  Colour RAM and
CHROUT colour are (re)applied by `restore_colors`; this routine
only handles the mode registers.

### The highlighting palette (m65)

`hl_pal` (BSS, 10 bytes, exported) holds one colour per highlighting
class, recomputed by `theme_apply` (`restore_colors`' first half)
whenever the theme is applied
(cold start, `C`, the warm starts, the return from a program), from the
current `theme_bg` and `theme_fg` — nothing is kept per named theme, so
a `C` colour gets the same rules.  Seven classes have an accent, two a
grey, the default class is the foreground; classes 7–9 colour the log
lines by level (log.md § log_open):

| Index | Class | Colour |
|---|---|---|
| 0 | the rest (default) | `theme_fg` |
| 1 | label | 14 (`#9090F0`, light blue), as the symbols |
| 2 | mnemonic, directive | 24 (`#00D0D0`, turquoise) |
| 3 | number | 18 (`#F0B000`, amber) |
| 4 | string | 20 (`#70F000`, lime) |
| 5 | comment | a grey (below) |
| 6 | symbol (an operand's word) | 14 (`#9090F0`, light blue) |
| 7 | a log error line (`;?`) | 10 (`#F07070`, light red) |
| 8 | a log warning line (`;!`) | 18 (`#F0B000`, amber) |
| 9 | a log info line (`;`) | the comments' grey |

(The operator's palette, 2026-11-27.)  An accent is taken where it
stands apart from the background, else the class is `theme_fg`: in the
MEGA65 default palette's RGB (four bits a channel), the squared
distance between the two colours is more than 25.  On CONCRETE, the
m65's default (a dark grey background), every accent is taken.  The
accents give way on: a cyan background (mnemonics), light blue and
light grey (labels, symbols), yellow and orange (numbers and warning
lines; BRUCELEE and ORANGE among the named themes), light red (error
lines).  The rule covers the default palette's 32 colours, the ones
`C` gives the foreground and the accents: a background above 31 —
an index into palette entries a program may have redefined, which CSE
does not read — is judged as its low five bits' colour.  The rule is
applied ahead of time, per background colour:
`hl_reads` holds, per class, the 32 backgrounds it is taken on (a bit
each, four groups of ten bytes: backgrounds 0–7, 8–15, 16–23, 24–31,
`hl_grp` the last index of each group; 0 for the classes without an
accent), `hl_colour` the accent itself.  The oracle is the
boot stub's generator (`dev/m65_autoboot.py`, which derives the rule
from the RGB): `test_m65_theme.py`'s `test_the_palette_rule` holds
`restore_colors` to it on one background and foreground per branch of
the rule (an accent taken and given way on, from each half of
`hl_reads`; both grey orders; the grey that is the foreground, and one
too close to the background, skipped), and
`test_the_palette_rule_above_fifteen` on every background 16–31, two
above 31 and a foreground of each half.

**The user's colours.**  `hl_user` (BSS, 9 bytes) holds a colour per
class 1–9 set by `C` (or the boot stub): a palette index, 0–31, or
`$FF` for "by the rules".  `restore_colors` applies the rules first,
then each `hl_user` colour that is set, over its class (16–31 through
the bold attribute, as below).

**The comments' and info lines' grey** (classes 5 and 9; the
operator's rule, 2026-11-27) depends on the foreground too, so it is
chosen at run time: a foreground at least as bright as the background
tries 15 (light grey), 12 (grey), 11 (dark grey) in that order, a
darker one 11, 12, 15; the first that is not the foreground itself and
stands apart from the background (the distance rule above) is taken —
one always does: the foreground rules out one grey at most, the
background one at most (itself, or 15 when it is 13 or 14, the only
grey clashes with another colour; no background 16–31 clashes with a
grey).  Brightness is `hl_luma` (0–32, Rec. 601 of the palette's RGB,
32 colours: a foreground 16–31 by its own); `hl_greys` holds the two
orders.  On the named
themes: 12 on CONCRETE (its foreground is 15), 11 on the four with a
black foreground (ASPHALT, BRUCELEE, ORANGE, MUDDY), 15 on the other
thirteen.

Colours 16–31 are the palette's upper half: in CSE's modes the colour
RAM's top four bits are the VIC-III attributes (`$D031` bit 5), and
the bold attribute (bit 6) adds 16 to the foreground's index, so
`hl_colour` stores 18 as `$42`, 20 as `$44` and 24 as `$48`.  A
foreground of 16–31 goes into the colour RAM the same way (class 0 and
`io_colour`: `$40` | its low four bits), and the KERNAL's text colour
is the colour code of its low four bits (`BSOUT` knows sixteen; a
program's output in the second sixteen sets its own attribute).  No
other attribute bit is ever set.  The accents are indices into palette
bank 3 (`vic_reset`'s `$D070`): they look as the table says while bank
3 holds the ROM's values (or the boot stub's `PALETTE COLOR`); a
program that rewrites bank 3 recolours them until it puts them back.

### scroll_up
**In:** none
**Out:** screen RAM scrolled up one row, the last row cleared with
spaces.  The cursor cells are untouched: `newline`, its one caller,
keeps the cursor on the last row.  m65: one DMA copy of the rows and
one DMA fill, and the same for the colour RAM (the rows' colours move
with them, the new row gets `io_colour`).
**Clobbers:** A, X, Y, `scr_src`, `_io_scr` (m65: A, X, Y, `_io_scr`,
`_io_col`, the DMA job)

One row is all the product scrolls; a row count would be surface only
a test uses ([testing.md § Test-only surface](../testing.md#test-only-surface)).

### newline
**In:** none (uses `IO_CY`)
**Out:** `IO_CX` = 0, `IO_CY` incremented.  At the last row
(`LAST_ROW`, c64 24) it scrolls up 1 and stays on that row instead.
Calls `io_sync` (its tail is `cursor_row`).
**Clobbers:** what `scroll_up` and `cursor_row` clobber

### cursor_row
**In:** A = a row
**Out:** `IO_CY` = A, `IO_CX` = 0, `io_sync` done.
**Clobbers:** A, X, Y (and what `PLOT` clobbers)

The tail of `newline` and `reset_screen`, exported for main.s's
`splash_row` (the splash's first row, the prompt row).

### cursor_show / cursor_hide
**In:** none (uses `IO_CY`, `IO_CX`)
**Out:** screen byte at cursor XOR'd with $80 (toggles reverse)
**Clobbers:** A, X, Y, `_io_scr` (m65: also Z, `_io_col`)

`cursor_hide` is aliased to `cursor_show` — same toggle operation.
Callers: `main_loop` (around each key read) and the REPL's
`confirm_yn`.

### screen_mode_set (m65)
**In:** A = `'4'` (40 × 25), `'5'` (80 × 50) or `'8'` (80 × 25)
**Out:** `ESC` and A through `BSOUT` (the KERNAL switches the mode),
then `io_geometry` (the geometry cells and row tables), `vic_reset`,
and `reset_screen` (the colours, the clear, the cursor home).
**Clobbers:** A, X, Y, Z, `_io_tmp`, `_io_scr`, `_io_col`, `sj_tmp`, the
DMA job, and what `CHROUT` clobbers

Its one caller is `main_loop`, on `ESC 4` / `5` / `8`, followed by
`cse_refresh`.  `ESC` is armed in the REPL only, so a mode change
never happens while the editor runs (its saved screen is the mode's).

### screen_save / screen_restore (m65)
**In:** none
**Out:** the screen's `scr_size` bytes copied to (`screen_save`) or
from (`screen_restore`) `REPL_SCREEN` (`3.B000`), and its colour RAM's
to or from `REPL_COLOUR` (`2.F000`), by one DMA copy each
([platform_layer.md § Screen save](../platform_layer.md#screen-save)).
**Clobbers:** A, X, Y, `sj_tmp`, `_io_scr`, `_io_col`, the DMA job

The editor's: it saves the REPL screen on entry and restores it on
exit.  The c64 editor copies with its own `copy_1000`
([editor.md](editor.md)).

### screen_stash / screen_unstash (m65)
**In:** none
**Out:** the same copies as `screen_save` / `screen_restore`, to / from
the directory buffer instead: the screen at `DIR_BUF` (`2.D000`), the
colour at `HELP_COLOUR` (`2.E000`).
**Clobbers:** A, X, Y, `sj_tmp`, `_io_scr`, `_io_col`, the DMA job

The help popup's ([help.md § Saving the screen](help.md#saving-the-screen)):
`REPL_SCREEN` already holds the REPL's screen while the editor runs.

### Memory

**ZP (from zp.s, allocation in [zp.md](zp.md)):** `scr_src` (2, c64
only) — the c64 `scroll_up`'s source row pointer; the destination row
pointer is cse_io's transient `_io_scr`.  The m65 `scroll_up` copies by
DMA: no `scr_src` there.

**BSS (3 bytes; 41 on m65):** `theme_border` (1), `theme_bg` (1),
`theme_fg` (1) — in this order (the REPL's `C` indexes them; repl.s
asserts it) — runtime color theme, set by `theme_init`, rewritten
by the REPL's `C` command, read by `restore_colors` and the REPL's
colour display.  BSS, not RODATA, so it stays writable on a CRT build
(TODO.md § R5), where RODATA lives in ROM.  m65: the theme, then
`hl_user` (9, right after it: `C` and `theme_init` index the twelve as
one), the
display's DMA job `scr_job` (18, right after `hl_user`: `sj_opt` 6 —
the F018B format and both megabytes, the codes `theme_init`'s —,
`sj_cmd` 1, `sj_count`
2, `sj_src` 3, `sj_dst` 3, `sj_sub` 1, `sj_mod` 2; one job at a
time), `sj_tmp` (1, `vic_reset`'s table offset, the saves' colour-buffer
page and the palette's background bit) and
`hl_pal` (10, § The highlighting palette).

**RODATA (3 bytes; 219 on m65):** `theme_defaults` (3, the build's
theme, `theme_init`'s source; m65 16, the twelve of § Theme System —
exported, the loader patches them — and `sj_opt`'s four bytes: the
three option codes and the source megabyte's slot, which `scr_dma`
writes every job), and on m65 `hl_colour` (10), `hl_reads` (40:
four groups of ten), `hl_grp` (4), `hl_greys` (5) and `hl_luma` (32 — § The highlighting palette),
`pet_colour` (16, a colour index's
`BSOUT` colour code), `vic_regs` (24) and `vic_sets` (72, three modes
× 24: `vic_reset`'s recorded register sets, held to
`tests/fixtures/golden/m65_editor.json` by `test_m65_display.py`, but
for the hardware's 80 × 50 `$D05B` = `$00`, § vic_reset).

**Depends on:** cse_io (io_sync, scr_lo, scr_hi, _io_scr_setup; m65
also io_geometry, io_kbd_flush, `_io_row_x` — the DMA helpers take a
row's address, bank and colour offset from it), zp (_io_scr; c64
scr_src; m65 `_io_col`, `io_colour`, `scr_width`), m65 the geometry in
cse_io's BSS (`scr_height`, `scr_last_row`, `scr_size`, through
platform.inc's operand defines), KERNAL (m65: `CHROUT` directly).

## Theme System

Three BSS bytes control the color scheme: `theme_border`,
`theme_bg`, `theme_fg`.  Values are C64 color indices 0–F (m65: `C`
takes border and background 0–255, the others 0–31; the palette rule
is defined for backgrounds 0–15, § Bugs in TODO).

**Build-time selection:** `make THEME=NAME` or `make THEME=BGF`
(three hex nybbles: border, background, foreground).  The default is
CLOUDY (`fc1`, white on grey) on the C64 builds, readable on a C64
monitor, and CONCRETE (`fbf`, light grey on dark grey) on the m65,
where the highlighting's colours read best (§ The highlighting
palette; the Makefile's `THEME ?=` by platform).  The
Makefile maps names through `_THEME_MAP` and passes
`-DTHEME_BOR=N -DTHEME_BG=N -DTHEME_FG=N`
([build_system.md](../build_system.md)).  screen.s's own fallback
(RADIOACTIVITY, `cb5`) applies only when it is assembled without the
`-DTHEME_*` flags.

**Runtime:** the REPL's `C` command updates the same three bytes
(1, 2 or 3 hex digits for fg / bg+fg / border+bg+fg) and calls
`restore_colors` ([repl.md § `C`](repl.md#c--color-uppercase)).  On
m65 `C` takes up to twelve bytes: the three, then the nine highlight
colours into `hl_user` (§ The highlighting palette).

**The m65's default theme is the user's** (Phase H14).  The defaults
are a RODATA table, `theme_defaults` (16 bytes: border, background,
foreground, then the nine highlight colours, `$FF` for "by the
rules", then `sj_opt`'s four bytes; the loader patches the first
twelve); built from `THEME` with every highlight colour `$FF`.  The
loader overwrites it from the boot stub's POKEs when they are there
([loader.md § The m65 sequence](loader.md#design)): the D81's
`autoboot.c65` writes the marker `$C5` to `0.1EF0` and the twelve
values to `0.1EF1`–`0.1EFC`, then runs `cse`
([build_system.md § The m65 builds](../build_system.md#the-m65-builds)).
`theme_init` copies the table; the theme bytes, `hl_user` and the DMA
job's options follow each other in BSS (asserted), one copy.

| Name          | Code | Border | Bg     | Fg     |
|---------------|------|--------|--------|--------|
| CLOUDY        | fc1  | lt grey| grey   | white  |
| CONCRETE      | fbf  | lt grey| dk grey| lt grey|
| ASPHALT       | fc0  | lt grey| grey   | black  |
| JIFFY         | e61  | lt blue| blue   | white  |
| GREENLAND     | d51  | lt grn | green  | white  |
| MOSS          | d5d  | lt grn | green  | lt grn |
| RADIOACTIVITY | cb5  | grey   | dk grey| green  |
| MSPIGGY       | a21  | lt red | red    | white  |
| BRUCELEE      | 770  | yellow | yellow | black  |
| LEEBRUCE      | 007  | black  | black  | yellow |
| MATRIX        | 005  | black  | black  | green  |
| MILKYWAY      | 001  | black  | black  | white  |
| HERCULES      | 009  | black  | black  | brown  |
| ORANGE        | 880  | orange | orange | black  |
| MUDDY         | 990  | brown  | brown  | black  |
| C64           | e6e  | lt blue| blue   | lt blue|
| C128          | dbd  | lt grn | dk grey| lt grn |
| MEGA          | 661  | blue   | blue   | white  |

**Dependants:** `Makefile` (`_THEME_MAP`)

## Design

Pure 6502 assembly.

**Color RAM.**  On c64 it is static: `restore_colors` fills it and
`scroll_up` only scrolls screen RAM (CSE writes one text colour,
`theme_fg`).  On m65 every cell the terminal writes gets a colour
([cse_io.md § Colour on m65](cse_io.md#colour-on-m65)), so `scroll_up`
moves the colour rows with the screen's, and the screen saves carry
the colour RAM with the screen.

On c64 `scroll_up` uses SEI/CLI around the screen RAM copy to prevent
the VIC from reading partially scrolled data (cosmetic: avoids 1-frame
tear); on m65 each DMA job runs to its end before the next
instruction.

Cursor show/hide toggle the high bit of the screen byte at the cursor
position.  No KERNAL cursor — CSE draws its own (c64: with `$CC` = 1;
m65: the KERNAL keeps its blink off for code started by `SYS`).

## Caveats

- c64: requires `$CC` = 1 (KERNAL cursor disabled).  Set by `io_init`
  (cold init, `cse_recover`) and by `hygiene_after_userland`.
- c64: `scroll_up`'s row pointers live in CSE's own ZP: the source in
  `scr_src` (zp.s), the destination in cse_io's transient `_io_scr`
  (every reader re-derives it via `_io_scr_setup`).  It never writes
  ZP `$80`–`$FF`, so `$FB`–`$FE` survive every REPL scroll
  ([userland_contract.md § 2](../userland_contract.md)).
- On c64 `scroll_up` ends with an unconditional CLI: called with
  I = 1, it returns with interrupts enabled.  The m65 body (two DMA
  jobs) does not touch I.
- c64: `scroll_up` walks the destination rows in X and takes each
  source row from X + 1, so no row index goes on the stack.  Stack
  depth during the scroll: c64 the JSR return address only; m65 three
  nested JSRs more (`fill_col_from` → `rows_from` → cse_io's
  `_io_row_x`).
- m65: the hardware turns the CRT emulation off while V400 is set, so
  80 × 50 (`$D031` = `$E8`) shows none whatever `$D054` bit 5 holds;
  `vic_reset` keeps the bit, and 80 × 25 and 40 × 25 show it again.
  The KERNAL's `ESC 5` and `ESC 4` clear `$D053` (xmega65, 2026-11-30)
  and with it the shadow mask: `screen_mode_set` and BASIC's own mode
  switch alike, not the border.
