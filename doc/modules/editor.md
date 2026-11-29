# editor.s — Keystroke Dispatch + Screen Rendering + Disk I/O (L4)

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/editor.s`](../../src/editor.s) | implementation |
| [`tests/integration/test_editor.py`](../../tests/integration/test_editor.py) | test contract |
| [`tests/integration/test_m65_source_editor.py`](../../tests/integration/test_m65_source_editor.py) | test contract — the editor on the m65 PRG ([§ On m65](#on-m65-the-layout-follows-the-mode)): what m65 changes — the layout per mode, the source in bank 2, the 79 cap, the 47-row view, the colour RAM and the screen save, a mode change between visits — and representatives of the two matrices that cross the bank-2 far pointers; one ROM |
| [`tests/integration/editor_cap.py`](../../tests/integration/editor_cap.py) | test contract — the line cap's matrix (§ Long lines and the overflow indicator): every entry point, a case that fits and one that would pass the cap; run in full by test_editor.py (c64), three cases by test_m65_source_editor.py (80 × 25) |
| [`tests/integration/editor_clip.py`](../../tests/integration/editor_clip.py) | test contract — the clipboard's and the line moves' matrix (§ Clipboard and line moves): each key from a load, the view on forty lines, swaps with a clipboard present, the undo; run in full by test_editor.py (c64), five cases by test_m65_source_editor.py (80 × 25) |
| [`tests/integration/editor_seq.py`](../../tests/integration/editor_seq.py) | test contract — seeded random key sequences against a line model ([testing.md § Principles](../testing.md#principles), item 22): the text, the cursor's line, the refusals, the view's least move and every source row's render after every key, the undo among the keys; one seed, run by test_editor.py (c64) |

## Purpose

The full-screen source editor.  The gap buffer it edits and the
sequential reader the assembler walks belong to
[gap_buffer.md](gap_buffer.md) (L3, bundle-testable without screen
or KERNAL); this module (L4) keeps everything that needs screen RAM,
the KERNAL or the disk: keystroke dispatch, the rendering pipeline,
scroll drivers, smart indent, `enter_editor` / `leave_editor`, and
SEQ save/load.  The layering is compile-time: editor.s imports from
gap_buffer.s, never the reverse.

## Interface

All entry points take their arguments in A or A/X; state lives in
named ZP / BSS variables.  The clobber lists include what a callee
pulls in: an insert that grows the gap buffer clobbers `read_ptr`
and symtab ZP (via `update_workend` → `sym_define`, see
[gap_buffer.md § Interface](gap_buffer.md#interface)), written
"growth" below.

### enter_editor
**In:** none (`IO_CX` / `IO_CY` = the REPL cursor)
**Out:** REPL screen and cursor saved, editor drawn, `state = ST_EDIT`.
Editor cursor and scroll position are the ones left at the last
`leave_editor` (BSS, not reset).  Steps in § Mode switching.
**Clobbers:** A, X, Y, `ed_tmp`, `ed_scr`, `read_ptr` (= save_ptr);
growth on the empty-buffer seed.

### leave_editor
**In:** none
**Out:** REPL screen RAM and cursor restored as `enter_editor` saved
them, `state = ST_REPL`.
**Clobbers:** A, X, Y, `ed_scr`, `read_ptr` (= save_ptr).

### ed_handle_key
**In:** A = PETSCII key code: any key but those main.s keeps —
RUN/STOP, F1–F3 and (m65) HELP ([main.md §
Keyboard](main.md#keyboard)); with a prompt open (`ed_prompt` ≠ 0)
every key, RUN/STOP and F1–F3 included, but HELP
**Out:** the key's edit or move applied (§ Keystroke dispatch), the
affected rows and status bar redrawn, KERNAL cursor synced to the
editor cursor.  A refused key blips (`io_blip`) and changes nothing.
**Clobbers:** A, X, Y, `ed_tmp`, `ed_scr`, `read_ptr`; growth.

### ed_render_status
**In:** none
**Out:** the status bar rebuilt in full (§ Screen layout): the dirty
flag, the project name, col 18's quote-mode `q`, `free:` and the
position.  main.s calls it for F3 in the editor.
**Clobbers:** A, X, Y, `ed_tmp`, `ed_scr`.

### ed_new
**In:** none
**Out:** empty buffer (`gb_init`: the clipboard emptied, `ed_dirty =
0`, `ed_undo = 0`), cursor, scroll state and the mark zeroed,
`workend` republished, project name cleared
(`cur_project_name[0] = 0`).
**Clobbers:** A, X, Y, symtab ZP.

### ed_save_source
**In:** A/X = filename pointer (NUL-terminated PETSCII)
**Out:** success — A = 0, X = 0, Z = 1; `ed_dirty = 0`;
`ed_save_bytes` / `ed_save_lines` = the counts written.  Disk error
— A = 1, X = 0, Z = 0; `ed_dirty` and the buffer unchanged.  Writes
the pre-gap then the post-gap bytes as a SEQ file through
`disk_save_seq` (`@:` replace, see [disk.md](disk.md)).  "Disk
error" means the OPEN failed or the drive refused the file (its
status code is not `0x`: write protect, disk full).
**Clobbers:** A, X, Y, `disk_ptr`, `read_ptr` (= save_ptr), and what
`disk_save_seq` clobbers.

### ed_load_source
**In:** A/X = filename pointer (NUL-terminated PETSCII)
**Out:** A = 0 success: buffer holds the file verbatim, cursor and
scroll at line 1 col 0, `ed_dirty = 0`, `ed_save_bytes` /
`ed_save_lines` = the counts read.  A = 1: disk error or empty file.
A = 2: the file does not fit the buffer.  On 1 and 2 the buffer is
left empty (`ed_init`).  X = 0 and Z set from A on every path (the
REPL's `l` branches on Z).
**Clobbers:** A, X, Y, `disk_ptr`, `ed_scr`, `read_ptr`, symtab ZP,
and what `disk_load_seq` clobbers.

### ed_save_bytes / ed_save_lines
uint16 BSS, exported: byte and line counts of the last successful
SEQ save or load (lines = CRs + 1), printed by the REPL's
`print_seq_stats` as `Nl Mb`.  repl.s's `i` command also writes them
(line count and allocated buffer size) to reuse that printer.

`ed_init` (full reset: `gb_init`, cursor/scroll zeroed,
`update_workend`) is internal; `ed_new` and `ed_load_source` call
it.  The gap-buffer entry points the REPL, `main.s` and the
assembler use (`ed_ensure_init`, `ed_read_*`, `ed_total_lines`,
`clip_base`, `define_ws_syms`) are gap_buffer.s exports
— see [gap_buffer.md](gap_buffer.md).

**Tab width:** `TAB_WIDTH` is a **build-time constant**
(`make TAB_WIDTH=N`, default 8; [build_system.md](../build_system.md)).
It must be a power of two in 1..32 — 1, 2, 4, 8, 16 or 32 — because
`col mod TAB_WIDTH` is computed as `col and TAB_WIDTH-1`; any other
value stops the build with an `.error`.  There is no runtime tab
setting.

**Depends on:** gap_buffer (gb_init, ed_ensure_init, ed_read_rewind,
ed_read_byte, gb_insert,
gb_backspace, gb_cursor_left, gb_cursor_right, gb_home, gb_at_base,
gb_clip_copy, gb_delete, gb_clip_put, gb_rev, clip_base, cb_len,
check_buf_end, ed_total_lines, update_workend), cse_io (io_sync,
io_blip, io_is_tab, pet_to_scr, scr_lo, scr_hi), mem (c64:
cold_enter, cold_leave), disk (disk_save_seq, disk_load_seq,
disk_seq_bytes, disk_seq_lines), screen (m65: screen_save,
screen_restore, colour_fill, row_copy, strip_copy), hilite (m65:
hl_row),
zp (cur_project_name, state, ed_dirty, ed_prompt,
ed_quote, ed_undo, disk_ptr and the editor ZP below).
`BUF_END` / `BUF_FLOOR` from platform.inc: the linker's
`__BORDER_RUN__` / `__BUF_FLOOR__` on c64, constants on m65; both
page-aligned, so the `BUF_END` compares read the high byte only
([gap_buffer.md § Buffer layout](gap_buffer.md#buffer-layout)).

### Zero-page variables

Allocated in zp.s ([zp.md](zp.md)); `gap_lo`, `gap_hi`, `buf_base`
and `read_ptr` are the gap buffer's ([gap_buffer.md § Buffer
layout](gap_buffer.md#buffer-layout)).

| Name | Size | Role here |
|------|------|-----------|
| `ed_top_ptr` | 2 (m65: 4, far) | buffer position of the first visible line (reset by `gb_init`, moved by `gb_ensure_room`) |
| `ed_tmp` | 2 (m65: 4, far) | scratch pointer (indirect addressing) |
| `ed_scr` | 2 (m65: 4, far) | buffer walk / screen pointer for rendering (indirect addressing) |
| `save_ptr` | (2) | alias of `read_ptr`: the scroll copies' source row (`read_ptr` itself: the save's reader) |
| `ed_dirty` | 1 | buffer modified (cross-module flag: written by gap_buffer.s on every edit and by editor.s; read by repl.s's unsaved-changes gates) |
| `state` | 1 | `ST_EDIT` / `ST_REPL`, set by `enter_editor` / `leave_editor` |
| `cur_project_name` | 17 | shown in the status bar; cleared by `ed_new`; on m65 zp.s's BSS, not the base page |
| `ed_cur_col` | 1 | cursor visual column (0-based, ≤ `LAST_COL`); c64 ZP `$57` (zp.s: 26 access sites), m65 editor.s's BSS, in `ed_init`'s run |
| `ed_prompt` | 1 | the open prompt: 0 none, 1 find, 2 go-to (§ Find and go-to); read by `ed_handle_key` and main.s (RUN/STOP, F1–F3), cleared by `refresh_body` (main.md).  c64 ZP `$7C`, m65 zp.s's BSS |
| `ed_quote` | 1 | F3's quote mode: 0 off (the default, the C= letters are commands), nonzero on — the C= letters type their graphics (§ Keystroke dispatch).  Toggled by main.s (F3); read by `ed_handle_key` and `ed_render_status` (the marker).  c64 ZP `$7E`, m65 zp.s's BSS |
| `ed_undo` | 1 | what C=+Z can undo: 0 / 1 nothing, 2 a cut, 3 a cut of the last lines, 4 a paste, 5 a move up, 6 a move down (§ Clipboard and line moves, Undo).  Written by `ed_clip_key` and by gap_buffer.s's `gb_insert` / `gb_backspace` (1) and `gb_init` (0).  c64 ZP `$7F`, m65 zp.s's BSS |

### BSS variables

| Name | Size | Role |
|------|------|------|
| `ed_cur_line` | 2 | cursor line (0-based) |
| `ed_top_line` | 2 | line number at screen row 0 (`ed_cur_line`, `ed_mark1`, `ed_top_line` — on m65 with `ed_cur_col` between: one run, `ed_init`'s loop zeroes it; on c64 `ed_init` zeroes the ZP `ed_cur_col` beside the loop) |
| `ed_save_bytes` | 2 | bytes from last file op |
| `ed_save_lines` | 2 | lines from last file op (right after `ed_save_bytes`: `_seq_stats` copies disk.s's two counts in one loop) |
| `_load_overflow` | 1 | sticky flag: set if `gb_insert` failed during `ed_load_source` |
| `repl_cur_x` | 1 | saved REPL cursor column |
| `repl_cur_y` | 1 | saved REPL cursor row |
| `ed_mark1` | 2 | the mark's line + 1; 0 = no mark (so the BSS-zero cold state has none); right after `ed_cur_line` |
| `rl_row` | 1 | `ed_render_line`'s row (`_sel_row`) |
| `sel_lo`, `sel_hi` | 2 + 2 | the selected lines (`_select`) |
| `sel_l0`, `sel_m0` | 2 + 2 | `ed_cur_line` and `ed_mark1` when the key began (`_sel_redraw`), in their order; a refused or ignored key's exit restores `ed_mark1` from `sel_m0`, and `_view_fix` writes `$FF` to `sel_m0+1` to force the redraw — so a refusal never reaches `_view_fix` (a refused copy returns without it: the cursor only went there and back) |
| `cb_line` | 2 | `_to_line`'s target; paste: the line count before |
| `cb_sl`, `cb_col` | 2 + 1 | the cursor's place (`_here` / `_goto`) |
| `cb_s` | 2 | a start in the text (`_sel_bytes`, the swaps) |
| `cb_eof` | 1 | the selection ends the text (no CR after it) |
| `cb_t` | 2 | `_sel_row`: the row's line; `_select`: the mark's; the swaps: the lower line's start |

Six proc-local scratch bytes (`div10`, `ed_render_status`,
`ed_render_range` (2), `advance_to_vcol`, `ed_handle_key`) are BSS
too, declared inside their `.proc`; CODE is never written
([memory_design.md § Design Principles](../memory_design.md#design-principles)).
The cursor moves keep their aimed-for column on the stack.

**BSS (38 bytes; 60 on m65):** the table's 32 and the six; m65 adds
`ed_cur_col` (1, zp.s's `$57` on c64), `ED_PROMPT` (16), `UNDO_REC` (4) and `rl_end` (1, the column
`ed_render_line`'s text ends at: `hl_row`'s lex limit), which the c64 keeps under the
KERNAL (§ Find and go-to, § Clipboard and line moves).

### Internal functions

| Function | Args | Returns | Notes |
|----------|------|---------|-------|
| `ed_init` | — | — | full reset (see § Interface) |
| `ed_render_line` | X = row, `ed_scr` = line start | `ed_scr` past the CR; X kept | § Rendering; at the text's end the row is all spaces; then `_sel_row` |
| `ed_render_range` | X = from, Y = to (exclusive, ≤ `ED_ROWS`) | — | walks from `ed_top_ptr`; `ed_render_line` for each row, past the text's end too |
| `ed_render` / `ed_render_rows` | — / X, Y | — | all `ED_ROWS` rows / a range, then the full status bar |
| `ed_scroll_up` / `ed_scroll_down` | — | — | § Rendering: `_copy_row` per row, then `ed_render_range` for the new one |
| `_copy_row` | X = source row, `ed_scr` = destination row | — | the whole width; X kept |
| `skip_one_line` | `ed_scr` | `ed_scr` (advanced) | advance `ed_scr` past one line |
| `_ed_scr_back` | `ed_scr` | C=1: `ed_scr` one byte back, A = that byte; C=0: at `buf_base` | over the gap: at `gap_hi` it continues from `gap_lo`, so it reads the text's bytes only, never the gap's |
| `prev_line_start` | `ed_scr` = a line's start | `ed_scr` (retreated) | retreat `ed_scr` to previous line start (`_ed_scr_back`); clobbers A, Y |
| `find_line_start` | — | `ed_scr` = start of the cursor's line | does not move the gap (`_ed_scr_back` from `gap_lo`); clobbers A, Y, preserves X |
| `ed_home` | — | — | `gb_home`, `ed_cur_col` = 0 |
| `_at_eol` | — | Z=1 at the line's end (EOF or a CR at `gap_hi`); else A = the byte at `gap_hi` | |
| `_line_end` | — | — | the cursor right to its line's end (`_at_eol`) |
| `_peek_left` | — | C=1: A = the byte before the cursor; C=0 at `buf_base` | smart indent's strips |
| `_ed_cur_row` | — | X = `ed_cur_line − ed_top_line` (low byte), A = its high byte (N/Z), C=0 when negative | the cursor's screen row |
| `_top_cur` / `_top_from_scr` | — / `ed_scr` | `ed_top_ptr`, `ed_top_line` / `ed_top_ptr` | the cursor's line the view's top / `ed_top_ptr = ed_scr` |
| `_sel_snap` | — | `sel_l0`, `sel_m0` | `ed_cur_line` and `ed_mark1` at the key's start |
| `_seq_stats` | — | A = X = 0, Z=1 | `ed_save_bytes` / `ed_save_lines` = disk.s's `disk_seq_bytes` / `disk_seq_lines`: the save's and load's success tail |
| `visual_col` | — | A = column | visual column of the cursor (0..254) |
| `line_vwidth` | `ed_scr` = line start | A = width | visual width up to CR/EOF; `$FF` on 8-bit overflow |
| `ed_clip_key` | X = the key's index in `clip_keys` | C=1 done, C=0 refused | the thirteen C= keys (`clip_keys`: B X C K J V F G U D T E Z) through a jump table (§ Clipboard and line moves, § Find and go-to, § Page, top and end) |
| `ed_prompt_key` | A = the key | — | the open prompt's key (§ Find and go-to); it blips a refusal itself |
| `_pr_draw` | — | — | the prompt field: the keyword and the text typed, status cols 1–17 |
| `_search` | A = 0 from the find position (`PR_POS`), 1 after it | C=1 found, `cb_s` = the match | the find's text, wrapping, the gap stepped over (`_next`, `_match`) |
| `_to_match` | `cb_s` | — | the cursor there, `ed_cur_line` counting the CRs crossed, then `_find_here` |
| `_find_here` | — | — | `PR_POS` := `gap_hi` (the match after `_to_match`, the cursor's byte at the prompt's open), then `_cap_col` (§ Long lines, *The capped column*) |
| `_mark_policy` / `_mark_clear` | A = the key (kept) / — | — | the mark kept (the first 10 of `ed_keys`) or cleared |
| `_select` | — | `sel_lo`, `sel_hi` | the selected lines: the mark's to the cursor's, or the cursor's |
| `_sel_row` | `rl_row`, `ed_tmp` = the row drawn | — | `ed_render_line`'s tail: the row inverted when its line is within `sel_lo` … `sel_hi` |
| `_sel_redraw` | `sel_l0`, `sel_m0` | — | at the end of a key: `_select`, then `ed_render` when the line or the mark changed and a mark is or was set |
| `_to_line` | A/X = a line | — | the cursor to col 0 of that line (of the last line when there are fewer) |
| `_sel_bytes` | — | `cb_s`, `ed_tmp`, `cb_eof` | the selected lines as the bytes before the cursor (the cursor after them); the mark is its caller's to clear, when the key acts |
| `_here` / `_goto` | — | `cb_sl`, `cb_col` | the cursor's place kept / gone back to |
| `_view_fix` | — | `ed_top_ptr`, `ed_top_line` | the view after lines moved; the full redraw follows at the key's end |
| `_ins_capped` | A = byte | C=1 inserted; C=0 refused | the line's width after the insert measured first — the cursor's column, the byte's column after it (`next_col`), the rest of the line from there (`line_vwidth_from`) — and `gb_insert` only when it stays within `LAST_COL`: the cap of printable, INS, TAB and RETURN's tab (§ Long lines); a refused byte is never inserted, so the buffer neither grows nor drops its clipboard for it |
| `next_col` | A = byte, X = vcol | A = X = the column after it; Z=1 when that wrapped past 255 | X + 1, or for a tab (`$A0` or `$09`) the next stop, (X or `TAB_WIDTH − 1`) + 1; clobbers nothing else |
| `advance_to_vcol` | A = target col | — | cursor right toward the target, stopping at CR/EOF or before a char that would overshoot |
| `_strip_label_tab` / `_strip_leading_tab` | — | — | smart-colon (§ Tab character) |
| `load_insert` | A = byte | — | `ed_load_source` callback: `gb_insert`, sets `_load_overflow` on failure, then drops the rest |

## Design

### Screen layout

**Highlighting (m65).**  Every source row the editor draws is coloured
by its syntax: `ed_render_range` runs hilite.s's `hl_row` on each row
after `ed_render_line` has drawn it, and `_copy_row`, the scrolls'
row copy, copies the row's colours with it (screen.s's `row_copy`, one
DMA job for the row and one for its colours; [hilite.md](hilite.md)).  The status row stays in
the foreground colour; the context strip shows the REPL rows in their
own colours (`strip_copy`).

```
Rows 0–21   Source text (ED_ROWS = 22 visible lines)
Row 22      Status bar (reversed video)
Rows 23–24  Context strip: the 2 REPL rows above the prompt
```

The status bar (40 columns, all reversed):

```
*filename          free:0800-HHHH LLLL,CC
0  1-16         19-23 24-27 29-32 33-36 37 38-39
```

Col 18 shows an inverted `q` (`$91`, flush with the reversed bar)
while *quote mode* is on (`ed_quote` ≠ 0, F3): the C= letters type
graphics.  It is the bar's one free cell — the name and the
prompt field end at col 17 — and the same column on m65.  Drawn by
`ed_render_status`; F3 in the editor rebuilds the bar.

- Col 0: dirty flag (`*` if modified, space if clean)
- Cols 1–16: project name (`cur_project_name`, a trailing `,x` type
  suffix stripped)
- Cols 19–23: `free:` label
- Cols 24–27: lower free address — always `0800` (`workstart`)
- Col 28: `-`
- Cols 29–32: upper free address, `clip_base - 1` (= `workend`;
  `clip_base` is `buf_base` without a clipboard)
- Cols 33–39: cursor position as `LLLL,CC` (1-based): the line
  number right-aligned in cols 33–36 with leading blanks (col 33 is
  blank below line 1000, so it doubles as the separator), clamped
  at 9999; the column as two digits in cols 38–39.

The status bar is rebuilt in full (`ed_render_status`) by every
redraw that goes through `ed_render` / `ed_render_rows` — mode
entry and most edits.  Cursor moves update only cols 33–39
(`ed_status_pos`).  Every edit ends in `ed_mark_edited`, which
draws the reversed `*` in col 0 (the edit's `gb_insert` /
`gb_backspace` has set `ed_dirty`) and refreshes cols 29–32
(`ed_status_free`) and the position — so the marker appears on edits
that scroll instead of re-rendering (RETURN on the bottom row).
Cols 19–28 (`free:`, `workstart`, `-`) are a constant field, one
table (`st_free`) copied by `ed_render_status`.

**The prompt field.**  While a prompt is open,
cols 1–17 (the project name's) show its keyword and the text typed
after it, reversed: `find:` and up to 12 characters, `goto:` and up
to 5 digits (cols 1–5, then 6–17).  The other fields stay; when the
prompt ends the bar is rebuilt (`ed_render_status`), the project name
back.  The same columns on m65.

### Rendering

`ed_top_line` and `ed_top_ptr` cache the line number and buffer
position of the first visible line.  All rendering works from this
anchor.

- `ed_render_line` — renders one line from `ed_scr` into a screen
  row, transparently skipping the gap.  PETSCII
  → screen code with `pet_to_scr`, as the REPL's `io_putc`: $40–$5F
  → $00–$1F (`@`, lowercase, `[ £ ] ↑ ←`), $A1–$BF → $61–$7F (the C=
  graphics), $C1–$DA → $41–$5A (uppercase), $20–$3F as is.  `$A0`
  (tab) expands to spaces up to the next `TAB_WIDTH` column, and so
  does `$09`: both are tabs
  (`io_is_tab`).  A line wider than 39 columns gets a
  normal (not reversed) `>` ($3E) in col 39 and the rest of it is
  skipped; the row is padded with spaces, and so is a row past the
  end of the text — all spaces.  The selection's inversion is the
  renderer's last step, so a selected trailing empty line (the text
  ending in a CR) shows inverted like any other.
- `ed_render_range` — renders screen rows `from` to `to` by
  advancing from `ed_top_ptr`; rows past EOF come out blank.
- `ed_render` — full redraw: all 22 rows (`ED_ROWS`) + status bar.

Scrolling copies the 21 rows that stay on screen RAM and renders
only the new one:

- `ed_scroll_up` — cursor moved below row 21: copy rows 1–21 up to
  0–20, render the new bottom row, advance `ed_top_ptr` /
  `ed_top_line`.
- `ed_scroll_down` — cursor moved above row 0: copy rows 0–20 down
  to 1–21, render the new top row, retreat `ed_top_ptr` /
  `ed_top_line`.

On c64 the editor writes screen RAM only; colour RAM keeps the theme
colour ([screen.md § Design](screen.md#design)); on m65 it writes the
colour RAM too (§ Highlighting).

### Mode switching

RUN/STOP toggles between REPL and editor; the main loop handles the
key (with release debounce) and calls `enter_editor` /
`leave_editor` ([main.md § Keyboard](main.md#keyboard)).
RUN/STOP+RESTORE in the editor redraws the REPL and sets
`state = ST_REPL`; the source is kept
([main.md § Global keys](main.md#global-keys-both-modes)).
An open prompt ends with it (`refresh_body` clears `ed_prompt`).

**`enter_editor`:**
1. Save the REPL cursor (`IO_CX`, `IO_CY`).
2. Save REPL screen RAM (1000 bytes) to the REPL screen save, the
   RAM under the I/O at `$D000–$D3E7` ([memory_design.md § Memory
   Map — Runtime (C64
   builds)](../memory_design.md#memory-map--runtime-c64-builds)):
   `copy_1000` writes it with `$01` = `$34` (all RAM) and puts `$01`
   back.  Then the context strip: copy two REPL rows — starting two
   rows above the REPL cursor row, or row 0 when the cursor is in
   rows 0–1 — to rows 23–24, from the screen itself, before anything
   else draws.  The copy runs downwards (last byte first), so rows
   22–23 → 23–24 (the cursor on row 24) do not overwrite their own
   source.  The strip copy reads and writes screen RAM, so it needs
   no banking.
3. `ed_ensure_init`.
4. Smart indent seed: if the buffer is **truly empty** — both
   `gap_lo == buf_base` (no content before the gap) AND
   `gap_hi == BUF_END` (no content after the gap) — insert a
   single `$A0` (tab) byte and set `ed_cur_col = TAB_WIDTH`,
   leaving `ed_dirty = 0`.  Both halves of the test are needed
   because after `ed_load_source` the cursor is at the start:
   `gap_lo == buf_base` holds although the loaded source lives in
   `[gap_hi, BUF_END)`.
5. Full render (`ed_render`): it draws each of rows 0–21 in full,
   padded with spaces, so nothing clears them first.
6. Sync the KERNAL cursor to the editor cursor, `state = ST_EDIT`.

**`leave_editor`:** copy the saved REPL screen back (`copy_1000`,
its own `$34`), restore the REPL cursor (`io_sync`),
`state = ST_REPL`.

This is a full screen swap — no shared display area.  The editor
owns all 25 rows while active; the REPL gets its screen back
verbatim.

### Keystroke dispatch

`ed_handle_key` handles one key per call and always ends by syncing
the KERNAL cursor to the editor cursor (`ed_sync_cursor`).  "Refused"
means: `io_blip`, nothing changes.

| Key | Action | Redraw |
|-----|--------|--------|
| SHIFT+SPACE ($A0), the MEGA65's TAB ($09) | Tab: insert the key's own byte, `ed_cur_col` advances to the next `TAB_WIDTH` column.  Refused if the line would be wider than 39 columns after it (the width it would have, measured before the insert: `_ins_capped`, § Long lines), or the buffer is full. | cursor row + status |
| LEFT | `gb_cursor_left`, `ed_cur_col` recomputed (`visual_col`; a tab is crossed in one step).  Refused at col 0 — LEFT does not wrap to the previous line. | status pos |
| RIGHT | `gb_cursor_right`, `ed_cur_col` recomputed.  Refused at a CR (no wrap), at EOF, or when the step would put the cursor past col 39 (a tab is crossed in one step, so from col 32 a tab would land on col 40, the next screen row). | status pos |
| UP | `ed_cursor_up`: home → left over the CR → home → `advance_to_vcol(old col)`.  Refused on line 1. | scroll down if above the viewport, else status pos |
| DOWN | `ed_cursor_down`: to the line's end and right past the CR → `advance_to_vcol(old col)`.  Refused on the last line. | scroll up if below the viewport, else status pos |
| HOME | `gb_home`: start of the current line, col 0 | status pos |
| DEL | `gb_backspace` (a tab goes in one step).  At col 0 of a later line: join with the previous line, the cursor at the join point — at most col 39, when the previous line is wider (loaded) — and the viewport follows if the cursor leaves it.  At col 0 of line 1: refused. | cursor row to bottom + status |
| INS | `_ins_capped($20)` then `gb_cursor_left`: opens a space at the cursor, cursor stays.  Refused if the line would be wider than 39 columns after it (the width it would have, measured before the insert: `_ins_capped`, § Long lines), or the buffer is full. | cursor row + status |
| RETURN | Smart indent (§ Tab character).  Refused if the buffer is full. | previous row to bottom; on the bottom row a scroll, then the two bottom rows (the split line's halves) + status |
| printable ($20–$7E, $C1–$DA; in quote mode also $A1–$BF, the C= letters' graphics) | Insert at the cursor, `ed_cur_col + 1`.  Refused if the line would be wider than 39 columns after it (the width it would have, measured before the insert: `_ins_capped`, § Long lines), or the buffer is full.  `:` typed at the end of a line triggers the smart colon (§ Tab character). | cursor row + status |
| C=+B / MEGA+B ($BF) | Set the mark on the cursor's line; on the marked line, clear it (§ Clipboard and line moves). | full redraw (the selection inverted) |
| C=+X / MEGA+X ($BD) | Cut: the selected lines into the clipboard.  Refused when the clipboard would reach below the buffer's floor — the cursor and the mark as before. | full redraw + status |
| C=+C / MEGA+C ($BC) | Copy: the selected lines into the clipboard.  Refused if they cannot get the space — the mark and the undo as before. | full redraw (the selection cleared) |
| C=+V / MEGA+V ($BE) | Paste: the clipboard's lines above the cursor's line.  Refused if the clipboard is empty or the buffer full. | full redraw + status |
| C=+K / MEGA+K ($A1) | The cursor's line swaps with the line above; the cursor goes with its line.  Refused on line 1. | full redraw + status |
| C=+J / MEGA+J ($B5) | The cursor's line swaps with the line below; the cursor goes with its line.  Refused on the last line. | full redraw + status |
| C=+K / C=+J with a mark | The selected lines move up / down a line (the line above / below goes to their other side); the mark and the cursor go with them.  Refused when they start on line 1 / end on the last line. | full redraw + status |
| C=+F / MEGA+F ($BB) | Find: opens the `find:` prompt (§ Find and go-to). | status |
| C=+G / MEGA+G ($A5) | Go to a line: opens the `goto:` prompt (§ Find and go-to). | status |
| C=+U / MEGA+U ($B8) | Page up (§ Page, top and end).  Refused on line 1. | full redraw + status |
| C=+D / MEGA+D ($AC) | Page down (§ Page, top and end).  Refused on the last line. | full redraw + status |
| C=+T / MEGA+T ($A3) | Top: line 1, col 0. | full redraw + status |
| C=+E / MEGA+E ($B1) | End: the end of the last line, at most col 39 (§ Long lines: on a long last line the cursor rests on its `>`). | full redraw + status |
| C=+Z / MEGA+Z ($AD) | Undo the last cut, paste or move, once (§ Clipboard and line moves, Undo).  Refused when there is nothing to undo or a cut's lines no longer fit — the cursor where it was. | full redraw + status |
| anything else | Ignored, no blip, nothing changes — the mark included (control codes, $7F–$C0 but $A0 and the thirteen C= keys above, $DB–$FF; in quote mode, $7F–$9F and $C0 instead of $7F–$C0). | — |

**Quote mode.**  F3
([main.md § Global keys](main.md#global-keys-both-modes)) toggles
`ed_quote`.  While it is set the thirteen C= / MEGA keys above are no
commands: they and every other C= letter ($A1–$BF) are printables,
inserted as their PETSCII graphic.  The status bar shows an inverted
`q` in col 18 (§ Screen layout).  F1 and F2 leave the editor
([main.md § Layer 4](main.md#layer-4-main_loop-event-loop)); F1–F3
inside a prompt are refused by it.

While a prompt is open (`ed_prompt` ≠ 0) the
table above does not apply: every key goes to `ed_prompt_key`
(§ Find and go-to), RUN/STOP included (main.s routes it to the editor
instead of the REPL).

UP / DOWN aim for the cursor's current visual column; on a shorter
line the cursor stops at its end (or before a tab that would
overshoot), and that shorter column is the target of the next move —
there is no remembered goal column.

### Buffer-full refuse

Every inserting key (RETURN, INS, TAB, printable) checks the carry
returned by `gb_insert` and is refused when the gap buffer is full
(the gap exhausted and no page left above `BUF_FLOOR`, even with the
clipboard dropped — see
[gap_buffer.md § gb_ensure_room](gap_buffer.md#gb_ensure_room)):
`ed_cur_col` / `ed_cur_line` do not move, so the bookkeeping never
drifts from the buffer contents.

`ed_load_source` uses a separate mechanism: `load_insert` sets the
sticky `_load_overflow` flag on the first failed `gb_insert` and
drops every later byte; `ed_load_source` then empties the buffer and
returns 2 ("file too large"), which the REPL reports as `;?too big`.

### Tab character

**Two tab characters.**  Two keys type a tab: SHIFT+SPACE types
`$A0`, the C64's tab; the MEGA65's TAB types `$09`, the real TAB
(ASCII's, what other editors and cross-assemblers write).  Each
inserts its single byte into the gap buffer.  Both are tabs
wherever the source is read —
the widths and the cursor (`next_col`, `visual_col`,
`line_vwidth`), rendering, LEFT / RIGHT / DEL, smart indent's strips,
the long-line warning and the assembler's white space — through
`io_is_tab` ([cse_io.md](cse_io.md)), and both keys go through the
TAB path below, each inserting itself.  The editor itself writes
`$A0` only: smart indent's gutter tab and `enter_editor`'s seed.
Loading and saving keep the bytes as they are.  On screen, a tab
(`$A0` or `$09`) renders as spaces up to the next `TAB_WIDTH` column
(minimum 1 space).  In the buffer it remains one literal byte,
whatever its visual width.

**Visual column tracking.**  `ed_cur_col` is the visual (screen)
column, not the byte offset into the line.  A tab advances it by
1–`TAB_WIDTH` columns depending on where it starts; LEFT / RIGHT /
DEL cross a tab in one keystroke.

**Smart indent.**  RETURN applies these steps in order:

1. If the cursor is at column 0: insert `$0D`, done.  This keeps
   labels and unindented content below the split as they are.
2. Remove every tab (`$A0` or `$09`) directly left and right of the
   cursor (all adjacent tabs absorbed into the gap).
3. If the byte now left of the cursor is `:`, the smart colon runs
   (below).
4. Insert `$0D` + `$A0`.  With room for the `$0D` only (one byte
   left at `BUF_FLOOR`), the new line opens without its tab and
   `ed_cur_col` = 0; with no room, RETURN is refused.  When
   the tab would make the new line wider than 39 columns — the text
   after the split moves right to the tab stop, so a 39-column line
   split at col 1 would become 46 — the new line opens without its
   tab too (`ed_cur_col` = 0): the text then starts at col 0, no
   further right than it was.

**Smart colon.**  `_strip_label_tab` removes **one** tab — the
first byte of the line, if it is `$A0` or `$09` — so a label slides
to column 0; it does nothing when the line has a `;` before the cursor
(a colon in a comment).  It runs when `:` is typed at the end of a
line and in RETURN step 3.

So every new line gets a gutter tab when it fits, labels lose their
gutter when they are typed (or when RETURN follows the colon), and
splitting a line in mid-gutter removes the tabs around the split so
neither side gets a double tab.  `enter_editor` seeds one tab when
the buffer is empty so the first line is ready for an instruction.

**Inside quotes too.**  The editor does not know strings:
a tab between quotes is shown as the gap to the next tab stop, and a
program that prints the string prints one character (`$A0` the
shifted space, `$09` the KERNAL's TAB).  The bytes are kept; the
assembler's string scanners (`.db`, `.str`, `.scr`, `.bas`, a
character literal) take every byte up to the closing quote as it is.

The sequential reader passes both tab bytes through as is; the assembler's
whitespace skipper treats `$A0` and `$09` as whitespace
(`io_is_blank`).

### On m65: the layout follows the mode

The editor uses the whole screen of the current mode.  Every number
in § Screen layout is the run-time geometry
([platform_layer.md § Display](../platform_layer.md#display),
*The geometry*):

```
Rows 0 … H−4   Source text (ED_ROWS = H − 3: 22 in 40 × 25 and 80 × 25, 47 in 80 × 50)
Row  H−3       Status bar
Rows H−2, H−1  Context strip: the 2 REPL rows above the prompt
```

The status bar keeps the c64 fields and their order.  Cols 0–18 (the
dirty flag, the project name, at most 16 characters) are as on c64;
the `free:` field and the position field are anchored to the right
edge — `free:aaaa-bbbb` at W − 21 … W − 8, `LLLL,CC` at W − 7 … W − 1 —
so in 40 columns the bar is the c64 bar and in 80 columns the gap
between is blank.  The free field shows the program region,
`workstart`–`workend` (`2000`–`BFFF`): fixed on m65, because the source
text is not in bank 0.  The screen save around the editor is the
mode's width × height
([platform_layer.md § Screen save](../platform_layer.md#screen-save)).
`ESC 4` / `5` / `8` do not switch the mode while the editor runs:
ESC is ignored there and the digit is typed ([main.md § REPL mode
keys](main.md#repl-mode-keys)).

**Line length on m65:** `LINE_MAX` = 79 visual columns, a platform
constant (c64 39), not the width.  Typing is
refused at `LINE_MAX` and at the screen's last column, whichever is
smaller: in 40 × 25 the cap is 39, and a longer line (written in 80
columns, or loaded) shows `>` in col 39 as on c64 and cannot grow
there.  Since `LINE_MAX` is 80 columns' last column, the editor's
caps (printable, INS, TAB, RIGHT; RETURN's tab, the DEL join's
cursor) are `LAST_COL` in every mode — the
c64 code with its 39 named by the operand define.

**Entering after a mode change.**  The cursor's line and column
outlive the editor between visits, the mode may not: on entry a
column past the last column puts the cursor at its line's start
(`gb_home`), and a cursor row at or below `ED_ROWS` makes the
cursor's line the top of the view (as the DEL join's top adjustment).
The source is not changed.

**The m65 bodies.**  The screen save is screen.s's `screen_save` /
`screen_restore` (one DMA copy of the mode's width × height, and one of
its colour RAM), then `colour_fill` (the foreground) on entry; the
context rows are copied from the save with their colours (screen.s's
`strip_copy`, one DMA job for the rows and one for their colours, so
`d`'s highlighted rows stay highlighted there); the
source rows are not cleared first (`ed_render` writes every one).
The row scrolls (`ed_scroll_up` / `ed_scroll_down`) copy row by row,
`ED_LAST` rows: on c64 a byte loop, on m65 `row_copy`'s two DMA jobs a
row (the row and its colours; a quarter of the byte loop's
instructions in 80 × 50); the one-DMA-job scroll is screen.s's
`scroll_up`, the REPL's.
The status bar's right fields are written through `_ed_status_right`
(the row's address + width − 40, so the c64 columns 19–39 serve);
`free:` shows `PROG_LO`–`PROG_HI`, the whole field in `st_free`, and
is not redrawn by `ed_mark_edited`, since it never changes.  Tests:
`tests/integration/test_m65_source_editor.py`.  A source with lines
over 39 columns assembles on m65 and is truncated, with the warning,
by the C64 build.

### Long lines and the overflow indicator

**Terminology.**  Screen columns are 0-indexed.  Typed content fills
visual cols **0..38** — a line holds at most **39 columns** of
content — and col **39** is the *cursor rest*, where the cursor sits
after a full line; no typed content goes there.  `ed_cur_col` is
this 0-indexed visual column; its range is **0..39**.  On m65 the
cap is `LAST_COL` (79 in 80 columns, 39 in 40 × 25) and the reader's
`LINE_MAX` 79 (§ On m65); every 39 below is `LAST_COL` there.

**The invariant.**  No key makes a line wider than 39 visual
columns, and no key puts the cursor past col 39.  This is a **hard
invariant**: the rendering, the cursor motion, the status bar's
position field and the row math assume `ed_cur_col` ≤ 39.  Two
sources may still put a wider line into the buffer — a loaded file
and the DEL join (below); such a *long line* is shown clipped,
cannot grow, and its hidden part cannot be reached.

**Width is not additive.**  A tab ends at the next `TAB_WIDTH` stop,
so one byte inserted before a tab changes the line's width by 0 to
`TAB_WIDTH` columns: 31 spaces and a tab are 32 columns wide, 32
spaces and a tab 40.  A check of the width *before* the change ("is
the line already full?") misses every such jump.  Every rule below
therefore measures the line **after** the change, and a step of the
cursor by the width of the byte it crosses.

**The entry points.**  The only places where a line's width or the
cursor's column changes, each with the rule that keeps the
invariant — so no other code needs to check it:

| Where | Rule |
|-------|------|
| Printable | The cursor's line measured as it would be after the insert (`_ins_capped`: the cursor's column, the byte's column after it, the rest of the line); wider than 39 → refused (blip), nothing inserted — the buffer, `ed_dirty`, `ed_undo` and the clipboard untouched. |
| INS | The same for the opened space. |
| TAB | The same for the `$A0` or the `$09`. |
| RETURN at col 0 | `$0D` only: the rest of the line keeps its columns. |
| RETURN mid-line | Smart indent (§ Tab character): `$0D` + `$A0`.  When the tab would make the new line wider than 39 — the rest moves right to the tab stop: a 39-column line split at col 1 would become 46 — the new line opens without its tab (`ed_cur_col` = 0); the rest then starts at col 0, no further right than it was. |
| Smart colon | Removes one tab: the line only narrows. |
| DEL inside a line | One byte goes: the line narrows or keeps its width (a tab after it absorbs the column). |
| DEL at col 0 (join) | Always joins — no split, no blip (below); the joined line may be long.  The cursor goes to the join point, at most col 39 (the capped column, below). |
| Find (a match) | The cursor goes to the match, at most col 39: a match in a long line's hidden part leaves the cursor on the line's `>` (col 39), which tells the user the match is there (§ Find and go-to). |
| END (C=+E) | The last line's end, at most col 39: on a long last line, its `>`. |
| Load from SEQ | Verbatim, no width check: a file's lines may be long (§ Warnings). |
| `enter_editor` seed, `ed_new` | One tab (`TAB_WIDTH` columns) / an empty buffer. |
| Cut, paste, swap | Whole lines move, each keeping its bytes and so its width; the cursor goes to col 0 (cut, paste) or keeps its column on its own line (swap). |
| RIGHT | Refused when the step would end past col 39: the column after it is `ed_cur_col` + the width of the byte it crosses (a tab crosses up to `TAB_WIDTH` columns at once — from col 32 a tab would land on col 40, the next screen row). |
| LEFT, HOME | Toward col 0 only. |
| UP, DOWN | `advance_to_vcol(ed_cur_col)`: stops at the line's end or before a byte that would overshoot, so never past the column it left. |

**The capped column.**  Find, END and the DEL join place the cursor
at a byte of the text, not by a column; the column that byte has may
be past 39 on a long line.  One rule places all three: when it is,
the cursor goes to the line's start and then right to col 39
(`advance_to_vcol(LAST_COL)`), so the gap and `ed_cur_col` stay in
step and the cursor is on the `>`.  `_cap_col` is the rule's one body;
LEFT, RIGHT and DEL inside a line store their column through it too —
never past 39 there, so only its first half runs.

| Entering after a mode change | A column past the last one puts the cursor at its line's start (§ On m65). |

**Long lines.**  A line wider than 39 columns is rendered clipped: a
normal-video `>` ($3E) in col 39 instead of its 40th column, the rest
skipped.  It cannot grow — every insert measures over 39 and is
refused — but it can shrink (DEL, RETURN).  The cursor stops at col
39 (RIGHT's rule); the hidden part cannot be reached — there is no
horizontal scrolling.

**Workflow.**  The user sees the `>` and knows the line is too long.
The fix is manual: RETURN at a visible column, a shorter expression,
a cut comment.  This matches the C64, where the screen width is a
hard physical constraint.

**Tests.**  `editor_cap.py` is this section's matrix: each row of the
table with a case that fits and a case that would pass the cap, from
a load, checked whole — the buffer, the cursor's line and column, the
KERNAL cursor, `>` on exactly the long rows, a refusal's blip with the
buffer and `ed_dirty` as before — on the c64; m65, whose caps are the
same code with `LAST_COL` 79, runs four of its cases in 80 columns
and the 40-column long line.

**Rationale — joins and loads keep long lines.**  A DEL join or a
load that makes or brings a line wider than 39 preserves every byte
where the user put it.  Two other policies were tried and rejected:
refusing the join flat (the user's edit was valid; the editor doing
nothing surprised), and a forced newline at the largest column ≤ 39
(no data lost, but a CR appeared where the user had not put one).
Keeping the long line, with `>` and the `;!long` warnings, leaves the
split to the user.

**Warnings.**  After every successful SEQ load and save the REPL
scans the buffer and prints `;!long LN` (1-based line number) for
each line wider than 39 visual columns.  The assembler reads at most
39 bytes of a line ([gap_buffer.md § ed_read_line](gap_buffer.md#ed_read_line))
and warns `;!N: truncated`
([asm_src.md § Error and warning lines](asm_src.md#error-and-warning-lines)).

### Clipboard and line moves

The editor copies, cuts, pastes and swaps whole lines.
The keys are C= (MEGA on m65) with a letter: ordinary key codes
from `GETIN`, the same on both platforms — no modifier is read.

**Selection.**  C=+B sets the *mark* on the cursor's line; C=+B on the
marked line clears it.  While a mark is set, the selected
lines are shown **inverted**: their rows in reverse video, the whole
width (`ed_render_line` reverses a row whose line is selected, so every
way a row is drawn — a full redraw, a range, a scroll — shows it).
After a key that changed the mark, or moved the cursor to another line
while a mark is set, the editor redraws the view, so the inverted
block follows the cursor.  The
*selected lines* are those from the mark's line to the cursor's
line, inclusive, in either order — or the cursor's line alone when
no mark is set.  The cursor keys and HOME keep the mark; cut and copy
use it and clear it when they act; every other key that acts clears it
(`_mark_policy`) — a refused or an ignored key changes nothing, the
mark included (`ed_handle_key` puts the snapshot's mark back on those
exits) — and so do a load and `ed_new`.  RUN/STOP to the
REPL and back keeps it.

**The clipboard** holds whole lines, each ending in a CR, and lives
below the text, at the bottom of the gap buffer's region
([gap_buffer.md § The clipboard below the
text](gap_buffer.md#the-clipboard-below-the-text)): the buffer's
growth carries it, and it costs its length there — on the c64 the
top of the workspace (`workend` moves down), on m65 source-region
bytes — and no other memory.  It survives cursor moves,
edits, leaving and entering the editor, `a`, `s` and RUN/STOP+RESTORE;
`k`, `l` (a SEQ load) and `ed_new` empty it.

| Key | Effect | Cursor after |
|-----|--------|--------------|
| C=+X (cut) | The selected lines are copied into the clipboard (the old one dropped) and deleted (`gb_clip_copy`, `gb_delete`).  Cutting the last line, which has no CR, adds one to the clipboard and deletes the CR before the cut lines, so no empty line is left behind.  Refused when the clipboard would reach below the buffer's floor (as copy). | col 0 of the line now in the cut lines' place (the last line, when they were at the end) |
| C=+C (copy) | The selected lines are copied into the clipboard (the old one dropped); the text is unchanged.  Refused if the clipboard would reach below the buffer's floor (`BUF_FLOOR`); the old clipboard then stays. | unchanged |
| C=+V (paste) | The clipboard's lines are inserted above the cursor's line; the clipboard stays, so pasting again repeats them.  Refused if the clipboard is empty or the gap and the growth left (the clipboard kept) cannot hold it. | col 0 of the line it was on (now below the pasted lines) |
| C=+Z (undo) | The last cut, paste or move undone, once (**Undo**, below): a cut's lines back, a paste's lines deleted, a move moved back.  Refused when there is nothing to undo or a cut's lines no longer fit. | col 0 of the first restored line (cut), of the line the lines were pasted above (paste), of the cursor's line before the move (move) |
| C=+K / C=+J | The cursor's line and the line above / below exchange their contents; the CRs between lines stay where they are (so the last line needs none).  Done in place by three reversals (`gb_rev`: the upper line, the lower line, then both): no free byte needed.  Refused on line 1 / the last line. | on its own line, now one up / down, same column |

**Moving a block.**  With a mark set, C=+K / C=+J
move the selected lines (the mark's to the cursor's) up / down one
line: the line above / below them goes to their other side, by the
same three reversals with the selected lines as one part (the upper
part, the lower part, then both).  The mark and the cursor move with
the lines (the cursor's column kept), so the block stays selected and
shown inverted; K and J join the keys that keep the mark (`ed_keys`'
first 10: the cursor keys, HOME, B, X, C, K, J).  Refused when the
lines start on line 1 (K) or end on the last line (J).  Without a
mark, K and J swap the cursor's line as in the table above — the
same code, the selection being that one line.

**Undo.**  C=+Z undoes the last cut, paste or move (a swap or a
block move), once: afterwards there is nothing to undo — no redo.  A
cut's lines come back where they were from the clipboard, which still
holds them (a cut of the last lines gets its CR before them back and
the clipboard's added one is dropped); a paste's lines are deleted; a
move is undone by the opposite move, from the cursor's line and the
mark it left, so the mark (when one was set) and the cursor go back
with the lines.  Typing, DEL, RETURN, INS and TAB are not undoable,
and every one of them ends the chance to undo — every edit goes
through `gb_insert` / `gb_backspace`, which store their `ed_dirty` 1
in `ed_undo` too — as do a copy (it replaces the clipboard a cut's
undo needs), a load, `ed_new` and `k` (`gb_init`'s 0).  Cursor moves,
the mark, find, go-to, page / top / end, leaving the editor and coming
back (an empty text excepted: it gets its seed tab, an edit), `a` and
`s` keep it.  A refused undo — nothing to undo, or a cut's lines that
no longer fit (the room the cut freed can be a page short) — blips
and keeps the undo, the cursor where it was.  In quote mode (F3), C=+Z types its
graphic as the other C= letters do.  `ed_undo` (zp.md; c64 `$7F`) is
0 or 1 for nothing, 2 a cut, 3 a cut of the last lines, 4 a paste, 5
a move up, 6 a move down; the operations record themselves at their
end in `UNDO_REC` (4 B: c64 under the KERNAL after the prompt, cold
code alone reads it; m65 BSS) — a cut its first line, a paste the
line below the pasted lines and their byte count, a move the cursor's
line and the mark after it.  The undo is `ed_clip_key`'s 13th key and
reuses the operations' code: a cut's undo is a paste at its line, a
paste's a `gb_delete` of its bytes.

`ed_dirty` is set by cut, paste, swap and undo, not by the mark or copy.
The view (`_view_fix`) moves as little as it can, as the cursor keys
move it (§ Rendering): it stays when the cursor's line is still in the
view the key began with; else it scrolls until that line is on the top
row (the line went above the view) or on the bottom row (below it) — a
paste or a swap down on the bottom row scrolls by the lines the cursor
moved down.  (The moves a key makes on the way, `_to_line`, leave
`ed_top_line` as it was.)  Cut, paste, swap and undo then redraw in full.
The line cap is untouched: lines move whole (§ Long lines, the
entry-point table).

**The document wins.**  When an insert — a printable, INS, TAB,
RETURN — needs a free byte and the buffer can grow no further, the
clipboard is dropped and the buffer grows into its bytes;
only an insert that does not fit even then is refused.  A paste
cannot drop the clipboard it inserts: it is refused instead.

### Find and go-to

C=+F and C=+G open a *prompt* in the status
bar's prompt field (§ Screen layout): `find:` or `goto:`, then what
is typed.  The prompt is a mode of `ed_handle_key`: `ed_prompt`
(zp.s) holds which one is open, and every key goes to
`ed_prompt_key` (KCODE) until it ends.  Opening one clears the mark
(the usual policy); the cursor stays in the text throughout.

**Find.**  The text typed is searched as typed, byte for byte (no
case folding), from the *find position* on, wrapping from the end of
the text to its start; a match never spans a line (the text holds no
CR).  The find position is the cursor's byte when the prompt opens
and the current match after every move to one — not the cursor,
which a match in a long line's hidden part leaves left of it, on the
line's `>` (§ Long lines, *The capped column*): a search from the
cursor would find that match again, and RETURN would never get past
it.  It is an address after the gap, which the gap's moves to the
left leave in place.  Two hidden matches on one line look alike — the
cursor on the same `>` — and RETURN steps from the one to the other.
Searching reads the gap buffer in place (the bytes after the gap,
then those before it, stepping over the gap), without moving it.

| Key | Effect |
|-----|--------|
| printable ($20–$7E, $C1–$DA) | Appended when the text has fewer than 12 characters.  The cursor stays when the longer text still matches at the find position, else goes to its next match.  Refused (the text unchanged) when there is none, or the text is full. |
| DEL | The last character dropped; the cursor stays (the shorter text matches there too).  Refused on an empty text. |
| RETURN | The next match after the find position; the cursor stays when the current match is the only one.  With nothing typed: the find ends. |
| a cursor key, HOME, RUN/STOP, ESC ($1B, the MEGA65's) | The find ends; the cursor stays at the match (on the `>` for a hidden one).  The key does nothing more. |
| any other | Refused. |

**Go to.**  Digits, at most 5; DEL drops the last (refused with none).
RETURN goes to that line — col 0, the last line when the text has
fewer, line 1 for 0 — and ends the prompt; RETURN with no digits, a
cursor key, HOME, RUN/STOP or ESC end it with the cursor where it
was.  Any other key is refused.

A move by either (`_to_line`, then the match's column) is followed
by `_view_fix` — the view moves as little as it can — and a full
redraw.  The typed text, its length and the key being handled are
`ED_PROMPT`'s 16 bytes (`PR_TEXT`, `PR_LEN`, `PR_KEY`, `PR_POS`: the
find position),
which the cold code alone reads: on the C64 under the KERNAL
([memory_design.md § Banked layout](../memory_design.md#banked-layout-e000ffff));
on m65 BSS.  RETURN parses the
go-to number into `cb_line` (BSS).

### Page, top and end

C=+D moves the cursor down by the editor's text
rows (`ED_ROWS`: 22; 47 in 80 × 50), or to the last line when fewer
are left, aiming for its column as DOWN does; the view moves down by
as many lines, so the cursor keeps its screen row.  C=+U is the same
upward, to line 1 at most; the view moves up as many lines but not
above line 1, so near the top the cursor's row changes.  Refused on
the last line / line 1.  C=+T goes to line 1, col 0; C=+E to the end
of the last line; the view then moves as little as it can
(`_view_fix`).  None of them changes the text; the mark goes (the
usual policy).

### Assembly errors

The editor shows no assembler messages itself.  `a` is a REPL
command: it assembles the buffer and prints each error in the REPL
as `;?N: message`, where N is the 1-based source line — the same
number the status bar shows in `LLLL` — followed by the error count
(formats: [asm_src.md § Error and warning lines](asm_src.md#error-and-warning-lines); messages:
[README.md § Error and warning messages](../../README.md#error-and-warning-messages)).
Pressing RUN/STOP then opens the editor with the two REPL rows above
the prompt in the context strip (rows 23–24) — normally the last
error and the count — still in view.  C=+G with N and RETURN goes
to the error's line (§ Find and go-to).

### File I/O

Save and load go through disk.s's SEQ callbacks, so disk.s never
depends on the editor.

**Save** (`ed_save_source`): the gap buffer's sequential reader is
the read callback passed to `disk_save_seq` — `ed_read_rewind`, then
`ed_read_byte` per byte
([gap_buffer.md § ed_read_byte](gap_buffer.md#ed_read_byte)).  It
reads through the gap buffer — pre-gap first (`buf_base` to
`gap_lo`), then post-gap (`gap_hi` to `BUF_END`) — and returns
A = byte, X = 0, or A = X = $FF at the end.

**Load** (`ed_load_source`): resets the buffer (`ed_init`) and
`_load_overflow`, then `disk_load_seq` calls `load_insert` with each
byte.  Bytes are stored as is — no line-width enforcement, so a load
that fits preserves the file verbatim.  Afterwards the gap is
rewound to the start (`gb_cursor_left` loop) and cursor / scroll
state reset.  On an error, an empty file or an overflow `ed_init`
runs again, leaving an empty buffer.  The project name is the
REPL's business (`l` / `s`), not the editor's.

## Caveats

- Lines are separated by `$0D` (CR); `ed_read_line` strips it.
- The gap buffer shares the workspace with the assembled output
  ([memory_design.md § Source Code Storage](../memory_design.md#source-code-storage));
  the status bar's `free:` field and the REPL's `i` command show
  what is left.
- Screen save/restore copies screen RAM (c64 1000 B; m65 the mode's
  width × height); on m65 the colour RAM too, and the editor's screen
  starts in the foreground colour (`colour_fill`), but for the context
  strip's two rows, the REPL's colours — on c64 the colour
  RAM is never touched by the editor.
- `BUF_END` is a constant, not a variable: the link-time
  `__BORDER_RUN__` on c64, `$C000` in the source bank on m65.
