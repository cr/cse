# Userland Contract — What user code may rely on, and what it must preserve

This document defines the contract between the CSE **kernel** (the
runtime) and **userland** (any program executed via `j`, `g`, `c`,
`t`, or `o`).  It covers what state the kernel guarantees across a
user-code run, what state user code may freely modify, and where
user code can break the kernel's recovery guarantees if it crosses
specific lines.

For the design rationale that motivates this contract see
[design_cse_as_kernel.md](design_cse_as_kernel.md); for the memory
map and the kernel side of the stack contract see
[memory_design.md](memory_design.md).

---

## 1. Mode model

CSE has two execution modes:

- **Kernel mode** — the CPU is running CSE code (REPL, editor,
  assembler, debugger).  `in_userland = 0`.
- **Userland mode** — the CPU is running the user's program.
  `in_userland = $80`.

Between them is a third state, `in_userland = $40`, a **transition**:
the kernel is moving state from one mode to the other and neither is
whole — a break, from its handler's entry until the breakpoints are
restored and the hygiene is done; and a resume, from its first step —
the breakpoints patched, on m65 the program's `SYSFLAGS` — until the
RTI into the program (c64) or until `PLAT_TO_USER`'s `MAP` hold, which
holds the NMI off from there on (m65; the start of a break is held as
well: [platform_layer.md § User transitions](platform_layer.md#user-transitions),
*The entry hold*).  An NMI in a resume's first steps would otherwise
find the breakpoints patched with CSE at the prompt, where deleting
one loses the program's byte.  An NMI in a transition is ignored as RESTORE alone is
(§ 5.1): RUN/STOP+RESTORE does nothing, and the user presses it again
— at the prompt, or in the program a moment later.  An IRQ waits: a
break is entered with I set, a c64 resume sets it first (on m65 the
hold defers it) and the `rti` gives the program its own I back.  CSE's
own handlers never observe a transition half done; on c64 a program's
NMI handler that chains (§ 5.1) is still reached in one — an NMI
cannot be masked — and must therefore use no cell in `$00–$7F`.

Transitions:

- **kernel → userland**: the kernel restores the user's ZP and
  registers, switches SP to the user's `reg_sp`, and enters the user
  code with an RTI.  A fresh start (`j`, `g`, and the first run after
  a cold preview) first pushes `brk_stub - 1` as the program's
  top-level return address (§ 4); a resume (`c`, `t`, `o`) does not.
- **userland → kernel**: any of three events:
  - **BRK** at a debugger breakpoint, a step breakpoint, or the
    program's own `brk`.
  - **BRK** at `brk_stub` (the program's top-level RTS popped the
    sentinel) — a clean exit, shown as `; rts`.
  - **NMI** (RUN/STOP+RESTORE).

The BRK handler classifies the break and records the user's state;
the NMI handler routes a userland NMI the same way (a break into
the debugger) and a kernel-mode NMI to `cse_refresh` (the classic
RUN/STOP+RESTORE screen recovery; the debug context is kept).
Both need RUN/STOP held; RESTORE alone returns
to the interrupted code — the program or CSE — untouched (§ 5.1).
Mechanism: [main.md § cse_brk_handler](modules/main.md#cse_brk_handler),
[§ cse_nmi_handler](modules/main.md#cse_nmi_handler).

**On m65** the model is the same; what moves is the map and the base
page.  Kernel mode runs under the CSE map with `B = $1F` (CSE's own
base page, `0.1F00`); userland runs under the program's map — the
user map at a fresh start, whatever the program set since — with the
user's `B`.  The resident stub in CSE's page switches them: its user
entry installs the program's map and registers before the RTI,
and every BRK and NMI reaches it through the KERNAL's interrupt
entry, which pushes A X Y Z B and sets `B = 0`; the stub then leaves
it under the CSE map ([platform_layer.md § User transitions](platform_layer.md#user-transitions)).
The program's bank state (its map, CPU port and `$D030`, and with it
`SYSFLAGS`, the KERNAL's map record, the display's selection and the
vectors, § 2 On m65) is captured at the break and installed at the
resume; nothing else of base page 0
is swapped, because CSE's own code never writes it (the KERNAL calls
CSE makes write the KERNAL's own cells, § 2).

### Ending a debug session

A break leaves a debug session behind (`c`, `t`, `o` continue it).
Commands that cannot share the machine with a live session — `j`,
`g`, `a`, and `R` — ask before ending it; the full per-command
behaviour is the
[debugger.md § dbg_reason × command matrix](modules/debugger.md#dbg_reason--command-matrix).

Ending a session restores the bytes under patched breakpoints,
clears the break state, and resets the user's SP to `STACK_TOP`
(`$FF`; on m65 `$F1`, [platform_layer.md § Stack](platform_layer.md#stack)).  The editor
buffer, the breakpoint table and the user's ZP image are kept.
See [memory_design.md § Warmstart entry points](memory_design.md#warmstart-entry-points).

## 2. State contract

User code's view of CPU and memory state, by tier:

### Preserved — the kernel guarantees these survive every user run

- **CPU registers**: `A`, `X`, `Y`, `P`, `PC`, `SP` are saved on
  user→kernel transition and restored on the next kernel→userland
  transition (so `c`, `t`, `o` resume seamlessly after a break).
  This includes the decimal flag: user code may stop with D set
  (`SED` then `RTS`, a breakpoint, RUN/STOP+RESTORE); the kernel
  clears D on entry and keeps the user's value in `reg_p`.
- **ZP `$00–$7F`** — the user's own image of this range, swapped out
  at every user→kernel transition and back in at the next
  kernel→userland transition (§ 3).
- **ZP `$80–$FF`**, except the KERNAL cells listed under *Clobbered*.
  The C64's free cells `$FB–$FE` are never written.
- **The user's stack** — every byte above the user's SP (§ 4).
- **The user's own memory** outside the kernel's regions: the
  workspace below the source text, the free fragments of pages 2
  and 3 (§ 3).

### Clobbered — the kernel modifies these; documented for reference

- **Screen RAM** ($0400–$07E7) and **colour RAM** ($D800–$DBE7).
  The REPL renders its prompt, listings and logs across the screen;
  a screen clear also overwrites the sprite pointers ($07F8–$07FF).
- **VIC registers**, forced to a readable text-mode state on every
  return from user code (`vic_reset`, screen.s): `$D011` = $1B
  (display on, 25 rows, text, no extended/bitmap mode), `$D016` = $C8
  (40 columns, no multicolour), `$D018` = $16 (screen $0400,
  lower/upper-case charset), `$D015` = 0 (sprites off), `$D01A` = 0
  (no raster or collision IRQs), pending VIC IRQs acknowledged;
  `$DD00` bits 1–0 = %11 (VIC bank 0, the bank `$0400` is in; a
  read-modify-write, so the serial and RS-232 lines in bits 2–7 keep
  their levels).  `$DD02` is left as the program set it: a bank bit
  it made an input reads high through the CIA's pull-up, bank 0 as
  well.  A program resumed with `c` therefore runs in bank 0, as it
  runs in CSE's `$D018`.  Border, background (`$D020`/`$D021`), colour RAM and the KERNAL
  text colour (`$0286`) are set to the CSE theme.
- **KERNAL cells CSE writes**:
  - `$C6` (keyboard-buffer count) — zeroed before a run, so the
    program's first `GETIN`/`CHRIN` sees an empty queue, and after
    it, so keys typed during the run do not reach the REPL.
  - `$CC` (cursor blink switch) — set to 1: the KERNAL cursor stays
    off, CSE draws its own.
  - `$D3`/`$D6` (cursor column/row); `$D1`/`$D2` and `$F3`/`$F4`
    (screen and colour line pointers, through the KERNAL's `PLOT`).
  - `$CE`, `$D4`, `$D5`, `$D8` and the screen-line link table
    `$D9–$F1` — reset to a clean screen-editor state after every run
    (`kernal_screen_reset`, screen.s).
  - `$90` (`ST`, the I/O status) — zeroed by disk.s before its
    `LISTEN`/`UNLSN` drive probe, so the probe's status reads fresh.
  - `$0291` — set to $80 (the SHIFT+C= charset toggle stays locked);
    `$028A` — set to $80 at cold init (all keys repeat).  `Q` sets both
    back to the KERNAL's 0.
  - Whatever the KERNAL routines CSE calls write in their own work
    areas: `PLOT` for the cursor, the disk routines for `l`, `s`, `$`.
- **SID**: the three voice control registers (`$D404`, `$D40B`,
  `$D412`) are zeroed — waveform and gate — on every return from user
  code, to stop stuck notes.  (They are write-only, so the gate bit
  alone cannot be cleared.)  CSE's reject blip (`io_blip`, on refused
  input) writes voice 1's frequency and control and sets the volume
  (`$D418`) to 10.
- **Stack bytes below the user's SP** — the kernel runs there while
  the REPL is active (§ 4).

### Compromised — neither side should expect recovery

- **IEC bus state** — CSE uses the disk for `l`/`s` and the
  directory; any in-flight user disk operation is forfeit.
- **Tape / RS-232 state** — same.
- **Interrupt-timing-sensitive behaviour** — CIA timers, user raster
  IRQs, anything that depends on cycle-precise IRQ delivery.  The
  KERNAL's IRQ keeps running while the kernel is active, and user
  raster IRQs are switched off at every return.

### Untouched — the kernel does not write these

- **SID registers** ($D400–$D41C) other than those named above.
- **Sprite registers** other than the enable register `$D015`:
  positions, colours, expansion and priority survive.
- **CIAs** beyond what the KERNAL's IRQ handling perturbs and the
  VIC bank bits of `$DD00` (§ Clobbered).
- **The KERNAL's vectors other than the break's and the NMI's**
  (c64 `$0314`, `$031A–$0333`; m65 everything in the table but
  `IIRQ`, `IBRK`, `INMI`): CSE neither saves nor restores them, and
  calls the KERNAL through them while it has the machine (§ 5, *The
  compliance principle*).

### On m65

The four tiers, for a program run under CSE on the MEGA65
([§ 3 On m65: memory regions](#on-m65-memory-regions) for the regions):

- **Preserved:** the registers `A`, `X`, `Y`, `Z`, `B`, `P`, `PC` and
  `SP` (the decimal flag as on c64; `E` as the program left it, § 4); the **bank
  state** — the `MAP` setting, the CPU port and `$D030` — captured at
  every break and installed again by every resume, so a break inside
  the program's own mapping resumes inside it; its `SYSFLAGS`
  (function-key macros and the keyboard locks) and the KERNAL's map
  record (`0.011C–011F`, the map the KERNAL's far calls return to),
  likewise; the **display's selection** — the border and background
  colours (`$D020`, `$D021`) and the palette bank select (`$D070`: the
  palette the text, the bitmaps and the sprites take, and the one the
  CPU sees at `$D100–$D3FF`) — likewise, so `c`, `t` and `o` continue
  in the program's colours (CSE shows its theme in palette bank 3
  meanwhile); the **interrupt vectors** `IIRQ`, `IBRK` and `INMI`
  (`$0314–$0319`), likewise: while CSE has the machine the KERNAL's
  own IRQ handler and CSE's BRK and NMI entries are in place, so a
  program's IRQ or NMI code does not run behind the debugger's back,
  and the resume puts the program's back; while CSE has the machine `m` shows
  and edits the program's copy of each of these cells at its own CPU
  address, and through a `MAP`ped alias of it — wherever the program's
  CPU would reach the cell; a flat address reaches the live cell — and
  `t` / `o` follow its vectors (repl.md § Banks, *The swapped cells*);
  base page 0 but for the KERNAL's `$02–$09` and `$90–$FA`, which
  the KERNAL calls CSE makes write (*Clobbered*), wherever `B` points —
  CSE's own code never writes it, so there is no image to swap (the
  port aside); the user's
  stack above SP (§ 4); the user's memory: `0.1600–0.1EFF`, the
  program region, bank 1 above the DOS buffers, banks 4 and 5, the
  Attic RAM.
- **Clobbered:** the I/O personality — CSE needs the VIC-IV's and
  knocks it back on at every break (a program left in the VIC-II or
  VIC-III personality resumes in the VIC-IV's); the screen and the
  colour RAM of the current mode
  (`0.0800` and its colour RAM, `4.0800` in 80 × 50) — CSE writes the
  REPL there, a colour with every cell, and a program's `BSOUT`
  output stays visible as on c64; the colour RAM is not refilled on
  the way back, so cells CSE does not rewrite keep what they held;
  the VIC-IV text-mode registers CSE writes back on every return
  (`vic_reset`: the register set the KERNAL leaves for the current
  mode, HOTREG on first, the character pointer written, the palette
  bank select `$D070` = `$FF` while CSE runs (the program's comes back,
  above), sprites off — a program's text or bitmap mode, its screen,
  character-set and colour-RAM pointers, its row and column counts,
  its attributes (`$D031`), `$D054` but for the user's smoothing and
  CRT emulation (bits 3 and 5, which every break keeps, as it never
  writes `$D053`'s shadow mask: the configuration's and the freezer's
  display settings), and the border and text
  positions the hot registers re-derive do not survive a break: `c`
  resumes the program in CSE's text mode) and with them the CPU speed
  (`$D031` FAST, `$D054` VFAST: a program resumes at 40 MHz); the
  KERNAL screen editor's modes and window (`ESC O`, `HOME HOME`: quote and insert
  mode off, the full screen) and the keys typed while the program
  ran; the KERNAL's base page `$90–$FA`, which its IRQ and the calls
  CSE makes write (`BSOUT` and `PLOT` alone: `$C4 $C5 $DA $E0 $E1 $E8
  $E9 $EA $EB $EC $EF $F0`, recorded; the disk calls more — § Zero
  page); the voice gates of all four SIDs (control registers zeroed:
  the SIDs are write-only, nothing else of them can be kept or put
  back)
  and SID 1's voice 1 and volume when CSE blips; the DMA list
  registers CSE's own jobs write (`$D701`, `$D702`, `$D705`; `$D704`
  changes as `$D705`'s side effect; `$D700` and `$D703` kept); the stack below the user's SP (§ 4).
- **Compromised:** the IEC and disk state, interrupt timing — as on
  c64: the CIAs' timers and time-of-day clocks run on through a break
  (their latches and interrupt masks are write-only, so CSE writes
  none of them), and a raster compare a program set stays set while
  the KERNAL's IRQ serves it; and CIA2's interrupt flags: every way
  into the program (`c`, `t`, `o`, `j`, `g`) reads CIA2's interrupt
  control register (`$DD0D`) once, inside `PLAT_TO_USER`'s hold.  An
  NMI CIA2 raised while CSE had the machine went to CSE's NMI entry
  (`INMI` is CSE's then), which does not read the register, so CIA2
  holds the NMI line low — no NMI reaches anyone, RUN/STOP+RESTORE at
  the prompt included — until that read releases it: the event is
  lost, the program's next one reaches its handler (recorded in
  xmega65, a CIA2 timer at 1 kHz, 2026-11-28; without the read the
  program's NMIs stopped for good after its first break).
- **Untouched:** the palette RAM (`$D100–$D3FF`,
  all four banks): CSE never writes it, so a program's colours survive
  a break; but CSE's screen is drawn in bank 3, the bank a program
  writes when it leaves `$D070` alone (and BASIC 65's `PALETTE
  COLOR`), so a program that changes bank 3 shows the REPL — the theme
  and the highlighting's colours 16–31 — in its colours until it puts
  them back (one that fades every entry to black leaves the REPL black
  on black; `C` picks other indices); banks 0–2 are black after a boot
  (recorded, both ROMs); the VIC-II colour registers
  `$D022–$D02E`, `$D06F` (PAL / NTSC), `$D072–$D07A`, `$D07C`, the
  sprite positions, the legacy VIC bank in `$DD00` (CSE writes its
  pointers outright, so the bank does not move its screen); the CIAs'
  registers; the audio DMA (a sample a
  program started plays on at the prompt), the math unit, the UART
  and the RTC; everything above `$D02F` that this list does not name;
  bank 1, banks 4–5 (but for the 80 × 50 screen at
  `4.0800–4.179F`) and the Attic RAM.

A fresh start (`j`, `g`) does not take the last run's bank state: it
installs the run premise's — the user map, the port `$FF` / `$85`,
`$D030` = `$64`, `SYSFLAGS` = `$00`, the KERNAL's map record the user
map, `$D070` = `$FF`, the border and background the screen shows
(CSE's theme), the KERNAL's `IIRQ` and CSE's `IBRK` and `INMI` —
as `RUN` would.

## 3. Memory regions

| Region | Address | User code may use |
|--------|---------|-------------------|
| User ZP | $00–$7F | Yes — the whole range is the user's during a run (see below) |
| KERNAL ZP | $80–$FF | **No** — must preserve; `$FB–$FE` are free (CSE never writes them) |
| Stack page | $0100–$01FF | Yes — see § 4 (Stack contract) |
| KERNAL editor state | $0200–$02A6 | **No** |
| Free | $02A7–$02FF | Yes (89 B) |
| KERNAL vectors | $0300–$0333 | **No**, but by hooking (§ 5, *The compliance principle*): `$0314` is the program's; `$0316` / `$0318` chain to CSE's entries (§ 5.1, § 5.2) |
| Free (incl. tape buffer) | $0334–$03FF | Yes (204 B; the tape buffer $033C–$03FB is inside it — restore it if the program uses tape) |
| Screen + sprite ptrs | $0400–$07FF | Clobbered by the REPL (§ 2) |
| Workspace | $0800–workend | Yes — the user's; CSE writes it only when asked (`a`, `m`, `.`, `l`, `f`, `T`) |
| Source text | workend+1 – runtime start − 1 | **No** — the editor's buffer |
| CSE runtime | runtime start – $CFFF | **No** — overwriting CSE is fatal |
| I/O | $D000–$DFFF | Yes |
| RAM under the I/O | $D000–$D3E7 | Clobbered when the editor opens — the REPL screen save ([memory_design.md § Memory Map — Runtime](memory_design.md#memory-map--runtime-c64-builds)); live only while the editor is open, when no program runs.  Sprites or a character set kept under the I/O (VIC bank 3) go above $D3E7 |
| RAM under the I/O | $D3E8–$DFFF | Yes |
| Banked under KERNAL | $E000–$FFFF | **No** — CSE owns the banked layout |

`workend` and the runtime start move with the source text and the
build; `i` shows them, and `workend` is a predefined symbol
([memory_design.md § Source Code Storage](memory_design.md#source-code-storage)).

**Zero page.**  User code may use all of $00–$7F.  The kernel saves
the whole range ($00–$7F) when user code stops and restores it when
user code runs again, so CSE's own ZP variables never meet the
user's.  Between runs, `m` and `.` on $00–$7F show and edit the
user's image, not CSE's live ZP.  Before the first run the image is
zero except the CPU port: `$00` = $2F, `$01` = $36.  That CSE's own
zero page is full ([zp.md](modules/zp.md): `ed_undo` at $7F) concerns
CSE only; it does not change what user code may use.  `$00`/`$01` are the CPU
port: see § 5.3.

### On m65: memory regions

A program run under CSE on the MEGA65 finds the machine a BASIC 65
program finds when `RUN` starts it — the *run premise* of
[memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode) —
as far as CSE can leave it so: the KERNAL's `SYS` map, an 8-bit
stack in page 1, and all memory the KERNAL does not use, except CSE's
one page in bank 0.  That includes everything BASIC 65 holds when it
runs — its base-page cells, its program text and variables, bank 1's
arrays and strings, the bitmap banks 4 and 5: BASIC 65 is gone while
CSE runs, so a program under CSE is the machine-code program of the
book's chapter 14, which "is free to use any region of Chip RAM that
would otherwise be used by BASIC" and must avoid only the KERNAL's
(14-12).  The one BASIC region CSE keeps is its bitmap-graphics base
page, `0.1F00–0.1FFF`: CSE's page.

| Region | Address | User code may use |
|--------|---------|-------------------|
| CPU port | `0.0000–0.0001` | Yes — swapped with the rest of the bank state (§ Zero page below) |
| KERNAL far-call cells | `0.0002–0.0009` | **No** — the KERNAL's: the parameters of `JSRFAR` / `JMPFAR` (bank, address, P A X Y Z; book I-30/31) |
| BASIC 65's base page | `0.000A–0.008F` | Yes — free (134 bytes): BASIC 65 is gone while CSE runs, and neither CSE nor the KERNAL uses them |
| KERNAL base page | `0.0090–0.00FA` | **No** — the KERNAL's: I/O status `$90`, the STOP key flag `$91`, the file and disk cells, the jiffy clock, the screen editor's character attributes, insert and scroll state up to `$FA` |
| Free base page | `0.00FB–0.00FF` | Yes — free (5 bytes), untouched by CSE and the KERNAL; the book's own example keeps a pointer at `$FD–$FF` (`PFKEY`, I-47) |
| Stack page | `0.0100–0.01FF` | § 4 — the stack's, from `$01EF` down to `$0128`; `0.0100–0.0127` are KERNAL cells (the map record `0.011C–011F` among them, § 5.5) |
| KERNAL and BASIC 65 variables, screen | `0.0200–0.15FF` | **In part, while CSE runs** — the book gives the whole block to the ROM (14-11) and guarantees none of it (14-13); BASIC 65's parts are free while CSE runs, the KERNAL's never: [*Low memory*](#low-memory-m65) below |
| Free for programs | `0.1600–0.1EFF` | Yes — the book's guaranteed free area (14-14); CSE touches it only at its edges, before a program runs (the boot stub's colours at `0.1EF0–0.1EFC`, read at the load) and at `Q` (the quit marker `0.1EFD–0.1EFE`) |
| CSE's page | `0.1F00–0.1FFF` | **No** — CSE's base page and resident stub; overwriting it breaks every break and return.  CSE refuses to write it (*The write guard*, below) |
| Program region | `0.2000–0.BFFF` | Yes — the user's; CSE writes it only when asked (`a`, `m`, `.`, `l`, `f`, `T`).  `workstart` = `$2000`, `workend` = `$BFFF` |
| Interface ROM | `$C000–$CFFF` | **No** — the KERNAL needs it there |
| I/O | `$D000–$DFFF` | Yes |
| KERNAL | `$E000–$FFFF` | **No** — must stay mapped while interrupts can occur |
| RAM behind ROM, I/O and KERNAL | `0.C000–0.FEFF` | Yes, through flat access or `MAP` — the rest of BASIC 65's program text and its scalar variables when BASIC runs; CSE does not use it |
| Shared top page | `0.FF00–0.FFFF` | **Not handed over** — reserved (book 14-11): the page shared across maps and bank switches by vectors, interrupt handlers and trampolines.  CSE does not use it; a program that does takes on those intricacies itself |
| DOS buffers | `1.0000–1.1FFF` | **No** — the KERNAL's; CSE refuses to write them |
| Bank 1 | `1.2000–1.F6FF` | Yes — BASIC 65's arrays and strings when BASIC runs; CSE never touches it |
| Colour RAM window, reserved | `1.F700–1.FFFF` | through the screen only |
| ROM banks | `2.0000–3.FFFF` | **No** — CBDOS, the interface ROM, the KERNAL, and CSE's code, data and source text; CSE refuses to write them |
| Banks 4, 5 | `4.0000–5.FFFF` | Yes — BASIC 65's bitmap graphics when BASIC runs; CSE never touches them (bitmaps, double buffering); in 80 × 50 the KERNAL's screen is at `4.0800–4.179F` |
| Attic RAM | `800.0000`+ | Yes — CSE never touches it |

**The write guard (m65).**  The table says what a program should
use; CSE's commands write wherever the user asks, the rows marked
**No** included, because the author of a machine-code program knows
the machine.  Reads are never refused.  A write — `m` with bytes, `.`,
`f`, `T`, the assembler — and a breakpoint are refused only where
they would stop CSE itself: CSE's page `0.1F00–0.1FFF`, the DOS
buffers `1.0000–1.1FFF`, banks 2–3 whole; a breakpoint also in
megabyte `$FF`, where a `$00` never reads back as a BRK.  The table
with its reasons, the exemptions and the C64's rule:
[memory_design.md § The write guard](memory_design.md#the-write-guard-m65);
the one definition is mem.s's `far_write_ok`
([mem.md](modules/mem.md#far_write_ok--far_bp_ok-m65-only)).

A run started at a flat address
(`j 4.2000`) **starts as `JSRFAR` starts a subroutine**: the same
fresh registers, with `$2000–$7FFF` mapped to the address's bank and
that map in the KERNAL's map record (§ 5.5), PC the address's low
word — in `X.2000–X.7FFF` of banks 1, 4 and 5
([repl.md § Far starts](modules/repl.md#far-starts)).

#### Low memory (m65)

`0.0200–0.15FF` is one block in the book's memory map — "KERNAL
variables and data", BASIC 65's among them (14-11) — and the book
guarantees no address in it across ROM versions (14-13); the ROMs do
move cells (the KERNAL's page-2 flag is `0.02AB` on 920413 and
`0.02A5` on 920421, the screen editor's cells end at `0.1149` and
`0.114B`).  BASIC 65 is gone while CSE runs, so its parts are free;
the KERNAL's are not.  By the ROMs' code (920413 and 920421: every
absolute reference of the KERNAL, the interface ROM and CBDOS, which
runs on bank 1 at `$0000–$1FFF`) and confirmed by recordings (a
session on M65Emu and in xmega65 — the REPL, the three modes, the
disk through CBDOS, a program's `BSOUT` / `GETIN` / `PLOT`, steps,
the jiffy IRQ — writes none of BASIC 65's cells; A2, 2026-11-27):

| Range | What | Under CSE |
|---|---|---|
| `0.0200–0.02A1` | BASIC 65's input buffer | free |
| `0.02A2–0.02BA` | a KERNAL flag; the keyboard queue (`0.02B0`) | **KERNAL** |
| `0.02BB–0.02F9` | BASIC 65's cells (the highlight colour `0.02D8`, the USR vector `0.02F8`) | free |
| `0.02FA–0.02FB` | the screen editor's autoscroll vector | **KERNAL** |
| `0.02FC–0.0313` | BASIC 65's cells and vectors | free |
| `0.0314–0.034B` | the vector table — through `VECTOR` (§ 5.4) | **KERNAL** |
| `0.034C–0.037F` | the open-file tables (to `0.0369`), then unassigned | **KERNAL** |
| `0.0380–0.03FF` | the KERNAL's RAM code: `JSRFAR`, `JMPFAR`, the map helpers | **KERNAL** |
| `0.0400–0.07FF` | the ROM monitor's work area and BASIC 65's run-time stack; `BOOT_SYS` loads a boot sector at `0.0400`; BASIC's sprite shapes from `0.0600` | free (a program that calls `BOOT_SYS` loses `0.0400–0.05FF`) |
| `0.0800–0.0FFF` | the screen (§ 2: clobbered), the sprite pointers `0.0BF8`, `0.0FF8` | **KERNAL** |
| `0.1000–0.115F` | the function-key macros (`0.1000–10FF`), the KERNAL's and the screen editor's variables, then unassigned | **KERNAL** |
| `0.1160–0.13FF` | BASIC 65's variables and DOS buffer | free |
| `0.1400–0.1411` | the screen editor's DMA list | **KERNAL** |
| `0.1412–0.15FF` | BASIC 65's DMA lists and graphics work areas | free |

The free rows add up to 2 439 bytes.  They are free **while CSE
runs** and on these ROMs; a program that also runs from BASIC 65 (and
returns to it) must leave them alone, and a later ROM may move the
KERNAL's cells: the guaranteed free memory is `0.1600–0.1EFF`.  CSE
never writes any of `0.0200–0.15FF` but the screen.

**A run starts as `RUN` starts a program:** in the `SYS` map, with
the registers `r` shows (initially `A X Y Z B` = 0 and P = `$20`: the
8-bit stack, interrupts on), and a return address on the stack that
the program's final `RTS` takes back to CSE — to `brk_stub` in CSE's
page, as BASIC's `SYS` returns through the KERNAL's page 3.  The
KERNAL's vectors differ from BASIC's in one way: BRK and NMI lead to
CSE's debugger.  BASIC 65 itself is gone while CSE runs; a program
that calls into BASIC 65's ROM code does not work under CSE.

**Zero page.**  Base page 0 is the program's and the KERNAL's, by
the rows above: `$0A–$8F` and `$FB–$FF` are the program's (139
bytes; `i` and the splash list them as `zp`), `$02–$09` and
`$90–$FA` the KERNAL's — the far-call cells by the book (I-30/31),
`$90–$FA` by the KERNAL's own use (operator, 2026-11-20): I/O status,
the STOP key, the file, disk and clock cells, and from `$F0` the
screen editor's character attributes, insert and scroll state.  The
recordings confirm the program's part: through a CSE session on
M65Emu (ROMs 920413 and 920421) and in xmega65 — output, `i`, `m`,
`d`, `.`, a program run that calls `BSOUT`, steps, the disk commands,
the 80 × 50 switch and the editor — no cell of `$0A–$8F` or `$FB–$FF`
changed (`test_m65_repl.py`, `test_m65_disk.py`,
`tests/emulator/test_m65_boot.py`).  `m` and `.` on `$00–$FF` show and edit
base page 0 itself, live, because CSE never writes it — except `$00`
and `$01`, the CPU port, which CSE swaps like the rest of the bank
state: there `m` and `.` show and edit the program's port, as on c64.
A program that sets `B` elsewhere has its base page there; `m` shows
memory by address, and `r` shows `B`.

**Addresses.**  An address is a **CPU address** (`AAAA`) or a
**flat address** (`H.AAAA`, with a dot):

- A CPU address is the 16-bit address the program sees *under its
  own bank state* — the `MAP`, CPU port and `$D030` a resume would
  install (the user map at a fresh start, whatever the program set
  since).  `m`, `.`, `d`, breakpoints and the steps reach the byte
  the program's CPU would reach there: a program that maps
  `$2000–$BFFF` elsewhere is shown what it sees
  ([platform_layer.md § Far memory](platform_layer.md#far-memory)).
- A flat address names physical memory, around `MAP`: every bank the
  table above gives the program — bank 1, banks 4 and 5, the RAM
  behind the ROMs, the Attic RAM — can be shown, edited, assembled to
  and disassembled ([repl.md § Banks](modules/repl.md#banks-m65)).
- CSE does not write a byte in `2.0000–3.FFFF` on the user's behalf,
  in either space (`;?range`).
- Breakpoints and step targets may lie in any memory the table gives
  the program, in any bank; a breakpoint belongs to its physical
  byte, whatever the map when it is hit.

**Stack.**  Shared as on c64 (§ 4), with its top at `$01F1`
(`STACK_TOP`, [platform_layer.md § Stack](platform_layer.md#stack)):
a fresh start pushes the sentinel at `$01F1`/`$01F0`, and the program
starts with SP = `$EF` — the SP and the return-address bytes a
`RUN`-started PRG finds — and 200 bytes of stack below the sentinel,
to `$0128`: the bottom of the page holds KERNAL cells (`0.0100–0105`
and `0.0110–0127` by the ROMs' code, the map record `0.011C–011F`
among them; the C65's design reserves up to `0.015C`).  A break needs
64 of the 200 (§ 4).  `$01F2–$01FF` stays unused.

**Quitting (`Q`)** is a Hypervisor reset.  This contract promises
nothing across it; the source text is lost (CSE warns when it is
unsaved).  CSE writes two bytes at `0.1EFD–0.1EFE` before it (the quit
marker, so the D81's boot stub ends at READY instead of starting CSE
again: [main.md § Exit path](modules/main.md#exit-path)).  Observed, not promised: banks 0, 4 and 5 keep what they
hold, bank 1 is cleared.

The state tiers on m65 are [§ 2 On m65](#on-m65)'s, the vector and
map hazards [§ 5.4](#54-on-m65)'s.

## 4. Stack contract

CSE and user code **share** the single 6502 stack page.  There is no
two-image swap; user→kernel and kernel→user transitions are flat
RTI/RTS-driven; their stack handling costs about 20 cycles (the
whole transition's cost, the c64 ZP swap and the m65 map capture
among it: [memory_design.md § Cost](memory_design.md#cost)).

### Layout at userland entry

A fresh start pushes the sentinel at the user's SP (`reg_sp`: the
stack top, $FF, unless changed with `r s:`; on m65 § 3), then an RTI
frame below it.  For `reg_sp` = $FF, just before the RTI:

```
$01FF  (brk_stub - 1) hi  ─┐  the program's top-level return address
$01FE  (brk_stub - 1) lo  ─┘
$01FD  PC hi  ─┐
$01FC  PC lo   │  RTI frame (popped by the RTI)
$01FB  P      ─┘
```

The user code starts with **SP = $FD**: 254 bytes of free stack
below the sentinel.  Its top-level RTS pops the sentinel and lands
at `brk_stub`, which ends the run cleanly.  A resume (`c`, `t`, `o`)
enters with SP at the user's `reg_sp` and pushes no sentinel — the
one from the fresh start is still in place.

User code may reset SP to $FF and claim the entire page; it then
overwrites the sentinel, and its top-level RTS must land somewhere
meaningful itself (or the program ends by a BRK or a jump).

**On m65** the stack is page 1 (`SPH` = `$01`) whenever a break can
occur — a breakpoint, a step, RUN/STOP+RESTORE: CSE reads the
KERNAL's frame there.  `E` does not change that: with `E` = 1 the
8-bit stack lives in the page `SPH` names, wrapping inside it, and
`SPH` survives `SEE` (recorded in xmega65, 2026-11-28; the golden
case `PHA SP=1A00 E`), so a break needs `SPH` = `$01` with `E` set or
clear.  A program may move its stack elsewhere
(`TYS`, or `CLE` and past the page) between breaks, with interrupts
on — the KERNAL's interrupt entry works on any stack in memory the
map shows (recorded, a 16-bit stack at `0.1701`, both ROMs) — but
not across a KERNAL call to `PRIMM` (it fixes its return address
through page 1), and it must be back in page 1 before a break can
occur.  `E` may be clear (a 16-bit stack that stays in page 1): `r`
shows it, `c` gives it back, a fresh start installs what `r` shows.  A break from another page is reported (`;!stk 0`) and ends
the session — and so is a break with SP at `$28` or below, whose stack
reaches the KERNAL's map record `0.011C–011F`: CSE must write its own
map there to call the KERNAL, which would overwrite either the
program's stack or CSE's own return address on it (an SP of
`$24`–`$28` lost the break entirely, the Maintenance pass of
2026-11-29) — (a break under a map that hides the I/O likewise, with
`;!map`, § 5.4) without reading the frame — `r` then shows the
previous break's registers, and the saved bank state is the run
premise's (as after a fresh start: the aborted capture is discarded,
so `m` reads through the user map) — CSE's stack back in page 1.
Nothing of CSE's is written on the way: the stub keeps its entry index
in its base page, not on the program's stack, and the handlers test
the stack's page before any `jsr` — so a stack in `$2000–$BFFF`, where
the CSE map holds CSE's own code, ends the session as cleanly as one in
`0.1600–0.1EFF`; the KERNAL's own frame lands in the program's RAM
under its map.

### What the kernel touches on the stack

When user code stops, the kernel runs on the stack below the user's
SP: the BRK frame, the handler, and every REPL command typed at the
break push there.  It never writes a byte above the user's SP —
the user's return addresses, pushed data and the sentinel survive,
so `c` can resume.  Bytes below the user's SP are scratch for the
kernel and must not be relied on across a break.

### Kernel stack budget

**User code must leave at least 64 bytes of stack below its SP** when
a break may occur.  The 64 bytes hold the BRK frame (6 bytes: 3 CPU,
3 KERNAL push; on m65 8 bytes: 3 CPU, 5 KERNAL push), the handler's
call chain, and the REPL commands typed at a break (`m`, `.`, `d`,
`r`, stepping), with margin.  Measured from `reg_sp`, the break and
the commands typed at it (`r`, `@`, `m`, `d`, `.`, `?`, `t`, `b`) take
38 bytes on c64 and 34 on m65, the deepest an expression (`?`):
`TestKernelStackBudget` (test_kernel_transition.py) and
`test_break_path_stays_within_64_bytes` (test_m65_repl.py) gate the 64.
On m65 the 64 bytes come out of the 200 above `$0128` (§ 3).

The deepest kernel path, the assembler, never runs on a break's
stack: `a` with a live session ends the session first (§ 1), which
resets SP to the stack top.  `tests/unit/test_asm_src.py::TestKernelStackDepth`
measures the assembler's depth from a fresh SP and pins ceilings: 80 B
for realistic programs, 208 B for the deepest line a source can hold —
LINE_MAX characters of nesting with an operator pending at every
level, 200 B on the c64, where a pending operator holds 8 bytes (the
shared operator engine's two return addresses and the left operand,
[expr.md](modules/expr.md)).  On m65 the deepest line (`1&1+1*(` ten
times, 75 characters) takes 190 B from `STACK_TOP`, lowest byte
`$0134` — above the KERNAL's page-1 cells (measured, M65Emu,
2026-11-29).  A `?` of such a line typed at a break needs the user's
SP correspondingly high; below, it can underrun — known, not gated,
and the deepest case only: the commands measured above stay within
the 64 bytes.

**Runtime warning**: on every return from user code,
`post_run_cleanup` checks `reg_sp`.  When the headroom is below 64 the REPL
emits `;!stk N` (N = the headroom in decimal — the bytes left below
the user's SP: `reg_sp` on c64; on m65 `reg_sp − $28`, the bytes above
the KERNAL's page-1 cells of § 3, `STACK_FLOOR` in platform.inc; an SP
at `$28` or below ends the session instead, § 4 above) before showing
the break result.  The
comparison is the same 64 on both: on m65 a break with SP in
`$28–$67` warns, where the kernel's pushes would reach the KERNAL's
cells (fixed 2026-11-29; before, the m65 compared `reg_sp` itself and
stayed silent down to `$40`).

User code that recurses to within the budget of stack exhaustion and
then breaks overflows the page: the kernel's pushes wrap below $0100
and corrupt the top of the stack page.  The break's own frame cannot
be stopped; the kernel only warns.  On c64 a frame that wraps past
`$01FF` (an SP of `$00`–`$07` at the break) is also read without the
wrap, so `r` shows wrong registers (the warning is printed); on m65
such a break ends the session (an SP at `$28` or below, above).

## 5. Interrupt vector and banking hazards

**The compliance principle.**  CSE is a KERNAL-compliant program: it
takes over the break and NMI entries outright — it is the debugger,
and serves every BRK and NMI itself (on m65 it installs them through
`VECTOR`, and swaps `IIRQ` at every break, § 5.4) — calls the KERNAL
through its jump table, and leaves the rest of the vector table as it
found it.  It expects the same of the program it runs.  A compliant
program *hooks* a vector — keeps the one it found, chains to it for
everything it does not serve, puts it back before it ends — and may
do so with any vector; CSE then does its job, because every call CSE
makes through the table still reaches the KERNAL.  CSE cannot defend
against a program that *rewrites* a vector instead: the KERNAL
dispatches CSE's own calls through the table — on c64 its `GETIN`
(`$032A`) and the disk commands' (`$031A–$0332`), on m65 every call
(`CHROUT`, `GETIN`, the disk calls, …) — so a vector pointed at the
program's code sends CSE into that code at the next break — under
CSE's banking, where it is not the program's code any more (on m65
`$2000–$BFFF` is CSE's; on c64 the program's RAM is there, but its
zero page is not).  A program that chooses to do this must ensure
CSE can still do its job: its handler must work under CSE's banking
and base page (c64: without `$00–$7F`; m65: code in `$1600–$1EFF` or
below, reached through bank 0), or the program must restore the
vector before any break can occur.  Otherwise it has made a run with
no debugger, as § 5.1 and § 5.2 describe for the break and NMI
vectors, and the loss is its own.  CSE does not detect the case: by
the time the vector fires, CSE is already lost.

Three classes of action will break the kernel's recovery guarantees:

### 5.1 NMI vector ($0318/$0319 RAM, $FFFA RAM under kernal-out)

Modifying the NMI vector breaks the **always-available RESTORE
escape hatch** — unless the new handler chains.  The NMI is CSE's
way back from runaway code: RUN/STOP+RESTORE breaks into the debugger
(at the prompt and in the editor: redraws), and
RESTORE alone returns to the interrupted code with nothing touched —
the handler reads the STOP key on the keyboard itself, so a program
running with interrupts off is covered
([main.md § NMI dispatch](modules/main.md#nmi-dispatch)).  On c64
RUN/STOP+RESTORE during a transition (a break being taken, a resume
or a step being entered, § 1) is ignored the same way; a `t N` chain
does two transitions a step, so aborting one may take a second
press.  A program
that takes the NMI over stays debuggable when its handler does what
the KERNAL's own does — serve its own sources, pass the rest on:

- **Install by chaining.**  Keep the vector found at `$0318/$0319`,
  write the new one with interrupts off, and put the old one back
  before the program ends.  On c64 a break leaves the program's
  handler in place, and the handler keeps working from the prompt as
  long as its code stays in memory; on m65 the vector is the
  program's only while it runs (§ 5.4).
- **Serve its own, pass on the rest.**  An NMI from the program's own
  source — CIA2 (`$DD0D` bit 7 set; reading `$DD0D` acknowledges it)
  — the handler serves and ends with `rti`.  Any other NMI — the
  RESTORE key — it passes on with `jmp (old vector)`, the stack and
  registers as it received them: P, PCL, PCH on top, A, X, Y live
  (the KERNAL's `$FE43` entry is `sei` · `jmp ($0318)`).  A handler
  that passes its own NMIs on as well has made every one of them a
  RESTORE to CSE: with RUN/STOP held the next one breaks (a CIA2
  timer at 1 kHz breaks inside the millisecond — seen on a MEGA65,
  2026-11-29, the break where the program spent its time, the
  KERNAL's GETIN).
- **Expect RESTORE to stall CIA2.**  RESTORE holds the NMI line low
  for as long as the key is down — tens of milliseconds — and an NMI
  CIA2 raises in that window makes no edge: no handler runs, the flag
  stays set, and after the key CIA2 holds the line itself until
  `$DD0D` is read.  A program driven by CIA2 NMIs therefore reads
  `$DD0D` outside its handler too (a poll in its main loop, at the
  cost of the one event the poll takes), or its NMIs stop at the
  first RESTORE tap (seen on a MEGA65, 2026-11-29: a CIA2 timer at
  1 kHz, serving or chaining alike, stalled until a read; the
  emulators deliver edges only and cannot show it).  CSE's own case
  of the same stall — an NMI CIA2 raised while CSE had the machine —
  is the `$DD0D` read every resume makes (§ 2 On m65, *Compromised*).
- **Keep the path reachable** while the program runs: the NMI cannot
  be masked, so `sei` protects nothing.  With the KERNAL banked out
  the CPU takes `$FFFA` in RAM, CSE's entry (§ 5.3): a program that
  writes its own handler there chains from it the same way.

A handler that does not chain makes the run a deliberate "no
debugger" run: RUN/STOP+RESTORE no longer enters the debugger from
runaway code, and the user must reset to recover.

### 5.2 IRQ/BRK vector ($0316/$0317 RAM, $FFFE RAM under kernal-out)

Modifying the IRQ/BRK vector breaks **debugger breakpoints** and the
**clean userland exit** (`brk_stub`).  After a custom IRQ vector is
installed:

- BRK at a breakpoint slot routes to the user's handler instead of
  the debugger.
- User's top-level RTS lands at `brk_stub` and BRKs, but the user's
  handler sees the BRK rather than the kernel.

A program that takes `$0316` keeps the debugger by passing every BRK
on to the vector it found there (`cse_brk_handler`, the KERNAL's
A, X, Y already pushed).  One that takes the RAM `$FFFE` with the
KERNAL banked out sees IRQs and BRKs alike: it passes BRK frames
(B=1) on to the vector it found there (`cse_brk_handler_early`) and
serves IRQ frames (B=0) itself.  Otherwise it accepts the loss of
debugger support.  The IRQ vector `$0314` is the program's: CSE
leaves it alone, and the KERNAL's IRQ entry never sends a BRK there.
It stays the program's at a break: on c64 a handler the program
installed keeps running while CSE has the machine, on CSE's zero page
and with CSE's screen — so a handler that is to survive a break (or
is left behind by a program that ends without restoring `$0314`)
chains to the KERNAL's handler, uses no cell in `$00–$7F`, and
touches nothing of the screen (*The compliance principle*, above).
On m65 `IIRQ` is swapped with the bank state (§ 5.4) and a program's
IRQ handler stands still at the prompt.

### 5.3 ROM banking ($01)

Modifying $01 with kernal banked out is recoverable as long as the
$FFFE/$FFFA vectors remain pointed at CSE's entries (the standard
layout): an IRQ fired during the kernal-out window hits the IRQ/BRK
early entry, which detects the kernal-out state (by the very fact of
being reached from a RAM-resident vector), banks kernal in for the
KERNAL's IRQ body, and restores `$01` to exactly the interrupted
code's value before the final RTI — KERNAL out with I/O in (`$35`)
stays `$35`; an NMI reaches `cse_nmi_handler`, which reads the STOP
key with the I/O shown and then puts `$01` back (RESTORE alone) or
saves it with the user's ZP (a break).

But if user code combines:

- Banking kernal out, AND
- Repointing $FFFE or $FFFA to a non-CSE handler that does not bank
  kernal back in,

then an IRQ in that window will execute the RAM under the KERNAL (or RAM
bytes from the user's handler that doesn't know to bank).  This is
not recoverable by CSE; warm start or hardware reset required.

**BASIC ROM may be banked in.**  A program may set `$01` to `$37`
(the C64's stock value — `lda #$37 / sta $01 / rts` is a common way
to end) or any value with LORAM and HIRAM set: the code CSE runs
while the program's `$01` is live — the break's entry and capture,
the resume's last steps, `brk_stub` — lies below `$A000` (the
`BORDER` segment, [build_system.md § Main build pipeline](build_system.md#main-build-pipeline)),
where no ROM can cover it.  A break, a clean exit and a resume work
under BASIC ROM as under RAM; the rest of CSE runs once the break's
`zp_exchange` has put `$36` back.

The rule of thumb: **changes to the IRQ/NMI vectors and to kernal
banking are individually safe but combined dangerously**.  The
kernel's invariant is "vectors at $FFFE/$FFFA always point at code
that is reachable in the current banking state."

### 5.4 On m65

The KERNAL's vector table ([platform_layer.md § Vectors](platform_layer.md#vectors))
replaces the C64's page-3 vectors and RAM shadows; the hazards are
stated in its terms.

- **`IBRK` and `INMI`** (vector-table offsets 2 and 4) lead to CSE's
  resident stub.  A program that replaces them through `VECTOR` (or
  writes the table) loses breakpoints, the clean exit and the
  RUN/STOP+RESTORE escape as in § 5.1 and § 5.2; a program that wants
  its own BRK handling chains to the vector it found there.  `IIRQ`,
  `IBRK` and `INMI` are the program's while it runs, as they are
  BASIC's program's; at a break CSE puts the cold start's in their
  place (the KERNAL's IRQ handler, CSE's BRK and NMI entries) and the
  resume puts the program's back, so the program's interrupt code
  never runs under CSE's map (where `$2000–$BFFF` is CSE's own code:
  a handler there would run CSE's bytes — recorded for `IIRQ`, the
  session lost), and at the prompt RESTORE reaches CSE whatever the
  program installed.  A fresh start gives the cold start's.  The rest
  of the table — `IBSOUT`, `IGETIN`, the
  editor's and the file vectors — is the program's throughout: CSE
  calls the KERNAL through them at every break (its `CHROUT` for the
  screen's charset, among others), so a program that rewrites
  one of them must keep the code it points at reachable and correct
  under the CSE map, or restore the vector before a break (*The
  compliance principle*).  A program's CIA2 NMIs resume after a
  break with the next one CIA2 raises (§ 2 On m65, *Compromised*);
  after a RESTORE tap they resume with the program's own next read of
  `$DD0D` (§ 5.1, *Expect RESTORE to stall CIA2*).
  An NMI handler chains
  to `INMI` as § 5.1 describes, with the KERNAL's frame in place — its interrupt entry
  pushed A, X, Y, Z, B above P, PCL, PCH and set `B` = 0 — and the
  map as the entry left it.
- **CSE's page** (`0.1F00–0.1FFF`: the base page and the stub) must
  survive: every break and every return passes through the stub, and
  a program that overwrites it breaks both.
- **`MAP`, the CPU port and `$D030`.**  A program may map and bank as
  it likes while it runs; the debugger captures all three at a break
  and installs them again at the resume (§ 2 On m65).  What a break
  needs is only that it can reach CSE: the KERNAL mapped at `$E000`
  while interrupts can occur (its interrupt entry and the vector
  fetch run under the current map — book 14-23) and CSE's page
  visible at `$1F00` (block 0 unmapped) — a program that maps either
  away cannot break, as it could not take an interrupt under BASIC
  65.  A break while the program's `MAP` covers block 6
  (`$C000–$DFFF`, hiding the I/O) is taken, but its bank state cannot
  be captured — the Hypervisor's `hyppo_get_mapping` needs the I/O —
  so it ends the session with `;!map` (`c` has nothing to resume, and
  `r` shows the previous break's registers, § 4), and the stub's I/O
  stores (`$D02F` twice, `$D640`) land in the program's RAM behind
  them.  A map with block 6 on the I/O itself (megabyte `$FF`,
  `FFD.3000`) is no such break: the upper half's blocks 6 and 7 share
  one offset and one megabyte, so that map has no KERNAL at `$E000`
  and cannot take an interrupt (above) — unless `$D030` maps the ROM
  at `$E000` over an unmapped block 7, which is not probed (TODO).  RUN/STOP+RESTORE needs the I/O at `$D000` as well (the STOP
  key is read through `SCANSTOPKEY`, as the KERNAL's interrupt
  handling reads the I/O, in the keyboard column the KERNAL leaves
  selected, `$DC00` = `$7F`, which a program that scans the keyboard
  itself puts back), and an NMI can always occur: a map without the
  KERNAL, the I/O or block 0 — even behind `sei` — cannot be broken
  into while it is current.  The capture runs the Hypervisor's
  `hyppo_get_mapping`, so a break costs one Hypervisor trap.  From
  the stub's switch to the CSE map to the end of the bank state's
  capture the break is held (`MAP` … `EOM`): no NMI or IRQ is taken,
  so a program's own NMI handler is reached only while the program
  runs, and the state `c` resumes is never half captured.  **Limit:**
  the stub's capture before its first `MAP` — about twenty
  instructions under the program's map — is not held; a second
  RUN/STOP+RESTORE (or a program's own CIA2 NMI) arriving there with
  RUN/STOP held nests a second capture, and the resume may install the
  premise's port instead of the program's.  Reopen if a program class
  meets it (an NMI-driven sample player broken into by hand).
- **`E` and the stack page.**  A break needs the stack in page 1
  (§ 4); CSE sets `E` at every break and runs on the 8-bit stack.
  The program's `E` may be clear: a break captures it in `reg_p`, and
  the resume and a fresh start install what `r` shows.  A
  private stack outside page 1 for programs was weighed in A2
  (2026-11-27) and not built: ~85 bytes for a stack in
  `0.0000–0.1EFF`; a stack anywhere the program maps would need more
  stub code than CSE's page holds
  ([TODO.md § Ideas](TODO.md#ideas)).

### 5.5 On m65: memory maps and KERNAL calls

The CPU cannot read `MAP`, so the KERNAL keeps the map it is called
from in its **map record**, `0.011C–011F` (A X Y Z as `MAP` takes
them).  BASIC 65, `SYS` and `JSRFAR` write it when they set a map up;
the KERNAL's map-switching paths — the disk calls through CBDOS
(`LDQ $011C` · `MAP` at `2.CBF6`) and the KERNAL's own (`3.F263` on
920413, `3.F2C2` on 920421) — read it to restore the caller's map
before they return.  The book does not name the record; its address
and use are recorded on both ROMs ([platform_layer.md § User
transitions](platform_layer.md#user-transitions)).  Under CSE the
record holds the program's map while the program runs — the user map
at a fresh start, whatever the program wrote since — and the debugger
captures it at a break and installs it at the resume (§ 2 On m65).
An NMI inside such a switch would fetch its vector through the switched
map; for CSE's own disk commands this does not arise: `s` of 12 KB, `$`
and `l` of 12 KB from the D81 never reached the KERNAL's map-switching
path (a breakpoint on it for each command's whole run, `3.F2C2` on
920421, `3.F263` on 920413), the load never showed a map but the CSE
map (570 pause samples), and `1.0318` stayed `$00` — recorded in
xmega65 on both ROMs, 2026-11-28.  A program's own disk calls are its
business under the compliance principle (§ 5).

A program that changes the map and calls the KERNAL **must**:

1. **Call the KERNAL from the record's map.**  At every call
   `$0000–$1FFF` → `0.0000`, `$E000–$FFFF` → `3.E000` and `B` = 0
   (book I-3), and the CPU's map the one the record holds: a call from
   another map can return under the record's map, with the calling
   code mapped away.
2. **Run code in another bank through `JSRFAR`** (`$FF6E`).  It writes
   its map into the record for the call and restores the caller's on
   return, so the code it calls may use the whole KERNAL API, the disk
   included (recorded: `test_m65_map_record.py`).  The window is
   `X.2000–X.7FFF`; the called code does not run `MAP` itself.
3. **Keep a map of its own across KERNAL calls only** by switching to
   the record's map around each call — through a trampoline in
   `0.1600–0.1EFF`, which every KERNAL map leaves in bank 0 — or by
   writing its map into the record while it is active and restoring
   the previous value when it leaves it, as `JSRFAR` does.
4. **Change the map only between `MAP` and `EOM`** (interrupts held),
   from code visible under both maps, and keep `$E000–$FFFF` →
   `3.E000` in every map that runs with interrupts on (§ 5.4); its own
   interrupt handlers live in `0.1600–0.1EFF` and are installed
   through `VECTOR`.
5. **Return with `RTS` in the map it was started in**, `B` = 0, and
   not rely on KERNAL calls after `JMPFAR`, whose use of the record is
   not established.

A program started at a flat address (`j 4.2000`) is in
rule 2's position from its first instruction: CSE has done what
`JSRFAR` does, the record holds its map, and it may call the KERNAL.

Data in other banks needs no remapping at all: `[zp],z` (32-bit
base-page pointers), DMA, or the KERNAL's `LDA_FAR` / `STA_FAR` /
`CMP_FAR` leave the map — and the record — alone.  Not yet recorded:
nested `JSRFAR` calls, which calls reach the KERNAL's own restore
site, and the IRQ handler's map switch for `SYS TO …,I1`.

## 6. KERNAL-as-terminal affordance

Because CSE leaves the kernal functional and the REPL writes through
the kernal's screen conventions, **user programs can treat the REPL
as a terminal**:

- `jsr CHROUT` ($FFD2) writes a character at the current cursor —
  the same cursor the REPL is using.  Output appears interleaved
  with subsequent REPL output, naturally flowing into the log: the
  REPL goes on at the row below the program's output, wherever on the
  screen the command was typed.  On the MEGA65 CSE keeps its own
  cursor cells and reads the KERNAL's cursor back on every return
  (repl.md § hygiene_after_userland); a program that leaves a KERNAL
  window set (`ESC T` / `ESC B`) has that cursor counted inside its
  window, and CSE's reset to the full screen comes after the read.
- `jsr CHRIN` ($FFCF) reads from the same keyboard queue the REPL
  uses.
- `jsr GETIN` ($FFE4) reads the same queue without waiting.

This makes CSE a host environment for "just print debug messages"
style development.  Typed into the editor (local labels are written
`.name` and belong to the global label before them):

```asm
main:
        ldx #0
.l:     lda msg,x
        beq .done
        jsr $ffd2            ; chrout
        inx
        bne .l
.done:  rts                  ; clean exit → back to the REPL

msg:    .str "hello, world", 13, 0
```

After `a` and `g`, the REPL reads:

```
0800:g
hello, world
; rts
r pc:0800 a:00 x:0d y:00 s:ff nv-BdiZc
0800:
```

The program's output comes first; `; rts` reports the clean exit
through `brk_stub`, and the register line shows the state the
program returned with.

This is an intentional affordance, not a leak.  The userland contract
documents it as supported behaviour: CHROUT/CHRIN/GETIN work, and
their output integrates with REPL display.

## 7. Practical guarantees, summarised

When user code is `j`/`g`/`c`/`t`/`o`-launched, it can rely on:

1. The screen is in text mode with the lower/upper-case charset,
   CSE's theme colours (on m65 at a fresh start; a resume gives the
   program's border, background and palette bank back, § 2 On m65),
   and the IRQ running (at the jiffy rate, unless the program changed
   CIA 1's timer or, on c64, `$0314`: § 2, § 5.2).
2. `JSR $FFD2` (CHROUT) writes to the visible REPL cursor.
3. CPU registers and ZP $00–$7F are what the previous break left, as
   edited with `r` (registers) and `m`/`.` (ZP).
4. The kernel never writes a byte above the user's SP.
5. RUN/STOP+RESTORE will break into the debugger; RESTORE alone
   does nothing; a program with its own NMI
   handler keeps both by chaining — serving its own NMIs, passing on
   the rest; passed on, its own NMIs break too while RUN/STOP is held
   (§ 5.1).
6. A top-level RTS returns cleanly to the REPL (unless the program
   overwrote the sentinel, § 4).
7. The workspace ($0800–workend) is the user's; CSE writes it only
   when asked.

On m65 every item holds, read so: item 1 in the current text mode
(§ 2 On m65); item 3 for base page 0, which CSE does not swap (the
port aside); item 7 with the program region (`$2000–$BFFF`) as the
workspace.  User code on m65 **must** keep CSE's page
(`0.1F00–0.1FFF`), the KERNAL's base page (`$02–$09`, `$90–$FA`) and
its rows of `0.0200–0.15FF` (§ 3 *Low memory*), `IBRK` and `INMI`, the
KERNAL mapped at `$E000` and block 0 unmapped, and the stack in page 1
(`SPH` = `$01`) at a break (§ 4), and call the KERNAL only from the map
its map record holds (§ 5.5).

User code **must**:

1. Preserve $80–$FF (except `$FB–$FE`), $0200–$02A6, $0300–$0333
   (but for a vector it hooks, item 5).
2. Not overwrite the source text or the CSE runtime (workend+1 to
   $CFFF), nor the RAM under the KERNAL ($E000–$FFFF: CSE's tables
   and cold code); keep nothing in $D000–$D3E7 across opening the
   editor.
3. Leave at least 64 bytes of stack headroom if a break may occur.
4. Not leave the kernal banked out across an IRQ if it has also
   redirected $FFFE/$FFFA away from CSE handlers.
5. Hook the KERNAL's vectors, not rewrite them (§ 5, *The compliance
   principle*): a vector it changes still reaches the KERNAL for what
   the program does not serve, or is put back before a break; an IRQ
   handler that outlives a break on c64 uses no cell in `$00–$7F`.

Beyond these, user code is free.

## 8. Cross-references

- [design_cse_as_kernel.md](design_cse_as_kernel.md) — design rationale
- [memory_design.md](memory_design.md) § Stack contract — the kernel side
- [modules/main.md](modules/main.md) — `cse_brk_handler`,
  `cse_nmi_handler`, `setup_interrupts`, the warmstart entry points
- [modules/debugger.md](modules/debugger.md) — `run_user`,
  `brk_stub`, register save/restore, the gate matrix
