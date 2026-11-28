# Testing — TDD Method and test framework conventions

**Template:** [subsystem](templates/subsystem.md)

## Test tiers

CSE tests fall into four explicit tiers that reflect the module
architecture.  A test lives in exactly one tier; the tier is
determined by the module's dependency profile, not by the test's
size or shape.  Tier I runs the C64 builds on `C64Emu` and the m65
build on `M65Emu` ([§ M65Emu](#m65emu--the-m65-integration-harness)).
Tier X runs the m65 build in xmega65: what M65Emu does not model (the
boot, the Hypervisor, the disk drive), typed sessions whose screens
must equal M65Emu's, and the recordings M65Emu is checked against.

### Tier U — Unit (module + "linking down")

A module is **unit-testable** when its transitive dependency
closure contains only strictly lower-layer modules (plus acyclic
forward intra-layer edges — see
[architecture.md § Dependency Rules](architecture.md#dependency-rules)).
Link a bundle of [module + closure] with a minimal stub for
linker scaffolding (`__BORDER_RUN__`, test entry point, BSS buffers),
and exercise via bare `py65.MPU` — no KERNAL ROM, no BASIC header,
no loader, no interrupt vectors.

Tests live in `tests/unit/`.  One pytest file per module (or
per bundle — the `asm_core` bundle groups tightly-coupled
neighbours).

**m65 bundles.**  `dev/m65_macros_test.s` (with
`tests/unit/test_platform_m65.py`) runs `platform.inc`'s m65 macro
bodies.  `tests/unit/test_breakpoints_m65.py` links zp.s + mem.s +
breakpoints.s the same way.  The `asm_core` and `dasm` bundles have an
m65-45gs02 variant (`conftest.M65_CONFIGS`), linked by
`dev/m65_test.cfg`, loaded by `load_into_emu()` with the base page at
`0.1F00` and run by `asm_dasm_runner`'s M65Emu path with B =
`CSE_BP`.  All of them run on M65Emu's CPU, `MPU45GS02`
([§ M65Emu](#m65emu--the-m65-integration-harness)), in *clean* mode:
it admits, within CSE's own code, the 6502's documented opcodes plus
the opcodes of the raw-byte macros in `src/m45_ops.inc`, and any other
opcode there stops the test.  That is the run-time half of the
clean-6502 rule; the static half is an audit test that refuses a
45GS02-only opcode emitted outside `m45_ops.inc`.

**Platform-layer gates** ([platform_layer.md § Gates](platform_layer.md#gates))
are static Tier U tests in `tests/unit/test_platform_audit.py`:

- *The literal audit* — `dev/audit_platform_literals.py` over `src/`:
  no ROM address, KERNAL cell, I/O register, screen or colour base or
  banking value outside `src/platform.inc` and the seams' platform
  bodies: zero sites.  The audit itself is pinned by unit tests on
  small synthetic sources.
- *The base-page check* — the same tool: no absolute-mode access to
  a CSE base-page symbol (zp.s's zero-page exports outside its
  `.ifdef PLATFORM_C64` blocks — the m65 base page — and their
  aliases), nor a
  16-bit pointer to one, unless written `BP_ABS(sym)`
  ([platform_layer.md § Base page](platform_layer.md#base-page));
  zero, with unit tests on synthetic sources.
- *The stack-top check* — the same tool: no literal `#$FF` loaded and
  then put in SP (`txs`) or `reg_sp` by the next instruction; the
  stack top is `STACK_TOP`
  ([platform_layer.md § Stack](platform_layer.md#stack)); zero, with
  unit tests on synthetic sources.
- *The raw-byte audit* — the same tool: outside `src/m45_ops.inc`,
  every `.byte` in an opcode position starts with a literal 6502
  opcode (`dev/instruction_set.py`'s 6502 rows); a signature byte
  after `brk` and data after a transfer are not decoded
  ([platform_layer.md § Raw-byte instructions](platform_layer.md#raw-byte-instructions));
  zero, with unit tests on synthetic sources.  The macros themselves
  are pinned by `tests/unit/test_m45_ops.py`: each assembles to the
  compendium's encoding of the instruction it names.
- *The KERNAL-call check* — the same tool: no bare `jsr` or `jmp` to
  a KERNAL jump-table entry (platform.inc's `$FFxx` names) outside
  platform.inc and loader.s — every call is a `KCALL` / `KJMP`
  ([platform_layer.md § KERNAL calls](platform_layer.md#kernal-calls));
  zero, with unit tests on synthetic sources.

This is **bundled unit testing** (see [glossary.md § Process](glossary.md#process)):
a CSE-specific variant of Martin Fowler's *sociable unit testing*,
where the SUT runs against its real transitive dependencies instead
of mocks.  Stubs provide linker scaffolding only — never behaviour.
The codebase's stratified shape makes this cheap: a bundle is a
downward slice through the dependency DAG, so every test cell
exercises real code on real code without combinatorial blow-up.

### Tier I — Integration (C64Emu / M65Emu + full PRG)

A test graduates to Tier I when any of the following holds:
- Crosses the Layer-5 `main ↔ repl` cycle — these cannot be
  isolated topologically, only co-exercised.
- Requires the runtime environment: KERNAL ROM, interrupt
  vectors, banked memory, screen RAM at `$0400`, BASIC
  header + loader relocation.
- Exercises multi-module state transitions that depend on
  cold-init wiring (flag seeds, vector patches, dbg_init seed
  values).
- Inspects observable behaviour (screen-RAM contents, key
  dispatch, command prompts, disk I/O through KERNAL).

Tests live in `tests/integration/`.  All go through the
`C64Emu` harness (C64 builds) or the `M65Emu` harness (m65 build)
+ production/debug PRG fixture; no per-test build systems, no stubs
beyond what the harness provides (real KERNAL, real memory map).

### Tier X — xmega65 (m65, automated)

What M65Emu does not model, and the reference M65Emu is checked
against.  A test that needs the MEGA65's boot, its hypervisor or its
disk drive, that checks a typed session's screens against M65Emu's, or
that records the 45GS02's behaviour for M65Emu's golden files, runs in
xmega65 (Xemu's MEGA65 emulator), driven by
`tests/xmega65.py` (which also holds what the golden-file recorders
share — the recording session and the file writer — and what the Tier X
tests share: `missing()`, `PER_ROM` / `snapshot_dir()`, a module
fixture per ROM that has an M65Emu snapshot):

- **Start:** headless at full speed (`-headless -sleepless
  -skipconfigfile -besure`), the PRG through `-prg` with `-prgmode
  65` (xmega65 loads and `RUN`s it in MEGA65 mode — `XMega65(work,
  prg=…)`) or the D81 through `-8` with `-autoload`.
- **SD card:** a copy-on-write clone (`cp -c`) of the configured SD
  image in xmega65's data directory, never the image itself.  An
  empty virtual SD card stops at the MEGA65's first-boot onboarding
  screen.  A wanted ROM (`XMega65(work, rom=…)`) goes onto the
  clone's FAT partition as `MEGA65.ROM` (`mcopy`, at the partition's
  offset from the clone's MBR) and xmega65 starts with `-romfromsd`;
  the ROM it booted is checked against the one given.
- **Input and state:** the `-uartmon` socket (monitor commands:
  `r` registers, `m` / `M` memory read (16 / 256 bytes; read in `t1`,
  where the monitor answers at once), `s` memory write, `g` go, `t1`/`t0`
  trace mode on/off, an empty line one step in trace mode, `b`
  breakpoint — a hit is reported unprompted, after one more
  instruction).  The monitor cannot type a key: `addkeys()` plants a
  driver in bank 0 that `ADDKEY`s the keys into the KERNAL keyboard
  buffer and returns to where the CPU stopped; `type_key()` types one
  key and runs on to the program's loop until the key is taken — the
  KERNAL's buffer count (`$D0`) 0 and the program's own lookahead
  empty — since a stop at the loop alone can come before the KERNAL
  hands the key over (ROM 920421 after a mode switch, 2026-11-27).
  `s` and `m` address
  linear (28-bit) memory; the CPU's mapped view is the `777xxxx`
  range.  The socket path is relative to the run directory, because a
  Unix-domain socket path is limited to 104 characters and xmega65
  exits when it cannot bind.
- **Output:** `-dumpscreen`, `-dumpmem`, `-screenshot`, written when
  the test ends xmega65 with SIGTERM.

Tests live in `tests/emulator/`, outside pyproject.toml's
`testpaths`, so a plain `pytest` never starts xmega65; they run by
path (`pytest tests/emulator`), and are skipped, with the reason, when
`$(XMEGA65)` (the driver reads the `XMEGA65` environment variable) or
the SD image is absent.  Boot to the prompt takes about 5–8 s, so
Tier X holds end-to-end runs on the real machine and the recording of
M65Emu's golden files, not sweeps; the sweeps run on M65Emu.
xmega65 is an emulator: an answer it gives to a hardware question
(TODO O1, O3) is provisional until the hardware confirms it.

### Tier M — Manual (VICE / xmega65 / hardware)

Timing-dependent, audible, visual, or real-I/O behaviour that
py65 cannot faithfully simulate: SID audio envelopes, VIC-II
raster effects, real 1541 drive timing, keyboard autorepeat
rhythms, thermal quirks.  Not automated.  Verified in VICE (C64
builds), xmega65 (m65) or on hardware — a C64 or the MEGA65;
documented in the relevant module's Caveats section.

### The tier-boundary signal

**If a test needs to manually stub out KERNAL calls, it's in the
wrong tier.**  Either link the real KERNAL via C64Emu or M65Emu
(Tier I), run the MEGA65 in xmega65 (Tier X, m65),
or write the test at a level where the KERNAL doesn't matter
(Tier U — pure data structures, pure arithmetic, pure parsing).

Per-module assignment is enumerated in the
[per-module tier table](#per-module-tier-assignment) below.

## M65Emu — the m65 integration harness

`tests/m65emu/` runs the m65 build on the real MEGA65 KERNAL inside
py65, as `C64Emu` runs the C64 builds on the real C64 KERNAL.  It is
built in three layers.

**Layer 1 — the CPU, `MPU45GS02`** (`tests/m65emu/mpu45gs02.py`).
A subclass of py65's 6502 MPU for its interface only — its register
names, `memory`, `step()`, `reset()`, `irq()`, `nmi()` and
`processorCycles` — with its own instruction table in place of
py65's (py65's inherited instruction helpers are unused, and wrong
for this CPU), implementing the whole 45GS02:

- all 256 4510 opcodes, including the 16-bit branches, `BSR`,
  `RTS #n`, the word operations (`INW`, `DEW`, `ASW`, `ROW`, `PHW`),
  `NEG`, `ASR`, and `MAP`/`EOM` with their interrupt latch (`MAP`
  with `X` = `$0F` or `Z` = `$0F` selects a megabyte instead);
- the registers `A X Y Z B`, the 16-bit `SP` (8-bit while the `E`
  flag is set; `PLP` and `RTI` never load `E`), and every zero-page
  access offset by `B`;
- the 45GS02 prefixes, executed as the CPU executes them: `$42` is a
  `NEG` and `$EA` an `EOM`, one step each, leaving a prefix state the
  next opcode reads — `NEG NEG` makes it a Q (32-bit `AXYZ`)
  operation, `EOM` makes a `(zp),Z` operation flat (`[zp],Z`, a
  28-bit pointer), both make a flat Q operation.  An opcode without a
  row for the prefix state runs as the plain opcode; interrupts wait
  while a prefix is pending, as between `MAP` and `EOM`.  The
  compendium's reserved Q rows (`RESQ`, `RSVQ`) and `NEG NEG NEG`
  raise instead of guessing.

Its decoder is built from the MEGA65 compendium's instruction tables,
`tests/fixtures/mega65_instruction_set.csv` (bbbc64's
`dev/mega65_opcode_extract.py` output, copied unchanged), not from
`dev/instruction_set.py`, so the emulator does not share the tables
the assembler is generated from: `tests/m65emu/isa.py` turns each row
into a decode key (the prefix bytes and the opcode) whose mnemonic and
mode select a semantic and an addressing routine; one routine serves
an operation at every width it comes in (8 bits, the 16-bit word
shifts, the 32-bit Q forms).  Cycle counts are not part of its
contract: `processorCycles` counts steps, one per instruction.  In *clean* mode it admits, while the PC is in the
regions it is given (CSE's code window and its bank-0 page on the m65
build; the whole bundle for a Tier U bundle), only the 6502's 151
documented opcodes and the decode keys it is given — the
`m45_ops.inc` macros', which `tests/m65emu/m45_ops.py` derives by
assembling them ([§ Tier U](#tier-u--unit-module--linking-down))
— and raises `UncleanOpcode` on anything else there.  The regions are
ranges of the flat space, so the test is by the code's flat home:
user code at a CPU address the CSE map gives to CSE's code runs
unchecked under the user map.  Outside those regions — the MEGA65
KERNAL, which uses 4510 opcodes — every opcode runs.  `clean=True`
is the whole space.

It reads and writes through `memory[addr]` (the CPU's 16-bit view)
and `memory.read_flat()` / `memory.write_flat()` (the 28-bit space),
and asks `memory.flat_of(addr)` for the flat address a CPU address
reads from (clean mode's test of the PC; `None` for an I/O register).
`FlatRAM` is the plain memory its Tier U tests run on (the CPU view is
the first 64 KB of the flat space); `M65Memory` is the real layout.

The recordings `M65Memory` is built from are also the oracle of the
monitor's CPU lens: `tests/integration/test_m65_lens.py` sets each
banking state of `m65_mem.json` as the program's bank state in CSE's
base page, calls `far_user` / `far_user_w` on each probed address (one
per 4 K page),
and compares the translation with the read and write targets the
recording holds — 26 of its 29 states: the three VIC-II-personality
states are skipped, as CSE's runs keep the MEGA65 personality
([mem.md § far_user](modules/mem.md#far_user-far_user_w-m65-only)).

**Layer 2 — the memory layout, `M65Memory`**
(`tests/m65emu/memory.py`).  The object `MPU45GS02` reads and writes
through, as `C64Emu`'s `BankedMemory` is for py65 (the memory
protocol of layer 1: `memory[addr16]`, `read_flat()`, `write_flat()`, `flat_of()`):

- **The flat store** (28-bit): 384 KB chip RAM with the ROM image at
  `$20000`–`$3FFFF`, colour RAM at `$FF80000` (32 KB; its first 2 KB
  is the same memory as chip RAM `$1F800`–`$1FFFF`), the four I/O
  windows `$FFD0000`–`$FFD3FFF` (each the one register bank the CPU
  view's I/O page shows), attic RAM at `$8000000` (sparse).  Flat `$0`
  and `$1` are RAM: the CPU port is in the CPU view only.  Both
  recorded (`m65_mem.json` `flat_io`, `flat_port`).  While ROM
  protection is on — as after boot — writes to `$20000`–`$3FFFF` are
  dropped, flat or mapped.
- **The CPU's 16-bit view**, per 4 KB page, in the hardware's order:
  1. `MAP` (per 8 KB block, lower half `$0000`–`$7FFF`, upper half
     `$8000`–`$FFFF`): a mapped block reads and writes megabyte +
     ((offset + address) & `$FFFFF`) — the offset wraps inside its
     megabyte.
  2. Banking, from the CPU port's configuration ((`$01` |
     ~`$00`) & 7, the C64's table) and the ROM bits of `$D030`
     (`$8000`, `$A000`, `$C000`, `$E000`) — written in the VIC-III or
     VIC-IV I/O mode, and still banking after a switch to VIC-II: a
     ROM page reads `$20000` + address — at `$D000` the character ROM
     — and writes the RAM under it; an I/O page is `$D000`–`$DFFF`.
  3. Otherwise RAM, address = flat address.
- **The CPU port**: `$00` (direction) and `$01` (data) exist only in
  the CPU's view; flat `$0`/`$1` are plain RAM.  While `MAP` covers
  block 0 the port is hidden: `$00`/`$01` are then the mapped memory.
- **The I/O page**, in the mode the `$D02F` key selects (`$47 $53`
  VIC-IV — the post-boot mode —, `$A5 $96` VIC-III, anything else
  VIC-II): `$D800`–`$DBFF` is colour RAM `$000`–`$3FF` (in VIC-II mode
  only the low nibble is written and the high nibble reads as `$F`);
  `$D030` bit 0 maps `$DC00`–`$DFFF` to colour RAM `$400`–`$7FF`,
  hiding the CIAs (full bytes in every mode); `$D02F` and `$D030` act
  as above; every other register is plain storage — one bank, the
  same in every I/O mode — until a layer-3 device claims it.  The
  ethernet I/O mode, the disk buffer and the hypervisor are not
  modelled.
- **The page table**: 16 entries of 4 KB, rebuilt only when a `MAP`
  register changes — by `MAP`, a reset, or an assignment to the CPU's
  `mapl`, `maph`, `map_lo_mb`, `map_hi_mb`; each calls
  `memory.map_changed(cpu)` (which `FlatRAM` ignores), so the CPU and
  the memory cannot disagree — or `$00`, `$01`, `$D02F` or, in the
  VIC-III/IV I/O modes, `$D030` is written.  A byte access is a table
  lookup and, for chip RAM, one index; flat access uses the 28-bit
  address directly.  `load()` puts bytes into the flat
  store past ROM protection, as the monitor and a ROM loader do.

**Layer 3 — the devices** (`tests/m65emu/devices.py`), added one at a
time, each when a test needs it.  A device claims a range of I/O
registers in `M65Memory` (`M65Memory.attach()`); the CPU's accesses to
them go to the device, which reaches memory through the flat
interface and the I/O page through `io_read()`/`io_write()`.
Unclaimed I/O registers read back what was written;
`M65Memory.io_log` counts each access to one (`R $Dxxx` / `W $Dxxx`),
so a test can assert which there were.  What the KERNAL uses decides
the order: it scrolls the screen by DMA, `GETIN` reads the hardware
keyboard queue, and its IRQ handler does its frame work — cursor
blink, key repeat, the STOP scan of the CIA1 matrix into `$91` — only
when `$D019` bit 7 reports a VIC interrupt.  It keeps no jiffy
counter: `RDTIM` reads the CIA1 TOD clock (`$DC08`–`$DC0B`), which,
like the CIA timers and raster timing, is not modelled — `C64Emu`
models none of them either.

- **The DMA controller** (`$D700`–`$D70F`).  A job list is read from
  the flat address `$D700`/`$D701`/`$D702` (bits 0–22; writing `$D702`
  clears the megabyte) and `$D704` (the megabyte) give; `$D70E` sets
  bits 0–7 without starting.  Writing `$D700` starts a list in the
  format of the default revision (`$D703` bit 0: F018A, or F018B with
  its extra sub-command byte; bit 1: megabyte crossing), writing
  `$D705` an enhanced list (an option list before each job).
  Commands: copy, fill, swap, mix; each side steps up, down or holds;
  chained jobs; a side with address bit 23 set reads or writes the I/O
  page.  Enhanced options: revision (`$0A`, `$0B`), source and target
  megabyte (`$80`, `$81`), skip rates (`$82`–`$85`), transparency
  (`$06`, `$07`, `$86`), the length's third byte (`$90`), the source
  and target start fractions (`$91`, `$92`), megabyte crossing (`$01`);
  other options are ignored, as xemu ignores them.  A job runs to its end
  when it is started — the CPU is halted during DMA on the MEGA65 too.
  Line drawing, modulo mode and lists read through the CPU's view
  (`$D706`, `$D707`) are not modelled: they raise `DMANotModelled`.
  The recording settled three points: DMA writes into protected ROM
  are dropped; an enhanced option holds for the rest of the session,
  chained jobs included (their own option lists add to it); a held
  target keeps the last byte.  After boot the KERNAL runs the
  controller in F018B mode (`$D703` = 1); a snapshot restores the
  registers without starting a job (`M65Memory.restore_io()`).
- **The keyboard queue** (`$D610`, `$D619`, `$D60A`, `$D611`).  Each
  entry is a key as ASCII, as PETSCII and its modifier keys; `$D610`
  reads the head's ASCII (0 when empty), `$D619` its PETSCII (`$FF`
  when empty), `$D60A` its modifiers (bit 7: an entry is waiting);
  writing `$D610` or `$D619` drops the head, writing `$D60A` with bit 7
  clear empties the queue; `$D611` reads the keys held now (none).
  `M65Emu.inject_keys()` queues PETSCII bytes, as `C64Emu`'s does.
- **The CIA1 keyboard matrix** (`$DC00`, `$DC01`): port A selects
  columns (a 0 bit selects), port B reads a 0 in the row of each held
  key in a selected column — the matrix `C64Emu` reads, shared
  (`emu_base.KeyMatrix`); `press_key()`, `press_stop()` and their
  releases set it.  Port A starts at `$7F` (column 7), as the KERNAL's
  IOINIT leaves it (`3.F09E`, both ROMs; the CIAs are not in a
  snapshot).  So the resident stub's NMI check (`SCANSTOPKEY`) sees a
  held STOP at once, and `press_stop()` and one tick make `STOP`
  (`$FFE1`) report the key, as on the C64.
- **The VIC interrupt latch** (`$D019`), as xmega65 shows it
  (`m65_latches.json`): bits 0–3 latched, cleared by writing 1s to
  them (the KERNAL acknowledges with `TSB $D019`; a 0 clears nothing);
  bits 5–6 read as 1; bit 7 is the IRQ line — whether a latched bit is
  enabled in the mask `$D01A` (plain storage; `$E1` after boot),
  computed when a bit latches and when `$D019` is written, not when
  the mask changes.  Nothing is latched after a snapshot.  The jiffy
  tick latches bit 0, the raster interrupt, before it raises the IRQ —
  the tick stands for a frame, without raster timing.
- **The VIC-IV's hot registers** (`$D011`, `$D016`, `$D018`, `$D031`),
  after xemu's vic4.c: with HOTREG on (`$D05D` bit 7, set after boot),
  a write that changes `$D011` or `$D016`, or any write to `$D018` or
  `$D031`, re-derives the legacy text layout — the character pointer
  (from `$D018`), the character count and line step (80 or 40 by
  H640), the screen and sprite pointers, the
  colour-RAM base, the display rows (24 or 49 by V400).  The KERNAL's
  `ESC 4` / `5` / `8` rely on it; `m65_editor.json`'s register sets per
  mode are the check (`test_m65_editor.py`).  The VIC bank from
  `$DD00` is taken as 0.
- **The raster line** (`$D012`): it advances with the steps, a line
  every few steps (no timing), so the KERNAL's delays that wait for
  the next line — its IEC code's — end; a write is the compare value,
  plain storage.
- **The IEC port** (`$DD00`, CIA2 port A): the serial bus with no
  device on it, C64Emu's model (CLK IN = NOT CLK OUT, DATA IN = NOT
  DATA OUT), so the KERNAL's serial routines find "device not
  present" at once; a unit the virtual drive serves never reaches it
  ([§ Virtual IEC drives](#virtual-iec-drives)).
- **The CIA2 interrupt control register** (`$DD0D`): bit 4 latched by
  `press_restore()`, which also raises an NMI, as `C64Emu` does;
  reading returns the latch and clears it — as xmega65 does for a
  timer A underflow whose source is masked (`m65_latches.json`: `$01`,
  then `$00`).

- **The Hypervisor traps** (`$D640`–`$D67F`).  A store there is a
  trap, as on the MEGA65 (`lda #service` · `sta register` · `clv`).
  Three are modelled, the services CSE uses
  ([platform_layer.md § Constants](platform_layer.md#constants)):
  `$D640 ← $00`, `hyppo_getversion`, sets A, X, Y and Z to the answer
  `m65_premise.json` recorded (Hyppo 1.2, HDOS 1.3); `$D641 ← $02`,
  `hyppo_rom_writeenable`, clears `M65Memory`'s ROM protection;
  `$D640 ← $74`, `hyppo_get_mapping`, writes the six bytes at Y's page
  through the CPU view and keeps every register, as recorded.  Each
  traps only in the MEGA65 I/O personality: in the VIC-II's and the
  VIC-III's a store to `$D640` is not a trap and changes nothing
  (xmega65, 2026-11-28: `um_map` kept its fill).  Any
  other store there, its error path (Y > `$7E`), and any read, raise
  `HypervisorNotModelled`: `hyppo_reset` and the rest of the
  Hypervisor are Tier X.

The floppy controller (`$D080`) is not modelled: a test that needs it
is Tier X.

**Starting state.**  M65Emu does not emulate the boot.
`dev/capture_m65_state.py` (run by hand; about 25 s per ROM) boots
xmega65 on each MEGA65 ROM it is given (`--rom PATH`, repeatable;
default `rom/mega65.rom`) to the BASIC 65 prompt, stops the CPU in
trace mode and reads, over uartmon, a post-boot state into
`build/m65_state/<ROM version>/` (the six digits of the ROM's
`V9xxxxx` string, e.g. `920413/`) — one snapshot per ROM M65Emu is
checked on.  The m65 tiers run on every snapshot present, and the
verified ROMs ([build_system.md § MEGA65 ROM](build_system.md#mega65-rom))
must all be there: a run with some snapshots but not every verified
ROM's fails (`test_m65_roms.py`), naming the capture to run; with
none, the m65 tests skip.  The ROM reaches xmega65 on the session's SD clone
([§ Tier X](#tier-x--xmega65-m65-automated)):

- `chip.bin` (384 KB, the ROM image included), `colour.bin` (32 KB),
  `io.bin` (the I/O page `$D000`–`$D7FF` in VIC-IV mode; not the
  CIAs, whose reads clear their flags);
- `state.json`: the snapshot's format number, the CPU registers and
  `MAP` (the megabyte selectors
  cannot be read; they are 0 after boot, as `m65_mem.json`'s
  post-boot state confirms), the CPU port, `$D030`, the I/O mode,
  the xmega65 version, the ROM's version and its SHA-256 — the ROM
  must be the one given (without `--rom` the script runs `make
  m65-rom`'s discovery first) and the script refuses to record when
  the booted ROM differs
  ([build_system.md § MEGA65 ROM](build_system.md#mega65-rom));
- `reference.json`: what xmega65 did next, run after run from that
  state — each run's code as it was planted (ending in the `JMP` to
  itself that parks it), the address it ends at, the registers and
  the memory changes — the oracle M65Emu's Tier I tests replay in the
  same order: "chrout" (`SEI`,
  `LDA #'A'`, `JSR $FFD2`; single-stepped, so its 125 steps are
  recorded too) and "scroll" (30 RETURNs and an 'A' through `CHROUT`,
  the screen scrolled by DMA; about 140k steps, run at full speed to a
  breakpoint with interrupts off).

The state contains the MEGA65 ROM, so it is never committed; M65Emu's
Tier I tests are skipped, with the reason and the command that makes
it, when it is absent or in an older recorder's format.  Pytest never
starts xmega65 by itself.

**Interface.**  `M65Emu` (`tests/m65emu/harness.py`) has `C64Emu`'s
test surface: what a Tier I test calls is the same on both, so a test
of behaviour both platforms share is parametrised over both
harnesses.  The two share one base class (`tests/emu_base.py`), which
holds:

- the registers `a`, `x`, `y`, `pc`, `p` and the flags, `cpu`,
  `memory`, `jsr()`, `run_until()`, `run_until_with_watch()`,
  `run_steps()` (a fixed number of steps, for code that never ends),
  `read_word()`, `write_word()`, `sym()`, `sym_opt()`, and the
  screen-code decoding behind `screen_text()`;
- the interrupt scheduler: `schedule_irq(n)` and `schedule_nmi(n)`
  raise an interrupt `n` steps from now, `cancel_pending_interrupts()`
  drops them, `enable_jiffy_clock(interval)` (16421 steps by default)
  and `disable_jiffy_clock()` a repeating IRQ, each tick counted from
  the step the last one fired.  An IRQ waits while the CPU refuses it
  (`I` set), an NMI does not; IRQs due together fire one after another,
  NMIs due together once.  Steps, not cycles, count;
- the keyboard: `press_key()`, `release_key()`, `release_all_keys()`,
  `press_stop()`, `release_stop()` on the shared matrix,
  `press_restore()`, `inject_key()` and `inject_keys()`;
- `load_prg()`: the payload at its load address, the symbols of the
  `.lbl` beside the map, and each segment whose load and run
  addresses differ (`__<SEG>_LOAD__`/`_RUN__`/`_SIZE__`) copied to its
  run address, as the loader does;
- `set_cursor(row, col)`: the KERNAL's `PLOT` (`$FFF0`, carry clear),
  called through `jsr()`;
- `add_trap(addr, fn)` / `remove_trap(addr)`: `fn(emu)` runs each time
  the run loops reach `addr`, before the instruction there; if it moves
  PC (it stood in for the routine) the loop goes on from there, else
  the instruction runs.  A trap costs no step.  C64Emu's virtual IEC
  drives are built on it;
- `init_cse(editor=False)`: cse's cold-init routines by symbol
  (`theme_init`, `restore_colors`, `setup_interrupts`, `bp_init`,
  `dbg_init`, `sym_clear`; `ed_ensure_init` with `editor`) — the
  order `_main` runs them in.

Each harness supplies what differs:

| | `C64Emu` | `M65Emu` |
|---|---|---|
| Interrupt entry | the 6502's frame, vector through the banking | `MPU45GS02.irq()`/`nmi()` — also held off while a prefix or the `MAP` latch is pending |
| Jiffy tick | the IRQ alone (the KERNAL counts `$A0`–`$A2`) | latches `$D019` bit 0 first (the KERNAL's frame work) |
| RESTORE | CIA2 `$DD0D` bit 4 and an NMI | the same, through the `$DD0D` device |
| `inject_key()` | the KERNAL buffer (`$0277`, `$C6`; ten keys, then `OverflowError`) | the hardware keyboard queue (unbounded) |
| `load_prg()` writes | RAM under any ROM | bank 0 |
| Registers of its own | — | `z`, `b`, the 16-bit `sp` (the `MAP` registers through `cpu`) |

and M65Emu besides:

- `jsr()` pushes the return onto the current stack (in the post-boot
  state, BASIC 65's) and stops at a sentinel (`$0002`) compared by PC
  only, never written to memory;
- `screen_text()` finds the screen through the VIC-IV screen pointer
  (`$D060`–`$D063`), the line step (`$D058`–`$D059`) and the width
  (`$D05E`) — the KERNAL's `CHROUT` reads the same pointer;
- `memory.io_log` counts the accesses to I/O registers no device models.

`C64Emu`'s synthesised KERNAL state stays its own; M65Emu starts from
the snapshot instead.

The shared contracts — the scheduler, the jiffy tick, the matrix,
RESTORE, key injection, `load_prg()` relocation, `set_cursor()`,
`init_cse()` — are tested once, parametrised over both harnesses, in
`tests/integration/test_emu_parity.py`; C64-only cases (the banking,
the KERNAL's `$A0`–`$A2`) stay in `test_c64emu_banking.py` and
`test_c64emu_jiffy.py`.

The Tier I tests (`tests/integration/test_m65emu.py`) replay the
reference runs: `CHROUT` on the real MEGA65 KERNAL takes the same 125
steps as in xmega65, and both runs leave the same registers, chip RAM
and colour RAM — the scroll's 700 DMA jobs included (`CHROUT` on each
ROM, the scroll on the newest).  On the real KERNAL too: a
jiffy tick runs the IRQ handler's frame work and is acknowledged;
`press_stop()` and a tick make `STOP` report the key; `press_restore()`
enters the KERNAL's NMI handler, which reads `$DD0D`; `set_cursor()`
moves the cursor where `PLOT` reads it back.

**Validation.**  M65Emu is checked against xmega65, not against our
own reading of the compendium:

- `dev/capture_m65_golden.py` runs instruction sequences in xmega65 —
  one per row of the fixture (both outcomes of every conditional
  branch) and edge cases (flags, BCD, stack wraps in both `E` modes,
  base-page wraps, prefixes without a row, `MAP` megabytes), with
  chosen operands, registers and flags, in block 0, which the
  post-boot `MAP` leaves unmapped — and records the registers and the
  memory differences before and after each into
  `tests/fixtures/golden/m65_cpu.json` (no ROM content, so it is
  committed; one case per line; the format is in
  `tests/m65emu/golden.py`).  The registers are set by a preamble the
  CPU executes, and `before` is read after it, so the preamble's own
  semantics do not matter.  `BRK` reads its vector through the `MAP`,
  outside the recorded memory; the case records the two bytes as the
  CPU saw them.  The file records the xmega65 version; it is
  re-recorded when xmega65 is updated or a case is added, and a
  changed `after` in the diff is a behaviour change of the reference,
  which the commit states.
- `tests/unit/test_mpu45gs02.py` (Tier U) runs the same sequences on
  `MPU45GS02` and compares registers and memory; it needs neither
  xmega65 nor the ROM.  It also pins the 45GS02-specific behaviour by
  name and checks the decoder against the fixture row for row.
- `dev/capture_m65_mem.py` sets up banking states in xmega65 —
  `MAP` run in block 0, CPU-view writes (uartmon's `777xxxx`
  addresses) to `$00`, `$01`, `$D02F`, `$D030` — and records, per
  state and probed address (one per 4 KB page, plus the extended
  colour window where `$D030` bit 0 opens it), the flat address a CPU
  read comes from and where a CPU write lands (or that it is
  dropped), into
  `tests/fixtures/golden/m65_mem.json`.  Unique signatures planted in
  the candidate RAM pages make the match unambiguous; a ROM page is
  matched by its own content, which is never recorded; two candidates
  holding the same bytes stop the recording (an alias would make the
  record a guess).  I/O pages other than the colour window are not
  written (side effects).  29 states, the first re-creating what
  xmega65 booted into, plus three observations the probes cannot
  make: a flat `STA [zp],Z` into ROM; one I/O register written in
  VIC-IV mode and read back in every mode; and the CPU port while
  `MAP` covers block 0 (mapped onto itself, so the code keeps
  running).  Two xmega65 limits shape the states: no state maps megabyte
  `$08` (undecoded; xmega65 crashes), and the upper-half attic state
  uses megabyte `$81`, because flat `$8008100` reads the same bytes as
  `$8100`.
- `tests/unit/test_m65memory.py` (Tier U) replays every recorded
  state on `M65Memory`, and pins by name the shared colour RAM, ROM
  protection, flat access, and that the page table is rebuilt only by
  its triggers; one test runs `MAP` on `MPU45GS02` over `M65Memory`.
- `dev/capture_m65_dma.py` plants a job list at `$1C00`, fills the
  memory regions with the pattern and starts the list from code in
  block 0, recording what each job changed into
  `tests/fixtures/golden/m65_dma.json` (28 cases: both list formats,
  every command, stepping, chaining, I/O on either side, a copy into
  ROM, the enhanced options).  A job runs to its end within the step
  of the store that starts it, in xmega65 as in M65Emu.
  `tests/unit/test_m65dma.py` (Tier U) replays them through the CPU's
  view of the DMA registers.
- `dev/capture_m65_latches.py` runs a probe in block 0, interrupts
  off, at full speed to a breakpoint: `$D019` acknowledged, the raster
  bit waited for with `$D01A`'s raster mask on and off, written with
  0 bits; a CIA2 timer A underflow with its sources masked, `$DD0D`
  read twice.  The eight values read go into
  `tests/fixtures/golden/m65_latches.json`;
  `tests/unit/test_m65devices.py` drives the two devices through the
  same steps (a latch call for each raster line waited for) and must
  read the same values.
- `dev/capture_m65_premise.py` records the run premise
  ([memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode))
  on each ROM it is given (`--rom PATH`, repeatable; default
  `rom/mega65.rom`): xmega65 `RUN`s a probe PRG — a BASIC 65 line
  `SYS 8205` and, at `$200D`, a `JMP` to itself — and, parked there,
  the script reads the registers, `MAP` and `P`, the stack bytes
  above SP and the address its `RTS` returns to, the CPU port,
  `$D030`, the VIC-IV registers of the screen (mode, base, width, rows,
  line step) and the speed, and how many bytes of `0.1600–0.1EFF`
  and of CSE's page `0.1F00–0.1FFF` are not zero; then it calls
  `hyppo_getversion` and records A, X, Y and Z.  One entry per ROM
  goes into `tests/fixtures/golden/m65_premise.json` (no ROM content,
  so it is committed).  `tests/unit/test_m65_premise.py` (Tier U)
  holds memory_design.md's run premise to every entry, requires the
  entries to agree on everything but the ROM's own `SYS` return path
  (the return address, which differs between ROMs within page 3, and
  BASIC's frames above BASIC's saved map), and M65Emu's
  `hyppo_getversion` to give the recorded answer.
- The captures are re-run by hand, when xmega65 is updated or a case
  is added ([build_system.md § Golden files](build_system.md#golden-files));
  no test re-runs one and compares it with the committed golden file.

An M65Emu answer to a hardware question (O1, O3) is xmega65's answer
at second hand: provisional until the hardware confirms it.

The recording (xmega65 `0870689e`, 2026-11-17, 518 cases) overruled
the compendium reading in two places, which `MPU45GS02` now follows:
decimal-mode `ADC`/`SBC` behave as on the NMOS 6502 (the
flags come from the binary result, not the 65C02's), and `BIT #`
sets `N` and `V` from the operand like the other `BIT` modes.
Everything else recorded — the 16-bit branch base, `BSR`, `RTS #n`,
`PHW`'s byte order, `BRK`, the `E`-flag stack, base-page wraps, the Q
and flat operations — agreed with the reading.

**Not in the recording.**  The monitor cannot raise an interrupt or
show the latch, so these rest on a reading of xemu's source, not on
its behaviour: interrupt entry (`irq()`, `nmi()`), the `MAP` latch
and the pending-prefix interrupt hold.  Of the memory layout, the
translation recording does not cover a `$D030` write in VIC-II mode
(`M65Memory` leaves banking alone), nor what any I/O register does
beyond the colour window, `$D02F`, `$D030` and one plain register.
The keyboard queue rests on xemu's source alone: the monitor cannot
type a key.  Of the parity devices, the recording covers the two
latches' register behaviour; it cannot press RESTORE, so its bit 4 in
`$DD0D` follows `C64Emu`, and the jiffy tick standing for a frame
rests on traces of the MEGA65 KERNAL on M65Emu (its frame work runs
on a latched raster bit; no raster position or frame rate is
modelled).
Two things xmega65 does that `MPU45GS02` does not: it holds an
interrupt off for one instruction after a single-cycle instruction
(no cycles here), and it runs `NEG NEG NEG` as a 32-bit negate (no
compendium row, so it raises).

### The m65 PRG on M65Emu

What the m65 build's Tier I and Tier X tests rest on.  The installed
machine they check is
[memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode).

- **ROMs.**  The snapshots are the ROM floor
  ([platform_layer.md § Platforms and defines](platform_layer.md#platforms-and-defines))
  and the ROM xmega65 ships.  The fixture `m65_snapshot`
  (`tests/conftest.py`) is the newest snapshot present: most m65
  tests run once.  `m65_snapshot_each` is parametrised over every
  snapshot present, its ids the ROM versions, for what differs
  between ROM versions (§ What earns a test, C3): a test that takes
  it runs once per ROM.  Both skip, with the reason and the command,
  when there is no snapshot.  Tier X, and the snapshot recorder, boot xmega65 on a wanted
  ROM through the session's SD clone ([§ Tier X](#tier-x--xmega65-m65-automated));
  the user's xmega65 data directory is never changed.
- **Fixtures.**  `cse_m65_prg` (the debug m65 PRG with its map and
  labels) and `cse_m65_release_prg`, built by `make debug
  PLATFORM=m65` / `make release PLATFORM=m65` on the same freshness
  rule as the C64 fixtures.  A test that runs the PRG on M65Emu also
  takes `m65_snapshot` (or `m65_snapshot_each`), so it is skipped,
  with the reason, when no snapshot is present (they hold the ROM and are
  never committed).
- **The loader runs for real** (`tests/integration/test_loader.py`,
  as for the C64 builds).  The PRG is placed at `$2001` in the
  post-boot state and entered with the run premise of the newest ROM
  (`m65_premise.json`: the registers, the user map, the stack bytes
  above SP), and the real `loader_entry` runs until `_main`'s first
  instruction; the machine must then be the installed machine of
  memory_design.md, field by field: the CSE map, `B = CSE_BP`, SP,
  the stub and its cold target, CSE's base page cleared, CODE +
  RODATA and KDATA in bank 3, BSS cleared, banks 2–3 writable.  A
  machine failing the loader's gate
  ([loader.md § Design](modules/loader.md#design)) — the Hypervisor
  answering 1.1 (M65Emu's Hypervisor device takes the version to
  answer), or a jump-table entry that is not a `JMP` — is refused:
  the message on the screen, an `RTS` to the premise's `SYS` return,
  and nothing of CSE's written (the stub, CSE's base page, bank 3,
  the protection).
- **`install_prg()`** (M65Emu's) puts the m65 PRG into that same
  installed state from Python — the segments to their run banks, the
  stub, the base page, the map, `B`, SP, the protection — so other
  Tier I tests start there without running the loader; the loader
  test proves the two equal over all of chip RAM, as it does for the
  C64's `_relocate_segments()`.  (`load_prg()`, which M65Emu shares
  with C64Emu, copies a segment within bank 0, which is not where the
  m65 PRG's segments run.)  `enter_premise()` puts a ROM's run
  premise in place for a test that runs the loader itself.
  `init_cse()` then runs CSE's cold-init routines on it.
- **The Hypervisor services the loader uses**
  ([platform_layer.md § Constants](platform_layer.md#constants)):
  M65Emu models `hyppo_getversion` and `hyppo_rom_writeenable` as
  layer 3's Hypervisor traps ([§ M65Emu](#m65emu--the-m65-integration-harness)),
  and the debugger's `hyppo_get_mapping` (its five recorded probes per
  ROM replayed in `test_m65devices.py`).
  `hyppo_reset`, which ends a session, is Tier X only.
- **Tier X, boot and quit** (`tests/emulator/test_m65_boot.py`, on
  each ROM through the SD clone).  xmega65 starts the PRG through
  `-prg` and stops at a `uartmon` breakpoint on `_main`'s address
  with `B = CSE_BP` (under the CSE map, which is BASIC 65's own map,
  the same address is BASIC's code until the loader replaces it); the
  test reads the map, `B`, SP, the stub, the base page and bank 3's
  code image and compares them with the PRG's, and checks banks 2–3
  writable (the monitor's writes respect the ROM protection, so a
  write to the reserve `3.C000` reads back only when the loader lifted
  it).  `Q` ends in BASIC 65 at READY with banks 2–3 reloaded
  (**Tier X, the REPL**, below).  The D81's start is **Tier X, the
  disk** (below).
- **The debugger on m65** (`tests/integration/test_m65_debugger.py`,
  on the newest ROM; the KERNAL's BRK and NMI entries and `SYSFLAGS`
  on each ROM).  The suite drives the transitions at the routine level
  on the installed PRG (`install_prg()`): a test puts the debug state
  in place (`brk_pc`, the registers, the breakpoint table, the step
  state), enters `return_to_userland` or `restore_userland_state` as
  `main_loop` would, and stops at `hygiene_after_userland` on the way
  back, where it checks the snapshot (`reg_a … reg_b`,
  `reg_p`, `reg_sp`, `brk_pc`, `dbg_reason`, `dbg_bp_hit`), the map
  and `B`, and that the bytes under the breakpoints are restored.
  While user code runs it checks the user map, the user's `B`, and
  base page 0 untouched.  The rows: the platform-neutral rows of the
  [debugger.md § `dbg_reason` × command matrix](modules/debugger.md#dbg_reason--command-matrix)
  — a fresh start ending in the program's `RTS` (`DBG_RTS`, SP back
  at `STACK_TOP`'s sentinel), a user `BRK`, a breakpoint hit and its
  resume, an NMI in user code (M65Emu raises the NMI line) and in
  kernel code (to `cse_refresh`), a step chain of `t` and `o` over a
  `JSR` and a branch (the handler's chain, with `step_next_pc` and
  `arm_step_bp` as `cmd_step` calls them), user pushes kept through a
  break and a resume; the registers `Z` and `B` captured at a break
  and set by `r`.  **Transparency of the bank state:**
  a program that maps its own window (a non-zero offset and megabyte
  in either half), banks out the I/O through the CPU port, or changes
  `$D030`, then breaks — at a breakpoint, a step, a user `BRK`, an
  NMI — finds after `c` exactly the map, port and `$D030` it had
  (checked by `memory.flat_of()` over the CPU view and the port
  registers); `j` after such a run starts with the run premise's; a
  kernel-mode NMI or fault leaves a live session's captured state
  unchanged; `m 00`/`m 01` show and edit the captured port.  An NMI
  raised at each instruction of the kernel → user transition, from
  `PLAT_TO_USER`'s first store to the `RTI`, is resumable: the
  program then runs as without it.  **The machine state across a
  break** (Phase S, Phase U): the program's `SYSFLAGS`, the KERNAL's
  map record, the display's selection (`$D020`, `$D021`, `$D070`) and
  its vectors `IIRQ` and `INMI` come back with `c`, the cold start's
  in their place while CSE runs, the premise's at a fresh start; a
  break in the VIC-II or VIC-III personality reaches the prompt (the
  stub's knock); `E` clear at a break is the program's, CSE runs with
  it set; a break outside page 1 (`;!stk 0`) or under a map that hides
  the I/O (`;!map`) ends the session; the monitor reads and edits the
  program's copy of each swapped cell, and a step over `JMP ($0314)`
  takes its vector.  `FAR_USER`'s four rows and their
  edges (`$0000`, `$0001`, `$1F00`, `$BFFF`, `$C000`, `$D020`,
  `$E000`, `$FFFF`) and the user-ZP view (`zp_stage_prep`, `zp_poke`,
  `peek_user` on base page 0, the CPU port at `$00`/`$01`) as routine
  calls in clean mode.  The command-level suites — `j`, `g`, `c`, `t`,
  `o`, `b`, `r`, `m`, `.` and `d` typed at the prompt, the lifecycle
  matrix through the REPL — are the REPL's (below).
- **M65Emu for the debugger.**  Two facts the flat accesses rest on,
  recorded in xmega65 into `m65_mem.json` (`dev/capture_m65_mem.py`)
  and modelled by `M65Memory`: a flat access to `0.0000`/`0.0001`
  reaches the RAM beneath the CPU port, with block 0 mapped or not;
  the flat I/O windows `FFD.0000–FFD.3FFF` show the one register bank,
  as the CPU view does, whatever `$D02F` selects.  An NMI line on
  `MPU45GS02`, taken through the KERNAL's NMI entry.  The Hypervisor
  device's third service, `hyppo_get_mapping`, recorded into
  `m65_premise.json` (`dev/capture_m65_premise.py`) on both ROMs: the
  six bytes for the user map, the CSE map and a map with megabyte
  offsets, the destination as a CPU-view or a flat bank-0 page, the
  registers and the stack after the trap, and the trap from inside an
  interrupt handler with I set.
- **Tier X, a break in user code** (`tests/emulator/test_m65_break.py`,
  the newest ROM).  The PRG stops at `_main` as in the boot test; a driver
  planted in bank 0 runs `setup_interrupts` and `dbg_init` and enters
  a program with a `BRK` through `return_to_userland`; the run stops at
  `hygiene_after_userland` with the snapshot, the bank state (the real
  Hypervisor's `hyppo_get_mapping`), the CSE map and `B = CSE_BP` as
  M65Emu has them.  A second program maps its own window and banks out
  the I/O before its `BRK`; after the resume it reads its window and
  the port back as it set them.  A second boot runs programs that
  leave machine state M65Emu does not model and breaks them on to
  `main_loop_top`: one in VIC bank 1 (`$DD00`) leaves CSE's character
  pointer CSE's; one whose IRQ handler sits in its region (`$3100`,
  CSE's code under the CSE map) keeps its session, the handler still
  at the prompt; one each in the VIC-III and the VIC-II personality
  reaches the prompt with its map in `um_map` (it fills `um_map` with
  `$EE` first: the stub's knock comes before the Hypervisor trap).
  That boot lets CSE start first, so the REPL can draw after each
  break.
- **The REPL on m65** (`test_m65_repl.py`, `test_m65_source_editor.py`,
  the newest ROM; the cold start, the mode switches and the KERNAL's
  screen calls on each ROM).  The m65 PRG runs its whole cold start on M65Emu (`_main`
  to `main_loop_top`, Principle 16's watchers on `cse_brk_handler` /
  `cse_recover`), and the suites type their commands: `inject_keys`
  puts them in the typing queue, where `GETIN` takes them, and the
  screen is read where the VIC-IV shows it (`screen_row`,
  `$D058–$D063`).  The rows: the prompt and splash at 80 × 25; `?`, `m`
  (16 bytes a row in 80 columns, 8 in 40; edits of up to 16), `.`,
  `d`, `r` (one row in 80 columns, two in 40), `i` (the m65 rows); the
  debugger commands typed at the prompt and the lifecycle matrix
  through the REPL; the break path's stack budget with the 8-byte
  frame; the editor in each mode (its rows, the status bar anchored
  right, lines of up to 79 columns, `>` in 40 columns, the screen
  saved and restored); `ESC 4` / `5` / `8` round trips with the
  geometry cells and the screen in bank 4 for 80 × 50; after a run that
  changed the VIC-IV registers, the recorded register set of the mode
  back and the screen's content kept; the program's `SYSFLAGS` round
  trip.  `M65Session` (`test_m65_repl.py`) runs `main_loop` through the
  harness's run loop, so the harness's traps (the virtual drive's)
  serve typed commands too; stepping the CPU directly would bypass
  them.  Its cold start runs once per PRG and snapshot; each session
  is a copy of that booted machine (`copy.deepcopy` of an `M65Emu`
  runs on its own: § The suite's budget).
- **M65Emu against the editor recording.**  `test_m65_editor.py`
  replays `m65_editor.json`'s probes on M65Emu (the real ROM, its DMA
  and keyboard devices): the jump table, `SCRORG` and `PLOT` per mode
  and window, logical lines, the interrupted `BSOUT`, the modes, the
  keyboard calls — so the REPL suites rest on a harness that answers
  as xmega65 does.  The recorder also records the VIC-IV register set
  the KERNAL leaves after `ESC 4` / `5` / `8` and the colour-RAM offset
  per mode, which `vic_reset` writes back.
- **Tier X, the REPL** (`tests/emulator/test_m65_boot.py`, each ROM,
  the boot's session):
  the PRG boots to the prompt; xmega65 types one key at a time — a
  driver in bank 0 `ADDKEY`s it with `B = 0`, every register kept, and
  returns to where `main_loop` stopped; the run goes on to `main_loop`
  again — and the screen, as text, equals `M65Session`'s after the same
  keys; the same session patterns the program's base-page cells and
  checks them after the REPL script; `Q` and `y` end in BASIC 65 at
  READY with banks 2–3 the ROM's again.
- **The disk on m65.**  The KERNAL routes a unit to CBDOS or
  to the IEC bus, disk.s does not
  ([disk.md § On m65](modules/disk.md#on-m65)).  M65Emu models no
  floppy controller, so its disk tests use an IEC unit, 10: the
  virtual drive of [§ Virtual IEC drives](#virtual-iec-drives)
  (`tests/iec_drive.py`, attached through `EmuBase.attach_drive`)
  serves M65Emu too, its traps at the same jump-table addresses — the
  MEGA65 KERNAL reaches its serial routines through them (`LISTEN` is
  `JMP ($0336)` into the interface ROM; recorded: `OPEN` on unit 10
  calls `$FFB1`).  With no drive on the unit the KERNAL's own serial
  code runs, whose delays poll the raster line: M65Emu's `$D012`
  advances with the steps (a raster counter, the latch's sibling), so
  an absent device fails as on the MEGA65 instead of hanging.
- **The MEGA65 KERNAL facts the drive needs** (recorded on both
  ROMs; harness facts — CSE reads none of these cells):
  - the status is base page 0's `$90` (`READSS` is `lda $90` · `rts`),
    where the drive sets it;
  - `LISTEN` / `TALK` note in base page 0's `$A2` bit 7 that the device
    did not answer the fast-serial handshake (`2.CC0C`), and `LOAD`
    reads byte by byte only for such a slow device (otherwise its fast
    loader, `$CCCF`), so the drive, a 1541, sets that bit when it takes
    the bus (`_iec_slow_device()`);
  - a `RUN`-started PRG finds the KERNAL's messages off (`MSGFLG` `$9D`
    = `$00`; with them on, `LOAD` prints LOADING) and the `SYS` map in
    the KERNAL's map record `0.011C–011F`.  The post-boot snapshot is
    direct mode: `$80`, and BASIC 65's map in the record — which equals
    the CSE map, so a test of `dbg_init`'s write would pass without it.
    `enter_premise()` and `install_prg()` set both as `RUN` leaves them.
- **Tier I, the disk** (`tests/integration/test_m65_disk.py`: the
  KERNAL paths on each ROM, the REPL and display paths on the newest): `test_disk.py`'s contract on unit 10 — the probe and status
  (`READSS`), the directory into `DIR_BUF` with the user's region
  untouched, PRG and SEQ load and save, the source through `l` / `s`.
- **Tier X, the disk** (`tests/emulator/test_m65_d81.py`, each ROM):
  the debug PRG on a D81 formatted as `make disk PLATFORM=m65` formats
  it (the PRG as `autoboot.c65`), started with `-8` and `-autoload`;
  on unit 8, through CBDOS, `$` equals `c1541`'s listing (CHARPTR
  stays the internal set's), a PRG saved and loaded back, a source
  saved from the editor, both files read back with `c1541` (a SEQ as
  `name,s`), and `j 4.2000` of a program poked into bank 4: the record
  holds the far map, a CBDOS call returns into bank 4, `r` shows
  `ml:e400`.  CBDOS's status has no
  space after the code: `00,ok,00,00`.  The release D81 and the
  README's two starts (reset boot, `DLOAD "AUTOBOOT.C65"`) are left
  manual.
- **Tier X, the 45GS02 step** (`tests/emulator/test_m65_step.py`, the
  newest ROM): a program poked into memory (a Q load, a far load, a
  16-bit `BRA`, `JMP ($30FF)`) stepped with `t` from a cold preview;
  the screen after every key equals M65Emu's, and M65Emu stops at
  $3400 (no page wrap).
- **Tier X, the banks session** (`tests/emulator/test_m65_flat.py`,
  the newest ROM; the contracts are the owning docs'): flat addresses
  at the prompt, the monitor reading through the program's map, a
  breakpoint on a physical byte and the highlighted rows' colour RAM,
  in one typed session; the HELP popup (`test_m65_help.py`, the newest
  ROM); and, untyped, `JSRFAR` keeping the KERNAL's map record for
  bank 4 (`test_m65_map_record.py`, each ROM).  The typed Tier X
  tests but the HELP and the D81 tests share `test_m65_boot.typed_run`.
- **Which ROMs.**  A Tier X test runs on each ROM (`PER_ROM`) where the
  ROM's code is its subject — the boot and quit, the base page, CBDOS,
  `JSRFAR` — and on the newest (`NEWEST`) where it is the 45GS02, the
  banks, HELP or a break (§ What earns a test, C3).
- **The recordings behind the m65 facts.**  An analysis probe (entry
  state, base page, `Z`, the frame, the maps, the Hypervisor services,
  the regions CSE takes, on both ROMs) becomes a committed recorder and
  golden file under the regime of
  [§ M65Emu](#m65emu--the-m65-integration-harness) when a test relies
  on it, as the run premise (`m65_premise.json`) and the screen editor
  (`m65_editor.json`) did.

## The TDD Method

The TDD Method is the testing companion to the CDD Method (see
[README.md § The CDD Method](README.md#the-cdd-method), step 3).  It governs how
tests are written, when they are written, and what they test.

### What earns a test

The suite is a cost the dev cycle pays on every change, so it stays
small, fast and stable: it must not rival the code in complexity, and
a routine, contract-neutral change must not have to touch it.  A test
earns its place by one of these:

- **K1 Guarantee.**  It checks a guarantee a module doc or the README
  promises a consumer: an output, a flag, an error, a visible
  behaviour the user relies on.  One test per guarantee; a
  parametrisation only where the guarantee itself has distinct cases.
- **K2 Promised limit.**  It checks a documented limit (a maximum, a
  range, a capacity, a refusal) at its boundary: below, at, above.
  Not a sweep of the range.
- **K3 Corner case.**  A documented edge: empty, one, wrap, overflow,
  the last row or column, a platform or mode difference where the
  behaviour differs.
- **K4 Easy-to-reintroduce regression.**  A test for a fixed bug stays
  only if the bug is exceptionally easy to make again — one plausible
  edit away (an off-by-one in a hot path, a register clobbered across
  a call a refactor will move) — and then in its smallest form.
- **K5 Silent-failure guard.**  A harness or build check without which
  a whole class of tests would pass vacuously (the emulator really
  runs the PRG; the bundle really is the production build).  Smallest
  form.

A test goes, or thins, on any of these unless a K applies and nothing
cheaper covers it:

- **C1 Implementation detail.**  Internal state, a private helper, a
  ZP or BSS cell, a byte layout, an instruction sequence, a cycle
  count, a table's bytes — anything that is not the contract
  (Principle 2).
- **C2 Fixed-bug regression** not covered by K4.  The TODO record and
  the commit keep the history.
- **C3 Sweep or matrix** beyond K2's boundary cases: every theme,
  mode, ROM, key, mnemonic × mode, long random sequences.  Thin to the
  representatives with distinct behaviour.  An m65 test runs on one
  ROM unless what it checks differs between ROM versions (the boot,
  a KERNAL call, the disk, the interrupt entries); a test runs in one
  screen mode unless the behaviour is layout-dependent; logic that is
  one source on both platforms has its matrix on the cheaper one (the
  C64) and representatives of what the other platform changes.
- **C4 Brittle.**  It breaks on routine, contract-neutral change:
  golden screens or exact strings beyond what the doc promises, exact
  sizes or addresses, PRG checksums.  Cut, or relax to the contract's
  tolerance (the size gate is in 256-byte blocks:
  [build_system.md § Size gate](build_system.md#size-gate)).
- **C5 Duplicate.**  The guarantee is checked elsewhere — another
  file, another tier, a unit test under an integration test.  Keep the
  cheapest.
- **C6 Too expensive for its value.**  Over 0.5 s a case, or a large
  share of the budget, where a smaller input, one mode or a lower tier
  carries the same guarantee.
- **C7 The harness for its own sake.**  Emulator or driver self-tests
  that do not guard against vacuous passes (K5).
- **C8 Doc or repo audits** that duplicate `dev/audit_doc.py` or check
  formatting rather than a contract.

### The suite's budget

The suite (`pytest`: tests/unit and tests/integration) runs in under
60 s on one core, and Tier X (`pytest tests/emulator`) in under 60 s.
A change that pushes either over thins tests by § What earns a test in
the same change; the TDD Analysis states a new test's cost when it is
over 0.5 s.  The harness keeps setup cheap: one booted machine per
session, copied into each test, not a cold start per test
([§ Framework](#framework)).

### Principles

1. **Design for testability.**  Code and interface design must keep
   testability in mind from the start.  This does not mean everything
   gets automated tests — it means the question is always asked and
   consciously answered.

2. **Test contracts, not implementation.**  Tests verify the
   documented interface — given these inputs, expect these outputs,
   this carry flag, this error code.  Tests do not assert internal
   state (ZP scratch, loop counters, intermediate buffers) unless
   that state *is* the contract.

   Example: the sticky-OR width rule (`$00 + $0000` → ABS) is a
   design decision.  Tests pin it down because changing it silently
   breaks user code.  But *how* expr.s implements the OR (which ZP
   byte, what order) is an implementation detail tests must not
   depend on.

   *A contract has a product consumer.*  An export, a return value, a
   flag, a count or a parameter range whose only consumer is a test
   is not a contract, however carefully it is documented: it is
   surface the product pays for and nobody uses
   ([§ Test-only surface](#test-only-surface)).  The TDD Analysis
   names every test-only consumer a change adds, and a test written
   for one says why.

3. **Automation is a judgement call.**  Not all behaviour is suited
   for automated testing.  The TDD Analysis must evaluate each
   change and explicitly state whether automated tests are
   practical, impractical, or unnecessary.  When automation is
   impractical, say so and state the alternative (CDD audit, manual
   VICE testing, code review).

4. **UI-heavy code gets selective testing.**  The REPL command loop
   (exec_line, read_line, show_prompt) is tested via `test_repl.py`
   by calling real functions in the production binary through
   `C64Emu`.  The editor is tested the same way.  Full
   keyboard/cursor/scroll interaction remains manual (VICE).  The
   principle: test the command logic and data paths; leave visual
   presentation to manual testing.

5. **Don't drown in harness complexity.**  The test harness must
   remain simpler than the code it tests.  `C64Emu` + the real PRG
   binary eliminates per-test build systems, ASM stubs, and KERNAL
   mocking.  If a test still requires elaborate scaffolding beyond
   what `C64Emu` provides, that is a signal to test at a different
   level or to rely on manual verification.

6. **Test the actual ASM, not a Python copy of it.**  Load the
   production binary into `C64Emu` and exercise the real code.
   Do **not** write a Python function that re-implements the
   algorithm and assert that the Python and the Python agree —
   that is a tautology dressed as a test.  See the
   [Anti-patterns](#anti-patterns) section below for the
   cautionary examples (retired, kept as descriptions).

7. **Pre-cutover stress tests for phase-scale refactors.**  When a
   refactor introduces a new mechanism that *claims to handle* a
   scenario the old code prevented (by masking / locking / guarding),
   write stress tests that force that scenario through the new
   mechanism **before** you trust the design enough to remove the
   old guard.  Passing the existing test suite + documenting the
   desired state (CDD Step 1) is *not* sufficient — the old guard
   was often masking latent bugs that the new mechanism has to
   handle on its own.

   Cautionary example: `cse_brk_handler_early` was introduced with
   stack surgery to handle "IRQ fires while KERNAL is banked out"
   transparently, while the SEI guards in `kernal_bank_out/in` still
   masked that scenario entirely.  It landed with all tests green
   (`a628e65`).  A later optimisation commit dropped the "now
   redundant" SEIs (`8e60b62`) — which *finally exposed the new
   mechanism to the stress it was designed for*, and three latent
   bugs in the handler surfaced in quick succession (`c347fa8`,
   `941435d`), triggered by the user running common workflows.

   The discipline: for every "new mechanism replaces old guard"
   refactor, write a test that *forces the scenario the old guard
   prevented* and asserts the new mechanism handles it correctly —
   **before** removing the guard.  For IRQs, this means a test
   that schedules an IRQ at each cycle across the critical window.
   For stack-contract changes, tests that exercise the edge case
   the old contract forbade.  The asymmetric C64Emu fixture
   (`test_kernel_transition.py`) is the right shape for these.  Once
   the guard is gone and the mechanism has held, the stress test
   thins to its boundary cases (§ What earns a test, K2 and K4).

8. **Coverage is contractual, not exhaustive.**  Module
   documentation is an API contract, and every promise it makes to a
   consumer gets a test that would fail if the promise broke — not a
   smoke test.

   - **A guarantee, not a symbol, is the unit of coverage.**  An
     exported routine is covered through the guarantees its consumers
     rely on; a data symbol (a RODATA table, a BSS byte, a constant)
     through the behaviour that reads it.  A test per export, or a
     content test of a table, is C1 unless the bytes are the
     contract.
   - **Edge cases** (zero-length, single-element, boundary values,
     end-of-range clamping) are part of the contract and get tested
     explicitly: the boundary-adjacent cases (0, 1, N−1, N, N+1) are
     the ceiling, not the baseline.  A full sweep stays only where the
     input space itself is the contract and the sweep is cheap at
     Tier U (the instruction set the assembler accepts).

9. **Vocal omissions — skipped tests must state a reason in code.**
   When a contractual test is not automated, the omission must be
   explicit and machine-readable.  Use pytest primitives:

   - `@pytest.mark.skip(reason="…")` — permanent skip for a
     behaviour that cannot be exercised at this test tier (e.g.
     hardware side-effect that py65 doesn't model).  The reason
     must say what tier can exercise it (manual VICE, real C64,
     integration-tier C64Emu).
   - `@pytest.mark.skipif(cond, reason="…")` — conditional skip
     when a build flag or environment dictates applicability.
   - `@pytest.mark.xfail(reason="…", strict=…)` — known-failing
     test pinning a pending bug; `strict=True` makes the test
     fail if it starts unexpectedly passing.
   - `pytest.skip(reason="…")` (function body) — runtime skip
     when a precondition can't be established at fixture time.

   Every skip/xfail reason must name the specific contract
   clause that isn't being verified and where it *is* verified
   (another test, another tier, or the manual-VICE checklist).
   "TODO" and silent `pass` bodies are not acceptable
   substitutes — the test file must be vocal about what it
   covers AND what it deliberately doesn't.

   `pytest --runxfail` re-runs xfailed tests without the mark,
   which is useful after a pending fix has landed.  `pytest
   --strict-markers` catches typoed marker names.

   #### Skip-reason patterns

   A skip reason must fit one of three categories.  Unsure which
   one applies → the test probably shouldn't be skipped, it should
   either be written or deleted.

   **A. Out-of-tier.**  The behaviour IS testable, just not in
   this harness.  The reason must name the tier that covers it:

   ```python
   @pytest.mark.skip(reason=(
       "Real VIC-II display state (screen.md § vic_reset): C64Emu does "
       "not model the VIC-II chip — $D011/$D016/$D018/$D015/$D01A/$D019 "
       "are flat RAM.  Register-write values ARE verified (vic_reset's test). "
       "End-to-end 'VIC renders correctly after user code flipped it to "
       "bitmap mode / sprites on / charset swapped' is verified ONLY in "
       "the VICE manual checklist."
   ))
   ```

   When the harness gains the missing model, the skip becomes a real
   test (the CPU-port skip of `test_mem.py` became
   `test_dollar_01_reads_fully_latched_under_ddr_ff` once C64Emu
   modelled the DDR).

   **B. Subsumed by another test.**  Write this skip only after
   retiring the test — leave a one-line pointer at the same source
   location so `grep` still finds where the coverage lives:

   ```python
   # test_round_trip retired — subsumed by TestSaveRestore::
   # test_userland_round_trip (four patterns, strictly better coverage).
   ```

   Prefer pointer-comments over skipped-test-bodies for this case:
   `pytest.mark.skip` wastes a test slot for something that is
   actively redundant.

   **C. Cannot be enforced at any unit tier.**  System-level
   invariants that live outside the module's control.  The reason
   must name the enforcement mechanism that IS used (code review,
   grep, build check).

   ```python
   @pytest.mark.skip(reason=(
       "$CC=1 lifetime invariant (cse_io.md § IRQ Safety): the "
       "invariant requires $CC=1 for the program lifetime.  No "
       "unit test can verify that other modules won't later clear "
       "$CC.  Enforcement today: code review + grep for '$CC' in "
       "src/ (currently only io_init references it)."
   ))
   ```

   #### Risk preamble for high-impact gaps

   When a skip covers a contract clause whose regression would
   ship silently (hardware-only, system-level), mark the gap with
   a dated preamble comment at its source location:

   ```python
   # ⚠  MID-RISK L2 GAP (per coverage audit 2026-04-20):
   #    C64Emu treats VIC-II registers as flat RAM.  The register-write
   #    tests above confirm the correct BYTES reach the correct registers,
   #    but don't observe the VIC's actual response (...).
   #    VICE manual checklist is the only backstop.
   ```

   The marker reads `⚠  <TIER>-RISK L<layer> GAP (per coverage audit
   <date>):`.  Risk tiers:
   - **TOP** — silent-ship regression is plausible and impact is
     module-wide (corruption, crash, silent data loss).  Treat
     the VICE checklist as mandatory before merging any change to
     the flagged code path.
   - **HIGH** — silent-ship possible but requires specific
     conditions; scope is bounded.  Code review is the primary
     mitigation (e.g. the `$CC` lifetime invariant, cse_io.md § IRQ Safety).
   - **MID** — a hardware effect the harness does not model.  The
     tests pin the values the code writes, so only a change to
     *which* registers or steps there are can ship silently, and its
     effect stays within the module's own output.  The VICE checklist
     is the backstop (e.g. vic_reset's VIC-II display state, screen.md § vic_reset).
   - **LOW** — regression requires a separate maintainer mistake
     (e.g. copying a broken harness pattern).  A single existing
     assertion elsewhere is already a de-facto guard — the skip
     exists mainly to document the reasoning.

   The preamble's date stamps the audit pass.  Future audits
   either refresh the date, upgrade/downgrade the risk tier, or
   remove the preamble if the gap is closed (e.g. a new integration
   test covers it).

   #### When to prefer `xfail` over `skip`

   Use `@pytest.mark.xfail(reason=…, strict=True)` for a test whose
   code is WRITTEN and whose expected behaviour IS the contract, but
   which currently fails against a known bug.  The reason names the
   bug's TODO entry.  This makes the test fail the suite the moment
   the bug gets fixed — a free alarm that the mark can now go away;
   the fix removes the mark in the same change.

   Use `skip` for behaviour that isn't implemented at the test
   tier at all (no code to run).

   Never use `xfail(strict=False)` or the imperative `pytest.xfail()`
   inside a test body — both silence an unexpected pass, defeating
   the point.  No test is marked xfail today.

10. **Test bundles must mirror production build configs.**  A module
    built by the Makefile as N distinct binaries (different `-D`
    flag combinations, different source subsets) is effectively N
    modules for testing purposes.  The test harness owes coverage
    to each production variant.  One bundle per variant; one fixture
    per bundle; one test class per fixture.

    **Why this is load-bearing.**  Any code path gated by a
    conditional-compilation flag is INVISIBLE to a test bundle
    whose flags don't match.  If asm_line.s has `.ifdef CMOS_SUPPORT`
    around the CMOS reject gate, and the asm_core test bundle always
    sets `-DCMOS_SUPPORT`, then bugs in the non-CMOS_SUPPORT path
    cannot fail a test.  They will ship undetected.

    **Mechanics.**  When a module ships as N production variants,
    [conftest.py](../tests/conftest.py) parametrises the bundle
    config (`PROD_DEFS[config]`, `_AC_CLASSIFIER_SOURCES[config]`,
    etc.) and exposes N session fixtures (e.g. `asm_syms`,
    `asm_6510_syms`, `asm_6502_syms`).  Each variant has a matching
    test class in the module's test file.  When adding or removing
    a production variant (Makefile `-D` changes), the bundle list
    moves with it — same commit.

    Cautionary example: the asm_cpu gate escape (doc/README.md
    § Escape Analysis, first canonical application).  The gate bug
    was invisible because only one bundle existed, matching only the
    then c64-65c02 production build (dropped at P4b).  Adding 6510
    and 6502 bundles made the
    bug a failing test in one commit.

11. **Contract matrices drive test matrices.**  When a doc describes
    behaviour parametrised by N axes (e.g. asm_cpu × category,
    build-flag × classifier, side × operation), the doc enumerates
    each cell and decides it.  "Rejects CMOS on NMOS" is one cell of
    a 12-cell matrix and tells you nothing about the other 11.  The
    doc's matrix is exhaustive; the test matrix takes one case per
    distinct behaviour — a cell documented "as for V" shares V's
    test — and runs it on the cheapest tier and platform that has the
    behaviour (§ What earns a test, C3).

    **How this shows up in docs.**  Prefer tables over prose for any
    conditional behaviour.  A contract written as "accepts X on Y;
    rejects otherwise" hides the matrix; a two-axis table makes
    every cell an enumerable testable commitment.  Use [asm_line.md
    § asm_cpu × category gate matrix](modules/asm_line.md) and
    [mn_classify.md § Variants](modules/mn_classify.md) as templates.

    **How this shows up in tests.**  Parametrise the test function
    over the matrix axes.  `@pytest.mark.parametrize` over a list
    of `(source, asm_cpu, expected_behaviour)` tuples makes every
    cell a named case with its own failure line.  Cells the
    contract intentionally leaves open (e.g. "undefined behaviour
    on asm_cpu=3") still belong in the matrix — marked with a
    vocal skip per Principle 9.

    **Invariants over state.**  When a contract is an invariant over
    state — a width cap, a range, a count — the doc states the
    invariant ("no key makes a line wider than 39 columns"), not
    each site's mechanism ("refused if the line is already 39
    wide"), and the test matrix crosses every mutator of the
    measured quantity with the states where one action changes it
    by more than its own size: a tab stop, a carry, a page cross.
    A mechanism written as the contract lets the doc and the code
    agree while the invariant breaks; a matrix of only the linear
    states (a tab-free line) cannot see the jump.

    Cautionary example (editor cap, Escape Analysis 2026-11-21): a
    character typed before a tab moves the tab to the next stop,
    the line by up to 8 columns at once.  The cap checked the width
    before the insert, on the premise that a printable adds exactly
    one column; every cap test used a tab-free line, so 32 spaces
    typed before the seeded tab made a 40-column line.  The
    invariant now leads editor.md § Long lines, and the line-cap
    matrix (`tests/integration/editor_cap.py`, `test_the_line_cap` in
    full on the c64, three representatives on m65) drives printable, INS, TAB, RETURN, RIGHT and the
    DEL join from states with a tab after the cursor.

    Cautionary example (asm_cpu gate): same as Principle 10.
    Pre-amendment asm_line.md documented "asm_cpu values 0/1/2"
    and "the CMOS gate rejects non-CMOS" — a one-axis spec for a
    two-axis problem.  Eleven of twelve cells were unspecified;
    22 of them shipped broken for years before the matrix audit
    surfaced the gap.

    Cautionary example (dot-command input shapes, Escape Analysis
    2026-04-20): the REPL `.` command accepts *four* input shapes
    — empty, hex-pair(s), mnemonic, and an implicit "garbage"
    fallback.  Pre-amendment repl.md listed only three (empty,
    hex, mnemonic); the garbage cell was handled by the code's
    default fallthrough, which silently mapped it to "silent
    redisplay" instead of the intended "syntax error".  Inputs
    like `. .`, `. ,`, `. $`, `. 123` produced no emit and no
    error — the user got zero feedback.  Writing out the full
    four-cell matrix forces the default-case cell to be a named
    commitment ("other → SYNTAX ERROR") rather than whatever the
    code happens to do.  Rule of thumb: every input-classification
    gate needs an explicit rejection cell — "anything else
    silently ignored" is never a contract, it's a bug waiting to
    be found.

12. **Axiomatic modules need no unit tests.**  An **axiomatic module**
    is one that declares only symbol exports — layout slots, RODATA
    literals and tables, BSS reservations, numeric constants — and
    contains no CODE segment.  In CSE these are all of L0 (`zp`,
    `strings`, every `*_tables`, `oplen_tbl`, `dasm_mne_idx`).  An
    axiomatic module has no testable contract beyond "the symbols
    exist and link," which the linker enforces on every build.

    **Why no unit tests.**  A unit test needs something to assert.
    Asserting a generated mask byte (`mn_modes_lo[pidx] == …`) against
    the generator's own output is a mirror test (see Anti-patterns § Mirror tests).
    Asserting `strings_prompt == "cse>"` against a string literal
    is tautology.  The only meaningful correctness check for
    axiomatic data is "does it make consumers behave correctly" —
    and that check lives in the consumers' bundled tests, which
    already link the module.

    **Transitive coverage is the contract.**  Every bundled test
    that links an axiomatic module is a data-integrity test for
    that module.  A corrupt `oplen_tbl[$A9]` fails the oplen oracle
    (`test_mnemonic_tables.py`, which reads the table out of the 6502
    PRG — no bundle links it); a
    misaligned ZP slot crashes any bundle that uses it; a wrong
    `mn_modes` bit fails `test_addr_mode`.  Axiomatic-module bugs
    can't hide — they manifest in every bundle that links the
    broken data.

    **Generated-table subtlety.**  Tables produced by
    `dev/mnemonic_tables.py` (`mn_asm_tables`, `mn6/7_tables`,
    `mn_modes`, `oplen_tbl`) have a second failure mode: a
    generator bug that produces *consistently wrong* data could
    hide from a consumer's test if the generator and consumer
    share the wrong assumption.  The guard is the row sweep of
    `test_dasm` / `test_dasm_m65` (each listing assembled again): every
    opcode is cross-referenced against `dev/instruction_set.py` — the
    independent authoritative source the generator reads; no test file
    restates an opcode by hand.  Tables are tested against an oracle,
    not against themselves.  The generator's own model (profile
    placement, row minimality, no foreign entries per CPU set) is
    pinned by the generator's own checks, which raise;
    `tests/unit/test_mnemonic_tables.py` keeps each set's keys, the
    `oplen_tbl` in the 6502 PRG against `instruction_set.py` and the
    hash seed's independence.

    **TDD Maintenance rule.**  Axiomatic modules are not flagged
    as untested.  The per-module tier table below uses `—` in the
    Tier column with a brief note on where coverage lives.  If an
    axiomatic module ever grows behaviour (a runtime helper, a
    computed lookup, anything in a CODE segment), it ceases to be
    axiomatic and gets a test file at that point.

13. **Partial-result contracts need position-pinning tests.**  A
    function whose success value depends on state *other than* its
    return code — the position of an input pointer after a partial
    parse, a side-effect counter, a residual-input marker — must
    have unit tests that pin that ancillary state, not just the
    return code.  Callers composing such a function can only reason
    correctly about it when the partial-result state is both
    documented (module doc) and executable (test file).

    **How this shows up in docs.**  Any function whose contract
    admits "I consumed some of the input" must publish a table of
    stopping positions for representative inputs.  See
    [expr.md § Partial-mode contract](modules/expr.md#partial-mode-contract)
    as the reference template: a short grammar, a stopping-position
    table, a greediness clause.  The prose must explicitly name the
    caller's obligation (here: enforce end-of-input if you wanted a
    complete parse).

    **How this shows up in tests.**  A `TestStopContract` class (or
    equivalent section) parametrises `(input, expected_value,
    expected_ptr_offset)` tuples and asserts all three fields.
    Asserting only `return_code + value` leaves the partial-result
    state under-specified and invites silent-partial-success bugs
    at every caller.

    **Transitive pinning via hot-loop composition** (Pattern C
    subsumption — see Principle 9).  A partial-result function whose
    ancillary state is *consumed in a hot loop* by a higher-level
    test is transitively pinned: the composition can only succeed if
    the advancement is correct on every iteration, so a regression
    in the advancement corrupts every test that walks it.  Examples:
    `expr.skip_sp` and `addr_mode.asm_skip_ws` are pinned by
    `TestStopContract` / `TestModeParseStopContract`'s whitespace-
    surrounding cases; `gap_buffer.ed_read_byte` is pinned by
    `test_editor.py::read_back` walking the full gap buffer byte
    by byte.  When a partial-result function is already transitively
    pinned, a direct `TestStopContract` would re-exercise the same
    bytes through a thinner harness without catching additional
    regressions — a vocal skip citing Pattern B (subsumed) with an
    explicit pointer at the hot-loop caller is the correct response.
    The module doc still carries the partial-result clause; only the
    direct unit test is subsumed, not the contract itself.

    Cautionary example (Escape Analysis 2026-04-20): `expr_eval`
    accepted `"1x"` as value `1` and left `expr_ptr` at `'x'`.  This
    is *correct partial-mode behaviour* — assembler-operand callers
    depend on it to parse prefixes like `$10,X`.  But the REPL's `?`
    command, which wanted "one complete expression and nothing
    else," had no way to reason about this because the parser's
    stopping contract was implicit: expr.md mentioned `expr_ptr
    advances past the parsed expression` but never tabulated what
    that meant for `"1x"` vs. `"1+1"` vs. `"1,2"`.  `? 1x` silently
    displayed `$01` for years.  A `TestStopContract` at unit tier
    would have made the contract audit-able at a glance; this
    principle would have forced it to exist.

14. **Enumerated-state introductions enumerate the cross-product.**
    *Applies to projects with enumerated states consumed by multiple
    sites — state machines, dispatch tags, mode flags, error codes.
    Stateless libraries may skip.*

    When a new value is added to an enumerated state, the commit that
    introduces the value must also enumerate the cross-product matrix
    of `consumers × values` and decide every cell explicitly.  Cells
    where the new value behaves identically to an existing one become
    explicit "no change" entries — never implicit fall-through.

    **Why.**  An enumerated state is a contract whose surface area is
    `|values| × |consumers|`.  Adding a value grows the surface in one
    direction only at the doc level, but every consumer silently grows
    in the same direction at the code level — its existing branches
    now have to handle one more case.  Branches that fall through
    by default produce implicit decisions the doc never made and
    tests never assert.

    **How this shows up in docs.**  The owning module doc carries a
    `state × consumer` matrix.  Each cell is one of: a named
    behaviour, "as for value V" (explicit alias), or a vocal "no
    change" with reasoning.  The matrix is updated in the same
    commit as the enum value.

    **How this shows up in tests.**  Each cell where the new value
    behaves differently gets a case.  "As for V" and "no change"
    cells are decisions of the doc; they get no test of their own.

    Cautionary example (Escape Analysis 2026-04-22): `dbg_reason`
    gained the `DBG_RTS` value (commit fd1c67b) without enumerating
    its interaction with each command consumer (`t`, `o`, `j`, `g`,
    `r`, `a`, `l`, `s`, `R`).  Most commands fell through identically
    to `DBG_BRK`; the one cell that should have differed (`t` /`o`
    after a clean exit) silently looped.  The bug surfaced weeks
    later as user-reported "stepping after a finished program just
    repeats the last instruction."  A 9-row × 5-value matrix in
    debugger.md and a parametrised test would have made the gap a
    failing test in the introduction commit itself.

15. **Display-content and state-content are different contracts.**
    *Applies to projects whose contract surface includes rendered
    output — TUIs, GUIs, REPLs with on-screen panels, stream
    formatters.  Pure libraries returning structured data may skip.*

    `assert state == X` and `assert screen contains Y` exercise
    different code paths.  Any function that produces rendered output
    must have tests for both: the internal state changes AND the
    visible content the user sees.  A test that asserts only one is
    fooled by code that mutates state without rendering, or renders
    without mutating state, or renders into the wrong region.

    **How this shows up in tests.**  For each rendering function,
    pair every state-change assertion with a screen-content
    assertion.  Use the harness's screen accessors (`screen_text(row)`
    and `screen_row(row)` in CSE) to read the rendered region
    directly.

    **When the render is implementation detail.**  Per Principle 2
    and the corpus principle *Contract the model, not the render*
    ([README.md § Principle 7](README.md#7-contract-the-model-not-the-render)),
    pixel-level mechanics (cursor arithmetic, exact column positions,
    overwrite sequences) are NOT the contract — they belong in code
    comments.  Display-
    content tests assert the *abstract* visible result ("the panel
    shows the new PC value", "the line begins with `;rts`"), not
    the pixel-level recipe.  When the contract genuinely is
    pixel-level (memory dump column alignment, register-panel
    layout), the doc must promote the pixel layout to an explicit
    interface table — at which point asserting it is asserting a
    contract, not implementation.

    Cautionary example (Escape Analysis 2026-04-22): the DBG_RTS
    classification test
    (`test_clean_rts_classified_as_clean_exit`) asserted internal
    state (`dbg_reason == DBG_RTS`, `brk_pc` correct) but never
    read the rendered debugger panel.  Bug 1 ("`; rts at $<j-target>`"
    instead of the user's `main_addr`) ran the wrong code path
    through the renderer while leaving state correct — and shipped
    silently because the test was state-only.  A paired
    screen-content assertion would have caught it.

16. **Cold-init terminal-state assertion.**  *Applies to projects
    with a fault-recovery path that overlaps cold initialisation
    enough to mask a broken cold-init flow.*

    `_main` (cold init) must reach `main_loop_top` without
    `cse_brk_handler` or `cse_recover` ever being entered.  A
    Tier I test hooks both entry-point addresses and fails if
    either fires during a `_cold_init_to_prompt` run.

    **Why this is its own principle.**  CSE's `cse_recover` runs
    a soft-reset (`hw_reinit_body` + `end_debug_body` +
    `refresh_body`) that overlaps enough of `_main` to produce a
    *working-looking* REPL even when cold init has silently
    faulted partway through.  Without this assertion, a test
    that runs cold init and then asserts post-prompt invariants
    will pass against the recovery state and miss whatever
    `_main` skipped.  This bug class escaped once
    (e47efdf — `ed_ensure_init` ordered before
    `sym_clear` corrupted `$0001`, BRK'd into `cse_recover`,
    suite stayed green for months).

    **How to enforce.**  At Tier I, install address-watchers on
    `cse_brk_handler` and `cse_recover` for the duration of the
    cold-init run.  Per [Principle 7 — Pre-cutover stress
    tests](#principles), this is the kind of overlap-mask check
    that must be added *before* the recovery path is trusted as
    a fallback.

17. **Sequence-prerequisite declaration.**  *Applies to modules
    whose entry points have non-obvious init dependencies on
    sibling modules.*

    A module-level entry point that internally calls into
    another module (transitively or directly) must declare the
    prerequisite in its module doc and pin it with a test if
    any caller could violate it.  "Declared" means the prose
    names the prerequisite explicitly — "X must run after Y has
    initialised" — not just "X is called at cold init."

    Cautionary example (e47efdf): `gap_buffer.s::gb_init`
    tail-called `update_workend` → `sym_define`, an undeclared
    dependency on the symbol table being initialised.
    `_main`'s order swapped `sym_clear` and `ed_ensure_init`,
    triggering `sym_define` against `_st_heap = $0000` and
    corrupting the CPU port.  The fix: make `gb_init` a leaf
    (no symbol-table contact) and lift the workend publication
    to `ed_init`'s wrapper, where the prerequisite is satisfied
    by construction.  General principle: prefer making the
    prerequisite go away over documenting it.

18. **Multi-CPU integration-test parity.**  *Applies to
    projects with multiple production binaries that differ only
    in build flags but exercise distinct memory layouts.*

    At least one Tier I test must run against each production
    PRG variant.  Its job is **coarse**: prove that the boot
    path *executes* on every variant.  When integration
    coverage runs against only one variant, a layout-dependent
    regression that prevents boot on the others is invisible —
    not because the bug is CPU-specific (it usually isn't), but
    because the canonical-target run happens to land on bytes
    that mask the failure.

    **Division of labour with detailed contract tests.**
    Per-target *contract* assertions (specific post-cold-init
    state — symbol resolution, free-region fills, etc.) live
    with the canonical debug target only.  They prevent the bug
    at its source.  The multi-CPU layer doesn't duplicate them —
    it just runs the same boot path on each variant and
    asserts it completed.  Detailed = "did the boot do the
    right things?"; coarse = "did the boot complete at all?"

    Cautionary example (e47efdf): the cold-init bug broke all
    three C64 builds of the time (the heap-corruption root cause
    was CPU-agnostic), but the *manifestation* differed by
    variant — the then c64-65c02 produced a clean BRK that recovered into a
    working-looking REPL (test passed via fault recovery),
    6510's BASIC-ROM bytes at the affected address didn't
    produce a clean BRK (CPU timed out wandering the ROM),
    6502 was untested.  Multi-CPU smoke coverage would have
    caught the 6510 timeout on day one regardless of which
    contract specifically broke.

    **CSE implementation:** [conftest.py](
    ../tests/conftest.py)'s `cse_prg_per_cpu` fixture
    (params=`["6510", "6502"]`) yields the per-variant
    PRG; `test_kernel_transition.py::test_cold_init`
    consumes it.

19. **Probe before you pin.**  *Applies to low-level projects
    whose values pass through several encoding or layout layers
    (character sets, memory maps, linker symbols).*

    When a test asserts a number derived from a memory map, an
    encoding or a symbol's meaning, prove the number with a
    one-line probe first — read the PRG, `jsr` the routine and
    read A, look the symbol up in the map — and only then write
    it into the test.  A value pinned from memory costs a red bar
    whose cause is the test, not the code, and a pinned wrong value
    that happens to pass is worse.

    Cautionary example (Phase 24, the cold-init tests): three
    red-bar cycles in a row from unprobed values — `"workend"` in
    PETSCII where the table holds screencodes (`$57` against
    `$17`); `WORKSTART` as `$07FF` where it is `$0800` (TXTTAB−1
    was the wrong derivation); `cse_start` and `cse_zp_end` read
    as byte values where they are routine entry points.

20. **A test proves the effect from a state the effect changes.**
    *Universal.*

    A test of a selection — a CPU set, a mode, a flag, a theme —
    starts from a state *other* than the one it selects, so that a
    selection that does nothing fails.  A test of a contract asserts
    the contract's effect (the bytes stored, the state changed, the
    line printed), not only that no error was reported.  "No error"
    and "already in the selected state" both pass for an
    implementation that does nothing.

    Cautionary example (P4): the tests of `.cpu` and `u` started
    from the CPU set they selected and checked only the error
    count; and a mutated copy showed a test that could not fail at
    all (`assert x == a if c else b` parses as a conditional
    assert).  The P4 review rewrote them to start elsewhere and
    assert the set that results.

21. **Retiring a test re-homes its clauses.**  *Universal.*

    A commit that retires tests — a mirror test replaced, a file
    moved to another tier, a class deleted as redundant — lists the
    contract clauses the retired tests covered and names, for each,
    the surviving test that covers it or a TODO entry that will.
    "Coverage lives elsewhere" names the tests; a clause with no
    name keeps its retired test until it has one — unless § What earns
    a test retires the clause itself (C1–C8), and the commit says
    which.  Coverage that
    disappears with a retirement disappears silently: the suite
    stays green and nothing marks the gap.

    Cautionary example (editor cap, Escape Analysis 2026-11-21): the
    April cap tests were Python mirrors (`TabGapBuffer`).  `6066d8e`
    moved them to `tests/retired/` and `e3c6f4e` deleted them with
    "active coverage already lives in
    tests/integration/test_editor.py" — true for the render and
    scroll mirrors, false for the cap, which had no c64 test from
    2026-04-19 until the escape seven months later.

22. **Interactive state gets a model-based sequence test.**
    *Applies to modules driven by a stream of commands whose state
    persists between them — an editor's keys, a monitor's commands,
    a protocol's messages.*

    Besides the contract matrix (each command from a known start,
    Principle 11), such a module gets a test that drives seeded random
    command sequences and checks the whole observable state after
    every command against a small reference model of the contract —
    the text as lines, a cursor, a clipboard — not of the algorithm.
    The state one command leaves (a clipboard filled, a mark set, a
    view scrolled) is then the next command's start, which a matrix
    that begins every case from a load never reaches.  The suite runs
    one fixed seed of about a hundred commands, on the cheapest
    platform that runs the module's source (§ What earns a test, C3);
    a wider search — more seeds, longer runs — is run by hand when the
    module changes.  A failure names its seed, its step and the
    commands before it, and its shortest form joins the matrix.  The model is a
    statement of the contract, so it is not a mirror test (§
    Anti-patterns): it never re-implements the ASM's routine.

    Cautionary example (clipboard, Escape Analysis 2026-11-21): a
    hardware test found a line swap corrupting the text after a copy
    and paste, and the view jumping to the top after a paste on the
    bottom row.  Every swap case of `editor_clip.py` began from a load,
    where the clipboard is empty, and every case ran on 3–5 lines at
    the top of the view.  The swap's cursor moves kept their count in
    `ed_tmp`, which `gb_cursor_left` used as scratch only while a
    clipboard was present.  A random key-sequence test against a line
    model (`editor_seq.py`) found the first within 15 keys of every
    seed and the second within 200.

    The observable state includes what the module shows, not only
    the numbers that should produce it: the model renders every row
    and the test compares the screen.  Cautionary example (2026-11-26
    sweep): `editor_seq.py` checked the buffer and the view's line
    numbers, and a RETURN on the bottom row left the row above stale
    since the editor's port; with the rows compared, five of its eight
    seeds catch it; the suite runs seed 4, which reaches the stale row
    at step 15.

23. **A watermark takes the worst shape.**  *Universal.*

    A test that bounds a depth — stack, buffer, nesting, a queue —
    drives the worst-shaped input the grammar or the protocol admits,
    at its longest, not the deepest-looking one: every resource the
    shape can hold at once held at once.  For a recursive-descent
    parser that is an operator pending at every precedence level of
    every nesting level, to the line's limit; plain nesting holds
    only the nesting's frames.  The bound the test pins is the one the
    contract states, and a change that costs depth (the cost line,
    [README § The CDD Method](README.md#the-cdd-method), Step 1)
    re-measures it.

    Cautionary example (2026-11-26 sweep): `TestKernelStackDepth`
    nested plain parentheses and measured about 130 B against a stated
    160 B ceiling; the code review's one operator engine had raised a
    pending operator to 8 bytes, and the deepest 39-character line,
    with operators pending, took 200 B.  The test never left an
    operator pending (now `test_deepest_line`).

## Anti-patterns

Two shapes of test to avoid.  Don't add more of them; when you
touch one, consider whether to retire it.

### Mirror tests

A "mirror test" is a Python function that re-implements an
algorithm under test, plus assertions that compare the mirror's
output against expected values.  The trap: the test verifies
the *mirror*, not the ASM.  When the ASM diverges from the
mirror, the test still passes because the mirror is what's
running.

Two cautionary examples from CSE history (the implementations
have since been retired in favour of `C64Emu`-based real-ASM
coverage; the patterns are kept here as descriptions of the
anti-shape):

- **Pure-Python mirror of `editor.s::ed_render_line`.**  A
  `render_line(gb, line_num)` helper re-implemented the
  gap-buffer walk and the PETSCII → screen-code conversion in
  Python, then `TestRendering` asserted its output against
  expected screen rows.  If the real `ed_render_line` changed
  its conversion rule, stopped handling the gap, or read from
  the wrong pointer, the test still passed — because the test
  was running the Python `render_line`, not the ASM.

- **`TestScrollMemmove` mirroring `ed_scroll_up` /
  `ed_scroll_down`.**  Added as a regression test after a
  byte-level memmove bug in `ed_scroll_down` lived undetected
  for months.  The test exercised Python re-implementations
  (`scroll_up_memmove` / `scroll_down_memmove`) of the row-by-row
  copy.  It could not catch the same class of bug because the
  actual ASM memmove never ran under the test.

The right fix for both: load the production PRG into `C64Emu`
and exercise the real `ed_render_line` / `ed_scroll_up` /
`ed_scroll_down` against real screen RAM at `$0400`.  `C64Emu`
provides the KERNAL, screen RAM, and banking — no ASM stubs
needed.  Coverage lives in
[`tests/integration/test_editor.py`](../tests/integration/test_editor.py).

### Implementation-detail tests

A test that asserts on internal state — a particular ZP byte,
loop counter, intermediate buffer — locks the implementation
to its current shape and prevents legitimate refactoring.

Test contracts.  A contract is what the documented interface
promises: inputs, outputs, side effects on documented state,
return flags, error codes.  Anything else is implementation
detail and the test must not depend on it.

The exception: if the test exists *because* a previous bug was
caused by an internal state slip-up (e.g. a stale accumulator,
a clobbered Y register), and the test is documented as a
regression test for that specific bug, then asserting on the
internal state is fine — but flag it explicitly in the test
docstring so future maintainers know why it looks unusual.

### Test-only surface

An export, a return value, a flag, a count or a parameter range that
only a test consumes.  It looks like a contract — documented, pinned,
green — but no product path depends on it, so every byte of it is
cost without use, and its test keeps it alive: a review that would
remove it finds a red test and a documented clause defending it.

Retire it with the tests that pin it: the export goes (or the routine,
when nothing calls it), the return or the count is narrowed to what
the product uses, the doc clause goes with it, and the tests are
rewritten against the product's use.  Where a test needs an internal
entry point (a stub's target, a slot of a table), the export stays and
is justified in `dev/audit_test_only.py`'s exemption list, which CDD
Maintenance item 7 reads.

`dev/audit_test_only.py` finds exported symbols no source in `src/`
names besides their definition (gated by `dev/audit_doc.py`,
audit 7).  Return values, flags and
counts are not mechanically visible: the TDD Analysis and the
[CDD Code Review](README.md#cdd-code-review)'s *who reads this?* lens
find them.  Cautionary examples from the 2026-11 code review:
`mode_parse`'s operand count, which no caller read; `dbg_bp_count`,
which only the tests called; the zone F and C dispatch, which held
three mnemonic groups apart for no product reason; `scroll_up`'s row
count, which its one caller always set to 1.

### The TDD Analysis

The TDD Analysis is performed as step 3 of the CDD Method, after
the CDD Analysis and before implementation.  It must:

1. **Identify test gaps** — what existing tests cover the affected
   code, and where are the holes?  Name every test-only consumer the
   change adds or keeps ([§ Test-only surface](#test-only-surface)).
2. **Recommend test changes** — new tests to write, existing tests
   to update, obsolete tests to remove.
3. **Assess automation feasibility** — for each change, is automated
   testing practical?  If not, state why and what alternative
   verification is used.
4. **Flag implications** — if the test analysis reveals that the
   intended code change needs adjustment (e.g. an interface must
   change to be testable), this triggers a CDD Feedback Round before
   proceeding.

The TDD Analysis is included in the final CDD Report.

The output of the TDD Analysis — the list of tests to write or
update — feeds directly into Step 4.  Within Step 4, tests are
written first (matching the documentation), then code is written
to pass them.  Tests are the specification in executable form;
they must be green before Step 5 begins.

## Harness limitations

Documented constraints of the `C64Emu` + `py65` harness that put
specific code paths out of reach.  Each entry names the mechanism,
the affected tests, and the recommended skip pattern.

No entries are active.

## Per-module tier assignment

| Module | Layer | Tier | Harness |
|---|---|---|---|
| zp, strings, *_tables, oplen_tbl, dasm_mne_idx, help_text | 0 | — | (pure data; the generators check their own models; `tests/unit/test_mnemonic_tables.py`, `test_help_text.py`) |
| **cse_io** | 1 | U | leaf bundle in `test_cse_io.py` |
| **mem** | 1 | U | conftest `mem` bundle (zp + mem) |
| **mn6 / mn7 / mn_classify** | 1 | U | the `asm_core` bundles |
| **screen** | 2 | I | hardware-adjacent by nature (VIC registers, KERNAL cursor sync); C64Emu is the natural home even though it doesn't model VIC internals |
| **log** | 2 | U | bundle: log + screen + cse_io (PLOT via shared `kplot_stub`) |
| **symtab** | 2 | U | leaf bundle in `test_symtab.py`: symtab + mem |
| **asm_err** | 2 | U | via `asm_core` bundle (`test_asm_err.py`) |
| **expr** | 3 | U | via `asm_core` bundle |
| **opcode_lookup** | 3 | U | via `asm_core` bundle |
| **addr_mode** | 3 | U | via `asm_core` bundle (`test_addr_mode.py`) |
| **asm_line** | 3 | U | `asm_core` bundle |
| **dasm** | 3 | U | `dasm` bundle |
| **breakpoints** | 3 | U | leaf bundle in `test_breakpoints.py` — BP-table CRUD; m65: `test_breakpoints_m65.py` (zp + mem + breakpoints) |
| **gap_buffer** | 3 | U | conftest `gap_buffer` bundle — gap-buffer primitives + sequential reader |
| **debugger** | 4 | I | step/BRK state + userland-transition gates; BP-table CRUD is `breakpoints`' (L3) |
| **asm_src** | 4 | U | `asm_src` bundle |
| **disk** | 4 | I | needs KERNAL LOAD/SAVE/CHKIN; on C64Emu with a virtual 1541 (§ Virtual IEC drives) |
| **help** (m65) | 4 | I, X | the popup on the m65 PRG (`test_m65_help.py`, M65Emu); its border glyphs in xmega65's character ROM (`tests/emulator/test_m65_help.py`); the text and its generator at U (`test_help_text.py`) |
| **editor** | 4 | I | observable behaviour goes through screen RAM + keys; gap-buffer primitives are `gap_buffer`'s (L3) |
| **repl / main** | 5 | I | Layer-5 cycle; only testable full-PRG |
| **loader** | 6 | I | `test_loader.py`: `loader_entry` against `load_prg`'s Python relocation (m65: against `install_prg()`) |

## Framework

All tests use **pytest**.  The test files are split into three
directories, one per automated tier:

```
tests/
├── conftest.py          — Bundle, the bundle and PRG fixtures, SymbolTable
├── emu_base.py          — EmuBase: what C64Emu and M65Emu share
├── c64emu.py            — C64Emu, the C64 harness
├── iec_drive.py         — the virtual IEC drive, both harnesses' (§ Virtual IEC drives)
├── m65emu/              — M65Emu, the m65 harness (§ M65Emu)
├── xmega65.py           — the xmega65 driver (recorders; Tier X)
├── asm_dasm_runner.py   — asm_line / dasm_insn runners and the listing oracle
├── fixtures/            — golden files, the MEGA65 compendium tables
├── unit/                — Tier U tests (bundles; the harness models,
│                          generator, audit and build-gate tests)
├── integration/         — Tier I tests (C64Emu / M65Emu + full PRG)
└── emulator/            — Tier X tests (xmega65; run by path)
```

Unit-tier tests load a small bundle binary (module + its
linking-down closure + a stub for linker scaffolding) into a bare
`py65.MPU` (an m65 bundle into M65Emu's `MPU45GS02`).  No KERNAL, no
banked memory, no interrupts — just the module's code + its data.

Integration-tier tests load the debug 6510 PRG
(`build/debug/6510/cse.prg`, the default build) into `C64Emu` — the
m65 tests the debug m65 PRG into `M65Emu` — and call into any function
by its `.lbl`-file address.  Debug builds include `-g`
symbols, so the `.lbl` file contains all labels rather than just
exports.  For build details see
[build_system.md § Test build pipeline](build_system.md#test-build-pipeline).

### C64Emu — emulator class

`C64Emu` is the C64 builds' harness.  What it shares
with `M65Emu` — the run loops, the interrupt scheduler and jiffy tick,
the keyboard matrix, `load_prg()`, `set_cursor()`, `init_cse()` — lives
in `tests/emu_base.py`
([§ M65Emu, Interface](#m65emu--the-m65-integration-harness)).  It provides
a 6502 CPU, 64 KB RAM, the original C64 KERNAL ROM at $E000–$FFFF,
and just enough C64 hardware modelling to run CSE code under py65.

#### Construction

```python
from c64emu import C64Emu

emu = C64Emu()          # rom_path= overrides rom/kernal_cbm.bin
```

On construction:

- 64 KB RAM zeroed.
- Original C64 KERNAL ROM (`rom/kernal_cbm.bin`, required) loaded as
  a ROM overlay at $E000–$FFFF; BASIC (`rom/basic_cbm.bin`) and the
  character ROM (`rom/chargen_cbm.bin`) when present.
- Processor port: DDR (`$00`) = `$2F`, `$01` = `$36` — CSE's runtime
  banking: BASIC out (`$A000`–`$BFFF` is RAM), KERNAL and I/O in.
- Bank-switch emulation: writes to `$01` switch the overlays as the
  PLA does (HIRAM: KERNAL, used by `mem.s::kernal_bank_out`; LORAM +
  HIRAM: BASIC; CHAREN = 0: the character ROM over I/O); a read of
  `$01` returns the DDR-gated value.  Writes always go to the RAM
  underneath, but for `$D000–$DFFF`: the I/O has bytes of its own
  (`io`, 4 KB; `ram` is the 64 KB of RAM), read and written while
  it is mapped (CHAREN = 1 and LORAM or HIRAM = 1, as `$35`–`$37`);
  with `$34` (or `$30`) the RAM under it is read and written; with
  CHAREN = 0 and HIRAM or LORAM set the character ROM is read and a
  write goes to the RAM.  So a test sees whether a save went into
  the VIC's registers or into the RAM below them (test_editor.py
  `TestReplScreenSave`; the model: test_c64emu_banking.py
  `TestRamUnderIo`).
- With a KCODE segment in the symbols (`__KCODE_RUN__`,
  `__KCODE_SIZE__`), a **KCODE guard** (`_kcode_guard`) checks every
  PC from `$E000` up to the vectors (`$FFFA`) against the rule of
  [memory_design.md § Banked
  layout](memory_design.md#banked-layout-e000ffff): cold code runs
  under the KERNAL with the KERNAL out (`CCALL`), and nothing else
  does.  With the KERNAL in, the ROM's own code runs in KCODE's range
  too (its `UDTIM`, `$F69B`, and the code after it; on the 6510 the
  NMI entry `$FE43` as well), so a call without `CCALL` is a PC at one
  of KCODE's labels reached from below `$E000` (the step before ran
  below `$E000`, or the harness started the run there) and not by an
  interrupt entry; a trap on a jump-table entry (a virtual drive's)
  that returns into the ROM is the ROM's flow.  With the KERNAL out,
  a PC under it outside KCODE is cold code that reached a KERNAL
  routine.  Either stops the run with `RuntimeError`, so every test
  that runs cold code checks the rule.  `test_a_cold_call_without_ccall_stops`
  (test_repl.py) checks the guard fires, and
  `test_io_sync_with_the_kernal_out` checks `io_sync` with the KERNAL
  out.
- Screen RAM ($0400–$07E7) filled with $20 (space).
- Color RAM ($D800–$DBE7) filled with $01 (white).
- KERNAL ZP state initialised: cursor at row 0 col 0, screen line
  pointers ($D1/$D2, $F3/$F4) set for row 0, the logical line's last
  column (LNMX `$D5`) = 39, cursor disabled
  ($CC = 1), text colour ($0286) = $01, keyboard buffer empty
  ($C6 = 0), screen page `$0288` = `$04`, the line-link table
  ($D9–$F1) with every row a line of its own.
- The page-3 vectors ($0314–$0333) as the KERNAL's `RESTOR` sets
  them (run once in a scratch CPU).
- KERNAL I/O defaults as its cold start leaves them: no open files
  (LDTND `$98` = 0), input from the keyboard (DFLTN `$99` = 0),
  output to the screen (DFLTO `$9A` = 3), no file selected (LA, SA,
  FA `$B8`–`$BA` = 0) — so a program's own `CHROUT` prints on the
  screen, and `OPEN`/`CLRCHN`/`CLOSE` start from an empty file table.
- CPU stack pointer at $FF.
- An empty serial (IEC) bus: CIA2 port A (`$DD00`) reads CLK IN
  (bit 6) and DATA IN (bit 7) as the inverse of the C64's own CLK
  OUT (bit 4) and DATA OUT (bit 5) — no device ever pulls a line —
  so a KERNAL `OPEN`/`LOAD`/`SAVE` on a serial device fails at once
  with "device not present" (`ST` = `$80`, error 5), as on a C64 with
  no drive.  `attach_drive()` puts a virtual drive on the bus
  ([§ Virtual IEC drives](#virtual-iec-drives)).

The KERNAL is **not** initialised via the reset vector — ZP state
is set up directly.  This avoids the KERNAL init routine's
hardware probing (VIC-II, CIA) which has no effect in py65.

#### Execution

```python
def jsr(self, addr, *, carry=None, max_cycles=500_000, **regs)  # regs: a, x, y
steps = emu.jsr(addr, a=0, carry=True)
```

`jsr(addr)` simulates a JSR to `addr`:

1. Resets the stack to hold the sentinel return address
   (`SENTINEL` = `$DFF0`, an I/O address CSE never executes; SP =
   `$FD`).
2. Sets the A/X/Y given (and the carry, if given); the others keep
   their values.  Sets PC = `addr`.
3. Steps the CPU until PC reaches the sentinel address.
4. Returns the step count (`max_cycles` bounds steps, not cycles).
5. Raises `TimeoutError` if `max_cycles` is exceeded (reports
   the stuck PC).

`run_until(addr, start_at=…)` steps to an address without a sentinel
(e.g. `_main` to `main_loop_top`); `run_steps(n)` runs a fixed number
of steps.

After `jsr()` returns, the CPU registers and memory are
available for assertions:

```python
assert emu.a == 0x42
assert emu.memory[result_addr] == expected
assert emu.carry                # carry flag
```

#### Register accessors

`emu.a`, `emu.x`, `emu.y`, `emu.sp`, `emu.p` — read/write CPU
registers.  `emu.carry` — read/write the carry flag; `emu.zero`,
`emu.negative`, `emu.overflow` — read the other flags.
`emu.pc` — program counter.  `emu.memory` — the 64 KB
address space (with bank-switching applied transparently).

#### Keyboard injection

```python
emu.inject_key(petscii_byte)    # enqueue one byte at $0277+
emu.inject_keys(b"HELLO\r")    # enqueue a string
```

Writes to the KERNAL keyboard buffer ($0277–$0280) and
increments $C6; an eleventh pending key raises `OverflowError`.
Used by tests that exercise `GETIN`-based input (cse_io.s
`io_kbhit`, REPL `read_line`).  `press_key()` / `press_stop()` /
`press_restore()` drive the matrix and RESTORE instead
([§ M65Emu, Interface](#m65emu--the-m65-integration-harness)).

#### PRG loading

```python
prg, map_path = cse_prg                  # the fixture's (PRG, map) pair
emu = C64Emu()                           # KERNAL + screen ready
emu.load_prg(prg, map_path)              # load production binary
```

`load_prg(path, map_path=None)` reads a `.prg` file (2-byte load-address header
+ payload), writes the payload at the load address, loads every
symbol of the `.lbl` file beside the companion `.map`, and copies
each relocated segment to its run address (shared with M65Emu:
[§ M65Emu, Interface](#m65emu--the-m65-integration-harness)).
Symbols are looked up by name:

```python
addr = emu.sym("asm_line")       # any label of the .lbl; KeyError if absent
addr = emu.sym_opt("ed_dirty")   # None if absent
```

Since the full production binary is loaded, every module's real
code satisfies every import — no ASM stubs are needed for
inter-module dependencies.  The emulator + real KERNAL provide
the hardware environment (PLOT, GETIN, screen RAM, banking).

Application-level test setup (writing input buffers, pre-loading
symbols, preparing gap-buffer content) is done from Python by
writing directly to memory at the symbol's address.

#### Virtual IEC drives

```python
drive = emu.attach_drive(8)             # a fresh, empty 1541 as device 8
drive.put("FOO", b"\x00\xc0...", type="PRG")
emu.jsr(emu.sym("exec_line"))           # cse's own disk code runs
assert drive.get("BAR") == b"..."       # what the drive received
assert drive.status == "00, OK,00,00"
emu.attach_drive(9, Drive1541.from_d64("dev/test.d64"))
```

The drive is `tests/iec_drive.py`'s and the calls are `EmuBase`'s, so
C64Emu and M65Emu share them; on M65Emu it serves the units CBDOS does
not manage (10, 11), as [§ The m65 PRG on M65Emu](#the-m65-prg-on-m65emu)
(*The disk on m65*) states.
`attach_drive(device=8, drive=None)` puts a drive on the serial bus as
device 8–11 (a fresh `Drive1541` unless one is given) and returns it;
`detach_drive(device)` takes it off, and with the last drive gone the
bus is the empty one above again.  `emu.drive(device)` is the drive
attached there.

**The bus.**  While a drive is attached, the KERNAL's serial-bus
routines — `TALK`, `LISTEN`, `SECOND`, `TKSA`, `CIOUT`, `ACPTR`,
`UNTLK`, `UNLSN`, at the addresses the KERNAL's jump table names — are
trapped (`EmuBase.add_trap()`): each carries its byte to or from the
addressed drive in Python and returns as the routine would (carry
clear, X and Y kept).  Everything above them is the KERNAL's own code:
`OPEN`, `CLOSE`, `CHKIN`, `CHKOUT`, `CHRIN`, `CHROUT`, `CLRCHN`,
`LOAD`, `SAVE`, the file table, `ST`.  So:

- a device number with no drive is not served: the KERNAL's own
  routine runs against the empty bus above, as on a C64 without that
  drive — `ST` bit 7 (device not present; `OPEN` with a name and
  `LOAD` fail with error 5), and a `CHKIN` on such a device hangs in
  the KERNAL's talk turnaround (`TKSA` waits for a talker to pull CLK),
  as a stock C64 does;
- `ACPTR` sets `ST` bit 6 (EOI) with a file's last byte; from a channel
  with nothing to send (a file that failed to open, or one read out)
  it returns `$0D` with `ST` = `$42` (EOI + read timeout) — so `LOAD`
  of a missing file fails with error 4, "file not found", and `CHRIN`
  returns `$0D` with that status, as on a real 1541;
- no bit timing, no ATN handshake, no cycle cost: a trap is free.

**The drive** (`Drive1541`) is an in-memory 1541: a directory of
named files (`DiskFile`: name as PETSCII bytes, data, type `PRG` /
`SEQ` / `USR` / `REL`, locked), a disk name and ID, `write_protect`,
and the DOS as the bus sees it:

- **Channels 0–14** open a file by the name sent under `OPEN`:
  `[@][d:]name[,type][,mode]` with type `S`/`P`/`U`/`L` and mode
  `R`/`W`/`A`.  Without a mode, channel 1 writes (a `PRG`) and the
  others read; a write without a type makes a `SEQ`.  A read takes the
  first file matching the name (`?` and `*` wildcards, any type unless
  one is given).  A write commits the file when its channel is closed;
  `@` replaces an existing file in its directory slot.  Channel 0 with
  `$` (also `$0`, `$:pattern`) reads the directory.
- **Channel 15** takes commands — sent as `OPEN`'s name or `PRINT#`ed
  and run at `UNLSN` — and sends the status.  Commands: `S:pat[,pat…]`
  scratch (unlocked files only), `R:new=old` rename, `N:name[,id]` new
  (empties the directory), `I` and `V` (no-ops), `UJ` reset.  Closing
  channel 15 closes every channel.
- **The status** is the CBM DOS string `NN,TEXT,TT,SS` sent with a
  trailing CR, EOI on the CR; once read out it is `00, OK,00,00`.  At
  attach it is `73,CBM DOS V2.6 1541,00,00`.  Codes: 00 OK, 01 FILES
  SCRATCHED (TT = the count), 26 WRITE PROTECT ON (a write, scratch,
  rename or new on a protected disk), 30/31/33/34 SYNTAX ERROR (bad
  parameter, unknown command, wildcard in a written name, no name),
  62 FILE NOT FOUND, 63 FILE EXISTS (a write without `@`, a rename
  onto a name in use), 64 FILE TYPE MISMATCH, 72 DISK FULL (a close
  that would pass 664 blocks; the file is dropped), 73 at reset.
- **The directory** (`directory()`, the `$` file) is a BASIC program
  loading at `$0401`, as the 1541 formats it: link `$0101` per line;
  the header, line 0: RVS ON, the disk name in quotes padded to 16
  bytes with shifted spaces (`$A0`), the ID, `$A0`, `2A`; one line per
  file — line number = blocks (254 data bytes each, at least 1), 3/2/1
  leading spaces for 1/2/3 digits, the name in quotes padded to 16,
  a space, the type, `<` if locked, the text padded to 27 bytes; last
  `BLOCKS FREE.` (664 less the files' blocks) and the `$0000` end.
- **Host side** for tests: `put(name, data, type)`, `get(name)`
  (`KeyError` if absent), `find(name)`, `names()`, `files`,
  `blocks_free`, `status`, `write_protect`.
- `Drive1541.from_d64(path)` reads a 35-track `.d64` image once (disk
  name, ID, every closed file of a known type, with its
  data from the sector chain); nothing is written back.

Not modelled: disk geometry and the BAM (blocks are counted, not
allocated), relative files, `M-R`/`M-W`/`B-` commands, timing, `@`'s
replace bug, more than one disk per drive.
`tests/unit/test_c64emu_disk.py` pins the model's directory format and
the empty bus; cse's disk paths run on it
in `test_disk.py`, `test_repl_disk.py` and `test_editor.py`, and on
M65Emu in `test_m65_disk.py`.

### SymbolTable — encapsulated symbol resolution

All symbol lookups — in conftest bundles, leaf module tests, and
C64Emu integration tests — go through the `SymbolTable` class in
`conftest.py`.  Test code accesses symbols by name and never
touches file formats, paths, or parsing logic:

```python
from conftest import SymbolTable

s = SymbolTable(lbl_path)
addr = s["mode_parse"]       # KeyError with helpful message if missing
addr = s.get("sym_wide")     # None if missing
"bar" in s                   # membership test
```

`SymbolTable` parses ld65 `.lbl` files (VICE label format).  All
test binaries are assembled with `ca65 -g` and linked with
`ld65 -Ln`, so the `.lbl` file contains every label — exported,
module-internal, and `@local` — at absolute addresses.  No
map-file regex, no listing-file segment offsets, no BSS arithmetic.

### conftest.py — fixtures and auto-rebuild

`conftest.py` provides session-scoped fixtures that auto-build
test binaries when sources change.

**Test bundle architecture.**  Interdependent modules are linked
into a single "bundle" test binary rather than per-module binaries
with expanding mock stubs.  True leaf modules (zero or few imports)
get their own small binary.

#### conftest bundles

| Bundle (fixture) | Modules | Stub | Tests |
|--------|---------|------|-------|
| `asm_core` (`asm_syms`, `asm_6510_syms`, `asm_6502_syms`, `AsmCoreSymbols(config)`) | zp, strings, cse_io (`io_is_blank`, `pet_to_scr`), opcode_lookup, asm_line, asm_err, addr_mode, expr, symtab, mem, mn_modes, mn_asm_tables, mn_classify + mn7, mn7_tables (6510, 65c02, 45gs02) or mn6, mn6_tables (6502) | `asm_core_test_stub.s` (linker symbols; `log_warn` mock); the `45gs02` variant links with `dev/m65_test.cfg` | test_addr_mode, test_asm_line, test_opcode_lookup, test_expr, test_asm_err, test_asm_m65, test_expr_m65, test_dasm_m65 (round trips), test_mn_classify (m65 keys) |
| `asm_src` (`as_syms`) | asm_core's modules (mn7 set) + asm_src; cse_io's own output (`io_putc`, `io_utoa`, …) writes the bundle's screen | `asm_src_test_stub.s` (source reader, `newline` and `log_*` mocks); `dev/asm_src_test.cfg` | test_asm_src |
| `dasm` (`dasm_syms`, `dasm_bundle(config)`) | zp, dasm, dasm_tables, mem | `dasm_test_stub.s` (linker scaffolding only); the `45gs02` variant links with `dev/m65_test.cfg` | test_dasm, test_dasm_m65 |
| `log` (`log_syms`) | zp, strings, cse_io, screen, log | `cse_io_test_stub.s` (shared `kplot_stub`) | test_log |
| `mem` (`mem_syms`) | zp, mem | (none; `__BORDER_RUN__` via `ld65 -D`) | test_mem |
| `gap_buffer` (`gb_syms`) | zp, strings, mem, symtab, gap_buffer | (none; `__BORDER_RUN__`, `__BUF_FLOOR__` via `ld65 -D`) | test_gap_buffer |

Every bundle links with `dev/test.cfg` (ZP at `$0000`, the rest at
`$4000`) unless the table names another config, is assembled with
`ca65 -g --cpu 6502` and lands in `build/<stem>.bin` / `.map` / `.lbl`
/ `.flags`.

**Variants (Principle 10).**  A bundle ships one variant per CPU
set whose build-time code paths differ in its modules: `asm_core` and
`dasm` — `6502`, `6510`, `65c02` (the CMOS mode), `45gs02` (on
M65Emu), the classifier's keys tested through `asm_core`; `asm_src` — `65c02` (on the C64 builds and m65 the
source assembler is tested on the PRG too).  The `65c02` variants are
the CMOS mode's only build: no PRG has the set, so they are what
keeps it supported.  Each variant is named after its CPU set (the
generator's `CPU_SETS`) and uses the `-D` set of its build
(`conftest.PROD_DEFS`, held to the Makefile by `test_build_parity.py`
for every set the Makefile builds;
[build_system.md § Builds and CPU sets](build_system.md#builds-and-cpu-sets));
the `65c02` variants keep the un-suffixed names (`asm_core_test`),
the others carry the set (`asm_core_6510_test`).  One
`conftest.Bundle` builds every variant and rebuilds it when it is
missing, older than a source, a shared include (`src/*.inc`), a
listed generated dependency or the linker config, or built with
another `-D` set (its `.flags` stamp).  The bundles whose modules
have no CPU-gated code (`log`, `mem`, `gap_buffer` and the C64 leaf
bundles below) build one variant, with the `6510` `-D` set and
`-t c64`, as production does.

The `asm_core` bundle includes the `asm_err` leaf module for
error-state primitives that `addr_mode`, `opcode_lookup`, and
`asm_line` share.

The bundle principle: when adding a cross-module dependency, add
the module to the existing bundle rather than creating new mocks.
Only create a new bundle when the dependency graph forks into a
genuinely separate subsystem.

#### Shared slim mocks

The stubs listed in the tables above are almost all pure linker
scaffolding (`__BORDER_RUN__`, BSS buffers, test entry points) — no
behavioural substitution for real modules.  One exception is
sanctioned: **`cse_io_test_stub.s` exposes `kplot_stub`, a short
functional replacement for KERNAL `$FFF0` (PLOT)** using cse_io's
own `scr_lo` / `scr_hi` tables.  py65 has no KERNAL ROM, so every
Tier U bundle that exercises `io_sync` (directly or transitively)
must supply PLOT from somewhere.  Giving each bundle its own inline
re-implementation would violate Principle 5 (mock scope) — instead
all bundles that need PLOT link the shared `cse_io_test_stub.s`
and patch `$FFF0 → kplot_stub` at setup time.

Policy:
- Behavioural mocks are *exceptional* and must be *shared* — one
  implementation in `dev/`, linked into every bundle that needs it.
- Each behavioural mock is documented here with its justification
  (why an inline replacement is necessary, what production behaviour
  it replicates).
- A mock that drifts from production behaviour is a bug; the
  `kplot_stub` tracks PLOT's CLC-set / SEC-get contract exactly,
  using cse_io's production row-address tables so mock/prod
  divergence is structurally impossible.
- New mocks require explicit sign-off via CDD Method (contract
  clause + test policy change).  Not an ad-hoc decision.

**Recorded bundle-local mocks.**  Two assembler bundles predate the
policy and stand in for modules they do not link.  Each is recorded
here with its justification; the behaviour they replace is covered
at Tier I on the full PRG (`test_repl.py`'s `a` / `.` tests), and a
stub that grows behaviour beyond this list is a policy violation.

| Stub | Replaces | Behaviour | Why |
|---|---|---|---|
| `asm_core_test_stub.s` | `log_warn` (log.s) | counts calls in `_warn_witness` | The bundle does not link log.s (screen, cse_io, PLOT); the counter is how test_addr_mode observes the ACC label-shadow warning. |
| `asm_src_test_stub.s` | `ed_read_line`, `ed_read_rewind` (gap_buffer.s) | read NUL-separated lines from `_test_src_buf` (`$FF` = EOF); OR `$01` into `_bank_witness` | Keeps the test input a flat byte image, and the witness proves `asm_assemble` reads its source with the KERNAL banked out. |
| `asm_src_test_stub.s` | `log_open` (log.s) | counts LOG_WARN opens in `_warn_witness` | Observes the truncation warning without a screen. |
| `asm_src_test_stub.s` | `newline` (screen.s); `log_close`, `log_warn`, `seg_line` (log.s); `define_ws_syms` (gap_buffer.s) | no-ops | screen.s, log.s and gap_buffer.s are not linked; what they would print is not under test there (cse_io.s is linked: its own output writes the bundle's screen). |
| `asm_src_test_stub.s` | `puts_imm` (log.s) | skips the inline string word | Callers in asm_src need the symbol and the stack shape, not the text. |
| `asm_src_test_stub.s` | `clip_base` (gap_buffer.s) | a BSS word the entry sets to `$E000` | The workspace's upper bound without the gap buffer: the bundle's workspace is `$0800`–`$DFFF`. |

#### Leaf module tests

Well-encapsulated leaf modules — those with zero or near-zero
cross-module dependencies — declare their own `conftest.Bundle` in
the test file (same build rules, `PROD_DEFS` and rebuild tracking as
the conftest bundles).  The stub provides only linker-required
scaffolding (banking helpers, BSS buffers, a test entry point), not
reimplementations of other modules.

| Test file | Module | Stub | Why leaf |
|-----------|--------|------|----------|
| `test_cse_io.py` | cse_io.s | `cse_io_test_stub.s` | Zero imports |
| `test_symtab.py` | symtab.s | `symtab_test_stub.s` | Only banking helpers |
| `test_breakpoints.py` | breakpoints.s | `breakpoints_test_stub.s` | Only ZP |
| `test_breakpoints_m65.py` | breakpoints.s (m65) | none (zp.s + mem.s) | Only ZP and `far_user` |

Leaf tests use `SymbolTable` for all symbol lookups — the same
encapsulation as conftest bundles.  No test runs a binary built outside
`conftest.Bundle` and the Makefile.

Complex modules with substantive production dependencies should NOT
build standalone test binaries.  They belong in a conftest bundle
(if they share an import graph with existing bundles) or in C64Emu
integration tests (if they depend on most of the codebase).


### Running a test

**A routine on the full PRG** (Tier I).  The `cse_prg` fixture is the
debug 6510 PRG's `(prg, map)` pair:

```python
from c64emu import C64Emu

def test_something(cse_prg):
    emu = C64Emu()
    emu.load_prg(*cse_prg)
    emu.init_cse()                        # cold-init routines, by symbol
    emu.memory[0x3000:0x3004] = b"NOP\x00"  # PETSCII, NUL-terminated
    emu.write_word(emu.sym("asm_pc"), 0x1000)
    emu.write_word(emu.sym("asm_out"), 0x3100)
    emu.jsr(emu.sym("asm_line"), a=0x00, x=0x30)   # A/X = text pointer
    assert emu.memory[emu.sym("asm_len")] == 1
    assert emu.memory[0x3100] == 0xEA
```

The routine ends with `rts`, which returns to the sentinel address
pushed by `jsr()` and halts the emulation loop.

**A REPL command** (`tests/integration/test_repl.py`).  The
session-scoped `rsyms` fixture resolves the REPL's symbols once
(`rsyms.exec_line`, `rsyms.line_buf`, `rsyms.cur_addr`, …);
`rsyms.new_emu()` returns a fresh emulator with the PRG loaded,
`init_cse()` run, the cursor at row 5 and the REPL defaults the full
cold init would set (`block_size` = `$0010`, `cur_device` = 8,
`asm_cpu` = 1 — the 6510).  A command is the text
`read_line` would have produced, run through `exec_line`:

```python
def test_plus(rsyms):
    cpu = rsyms.new_emu()
    set_cur_addr(cpu, rsyms, 0x2000)
    set_line_buf(cpu, rsyms, "+$80")    # ASCII → PETSCII, NUL-terminated
    cpu.jsr(rsyms.exec_line)
    assert get_cur_addr(cpu, rsyms) == 0x2080
```

`set_line_buf` converts lowercase to PETSCII `$41`–`$5A` and uppercase
to the shifted `$C1`–`$DA`, as `read_line` delivers them; the
command's output is read back from screen RAM.

**A typed session** (`Session` in
`tests/integration/test_kernel_transition.py`).  For behaviour that
depends on the real cold init and the main loop — the debug session,
RESTORE, warm starts — `Session(cse_prg)` runs `_main` to
`main_loop_top` and idles; `s.type("j $3000")` writes the command after
the prompt, queues RETURN and runs until the main loop polls an empty
keyboard buffer again; `s.start(cmd)` queues without running (to
press RESTORE mid-run); `s.v(name)` / `s.w(name)` read a byte / word
by symbol; `s.call(name)` calls a routine from the idle loop;
`s.screen()` is the whole screen as text.  `Session` idles through
the emulator's run loop (`run_until`, as `M65Session` does), so an
`attach_drive()`d virtual 1541 serves the disk calls of a typed
command (F2's saves: assemble, save, run) and the KCODE guard watches
every step.

**The two-pass assembler** (`tests/unit/test_asm_src.py`, Tier U).
The `asm_src` bundle reads its source from `_test_src_buf`
(2048 bytes) through the stub's `ed_read_line`: PETSCII lines, each
terminated by a NUL, `$FF` after the last.  `_petscii(text)` builds
that image from Python text (`\n` → NUL, lowercase → `$41`–`$5A`,
everything else unchanged, then NUL + `$FF`); `_run(as_syms, source)`
writes it, calls `asm_src_test_entry` (workspace `$0800`–`$DFFF`,
default origin `$0800`) and returns `(org, bytes, error count)` from
`asm_org`, `asm_size`, `asm_errors`.  The table cases are dicts:

| Key | Meaning |
|---|---|
| `name` | the parametrised test id |
| `source` | the source text |
| `expect_org` | the origin `asm_org` must hold |
| `expect_bytes` | the bytes at the origin (a prefix of the output) |
| `expect_errors` | the exact error count |
| `expect_min_errors` | (error table) at least this many errors |

`MANUAL_TESTS` cases take `expect_org` / `expect_bytes` /
`expect_errors`; `ERROR_TESTS` cases `expect_min_errors`.

### Conventions

- **PETSCII encoding:** Test inputs use a `_petscii()` helper that
  converts Python strings to C64 PETSCII (lowercase → $41-$5A
  uppercase).

- **ca65 character literals:** With `-t c64`, ca65 maps character
  literals to PETSCII (`'a'` = $41, not $61).  Without `-t c64`,
  literals use ASCII (`'a'` = $61).  **Use numeric constants**
  (`$41`, `$61`) for PETSCII values in code shared across both
  build modes.  The asm_core bundle builds without `-t c64`.

- **Auto-rebuild:** `conftest.py` runs `make debug` (or
  `make release`) once per session, even when the PRG exists; make
  handles dependency tracking, includes included.  PRGs are
  cached in `build/debug/` and `build/release/`.

- **xfail:** only `@pytest.mark.xfail(reason=…, strict=True)` on a
  test pinning a filed bug (Principle 9, *When to prefer `xfail`
  over `skip`*).

- **KERNAL ROM:** Tests require the original C64 KERNAL ROM at
  `rom/kernal_cbm.bin` (copied from a local VICE installation; not
  committed to the repository — see `.gitignore`).  Run `make test`
  for instructions if the ROM is missing.
