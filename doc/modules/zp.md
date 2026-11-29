# zp.s — Central Zero-Page Layout

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/zp.s`](../../src/zp.s) | implementation — single source of truth for all ZP allocations |

No test file of its own: the layout is checked at link time (the
`__ZP_LAST__` assert in main.s), by `dev/audit_doc.py`'s
numerical audit against the map and by `test_platform_audit.py`'s
base-page guard.

## Interface

Every ZP variable in the project is defined and `.exportzp`'d by zp.s.
Modules `.importzp` what they need.  No other production source file
contains a `.segment "ZEROPAGE"` section.

This document owns the ZP allocation table and the cross-module flag
table below; other documents point here instead of restating them.

### Exported symbols ($02–$7F: 119 bytes exported, 7 unallocated)

"Section" is the zp.s block the bytes are listed under; "Used by" is
every module that `.importzp`s at least one of the block's variables
(from the code).

| Range | Section | Variables | Used by |
|-------|---------|-----------|---------|
| $02–$07 | runtime scratch | `rp_ptr` (2), `rp_ptr2` (2), `rp_tmp` (1), `rp_tmp2` (1) | `rp_ptr`: repl, main, debugger, breakpoints, log, help (m65); `rp_ptr2`: repl, debugger, log, asm_src; `rp_tmp`: repl, log, debugger (m65, `peek_far`); `rp_tmp2`: repl |
| $08 | asm_line error recovery | `_asm_saved_sp` (1) (m65: zp.s's BSS) | written by asm_line (`asm_line` entry), read by asm_err (`asm_error` longjmp) |
| $09–$20 | assembler I/O | `asm_pc` (2), `asm_out` (2), `asm_cpu` (1), `asm_len` (1), main's `warm_guard` (1, $0F), `asm_prof` (1), `asm_pidx` (1), `asm_base` (1), main's `stop_cooldown` (1, $13), `asm_mode` (1), `asm_tmp` (1), `asm_tmp2` (1), `sym_name` (2), `sym_val` (2; m65 4), `sym_wide` (1), `expr_ptr` (2), `expr_val` (2; m65 4), `expr_wide` (1) | asm_line, asm_src, addr_mode, opcode_lookup, expr, symtab, gap_buffer, dasm (`asm_cpu`), debugger (`asm_cpu`), main (`warm_guard`, `stop_cooldown`), repl (also `stop_cooldown`) |
| $21–$22 | — | unallocated (2) — `_as_ptr` until `.res` / `.align` counted in `asm_tmp` / `asm_tmp2` | — |
| $23 | asm_src | `_as_wsize` (1) | asm_src |
| $24–$26 | mnemonic classifier inputs | `mn_c1` (1), `mn_c2` (1), `mn_c3` (1) | written by asm_line, read by mn7 / mn6 |
| $27 | mn7 / mn6 | `mn7_h_tmp` / `mn6_h_tmp` (1, aliased — only one classifier is linked) | mn7 or mn6 |
| $28–$2B | addr_mode | `asm_ptr` (2), `asm_opr` (2) | addr_mode, asm_line |
| $2C | main | `main_key` (1) — the key `main_loop` dispatches (m65: zp.s's BSS) | main |
| $2D–$30 | cse_io | `_io_tmp` (2), `_io_scr` (2) | `_io_tmp`: cse_io, disk, repl; `_io_scr`: cse_io, screen, log, disk, main, help and hilite (m65) |
| $31–$32 | disk | `disk_ptr` (2) | disk, editor, repl |
| $33–$35 | expr | `_ex_tmp` (2), `_ex_digits` (1) (m65: expr.s's BSS) | expr |
| $36 | main | `run_user_pending` (1) — `MODE_*` (`run_state.inc`, [main.md § Owned files](main.md#owned-files); m65: zp.s's BSS) | main, repl |
| $37–$3E | symtab | `_st_hash` (1), `_st_idx` (1), `_st_ptr` (2), `_st_nptr` (2), `_st_heap` (2) | symtab |
| $3F–$40 | — | unallocated (2) | — |
| $41–$48 | dasm | `_dasm_ptr` (2), $43 unallocated (1), `_dasm_mne` (2), `_dasm_wptr` (1), `_dasm_midx` (1), `_dasm_mode` (1) | dasm; `_dasm_ptr` and `_dasm_mode` also repl |
| $49–$56 | editor / gap buffer | `gap_lo` (2), `gap_hi` (2), `buf_base` (2), `ed_top_ptr` (2), `read_ptr` (2), `ed_tmp` (2), `ed_scr` (2) | editor, gap_buffer |
| $57 | editor | `ed_cur_col` (1) — the cursor's visual column, read and written on every editor key (26 sites, so ZP on c64); m65 editor.s's BSS | editor |
| $58–$5D | **cross-module flags** | `state` (1), `warm_cont` (1), `kernal_out` (1), `ed_dirty` (1), `dbg_reason` (1), `cur_device` (1); `in_userland` is BSS on c64 | see [Cross-module flags](#cross-module-flags) |
| $5E–$6E | **project name** | `cur_project_name` (17 = `FILENAME_MAX` + NUL) — filename stem | written by repl (`parse_ls_args` and `get_filename`, through `copy_stem_to_project`), cleared by editor (`ed_new`); read by editor (status bar), asm_src (`;asm "NAME"` log line, save suggestion), repl |
| $6F–$77 | **shared output scratch** | `rp_addr` (2), `rp_cnt` (2), `rp_save` (1), `rp_save2` (1), `rp_next_lo` (2), `_info_mode` (1) | repl (command-handler scratch), log (range-line calling convention), asm_src (`rp_addr`, `rp_cnt`, `rp_save2`) |
| $78–$79 | screen | `scr_src` (2) — `scroll_up`'s source row pointer (c64 only: the m65 `scroll_up` copies by DMA) | screen |
| $7A–$7B | — | unallocated (2) — disk.s's filename pointer until disk.s read the name through `disk_ptr` | — |
| $7C | editor | `ed_prompt` (1) — the open prompt: 0 none, 1 find, 2 go-to (editor.md § Find and go-to); m65 zp.s's BSS, below | editor, main |
| $7D | main | `fk_chain` (1) — the F1 / F2 key chain's next key, 0 none (main.md § Layer 4); m65 zp.s's BSS | main, log (`log_open` ends it), repl (`query_user` ends it) |
| $7E | editor | `ed_quote` (1) — F3: quote mode on (editor.md § Keystroke dispatch); m65 zp.s's BSS | editor, main |
| $7F | editor | `ed_undo` (1) — the last block operation C=+Z can undo, 0 / 1 none (editor.md § Clipboard and line moves, Undo); m65 zp.s's BSS | editor, gap_buffer (`gb_insert`, `gb_backspace`, `gb_init` end it) |

Unallocated holes: $21–$22, $3F–$40, $43 and $7A–$7B — held so every later
address stays put; a new ZP cell takes one (main.s's four 1-byte cells
took the holes at $0F, $13, $2C and $36).  Compacting them is
[TODO § Planned / Architecture](../TODO.md#architecture), *ZP
compaction (c64)*; it changes nothing for user code.

On c64 no byte past the segment's end is free (the 7 held holes
above are its only spare cells): `ed_undo` takes the last, $7F
(`__ZP_LAST__` = $80, asserted by main.s, so cold init has no
free-ZP fill on c64: [main.md § Layer 1](main.md#layer-1-_main-cold-init-one-time-setup), step 10).  Which zero page a user program may use is
[userland_contract.md § 3](../userland_contract.md#3-memory-regions)'s
call (on c64 CSE saves and restores the whole of $00–$7F around every
user run).  `__ZP_LAST__` is generated by the linker (`define = yes` on
the ZP memory area in `src/c64_cse.cfg.in` / `src/c64_trial.cfg`) and
is the first byte past the segment; `cse_zp_end` (mem.s) returns its
low byte.

**On m65** zp.s describes CSE's own base page, `0.1F00–0.1F9F`
(`B = CSE_BP`; [platform_layer.md § Base page](../platform_layer.md#base-page)),
not base page 0, which stays the user's and the KERNAL's.  Its layout
is [§ The m65 base page](#the-m65-base-page)'s; the addresses are the
linker map's (`build/<profile>/m65/cse.map`).  The cells of the table
above keep their order there, and the far pointers among them widen:

- **The far pointers** are declared `FAR_PTR` and are 4 bytes on m65
  (2 on c64, so the c64 addresses above do not move).  They are the
  pointers that may reach memory outside the kernel's 16-bit view
  ([platform_layer.md § Far memory](../platform_layer.md#far-memory)):
  `rp_ptr`, `rp_ptr2`, `asm_pc`, `asm_out`, `_dasm_ptr`, `disk_ptr`,
  `_io_tmp`, `gap_lo`, `gap_hi`, `buf_base`, `ed_top_ptr`, `read_ptr`
  (and its alias `save_ptr`), `ed_tmp`, `ed_scr`, and the screen
  pointer `_io_scr` (the 80 × 50 screen is in bank 4) — 15 pointers,
  30 bytes more than on c64.  `scr_src` is not on the m65 base page:
  only the c64 `scroll_up` uses it.
- **Their banks.**  A screen pointer takes `FAR_BANK_SCREEN`
  (`scr_bank`) — also `rp_ptr` where it walks a screen row
  (`read_line`) — and `_io_scr` in `main_loop`'s DEL / INS —
  a source pointer `BANK_SRC`, the screen save's `BANK_CSE`; `_io_tmp`
  is `BANK_CSE` in `io_puts` (a string in CSE's view).  The gap
  buffer's
  ([gap_buffer.md § Buffer layout](gap_buffer.md#buffer-layout)):
  `gap_lo`, `gap_hi`, `buf_base`, `ed_top_ptr` set once by `gb_init`;
  `ed_scr`, `ed_tmp`, `read_ptr` / `save_ptr` per routine, source or
  screen.  disk.s's: `disk_ptr` `DIR_BANK` for the directory walk;
  `_io_tmp` a user address (`FAR_USER`) in `disk_save_prg` and the
  screen's bank in `@putc_inv` ([disk.md § On m65](disk.md#on-m65)).
  How each user-memory pointer gets its bank
  ([platform_layer.md § Far memory](../platform_layer.md#far-memory)):
  - `rp_ptr` — CSE's line parser (`line_buf`): repl.s reads the
    line through a plain `(rp_ptr),y`, which the CSE map resolves (as
    it does `expr_ptr`), so the parser sets no bank; bank 3 in help.s's
    `help_draw`; a user address
    (`FAR_USER`) in `brk_skip_user`, `step_next_pc` and breakpoints.s's
    `bp_to_flat`; a slot's own flat address, all four bytes, for the
    breakpoint table's targets (`patch_all`, `unpatch_all`:
    [breakpoints.md § unpatch_all](breakpoints.md#unpatch_all)); the
    screen in `read_line` (`FAR_BANK_SCREEN`).
  - `rp_ptr2` — a user address (`FAR_USER`) in `step_next_pc`; the
    command's address (`FAR_CUR`, [repl.md § Banks](repl.md#banks-m65))
    in `zp_stage_prep_addr`, `at_rp`, `cmd_dot` and `cmd_mem`; bank 3
    for `lens_stage`'s `zp_stage_buf` (read by the same far loads as a
    flat row) and the segment log line.  The `l` / `s` filename
    (`line_buf`, or `cur_project_name` — zp.s's BSS on m65) is read
    through a plain `(rp_ptr2),y`, and log.s reads a range line's tag
    only through `io_puts`, which sets its own bank, so
    `parse_filename`, `get_filename`, `prg_line` and `cmd_info_cold`'s
    rows set none.
  - `asm_out` — the command's address for a write (`FAR_CUR_W`) in
    `dot_assemble`; bank 3 for the assembler's `_insn_out` and
    `_asm_sink` (`_asm_emit`, `process_line`).
  - `_dasm_ptr` — a user address (`FAR_USER`) in `dasm_insn` (the step
    engine's decode); the REPL's `d` stages the bytes itself and
    enters at `dasm_insn_pre`, which reads nothing through it.
  - `asm_pc` — no set site: it is dereferenced only behind the
    workspace gate (bank 0, below `$C000`), so its bank is the
    loader's 0.

The KERNAL needs nothing of CSE's base page
([platform_layer.md § Interrupt frame](../platform_layer.md#interrupt-frame),
§ KERNAL calls).

### The m65 base page

The m65 base page is CSE's own (`0.1F00–0.1F9F`, the resident stub
above it): it is shared with no one, so its layout is not the C64's.
Beside the C64's cells (but `scr_src` and `kernal_out`, c64 only:
the m65 scrolls by DMA and has no KERNAL to bank) it holds the 15 far
pointers of 4 bytes (30 bytes more than on c64), a 4-byte `expr_val` and `sym_val` (4 more:
32-bit values, [expr.md § 32-bit values](expr.md#32-bit-values-m65)),
and 31 bytes of its own; its last byte is `$97`, 8 bytes below the
stub (`$A0`; the bound is m65_cse.cfg's).  In order:

- **The bank state and the stub's targets, from `$00`.**  With
  `B = CSE_BP` the base page's `$00` and `$01` are ordinary bytes.
  Its first six bytes are `um_map`, because `hyppo_get_mapping` writes
  the user's `MAP` setting at a page start; beside them the rest of
  the user's bank state, the captured CPU port (`userland_zp_buf`, 2)
  and `um_d030` ([mem.md § Interface](mem.md#interface)) — the first
  8 written by the resident stub under the user map with absolute
  addressing, `um_d030` by `bank_state_swap`; then the stub's three
  targets (6 bytes, written by `setup_interrupts` and the loader) and
  `stub_x`, the entry's index the stub keeps across its `MAP`s (not on
  the stack: the program's SP may be outside page 1).  The rest of the
  bank state — the program's KERNAL map record, `SYSFLAGS`, vectors and
  display selection: `um_kmap`, `um_sysflags`, `um_vec`, `um_vic` — is
  debugger.s's BSS: no stub code touches it.
- **The terminal and the geometry:** `io_cx`, `io_cy` (the cursor,
  `IO_CX` / `IO_CY`) and `io_key` (the key lookahead); the geometry's
  hot cells `scr_width` and `scr_last_col` — the rest of the geometry
  is cse_io's BSS ([platform_layer.md § Display](../platform_layer.md#display)).
- **The terminal's colour:** `_io_col` (4 bytes, a far pointer into
  the colour RAM) and `io_colour` (the colour each cell gets) —
  [cse_io.md § Colour on m65](cse_io.md#colour-on-m65).
- **The monitor's CPU lens**, `lens_ptr` (4 bytes, a far pointer):
  one CPU address at a time through the program's bank state
  ([mem.md § far_user](mem.md#far_user-far_user_w-m65-only),
  [repl.md § Banks](repl.md#banks-m65)).
- **The ESC mode switch**, `esc_armed` (main's; read on every key by
  `main_loop`, [main.md § Keyboard](main.md#keyboard)).
- **Then the C64's cells**, in the table's order, with these
  differences:
  - **No holes.**  The cells the C64 holds unallocated (`$21`–`$22`,
    `$3F`–`$40`, `$43`, `$7A`–`$7B` there) do not exist; every later cell
    follows the one before it.
  - **Pointers first.**  What stays is what needs the page: the far
    pointers and the cells used with base-page addressing modes.
    Plain scratch and flags are BSS: expr's `_ex_tmp` (4 bytes, the
    32-bit left operand) and `_ex_digits` are expr.s's BSS;
    `_asm_saved_sp`, `ed_prompt`, `fk_chain`, `ed_quote`, `ed_undo`
    and main's four cells in the C64's old holes (`warm_guard`,
    `stop_cooldown`, `main_key`, `run_user_pending`) are zp.s's BSS
    beside `cur_project_name` and `vec_buf` (56 bytes: the KERNAL's
    vector table as `setup_interrupts` reads it through `VECTOR`;
    debugger.s's `bank_state_swap` puts its `IIRQ`, `IBRK` and `INMI` in place
    at every break), imported with `.import`
    (`_asm_saved_sp` by asm_line and asm_err; `ed_prompt` and
    `ed_quote` by editor and main; `fk_chain` by main, log and repl;
    `ed_undo` by editor and gap_buffer; `stop_cooldown` and
    `run_user_pending` by main and repl; `warm_guard` and `main_key`
    by main).
  - **`in_userland` is a base-page cell** where the C64 has
    `ed_cur_col` (editor.s's BSS on m65): the resident stub reads it
    under the user map, from bank 0 (§ Cross-module flags).
  - **`cur_project_name` is not in the base page.**  It is a string,
    not a pointer: 17 bytes of BSS, still zp.s's (`.ifdef
    PLATFORM_M65`: a `BSS` segment in zp.s, exported with `.export`),
    so it stays below every module that reads it and the layer DAG
    does not change (TODO, O-F-2).  The three readers import it per
    platform (`.importzp` on c64, `.import` on m65) and write it bare:
    every absolute-mode site writes `cur_project_name`, not
    `BP_ABS(cur_project_name)` — the same bytes on c64, where
    `BP_PAGE` is 0, and its absolute address in bank 3 on m65.  A far
    pointer to it carries `BANK_CSE`, as every other CSE datum's does.
- **7 bytes are free** below the stub: the segment ends below `$A0`,
  and the linker bounds it (`m65_cse.cfg`).

The C64 layout (the table above) does not change: the differences
are under `.ifdef PLATFORM_M65` in zp.s.

### Cross-module flags

Seven 1-byte state values live here because they are read across
module boundaries, typically by a lower layer than the module that
writes them.  Hosting them in zp.s removes the back-edges that would
otherwise arise.  Six are zero-page cells on both platforms;
`in_userland` is zp.s's BSS on c64 (`.ifdef PLATFORM_C64`, exported
with `.export`, imported by main.s and debugger.s with `.import` and
read and written absolutely) and a base-page cell on m65, where the
resident stub reads it from bank 0 under the user map
(`bit a:BP_ABS(in_userland)`) and cannot reach bank 3.  The reason is
the c64's ZP swap: the user's `$00–$7F` is live in the zero page from
the swap at a resume to the swap at the next break, and the handlers
read the flag first, while it is ([§ What the handlers read](#what-the-handlers-read-c64)).

| Flag | Values | Writers | Readers |
|---|---|---|---|
| `in_userland` (c64: BSS) | `$80` user code running, `0` kernel, `$40` a transition (userland_contract.md § 1) | debugger.s `_rtu_body` (`$40` at its entry, before `patch_all` and, c64, the ZP swap; `$80` on entry to user code: c64 `PLAT_TO_USER`'s `asl`, m65 inside `PLAT_TO_USER`); main.s `cse_brk_handler`, `cse_nmi_handler` (`$40`), `handler_finalize` (`0`, at its end: after `unpatch_all` and the hygiene), `end_debug_body` (`0`) | main.s `cse_brk_handler` (`bit`/`bmi`: kernel fault vs user BRK), `cse_nmi_handler` (`bit`: `bmi` userland, `bvs` a transition); m65 mem.s's resident stub (`stub_brk`, `bit`/`bpl`: capture the bank state or not) |
| `state` | `ST_STOP` 0, `ST_REPL` 1, `ST_EDIT` 2 | main.s `reset_globals`, `refresh_body` (`ST_REPL`); editor.s `enter_editor`, `leave_editor`; repl.s `exec_line` (`Q` → `ST_STOP`) | main.s `main_loop_top`, `main_loop` |
| `warm_cont` | `1` replay `line_buf`, `0` fresh prompt | repl.s `exec_line` (`a` end-debug gate), `cmd_jmp` (`j`/`g` end-debug gate) (`1`); main.s `main_loop_top` (`0`, consumed) | main.s `main_loop_top` |
| `kernal_out` (c64) | `0` none; `1` a batch holds the KERNAL out; `2` `cold_enter`'s | asm_src.s `asm_assemble` (`1` around both passes, `0` after); mem.s `cold_enter` (`2`), `cold_leave` (`0`); main.s `refresh_body` (`0`) | mem.s `kernal_bank_out`, `kernal_bank_in` (no-op while set), `cold_enter`, `cold_leave` ([mem.md § Banking protocol](mem.md#banking-protocol)) |
| `ed_dirty` | nonzero: buffer modified since load/save | gap_buffer.s `gb_init` (`0`), `gb_insert`, `gb_backspace`, `gb_delete` (`1`); editor.s `ed_clip_key` (`1`), `enter_editor`, `ed_save_source`, `ed_load_source` (`0`), `_ins_capped` (its value back when it takes a refused character out) | editor.s `ed_render_status`, `_ins_capped`; repl.s `warn_if_unsaved`, `cmd_load` |
| `dbg_reason` | enum in `src/dbg_reason.inc` (owner [debugger.md](debugger.md)) | debugger.s `dbg_init`; main.s `cse_brk_handler`, `cse_nmi_handler`, `end_debug_body`; repl.s `cmd_step`, `exec_line` (`a` success → `0`) | main.s `main_loop_top`; repl.s `warn_if_debug`, `show_break_result`, `hygiene_after_userland`, `cmd_jmp`, `cmd_step`, `exec_line` (`a` gate, `c`), `post_run_cleanup` |
| `cur_device` | floppy device number, 4–30 (cold-init 8) | main.s `reset_globals`; repl.s `exec_line` (`$ N`) | disk.s (the device for `SETLFS` and `LISTEN`); repl.s `exec_line` (`$`) |

Rule: a flag lives in zp.s when at least one reader sits in a strictly
lower layer than the writer.  A flag with readers only in the same or
a higher layer stays in its module's BSS.

#### What the handlers read (c64)

On c64 CSE's zero page holds no cell that `cse_brk_handler` or
`cse_nmi_handler` reads before `save_userland_state` has swapped the
kernel's zero page back in: from a resume's `zp_exchange` to the
next break's, `$02–$7F` are the user's bytes,
and a CSE cell there reads whatever the program left
([userland_contract.md § 2](../userland_contract.md#2-state-contract):
*Preserved: ZP `$00–$7F`*).  The handlers' first reads are
`in_userland` (BSS), the snapshot cells `reg_*` / `brk_pc`
(debugger.s's BSS) and the stack; the BRK path's `cld` comes before
any arithmetic.  A cell added to zp.s is CSE's only once the swap has
run.

## Design

ZP is a global resource.  With one segment per module the layout
would be implicit and fragile — reordering link objects or adding a
byte would shift every later address.  zp.s makes it explicit: one
file, sequential `.res` allocations, address annotations in comments.
The linker assigns addresses from $02 upward (m65 from $00 of CSE's
base page); the annotations are checked against the linker map.

### Naming convention

- `asm_*`, `sym_*`, `expr_*` — shared I/O (set by callers, read by
  callees, or vice versa)
- `_asm_*`, `_io_*`, `_st_*`, `_ex_*`, `_dasm_*`, `_as_*` — module
  scratch (the underscore prefix signals one owning module)
- `rp_*` — runtime scratch shared by repl, debugger, breakpoints,
  log, main, asm_src and help
- `mn_c1`..`mn_c3` — mnemonic classifier inputs
- `gap_*`, `ed_*`, `buf_base`, `read_ptr` — editor / gap-buffer state

### Test stubs

Test binaries link zp.s for all ZP definitions; stubs do not duplicate
`.exportzp` / `.res` blocks.  Exception: test-only indirect pointers
that need ZP addressing (`_src_ptr`, `_buf_ptr` in
`dev/asm_src_test_stub.s`) are private ZP variables of the stub.

## Caveats

- **Link order matters**: zp.s is linked first so it owns the
  ZEROPAGE segment.  The Makefile lists `zp` first in `ASM_SRCS`.
- **mn6/mn7 alias**: `mn7_h_tmp` and `mn6_h_tmp` share address $27.
  Only one classifier is linked per build (selected by `USE_MN6`).
- **Address annotations**: the `── $XX` comments in zp.s are
  informational, taken from the linker map.  When the layout changes,
  update them from `build/release/6510/cse.map` (or `trial.map`).
