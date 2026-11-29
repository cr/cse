# main.s — Application Shell + Interrupt Dispatch

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/main.s`](../../src/main.s) | implementation (6502 assembly) |
| [`src/run_state.inc`](../../src/run_state.inc) | the run states (`ST_STOP`, `ST_REPL`, `ST_EDIT`) and `run_user_pending`'s modes (`MODE_NONE`, `MODE_JUMP`, `MODE_RESUME`), the one definition, included by main.s, debugger.s, editor.s and repl.s |

**Test coverage** — skip-reason pattern A (out-of-tier) per
[testing.md § Principles](../testing.md#principles), item 9.  No dedicated test file
for `main.s`; it is exercised at Tier I on the production PRG in
[`tests/integration/test_kernel_transition.py`](../../tests/integration/test_kernel_transition.py):
cold init (`test_cold_init` on both C64 builds: no
`cse_brk_handler` / `cse_recover` on the way, BASIC's bytes planted in
the ZP, `$80` kept; `test_cold_init_terminal_state`), the BRK/NMI
dispatch and its classification (`test_brk_in_kernel_routes_to_recover`,
`TestRestoreInUserlandIrqOff`, `TestDecimalFlag`,
`test_step_landing_on_rts_shows_brk`; on m65 `test_m65_repl.py`'s
`test_restore_alone_*`), the
warmstart bodies (`TestWarmStartResetTable`, entered with SP low,
`TestRecoverKeepsBreakpoints`, `test_clr_keeps_the_session`,
`TestRefreshInEditor`, `test_restore_mid_assembly`,
`TestRestoreDuringDiskIO`; on m65 `test_restore_mid_assembly_keeps_the_repls_cpu`,
`test_warm_start_reset_table_m65_rows`), the IRQ
early entry (`TestIrqKeepsBanking`), the REPL keys
(`TestReplInsKey`, `TestReplDelKey`; on m65 `test_esc_*`), the function keys and the key chain
(`TestFunctionKeys`; on m65 `test_m65_repl.py`'s `test_f1_*` /
`test_f3_*`), `TestExitToBasic` and the no-self-modifying-code guard
(below).  The cold init runs once per build: each `Session` is a copy
of the booted machine.  Its
`Session` runs through the emulator's run loop (`run_until`), so the
virtual drive's traps serve a `main_loop` that saves (F2).
[`tests/integration/test_step_rom.py`](../../tests/integration/test_step_rom.py)
covers the step-into-KERNAL fallback.  Every C64Emu integration test
also boots the production PRG through the loader → `_main` →
`main_loop` path.  Unit-tier isolation is not productive: the
synthesised state needed to drive the dispatcher in isolation
(vector table, banking config, BRK frame, ZP flags) is essentially
the integration-tier setup minus the work that makes it observable.

**The no-self-modifying-code guard** (a K5 silent-failure guard over a
K1 design guarantee, [memory_design.md § Design
Principles](../memory_design.md)): `test_no_self_modifying_code` runs
one session on the C64 debug build — REPL commands typed, a source
assembled, opened and edited in the editor, a PRG saved to the virtual
drive — and checks that no byte of the BORDER, CODE, RODATA and KCODE
segments (their run ranges from the map) changed.  It stands for every module
(main.s, editor.s, disk.s alike): CSE's scratch lives in BSS and ZP,
never in its code.

## Interface

main.s hosts the entry and exit bodies of the platform driver layer
— vectors, cold start, exit, the IRQ early entry
([platform_layer.md](../platform_layer.md)).  The entries below state
the c64 body; an **On m65** paragraph states the m65 body of the same
entry.

### _main
**In:** jumped to by `loader.s` after relocation (BSS zero, KDATA in
place); SP = `STACK_TOP`.
**Out:** does not return — runs the cold-init sequence (§ Layer 1)
and `jmp main_loop_top`.
**Clobbers:** everything.

**On m65:** reached from the resident stub's cold entry under the CSE
map, after the loader's install ([loader.md](loader.md)); SP = `STACK_TOP`,
`B = CSE_BP`, interrupts off.  Same sequence, with the per-step
differences of § Layer 1.

### setup_interrupts
**In:** none
**Out:** $0316/$0317 → `cse_brk_handler`; $0318/$0319 and $FFFA/$FFFB
→ `cse_nmi_handler`; $FFFE/$FFFF → `cse_brk_handler_early`.
**Clobbers:** A

Called by `_main` (step 4, before any bank-out) and by
`hw_reinit_body`.  Direct stores; writes to $FFFA/$FFFE reach the RAM
under the KERNAL regardless of `$01`.

| Vector | Address | Patched to |
|--------|---------|------------|
| IBRK | $0316/$0317 | `cse_brk_handler` (KERNAL-in entry, after $FF48's push) |
| INMIV | $0318/$0319 | `cse_nmi_handler` (KERNAL-in entry, via $FE43) |
| NMI shadow | $FFFA/$FFFB | `cse_nmi_handler` (KERNAL-out entry) |
| IRQ/BRK shadow | $FFFE/$FFFF | `cse_brk_handler_early` (KERNAL-out entry) |

**On m65:** **In:** none — it holds interrupts off itself around the
two `VECTOR` calls (`php` · `sei` … `plp`; book I-80).
**Out:** the KERNAL's vector table (56 bytes) read with `KCALL
VECTOR` into the data window, `IBRK` (offset 2) → `stub_brk`, `INMI`
(offset 4) → `stub_nmi`, the table written back with `KCALL VECTOR`;
the stub's targets in CSE's base page, `stub_brk_target` →
`cse_brk_handler`, `stub_nmi_target` → `cse_nmi_handler`.  `IIRQ`
untouched; no RAM shadows (the KERNAL is mapped in every map).  The
table stays in `vec_buf` (zp.s's BSS): its `IIRQ` (the KERNAL's
handler), `IBRK` and `INMI` (the stub's entries) are what every break
puts in place of the program's
([debugger.md § save_userland_state](debugger.md#save_userland_state)).
**Clobbers:** A, X, Y ([platform_layer.md § Vectors](../platform_layer.md#vectors)).

### cse_brk_handler
On c64 in the `BORDER` segment with `cse_nmi_handler`, `take_break`'s
callee, `handler_finalize`, `cse_brk_handler_early` and
`bank_out_stub`: below `$A000`, where the program's `$01` cannot hide
them ([build_system.md § Main build pipeline](../build_system.md#main-build-pipeline)).
**In:** entered via $0316 (KERNAL in, after $FF48 pushed A/X/Y) or
from `cse_brk_handler_early` (same stack shape): SP+1..SP+6 = Y, X,
A, P, PCL, PCH.
**Out:** does not return.  Kernel fault → `cse_recover`; userland
break → `restore_userland_state` (step chain) or `handler_finalize`
(→ `main_loop_top` with SP = `reg_sp`).
**Clobbers:** everything; live ZP $00–$7F becomes the kernel's
again.

**On m65:** **In:** entered from the resident stub's BRK entry
(`stub_brk`, reached through `IBRK`) under the CSE map with `B =
CSE_BP`: SP+1..SP+8 = B, Z, Y, X, A, P, PCL, PCH — the KERNAL's
frame ([platform_layer.md § Interrupt frame](../platform_layer.md#interrupt-frame)).
**Out:** as on c64; `reg_z` and `reg_b` captured beside the other
registers; the user's bank state captured — the port and the map by
the stub (after its VIC-IV knock), the rest by `save_userland_state`'s
m65 tail, `bank_state_swap` (the vectors, the KERNAL's map record,
`$D030`, the display's selection, `SYSFLAGS`: `um_vec`, `um_kmap`,
`um_d030`, `um_vic`, `um_sysflags`, CSE's put in place —
[debugger.md § save_userland_state](debugger.md#save_userland_state));
base page 0 untouched (no swap).  The userland path first
tests the stack's page in the handler itself (`tsy`: a `jsr` onto a
stack outside page 1 would write where the CSE map puts CSE's own
code), then, with `SPH` = `$01`, enters `take_break` (both handlers),
which sets `E` (`see`: CSE runs on the 8-bit stack whatever the
program left); a break with `SPH` ≠ `$01` cannot be read (the frame is
not in page 1 — with `E` set too: the 8-bit stack's page is `SPH`,
recorded), and one whose SP after the frame is below `STACK_FLOOR` − 7
(the program's SP at `$28` or below) cannot be kept (CSE's next calls
would run on the KERNAL's map record `0.011C–011F`, which it must
write: userland_contract.md § 4), so the handler branches to
`take_break_off`, which ends the
session — `see`, SP back to `STACK_TOP` in
page 1, `seed_bank_state` (its `bank_state_swap`, then the premise's seed), `end_debug_body`, `stop_cooldown` armed,
`hygiene_after_userland`, `;!stk 0` — and goes to `main_loop_top`;
then the capture: block 6's mask bit still set in `um_map + 2` (the
stub's miss marker, [mem.md § stub_brk / stub_nmi](mem.md#stub_brk--stub_nmi))
means the program's `MAP` hid the I/O and `hyppo_get_mapping` did not
run, so the bank state is not the program's: the session ends the same
way with `;!map`, after a VIC-IV knock under the CSE map (the stub's
missed too).  Both ends arm `stop_cooldown` themselves (after
`end_debug_body` zeroed it): the hygiene arms it only for `DBG_NMI`,
which an ended session never stores, and a RUN/STOP still held from
the break must not open the editor.  Neither end reads the frame: `r`
shows the previous break's registers; the saved bank state is the run
premise's (`seed_bank_state`: its `bank_state_swap` first, then the
seed over the aborted capture), so `m` and the lens read through the
user map, not through whatever the stub left in `um_map`
([userland_contract.md § 4](../userland_contract.md#4-stack-contract)).  The same sequence
([§ BRK dispatch](#brk-dispatch)); `brk_stub` is the stub's
([mem.md § The resident stub](mem.md#the-resident-stub-m65-only)).
**Clobbers:** everything.

### cse_nmi_handler
**In:** entered via $0318 (KERNAL in, after $FE43) or $FFFA (KERNAL
out): SP+1..SP+3 = P, PCL, PCH; A/X/Y live.
**Out:** RESTORE alone, or a transition (`in_userland` =
`$40`): `rti` to the interrupted code with A, X, Y and P as they were
([§ NMI dispatch](#nmi-dispatch)).  Else it does not return: kernel
mode → `cse_refresh`; userland → `handler_finalize` with `dbg_reason
= DBG_NMI`.
**Clobbers:** nothing on the returning paths; else everything.

**On m65:** **In:** entered from the resident stub's NMI entry
(`stub_nmi`, reached through `INMI`) under the CSE map with `B =
CSE_BP`, the KERNAL's frame as for a BRK: SP+1..SP+8 = B, Z, Y, X,
A, P, PCL, PCH; only with RUN/STOP held at the stub's read (a
RESTORE alone returns from the stub, [§ NMI dispatch](#nmi-dispatch));
on the userland path the stub has captured the port and the map, and
`save_userland_state` the rest of the bank state, as for a BRK.  **Out:** as on c64; a transition (`in_userland` = `$40`) → `EOM`, `jmp stub_back` (the KERNAL's frame pulled, `rti`).  The
userland path pushes nothing — the frame already has the BRK shape —
and the user's A is in the frame, not live, so the `bit` / `bmi` test
is kept only because it is the shared code.  **Clobbers:** everything.

### cse_brk_handler_early
c64 only (`.ifdef PLATFORM_C64`; [platform_layer.md § IRQ early
entry](../platform_layer.md#irq-early-entry)).
**In:** the $FFFE RAM-shadow entry, taken when an IRQ or BRK arrives
with the KERNAL banked out: SP+1..SP+3 = P, PCL, PCH; A/X/Y live.
**Out:** B=1 (BRK) → `cse_brk_handler` with the $FF48 stack shape;
B=0 (IRQ) → the KERNAL IRQ body `$EA31` with `$01 = $36` and a second
RTI frame aimed at `bank_out_stub` (§ IRQ early-entry bank-out).
**Clobbers:** nothing the interrupted code can see — A/X/Y reach
`$EA31` / `cse_brk_handler` as they were; `_irq_saved_a`.

### bank_out_stub
c64 only, with `cse_brk_handler_early`.
**In:** reached only by the KERNAL IRQ body's closing RTI, with the
interrupted `$01` value on top of the stack and the original
interrupt frame below it.
**Out:** `$01` = the interrupted value; RTI to the interrupted code.
**Clobbers:** nothing visible (A preserved via `_irq_saved_a`).

### cse_recover
**In:** any state — reached by `jmp` from `cse_brk_handler` on a BRK
in kernel code (`in_userland` bit 7 clear).
**Out:** does not return.  SP = `STACK_TOP`,
`hw_reinit_body`, `end_debug_body`, `refresh_body`, then
`main_loop_top`.  A second entry before the first finished
(`warm_guard`) jumps to the platform's cold-start fallback,
`PLAT_COLD_START` — the KERNAL cold start `$FCE2` on c64,
`hyppo_reset` on m65 ([platform_layer.md § Cold start and exit](../platform_layer.md#cold-start-and-exit)).
**Clobbers:** everything.

### cse_end_debug
**In:** a gate set `warm_cont` (or not) and jumped here — `repl.s`'s
`a` and `j`/`g` gates on "yes".
**Out:** does not return.  SP = `STACK_TOP`, `end_debug_body`,
`main_loop_top`.
**Clobbers:** everything.

### cse_refresh
**In:** jumped to by `cse_nmi_handler` (NMI in kernel mode),
on m65 `main_loop` (ESC 4 / 5 / 8, after `screen_mode_set`) and
`repl.s`'s `R` (after
`end_debug_body`).
**Out:** does not return.  SP = `reg_sp` (the user's SP at the
break, `STACK_TOP` without a session), `refresh_body`, falls through into
`main_loop_top`.  A live debug session is kept.
**Clobbers:** everything.

### Warm-start reset table

What each way back to the prompt resets, and what every one of them
keeps.  `R` is `end_debug_body` then `cse_refresh`; `Q` leaves CSE
(§ Exit path).  `test_kernel_transition.py` `TestWarmStartResetTable`
enters each warm start with every cell of its column dirty and checks
the table (`R` from a real break, since it is typed at the prompt);
test_m65_repl.py `test_warm_start_reset_table_m65_rows` the m65 cells;
the channels' row is `TestRestoreDuringDiskIO`'s (a real transfer
interrupted), `Q`'s `TestExitToBasic`.

| State | `cse_recover` | `cse_refresh` | `cse_end_debug` | `R` | `Q` (c64) |
|---|---|---|---|---|---|
| `$01` (KERNAL in), `kernal_out = 0` | reset | reset | — | reset | `$01` from `COLD_ZP` |
| `state = ST_REPL` | reset | reset | — | reset | — |
| the screen, the prompt row | reset | reset | — | reset | CINT |
| `ed_prompt`, `fk_chain`, `run_user_pending`; m65 `esc_armed`, `expr_reset`, CSE's `SYSFLAGS` bits (`io_cse_keys`) | reset | reset | — | reset | — |
| the REPL's CPU (`asm_abort`) | reset | reset | — | reset | — |
| the KERNAL's channels, CSE's files (`disk_abort`) | reset | reset | — | reset | — |
| the debug session (`end_debug_body`: `dbg_reason`, `in_userland`, `stop_cooldown`, `last_cmd`, `cold_preview_done`, `reg_sp`, `dbg_bp_hit`, the step state, and `run_user_pending` again; breakpoints unpatched) | reset | kept | reset | reset | — |
| the REPL's globals (`cur_addr`, `block_size`, `cur_device`), vectors, theme, charset (`hw_reinit_body`) | reset | kept | kept | kept | vectors (RESTOR) |
| `$02–$7F`, `$028A`, `$0291`, `$0800` | — | — | — | — | BASIC's |
| the source (gap buffer), `bp_table` | kept | kept | kept | kept | — |

A cell a warm start must reset is added to this table and to the test
in the change that introduces it; the 2026-11-26 sweep found four rows
missing (the channels, the REPL's CPU, `esc_armed`, `$028A`).

### hw_reinit_body
**In:** none
**Out:** `$01 = $36`; vectors re-installed (`setup_interrupts`);
`dbg_init` (step state, `reg_*`, `dbg_reason`; not the breakpoint
table); `reset_globals` (`state = ST_REPL`, `cur_addr` = `workstart`
(c64 `$0800`, m65 `$2000`; m65 also `cur_flat = 0`),
`block_size = $10`, `cur_device = 8`, `run_user_pending = 0`);
`io_init`, `theme_init`, `restore_colors`, `set_charset` (the
lower/upper-case character set — c64 main.s's, `$D018` bit 1; m65
screen.s's, `vic_reset`'s tail: `$0E` through `BSOUT`).
**Clobbers:** A, X, Y (and what its callees clobber).

Caller: `cse_recover`.

**On m65:** the same sequence.  `BANK_KERNEL` is empty (the KERNAL is
mapped in both maps, and the CPU port is the kernel's whenever kernel
code runs: a kernel fault captures nothing); `setup_interrupts` goes
through `VECTOR`; `dbg_init` seeds the saved bank state with the run
premise's, as the session ends anyway (`end_debug_body`), and writes
the CSE map into the KERNAL's map record ([debugger.md § dbg_init](debugger.md#dbg_init));
`io_init` reads the geometry, and `restore_colors` is the display's
m65 body ([platform_layer.md § Display](../platform_layer.md#display)).

### end_debug_body
**In:** none
**Out:** the debug session is gone: `unpatch_all` (every patched
breakpoint's byte restored); `dbg_reason`, `run_user_pending`,
`in_userland`, `stop_cooldown`, `last_cmd`, `cold_preview_done` = 0;
`reg_sp = STACK_TOP`; `dbg_bp_hit = $FF`; then `repl.s::step_cleanup`
(`step_state` / `step_remaining` = 0, step slots zeroed, a breakpoint
a step disabled enabled again).  Editor state and the breakpoint
table are kept.
**Clobbers:** A, X, Y, `rp_ptr`; on m65 also Z (`unpatch_all`'s far accesses).

Callers: `cse_recover`, `cse_end_debug`, `repl.s`'s `R`, and on m65 `take_break_off` (`;!stk 0`, `;!map`).

### refresh_body
**In:** none
**Out:** `state = ST_REPL`; `$01 = $36` and `kernal_out = 0` (an NMI
can land inside a bank-out window, e.g. RUN/STOP+RESTORE during `a`,
which abandons the assembly); `run_user_pending = 0` — a command that
had set it in the cycles before `run_line`'s dispatch read it is
dropped with the rest of the interrupted work, so the next
`main_loop_top` pass cannot take the flag for a return from userland
and print a phantom break panel (the flag's micro-race, closed
2026-11-29; the user types the command again); on m65 `esc_armed = 0` (an ESC before
RUN/STOP+RESTORE arms nothing after it), `expr_reset` (expr.md: the
abandoned assembly's `expr_bank` and an evaluation's 32-bit opt-in
cleared) and CSE's `SYSFLAGS` (`io_cse_keys`: CSE's keys whatever a
run left — the window between `_rtu_body`'s write of the program's
`SYSFLAGS` and `PLAT_TO_USER`'s hold is a transition, where a kernel
NMI is ignored, and `cse_recover` comes here too); `reset_screen`; cursor at the last row (`LAST_ROW`, c64
24), column 0, that row cleared.  Also `ed_prompt = 0` (a find or
go-to prompt does not outlive the editor's view —
[editor.md § Find and go-to](editor.md#find-and-go-to)) and
`fk_chain = 0` (a key chain ends,
[§ Layer 4](#layer-4-main_loop-event-loop)), `asm_abort`
([asm_src.md](asm_src.md#asm_set_cpu--asm_abort): an abandoned `a`'s
`.cpu` does not reach the REPL) and `disk_abort`
([disk.md](disk.md#disk_abort)): an interrupted `l`, `s` or `$` leaves
no channel or file open.
**Clobbers:** A, X, Y.
Order: `state`, `$01`, `kernal_out`, `run_user_pending`, `ed_prompt`, `fk_chain` (m65:
`esc_armed`, `expr_reset`, `io_cse_keys`), `asm_abort`, `disk_abort`,
`reset_screen`, the prompt row.

Callers: `cse_recover`, `cse_refresh`.

**On m65:** `BANK_KERNEL` is empty and `kernal_out` means nothing
([platform_layer.md § Banking](../platform_layer.md#banking)): a
kernel-mode NMI finds the CSE map and the kernel's CPU port, because
the stub captures and switches nothing for it, and a session's saved
bank state is kept.  `reset_screen` and the prompt row are the
display's.

### main_loop_top
**In:** any SP the caller set (§ Longjmp SP convention).
**Out:** does not return — `cli`, then: `warm_cont` set → consume
it and replay `line_buf` as RETURN runs it (`run_line`, § Layer 4:
`exec_line`, the dispatch of its `run_user_pending`, else
`show_prompt`), then the loop; otherwise `post_run_cleanup` if
`run_user_pending` is nonzero — the pass is the return from userland
a `j`/`g`/`c`/`t`/`o` started (the `;!stk` warning, the step's end,
the break panel), and the flag is consumed — `show_prompt`, and the
loop: `jsr main_loop` again and again, one key an iteration;
`main_loop` leaves for `cse_exit_to_basic` first thing when
`state = ST_STOP`.  A pass with the flag clear — `cse_refresh`,
`cse_recover`, `cse_end_debug`, `_main` — shows the prompt alone:
a live session's `dbg_reason` is not a reason to print its panel
again (a redraw is not a break; `r` shows where the program stopped).
**Clobbers:** everything.

Reached from `_main`, `handler_finalize`, `cse_recover`,
`cse_end_debug`, (falling through) `cse_refresh` and on m65
`take_break_off`.

**State** — **BSS (1 byte; none on m65):** the m65 build has no
`_irq_saved_a`; its `vec_buf` is zp.s's (main.s keeps no mutable byte in
CODE — [memory_design.md](../memory_design.md): no self-modifying
code).  The warmstart SP is the constant `STACK_TOP`, the SP cold
init enters the REPL with.

| Variable | Exported | Purpose |
|---|---|---|
| `_irq_saved_a` | no | (c64 only) A while `cse_brk_handler_early` / `bank_out_stub` work. |

main.s's other cells are zp.s's ([zp.md](zp.md)): on c64 ZP, in
the holes the layout held for them (`$0F`, `$13`, `$2C`, `$36`), on
m65 zp.s's BSS — `esc_armed` alone in CSE's base page.

| Cell | c64 | Purpose |
|---|---|---|
| `warm_guard` | `$0F` | `cse_recover` re-entry guard; 0 from cold init (`_main` step 2, as all of CSE's ZP). |
| `stop_cooldown` | `$13` | RUN/STOP edge filter (§ Keyboard), also set by repl.s's `hygiene_after_userland`; 0 from cold init (`_main` step 2, as all of CSE's ZP). |
| `main_key` | `$2C` | the key `main_loop` is dispatching. |
| `run_user_pending` | `$36` | `MODE_NONE` (0) / `MODE_JUMP` (1) / `MODE_RESUME` (2), from `src/run_state.inc`: set by repl.s's `j`/`g`/`c`/`t`/`o`, dispatched by `main_loop` after `exec_line` returns; 0 from `reset_globals`. |
| `esc_armed` | — | (m65 only, base page) the REPL's last key was ESC: a following 4, 5 or 8 switches the screen mode. |

`fk_chain` — the key chain's next key, its offset into `fk_keys`
+ 1 (0 = no chain; § Layer 4) — is zp.s's: c64 ZP `$7D`, m65 zp.s's
BSS ([zp.md](zp.md)).  The F-key sets it, the feed advances it and
clears it at the chain's 0; `refresh_body`, `log_open` (an error row)
and `query_user` (a "no") clear it.

`COLD_ZP` (`$EF00`, 127 B under the KERNAL) holds the `$01–$7F`
snapshot taken at cold init for `cse_exit_to_basic`.

The cross-module flags main.s reads and writes (`state`,
`in_userland`, `warm_cont`, `kernal_out`, `dbg_reason`, `cur_device`)
live in `zp.s`; their meaning and writers are
[zp.md § Cross-module flags](zp.md#cross-module-flags).  `in_userland`
is zp.s's BSS on c64, imported with `.import` and read absolutely:
both handlers read it while the user's zero page is still live
([zp.md § What the handlers read](zp.md#what-the-handlers-read-c64));
on m65 it is a base-page cell (`.importzp`).
The `dbg_reason` values come from `src/dbg_reason.inc`
([debugger.md § `dbg_reason` enum](debugger.md#dbg_reason-enum)).

**Depends on:** repl, editor, gap_buffer, debugger, breakpoints,
asm_line (`reg_p`, `reg_sp`), asm_src (`asm_set_cpu`, `asm_abort`), screen, cse_io, symtab, log, mem,
disk (`disk_abort`), strings, zp; on m65 expr (`expr_reset`) and help (`help_popup`)

## Design

### Four-layer architecture

#### Layer 1: `_main` (cold init, one-time setup)

Runs once after `loader.s` jumps to `_main`.  Sequence is
ordered by dependency: each step's prerequisites are satisfied
by earlier steps, with no hidden cross-subsystem reach-ins.

1. **Keyboard / charset-switch setup.**  `KEY_REPEAT` = $80 (every
   key repeats; with bit 7 set the KERNAL ignores bit 6); `$0291` =
   $80 (disable C= + SHIFT charset toggle).
2. **Save $01-$7F to `COLD_ZP`** (RAM under the KERNAL) so
   `cse_exit_to_basic` can restore BASIC's ZP and CPU port; then
   `$02–$7F` = 0 — CSE's ZP held BASIC's bytes (CHRGET's code at
   `$73–$8A`, the FP work area), and every cell starts at 0 as BSS
   does (the m65 loader clears CSE's base page the same way).
3. **Unmap BASIC ROM** (`$01 &= ~1` → $36).  CSE owns $A000-$BFFF
   from this point.
4. **`setup_interrupts`** — patch all four vectors.  Must happen
   before any bank-out so the KERNAL-out entries are reachable.
5. **`bp_init` + `dbg_init`** — zero the breakpoint table (cold
   init only: `hw_reinit_body` runs `dbg_init` alone, so breakpoints
   survive `cse_recover`), zero the step state and `reg_*`, seed the
   CPU-port bytes of the ZP exchange buffer
   ([debugger.md § dbg_init](debugger.md#dbg_init)).
6. **`sym_clear`** — empty the symbol table.  Strictly precedes
   step 8, the first `sym_define` caller (§ Caveats).
7. **`ed_ensure_init`** — first-time gap-buffer init, which sets
   `buf_base` ([gap_buffer.md](gap_buffer.md)).  A leaf: no symbol
   table contact.
8. **`define_ws_syms`** — register `workstart` and `workend`
   (`clip_base - 1`, so after step 7).
9. **CPU-mode default** — `asm_set_cpu(DEFAULT_CPU)`: `asm_cpu` and the
   REPL's CPU that `asm_abort` restores (asm_src.md).
10. **Free-ZP fill** — absent on c64: CSE's ZP is full
    (`__ZP_LAST__` = `ZP_FILL_END` = `$80`, asserted at link time), so
    there is nothing to fill and the user's `$80` is never written.
11. **Workspace fill** — `$00` from `$0800` up to the page of
    `cse_start`, by pages (this also wipes the BASIC stub and the
    loader).
12. **I/O + screen** — `io_init`, `theme_init`, `reset_screen`,
    `set_charset` (the lower/upper-case set, as in `hw_reinit_body`).
13. **Global state** — `reset_globals` (as in `hw_reinit_body`).
14. **Splash** — version line, `cmd_info` in splash mode (its rows:
    [repl.md § Splash screen](repl.md#splash-screen)), manual line,
    cursor to the prompt row (`prompt_row`, `refresh_body`'s tail).
15. **`jmp main_loop_top`** — enter the REPL, SP = `STACK_TOP`.  The
    screen is not cleared again, so the splash stays; the prompt is
    drawn by `main_loop_top`'s `show_prompt`.

**On m65** the steps differ as follows; the others run as they are.

| Step | m65 |
|---|---|
| 1 | `EOM` first (`stub_cold`'s `MAP` hold ended), then `io_cse_keys`: `SYSFLAGS` bits 5 and 7 (function keys raw, Mega+Shift locked); key repeat is the hardware's, no setting |
| 2 | absent: quitting is a Hypervisor reset, so BASIC's ZP is never restored and `COLD_ZP` does not exist |
| 3 | absent: no BASIC ROM to unmap — the CSE map is in place since `stub_cold` |
| 4 | `setup_interrupts`' m65 body (Interface above) |
| 5 | `dbg_init` without the CPU-port seeds: there is no ZP exchange ([mem.md § ZP swap on m65](mem.md#zp-swap-on-m65)) |
| 10 | `$FF` over the free part of CSE's base page, from `cse_zp_end` up to the stub (`ZP_FILL_END` = `<STUB_BASE`), compared before each store (a full page writes nothing); base page 0, the user's, is not touched |
| 11 | `$00` over the program region (`PROG_LO`–`PROG_HI`) by one DMA fill job (this wipes the PRG image and the loader, as on the C64) |
| 12 | `io_init` reads the geometry (`io_geometry`); `reset_screen` is screen.s's m65 body ([screen.md](screen.md)); `set_charset` (screen.s's, `vic_reset`'s tail) sends `$0E` through `BSOUT` |
| 13 | `reset_globals` sets `cur_addr` to `workstart` (`$2000`): `$0800` is the screen |
| 14 | the splash from row height − 13 (an empty row above the prompt, as on c64), `cmd_info`'s m65 free rows ([repl.md § Splash screen](repl.md#splash-screen)), the prompt on the last row |

The order is load-bearing.  `_main` must reach `main_loop_top`
without `cse_brk_handler` or `cse_recover` ever being entered —
see [testing.md § Principles (Cold-init terminal-state
assertion)](../testing.md#principles).  No user code runs during cold
init: the first transition to userland is the user's first
`j`/`g`/`c`/`t`/`o`.

#### Layer 2: `setup_interrupts`

See Interface above.  The vectors stay pointed at CSE for the
program's lifetime; only `cse_exit_to_basic` undoes them (c64: the
page-3 pair, by KERNAL RESTOR; m65: the Hypervisor reset).

#### Layer 3: Reason-named warmstart entry points

Three entry points, each named after **why** control arrived (the
triggering event), not what it does:

| Entry point | Reason | Reached from |
|-------------|--------|--------------|
| `cse_recover` | CSE internal fault (BRK in kernel code) | `cse_brk_handler` with `in_userland` bit 7 clear |
| `cse_end_debug` | the user chose to end the debug session | `a`, `j`/`g` gates (`warm_cont = 1`, replay) |
| `cse_refresh` | the user asked for the view back | NMI in kernel mode; m65 ESC 4 / 5 / 8; `R` |

They compose the three body subroutines (Interface above):

```
cse_recover:     lda warm_guard / bne → PLAT_COLD_START
                 inc warm_guard
                 ldx #STACK_TOP / txs
                 jsr hw_reinit_body
                 jsr end_debug_body
                 jsr refresh_body
                 dec warm_guard
                 beq main_loop_top     ; (always: 1 → 0)

cse_end_debug:   ldx #STACK_TOP / txs
                 jsr end_debug_body
                 jmp main_loop_top

cse_refresh:     ldx reg_sp / txs
                 jsr refresh_body
                 ; falls through
main_loop_top:   ...
```

`cse_recover` and `cse_end_debug` end any debug session and reset SP
to `STACK_TOP` ([platform_layer.md § Stack](../platform_layer.md#stack)).
`cse_refresh` keeps the session, so it resets SP to `reg_sp`: the
user's stack above it (the `brk_stub` sentinel and whatever the
program pushed) stays intact under the kernel's own calls, and
`c`/`t`/`o` resume correctly after RUN/STOP+RESTORE at the
prompt.  With no session `reg_sp` is `STACK_TOP`.  The next
`main_loop_top` pass shows the prompt alone — not the break panel
again: `run_user_pending` is clear, the session is kept and `r` shows
its registers (§ main_loop_top).

`cse_recover` also resets the REPL globals (`reset_globals`:
`cur_addr`, `block_size`, `cur_device`) and the step state; the
breakpoint table survives, with `end_debug_body` unpatching any
breakpoint that was patched at the fault.  The invariants every
entry point keeps (editor state, breakpoint table) are
[memory_design.md § Warmstart entry points](../memory_design.md#warmstart-entry-points)'s.

#### Layer 4: `main_loop` (event loop)

`main_loop_top` (Interface above) is the loop's entry after any
non-local transfer; `main_loop` is one iteration of it, called: a key
(or a key chain's) dispatched to its handler, which returns — most by
a tail call (`jmp enter_editor`, `jmp ed_handle_key`, `jmp io_sync`,
…), so every key's handler runs one return address (2 bytes) below
the loop's SP.  RETURN runs `read_line`, then `run_line`: `exec_line`
with `run_user_pending = 0` first; after `exec_line` returns:

- `run_user_pending` ≠ 0 → `jmp run_user` with it in A: `MODE_JUMP`
  a fresh start (the `brk_stub` sentinel is pushed), `MODE_RESUME` a
  resume (the iteration's return address is dropped with the rest of
  the kernel's frames: `run_user` switches SP to `reg_sp`);
- otherwise `show_prompt`, and back to the loop for the next key.

**The key chain.**  F1 and F2 (§ Keyboard) type
their commands: the key sets `fk_chain` to its chain in `fk_keys`
(RODATA, each chain ended by 0), leaves the editor if it is open,
and starts a fresh prompt on the cursor row (`show_prompt`,
`io_clear_eol`).  While `fk_chain` ≠ 0, `main_loop` takes its next
key from `fk_keys` instead of the keyboard (no cursor, no wait) and
dispatches it as a typed one — `a`, RETURN, cursor up, … — so each
command runs as by hand.  At the chain's 0 it clears `fk_chain` and
reads the keyboard again.

| Key | `fk_keys` | Runs |
|-----|-----------|------|
| F1 | `a` RETURN `g` RETURN | assemble, then run at `main` |
| F2 | `a` RETURN UP RETURN `s` RETURN `g` RETURN | assemble; the save line that `a` printed right above the prompt (the binary, [repl.md § Project-name and filename semantics](repl.md#project-name-and-filename-semantics-l-and-s), *Auto-generated save line*); `s` (the source); run at `main` |

A chain ends early — `fk_chain = 0`, the remaining keys dropped — at
any error row (`log_open` with `LOG_ERR`: an assembly error, a
save's `;?fail`, …; [log.md](log.md#log_open)), at a "no" to a
question (`query_user`, [repl.md](repl.md#gating-pattern)), and in
`refresh_body` (RUN/STOP+RESTORE, a CSE fault).  A warning row
(`;!`) does not end it.  `cse_end_debug` keeps it: when `a`'s gate
asks to end a debug session and the answer is "y", the replayed `a`
is followed by the chain's next keys.  `g`'s RETURN is the last key:
the program runs; on its return the feed finds the 0.  Keys typed
during a chain wait in the keyboard buffer.

Commands never RTI from inside a `jsr` frame: they stage state, set
`run_user_pending` and return; the transfer happens at this top
level.  Control comes back from userland only through the BRK/NMI
handlers.

**Continuation flag (`warm_cont`).**  Set by a gate
([repl.md § Gating pattern](repl.md#gating-pattern)) before it jumps
to `cse_end_debug`; consumed at the next `main_loop_top` pass, which
replays `line_buf` through `run_line`, as RETURN does (`line_buf`
survives every warmstart body, so the replayed command has the
arguments the user typed); `run_line` dispatches the replayed
command's `run_user_pending` itself.  The replay must not fall back
to `main_loop_top` with `run_user_pending` set: that pass would read
it as "just returned from userland" and show a break panel for a run
that never happened.

### Longjmp SP convention

`main_loop` never resets SP; each entry to `main_loop_top` sets it
once and the loop's own stack use is balanced (each iteration a `jsr`
that returns):

| Entry | SP |
|---|---|
| `_main` | `STACK_TOP` (loader's reset; balanced `jsr`s) |
| `handler_finalize` (end of every userland break) | `reg_sp` — the user's SP at the break |
| `cse_refresh` | `reg_sp` (`STACK_TOP` without a session) |
| `cse_recover` | `STACK_TOP` |
| `cse_end_debug` | `STACK_TOP` |
| `take_break_off` (m65: a break that ends the session) | `STACK_TOP` |

The kernel runs on the user's stack page below `reg_sp`, so the
user's frames — the `brk_stub` sentinel among them — survive a break
and a later resume.  The stack contract itself (headroom, user
budget) is [memory_design.md § Stack contract](../memory_design.md#stack-contract)
and [userland_contract.md § 4](../userland_contract.md#4-stack-contract).

### BRK dispatch

`cse_brk_handler` starts with `cld`: user code may break with the
decimal flag set (NMOS interrupts do not clear D), and every
`adc`/`sbc` in the handler and the kernel after it (`reg_sp`,
`brk_pc − 2`, the REPL's arithmetic) must run in binary.  The user's
D stays in `reg_p` and is restored by the next resume.

Then:

1. `in_userland` bit 7 clear (`bit` / `bmi`: 0, or `$40`, a
   transition — both handlers' entries to `handler_finalize`, on c64
   also `_rtu_body` — in which no user code runs) → kernel fault → `jmp
   cse_recover`.
2. `in_userland := $40`; `save_userland_state` (debugger.s: `reg_*`
   — on c64 `reg_p`'s bit 5 cleared; on m65 bit 5 is `E`, kept —
   `brk_pc`, `reg_sp`, `dbg_bp_hit = $FF`, ZP swap); `brk_pc -= 2`;
   `dbg_reason = DBG_BRK`.
3. `brk_pc == brk_stub` → the user's top-level RTS popped the
   sentinel: `brk_pc := cur_addr`, `dbg_reason = DBG_RTS`,
   `handler_finalize`.  This is the only site that sets `DBG_RTS`.
4. `dbg_bp_hit := dbg_bp_find(brk_pc)` (the slot, `$FF` on a miss);
   a hit → `handler_finalize`.
5. Stepping (`step_state ≠ 0`), `step_remaining ≠ 0` and `brk_pc`
   equals step slot 8 or 9 (m65: `dbg_step_find`, the break's
   physical byte against the step slots') → chain: `unpatch_all`,
   `step_next_pc`, `step_targets_check` (a target out of range ends
   the chain: `step_state` bit 7 set for the panel's `;!range`,
   `handler_finalize`, the session kept), `arm_step_bp`,
   `step_remaining -= 1` (16-bit), `jmp restore_userland_state`
   ([debugger.md § Single-step](debugger.md#single-step)).
6. Otherwise (last step landed, or an unplanned user BRK) →
   `handler_finalize`.

`handler_finalize`: `unpatch_all`, `hygiene_after_userland` (repl.s:
VIC, colours, SID gates, `$CC`, keyboard buffer, KERNAL screen state),
then `in_userland := 0` — the transition ends here, at the `txs`: an
NMI from the handler's entry to this store is ignored, so a kernel
refresh never finds a breakpoint still patched or the hygiene undone —
SP := `reg_sp`, `jmp main_loop_top`.  Hygiene runs before the `txs`
so its `jsr`s cannot overwrite the user's stack above `reg_sp`, and
it runs here, on every return from user code, before `main_loop_top`'s
`post_run_cleanup`.

**On m65** the sequence is the same; the differences are below it:
A path that leaves without the capture — a kernel fault, a kernel-mode
NMI, a transition's NMI — first ends the stub's `MAP` hold with `EOM`;
the stub has already restored the CSE map and `B = CSE_BP`;
step 2's `save_userland_state` is reached through `take_break`
(`see`; the stack page checked before it, § cse_brk_handler), all of it inside
the `MAP` hold the stub opened, which `bank_state_swap`'s `EOM` ends
(platform_layer.md § User transitions, *The entry hold*);
`save_userland_state` also captures `reg_z` and `reg_b` and swaps
nothing; `brk_stub` is the stub's address in `0.1FA0–0.1FFF`; the
chain's `restore_userland_state` ends in `PLAT_TO_USER`.  The user's
bank state — map, CPU port, `$D030`, `SYSFLAGS`, the KERNAL's map
record, the display's selection, the vectors — is captured at the
break and
installed again by the resume
([platform_layer.md § User transitions](../platform_layer.md#user-transitions)),
so a break inside a program's own mapping resumes inside it.

The handler never peeks opcodes; the panel's tag follows from
`dbg_reason` alone ([debugger.md § Break panel](debugger.md#break-panel)).

### NMI dispatch

**RESTORE alone does nothing — in kernel mode and while a program
runs.**  It is easy to hit by accident.  Both paths below need
RUN/STOP held, read from the keyboard itself at the NMI — not from
the IRQ's `$91` shadow, which a program running with interrupts off
leaves stale (the C64 KERNAL's own NMI handler scans the STOP key the
same way).  c64: `cse_nmi_handler` starts with `cld`, pushes A, X, Y
(the $FF48 BRK shape), shows the I/O (a `$34` batch hides it), reads
the STOP key on CIA1 (`$DC00` = `$7F`, `$DC01` bit 7 clear while STOP
is down; `$DC00` and `$01` restored), and without STOP pulls Y, X, A
and returns with `rti`.  m65: the STOP key is read through the
KERNAL's `SCANSTOPKEY` (as `main_loop` reads it: CIA1 port B in the
column the KERNAL leaves selected, `$DC00` = `$7F`) at the resident
stub's entry (`stub_nmi`), for every NMI, before the `in_userland`
test and before anything is captured: B is 0 there and the KERNAL
mapped, as every break requires; without STOP the stub branches to
`stub_back`, `stub_user`'s tail, which pulls the KERNAL's B, Z, Y, X,
A and returns with `rti` — nothing of the program's state is touched,
no Hypervisor trap is made.  The handler is reached only with STOP
held at that read; it does not read the key again.  The handler
cannot tell RESTORE from an NMI a program's own handler passed on:
with RUN/STOP held, a passed-on CIA2 timer NMI breaks as RESTORE
would (a MEGA65, 2026-11-29).  What a program must
leave in place for this —
and how its own NMI handler keeps it by chaining — is the userland
contract's ([§ 5.1](../userland_contract.md#51-nmi-vector-03180319-ram-fffa-ram-under-kernal-out),
[§ 5.4](../userland_contract.md#54-on-m65)).

With STOP held the handler tests `in_userland` with `bit`, which
puts bit 7 in N and bit 6 in V without touching A (the user's, still
unsaved).  Its values: `$80` userland (c64: `_rtu_body`'s last
instruction before the RTI; m65: inside `PLAT_TO_USER`'s hold), 0
kernel (`end_debug_body`, `handler_finalize`), and `$40`, a transition
(both handlers' entries to `handler_finalize`; also `_rtu_body` from
its entry — `patch_all`, c64 the zero-page swap, m65 the program's
`SYSFLAGS` — to its RTI, on m65 to `PLAT_TO_USER`'s hold:
userland_contract.md § 1):

- **Transition** (V set): as RESTORE alone — on c64 Y, X, A pulled,
  `rti`; on m65 `jmp stub_back`, the KERNAL's frame pulled — back into
  the transition, which completes.  The user presses again.  On m65
  this is the NMI the break's `MAP` hold delivers at its `EOM`
  (platform_layer.md § User transitions, *The entry hold*).
- **Userland** (RUN/STOP+RESTORE while user code runs): the stack
  already has the BRK shape, `in_userland := $40`,
  `save_userland_state` (on c64 `reg_p`'s bit 5 cleared, `dbg_bp_hit
  = $FF`), `reg_p &= $EF` (on m65 bit 5 is `E`, kept), `brk_pc`
  unchanged (an NMI stacks the exact PC), `dbg_reason = DBG_NMI`,
  `handler_finalize`.
- **Kernel** (RUN/STOP+RESTORE at the prompt, in the editor, or
  during a command): `jmp cse_refresh` — the interrupted kernel work
  is abandoned, the REPL is redrawn, a debug session is kept.

On m65 both paths start from the stub with the KERNAL's frame in
place, which already has the BRK shape (B, Z, Y, X, A above P), so
there is no A, X, Y push (`.ifdef PLATFORM_C64`); everything after
it is shared.

No SEI is needed on either path: the 6502 sets I as part of the NMI
sequence.  Both entries (KERNAL-in via $FE43 and $0318, KERNAL-out
via $FFFA) arrive with the same stack shape, so NMI needs no early
entry stub.

### IRQ early-entry bank-out

When an IRQ fires while the KERNAL is banked out (user code with
`$01 = $35`/`$34`/`$30`, or CSE's own bank-out windows), the CPU
reads the $FFFE RAM shadow and enters `cse_brk_handler_early` with
P, PCL, PCH stacked and A/X/Y live.

```
cse_brk_handler_early:
        pha / txa / pha         ; user A, X (X must be saved before tsx)
        tsx
        lda $0103,x / and #$10  ; B flag of the stacked P
        beq @to_irq_path
        tya / pha               ; B=1: complete the $FF48 shape
        jmp cse_brk_handler
@to_irq_path:
        pla / tax / pla         ; back to [P, PCL, PCH], A/X restored
@irq_path:
        sta _irq_saved_a
        lda $01 / pha           ; the interrupted $01
        lda #>bank_out_stub / pha
        lda #<bank_out_stub / pha
        php                     ; second RTI frame → bank_out_stub
        lda _irq_saved_a / pha / txa / pha / tya / pha   ; $FF48 shape
        lda #$36 / sta $01      ; KERNAL in
        jmp $EA31               ; KERNAL IRQ body

bank_out_stub:                  ; the IRQ body's RTI lands here
        sta _irq_saved_a
        pla / sta $01           ; the interrupted $01, exactly
        lda _irq_saved_a
        rti                     ; original frame → interrupted code
```

Stack handed to `$EA31` (top first): Y, X, A, P', `bank_out_stub`
(lo, hi), the interrupted `$01`, then the original P, PCL, PCH.  The
KERNAL IRQ body restores Y/X/A and RTIs into `bank_out_stub`, which
puts back the exact `$01` the interrupted code had — `$35` (KERNAL
out, I/O in) keeps its I/O — and RTIs the original frame.

### Exit path

`cse_exit_to_basic` (reached when `main_loop` finds `state =
ST_STOP`, set by `Q`):
`sei`; `$0291 = 0` (charset toggle allowed again) and `KEY_REPEAT`
(`$028A`) = 0 (the KERNAL's power-on default: only the cursor keys,
INST/DEL and space repeat; CINT does not reset it); KERNAL RESTOR
(`$FF8A`: the $0314–$0333 vectors back to the KERNAL's — the
$FFFA/$FFFE RAM shadows keep CSE's addresses but are not seen while
the KERNAL is mapped); KERNAL out to read `COLD_ZP`; `$02–$7F`
restored from it, then `$01`; `cli`; `$0800 = 0` (the byte before
BASIC's program start, so the program link chain is clean); CINT
(`$FF81`); `jmp ($A002)` (BASIC warm start).

**On m65:** `cse_exit_to_basic` writes the quit marker, `$51 $AE` at
`0.1EFD–0.1EFE` (`QUIT_HANDOFF`), then `hyppo_reset`
([platform_layer.md § Constants](../platform_layer.md#constants)):
the Hypervisor reloads the ROM banks CSE took and the KERNAL boots to
BASIC 65's READY prompt.  A reset boots the disk in drive 8 again;
the D81's boot stub finds the marker (bank 0 survives the reset),
clears it and ends, so a quit from the D81 stays in BASIC 65 instead
of starting CSE again ([build_system.md § The m65 builds](../build_system.md#the-m65-builds),
*Distribution*).  The loader clears the marker at every start
([loader.md § Design](loader.md#design)), so one left by a CSE started
some other way does not stop a later boot.  Nothing is restored by hand — no vectors,
no ZP, no CPU port.  What a user may expect afterwards is
[userland_contract.md § 3](../userland_contract.md#3-memory-regions)'s.

### Keyboard

`main_loop` reads keys with `io_getc` and dispatches by `state`.

#### Global keys (both modes)

| Key | Action |
|-----|--------|
| RUN/STOP | Toggle REPL ↔ editor (`enter_editor` / `leave_editor`).  In the editor with a prompt open (`ed_prompt` ≠ 0, [editor.md § Find and go-to](editor.md#find-and-go-to)) it goes to `ed_handle_key` instead, which ends the prompt; the editor stays.  Edge-filtered by `stop_cooldown`: a press sets it, and while it is set further STOPs are swallowed; the `@wait` poll clears it when the STOP key reads released (c64 the KERNAL's STOP shadow `$91`, m65 `SCANSTOPKEY`).  `hygiene_after_userland` sets it after an NMI break, so the STOP still held from RUN/STOP+RESTORE does not toggle. |
| HELP (m65) | `help_popup` ([help.md](help.md)): the cheat sheet in a bordered window over the screen, in the REPL and in the editor, after an armed ESC sequence has ended (the key ends it) and before the state dispatch.  When RUN/STOP closed the window (C = 1), `main_loop` sets `stop_cooldown`. |
| RUN/STOP+RESTORE | NMI — § NMI dispatch.  In userland: break into the debugger.  Otherwise `cse_refresh`, which always lands in the REPL (`state = ST_REPL`, the editor source kept), so the next keys are REPL keys, matching the screen. |
| RESTORE alone | Nothing — at the prompt, in the editor, during a command and while a program runs (§ NMI dispatch). |
| F1 ($85) | Assemble and run: the key chain `a` RETURN `g` RETURN (§ Layer 4); from the editor it first leaves it. |
| F2 ($89) | Assemble, save the binary and the source, run: `a`, the save line, `s`, `g` (§ Layer 4); from the editor it first leaves it. |
| F3 ($86) | Quote mode on / off: toggles `ed_quote` ([editor.md § Keystroke dispatch](editor.md#keystroke-dispatch)); in the editor the status bar is rebuilt (`ed_render_status`: its marker).  In the REPL silent — it types the graphics either way. |

With a prompt open in the editor (`ed_prompt` ≠
0) F1–F3 go to `ed_handle_key` like every key — the prompt refuses
them.  F4–F8 are not CSE's: the REPL writes them as any key, the
editor ignores them.  The codes are the same on both platforms
(the m65's from `tests/fixtures/m65_keys.json`).

#### REPL mode keys

| Key | Action |
|-----|--------|
| Printable characters | Written at the cursor (overwrite, `io_putc`).  Refused (audible blip) at the last column (col 39; m65 `LAST_COL`). |
| Cursor keys | Move within the screen, no wrap.  Refused (blip) at the screen edges. |
| RETURN | `read_line` the cursor row, `exec_line`, then the userland dispatch or `show_prompt` (§ Layer 4). |
| DEL | Backspace, shifting the rest of the row left.  Refused at col 0, or on an address prompt's row up to the column after the command character's: below col 6 on an `AAAA:cmd` row (`:` in col 4).  On m65 the prompt is found by its shape — hex digits and `.` from col 0, then `:` in cols 4–8 — so a flat `H.AAAA:cmd` row (`:` in col 6, up to col 8 for a three-digit bank) is kept whole too. |
| INS | Right-shift the row from the cursor, opening a space there (any column, 0 included); the character pushed into the last column (39; m65 `LAST_COL`) is dropped, that column stays blank.  Only the cursor row changes. |
| HOME | Cursor to the column after an address prompt's `:` on the cursor's row — col 5 on an `AAAA:` row (`:` in col 4; on m65 a flat `H.AAAA:` row's `:` in cols 4–8, the prompt found by its shape as DEL finds it — main.s's `prompt_col`), col 0 on a row without one. |
| TAB (m65) | Nothing: `$09` reaches the REPL untranslated and is not a printable character (in the editor it is a tab, [editor.md § Tab character](editor.md#tab-character)).  SHIFT+SPACE types `$A0`, a printable. |
| CLR (SHIFT+CLR/HOME) | The cursor's row becomes an empty prompt: `show_prompt` writes the prompt from col 0 — `AAAA:` of the current address, the one RETURN on an empty row uses; on m65 with the bank prefix ([repl.md § Banks](repl.md#banks-m65)) — and `io_clear_eol` blanks the rest of the row; the cursor rests after the `:`.  Only that row changes; a debug session is untouched.  The screen redraw is RUN/STOP+RESTORE's (`cse_refresh`, § NMI dispatch; on m65 also ESC 4 / 5 / 8's).  ESC (`$1B`; on the C64 CTRL+[) does not redraw: on the C64 it is typed as any other control code, on m65 it arms the mode switch (below). |
| ESC 4 / 5 / 8 (m65) | ESC only arms `esc_armed`, the screen kept; a `4`, `5` or `8` as the next key switches the mode (`screen_mode_set`: 40 × 25, 80 × 50, 80 × 25) and jumps to `cse_refresh` — the screen cleared, the prompt on the mode's last row.  Any other key ends the sequence and is handled as usual.  ESC is armed in the REPL only, so the editor never switches. |

#### Editor mode keys

Handled by `ed_handle_key`.  See [editor.md](editor.md).

## Caveats

- **Cold-init sequence prerequisite.**  `sym_clear` (step 6) must run
  before any code that can call `sym_define` — in `_main` that is
  `define_ws_syms` (step 8).  Before `sym_clear`, `_st_heap` is
  BSS-zero and a `sym_define` would copy its name through `$0000`,
  over the CPU port and CSE's ZP.  The same constraint applies to any
  caller added to cold init.
- `cse_brk_handler`'s longjmp to `main_loop_top` discards the
  kernel's frames below `reg_sp` that led to the userland transfer.
  By design: `run_user` / `restore_userland_state` are the
  last statement of a `main_loop` iteration's control flow — there is
  nothing to return to.
- An NMI in kernel mode abandons whatever CSE was doing (an assembly,
  a disk command, a scroll); `refresh_body` banks the KERNAL in and
  clears `kernal_out` so the redraw works from any bank-out window.
- None of the warmstart entry points call `leave_editor` or touch the
  editor's buffer — the source survives every warmstart.
