# mem — Memory manager: banking, ZP save/restore, segment queries, the m65 resident stub

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/mem.s`](../../src/mem.s) | implementation |
| [`tests/unit/test_mem.py`](../../tests/unit/test_mem.py) | test contract |
| [`tests/integration/test_m65_lens.py`](../../tests/integration/test_m65_lens.py) | test contract — `far_user` / `far_user_w` against the recorded CPU view of the banking states in `m65_mem.json` (all but the VIC-II personality's, 26 of 29) |

Also in Tier X ([`tests/emulator/test_m65_flat.py`](../../tests/emulator/test_m65_flat.py), owned by repl.md): the monitor through a remapped program's map in xmega65, the newest ROM: `r ml:`, `m`, an edit, a row across a page edge, `M` (one session with the flat addresses and the flat breakpoints).

## Interface

mem.s hosts the banking seam, the cold-code bracket (c64), the
user-ZP swap of the base-page seam and, on m65, the resident stub and
the far-memory seam's `FAR_USER` body
([platform_layer.md](../platform_layer.md)).  The entries below
state the c64 body; each **On m65** paragraph states the m65 body of
the same entry.

### kernal_bank_out
**In:** `kernal_out` (zp.s batch flag)
**Out:** KERNAL ROM hidden ($01 bit 1 cleared) — unless `kernal_out`
is nonzero, then nothing changes.  The I flag is not touched.
**Clobbers:** A

### kernal_bank_in
**In:** `kernal_out`
**Out:** KERNAL ROM visible ($01 bit 1 set) — unless `kernal_out` is
nonzero, then nothing changes.  The I flag is not touched.
**Clobbers:** A

**On m65:** both are `rts` and clobber nothing.  Nothing of CSE's is
under the KERNAL: the data window is mapped in the CSE map at all
times ([platform_layer.md § Banking](../platform_layer.md#banking)).
Their callers are platform-neutral and stay as they are.

### cold_enter
c64 only; emitted by the `CCALL` macro (platform.inc) before the cold
routine's `jsr` (§ Banking protocol, *Cold code*).
**In:** `kernal_out`
**Out:** with `kernal_out` = 0: `$01 &= ~2` (`$36` → `$34`: all RAM,
the I/O hidden too; through `kernal_bank_out`) and `kernal_out` = 2;
otherwise (a batch holds the KERNAL out) nothing changes.
**Clobbers:** nothing — A, X, Y preserved; N/Z.

### cold_leave
c64 only; emitted by `CCALL` after the cold routine's `jsr`.
**In:** `kernal_out`
**Out:** with `kernal_out` = 2: `kernal_out` = 0, then `$01 |= 2`
through `kernal_bank_in` (the KERNAL and the I/O visible again);
otherwise nothing changes.
**Clobbers:** nothing — A, X, Y and P preserved (a cold routine's C
reaches its caller).

### save_userland_zp / save_kernel_zp
**In:** none
**Out:** `userland_zp_buf` / `kernel_zp_buf` = live $00..$7F, with
`buf[$01]` the fully latched CPU-port byte and `buf[$00]` the DDR as it
was at entry.  Live $00 = $FF afterwards (postcondition the restore
primitives rely on).
**Clobbers:** A, X, Y

### restore_userland_zp / restore_kernel_zp
**In:** live $00 = $FF (the paired save's postcondition)
**Out:** live $00..$7F = `userland_zp_buf` / `kernel_zp_buf`; $01 is
written before $00, so every data bit latches before the DDR is
re-applied.
**Clobbers:** A, X

**On c64** the four primitives are in the `BORDER` segment
(`SEG_BORDER`): they run with the user's `$01` live
([build_system.md § Main build pipeline](../build_system.md#main-build-pipeline)).
**On m65:** the four primitives are not assembled — there is no ZP
swap (§ Design, *ZP swap on m65*).

The four primitives swap live ZP against the two buffers at every
kernel↔userland transition.  Callers (debugger.s, the only ones):

- `save_userland_state` — `save_userland_zp` + `restore_kernel_zp`
  (userland → kernel).
- `_rtu_body` (shared by `return_to_userland` and
  `restore_userland_state`) — `save_kernel_zp` + `restore_userland_zp`
  (kernel → userland).

Each restore is reached only through its paired save, which is what
makes the `$00 = $FF` precondition hold (§ CPU-port aware ZP
save/restore).

### cse_start
**In:** none
**Out:** A/X = `__BORDER_RUN__` (runtime start address, lo/hi; the
`BORDER` segment leads the runtime)
**Clobbers:** A, X

**On m65:** A/X = `PROG_HI + 1`: CSE does not run in bank 0, and the
program region ends below the interface ROM
([memory_design.md § Memory Map — m65](../memory_design.md#memory-map--m65-mega65-mode)).

Callers: `main.s` cold init (c64: the end of the workspace fill),
`repl.s` (`i` map).

### cse_end
**In:** none
**Out:** A/X = $D000 (HIMEM, first byte past the runtime image)
**Clobbers:** A, X

Caller: `repl.s` (`i` map).

**On m65:** A/X = `PROG_HI + 1`, as `cse_start`.

### cse_zp_end
**In:** none
**Out:** A = first free ZP byte — `<__ZP_LAST__`, which ld65 defines as
the first address past the ZEROPAGE segment
**Clobbers:** A

Caller: `main.s` cold init on m65 (fills the free part of CSE's base
page with `$FF` from there up to the stub, `ZP_FILL_END` − 1,
compared before each store).  On c64 CSE's ZP is full (`__ZP_LAST__`
= `$80`), cold init has no free-ZP fill, and only the tests call it.

### far_user, far_user_w (m65 only)
**In:** X = a far pointer's base-page offset; the pointer's offset
(bytes 0–1) holds a CPU address.
**Out:** bytes 2–3 (bank, megabyte) set to where the program's CPU
reads (`far_user`) or writes (`far_user_w`) that address — for an I/O
page byte 1 rewritten to the register window's offset (`$3x`);
`lens_kind` (BSS) = `LENS_RAM` 0, `LENS_MAPPED` 1, `LENS_ROM` 2,
`LENS_IO` 3 for the address's 4 K page (the constants platform.inc's, which debugger.md's `swap_image` reads too; [platform_layer.md § Far
memory](../platform_layer.md#far-memory)).
**Clobbers:** nothing — A, X, Y and P preserved.

The body of `FAR_USER` on m65 (the macro loads X, so the macro
clobbers X and N/Z); on c64 there is no routine and `FAR_USER` is
empty.  It lives here because mem.s is the memory driver, in the
`KCODE` segment (cold code: in the open in CSE's window on m65,
[build_system.md § The m65 builds](../build_system.md#the-m65-builds)).
It is not idempotent:
the I/O page rewrites the offset's high byte, so a pointer is
translated once per set.

It translates through the **program's bank state** — what a resume
would install: `um_map` (MAP's X A Z Y, the two megabyte selectors),
the captured CPU port (`userland_zp_buf`) and `um_d030` — as the
CPU's view does after the resume.  For the address's 4 K page:

| The page | Read (`far_user`) | Write (`far_user_w`) |
|---|---|---|
| in an 8 K block `MAP` maps (X bits 4–7 for blocks 0–3, Z bits 4–7 for 4–7) | megabyte `mb << 20` + ((the half's 12-bit offset `<< 8`) + address) mod 1 M — the lower half's offset is X bits 0–3 and A, the upper's Z bits 0–3 and Y | the same |
| `$8000–$9FFF`, unmapped, `$D030` bit 3 | `2.8000–2.9FFF` (ROM) | bank 0, the RAM beneath |
| `$A000–$BFFF`, unmapped, `$D030` bit 4 or the port's LORAM+HIRAM | `2.A000–2.BFFF` | bank 0 |
| `$C000–$CFFF`, unmapped, `$D030` bit 5 | `2.C000–2.CFFF` (the interface ROM) | bank 0 |
| `$D000–$DFFF`, unmapped, the port's configuration above 4 | the I/O registers: `FFD.3000–FFD.3FFF` | the same |
| `$D000–$DFFF`, unmapped, a configuration 1–3 (0 and 4 are RAM: the last row) | `2.D000–2.DFFF` (the character ROM) | bank 0 |
| `$E000–$FFFF`, unmapped, `$D030` bit 7 or the port's HIRAM | `2.E000–2.FFFF` | bank 0 |
| anything else | bank 0 | bank 0 |

The port's configuration is `(port | ~DDR) & 7`, as the C64's; every
row is `M65Memory._rebuild`'s, which the recordings in
`m65_mem.json` hold.  At a fresh start the bank state is the run
premise's, and the table gives the four rows above (`$C000` read in
the interface ROM, `$E000` in the KERNAL through `MAP`).  A
translation holds for one 4 K page: the REPL translates every byte of
a row ([repl.md § Banks](repl.md#banks-m65), *the CPU space*), so a
walk across a page edge reads what the program reads there.  The test
oracle is the recording itself: `test_m65_lens.py` sets each banking
state of `m65_mem.json` (all but the VIC-II personality's — CSE's
runs keep the MEGA65 personality) and holds every probed address's
read and write targets to xmega65's; an I/O page's `FFD.3xxx` counts
as the colour RAM the CPU reached at `$D800+`.

### far_write_ok (m65 only)
**In:** X = a far pointer's base-page offset.
**Out:** C=1 when it addresses `2.0000–3.FFFF` — the ROM banks CSE
keeps writable (the KERNAL, CSE, the source text) — in megabyte 0;
else C=0.  Its caller is the REPL's write guard (`cur_write_ok`,
[repl.md § Banks](repl.md#banks-m65)); the rule is
[platform_layer.md § Far memory](../platform_layer.md#far-memory)'s.
**Clobbers:** N, Z (A, X, Y preserved).

### The resident stub (m65 only)

The entries of the `STUB` segment, assembled only under `.ifdef
PLATFORM_M65`; the loader copies it to `STUB_BASE`, where it runs in
both maps (§ Design, *The resident stub*).

#### stub_brk / stub_nmi
**In:** reached through the `IBRK` / `INMI` vector, in either map,
with the KERNAL's frame on the stack and `B = 0` (the KERNAL's entry
set it).
**Out:** `stub_nmi` first reads the STOP key (`SCANSTOPKEY`), for
every NMI: released (a RESTORE alone) → back through `stub_back`
(`stub_user`'s tail: the KERNAL's B, Z, Y, X, A pulled, `rti`),
nothing captured, the map and `B` untouched.  Otherwise in
`cse_brk_handler` / `cse_nmi_handler` under the CSE map with
`B = CSE_BP`; the frame as the KERNAL left it; the I flag
unchanged.  With `in_userland` set, the user's bank state captured
first ([platform_layer.md § User transitions](../platform_layer.md#user-transitions)):
the CPU port into `userland_zp_buf` and set to the run premise's
(the I/O in), the I/O knocked back to the VIC-IV personality (`$47`,
`$53` to `$D02F`: the Hypervisor trap is taken only in the MEGA65
personality, so a program that left the VIC-II's or VIC-III's would
leave `um_map` stale), the knock's `$53` into `um_map + 2` (MAP's Z:
the upper mask, block 6's bit set — the miss marker), then
`hyppo_get_mapping` into `um_map`, which overwrites it; with it clear
(a kernel fault, RUN/STOP+RESTORE at the prompt) nothing is captured.
A trap that does not run — the I/O hidden by the program's `MAP` of
block 6 (`$C000–$DFFF`): the knock, the trap and their stores land in
the program's RAM there — leaves the marker, which `take_break` reads
(main.md § cse_brk_handler): the bit cannot survive a trap that ran,
since a mapped block 6 hides the I/O the trap needs.
**Clobbers:** A, X, Y, Z (their user values are in the frame); B;
with `in_userland` set, the CPU port and the I/O personality.

#### stub_cold
**In:** reached from the loader by `jmp` with X = 4 (the cold
target's index), interrupts off; no frame.
**Out:** in `_main` under the CSE map with `B = CSE_BP` (X carried in
`stub_x`, CSE's base page: the stack may be anywhere), the `MAP`
hold still open (its `EOM` is `_main`'s first instruction; on the
break paths `bank_state_swap`'s, on a kernel-mode entry the handler
branch's — fault, refresh, or the ignored NMI of a transition: [platform_layer.md § User transitions](../platform_layer.md#user-transitions),
*The entry hold*).
**Clobbers:** A, X, Y, Z, B.

#### stub_user
**In:** reached from `PLAT_TO_USER` (`_rtu_body`, debugger.s) by
`jmp`, interrupts off, the CPU port and `$D030` already the user's;
on the stack above the RTI frame the user's A, X, Y, Z, B and above
them the `MAP` operands of the user's offsets and masks; in A, X, Y,
Z the `MAP` operands of the user's megabytes.
**Out:** in user code under the user's map (megabytes, then offsets
and masks, one `EOM`), every register, P and SP the user's.
**Clobbers:** nothing of the user's.

#### brk_stub
**In:** reached when a program's final `RTS` pops the sentinel
`return_to_userland` pushed.
**Out:** a BRK, which the debugger classifies as the program's clean
exit ([debugger.md](debugger.md)).
**Clobbers:** — (the BRK's own frame).

**State:**

| Variable | Size | Segment | Purpose |
|----------|------|---------|---------|
| `userland_zp_buf` | `ZP_SAVE_LEN` | BSS | User's `[ZP_SAVE_LO, ZP_SAVE_LO + ZP_SAVE_LEN)` snapshot (captured on userland exit, restored on entry) |
| `kernel_zp_buf` | `ZP_SAVE_LEN` | BSS | Kernel's snapshot over the same range (captured on userland entry, restored on exit) |
| `stub_x` | 1 | CSE's base page (m65; zp.s) | the entry's index (0 BRK, 2 NMI, 4 cold) across the stub's `MAP`s — in the page, not on the stack, which a program may have left outside page 1 |
| `stub_brk_target`, `stub_nmi_target`, `stub_cold_target` | 2 each | CSE's base page (m65; zp.s) | where the stub's CSE entries jump, indexed by X = 0, 2, 4 once the CSE map is back; written by `setup_interrupts` (main.s) and the loader.  Not in the stub: the dispatch runs under the CSE map, and the stub's area (`$60` bytes) is full |
| `um_map` | 6 | CSE's base page, `$00–$05` (m65) | the user's `MAP` setting as `hyppo_get_mapping` writes it — the trap writes at a page start, so these are the page's first six bytes |
| `userland_zp_buf` (m65) | 2 | CSE's base page (m65) | the user's CPU port, `$00` and `$01`: the stub writes it under the user map, where only bank 0 is visible |
| `um_d030` | 1 | CSE's base page (m65) | the user's `$D030` |
| `lens_kind`, `fu_w`, `fu_page`, `fu_hi`, `fu_lo`, `fu_mb`, `fu_cfg` | 7 (m65) | BSS | `far_user`'s: the translation's kind (`LENS_RAM` / `LENS_IO` / …, read by `swap_image`), the write lens, and the half, page and port it decoded (§ far_user) |

On m65 `kernel_zp_buf` is not assembled, and `userland_zp_buf` is the
captured CPU port (§ Design, *ZP swap on m65*).

The `kernal_out` batch-banking flag is not owned here; it is one of the
cross-module flags in `zp.s` ([zp.md](zp.md)).

**Constants** (platform.inc, per platform):

| Symbol | Value | Purpose |
|--------|-------|---------|
| `ZP_SAVE_LO` | $00 | First ZP address covered by the save buffers |
| `ZP_SAVE_LEN` | 128; 2 on m65 | Length of the save range (so `[ZP_SAVE_LO, ZP_SAVE_LO + ZP_SAVE_LEN)` = $00..$7F; on m65 the CPU port, $00..$01) |

`userland_zp_buf[i]` mirrors live ZP address `ZP_SAVE_LO + i`.
`repl.s::zp_stage_prep` and `repl.s::zp_poke` (the `m` / `.` user-ZP
view) take their range check and buffer index from these constants.

**Depends on:** zp (`kernal_out`; on m65 also `in_userland`, the bank
state `um_map`, `userland_zp_buf`, `um_d030` and the stub's targets);
linker symbols `__ZP_LAST__`, `__BORDER_RUN__`; `platform.inc` (the
constants above; on m65 `CSE_BP`, the two maps' operands, `KCALL_B0`
and `HIMEM`); on m65 `src/m45_ops.inc` (`MAP`, `EOM`, `LDZ`, `TAB`,
`PLZ`, `PLY`, `PLX`, `JMP (abs,X)`).

## Design

### Banking protocol

Both `kernal_bank_out` and `kernal_bank_in` short-circuit when
`kernal_out` is nonzero.  Batch callers (e.g. `asm_assemble`) must
perform the real bank operation BEFORE setting/clearing the flag:

    ; enter batch          ; leave batch
    jsr kernal_bank_out    lda #0
    lda #1                 sta kernal_out
    sta kernal_out         jsr kernal_bank_in

The helpers need no SEI/CLI: an IRQ that fires while the KERNAL is
banked out is routed through `cse_brk_handler_early` and
`bank_out_stub`, which restore the interrupted `$01` exactly
([main.md § IRQ early-entry bank-out](main.md#irq-early-entry-bank-out)).

**Cold code (c64).**  `cold_enter` and `cold_leave` bracket a call
into the KCODE segment ([memory_design.md § Banked
layout](../memory_design.md#banked-layout-e000ffff)); the `CCALL`
macro (platform.inc) emits `jsr cold_enter`, `jsr target`,
`jsr cold_leave`.  `cold_enter` banks the KERNAL out and sets
`kernal_out` = 2, which makes the helpers above no-ops for every
routine the cold code calls; `cold_leave` clears the flag and banks
the KERNAL in again — but only when the flag is 2: called inside a
batch someone else owns (`kernal_out` = 1, the KERNAL already out),
both leave the batch's banking alone.  `cold_enter` keeps A, X and Y;
`cold_leave` keeps A, X, Y and P, so a cold routine's C reaches its
caller.  m65: neither exists, and `CCALL` is a `jsr`.

### CPU-port aware ZP save/restore

The four primitives preserve/restore ZP $00..$7F across
kernel↔userland transitions.  $00 (CPU port DDR) and $01 (data) need
special handling because bits configured as input by $00 read
external state, not the value the CPU wrote.

**Save (single-pass DDR stash):**
```
ldy $00              ; snapshot current DDR
lda #$FF / sta $00   ; DDR := all-output (unmask $01)
ldx #$7F
@loop: lda $00,x / sta buf,x / dex / bpl @loop
sty buf              ; overwrite buf[$00] (transient $FF) with saved DDR
```
During the loop, x=$01 reads $01 with every bit CPU-driven
(DDR=$FF), so `buf[$01]` gets the fully latched byte.  The
loop's x=$00 iteration captures the transient $FF; the `sty`
overwrites it with the real DDR.  Postcondition: live $00 = $FF.

**Restore (backwards copy, DDR=$FF inherited from prior save):**
```
ldx #$7F
@loop: lda buf,x / sta $00,x / dex / bpl @loop
```
Precondition: live $00 = $FF (postcondition of the paired
`save_*_zp`, which is the only legitimate predecessor).
Backwards iteration writes `buf[$01]` (x=$01) while DDR=$FF —
full latch.  Then writes `buf[$00]` (x=$0, LAST) — re-applies
the target DDR mask after data bits are set.  No redundant
`lda #$FF / sta $00` at entry: a belt-and-suspenders write
would only mask a regressed save postcondition.

**Bootstrap seed:** `debugger.s::dbg_init` pre-seeds both
buffers with the platform's CPU-port seeds — `$00=$2F` / `$01=$36` on
c64 ([platform_layer.md § Constants](../platform_layer.md#constants))
— so the first transition (before any userland has populated
`userland_zp_buf`) doesn't restore zeros into the live CPU port.

### ZP swap on m65

The four primitives, their buffers and the seeds are not assembled on
m65: CSE's zero page is its own base page, so the user's base page 0
is never touched and there is nothing to swap — the transitions
switch `B`, and the user's `B` travels in the interrupt frame
([platform_layer.md § Base page](../platform_layer.md#base-page)).
The CPU port is the one exception: the transitions swap it, through
absolute addressing — the stub saves the user's into `userland_zp_buf`
and sets the premise's, `PLAT_TO_USER` writes the user's back — so
the c64's user-ZP view, with a two-byte save range, shows and edits
the user's port; the rest of base page 0 is read live
([platform_layer.md § Base page](../platform_layer.md#base-page)).

### The resident stub

CSE's only code in bank 0, at the top of CSE's base page; it is
visible in both maps because `$0000–$1FFF` is unmapped in both
([memory_design.md § Memory Map — m65](../memory_design.md#memory-map--m65-mega65-mode)).

    stub_nmi    SCANSTOPKEY: released → stub_back
                X ← 2 ┐
    stub_brk    X ← 0 ┘ in_userland? port saved, premise port, VIC-IV knock, marker, hyppo_get_mapping
    stub_cold   (X = 4 from the loader) X → stub_x · MAP megabytes 0 · MAP CSE
                · B ← CSE_BP · X ← stub_x · JMP (targets,X)   (no EOM: the hold
                runs on — bank_state_swap's, _main's, the handlers')
    stub_user   MAP megabytes · PLZ PLY PLX PLA · MAP · EOM
    stub_back   PLA TAB · PLZ · PLY · PLX · PLA · RTI
    brk_stub    BRK + signature

The targets are in CSE's base page; the dispatch is `JMP (abs,X)`
(`M45_JMP_IND_X`).

The three CSE entries share one body, the entry's index kept in
`stub_x` (CSE's base page) across `MAP` (which takes every register) —
not on the stack, which a program may have left outside page 1.  The capture runs
under the program's map with `B = 0`, so its stores into CSE's page
are absolute (`0.1Fxx`).  It must fit the stub's area,
`0.1FA0–0.1FFF` (the segment's assert); if it cannot fit,
`STUB_BASE` moves down within the page and the base page's bound with
it — memory_design.md and zp.md change with it — not a second page.

`MAP` takes its operands in A, X, Y and Z, and the register snapshot
is in the data window, which the user map does not show — so
`PLAT_TO_USER` pushes the user's registers and the second `MAP`'s
operands, and `stub_user` pulls them after the switch.  `brk_stub` is
here, not in debugger.s as on c64, because a program's final `RTS`
runs in the user map, which shows bank 0 but not CSE's code — as the
KERNAL keeps its own `SYS` return path in page 3.  The targets are
data written from above (main.s, the loader), so the stub holds no
address of CSE's code and imports nothing from a higher layer.  It
replaces the C64's `cse_brk_handler_early`, `bank_out_stub` and RAM
shadows: on m65 the KERNAL is mapped in every map.

## Caveats

- Pure writes to $E000–$FFFF always hit RAM, even with the KERNAL
  mapped in.  Only reads require banking.
- `kernal_bank_out` / `kernal_bank_in` do not nest: `kernal_bank_in`
  banks in even when an outer caller banked out, unless that caller
  set `kernal_out`.  A routine that may run inside someone else's
  bank-out window saves and restores `$01` itself (as
  `sym_define` / `sym_lookup` do).
- `kernal_bank_out` / `kernal_bank_in` do not touch the I flag; the
  caller's I state survives a bank-out/bank-in pair.
- `CCALL` does not nest (c64): an inner `CCALL` from cold code would
  find `kernal_out` = 2, leave the banking alone in `cold_enter` and
  then, in its `cold_leave`, clear the flag and bank the KERNAL in
  under the running cold code.  No cold routine makes a `CCALL`.
- `debugger.s::peek_user` (step targets through a ZP vector) picks
  `userland_zp_buf` by `ZP_SAVE_LEN`: with the c64's `$80` the test
  is the address's bit 7 (and assumes `ZP_SAVE_LO` = 0), else a
  compare with `ZP_SAVE_LO + ZP_SAVE_LEN`; a c64 save range that
  does not start at 0 means changing it too.
- Workspace symbols (`workstart`, `workend`) are not mem.s's: they are
  defined by `gap_buffer.s::define_ws_syms` / `update_workend`
  ([gap_buffer.md](gap_buffer.md)).
