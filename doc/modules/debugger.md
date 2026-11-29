# debugger — Step State Machine + Kernel↔Userland Gates (L4)

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/debugger.s`](../../src/debugger.s) | implementation: `dbg_init`, the gate primitives, `brk_stub` (c64), the step-target computation and its state |
| [`src/dbg_reason.inc`](../../src/dbg_reason.inc) | the `dbg_reason` enum (`DBG_NONE`…`DBG_NMI`), the one definition, included by main.s and repl.s |
| [`tests/integration/test_kernel_transition.py`](../../tests/integration/test_kernel_transition.py) | test contract — tier I tests: cold init, kernel↔user transitions, step chains, the command matrix, the warm starts, the no-self-modifying-code guard ([main.md](main.md)) |
| [`tests/integration/test_step_rom.py`](../../tests/integration/test_step_rom.py) | test contract — tier I tests: step-into-ROM fallback (RAM, `$DFFF`, `$E000`) |
| [`tests/emulator/test_m65_break.py`](../../tests/emulator/test_m65_break.py) | test contract — tier X tests (xmega65): a user BRK's snapshot equals M65Emu's; a program's bank state survives a break and a resume; the machine state M65Emu does not model (a program in VIC bank 1, one with its IRQ handler in its region, one each in the VIC-III and VIC-II personality, its map in `um_map`) |
| [`tests/emulator/test_m65_step.py`](../../tests/emulator/test_m65_step.py) | test contract — tier X tests (xmega65, the newest ROM): a poked 45GS02 program (Q, far, a 16-bit `BRA`, `JMP ($30FF)`) stepped with `t`, each screen M65Emu's |
| [`tests/integration/test_m65_debugger.py`](../../tests/integration/test_m65_debugger.py) | test contract — tier I tests on the m65 PRG, on the newest ROM — the KERNAL's BRK and NMI entries and SYSFLAGS on each: `far_user` (each row's edges), the workspace bound, the line parser in bank 3, the user-ZP view, the transitions (an NMI at every instruction of a resume) and the bank state (with the KERNAL's map record), the machine state across a break (the I/O personality, the IRQ vector, the display's selection, the stack's page and `E`), the swapped cells as `m` and the step see them (`swap_image`), the 45GS02 step at `asm_cpu` 0 (§ Next-PC, On m65) |

Also in Tier X ([`tests/emulator/test_m65_flat.py`](../../tests/emulator/test_m65_flat.py), owned by repl.md): the banks session, the newest ROM: a bank-4 and a bank-0 breakpoint set and listed flat, a far start hits only bank 4's, both banks restored, each screen M65Emu's.

The debugger is the kernel's **userland gateway**: the two gate
primitives that move the machine between CSE and user code, the
`brk_stub` a user program's top-level RTS lands on, and the
computation of where a single step must stop.  Neighbouring parts of
the debugger live elsewhere and are documented by their owners:

| Part | Owner |
|---|---|
| Breakpoint table, patch/unpatch, `dbg_bp_*` | [breakpoints.md](breakpoints.md) |
| BRK/NMI/IRQ handlers, step chaining in the handler, warmstarts | [main.md](main.md) |
| User register shadows `reg_a/x/y/p/sp` | [asm_line.md](asm_line.md) |
| The commands' parsing and dispatch (`b c t o j g r`) | [repl.md](repl.md) |
| What user code may rely on (stack, vectors, banking) | [userland_contract.md](../userland_contract.md) |

This document owns the `dbg_reason` enum, the command × session
matrix, and the stepping machinery as a whole.

## Interface

### dbg_init
**In:** none
**Out:** the step-state block (`brk_pc`, `step_state`,
`step_remaining`, `step_next_lo`, `step_next_hi`, `_rtu_mode`; on m65 also `run_bank`) zeroed;
`reg_a`, `reg_x`, `reg_y` = 0, `reg_p` = 0 (m65 `$20`: `E` set);
`dbg_reason = DBG_NONE`; `reg_sp = STACK_TOP`; the CPU-port bytes of
the ZP exchange buffer seeded: `userland_zp_buf` `[$00] = $2F`,
`[$01] = $36` (c64; m65 § below).  The breakpoint table
is not touched.
**Clobbers:** A, X (m65: and Y, `seed_bank_state`'s)

Called by `_main` at cold init and by `hw_reinit_body`
(`cse_recover`).  The breakpoint table is zeroed only at cold init
(`bp_init`), so breakpoints survive `cse_recover`
([memory_design.md § Breakpoint invariant](../memory_design.md#breakpoint-invariant)).
The seed keeps the first exchange from writing `$00` into the DDR
([mem.md § CPU-port aware ZP exchange](mem.md#cpu-port-aware-zp-exchange)).

The block is swept as `STEP_STATE_SIZE` bytes from `brk_pc`, the size
taken from its labels (`_step_state_end − brk_pc`): 10 on c64, 11 on m65,
where `run_bank` is inside it.  The register shadows are one block in
asm_line.s's BSS (`reg_a x y sp p`, m65 also `z b`; link-time
`.assert`s), zeroed in one loop before `reg_sp` and the m65 `reg_p`
get their seeds.

**On m65:** `reg_z` and `reg_b` are zeroed with the others; the
saved bank state (`um_map`, the port in `userland_zp_buf`, `um_d030`,
`um_kmap`, `um_sysflags`) is seeded with the run premise's — the user
map, `$FF` / `$85`, `$64`, `um_kmap` the user map, `SYSFLAGS` 0 —
after `bank_state_swap` has written the CSE map into the KERNAL's map
record, which the cold start thus leaves CSE's
([platform_layer.md § User transitions](../platform_layer.md#user-transitions));
there is no ZP exchange.  `run_bank` is in the swept block, so
the seed is the plain premise's: a `cse_recover` after a far start
installs the user map, not the far start's.  The registers a fresh
start installs are the run premise's: `A X Y Z B` = 0, P = `$20`,
`E` = 1 — `RTI` does not load `E`, so `PLAT_TO_USER` installs it
(§ restore_userland_state;
[userland_contract.md § 3 On m65](../userland_contract.md#on-m65-memory-regions)).

### save_userland_state
**In:** reached by the handlers' `jsr take_break` (the same label on c64; on m65 `take_break` tail-calls this routine) with
the $FF48-shape frame above the return address: SP+3..SP+8 = Y, X,
A, P, PCL, PCH; live ZP is the user's.
**Out:** `reg_y`, `reg_x`, `reg_a`, `reg_p` (the stacked P; on c64
its bit 5, the transport bit, cleared) and `brk_pc` (raw stacked PC)
captured; `dbg_bp_hit` = `$FF` (no slot: the BRK handler's lookup
sets one); `reg_sp` = SP + 8 = the user's SP
before the interrupt; c64: `zp_exchange` — `userland_zp_buf` = the
user's ZP, live ZP = the kernel's, as the resume's exchange left it in
the buffer (`$00 = $2F`, `$01 = $36`).  The stack is only read.
**Clobbers:** A, X, Y (m65: and what `SYSFLAGS` clobbers, through
`bank_state_swap`)

Masking P's B bit (the NMI's) and the BRK `brk_pc − 2` are the
calling handler's job, because they differ by source
([main.md § BRK dispatch](main.md#brk-dispatch)); the c64's bit 5 is
cleared here for both.  Y, X, A are read by one loop (`reg_a x y` are
contiguous, asserted at `dbg_init`).

**On m65:** the frame is the KERNAL's, SP+3..SP+10 = B, Z, Y, X, A,
P, PCL, PCH; `reg_z` and `reg_b` are captured as well (P − 4, P − 5),
`reg_sp` = SP + 10, and nothing is swapped: base page 0 is the
user's throughout ([platform_layer.md § Base page](../platform_layer.md#base-page));
the bank state was captured before it ran (the stub, the handler);
the stub also knocked the I/O back to the VIC-IV personality, before
its Hypervisor trap ([mem.md § stub_brk / stub_nmi](mem.md#stub_brk--stub_nmi));
its m65 tail, `bank_state_swap`, swaps in this order (the bank
state's one telling; platform_layer.md names the set): in one loop,
byte by byte, the vectors `IIRQ`, `IBRK` and `INMI` (`um_vec`, the
cold start's from `vec_buf` in their place: the KERNAL's IRQ handler,
CSE's BRK and NMI entries) and, for the loop's last four bytes, the
KERNAL's map record `0.011C–011F` (`um_kmap`, the CSE map written in
its place); then `$D030` (`um_d030`, the premise's `$64` in its
place); the display's selection — `$D020`, `$D021`, `$D070`
(`um_vic`) — before the hygiene's `vic_reset` and `theme_apply`
write CSE's; then `EOM`, which ends the hold the stub's `MAP`s opened
(platform_layer.md § User transitions, *The entry hold*); last the
program's `SYSFLAGS` (`um_sysflags`), a KERNAL call that could not run
inside the hold
([platform_layer.md § User transitions](../platform_layer.md#user-transitions)).
Every offset derives from `FRAME_DEPTH`.

### run_user
On c64 `run_user`, `restore_userland_state` (`_rtu_body`),
`save_userland_state` and `brk_stub` are in the `BORDER` segment
below `$A000`: they run while the program's `$01` is live
([build_system.md § Main build pipeline](../build_system.md#main-build-pipeline)).
**In:** A = the run mode (run_state.inc): `MODE_JUMP` a fresh start,
`MODE_RESUME` a resume; `brk_pc`, `reg_a/x/y/p`, `reg_sp` = the state
to install; live ZP is the kernel's.
**Out:** does not return — the transition of § restore_userland_state;
with `MODE_JUMP` it also pushes the `brk_stub − 1` sentinel (hi, lo)
at `reg_sp`, so the user program's top-level RTS lands on `brk_stub`.
**Clobbers:** everything (control passes to user code).

The gate's one door: main.s's `run_line` jumps here with
`run_user_pending` in A once `exec_line` has returned — `MODE_JUMP`
for `j`, `g` and the first `t`/`o`/`c` after a cold preview,
`MODE_RESUME` for `c`, `t`, `o` in a session.

**m65:** `seed_bank_state` (which every fresh
start runs) seeds the run premise's bank state and then, when
`run_bank` (debugger.s BSS) is nonzero, the **far start's** map:
`MAP`'s X = `$E0` with `run_bank` in its low nibble (`$2000–$7FFF` →
`run_bank.2000`), the same X in the KERNAL's map record image
(`um_kmap`), the rest as the premise — what `JSRFAR` installs for the
call (book I-31; recorded for banks 1, 4 and 5,
`test_m65_map_record.py`).  The REPL sets `run_bank` for every fresh
start it begins: the bank of a flat start address, 0 for a CPU one
([repl.md § Far starts](repl.md#far-starts)).

### seed_bank_state (m65)
**In:** `run_bank`
**Out:** `bank_state_swap` has written CSE's map record and `$D030`
(as at a break); then the saved bank state = the run premise's —
`um_map` the user map, the port image `$FF` / `$85`, `um_d030` = `$64`,
`um_kmap` the user map, `um_sysflags` 0 — and, when `run_bank` ≠ 0,
the far start's `MAP` X in `um_map` and `um_kmap` (§ run_user).
`um_vec` and `um_vic` keep what `bank_state_swap` captured: the
cold start's vectors (CSE has the machine), the screen's border and
background (CSE's theme) and `$D070` = `$FF` (every return's
`vic_reset`) — what `RUN` would leave.
**Clobbers:** A, X, Y (and what the KERNAL's `SYSFLAGS` call clobbers)

Callers: `dbg_init` (falls into it), `run_user` (`MODE_JUMP`), on m65 `main.s::take_break_off` (the `;!stk 0` / `;!map` session end, through `seed_bank_state`), and
`repl.s::cmd_step` for a cold preview (exported).

### restore_userland_state
`run_user`'s resume entry: A := `MODE_RESUME`, into `run_user`.  The
handler's step chain (main.s) enters here.
**In:** as `run_user`, without A.
**Out:** does not return.  In order (`_rtu_body`, after `run_user`
has kept the mode in `_rtu_mode` and, on m65 for `MODE_JUMP`, run
`seed_bank_state`):
1. c64: `sei` (a resume runs with interrupts off until the `rti`
   loads the program's P: an IRQ handler of the program's could
   otherwise run — and hit a breakpoint — on a half-made transition;
   the step chain arrives with I set already); on both `in_userland :=
   $40` (the transition: an NMI is ignored until step 7's `asl`, on m65
   until its hold, main.md § NMI dispatch); `patch_all` — `$00` into
   every enabled breakpoint and step slot.
2. c64: `zp_exchange` — live ZP becomes the user's, the kernel's
   waits in `userland_zp_buf` for the next break.
3. SP := `reg_sp`.
4. (`MODE_JUMP` only) push the sentinel.
5. Push PCH, PCL (from `brk_pc`), P (`reg_p`).
6. `in_userland := $80` (bit 7, for `cse_nmi_handler`'s `bit`/`bmi`):
   on c64 inside step 7, on m65 inside step 7 once its `MAP` holds the
   NMI off.
7. `PLAT_TO_USER`: on c64 X, Y, A from `reg_*`, then `asl in_userland`
   (`$40` → `$80`, A kept), `rti` — an NMI at any instruction before
   the `asl` is ignored, one at the `rti` breaks with a whole user
   state (A, X, Y loaded, the user's ZP live) and `brk_pc` at the
   `rti`, from which `c` enters the program; on m65
   `reg_a`, `reg_x`, `reg_y`, `reg_z`, `reg_b` pushed and `jmp
   stub_user`, which installs the user's map and restores them;
   before it, inside its `MAP` hold, `$D030`, the border, the
   background and `$D070` (`um_vic`), the CPU port, the
   KERNAL's map record (`um_kmap`) and `IIRQ`, `IBRK` and `INMI`
   (`um_vec`) are the user's again — the vectors inside the hold, so no IRQ finds
   the program's handler under CSE's map — and `E` is cleared (`cle`)
   when `reg_p`'s bit 5 is (`RTI` does not load it; CSE runs with it
   set)
   ([platform_layer.md § User transitions](../platform_layer.md#user-transitions)).

Step 2 and step 1's `sei` are c64 only (m65 swaps no zero page; its
hold defers the IRQ).  On m65, after step 1, the program's `SYSFLAGS`
goes back (`um_sysflags`): a KERNAL call, made before the hold and
inside the transition.
A fresh start (`MODE_JUMP`) first seeds the m65 bank state
(§ seed_bank_state), so every fresh start begins as a `RUN` does.

**Clobbers:** everything.

The resume door: `MODE_RESUME` (`c`, `t`, `o` in a session whose
sentinel is already on the user stack) and the handler's step chain.
A resume pushes no sentinel — the one from the session's fresh start
is still in place; pushing another would creep the stack by 2 bytes
per resume.  SP := `reg_sp` drops the `main_loop` iteration's return
address on the `run_line` path (SP is 2 below `reg_sp` there) and
corrects the chain path (SP was BRK-frame deep) or after `r s:XX`.

Both doors put the ZP swap and `patch_all` inside the primitive, so
every kernel → userland transition is the mirror image of the
handlers' `save_userland_state` + `unpatch_all`.

### brk_stub
**Address:** on c64 a `BORDER`-segment label of debugger.s, exported (imported by
main.s and repl.s); on m65 mem.s's, which debugger.s imports.

`BRK` followed by the signature byte `$42`.  On m65 it is part of
the resident stub at `0.1FA0–0.1FFF`, which the user map shows
([mem.md § brk_stub](mem.md#brk_stub)); `bp_range_check_step`
accepts it as on c64.  The user program's
top-level RTS pops the `brk_stub − 1` sentinel, lands here, and the
BRK fires; `cse_brk_handler` recognises `brk_pc = brk_stub`, sets
`dbg_reason = DBG_RTS` and `brk_pc := cur_addr` (the address the REPL
was at — the `j` target, or the last break's address).

### step_next_pc
**In:** `brk_pc` (the instruction about to run), `step_state`
(STEP_INTO / STEP_OVER); `reg_sp` (RTS/RTI), `userland_zp_buf`
(vectors in $00–$7F); on m65 also `reg_x` (JMP / JSR (abs,X)); on the
6510 and m65 builds `asm_cpu` (saved, set to the CPU that runs the
program — the 6510, the 45GS02 — for the disassembler, and restored).
**Out:** `step_next_lo` = where the step stops, `step_next_hi` = a
second stop for a branch under STEP_INTO; 0 = none (both 0 for BRK).
**Clobbers:** A, X, Y, `rp_ptr`, `rp_ptr2`; on the 6510
and m65 builds also what `dasm_insn` clobbers (the `_dasm_*` ZP,
`_dasm_in`, `dasm_buf`); on m65 also Z (`FAR_LDA`), `lens_ptr` and
`rp_tmp` (`peek_user` → `peek_far`)

The table is § Next-PC.  It reads the instruction and its vectors
at user addresses: `rp_ptr` and `rp_ptr2` are set with `FAR_USER`
([platform_layer.md § Far memory](../platform_layer.md#far-memory)),
a vector through `peek_user`, which takes its CPU address: on c64
`$00–$7F` from the image; on m65 CPU `$0000`/`$0001` from the captured
port, every other byte translated by itself (`far_user`, so a vector
across a block edge reads each byte through its own block, and a
vector in a block mapped onto `0.0000` reads RAM, not the port) and
through `swap_image` — a vector at a swapped cell (`JMP ($0314)`):
the program's, which the resume installs, not CSE's.  Callers: `repl.s::cmd_step` (first step)
and `cse_brk_handler` (each chained step).

### bank_state_swap (m65)
**In:** none.  **Out:** the bank state swapped — the program's into
`um_vec`, `um_kmap`, `um_d030`, `um_vic`, `um_sysflags`, CSE's in place
(§ save_userland_state has the order) — and the break's `MAP` hold
ended with `EOM`.  **Clobbers:** A, X, Y, and what `SYSFLAGS` clobbers.
Called by `save_userland_state` (its m65 tail, falling in) and
`seed_bank_state`; exported, no other module imports it.

### peek_far (m65)
**In:** `lens_ptr` = a CPU address (its low two bytes).
**Out:** A = the byte the program's CPU reads there: translated by
itself (`far_user`), through `swap_image` (a swapped cell: the
program's copy); `lens_ptr` the far pointer.  Y kept.
**Clobbers:** X, Z, `rp_tmp` (Y's keeping).

`peek_user`'s tail (it copies `rp_ptr` into `lens_ptr` and falls in)
and `repl.s::lens_peek`'s (the REPL's CPU lens, [repl.md § Banks](repl.md#banks-m65)).

### swap_image (m65)
**In:** X = a far pointer's base-page offset, translated by
`far_user` / `far_user_w` (its `lens_kind`).
**Out:** C=1 when the translated address — offset, bank and megabyte,
so a `MAP`ped alias counts as the cell it reaches — is a cell the bank
state swaps; the pointer then addresses that cell's copy: `FFD.3020`,
`FFD.3021`, `FFD.3070` (`um_vic`) and `FFD.3030` (`um_d030`);
`0.0314–0319` (`um_vec`) and `0.011C–011F` (`um_kmap`); else C=0 and
the pointer as it was.  The lens kind is not consulted: a flat address
never passes through `swap_image`.
**Clobbers:** A, Y.

The copies are this module's BSS (`um_vic`, `um_vec`, `um_kmap`) and
zp.s's `um_d030` in CSE's base page: the
REPL's CPU lens ([repl.md § Banks](repl.md#banks-m65), *The swapped
cells*) and `peek_user` read and write through it, so a break's
`m` shows the value the program had and an edit there is the value
the resume installs.  `$00` / `$01` are the lens's own redirect
(`userland_zp_buf`).  A table of five runs (RODATA, 35 bytes, seven
columns of five): the bank, the megabyte, the offset's high and low
byte, the length, the copy's address low and high.

### arm_step_bp
**In:** `step_next_lo`, `step_next_hi`
**Out:** `dbg_step_clear`, then step slot 8 = (`step_next_lo`,
saved 0, flags 1) if nonzero and slot 9 = (`step_next_hi`, saved 0,
flags 1) if nonzero.  Nothing is patched yet (`patch_all` does that
on the way out).  On m65 each slot holds the next PC's flat address
under the program's bank state (`step_bp_arm`,
[breakpoints.md § step_bp_arm (m65)](breakpoints.md#step_bp_arm-m65)).
**Clobbers:** A, X, Y; on m65 also `rp_ptr` (`step_bp_arm`)

Callers: as `step_next_pc`.

**State** — **BSS (10 bytes; 25 on m65):** the m65 adds `um_kmap`,
`um_sysflags`, `um_vic`, `um_vec` and `run_bank`.

| Variable | Size | Exported | Purpose |
|---|---|---|---|
| `brk_pc` | 2 | yes (main.s, repl.s) | PC of the last break = resume address (`r pc:`) |
| `step_state` | 1 | yes (main.s, repl.s) | `STEP_NONE` (0) / `STEP_INTO` (1, `t`) / `STEP_OVER` (2, `o`) |
| `step_remaining` | 2 | yes (main.s, repl.s) | steps left after the current one (16-bit) |
| `step_next_lo` | 2 | yes (repl.s) | `step_next_pc` result, first stop |
| `step_next_hi` | 2 | yes (repl.s) | `step_next_pc` result, second stop |
| `_rtu_mode` | 1 | no | per call: `run_user`'s A, `MODE_JUMP` or `MODE_RESUME`; its bit 0 (the sentinel) shifted out by `_rtu_body` |
| `um_kmap` | 4 (m65 only) | no (debug labels: tests) | the program's KERNAL map record `0.011C–011F` (its bank state) |
| `um_sysflags` | 1 (m65 only) | no (debug labels: tests) | the program's `SYSFLAGS` (its bank state) |
| `um_vic` | 3 (m65 only) | no (debug labels: tests) | the program's `$D020`, `$D021`, `$D070`, captured with the bank state |
| `um_vec` | 6 (m65 only) | no (debug labels: tests) | the program's `IIRQ`, `IBRK` and `INMI` (`0.0314–0319`), captured with the bank state |
| `run_bank` | 1 (m65 only) | yes (repl.s) | a fresh start's bank: 0 for a CPU start, else the far start's (1, 4 or 5); read by `seed_bank_state` (§ run_user); in the step-state block, so `dbg_init` zeroes it |

`dbg_reason` and `in_userland` are cross-module flags in `zp.s`
([zp.md § Cross-module flags](zp.md#cross-module-flags); on c64
`in_userland` is zp.s's BSS, written absolutely by `_rtu_body` after
`zp_exchange` has made the zero page the user's; on m65 its base page);
`dbg_reason`'s values are § `dbg_reason` enum.  `step_bp` (slots 8–9)
is breakpoints.s's; `reg_*` are asm_line.s's; `userland_zp_buf` is
mem.s's (c64; on m65 zp.s's base-page cells `$06–$07`).

**Depends on:** asm_line (`reg_a`, `reg_x`, `reg_y`, `reg_sp`,
`reg_p`; `reg_z`, `reg_b` on m65), mem (c64: `zp_exchange`,
`userland_zp_buf`; m65: `stub_user`, `brk_stub`, `far_user`),
breakpoints (`patch_all`, `step_bp`, `dbg_step_clear`, `dbg_bp_hit`;
`step_bp_arm` on m65), oplen_tbl (the 6502 build) or dasm (the 6510 and m65 builds:
`dasm_insn`, `_dasm_in`; `_dasm_pfx` on m65), zp (`rp_ptr`, `rp_ptr2`, `lens_ptr` and `rp_tmp` on m65,
`in_userland`, `dbg_reason`; `asm_cpu` but on the 6502 build; on m65
`userland_zp_buf`, `um_map`, `um_d030`, `vec_buf`); `.include`s `bp.inc`, and
`cpu_set.inc` but on the 6502 build (`ASM_CPU_6510`, `ASM_CPU_45GS02`)
and `run_state.inc` (`MODE_JUMP`, `MODE_RESUME`)

## Debug session

### `dbg_reason` enum

Defined once, in `src/dbg_reason.inc`, which main.s and repl.s
include (a test pins that no source defines the values itself).
Ordered by liveness:

```
DBG_NONE = 0    ; no session (never started, or ended)
DBG_RTS  = 1    ; session over but inspectable: the program's
                ;   top-level RTS reached brk_stub (clean exit)
DBG_BRK  = 2    ; resumable: breakpoint, step, cold preview, or a
                ;   BRK in user code
DBG_NMI  = 3    ; resumable: RUN/STOP+RESTORE while user code ran
```

**Ordering invariant:** `dbg_reason >= DBG_BRK` iff the session can
proceed via `c` or `t`/`o` — one compare:

```asm
lda dbg_reason
cmp #DBG_BRK
bcs @resumable       ; DBG_BRK or DBG_NMI
```

| Writer | Value |
|---|---|
| `dbg_init` (cold init, `cse_recover`) | `DBG_NONE` |
| `cse_brk_handler` | `DBG_BRK`; `DBG_RTS` at `brk_stub` (the only site) |
| `cse_nmi_handler` (userland) | `DBG_NMI` |
| `end_debug_body` | `DBG_NONE` |
| `t`/`o` cold preview | `DBG_BRK` |
| `a`, after an error-free assembly | `DBG_NONE` |

Every consumer — the break panel, the command gates,
`hygiene_after_userland` — reads `dbg_reason` alone;
no consumer re-classifies a break from `brk_pc` or from opcodes
(`brk_skip_user`'s opcode peek only decides whether to skip a user
BRK).

### `dbg_reason` × command matrix

| Command | `DBG_NONE` | `DBG_RTS` | `DBG_BRK` / `DBG_NMI` |
|---|---|---|---|
| `c` | `;?no ctx` | `;?no ctx` | resume |
| `t` / `o` | cold preview | `;?no ctx` | step |
| `j` / `g` | run | run | `;!debug`, `;!go? y/n` |
| `a` | assemble | assemble | `;!debug`, `;!asm? y/n` |
| `R` | `;!init? y/n` | `;!init? y/n` | `;!init? y/n` |
| `r`, `b`, `l`, `s`, all others | no debug gate | no debug gate | no debug gate |

- **Ask** (`j`/`g`, `a`): "y" sets `warm_cont = 1` and jumps to
  `cse_end_debug`, which ends the session and replays the typed line
  ([main.md § Layer 4](main.md#layer-4-main_loop-event-loop)); any
  other key cancels and nothing changes.
- **`R`**: on "y", `end_debug_body` (idempotent) then `cse_refresh`,
  whatever the session state.
- **`c`** after a cold preview is a fresh start (§ Cold preview).
- Commands without a debug gate may still have their own (`;!unsaved`
  for `k`, `Q` and a source `l`):
  [repl.md § Gating pattern](repl.md#gating-pattern).

### Break panel

Every return from user code ends in `post_run_cleanup` (repl.s),
which first warns `;!stk N` when the headroom below the user's SP is
below 64 (N = that headroom, decimal: `reg_sp` on c64, `reg_sp − $28`
on m65 — the bytes above the KERNAL's page-1 cells), ends a step
(`step_cleanup`), and prints the panel:

```
; brk 1 at $1010
r pc:1010 a:00 x:05 y:00 s:fb nv-Bdizc
1010:.  ee 20 d0  inc $d020
```

- **Tag row** — `; brk at $PC` (`DBG_BRK`), `; brk N at $PC` when a
  user breakpoint (slot N, 1-based) hit, `; nmi at $PC` (`DBG_NMI`),
  `; rts` (`DBG_RTS`, no address: `brk_pc` was replaced by
  `cur_addr`).
- **Register row** — `emit_reg`'s `r` line: `brk_pc`, `reg_a/x/y`,
  `reg_sp` as `s:`, `reg_p` as `nv-bdizc` with set flags in
  uppercase.  It re-executes as an `r` command (§ `r`).
- **Lookahead row** — the instruction at `brk_pc` (`emit_dot`),
  omitted for `DBG_RTS`.
- `cur_addr := brk_pc`, so the prompt shows the break address.

A cold preview prints the same rows under `; dbg at $PC`.  After a
step, the row above the panel keeps the instruction that just ran
(single steps only), so repeated RETURN leaves an audit trail:

```
1000:t
1000:.  a2 05     ldx #$05
; brk at $1002
r pc:1002 a:00 x:05 y:00 s:fd nv-Bdizc
1002:.  20 10 10  jsr $1010
```

`j`/`g`/`t`/`o` move to a fresh row (and drain the keyboard buffer)
before user code runs, so user output starts below the command
([userland_contract.md § 6](../userland_contract.md#6-kernal-as-terminal-affordance)).

## Single-step

`t` (into) and `o` (over) step one instruction, or N with `t N` /
`o N` (an expression; 16-bit; 0 or none means 1).  Iteration runs
**inside the BRK handler**: `main_loop` never loops over steps,
because every break longjmps back to `main_loop_top` and discards the
REPL's call chain.

**Seed (`repl.s::cmd_step`)**, in a resumable session:

1. `step_state := STEP_INTO / STEP_OVER`.
2. `o` only: skip a user BRK at `brk_pc` (`brk_skip_user`, § User BRK
   workflow).
3. Disable the breakpoint the session stopped at (`dbg_bp_hit`), so
   the step does not re-break on it at once.
4. `step_next_pc`.  Both results 0 (a BRK at `brk_pc` under `t`) →
   `post_run_cleanup` (panel again, no user code runs).
5. **Workspace gate:** every nonzero target must satisfy
   `$0800 ≤ addr < clip_base` on c64 (on m65 reach user memory, § `b`)
   or be `brk_stub`; else the step is
   undone (`step_cleanup`: `step_state`, step slots, the disabled
   breakpoint enabled again) and `;!range` is printed — the session
   is exactly as before.  The same gate (`step_targets_check`, shared
   with the handler's chain) runs before every chained step of
   `t N` / `o N`: a chained step that would leave the workspace ends
   the chain at the instruction it would have run (bit 7 of
   `step_state`), and `post_run_cleanup` prints the panel and
   `;!range`; the session is kept.
6. `arm_step_bp`; `step_remaining := N − 1`.
7. `run_user_pending := MODE_RESUME`, or `MODE_JUMP` right after a
   cold preview.

**Chain (`cse_brk_handler`, main.s):** a BRK at step slot 8 or 9
while `step_state ≠ 0` and `step_remaining ≠ 0` → `unpatch_all`,
`step_next_pc`, `arm_step_bp`, `step_remaining −= 1`,
`jmp restore_userland_state`.  A user breakpoint, an NMI, `brk_stub`
or an unplanned BRK ends the chain like any break; so does the step
BRK with `step_remaining = 0`.  The chain re-enters userland from the
handler with SP back at `reg_sp`, so `t 1000` uses no more stack than
`t 1`.

**End:** `post_run_cleanup` → `step_cleanup` (step state and slots
cleared, the disabled breakpoint enabled again) and the panel.
`end_debug_body` runs `step_cleanup` too, so ending a session never
leaves a disabled slot behind.

### Next-PC

| Instruction at `brk_pc` | `step_next_lo` | `step_next_hi` |
|---|---|---|
| linear | `PC + length`, the 6510's lengths whatever `asm_cpu` holds: on the 6510 build the disassembler's (`dasm_insn` at `asm_cpu` = 1), on the 6502 build `oplen_tbl` (its views list no illegal opcode) | — |
| conditional branch, `t` | taken target | `PC + 2` |
| conditional branch, `o` | `PC + 2` | — |
| `JMP abs` | operand | — |
| `JMP (ind)` | the vector at the operand; `JMP ($xxFF)` takes its high byte from `$xx00` (NMOS) | — |
| `JSR`, `t`, target below the ROM boundary | target (into the subroutine) | — |
| `JSR`, `o`, or target at or above the ROM boundary | `PC + 3` (over) | — |
| `RTS` | user stack `($0100 + reg_sp + 1)` + 1 | — |
| `RTI` | user stack PCL/PCH at `reg_sp + 2` / `+ 3` | — |
| `BRK` | — | — |

The two slots are alike: `step_targets_check` and `arm_step_bp`
treat them the same, so which one holds the taken target is the
code's convenience (the 3-byte branches put `PC + 3` in the first,
sharing the linear row's add).  One helper adds into either slot
(`@add_x`: `brk_pc` + n), one adds a branch's signed offset after it
(`@rel_x`), and `RTS` / `RTI` share one read of the stacked address;
`JMP abs`, `JMP (ind)` (and on m65 `JMP (abs,X)`) one read of the
operand word (`@word`).  On c64 a compare chain picks the five
control-flow opcodes; on m65 a table of twelve (`@step_ops`, RODATA):
the JSR family (`JSR`, `JSR (ind)`, `JSR (abs,X)`, `BSR`), each
handled by one body — over it under `o` or into ROM, else the target
as the jump of its operand (`JMP`, `JMP (ind)`, `JMP (abs,X)`,
`BRA` 16-bit) reads it — then the jumps, `RTS`, `RTN`, `RTI` and
`BRA`, each through its handler (RTS dispatch).  A prefixed
instruction takes the linear row as `NOP` would.

Vectors are read as the CPU will read them: `$00–$7F` from
`userland_zp_buf` (the live ZP is the kernel's while CSE runs),
everything else live (`peek_user`).  The ROM boundary is
`ROM_BASE_HI`: `$E000` on the C64, `$C000` on m65 (the interface
ROM).

**On m65** the step follows the CPU that runs the program — always a
45GS02 — whatever `u` selects for listing.  The rows below replace
the matching rows above; the others apply unchanged:

| Instruction at `brk_pc` | `step_next_lo` | `step_next_hi` |
|---|---|---|
| prefixed (`$42 $42` Q, `$EA` far, as [dasm.md § Prefix peel](dasm.md#prefix-peel) defines them) | the base opcode's row, its length plus the prefixes' (3–5 bytes) | as the base row |
| linear | `PC + length` (the disassembler's 45GS02 length, `dasm_insn` at `asm_cpu` = 4) | — |
| 16-bit conditional branch (`$13` `$33` … `$F3`), `t` | `PC + 3` | taken target (`PC + 2` + 16-bit offset) |
| 16-bit conditional branch, `o` | `PC + 3` | — |
| `BBR` / `BBS` (`$xF`), `t` | `PC + 3` | taken target (`PC + 3` + offset) |
| `BBR` / `BBS`, `o` | `PC + 3` | — |
| `BRA` (`$80`, `$83`) | target | — |
| `BSR` (`$63`) | as `JSR`, length 3, its target `PC + 2` + 16-bit offset | — |
| `JSR (ind)` (`$22`), `JSR (abs,X)` (`$23`) | as `JSR`, length 3, its target the vector (read as `JMP (ind)` / `JMP (abs,X)` read it) | — |
| `RTN #n` (`$62`) | as `RTS` (the return address is above the bytes it drops) | — |
| `JMP (ind)` (`$6C`), `JMP (abs,X)` (`$7C`) | the vector, no page wrap | — |

The 16-bit offsets count from the instruction's last byte, the
target `PC + 2` + offset ([TODO § Open questions](../TODO.md#open-questions-hardware),
O1: xmega65 agrees).  The user stack is page 1 (`E` either,
[userland_contract.md § 4](../userland_contract.md#4-stack-contract)).

`RTS` and `RTI` are followed through the user's stack, so stepping
continues past a return.  Stepping over the program's top-level RTS
reaches `brk_stub` (exempt from the gate) and ends the session as a
clean exit (`; rts`).

`JSR` into the ROM (`$E000+`; m65 `$C000+`) is stepped over even
under `t`: a BRK written there lands in the RAM under the ROM and is
never fetched while the ROM is mapped.

Under `o` a conditional branch arms only the fall-through: a taken
backward branch runs the loop at full speed until it falls through.

### Cold preview

`t`/`o` with no session (`DBG_NONE`) runs nothing: `brk_pc :=
cur_addr`, the panel is printed under `; dbg at $PC`, `dbg_reason :=
DBG_BRK` and `cold_preview_done := 1` (repl.s).  A count is ignored.

```
1000:t
; dbg at $1000
r pc:1000 a:00 x:00 y:00 s:ff nv-bdizc
1000:.  a2 05     ldx #$05
```

**m65:** the bank state is seeded before the panel (the premise's;
at a flat current address the preview is a far start's, `run_bank`
set), so the panel and the steps see the right bank.

No sentinel is on the user stack yet, so the first transition after
the preview — `t`, `o` or `c` — is a fresh start: `set_run_mode`
picks `MODE_JUMP` (sentinel pushed) and clears `cold_preview_done`;
later ones are `MODE_RESUME`.  `end_debug_body` clears the flag with
the rest of the session.

### User BRK workflow

A `brk` the user placed in the program (with a signature byte,
`brk` / `.db $XX`) stops as `DBG_BRK` with `brk_pc` at the `$00`:

- **`o` and `c` skip it.**  `brk_skip_user` (repl.s) advances
  `brk_pc` by 2 when the byte at `brk_pc` is `$00` — BRK plus its
  signature byte, as the CPU's own RTI from BRK would.  The BRK is
  never executed.
- **`t` stays on it.**  `step_next_pc` yields no target for BRK, so
  `t` redisplays the panel without progress; use `o` to go on.
- A `brk` without a signature byte loses the following byte to the
  2-byte skip.
- `d` disassembles BRK as one byte, like other 6502 monitors.

## Commands

The debugger-facing semantics of the REPL commands; their parsing,
dispatch and error conventions are [repl.md](repl.md)'s.

### `b`

```
b               list slots 1-8
b ADDR          set a breakpoint (expression)
b -N            delete slot N (1-8)
b *             delete all
```

`b ADDR` requires `$0800 ≤ addr < clip_base` on c64 (m65: a byte the
write guard takes a breakpoint on — not CSE's page, the DOS buffers,
banks 2–3 or the I/O megabyte, [repl.md § Banks](repl.md#banks-m65);
else `;?range`) and reuses the slot that already holds
the address; a full table is `;?full`, a slot number outside 1–8
`;?bad val`.  Output: `; bp 1: $1010` (set, list), `; bp 3: $----`
(empty slot), `; bp 1 del`, `; bp clr`.  Breakpoints persist across
sessions and warmstarts ([breakpoints.md](breakpoints.md)).

**m65:** `b ADDR` (a CPU address: translated through the program's
bank state when set) and `b H.AAAA` (a flat literal) set a breakpoint
on a physical byte; the list shows every slot flat (`; bp 1: 4.2005`,
`0.2005` in bank 0 too — the slot is physical).  A target must be
user memory the contract gives
([userland_contract.md § 3 On m65](../userland_contract.md#on-m65-memory-regions)):
`0.2000–0.BFFF`, `1.2000–1.F6FF`, `4.0000–5.FFFF`; anything else,
banks 2–3 and the I/O page among it, is `;?range`.  A step arms its
BRKs at the next PCs' flat addresses under the map in force — the same
rule, `brk_stub` (at the resident stub's end in CSE's page, [mem.md § The resident stub](mem.md#the-resident-stub-m65-only))
exempt as on c64.  Caveat: a step over an instruction that changes the
map (`MAP`, a store to the CPU port or `$D030`) arms the next BRK
where the *old* map put the next PC; a breakpoint set under the new
map is hit as usual.

### `c`

Resumes a `DBG_BRK` / `DBG_NMI` session (else `;?no ctx`).  If the
break was a user breakpoint, that breakpoint is **deleted** first
(`dbg_bp_del` of `dbg_bp_hit`), so `c` never re-breaks on the spot it
leaves; re-set it with `b` to break there again.  A user BRK at
`brk_pc` is skipped (§ User BRK workflow).

### `t` / `o`

§ Single-step.  `t` steps into subroutines, `o` over them.

### `j` / `g`

`j [ADDR]` sets `cur_addr` (when given) and starts the program there
(a bad expression runs nothing); `g` starts at the symbol `main`, or
at `cur_addr` when `main` is undefined.  `brk_pc := cur_addr`,
`MODE_JUMP`: `run_user` pushes the sentinel, so the
program's top-level RTS is a clean exit:

```
0800:j $1010
; rts
r pc:1010 a:00 x:00 y:00 s:ff nv-Bdizc
```

In a resumable session `j`/`g` ask first (§ matrix).

### `r`

```
r                                   show the registers
r pc:XXXX a:XX x:XX y:XX s:XX nv-bdizc
```

Fields are matched by their label, in any order, and any subset may
be given (`r x:05` sets X only).  A register field is `a:`, `x:`,
`y:` or `s:` plus exactly two hex digits; `pc:` takes four.  The
flags field is exactly 8 characters in `nv-bdizc` order: the
uppercase letter sets the flag, the lowercase letter, `-` or `.`
clears it (bit 5 stays 0).  On m65 bit 5 is the 45GS02's `E` (the
8-bit stack): the field is `nvebdizc`, shown with `E` uppercase while
it is set, and like any flag `E` sets it and `e`, `-` or `.` clear
it; a break captures it as the CPU had it.  Each field ends at a
space, `;` or the line end.  Anything else — an unknown label, a
missing or non-hex digit, a flags field of the wrong length or with a
foreign character — is `;?syntax` and changes no register: the line
is checked in full before any field is applied.  The echoed line
(`emit_reg`'s format) re-executes unchanged, so cursor-up + edit +
RETURN edits registers in place.

Changed registers are installed by the next transfer to user code
(`c`, `t`, `o`, `j`, `g`); `j`/`g` replace `pc:` with their start
address.  `s:` moves the user's SP.

**On m65** the line has four more fields: `z:` and `b:` (two hex
digits each) after `y:`, and at its end `ml:` and `mh:` (four hex
digits each), the program's `MAP` for the lower and the upper 32 K
(`um_map`: X A and Z Y; [repl.md § Banks (m65)](repl.md#banks-m65)).
Its layout depends on the screen width.  In 80 columns (80 × 25,
80 × 50) it is one line of 64 characters:

```
r pc:XXXX a:XX x:XX y:XX z:XX b:XX s:XX nvebdizc ml:XXXX mh:XXXX
```

In 40 columns (ESC 4) that line does not fit; `r` then prints two
rows — the c64 line's fields, and `r z:XX b:XX ml:XXXX mh:XXXX` below it:

```
r pc:XXXX a:XX x:XX y:XX s:XX nvebdizc
r z:XX b:XX ml:XXXX mh:XXXX
```

Each row re-executes unchanged on its own, because `r` sets the fields
it is given and leaves the rest (§ `r`).  `emit_reg` chooses by the
current width at each call.

Bit 5 of the flags field is the 45GS02's `E`.  `r` shows it and
sets it in `reg_p`, and the next transfer to user code installs it:
`RTI` does not load it
([platform_layer.md § Interrupt frame](../platform_layer.md#interrupt-frame)),
so `PLAT_TO_USER` clears it (`cle`) when the field's is clear; CSE
itself runs with it set.
The fields are assembled under `.ifdef
PLATFORM_M65` (the KERNAL's frame carries Z and B on the platform,
whatever the build's CPU set).

## Workflow example

The program: `1000 ldx #$05 / jsr $1010 / dex / bne $1002 / rts`,
`1010 inc $d020 / rts`.

```
1000:b $1010
; bp 1: $1010
1000:j
; brk 1 at $1010
r pc:1010 a:00 x:05 y:00 s:fb nv-Bdizc
1010:.  ee 20 d0  inc $d020
1010:c
; rts
r pc:1010 a:00 x:00 y:00 s:ff nv-BdiZc
1010:c
;?no ctx
```

`c` deleted breakpoint 1, so the loop ran to the program's RTS — a
clean exit; `pc:` shows `cur_addr` (here the last break), the flags
are the final `dex`'s (`Z` set), and the session can no longer be
resumed.

## Caveats

- **Shared stack:** user code shares the CSE stack page and must
  leave 64 bytes of headroom below its SP for the kernel's re-entry;
  a break with less warns `;!stk N` (on m65 the headroom counts from
  `$0128`, above the KERNAL's page-1 cells).  On m65 a break
  with the stack outside page 1 ends the session with `;!stk 0`
  ([main.md § cse_brk_handler](main.md#cse_brk_handler)).  See
  [userland_contract.md § 4](../userland_contract.md#4-stack-contract).
- **`run_user` / `restore_userland_state` do not return.**
  The kernel runs again only through `cse_brk_handler` /
  `cse_nmi_handler` and their jump to `main_loop_top`.
- Breakpoints and step BRKs work only in user memory: `b` refuses
  other addresses (`;?range`) and every step — chained ones included
  — refuses targets outside it (`;!range`).  On c64 that is the
  workspace, `WORKSTART ≤ addr < clip_base` (`$0800` up;
  [platform_layer.md § Constants](../platform_layer.md#constants));
  on m65 it is the byte the address reaches through the program's
  bank state (`bp_range_check` → `bp_cpu_ok` → `bp_flat_ok`), which
  must lie in `0.2000–0.BFFF`, `1.2000–1.F6FF` or `4.0000–5.FFFF`
  (§ `b`).
- `o` over a `JSR` or a branch whose fall-through is never reached
  (a routine that does not return, a loop that exits sideways) runs
  free; RUN/STOP+RESTORE breaks in.
- Self-modifying code may overwrite a patched BRK byte between the
  patch and the hit, losing the breakpoint, and `unpatch_all` then
  writes the saved byte over the program's own change.
- On m65 a break captures the program's bank state (`MAP`, the CPU
  port, `$D030`) through the Hyppo trap `HYPPO_GET_MAPPING` and the
  registers themselves, and the resume installs it again; `m d030` shows the
  program's copy while CSE runs (`um_d030`, through `swap_image`; a
  flat address, `ffd.3030`, the live cell CSE set), as it does for the
  other swapped cells
  ([userland_contract.md § 5.4](../userland_contract.md#54-on-m65),
  § swap_image).
- $0316/$0318 (BRK/NMI vectors) and $FFFE/$FFFA (RAM shadows) belong
  to CSE (c64; on m65 `IBRK` and `INMI` lead to the stub, and are the
  program's own while it runs, `um_vec`).  User code that overwrites
  them bypasses the corresponding path ([userland_contract.md § 5](../userland_contract.md#5-interrupt-vector-and-banking-hazards)).
