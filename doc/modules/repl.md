# repl.s — REPL Command Interface (the kernel's ISR body)

**Template:** [module](../templates/module.md)

The REPL command interpreter: it reads a screen row, parses an
optional `AAAA:` address prefix and a one-character command, and
dispatches to the command's handler.  It also owns the break panel
that follows a run of user code and the cleanup that runs after it.
Hex parsing helpers (`_hex_val`, `is_hex_at_ptr1` — C=0 a digit —,
`hex2_at_ptr1` / `pair_at_ptr1` for a byte pair, `parse_hex2_ptr1` /
`parse_hex4_ptr1`, `is_hex4_at_ptr1` for the `AAAA:` prefix's shape,
`hex_val_at_ptr1`, `is_eow_at_ptr1_y`, `_hex_val_to_char`) are local to
repl.s.

The REPL is the body of CSE's ISR-style kernel.  `main_loop`
([main.md](main.md)) calls `read_line` / `exec_line` /
`show_prompt`.  A command that runs user code (`j`, `g`, `c`, `t`,
`o`) never enters user code itself: it stages the state, sets
`run_user_pending` and returns, and `main_loop` jumps to the
debugger's gate ([§ Command → userland dispatch](#command--userland-dispatch)).
Control comes back through the BRK / NMI handler's longjmp to
`main_loop_top`, which calls `post_run_cleanup`.  See
[design_cse_as_kernel.md](../design_cse_as_kernel.md) for the design
framing.  The user-facing command reference is the root
[README.md § REPL commands](../../README.md#repl-commands).

## Owned files

| File | Role |
|------|------|
| [`src/repl.s`](../../src/repl.s) | implementation (assembly) |
| [`tests/integration/test_repl.py`](../../tests/integration/test_repl.py) | test contract — Tier I (full PRG via `C64Emu`) |
| [`tests/integration/test_m65_theme.py`](../../tests/integration/test_m65_theme.py) | test contract — the m65's `C` with twelve bytes, the user's highlight colours, the defaults table, the boot stub's generator (§ `C`), the palette rule against it ([screen.md § The highlighting palette](screen.md#the-highlighting-palette-m65)) |
| [`tests/emulator/test_m65_flat.py`](../../tests/emulator/test_m65_flat.py) | test contract (Tier X) — the banks session, the newest ROM: flat addresses typed in xmega65: `@ 4.2000`, `m` and `.` into bank 4, `d`, a refused write into bank 3; the monitor through a remapped map (mem.md), flat breakpoints (debugger.md), the rows' colour RAM (hilite.md); the bytes and every screen M65Emu's |
| [`tests/integration/test_m65_repl.py`](../../tests/integration/test_m65_repl.py) | test contract — Tier I on the m65 PRG: the cold start, the REPL and the debugger typed |
| [`tests/integration/test_repl_disk.py`](../../tests/integration/test_repl_disk.py) | test contract — Tier I disk-command paths (`l`, `s`, `$`) routed through `exec_line`, on C64Emu with a virtual 1541 |

Also in Tier X ([`tests/emulator/test_m65_d81.py`](../../tests/emulator/test_m65_d81.py), owned by disk.md): the D81 session, each ROM: `j 4.2000` of a program poked into bank 4: the KERNAL's map record holds the far map from the first instruction, a CBDOS call returns into bank 4, `r` shows `ml:e400`.

Further REPL contracts live with the subsystem they exercise:
`TestQueryUserOutcomes` in
`tests/integration/test_kernel_transition.py` (run through
`main_loop`).

## Interface

### exec_line
**In:** `line_buf` = the command line (NUL-terminated PETSCII, as
`read_line` leaves it); `cur_addr`, `last_cmd`.
**Out:** the command has run.  An `AAAA:` prefix has set `cur_addr`;
the command may have moved `cur_addr`, set `last_cmd`
([§ Repeat](#repeat)) or set `run_user_pending` (`j`/`g`/`c`/`t`/`o`;
the caller clears it before the call and dispatches on it after).
Most handlers return normally.  Three paths do not: `R` (yes) ends
in `cse_refresh`, and the end-debug gates of `a` / `j` / `g` (yes)
set `warm_cont` and jump to `cse_end_debug` — warmstarts that
replay `line_buf` through `exec_line` ([main.md](main.md),
[memory_design.md § Warmstart entry points](../memory_design.md#warmstart-entry-points)).
`Q` (yes) sets `state = ST_STOP` and returns.
**Clobbers:** A, X, Y, `rp_ptr`, `rp_ptr2`, `rp_tmp`, `rp_tmp2`,
`rp_addr`, `rp_cnt`, `rp_save`, `rp_save2`, `rp_next_lo`, and
whatever the dispatched command's callees clobber (expr, asm, dasm,
disk, editor state).

### read_line
**In:** `IO_CY` = the screen row to read (`CUR_ROW`, $D6, on c64;
cse_io's `io_cy` on m65).
**Out:** `line_buf` = the row's `WIDTH` characters (40; on m65 40 or
80, the screen mode's width), reverse-video bit
stripped, screen codes converted by `scr_to_pet` (lowercase letters
→ $41–$5A, SHIFTed letters → $C1–$DA, graphics, SHIFT+SPACE
among them, → $A0–$BF; the REPL's own token skipping,
`skip_sp_ptr1` and its space tests, takes `io_is_blank`'s white space,
so `m 3000⇧3010` reads as `m 3000 3010`), trailing spaces trimmed,
NUL-terminated.
**Clobbers:** A, X, Y, `rp_ptr`.

### show_prompt
**In:** `cur_addr`.
**Out:** `AAAA:` written at column 0 of the cursor row (on m65 a
flat current address as `H.AAAA:`, [§ Banks](#banks-m65)); cursor
after the colon (column 5 for `AAAA:`).  Nothing else on the row
changes (clearing the row is the previous handler's job,
[§ Command handler principles](#command-handler-principles)).
`rp_addr` (on m65 also `rp_flat` / `rp_bank`) = the current address:
the row is `io_addr_cmd`'s writer, the command's `AAAA:` prefix.  On
m65 `io_colour` = `theme_fg` first: a log line left open (`query_user`'s
`;!…? y/n`) does not colour the prompt.
**Clobbers:** A, X, Y (and cse_io's screen pointer).

### cmd_info
**In:** C=0 full map (`i` command), C=1 splash mode (main.s's
startup screen).
**Out:** the memory-map rows ([§ `i` — Memory map](#i--memory-map));
`_info_mode` = 0 full / 1 splash.  Splash mode prints only the free
rows (zp, the two low fragments, work; m65: the bank table's free
rows — the two `zp` stretches, low, work and the `ext` banks).  On
m65 `info_bank` is 0 again on return.
**Clobbers:** A, X, Y, `rp_ptr`, `rp_ptr2`, `rp_tmp`, `rp_addr`,
`rp_cnt`, `rp_save2`, `rp_opc`, `_io_tmp`; with source loaded also
`ed_save_lines` / `ed_save_bytes`.

The body is cold code, `cmd_info_cold`, in the
KCODE segment.  On the C64 `cmd_info` is a resident entry that runs it
with the KERNAL banked out (`cold_enter` / `cold_leave`, which pass C
through; [memory_design.md § Banked layout](../memory_design.md#banked-layout-e000ffff)),
and the C64's `info_map` rows and their writer `info_rows` live in
KCODE beside it.  The one
KERNAL call on the body's path is PLOT, in `io_sync` under the row
writers' `newline`, and `io_sync` banks the KERNAL in for it itself
(cse_io.md § io_sync); the rest (the log.s row writers,
`print_seq_stats`, `cse_start` / `cse_end`, `io_clear_eol`) never
reach the KERNAL.  On m65 `cmd_info` is the
body itself, in KCODE in CSE's window.

### step_cleanup
Ends a step: `step_state` = STEP_NONE, `step_remaining` = 0, the two
step slots zeroed (`dbg_step_clear`), the breakpoint `cmd_step`
disabled (`rp_dis_bp` = slot × `SLOT_SIZE`: × 4, on m65 × 6) enabled
again, `rp_dis_bp` = $FF.
Called by `post_run_cleanup` (a step landed), `cmd_step` (a step was
refused) and main.s's `end_debug_body` (the session ended).
**In:** `rp_dis_bp`.  **Out:** as above.  **Clobbers:** A, X.

### post_run_cleanup
Called by `main_loop_top` after user code broke back into the kernel
(`run_user_pending` non-zero: the pass is a command's return from
userland, main.md § main_loop_top).
**Out:** `;!stk N` (LOG_WARN) when the headroom is below 64 — `reg_sp`
on c64, on m65 `reg_sp − STACK_FLOOR` (`$28`, the bytes above the
KERNAL's page-1 cells; 0 for an SP among them), N that headroom
(`kernel_stack_budget` — [userland_contract.md § Kernel stack budget](../userland_contract.md#kernel-stack-budget));
then, if a step was running, `;!range` (LOG_WARN) when the BRK
handler refused a chained step (`step_state` bit 7: its BRK would
land outside the workspace; the session stays at the instruction it
would have run) and `step_cleanup`; then the break panel
(`show_break_result`, debugger.md § Break panel); after a
clean exit (`; rts`) the `pc:` field shows `cur_addr` at exit time;
`cur_addr` = `brk_pc`.  After a step that ended the session
(`DBG_RTS`) `last_cmd` = 0, so RETURN does not repeat the step.
**Clobbers:** A, X, Y and the REPL's ZP scratch.

### step_targets_check
**In:** `step_next_lo`, `step_next_hi` (as `step_next_pc` left them).
**Out:** C=0 when every nonzero slot passes `bp_range_check_step`
(the workspace gate, or `brk_stub`; [§ Command → userland
dispatch](#command--userland-dispatch)); C=1 when one does not.
**Clobbers:** A, X; on m65 also `lens_ptr` (`bp_cpu_ok`).

The step-arming gate, shared by `cmd_step` (the first step) and
main.s's handler step chain (every further step of `t N` / `o N`);
exported for the latter.

### kernel_stack_budget
**Value:** 64 (exported equate, defined once in repl.s).

The kernel-reentry headroom of
[userland_contract.md § 4](../userland_contract.md#4-stack-contract);
`post_run_cleanup`'s `;!stk` check is its only reader.  Exported for
the test harness's label lookup; no module imports it.

### hygiene_after_userland
Called by main.s's `handler_finalize` on every return from user code.
**Out:** `PLAT_HYGIENE` first — on c64 `$CC` = 1 (KERNAL cursor off)
and `$0291` = $80 (SHIFT+C= charset toggle locked), on m65
`io_cse_keys` (CSE's SYSFLAGS bits; the program's are in its bank
state), on both the three SID voice control registers
($D404/$D40B/$D412) = 0, on m65 those of SIDs 2–4 as well (`$D420`,
`$D440`, `$D460` above); then `vic_reset`, `restore_colors` (m65:
`theme_apply`, the theme without refilling the colour RAM, so the rows
on the screen keep their highlighting — screen.md), `stop_cooldown` =
1 after an NMI break (`dbg_reason` = `DBG_NMI`; on m65 a break that
ends the session arms it itself, main.md § cse_brk_handler); on m65
the cursor read back from the KERNAL (`PLOT` with C = 1 into `io_cy`
/ `io_cx`: CSE's own cells, which the program's `BSOUT` did not move —
on c64 they are the KERNAL's, nothing to read), before
`kernal_screen_reset`, whose `HOME HOME` homes the KERNAL's cursor;
then `kernal_screen_reset`, then `io_sync`, which puts the cursor
back where the program's output left it — the REPL's next row is the
row below that output ([userland_contract.md § 6](../userland_contract.md#6-kernal-as-terminal-affordance)).
**Clobbers:** A, X, Y.

**State** (BSS, read by main.s):
- `cur_addr` (word) — the current address shown in the prompt.
  `reset_globals` (main.s) sets it to the workspace start — $0800,
  on m65 $2000 — at cold start and on `cse_recover`.
- **m65:** the current address carries its
  space ([§ Banks](#banks-m65)): `cur_flat` (byte, BSS: 0 = a CPU
  address, `SPC_FLAT` = $80 = flat; read by bit 7) and `cur_bank`
  (word, BSS: the flat address's bank and megabyte, bits 16–27).
  `reset_globals`, a break panel and an `AAAA:` prefix clear
  `cur_flat`; an `H.AAAA:` prefix sets all three; `@` and `j` with an
  argument take the argument's space (flat when the expression's
  width is FAR, `CUR_FROM_RP`); `a` and `g` take `main`'s (flat when
  its value is above `$FFFF`, `sym_set_curaddr`); an
  advance (`m`, `.`, `d`, `+`, `-`) keeps the space and, in flat
  space, carries into `cur_bank` when the low word wraps.  The
  command scratch mirrors it: `rp_flat`, `rp_bank` beside `rp_addr`
  (`load_curaddr` copies all of them; `exec_line` clears `rp_flat`
  first, so a command not loaded from the current address works on a
  CPU address).  The c64 has none of these cells.
- `block_size` (word) — block size for `m`, `d`, `+`, `-` and a bare
  PRG `s`; default $0010 (`reset_globals`).
- `last_cmd` (byte) — the repeatable command RETURN repeats
  ([§ Repeat](#repeat)); cleared by `end_debug_body`.
- `line_buf` (42 B; m65 82) — the command line.  `cse_end_debug`'s replay
  re-runs it.
- `cold_preview_done` (byte) — set by `t`/`o`'s cold preview,
  consumed by `set_run_mode`, cleared by `end_debug_body`.

`cur_device` (default 8) and `cur_project_name` are REPL state kept
in zp.s; see [zp.md](zp.md) — both in zero page on c64; on m65
`cur_project_name` is zp.s's BSS
([zp.md § The m65 base page](zp.md#the-m65-base-page)).

### Memory

**BSS (93 bytes; 178 on m65):** on m65 the rows below marked m65
(29 bytes) and the wider `line_buf`,
`rp_hexbuf`, `zp_stage_buf` and `hft_rec`.

| Variable | Size | Purpose |
|----------|------|---------|
| `cur_addr` | 2 | Current address (REPL prompt) |
| `cur_flat`, `cur_bank` | 1 + 2 | m65: the current address's space ($80 = flat) and its bits 16–27 ([§ Banks](#banks-m65)) |
| `rp_flat`, `rp_bank` | 1 + 2 | m65: the command address's (`rp_addr`'s) space and bank |
| `tmp_flat`, `tmp_bank` | 1 + 2 | m65: `M`'s rows — a flat address to print |
| `map_start`, `map_end`, `map_kind` | 3 | m65: `M`'s current run — its first and last 4 K page and its kind (`lens_kind`) |
| `map_flat`, `map_next` | 3 + 3 | m65: the run's flat bytes 1–3 at its first page, and those the next page continues |
| `fl_acc`, `fl_y` | 2 + 1 | m65: `parse_flat_ptr1` — the digits before the dot, the offset's first digit |
| `ta_flat`, `ta_mode` | 1 + 1 | m65: bit 7 = the next `try_expr` reads an address (`try_addr_or_err`); this call's copy |
| `last_cmd` | 1 | Repeatable command byte |
| `cur_save` | 2 | `j` / `g`: `cur_addr` before the start, restored on a cancel or refusal (`cur_stash`) |
| `cur_save_spc` (m65) | 3 | … and its space (`cur_flat`, `cur_bank`) |
| `c_pass`, `c_val`, `c_k` (m65) | 1 + 1 + 1 | `cmd_color` (§ `C`): the pass (0 check, 1 set), the byte read, the position shown |
| `block_size` | 2 | Block size |
| `disk_name_buf` | 18 | Composed disk filename (FILENAME_MAX + 2) |
| `_verbatim_type` | 1 | 0 / 's' / 'p' from `strip_and_classify` |
| `_arg_count` | 1 | Numeric argument count from the last `l`/`s` parse (0–2) |
| `line_buf` | 42 (m65 82) | Screen line capture buffer: the widest row, its NUL and a spare |
| `rp_next_hi` | 2 | 16-bit scratch pair (`rp_next_lo` is in zp.s) |
| `rp_opc` | 1 | Command character / scratch (`emit_mem` columns, `info_rows`'s end) |
| `rp_dis_bp` | 1 | `cmd_step`: disabled breakpoint slot × `SLOT_SIZE` (4, m65 6; $FF = none) |
| `rp_hexbuf` | 3 (m65 5; `INSN_MAX`) | `cmd_dot` hex byte parse: up to `INSN_MAX` pairs, the longest instruction |
| `cold_preview_done` | 1 | Cold-preview marker |
| `hft_rec` | 4 (m65 10) | `h` / `f` / `T`: the start and the destination, each an address (m65: and its space); `rec_ld` / `rec_st` copy one to and from `rp_addr` ([§ `h`, `f`, `T`](#h-f-t)) |
| `hft_len` | 1 | `h` / `f`: the pattern's length; `T`: bit 7, the copy runs downwards |
| `zp_stage_buf` | 8 (m65 16; `MEM_ROW_MAX`) | User-ZP staging buffer for `m` dump, `m` edit's parsed bytes, `.` disasm, `?`'s character bytes ([§ User-ZP view](#user-zp-view)) |
| `wl_vcol` | 1 | `warn_long_lines`: visual column of the current line |
| `wl_line` | 2 | `warn_long_lines`: 0-based line number |

**Depends on:** asm_src (`asm_assemble`, `seg_print_save`,
`cpu_names`, `cpu_lookup`, `asm_set_cpu`; m65 `asm_def_bank`), asm_line (`asm_line`,
`reg_a`/`reg_x`/`reg_y`/`reg_sp`/`reg_p`; m65 `reg_z`, `reg_b`,
`asm_rel16`), asm_err (`asm_err_code`, `asm_pass`), dasm
(`dasm_insn_pre`, `_dasm_in`, `dasm_buf`), expr (`expr_eval`,
`expr_error_str`; m65 `expr_eval32`, `expr_bank`, `last_err`), symtab
(`sym_lookup`), hilite (m65 `hl_row`, `hl_comment`, `hl_string`), breakpoints (`dbg_bp_set`, `dbg_bp_del`,
`dbg_bp_clear`, `dbg_step_clear`, `bp_table`, `dbg_bp_hit`; m65
`dbg_bp_set_flat`), debugger (`brk_pc`, `brk_stub`, `step_next_pc`,
`arm_step_bp`, `step_state`, `step_remaining`, `step_next_lo`,
`step_next_hi`; m65 `run_bank`, `seed_bank_state`, `swap_image`,
`peek_far`), main
(`cse_refresh`, `cse_end_debug`, `end_debug_body`), editor (`ed_save_source`, `ed_load_source`,
`ed_new`, `ed_save_lines`, `ed_save_bytes`), gap_buffer
(`ed_ensure_init`, `ed_total_lines`, `ed_read_rewind`,
`ed_read_byte`, `clip_base`), disk
(`list_directory`, `disk_load_prg`, `disk_save_prg`,
`floppy_read_status`, `fl_buf`), mem (`cse_start`, `cse_end`; c64
`userland_zp_buf`, `cold_enter`, `cold_leave`; m65 `far_user`,
`far_user_w`, `far_write_ok`, `far_bp_ok`, `lens_kind`), log (`log_*`, `prg_line`,
`free_line`, `info_line*`, `puts_imm`; m65 `info_bank`), cse_io
(`io_is_blank`, `io_is_tab`, the output and cursor routines; on m65
also the SYSFLAGS helper `PLAT_HYGIENE` imports), screen, strings,
zp (`state`, `dbg_reason`, `warm_cont`, `ed_dirty`, `asm_cpu`, `cur_device`,
`cur_project_name`, `fk_chain`, `run_user_pending`, `stop_cooldown`, `_info_mode`, `expr_ptr`, `expr_val`,
`sym_name`, `sym_val`, `_dasm_ptr`, `asm_pc`, `asm_out`, `disk_ptr`,
`_io_tmp`, the `rp_*` scratch; m65 `_dasm_mode`, `expr_wide`,
`lens_ptr`, `um_map`, `um_d030`, `userland_zp_buf`); `.include`s
`bp.inc`, `cpu_set.inc`, `dbg_reason.inc`, `run_state.inc`, `log.inc`
and `macros.inc`

## Design

### Prompting loop

The main loop ([main.md § Keyboard](main.md#keyboard)) owns the
prompt; command handlers never write it.  On RETURN it calls
`read_line` (the cursor row → `line_buf`), clears
`run_user_pending`, calls `exec_line`, then either jumps to the
userland gate (`run_user_pending` set) or calls `show_prompt` and
waits for the next key.  `exec_line`:

1. Skips leading spaces.
2. If the line starts with four hex digits and a `:`, sets
   `cur_addr` to them and skips the prefix and following spaces.  On
   m65 an `H.AAAA:` prefix sets a flat current address the same way
   ([§ Banks](#banks-m65)).
3. Reads the command character.
   - NUL (empty line): if `last_cmd` is set, prints `AAAA:c` (the
     repeated command after the address) on the row and dispatches
     it with no arguments; else advances to a clean row.
   - `;`: clears `last_cmd`, advances to a clean row (a comment
     line is a no-op).
4. Skips the command character and the blanks after it, and
   dispatches through the command table, recording a repeatable
   command in `last_cmd` ([§ Command dispatch](#command-dispatch)).

### Command dispatch

The dispatch table is three parallel arrays local to `.proc
exec_line`:

- `@cmd_chars` — the command bytes, `0`-terminated.  Lowercase keys
  are the PETSCII bytes `read_line` produces for unshifted letters
  ($41–$5A, written `'a'` in the source); SHIFTed keys are $C1–$DA
  (`B` = $C2, `C` = $C3, `Q` = $D1, `R` = $D2, `T` = $D4; on m65 also
  `M` = $CD).
- `@cmd_lo` / `@cmd_hi` — the handler's address − 1: a `cmd_…` proc
  itself (`cmd_dot`, `cmd_disasm`, `cmd_mem`, `cmd_brk`, `cmd_reg`,
  `cmd_load`, `cmd_write`; m65 `cmd_map`), an entry that sets its
  argument and falls into one (`cmd_step_into` / `cmd_step_over`
  set `cmd_step`'s A, chained by `.byte $2C`; `cmd_info_full` is a
  `clc` before `cmd_info`), or an `@h_…` body in the same proc
  (`@h_blk` for `B`, `@h_pm` for both `+` and `-`, …).

`exec_line` scans `@cmd_chars` for the command byte, pushes the
handler's address − 1 and `rts`es to it (the RTS dispatch: the handler
runs at exec_line's level, no frame of its own); no match is
`;?cmd`.  The keys before `@cmd_rep` — `.` `d` `m` `t` `o` — are the
repeatable ones ([§ Repeat](#repeat)).

**Adding a command:** add the key byte to `@cmd_chars` and the
handler's `<(…-1)` / `>(…-1)` bytes at the same index of `@cmd_lo` /
`@cmd_hi` (the three rows must stay aligned — asserted), write the
handler (an `@h_<key>` body or a `cmd_…` proc), add the key to
[§ Free / reserved keys](#free--reserved-keys) and to the user manual,
its row to the matching `### Commands — …` table (test_help_text reads
it) and its line to `src/help.txt` (`make tables`, [help.md](help.md)).
A command that runs user code takes the debug gate ([§ Gating
pattern](#gating-pattern)); a rarely used body goes behind `@h_cold`
(c64 KCODE, [§ `h`, `f`, `T`](#h-f-t)).

**Handler entry contract.**
- `rp_ptr` points past the command character and the blanks after
  it (`skip_sp_ptr1`: space, $A0, tab): at the first argument byte,
  `;` or NUL.  A handler skips the blanks between its arguments
  itself (`skip_sp_ptr1`, `skip_peek_ptr1`, `try_expr`).
- `cur_addr` already holds the `AAAA:` prefix value.
- The stack is exactly as `main_loop`'s `jsr exec_line` left it:
  the handler runs at exec_line's level (entered by the RTS
  dispatch, no frame of its own), so its final `rts` returns to
  `main_loop`.  The
  pop-trick helpers below depend on this.

**Shared parse helpers.**
- `try_expr` — skips spaces, evaluates one expression at `rp_ptr`
  and advances `rp_ptr` past it.  C=1: success, value in
  `expr_val`.  C=0 and Z=1: empty (NUL or `;`).  C=0 and Z=0:
  expression error; `try_expr` has already printed `;?expr <detail>`.
  A command with an optional argument acts on "empty" only and does
  nothing on an error ([§ Single-expression command contract](#single-expression-command-contract)).
- `try_expr_or_err` — `try_expr`, then on success
  `_require_eoi_or_err` on the rest of the line.  Same C/Z results;
  trailing garbage never returns (pop-trick).
- `_require_eoi_or_err` — Y = offset from `rp_ptr`; accepts only
  blanks (space, $A0, tab: `io_is_blank`) then NUL or `;`.  On anything else it pops its
  caller's return address and jumps to `log_err` (`;?syntax`), whose
  `rts` returns to `main_loop`: the handler body stops at the check.
  **One-jsr-deep rule:** call it (or `try_expr_or_err`) only from the
  handler itself — one `jsr` below exec_line's level.  From a nested
  subroutine it would drop the wrong frame.
  `parse_filename`'s unterminated-quote path drops three frames
  (`get_filename`, `parse_ls_args`, `cmd_load`/`cmd_write`).
- `addr_arg` — `try_expr` in its address mode into `rp_addr` (m65:
  also `rp_flat` / `rp_bank`, `addr_flat`'s rule); the same C/Z
  results, no end-of-line check.  `m`, `d` and the transfers'
  `hft_addr` call it; resident, because cold code calls it.
- `try_addr_or_err` (m65) — `try_expr_or_err` for an address argument
  (`@`, `b`, `j`, `g`, a cold `t`/`o`'s start); the c64 handlers call
  `try_expr_or_err`.
- `_syntax_err` — the shared `;?syntax` tail (`jmp` or `jsr`).

### Repeat

`last_cmd` holds the last *repeatable* command: `.`, `d`, `m`, `t`,
`o` (the keys before `@cmd_rep` in the dispatch table).  Other
commands leave it
unchanged; a `;` line, an empty line with nothing to repeat, and a
step that ends the session (`DBG_RTS`) clear it.  RETURN on an empty
prompt runs `last_cmd` at the current `cur_addr` with no arguments:
`d` pages the disassembly, `m` the dump, `.` shows the next
instruction, `t`/`o` take one more step.  `last_cmd` stores only the
command character, no arguments.

### Command handler principles

1. **The screen is the command buffer.**  Every screen row is
   executable.  The parser reads from column 0 to `;` or the end of
   the row.  The screen uses the lowercase character set.

2. **Commands are case-sensitive single characters.**  Lowercase
   keys are the default; SHIFTed keys (`B`, `C`, `Q`, `R`, `T`; on
   m65 also `M`) are distinct commands — 52 letter slots.

3. **Commands own their output lines.**  Every row a handler writes
   is `io_clear_eol`'d — no leftover characters.

4. **Commands own their prompt line.**  In block-edit mode (`.` with
   arguments, `m` with hex bytes) the handler rewrites its own row
   to show the edited state.  What is on screen is the truth.

5. **Commands own the next line's clearing.**  Before returning,
   handlers clear the row the prompt will go on, so `show_prompt`
   writes `AAAA:` onto a clean row.  Exception: `.` and `m` in edit
   mode leave the next row intact — the block-edit workflow (cursor
   up, modify, RETURN again).

6. **Non-executable output starts with `;`.**  Info, status and
   error rows are inert when RETURN is pressed on them.

7. **Executable output without a `cur_addr` relation omits `AAAA:`**
   (for example the `r` register row).

8. **Auto-advance.**  `.`, `m` and `d` leave `cur_addr` at the
   continuation address, so [§ Repeat](#repeat) pages on.

9. **Block commands are loops over single-line emitters.**  `d`
   calls `emit_dot` per row, the `m` dump `emit_mem`.

10. **No spurious blank lines.**  Every row a command emits carries
    content.  A fully blank row between a command's first output row
    and the next prompt is a bug.  The commands' screen tests see it
    where they read the rows; layouts (row counts, cursor arithmetic)
    are checked on real hardware / VICE, not pinned by unit contracts.

### Error reporting

Errors are `;?<tag>` (LOG_ERR), warnings `;!<tag>` (LOG_WARN), info
`; <text>` ([log.md](log.md)).  The REPL's tags:

| Row | Source |
|-----|--------|
| `;?syntax` | trailing garbage, bad `.`/`r`/`C` input (on m65 also a bad `M` field), unterminated `"`, `b` with a bad argument; `h`/`f`/`T`: a missing argument or pattern, a bad pattern item, an open quote, text after DEST |
| `;?expr <detail>` | expression error (`exp val`, `ovfl`, `exp )`, `undef`, `div0`; on m65 `range` — a value outside what the command takes, [§ Banks](#banks-m65)) |
| `;?cpu` | `.` mnemonic refused by the CPU mode |
| `;?cmd` | unknown command key |
| `;?range` | `b ADDR` outside the workspace (c64) or where the write guard refuses a breakpoint (m65, [§ Banks](#banks-m65)); PRG `s` of size 0.  On m65 also: a write by `.` or `m` where the guard refuses it, in either space; a flat start outside the far window for `j`, `g` or a cold `t`/`o` ([§ Far starts](#far-starts)).  `h`/`f`/`T`: END below START (m65: also the flat-length rules); `f`/`T` into CSE's memory (c64 `clip_base`–`$CFFF`, `$E000`–`$FFFF`; m65 the write guard's regions) ([§ `h`, `f`, `T`](#h-f-t)) |
| `;?full` | `b ADDR` with all 8 breakpoint slots in use |
| `;?bad val` | `b -N` with N not 1–8 |
| `;?no ctx` | `c` without a resumable session; `t`/`o` after the session ended |
| `;?fail` | disk load / save failed |
| `;?too big` | SEQ file larger than the source buffer |
| `;!range` | a step refused: its BRK would land outside the workspace — by `t`/`o` (`cmd_step`), or a chained step at a break (`post_run_cleanup`) |
| `;!a shadow` | `.` with an explicit accumulator operand (`. asl a`) while a label `a` exists — `mode_parse`'s warning ([asm_line.md § Label-shadow warning](asm_line.md#label-shadow-warning)) |
| `;!unsaved`, `;!debug` | gate warnings ([§ Gating pattern](#gating-pattern)) |
| `;!long LNN` | a loaded / saved source line wider than `LINE_MAX` columns (39; 79 on m65) |
| `;!stk N` | user SP below the kernel stack budget at a break; `;!stk 0` on m65: a break with the stack outside page 1, which ends the session (main.md § cse_brk_handler) |
| `;!map` | m65: a break while the program's `MAP` hid the I/O (block 6 mapped), so its bank state could not be captured; the session ends (main.md § cse_brk_handler).  Printed by main.s's `take_break` (`log_warn`, `str_map_warn`) |

The source assembler's own rows (`;?N: <msg>`, `;!N: truncated`,
`; N err`) are owned by [asm_src.md](asm_src.md); the user-facing
list is [README.md § Error and warning messages](../../README.md#error-and-warning-messages).

### Block-edit workflow

The block-edit workflow is how the user inspects and modifies code or
data in bulk.  It has two phases: **dump** and **edit**.

**Dump phase** — `d` and `m` (without edit bytes) operate on
`block_size` bytes and print executable rows:

- `d` prints `AAAA:.  HH HH HH  mne opr` rows (`emit_dot`); on m65
  five byte columns, `AAAA:.  HH HH HH HH HH  mne opr`
  ([§ Line format and address handling](#line-format-and-address-handling)),
  and each row's instruction highlighted (`emit_dot`, [hilite.md](hilite.md))
  — the mnemonic, its operand's numbers and symbols; the bytes in the
  comment colour, the address in the foreground.
- `m` prints `AAAA:m HH HH HH HH HH HH HH HH;cccccccc` rows
  (`emit_mem`); on m65 the bytes and the `;` in the comment colour,
  the characters in the string colour, the address in the foreground
  ([hilite.md § hl_comment / hl_string](hilite.md#hl_comment--hl_string)).
  The `;` before the character column makes the row
  re-executable: `_require_eoi_or_err` accepts `;` as the end of
  input, so RETURN on the row treats the characters as a comment and
  the 8 hex bytes as an edit.

**By width**: an `m` row holds 8 bytes in 40
columns and **16 bytes in 80 columns** — `AAAA:m` + 16 × ` HH` + ` ;` +
16 characters, 72 columns; on m65 the width decides at each row, on
c64 it is always 8.  An edit accepts up to 16 bytes on m65 (8 on c64),
whatever the width, so a 16-byte row typed in 80 columns and recalled
in 40 still executes.  `zp_stage_buf` holds 16 bytes on m65.  The
other emitters do not change with the width.

The block command clears the final prompt row and stops.  The screen
is now a buffer of editable commands.

**Edit phase** — the user cursors to any row:

- Change hex bytes in an `m` row, RETURN → `m` writes them, rewrites
  the row from memory, advances `cur_addr`.
- Change the bytes, mnemonic or operand in a `.` row, RETURN → `.`
  pokes or re-assembles, rewrites the row, advances.

With arguments, `.` and `m`:
1. Execute the edit (assemble / write bytes).
2. Rewrite their own row to the new state.
3. Do **not** clear the next row.
4. Leave `cur_addr` at the continuation address.

The prompting loop then writes `AAAA:` over the first five columns of
the next row (a flat `H.AAAA:`, 2–4 columns more, on m65) without
clearing the rest — the dump content after the prefix stays
editable.  Without arguments the same commands are in dump
mode (`.` shows one instruction, `m` dumps `block_size` bytes) and
clear the prompt row normally.

### The `.` command in detail

**m65:** at a flat current address `.` works on
the flat bytes (§ Banks): a poke writes them there, a disassembly
reads them there, and an assembly sets `asm_out` to the flat address
and `asm_pc` to its low word.  A write the guard refuses (below:
CSE's page, the DOS buffers, banks 2–3), in either space, is
`;?range`, before any byte is written: a `.` poke or an `m` edit
checks the run's first and last byte (`run_write_ok`; a run of up to
16 bytes crosses at most one page, bank or 4 K edge, and the refused
regions are whole pages), so a run that would reach one writes
nothing.  An `m` edit
parses all its bytes and checks the line's end before it writes any:
`m 11 22 zz` is `;?syntax` and writes nothing.

The `.` handler (`cmd_dot`) has three modes:

1. **Hex bytes that differ from memory:** write them at `cur_addr`.
2. **Hex bytes that match memory, followed by text:** assemble the
   text (mnemonic + operand) — the path a re-executed `d` row takes.
   The instruction keeps its width: on m65, when the matched bytes are
   a 16-bit branch (`REL16`, which lists like an 8-bit one), the text
   is assembled as `REL16` (`asm_rel16`, [asm_line.md § Branches](asm_line.md#branches-zone-b)),
   so RETURN on an unchanged row writes the same bytes.
3. **No arguments:** disassemble one instruction at `cur_addr`.

**Expression support.**  In mode 2 (and for a bare `. mne opr`) the
operand is an expression, evaluated by `asm_line` as in a source line
(below), so full expressions work:

    1000:. lda screen+$20     ; label + arithmetic
    1000:. sta <addr          ; lo byte operator
    1000:. ldx #cols-1        ; constant expression

Symbols from the last `a` are available: the symbol table persists
after an assembly until the next `a` clears it.

`dot_assemble` hands `asm_line` the instruction where it stands in
`line_buf` — from the mnemonic to the end of the line or a `;` — with
`asm_pc` = `asm_out` = `cur_addr` and `asm_pass` = 1 (one
pass: an undefined symbol is an error, never pass 0's stand-in).
`asm_line` reads it as it reads a source line
([asm_line.md § Mnemonic word](asm_line.md#mnemonic-word), the
operand through `mode_parse`), so `*` is this instruction's address,
`. asl a` is the accumulator form (and warns `;!a shadow` when a label
`a` exists, as the source assembler does), `. lda a` with a label `a`
reads the label, and an operand of any length fits the line.

In all three modes the handler finishes by disassembling the
instruction at `cur_addr` and rewriting its row with the result.

**User-ZP redirect (all three modes).**  See [§ User-ZP view](#user-zp-view).
Mode 2 (assembly) writes through `asm_line` at `asm_out`; on c64, an
instruction that starts in the save range (`$00–$7F`) is assembled
into `rp_hexbuf` and its bytes written through `zp_poke`, so they land
in the user's image (and live from `$80` on), as
[userland_contract.md § 3](../userland_contract.md#3-memory-regions)
states.  On m65 `asm_out` goes through the CPU's lens (`FAR_CUR_W`),
which reaches the user's own zero page.

#### `.` command input-shape matrix

Testing matrix: `tests/integration/test_repl.py` — `test_dot_multi_hex`,
`test_dot_shows`, and the `. 123` / fourth-pair cases of
`test_trailing_garbage_is_an_error_and_changes_nothing`.

| After the `.` (+ whitespace) | Behaviour | Example |
|---|---|---|
| Nothing (`NUL`) | Redisplay of the current instruction | `.` |
| `;` comment | Redisplay | `. ; note` |
| Two hex digits + space/`;`/NUL, up to 3 pairs (5 on m65) | Hex-byte poke at `cur_addr` | `. a9 42` |
| Letter `a`–`z` (mnemonic start) | Assemble via `dot_assemble` | `. lda #$00` |
| **Anything else** | **`;?syntax`** | `. .`, `. ,`, `. $`, `. 123` |

The pair limit is the build's longest instruction: 3 on c64, 5 on
m65 (a 45GS02 instruction with its prefixes).  Every mnemonic has at
least three letters, so a mnemonic is never read as a pair.  The
hex-poke path takes up to `INSN_MAX` pairs (3; 5 on m65); one pair
more is `;?syntax` and writes nothing.  Text after the pairs is
ignored on purpose: a `d` row re-executes with its disassembly
column behind the bytes.

#### Error tag dispatch (mnemonic-assemble path)

When `dot_assemble` returns 0 the handler reads `asm_err_code` (set
by [asm_err.s](asm_err.md)):

| `asm_err_code` | Tag | Example trigger |
|---|---|---|
| 0 | `;?syntax` | unknown mnemonic, bad mode for the profile |
| 1 | `;?expr <detail>` | undefined symbol, overflow — `<detail>` from `expr_error_str` |
| 2 | `;?cpu` | mnemonic refused by the CPU mode (`lax` on 6502, `taz` on 6502 on m65) |

Every refusal comes from `asm_line`, so the tag is always its own:
`. jmp nosuch` is `;?expr undef`, on m65 another bank's value
`;?expr range`.

### User-ZP view

ZP locations in the save range `[ZP_SAVE_LO, ZP_SAVE_LO +
ZP_SAVE_LEN)` ($00–$7F on c64; the constants are platform.inc's)
have two images:

- **Live ZP** — CSE's own ZP while the kernel runs.
- **Saved user ZP** — `userland_zp_buf` (c64: 128 B BSS, owned by
  [mem.md](mem.md); m65 below), seeded by `dbg_init` at cold start
  and refreshed on every userland → kernel transition.  The next
  entry into user code installs it (and leaves CSE's ZP in the
  buffer until the break: `zp_exchange`).

The `m` and `.` commands **always** read and write the saved image
for addresses in the save range — CSE's live ZP there is never shown
to or accepted from the REPL user:

| Command | Path | Redirect |
|---------|------|----------|
| `m` dump | read a row (`MEM_ROW_MAX`: 8, m65 16) for display | yes — staged from `userland_zp_buf` into `zp_stage_buf` |
| `m` edit | parse every byte, then write each | yes — lands in `userland_zp_buf` |
| `.` disasm | read `INSN_MAX` bytes (3, m65 5) for the disassembler | yes — staged into `zp_stage_buf` |
| `.` hex poke | write each parsed byte | yes — lands in `userland_zp_buf` |
| `.` mnemonic | `asm_line` emits into `rp_hexbuf`, then `zp_poke` per byte (c64, an instruction starting below `$80`; m65: the lens) | yes — lands in `userland_zp_buf` |
| `h`, `T` read | `zp_peek` per byte | yes |
| `f`, `T` write | `zp_poke` per byte | yes — lands in `userland_zp_buf` |

For reads (`zp_stage_prep`) and writes (`zp_poke`) the effective
address is the full 16-bit `base + offset`, which wraps past `$FFFF`
to `$0000` as `(zp),y` does: an edit run that starts at `$FFFC` lands
its fifth byte in the user's `$00` (`userland_zp_buf`), never in the
live CPU port or CSE's own ZP, and `m fffc` shows the user's
`$00`–`$03` in its last four columns.  On c64 every row is staged,
each byte through `zp_peek`; on m65 a CPU-space row is staged through
the lens (`lens_stage`), a flat row read in place.  Outside the save
range reads and writes go to memory: $80–$FF is KERNAL ZP and not
mirrored.

`zp_peek` (A = the byte at `rp_ptr2` + Y) is the read mirror of
`zp_poke`: the `userland_zp_buf` byte in the save range, else memory
— on the C64 read with `$01` = `PORT_SEED` (`$36`), and `zp_poke`
writes with it, so cold code, which runs with `$01` = `$34`, sees and
writes the KERNAL ROM and the I/O as `m` does.  `zp_stage_prep` fills
`zp_stage_buf` (`MEM_ROW_MAX` bytes) from `(rp_ptr2)` through it,
every row (c64), then points `rp_ptr2` at the buffer, so `emit_dot`
(which copies the staged bytes into `_dasm_in` and enters
`dasm_insn_pre` with the real PC, so branch targets stay right),
`emit_hex_cols` and `cmd_dot`'s compare loop read the view
uniformly.  `zp_poke` (A = byte, `rp_ptr2` + Y = address) mirrors it
for single-byte writes.  All three assume the save range lies in
page 0 and `ZP_SAVE_LO` = 0 (the lower-bound test is elided); the
`INTROSPECT` build compiles them to plain live access.

**On m65** the save range is the CPU port, `$00–$01`
(`ZP_SAVE_LEN` = 2): the transitions swap the port and nothing else
of base page 0, which CSE never writes
([platform_layer.md § Base page](../platform_layer.md#base-page)).
The same routines serve both platforms: `m 00` and `m 01` show and
edit the user's port in `userland_zp_buf`, the cells the bank state
swaps their copies ([§ Banks](#banks-m65), *The swapped cells*), and
every other address is read and written live through `rp_ptr2` /
`rp_ptr` set with `FAR_USER`.  `zp_stage_prep`'s pointer to `zp_stage_buf` carries
`BANK_CSE`.

### Line format and address handling

`AAAA:cmd [args]` or bare `cmd [args]`; `;` ends parsing.  The
`AAAA:` prefix is four plain hex digits; on m65 a flat prefix
`H.AAAA:` is the other form ([§ Banks](#banks-m65)).  Commands operate on
`cur_addr`; `.`, `m` and `d` leave it past the bytes they handled,
`@`, `+`, `-` set it, `j` and `g` set it to their start, a break
panel sets it to the break PC, and `a` sets it to `main` when the
source defines one.

Row formats (40 columns):

    AAAA:.  HH HH HH  mne opr                 . / d (3 byte columns)
    AAAA:.  HH HH HH HH HH  mne opr           . / d on m65 (5 columns)
    AAAA:m HH HH HH HH HH HH HH HH;cccccccc   m
    r pc:XXXX a:XX x:XX y:XX s:XX nv-bdizc    r (set flags uppercase)
    r z:XX b:XX ml:XXXX mh:XXXX               r's second row on m65

On m65 the flags field is `nvebdizc` (bit 5 the 45GS02's `E`, set
while a program runs).  In 80 columns an `m` row holds 16 bytes
([§ Block-edit workflow](#block-edit-workflow)) and `r` is one row,
`r pc:XXXX a:XX x:XX y:XX z:XX b:XX s:XX nvebdizc ml:XXXX mh:XXXX`.

The REPL's line-editing keys (DEL, INS, cursor keys, HOME,
SHIFT+CLR/HOME) are main.s's: [main.md § Keyboard](main.md#keyboard).

### Commands — Memory

| Key | Name     | Addressed | Example                     | Notes                                      |
|-----|----------|-----------|-----------------------------|----------------------------------------------|
| `h` | hunt     | —         | `h $0800 $7fff a9 "hi" 00` | `h START END PATTERN`: an `m` row at every address of START–END where the pattern begins (its tail may run past END), below the command's row.  The pattern: two-digit hex bytes and `"text"` (PETSCII, as `.str`), mixed, as many as the row holds.  See [§ `h`, `f`, `T`](#h-f-t). |
| `f` | fill     | —         | `f $2000 $2fff 00`          | `f START END PATTERN`: the pattern repeated over START–END, the last copy cut at END. |
| `T` | transfer | —         | `T $2000 $2fff $3000`        | `T START END DEST` (SHIFT+T): copy START–END to DEST, downwards when DEST is above START in the same space, so an overlap is safe. |
| `m` | memory   | yes       | `1000:m` dump, `1000:m a9 00 …` edit, `m $2000` dump at $2000, `m main a9 00` edit at main | An optional address after `m` overrides `cur_addr`: the expression every address argument is (`addr_arg`, as `j`'s and `d`'s — `m 2000` is decimal; on m65 flat when it is, `m 4.2000`, [§ Banks](#banks-m65)); a first word of two hex digits begins the edit bytes instead.  Bare = dump `block_size` bytes; with hex pairs = edit up to 8 bytes (16 on m65, `MEM_ROW_MAX`, in either width).  Rejects trailing garbage (§ Single-expression command contract). |

#### `h`, `f`, `T`

START, END and DEST are address expressions, as `j`'s and `@`'s (`$`
before hex; on m65 32-bit, [§ Banks](#banks-m65)).  The range is
START through END, both included, 64 K at most: END below START is
`;?range`.  On m65 a flat START with a CPU END takes END as the
length (1–`$FFFF`); a CPU START with a flat END, or two flat ends
more than `$FFFF` apart, is `;?range`; DEST is in either space
(`T $2000 $2fff 4.2000` copies the program's view into bank 4).  No
argument, no pattern, a bad pattern item, an open quote or anything
after DEST is `;?syntax`.  None of the three moves the current
address or repeats on RETURN.

The bytes are `m`'s: read through `zp_peek`, written through
`zp_poke` ([§ User-ZP view](#user-zp-view)).  **A write into CSE's
code, the source text or the RAM under the KERNAL is refused** before
any byte is written (`;?range`): on the C64 a destination reaching
`clip_base–$CFFF` (the source text and CSE) or `$E000–$FFFF` (the RAM
under the KERNAL, where a write lands — a run wrapping past `$FFFF`
reaches it); on m65 a byte the write guard refuses ([§ Banks](#banks-m65):
CSE's page, the DOS buffers, banks 2–3), checked at the destination's
start and at every page edge after it (CSE's page is one 256-byte
page, and the CPU map translates per 4 K: both are page edges).  Page 1 (the shared stack) and `$0200`–`$03FF` (KERNAL state,
CSE's vectors) are not guarded, as with `m`.  `m` and `.` keep their
own rules.

**On the C64 the bodies are cold code** (`cold_cmd` and its helpers,
KCODE): the three keys share one resident entry, `@h_cold`, which
runs `cold_cmd` between `cold_enter` and `cold_leave`.  That is a
frame below a handler's level, so `cold_cmd` uses no pop-trick
helper (`try_expr_or_err`, `try_addr_or_err`, `_require_eoi_or_err`):
every error returns through `cold_leave`.  On m65 `cold_cmd` is the
handler.  The pattern is parsed in place into `line_buf` from its
start (each byte is written behind the parse position).  The
commands use no DMA: their byte loops over `zp_peek` / `zp_poke` are
the same on both platforms.  A 64 K hunt takes seconds on the C64;
RUN/STOP+RESTORE ends it as any command.

### Commands — Assembly / Disassembly

| Key | Name       | Addressed | Example              | Notes                                        |
|-----|------------|-----------|-----------------------|----------------------------------------------|
| `.` | asm/disasm | yes       | `1000:. lda #$00`    | Single instruction; full expressions in operands.  See the input-shape matrix. |
| `d` | disassemble| yes       | `1000:d`, `d main`, `d $2000` | Disassemble `block_size` bytes at the expression (`addr_arg`, the address argument the transfers `h`, `f` and `T` read too: on m65 flat when it is, [§ Banks](#banks-m65)), or at `cur_addr` when bare; an expression error lists nothing.  Rejects trailing garbage. |
| `a` | assemble   | yes       | `a`                   | Assemble the source buffer; the default origin is `cur_addr` ([asm_src.md](asm_src.md)).  Prints `; asm...`, the segment rows, then `; ok` and the executable save row, or `; N err`.  On success `dbg_reason` = DBG_NONE and `cur_addr` = `main` if defined. |

### Commands — Execution

| Key | Name | Addressed | Example          | Notes                                      |
|-----|------|-----------|------------------|--------------------------------------------|
| `j` | jump | yes       | `1000:j` or `j main` | Run at the expression, or at `cur_addr` when bare; an expression error runs nothing.  Rejects trailing garbage. |
| `g` | go   | —         | `g`              | Run at `main`; at `cur_addr` when `main` is undefined. |
| `c` | continue | —    | `c`              | Resume a resumable session (`DBG_BRK`/`DBG_NMI`), else `;?no ctx`.  Deletes the breakpoint that was hit, steps past a user `BRK` at `brk_pc`, then resumes; after a cold preview it is a fresh start ([debugger.md § `c`](debugger.md#c)). |

The debug-session gates of these commands, `t`/`o`, `a` and `R` are
[debugger.md § `dbg_reason` × command matrix](debugger.md#dbg_reason--command-matrix) (owner).

### Commands — Debug / Trace

| Key | Name      | Addressed | Example         | Notes                                    |
|-----|-----------|-----------|-----------------|------------------------------------------|
| `r` | registers | —         | `r` or `r a:05 x:07` | Bare = show.  Fields by label in any order and subset: `a:XX` `x:XX` `y:XX` `s:XX` `pc:XXXX` (hex digits), on m65 also `z:XX` `b:XX` and the map halves `ml:XXXX` `mh:XXXX` ([§ The map in `r` and `M`](#the-map-in-r-and-m)), and the 8-character flags field (`nv-bdizc`; uppercase = set, lowercase / `-` / `.` = clear; bit 5 stays 0; on m65 `nvebdizc`, bit 5 the 45GS02's `E`, [debugger.md § `r`](debugger.md#r)).  The whole line is checked before anything is applied; a bad field is `;?syntax`. |
| `M` | map (m65) | —       | `M`, `M mb:0000 d030:64` | The program's map: one `; map` row per run of 4 K pages with one translation and kind, then the editable row `M mb:LLUU d030:XX`.  Fields `mb:LLUU` (4 hex digits, the megabyte selectors) and `d030:XX` (2) in any order; the whole line is checked first, then applied, then the map listed; a bad field is `;?syntax`.  See [§ The map in `r` and `M`](#the-map-in-r-and-m). |
| `b` | breakpoint| —         | `b $1020`, `b main`, `b -1`, `b *`, `b` | Set (expression; c64: must be in the workspace, m65: where the write guard takes a breakpoint, [§ Banks](#banks-m65); else `;?range`; an address already set reuses its slot), delete slot 1–8, clear all, list the 8 user slots.  An expression error is its `;?expr` row alone; trailing garbage is `;?syntax`.  See [breakpoints.md](breakpoints.md). |
| `t` | trace     | —         | `t` or `t 5`    | Step into, count = expression (default 1).  No session: cold preview.  Rejects trailing garbage. |
| `o` | trace over| —         | `o` or `o 5`    | Step over (a `jsr` runs to completion), otherwise as `t`. |

`t`/`o` take the count as a 16-bit expression; 0 and an empty
argument mean 1.  An expression error in the count is reported and
nothing else happens — no step, no cold preview (as `j`).

### Commands — Navigation

| Key | Name    | Addressed | Example       | Notes                                    |
|-----|---------|-----------|---------------|------------------------------------------|
| `@` | seek    | —         | `@ $1000` or `@ main` | Set `cur_addr` to the expression (on m65 flat when it is, [§ Banks](#banks-m65)); bare or an expression error = no change.  Rejects trailing garbage. |
| `+` | forward | —         | `+` or `+ $20` | Advance `cur_addr` by the expression, or by `block_size` when bare or 0; an expression error moves nothing.  Rejects trailing garbage. |
| `-` | back    | —         | `-` or `- $20` | As `+`, backwards. |

### Commands — I/O

| Key | Name   | Addressed | Example              | Notes                                   |
|-----|--------|-----------|----------------------|-----------------------------------------|
| `l` | load   | yes       | `l "proj"` / `l "proj" $2000` | Load SEQ by default; PRG when address arguments are present |
| `s` | save   | yes       | `s "proj"` / `s "proj" $2000` | Save SEQ by default; PRG when address arguments are present |
| `$` | directory | —      | `$`, `$ 9`            | Directory listing; selects a device first.  See [§ Directory listing](#directory-listing). |

### Project-name and filename semantics (`l` and `s`)

The user interacts with projects by **stem name**, not disk filename.
Disk filenames are derived from the project stem + mode.  For each
project "proj":

- **Source (SEQ)** lives on disk as the bare stem `proj`.
- **Binary (PRG)** lives on disk as `proj.` (trailing dot).

Two files with the same stem cannot coexist on a CBM DOS disk (the
type byte in the directory doesn't disambiguate the filename lookup),
so the trailing dot is how CSE distinguishes the two artefacts of one
project.

**Project name storage** (`cur_project_name`): the stem of the
last-used project, updated whenever the user supplies a quoted name;
`"out"` when none was ever given.  On store:
1. Strip a trailing `,s` or `,p` suffix (if present).
2. Strip any trailing dot(s) from the remaining string.
3. Copy the result (at most 16 characters) to `cur_project_name`.

This prevents dot or suffix accumulation across consecutive saves.

**Argument parsing** (shared between `l` and `s`, strictly positional):

1. Optional `"quoted name"`.  Quotes required.  An unterminated
   string (opening quote without a closing quote) is `;?syntax` and
   the command aborts before any disk I/O or name change.  The empty
   form `""` and the bare form (no quote) both reuse the project
   name.
2. Numeric arguments via the expression parser, up to two, ending
   at `;` or the end of input.  An expression error (its `;?expr …`
   row printed) or a third word (`;?syntax`) ends the command: nothing
   is loaded or saved (`parse_ls_args` returns past `cmd_load` /
   `cmd_write`; test_repl_disk.py `TestBadArguments`).

Count of numeric arguments → slots:

| Args | start    | end   |
|------|----------|-------|
| 0    | cur_addr | 0     |
| 1    | cur_addr | arg1  |
| 2    | arg1     | arg2  |

**Mode classification** (shared):

- Name ends with `,s`/`,S`: **SEQ (verbatim)** — use the bare name
  (suffix stripped).
- Name ends with `,p`/`,P`: **PRG (verbatim)** — use the bare name.
- Any other 2-character suffix starting with `,` is part of the name.
- Else if numeric arguments > 0: **PRG (derived)**.
- Else: **SEQ (derived)**.

**Disk filename**:

- Verbatim: the typed name (suffix stripped, **trailing dot kept**).
- SEQ (derived): `cur_project_name`.
- PRG (derived): `cur_project_name` + `.`.

**Save PRG end-address semantics** (save only).  Inclusive end,
matching the `AAAA-BBBB` display convention used everywhere else:

- `end == 0` → `size = block_size` (bare PRG `s`).
- `end < start` → `size = end` (the argument is a byte count).
- `end >= start` → `size = end - start + 1` (absolute inclusive end;
  an end equal to the start is one byte — the assembler's save line
  for a one-byte segment, `2000:s "out" $2000`).

A size of 0 is `;?range`.

**Load semantics**:

- SEQ: start and end are unused; load into the editor via
  `ed_load_source(name)`.  With unsaved edits the `l` gate asks first
  ([§ Gating pattern](#gating-pattern)).
- PRG: `end` is the target address.  `end == 0` → the PRG header's
  load address.  Otherwise load to `end`.  The result line
  `; prg  AAAA-BBBB NNNNNb` shows where the file landed: AAAA its start,
  BBBB its last byte.

After a successful SEQ load or save the REPL prints `; Nl Mb` and
one `;!long LNN` per line wider than `LINE_MAX` columns (39; 79 on
m65 — `warn_long_lines`; the editor shows such lines with `>` in its
last column); a PRG load or
save prints `; prg  AAAA-BBBB NNNNNb`, the size right-aligned in five
columns (`; prg  1000-1010    17b`; on m65 the range is written
`0.1000-1010`) ([log.md](log.md)).  Both end with
the drive status row.

**Examples** (addresses are workspace addresses):

| Command | Mode | Disk name | Addresses |
|---------|------|-----------|-----------|
| `s "demo"`                  | SEQ derived | `demo`  | — (source) |
| `s "demo" $1000`            | PRG derived | `demo.` | start=cur_addr end=$1000 |
| `s "demo" $1000 $2000`      | PRG derived | `demo.` | start=$1000 end=$2000 |
| `s "demo" $1000 $100`       | PRG derived | `demo.` | start=$1000 size=$100 (fallback) |
| `s "demo,p"`                | PRG verbatim | `demo` | start=cur_addr size=block_size |
| `s "demo,s"`                | SEQ verbatim | `demo` | — |
| `s "demo.,p"`               | PRG verbatim | `demo.` | (dot preserved) |
| `s`                         | reuse project | derived | — (SEQ if no args) |
| `s $1000`                   | PRG, reuse project | `proj.` | start=cur_addr end=$1000 |
| `l "demo"`                  | SEQ derived | `demo`  | load into editor |
| `l "demo" 0`                | PRG derived | `demo.` | load at PRG header address |
| `l "demo" $2000`            | PRG derived | `demo.` | load to $2000 |
| `l "demo,p"`                | PRG verbatim | `demo` | load at PRG header |

**Auto-generated save line (from `a`)**: after a successful assembly
`seg_print_save` ([asm_src.md](asm_src.md)) prints
`AAAA:s "project" $EEEE`, where AAAA is the lowest emitted address
and EEEE the highest (inclusive) and `project` is
`cur_project_name` (`out` when empty).  The address argument makes
it a PRG save to `project.`; RETURN on the row saves the binary.
F2's key chain runs this row after its `a`, then saves the source and
runs ([main.md § Layer 4](main.md#layer-4-main_loop-event-loop)).

### Commands — Info / Utility

| Key   | Name    | Addressed | Example               | Notes                                |
|-------|---------|-----------|----------------------|--------------------------------------|
| `i`   | info    | —         | `i`                  | Show the memory map |
| `?`   | calc    | —         | `? $1000+20`         | Expression calculator: hex (`$xx` below 256, `$xxxx` from 256 on), decimal, and for values below 256 binary and signed; a value from 256 to `$ffff` also in 16-bit binary in 80 columns, never a 32-bit one; and last, when the row has room for it, the value's bytes as characters in quotes, lowest byte first — one, two or, for a 32-bit value, four — each shown as `m`'s character column shows a byte, `.` for one that is not printable: `? "a"` ends in `"a"`, `? $4241` in `"ab"`; on m65 a value outside 16 bits as `$xxxxxxxx` and its decimal ([§ Banks](#banks-m65)).  Takes exactly one expression; rejects trailing garbage. |
| `k`   | kill    | —         | `k`                  | Delete the source buffer (gated) |
| `B`   | block   | —         | `B $40` or `B`       | Set block size (expression; 0 or an error keeps it); always shows `; blk=XXXX`.  Rejects trailing garbage. |
| `C`   | color   | —         | `C 6`, `C 06`, `C 0e6`, `C` | Set fg / bg+fg / border+bg+fg from 1–3 adjacent hex digits; bare = show.  See [§ `C`](#c--color-uppercase). |
| `u`   | cpu     | —         | `u 6502`, `u 6510`, `u 45gs02` | Set the CPU mode for `.`, `a` and the disassembler; always shows the modes. |
| `Q`   | quit    | —         | `Q`                  | Exit CSE (gated) |
| `R`   | reset   | —         | `R`                  | Warmstart (gated); ends any debug session, redraws the screen |
| `x`   | clear   | —         | `x`                  | Clear the screen |
| `;`   | comment | —         | `; note`             | No-op; clears the repeat command |

### Single-expression command contract

A subset of REPL commands take **exactly one complete expression
(or none) and nothing else**: `?`, `@`, `$`, `B`, `j`, `d`, `t`/`o`,
`+`/`-`, `b ADDR`, `m` (after the optional address and after the
last edit byte).  `C`, whose digits are not an expression, checks its
line's end the same way.

For these commands the parser's
[expr.md § Partial-mode contract](expr.md#partial-mode-contract)
is a footgun: `expr_eval` returns success on `"1x"` with
`expr_val = 1` and `expr_ptr` at `'x'`, which is right for operand
callers (`$10,x`) but wrong for a single-expression command.  The
caller **must** enforce end of input after a successful parse:

1. Skip trailing whitespace (`$20`, `$A0`, `$09`: `io_is_blank`).
2. Verify the next byte is NUL or `;`.  Anything else is garbage.
3. On garbage: `;?syntax`, no state change.

`_require_eoi_or_err` does all three ([§ Command dispatch](#command-dispatch)
for its pop-trick and the one-jsr-deep rule).  Callers invoke it
**before** applying any state change (`cur_addr`, `block_size`,
theme colours), so garbage never leaves state half-modified.

**A bad expression is not an empty one.**  `try_expr` returns C=1 on
success; on C=0 it sets Z=1 for an empty argument and Z=0 for an
expression error (whose `;?expr …` row it has already printed).  A
command whose argument is optional acts on "empty" only: `j` with no
argument jumps to `cur_addr`, `+`/`-` with none move by
`block_size`, but `j nosuchsym` or `+ 1/0` print the error and do
nothing — no run, no move (`TestBadExpressionAborts`).  `@`, `B`,
`t`/`o`, `l` and `s` likewise change nothing on an error (`B` still
shows the block size).

Test contract (`tests/integration/test_repl.py`):
`test_trailing_garbage_is_an_error_and_changes_nothing`, one case per
command shape (`@`, `?`, `B`, `C`, `.`, `m`, `b`, `b -N`, a fourth `.`
pair), each a `;?` row with the REPL's state unchanged — plus
`test_white_space_and_a_comment_are_fine`.

### Gating pattern

Commands that change state the user may want to keep ask first, after
showing why:

1. **Warning rows** via `warn_if_unsaved` (`;!unsaved` when
   `ed_dirty` ≠ 0) and/or `warn_if_debug` (`;!debug` when
   `dbg_reason` ≠ 0), at LOG_WARN.  Both are no-ops otherwise.
2. **The prompt** via `query_user(A/X = stem)`, which prints
   `;!<stem>? y/n` at LOG_WARN, clears the rest of its row (the row
   may hold an older line: RETURN on a recalled row) and waits for a
   key.
3. `query_user` returns C=1 on `y` (proceed); any other key is C=0
   (cancel — the command changes nothing).  A
   cancel also ends a running key chain (`fk_chain = 0`, [main.md §
   Layer 4](main.md#layer-4-main_loop-event-loop)): F1 / F2 do not go
   on after a "no".  The answer is always a typed key — the chain
   never answers a question.

Gate matrix (the commands that use this pattern):

| Command | Warnings | Prompt | Yes-path |
|---------|----------|--------|----------|
| `k` | `;!unsaved` if dirty | `;!del src? y/n` (always) | `ed_new` |
| `Q` | `;!unsaved` if dirty | `;!quit? y/n` (always) | `state = ST_STOP` → `cse_exit_to_basic` |
| `R` | — | `;!init? y/n` (always) | `end_debug_body` (no-op without a session) + `cse_refresh` |
| `a` | `;!debug` | `;!asm? y/n` — only in a resumable session (`DBG_BRK`/`DBG_NMI`) | `warm_cont := 1`, `cse_end_debug` (the session ends, then `a` is replayed) |
| `j`, `g` | `;!debug` | `;!go? y/n` — only in a resumable session | as `a` |
| `l` (SEQ) | `;!unsaved` | `;!load? y/n` — only when the source is dirty | load |

Without a prompt the command runs directly: `a`/`j`/`g` outside a
resumable session, `l` with a clean buffer, every PRG `l`, every `s`.
The debug-session part of this matrix is
[debugger.md § `dbg_reason` × command matrix](debugger.md#dbg_reason--command-matrix) (owner).
`c`, `t`, `o` are not gated; they refuse with `;?no ctx` where the
session does not allow them.

Every gate's yes and no outcome (`k`, `Q`, `R`, the `j` and `a`
end-debug gates, the `l` dirty-source gate) is pinned by
`TestQueryUserOutcomes` in `tests/integration/test_kernel_transition.py`.

### Internal helpers

**`confirm_yn`** — `cursor_show`, `io_getc`, `cursor_hide`.  Returns
Z=1 if the key was `y`.  Clobbers A.

**`query_user(A/X = action stem)`** — prints `;!` + stem + `? y/n`
(`str_qynq`) at LOG_WARN, clears the rest of the row, runs
`confirm_yn`; returns A = the key, C=1 on yes, C=0 on cancel
(`fk_chain` = 0).  Each action
string is just the verb stem (`"del src"`, `"quit"`, `"init"`,
`"asm"`, `"go"`, `"load"`).

**`warn_if_unsaved`** / **`warn_if_debug`** — see above; tail-call
`log_warn`.

**The shared message tails** — each a `jmp` (or a `jsr`) target that
prints one whole row: `_syntax_err` (`;?syntax`), `_range_err`
(`;?range`) and `_range_warn` (`;!range`; on m65 `dot_range`, the
refused write, also drops `.`'s width request first), `no_ctx_err`
(`;?no ctx`), `expr_err_line` (`;?expr <detail>`: `expr_error_str` of
the last error — `try_expr`, `?` and `.`'s operand).  A row that opens
with a string and goes on takes log.s's `log_open_puts`.

The dirty flag `ed_dirty` is owned by the editor ([editor.md](editor.md)).

### Command → userland dispatch

Execution commands (`j`, `g`, `t`, `o`, `c`) never RTI into user code
from inside their own `jsr` frame.  Each stages state and sets
`run_user_pending`, then returns to `main_loop`:

* `MODE_JUMP` — fresh start; the gate pushes a `brk_stub - 1`
  sentinel so the user's top-level RTS returns to `brk_stub`.  Set by
  `cmd_jmp` (`j`/`g`, after `brk_pc` := `cur_addr`), and by
  `set_run_mode` for the first `t`/`o`/`c` after a cold preview
  (consuming `cold_preview_done`).
* `MODE_RESUME` — resume from an existing break; the sentinel of the
  session's fresh start is still on the user stack.  Set by
  `set_run_mode` otherwise.

`main_loop` (main.s) then jumps to `run_user` with the mode in A
(MODE_JUMP a fresh start, MODE_RESUME a resume;
[debugger.md](debugger.md)).  Control returns through the BRK / NMI
handler's longjmp to `main_loop_top`, not to the command.

`pre_userland_run` (shared by `j`/`g`/`t`/`o`) moves to a fresh row
and drains the keyboard buffer (`$C6` = 0) so the user's first CHROUT
and GETIN start clean; `c` drains the buffer itself.
`hygiene_after_userland` runs on every return from user code
([§ hygiene_after_userland](#hygiene_after_userland)).

**`cmd_step` (`t` / `o`)** does not loop.  With no session it shows
the cold preview (`; dbg at $PC`, registers, the instruction at
`cur_addr`), sets `dbg_reason` = DBG_BRK and `cold_preview_done` = 1,
and runs nothing.  In a resumable session it sets `step_state`,
skips a user `BRK` at `brk_pc` for `o`, disables the hit breakpoint
(`rp_dis_bp`), computes the next PC(s) with `step_next_pc`, refuses
with `;!range` (and `step_cleanup`) when a step BRK would land
outside the workspace (`bp_range_check_step`: `bp_range_check`'s
rule, below, or `brk_stub`), for a single step re-prints the
instruction about to run three rows up, arms the step BRKs
(`arm_step_bp`), sets `step_remaining` = count − 1 and returns via
`set_run_mode`.  Later iterations chain inside the BRK handler
([debugger.md § Single-step](debugger.md#single-step)); the kernel stack use is
the same for `t 100` as for `t 1`.

`bp_range_check` (the `b` gate) is the strict form.  On c64
`WORKSTART` ≤ addr < `clip_base`, the workspace
([platform_layer.md § Constants](../platform_layer.md#constants)).
On m65 `bp_cpu_ok` takes the address through the program's bank state
to its physical byte, and `bp_flat_ok` asks `far_bp_ok` (the write
guard's breakpoint entry): refused in CSE's page, the DOS buffers, banks
2–3 and megabyte `$FF` — the write guard, [§ Banks](#banks-m65) —
anywhere else taken, `0.1600` and the Attic RAM included
([debugger.md § `b`](debugger.md#b)).

### Splash screen

At startup main.s prints the version row, then `cmd_info` in splash
mode (C=1), then the manual link ([main.md § Layer 1](main.md#layer-1-_main-cold-init-one-time-setup), step 14).
Splash mode prints only the free rows:

    ; zp   0002-007f   126b free
    ; low  02a7-02ff    89b free
    ; low  0334-03ff   204b free
    ; work 0800-XXXX NNNNNb free

The work row ends at `clip_base - 1` (`workend`) and follows the
build's runtime start and the loaded source.

On m65 the splash's free rows are the user's regions with their
banks — the two free stretches of base page 0 first (in 80 × 50
without the bank-4 row: the screen is there), from row height − 13,
so an empty row stands between the manual link and the prompt, as on
the C64:

    ; zp   0.000a-008f   134b free
    ; zp   0.00fb-00ff     5b free
    ; low  0.1600-1eff  2304b free
    ; work 0.2000-bfff 40960b free
    ; ext  1.2000-f6ff 55040b free
    ; ext  4.0000-ffff 65536b free
    ; ext  5.0000-ffff 65536b free

### `B` — Block size (uppercase)

`B` sets the 16-bit block size used by `m`, `d`, `+`/`-` and a bare
PRG `s`.  Default: `$0010` (16 bytes = 2 dump rows).  The argument is
an expression (bare digits are decimal):

    B $40    set to 64 bytes (8 dump rows)
    B 192    set to 192 bytes
    B        show the current block size

### Directory listing

`$` lists the directory of the current device, followed by the drive
status row.  An optional device after `$` is an expression like every
other argument's (`try_expr_or_err`, as `B`'s: `$ 9`, `$ 8+1`): a
value in 4–30 sets `cur_device` permanently first, any other value
keeps the current device; an expression error (`$ nosuch`) is its
`;?expr` row and lists nothing; trailing garbage is `;?syntax`
(§ Single-expression command contract).  There are no drive
commands.  Tests: `TestDirDevice` (`tests/integration/test_repl_disk.py`).

### Tab width (build-time constant)

The tab width is a **build-time constant** (`-DTAB_WIDTH=N`, default
8, a power of two — [build_system.md](../build_system.md)); there is
no runtime command for it.  Baking it in keeps the column arithmetic
a mask and matches the C64-era convention (Turbo Assembler,
MasterSeka, Relaunch64 all default to 8).  `warn_long_lines` uses the
same constant.

### `i` — Memory map

`i` prints the whole 64 K map; free regions carry a byte count and
`free`:

    ; cpu  0000-0001 port
    ; zp   0002-007f   126b free
    ; sys  0080-00ff kernal
    ; stk  0100-01ff stack
    ; sys  0200-02a6 kernal
    ; low  02a7-02ff    89b free
    ; sys  0300-0333 kernal
    ; low  0334-03ff   204b free
    ; scr  0400-07ff scr
    ; work 0800-XXXX NNNNNb free
    ; src  XXXX-XXXX Nl NNb          (only when source is loaded)
    ; cse  XXXX-cfff cse
    ; io   d000-dfff io
    ; cse  e000-ffff banked

The work row spans $0800 to `clip_base - 1`; the `src` row is the
source text and the clipboard below it (`clip_base`..`BUF_END - 1`,
with `ed_total_lines`); the
first `cse` row runs from `cse_start` (the runtime start) to
`cse_end - 1`.  The `work`, `src` and first `cse` rows are computed
in `cmd_info_cold`; the others are the rows of the `info_map` table
(8 bytes a row: tag, lo, hi, desc — 0 for a free row, whose size is
computed), written by `info_rows` — the head up to `scr`, then after
the computed rows the tail (on the C64 in KCODE, beside the body).  The banked row is
all of the RAM under the KERNAL ROM, `$E000`–`$FFFF`: the symbol
table, the name heap, the other KBSS blocks, KDATA, KCODE and the
vector shadows
([memory_design.md § Banked layout](../memory_design.md#banked-layout-e000ffff)).

Contract pinned by `test_i_full_map`: the rows run in address
order and cover `$0000`–`$FFFF` without gap or overlap; the `src`
row appears only when source is loaded.

**On m65** ([platform_layer.md § Info map](../platform_layer.md#info-map))
the rows are [memory_design.md § Memory Map — m65](../memory_design.md#memory-map--m65-mega65-mode)'s
bank table, in bank order, each range written `b.aaaa-bbbb`:

    ; zp   0.000a-008f   134b free       BASIC 65's base page
    ; zp   0.00fb-00ff     5b free
    ; low  0.1600-1eff  2304b free
    ; cse  0.1f00-1fff base             CSE's base page and the stub
    ; work 0.2000-bfff 40960b free       the program region, workstart-workend
    ; ext  1.2000-f6ff 55040b free       above the DOS buffers
    ; src  2.XXXX-XXXX Nl NNb            the source text (only when loaded)
    ; cse  3.2000-7fff code              CODE + RODATA
    ; cse  3.8000-bfff data              KDATA, BSS and the homes
    ; ext  4.0000-ffff 65536b free       not in 80 x 50 (its screen)
    ; ext  5.0000-ffff 65536b free

The fixed rows are the m65's `info_map` table (9 bytes a row: the
c64's 8 and the bank), written by the same `info_rows`; a whole
bank's size is `65536b`.  The
`src` row is the shared dynamic row with `info_bank` = `BANK_SRC`.
The map is not a cover of the 28-bit space: the KERNAL's cells (base
page `$00–$09` and `$90–$FA`, `0.0200–0.15FF`) and the KERNAL's and
the ROM's banks are not listed; the `zp` rows are the program's part
of base page 0 ([userland_contract.md § 3 On m65: memory regions](../userland_contract.md#on-m65-memory-regions)).  Tests: `tests/integration/test_m65_repl.py`.

### Banks (m65)

Both address forms, the prompt, `@`, `m`, `.`, `d`, `+`, `-`, `h`,
`f`, `T`, the write refusal, the CPU space through the program's bank
state, `r`'s and `M`'s map, far starts — `j` with a flat argument or
at a flat current address, a cold `t` / `o` at one — and flat
breakpoints (`b H.AAAA`, the slots and the list flat, [debugger.md §
`b`](debugger.md#b)) work as this section states.  The expression
evaluator is 32-bit ([expr.md § 32-bit
values](expr.md#32-bit-values-m65)): an expression argument outside
−$FFFF…$FFFF is `;?expr range`, never truncated, and `?` shows a value
outside 16 bits (a negative one too) in 32 bits — `$` and eight hex
digits, two spaces, the unsigned decimal: `? 4.2000` is
`$00042000  270336`, `? -1` `$ffffffff  4294967295`.  The assembler
takes banks
([assembler_syntax.md §
Directives](../assembler_syntax.md#directives)): `a` at a flat current
address assembles the code before the first `.org` there (`a_bank`
sets `asm_def_bank`); after `a` the current address is `main`'s value,
flat when `main` is (the prompt `4.2000:`), and `g` far-starts it as
`j` would; `.` at a flat current address takes a value in that
address's bank as its low word (`4.2000:. jmp 4.2010` is `4c 10 20`,
`dot_bank` sets `expr_bank` around `dot_assemble`), any other above
`$FFFF` is `;?expr range`, nothing written (the same-bank rule).  The
address arguments of `@`, `j`, `b`, `m`, `d`, `h`, `f` and `T` are 32-bit
expressions ([expr.md § 32-bit values](expr.md#32-bit-values-m65)), so
`@ main`, `j main` and `b loop+3` follow a flat label, `@ 4.2000+$10`
is `4.2010`, and `m buf+$10` works.  The argument is a **flat
address** when the expression's width is FAR — a factor above 16 bits,
a flat literal (`0.2000` is flat) — and then must be a 28-bit address
(`$0FFFFFFF` at most); a value from −$FFFF to −1 is the CPU address of
its low word, as a 16-bit consumer takes it; any other value is
`;?expr range`.  `m`'s first word has two shapes: two hex digits
begin the edit bytes, anything else is an address expression (`m
$2000`, `m 4.2000`, `m main`; `m 2000` is decimal 2000, as `j 2000` —
the operator's rule, 2026-11-29: a number reads the same in every
argument); a label of two hex letters is written in parentheses (`m
(ab)`).  One reader serves every address argument — `addr_arg` for
`m`, `d` and the transfers, `try_addr_or_err` (the same with the
end-of-line check) for `@`, `b`, `j`, `g` and a cold `t`/`o`'s start
(a step's count is `try_expr_or_err`): `try_expr` in its
address mode evaluates with `expr_eval32`, and `addr_flat` applies the
rule into `rp_addr`, `rp_flat` and `rp_bank`.  A row's prefix (`4.2000:`) is read by its
shape, by `parse_flat_ptr1`.  The commands that take a 16-bit value
only (`B`, `+`, `-`, `t N`, and `l`'s and `s`'s address arguments)
answer `;?expr range` above `$FFFF`.

On m65 an address is in one of two spaces, told apart by a dot
([glossary.md](../glossary.md), *CPU address*, *flat address*):

| Form | Space | What it reaches |
|---|---|---|
| `AAAA` | **CPU address** | what the program's CPU sees at that 16-bit address: read through the program's bank state — its `MAP`, CPU port and `$D030` ([platform_layer.md § Far memory](../platform_layer.md#far-memory)) |
| `H.AAAA` | **flat address** | physical memory, around `MAP`: one to four hex digits (bits 16–27 of the 28-bit address, megabyte and bank; a fourth digit can only be a leading 0), a dot, four hex digits — `4.2000`, `1.f6ff`, `800.0000`, `ffd.3000` (in an argument `0ffd.3000`: there a flat literal begins with a digit) |

There is no mode command.  The current address carries its space;
the prompt shows it (`2000:` or `4.2000:`), and every row a command
prints carries the same form and re-executes in it.

**Entering a space.**  `@ 4.2000` or `@` a flat label makes the
current address flat; `@ $2000`, `@` a 16-bit label or a break (the
panel sets the current address to the PC, a CPU address) make it a
CPU address.  A row's prefix sets
the space with the address: `4.2000:m` and `2000:m` are different
commands.

**Writing a flat address.**  At a line's start the prefix is
recognised by its shape — hex digits, a dot, four hex digits, a
colon.  In an argument a flat literal begins with a digit `0`–`9`
(`0ffd.3000`), so that a dotted label (`a.beef`) stays a label; it is
an expression factor of width FAR
([expr.md § 32-bit values](expr.md#32-bit-values-m65)), so it combines
with operators (`4.2000+$10`).  Only a row's prefix is read by shape,
before the evaluator (`parse_flat_ptr1`).  CSE prints a
flat address in lower case with the fewest digits before the dot.

**The commands:**

| Command | CPU space | Flat space |
|---|---|---|
| `m` (dump, edit), `.` (poke) | the bytes the program would read and write there; at `$00` / `$01` the program's port ([§ User-ZP view](#user-zp-view)), at the other cells the bank state swaps the program's copy (*The swapped cells*, below) | the physical bytes; `0.0000` / `0.0001` are the RAM beneath the port, the swapped cells CSE's while it has the machine |
| `.` (assemble) | at the address (over a swapped cell, the live cell: the resume writes the program's copy over it) | the bytes go to the flat address; the instruction's own address — a branch's base, `*` — is the low word, the address the code has when its bank is started ([§ Far starts](#far-starts)) |
| `d` | through the bank state (a swapped cell live, CSE's: `d` reads code, the swapped cells are data) | the physical bytes; a branch target is shown in the low word |
| `+`, `-`, and a row's advance | wraps from `$FFFF` to `$0000`; the translation is made again at every 4 K page edge | carries into the next bank (`4.ffff` → `5.0000`); the flat space wraps at 28 bits (`0fff.ffff` → `0.0000`, and back) |
| `j`, `g`, `t`, `o` | start or continue the program at the address, in its map | a far start ([§ Far starts](#far-starts)) |
| `b` | a breakpoint at the byte the address resolves to now | a breakpoint at that byte ([breakpoints.md](breakpoints.md)) |

**The swapped cells.**  While CSE has the machine a break's bank
state holds the program's copy of the cells CSE needs for itself
([debugger.md § save_userland_state](debugger.md#save_userland_state)),
and the live cells hold CSE's.  In CPU space `m`, `.` (poke), `h`,
`f` and `T` read and write the copy — the value the program had, the
value the next resume installs — through `swap_image`
([debugger.md § swap_image](debugger.md#swap_image-m65)), where the
translation reaches the cell: `$D020`, `$D021`, `$D030` and `$D070`
where the program's port shows the I/O (`LENS_IO`); `0314–0319`
(`IIRQ`, `IBRK`, `INMI`) and `011C–011F` (the KERNAL's map record) where it
shows bank 0's RAM — at the cell's own address or through a `MAP`ped
alias in another block: `swap_image` matches the translated address,
so a program that maps `$2000–$3FFF` onto `0.0000` sees its copy at
`$2314` too, for a read and for an edit alike.  A flat address reads
(and writes) the live cell
(`ffd.3020`, `0.0314`: CSE's theme and vectors).  `d`, the assembler
and `l` / `s` reach the live cells.

**The write guard.**  Reads are never refused: `m`, `d`, `h` and `?`
show every flat address.  A write — `m` with bytes, `.`, `f`, `T`,
the assembler — is refused where it would stop CSE: CSE's page
`0.1F00–0.1FFF`, the DOS buffers `1.0000–1.1FFF`, and banks 2–3
(`2.0000–3.FFFF`: the former ROM image, which CSE keeps writable and
which holds CBDOS, the interface ROM, the KERNAL, CSE and the source
text) — in either space (`$E000` in the standard map is `3.E000`).  A
breakpoint (`b`, a step's BRK) is refused there too and in megabyte
`$FF` (the I/O, the colour RAM: a `$00` never reads back as a BRK);
the step keeps its `brk_stub` exemption.  Everything else takes a
write and a breakpoint — all of bank 0 but CSE's page (`b $1600`,
`.org $c000`), bank 1 above the DOS buffers, banks 4 and 5, the Attic
RAM (`.org 800.0000`).  The row answers `;?range` (the assembler
`;?N: range`, a step `;!range`), nothing written.  The rule's one
definition is mem.s's `far_write_ok`
([memory_design.md § The write guard](../memory_design.md#the-write-guard-m65));
`cur_write_ok` / `run_write_ok` (`m`, `.`), `dest_ok` (`f`, `T`),
`bp_flat_ok` (`b`, the step) and asm_src.s's `_emit_byte` call it.

#### Far starts

A flat address given to `j` (or the current flat address for a bare
`j`, a cold `t` / `o`, and `g` after an assembly to a bank) starts the
program **as `JSRFAR` would start it**
([userland_contract.md § 5.5](../userland_contract.md#55-on-m65-memory-maps-and-kernal-calls)):
a fresh start with `$2000–$7FFF` mapped to the bank (`MAP` X = `$E0`
with the bank in its low nibble, A = 0, Y = 0, Z = `$83`), the same
four bytes in the KERNAL's map record, and PC the address's low word.
The program may use the whole KERNAL API from its first instruction;
its `RTS` returns to CSE as any run's does.

| Flat address | `j` |
|---|---|
| `1.2000–1.7FFF`, `4.2000–4.7FFF`, `5.2000–5.7FFF` | a far start |
| `0.AAAA` | the plain start at `$AAAA` (`j $AAAA`) |
| anything else — outside `$2000–$7FFF`, banks 2–3, a megabyte | `;?range` |

The window is `JSRFAR`'s (book I-31), and not CSE's choice: code runs
at the 16-bit address it was assembled for, block 0 stays bank 0 for
the KERNAL and CSE's page, and the upper half's one offset is the
KERNAL's.  After a far start the program's map *is* the far map, so
a break shows a CPU address (`2010:`) and `m`, `d` and the steps see
the bank through it.

**The CPU space.**  A CPU address reads and
writes what the program's CPU would, through its bank state
([mem.md § far_user](mem.md#far_user-far_user_w-m65-only)): `zp_stage_prep`
stages every byte of a CPU-space row through `far_user` — the user-ZP
view at `$00` / `$01` among them — and `zp_poke` writes every byte
through `far_user_w`, so a row that crosses a 4 K page edge, or wraps
from `$FFFF` to `$0000`, shows and edits what the program would.  A
write to a page whose ROM the program sees goes to the RAM beneath,
as the CPU's would: `m c000 00` writes `0.C000` (the RAM under the
interface ROM), and the row it prints shows the ROM still.  The write
guard applies to the translated address (`m e000 00`, the KERNAL
through `MAP`, is `;?range`).  `.`'s assembly writes through
`asm_out`, translated once for its first byte: an instruction across
a page edge is written where its first byte translates (a caveat,
§ Caveats).

#### The map in `r` and `M`

`r` shows the two halves of the program's `MAP` after the flags, as
the Matrix Mode monitor names them — `ml:XXXX` (MAPLO: X in the high
byte, A in the low) and `mh:XXXX` (MAPHI: Z, Y):

    r pc:2010 a:00 x:00 y:00 z:00 b:00 s:ed nvEBdizc ml:e400 mh:8300

In 40 columns they are on the second row, `r z:XX b:XX ml:XXXX
mh:XXXX`.  Both are fields like the others: an edit changes the
program's bank state — what the next resume installs, and what the
CPU space shows from then on.

`M` (upper case) prints the program's map, one row for every run of
4 K pages with the same translation and kind, and a last row with the
megabyte selectors and `$D030` that re-executes as an edit:

    2010:M
    ; map  0000-1fff 0.0000
    ; map  2000-7fff 4.2000 mapped
    ; map  8000-bfff 0.8000
    ; map  c000-cfff 2.c000 rom
    ; map  d000-dfff ffd.3000 io
    ; map  e000-ffff 3.e000 mapped
    M mb:0000 d030:64

**Rows in 40 columns.**  A flat prefix is two to four columns wider
than `AAAA:` (`put_bank` prints at most three digits before the dot:
the megabyte nibble and two bank digits).  A flat `m` row in 40
columns shows its 8 bytes without the ASCII column (`4.2000:m HH …
HH`, at most 34 columns); a flat `d` row with a one-digit bank is 40
columns at most, and with a wider prefix it is clipped at the right
edge — the mnemonic and operand stay readable for banks 0–9 and A–F,
the cases a program uses.  In 80 columns every row fits: the widest,
an `m` row with a three-digit prefix, is 75 columns.

### `C` — Color (uppercase)

**c64.**  Takes 1, 2 or 3 adjacent hex digits — the last one, two or three of
border, background, foreground, one loop over screen.s's three theme
bytes (in that order, asserted) — and applies them at once
(`restore_colors`: border, background, colour RAM; on m65 also the
highlighting palette, [screen.md § The highlighting
palette](screen.md#the-highlighting-palette-m65) — and the colour RAM
refilled with the new text colour, so every row on the screen takes
it, the highlighting of rows drawn before included; a row drawn after
is highlighted again); anything after
the digits other than spaces / `;` is `;?syntax` and changes nothing.
Every form ends with `; color: BGF` (border, background, foreground).
Tests: `TestColorApply`, the `C0x` case of
`test_trailing_garbage_is_an_error_and_changes_nothing` (c64);
test_m65_theme.py (m65).

    C 6          text = blue
    C 06         background = black, text = blue
    C 0e6        border = black, background = light blue, text = blue
    C            show the current colours

**m65** (Phase H14).  Takes up to twelve hex bytes of one or two
digits, separated by blanks, by position: border, background,
foreground, label, mnemonic, number, string, comment, symbol, error,
warning, info — screen.s's theme bytes, then `hl_user` (in that order
in BSS, asserted; [screen.md § The highlighting
palette](screen.md#the-highlighting-palette-m65)).  Border and
background take `00`–`FF` (the VIC-IV's colour registers), the others
`00`–`1F` (16–31 through the bold attribute).  The command is checked
whole before anything changes: anything but a byte and blanks up to
NUL or `;`, a byte of three digits or a thirteenth byte is
`;?syntax`, a value out of its range `;?range`.  The bytes given are
set; every highlight colour after the last one given goes back to the
rules (`$FF` in `hl_user`); then `restore_colors`.  Every form — `C`
alone too — prints the colours in effect, one info line each, then
the command that sets them all, a plain row the user can edit and
RETURN on in place:

    ; 0f border
    ; 0b background
    ; 0f foreground
    ; 0e label
    ; 18 mnemonic
    ; 12 number
    ; 14 string
    ; 0c comment
    ; 0e symbol
    ; 0a error
    ; 12 warning
    ; 0c info
    C 0f 0b 0f 0e 18 12 14 0c 0e 0a 12 0c

`C 00 06 0e` sets border, background and foreground and lets the rules
choose the nine highlight colours for them; `C 0f 0b 0f 0e 18 12 14 03`
sets the comments' colour (and the rules choose symbol to info).  The
row is 37 columns: it fits 40.

### `u` — CPU mode

    u 6502       standard NMOS 6502                     every build
    u 6510       6510 (with illegal opcodes)            6510 build
    u 4510       CSG 4510 (65CE02 set + MAP/EOM)        m65
    u 45gs02     45GS02 (4510 + Q and far forms)        m65

`u` accepts only the modes its build offers, ignores anything else,
and always prints them, the active one marked `*`
(`; cpu: 6502* 6510`).  The modes are the build's CPU set
([build_system.md § Builds and CPU sets](../build_system.md#builds-and-cpu-sets)):
the 6502 build offers 6502 alone, the 6510 build 6502 and 6510, the
m65 build 6502, 4510 and 45gs02 (`; cpu: 6502 4510 45gs02*`).  The
table lists the builds' names only: `65c02`, the CMOS mode's name in
`cpu_names`, belongs to no build and so to no `u`.
`u` selects the assembler's CPU and the disassembler's view; the
debugger's step follows the real CPU ([debugger.md § Next-PC](debugger.md#next-pc)).

### Free / reserved keys

    e   reserved — editor mode (source buffer)
    p   reserved — print / evaluate
    v   reserved — visual mode
    n q w y z    free
    all SHIFTed letters except B C Q R T (and M on m65)    free

### Emitters

Single-line output routines, called by both edit-mode and block-mode
paths; each starts at column 0 and ends with `io_clear_eol`.

- `emit_dot(rp_addr)` — `AAAA:.  HH HH HH  mne opr`, returns the
  instruction length in A.  On m65 five byte columns, in every screen
  mode: the mnemonic at
  column 24, a row 38 columns at most (`lda ($12,sp),y`), so it fits
  40 columns.  On m65 the row's instruction is highlighted
  (`hl_row` from the column it starts at, held on the stack;
  [hilite.md](hilite.md)), the bytes in the comment colour
  (`hl_comment`), the address in the foreground.  Every disassembly row prints through it: `d`, the `.`
  echo, the break and step panels.
- `emit_mem(rp_addr, A = columns)` — `AAAA:m HH … HH;cccccccc`
  (characters $20–$7E as themselves, others `.`).  A = 0 is a full
  row; A is capped at the row: 8 on c64, on m65 the width's 8 or 16
  (`mem_row`).  On m65 a flat row in 40 columns has no character
  column ([§ Banks](#banks-m65)); the bytes and the `;` take the
  comment colour (`hl_comment`), the characters the string colour
  (`hl_string`).
- `emit_reg()` — `r pc:xxxx a:xx x:xx y:xx s:xx nv-bdizc` (set flags
  uppercase); on m65 in 80 columns `r pc:xxxx a:xx x:xx y:xx z:xx
  b:xx s:xx nvebdizc ml:xxxx mh:xxxx`, in 40 columns the c64 line's
  fields and a second row `r z:xx b:xx ml:xxxx mh:xxxx`
  ([debugger.md § `r`](debugger.md#r)).  The break panel is a row
  taller in m65's 40 columns, and `cmd_step`'s re-print moves up by
  the panel's height, not by 3.

## Caveats

- `exec_line` modifies `cur_addr` as a side effect of the `AAAA:`
  prefix.
- **m65, `.` across a 4 K page edge:** in CPU space `.`'s assembly
  writes through `asm_out`, translated once for the instruction's
  first byte; an instruction whose bytes cross a page edge is written
  where that first byte translates (`m` and the `.` pokes translate
  every byte, § Banks).
- **Expression arguments:** `@`, `j`, `m`, `d`, `+`, `-`, `b`, `s`,
  `l`, `t`, `o`, `B`, `$`, `h`, `f`, `T`, `?` take full expressions (`$hex`, decimal,
  `%binary`, symbols, operators).  Bare digits are decimal — hex needs
  `$`, and hex digits are lowercase ([expr.md](expr.md)).  The `AAAA:`
  prefix, `.`/`m` byte pairs, `h`/`f` pattern bytes, `r` and `M`
  fields and `C` digits are plain hex.
  `m`'s first word is the edit bytes when it is two hex digits, else
  its address — an expression on both platforms (`m 2000` is decimal;
  [§ Banks](#banks-m65)).
