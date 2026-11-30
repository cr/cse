# CSE — TODO

Open work first: § v1.1 (the released plan, its § Status), § v1.2 —
roadmap (the next release's theme), § Next (the queue), § Bugs, § M65
(R7's open items), § CDD amendments pending (the amendment inbox),
§ Planned, § Roadmap and § Ideas.  Closed work — the R7 plans and
milestone records, the landed amendments, the fixed bugs, the done
items — is kept under [§ Records](#records) for its reasoning;
nothing there is open.

**Status:** v1.1 released 2026-11-29 (both platforms, tag `v1.1`);
v1.2 on `dev` — § v1.2 — roadmap has the theme and the items, none
yet in a cycle.

## v1.1 — plan (branch `dev`, approved 2026-11-24)

The operator's list of 2026-11-24, analysed for both platforms.  Each
phase's **Measured** line states the estimate, the measured cost and
the cost-line verdict — within the bound, or the Scope Creep round
the miss opened ([README § The CDD Method](README.md#the-cdd-method),
Step 1, *Cost line*; the rule postdates Phases A–G, whose lines give
the estimate and the measurement only).  The C64 is the constraint: at v1.0 its release was 22 479 B (6510) with
28 672 B of workspace; v1.1 stood at 24 524 B with 29 696 B (runtime
`$7C00`) before the 2026-11-26 code review; § Status has today's
figures.  Every byte of code in `$7800–$CFFF` is
a byte of workspace lost.  So the plan starts with the lever that
makes room, then lands the features into that room, cheapest first.

### Phase A — make room on the C64 (radical size work)

- **A1. Cold code under the KERNAL (C64 KCODE).**  The RAM under the
  KERNAL has 2 209 B free (`$EF00–$F0FF` 512 B, `$F959–$FFF9` 1 697 B;
  [memory_design.md § Banked layout](memory_design.md#banked-layout-e000ffff))
  plus 329 B of the KDATA window.  CSE's screen output never calls the
  KERNAL (`io_putc` writes screen RAM), and an interrupt while the
  KERNAL is banked out already goes through the RAM vector shadows to
  the early handlers, which bank it in and restore `$01`
  ([userland_contract.md § 5.3](userland_contract.md#53-rom-banking-01)).
  So code that calls no KERNAL routine can run there with `$01` =
  `$35`: a trampoline (~16 B) banks out, calls, banks in, keeps C.
  The m65's KCODE segment already marks cold code; on the C64 it gets
  its own region, copied by the loader as KDATA is.  First tenants,
  existing cold code: `ed_clip_key` and its helpers (~600 B),
  `cmd_info` (319 B), and further rarely-run REPL bodies.  Expected:
  **+1.5–2 K of C64 workspace**, and every new feature below that
  calls no KERNAL routine lands there at **0 B of workspace**.

  **Done 2026-11-24** (memory_design.md § Banked layout): the
  clipboard and line-move keys and the gap buffer's clipboard
  routines, 1 012 B, into KCODE; workspace 28 672 → 29 696 B (runtime
  `$7C00`); PRGs +67 B (the loader copy and CCALL); `cmd_info`
  followed in A3.
- **A2. Option: data under the I/O.**  The 4 K of RAM under `$D000`
  are unused.  Moving the REPL screen save (1 000 B, touched only on
  entering and leaving the editor) there frees `$F4F2–$F8D9` for
  KCODE (+1 000 B of capacity); a later undo journal could live there
  too (not after the contract's ruling below: `$D3E8–$DFFF` stays the
  user's).  Needs `$01` = `$34` windows with the same early-handler
  rule.  Decided after A1 is measured.

  **Done 2026-11-25** (memory_design.md § Banked layout,
  editor.md § Mode switching, userland_contract.md § 3):
  - **The REPL screen save is the RAM under the I/O**, `$D000–$D3E7`
    (`REPL_SCREEN`).  `copy_1000` brackets itself with `$01` = `$34`
    (the caller's `$01` kept, `and #$FC`, put back), the only code
    that touches the save: `enter_editor` writes it, `leave_editor`
    reads it.  An interrupt in the window is one in `a`'s `$34`
    passes: the IRQ through the `$FFFE` shadow, the NMI handler
    showing the I/O for its STOP check.
  - **The context rows come from the screen itself**, right after
    the save, downwards (rows 22–23 → 23–24 with the cursor on row
    24); the clear of rows 0–21 is gone (`ed_render` pads every row).
  - **Under the KERNAL:** `COLD_ZP` `$EF00`, `ED_PROMPT` `$EF7F`,
    KHIGH `$EF8F–$FFF9` (4 203 B).  KCODE's room is 3 522 B (6510) /
    3 803 B (6502); 1 176 / 1 457 B free.
  - **The userland contract** (operator, 2026-11-25): the RAM under
    `$D000–$D3E7` is CSE's while the editor is open; `$D3E8–$DFFF`
    stays the user's.
  - **C64Emu** keeps the I/O registers apart (`io`, 4 KB), mapped as
    the PLA does (CHAREN and LORAM or HIRAM); `ram` holds the RAM under
    them.  A `$35` port now shows the I/O to the CIA reads too.
  - **Measured:** resident −59 B on both C64 builds (estimate −45:
    `copy_1000` +10, `leave_editor` −6, `enter_editor` −63); m65
    unchanged.  The 6502's runtime start went back up to `$7D00`
    (workspace 29 696 → 29 952 B, 10 B to spare; its floor raised
    with the feature); the 6510 stays at `$7C00` (198 B to spare).
    PRGs: 6510 23 771 → 23 712 B, 6502 23 423 → 23 364 B.
  - **Tests:** `TestReplScreenSave` (test_editor.py: the save in the
    RAM and not the registers, `$01` put back, `leave_editor` reading
    it, the context rows for cursor rows 0, 1, 10, 24, the rows below
    the source blank), `TestRamUnderIo` (test_c64emu_banking.py),
    test_makefile_guards.py (KHIGH, the KBSS packing, `REPL_SCREEN`).
    `TestKcodeGuard`'s ROM-in-KCODE case runs the jiffy IRQ through
    `UDTIM` (`$F69B`): KCODE no longer reaches the NMI entry `$FE43`.
  - **Stale on the way:** main.md gave `COLD_ZP` as `$F8DA`,
    userland_contract.md left `$7C–$7F` to CSE unallocated, loader.md
    and symtab.md had the C0 addresses.
- **A3. A size pass over the hot code.**  The largest routines on the
  C64: `exec_line` 1 092 B, `ed_handle_key` 749, `list_directory` 521,
  `mode_parse` 381, `process_line` 377, `parse_mul` + `_parse_factor_body`
  738, `main_loop` 362.  The clipboard's pass took 926 B off its first
  build; a whole-program pass with the same methods (shared helpers,
  table dispatch, no restated work) is measured routine by routine, a
  budget commit per landing.  No promise of a number before the first
  routines are measured.  **First target** (operator, 2026-11-24):
  Phase B cost the C64 171 B against its ~67 B estimate, and the
  6510's runtime start fell from `$7C00` to `$7B00` (workspace 29 696
  → 29 440 B); A3 wins that page back —
  at least 140 B off the 6510's CODE + RODATA + BSS (96 B after the
  TAB cycle's 44) — before the release.  Candidates: `?`'s character
  and 16-bit binary columns (KCODE: 402 B free on the 6510, 683 B on
  the 6502, after Phase F).

  **First landing — done 2026-11-24 (`i` into KCODE).**  Both C64
  builds stood at `$7B00` (the 6502 too: resident 6510 21 600 B,
  6502 21 534 B).  `i`'s body, `cmd_info_cold`, and the C64's 72 B of
  `info_tbl_*` rows moved into KCODE behind a resident 9-byte
  `cmd_info`; `io_sync` banks the KERNAL in around its PLOT (+11 B),
  so `newline` and the log row writers serve cold code.  Resident
  −371 B: both runtime starts at **`$7D00`** (workspace 29 952 B, a
  page above v1.0's 6510), the 6510 with 18 B to spare, the 6502 with
  86; the PRGs +20 B (6510 22 693, 6502 22 345); KCODE 1 403 of
  1 697 B; m65 unchanged (30 851 B).  The runtime-start floor in
  `test_size_budget.py` held both at `$7D00`
  ([build_system.md § Size gate](build_system.md#size-gate)).
  Alongside: C64Emu's KCODE guard tells a missing CCALL from the ROM's
  own code in KCODE's range, which now covers the NMI entry
  ([testing.md § C64Emu](testing.md#c64emu--emulator-class));
  test_asm_src's "hello-world style" case assembles to `$c000`, clear
  of the bundle's source buffer; the asm speed goldens re-recorded for
  the layout shift (asm-6502 −307, asm-6510 +276, asm-65c02 +3 036
  cycles; outputs identical).

  The first target is met (`$7D00`); Phases C, D and E spent the page
  again by decision (floors lowered in 27c95de, the 6510 for Phase C;
  0888a58, the 6502 for Phase D; 7302a00, the 6502 again for Phase E,
  after A2 had won it back): both C64 builds were at `$7C00`, at
  `$8C00` after the 2026-11-26 code review, and are at `$8D00` since
  Code review 2 (2026-11-29, d673728).  **A3 stays open**, a routine at a time, with no number promised.

### Phase B — fixes and small items (both platforms unless noted)

| # | Item | C64 cost | m65 | Notes |
|---|------|----------|-----|-------|
| B1 | RESTORE alone does nothing in the REPL and the editor — done | 33 B CODE | ✓ | The kernel-mode NMI reads the STOP key first and otherwise returns (c64: CIA1 column 7; m65: SCANSTOPKEY).  RUN/STOP+RESTORE keeps its meanings. |
| B2 | Flags bit 5 shown and set as `e`/`E` on the m65 — done | — | ~10 B | `r` prints `nvEbdizc`; `r` parses it.  The C64 keeps `-`. |
| B3 | `m` in 80 columns: a space before the `;` — done | — | ~4 B | 72 columns. |
| B4 | The m65 splash's last empty line — done | — | ~1 B | The splash starts one row higher, as on the C64. |
| B5 | `autoboot.c65` on the D81 — done | 0 | ✓ | The MEGA65 boots it from a mounted D81; README, tests, `make bundle`. |
| B6 | Version 1.1 — done | 0 | ✓ | Same length as `1.0`: no size change. |
| B7 | `?` takes a character, `?"A"` = 65, and shows one — done | 138 B CODE (expr 77, repl 61; KCODE left to A3) | ✓ | The character literal lives in the expression evaluator, so `lda #"a"` and `.const` get it too; `?` adds the character when the value is printable and the row has room. |
| B8 | background.md rework — done | 0 | — | No C128 or 65C02 support claimed; MasterSeka is an Amiga tool with a step debugger and a calculator (an inspiration, not a native peer); `t` steps an instruction, there is no cycle count; CDD, not DDD; the MEGA65 build; the C128 next. |
| B9 | Cut/copy on the cursor's line without a block — done | 0 | — | Already the behaviour, in the clipboard matrix on both platforms ("cut the cursor's line", "copy leaves the text"); seen working on the device (operator, 2026-11-25), nothing changed. |

### Phase C — editor keys (into KCODE on the C64)

C= (MEGA on the m65) with a cursor or HOME key gives the same code as
SHIFT on the C64, so the new combinations are C= letters, which all
give their own codes (`$A0`–`$BF`), vi-style like K and J:

| Key | Action | C64 KCODE | Notes |
|-----|--------|-----------|-------|
| C=+F | Find: the text typed in the status bar is searched as typed, from the cursor; RETURN finds the next, wrapping at the end; RUN/STOP or a cursor key ends it | ~300 B | Searches the gap buffer in place. |
| C=+G | Go to line: `goto:` and the digits in the status bar; RETURN goes there; ESC, RUN/STOP, or RETURN with no digits typed leaves the cursor where it was | ~80 B | `_to_line` exists. |
| C=+U / C=+D | Page up / down: a screen's rows, the cursor on the same row | ~60 B | |
| C=+T / C=+E | Top / end of the text | ~30 B | |
| C=+K / C=+J with a block | Moves the selected block up / down a line, the selection moving with it | ~60 B | Three reversals over the line above (below) and the block, as the swap already does. |

Each also gets a resident dispatch entry (~3 B CODE).  The status
bar gets a **prompt field** for find and go-to — a short keyword
(`find:`, `goto:`) and the text typed after it — shared by every
later status-bar prompt (operator).

**Done 2026-11-24** (editor.md § Find and go-to, § Page, top and end,
§ Clipboard and line moves, *Moving a block*):

- **C0. Room for the cold code (C64).**  The RAM under the KERNAL was
  rearranged: the REPL screen save at `$EF00` (the 512 B there were
  unused), the cold-init ZP snapshot after it, the editor's prompt
  (16 B), then KDATA and KCODE in one linker area, KHIGH
  (`$F377–$FFF9`, 3 203 B) — memory_design.md § Banked layout.  0 B
  of runtime; KCODE's room went from 1 697 B to 2 522 B (6510) /
  2 803 B (6502).
- **The keys:** C= (MEGA) + F find, + G go to, + U / + D page up /
  down, + T / + E top / end, + K / + J with a mark move the selected
  lines; twelve entries in `clip_keys`, dispatched by `ed_clip_key`.
- **The prompt** is a mode of `ed_handle_key` (`ed_prompt`: c64 ZP
  `$7C`, m65 zp.s's BSS so the base page keeps its 20 free bytes):
  every key goes to `ed_prompt_key` in KCODE while one is open, and
  main.s routes RUN/STOP to the editor then.  The find is exact and
  incremental, reads the gap buffer in place (stepping over the gap),
  wraps; go-to takes 5 digits, saturating.
- **Measured:** resident +26 B on both C64 builds (the prompt hook
  16 B, the RUN/STOP route 4 B, the key table 6 B); KCODE +943 B
  (1 403 → 2 346 B: 176 B free on the 6510, 457 B on the 6502) — the
  estimate was ~550 B: the prompt with its search and cursor walk came
  to ~560 B, page / top / end ~170 B.  The 6510's runtime start fell
  to `$7C00` (workspace 29 696 B; its floor lowered in its own
  commit), the 6502 stays at `$7D00` (60 B to spare).  PRGs: 6510
  22 693 → 23 662 B, 6502 22 345 → 23 314 B, m65 30 851 → 31 948 B.
- **Tests:** editor_clip.py's matrix (both platforms: the block moves,
  page, top / end, the find and go-to keys, the prompt field),
  editor_seq.py's model (the block moves, page, top, end), the
  RUN/STOP route through `main_loop`, test_makefile_guards.py (KHIGH,
  the KBSS packing).
- **Left for later:** KCODE has 176 B on the 6510 — Phase E (~340 B)
  needs room: A2 (the REPL screen save under the I/O, +1 000 B) or a
  size pass over the cold code.  (A2 done 2026-11-25: 1 176 B free.)

### Phase D — the function keys (operator, 2026-11-24)

The same on both platforms, in the REPL and the editor:

| Key | Action |
|-----|--------|
| F1 | To the REPL, `a`, then `g` when it assembled without error |
| F2 | To the REPL, `a`; then, when it assembled without error: save the source (`s`), save the binary (the save line), `g`; any error stops the chain |
| F3 | Key combinations on/off: off, every C= / MEGA letter types its PETSCII graphic; a marker at the status bar's right side shows that they are off |

C64 cost ~60 B CODE (the dispatch lives in `main_loop`).  The other
function keys stay free.

**Done 2026-11-24** (main.md § Keyboard, § Layer 4 *The key chain*;
editor.md § Keystroke dispatch, § Screen layout, § Rendering).  The
operator confirmed these departures from the table above:

- **F1 and F2 type their commands** — a *key chain*: `main_loop` takes
  its next keys from `fk_keys` instead of the keyboard, so each
  command is typed on the prompt row and runs on RETURN as by hand
  (the gates, the `warm_cont` replay after "end the debug session?
  y", the log rows).  F1: `a`, `g`.  F2: `a`, cursor up and RETURN on
  the save line, `s`, `g` — **the binary before the source**: after
  `a` the save line is the row right above the prompt; after `s` its
  rows are in between, and finding it again would cost a second line
  buffer.  From the editor the key leaves it first.  A chain stops at
  any error row (`log_open`), a "no" (`query_user`) and in
  `refresh_body` (RUN/STOP+RESTORE, a CSE fault); a warning does not.
- **F3** turns the key combinations off and on; off, the editor types
  every C= / MEGA letter's graphic (`$A1–$BF`), the twelve command
  keys too.  In the REPL it toggles silently.  **The marker** is a
  normal `g` in status col 18, the bar's one free cell (the C64's
  right side is full), the same column on m65.
- In a find or go-to prompt F1–F3 are refused by the prompt.
- **Fixed on the way:** the editor showed `@ [ £ ] ↑ ←` as line
  graphics and a C= graphic as a reversed character (since v1.0):
  the renderer converts with `pet_to_scr`, as `io_putc`.  A find or
  go-to prompt outlived RUN/STOP+RESTORE (Phase C): `refresh_body`
  closes it.
- **State:** `fk_chain`, `ed_keys_off` — c64 ZP `$7D`, `$7E` (`$7F`
  the last free byte), m65 zp.s's BSS.  Help (m65): rows `f1`–`f3`.
- **Measured:** resident +109 B on both C64 builds (estimate ~60 at
  planning, ~100 at the delta; the renderer −17 B); KCODE 0 B.  The
  6510 stays at `$7C00` (140 B to spare); the 6502 fell from `$7D00`
  to `$7C00` (workspace 29 952 → 29 696 B, 206 B to spare; its floor
  lowered in its own commit).  PRGs: 6510 23 662 → 23 771 B, 6502
  23 314 → 23 423 B, m65 31 948 → 32 176 B (+228: the code and the
  help rows).
- **Tests:** `TestFunctionKeys` (test_kernel_transition.py: F1, F2
  with a virtual 1541, the stops, the prompt, F3, RUN/STOP+RESTORE in
  a prompt), `TestRenderCharacters` (test_editor.py), the m65 F1 / F3
  / rendering cases in test_m65_repl.py.  The C64 `Session` idles
  through the emulator's run loop now (the drive's traps, the KCODE
  guard).  Not in Tier X: `typed_run` stops at every `main_loop`
  entry, which a chain passes between its keys.

(Phase G: F3 is quote mode, `ed_quote`, an inverted `q`; Phase F took
`$7F` for `ed_undo`.)

### TAB and SHIFT+SPACE (operator, 2026-11-24)

SHIFT+SPACE is no longer special — it types its own character, `$A0`,
into the source.  Only the TAB key (m65) types the real TAB, `$09`.
Both characters are tabs wherever the source is read: the editor's
widths and cursor, rendering, smart indent, the assembler's white
space.

**Done 2026-11-24:** every build 43–44 B smaller (one shared
`io_is_blank` / `io_is_tab` for the 30-odd white-space tests); the
REPL reads SHIFT+SPACE back as `$A0`; `.scr` converts through
`pet_to_scr`.

### Phase E — REPL memory commands (KCODE on the C64)

| Command | Syntax | C64 KCODE |
|---------|--------|-----------|
| `h` hunt | `h START END bytes` or `h START END "text"`: one `m` row per hit, so each is editable | ~180 B |
| `f` fill | `f START END bytes`: the pattern repeated | ~70 B |
| `T` transfer | `T START END DEST`: copy, overlap-safe | ~90 B |

Keys from the free set (`f h n q w y z`, SHIFTed letters), after
SMON's H(unt) and T(ransfer).

**Addresses** (operator, 2026-11-24): a 16-bit address goes through
the program's CPU map, a 32-bit (flat) one to physical memory, as
everywhere in the REPL; mixing the two is an error — except a flat
start with a 16-bit end, which is then a **length**, whatever its
value against the start.  DMA only where it makes the code
significantly smaller: speed is not the point, code shared across
the platforms is.

**Done 2026-11-25** (repl.md § Commands — Memory, § User-ZP view,
§ Banks; the README's REPL commands):

- **Syntax.**  `h START END PATTERN`, `f START END PATTERN`,
  `T START END DEST` (`T` is SHIFT+T, `$D4`).  START, END and DEST are
  address expressions, as `j`'s and `@`'s: `$` before hex (`h $0800
  $7fff a9 "hi" 00`, `T 4.2000 $100 5.2000`).  A pattern is two-digit
  hex bytes and `"text"` (its PETSCII bytes, as `.str`), mixed, as
  many as the row holds.  No argument, no pattern, a bad item, an open
  quote or anything after DEST is `;?syntax`.
- **The range** is START through END, both included, 64 K at most;
  END below START is `;?range`.  m65: a flat START with a CPU END
  takes END as the length (0 is `;?range`); a CPU START with a flat
  END, or two flat ends more than `$FFFF` apart, `;?range`.  DEST is
  in either space.
- **The bytes are `m`'s:** read by `zp_peek`, written by `zp_poke`
  (the user-ZP view, the CPU's lens on m65, the KERNAL ROM and the
  I/O as `m` shows them on the C64).
- **`h`** prints an `m` row at every start of the pattern in the range
  (its tail may run past END), below the command's row; **`f`**
  repeats the pattern, the last copy cut at END; **`T`** copies,
  downwards when DEST is above START in the same space.  None moves
  the current address or repeats on RETURN.
- **A write into CSE's memory is refused** before any byte: C64 the
  source text and CSE (`clip_base–$CFFF`) and `$E000–$FFFF`; m65
  banks 2–3, at the destination's start and every 4 K page edge after.
- **Structure:** on the C64 the bodies (`cold_cmd` and its helpers)
  are KCODE behind one resident entry, `@h_cold`; no pop-trick inside,
  every error returns.  The pattern is parsed in place into
  `line_buf`.  `zp_peek` (new, resident) is the read mirror of
  `zp_poke`; `zp_stage_prep` is a loop over it.  No DMA.
- **Found on the way:** cold code runs with `$01` = `$34`, which hides
  the I/O as well as the KERNAL, so a store from it to `$D000–$DFFF`
  lands in the RAM beneath (the A2 emulator split showed it): the C64
  `zp_poke`, like `zp_peek`, puts `$01` = `$36` around its access.
  The delta's own examples wrote addresses without `$` (`h 0800
  7fff`); as expressions they are decimal or labels, so the examples
  are corrected, the rule unchanged.
- **Measured:** resident +42 B on both C64 builds (CODE +37: the three
  table entries, `@h_cold`, `zp_peek` with `zp_stage_prep`, `zp_poke`'s
  banking; BSS +5); KCODE +543 B (2 346 → 2 889 B: 633 B free on the
  6510, 914 B on the 6502; estimate ~340 B at planning, ~430 B at the
  delta).  The 6502's runtime start fell to `$7C00` (workspace
  29 952 → 29 696 B, 223 B to spare; its floor lowered in its own
  commit, operator 2026-11-25); the 6510 stays at `$7C00`
  (157 B to spare).  PRGs: 6510 23 712 → 24 292 B, 6502 23 364 →
  23 944 B, m65 32 176 → 32 938 B (+762, the help rows included;
  budgets raised in their own commit).
- **Tests:** `TestHunt`, `TestFill`, `TestTransfer`, `TestMemCmdErrors`
  (test_repl.py), `TestMemoryCommandsTyped` (test_kernel_transition.py:
  typed, with the IRQs running), the m65 `h` / `f` / `T` cases in
  test_m65_repl.py (both spaces, the length form, the refusals).
  C64Emu's KCODE guard took a drive trap's return into the ROM (LOAD
  at `$F504`, now a KCODE label) for a call without CCALL: a trap's
  return at the same step is the ROM's flow (testing.md § C64Emu).

### Phase F — undo

Moved to [§ Ideas › Features](#features) (operator, 2026-11-24); back
in the plan as **one level for the block operations** (operator,
2026-11-25: no journal, no redo; the journal stays an idea).

**Done 2026-11-25** (editor.md § Clipboard and line moves, *Undo*;
zp.md; memory_design.md § Banked layout; gap_buffer.md):
- **C=+Z (MEGA+Z) undoes the last cut, paste or line / block move**
  (C=+X, C=+V, C=+K / C=+J), once: afterwards there is nothing to
  undo (no redo).  Typing, DEL, RETURN, INS and TAB are not undoable,
  and any of them ends the chance to undo, as do a copy, `ed_new`, a
  load and `k`.  Cursor moves, the mark, find, go-to, page / top /
  end, leaving the editor and coming back, `a` and `s` keep it.
  Nothing to undo: refused (a blip).  In quote mode (F3), C=+Z types
  its graphic.
- **What it restores.**  A **cut**: the clipboard's lines back where
  they were (a cut of the last lines gets its CR before them back),
  the cursor at col 0 of the first.  A **paste**: the pasted lines
  deleted, the cursor at col 0 of the line they were pasted above.  A
  **move**: the opposite move, the mark and the cursor back with the
  lines, col 0.  `ed_dirty` set, the view moved as little as it can.
  Refused, the undo kept, when a cut's lines no longer fit.
- **State.**  `ed_undo` (c64 ZP `$7F`, the last free byte: CSE's zero
  page is full; m65 zp.s's BSS): 0 / 1 nothing, 2 a cut, 3 a cut of
  the last lines, 4 a paste, 5 a move up, 6 a move down.
  `gb_insert` and `gb_backspace` store their `ed_dirty` 1 there too,
  `gb_init` its 0; the copy stores 0.  `UNDO_REC` (4 B; c64
  `$EF8F–$EF92` under the KERNAL, KHIGH now `$EF93–$FFF9`, 4 199 B;
  m65 BSS): a cut's first line; a paste's line below the pasted lines
  and its byte count (`cb_len`, exported); a move's cursor line and
  mark.
- **Structure.**  Cold code in `ed_clip_key`: a 13th `clip_keys`
  entry (`$AD`); the operations record themselves at their end; a
  cut's undo is the paste's body (`@put`, factored out of `@paste`)
  at its line, a paste's a `gb_delete` of its bytes, a move's the
  opposite move.  The undo of a cut of the last lines inserts a CR at
  the text's end, puts the lines there and takes the clipboard's last
  CR off (no CR when it was all of the text).
- **Found on the way:** the cut stored its type before its own
  `gb_backspace` (the CR before the last lines), which stored 1 over
  it — the type is stored after.  Cold init's free-ZP fill (`_main`
  step 10) stored before it compared, so with no byte free it wrote
  `$FF` to `$80`, the user's (BASIC's CHRGET): it compares first now.
- **Measured:** resident +7 B on both C64 builds (the three stores
  and the key's table byte, as estimated) and +2 B for the fill's
  check; KCODE +227 B (2 889 → 3 116 B: 402 B free on the 6510, 683 B
  on the 6502; estimate ~+170 B).  Both runtime starts stay at
  `$7C00`.  PRGs: 6510 24 292 → 24 528 B, 6502 23 944 → 24 180 B,
  m65 32 938 → 33 207 B (+269, the help row `mega+z  undo` included;
  budgets raised in their own commit).
- **Tests:** editor_clip.py's undo cases (both platforms: a cut mid-
  text, of the last lines, of all of them, of the only line; a paste,
  a block paste, a paste after a cut; swaps and block moves, the mark
  back; nothing to undo; a second undo; typing, DEL, RETURN and a copy
  ending it; cursor keys, the mark, top / end and a find keeping it;
  the view); editor_seq.py's model learns the key (the undo restores
  the lines, the cursor's line and the mark before the operation);
  `TestClipboardFullBuffer` (a refused undo keeps it),
  `TestUndoAcrossTheRepl` (c64: cold start, leaving the editor, `k`,
  F3); the m65 cases in test_m65_source_editor.py and test_m65_repl.py;
  test_makefile_guards.py (the KBSS packing).

### Phase G — quote mode and ESC (operator, 2026-11-25)

**Done 2026-11-25** (editor.md § Screen layout, § Keystroke dispatch;
main.md § Global keys, § REPL mode keys; zp.md, `ed_quote`;
memory_design.md, `cse_refresh`'s triggers; the README's keys):
- **F3 is quote mode**: in it the C= / MEGA letters type their PETSCII
  graphics.  The marker is an **inverted `q`** in status col 18
  (`$91`), flush with the reversed bar (it was a normal `g`, which
  looked like a missing cell).  The flag is `ed_quote` (was
  `ed_keys_off`; c64 ZP `$7E`, m65 BSS).  Help (m65): `f3  quote mode
  on / off`.
- **ESC only arms the mode switch** (m65): the screen is kept; `4`,
  `5` or `8` next switches (and clears, as a switch must); any other
  key ends the sequence and is handled.  SHIFT+CLR/HOME is the redraw
  (help: `shift+clr  redraw the repl`).  The C64's `$1B` (CTRL+[) is
  typed as any control code (a reversed `[`); it no longer redraws.
- **Measured:** resident −4 B on both C64 builds (as estimated); KCODE
  0 B; both runtime starts stay at `$7C00`.  PRGs 6510 24 528 →
  24 524 B, 6502 24 180 → 24 176 B.  m65 +3 B (the ESC
  branch's own exit +2, the help row +1; estimate ~0): 33 207 →
  33 210 B, its budget raised in its own commit.
- **Tests:** the F3 tests (test_kernel_transition.py, test_m65_repl.py:
  the inverted `q`, `ed_quote`); `test_esc_alone_only_arms` (m65: the
  screen kept, armed, the next key handled);
  `test_ctrl_bracket_is_typed_not_a_redraw` (c64);
  `TestRefreshKeepsSession` is CLR's alone now; the help text's keys
  rows (test_help_text.py).

### Fixes after the v1.1 doc review (operator, 2026-11-25)

**Done 2026-11-25** (editor.md § Keystroke dispatch; repl.md § `i`;
help.md; zp.md; symtab.md; main.md § NMI dispatch; disk.md;
platform_layer.md § Far memory): what the two doc passes found in
the code, as one cycle (the quoted-`;` bug in § Bugs was a cycle
of its own).
- **A refused insert keeps the undo:** `_ins_capped` keeps `ed_undo`
  as it keeps `ed_dirty` (the gap buffer's take-back stored 1 there).
- **The C64 `i` rows under the KERNAL** are one, `cse e000-ffff
  banked` (`rom f8da-ffff` and `str_tag_rom` gone).
- **The m65 help rows:** `r ml:xxxx mh:xxxx the map, nvebdizc`;
  `. bb [bb ..]      poke bytes at @`.
- **Dead code out:** `_st_heap_base` (its ZP bytes $3F–$40 a hole);
  the m65 `cse_nmi_handler`'s second STOP read; the m65
  `_ex_op_setup_2adv`; `FAR_ORA` / `M45_FAR_ORA` (and their macro
  tests); `floppy_status` (and its test).
- **Tests:** the m65 base-page audit reads `STUB_BASE` and holds 12
  free bytes; the m65 test config's base page is `$A8`, as the
  release's, and test_platform_m65 takes its size from it; the
  skipped `r` stub went (test_m65_repl's typed `r` covers `z:` /
  `b:`); `TestKcodeGuard`'s and C64Emu's guard docstrings state
  today's KCODE ranges; `TestInfoFullMode` pins the banked row.
- **Source comments** the reviews found stale: corrected (the PRGs
  byte-identical before and after).
- **Measured:** PRGs 6510 24 524 → 24 508 B, 6502 24 176 → 24 160 B,
  m65 33 210 → 33 181 B (estimate: C64 about even, m65 about −20);
  KCODE −8 B (402 → 410 B free on the 6510, 683 → 691 B on the
  6502); both runtime starts stay at `$7C00`.

### Code review (operator, 2026-11-25)

**Done 2026-11-26** (every module doc the rounds touched: editor.md,
gap_buffer.md, asm_src.md, expr.md, repl.md, disk.md, log.md,
cse_io.md, screen.md, strings.md, zp.md, asm_line.md, addr_mode.md,
opcode_lookup.md, mn_classify.md, debugger.md, breakpoints.md,
symtab.md, dasm.md, main.md, loader.md, mem.md; platform_layer.md,
build_system.md, memory_design.md, userland_contract.md,
optimization.md): a complete pass over every source file — nearly
all were touched by v1.1 — in eight rounds by module, each item its
own commit with the PRG hashes and budgets re-recorded.  Objectives,
in order: size and efficiency first, cycles second; simpler and more
elegant solutions; readability; stale comments; dead code;
duplication; better algorithms.  Messages, help text, every opcode
(the asm/dasm goldens), every KERNAL call sequence (the virtual
drive's traps) and every frame shape stayed byte for byte, except
where listed under *Behaviour* below.

- **Measured, by round** (PRG bytes, 6510 / 6502 / m65):

  | Round | 6510 | 6502 | m65 |
  |---|---|---|---|
  | editor.s / gap_buffer.s | −1 164 | −1 164 | −1 359 |
  | asm_src.s / expr.s | −1 033 | −1 033 | −896 |
  | repl.s | −716 | −716 | −803 |
  | disk / cse_io / screen / log / strings | −360 | −360 | −395 |
  | debugger / breakpoints / dasm / symtab | −332 | −262 | −337 |
  | asm_line / addr_mode / opcode_lookup / mn | −309 | −299 | −358 |
  | main / mem / loader / zp | −198 | −198 | −140 |
  | platform.inc / tooling (m65 KCALL thunks) | 0 | 0 | −497 |
  | **Total** | **−4 112** | **−4 032** | **−4 785** |

  PRGs 6510 24 540 → 20 428 B, 6502 24 192 → 20 160 B, m65 33 213 →
  28 428 B (estimate ≈ −2 100 / −2 000 / −2 600).  KCODE 3 108 →
  2 977 B on both C64 builds (6510 541 B free below `$FFFA`, 6502
  822 B).  Runtime starts `$7C00` → `$8C00` (6510) and `$8B00` (6502):
  the workspace grows from 29 696 B to 33 792 B and 33 536 B, the
  floors raised with the landings.  ZP: `disk_local_ptr` and
  `_as_ptr` freed (C64 holes, m65 base page 15 free bytes); main.s's
  four hot cells took the C64 holes they were held for.
- **Cycles:** the asm sweep's headroom against its golden grew from
  0.3 % to about 6 % (6502); the dasm sweep is faster on every CPU;
  the editor's walkers, the symbol probe and the workspace fill
  shorter.  Costs: the 6510's step takes its length from `dasm_insn`
  (`oplen_tbl` is the 6502's only, ~+700 cycles a step, interactive);
  a pending C64 binary operator holds 8 stack bytes, not 5 (the break
  path's measured depth 31 → 36 B of 64, userland_contract.md).
- **Behaviour** (all deliberate, tests pinned first):
  - A blank before the mnemonic (`$A0` or a tab) is white space, as
    everywhere else in a line (asm_line.md § Mnemonic word).
  - Zones F and C gone, their keys multi-mode: a wrong-mode operand
    keeps being refused but in the multi-mode order — `jsr #$1234` on
    the C64 CPUs answers `;?expr ovfl` (was `;?syntax`, as
    `stx #$1234` already did), `asw` / `row` / `rtn` with `[$12]` or
    `[$12],z` at CPU 3 `;?cpu` (was `;?syntax`, as `ldx [$12]`)
    (asm_line.md § Immediate range).
  - `exec_line` skips every blank after the command character; the
    handlers' own skips are gone (repl.md § Command dispatch).
- **Contracts loosened** (docs follow): `gb_home`,
  `find_line_start`, `prev_line_start`, `next_col` (was `char_width`)
  keep `ed_tmp`; `mode_parse` returns the mode in X (the operand
  count gone); `_asm_emit` returns C = 0; `cse_zp_end` leaves X;
  `dbg_bp_count` gone (tests count the slots); `dec_pow_lo/hi` stored
  high → low; symbol names stored folded (one fold in
  `names_equal`); MODE_* / ST_* in `run_state.inc`; m65 KCALL / KJMP
  are 3-byte calls of per-entry thunks (`src/kc_thunks.s`, a missing
  thunk a link error, an unused one a test failure).
- **Found and fixed:** `prev_line_start` read `(gap_lo)`, a byte inside
  the gap, where it meant `(gap_hi)` — right only while the gap held a
  stale copy of that byte (`TestLineStartsOverTheGap`
  fills the gap with CRs; three cases failed before); a selected
  trailing empty line now inverted as editor.md says (`blank_row`
  gone; its case in editor_clip.py failed before).
- **Deferred** (behaviour or contract changes, decide separately):
  `_au_is_end`'s CR/LF test (dead in the product, pinned by
  test_addr_mode; user-visible for a source with LF bytes, so not
  test-only surface); `list_directory`
  taking the device from `cur_device`; the symbol table's
  struct-of-arrays layout (≈ −50 B, a 5× faster probe); `FAR_BANK`
  without the megabyte clear where no `FAR_USER` reaches the pointer;
  `KC_BRANCH`'s detours; `asm_ptr` as an alias of `expr_ptr` (frees
  two ZP bytes, `_au_read_val`'s copies go; zp.s and the harness's
  input symbol change); `pet_to_scr`'s two `sbc #$3F; rts`
  tails and `io_putdec`'s pointer add (−5 B, held back while they
  moved a hot branch in the asm_core bundle across a page); the m65's
  four JSR-variant OVER checks as one.  (A further item, `io_repc`
  "with no caller left", was refuted on 2026-11-26 by the test-only
  audit: `?`'s signed column calls it.)  `scroll_up`'s one-row case
  landed 2026-11-26 under A14 (testing.md § Test-only surface): 6510
  −37 B, 6502 −37 B, m65 −31 B.  Added by B5's first `make
  macro-cost` (2026-11-26): the m65's `FAR_LDA` (56 sites, 280 B) and
  `FAR_STA` (49 sites, 245 B), 5 B a site — a thunk per pointer saves
  at most ≈ 100 B each and costs ≈ 12 cycles an access, so it is for a
  Code Review round to weigh against the m65 asm sweep's speed gate.

### Phase H — syntax highlighting (m65; operator, 2026-11-26)

**Done 2026-11-26** (H6–H13, the operator's palette and scope,
2026-11-27): m65 28 390 → 29 043 B (+653 over eleven phases and the
palette's tuning; estimate 450–600 B), C64 PRGs byte-identical
throughout; the records per phase below.  Rebased 2026-11-27 onto
dev's flat-prompt DEL fix (+34 B, § Fixed bugs): the records' sizes
and the budget commits' messages are as measured before the rebase;
the branch's head measured 29 077 B then; 29 548 B after H14.

Colour in the m65 editor's source and in the disassembler's rows; the
C64 builds unchanged (byte-identical: everything under `.ifdef
PLATFORM_M65`).  Operator: "file and start".  The four choices of the
plan, taken at their recommended defaults (the operator may overturn
any before its phase lands):

- **D-H-1 colour per character:** the m65's `io_putc`, `io_puthex2`'s
  digits and `io_clear_eol` write a colour with every cell (`io_colour`,
  the theme's foreground unless a caller sets another), so text never
  shows a stale colour.  (Not: colour only the disassembler's rows
  afterwards.)
- **D-H-2 colour saved with the screen:** `screen_save` / `restore` and
  `screen_stash` / `unstash` move the colour RAM with the screen, to
  page-aligned buffers in the directory buffer's bank (2.E000 the help
  popup's, 2.F000 the REPL's under the editor).  (Not: recolour from
  the text on a restore.)
- **D-H-3 a palette computed from the theme:** nine classes; five
  accents (mnemonics 24, numbers 18, strings 20, comments 15, symbols
  29), each falling back to the foreground where it stands too close to
  the background (RGB distance); recomputed when the theme changes
  (cold start, `C`).  (Not: a table per named theme.)  Revised by H6
  (H2's palette was "too in your face") and H7 (the operator's
  colours).
- **D-H-4 always on:** no toggle.  DEL and INS on a coloured REPL row
  shift the text, not its colour, until RETURN rewrites the row (a
  documented caveat; ~20 B to close).

Phases, each its own CDD cycle (docs, tests first, code, a budget
commit, the feature commit); estimates are the m65 PRG's:

- **H1 — colour plumbing (~90–130 B).**  `_io_col` (a far pointer into
  the colour RAM, `$FF80000` + the cell's offset) and `io_colour` in the
  base page (13 → 8 bytes free); `_io_scr_setup` points `_io_col` at the
  cursor's row; the three writers store the colour; `scroll_up` moves the
  colour rows with the screen's and fills the new row; the saves carry
  the colour; entering the editor and opening help fill the colour RAM
  with the foreground.  Everything is the foreground still: nothing
  visible changes, and the tests prove that colour moves with its text.
  **H1 done 2026-11-26** (cse_io.md § Colour on m65; screen.md
  `colour_fill`, `scroll_up`, the saves; zp.md; platform_layer.md
  § Display, § Screen save; editor.md, help.md; memory_design.md's
  bank 2).  **Measured:** m65 28 390 → 28 590 B (+200: screen.o +154 —
  the scroll's colour copy and new-row fill, the saves' second copy and
  the shared swap, the DMA job's source megabyte —, cse_io.o +34,
  editor and help +6 each; BSS +2, base page +5, 15 → 10 free).
  Estimate 90–130 B: **missed beyond the bound** (the estimate left out
  the new row's colour fill and the saves' restructuring).  The shape
  was reviewed before the commit: a shared screen-to-colour address
  helper saves ~3 B, dropping the new row's fill ~30 B but leaves a
  stale colour under the cursor; kept as is.  C64 PRGs byte-identical.
  Tests: test_m65_display.py's four colour tests (every mode: the
  writers, `colour_fill` / `restore_colors`, `scroll_up`, both saves),
  test_m65_help.py `test_help_keeps_the_screens_colour`,
  test_m65_source_editor.py `test_the_editor_keeps_the_repls_colour`
  (all failed before); test_platform_audit's base-page floor 15 → 10.
- **H2 — the palette (~80 B; BSS 7 B).**  `hl_pal`, recomputed by
  `theme_init` and the REPL's `C`.
  **H2 done 2026-11-26** (screen.md § The highlighting palette,
  `restore_colors`, BSS and RODATA).  **Measured:** m65 28 590 →
  28 690 B (+100: the tables 40 B, the computation 60 B; BSS +8);
  estimate ~80 B, within the bound.  C64 PRGs byte-identical.  Test:
  test_m65_display.py `test_restore_colors_computes_the_palette` (all
  sixteen backgrounds against the documented rule; failed before).
  **Tuned 2026-11-26** (found by H3's tests: on CLOUDY, the default,
  three of the six source classes fell back to the foreground): a
  candidate is never the foreground itself, the contrast is 7, and the
  second and third candidates were searched over the 18 named themes —
  six distinct source colours on 17 of them (CONCRETE five; 89 of 108
  before, 107 after).  m65 +5 B.  Test:
  `test_the_default_theme_shows_six_source_classes`.
- **H3 — the lexer and the editor (~250–300 B).**  `hl_row` (a new
  module, hilite.s) colours a screen row from its screen codes — label,
  mnemonic or directive, number, string, comment, the rest — and the
  editor runs it on every row it draws; its scroll copies the colour row
  with the text.
  **H3 done 2026-11-26** (hilite.md, new; editor.md § Screen layout,
  BSS, Depends-on; screen.md `row_copy`; cse_io.md `_io_row_x`;
  architecture.md, L3).  **Measured:** m65 28 690 → 29 006 B (+316:
  hilite.s, `row_copy` / `_col_copy`, the editor's hooks); estimate
  250–300 B, within the bound.  Cycles (80 × 50, instructions on
  M65Emu): a RETURN that redraws the rows below 37 k → 68 k (each row
  lexed to its text's end; lexing the padding too was 113 k); a scroll
  line 59 k → 26 k (the editor's row copy is now two DMA jobs a row, the
  row and its colours, where it was a far byte loop — re-lexing every
  row instead cost 129 k).  The grammar's comment runs to the text's
  end, the padding after the text the default class.  C64 PRGs
  byte-identical.  Tests: test_m65_hilite.py (the grammar model; the
  editor's rows in every mode, after typing, after scrolls both ways;
  on a black background, where the six classes differ; failed
  before).
- **H4 — the disassembler's rows (~25 B).**  `emit_dot` (`d`, the `.`
  echo, the break and step panels) prints the address and the bytes in
  their classes' colours and runs `hl_row` from the mnemonic.
  **H4 done 2026-11-26** (repl.md § emit_dot, Depends-on).
  **Measured:** m65 29 011 → 29 038 B (+27); estimate ~25 B, within the
  bound.  C64 PRGs byte-identical.  Test: test_m65_hilite.py
  `test_the_disassemblers_rows_are_coloured` (every mode: the address,
  the bytes, the instruction by the grammar; `io_colour` back to the
  foreground; failed before).  The break and step panels print through
  `emit_dot` and are coloured with it.
- **H5 — the manual, a Tier X check** that colours 0–15 render in the
  three modes (the colour RAM's top nibble is VIC-III attributes in
  CSE's modes, so a class colour stays below 16), the record.
  **H5 done 2026-11-26**: the README's MEGA65 section (*Syntax
  highlighting*); repl.md § `C` (the palette recomputed);
  tests/emulator/test_m65_hilite.py — the same keys in xmega65 and
  M65Emu (`d`, then a source line in the editor) leave the same colour
  RAM cell for cell on both ROMs, every colour below 16.  `make
  size-trend` fires on the phase (hilite.s new, 269 B; screen.s
  540 → 853 B, +58 %): a Code Review round of the m65 colour code joins
  the v1.1 milestone gate (§ Next).

- **H6 — the operator's palette (operator, 2026-11-27; ~−20 B).**  "The
  colors are too in your face … less color is more": on CLOUDY
  mnemonics 23, comments the border, everything else the foreground
  (the address of `d`'s rows too, yellow before); a new class, 8 the
  symbols (an operand's words of two or more cells), 18.  The rule
  for every theme: the three accents, each where its luma (now the
  MEGA65 palette's, Rec. 601) differs from the background's by 4 or
  more; the other classes the foreground.  Colours 16–31 through the
  bold attribute (`$40` + the colour − 16; xemu's VIC-IV adds 16 to a
  bold cell's foreground).  The candidate table goes (−24 B RODATA).
  Docs: screen.md § The highlighting palette, hilite.md § The grammar,
  README § On the MEGA65, repl.md § emit_dot.
  **H6 done 2026-11-27.**  **Measured:** m65 29 038 → 29 024 B (−14:
  RODATA −24, the accents' code +3 over the candidate loop, the
  lexer's symbol and register rule +7); estimate ~−20 B, within the
  bound.  C64 PRGs byte-identical.  Tests: test_m65_display.py
  `test_the_default_theme_is_the_operators_palette` and
  `test_restore_colors_computes_the_palette` (16 backgrounds × two
  borders against the new rule); test_m65_hilite.py's model (symbols,
  one-cell registers; nine distinct colours poked into `hl_pal`, as
  the real palette no longer tells the classes apart); Tier X: the
  accents land in xmega65's colour RAM as `$47` / `$42`, no other
  attribute bit (all failed before).  Seen in xmega65's screenshots,
  the editor and `d` on CLOUDY.
- **H7 — the operator's colours (operator, 2026-11-27; ~+15 B).**  After
  dev was reset to before Phase H (the feature parked on this branch,
  "needs a lot more detail work") and taken up again: keywords 24,
  symbols 29, numbers 18, strings 20, comments 15; labels and the rest
  the foreground.  24's luma is the grey background's (18 against 16),
  so H6's luma rule would drop it on CLOUDY: an accent is now taken
  where its squared RGB distance to the background (four bits a
  channel) is more than 25 — applied ahead of time, a bit per
  background in `hl_reads`; `hl_luma` goes.  Docs: screen.md § The
  highlighting palette, README § On the MEGA65.
  **H7 done 2026-11-27.**  **Measured:** m65 29 024 → 29 017 B (−7:
  the tables 27 B for `hl_luma`'s 16, a table loop for the three
  accents' calls and their routine); estimate ~+15 B: **missed beyond
  the bound, downwards** — the estimate counted the new tables and
  loop but not what they replace; the shape reviewed, kept.  C64 PRGs
  byte-identical.  Tests: test_m65_display.py
  `test_the_default_theme_is_the_operators_palette`,
  `test_restore_colors_computes_the_palette` (all sixteen backgrounds
  against the RGB rule, the MEGA65 palette in the test); Tier X: the
  accents in xmega65's colour RAM (`$48`, `$4D`, 15), no attribute
  bit but bold (all failed before).
- **H8 — only the editor and `d` (operator, 2026-11-27; ~−30 B).**
  "Only highlight editor and output of d for now.  No highlighting for
  prompt and hex bytes."  `emit_dot` colours nothing (the `.` echo and
  the break and step panels stay in the foreground); it keeps its
  instruction's column in `dot_col` (m65 BSS, 1 B), from which `d`'s
  loop runs `hl_row` on each row.  The address and bytes classes go:
  seven classes, the symbol class 6.  `io_colour` is now always the
  foreground — kept as the terminal's colour cell (cse_io.md); a
  Code Review round may fold it into `theme_fg`.  Docs: repl.md § `d`,
  `emit_dot`, BSS; hilite.md; screen.md § The highlighting palette;
  cse_io.md § Colour on m65; README.
  **H8 done 2026-11-27.**  **Measured:** m65 29 017 → 29 001 B (−16:
  `emit_dot`'s colour switches and its `hl_row` call out, `d`'s loop's
  call in, the tables 4 B shorter); estimate ~−30 B, within the bound
  (the call moved rather than went).  C64 PRGs byte-identical.  Tests:
  test_m65_hilite.py — `d`'s address and bytes in the foreground,
  `test_the_dot_echo_and_the_break_panel_stay_plain`,
  `test_a_flat_rows_instruction_is_coloured_from_its_column` (all
  failed before).
- **H9 — labels and symbols 14, the prefixes, the context strip
  (operator, 2026-11-27; ~0 B).**  Symbols 14 (light blue), labels
  coloured as the symbols; a run of `#`, `<`, `>` takes the class of
  the token it prefixes (`#<$2233` a number, `#>foo` a symbol); the
  editor's two REPL context rows keep their colours: screen.s's
  `strip_copy` (two DMA jobs) replaces the editor's far byte loop
  (screen codes only).  Docs: screen.md § The highlighting palette,
  `strip_copy`; hilite.md § The grammar; editor.md, the m65 bodies;
  README.
  **H9 done 2026-11-27.**  **Measured:** m65 29 001 → 29 039 B (+38:
  `strip_copy` ~60 B over the far byte loop's ~50 it replaces, the
  lexer's prefix run +20, the tables unchanged); estimate ~0 B:
  **missed beyond the bound** (the estimate took the DMA copy as no
  dearer than the loop; it carries a second job, the colours').  The
  shape was reviewed: `rows_from` gives the strip's destination and
  count (−17 B against the first cut); kept.  C64 PRGs
  byte-identical.  Tests: test_m65_display.py (labels and symbols 14);
  test_m65_hilite.py — the model's prefix rule,
  `test_the_model_joins_a_prefix_to_its_token`, a `#<$2233 + #>msg`
  source row, `test_the_context_strip_keeps_the_repls_colours`;
  test_m65_source_editor.py `test_the_editor_keeps_the_repls_colour`
  (the strip's rows the REPL's) — all failed before.
- **H10 — CONCRETE the m65's default, comments 12 (operator,
  2026-11-27; ~0 B).**  "The colors look good with C fbf.  Make that
  the default for the highlighted theme.  Make the comments color 12."
  The Makefile's `THEME ?=` by platform: CLOUDY on the C64 builds (their
  PRGs unchanged), CONCRETE (`fbf`) on m65; comments 12 (grey; they
  give way on a grey background: CLOUDY, ASPHALT).  Docs: screen.md
  § Theme System, § The highlighting palette; README § Themes,
  § On the MEGA65; build_system.md.
  **H10 done 2026-11-27.**  **Measured:** m65 29 039 B, unchanged (a
  table byte and a mask byte); estimate ~0 B.  C64 PRGs byte-identical.
  Tests: test_m65_display.py `test_the_default_theme_is_concrete`, the
  palette's model (comments 12); Tier X's accents on CONCRETE (all
  failed before).
- **H11 — the `.` echo highlighted (operator, 2026-11-27; ~+8 B).**
  "Coloring isn't applied to the self re-render of a . line.  It should
  be going through the same highlighted function."  `emit_dot_hl`
  (repl.s): `emit_dot`, then `hl_row` from `dot_col`; `d`'s loop and
  `cmd_dot`'s echo both call it (H8 had left the echo plain); the break
  and step panels stay in the foreground.  Docs: repl.md § `d`,
  `emit_dot_hl`, `dot_col`; hilite.md; README.
  **H11 done 2026-11-27.**  **Measured:** m65 29 039 → 29 043 B (+4:
  the routine's 15 B for the `d` loop's inline call); estimate ~+8 B,
  within the bound.  C64 PRGs byte-identical.  Tests: test_m65_hilite.py
  `test_the_dot_echo_is_coloured` (failed before),
  `test_the_break_panel_stays_plain`.
- **H12 — the log lines coloured (operator, 2026-11-27; ~+40 B).**
  "Colorize the line logger: color 10 for `;?` error lines, `;!` 18, 12
  for regular `;` lines."  Three palette classes (7–9) with the RGB
  fallback; `log_open` sets `io_colour` by level after its
  auto-advance, `log_close` puts the foreground back before its
  newline, and so does the prompt writer `io_addr` (`query_user` leaves
  its `;!` line open).  Docs: log.md § log_open, § log_close,
  Depends-on; screen.md § The highlighting palette, BSS, RODATA;
  cse_io.md § Colour on m65; repl.md § show_prompt; README.
  **H12 done 2026-11-27.**  **Measured:** m65 29 077 → 29 117 B (+40:
  the tables 9 B, `log_open`'s level switch 21 B, `log_close`'s and
  `io_addr`'s colour resets 10 B); estimate ~+40 B, on the mark.  C64
  PRGs byte-identical.  Tests: test_m65_hilite.py
  `test_the_log_lines_take_their_levels_colour` (an error, an info and
  two warning rows, the prompt after; failed before); test_m65_display.py's
  palette model (classes 7–9).
- **H13 — the comments' and info lines' grey (operator, 2026-11-27;
  ~+40 B).**  After contact sheets of all 18 themes (xmega65, each built
  as the default) and three rounds of the rule: a foreground at least
  as bright as the background tries greys 15, 12, 11, a darker one 11,
  12, 15; the first that is not the foreground and stands apart from
  the background; none: the foreground.  Chosen at run time in
  `restore_colors` (it depends on the foreground too); `hl_greys`,
  `hl_luma`, `gclash`.  The operator's verdict: every theme at least
  acceptable but MUDDY, ORANGE, GREENLAND and MOSS, which stay as they
  are.  Docs: screen.md § The highlighting palette, RODATA; log.md
  § log_open; README.
  **H13 done 2026-11-27.**  **Measured:** m65 29 117 → 29 216 B (+99:
  `hl_luma` 16, `hl_greys` 5, the choice's loop ~50, `gclash` ~25);
  estimate ~+40 B: **missed beyond the bound** — the estimate priced the
  loop, not the brightness table and the clash test it needs.  The
  shape was reviewed: a precomputed grey per (background, foreground)
  pair is 256 B; a brightness order instead of the table saves nothing
  (it is a table too); kept.  C64 PRGs byte-identical.  Tests:
  test_m65_display.py `test_restore_colors_computes_the_palette` (all
  256 pairs against the model; failed before),
  `test_the_luma_table_is_rec601_of_the_rgb`.
- **H14 — a user-selectable default theme (operator, 2026-11-27;
  ~220–300 B).**  "Add one feature to the mega65 version:
  user-selectable default theme."  The four choices, the operator's:
  - **D-H14-1 `C` takes bytes (m65):** up to twelve two-digit hex bytes,
    by position: border, background, foreground, label, mnemonic,
    number, string, comment, symbol, error, warning, info (border and
    background 00–FF, the rest 00–1F).  The old digit form (`C fbf`) is
    the C64's only.  The output: twelve info lines `; 05 border`, then
    the plain row `C 05 1f …`, editable and re-run in place.
  - **D-H14-2 the rules fill the rest:** a highlight colour `C` names is
    kept as given (`hl_user`); one it leaves out goes back to the rules
    (accents, greys) — `C 00 0b 0f` re-derives all nine.
  - **D-H14-3 a boot stub:** the D81 holds `cse` (the PRG) and
    `autoboot.c65`, a BASIC 65 program generated from the build's theme
    (`dev/m65_autoboot.py`, `autoboot.bas`, tokenised by `petcat -w65`):
    a marker POKE, then one POKE per colour to `$1EF1`–`$1EFC` with a
    REM naming it, then `RUN "cse"`.  The values are the rules' results
    for the theme, so the stub changes nothing until the user edits it.
    It leaves the VIC palette as the ROM sets it (a REM says where a
    `PALETTE` statement would go).
  - **D-H14-4 a marker:** `$1EF0` = `$C5` before the values; the loader
    takes them only then (a start without the stub, or after a power-on,
    uses the built-in defaults).
  The operator asked for `$1F00`, CSE's base page; measured in xmega65,
  BASIC 65 clears that page (its graphics base page) when `RUN "cse"`
  starts the program, so the hand-off moved to the 13 bytes below it,
  the top of the low free area.  The loader, past its gate, copies
  the twelve values into `theme_defaults` in the load image, so the
  install moves the patched table into bank 3; `theme_init` (the cold
  and the warm starts) loads the theme from it.  Docs: repl.md § `C`;
  screen.md § Theme System, `theme_init`, § The highlighting palette,
  BSS, RODATA; loader.md § The m65 sequence; memory_design.md (the
  stub's hand-off at `0.1EF0`); build_system.md (the D81, the stub's
  generator, `petcat`); README (`C`, the MEGA65 boot and theme).
  **H14 done 2026-11-27.**  **Measured:** m65 29 221 → 29 548 B (+327:
  `cmd_color` with its names ~230 B, the overrides in
  `restore_colors` ~20, `theme_init`'s copy and `theme_defaults` ~20,
  the loader's hand-off ~20, the HELP line +3, the old `C` body and
  `show_theme_colors` out of the m65 build); estimate 220–300 B,
  within the bound (27 B past its top).  C64 PRGs byte-identical.
  Tests: test_m65_theme.py (new: `C` alone, twelve bytes, bold
  colours, one-digit and upper-case bytes, full-byte border and
  background, the rules after a short `C`, a partial highlight list,
  six bad forms that change nothing, the row re-run in place,
  `theme_init` from `theme_defaults`, the built-in defaults, the
  generator against `restore_colors` on all 18 themes, the stub's
  lines); test_makefile_guards.py (the stub generated, tokenised and
  written first); Tier X test_m65_d81.py
  `test_the_stub_hands_its_colours_to_cse` (a MATRIX stub through the
  loader; failed before) and the listing's two files.
- **H15 — every disassembly row highlighted (operator, 2026-11-27;
  ~−20 B).**  "The trace doesn't color the disassembly output.  Why
  don't all disassembly outputs go through the same routine that does
  the coloring?  Smells like code duplication."  Every row already
  printed through `emit_dot`; the colouring was a wrapper,
  `emit_dot_hl`, that only `d` and the `.` echo called (H8, H11).  The
  wrapper folds into `emit_dot`: it highlights its own row from the
  instruction's column (on the stack; `dot_col` goes), so the break
  and step panels — the trace — are highlighted too.  That alone kept
  only the last panel row coloured: every return from a program (each
  `t` is one) ran `restore_colors`, whose fill repainted the whole
  colour RAM in the foreground.  On m65 the return now applies the
  theme without the fill (`theme_apply`, screen.s): the rows keep
  their colours, and CSE writes a colour with every cell it prints.
  Docs: repl.md § `emit_dot`, § `d`, BSS, § hygiene_after_userland;
  hilite.md; screen.md `theme_apply`; userland_contract.md § 2 On m65;
  README.
  **H15 done 2026-11-27.**  **Measured:** m65 29 496 → 29 494 B (−2:
  the wrapper, `dot_col` and the column's store out, the hygiene's
  `theme_apply` entry in — a call and a return); estimate ~−20 B, made
  before the colour RAM's refill was found: missed by 18 B, within the
  64 B bound.  C64 PRGs byte-identical.  Tests: test_m65_hilite.py
  `test_the_break_panel_is_coloured`, `test_the_trace_is_coloured`
  (four steps, every row), `test_the_echo_rows_keep_their_colours_across_a_run`
  (failed before); the flat row's column from its prefix, `dot_col`
  gone.

- [x] **H16 — the monitor's bytes coloured (operator, 2026-11-27):**
  "Color the hex bytes in the disassembler's emitted dot lines and m's
  output in comment color.  Color m's string representation in string
  color."  A disassembly row's hex bytes, and an `m` row's bytes and
  its `;`, take `hl_pal`'s comment colour; an `m` row's characters the
  string colour; the address and the command letter stay in the
  foreground.  Two span painters in hilite.s, `hl_comment` and
  `hl_string` (no lexing), called by `emit_dot` and `emit_mem`.  Docs:
  hilite.md (§ Purpose, § hl_comment / hl_string, § Test contract),
  repl.md (§ Dump phase, `emit_dot`, `emit_mem`), README.
  **Cost line (estimate):** m65 ~+70 B (the painters ~27, `emit_dot`
  ~7, `emit_mem` ~37 with its 40-column flat path), inside its block
  (29 519 → ~29 590 of 29 696); C64 0.  Cycles: one colour RAM write
  per painted cell, about 60 for a 16-byte `m` row.
  **H16 done 2026-11-27.**  **Measured:** m65 29 519 → 29 582 B (+63:
  within the estimate's 70); C64 unchanged.  Tests: test_m65_hilite.py
  `check_dot_row` (the bytes the comment colour: the `d`, trace and
  flat-row tests), `test_the_m_rows_are_coloured` (80 and 40 columns)
  and `test_a_flat_m_row_in_40_columns_colours_its_bytes` — all six
  failed before.  Seen in xmega65 (the CONCRETE trace view).

- [x] **H17 — the help popup's colours (operator, 2026-11-29):** "the
  help page can use some syntax highlighting."  Step 2's first design
  ran the editor's lexer over each line's command column; the operator
  rejected its first screenshots — the lexer's grammar gave `@ addr`
  no command (`@` is no word) and `a e` no options (one-letter words
  are registers), so the same part had different colours on different
  lines.  The rule that landed: three parts by position, no lexing —
  the first token (to the first blank) in the mnemonics' turquoise, the
  rest of the command column in the symbols' light blue (brackets,
  `a e`, `o [n]`, `mega+j` included), the description in the comments'
  grey; the border, labels and blanks the foreground.  The generator
  marks where a description begins (bit 7 on its first screen code —
  the first non-blank at column 18 or later after a blank; the text
  has no reverse glyph of its own), `help_draw` clears the marker and
  `colour_row` paints the three spans with hilite.s's `hl_keyword` /
  `hl_symbol` (new, `hl_comment`'s twins) / `hl_comment`.  The four
  section headers end in a colon (`repl:`, `keys:`), a header to the
  eye.  **H17 done 2026-11-29.**  **Measured:** m65 29 825 → 29 934 B
  (+109, 18 B under the 117-block budget: the plan's estimate of ~90 B
  and a crossing to 118 did not come to pass, the `$` cycle's −87 B
  having come first); C64 unchanged; BSS +2.  Tests:
  test_m65_help.py `check_colours` (every colour cell of the three
  modes' windows against the rule and `hl_pal`; red before — it had
  asserted every cell `theme_fg`), test_help_text.py
  `test_headers_end_in_a_colon_and_descriptions_are_marked`.  Seen in
  xmega65, 80 × 25 and 80 × 50 on CONCRETE (build/help_shots).
  **Refined 2026-11-29** (the operator: "colour the headings with the
  colour for digits; under expressions some keywords, when there are
  several per line, are coloured like args"): the command column holds
  *entries* two or more blanks apart — each entry's first token in the
  mnemonics' colour, its other tokens in the symbols' (`t [n]   o
  [n]`, `$ff  42  %101`, `mega+k  mega+j`); a section header's name in
  the numbers' amber (a second generator marker, bit 7 on a header's
  first code; `hl_number`, `hl_comment`'s fourth twin).  help.txt keeps
  the alternatives two blanks apart: `esc 4/5/8`, `mega+b/x/c/v`, the
  operators on four lines of their own (72 lines now).  m65 29 965 →
  30 134 B (+169: ~90 of code, the two lines of text, BSS +4; 74 B
  under the 118-block budget).  test_m65_help.py's `line_classes`
  models the rule; test_help_text.py the markers.
  **The background kept (2026-11-29)** (the operator: "when the help
  popup opens, the background loses its syntax highlighting"): the
  popup had painted the whole colour RAM with `colour_fill` before
  drawing; now `put_row` paints each row's 40 cells with `hl_plain`
  (`hl_pal[0]`, hilite.s's sixth span painter) and nothing beside the
  window is written.  +13 B (m65 30 147).  test_m65_help.py's
  `check_colours` expects the cells outside the window as they were
  (red before in 80 × 25 and 80 × 50; 40 × 25 is all window).
  img/m65-help.png retaken.

- [x] **H18 — every theme in the boot stub, one subroutine each
  (operator, 2026-11-29):** "put all the themes into autoboot.c65,
  each a subroutine, so changing the theme is as easy as changing the
  gosub."  Then: "put one `default` theme on top — a copy of ASPHALT,
  as verbose as before, so it is easy to change; the tests focus on
  the short versions."  `dev/m65_autoboot.py` takes `STUB_THEME`
  (Makefile, ASPHALT) and `_THEME_MAP` (`make` passes both) and
  writes, after the quit check: the marker POKE, `40 gosub 1000: rem
  default`, `run "cse"`; at 1000 the `default` subroutine, one POKE a
  colour with its REM (the first stub's shape, the place to edit);
  from 1200 one short subroutine per named theme (`rem name (code)`,
  the twelve POKEs six a line, RETURN), a hundred lines apart.  The
  stub grows from 17 lines (636 B tokenised) to 76 (3 925 B): a
  D81 load at boot.  The disk's default was built as ASPHALT and
  **corrected to CONCRETE 2026-11-29** (operator: the stub's default
  is the PRG's own, the dark grey with light text; `STUB_THEME`,
  README, build_system.md, the stub's test).  **H18 done
  2026-11-29.**  No PRG cost.
  build_system.md § The m65 builds, README § Your own default on the
  MEGA65.  Test: test_m65_theme.py
  `test_the_stub_gosubs_the_default_and_has_a_short_subroutine_a_theme`
  (the short subroutines' POKEs against the palette rules, the GOSUB
  on 1000; the `default` checked for its place alone — it is the
  user's); Tier X test_m65_d81.py boots a stub of its own theme.

Total ≈ 450–600 B on the m65 PRG (28 390 → about 28 900 B; CSE's window
has ~5.2 K free), BSS +~10 B, no PRG cost for the 8 000 B of buffers.
Cycles: `io_putc` +~10 a character; a full editor redraw +~1.3 ms of
lexing at 40 MHz; `dasm_insn` and the asm/dasm speed goldens untouched.

### The test suite (operator, 2026-11-27)

"The test suite is out of control": 480 s for the suite, 226 s for
Tier X, 36 500 lines of tests against 23 100 of assembly.  The
operator's ruling: tests check the contract's guarantees, promised
limits and corner cases, not the implementation; a fixed-bug test stays
only if the bug is exceptionally easy to make again; the checksum tests
go; the size ratchets relax to 256-byte blocks; the full suite runs in
under a minute.  An evaluation of every test function against a
criterion catalog (six read-only agents, one per group) was approved
and carried out (six agents, the lead integrating).

- [x] The PRG checksum test and `c64_prg_sha256.json` (c1e85bd).
- [x] Size budgets in whole 256-byte blocks; a won block is taken at a
  Code Review round's close (8758f5c).
- [x] testing.md § What earns a test (K1–K5, C1–C8) and § The suite's
  budget; Principles 7, 8, 11, 14, 21, 22 amended (c191beb).
- [x] The harness: `m65_snapshot` the newest ROM, `m65_snapshot_each`
  the opt-in; `M65Emu.__deepcopy__` and booted sessions copied; the
  xmega65 read by `M` (dfcb274).
- [x] The six groups' cuts (the commits after dfcb274): the editor,
  the REPL and display, the runtime and debugger, the assembler, the
  build and disk, Tier X.  The asm/dasm golden files, their recorder
  and the speed gate go (cycles are no contract); `macro_cost`'s test
  folds into the tool's self-check; one no-self-modifying-code guard
  (`test_no_self_modifying_code`) replaces three.
  **Measured:** the suite 480 s → 47.6 s (7 873 → 1 453 tests), Tier X
  226 s → 15.7 s (274 → 35); about 15 000 lines of tests and 58 678 of
  golden JSON removed.

### Phase S — the machine state across a break (m65; operator, 2026-11-27)

"Are we covering every hardware state that we can and should be on
the m65?" — the analyses A2, *The hardware state across a break* and
*The display's state at the userland boundary* (§ M65 › Analysis and
design, done 2026-11-27) answered no: five bugs and two cheap silent
losses.  The operator chose the must-fix set and the two shoulds
("OK, fix both").  Each item is its own CDD cycle and commit; the
budget raise goes first.  The C64 builds are unchanged.

- [x] **S0 — the m65 budget to 117 blocks** (29 952 B), its own
  commit: the set below needs ~+125 B over 29 582 B, 114 B left in
  block 116.  **Done 2026-11-27** (27c35c1).
- [x] **S1 — the contract corrections** (docs only):
  [userland_contract.md](userland_contract.md) § 3 — the stack's 200
  bytes, not 240 (the KERNAL's cells `0.0100–0105`, `0.0110–0127`),
  the *Low memory* table of `0.0200–0.15FF` (2 439 bytes free while
  CSE runs), `0.1600–0.1EFF`'s edges; § 4's m65 budget notes; § 2's
  limits (the CIAs, the raster compare, the CPU speed, the DMA list
  registers, the write-only SIDs, the units CSE never touches); § 5.4's
  private stack (not built); platform_layer.md § Stack,
  memory_design.md's bank-0 listing.  **Done 2026-11-27** (docs only).
- [x] **S2 — `vic_reset` turns HOTREG on first** (R1): `$D05D` moves
  to the front of the written order, so a program that turned HOTREG
  off does not leave CSE's character pointer and text positions its
  own (M65Emu, which gates the re-derivation as the book describes).
  **Done 2026-11-27.**  **Measured:** m65 29 582 B (0, as estimated).
  Test: test_m65_display.py
  `test_vic_reset_turns_hotreg_on_before_the_hot_registers` (failed
  before).
- [x] **S3 — `vic_reset` sets `$D070` = `$FF`** (R2): a program that
  points the text at palette bank 0–2 (black after a boot) leaves the
  REPL black on black today.
  **Done 2026-11-27.**  **Measured:** m65 29 582 → 29 586 B (+4, as
  estimated).  Test: test_m65_display.py
  `test_vic_reset_writes_the_modes_set_and_keeps_the_screen` (`$D070`;
  failed before).
- [x] **S4 — `vic_reset` writes the character pointer** (R5):
  `$D068–$D06A` = `00 18 00`; a program in VIC bank 1 or 2 (`$DD00`)
  leaves CSE's charset at `$5800` / `$9800` today (xmega65).
  **Done 2026-11-27.**  **Measured:** m65 29 586 → 29 598 B (+12, as
  estimated).  Test (Tier X: M65Emu does not model `$DD00`):
  test_m65_break.py `test_a_program_in_vic_bank_1_leaves_cses_charset`
  (failed before: `$D069` = `$58`), on a second boot, `machine`,
  which S5 and S6 share.
- [x] **S5 — the VIC-IV personality knocked back at a break** (H1):
  `$47 $53` to `$D02F` first in `bank_state_swap` (since b21c8dc in
  the stub, before its trap: mem.md § stub_brk / stub_nmi); a program
  in the VIC-II personality breaks into a hang in the KERNAL today
  (xmega65, both ROMs).
  **Done 2026-11-27.**  **Measured:** m65 29 598 → 29 608 B (+10, as
  estimated).  Tests: test_m65_debugger.py
  `test_a_program_in_the_vic_ii_personality_breaks_into_cse` (the I/O
  stayed VIC-II), Tier X test_m65_break.py
  `test_a_program_in_the_vic_ii_personality_breaks_to_the_prompt` (the
  hang) — both failed before.
- [x] **S6 — `IIRQ` swapped at a break** (H2): the KERNAL's handler
  (`vec_buf`, the table the cold start read) while CSE has the machine, the
  program's back inside `PLAT_TO_USER`'s hold; today a program's IRQ
  handler runs on at the prompt under CSE's map, and one in
  `$2000–$BFFF` runs CSE's bytes: the session is lost within seconds.
  **Done 2026-11-27.**  **Measured:** m65 29 608 → 29 626 B (+18, as
  estimated); BSS +4 (`um_vec`).  `vec_buf` moved to zp.s's BSS (the
  layer rule: debugger.s reads it).  Tests: test_m65_debugger.py
  `test_a_programs_irq_vector_is_swapped_out_while_cse_runs`, Tier X
  test_m65_break.py `test_a_programs_irq_handler_stands_still_at_the_prompt`
  (failed before: the session lost) — `machine` now lets CSE start
  first, so the REPL can draw after a break.
- [x] **S7 — the display's selection travels with the bank state**
  (R3): `$D020`, `$D021`, `$D070` captured at a break, put back at the
  resume; today `c` resumes the program in CSE's colours.
  **Done 2026-11-27.**  **Measured:** m65 29 626 → 29 657 B (+31, as
  estimated); BSS +3 (`um_vic`).  Test: test_m65_debugger.py
  `test_a_programs_display_selection_survives_a_break` (failed before:
  the program read CSE's colours after `c`).
- [x] **S8 — the voices of all four SIDs gated** (H3): SIDs 2–4's
  notes sound on at the prompt today.
  **Done 2026-11-27.**  **Measured:** m65 29 657 → 29 666 B (+9, as
  estimated).  Test: test_m65_display.py
  `test_hygiene_gates_the_sid_and_sets_cses_sysflags` (all twelve
  voices; failed before).
- [x] **S9 — a break from outside page 1** (A2 T2): `;!stk 0`, the
  session ended, CSE's stack back in page 1 with `E` set (`see` at
  every break); today CSE reads a garbage frame and runs on the
  program's stack, a page lower with each `c`.
  **Done 2026-11-27.**  **Measured:** m65 29 666 → 29 699 B (+33, as
  estimated); the C64 builds +2 B each (`stk_warn` factored out of
  `post_run_cleanup`, shared): 6510 20 378 B, 6502 20 110 B, inside
  their blocks.  New raw-byte macros `M45_SEE`, `M45_TSY`, `M45_TYS`.
  Tests: test_m65_debugger.py
  `test_cse_runs_with_e_set_after_a_break_with_e_clear`,
  `test_a_break_outside_page_1_ends_the_session` (both failed before).
- [x] **S10 — `E` across a break** (A2 T1): `cle` on the way back when
  `reg_p`'s bit 5 is clear (S9 sets it at the break); today a break
  with `E` clear leaves CSE and the next fresh start with `E` clear,
  and `r` cannot set it (xmega65, both ROMs).
  **Done 2026-11-27.**  **Measured:** m65 29 699 → 29 707 B (+8, as
  estimated).  Raw-byte macro `M45_CLE`.  Tests: test_m65_debugger.py
  `test_c_gives_the_program_its_e_back`,
  `test_a_fresh_start_installs_the_e_r_shows` (both failed before).

**Cost line (estimate):** m65 ~+125 B (S2 0, S3 4, S4 12, S5 10, S6
~18, S7 ~31, S8 9, S9 ~33, S10 ~8) → ~29 707 B, block 117; BSS +7 B
(`um_vic` 3, `um_vec` 4) in bank 3, not in the PRG; the KERNAL's
vector-table image `vec_buf` moves from main.s's BSS to zp.s's (0 B).
Cycles: < 300 per round trip (a break and its resume), < 8 µs at 40 MHz, per `t`
step as well.  C64 0.
**Phase S done 2026-11-27** (27c35c1..a14efc8, one commit an item).
**Measured:** m65 29 582 → 29 707 B (+125, the estimate exactly; block
117), BSS +7; the C64 builds +2 B each (S9's shared `stk_warn`), inside
their blocks.  Tests: 11 new or widened in test_m65_debugger.py and
test_m65_display.py, 3 Tier X in test_m65_break.py (a second boot,
`machine`); the suite 1 465 tests in ~51 s, Tier X 40 in ~18 s.  Not
covered here: real hardware (HOTREG, `$D02F`'s readback, the SIDs).

### Phase U — the userland border (both platforms; operator, 2026-11-28)

"A full review of the userland border, its policy and implementation
and especially its recent fixes and m65 adaptations: consistent?
correct?  does it let CSE do its job without destroying more userland
state than necessary?" — the review (one lead trace, three unanchored
reviewers: c64 border, m65 border, doc-vs-code; every finding checked
against the live source, the two severe ones reproduced in C64Emu;
[CDD Log](cdd_log.md), *Userland border review*) found the m65 border
consistent and correct after Phase S, the c64 border with two severe
defects in one place — the mode flag lives inside the user's zero
page — two m65 robustness gaps, and post-Phase-S residue in eight
docs.  The operator: "we proceed as suggested"; the SID stays as it is
(§ Ideas).  **This phase is written so that a fresh session can
execute it from here.**

**How to run it.**  Every item is its own CDD cycle and its own commit
(README § The CDD Method): Step 1 the docs to the desired state with
the cost line, Steps 2 and 3 the DDD and TDD analyses, each approved
by the operator before any test or code; Step 4 red tests, then the
code; Step 5 the doc delta with the measured cost; Step 6 the commit;
Step 7 the report.  A budget raise is its own commit before the item
that needs it.  Before each commit: the suite
(`/Users/cr/.local/share/virtualenvs/cse-rXGMsE9U/bin/pytest -q -p
no:cacheprovider`, < 60 s), Tier X when the m65 PRG changed (the same
with `tests/emulator`), `python3 dev/audit_doc.py --quiet` clean.
`make -s release` builds the C64 PRGs, `make -s PLATFORM=m65 release`
the m65's; never `rm -rf build/release`; never push.  The commit
message ends with the attribution line naming the model that did the
work.  Sizes at the start: 6510 20 386 B (block 80, limit 20 480),
6502 20 118 B (block 79, limit 20 224), m65 29 824 B (block 117,
limit 29 952); the m65 base page has 6 free bytes below the stub
(`0.1F9E–0.1FA3`), the stub's `$5C` are full.  The items below are in
the order to do them; U1 before U2 (U2 needs the flag out of the
user's page), the rest independent.

- [x] ~~**U1 — `in_userland` out of the user's zero page (c64).**~~
  **Done 2026-11-28.**  `in_userland` is zp.s's BSS on c64; `$57` is
  `ed_cur_col` (decision (2), the operator: the hottest c64 BSS byte,
  26 sites).  **Measured:** 6510 20 386 → 20 368 B, 6502 20 118 →
  20 100 B (−18 each: +6 the flag's absolute sites, −24 `ed_cur_col`);
  m65 unchanged; ZP 0 (the byte changed hands), BSS 0.  Test:
  test_kernel_transition.py
  `test_the_users_zero_page_survives_a_break_and_a_resume` (hung in
  `cse_recover` before).
  The item as planned:
  *Finding (severe, reproduced):* `in_userland` is CSE zero-page cell
  `$57` (zp.s, the cross-module flags), inside the `$00–$7F` the
  transitions swap.  `cse_brk_handler` reads it (`lda in_userland /
  bne @userland_brk / jmp cse_recover`) and zeroes it while the *user's*
  ZP is live, before `take_break` saves the image; `_rtu_body` writes
  `$80` into it after `restore_userland_zp`, i.e. into the user's live
  `$57`; `cse_nmi_handler`'s `bit in_userland` reads the same cell.
  Reproduced (C64Emu, the debug 6510 PRG, a `Session` of
  test_kernel_transition.py): (a) `lda #0 · sta $57 · brk · $42 · rts`
  at `$0800`, `j $0800` → taken as a **kernel fault**: `cse_recover`
  ran on the user's ZP, the screen reset to a bare prompt,
  `dbg_reason` 0, 28 CSE cells in `$02–$77` held the user's bytes (any
  program that clears its zero page at start does this); (b) `lda #5 ·
  sta $57 · brk · $42 · lda $57 · sta $0900 · rts`, `j $0800`, `c` → the
  program read `$80` back (`r … a:80`, `$0900 = $80`) and the saved
  image showed `$57` = 0: *Preserved: ZP `$00–$7F`* is false for one
  byte of every run.  The m65 is not affected: its flag is in CSE's
  base page, which userland never sees (`bit a:BP_ABS(in_userland)`,
  mem.s).
  *Desired state:* on c64 `in_userland` is a BSS byte read and written
  absolutely; CSE's zero page keeps no cell the handlers read while
  the user's ZP is live.  *DDD decisions for the session:* (1) zp.s
  moves the cell under `.ifdef PLATFORM_C64` into BSS (m65 keeps it in
  the base page: the stub, bank-0 code under the user map, cannot
  reach bank 3); main.s and debugger.s import it with `.import` on
  c64; every site (`main.s` cse_brk_handler ×2, cse_nmi_handler ×2,
  end_debug_body; `debugger.s` _rtu_body) becomes absolute, +1 B each.
  (2) The freed ZP byte: main.s asserts `__ZP_LAST__ = ZP_FILL_END`
  ("c64: a free ZP byte, which cold init would fill") — either give
  the byte to a hot BSS cell (the operator picks; a candidate is one
  the REPL reads per character) or let the cold init's fill take it
  and drop the assert; decide in Step 2, not silently.
  (3) [userland_contract.md](userland_contract.md) changes no promise;
  it becomes true.  Docs: zp.md (the layout table and the
  cross-module flags), main.md (`in_userland`'s home and the
  handlers' reads), memory_design.md's ZP map, debugger.md
  (`_rtu_body`).  *TDD:* test_kernel_transition.py gains (i) the
  **zero-page round trip** that is missing today — a program fills
  `$02–$7F` with a pattern that puts 0 at `$57`, breaks, `m 50` shows
  the pattern, `c` and the program reads every byte back (fails today
  at `$57`: 0 in the image, `$80` after `c`); (ii) the kernel-fault
  probe (a) above as a test: `dbg_reason` = DBG_BRK, the panel shown,
  CSE's ZP unchanged.  `test_restore_alone_keeps_the_program_running`
  reads `in_userland` by symbol and keeps passing.
  **Cost (estimated):** 6510 and 6502 +6 B each (in their blocks);
  ZP −1, BSS +1; m65 unchanged.

- [x] ~~**U2 — a transition state for the c64 ZP swap.**~~
  **Done 2026-11-28.**  The operator's refinement (Step 2): `_rtu_body`
  sets `$40` at its entry — before `patch_all`, which the sweep showed
  is half a transition too (an NMI there refreshed with the
  breakpoints half patched) — and `PLAT_TO_USER` shifts it to `$80`
  with `asl in_userland` after A X Y are loaded, so no NMI records
  CSE's A (one at the `rti` breaks with `brk_pc` there, and `c` enters
  the program); `handler_finalize` clears it once; the BRK handler
  tests `bit` / `bmi`, so a BRK in a transition is a kernel fault.
  Stride (Step 3): each instruction's first and last visit, every 16th
  step inside the swaps; the full resume for the first and last
  non-ignored run.  **Measured:** 6510 20 368 → 20 378 B, 6502 20 100
  → 20 110 B (+10 each; estimate +12); m65 unchanged.  Tests:
  test_kernel_transition.py `TestNmiDuringATransition` (2 tests,
  ~2.8 s; both failed before: `cse_refresh` mid-swap, `dbg_reason`
  read 90).
  The item as planned:
  *Finding (severe, reproduced):* from `in_userland := 0` at the
  handler's entry to `:= $80` at `_rtu_body`'s end the flag reads 0
  while `save_userland_zp` / `restore_kernel_zp` (the break) and
  `save_kernel_zp` / `restore_userland_zp` (the resume) run — 2 × 128
  iterations, ~3.5 ms each way at 1 MHz; an NMI cannot be masked.
  RUN/STOP+RESTORE in that window takes `cse_nmi_handler`'s kernel
  path: `cse_refresh` runs on a half-swapped zero page, the swap never
  completes, `unpatch_all` and the hygiene never run, the pending
  break is lost, and the next `c`'s `save_kernel_zp` makes the user's
  bytes CSE's for good.  Reproduced: `c` after a break, NMI at
  `restore_userland_zp+8` with 40 of 128 bytes copied → `dbg_reason`
  (`$5C`) read 0, the session lost, `c` refused, 15 CSE cells in
  `$41–$77` the user's (`state`, `warm_cont`, `kernal_out`,
  `ed_dirty`, `cur_device`, `cur_project_name`, `rp_*`, `fk_chain`,
  `ed_undo` lie in the exposed range).  A `t N` chain does two swaps a
  step, so RUN/STOP+RESTORE to abort a long chain lands in the window
  more often than not.  The m65 has no ZP swap; its pre-hold window
  (`patch_all`, the SYSFLAGS write, the pushes) is benign and is U6's
  (c).
  *Desired state:* RUN/STOP+RESTORE during a c64 transition is
  ignored — the handler returns to the transition as RESTORE alone
  returns — and the user presses again at the prompt or in the
  program; a transition is never observed half done.  *DDD:* a third
  flag value, `$40` "in transition", set by `cse_brk_handler` and
  `cse_nmi_handler` before `jsr take_break` and cleared to 0 after it,
  and by `_rtu_body` before `save_kernel_zp`; `cse_nmi_handler` tests
  `bit in_userland`: N → the userland path, V → the RESTORE-alone exit
  (`pla / tay / pla / tax / pla / rti`, which already exists), else
  `cse_refresh`.  `cse_brk_handler` needs no test: no user code runs
  during a transition.  The residual window — between `sta in_userland
  ← $80` and `rti`, where an NMI records CSE's transient A as the
  program's — shrinks to one instruction by loading X and Y before the
  store and A after it; document the one instruction.  Docs:
  [userland_contract.md](userland_contract.md) § 1 and § 5.1 (an NMI
  during a transition is ignored; press again), main.md
  (cse_nmi_handler's three states, `in_userland`'s values), debugger.md
  (`_rtu_body`), platform_layer.md § User transitions (the c64
  column).  *TDD:* a c64 NMI sweep as m65's
  `test_an_nmi_anywhere_in_the_transition_is_resumable`: every
  instruction of the break path (the BRK entry to `handler_finalize`)
  and of the resume path (`restore_userland_state` to the program's
  first instruction) with `schedule_nmi(k)`; the oracle: CSE's ZP
  `$02–$7F` equals its pre-transition snapshot, `dbg_reason` is a
  break or the session continues, and `c` reaches `; rts`.  The two
  swaps are ~1 000 instructions each: stride the sweep (every 8th
  step plus the loops' first and last iterations) to keep the suite
  under its budget (testing.md § The suite's budget); the stride is a
  Step 3 decision.  Fails today at every step inside the swaps.
  **Cost (estimated):** 6510 and 6502 +12 B each; m65 unchanged.
  Needs U1.

- [x] ~~**U3 — `INMI` travels with the bank state (m65).**~~
  **Done 2026-11-28.**  `um_vec` 6; both loops `ldx #5` with a
  `cpx #4` / `bcs` guard round the 4-byte map record (the operator's
  pick, Step 2: the plan's "0 code" missed that `um_kmap` shares the
  loop); `si_n` 6.  **Measured:** m65 29 824 → 29 832 B (+8 code, +2
  BSS); C64 unchanged.  Tests: test_m65_debugger.py
  `test_a_programs_irq_and_nmi_vectors_are_swapped_out_while_cse_runs`
  (the IRQ test widened) and the swapped-cells table `0314–0319`
  (both failed before).
  The item as planned:
  *Finding (code-confirmed):* `bank_state_swap` and `PLAT_TO_USER` swap
  `VEC_TABLE+0..3` only (IIRQ, IBRK; `um_vec: .res 4`, `ldx #3` in
  both loops); `INMI` (`VEC_TABLE+4`) stays the program's while CSE
  runs.  A program's NMI handler installed through `VECTOR` with its
  code in `$2000–$BFFF` runs CSE's bytes when RESTORE is pressed at
  the prompt — S6's IIRQ failure verbatim, and RESTORE alone suffices
  (the KERNAL jumps through `$0318` before `stub_nmi`'s STOP test).
  § 5.1's "the handler keeps working from the prompt as long as its
  code stays in memory" is c64 text; on m65 it is false for the whole
  program region.  `vec_buf` already holds CSE's INMI (`stub_nmi`:
  `setup_interrupts` writes `vec_new` into `vec_buf + VEC_IBRK..+3`).
  *Desired state:* IIRQ, IBRK and INMI are the program's while it runs
  and CSE's while CSE has the machine; `m 0318` shows the program's
  copy.  *DDD:* `um_vec: .res 6`; `ldx #5` in `bank_state_swap`'s loop
  and in `PLAT_TO_USER`'s; `swap_image`'s run for `0.0314` becomes 6
  long (`si_n`); `um_kmap`'s loop shares `bank_state_swap`'s X —
  check it still stops at 3 for the record (split the loop or bound
  it; Step 2).  Docs: [userland_contract.md](userland_contract.md) § 2
  On m65 (Preserved: the three vectors), § 5.1 and § 5.4 (the m65
  caveat gone: at the prompt RESTORE reaches CSE whatever the program
  installed; a program's handler is reached only while it runs),
  platform_layer.md § User transitions and § Vectors, debugger.md
  (`um_vec` 6, BSS 24 → 26, § swap_image), repl.md *The swapped cells*
  (`0314–0319`), main.md.  *TDD:* test_m65_debugger.py — a program
  installs an INMI handler through `VECTOR` (or writes `$0318`), breaks:
  `$0318/19` = `vec_buf+4/5` (CSE's `stub_nmi`), `um_vec+4/5` the
  program's, `c` gives it back (as
  `test_a_programs_irq_vector_is_swapped_out_while_cse_runs`); the
  SWAPPED table of the swapped-cells test gains `$0318`, `$0319`.
  **Cost (estimated):** m65 +2 B BSS, 0 code; C64 unchanged.

- [x] ~~**U4 — a missed `hyppo_get_mapping` ends the session (m65).**~~
  **Done 2026-11-28.**  Step 2 found the planned marker unsound — an
  upper megabyte of `$FF` (colour RAM, the I/O) is a legal map, and the
  trap keeps every register (M65Emu, recorded), so no carry to test —
  and the operator took block 6's mask bit instead: the stub stores
  the knock's `$53` (bit 6 set) into `um_map + 2`, MAP's Z, which a
  trap that ran must clear (a mapped block 6 hides the I/O the trap
  needs); `take_break` tests `bit um_map + 2` / `bvs`.  The stub grows
  3 B, not 5: `STUB_BASE` `$1FA4` → `$1FA1`, 3 base-page bytes free.
  Beyond the plan: `;!map`'s path knocks the I/O to the VIC-IV
  personality under the CSE map (the stub's knock missed as well, and
  CSE's screen needs it; +10 B), and `stk_warn`, left with one caller,
  is inlined into `post_run_cleanup` (−3 B every build).
  **Measured:** m65 29 832 → 29 864 B (+32: U4 +35 against ~+22 —
  the knock and the two strings — and the inline −3), in block 117;
  6510 20 378 → 20 376 B, 6502 20 110 → 20 108 B (the inline).  Test:
  test_m65_debugger.py
  `test_a_break_under_a_map_that_hides_the_io_ends_the_session` (the
  break went through with the stale user map before).
  The item as planned:
  *Finding (mechanism proven, this variant not run):* the stub's trap
  store (`$D640` ← `$74`) is not checked.  When the I/O is hidden from
  the CPU at the break — a program's `MAP` covering block 6
  (`$C000–$DFFF`; the port is already the premise's, so only `MAP` can
  hide it) — the knock and the trap stores land in the program's RAM,
  nothing is captured, and the break proceeds with the *previous*
  `um_map`: the prompt is fine (`stub_cold` sets the CSE map), `m`
  shows the wrong lens, `c` installs a stale map.  The same mechanism
  left `um_map` `$EE`-filled in the VIC-II personality probe (b21c8dc).
  § 5.4 says such a program "cannot break"; it can, with a corrupt
  bank state.  *Desired state:* a break whose capture could not run
  ends the session like a break outside page 1, with its own row,
  and § 5.4 says so.  *DDD:* the stub writes a marker before the trap
  — `lda #$FF / sta a:BP_ABS(um_map)+5` (the upper megabyte, never
  `$FF`) — 5 B in `STUB`, which is full: `STUB_BASE` `$1FA4` →
  `$1F9F`, the base page's bound `$A4` → `$9F` (1 free byte left below
  the stub; `__ZP_LAST__` is `$9E`; m65_cse.cfg, platform.inc,
  mem.s's assert, harness.py's `STUB_BASE`, test_platform_audit's
  free-bytes guard 6 → 1, the five docs that give the bounds —
  b21c8dc's list); `take_break` after its page test: `lda um_map+5 /
  cmp #$FF / beq @no_map`, a path like `@off_page` that prints a new
  warning row (`;!map`: the program hid the I/O, the bank state could
  not be captured; the row's string in repl.s beside `str_stk_warn`)
  and ends the session; the fresh start's `seed_bank_state` leaves
  `um_map+5` 0, so a stale marker cannot survive into a run.  Docs:
  [userland_contract.md](userland_contract.md) § 5.4 (a map without
  the I/O at a break: the session ends with `;!map`) and § 4, mem.md
  § stub_brk / stub_nmi, main.md § take_break, repl.md (the row, the
  LOG_WARN table), platform_layer.md § User transitions, memory_design.md
  / zp.md / build_system.md / debugger.md for the new bounds.  *TDD:*
  test_m65_debugger.py — a program `MAP`s `$C000–$DFFF` to a window of
  its own (M65Emu gives `MAP` precedence over the I/O) and `brk`s: the
  prompt with `dbg_reason` 0, `;!map` on the screen when driven through
  `M65Session`, `um_map` not the program's stale one; the existing
  personality tests still pass (the marker is overwritten by the
  trap).  **Cost (estimated):** m65 ~+22 B (5 stub, ~17 take_break and
  the row), in block 117; C64 unchanged.

- [x] ~~**U5 — the docs sweep after Phase S, b21c8dc and c9c1738**~~
  **Done 2026-11-28.**  Every item re-read against the live text
  first; (3), the U3-era parts of (5) and (9) and the bounds in (2)
  had landed with U3 and U4.  Beyond the list: debugger.md's c64-only
  vector caveat qualified for m65; `cse_nmi_handler`'s **Out** (it
  returns on RESTORE alone) fixed with U2.  0 B.
  The item as planned:
  (docs only, one commit; `python3 dev/audit_doc.py` 1B is report-only
  but read it).  Every item verified against the live text on
  2026-11-28: (1) debugger.md § Caveats "`m d030` shows the kernel's
  `$D030` while CSE runs" contradicts § swap_image — the copy is shown;
  (2) zp.md "its last byte is `$9D`, 10 bytes below the stub (`$A8`)"
  vs its own "6 bytes are free … `$A4`" (U4 changes it again: write it
  once, after U4, or give the number as a reference to m65_cse.cfg);
  (3) mem.md "the stub's 88-byte area holds 82 bytes of code with 6
  spare" — `$5C`, full (U4: `$61`); (4) debugger.md "`brk_stub`
  (`0.1FF8`)" — the map says `0.1FFE`; (5) platform_layer.md's
  Constants row "read and written only through `VECTOR`", its "the one
  KERNAL cell CSE writes on m65" and § Vectors "through `VECTOR` only"
  — `$0314–$0317` (U3: `–$0319`) are written directly at every break
  and resume; (6) design_cse_as_kernel.md "`IIRQ` stays the KERNAL's"
  and its bank state of map, port and `$D030` only; glossary.md's
  *bank state* omits the display's selection and the vectors; (7)
  main.md's bank-state lists (cse_brk_handler On m65, cse_nmi_handler,
  BRK dispatch) predate S5–S7: no `um_vec`, `um_vic`, no knock; (8)
  `bank_state_swap`'s order is told three ways (the debugger.s
  comment, debugger.md § save_userland_state, platform_layer.md
  § User transitions), none the code's interleaved loop: tell it once,
  as the code does; (9) [userland_contract.md](userland_contract.md):
  Preserved names `IIRQ` only (IBRK is swapped; U3 adds INMI); § 7
  item 1 "CSE's theme colours" does not hold on an m65 resume (§ 2
  gives the program's back); § 2 On m65 Clobbered lists `$D700–$D702`,
  `$D704`, `$D705` — CSE writes `$D701`, `$D702`, `$D705` (`$D704`
  changes as `$D705`'s side effect, `$D700` never); § 4 / main.md: the
  off-page break ends the session without reading the frame — `r`
  shows the previous break's registers, `um_map` and the port image
  hold the aborted capture until the next fresh start; (10) screen.md
  § vic_reset and platform_layer.md § Display "`$D01A` is left to the
  KERNAL" — the table writes the recorded `$E1`; (11) TODO: S5 still
  says the knock is "first in `bank_state_swap`"; § Status quotes
  20 378 / 20 110 / 29 707 B; (12) testing.md's *The debugger on m65*
  paragraph predates Phase S (no IRQ-vector, display, `E`, swapped-cell
  tests); (13) comments: platform.inc's PLAT_TO_USER header (the record
  and vectors), repl.s's `jsr vic_reset ; $D011/…` (now `$DD00` too),
  the contract § 1 On m65 "the KERNAL's interrupt entry … leaves it
  under the CSE map" (the stub does); mem.md § State omits far_user's 7
  BSS bytes; memory_design.md § Cost names the trap and one SYSFLAGS
  call — the border also costs the knock, the four copies and the
  hygiene's read + write.  **Cost:** 0 B.

- [x] ~~**U6 — small follow-ups**~~, each its own cycle, after U1–U5, in
  any order.  All five settled 2026-11-28.  **(a) done 2026-11-28**: the operator's cheaper shape —
  `peek_user` takes the CPU address and translates each byte itself
  (`far_user` into `lens_ptr`, then `swap_image`), `@vec` drops its
  `FAR_USER`, so a vector across a block edge reads each byte through
  its own block; m65 29 864 → 29 861 B (−3, against the plan's ~+8);
  test `test_a_step_over_jmp_indirect_reads_a_mapped_vector_not_the_port`
  (read `$85FF`, the port image, before).  **(c) done 2026-11-28**:
  `jsr io_cse_keys` in `refresh_body`; m65 29 861 → 29 864 B (+3, as
  estimated); test `test_a_kernel_nmi_gives_cse_its_own_sysflags`
  (SYSFLAGS stayed `$00` before).  **(e) done 2026-11-28** in the
  doc (the operator: qualify, not compare physical addresses):
  userland_contract.md § 2 On m65 and repl.md *The swapped cells* say
  the copy is shown at the cell's own CPU address, an alias `MAP`ped
  from another block reads CSE's live cell; 0 B.  **(b) refuted
  2026-11-28** (recorded in xmega65, the operator: the emulator is
  what we verify against, the hardware later): with `E` = 1 a `PHA`
  at SP `$17EE` wrote `$17EE`, at `$1A00` wrote `$1A00` and left SP
  `$1AFF` — the 8-bit stack's page is SPH, wrapping inside it — and
  SPH survives `SEE`.  `take_break`'s SPH test is right with `E` set
  or clear; M65Emu already models it so.  The fact is pinned as the
  golden case `PHA SP=1A00 E` (dev/capture_m65_golden.py; the
  re-record's diff is that case alone) and stated in
  userland_contract.md § 4 and main.md § cse_brk_handler; 0 B.
  **(d) decided, not done** (the operator): the § 5.4 limit stays —
  lifting it needs ~12 B in `STUB`, the base page has 3 left after U4,
  and demoting ~9 B of base-page cells costs a byte at every access;
  reopen if the stub's area grows for another reason.
  (a) as planned: `peek_user` tests "is this the port?" on the pointer
  `FAR_USER` already rewrote (`@vec: FAR_USER rp_ptr` then the
  `rp_ptr+1 = 0 / rp_ptr < 2` test): a `JMP (ind)` through a vector at
  offset `$0000/01` of a mapped window reads the port image and arms
  the step at `$85FF`; test the CPU address before translating, ~+8 B
  m65; test: `next_pc` over `JMP ($4000)` with `$4000` mapped to
  `4.0000`.  (b) `take_break`'s page test reads SPH, which `E` = 1
  ignores: `ldy #$17 / tys` with `E` set, then a break → a false
  `;!stk 0`; test SPH only when the frame's P has `E` clear, ~+6 B;
  **record first** in xmega65 whether SPH survives `SEE` and what the
  stack does with `E` = 1 and SPH ≠ 1 (M65Emu models SPH as a
  register).  (c) The program's SYSFLAGS is written before
  `PLAT_TO_USER`'s hold with `in_userland` clear; a kernel NMI in
  those ~100 cycles leaves CSE's function keys expanding BASIC macros
  until the next return: `jsr io_cse_keys` in `refresh_body`, +3 B
  m65.  (d) `stub_nmi` reads STOP under the program's port, before the
  premise port is set: with `$01` = `$34` RUN/STOP+RESTORE is misread
  (documented in § 5.4 as a limit); the BRK path's port seed moved
  ahead of `SCANSTOPKEY` and the port put back on `stub_back` lifts
  it, ~+12 B in `STUB` — the base page has no room after U4 (1 byte):
  weigh it against moving a base-page cell to BSS.  (e) `swap_image`
  keys on `LENS_RAM` / `LENS_IO`: a `MAP`ped alias of `0.0314` or
  `0.011C` (a program that maps `$2000–$3FFF` to `0.0000`) shows CSE's
  live cell; qualify the contract's sentence (CPU addresses in
  unmapped blocks) or compare on the physical address.

**Decided, not done** (operator, 2026-11-28): the SID stays as it is —
the voices gated at every return, nothing restored; a player resumed
with `c` plays on at its next gate-on.  The volume (`$D418`) cannot be
restored: the SID is write-only; CSE's only volume write is
`io_blip`'s 10 on refused input (§ Ideas).  The list DMA needs nothing:
a job stalls the CPU to its end, so none is in flight at a break;
`$D701 $D702 $D705` are clobbered and write-only (documented).  The
audio DMA plays on at the prompt (§ Ideas: pause it; `$D711` is
readable, so a true round trip).

**Test gaps found by the review** (also § Pre-release › Test gaps): the c64
zero-page round trip and NMI sweep (U1, U2); a program with its own
`INMI` (U3); a break with block 6 mapped (U4); on hardware no NMI path
at all; ~~**an NMI while CBDOS has block 0 mapped to bank 1** (a disk
call, CSE's or a program's): the vector fetch reads `1.0318` and the
stub at `1.1FA1` — unverified, a Tier X probe (RUN/STOP+RESTORE during
`l` in xmega65) settles whether it is fatal or the KERNAL's entry
guards it; document the answer in § 5.4 and disk.md.~~  Probed
2026-11-28 (V10(c)): `s`, `$` and `l` never switch the map, both ROMs;
§ 5.5, disk.md.

### Phase V — the border's second review (both platforms; operator, 2026-11-28)

The re-review after Phase U ("Consistent?  Correct?  Complete?" — one
lead trace, three unanchored reviewers: c64 border, m65 border,
doc-vs-code, every finding reproduced on C64Emu / M65Emu or read in the
live source; [CDD Log](cdd_log.md), *The border re-reviewed*) found
Phase U's own work consistent and correct, and the border **not
complete**: holes older than Phase U that the first review did not
look at — the C64's banking at a break, the resume's interrupt state,
the KERNAL's vectors beyond the interrupt ones, the m65 break entry
without a hold.  The operator: write the programme; the shapes below
are the lead's recommendations, each a Step-2 decision.  **Written so
that a fresh session can execute it**; run it as Phase U was (§ Phase
U, *How to run it*): one CDD cycle and one commit an item, the suite
(< 60 s; it is at ~53 s, so a new test must be cheap), Tier X when
the m65 PRG changes, `audit_doc.py` clean.  Sizes at the start: 6510
20 376 B (block 80, limit 20 480), 6502 20 108 B (block 79, limit
20 224), m65 29 864 B (block 117, limit 29 952; the base page has 3
free bytes, the stub `0.1FA1–0.1FFF` is full).  Order: V1, V2 first
(c64, each a crash a common program idiom provokes); V3 (m65, a
crash RUN/STOP+RESTORE provokes); V4 (both; the operator's decision);
V5–V9 small; V10 the probes; V11 the docs.  Review agents in this
project run on Opus (`model: "opus"`): Fable 5.1's filter stops the
interrupt-handler vocabulary.

- [x] ~~**V1 — the border's code out from under BASIC ROM (c64).**~~
  **Done 2026-11-28.**  `BORDER` leads the runtime (`$8C00–$8DF6`,
  503 B on the 6510) through platform.inc's `SEG_BORDER` (CODE on
  m65); main.s asserts `__BORDER_RUN__ + __BORDER_SIZE__ <= $A000`.
  Step 2 found the plan's "0 B, placement" hid one consequence: the
  runtime's anchor `__CODE_RUN__` (BUF_END, `cse_start`, the loader's
  copy, compute_layout.py, the test stubs' `-D`) is the *first*
  segment's run address and moved with it → `__BORDER_RUN__`
  everywhere it meant the runtime start; the trial cfg's page `align`
  moved to BORDER.  **Measured:** 6510 20 376 B, 6502 20 108 B, m65
  29 864 B — all unchanged (0 B, as estimated).  Tests:
  test_kernel_transition.py `TestBasicRomBankedIn` (3; all failed
  before: a runaway into ROM), test_platform_audit.py
  `test_c64_border_code_lies_below_basic_rom` (both builds; failed
  before at `$A9BE`–`$AA2E`).
  The item as planned:
  *Finding (severe, reproduced):* `CODE` runs at `$8C00–$C7D1`, so
  `save_userland_state` (`$A9BE`; `take_break` is the same label),
  `brk_stub` (`$AA2E`), `_rtu_body` (`$A9F8`) and `restore_userland_zp`'s
  tail lie under BASIC ROM.  A program with `$01` = `$37` — the C64's
  stock value, and the `lda #$37 / sta $01 / rts` idiom — cannot
  break, exit cleanly or be resumed: the BRK path fetches ROM at
  `$A9BE` (session lost, `dbg_reason` 0), the top-level `rts` lands in
  ROM at `$AA2E` and runs away (PC `$0000`), RUN/STOP+RESTORE the
  same.  [userland_contract.md](userland_contract.md) § 3 / § 5.3
  forbid nothing about LORAM/HIRAM.  *Desired state:* every routine
  that executes while the user's `$01` is live — from a handler's
  vector entry to `restore_kernel_zp`'s return, from
  `restore_userland_zp`'s port write to `PLAT_TO_USER`'s `rti`,
  `brk_stub`, `cse_brk_handler_early` and `bank_out_stub` — lies
  below `$A000`, and the linker asserts it.  *DDD:* a segment `BORDER`
  listed before `CODE` in c64_cse.cfg.in (`run = RUNTIME`, so it lands
  at `RUNTIME`'s start, `$8C00`, 5 KB below `$A000`; `define = yes`
  for `__BORDER_LAST__`); main.s, debugger.s and mem.s put the listed
  routines in it (`.segment "BORDER"` … `.segment "CODE"`; a routine
  with cheap `@` labels moves whole); `.assert __BORDER_LAST__ <=
  $A000` in main.s; the m65 build ignores the segment (its cfg maps
  `BORDER` onto `CODE`'s area, or the sources put it under
  `.ifdef PLATFORM_C64`).  Docs: build_system.md (the segment table,
  the c64 cfg), memory_design.md § Memory Map — Runtime,
  userland_contract.md § 5.3 (a program may bank BASIC in; the border
  does not care), main.md / debugger.md / mem.md (the segment of each
  routine), platform_layer.md § User transitions.  *TDD:*
  test_kernel_transition.py — the three programs above (`$37` then
  `rts`; then `brk`; then `jmp *` with RUN/STOP+RESTORE): a clean
  `; rts`, a `DBG_BRK`, a `DBG_NMI`, and `c` after each break runs the
  program on; a unit test reads the map and asserts every listed
  symbol below `$A000` (so a later move of code is caught).  Both
  C64 builds (the 6502's addresses differ).  **Cost (estimated):**
  0 B (placement); the map changes.

- [x] ~~**V2 — the resume runs with interrupts off (c64).**~~
  **Done 2026-11-28.**  `sei` first in `_rtu_body` (c64; the m65's
  pre-hold stretch runs the KERNAL's own IRQ, swapped in S6).
  **Measured:** 6510 20 376 → 20 377 B, 6502 20 108 → 20 109 B (+1,
  as estimated); m65 unchanged.  Test: test_kernel_transition.py
  `test_an_irq_during_a_resume_waits_for_the_program` (reached
  `cse_recover` before).
  The item as planned:
  *Finding (severe, reproduced):* `_rtu_body` is reached from
  `main_loop` with I clear (`main_loop_top`'s `cli`) and sets I
  nowhere; an IRQ after `patch_all` goes through `$FF48` to the
  program's own `$0314` handler (the c64 leaves it installed) with
  `in_userland` = `$40`; if that handler hits a breakpoint the BRK is
  taken as a kernel fault (`bit`/`bmi`, U2) and `cse_recover` runs on
  the user's zero page once the swap has run: `warm_guard` (`$0F`)
  read from the user's byte — nonzero → `PLAT_COLD_START` (the KERNAL
  cold start), zero → `hw_reinit_body` / `refresh_body` on the user's
  cells (the editor's `buf_base` became `$0000`).  The swap window is
  a few thousand cycles of a 17 000-cycle jiffy, so a breakpoint
  inside an IRQ handler hits it often.  *Desired state:* no interrupt
  reaches user code during a resume; the program's I comes from
  `reg_p` at the `rti`.  *DDD:* `sei` as `_rtu_body`'s first
  instruction (the step chain enters with I set already; the m65 path
  is covered by its hold and may share the byte or `.ifdef` it).
  Docs: debugger.md § restore_userland_state (step 1),
  userland_contract.md § 1 (a transition runs with interrupts off),
  main.md § NMI dispatch (a BRK in a transition is CSE's own fault —
  now true).  *TDD:* test_kernel_transition.py — a program installs
  `$0314` → its handler, `b` on the handler, `c`, the jiffy IRQ
  enabled (`enable_jiffy_clock`) or `schedule_irq` right after
  `restore_userland_zp`: the break is a `DBG_BRK` at the handler
  (not `cse_recover`), CSE's ZP intact (fails today: cold start /
  `buf_base` 0).  **Cost (estimated):** 6510 and 6502 +1 B.

- [x] ~~**V3 — a hold across the break entry (m65).**~~
  **Done 2026-11-28.**  The operator's Step-2 decisions: the hold
  alone — no transit mark in the stub (the ~20-instruction capture
  before its first `MAP` is § 5.4's documented limit, with a reopen
  condition) — and the tail left to V5.  Step 4 corrected the lead's
  framing of the second: a `MAP` hold does not drop the NMI, it
  delivers it at the `EOM`, into the handler's tail; with the m65 flag
  0 there the delivered NMI refreshed and abandoned the break, so the
  m65 got the c64's `$40` state after all (both handlers store it,
  `handler_finalize` clears it, `cse_nmi_handler` returns a `$40` NMI
  through `stub_back`), which makes the held NMI harmless and the
  break resumable.  `EOM` left `stub_cold`; `bank_state_swap` has it
  after the display's capture and before `KCALL SYSFLAGS`; `_main`
  and `main_loop_top` end the cold and kernel-mode holds.  `IU_TRANSIT`
  is both platforms'.  **Measured:** m65 29 864 → 29 875 B (+11
  against ~+8: the `$40` return path's `bvs` + `jmp stub_back`), block
  117; the stub −1 B (bound unchanged); C64 unchanged.  Tests:
  test_m65_debugger.py `test_an_nmi_anywhere_in_the_break_entry_is_resumable`
  (the KERNAL's entry, the held stretch and the tail to the flag's
  clear, strided; hung at step 1 before) and
  `test_a_programs_nmi_handler_is_not_reached_during_a_break` (CSE
  lost at step 55 before); together 0.6 s.
  The item as planned:
  *Finding (severe, reproduced):* the exit has a `MAP` hold and an
  NMI sweep; the entry has neither.  From `stub_cold`'s `EOM` (step
  ~50 after the program's BRK) to `bank_state_swap`'s end (~110) the
  program's `INMI`, `IIRQ`, map record, `$D030` and `$D070` are live
  under the CSE map with `in_userland` = 0: RUN/STOP+RESTORE at steps
  66–110 takes `cse_refresh` with the program's `$D030` = 0 live (the
  interface ROM reads as RAM) and the record half swapped — CSE hangs;
  at 38–60 (the stub after its port write, before the flag clears) it
  resumes with the port and map lost (`$34` became `$85`, `$4000` read
  CSE's byte); at 34 a hang.  RESTORE alone in the ~45 instructions
  before `INMI`'s store (`stub_cold+18` to `@vec+9`) runs a program's
  chaining NMI handler under the CSE map (its `lda $3000` read CSE's
  `3.3000`), contradicting § 5.4's "reached only while it runs"; a
  CIA2-NMI sample player at 8 kHz meets it about once in 25 breaks.
  In a long `t N` chain the break path is where the time goes.
  *Desired state:* from the stub's `MAP` to the end of the bank
  state's capture no interrupt is taken, and an NMI in the stub before
  its `MAP` returns through `stub_back` as RESTORE alone does; `m`,
  `c` after a break are never on a half-captured state.  *DDD:* (1)
  `stub_cold`'s `EOM` stays for the cold start and the kernel-mode
  paths but not the userland break path — the stub's two entries set a
  transit mark (as the c64's `$40`) before the `MAP` and the handler
  clears it after `bank_state_swap`, and the `EOM` moves to
  `bank_state_swap` after its vectors, record and `$D030` (before
  `KCALL SYSFLAGS`: a KERNAL `NOP` would end the hold; nothing on the
  path before executes `$EA` — checked 2026-11-28), with an `EOM` in
  `_main` and at `main_loop_top` for the paths that end the hold
  nowhere else (`cse_recover`, `cse_refresh`, the `;!stk 0` / `;!map`
  ends); (2) the stub reads `in_userland` with `bit` / `bpl`: the
  mark must keep bit 7 clear for the kernel-mode test and be visible
  to `stub_nmi` for the return — a `$40` in `in_userland` tested with
  `bvs stub_back` after `SCANSTOPKEY` (+2 B stub) and the handler's
  `bit`/`bmi` already takes `$40` as a fault; (3) the stub is full:
  `STUB_BASE` `$1FA1` → `$1F9F` with V7's two freed bytes paying for
  it (the base page then has 3 free again), or `$1F9E` without;
  m65_cse.cfg, platform.inc, mem.s's assert, harness.py, the
  free-bytes guard and the five docs that give the bounds (U4's
  list).  Docs: userland_contract.md § 1 On m65 and § 5.4 (an NMI
  during a break's capture is deferred to its end or ignored; a
  program's NMI handler is reached only while it runs — now true),
  platform_layer.md § User transitions (the entry hold beside the exit
  hold), mem.md § stub_brk / stub_nmi, main.md § cse_brk_handler /
  § NMI dispatch (the m65's three flag states), debugger.md
  § save_userland_state (the `EOM`), memory_design.md § Cost.  *TDD:*
  test_m65_debugger.py — the entry-side twin of
  `test_an_nmi_anywhere_in_the_transition_is_resumable`: an NMI (STOP
  held) at each step from the program's BRK to `handler_finalize`,
  then `c` to `; rts` with the port, map and `$4000` the program's
  (fails today at 34–110); a program owning a chaining `INMI` with
  RESTORE alone at each step before the vectors' store: the handler
  runs under the program's map or not at all (fails today at 50–97).
  Stride both as U2's sweep.  **Cost (estimated):** m65 ~+8 B (stub
  +2, bank_state_swap +1, `_main` +1, main_loop_top +1, the handler's
  clear +3), block 117; the stub's bound −2 or −3; C64 unchanged.

- [x] ~~**V4 — the KERNAL's other vectors across a break (both; the
  operator decides swap or forbid).**~~  **Done 2026-11-28, option
  B.**  The operator: "CSE is voluntarily KERNAL compliant and expects
  this of the userland as well, but it cannot defend against a program
  rewriting the NMI vector instead of simply hooking it.  So if the
  userland decides to do incompliant things, it must ensure that CSE
  can still do its job."  userland_contract.md § 5 opens with *The
  compliance principle* (hook, don't rewrite; a rewritten vector's
  target must work under CSE's banking and base page or be restored
  before a break; CSE cannot detect the case), § 2 Untouched names the
  vectors, § 5.2 the c64 `IIRQ` handler at the prompt (V9), § 5.4 the
  m65 table, § 7 rule 5; README § Your program's rules;
  platform_layer.md's Constants row.  0 B.
  The item as planned:  *Finding (severe, reproduced
  on m65; the same mechanism on c64):* CSE swaps `$0314–$0319` on m65
  and nothing on c64, and calls the KERNAL through the rest of the
  table: `CHROUT` (`$FFD2` → `jmp ($0326)`, `IBSOUT`) from
  `vic_reset`, `screen_mode_set` and cse_io's colour and geometry code
  (screen.s:648, 650, 735; cse_io.s:103, 105), `GETIN` (`$0330`),
  `SCRORG`.  A program that redirects one — a custom output routine,
  the commonest reason to touch the table — sends CSE into the
  program's address at the break: on m65 (probe) six entries into
  `$3100` under the CSE map during one break, i.e. CSE's own bytes
  there.  The contract's § 2 and § 5 are silent on every vector but
  the three interrupt ones; § 5.2's "`$0314` is the program's" and
  the c64 reviewer's probe (a handler doing `inc $45` changed CSE's
  live `$45` at the prompt) show the c64's `IIRQ` has the same
  exposure CSE closed on m65 in S6.  *Desired state, option A
  (recommended):* the whole table is the program's while it runs and
  the cold start's while CSE runs — m65 56 bytes (`um_vec` 56,
  `vec_buf` already holds CSE's table; `bank_state_swap` and
  `PLAT_TO_USER` loop over 56, the record in its own 4-loop;
  `swap_image`'s `0.0314` run 56), c64 `$0314–$0333` (32 bytes:
  `um_vec` 32 in debugger.s's BSS, the cold start's table captured
  at `setup_interrupts` after `RESTOR` — `vec_buf` 32 in c64 BSS — and
  swapped in `save_userland_state`'s tail and `_rtu_body` before the
  swap, both with the kernel's ZP live; `IIRQ` with it, which closes
  the `$45` probe).  *Option B:* forbid it — § 2 Clobbered / § 5
  gain "the KERNAL's other vectors must be the defaults at a break",
  `post_run_cleanup` cannot warn (CSE is already lost).  Docs (A):
  userland_contract.md § 2 (Preserved: the vector table), § 5.1,
  § 5.2 (the c64's `IIRQ` swapped too), § 5.4; platform_layer.md
  § Vectors and § User transitions; main.md § setup_interrupts (c64
  `vec_buf`); debugger.md (`um_vec`, the loops, swap_image's run,
  BSS 11 → 43 c64, 26 → 76 m65); repl.md *The swapped cells*
  (`0314–034B` m65, `0314–0333` c64); zp.md (c64 `vec_buf`).  *TDD:*
  both platforms — a program redirects `IBSOUT` to its own routine
  and breaks: CSE's prompt row draws, the program's vector is in its
  copy, `c` gives it back and the program's `CHROUT` goes to its
  routine (m65 fails today in CSE's code; c64 to reproduce first);
  c64 — the `inc $45` IRQ handler at the prompt leaves CSE's `$45`
  alone; the m65 swapped-cells table gains `$031A–$034B`.  **Cost
  (estimated, A):** c64 ~+45 B each build (two 32-byte loops ~20 B,
  `setup_interrupts`' capture ~12 B, BSS +64), inside their blocks;
  m65 ~+6 B code, BSS +50.  (B): 0 B.

- [x] ~~**V5 — the break's tail is a transition (both; was c64).**~~
  **Done 2026-11-28.**  `handler_finalize` clears the flag after
  `unpatch_all` and the hygiene, at its `txs`; `unpatch_all` writes the
  byte before clearing the slot's flag.  On m65 the kernel-mode paths
  through the stub (the fault, the refresh, the ignored `$40` NMI) now
  end the stub's hold with their own `EOM` before going on into CSE's
  code — `main_loop_top`'s was too late: a `KCALL` thunk loops without
  a `NOP` and hung under the hold (V3's placement, found by this
  item's sweep).  Test fixtures that stopped at
  `hygiene_after_userland` after a break left the flag `$40`
  (`_broken_program` now runs to `main_loop_top`).  **Measured:** 6510
  20 377 → 20 380 B, 6502 20 109 → 20 112 B (+3, as estimated); m65
  29 875 → 29 880 B (+5: the reload +3, the `EOM`s +3, `main_loop_top`'s
  −1).  Tests: test_kernel_transition.py
  `TestNmiDuringATransition.test_on_the_breaks_tail` (the byte was
  `$00` at step 2 before); the m65 entry sweep extended to the flag's
  clear.
  V3 gave the m65 the `$40` state too, so this item is both
  platforms': `handler_finalize`'s clear moves to its `txs` on both
  (the m65 twin V3 deferred here), and `unpatch_all`'s order is
  shared code.  *Finding
  (moderate, reproduced):* `handler_finalize` clears `in_userland`
  before `unpatch_all` and the hygiene; a kernel NMI there takes
  `cse_refresh` with the breakpoints still patched (`m` shows `00`
  at them until the next break), and `unpatch_all` clears `PATCHED`
  before it writes the saved byte back, so an NMI between the two
  (steps 72–77 of the sweep) leaves `$00` in the program for good —
  the next `patch_all` saves `$00` as the original.  `end_debug_body`'s
  `unpatch_all` at the prompt has the one-instruction window too.
  *Desired state:* the transition ends at `handler_finalize`'s `txs`;
  `unpatch_all` never leaves a slot unpatched with its byte unwritten.
  *DDD:* move the `lda #0 / sta in_userland` to just before `ldx
  reg_sp`; in `unpatch_all` write the byte, then clear the flag (one
  more `lda bp_table+BP_FLAGS,x`).  Docs: main.md § BRK dispatch,
  userland_contract.md § 1 ("to `handler_finalize`" → "to its `txs`"),
  breakpoints.md § unpatch_all, zp.md's flag table.  *TDD:* extend
  `TestNmiDuringATransition.test_on_the_break_path` to `main_loop_top`
  (the sweep's end), its oracle: the breakpoint's byte is the
  program's after the break and after `c`.  **Cost (estimated):** 6510
  and 6502 +3 B (the reload); m65 +3 B (shares `unpatch_all`).

- [x] ~~**V6 — the cooldown after an NMI that ends the session (m65).**~~
  **Done 2026-11-28.**  `inc stop_cooldown` after `end_debug_body` in
  the end path.  **Measured:** m65 29 880 → 29 883 B (+3, as
  estimated).  Test: test_m65_debugger.py
  `test_an_nmi_that_ends_the_session_arms_the_stop_cooldown` (0 before);
  the symptom (the held STOP opening the editor) is not automatable —
  xemu's monitor cannot hold a matrix key, and M65Emu does not scan
  the keyboard — so it rests on `main_loop`'s code (main.md § Keyboard).
  The item as planned:
  *Finding (moderate; the mechanism confirmed, the symptom needs Tier
  X — M65Emu does not scan the keyboard):* `take_break`'s end path
  (`;!stk 0`, `;!map`) runs `end_debug_body` (which zeroes
  `dbg_reason` and `stop_cooldown`) before the hygiene, and `DBG_NMI`
  is never stored on that path, so the hygiene's cooldown test cannot
  fire: RUN/STOP+RESTORE from a 16-bit stack or under a map hiding
  the I/O ends the session and `main_loop` then reads the still-held
  STOP as a fresh press → `enter_editor`.  *DDD:* `inc stop_cooldown`
  after `end_debug_body` in the end path (it is 0 there; harmless
  after a BRK-caused end: the cooldown clears when STOP reads up).
  Docs: main.md § cse_brk_handler (the end path), repl.md
  § hygiene_after_userland.  *TDD:* Tier X test_m65_break.py:
  RUN/STOP+RESTORE on a program with `SPH` = `$17`, the key held
  across the `;!stk 0`: the state stays `ST_REPL`.  **Cost:** m65
  +3 B.

- [x] ~~**V7 — the base page's hole and the stale map after an aborted
  break (m65).**~~  **Done 2026-11-28.**  (a) zp.s's `$3F–$40` hole is
  c64-only: the m65 base page's `__ZP_LAST__` `$9E` → `$9C`, 5 bytes
  free below the stub (the guard test says 5).  (b) `take_break`'s end
  path calls `seed_bank_state` (which swaps first): after `;!stk 0` /
  `;!map` the saved bank state is the premise's.  **Measured:** m65
  29 883 B, unchanged (0 B, as estimated); base page −2.  Test: the
  `;!map` test reads `m 8000` as the program's bytes (CSE's `3.8000`
  before); `test_m65_base_page_has_5_free_bytes`.
  The item as planned:  (a) zp.s's `.res 2` after `_st_heap` (the C64's
  `$3F–$40`) is outside `.ifdef PLATFORM_C64`, so the m65 base page
  has a 2-byte hole at `$63–$64` and zp.md's "No holes" is false:
  wrap it, 2 bytes freed (V3 spends them).  (b) After `;!map` /
  `;!stk 0` the aborted capture stays as "the program's map"
  (`um_map` `E0 00 53 00 00 00`): `m 8000` showed CSE's `3.8000`,
  `m d020` `3.D020`, `r` `mh:5300`, until the next `j` (reproduced);
  a stale non-zero megabyte would let a poke reach the Attic.  *DDD:*
  `jsr seed_bank_state` in place of `jsr bank_state_swap` in the end
  path (it calls the swap first; same size): the bank state after an
  aborted break is the premise's.  Docs: zp.md (the hole, the bound),
  userland_contract.md § 4 and main.md § cse_brk_handler (the aborted
  capture: now the premise's, not "kept"), debugger.md § Cold preview
  (the seed runs for every fresh start, not for a flat address only —
  the reviewer's doc nit).  *TDD:* `m` after `;!map` shows the
  program's `$8000` (fails today).  **Cost:** 0 B; base page −2.

- [x] ~~**V8 — a write to a swapped cell's live copy (m65).**~~
  **Done 2026-11-28** (the operator: "route writes like reads to the
  copy").  `swap_image` matches the translated address — bank,
  megabyte, offset — instead of the lens kind, so a `MAP`ped alias of a
  swapped cell reaches the program's copy for `m`'s reads and edits
  alike; a flat address stays the live cell for both (a flat poke into
  CSE's live vector is the user's own doing, as any live poke is).
  **Measured:** m65 29 883 → 29 894 B (+11: two compares for one, 6 B,
  and the `si_mb` table, 5 B; the lead first wrote +6); C64 unchanged.  Test: test_m65_debugger.py
  `test_a_mapped_alias_of_a_swapped_cell_reaches_the_copy` (the alias
  read CSE's live `63 fa` before).
  The item as planned:
  *Finding (minor, reproduced):* `m 0.0314 00 00` (a flat address, or
  a `MAP`ped alias) is accepted — the banks guard covers 2–3 only —
  and CSE is lost at the next IRQ.  *DDD (the operator):* refuse the
  swapped cells' live addresses in `cur_write_ok` (`0.0314–0319`,
  `0.011C–011F`, `FFD.3020/21/30/70`; ~+20 B), or make `swap_image`
  match the translated flat address under `LENS_MAPPED` too so an
  alias reaches the copy, and document the write.  Docs: repl.md
  *The swapped cells* and § A write is refused, userland_contract.md
  § 2 On m65.  *TDD:* the flat write answers `;?range` (or lands in
  the copy).

- [x] ~~**V9 — the c64's `IIRQ` at the prompt**~~ **done 2026-11-28 with
  V4(B)** (userland_contract.md § 5.2, README): was V4(A)'s; under V4(B)
  it is its own item: a program's `$0314` handler runs on CSE's zero
  page at the prompt (reproduced, `inc $45`), so § 5.1 / § 5.2 must
  say a handler left installed across a break must not use `$00–$7F`
  and should restore `$0314` before the program ends.  Docs only
  under (B).

- [x] ~~**V10 — two probes before any code**~~ (Tier X, xmega65; the
  recordings decide).  **Done 2026-11-28.**  (a) needs no probe: the
  upper half's blocks 6 and 7 share one offset and one megabyte, so a
  map with block 6 on the I/O has no KERNAL at `$E000` and cannot take
  an interrupt (§ 5.4 says so).  (b) reproduced in M65Emu (ten bytes of
  CSE at `3.40EE–3.40F7`) and fixed: `stub_x` carries the stub's index,
  the handlers test `SPH` before their `jsr`; `take_break`'s row
  selection is a `jmp` (the `.byte $2C` skip's assert fired on a layout
  shift); m65 29 894 → 29 908 B (+14), the stub `0.1FA0`, 3 base-page
  bytes free; the M65Emu harness's `install_prg` follows (A = `$1F`,
  `stub_x` = 4, no stack byte).  (c) xmega65 (920421): a 12 KB `l` from
  the D81 never reached `3.F2C2` nor left the CSE map (570 samples),
  `1.0318` = 0 — recorded in § 5.5 and disk.md; `s`, `$`, 920413 not
  probed.
  The item as planned: (a) **a false `;!map`:** a program that `MAP`s
  block 6 onto the I/O itself (`FFD.3000`, megabyte `$FF`) may let the
  trap run and still leave block 6's bit set in `um_map + 2`; if so,
  the stub also presets `um_map + 5` = 0 (+5 B stub — V3's bound again)
  and `take_break` accepts bit 6 when `um_map + 5` = `$FF` (a miss
  leaves 0), ~+6 B; M65Emu does not model the I/O through `MAP`.  (b)
  **a break with the stack in `$2000–$BFFF`** (E = 0): the KERNAL's
  frame lands in the program's RAM under its map, but the stub's
  `txa / pha` and the handler's `jsr take_break` write three bytes
  into CSE's bank 3 under the CSE map before `;!stk 0` — § 4 says
  such a break "cannot be taken at all"; it is taken and corrupts
  first.  Reproduce in M65Emu (likely), then: `jsr take_break` → the
  SPH test before any push (`tsy / dey / bne` in the handler, before
  the `jsr`), the stub's `pha` kept (1 byte of CSE at the program's
  SP: document), or document both.  Also from the first review: the
  CBDOS NMI probe (§ Pre-release › Test gaps).

- [x] ~~**V11 — the docs the audit found**~~ (0 B, one commit; each
  verified against the live text 2026-11-28).  **Done 2026-11-28**; the
  warm-start table's m65 `SYSFLAGS` row has its test
  (`test_warm_start_reset_table_m65_rows` dirties and reads it).  The
  items: zp.md § The m65 base
  page says `um_d030` is written by the stub (it is `bank_state_swap`'s,
  with base-page addressing) and lists the BSS bank state without
  `um_vec` and `um_vic`; main.md's warm-start reset table lacks the
  m65 `SYSFLAGS` row 95b9746 introduced (and
  `test_warm_start_reset_table_m65_rows` does not dirty it: add
  both); platform_layer.md § User transitions' m65 row and
  platform.inc's `PLAT_TO_USER` header put `E` before the pushes (the
  code: after); debugger.s's `save_userland_state` header counts the
  frame from SP+1 while the body counts from SP+3 (one convention);
  memory_design.md § Stack contract invariant 4 and zp.s:244 give the
  `$80 / 0` convention without `$40`; strings.md's main-group line
  omits `str_stk_0` / `str_map_warn`; repl.s:5942 "31 B on c64" (36,
  cdd_log 2026-11-26); debugger.s's `dbg_init` header "reg_sp = $FF"
  (`STACK_TOP`); main.s:14 "vectors never change" (m65 swaps them);
  design_cse_as_kernel.md § 3's bank state (map, port, `$D030` only);
  mem.md's stub diagram omits the marker; glossary *brk_stub* (m65:
  mem.s), *in_userland* (also the BRK handler and the stub), *NMI*
  (the c64 transition); main.md § NMI dispatch "`_rtu_body`'s last
  instruction" is c64-only; debugger.md Depends-on omits `lens_ptr`,
  `lens_kind`; userland_contract.md § 5.1: a chaining NMI handler must
  not use `$00–$7F` (CSE's zero page is live at the prompt; V9).

**Test gaps found by the re-review** (also § Pre-release › Test gaps): ~~BASIC
ROM mapped in by the program (V1); an IRQ during a c64 transition —
`Session` never enables the jiffy clock (V2); the m65 break entry's
NMI sweep and a program-owned `INMI` at a break (V3); any KERNAL
vector but the interrupt ones (V4: decided, the program's
responsibility — no test); `handler_finalize`'s tail (V5);~~ (closed
with their items, 2026-11-28) `r`, `t` after `;!stk 0` / `;!map` (V7:
only `m` is tested); ~~a write through a flat address or an alias to a
swapped cell (V8)~~; c64 BRK and NMI with the
KERNAL out and a non-default DDR, and the full register / P / port
round trip — they pass (the c64 reviewer's probe) but no test pins
them; a step chain under a non-premise bank state; the stub's `;!map`
stores landing in the program's RAM.

### Code review 2 — the milestone gate (operator, 2026-11-29)

The v1.1 milestone's Code Review round (§ Next), triggered by `make
size-trend` against the 2026-11-26 baseline: m65 28 346 → 30 147 B
(+6.4 %) — screen +523 B (+97 %), hilite +332 (new), help +204
(+49 %), debugger +182 (+21 %), main +135 (+12 %); the C64 builds −8 B.
Scope: those five modules (README § CDD Code Review, Trigger), the
lenses of optimization.md Part I; behaviour byte for byte.  The survey
(three read-only agents, 2026-11-29) measured A and B in scratch trees
with the m65 tests green; C was estimated from listings.  **Done
2026-11-29** (operator, "Go, all rounds"; c85fb21..5c92dec, 26 review
commits, the budgets and the baseline): three worktree agents, one a
round, each commit landed alone on `dev` with the block check, every
commit clean-built and checked in a scratch tree, the suite (1 501,
58.7 s), Tier X (41) and the audits at the close.  Measured, by round
(PRG bytes, 6510 / 6502 / m65):

  | Round | 6510 | 6502 | m65 |
  |---|---|---|---|
  | B hilite.s / help.s (8 commits) | 0 | 0 | −199 |
  | A screen.s, with main.s's aliases (10) | −14 | −14 | −184 |
  | C debugger.s / main.s (8) | −141 | −146 | −195 |
  | **Total** | **−155** | **−160** | **−578** |

  PRGs 6510 20 347 → 20 192 B, 6502 20 079 → 19 919 B, m65 30 147 →
  29 569 B (the survey's estimate −154 / −157 / −500); budgets 80 →
  79, 79 → 78, 118 → 116 blocks (d673728).  Both C64 builds won a
  runtime page the survey did not foresee — C's ZP exchange and
  `step_save` took 129 B of BSS — so BORDER's run address moved `$8C00`
  → `$8D00`, the workspace 33 792 → 34 048 B, the floor raised with it.
  Behaviour kept byte for byte: A's differential run of the DMA job
  lists (572 screen states, 320 jobs, identical after every commit),
  C's of the step targets (71 680 cases: targets and slots identical;
  only the unread P flags differ), the hilite and help tests, and the
  screenshots of 2026-11-29 still match.  Cycles: a step is slower
  (+37 instructions m65, +7–10 C64, the table dispatch), the m65
  scrolling newline +23 instructions (`scroll_up`'s `rows_from` on
  `_io_row_x`; a newline that does not scroll +1), `hl_row`'s
  letters and `_hl_paint` faster; a C64 transition ~600 cycles
  shorter.  The deepest line 188 → 190 B (m65); the break path's
  measured depth 36 → 38 B (C64, test_kernel_transition.py
  `TestKernelStackBudget`) and 32 → 34 B (m65, test_m65_repl.py
  `test_break_path_stays_within_64_bytes`), against a 64-byte budget.  The
  survey's items as they landed:

- [x] **Round A — screen.s, the colour plumbing** (surveyed 6510 −14,
  6502 −14, m65 −164 B; landed −14 / −14 / −184, 577a4b3..e3a75f6 and
  366157b for item 9's main.s aliases, after C).
  (1) `rows_from` takes the row address and bank from cse_io's
  `_io_row_x` (−20 m65); (2) one `fill_col_from` and `_col_dst` for the
  colour fills and destinations — `colour_fill`, `scroll_up`'s new-row
  fill (39 → 8 B), `strip_copy`'s offsets, `_scr_copy` for the inline
  copy calls (−82 m65); (3) `row_copy`'s source from `_io_row_x` (−3);
  (4) the palette's grey loop: its "none fits" fallback is unreachable
  (one of three greys always fits), `gclash` inlined (−23); (5) the
  background's bit loop (−5; landed as a `rol` loop — opcode_lookup's
  `_bit_tab` is not exported, corrected by the Maintenance pass);
  (6) the `@usr` loop by `bmi` and `eor #$50` (−4); (7) the four save
  entries share one load block, direction in C (−6); (8) m65
  `kernal_screen_reset` as four `KCALL`s, `ksr_seq` gone (−3); (9) one
  `cursor_row` tail for `newline`, `reset_screen` and main.s's
  `splash_row` (−13/−14); (10) `vic_reset`'s tail is main.s's m65
  `set_charset` (−5); (11) c64 `theme_init` in the m65 shape (−1 c64).
  Optional, each with a harness change: (12) the DMA header's constant
  bytes written once by `theme_init` (−10 m65, −18 cycles a job; the
  M65Emu fixture must call `theme_init`); (13) `colour_fill` without an
  argument (−3; an internal interface, two tests pass A).  Clobber
  lists grow by `_io_scr` / `_io_col` (every reader re-derives them —
  checked).  (14) m65 `scr_src`: four dead base-page bytes, gated to
  the C64 (0 B of program).
- [x] **Round B — hilite.s and help.s** (surveyed m65 −159 B; landed
  −199, c85fb21..e244474; hilite 332 → 275, help 619 → 477).  (1) help's colours built in a 40-byte
  BSS row `help_col` by `colour_row`, written with the screen codes in
  one `put_row` pass — the four span painters `hl_plain`/`hl_keyword`/
  `hl_symbol`/`hl_number` and `help_tok`/`help_lim` go (−62 help, −28
  hilite; BSS +36); (2) `help_draw` keeps the row in X (`help_r` gone,
  −7/−11); (3) HOME re-enters the start-up code (−7); (4) `help_max`
  in one subtraction (−9); (5) the bars' corners in the label data,
  `bar_more` on `bar`'s loop (−12); (6) small exits (−3, an `.assert
  HELP_LINES + 2 < 128`); (7)–(10) hl_row: `sty hl_beg` hoisted (−3),
  `_hl_get` = peek with the limit check (−10), `_hl_paint` restores X
  (−8, +4 cycles a token), `_hl_letter` by `and #$BF` (−6, 4–6 cycles
  fewer a letter on the editor's hot path).
- [x] **Round C — debugger.s and main.s** (estimated 6510 −140,
  6502 −143, m65 −177 B; landed −141 / −146 / −195, 757aac4..5992d27).  (1) C64: one ZP
  exchange for the four copy loops (`save_userland_zp` … always called
  in pairs); `kernel_zp_buf` (128 B BSS) gone; ~600 cycles less a
  transition (−47 c64) — test_mem.py pins the four internal procs:
  retire them with their tests (test-only surface); (2) m65
  `step_next_pc`: a 12-opcode table and one JSR-family body (−74 m65,
  ~85 cycles a step); (3) `main_loop` as a called iteration, the
  `jsr X / jmp main_loop` pairs as `jmp X` (−25/−25/−27) — the key
  handlers run 2 B deeper: TestKernelStackBudget measures it first;
  (4) the BRK fixup chain (−9); (5) `dbg_bp_hit := $FF` once (−5);
  (6) `dbg_bp_find`'s miss return reused (−3); (7) branches for jumps
  (−2/−2/−6); (8) one gate entry with the mode in A,
  `return_to_userland` folded into `run_user` (−9/−9/−6; renames an
  exported symbol: docs and the audit test); (9) c64 `step_save`
  mostly dead (−6 6510, −9 6502); (10) c64 `jeq` → `beq` with the
  @rts/@rti block moved (−15 c64); (11) the step target zeroing as a
  loop (−4); (12) `save_userland_state`'s Y X A as a loop (−6, ~20
  cycles); (13) c64 `reg_p`'s bit-5 mask in `save_userland_state`
  (−6 c64); (14) `arm_step_bp` (−3/−3/−6); (15) m65 `peek_user` and
  repl.s's `lens_peek` share their far tail (−13 m65); (16) a local
  `FAR_LDA rp_ptr2` thunk in `step_next_pc` (−12 m65); (17) m65
  `esc_armed` by `lsr` (−4); (18) m65 `take_break` `.byte $2C` (−2);
  (19) stale comments (main.s: "clean exit dbg_reason = 0", the `$91`
  note, the stack-page check's place).
- **Contract loosenings: none** — every item keeps the screen, the
  colour cells, the messages, the frames and the hardware write order.
  **Interface changes inside the code**, each with its docs and tests
  in its commit: `zp_exchange` replaces the four ZP copy procs
  (`kernel_zp_buf` gone; test_mem.py's pins of the four retired with
  them); `run_user` takes the mode in A and `return_to_userland` is
  gone; `step_next_pc` by a table on m65, `step_save` gone;
  `peek_far` as the shared far tail of `peek_user` and `lens_peek`;
  `colour_fill` without an argument; `main_loop` a called iteration
  (the key handlers 2 B deeper, hence the stack budgets; the
  `Session.at_idle` harness reads the new idle shape); `_io_scr` /
  `_io_col` in the colour helpers' clobber lists; `scr_src` on the C64
  only.  main.md, debugger.md, screen.md, hilite.md, help.md, zp.md,
  mem.md, userland_contract.md and the audit test carry the new names.
- **Found in the round, fixed in it** (c85b9df): repl.s's `C` wrote
  its twelfth byte, `$FF`, past `hl_user` into `sj_opt` — the loop now
  stops at twelve.  **Found, not in the round** (filed in § Pre-release ›
  Bugs — m65): `C`'s foreground 16–31 indexes `pet_colour` past its 16 bytes.
- **Deferred, each verified against the landed tree** (cycles, not
  size, or out of scope): dasm.s's own copy of `_bit_tab` (8 B; opcode_lookup.s
  has the other, neither exports it — one export and one import); the
  `_scr_dst` unroll (+5 B for −21 instructions a DMA job); a DMA fill
  for `hl_row`'s padding (cycles on every editor row, ~+20 B); Z as
  the loop index in `_hl_paint` (needs M65Emu and the macros); the
  editor's m65 scroll as one block copy (editor scope); a round-wide
  `FAR_LDA rp_ptr2` thunk (C's local one serves `step_next_pc` only);
  `_bit_tab`'s move to cse_io.s or strings.s so dasm and screen share
  it without reaching the assembler's layer.
- **Size escape analysis** (README § Escape Analysis, *Size escapes*;
  the second instance).  (1) *Capture*: the commits above; hilite
  332 → 275 B (−17 %), help 619 → 477 (−23 %), on the C64 debugger
  −36 (−7.8 %), mem −35 (−27 %), main −55 (−4.9 %, under the line).
  hilite, help and the m65 debugger are code written since 2026-11-26:
  the trigger fired as designed, on the first Maintenance item 11 after
  it (2026-11-28).  mem.s's −27 % is not: its four ZP copy loops, always
  called in pairs, date from Phase 18 (a628e65) and the 2026-11-26
  review read mem.s (cold_enter / cold_leave) and kept them — a lens
  miss of that round, *second implementations*, not a gate miss
  (corrected by the 2026-11-29 Maintenance pass).  (2) *The lens miss*: B's bytes were
  *second implementations* (four span painters for one colour row) and
  *contract shape* (the help window's rows colour-coded in two passes);
  A's *data in place of code* (one fill helper, one destination
  address) and *dead state* (`scr_src`, the unreachable grey
  fallback); C's *dead state* (`kernel_zp_buf`, `step_save`) and
  *second implementations* (four copy loops, two gate entries, twelve
  JSR-family bodies) — every class on the ladder, none added.  (3)
  *The step miss*: Phase H and Phase S wrote their first shape under
  a feature's cost line and never carried *structural review pending*
  — the 2026-11-26 analysis's B4 line was meant for ports, not for a
  new module; amendment C8 below asks for it after a new module's
  first phase.  Recorded in the [CDD Log](cdd_log.md), 2026-11-29.

### Code review 3 — the pre-release changes (operator, 2026-11-29)

A single-scope round (README § CDD Code Review) on the source changed
since Code review 2's close (5c92dec..12c2433: the write guard, the
editor's capped column and find position, the m65 cursor read-back,
the pre-release bug batch) — 14 files, `make size-trend` quiet
(6510 +30, 6502 +28, m65 +42 B against the 5c92dec baseline).  The
pressure: the 6510 is 2 B under its 79 blocks.  Surveyed read-only,
each item checked against the live body; behaviour byte for byte,
**no contract loosening**.  **Done 2026-11-29** (operator: "Go, all
four"; 8411405, fc8671c, 12bd328, 098c236): each commit clean-built
and checked in a scratch worktree (verify.sh), the suite (1 534, ~57 s)
and the editor and m65 guard tests per item, Tier X 41 at the close.

  | Item | 6510 | 6502 | m65 | estimate |
  |---|---|---|---|---|
  | E1 the column stores | −6 | −6 | −9 | −9 (`ed_cur_col` is ZP on the C64: 2-byte stores) |
  | E2 `_find_here` | −7 | −7 | −7 | −7 |
  | E3 the copy's `_goto` | −3 | −3 | −3 | −3 |
  | E4 `far_bp_ok`'s front | 0 | 0 | −3 | −8 (the front's own test) |
  | **Total** | **−16** | **−16** | **−22** | −19 / −19 / −27 |

  PRGs 6510 20 222 → 20 206 B (18 B under 79 blocks), 6502 19 947 →
  19 931, m65 29 611 → 29 589; no block won, the budgets and the C64
  runtime floor (`$8D00`) as they were; the size baseline re-recorded.
  E2 landed as a global tail, `_find_here`, after `_to_match` (ca65
  cannot name a scope before its definition).  Cycles: LEFT, RIGHT and
  DEL inside a line +12 a key (E1), the prompt's open one `visual_col`
  walk more (E2).  The surveyed delta:

- [x] **E1 — the three column stores through `_cap_col`** (editor.s,
  resident; *second implementations*): LEFT, RIGHT and DEL inside a
  line end in `jsr visual_col · sta ed_cur_col`, `_cap_col`'s own
  first half; their column is never past `LAST_COL` (LEFT and DEL
  narrow, RIGHT is guarded), so `jsr _cap_col` does the same.  −9 B on
  every build (3 × 3), resident on the C64 (the runtime floor's
  margin); +12 cycles a key.
- [x] **E2 — the prompt's open takes `_to_match`'s tail** (editor.s,
  KCODE on the C64; *second implementations*): the open stores
  `gap_hi` in `PR_POS` with the same ten bytes `_to_match`'s `@col`
  does; a named entry there (`_to_match::here`: `PR_POS` := `gap_hi`,
  then `_cap_col`) serves both — at the open `_cap_col` recomputes the
  column the cursor already has (≤ `LAST_COL`).  −7 B every build.
- [x] **E3 — the copy's refusal shares the success path's `_goto`**
  (editor.s; *layout*): `jsr _goto · plp · bcs :+ · rts · : jmp
  _view_fix` — `_view_fix` returns C=1, the success's answer; the
  refusal skips it as now.  −3 B every build.
- [x] **E4 — `far_bp_ok` as a front of `far_write_ok`** (mem.s, m65;
  *contract shape*): the megabyte-`$FF` test only breakpoints need moves
  into `far_bp_ok`'s own head (`lda 3,x · cmp #$0F · bne · lda 2,x ·
  cmp #$F0 · bcc far_write_ok · rts`), and the carry-mode entries
  (`sec` · `.byte $24` · `clc`) and the `@hi` block go.  −8 B m65.
- **Totals:** 6510 −19, 6502 −19, m65 −27 B — 6510 20 222 → ~20 203
  (21 B under 79 blocks), no block crossed.
- **Execution:** the lead, one commit per item, no worktree agents (four
  items in two files); suite, Tier X and the C64 byte check per the
  method; the size baseline re-recorded at the close.
- **Surveyed and kept:** the m65 handlers' two depth tests (a `jsr`
  cannot share them: the check runs before any push); the emit gate's
  `pha · txa · pha` (its callers loop on X, which `far_write_ok`'s
  pointer takes); `theme_apply`'s `hl_grp` table (4 B against ~10 of
  arithmetic); `_vocal_fwd_err`'s `@p1` (4 B, no shared tail in reach).

### HOME and CLR in the REPL (operator, 2026-11-29)

HOME goes to the column after the row's address prompt (col 5 on an
`AAAA:` row; on m65 a flat `H.AAAA:` row's, the prompt found as DEL
finds it), col 0 on a row without one.  CLR (SHIFT+CLR/HOME) makes
the cursor's row an empty prompt: the prompt as `show_prompt` writes
it (the current address; on m65 with the bank prefix), the rest of
the row cleared, the cursor after the colon — one row, not the
redraw.  The redraw stays RUN/STOP+RESTORE's (on m65 also ESC
4 / 5 / 8's, and `R`'s).  The operator's decisions (2026-11-29): the
row, not the redraw, which already ended on an empty bottom-row
prompt; the current address, not the row's own (reversed 2026-11-30
for rows that have a prompt: § v1.2 — roadmap › L5); nothing new in
the README or the help beyond their existing rows kept true.

**Delta (Step 1):** main.md § REPL mode keys (HOME, CLR), § cse_refresh
(CLR dropped from its callers), § Four-layer architecture's entry
table, § Longjmp SP convention; memory_design.md's warm-start table;
README § REPL keys' two rows, § Recovering the display and § Your
program's rules (RUN/STOP+RESTORE redraws); help.txt's `shift+clr`
line.  **Code:** main.s — DEL's prompt-shape scan (`_io_scr_setup`,
then X = the column after the `:`, or 0) becomes a subroutine DEL and
HOME share; CLR is `jsr show_prompt` then `jmp io_clear_eol`.
**Cost line:** about +9 B on each C64 build (HOME +2, CLR +3, the
subroutine's `jsr` / `rts` +4), m65 the same; the 6510 has 18 B
under 79 blocks.  **Tests (Step 3):** test_kernel_transition.py —
HOME on an `AAAA:` row → col 5, on a plain row → col 0; CLR on a row
with text → `AAAA:` of the current address and blanks, cursor col 5,
the other rows unchanged, a session's `dbg_reason` kept;
`test_clr_keeps_the_session` becomes RUN/STOP+RESTORE's (the redraw
path CLR left).  test_m65_repl.py — HOME on a `4.2000:` row → col 7;
CLR with a flat current address → `4.2000:` alone.  Tier X unchanged.

**Done 2026-11-29.**  **Measured:** 6510 20 206 → 20 214 B (+8), 6502
19 931 → 19 939 (+8), m65 29 589 → 29 601 (+12: main.s +8, the help
line's four more characters); budgets 79 / 78 / 116 unchanged, the
6510 10 B under its 79.  The estimate's +9 was +8: HOME's `lda #0`
/ `sta` to the shared `jsr` / `stx` is +1, not +2.  A first build
measured +11: the edit had left DEL's own `jsr _io_scr_setup` in
front of `jsr prompt_col` — found by comparing the old and new
listings before the record was written, not by a test (the setup
twice is harmless), the lesson being that the measurement, not the
estimate, is what the record explains.  Suite 1 540 (+6), Tier X 41.
**Found, not in the cycle:** every C64 assembly of debugger.s prints
`No reference to unnamed label` (§ Pre-release › Docs).

### Status

**Status (2026-11-29):** A1, A2, B1–B9, C, D, E, F, G, H done, and
the code review after them (§ Code review) and its cold-init ZP fix,
the CDD amendments it motivated, the Maintenance round that landed them
and the seven bugs its sweep found.  Done since 2026-11-26: Phase H on
`dev` with H14–H16 (fcc9296, a59dc1a, 3e6d4bd); the test-suite round
(§ The test suite: 7 873 → 1 453 tests, the suite under 60 s, Tier X
16 s, the size budgets in 256-byte blocks); two m65 fixes — `Q` from
the D81 ends in BASIC 65 (de25bb6), the 6502 view lists `$EA` as
`nop` (ff8082f); Phase S, the machine state across a break on m65
(S0–S10, 27c35c1..a14efc8; the analyses A2 and the hardware and
display state closed); since 2026-11-27 the swapped cells in the
monitor (c9c1738), the stub's knock before its trap (b21c8dc) and
Phase U, the userland border (§ Phase U), and Phase V, its second
review (§ Phase V); on 2026-11-29 the hardware round's fixes (the y/n
  row bb7557f, CIA2's `$DD0D` on a resume ad87531, 80 × 50's `$D05B`
  831a8df), `d [ADDR]`, `m` and `$` on the shared address expression,
  the four-wide mnemonic column, the redraw, editor-refusal, `;!stk` and
  micro-race fixes (§ Bugs), H17, the help popup's colours, and H18,
  every theme in the boot stub (default CONCRETE), and HOME / CLR in
  the REPL (§ HOME and CLR in the REPL).
PRGs 6510 20 214 B, 6502 19 939 B, m65 29 601 B (budgets 79 / 78 /
116 blocks since the code review's close, 2026-11-29; the 6510 10 B
under its 79 after HOME and CLR); workspace
34 048 B on both C64 builds (the runtime floor `$8D00`).  Done
2026-11-29: Code review 2 (§ Code review 2, −155 / −160 / −578 B) and
Code review 3 on the pre-release changes (−16 / −16 / −22 B).
Open: A3 (further landings, a routine at a
time), a VICE / hardware walk of the v1.1 keys and commands (B9 seen
on the device; on a real MEGA65 the walk of § M65 › The first
release — three hardware rounds of the break tests done 2026-11-28/29,
§ Bugs › m65, the CIA2 NMI entry).  **v1.1 tagged 2026-11-29** (`main` fast-forwarded to `dev`, pull
request cr/cse#2 merged; § Next, *v1.1 release*).  The bug the v1.1 doc review found (an instruction
operand's quoted `;`) is fixed (§ Records › Fixed bugs).

The gates still apply to every later phase and landing: each is its
own CDD cycle with its doc delta, tests and budget commit; its C64
cost is measured against the budget before it lands, and one that
would cost workspace beyond its estimate comes back for a decision.

## v1.2 — roadmap (branch `dev`, 2026-11-29)

The operator's choice of 2026-11-29, after v1.1's tag: v1.2 tightens
the **edit–assemble–debug loop, the assembler first**.  This is a
roadmap, not yet a plan: no item here has its Step-1 doc delta or its
cost line — each gets both when its own CDD cycle opens, and the
order below is a suggestion.  An item that already has an entry in
§ Planned or § Ideas is pointed at, not copied; it leaves there by
its cycle as always.

**The constraint is the C64's room.**  At the v1.1 tag the 6510 build
is 20 214 B against the 79-block budget (20 224 B): 10 bytes.  The
6502 build has the same shape; the m65 has about 4 K free in its
window (`3.2000–3.9EFF`).  So every C64 item below needs one of three
things first: room in KCODE / KHIGH, the size round under § Before the
features, or an m65-only landing.  The assembler items are disk-code
heavy (hundreds of bytes each) and will not fit the C64 without the
round.

### The assembler (the focus)

Where the operator's weight is (2026-11-29).  The goal is source and
data larger than the gap buffer, split across files, and libraries
without an object format.

- [ ] **A1. `.inc "file"` — include a source file.**  The file's
  lines are assembled in the current context — same symbol table,
  same program counter, same `.cpu` — as if typed at that point, read
  from disk line by line on both passes (CBM DOS has no seek: a
  second read, not a buffer; the text never enters the gap buffer, so
  an included program may be larger than the workspace holds — the
  C64's real gain).  Nesting: one level at first (an included file
  may not include).  Open: the error row's line number (`;?N:` is a
  line of which file — a file tag, `;?lib 12: undef`, or the
  including line's number); the save-gate interplay (the editor holds
  one file; an included file is edited by `l` / `s` round trips until
  `e` learns files); `.inc` of the file being edited (refused).
  Needs A8.

- [ ] **A2. Separate contexts and exports — libraries.**  A1 alone
  pours every label of an included file into the 256 slots and
  clashes on names.  Two shapes, the operator's call:
  (a) *scoped include* — the included file assembles in its own
  scope (the entry's scope byte already separates `@` locals; a file
  scope is one more value), and only its `.export name [, ...]`
  symbols are visible after, the rest dropped when the file closes
  (a hash-probed table cannot delete without tombstones or a rebuild
  between passes — the design question);
  (b) *the `.const` file* — no new context at all: a library is
  assembled on its own (A5 writes its binary to disk), and its
  exported symbols are written as a source file of `.const name
  value` lines (`.export` marks them, or a REPL command dumps the
  table) that the client program `.inc`s.  (b) composes with A1 and A5
  as they are, costs no table semantics, and is how a shipped library
  would be used anyway; (a) is the cleaner single-source build.  Do
  (b) first unless (a) falls out of A8's rebuild.

- [ ] **A3. `.incbin "file" [, skip [, count]]` — include a binary
  file.**  The file's bytes (a PRG's two load-address bytes skipped
  by default — a flag or the DOS type decides) emitted at the program
  counter, through the same write guard as `.db`.  Pass 1 needs the
  byte count: read the file through once per pass (two reads, as A1).
  On m65 the natural way to put a charset, sprites or samples into a
  flat segment or the Attic (`.org 4.2000` then `.incbin`).

- [ ] **A4. Binary to source — a REPL import.**  A command that reads
  a file from disk and inserts it into the source as data rows —
  `.db` by default, `.dw` / `.dd` (m65) / `.str` / `.scr` on request —
  at the editor's cursor or the end of the text.  8 bytes a `.db` row
  on the C64 (`.db $00,$01,…` is 35 of 39 columns), 18 on m65; `.str`
  / `.scr` fall back to `.db` for bytes outside the quotable range.
  The inverse of A3 for data the user wants to see and edit in place.
  Which command: a flag on `l` (`l "sprites" .db`), or its own letter
  — the operator's call; no new directive.

- [ ] **A5. `.org "file,p/s/u/r"` — a segment to disk.**  A segment
  whose `.org` names a file writes its bytes to that file as they are
  emitted on pass 2, in the DOS type given (`p` a PRG with the
  segment's origin as load address, `s` / `u` raw, `r` as the
  operator intends), and to memory too when the segment lies in the
  workspace.  The gain beyond saving: a segment *outside* the
  workspace — a `$C000` overlay on the C64, a loader for another
  machine, a bank blob for a D81 — becomes assemblable to disk
  without a byte written to memory (the write guard refuses the
  memory write, the file takes the bytes; `;?N: range` is then not an
  error for a file-bound segment).  Open: the argument shape (`.org`
  takes an expression today — `.org expr, "file,p"`, or a `.file`
  directive on the segment; this entry keeps the operator's spelling
  until the Step-1 delta decides); one open file at a time (KERNAL
  logical files); a second `.org` of the same name appends or
  refuses; the save line (`AAAA:s "name"`) suppressed for a segment
  already on disk.

- [ ] **A6. Conditional assembly — `.if expr` / `.else` / `.endif`**
  (§ Ideas › Features).  With A1, also `.ifdef name` / `.ifndef name`
  for include guards; nesting depth a small constant.  Pass
  mechanics: both passes evaluate the same way, so a condition on a
  forward reference is `;?N: undef` (the rule needs stating).

- [ ] **A7. `.brk [n]`** (§ Ideas › Features): the 2-byte BRK the
  debugger's `+2` skip expects, in one directive.  Small; lands in
  whatever room A1–A6 leave.

- [ ] **A8. Symbol table capacity — the prerequisite for A1 and A2.**
  256 slots is the wall ([symtab.md](modules/symtab.md) § Caveats).
  m65: the table and heap sit at `3.9F00–3.AFFF` in the data window;
  512 or 1024 slots (4 K / 8 K of 8-byte entries) and a heap to match
  is a layout move in [memory_design.md § Banked
  layout](memory_design.md#banked-layout-e000ffff), the slot index two
  bytes.  **The room is the RAM under the monitor ROM** (operator,
  2026-11-29): `3.0000–3.1FFF`, 8 K the layout table gives to "the
  ROM" and CSE never calls (its own monitor is the REPL's; `Q` is a
  Hypervisor reset, which reloads the image — the precedent is the
  help text's reserve at `3.C000`).  That region cannot join the data
  window — the window maps `$2000–$BFFF`, and CPU `$0000–$1FFF` holds
  bank 0's stack and CSE's base page — so it is reached by DMA or a
  32-bit far pointer, not `(ptr),y`.  Two shapes: (a) the **bulk
  buffers move there** — the REPL screen save (4000 B, a DMA copy
  each way) and, if wanted, the help text — and the freed
  `3.9F00–3.BFFF` (8.25 K, in the window, indexed as today) takes a
  512-slot table (4 K) and a 4.25 K heap; (b) the table itself goes
  under the monitor, every probe through `[sym_ptr],Z` — slower, and
  a second access path in symtab.s.  (a) first.  C64: `$E000–$EEFF` under the KERNAL is fixed by the KERNAL
  RAM reorg (sym_table, heap, the stacks, KDATA); the lever there is
  A2(a)'s reclaim — drop a closed scope's unexported symbols — or
  nothing, and A2(b) instead.  Measure first: how many symbols a real
  program of the workspace's size defines (the test corpus).

- [ ] **Not in v1.2 — macros** (`.macro` / `.endmacro`, § Ideas ›
  Features): the biggest cost of the directive family (a text buffer
  for the body, argument substitution, a nesting stack) for a gain
  A1 + A6 cover in part.  After the file family lands.

### Files and disks

- [ ] **D1. Directories — are they necessary?**  (The operator's
  question, 2026-11-29.)  The answer by platform:
  *C64* — the 1541 / 1571 / 1581 have none (the 1581's partitions are
  its `/` command); SD2IEC and CMD drives have them as command-channel
  commands, `CD:name`, `CD←` (the parent), `MD:name`, `RD:name`, and
  `$` already lists the current directory.  So on the C64 directories
  **are L3** (`$ cd:name`), no bytes beyond it.
  *m65* — CBDOS sees a flat D81 (800 K, 296 entries: more than a
  project needs), one image per unit on units 8 and 9
  ([disk.md § On m65](modules/disk.md#on-m65)); the SD card's tree
  belongs to the Hypervisor (its DOS traps through `$D640`: chdir,
  opendir / readdir, setname + d81attach), today the Freezer's job.
  Browsing the card and mounting an image from CSE (`$ mount
  "name.d81"`, `$ cd dir`) is an m65-only feature of its own,
  hundreds of bytes, and the Hypervisor's call shape would have to be
  recorded first.  **Verdict: not necessary for v1.2.**  What a
  project split by A1 / A2 needs is not a tree but *a second disk* —
  a library disk beside the project disk — which is D2.  The m65
  mount is an Idea (§ Ideas › Features) until the file family shows
  the need.

- [ ] **D2. A unit prefix on file names.**  `9:lib` in `.inc`,
  `.incbin`, `.org "9:out,p"`, `l` and `s`: a leading `N:` (4–30)
  selects the unit for that one call, `cur_device` untouched (`$ 9`
  still switches for good).  On the m65 units 8 and 9 each hold a
  D81, so a library disk sits beside the project disk; on the C64 two
  drives.  Cost: one parse in the shared filename reader
  (`get_filename`, repl.md), ~20–30 B, and the `l` / `s` log line
  showing the unit when given.  This is the directory feature that
  matters, and it is cheap; it lands with A1.

- [ ] **D3. Stretch — a disk editor, and assembling to raw blocks.**
  (The operator's question, 2026-11-29: stupid?  No.)  The disk
  editor is nearly free, because `m` already is one over a 256-byte
  buffer: what is missing is **two block commands**, read a block into
  memory and write a block from memory — CBM DOS's `U1` / `U2`
  (`B-R` / `B-W`) through a buffer channel (`#`) and the command
  channel, on every drive CSE meets: the 1541 / 1571 / 1581, CMD and
  SD2IEC on a mounted image (not on its FAT), and CBDOS on the m65's
  D81 (1581-derived; to verify in xmega65).  Shape: `$ r T S [ADDR]`
  and `$ w T S [ADDR]` under L3's `$` (default: the current address),
  the 256 bytes then viewed with `m`, edited with `m`'s edit row,
  disassembled with `d`, patched with `.`, written back.  disk.s has
  no block code today (`_open_lfn` + `CHRIN` / `CHROUT` loops, ~120 B
  in KCODE; the T/S geometry is the user's: 21 / 19 / 18 / 17 sectors
  a 1541 track, 40 a D81 track).  **Assembling to raw blocks** then
  composes: assemble to the workspace, `$ w`; or, as A5's third
  target, `.org "T/S"` writes the segment's 256-byte pages to
  consecutive sectors (the sector list the user's — no BAM, no
  chaining; the write guard refuses the memory copy as for a file).
  The uses are real: a boot sector (the m65 KERNAL's `BOOT_SYS` loads
  one at `0.0400`, userland_contract.md § 3), a custom loader's
  blocks, drive code — whose sibling is the **1541's RAM as a
  target** (`M-W` uploads, `M-E` runs; `.org "drive"`), the classic
  fast-loader workflow, an Idea until D3 lands.  Stretch: after the
  file family, and on the C64 only after the size round.

### The loop around it

- [ ] **L1. `e N` — open the editor at line N** (§ Planned › REPL):
  the assembler's `;?12: undef`, then `e 12`; C=+G's line walk serves
  it.  A step further: after a failed `a`, land on the first error's
  line.  With A1, the error's file matters (A1's open question).
- [ ] **L2. Paging** for `d`, `m`, `$` and assembler messages
  (§ Planned › Output): the line counter in `newline`, a "more" row,
  RUN/STOP aborts.  Clears the way for the C64's in-app help
  (§ Planned › Help) later.
- [ ] **L3. DOS commands under `$`** (§ Planned › REPL): `$ s:file`,
  `$ i`; scratching with a confirmation, or its own letter — the
  operator's call.
- [ ] **L4. The debugger** (§ Planned › Debugger): the note when `t`
  steps over a ROM `JSR`; the run time on the `j` / `g` exit panel
  (the jiffy clock, PAL / NTSC from `$02A6`); the fast trace chain on
  the C64 (no ZP swap between the steps of `t 100`, ~7 K cycles a
  step).
- [ ] **L5. CLR keeps the row's own prompt** (operator, 2026-11-30).
  Today CLR makes the cursor's row an empty prompt of the *current*
  address — `show_prompt`'s `AAAA:` from col 0 (main.md § REPL mode
  keys; the 2026-11-29 ruling, § v1.1 — plan › HOME and CLR, reversed
  here).  In an edit-in-place workflow — cursor up to an assembled
  `0820:lda #1` row or a `0801:s "out" $2003` save line, CLR, retype —
  that loses the row's address, the one thing worth keeping.  New
  rule: on a row that has an address prompt (found by its shape as
  DEL and HOME find it, `prompt_col`), CLR blanks the row *after* the
  `:` and leaves the prompt as it stands, cursor after the colon; on a
  row without one, today's behaviour (an empty prompt of the current
  address).  Cost: a `prompt_col` test before `show_prompt` in CLR's
  handler, a few bytes.  Delta: main.md § REPL mode keys (CLR), README
  § REPL keys' row, help.txt's `shift+clr` line, `test_clr_*`.

### m65 only

The m65's 4 K take these without a size round.

- [ ] **F4–F8 bindings; F9–F14 and the ALT combinations decided**
  (§ Ideas › Keyboard & input; § M65 › Keys).
- [ ] **The undo journal with redo** (§ Ideas › Features): the
  journal in the source bank.
- [ ] **The rest of the machine state across a break** (§ Ideas › The
  machine state across a break): the CPU speed put back, the I/O
  personality put back, the audio DMA paused — ~16–35 B each.
- [ ] **`M` as a full MAP decoder and encoder** (operator,
  2026-11-30).  Today `M` *decodes*: one `; map` row per run of 4 K
  pages, and the edit row takes only the megabyte selectors and
  `$D030` ([repl.md § The map in `r` and
  `M`](modules/repl.md#the-map-in-r-and-m)); the halves themselves
  are edited raw as `r`'s `ml:XXXX` / `mh:XXXX`, and the user does the
  MAP arithmetic by hand — the block bits in X / Z's high nibble (one
  bit per 8 K block of the half), the offset in 256-byte units across
  A and X's low nibble (Y and Z's), the megabytes by a second `MAP`
  with `X` / `Z` = `$0F`.  The feature is the **encoder**, in `M`'s
  own argument grammar (no new syntax path): `M AAAA-BBBB F.FFFF`
  maps a CPU range to a flat address — the range rounded to 8 K
  blocks, the half found, its offset computed (`flat − cpu`, in 256-byte
  units), the megabyte selector derived — and reprints the map;
  `M AAAA-BBBB -` unmaps.  The checks are the point: a half has **one
  offset** for all its blocks, so `M 2000-3fff 4.2000` then
  `M 4000-7fff 5.0000` is refused with the reason (`;?offset` — the
  lower half already maps at `+4.0000`); an offset past the
  megabyte's `$FFF00` needs the selector, said so; `$D000–$DFFF` under
  I/O and the ROM bits of `$D030` win over a mapping, shown as the
  decoder shows them today (`io`, `rom`).  And the **source lines**:
  an `M` listing ends with the instruction sequence that installs the
  shown map — `lda #$00 / ldx #$e4 / ldy #$00 / ldz #$83 / map / eom`
  (and the megabyte `MAP` when one is set) — ready to copy into the
  editor, the bridge from the calculation to the program.  Possibly
  also the reverse lookup, `M F.FFFF` → the CPU address the flat one
  is visible at under the current map, or `;?unmapped`.  m65 only;
  ~150–250 B in the window; `r`'s raw fields stay for the user who
  knows the bits.

### Before the features

- [ ] **A C64 size round** (§ Planned › Size optimization): the
  symbol table's struct-of-arrays layout (≈ −50 B, a 5× faster
  probe — and A8's natural moment), `exec_line`'s shared tails, the
  `j` / `a` gates merged (~−10 B), the exit through `$FE66` (~−8 B),
  the ZP compaction (§ Planned › Architecture).  Run as a Code Review
  round ([cdd-code-review](README.md#cdd-log)); without it the C64
  takes none of § The assembler.
- [ ] **The queue v1.1 shipped over** (§ Pre-release): tests-as-corpus
  and the two probes, `io_puthex2` past the last column, the refused
  undo of a last-lines cut, the ca65 warning in debugger.s, the doc
  leftovers.

### Not in v1.2 (the operator, 2026-11-29)

- The `=` command (define / query symbols from the REPL): a new
  syntax path to maintain for little gain — struck from § Planned ›
  REPL.
- Multiple gap buffers / editor tabs: a bit much with the C64 in —
  filed as an Idea (§ Ideas › Features); A1 and L1 give the
  multi-file workflow without them.
- The m65 cartridge, the C128 (R3 / R4) and the C64 cartridge (R5):
  milestones of their own, not features.

## Next

The queue, in order.

- [x] ~~**Phase U — the userland border** (§ v1.1 — plan › Phase U,
  2026-11-28): U1 and U2 first (the c64's `in_userland` out of the
  user's zero page, then the transition state), U3 and U4 (m65), U5
  (the docs sweep), U6.  Each its own CDD cycle; the phase text is
  written for a fresh session to execute.~~  **Done 2026-11-28**
  (088065e..; [CDD Log](cdd_log.md), *Phase U*); U6(b) refuted by
  its xmega65 recording the same day.

- [x] ~~**Phase V — the border's second review** (§ v1.1 — plan › Phase
  V, 2026-11-28): V1, V2 first (c64: the border's code under BASIC
  ROM, the resume with interrupts on), V3 (m65: the entry hold), V4
  (both: the KERNAL's vectors — swap or forbid, the operator's call),
  V5–V9, V10's probes, V11 the docs.  Each its own CDD cycle; written
  for a fresh session to execute.~~  **Done 2026-11-28** (053ddef..;
  [CDD Log](cdd_log.md), *The border re-reviewed*, the addendum).

- [x] ~~**Code Review round: the m65 colour code, debugger.s and
  main.s**~~ — **done 2026-11-29** (c85fb21..5c92dec; § v1.1 — plan ›
  Code review 2: −155 / −160 / −578 B, budgets 79 / 78 / 116, the C64
  floor `$8D00`; [CDD Log](cdd_log.md), *Code review 2*).  Triggered by
  the size trend of 2026-11-28 (the build +5.5 %); part of the v1.1
  milestone gate.

- [x] **v1.1 release** — **done 2026-11-29**: `main` fast-forwarded to
  `dev` (pull request cr/cse#2 merged), the tag `v1.1`, CI's draft
  release published with the bundle's seven files.  The operator
  released over § Pre-release's open test gaps, latent items and doc
  leftovers; they stay there as the next release's queue (the CDD Log,
  *v1.1 release*).  The original entry: After a VICE / hardware walk of the v1.1 keys
  and commands (§ v1.1 — plan › Status) — on a real MEGA65 it is the
  walk of § M65 › The first release — and the milestone's CDD
  Maintenance and Quality pass (2026-11-29, [CDD Log](cdd_log.md)) and
  every item of [§ Pre-release](#pre-release): the merge of `dev` into `main` (pull
  request cr/cse#2), the tag `v1.1`, `make bundle`.

- [ ] **README theme gallery: equal tiles.**  f0c44e1 (2026-11-27)
  did most of it in the root README.md (§ Themes): three
  `width="33%"` columns, every `<img>` 240 wide, the `colspan` note
  gone, the hex-code note (`make THEME=cb5`) in the prose above the
  table, and every caption the same shape (name and code, then a
  second line).  Left: a height on every `<img>` (`height="170"`:
  384 × 272 scaled to 240), checked on GitHub, light and dark; and
  the MEGA tile's second caption line, *the MEGA65's own* — dropped
  as this item first asked, or kept as the uniform shape f0c44e1
  chose (the operator's call).

## Pre-release

Every open finding the v1.1 tag waits on, filed here on the operator's
word (2026-11-29): the bugs, decisions, test gaps and doc leftovers of
every review and pass so far, each once.  An item leaves by its own CDD
cycle, or by the operator's decision to defer it past the tag (then to
§ Planned or § Ideas).  § Bugs keeps the fixed entries until they move
to § Records.

**v1.1 shipped 2026-11-29** on the operator's decision, over the
items still open below (§ Test gaps, § Latent, § Docs): they stay
here as the next release's queue rather than moving to § Planned (the
CDD Log, *v1.1 release*).

### Severe (block the tag)

- [x] **The m65 write guard — one rule, every writer** — **done
  2026-11-29** (the operator's approval, "Approved to implement").
  **Measured:** m65 29 569 → 29 514 B (−55; estimate −15: the emit
  gate's 36 B of bank tests became 12, `bp_flat_ok`'s 25 became 5,
  `dest_ok`'s page step 4 B shorter; `far_write_ok` 20 → 50 B); both
  C64 PRGs byte-identical (compared); budget 116 blocks unchanged.
  Suite 1 515 (+14) in 58.6 s, Tier X 41.  **Landed differently from
  the delta, docs followed:** the mode is two entries, `far_write_ok`
  and `far_bp_ok` (`sec` over `clc`), not a value in A — no `lda` at
  the five command sites; `dest_ok` steps by 256-byte pages, not 4 K:
  the 4 K step never looked inside CSE's page (`f $1e00 $1f00 77`
  passed the first red run of the matrix — the matrix found it).
  **Escape Analysis** (the severe bug it closes): (1) captured by the
  matrix's `page-cpu`, `page-flat`, `dot`, `fill-end`, `transfer`
  rows, red before; (2) the gate miss: the contract's "No" row for
  CSE's page had no test — every refusal test named the ROM banks
  only — amendment A18 (§ CDD amendments pending) generalises it; (3)
  the step miss: slice 3's F1 wrote the guard from the C64's
  "workspace" model (banks 2–3 = "CSE"), and no DDD analysis compared
  it with the contract's m65 table row by row.  The original entry:
  (operator,
  2026-11-29: "the fewer guardrails the better, only where truly
  supportive; everything is readable; forbid only what will never
  work as expected").  **Step 1 done** (the docs state the rule:
  memory_design.md § The write guard — the owner of the table —,
  userland_contract.md § 3 On m65, mem.md § far_write_ok, repl.md
  § Banks / § Error reporting / the `b` row / the step gate,
  debugger.md § `b`, asm_src.md § _emit_byte, assembler_syntax.md
  § Directives, platform_layer.md § Far memory, README § Banks, §
  Breakpoints, § Your program's rules, § Errors).  **The rule:** reads
  are never refused; a write (`m` bytes, `.`, `f`, `T`, the
  assembler) is refused in CSE's page `0.1F00–0.1FFF`, the DOS
  buffers `1.0000–1.1FFF` and banks 2–3 whole; a breakpoint (`b`, a
  step's BRK) there and in megabyte `$FF`; everything else is
  written — bank 0 from `$0002` (`.org $1600`, `b $1600`, `.org
  $c000`, `0.FF00`), bank 1 above the DOS buffers, banks 4–5, the
  Attic; nonexistent memory takes a write that lands nowhere.  The
  far-start window (`$2000–$7FFF` of banks 1, 4, 5) stays: the
  hardware's.  **Closes the severe bug** found by the Maintenance
  pass's edge probe (2026-11-29, live in M65Emu): `m $1f00` and
  sixteen `00` were accepted and the next `j` never returned to
  `main_loop` (pc `$FADA`); `f $1f00 $1fff 00` stopped M65Emu at a
  hypervisor trap — `far_write_ok` refused banks 2–3 only, while the
  contract's row said "No".  Escape Analysis: the contract's "No"
  rows had no refusal test — amendment A18 (§ CDD amendments pending)
  lands with this cycle's matrix.

  **DDD delta (doc vs code):**
  - mem.s `far_write_ok`: today C=1 for banks 2–3 in megabyte 0; the
    docs want A = 0 / A ≠ 0 (a command's / a breakpoint's write), C=1
    for bank 0 page `$1F`, bank 1 pages `$00–$1F`, banks 2–3, and for
    a breakpoint megabyte `$FF`; clobbers A (today none).
  - repl.s `bp_flat_ok`: today its own three-region test (0.2000–
    0.BFFF, 1.2000–1.F6FF, banks 4–5, megabyte 0 only); the docs want
    `far_write_ok` with A ≠ 0.  `bp_range_check` (m65): today `cpx
    #>WORKSTART` before `bp_cpu_ok`; the docs want no lower bound
    (`b $1600`).  `bp_range_check_step`'s `brk_stub` exemption stays.
  - repl.s `cur_write_ok` / `run_write_ok` / `lens_poke` / `dest_ok`:
    the same callers, A = 0 before each `far_write_ok`.
  - asm_src.s `_emit_byte` (m65): today its own bank tests (bank 0
    `$2000–$BFFF`, bank 1 `$2000–$F6FF`, banks 4–5); the docs want
    `far_write_ok` with A = 0 on `asm_pc`, A and X preserved around
    it (callers loop on X), `_oor` on C=1 as today.  mem.s is below
    asm_src.s (architecture.md: layers 1 and 4; asm_src already
    imports mem); the `.import far_write_ok` and asm_src.md's
    Depends-on clause land together — the Depends-on audit keeps
    them in step, so the clause waits for the import.
  - Messages unchanged: `;?range`, `;?N: range`, `;!range`.
  - Comments: mem.s's header, repl.s's `bp_range_check` block (the
    "user memory" and `WORKSTART` sentences), `bp_flat_ok`'s header,
    asm_src.s's `_emit_byte` header, platform.inc's `BANK_SRC` /
    `BANK_CSE` notes if they state the rule.

  **TDD (Step 3), the refusal matrix** — test_m65_repl.py replaces
  `test_writes_into_the_rom_banks_are_refused` with one parametrized
  matrix: writers × rows, each row a flat address and the verdict —
  `0.1EFF` ok, `0.1F00` no, `0.1FFF` no, `0.2000` ok, `0.0002` ok,
  `0.FF00` ok, `1.1FFF` no, `1.2000` ok, `1.F700` ok, `2.0000` no,
  `2.4000` no (the source region), `3.D000` no, `3.FFFF` no, `4.0000`
  ok, `5.FFFF` ok, `800.0000` ok (M65Emu's sparse store holds it),
  `FFD.3020` ok for a write and no for `b` — and the writers `m` with
  bytes, `.` (`nop`), `f`, `T` (the destination), `.org` + `a`, `b`
  (flat), plus the CPU-space cases under the standard map: `m 1f00
  00` no, `m e000 00` no (`3.E000`), `m c000 00` ok (`0.C000`), `b
  $1600` ok, `b $e000` no, `b $d020` no (the I/O).  Every refusal:
  `;?range` (the assembler `;?N: range`), the bytes unchanged (read
  back by `fpeek`); every acceptance: the byte written.  A step case:
  `t` into `jsr CHROUT` is `;!range` and keeps the session (exists:
  check it still passes).  Rewrite test_m65_debugger.py's `WS` table
  (`test_breakpoint_gates_take_the_program_region_only`,
  `test_emit_gate_writes_the_program_region_only`: the rows above
  instead of the program region; `test_step_gate_also_takes_brk_stub`
  stays), test_m65_asm_src.py's
  `test_the_gate_refuses_other_banks_and_writes_nothing` (its orgs
  `1.1FFF` no, `1.F700` now ok, `2.4000` no, `6.0000` now accepted
  with the byte landing in M65Emu's sparse store — assert no `;?range`
  there).  Tier X test_m65_flat.py's `@ 3.2000` / `M 00` refusal
  stays.  Red first: the new matrix fails today on `0.1F00` (accepted),
  `1.1FFF` (accepted by `m`), `0.1600`'s `b` and `.org $1600`
  (refused), `0.FF00`, `800.0000`.
  **Cost line:** m65 about −15 B (`bp_flat_ok` −25, the emit gate's
  tests −14, `far_write_ok` +20, `lda #0/#1` at five sites +10); both
  C64 builds 0 B (every change is under `PLATFORM_M65`; the c64
  PRGs byte-identical, compared).  Suite and Tier X; the budget 116
  unchanged.
  **Step 5:** the comments above; this entry's measured line; the
  README's § Banks example list checked live (`b $1600`, `.org
  $c000`, `m 3.d000 00` refused).

- [x] **Behavioural, severe — a program's output is overwritten when the
  prompt is not on the bottom row** — **fixed 2026-11-29**:
  `hygiene_after_userland` (m65) reads the KERNAL's cursor back (`PLOT`
  with C = 1 into `io_cy` / `io_cx`) before `kernal_screen_reset`
  homes it; `io_sync` puts it back.  **Measured:** m65 29 534 →
  29 542 B (+8); both C64 PRGs byte-identical (compared).  Tests:
  test_m65_repl.py — three `BSOUT` lines after `x`, `; rts` below them,
  in 80 × 25 and 80 × 50 (the two screen banks); `o` over `BSOUT` after
  `x` keeps its character.  Suite 1 524 in 57.9 s, Tier X 41.  The
  hardware walk checks `PLOT`'s read form (recorded in the emulators
  only).  **Escape Analysis:** (1) captured by those tests, red before;
  (2) the gate miss: every output test ran from the boot screen, where
  the prompt is on the bottom row and the KERNAL's scroll hid the
  defect — the m65's cursor cells are CSE's own (P2, slice 2), and no
  test moved the prompt before a run; (3) the step miss: P2's Step 1
  replaced the c64's shared cells with CSE's own without stating how
  the KERNAL's cursor comes back after user code.  The original entry: (the manual prover, 2026-11-29;
  reproduced live in M65Emu, both ROMs, 40 × 25, 80 × 25, 80 × 50; the
  lead's rerun: after `x`, `line1` gone, `io_cy` 5 → 8–9).  The
  program's `BSOUT` writes below the command; CSE then prints `; rts`
  from its own `io_cy`, which nothing on the return path reads back
  from the KERNAL's cursor (`hygiene_after_userland` only pushes it
  out with `io_sync`).  It works when the prompt was on the bottom row
  (the scroll lands CSE's row under the output, a coincidence).
  README § Running code (the output "joins the REPL's"),
  userland_contract.md § 6 and debugger.md promise it; the C64 is
  right (`IO_CY` is the KERNAL's `$D6`).  Own CDD cycle; Escape
  Analysis.

  **Plan (2026-11-29).**  The cause also covers the screen editor's
  reset: `kernal_screen_reset`'s HOME HOME homes the KERNAL's cursor,
  then `io_sync` pushes the stale `io_cy` out.  (1) Docs: repl.md and
  main.md's hygiene step on m65 — before `kernal_screen_reset`, the
  KERNAL's cursor read back with `PLOT` (C = 1) into `io_cx` /
  `io_cy`; platform_layer.md § Terminal: the C64's cursor cells are
  the KERNAL's, the m65's are read back at every return;
  userland_contract.md § 6's caveat: a program that leaves a KERNAL
  window reports its row inside it.  (2) Tests (red first):
  test_m65_repl.py — after `x`, a program printing three lines: all
  three on screen, `; rts` below, in 80 × 25, 40 × 25 and 80 × 50; a
  `t` over one `CHROUT` off the bottom row.  (3) Code: `PLOT` with
  C = 1, X → `io_cy`, Y → `io_cx`, in `hygiene_after_userland`'s m65
  branch before `kernal_screen_reset`; ~10 B m65, C64 byte-identical.
  The hardware walk checks it (PLOT's read form recorded only in the
  emulators).

- [x] **Behavioural, severe — find (C=+F) and END (C=+E) put the
  cursor past the line cap** — **fixed 2026-11-29**: one helper,
  `_cap_col` (the cursor's column, past `LAST_COL` the line's start and
  `advance_to_vcol(LAST_COL)`), places find, END and the DEL join (its
  own copy gone); a hidden match rests on the `>`.  The find position
  `PR_POS` (2 B in `ED_PROMPT`'s spare bytes, no new BSS) — set at the
  prompt's open and at every match — is where `_search` starts, so
  RETURN steps past a hidden match.  Every other store to
  `ed_cur_col` audited: left moves, narrowing edits or guarded steps.
  **Measured:** 6510 20 192 → 20 213 B, 6502 19 919 → 19 940, m65
  29 514 → 29 534 (+21 / +21 / +20; C64 resident +4, KCODE +17; the
  runtime start stays `$8D00`; the 6510 is 11 B under its 79 blocks).
  Tests: editor_cap.py — a hidden match on the `>`, RETURN stepping past
  two hidden matches to the next line, RETURN on the one hidden match,
  END on a long last line (m65: the first, at 79); test_editor.py — a
  200-column last line, C=+E in main_loop, the user's `$0800–$08FF`
  untouched while idle and after leaving.  Suite 1 521 in 58.4 s,
  Tier X 41.  **Escape Analysis:** (1) captured by those cases, red
  before; (2) the gate miss: editor.md's entry-point table lacked find
  and END (Phase C added both after the table), so the matrix had no
  row for them — the table is the matrix's index, a key that places
  the cursor needs a row; (3) the step miss: Phase C's Step 1 added the
  keys without walking § Long lines' table.  The original entry: (the Maintenance pass's edge probe,
  2026-11-29; reproduced live by the prober and the lead).  On a line
  wider than the screen (loaded), `_to_match`'s `@col` and
  `ed_clip_key`'s `@end` store `visual_col` in `ed_cur_col` unclamped
  (the DEL join clamps to `LAST_COL`): the cursor at col 45, 47, up to
  254.  The hidden part becomes editable (DEL, RETURN there), UP and
  DOWN carry the column on; and on the C64 the idle cursor's XOR of
  `$80` at the screen row + `IO_CX` lands past the screen — a 200-column
  last line on row 21 flips the user's byte at `$0810` while the editor
  waits, and a RUN/STOP+RESTORE then leaves it flipped.  editor.md
  § Long lines: no key puts the cursor past col 39 (`LAST_COL`), the
  hidden part cannot be reached; its entry-point table has no row for
  find or END.  Own CDD cycle; Escape Analysis.

  **Plan (operator, 2026-11-29: "automatic cursor positioning maxes
  out at the last visible column, leaving it on the marker of a very
  long line so the user knows the match occurred in the invisible
  part; ensure find doesn't loop because the cursor was placed left of
  the actual match").**  (1) Docs: editor.md § Long lines gets rows for
  find and END — the cursor at the match's column / the line's end, at
  most `LAST_COL`, on the `>` of a long line when the match is hidden;
  the DEL join named as the same rule.  editor.md § Find: the search
  runs from the *find position* — the cursor's byte when the prompt
  opens, the current match after each move — not from the cursor,
  which a hidden match leaves left of it; two hidden matches on one
  line look alike (the cursor on the same `>`).  (2) Tests (red
  first): editor_cap.py rows for find and END, a fit and an over-cap
  case each, checked whole; the C64 probe's case (a 200-column last
  line, C=+E, the user's `$0810` untouched while idle and after
  RUN/STOP+RESTORE); an m65 case in 80 columns; the find position: two
  hidden matches and a third on a later line, three RETURNs visit the
  second, then the later line; one hidden match, RETURN keeps it.  (3)
  Code: one helper, the column from the gap capped (`visual_col`; past
  `LAST_COL`, `ed_home` and `advance_to_vcol(LAST_COL)`), called by
  find, END and the DEL join (its own copy goes); `find_pos` (2 B BSS)
  set at the prompt's open and at each match, `_search` starting from
  it.  Every store to `ed_cur_col` audited for a third site.  Cost:
  C64 near 0 resident (the editor's find and END are cold code), m65
  a few bytes.  Rider: editor_seq.py's model keeps the mark on a
  refused key (§ Test gaps).

### Bugs — m65

- [x] **Behavioural — RUN/STOP+RESTORE in the resume's first
  instructions leaves the breakpoints patched at the prompt** —
  **fixed 2026-11-29**: `_rtu_body` sets `IU_TRANSIT` on both
  platforms before `patch_all`, so an NMI from there to PLAT_TO_USER's
  hold is ignored as RESTORE alone (the m65's `@held`).  Before the
  flag the resume has changed nothing, and the kernel path stays right
  (`test_the_kernel_keeps_the_cse_map_record_through_an_nmi`, narrowed
  to those steps).  Test: `test_an_nmi_in_the_resumes_first_steps_is_ignored`
  (RUN/STOP held, strided from the flag to the hold).  m65 29 542 →
  29 546 B; both C64 PRGs byte-identical.  Rider: strings.s's two
  `take_break` rows moved to the segment's start — the +4 B pushed
  them across a page, which their one-high-byte assert caught.  The
  original entry: (fidelity
  prover B's hypothesis, 2026-11-29; confirmed by the lead by reading,
  not reproduced live).  On m65 `_rtu_body` stores no `IU_TRANSIT`
  (the store is c64-only) and runs `patch_all` and the program's
  `SYSFLAGS` call with `in_userland` = 0; a kernel NMI there takes
  `cse_refresh`, which does not unpatch — the slots stay marked, `$00`
  in the program, `m` shows it, and `b -N` of such a slot clears it
  without writing its saved byte back: a program byte lost.  main.md
  § cse_refresh already covers the same window for `SYSFLAGS`.
  Desired: the window ignores the NMI as a transition (`IU_TRANSIT`
  before `patch_all` on both platforms; the m65's `@held` path
  exists).  The per-platform NMI-at-every-instruction sweep (§ CDD
  amendments pending, Tier B) is the test that catches it.

- [x] **Behavioural — a break with the program's SP at `$24`–`$28` is
  lost** — **fixed 2026-11-29**.  The cause, traced in M65Emu: the
  handler runs on the program's stack, and `bank_state_swap` writes
  CSE's map into the KERNAL's map record `0.011C–011F`; for these five
  SPs `take_break`'s return address sat on the record (a sweep of
  `$08`–`$4F`: exactly `$24`–`$28` lost).  For every SP at `$28` or
  below the program's stack overlaps the record CSE must write, so
  both handlers now end such a session as an off-page one
  (`take_break_off`, `;!stk 0`): `tsx` · `cpx #STACK_FLOOR - 7` ·
  `bcc`.  `$29` and up keep the session and warn.  m65 29 551 →
  29 561 B.  Test: `test_a_break_with_the_stack_on_the_map_record_ends_the_session`
  (`$10`, `$24`, `$28` end; `$29` kept).  The original entry: (the edge probe, 2026-11-29; live in M65Emu, not rerun by the
  lead).  `ldx #$28 / txs / brk`: the BRK handler is entered a second
  time from kernel code, `cse_recover`, a bare prompt — no panel, no
  `;!stk 0`, which userland_contract.md § 4 promises for an SP among
  the KERNAL's page-1 cells.  `$20`–`$23` and `$29` up work.
  Hypothesis: the kernel's pushes after the BRK frame reach the KERNAL
  map record at `0.011C–011F`.  Own CDD cycle.

- [x] **`C`'s foreground 16–31 prints a character instead of setting
  the KERNAL's text colour** — **fixed 2026-11-29**, with the accents
  and the grey above background 15: the KERNAL gets the colour code of
  the foreground's low four bits, the colour RAM bold + them (class 0
  and `io_colour`); the rule's tables cover the default palette's 32
  colours (`hl_reads` four groups, `hl_grp`, `hl_luma` 32, generated
  from the stub generator's RGB, the first two groups unchanged), and a
  background above 31 is judged as its low five bits'.  The generator
  takes the same rule (`apart`, `grey` on `& 31`; `LUMA` computed).
  m65 29 561 → 29 617 B (+56: 40 B of tables).  Tests:
  `test_the_palette_rule_above_fifteen`, `test_a_foreground_of_the_second_sixteen_gives_the_kernal_its_low_four_bits`.
  The original entry: (found by the Code Review's survey,
  2026-11-29; confirmed in M65Emu).  `C` accepts `00`–`1F` for the
  foreground (repl.md § `C`: 16–31 through the bold attribute), but
  `theme_apply` does `ldx theme_fg; lda pet_colour,x` over a 16-byte
  table: for 16–31 it reads `vic_regs` and BSOUT prints that byte (a
  `theme_fg` of `$10` wrote screen code `$48` at the KERNAL cursor).
  Related: `hl_luma,x` for a background of 16–255 (`C` allows `00`–
  `FF`) reads other modules' RODATA, so the grey it picks follows the
  link layout.  Desired: the KERNAL's colour from the low nybble (or
  the bold pair), the luma of a background above 15 defined (its low
  nybble's, or a fixed rule).  Own CDD cycle; m65 only.  The accents
  too (the Maintenance pass's deep read of screen.md, live): for a
  background 16–255 `theme_apply` takes the half from `bg ≥ 8` and the
  bit from `bg & 7`, so the rule judges it as background `8 + (bg & 7)`
  — amber numbers stay on amber 18, lime strings on lime 20, turquoise
  mnemonics on 23–25, and accents that would read are dropped; for 0–15
  all 256 pairs match `colours()`.  README § Themes promises the drop
  for any background `C` accepts.

- [x] **Write-only on one build** — **fixed 2026-11-29**: `kernal_out`
  is c64 only (the cell, its export, imports and three stores; the m65
  base page ends at `$97`, 8 bytes below the stub); the 6502's
  `asm_prof` store is guarded; `DEFAULT_CPU` missing is a `.fatal`.
  m65 29 621 → 29 611 B, 6502 19 949 → 19 947, 6510 unchanged.  The
  original entry: (S3, the Maintenance pass): `kernal_out`
  is read only under `.ifdef PLATFORM_C64` (mem.s) — on m65 its base-page
  byte `$8C` and three stores are dead (`.ifdef` them: one base-page byte
  freed); ~~`scr_src` is unused on m65~~ (gated to the C64 in e3a75f6,
  Code review 2); `asm_prof` is stored on c64-6502 and read on no path
  of that build (asm_line.s:413; guard the store, −2 B).  And main.s's
  `.ifndef DEFAULT_CPU` / `DEFAULT_CPU = 1` is dead (the Makefile and the
  harness always define it) and disagrees with every build's 0: delete it
  or make it an `.assert`.

### Bugs — both platforms

- [x] **Behavioural — a refused copy sets the mark's high byte to
  `$FF`** — **fixed 2026-11-29**: a refused copy returns without
  `_view_fix`; TestClipboardFullBuffer reads the mark and the line as
  words (it read one byte each, which hid it).  The original entry: (fidelity prover C, 2026-11-29; reproduced live by the lead:
  `ed_mark1` `$03F0` → `$FFF0`).  `@copy` runs `_view_fix` on a
  refusal too, which writes `$FF` to `sel_m0+1` to force the redraw,
  and the refused exit restores `ed_mark1` from `sel_m0`.  editor.md
  (a refused copy keeps the mark).  test_editor.py's
  `test_a_refused_copy_keeps_the_undo_and_the_mark` reads one byte
  (`cell`), not the word.  Own CDD cycle.

- [x] **Behavioural — the save line of a one-byte segment saves 8 K**
  — **fixed 2026-11-29** in `s`: an end equal to the start is one byte
  (inclusive), only an end below it a length; 0 B (the comparison's
  direction).  Test: test_repl_disk.py `test_save_end_equal_to_start_is_one_byte`.
  The original entry:
  (the manual prover, live on both; the lead's rerun on the C64).
  `.org $2000` / `main: rts`, `a`: `; org 2000-2000 1b` and
  `2000:s "out" $2000` — an end equal to the start is a length
  (repl.md § `s`, end ≤ start), so RETURN saves `$2000` bytes.  The
  line for a one-byte segment needs a form `s` reads as one byte (a
  length of 1, or the rule `end < start`).  Own CDD cycle.

- [x] **Behavioural, low — a break whose frame wraps past `$01FF`
  misreads the registers** — **closed 2026-11-29**: on m65 such a break
  now ends the session with `;!stk 0` (f5750d9: every SP at `$28` or
  below); on c64 the misread is a stated limitation of the contract's
  out-of-contract case (userland_contract.md § 4: "the kernel only
  warns", the warning printed) — a wrap-safe read costs 8 B of resident
  code, and the 6510 has 6 B left in its 79 blocks.  The original
  entry: (the edge probe, live on both): SP `$00`–
  `$07` reads `pc`, `x`, `s` from `$01xx,X` without the page wrap
  (`save_userland_state`, main.s's capture); on m65 SP `$02`–`$07`
  also loses `;!stk`.  The program is out of contract (the kernel
  only warns); the warning should not be lost.

### Bugs — C64

- [x] **Behavioural — `.res nosuch, 1` is two errors, not one** —
  **fixed 2026-11-29**: `_vocal_fwd_err`'s pass-1 path marks the
  directive as having reported (`dec _dir_errs`), so the line-end check
  leaves the rest alone; +3 B.  Test: `test_a_directive_with_a_symbol_defined_nowhere_is_one_error`
  (`.res nosuch`, `.res nosuch, 1`, `.align nosuch`).  The original
  entry:
  (asm_src.md § `.res`: a symbol defined nowhere is reported once):
  pass 1's `_eval_strict` drops the directive and returns without
  counting, so process_line's line-end check then reports `bad val` at
  the `,`.  Reproduced (asm_src test bundle); `.res nosuch` alone is one.

### Decisions (the operator's)

- [x] **Decide — `C` on m65 repaints every row in the new foreground**
  — **decided 2026-11-29** (operator: the docs follow the code): one
  flat repaint; repl.md § `C` and README § Themes say so.  The
  original entry:
  (the deep read of screen.md, live: after `d $2000`, `C 00 06 0e`
  leaves every row 14).  repl.md § `C` says the rows already coloured
  keep their colours until they are drawn again; `cmd_color` calls
  `restore_colors`, whose `colour_fill` covers the colour RAM.  The
  operator's call: the doc's (rows keep their highlighting) or the
  code's (one flat repaint).

### Test gaps

- [x] **The editor's sequence model clears the mark on a refused key**
  — **fixed 2026-11-29**: `Model.key` restores the mark when the key
  is refused; the hand-run search, seeds 0–11 at 40 lines × 200 steps,
  passes.  The original entry:
  (the edge probe, 2026-11-29): `editor_seq.Model.key` drops the mark
  before it knows the key is refused, so seeds 3 and 11 of the wider
  hand-run search fail where the editor is right (editor.md: a refused
  key keeps the mark); the suite's one seed never reaches it.  With
  the model fixed, seeds 0–39 pass.

- [ ] **Tests-as-corpus (S2 of the Maintenance pass, 2026-11-28):**
  `test_on_the_breaks_tail` samples unpatch_all's steps 25–83 strided
  and 74–82 not at all, and cannot tell the byte-before-flag order from
  the other (an ignored NMI returns into unpatch_all either way) —
  sample to unpatch_all's return, drop the order citation or add a test
  that re-enters unpatch_all; the NMI sweeps never assert *where* a run
  may break (take the reference trace's first `$40` step and assert
  the broken set); `test_a_programs_nmi_handler_is_not_reached_during_a_break`
  cannot observe the handler (make it `INC $1700 · JMP (old)` and
  assert the count); the `;!map` test's `m 8000` cannot fail (both maps
  leave block 4 unmapped: compare `um_map` with the premise);
  `test_an_nmi_that_ends_the_session_arms_the_stop_cooldown` asserts the
  cell, not the swallowed STOP; `test_c64_border_code_lies_below_basic_rom`
  checks a range, not the segment, and misses `_rtu_body`; the three
  SYSFLAGS tests never read back their dirtying write; the sweeps'
  step loops have no cap and pytest no timeout;
  `test_bundle_is_stale_when_an_inc_file_is_newer` passes vacuously
  (the empty stamp); `TestMemCmdErrors._image` cannot see two of its
  three cases' writes; and the relayed list (test_cse_io's PLOT mock,
  test_gap_buffer's untested-cell asserts, TestExprErrorStr,
  test_asm_err's `kernal_bank_in`, test_size_trend's bound,
  TestExportedConstants, TestBpCount, five docstring pointers to missing
  sections, test_editor's `$1400` floor, the m65 harness's hard-coded
  `STUB_BASE`, `test_m65_break.py`'s `still`, the bank-4 gate case).
  Not read by anyone yet: test_kernel_transition.py from line 640,
  test_m65_debugger.py 140–440 and 720–960, the rest of test_loader.py,
  tests/emulator's flat, map-record, step and help files.

- [ ] **Two probes** (S4): (a) c64 — `cse_nmi_handler`'s RESTORE-alone
  path never reads `$DD0D`, so a CIA2 NMI (KERNAL RS-232) is never
  acknowledged and `/NMI` may stay low: RS-232 under CSE and RESTORE
  afterwards (C64Emu); (b) m65 — a map with block 7 unmapped and `$D030`
  putting the ROM at `$E000` keeps the KERNAL while block 6 shows the
  I/O: a false `;!map`? (Tier X).

- [ ] **The re-review's gaps (2026-11-28; Phase V):** listed at § v1.1
  — plan › Phase V, *Test gaps found by the re-review*.

- [ ] **M65Emu's jiffy clock is not usable on m65** (possibly stale:
  `tests/integration/test_m65emu.py`'s
  `test_jiffy_tick_runs_the_kernals_frame_work` runs the KERNAL's
  handler with the clock on, and test_m65devices.py pins the latch's
  acknowledgement, 675d795 — re-run the 70 000-step case before
  closing; the Maintenance pass of 2026-11-28).  With it on, the
  KERNAL's IRQ handler re-enters (it runs with `I` clear and the
  latched raster bit raises the IRQ again) and the stack runs away
  within ~70 000 steps (3.E77D on 920421, 3.E656 on 920413); an `o`
  step with the clock on never returned (A2, 2026-11-27).  No m65 test
  enables it; an IRQ-driven test runs in Tier X until the harness
  acknowledges the latch.

### Latent

- [ ] **Latent — a refused undo of a last-lines cut drops the
  clipboard and sets `ed_dirty`** (fidelity prover C, live with a
  poked undo record; a key sequence that reaches it not shown).
  `@u_eof` inserts a CR before `@put`; in a full buffer the insert
  grows into the clipboard and drops it, `@put` is refused, the CR
  taken back.  editor.md: a refused undo changes nothing.  Reach first,
  then fix.
  **Not reached by keys (2026-11-29):** the sequence that should reach
  it — a full buffer (TestClipboardFullBuffer's), the mark, UP, C=+X
  of the last two lines, C=+Z — is refused before the CR's insert (the
  documented refusal, editor.md § Undo: "the room the cut freed can be
  a page short") and keeps the clipboard; only the prober's poked undo
  record passes the check and reaches the insert.  Fix when a key
  sequence reaches it (a room check before `@u_eof`'s `gb_insert`).

- [ ] **`io_puthex2` writes past the last column.**  It stores its two
  digits at Y and Y + 1 with no bound, so a hex pair started in the
  last column puts its second digit into the next row's first cell
  (`io_putc` clamps, `io_puthex2` does not).  Both platforms.  Found by
  P2's geometry inventory, 2026-11-19.  Own CDD cycle.
  Unreachable today (2026-11-20): every caller's hex pair ends by
  column 38 in 40 columns and by column 70 in 80 (`m` rows, `r`, `?`,
  `d`), so no pair starts in the last column — the verdict `@putc_inv`
  got in P3.  Bound it, or close it with a reopen condition, when a
  caller can reach the last column.

### Docs

- [ ] **A ca65 warning on every C64 assembly of debugger.s** (seen
  2026-11-29, since 969cace at the latest): the unnamed label `:` at
  debugger.s:597 is referenced only under `PLATFORM_M65` (the prefixed
  opcode's `bne :+`), so the C64 builds print `No reference to unnamed
  label`.  A `:` inside the m65 block silences it at 0 B.

- [ ] **The 2026-11-29 Maintenance pass's leftovers:** src/help.txt's
  `d` line without `[addr]` (help.txt is the PRG's text: a cycle with
  its size), the bare `.` and the TAB key not in the help;
  template conformance (repl.md's intro before Owned files,
  editor.md's Depends-on placement, asm_src.md's Caveats subsections,
  hilite.md's Test contract after its grammar, debugger.md's framing
  without Purpose, zp.md without Depends-on and its BSS claim, the
  bold-paragraph routine entries in screen.md, the plain *Also in Tier
  X* paragraphs); the m65 `vic_reset` order stated in full in both
  screen.md and platform_layer.md, log.md's palette indices; the `$0E`
  `BSOUT`'s stated reason (the pointer is written after `$D018`);
  hilite.md without a clause for the overflow indicator's colour;
  editor.md without one for C=+X on an empty buffer; `hl_user`
  exported without an importer; § Bugs' preface ("fixed bugs are under
  § Records") against the struck entries kept here.

- [ ] **The Maintenance pass's leftover doc work (2026-11-28):** about
  sixty `file.md § Section` references in prose without a link (their
  sections exist; mechanical); first-mention links for the CSE map, the
  user map, the resident stub and the bank state in
  design_cse_as_kernel.md § 4, `flat address` and `bank state` in
  breakpoints.md, `stop_cooldown` in help.md, the CPU lens in
  testing.md, the break panel in README; the glossary's orphans
  (*Solitary unit testing*, *behavioural module*, *PETSCII folding* →
  *case folding*, *derived* / *verbatim name*, *mnemonic hash* /
  *suffix*, *TDD Principle*) and memory_design.md's second glossary of
  segment names (fold CODE and KHIGH into glossary.md); editor.md's
  internal-functions table (`skip_gap_scr`, `st_hex4`,
  `render_current_row`, the `_ed_scr_*` setters …); cse_io.md's m65
  `_io_col` in its clobber lists and `_io_scr_setup`'s callers;
  hilite.md, the prefixed one-cell word (`lda #i` colours `#i` as a
  symbol — descriptive, or the doc's rule is the intent: the operator's
  reading); the in_userland encoding restated in six docs (link to
  userland_contract.md § 1 instead); `LINE_MAX` 39 / 79 in seven docs
  (settle its owner); `dev/audit_phase_markers.py` misses letter phases
  (`Phase [A-Z]`).

Defined scope, needs work.

## Bugs

Open bugs are filed in [§ Pre-release](#pre-release) (2026-11-29);
this section keeps the fixed entries, by where they bit, until they
move to [§ Records](#records).  The 2026-11-21 Quality Sweep's 21
findings are all fixed (§ Records › Fixed bugs), as are the 2026-11-26
sweep's ([CDD Log](cdd_log.md)).  Each entry here was
reproduced live (C64Emu / M65Emu) or confirmed in the source, as
marked.

### C64

- [x] ~~**Behavioural, both platforms — `d` took no address while `j`,
  `@`, `b` and `m` take one**~~ (operator, a MEGA65, 2026-11-29: "`j
  main`, `m main` accept expressions, `d` does not — why?"; by
  specification only: repl.md's row said "takes no arguments").
  **Fixed 2026-11-29:** `d [ADDR]` — the expression `j` takes (`d
  main`, `d $2000`; m65 `d 4.2000`), bare `d` at `cur_addr` as before;
  the parse is `addr_arg`, the resident half of the transfers' cold
  `hft_addr` (`h`, `f`, `T`), which now calls it — one address-argument
  reader for all four.  +14 B on each build (6510 20 367 → 20 381,
  6502 20 099 → 20 113, m65 29 898 → 29 912; no block crossed).
  Tests: test_repl.py `test_d_takes_an_address_expression` (`d
  $1000+2`); test_m65_repl.py `test_a_walk_carries_into_the_next_bank`
  gains `d 4.ffff` — both red before.  The note this left — `m 2000`
  read four hex digits as hex, `d 2000` as decimal — is the next
  entry's cycle.

- [x] ~~**Behavioural, both platforms — `m 2000` was `$2000` while
  every other argument reads 2000 as decimal**~~ (the operator's rule,
  2026-11-29: a number reads the same in every argument, and every
  command with an address positional shares one parser).  **Fixed
  2026-11-29:** `cmd_mem`'s first word is two hex digits (the edit
  bytes) or else `addr_arg`'s expression, on both platforms — the
  four-hex-digit branch and the C64's "not an expression" rule went,
  and so did `m (cafe)`'s need for parentheses; `m 2000` is decimal,
  `m $2000`, `m main`, m65 `m 4.2000` as before, `m main a9 00` edits
  there.  The readers now: `addr_arg` (`m`, `d`, `h`, `f`, `T`) and
  `try_addr_or_err` (`@`, `b`, `j`; the same plus the end-of-line
  check); `is_hex4_at_ptr1` / `parse_hex4_ptr1` serve the row prefix
  `AAAA:` alone, which reads by its shape as the rows print it.  −3 B
  on the C64 builds (6510 20 381 → 20 378, 6502 20 113 → 20 110), m65
  29 912 unchanged.  Tests: test_repl.py
  `test_m_takes_the_same_address_expression` (`m 2000` → `07d0:m`, `m
  $1000+2`), test_m65_repl.py `test_m_address_is_the_shared_expression`
  (`m 2000`, `m 2000 66`) — both red before; the flat-label test and
  thirteen `m HHHH` typings rewritten as `m $HHHH`.  README's `m` row,
  repl.md's row and § Banks.

- [x] ~~**Both platforms — `$ dev` had a decimal parser of its own**~~
  (the survey after the `m` cycle, 2026-11-29: the one number argument
  left outside the expression evaluator — a hand-rolled digit loop with
  its own overflow pin).  **Fixed 2026-11-29:** `$`'s device is
  `try_expr_or_err`'s expression, as `B`'s — `$ 9`, `$ 8+1`; 4–30 sets
  `cur_device`, any other value keeps it (256 and up by the high byte),
  an expression error lists nothing, trailing garbage is `;?syntax`;
  the digit loop is gone.  −52 B on the C64 builds (6510 20 378 →
  20 326, 6502 20 110 → 20 058), −87 B on m65 (29 912 → 29 825).
  Tests: `TestDirDevice` gains `$ 4+5` → 9 (red before) and `$ nosuch`
  → kept.  repl.md § Directory listing and the single-expression
  contract's list, README's `$` row.

- [x] ~~**Behavioural, both platforms — every redraw re-reports the last
  break**~~ (operator, a MEGA65, 2026-11-29: with a session stopped at an
  NMI, ESC 4 / 5 / 8 print `; nmi at …`, the `r` row and the next
  instruction again, as if the program had been broken into once more;
  round 1 saw the same from RUN/STOP+RESTORE at the prompt, `; brk 1
  at $2007` again, and 4a036bf documented it as the redraw's
  behaviour — README § Recovering the display, the RUN/STOP+RESTORE
  paragraph).  Confirmed in the source: `cse_refresh` (CLR, `R`, the
  kernel-mode NMI, m65 ESC 4 / 5 / 8 after `screen_mode_set`) falls
  into `main_loop_top`, whose `@check_post_run` runs
  `post_run_cleanup` when `dbg_reason | step_state |
  run_user_pending` ≠ 0 — and a live session keeps `dbg_reason` set,
  so the panel is printed by every redraw, not only on the return from
  userland the code's comment names (`run_user_pending` is that
  signal; the `ora dbg_reason` / `ora step_state` are the suspects:
  which of `handler_finalize`'s entries — a break, a `t N` chain's
  steps — reach `main_loop_top` with `run_user_pending` already
  consumed is the cycle's Step 2 question).  Desired: a redraw shows
  the prompt alone, the session kept (`r` shows the registers), and
  README's two sentences on the redrawn panel go.  Both platforms:
  the same dispatch on c64 (CLR, the NMI at the prompt).  **Fixed
  2026-11-29:** `@check_post_run` tests `run_user_pending` alone — the
  two `ora`s went; every return from userland (a break, a clean exit,
  a step chain's end: its steps resume inside the handler, the flag
  still set) carries the flag, every redraw reaches the pass with it
  consumed (main.md § main_loop_top, § cse_refresh; README's two
  places).  −5 B on each build (6510 20 372 → 20 367, 6502 20 104 →
  20 099, m65 29 903 → 29 898; no block crossed).  Tests: C64
  `test_clr_keeps_the_session` asserts no `; brk` row after CLR; m65
  `test_esc_mode_with_a_session_shows_the_prompt_alone` (ESC 5 at a
  break: the prompt alone, `c` resumes) — both red before.

- [x] ~~**Behavioural, both platforms — refused editor operations change
  state**~~ (the Maintenance pass 2026-11-28, reproduced in C64Emu; editor.md
  § Keystroke dispatch: "refused" means `io_blip` and nothing changes):
  (1) a refused C=+X (the clipboard would reach the floor) moves the
  cursor to the line after the selection and clears the mark
  (editor.s `@cut`: `_sel_bytes` runs before `gb_clip_copy` refuses);
  (2) a refused C=+Z moves the cursor to `UNDO_REC`'s line (`@u_do`'s
  `@u_line` before `@put`); (3) a refused character, INS, TAB or
  RETURN's tab drops the clipboard and grows the buffer a page
  (`_ins_capped` → `gb_insert` → `gb_ensure_room` before the cap's
  take-back), so a later C=+Z of that cut is refused; (4) a refused C=+C
  zeroes `ed_undo` and clears the mark.  The status bar shows the old
  position after (1) and (2).  Unsure, the operator's reading: an
  ignored key (F7, `$01`) clears the mark (`_mark_policy` runs before
  dispatch) — a bug, or the table's "Ignored" should say "the mark
  cleared".  Probes: the pass's maint_B repro1–4.  **Fixed 2026-11-29**,
  all five, "refused or ignored: nothing changes": (1) `@cut` keeps
  the cursor's place (`_here`) and goes back on a refusal, and clears
  the mark only when the lines go (`_sel_bytes` no longer clears it);
  (2) `@u_do` keeps the place at its entry and every refusal exits
  through `_goto` (`@put` no longer keeps a place of its own: paste
  keeps it); (3) `_ins_capped` measures the line's width *before* the
  insert — the cursor's column (`visual_col`: RETURN's indent comes
  before `ed_cur_col` is set), the byte's column after it (`next_col`),
  the rest of the line (`line_vwidth_from`, `line_vwidth`'s new entry)
  — and inserts only within the cap, so a refused byte never grows the
  buffer or drops the clipboard; `cursor_line_vwidth` is gone; (4)
  `@copy` ends the undo and the mark only when the copy happened; (5)
  the operator's call taken as the rule: the dispatcher's `@ignore`
  exit (the ignored keys, and `@reject` falls into it) puts the
  snapshot's mark back.  Tests (test_editor.py, `TestClipboardFullBuffer`
  and editor_clip.py): a refused cut keeps the cursor and the mark, a
  refused copy the undo and the mark, a refused undo the cursor, a
  refused insert grows nothing and keeps the clipboard, an ignored key
  keeps the mark — all red before.  editor.md: § Keystroke dispatch's
  rows, § Clipboard and line moves (the mark, Undo), § Long lines, the
  helper table.  +20 B on each build (6510 20 327 → 20 347, 6502
  20 059 → 20 079, m65 29 946 → 29 965): the m65 PRG crossed its
  117-block ratchet by 13 B, and the operator raised the budget to
  **118 blocks** (≤ 30 208 B; test_size_budget.py) — the Code Review
  round of the colour code took them back (116 blocks, d673728).

- [x] ~~**Behavioural, the docs disagree — `#` as a trailing comment.**
  addr_mode.md says `#` after a complete operand ends it like `;`;
  assembler_syntax.md says `;` is the only comment marker.  The code
  accepts `#` after IMM, ACC, the indexed and indirect forms and ZPREL
  (`_au_check_end`), refuses it after bare ZP/ABS and `($42)`/`[e]`
  (`_au_is_end`): `lda #1 #c` assembles, `lda $12 #c` and `nop #c` are
  errors.  The operator decides which doc states the rule; the code then
  follows it.~~  Decided and fixed 2026-11-28 (the operator: `;` only,
  as the manual says): `#` is the IMM prefix and nothing else — after
  an operand, after a bare `A` or alone it is `;?syntax`; addr_mode.md
  follows the manual.  −8 B every build.  Tests: test_addr_mode.py's
  error cases (five failed before).
- [x] ~~**`.res` / `.align` with a forward count write their fill
  although the assembly fails** (`.res fwd` → `;?2: fwd ref`, 8 KB of
  fill at `$2000`); asm_src.md § Design states it, the user docs do
  not.~~  Decided 2026-11-28: documented, not changed — a failed
  assembly writes what its lines emit (only a `range` line writes
  nothing), the fill included; README § Source-assembly messages and
  assembler_syntax.md § `.res` / § Forward references say so.  0 B.

- [x] ~~**A program with `$01` = `$37` cannot break, exit or resume:**
  CSE's border code lies under BASIC ROM (`save_userland_state`
  `$A9BE`, `brk_stub` `$AA2E`, `_rtu_body` `$A9F8`).  Reproduced in
  C64Emu 2026-11-28 (the re-review).~~  Phase V, V1: fixed 2026-11-28
  (§ Records › Fixed bugs).
- [x] ~~**A resume runs with interrupts on;** an IRQ handler's
  breakpoint during the swap reaches `cse_recover` on the user's zero
  page (a cold start, or `buf_base` lost).  Reproduced 2026-11-28.~~
  Phase V, V2: fixed 2026-11-28 (§ Records › Fixed bugs).
- [x] ~~**A kernel NMI in `handler_finalize`'s tail leaves breakpoints
  patched, in a 6-instruction window for good.**  Reproduced
  2026-11-28.~~  Phase V, V5: fixed 2026-11-28 (§ Records › Fixed bugs).
- [x] ~~**A program's `$0314` handler runs on CSE's zero page at the
  prompt** (`inc $45` changed CSE's cell).  Reproduced 2026-11-28.~~
  Phase V, V9: decided 2026-11-28 — the program's responsibility
  (userland_contract.md § 5, *The compliance principle*; § 5.2).
- [x] ~~**`in_userland` is zero-page `$57`, inside the user's `$00–$7F`.**~~
  ~~A program that leaves `$57` = 0 before a BRK is taken for a kernel
  fault (`cse_recover` on the user's ZP); every program's `$57` reads
  `$80` after a resume and 0 in the image.  Reproduced in C64Emu
  2026-11-28 (the review).~~  Phase U, U1: fixed 2026-11-28 (§ Records
  › Fixed bugs).
- [x] ~~**RUN/STOP+RESTORE during a ZP swap corrupts CSE's zero page.**~~
  ~~The flag reads 0 for the ~3.5 ms of each swap; the NMI takes the
  kernel path onto a half-swapped page, the session is lost and the
  next `c` makes the user's bytes CSE's.  Reproduced in C64Emu
  2026-11-28.~~  Phase U, U2: fixed 2026-11-28 (§ Records › Fixed
  bugs).

### m65

- [x] ~~**The disassembly row's mnemonic column is three letters wide,
  and the 45GS02 has four-letter names**~~ (operator, a MEGA65,
  2026-11-29).  Confirmed in the source: `print_mne` (dasm.s) writes
  the three packed letters, then a bit digit (`rmb3`) or the Q suffix
  (`adcq`) when the name has one, then one space, and the operand
  follows — so a four-letter name pushes its operand one column right
  of the three-letter rows above and below it (`d`, the break panel's
  next instruction, `.`'s echo).  dasm.md § Caveats sizes `dasm_buf`
  for "up to 4 (mnemonic)" but no doc states the column.  Desired: on
  a build whose view has four-letter names (m65: the Q forms and the
  bit instructions; the 65C02 bundle: `rmb3`-class) the mnemonic
  column is four wide — a three-letter name is followed by two spaces
  — so the operands align; the C64 release builds (6502, 6510: no
  such name) keep three.  Cost: a few bytes in `print_mne`; every m65
  disassembly row in the tests gains a space (seven `AAAA:.  ` row
  assertions in integration and Tier X, test_m65_debugger.py and
  test_m65_step.py among them) — the cycle's Step 3 counts them.
  **Fixed 2026-11-29:** `print_mne` always writes the fourth column
  where the set has four-letter names (`MNE_DIGIT_LO`: 65C02, 45GS02)
  — the digit, the `q`, or a blank — then the space (dasm.md § Design,
  *The mnemonic column*; README's `d` paragraph).  m65 29 934 →
  29 937 B (+3); the C64 release builds unchanged (their sets have no
  such name).  Tests: the row literals with an operand gained a space
  (test_m65_repl.py: the 40-column `d` row is 39 wide now, `stq`,
  `ldq`, the cold `t` row); asm_dasm_runner.py's `insn_text` /
  `mne_width` give the dasm oracle the set's column, test_dasm.py's
  boundary cases and test_dasm_m65.py's prefix cases compare without
  the column's blanks.  A ca65 caveat met on the way, kept in the
  source: a `.ifdef` of a symbol the same `.proc` has already
  referenced reads undefined (the reference's local entry), so the
  fourth column is one conditional, nested, before the first use.

- [x] ~~**ESC 5 shows only 25 of the 50 rows on a real MEGA65**
  (operator, 2026-11-28: the screen cleared, 25 rows shown, CSE at 50,
  the prompt below the visible rows; ESC 4 and 8 fine; BASIC 65's own
  ESC 5 fine): `vic_reset` wrote xemu's recorded 80 × 50 set, whose
  character Y scale `$D05B` is `$01` — the real VIC-IV draws each text
  row `$D05B` + 1 raster lines a character line, so V400's 50 rows need
  `$00`; xemu ignores the register.  Registers read on the device
  equal xmega65's otherwise; `m 00` at `$D05B` gave the 50 rows.~~
  Fixed 2026-11-28: 80 × 50's `$D05B` is `$00` (screen.md §
  vic_reset; the recording stays xemu's, test_m65_display.py's
  `HARDWARE` corrects it).  0 B.  xmega65 draws 80 × 50 the same
  with either value (screenshots).  Tests: test_m65_display.py's two
  80 × 50 `vic_reset` cases (red before).

- [x] ~~**A program's CIA2 NMIs stop for good after its first break**
  (found writing the hardware tests, xmega65, then on the operator's
  MEGA65, 2026-11-28: a CIA2 timer at 1 kHz through the program's
  `INMI` hook, which reads `$DD0D` and chains to CSE's): at the prompt
  the timer fires into CSE's NMI entry (`INMI` is CSE's then), which
  never reads `$DD0D`, so CIA2 holds /NMI low and no edge comes again
  — not the program's timer, not RUN/STOP+RESTORE.~~  Fixed
  2026-11-28: `PLAT_TO_USER` reads `$DD0D` inside its hold, under
  CSE's port and `$D030`; the event raised at the prompt is lost, the
  next one is the program's (userland_contract.md § 2 On m65,
  *Compromised*).  +3 B (m65 29 900 → 29 903, block 117); c64 not
  affected (its `INMI` stays the program's at the prompt).  Test:
  test_m65_debugger.py `test_a_resume_lets_go_of_a_cia2_nmi_raised_at_the_prompt`
  (failed before); xmega65: the count runs on after `c` (7 949 →
  23 843 in 4 s), before the fix it stayed.  While CSE has the machine
  the line stays held, so RUN/STOP+RESTORE's redraw at the prompt does
  nothing until the next run.  **On the operator's MEGA65, 2026-11-29**
  (the round-3 disk, `t4nmi` and `t4own`): two more facts of the same
  class, both the program's, not CSE's, recorded in
  userland_contract.md § 5.1 — (1) a handler that passes its own NMIs
  on breaks on RUN/STOP alone (`; nmi at $e1d0`, the KERNAL's GETIN);
  a handler that serves them with `rti` does not; (2) a RESTORE tap
  stalls the program's CIA2 NMIs — RESTORE holds the line for the
  key's duration, CIA2's flag set meanwhile makes no edge, and CIA2
  holds the line until `$DD0D` is read (the tests' `k`; the freezer's
  resume) — serving or chaining alike; the emulators (edges only)
  cannot show it.  The round-3 verdicts: ESC 5 fixed, the last byte
  m65connect's extraction, the quit marker the reset's dismount, the
  y/n row fixed.

- [x] ~~**The `;!stk` warning's threshold is c64's on m65.**~~
  `post_run_cleanup` compares `reg_sp` with 64 on both platforms, but on
  m65 the kernel's 64 bytes must come from above `$0128`
  (userland_contract.md § 3): a break with SP in `$40–$67` gives no
  warning while the kernel's pushes reach the KERNAL's page-1 cells
  (the map record at `$011C` among them); N is off by `$28`.  From the
  source, 2026-11-28 (S4 of the Maintenance pass); compare with
  `$28 + 64` on m65, ~+4 B.  **Fixed 2026-11-29:** on m65 the headroom
  is `reg_sp − STACK_FLOOR` (`$28`, platform.inc; 0 for an SP among the
  KERNAL's cells), compared with the same 64 and printed as N
  (userland_contract.md § 4, repl.md § post_run_cleanup).  Test:
  test_m65_repl.py `test_stack_headroom_counts_from_the_kernals_cells`
  (SP `$5F` → `;!stk 55`; SP `$70`, 72 left, silent — the first red
  before).  Sizes in the status line.
- [x] ~~**The break entry has no hold:** RUN/STOP+RESTORE from the
  stub's `EOM` to `bank_state_swap`'s end hangs CSE or resumes with
  the port and map lost; RESTORE alone in the 45 instructions before
  `INMI`'s store runs a program's NMI handler under the CSE map.
  Reproduced in M65Emu 2026-11-28.~~  Phase V, V3: fixed 2026-11-28
  (§ Records › Fixed bugs); the stub's capture before its `MAP` stays
  a documented limit (userland_contract.md § 5.4).
- [x] ~~**The cooldown is not armed after an NMI-caused `;!stk 0` /
  `;!map`** (the held STOP opens the editor).  Mechanism confirmed
  2026-11-28; the symptom is Tier X's.~~  Phase V, V6: fixed
  2026-11-28 (§ Records › Fixed bugs).
- [x] ~~**After `;!map` / `;!stk 0` the monitor reads through the
  aborted capture** (`m 8000` shows CSE's bank 3).  Reproduced
  2026-11-28.~~  Phase V, V7(b): fixed 2026-11-28 (§ Records › Fixed
  bugs).
- [x] ~~**A flat write to a swapped cell's live copy is accepted** and
  kills CSE at the next IRQ.  Reproduced 2026-11-28.~~  Phase V, V8:
  decided 2026-11-28 — an alias reaches the copy (fixed), a flat
  address is the live cell for reads and writes (the user's own poke;
  repl.md *The swapped cells*).
- [x] ~~**Two hypotheses** (Phase V, V10): a false `;!map` for a program
  that `MAP`s the I/O in through megabyte `$FF`; a break with the
  stack in `$2000–$BFFF` writes three bytes into CSE before `;!stk 0`.~~
  2026-11-28: the first cannot arise (blocks 6 and 7 share the upper
  half's offset and megabyte: that map has no KERNAL, § 5.4); the
  second was real (ten bytes at `3.40EE–3.40F7`) and is fixed
  (§ Records › Fixed bugs).
- [x] ~~**`INMI` is not swapped as `IIRQ` is** (S6's hazard for a
  program's NMI handler in `$2000–$BFFF`; RESTORE alone at the prompt
  runs CSE's bytes).  From the source, 2026-11-28.~~  Phase U, U3:
  fixed 2026-11-28 (§ Records › Fixed bugs).
- [x] ~~**A missed `hyppo_get_mapping` goes undetected**: the I/O hidden
  by the program's `MAP` at a break leaves `um_map` stale and `c`
  installs it (the mechanism of b21c8dc's probe).~~  Phase U, U4:
  fixed 2026-11-28 (§ Records › Fixed bugs).
- [x] ~~**Three small ones**~~ (Phase U, U6; all settled 2026-11-28): ~~`peek_user`'s port test on
  the translated pointer~~ (U6a, fixed); `take_break`'s SPH test under
  `E` = 1 (U6b: refuted, recorded — the 8-bit stack's page is SPH); ~~the
  program's SYSFLAGS live at a kernel NMI before the hold~~ (U6c,
  fixed).

### Both platforms

- [x] ~~**CSE calls the KERNAL through the program's vectors:** only
  `$0314–$0319` (m65) / none (c64) are swapped, and `CHROUT`
  (`$0326`), `GETIN`, `SCRORG` go through the table — a program that
  redirects one sends CSE into the program's address at the break.
  Reproduced on m65 2026-11-28 (six entries into `$3100` under the CSE
  map); the same mechanism on c64.~~  Phase V, V4: decided 2026-11-28,
  option B — the contract's compliance principle makes it the
  program's responsibility; CSE cannot detect it.
- [x] ~~**A `;!…? y/n` question leaves older text on its row**
  (operator, on the MEGA65, 2026-11-28: `;!load? y/n` after RETURN on a
  recalled row): `query_user` cleared the rest of the row only after a
  "no".~~  Fixed 2026-11-28: it clears the row before the wait, for
  both answers and all six questions; 0 B every build.  Test:
  `TestQueryUserOutcomes.test_k_delete_source` with older text below a
  mid-screen prompt (failed on `y` before).

### Test gaps

- [x] ~~**The border's gaps (the review, 2026-11-28; Phase U):**~~ all closed 2026-11-28.  ~~no c64
  test writes `$02–$7F` through a break and `c`~~ (U1, closed), ~~and no c64 NMI sweep
  of the transitions~~ (U2, closed); ~~no program with its own
  `INMI`~~ (U3, closed); ~~no break with block 6 mapped~~ (U4, closed); **RUN/STOP+RESTORE
  while CBDOS has block 0 mapped to bank 1** — the vector fetch at
  `1.0318`, the stub at `1.1FA0` — ~~unverified: a Tier X probe during
  `l` in xmega65 decides whether it is fatal (then § 5.4 and disk.md
  say so) or guarded by the KERNAL's entry~~ probed 2026-11-28 (V10(c)):
  `s`, `$` and `l` never switch the map, both ROMs (§ 5.5, disk.md).
### Latent

Real in the code but unreachable today, or theoretical.

- [x] ~~**Close the `cse_refresh` micro-race on `run_user_pending`, and
  split the flag.**~~  **Closed 2026-11-29, the cheap way:**
  `refresh_body` clears `run_user_pending` with the rest of the
  interrupted work (+2 B c64, +3 B m65).  The cheap option's side
  effect — no redisplay of the panel on a redraw — became the
  specification on 2026-11-29 (59003b5: a redraw shows the prompt
  alone), so the split no longer buys anything; `@check_post_run`
  reads the flag alone since then, which made this the last way a
  phantom panel could appear.  Test: test_kernel_transition.py
  `test_a_refresh_drops_a_pre_empted_dispatch` (the flag set at the
  prompt, RUN/STOP+RESTORE: no panel, the flag 0 — red before) and the
  reset table's REFRESH cells.  The entry's analysis stays below for
  the record.  (*Split `run_user_pending` into pre-dispatch and
  post-return flags*, § Planned › Architecture, merged here
  2026-11-27.)  The byte (ZP `$36` on the C64) serves two purposes:

  - (A) "Command set MODE; needs userland dispatch" — written
    by `cmd_jmp` / `cmd_step` / `cmd_continue`, consumed by
    `run_line` (main.s), which clears it before `exec_line` and
    dispatches after it (`jmp return_to_userland` / `jmp
    restore_userland_state`); RETURN and a gate's `warm_cont`
    replay both run through `run_line`.
  - (B) "User code returned; needs cleanup" — same byte
    survives the RTI/userland round-trip; consumed by
    `main_loop_top @check_post_run` to fire `post_run_cleanup`.

  The A → B transition relies on the dispatch *not* clearing the
  flag.  Any caller that runs `exec_line` and then re-enters
  `main_loop_top` without dispatching conflates A as B — the rc4 bug
  shape (a+g+NMI+g produced a phantom brk because the warm-cont
  replay set A but no dispatch fired), fixed in 5bd916b by adding the
  dispatch ([§ Records](#records) › Fixed bugs, "BUG a+g+NMI+g
  phantom brk", for the audit chain).

  The race that remains: when kernel-mode NMI fires in the ~5–10
  cycle window between a command setting `run_user_pending` (e.g.
  `cmd_jmp.@run`'s `sta run_user_pending`) and `run_line`'s dispatch
  reading it, `cse_refresh` runs while the flag is set.  It falls
  through to `main_loop_top @check_post_run`, which interprets the
  flag as a "just returned from userland" signal and runs
  `post_run_cleanup` against `brk_pc=cur_addr` — phantom break
  display.

  Not exploitable in practice: the window is microseconds in
  idle code paths and the user can recover by typing the
  command again; since v1.1 B1 only RUN/STOP+RESTORE reaches
  `cse_refresh` from a kernel-mode NMI (RESTORE alone returns).
  But it's the only remaining path where the rc4 bug class can
  manifest, so worth closing.

  Two ways to close it:
  - **Cheap:** `lda #0; sta run_user_pending` in
    `refresh_body` (or in `cse_refresh` proper).  +4 B.
    Side effect: also clears the flag on legitimate RESTORE-
    after-userland-return cycles, suppressing any redisplay
    of break/regs that depended on the dual-purpose flag.
    The test that pinned the preserve-the-flag contract
    (`test_refresh_preserves_run_user_pending`) went in 675d795;
    add a test for the chosen contract.
  - **Comprehensive:** split the flag into `run_pending_mode` (A)
    and `run_returned` (B), each with a single writer-set, single
    reader-consume contract.  The dispatch (return_to_userland or
    restore_userland_state's prologue) sets `run_returned` and
    clears `run_pending_mode`; the handler/userland-return path
    leaves `run_returned` set; `@check_post_run` consumes it;
    `cse_refresh` clears `run_pending_mode` but not `run_returned`.
    Cost: +1 B (ZP on the C64), ~+10 B code.  The race window
    closes cleanly without affecting the redisplay behaviour.

  Recommendation: the comprehensive option rather than the cheap
  fix in isolation.

## M65 — open work (R7)

R7's slice 1 (the CPU layer), slice 2 (the platform layer) and slice 3
(banks) are done for the first release; their plans, rulings and
milestone records are under [§ Records](#records).

### The first release

The release bundle and the CI are done (v0.2; § Records › Done from
Planned and Ideas › Done — Architecture).

- [ ] **Walk the m65 build on a real MEGA65.**  The open questions O1
  (the `REL16` offset base) and O3 (the Q-mode edge rows), which
  xmega65 answered provisionally ([§ Open questions
  (hardware)](#open-questions-hardware)); the three screen modes' look
  (colours, the 80 × 50 font, flicker); real drive timing
  ([disk.md](modules/disk.md)).  Then [build_system.md § Release
  pre-flight](build_system.md#release-pre-flight).  The merge of `m65`
  into `main` and the tag `v1.0` are done (8ed5f98, 2026-11-24).

### Analysis and design

- [x] **A2. Zero page and low memory** (after P1; changes the
  userland contract).  Answered by P0's analysis: CSE's own base page
  (`0.1F00`), base page 0 wholly the user's and the KERNAL's.  Base
  page 0's split answered 2026-11-20 (operator; confirmed on M65Emu
  and in xmega65, both ROMs): `$0A–$8F` and `$FB–$FF` the user's,
  `$02–$09` and `$90–$FA` the KERNAL's
  ([userland_contract.md § 3 On m65](userland_contract.md#on-m65-memory-regions)).
  Still open: which cells of `0.0200–0.15FF` the KERNAL needs (a
  list for the user), and a private 16-bit stack (`E` clear) for user
  programs — what it costs, what it buys.  Output: a delta to
  [userland_contract.md](userland_contract.md) and
  [zp.md](modules/zp.md).
  **Done 2026-11-27** (the ROMs' code on 920413 and 920421, M65Emu
  traces, xmega65 fill-and-diff): the list is § 3's *Low memory*
  table (2 439 bytes of BASIC 65's free while CSE runs); the stack has
  200 bytes, not 240 (the KERNAL's cells at the page's bottom); the
  private stack is not built (~85 B for one in `0.0000–0.1EFF`; an
  Idea, § Ideas).  zp.md needs nothing.  Two bugs found, Phase S's
  S9 (`E`) and S10 (a break outside page 1).

- [x] **The hardware state across a break** (changes the
  userland contract; operator, 2026-11-24).  What of the machine's
  state CSE can and should capture when a program breaks into it and
  install again at the resume.  Today on m65 the bank state (`MAP`,
  the CPU port, `$D030`) is captured and the rest is tiered in
  [userland_contract.md § 2 On m65](userland_contract.md#on-m65):
  the VIC-IV is set back to text mode at every return (a program's
  bitmap, sprite and raster setup is lost; its palette is not touched
  — next item), the SID's gates
  are cleared, the CIAs and the interrupt timing are compromised.  To
  answer: which VIC-IV, SID, CIA, DMA and CPU-speed registers can be
  read back at all (the VIC-IV's are mostly readable, the VIC-II's
  and the SID's mostly not); what CSE's own entry writes; what a
  capture costs in bytes and in bank memory (a register image in a
  bank, not in the C64's budget); and how the NMI and IRQ vectors a
  program installs fit in (B1 settled only the NMI's chaining rule,
  [§ 5.1](userland_contract.md#51-nmi-vector-03180319-ram-fffa-ram-under-kernal-out)).
  The C64 side for comparison, where room decides.  Output: a delta
  to the state tiers of [userland_contract.md](userland_contract.md)
  and, if anything is captured, to [debugger.md](modules/debugger.md).
  **Done 2026-11-27** (probes per register group on M65Emu and in
  xmega65, both ROMs; widened by the operator to "are we covering
  every hardware state that we can and should be on the m65?"): the
  findings are Phase S (S5, S6, S8, and § 2's limits in S1).  Left for
  a later block, each ~16–35 B: the CPU speed put back at the resume,
  the program's I/O personality put back, the audio DMA paused while
  CSE runs.  Not done: the VIC-IV mode set saved (the REPL overwrites
  the screen anyway; hot-register reads unreliable).

- [x] **The display's state at the userland boundary, m65** (border,
  background, VIC-IV registers, palette; operator, 2026-11-27).  This
  is the operator's follow-up "revisit the entire border save/restore
  for the new platform" (2026-11-27).  Revisit
  the whole border/colour save and restore for the MEGA65, the
  display part of the item above.  Today (read from the source,
  2026-11-27): nothing of the program's display is saved — on every
  return to CSE `restore_colors` writes the theme's border and
  background over the program's, and `vic_reset` writes back the
  KERNAL's text-mode set (`$D011 $D016 $D018 $D031 $D054 $D058–$D065
  $D07B $D01A`), so `c` resumes the program with CSE's colours and
  modes; the palette RAM (`$D100–$D3FF`) and the palette bank select
  (`$D070`) are neither saved nor reset — a program that redefines a
  colour or switches the text's palette bank leaves CSE's screen (its
  theme, and the highlighting's colours 16–31) in that palette after
  a break, while the
  program's palette does survive the break and `c`.  The contract
  ([userland_contract.md § 2 On m65](userland_contract.md#on-m65)) says
  nothing of the palette.  To decide: per register group — border and
  background, the VIC-IV mode set, `$D070`, the palette RAM (768 B,
  one DMA job each way to a bank buffer) — saved at the break and put
  back at the resume, reset on the way in, or left as is; what CSE's
  own screen needs (at least `$D070`'s text bank, a cheap addition to
  `vic_reset`); the cost in bytes, cycles and bank memory; the C64's
  border and background for comparison.  Output: a delta to
  userland_contract.md § 2's tiers and, if anything is captured, to
  screen.md (`vic_reset`, `restore_colors`) and
  [debugger.md](modules/debugger.md).
  **Done 2026-11-27**: Phase S's S2–S4 (`vic_reset`) and S7 (the
  border, background and `$D070` captured).  The palette RAM is left
  as is and documented; a palette bank of CSE's own (~70 B) waits for
  a later block (§ Ideas).  The C64's "border save/restore" is CSE
  putting its theme back, not a backup of the program's; its `$DD00`
  gap is fixed (2026-11-28, § Records › Fixed bugs).

- [ ] **P-Q5.** Whether the source region's base (`2.4000–2.BFFF`,
  32 K, settled as P-Q1; slice 2's open design items under § Records)
  is only a build constant or also a run-time setting (the far
  pointers allow both).

### Keys

- [ ] **F9–F14 and the ALT combinations** do nothing in CSE
  (D-P2-7).  The MEGA letters are the C= letters (the editor's
  clipboard, find, go-to, page and undo keys; quote mode types their
  graphics), F1–F3 are v1.1 Phase D's, HELP opens the help popup
  (§ Records › Done from Planned and Ideas › Done — Features).
  F9–F14 reach `GETIN` as the codes of CTRL + P, V, Y, U, W and Z, so
  CSE cannot tell them from those ([platform_layer.md §
  Terminal](platform_layer.md#terminal)); the ALT combinations have no
  PETSCII.  Decide what they do; F4–F8 are an Idea (§ Ideas ›
  Keyboard & input).

### The m65 cartridge (later release)

- [ ] **The m65 cartridge** — not in R7's first release (operator,
  2026-11-19).  Its scope is *Later release: the m65 cartridge* under
  slice 2's P3 record, its facts A3's record ([§ Analysis
  tasks](#analysis-tasks-own-cycles-their-results-are-doc-deltas)).

### Shared files with bbbc64

- [ ] **bbbc64's shared-file contract.**  Since A1
  `dev/mnemonic_tables.py` is cse's own (per-CPU-set blocks, ca65
  only; the `--syntax acme` paths went with the old writers), and
  bbbc64's golden copies of cse's tables (pinned at cse 910d96d) no
  longer describe cse's output.  `hashes.py` is still identical in
  both repositories; `instruction_set.py` and `dasm_tables.py` have
  diverged since 2026-11-26 (89d987a, 72e4864, ff8082f).  bbbc64
  adopts the model in its own CDD cycle; its `asm_tables.py` holds the
  same profile-row logic for ACME.

- [ ] **Retire the hand-numbered profile scheme in
  `instruction_set.py`.**  `OPERAND_PROFILES`' index order, `cmos_bit`,
  `_CMOS_PAIRS`, `_BIT_OPERAND` and the `JMP`/`TRB`/`TSB`/`AHX` entries
  of `_BASE_OPCODE_OVERRIDES` no longer drive any table: the generator
  derives profiles, categories and bases from `instructions(view)`.
  `OPCODES` already lists every mode per mnemonic, so `MNEMONICS`
  could shrink to (key → category).  The file is shared with bbbc64 —
  own CDD cycle, coordinated with the item above.

### Stretch goal — CSE on the Open ROMs

Operator, 2026-11-18: supporting CSE on the Open ROMs on both
platforms is a stretch goal.  Both images are mirrored and pinned
([rom/README.md](../rom/README.md)): the C64 (generic) build as
`rom/*_mega.bin`, the MEGA65 build as `rom/mega65_open.rom` — the
project's only MEGA65 image, starting in its legacy (C64) mode, its
own native mode (`GO 65`) running on the same C64-style KERNAL with
no C65 jump table besides `PRIMM`.  Neither is a supported target
today ([memory_design.md § Target Compatibility](memory_design.md#target-compatibility)).

- [ ] **OR1. The C64 builds on the Open ROMs' C64 build.**  Which of
  the KERNAL internals and cells the C64 builds use
  ([platform_layer.md § Constants](platform_layer.md#constants), the
  c64 column) the Open ROMs provide with the same meaning; the gaps
  become a ROM variant of the c64 column in
  [platform_layer.md](platform_layer.md) (a define beside
  `PLATFORM_C64`, not a fork).  Tier I: C64Emu on
  `kernal_mega.bin` runs the platform-neutral suites.

  Known from the Ideas item this one absorbed (2026-11-20):
  MEGA65 Open-KERNAL compatibility (C64-compatible mode): the
  KERNAL's channel I/O is broken upstream (MEGA65/open-roms#116,
  #117; open as of 2026-11-20), so the floppy status is empty
  (shows `; `), and since 2026-11-20 `$` lists nothing — the C64
  listing streams through the channel to stop overwriting the
  workspace and the source (§ Records › Fixed bugs).  The LOAD-based
  listing that worked there is commit 10079b0's, for a ROM
  variant.  Native mode is roadmap R7.
- [ ] **OR2. The m65 build on the Open ROMs' MEGA65 build.**  Its
  native mode lacks `VECTOR`, `SETBNK`, `SCRORG`, `JSRFAR`,
  `VERSIONQ`, the `SYS` map and BASIC 65's banks; what the m65 seams
  would need there (a ROM variant of the m65 column: the C64-style
  vectors, the C64-style screen editor at 80 columns, its own bank
  layout) is the analysis.  The layer is shaped for it: a ROM variant
  is one more column of bodies under `.ifdef`, never a second copy.
- Both stay outside every milestone's gate; neither may cost a byte
  in the supported builds.

## CDD amendments pending

The amendment inbox: a CDD Log's suggested amendments and an Escape
Analysis's amendments are filed here, under their tier, and leave when
they land ([README.md § CDD Log](README.md#cdd-log)).  The landed ones
are under § Records › CDD amendments — landed.

Items are classified by **scope of applicability**, not by their
source.  *Universal* amendments tighten the CDD/TDD method itself;
*domain-class* amendments apply only to projects of a particular
shape; *project-specific* items belong to CSE alone.

### Tier A — universal

- [ ] **A18 — a contract's "No" row gets a refusal test** (the
  Maintenance pass of 2026-11-29; [CDD Log](cdd_log.md)): a region, a
  register or a state the program may not touch is tried by every
  command that writes memory, and each must refuse it.  CSE's own page
  on m65 was "No" in userland_contract.md and writable by `m`, `.`,
  `f`, `T`.

### Tier B — domain-class

- [ ] **A "Preserved: X" bullet gets a round-trip test on every
  platform the contract covers** (the userland border review,
  2026-11-28; [CDD Log](cdd_log.md), A2): a program sets X, breaks, and
  reads X back after `c`, as part of the bullet's TDD.
- [ ] **A transition-safety test (an NMI at every instruction) exists
  per platform** (the same review, A3); where one platform's window is
  longer, its sweep is the one that matters.  (A1 of that review, grep
  a mechanism's names at Step 5, is README § The CDD Method's *Old-fact
  grep*.)
- [ ] **A border review includes a "hostile legal program" pass** (the
  border re-review, 2026-11-28; [CDD Log](cdd_log.md), A1): for every
  machine resource the contract leaves to the program — banking, the
  vectors, the stack's page, the interrupt state — a probe sets it to
  a legal but unusual value and breaks.  The first border review had
  none and missed four severe defects the second found with it.
  Lands in README § CDD Code Review (or testing.md § The TDD Method,
  Principle 7's neighbour).

### Tier C — project-specific

- [ ] **Review agents run on Opus** (`model: "opus"`; the border
  re-review, 2026-11-28, A2): the briefs' interrupt-handler vocabulary
  stops Fable 5.1's filter.  Lands in README § CDD Code Review,
  *Discipline*, and the cdd-code-review skill.
- [ ] **C9 — TODO's entries have a shape the audit checks** (the
  Maintenance pass of 2026-11-29; [CDD Log](cdd_log.md)): every `- [ ]`
  / `- [x]` line opens a bold head, every bold run closes in its entry;
  `dev/audit_doc_structure.py`.  Two commits of 2026-11-29 deleted the
  next entry's head (dd17e6e, ce35b5a) and no audit saw it.
- [ ] **C8 — a new module's first phase ends *structural review
  pending*** (Code review 2, 2026-11-29; [CDD Log](cdd_log.md)): the
  line templates/module.md gives a port goes on a module written fresh
  too, set by the phase that creates it and cleared by the Code Review
  round that reads it whole.  Phase H's hilite.s and help.s carried no
  such line and lost 17 % and 23 % of their bytes to the first round
  that did.  Lands in README § The CDD Method, Step 7, and
  templates/module.md's *Status* line.

## Planned

### Docs

### REPL

- [x] ~~`=` command: define/query symbols from REPL.~~  **Struck
  2026-11-29** (operator, § v1.2 — roadmap › Not in v1.2): a new
  syntax path to maintain for little gain.

- [ ] `?` command: for values < 256, show the screen-code character
  interpretation alongside the hex/decimal/binary output.  The PETSCII
  half is done (v1.1 B7, a50acfa: the value's bytes as characters, as
  `m`'s column shows them).

- [x] ~~`m` address argument: accept an expression (`m screen+40`).~~
  **Done 2026-11-29** on both platforms (47e8193: `m` reads the one
  address expression every address argument is, decimal unless `$`;
  4096073: `d [ADDR]`).  On m65 done by slice 3's F5c (repl.md § Banks, 2026-11-20); the
  c64 keeps `m HHHH` until it is ported.
  Today `m [HHHH]` takes four bare hex digits only (`m $2000` is
  `;?syntax`), and `d` takes no address at all.  (Closed by mistake
  2026-11-20 and reopened the same day: the `try_expr_or_err` call
  read as `m`'s was `@`'s.)

- [ ] SID silence command.  Every return from user code already
  silences the voices (`hygiene_after_userland` → `PLAT_HYGIENE`:
  their control registers zeroed — voices 1–3 on the C64, the voices of
  all four SIDs on m65).  Still open: a REPL
  command, or a key chord, that zeroes every SID register
  (`$D400–$D418`, filter and volume too) on demand.

- [ ] Disk command channel: unified under `$`.  `$9` / `$ 9` already
  select the device (`@h_dir`, 4–30 into `cur_device`); left is
  sending a DOS command string (`$ s:file`, `$ i`, …).  Scratching
  files is one design question with it: a command of its own (`S`,
  with a confirmation) or `$ s:file`.

- [ ] SHIFT+RETURN in REPL: clear the repeat buffer (so the next
  RETURN starts empty instead of re-executing the last command) and
  open a fresh prompt line.  Useful for breaking out of a repeated
  `t`/`RETURN` stepping rhythm without having to type a cancel.

- [ ] `e` command: open editor at decimal line number (`e 42`).
  Centers the target line on screen as much as possible.  Ties
  into assembler error line numbers — assemble, see error at
  line 42, type `e 42` to jump straight there.  Inside the editor
  C=+G goes to a line since v1.1 Phase C (editor.md § Find and
  go-to); its line walk would serve `e`.

- [ ] `l`/`s` log line: always show the effective CBM DOS type
  (SEQ vs PRG) in the `; load/save "name"...` output.  Under the
  project-name refactor the on-disk name is derived (`stem` vs
  `stem.`) and the user should still see which classification path
  was taken when derivation was automatic.

### Debugger

- [ ] `t` into a `JSR` whose target is ROM (`$E000+`) steps over it,
  as designed — a ROM target cannot take the step BRK — but silently.
  Print a note (e.g. `; rom → over`) so the user sees why the step did
  not go in.  The same holds on m65 for `BSR`, `JSR (ind)` and `JSR
  (abs,X)` into ROM (`step_next_pc`, `@rom`).

- [ ] Fast turnaround in the BRK handler for long trace loops.
  Today every step iteration runs the full save/restore_userland_zp
  + save/restore_kernel_zp pair — four 128-byte ZP copies per
  break/resume cycle (`save_userland_zp` + `restore_kernel_zp` at the
  break, `save_kernel_zp` + `restore_userland_zp` at the resume; 14
  cycles a byte).  For `t 100`-class
  stepping the ZP churn dwarfs the actual user instruction cost.
  Opportunity: detect "we're mid-chain, no REPL code will run
  between break and resume, kernel ZP state hasn't been consumed"
  and skip the ZP swap entirely — keep user ZP live across the
  handler's chain body (step_next_pc doesn't touch user ZP, only
  reads abs/stack addresses).  NMI breakouts: if NMI fires during
  the fast-turnaround chain, fall back to the full ZP swap and
  longjmp so post_run_cleanup sees a consistent ZP view.  Consider
  a flag (`step_fast_chain` or similar) that save_userland_state
  tests to skip the ZP swap when set, armed by cmd_step's seed +
  the handler's chain path.  Expected saving: ~4 × 128 × 14 ≈ 7 K
  cycles per step iteration.  C64 only: the m65 swaps 2 bytes
  (`ZP_SAVE_LEN`; CSE has its own base page).

- [ ] Show wall-clock execution time on the `j`/`g` clean-exit
  panel.  Sample KERNAL jiffy clock ($A0/$A1/$A2, the TOD-style
  3-byte counter incremented by the IRQ at 60 Hz on NTSC,
  50 Hz on PAL) at userland entry (in `_rtu_body` just before
  the RTI) and again at handler entry (`cse_brk_handler`),
  store the delta somewhere the panel can read (e.g. a 3-byte
  `run_jiffies` slot).  Format on the DBG_RTS panel:
    < 1 s        → `Nms` (jiffy * 1000 / clock_hz, 0–999)
    1 s ..< 1 m  → `Ns` or `N.NNNs`
    1 m ..< 1 h  → `NmNs`
    >= 1 h       → `NhNmNs`
  Render as a tail field on the info or regs row, e.g.
  `; rts at $0800  3.4s` or `r pc:0800 ... s:ff  217ms`.
  Notes:
    - Jiffy clock wraps after ~4.7 days (24-bit counter at
      60 Hz) — fine for typical debug sessions; longer runs
      get `>4d` clamp.
    - PAL/NTSC detection, part of this item (the Idea *Detect
      PAL/NTSC at startup* merged here 2026-11-27): no build flag
      knows it; sample `$02A6` at startup (KERNAL sets 0=NTSC,
      1=PAL).  Today `$02A6` appears only as an `i` map row.
    - Jiffy clock pauses while the kernel runs (IRQ disabled
      during handler), so the delta excludes our overhead —
      only user code time is reported.  Good.
    - `t`/`o` step-result panels probably DON'T need this
      (single steps are sub-microsecond), but a `t100`-class
      batch could surface aggregate time.

### Help

- [ ] In-app help system (c64).  The m65 has one (HELP, done
  2026-11-21: [help.md](modules/help.md); § Records › Done from
  Planned and Ideas › Done — Features): `src/help.txt` generated
  into `src/help_text.s` by `dev/help_text.py`, its viewer in KCODE.
  On the C64 the text would live under the KERNAL (KDATA / KCODE in
  KHIGH, `$EF93–$FFF9`), not in the relocatable runtime; but the m65
  text alone is 2 088 B (its `HELP` segment) and KHIGH's room after
  KCODE is 541 B on the 6510, 822 B on the 6502 (2026-11-27), so it
  needs a
  shorter text, a text loaded from disk or more room (v1.1 A3).
  Paging output (§ Output) would pair naturally.

### Output

- [ ] Paging for commands that produce more than ~23 lines of
  output (`d`, `m`, `$`, assembler messages).  Pause with
  "more" prompt, any key continues, RUN/STOP aborts.  The rows of
  `d`, `m` and `$` end in `newline` (screen.s), not `log_line`;
  the line counter belongs in `newline`.

### Assembler

- [ ] Assembly `; ok` line: show symbol count (`; ok  NNN syms`).
  Needs `sym_count` (2B BSS) in symtab.s, incremented by `sym_define`,
  but only if the symbol didn't exist before.

### Editor

- [ ] Gap buffer shrink.  `buf_base` moves down as the buffer grows
  (`gb_ensure_room`) and back to `BUF_END` only on `k` or a load
  (`ed_init` → `gb_init`); deleting lines leaves it low, and the
  clipboard's `clip_base` and `workend` with it, until then.
  Shrinking on delete costs a copy of the text below the gap; decide
  whether `workend` is worth it.

### Tests and harness

(None open.)

### Size optimization

- [ ] **The § Code review's deferred list, filed** (it stood in a
  closed record without a checkbox; the Maintenance pass 2026-11-28):
  `_au_is_end`'s CR/LF test; `list_directory` taking the device from
  `cur_device`; the symbol table's struct-of-arrays layout (≈ −50 B, a
  5× faster probe); `FAR_BANK` without the megabyte clear where no
  `FAR_USER` reaches the pointer; `KC_BRANCH`'s detours; `asm_ptr` as an
  alias of `expr_ptr` (two ZP bytes); `pet_to_scr`'s two tails and
  `io_putdec`'s pointer add (−5 B); the m65's four JSR-variant OVER
  checks as one; `FAR_LDA` / `FAR_STA` thunks against the m65 asm
  sweep's speed gate; and H8's `io_colour` folded into `theme_fg`.  For
  a later Code Review round (none is queued).

- [ ] [main.s setup_interrupts] Four vector-write pairs (c64: IBRK,
  INMI, the NMI and IRQ RAM vectors; three handlers) could use a
  small helper or indexed loop.  ~0–4 B, not ~10: the NMI pair
  already shares its loads and the targets are not contiguous
  (`$0316–$0319`, `$FFFA`, `$FFFE`), so a loop pays for its tables.
  Re-estimate or drop.

- [ ] **CSE exit cleanup via KERNAL TIMB ($FE66)** (c64; the m65's
  `Q` is a Hypervisor reset).  Instead of `cse_exit_to_basic`
  hand-rolling `RESTOR`, the `$01–$7F` restore from `COLD_ZP`, `CINT`
  and `jmp (BASIC_WARM)`, do only what's ours to undo (the zero
  page, from `COLD_ZP`), then `jmp $FE66`
  (KERNAL's TIMB — "warm-restart" entry used by BASIC's
  STOP+RESTORE path).  $FE66 reinitialises I/O, resets vectors,
  redraws screen, and drops into BASIC READY.  CSE owns all of
  `$02–$7F` (BASIC's zero page), so the `COLD_ZP` restore stays;
  `$FE66` replaces only `RESTOR`, `CINT` and `jmp (BASIC_WARM)`
  (~8 B) and adds `IOINIT`.  Verify that
  the KERNAL routine's prerequisites (banking, stack shape) are met
  from our exit context.

- [ ] `exec_line` handler code sharing: inline `@h_*` handlers
  share common tail code (log_close, nl_clear, error paths).
  Factor into shared exit points.  `exec_line` was v1.1 A3's largest
  routine; 904 B now (6510).

- [ ] **Gate shape consolidation**.  Two gates are the same code: `j` / `g`
  (`cmd_jmp`) and `a` (`exec_line`) — a session check (`dbg_reason`
  ≥ `DBG_BRK`), `warn_if_debug`, `query_user` with the command's
  string, then `warm_cont` = 1 and `jmp cse_end_debug`, or the cancel
  (`j` also `cur_unstash`).  A shared helper taking the string saves
  ~10 B.  `l`, `k` and `Q` gate on unsaved edits and `R` asks
  without a warning; their continuations differ, and the old estimate
  for the three-gate form (~20–30 B, `cmd_asm` / `cmd_load` /
  `cmd_reset`) predates the current shapes.

### Architecture

- [ ] **ZP compaction (c64).**  *(From slice 1's A3b, 2026-11-20.)*
  CSE's C64 zero page is allocated up to `$7F` since v1.1 Phase F
  (`$02–$7F`, `ed_undo` the last byte) except seven bytes in holes
  left by retired cells — `$21–$22`, `$3F–$40`, `$43` and `$7A–$7B`
  (disk.s's old filename pointer) — held so later addresses stay put
  ([zp.md](modules/zp.md)); main.s's four one-byte cells took the
  holes at `$0F`, `$13`, `$2C` and `$36` (31d097e).  Compacting moves
  every later cell down and gives CSE one 7-byte block at the top for
  its next ZP needs.  It
  changes **nothing for user code**: the kernel swaps the whole of
  `$00–$7F` around every user run (`ZP_SAVE_LEN` = 128, fixed by the
  userland contract, not by CSE's footprint), so neither the swap
  buffers nor its cost shrink.  Cost: every moved address in
  [zp.md](modules/zp.md) and the module docs, both C64 PRGs' recorded
  hashes (a deliberate change), and the m65 base-page layout checked
  for any shared offset.  Until it runs, a new cell takes a hole (two
  of them hold a pointer); an eighth byte has no room either way.
  The other lever is
  `cur_project_name`'s 17 bytes at `$5E–$6E`: in disk.s BSS it
  costs ~8 B of code and frees 17 ZP bytes; about 40% of its
  accesses (`copy_stem_to_project`'s `(rp_ptr2),y` loops) gain
  nothing from ZP.

- [ ] **ZP swap: extend isolation to KERNAL screen-edit zone
  (`$C0-$FF`; c64 — on m65 the KERNAL's zero page is base page 0,
  CSE's its own).**  Today `save_userland_zp` / `save_kernel_zp`
  swap only `$00-$7F` between userland and CSE-kernel views
  (`ZP_SAVE_LO=$00`, `ZP_SAVE_LEN=128`, see [doc/modules/mem.md](
  modules/mem.md)).  The KERNAL screen-edit zone (`$C6/$C8/$CC/
  $CE/$D0-$F2`) is shared — userland code that touches any of
  these bytes (custom IRQ, screen tricks, tape state) leaks into
  CSE-kernel CHROUT and vice-versa.

  *C-split* design (analysed 2026-04-30 alongside the
  RESTORE-during-CHROUT bug fix, § Records › Fixed bugs): keep the
  existing `$00-$7F` zone, add a second `$C0-$FF` zone (64 B, two
  buffers → +128 B BSS).  Skip `$80-$BF` to avoid disturbing the
  KERNAL jiffy clock at `$A0-$A2` (continuously running across modes
  today; userland may rely on this) and tape/file scratch state.
  Cost: +128 B BSS, +~25 B code (second loop body), +~1 K cycles
  (≈1 ms) per userland↔kernel transition.

  Side benefit: provides a free generalisation of the rc1-fix
  Approach B (the same record).  Today `screen.s::kernal_screen_reset`
  resets a *fixed enumeration* of bytes (`$D5/$D9-$F1/$D8/$D4/
  $CE/$C6`); with C-split + a one-shot pristine snapshot
  captured at init, the kernel-mode NMI path could `restore
  kernel_zp` from that snapshot and recover *any* corrupted
  byte in `$C0-$FF` — not just the enumerated ones.  Eliminates
  the "did we list every byte CHROUT touches?" risk that was
  Approach B's documented weakness.

  The userland↔kernel state isolation was reviewed twice since
  (Phases U and V, § v1.1 — plan); not blocking on the RESTORE bug fix
  (B already covers it since v0.1).
  See § Records › Fixed bugs, *RESTORE-during-CHROUT*, for the full
  three-way A/B/C analysis that produced this entry.

- [ ] BSS optimization: collapse `disk_seq_bytes`/`disk_seq_lines`
  with `ed_save_bytes`/`ed_save_lines` (saves 4 B).

- [ ] BSS optimization: overlap `rp_next_hi` (repl.s, 2 B;
  `cmd_write`'s size) with `rp_hexbuf` (`cmd_dot`) (saves 2 B;
  `rp_next_lo` is ZP).

## Roadmap

Long-term milestones in dependency order.

### R1 — Compile-time CPU gating (done)

All CPU-specific code gated with `.ifdef`/`.ifndef` instead of
runtime checks.

### R2 — Relocating startup (done)

CSE runtime relocated to high memory (floating start, page-aligned,
ending at $CFFF).  Discardable loader at $080D copies CODE+RODATA
at boot.  Two-pass link auto-computes runtime start address.
Workspace at $0800, ~33 KB free.  Exomizer SFX compression for
D64 distribution (~38% smaller).

### R3 — Universal C64/C128 binary

Single PRG runs on both machines.  Machine differences are the
platform layer's seams ([platform_layer.md § The
seams](platform_layer.md#the-seams)); the C128 is a reserved third
column (`PLATFORM_C128`), added as bodies, not a refactor.  A
per-platform define means a separate build, not a single PRG: the
analysis picks one.

### R4 — 80-column VDC mode (C128 only)

Self-contained VDC display driver, same interface as VIC-II routines.

### R5 — Cartridge ROM (CRT)

Build target for at least one CRT layout.  Candidates: Ocean Type 1
(simple banked ROM, wide emulator support) or EasyFlash (2×64 banks,
writable, real-hardware friendly).  Dual linker configs — one for
PRG, one for CRT.  Instant boot, no loader needed.  R2 (relocating
startup) provides the foundation: CODE+RODATA already position-
independent relative to their link address.  The harness side
(C64Emu's REU and cartridge emulation) comes with it.

### R6 — Port C to asm (done)

All C ported to assembly.  cc65 C compiler eliminated.

### R7 — MEGA65 native support (first release done; CRT and hardware walk open)

Native MEGA65 platform target, separate from C64-compatible mode.
The MEGA65 is a much more capable machine (32-bit address space,
relocated ZP internals in native mode, VIC-IV) requiring bigger
adaptations than a compatibility shim.  Alongside C128 native
(R3/R4), this would be a distinct platform target with its own
screen driver and memory model.  Slice 1 — the CPU layer (assembler
and disassembler) — is done, its Phase B as slice 2's
P4: see [M65](#m65--the-45gs02-assembler-and-disassembler-r7-slice-1).
Slice 2 — the platform layer: a native MEGA65-mode program living
in the BASIC ROM banks, shipped as PRG and D81 (a MEGA65-style CRT
in a later release) — is done for R7's first release, P0–P5
(R7 — CDD Report in [cdd_log.md](cdd_log.md)); the CRT and the
hardware walks remain: see
[M65 slice 2](#m65-slice-2--the-mega65-platform-r7-platform-layer).
Slice 3 — banks: flat addresses, the program's map, far starts and
32-bit values — is done (F0–F5, 2026-11-20; [§ M65 › Slice 3 —
banks](#slice-3--banks), its report in the CDD Log), followed by the
pre-release bug round of 2026-11-20/21 (§ Records › Fixed bugs).
Slice 2 does the c64/m65 leaf-function isolation R3 asks for; R3
later adds the C128 to it.

## Ideas

Exploratory, not yet scoped.

### The machine state across a break (m65, after Phase S)

- [ ] **A private stack for programs** (A2, 2026-11-27): a program's
  stack anywhere in `0.0000–0.1EFF`, `E` either — `reg_sph`, the frame
  read through a pointer, `TYS` at every resume and warm start, `r s:`
  with four digits; ~85 B.  One anywhere the program maps needs the
  stub to leave the program's stack before its `MAP`: more than CSE's
  page holds.  No known need.
- [ ] **The rest of the hardware state** (the hardware-state analysis,
  2026-11-27), each its own cycle in a later block: the CPU speed bits
  (`$D031` FAST, `$D054` VFAST) put back at the resume, ~35 B; the
  program's I/O personality (`$D02F`'s knock) put back, ~20 B; the
  audio DMA (`$D711` AUDEN) paused while CSE runs, ~16 B, unprobed —
  the one place the SID policy and the m65 disagree: a looped sample
  drones on at the prompt as a gated voice would; `$D711` is readable,
  so this is a true round trip, to be recorded in xmega65 first
  (M65Emu does not model the audio DMA); a
  palette bank of CSE's own (the text bank copied to bank 2 at the
  cold start), ~70 B.
- [ ] **The SID stays as it is** (operator, 2026-11-28, the border
  review): the voices gated at every return, nothing restored — a
  player resumed with `c` plays on at its next gate-on.  The volume
  cannot be restored (write-only); the one option is `io_blip` not
  writing `$D418` (the blip at the program's volume, silent when the
  program muted the SID), −5 B.  Not wanted now.
- [ ] **A c64 round trip of the display registers** (the review,
  2026-11-28): the c64 build round-trips nothing but `$00–$7F`; the 7
  VIC bytes `vic_reset` writes, `$DD00`'s bank bits, `$0286` and
  `$D015` could be captured in `take_break` and reinstalled in
  `PLAT_TO_USER` for ~30 B, as the m65 does its display's selection.
  All of today's clobbers are documented as deliberate.
- [x] ~~**The assembler's deepest line on m65** reaches `0.0121`, 7
  bytes into the KERNAL's page-1 cells (userland_contract.md § 4);
  gate it (a lower nesting cap on m65) or leave it documented.~~
  Refuted 2026-11-28 (the Maintenance pass): measured on M65Emu, the
  deepest 75-character line takes 188 B from `$F1`, lowest byte
  `$0136` — the 208 B were the c64 bundle's figure, extrapolated.
- [x] ~~**A program's IRQ handler at the C64 prompt.**  The c64 build
  leaves `$0314` to the program (§ 5.2), so its handler runs on from
  the CIA timer while CSE has the machine — harmless (its code stays
  visible), but its VIC and SID writes fight the REPL's.~~  Not
  harmless (V9: it ran on CSE's zero page); decided 2026-11-28 with V4(B):
  the program's responsibility (userland_contract.md § 5, *The
  compliance principle*; § 5.2).

### Keyboard & input

- [ ] KERNAL keyboard CTRL combos: explore what key combinations
  the default KERNAL keyboard I/O delivers.  CTRL+key produces
  PETSCII control codes ($01–$1F) — identify which are usable
  without conflicting with KERNAL screen editor behaviour.  Known so
  far: CTRL+C is RUN/STOP's `$03`; CTRL+X and CTRL+V reach both
  platforms (`$18`, `$16`; the clipboard's P-C-1); CTRL+[ is ESC,
  `$1B`, typed on the C64 since v1.1 Phase G; on m65 F9–F14 arrive
  as CTRL+P, V, Y, U, W and Z (§ M65 › Keys).

- [ ] F-key bindings for F4–F8 in both REPL and editor (F1–F3 are
  v1.1 Phase D's: assemble and run, assemble-save-run, quote mode
  (Phase G); find and go to line are C=+F / C=+G).  Candidates:
  help, repeat last command, toggle hex/dec, disassemble at PC.

### Features

- [ ] **Programs in the unused part of the source bank (m65)**
  (operator, 2026-11-29, the m65 guard review): `2.4000–2.BFFF` holds
  the source text from its base up; the rest of the 32 K is free RAM a
  program could use — if the editor's status line showed where the
  text ends, so the user knows what is theirs.  Not now: the guard
  refuses banks 2–3 whole (repl.md § Banks), and there is room
  everywhere else (bank 1, banks 4–5, the Attic).  Needs: the status
  line's bound, the guard's exception, the gap buffer's growth rule
  against a program placed above it.

- [ ] **Editor undo / redo** (C=+Z / C=+Y; one level for the block
  operations is v1.1 Phase F, done; the journal and redo remain).
  Analysis of 2026-11-24: one level (the last cut, paste, swap or
  move) ~150 B — measured in Phase F: KCODE 227 B + 7 B resident on
  the C64; a journal of inserts and deletes, runs coalesced, undo and
  redo ~500 B plus the journal's RAM — on the m65 in the source bank;
  on the C64 it would need RAM the userland contract gives to the
  user (`$D3E8–$DFFF`) or KHIGH room.
- [ ] **Fuller (less abbreviated) messages on the m65** — declined
  for now (operator, 2026-11-25): the ~4 K of headroom in CSE's
  window (`3.2000–3.9EFF`, ~4.1 K free after the v1.1 code review and
  Phase H) is kept for new features.
- [ ] **m65: mount a D81 and browse the SD card from CSE** (§ v1.2 —
  roadmap, D1): `$ mount "name.d81"` on unit 8 or 9, `$ cd dir` on
  the card, a card listing — through the Hypervisor's DOS traps
  (`$D640`), whose call shape (setname, chdir, opendir / readdir,
  d81attach) is to be recorded against the Hypervisor's source before
  any code.  m65-only, hundreds of bytes; today the Freezer does it.
  Opens when the file family (A1–A5) shows a project outgrowing two
  D81s.
- [ ] **Multiple gap buffers / editor tabs** (operator, 2026-11-29,
  the v1.2 roadmap): more than one source open at once, switched by
  key.  Set aside — a bit much with the C64 in (a second buffer is
  workspace lost; the status line, the save gate and `a` would all
  need a notion of the current file); the multi-file workflow comes
  from `.inc` and `e N` (§ v1.2 — roadmap, A1 and L1) instead.
- [ ] `$` command: filter directory listing by filename glob.
- [ ] `d` command: show ASCII alongside disassembly (like `m`).
- [ ] `.` command: show help when mnemonic given without operand.
- [ ] Color command `C`: show color preview swatches.
- [ ] Disk I/O: timeout handling for unresponsive drives.
- [ ] REU support for large source files (C64Emu has no REU: § Roadmap
  › R5).
- [ ] Macro support: .macro/.endmacro.
- [ ] Conditional assembly: .if/.else/.endif.
- [ ] Include files: .inc.

- [ ] `.brk [n]` directive: emit a 2-byte BRK instruction (BRK
  opcode + signature byte).  Optional `n` is the signature byte
  (default 0).  Replaces the verbose `brk; .db $XX` pattern that
  the lazy-debug user-BRK workflow currently requires (see
  debugger.md § User BRK workflow).  Without `.brk`, the user
  must manually pair `brk` with `.db $XX`; forgetting the .db
  loses the next code byte to CSE's STEP_OVER / continue +2 skip.
  `.brk` makes the convention explicit and forgive-by-default.
  Use cases: `.brk` (default sig byte 0), `.brk $42` (custom),
  `.brk MARKER` (expression).  Single line in source maps to
  the canonical 2-byte BRK that matches CPU's RTI semantics.
  *(Demoted from Planned 2026-04-28: nice-to-have, not release-
  relevant — the manual `brk; .db $XX` pairing is documented and
  works.)*

- [ ] Assembler error display: show source line number + context.
  *(Demoted from Planned 2026-04-28: nice-to-have, not release-
  relevant — the current `;?LINE: message` row (`;?12: undef`,
  asm_src.md) carries the line number; the source-context preview
  is a polish item.)*

- [ ] CDD back-reference tracking: CDD Maintenance verifies code
  changes trigger doc updates for all covering documents.  The index
  exists: every file's owner is declared in an Owned files table and
  back-linked from the file (`Owner:`), checked by
  `dev/audit_doc_owned_files.py` ([README.md §
  Ownership](README.md#ownership)).  Open: a check that a change to
  an owned file touches its owning document (a commit-range audit).

## Records

Closed work, kept for its reasoning.  An open item a record mentions
is filed above.

### M65 — the 45GS02 assembler and disassembler (R7, slice 1)

**Branch:** `m65` (cut from `main` @ 910d96d, 2026-11-16).
**Goal:** the m65 platform's CPU layer — line assembler, source
assembler and disassembler for the 45GS02, with the 4510 and the
6502 as runtime alternatives (D-P4b-1; D-P4-10's 65C02 member
dropped) — built from the one
instruction set that serves every build.  The rest of R7 (screen driver, memory
model, KERNAL interface, debugger) is not this slice: it is
[slice 2](#m65-slice-2--the-mega65-platform-r7-platform-layer), the
platform layer.  **Order (operator, 2026-11-18):** Phase B and A3b
waited for slice 2's P0–P2 — the m65 build had to exist, boot and run
user code before the CPU layer was finished on it.  **Status
(2026-11-20):** Phase A done (A5 closed in slice 2's P5); Phase B
done as slice 2's P4; A3b moved to § Planned as a C64 item.

**Hard constraint (operator, 2026-11-16):** no change made for the
m65 target may make any C64 build bigger or significantly slower.
Tables grow only where the platform is m65.

**Rationale — one source, one format, sized per build.**
`dev/instruction_set.py` is the single source of every opcode fact
for every build (operator ruling, 2026-11-16).  Before Phase A two
consumers re-stated facts in hand-written code: `opcode_lookup.s` (five
exception steps, the `dir` bit, the zone-3 `ABY` conflict) and the
bit-slice decoder in `dasm.s` (`g1_mne`/`g1_mode`, the per-CPU
exception chains, `mode_len`, `dasm_mode_fmt`), plus `asm_line.s`'s
`_asm_oplen`.  A 4510 extension of either would add more of the
same — the 4510 defines all 256 opcodes and four new modes.  So both
move to a table format the generator derives completely, and every
build gets that format sized to its own CPU set:

- **Assembler — profile rows** (the design bbbc64 locked for cse to
  adopt — bbbc64 repository, `doc/asm.md` § Line assembler):
  `opcode = base ^ asm_delta[asm_row[pidx] + mode]` behind the
  existing mode-mask test.  Replaces `opcode_lookup.s`'s dispatch,
  `mode_offset` and `direct_opcodes`.
- **Disassembler — opcode map**: per opcode a mnemonic index and a
  mode, a 256-bit view bitmap per subset CPU view, generated mode
  lengths and formats.  Replaces the bit-slice group decoders; the
  operand formatter stays.
- **45GS02 prefixes** (`$42 $42` Q, `$EA` far) are modifiers on
  4510 single-byte rows, never opcodes: the assembler emits them in
  front of the looked-up opcode, the disassembler peels them before
  the map lookup.  Instruction length becomes 1–5 on the m65 build.

**Model for the m65 set (2026-11-16, `instruction_set.py` via exact
row colouring, 20 modes):** 36 profiles, 7 delta rows, ≈ 284 B of
masks + rows + index — an estimate; the set built in P4 step (3) has
45 profiles and 7 × 20 rows (its record below).  The C64 sets are built — see
*Measured* below.

**Baseline (measured 2026-11-16, fresh `make release` at 910d96d +
uncommitted docs; ca65 + `od65`, CODE+RODATA+KDATA bytes):**

| Build | PRG (unpacked) | asm_line | opcode_lookup + mn_asm_tables + mn_modes | dasm + dasm_tables | oplen_tbl | classifier + tables | addr_mode |
|---|---|---|---|---|---|---|---|
| c64-6502 | 20 790 | 394 | 224 + 80 + 60 = 364 | 1084 + 230 = 1314 | 64 | mn6 104 + 192 | 543 |
| c64-6510 | 21 232 | 394 | 364 | 1348 + 230 = 1578 | 64 | mn7 63 + 384 | 543 |
| c64-65c02 | 21 688 | 408 | 364 | 1731 + 230 = 1961 | 64 | mn7 63 + 384 | 543 |

**Measured after the assembler slice (release builds, 2026-11-16):**

| Build | PRG | Profiles × rows × row width | opcode_lookup + mn_asm_tables + mn_modes | asm sweep cycles |
|---|---|---|---|---|
| c64-6502 | 20 549 (−241) | 14 × 3 × 13 | 48 + 66 + 28 = 142 (was 364) | −4.6 % |
| c64-6510 | 21 028 (−204) | 22 × 4 × 13 | 48 + 87 + 44 = 179 | −4.3 % |
| c64-65c02 | 21 555 (−133) | 30 × 6 × 16 | 48 + 142 + 60 = 250 | −4.4 % |

Worst single case +0.5 %; all 6912 asm golden cases identical.  The
disassembler (A4) followed: see A4 below.

**Acceptance gates (Phase A, per C64 build):**

1. **Size:** the unpacked PRG is no larger than its budget — the
   baseline above, ratcheted down whenever a commit shrinks a build
   (`tests/integration/test_size_budget.py`).
2. **Speed:** over the exhaustive sweeps (every instruction-set row
   through `asm_line`; every opcode × every `asm_cpu` of the build
   through `dasm_insn`), total py65 cycles ≤ baseline, and no single
   case more than 10 % above its baseline.
3. **Behaviour:** both sweeps match the oracle derived from
   `instruction_set.py`, and are byte-identical to the baseline
   build's output except where the baseline disagrees with the
   oracle; each such case is a baseline defect, listed in the Phase A
   report and filed under Bugs.

#### Phase A — C64 builds move to the generated formats (no behaviour change)

- [x] ~~A0. Sync the four shared generator files from bbbc64
  (`instruction_set.py`, `hashes.py`, `mnemonic_tables.py`,
  `dasm_tables.py`).  Verified 2026-11-16: bbbc64's copies regenerate
  cse's seven tables byte-identically.~~  (Done 2026-11-16: synced; tables
  unchanged; suite 3139 passed / 18 skipped.)
- [x] ~~A0b. **Before any code change:** dasm bundles for c64-6502 and
  c64-6510 (today only the 65c02 variant is built); test oracles
  rewritten over `instruction_set.instructions(variant)` (no
  hand-coded `CMOS_ADDITIONS`); golden files recorded from the current
  code — every instruction-set row through `asm_line`, every opcode ×
  `asm_cpu` through `dasm_insn`, per C64 variant, with py65 cycle
  counts ([testing.md § Principle 7](testing.md#principles)).~~  (Done
  2026-11-16: `dasm_bundle(config)` for 6502/6510/cmos with `PROD_DEFS`;
  `asm_core` on `PROD_DEFS`; `tests/asm_dasm_runner.py`,
  `dev/capture_golden.py`, `tests/fixtures/golden/` — 1536 dasm + 6912
  asm cases.  The oracle surfaced the listing-name rule for aliases,
  now in [dasm.md § Design](modules/dasm.md#design).)
- [x] ~~A0c. Gate tooling: a size-budget test (each C64 release PRG ≤ its
  baseline) and a `dev/` benchmark comparing cycles to the golden
  files.~~  (Done 2026-11-16 as tests: `test_size_budget.py` (gate 1),
  `test_golden_asm_dasm.py` (gates 2–3), `test_build_parity.py`.)
- [x] ~~A1. Generator: per-CPU-set table blocks
  ([build_system.md § Table generation](build_system.md#table-generation));
  the profile-row model moved into the shared `mnemonic_tables.py`
  with ca65 output; `_asm_oplen` generated.~~  (Done 2026-11-16:
  `build_asm_model` + derive-or-die `validate_asm_model`; `mn_modes`,
  `mn_asm_tables`, `mn6/7_tables` (hash `T` moved in) and `oplen_tbl`
  in per-CPU-set blocks; `tests/unit/test_mnemonic_tables.py`.)
- [x] ~~A1d. The disassembler's tables in `dasm_tables.py`: opcode map,
  mode map, view bitmaps, mode lengths and formats.~~  (Done
  2026-11-16 with A4; `make tables` now runs both generators.)
- [x] ~~A1b. Feature define `ILLEGAL_SUPPORT` replacing the
  `.ifndef CPU_6502` gate on 6510 illegal paths.~~  (Closed as
  unneeded, 2026-11-16: the gate's only user was the bit-slice
  `dasm.s`; the opcode-map decoder has no 6510-specific path — the
  illegal opcodes are rows of the 6510 sets' tables — so no build
  defines it.)
- [x] ~~A2. Profile byte: `cat` (2) + `pidx` (6), no `dir` bit
  ([mn_classify.md](modules/mn_classify.md)).~~  (Done 2026-11-16.)
- [x] ~~A3. `opcode_lookup.s` → profile-row lookup
  ([opcode_lookup.md](modules/opcode_lookup.md)); it needs no ZP, so
  `_asm_ok_tmp` is removed and `$2C` is left unallocated
  ([zp.md](modules/zp.md)).~~  (Done 2026-11-16.  Measured, release
  builds: PRG 20 790 → 20 579 / 21 232 → 21 058 / 21 688 → 21 573 B;
  opcode machinery 364 → 169 / 206 / 265 B; asm sweep cycles −3.5 /
  −3.2 / −3.4 %, worst single case +0.5 %; golden behaviour identical.
  A review pass the same day removed the empty and duplicate profiles,
  trimmed the row width, merged validate into `asm_opcode_lookup`,
  wired `ASM_ZONE_G`, and fixed the sharing rule that would have put
  the 4510's `DEW`/`INW` into zone D — figures under *Measured* above.)
- [x] ~~A3b. Recompact ZP over the freed bytes.~~  (Moved 2026-11-20,
  operator: not m65 work.)  On m65 CSE's ZP is its own base page and
  base page 0 is the user's, so it buys nothing there; it survives as
  the C64 item *ZP compaction (c64)* under
  [§ Planned / Architecture](#architecture).  The entry's claim that
  the user ZP would become `$77–$7F` was wrong: user code has all of
  `$00–$7F` on the C64 already ([userland_contract.md § 3](userland_contract.md#3-memory-regions)).
- [x] ~~A4. `dasm.s` → opcode-map decoder ([dasm.md](modules/dasm.md)).~~
  (Done 2026-11-16.  Map blocks in RODATA, the set's own mnemonic
  strings in KDATA.  Measured, release builds: PRG 20 549 → 20 220 /
  21 028 → 20 563 / 21 555 → 21 144 B; dasm + dasm_tables 1314 → 985 /
  1578 → 1113 / 1961 → 1550 B; dasm sweep cycles −3.8 / −7.5 / −4.7 %,
  worst single case +5.7 % (an unknown opcode, which the bit-slice
  short-circuited); all 1536 dasm golden cases identical.)
- [x] A5. Gates 1–3 measured and recorded here; asm → dasm → asm
  round trip over every row (done for the m65 set in P4, T7); generator tests (placement rules refuse
  violating input, minimal row count, no foreign entries per block).
  Closes with slice 2's P5 (D-P5-4).

  **A5 record (P5, 2026-11-20).**  Gate 1, size (release PRGs,
  `test_size_budget.py`): c64-6502 20 732 B (baseline 910d96d: 20 790),
  c64-6510 21 080 B (21 232), m65-45gs02 24 400 B; c64-65c02 (21 688)
  no longer builds.  Gates 2 and 3, speed and behaviour
  (`test_golden_asm_dasm.py`, the sweeps of every row through
  `asm_line` and every opcode × every `asm_cpu` of the set through
  `dasm_insn`):

  | CPU set | golden recorded at | asm cases / total | dasm cases / total |
  |---|---|---|---|
  | 6502 | e24cc75 | 1248 / 1 174 588 cycles | 256 / 147 237 cycles |
  | 6510 | 1bd6e18 (P4b) | 2496 / 3 047 438 cycles | 512 / 322 203 cycles |
  | 65c02 (the CMOS mode) | 1bd6e18 (P4b) | 2496 / 2 623 584 cycles | 512 / 325 069 cycles |
  | 45gs02 | 7b8eefd (P4b) | 4890 / 1 722 752 instructions | 1536 / 364 931 instructions |

  Every later commit holds them (identical output, totals no higher,
  no case > 10 % slower).  The round trip: every row of every view —
  6502 151, 6510 432, the CMOS mode 361 (`test_dasm.py`), 45GS02 332,
  prefixed rows included (`test_dasm_m65.py`).  Generator tests:
  `test_mnemonic_tables.py` (a zone gap and two profiles in a fixed
  zone refused, the minimal row count, each set's own modes and keys),
  `test_dasm_tables.py` (each view decodes from the tables, one subset
  view).

#### Phase B — the m65 build (m65-45gs02)

- [x] B1. Build defines `PLATFORM_M65`, `CPU_45GS02`, `MEGA_SUPPORT`;
  `asm_cpu` values 3 and 4 (6502 and 4510 selectable at run time;
  D-P4-10 added the 65C02, `asm_cpu` 2, D-P4b-1 dropped it again); m65
  test bundles ([build_system.md](build_system.md)).
- [x] B2. Classifier: `mn7` over the m65 key set
  ([mn_classify.md § Variants](modules/mn_classify.md#variants)).
- [x] B3. `mode_parse`: `(e),z`, `(e,sp),y`, `[e]`, `[e],z`
  ([addr_mode.md](modules/addr_mode.md)); the wide immediate is
  asm_line's IMM16 promotion (B4).
- [x] B4. `asm_line`: mnemonic suffix (digit, `q`), Q zone, far flag,
  prefix emission, `REL`/`REL16` selection, the m65 gate matrix
  ([asm_line.md](modules/asm_line.md)).
- [x] B4b. Pass-stable branch width.  The pass stamp itself landed on
  every build with the later-defined ZP constant fix (f13e739:
  `sym_stamp` / `sym_fwd`, `expr_fwd`, asm_src's per-pass stamp —
  [symtab.md § Pass stamp](modules/symtab.md#pass-stamp));
  zone B's `REL` / `REL16` choice reads `expr_fwd` (B4, P4 step (5)).
- [x] B5. `.cpu` / `u` on m65 ([assembler_syntax.md](assembler_syntax.md),
  [repl.md](modules/repl.md)).
- [x] B6. `dasm_insn`: prefix peel, m65 modes, 1–5-byte length
  ([dasm.md](modules/dasm.md)).
- [x] B7. REPL `.` / `d`: hex columns = the build's maximum length;
  `dot_assemble` passes suffixes, `[`, `,z`, `,sp`
  ([repl.md](modules/repl.md)).

#### Prerequisite bug (separate fix, lands before B4)

- [x] **Bit-op mnemonics are not assembled.**  (Fixed in P4 step (1), 2026-11-19.)  `asm_line.s` zones D/E
  (`RMB`/`SMB`/`BBR`/`BBS`) are `jmp asm_error` ("not yet tested"),
  while [asm_line.md](modules/asm_line.md) documents them as working;
  `dot_assemble` also stops the mnemonic at the first digit.  Affects
  c64-65c02 today; the 4510 keeps all four.  Fix under its own CDD
  cycle (digit suffix scan + digit zone), then B4 builds on it.

- [x] **`.cpu` and `u` do not enforce the CPU set.**  (Fixed in P4 step (2), 2026-11-19.)  `asm_src.s::set_cpu`
  accepts `6502`/`6510`/`65c02` on every build (no ceiling check,
  though [assembler_syntax.md § `.cpu`](assembler_syntax.md#cpu--set-cpu-mode)
  says "limited by the build-time CPU ceiling"); `repl.s` `u` refuses
  `6510` on c64-65c02 (`and #5`), while
  [build_system.md § Builds and CPU sets](build_system.md#builds-and-cpu-sets)
  gives that build the set {6502, 6510, 65C02}.  **Ruled (D2,
  2026-11-16):** the c64-65c02 set includes 6510; `u` is fixed to
  accept it and `set_cpu` to refuse values outside the set — own CDD
  cycle, before B5.

#### Known issues filed by the Step-2 handoff audit (not this slice)

*All settled: the m65 single step landed in P4 step (9), 60c2c1c (2026-11-27 clean-up).*

- [x] **Debugger single-step on m65.**  (Done in P4 step (9), 60c2c1c.)  `debugger.s::step_next_pc`
  takes `brk_pc + oplen_tbl[opcode]`; on a Q or far instruction that
  is the prefix's length, so the step BRK would land inside the
  instruction.  Also missing: `REL16` branches, `BSR`, `JSR (ind)` /
  `(abs,X)`, `RTS #`.  Belongs to the R7 debugger slice; it must use
  the prefix rule of [dasm.md § Prefix peel](modules/dasm.md#prefix-peel).

#### Step-2 rulings (operator, 2026-11-16)

- **Single m65 build.**  m65-45gs02 is the only m65 target: 45GS02 by
  default, 6502 and 4510 selectable at run time (amended by D-P4-10:
  the 65C02 too; D-P4b-1: not again).  One feature define,
  `MEGA_SUPPORT`.
- **D1. Branch width under forward references:** the per-pass symbol
  stamp (B4b) — a target read before its definition in the current
  pass takes `REL`; otherwise by distance.
- **D2.** c64-65c02's CPU set includes 6510 (see the `.cpu`/`u` bug).
  (Superseded by D-P4b-1/-2: no c64-65c02 build; the CMOS mode is
  {6502, 65C02}.)
- **D3.** `$EA` lists as `eom` in the 4510 and 45GS02 views of the m65
  build; in the 6502 view as `nop` (amended 2026-11-27: `eom` is no
  6502 word, so a listed row could not be entered again).
- **D4.** `rtn #$nn` is the spelling of `$62` (`rts #$nn` refused),
  per bbbc64's leniency criterion.
- **D5.** O1 and O3 stay open until checked on hardware; Phase A does
  not depend on them.
- **doc/README.md** § Authoritative data files gets its row update
  after the operator's pending README edits are committed.

#### Open questions (hardware)

*Still open: tracked at § M65 › The first release.*

- **O1. `REL16` offset base.**  Contract states `target − (PC + 2)`
  (the address of the instruction's last byte).  Verify against the
  compendium and on hardware.
- **O3. Q-mode coverage** (`Q_MODES`) is checked against the
  compendium only; confirm the edge rows (`LDQ ($nn),Z`, `ASLQ $nn,X`)
  on hardware.

O1 and O3 get a provisional answer from xmega65 (slice 2, S2-3a and
S2-8): an emulator's answer, which the hardware confirms.  M65Emu
cannot answer them on its own — its semantics are our reading of the
compendium until its golden file, recorded in xmega65, says otherwise.

**Provisional answers (xmega65 `0870689e`, S2-3a golden file,
2026-11-17)** — both still open for the hardware:
- O1: xmega65 agrees with the contract — a 16-bit branch or `BSR`
  lands at its last byte plus the offset (cases `BRA 16-bit
  relative`, `BRA16 backwards`, `BSR backwards`).
- O3: both edge rows exist and behave as listed — `LDQ ($nn),Z` adds
  `Z` to the pointer (case `LDQ ($20),Z Z=03`), `ASLQ $nn,X` shifts the
  four bytes at base page + `X` (case `ASLQ base-page quad,X`).

### M65 slice 2 — the MEGA65 platform (R7, platform layer)

**Branch:** `m65`.  **Status (2026-11-20):** the harness (S2-3), P0
(the m65 PRG installs itself and reaches `_main`), P1 (user code,
maps, vectors and the debugger on m65), P2 (the screen, the keyboard,
the REPL and the editor) and P3 (the disk and the D81) and P4 (the 45GS02 assembler, disassembler
and step — slice 1's Phase B), P4b (no 65C02 on the targets; the
assembler's CMOS mode bundle-only) and P5 (the contract closed) are
done: slice 2 is complete for R7's first release (PRG and D81).  What
follows is listed in the CDD Report.

**How this plan is read.**  Under CDD the documents are the truth:
each milestone below is a **Step-1 doc delta** — the documents that
are written to their desired state and what they will state.  The
CDD Analysis (doc against code), its approval, the TDD Analysis and
the code follow *from* the delta, mechanically; an implementation
line under a milestone only says which contract the code and tests
will satisfy, it is not a second plan.  Where a seam's m65 body is
not yet stated, the document said *stated with P<n>* and that
milestone's delta filled it in (none is left; P5 retired the
mechanism).

**Order (operator, 2026-11-18).**  The platform first: before the
ZP recompaction (slice 1 A3b) and before the 45GS02 assembler and
disassembler (slice 1 Phase B), the m65 build must exist, install
itself where it belongs and reach the cold boot vector (P0); then
user code, maps, vectors and the debugger (P1, foundational), then
the screen and keyboard (P2).  Phase B and P3–P5 follow.

#### Rulings (operator, 2026-11-17/18)

- **Native, not GO64.**  The m65 build runs in MEGA65 mode on the
  MEGA65 KERNAL.  **ROM floor: 920413** (the stable release, 0.97); a
  later beta becomes the floor only for a good reason.  No C65 ROMs
  (2026-11-18).
- **Distribution: PRG, D81 and a MEGA65-style CRT** (amended
  2026-11-19: the first release is PRG and D81 only, the CRT a later
  release's — § Later release: the m65 cartridge) per the
  MEGA65-style cartridge standard
  ([wiki, work in progress](https://mega65.atlassian.net/wiki/spaces/MEGA65/pages/36962324/MEGA65+Style+Cartridge+Work+in+Progress));
  the standard is in flux, we follow it.  (The image's type and size
  are the later release's: A3's record.)
- **Home: the ROM banks.**  The loader lifts the ROM write
  protection and installs the code in C65 BASIC's 24 K (`3.2000`) and
  the data structures in BASIC's 16 K graphics bank (`3.8000`).
  **Nothing under the KERNAL, no C64-style banking tricks.**
- **The premise is a RUN-started program** (2026-11-18): user code
  runs in the machine a BASIC 65 `SYS` gives — its map, registers,
  stack and free memory — as closely as sensibly possible, and CSE
  moves to where it least disturbs that: ROM banks 2–3 (C65 BASIC,
  BASIC 65's graphics material, the C64-mode ROMs — nothing the
  MEGA65-mode KERNAL uses) and one page of bank 0, `0.1F00`, BASIC
  65's bitmap base page.  Bank 0 (with `0.1600–0.1EFF`), bank 1,
  banks 4 and 5 and the Attic stay the user's.
- **The source text lives in bank 2**, `2.4000–2.BFFF` (32 K), with
  its base and ceiling as constants so it can move (2026-11-18).
- **Cross-bank pointers are 32-bit** (D1, 2026-11-18): every pointer
  that may reach memory outside the kernel's 16-bit view is a far
  pointer — 4 bytes on m65, the bank set where the pointer is set;
  CSE runs with its own base page (`0.1F00`, `B = $1F`) to hold
  them, and calls the KERNAL with `B = 0` (`KCALL`).  No MAP windows:
  `MAP`'s one offset per 32 K half is taken by the KERNAL (upper) and
  bank 0 plus the code (lower).
- **Inline platform sites are macros** (D2, 2026-11-18): their c64
  expansion is today's code, so the C64 builds stay byte-identical.
- **The ROM is RAM loaded by the Hypervisor**, not a shadow: quitting
  (`Q`) ends in a Hypervisor reset (`hyppo_reset`).  No stash.
- **No exomizer on m65**; the PRG and the D81 ship raw.
- **The KERNAL API, not its internals**: jump table and vector
  table only; full past-present-future KERNAL compatibility
  outranks speed.
- **Screen: 80 × 25 by default**, 80 × 50 and 40 × 25 by ESC 5 / ESC
  8 / ESC 4; the MEGA65's new keys and combinations supported where
  possible.
- **Clean 6502 code**; 45GS02-only instructions as raw bytes from
  one macro include.
- **No code duplication**: one module, one interface, the
  platform's body by `.ifdef` — the platform driver layer of
  [platform_layer.md](platform_layer.md).
- **The C64 builds do not change** (byte-identical through every
  step; the slice-1 hard constraint).
- **M65Emu** is the m65 build's Tier I, xmega65 its Tier X, the
  hardware confirms (S2-3, done).
- **Commits** name the model that made the major contribution.

#### The doc layer

The documents that carry the m65 contract, and what each owns.  The
MEGA65 Book and the cartridge wiki page are the authorities for the
machine; the documents cite them per seam
([platform_layer.md § Platform references](platform_layer.md#platform-references))
and do not restate them, and every citation is re-verified in
xmega65 by the milestone that relies on it.

| Document | Owns, for m65 |
|---|---|
| [platform_layer.md](platform_layer.md) | the seams and their contracts per platform; the no-literals rule; the gates |
| [memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode) | the run premise, the two maps, the banks, the stub's place, the installed machine, interrupts; § Source Code Storage for bank 2 |
| [userland_contract.md](userland_contract.md) | what a user program owns and may rely on, per platform; what survives a run and `Q` |
| [build_system.md § The m65 builds](build_system.md#the-m65-builds) | `PLATFORM=m65`, the defines, the linker layout per bank, the PRG, the D81, no exomizer, the m65 gates |
| [testing.md](testing.md) | the m65 PRG fixture and Tier I on M65Emu, Tier X, the ROM versions the port is verified on, the byte-identical gate and the literal audit as tests |
| [architecture.md](architecture.md) | the driver as a role of the leaves (rule 9) |
| [README.md](../README.md) | the MEGA65 chapter: starting from the PRG or the D81, screen modes, keys, memory for your programs, `Q`, `i` |
| [glossary.md](glossary.md) | CSE map, user map, resident stub, seam, the `b.xxxx` notation |
| module docs | each seam host's Interface states the per-platform body or points to platform_layer.md: [mem.md](modules/mem.md), [cse_io.md](modules/cse_io.md), [screen.md](modules/screen.md), [main.md](modules/main.md), [loader.md](modules/loader.md), [disk.md](modules/disk.md), [gap_buffer.md](modules/gap_buffer.md), [debugger.md](modules/debugger.md), [breakpoints.md](modules/breakpoints.md), [zp.md](modules/zp.md); [editor.md](modules/editor.md), [repl.md](modules/repl.md), [log.md](modules/log.md) state that they carry no platform knowledge and are width-driven |

#### Milestones

**P0 — the build exists and boots to the cold vector.**

Step-1 delta, first round (2026-11-18; **superseded** where the second round below differs — kept as the record):
- [x] [platform_layer.md](platform_layer.md): the rule, the seams, the
  c64 column in full, the m65 column for the memory, transition,
  vector, frame, cold-start/exit and loader seams.  (Written and approved
  2026-11-18.)
- [x] [memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode)
  and § Source Code Storage: the maps, banks, stub, install,
  interrupts, exit, bank 1.  (Written and approved 2026-11-18.)
- [x] [build_system.md § The m65 builds](build_system.md#the-m65-builds):
  the defines (`PLATFORM_C64` / `PLATFORM_M65`, `CPU_45GS02`,
  `MEGA_SUPPORT`), `-t c64` for PETSCII, the segments per bank with
  their linker bounds, the raw PRG, D81 and 32 K cartridge, no
  exomizer, the gates.  (Written and approved 2026-11-18.)
- [x] [testing.md](testing.md): the platform-layer gates (literal
  audit; the C64 PRG hashes, `c64_prg_sha256.json`), § The m65 PRG on
  M65Emu (fixtures, the real loader run, `load_prg()`/`init_cse()`,
  the one Hypervisor trap modelled, Tier X boot).  (Written and approved
  2026-11-18.)
- [x] [loader.md](modules/loader.md) (the m65 entry, the seven-step
  sequence, the ROM-version refusal), [mem.md](modules/mem.md)
  (banking no-ops, `cse_start` on m65, the resident stub and its
  target words), [main.md](modules/main.md) (`_main`,
  `setup_interrupts`, the per-step cold-init differences, the fallback,
  the exit), [gap_buffer.md](modules/gap_buffer.md) (bank 1,
  `SRC_LDA`/`SRC_STA`, `workstart`/`workend`), [zp.md](modules/zp.md)
  (`umem_fp`, P-Q4), [glossary.md](glossary.md) (bank notation, the
  two maps, stub, flat pointer, Hypervisor reset, platform driver
  layer, seam).  (Written and approved 2026-11-18.)
- [x] [userland_contract.md § 3](userland_contract.md#3-memory-regions):
  the m65 regions.  (Written and approved 2026-11-18.)
- [x] Corrections to the approved deltas, from the post-boot snapshot
  and the CPU recording (2026-11-18): the CSE map's MAPLO is `$E3`,
  not `$F3` (block 0 stays unmapped; the CSE map is BASIC 65's own
  map); `EOM` releases `MAP`'s interrupt hold and leaves the I flag
  alone; the CPU-port seeds are `$FF`/`$85`; the user transition
  carries the user's registers on the stack (`PLAT_TO_USER`,
  `stub_user`); one shared flat pointer instead of 4-byte pointers;
  no user-memory block copy; no cold-init ZP snapshot on m65; the
  quit command is `Q`, not `x`.

**P0 analysis record (2026-11-18).**  Doc against code: an
exhaustive inventory of the C64 code's platform sites (≈ 400 in 17
modules), re-verified; the machine: probes in headless xmega65
0870689e on ROMs 920413 and 920421 (Hyppo 1.2, HDOS 1.3), identical
on both.  Recorded:

- The `SYS` entry of a RUN-started PRG: `A X Y Z B` = 0, P = `$20`
  (`E` = 1, `I` = 0), SP `$01EF` with a return into the KERNAL's page-3
  `SYS` return path; map MAPLO `$E000` / MAPHI `$8300`; CPU port
  `$FF`/`$85`; `$D030` = `$64`, so `$C000` is the interface ROM, which
  the KERNAL needs (its default `IBRK` is there); 80 × 25 at `0.0800`,
  40 MHz; `0.1600–0.1EFF` untouched.
- The KERNAL's interrupt entry (identical bytes in both ROMs) pushes A
  X Y Z B, sets `B = 0`, keeps the map, and jumps through
  `$0314/$0316/$0318`; the frame is confirmed under both maps.
- Base page 0: the IRQ writes nothing in it; CSE's call mix writes
  only `$C2–$C5 $DA $E0 $E1 $E8 $E9 $EB $EC`; with `$02–$7F` patterned
  results and screen are identical.  A private base page at `0.1F00`
  (`B = $1F`) survives interrupts, and KERNAL calls work with `B = 0`
  around them.
- `Z`: any value is fine at a call; some calls change it.
- Hypervisor services: `hyppo_getversion` 1.2; `hyppo_rom_writeenable`
  enables writes to banks 2–3, idempotently (`$D640 ← $70` toggles);
  `hyppo_reset` boots back to BASIC 65 with banks 2–3 reloaded, banks
  0, 4, 5 kept, bank 1 cleared.
- With `3.2000–3.CFFF`, `2.4000–2.BFFF` and `2.D000–2.FFFF` zeroed, the
  IRQ, the call mix and ESC 4 / 5 / 8 behave identically.  (A first
  attempt at this did not overwrite anything — the monitor's writes
  respect the ROM protection — and was redone with the protection
  lifted and the zeros verified.)
- 920413 lacks `VERSIONQ`, `RESET_RUN`, `CURSOR`; it has every other
  entry CSE uses.

Doc corrections it forced (written in P0's second delta below): the
c64 column (STOP never called, the real file-call list, `$EA31` and
`$FCE2` the only internals, `TXTTAB` = `$0801`, `$0314` untouched, the
missing cells and homes), 13 classes of site no seam covered, the
user map's values and the `$C000` ROM, no `Z` invariant, the ROM
floor and the Hypervisor services, the layout below.  Decisions: D1
32-bit far pointers + CSE base page (no MAP windows), D2 macros, D3
recording on 920413 through an SD clone (mtools).

**Second delta round (2026-11-18)** — written and approved:
- [x] [platform_layer.md](platform_layer.md) rewritten: the rule
  (platform facts only in `platform.inc` or `.ifdef` blocks), the
  corrected c64 column, new seams (KERNAL calls, Base page, Far
  memory; the banking, terminal and display macros), the m65 column
  as recorded, `P_KEEP` (P bit 5 is `E`), `brk_stub` in the stub.
- [x] [memory_design.md § Memory Map — m65](memory_design.md#memory-map--m65-mega65-mode):
  the premise, the two maps as recorded, the bank table (CSE in banks
  2–3 and `0.1F00`), the stub at `0.1FB0`, the install gate,
  interrupts; § Source Code Storage (bank 2); § Target Compatibility
  (920413).
- [x] [build_system.md § The m65 builds](build_system.md#the-m65-builds)
  (ROM floor, `STUB` and `ZEROPAGE` areas, non-segment regions),
  [testing.md § The m65 PRG on M65Emu](testing.md#the-m65-prg-on-m65emu)
  (per-ROM snapshots, the SD-clone ROM, the gate, the two modelled
  Hypervisor services).
- [x] [loader.md](modules/loader.md) (the gate, the six-step install),
  [mem.md](modules/mem.md) (the stub and `brk_stub`, no ZP swap on
  m65, `cse_start`/`cse_end` = `$C000`), [main.md](modules/main.md)
  (`B`, `KCALL VECTOR`, the base-page fill, `hyppo_reset`),
  [gap_buffer.md](modules/gap_buffer.md) (bank 2, far pointers),
  [zp.md](modules/zp.md) (CSE's base page, `FAR_PTR`).
- [x] [userland_contract.md § 3](userland_contract.md#3-memory-regions)
  (the m65 regions and the run premise), [glossary.md](glossary.md),
  [architecture.md](architecture.md) rule 9.
- [x] A CDD Quality pass over the round (2026-11-18): two independent
  readers (correctness and consistency; duplication, layering and
  readability), each finding verified before it was fixed.  Fixed:
  the `KCALL` base-page operand; tail calls (`KJMP`); banking macros
  that compose byte-identically; the far-access clobbers; a false
  `E`-flag hazard (`RTI` does not load `E`, recorded); the 80 × 50
  screen in bank 4 (recorded: `$D062` = 4); one owner per fact —
  routine bodies in the module docs, the stub in mem.md, the install
  in loader.md, the premise and maps in memory_design.md, the
  Hypervisor services, ROM floor and raw-byte list in
  platform_layer.md, user rights and `Q` in userland_contract.md, the
  far-pointer list in zp.md; c64-only statements in memory_design.md
  scoped; the snapshot per ROM; terms defined in the glossary.

**P0 TDD analysis (2026-11-18), approved with its feedback round.**
The tests, written first, in this order (each red until its code
lands, except T1, which is green by construction):

- [x] T1. The C64 hash gate: `c64_prg_sha256.json` recorded before the
  first refactor commit, in a commit of its own.  (Done 2026-11-18:
  `test_platform_audit.py::test_c64_prgs_are_the_recorded_ones`.)
- [x] T2. The literal audit as a ratchet (baseline fixture of today's
  sites; unit tests of the audit on synthetic sources).  (Done
  2026-11-18: 142 sites in 13 files; the address-literal classes are
  in `dev/audit_platform_literals.py`.)
- [x] T3. The raw-byte audit (static); clean mode by PC region (run
  time).  (Done 2026-11-18: `raw_byte_sites` in the audit tool,
  `test_m45_ops.py`, `MPU45GS02(clean=[(first, last), ...])` by the
  PC's flat address through `memory.flat_of`.)
- [x] T4. The m65 build: test_makefile_guards' refusal tests become
  build tests (`make release/debug PLATFORM=m65`, m65-6502); a region
  overflow fails the link.  (Done 2026-11-18: the m65 `disk`, `run`,
  `size` and an unknown platform refused; each of the four areas of
  `src/m65_cse.cfg` bounded as stated, shrunk by one byte it fails the
  link; the m65 PRG in `BUDGET`.)
- [x] T5. M65Emu: one post-boot snapshot per ROM, the `m65_snapshot`
  fixture, the existing m65 suites on each; `capture_m65_state.py
  --rom`.  (Done 2026-11-18: `build/m65_state/920413/`, `920421/`,
  format 3; `test_m65emu.py` runs on both.)
- [x] T6. M65Emu: `hyppo_getversion` and `hyppo_rom_writeenable`;
  any other trap raises.  (Done 2026-11-18: the `Hypervisor` device,
  `HypervisorNotModelled`.)
- [x] T7. The m65 macro bodies in a small m65 bundle on M65Emu
  (`KCALL`/`KJMP` keep `B`; far loads and stores across banks 0, 2, 3,
  4; `FAR_BANK` kept A until the P2 review dropped that).  (Done 2026-11-18: `test_platform_m65.py`,
  clean mode, plus `PLAT_SETBNK`.)
- [x] T8. The loader on each ROM: the install field by field; the gate's
  two refusals; `load_prg()`/`init_cse()` equal to the real loader.
  (Moved to step (5): it runs the real loader in the linked m65 PRG.
  Done 2026-11-18: `test_loader.py` on both snapshots, entered with
  each ROM's premise; `M65Emu.install_prg()` equals the loader over all
  of chip RAM; refusals for Hyppo 1.1 / 0.9 and a non-`JMP` entry, with
  nothing of CSE's written.  `init_cse()` on m65 waits for the display
  bodies, P2.)
- [x] T9. The run premise and the services' answers as a golden file
  (`capture_m65_premise.py` → `m65_premise.json`, per ROM).  (Done
  2026-11-18: memory_design.md's premise holds on both ROMs; they
  differ only in their own `SYS` return path — `$039D` / `$03A1`.)
- [x] T10. Tier X: the PRG boots to `_main` on both ROMs through the SD
  clone (`tests/xmega65.py` gains `prg=`, `rom=`).  (Done 2026-11-18:
  `tests/emulator/test_m65_boot.py`, each ROM taken from its snapshot;
  at `_main` the CSE map, `B = $1F`, SP `$01F1`, the stub, the base
  page and bank 3 equal to `install_prg()`'s, banks 2–3 writable — the
  probe reads protected at READY.)
- [x] T11. The `PLAT_PENDING` count (only goes down).  (Done
  2026-11-18: `pending_counts` in the audit tool; P1 4, P2 13,
  recorded exactly.)

Feedback round, written into the docs (I1–I4): the m65 build is
m65-6502 until P4 (build_system.md § Builds and CPU sets); pending
m65 bodies are `PLAT_PENDING` (platform_layer.md § Pending bodies);
clean mode by PC region (testing.md § M65Emu); the literal audit is a
ratchet until the last seam (platform_layer.md § Gates, testing.md
§ Tier U).

Then the code, in this order — (1) T1; the C64 build moved onto the
seams as a pure refactor, byte-identical, under the full suite, one
commit per seam (Constants; KERNAL calls; Banking; Far memory; Base
page; Terminal; Display; Vectors and frame; Cold start and exit; Disk
bank; Info map; Loader), each lowering T2's baseline to empty;
(2) `src/m45_ops.inc` and T3; (3) the harness: T5, T6, T9; (4) the
m65 bodies of the memory seams, the base page, the stub and the
loader, with T7, T8, T11; (5) the m65-6502 build target (T4) and Tier
X (T10).  Gate: the m65 PRG reaches `_main` in M65Emu and xmega65, on
920413 and 920421, with the map, the base page, the stub and the ROM
protection as memory_design.md states; the C64 PRGs byte-identical;
every test above green.

P0 progress (step (1), one commit per seam, each byte-identical):
- [x] Constants — the literal baseline 142 → 20 (repl.s's info map).
- [x] KERNAL calls — `KCALL` / `KJMP` at the 45 jump-table sites.
- [x] Banking — the `BANK_*` macros; mem.s's two routines by platform.
- [x] Far memory — `FAR_PTR` for zp.md's 14 pointers, `FAR_LDA` /
  `FAR_STA` / `FAR_ORA` at their 170 accesses.  Feedback round:
  `FAR_ORA` added to the contract (disk.s's directory walk, two
  sites).  `FAR_BANK`'s set sites are placed per pointer with the
  milestone whose tests first run its module on m65 (P1, P2, P3:
  platform_layer.md § Far memory); on c64 it is empty.
- [x] Base page — the swap primitives, buffers and seeds under
  `PLATFORM_C64`; the user-ZP view `PLAT_PENDING 1` on m65.  Feedback
  round: an access to a CSE base-page symbol in an *absolute* mode
  reaches page `0.00xx` on m65, not CSE's `0.1F00` — now `BP_ABS(sym)`
  ([platform_layer.md § Base page](platform_layer.md#base-page)) at
  the nine sites (`cur_project_name`'s abs,y accesses and pointers,
  repl.s's `jmp (rp_ptr2)` dispatch), pinned by the base-page check.
  `PLAT_PENDING` is defined; its signature byte follows `BRK`, so the
  raw-byte audit (T3) must not read it as an opcode.
- [x] Terminal — `IO_CX` / `IO_CY` at the 55 cursor-cell sites;
  `IO_STOP_DOWN`, `IO_KBHIT`, `IO_KBD_FLUSH`; cse_io.s's `io_init`,
  `io_getc`, `io_kbhit` and the row tables by platform.
- [x] Display — `PLAT_HYGIENE`; screen.s's `restore_colors`,
  `vic_reset`, `reset_screen`, `kernal_screen_reset` by platform
  (m65: `PLAT_PENDING 2`).  `scroll_up`, `newline` and the cursor stay
  shared: they name no platform fact, only `scr_lo` / `scr_hi` and the
  geometry, which P2 makes run-time.
- [x] Vectors and frame — `setup_interrupts` by platform (m65:
  `PLAT_PENDING 1`); `save_userland_state`'s offsets and `reg_sp`
  derived from `FRAME_DEPTH`; the IRQ early entry (`cse_brk_handler_early`,
  `bank_out_stub`, `_irq_saved_a`) under `PLATFORM_C64`.  The two
  handlers stay shared until P1 states their m65 bodies (the NMI
  handler's A X Y push is the c64 frame's shape).
- [x] Cold start and exit — `PLAT_COLD_START`; `_main`'s steps 1–3,
  `set_charset` and `cse_exit_to_basic` by platform (m65: step 1 and
  `set_charset` `PLAT_PENDING 2`; steps 2–3 absent).
- [x] Disk bank — `PLAT_SETBNK` before disk.s's three `OPEN`s and
  two `LOAD`s (before `LOAD`'s register arguments).
- [x] Info map — the `info_tbl_*` rows and the free holes' bounds in
  one `PLATFORM_C64` data block; `cmd_info`'s body `PLAT_PENDING 2`
  on m65.  The literal audit reached zero: the baseline fixture is
  deleted and the test asserts zero.
- [x] Loader — loader.s's copy loop and main.s's `SYS 2061` stub
  under `PLATFORM_C64`.  Step (1) is complete.
- Stack top (feedback round, 2026-11-18): CSE's base page is
  private, the stack is shared; on m65 the stack top is `$F1`, so a
  fresh start leaves the program at the run premise's SP `$EF` with
  the sentinel where `SYS` puts its return address
  ([platform_layer.md § Stack](platform_layer.md#stack)).
  `STACK_TOP` at the four c64 sites (the loader, `cse_recover`,
  `end_debug_body`, `dbg_init`), byte-identical, pinned by the
  stack-top check.
- [x] Step (2): `src/m45_ops.inc` (eleven macros) and T3.  Feedback
  round: the far access is `PHY` · `PLZ` before the flat op (the
  45GS02 has no `TYZ`, which the contract had named); the DMA trigger
  is an I/O store, not a raw-byte instruction (a DMAgic row in
  § Constants); the audit's *opcode position* rule — a `.byte` after
  an instruction that can fall through — with `brk`'s signature byte
  and data after a transfer exempt; clean-mode regions are flat, so
  user code at CSE's CPU addresses under the user map runs unchecked.
  Known limit: a `.byte` table after a branch pair that is always
  taken (repl.s's `@rep_chars`) is an opcode position to the audit;
  its first byte, `'.'`, is a 6502 opcode.
- [x] Step (3): the harness — T5, T6, T9.  `tests/xmega65.py` gained
  `rom=` (the ROM onto the SD clone's FAT partition, `-romfromsd`)
  and `prg=` (`-prg`, `-prgmode 65`), which T10 also needs.
  Recording finding: the `SYS` return address differs between ROMs
  (within page 3), as do BASIC's frames above its saved map; the
  premise names neither, and CSE replaces both with its sentinel.
- [x] Step (4a): `platform.inc`'s m65 block — the KERNAL entries,
  the Hypervisor services (`HYPPO` macro), `CSE_BP`, `STUB_BASE`, the
  banks, the two maps' operands, `FRAME_DEPTH` 5, `STACK_TOP` `$F1`,
  `PROG_LO`/`PROG_HI` — and the m65 bodies of `KCALL`, `KJMP`, the far
  access macros, `FAR_BANK`, `PLAT_SETBNK`, `PLAT_COLD_START`; T7,
  T11.  Plan change: T8 runs the real loader on the linked PRG, so it
  moves to step (5) with the build target.
- [x] Step (4c): the resident stub (mem.s's `STUB` segment, 73 of
  80 bytes: `stub_brk`, `stub_nmi`, `stub_cold`, `stub_user`,
  `brk_stub` — moved there from debugger.s on m65 — and the three
  targets); the loader's m65 body (the gate through `$FF00,x`, nothing
  written before it passes; the stub copy, the base-page clear, the
  cold target; `hyppo_rom_writeenable`; one F018B list of three
  chained jobs; `jmp stub_cold`); `_main`'s steps 10 (`ZP_FILL_END`)
  and 11 (one DMA fill job); `cse_exit_to_basic` = `hyppo_reset`; the
  m65 BASIC stub `10 SYS 8205`.  The loader and debugger assemble for
  m65; mem.s and main.s wait for step (5)'s m65 answers (`HIMEM`, the
  screen geometry), and T8 tests the install there.
- Step (4b), decided 2026-11-18: `FAR_BANK` at the set sites moves
  to P1 / P2 / P3 by pointer (platform_layer.md § Far memory): a
  site's bank is decided where a test runs the module on m65.  Each
  milestone's step-1 delta below names its pointers.
- The m65 bodies the docs state for P0, written in step (4) with the
  harness that tests them: `KCALL` / `KJMP`, `FAR_SIZE` and the far
  access macros, `FAR_BANK` at every far pointer's set sites,
  `BP_PAGE = CSE_BP`, `STACK_TOP = $F1`, `PLAT_SETBNK`, `PLAT_COLD_START` and `cse_exit_to_basic`
  (`hyppo_reset`), `_main`'s steps 10–11 (the base-page fill bound,
  the program-region DMA fill), the resident stub, the loader.
- [x] Step (5): the m65-6502 build — `make release/debug
  PLATFORM=m65` (`src/m65_cse.cfg`, no layout pass, no exomizer;
  21 054 B, CODE + RODATA to `$6F84`, KDATA + BSS to `$840A`, the base
  page to `$93`); T4, T8, T10.  The first link forced a doc delta
  (2026-11-18), written before the code: **pending values**
  (`PLAT_PENDING_VALUE`, platform_layer.md § Pending bodies) for the
  constants inline code names whose m65 value P2 / P3 states —
  `IO_CX`, `IO_CY`, `SCREEN`, `SCREEN_WIDTH`, `SCREEN_HEIGHT` (P2),
  `ST`, `DISK_LOCAL_PTR` (P3) — the cells in `BP_PENDING` (`$AB–$AF`
  of CSE's base page), counted with the pending bodies (P2 13 → 18,
  P3 0 → 2: the one raise of the count, at the first link); the data
  window's fixed homes (`SYM_TABLE` `$A100`, `SYM_HEAP` `$A700`,
  `SYM_HEAP_END` / `REPL_SCREEN` `$B000`; memory_design.md); `HIMEM`
  = `PROG_HI + 1` for `cse_start` / `cse_end`; `BUF_FLOOR` / `BUF_END`
  `$4000` / `$C000`; the SID registers; `scr_lo` / `scr_hi` as BSS
  run-time tables (filled in P2); `KC_BRANCH` for three disk.s
  branches a 14-byte `KCALL` puts out of range; the linker config
  `src/m65_cse.cfg` (no `.in`: nothing to compute).
- **P0 gate met (2026-11-18):** the m65 PRG reaches `_main` in M65Emu
  and xmega65 on 920413 and 920421, with the map, the base page, the
  stub and the ROM protection as memory_design.md states; the C64
  PRGs byte-identical; T1–T11 green.
- Finding for P2: the screen pointers `_io_scr` (cse_io.s, screen.s's
  `dst_ptr`) and `scr_src` (screen.s's `src_ptr`) reach the screen,
  which is in bank 4 in 80 × 50, but are not in zp.md's far-pointer
  list (`ed_scr` is); P2's delta adds them.

**P1 — running user code: maps, vectors, debugger.**  **Gate met
(2026-11-18):** T1–T11 green on 920413 and 920421 (M65Emu) and in
xmega65; the P1 pending count 0; the C64 PRGs byte-identical; m65-6502
21 485 B.  Code commits 5f81880 (harness), 184d062 (far pointers),
658e56e (bank state, stub, handlers), f0ab625 (`r`, Tier X).

Found by P0's analysis, for this delta: `brk_stub` moves to the
resident stub; the user-ZP view of `m` and `.` reads base page 0
through far pointers (no swap buffers on m65); `reg_z`, `reg_b` join
the register snapshot and `r`.  (The C64 handlers' clearing of P bit
5 — `E` on the 45GS02 — is harmless: `RTI` and `PLP` do not load
`E`, recorded.)

Step-1 delta (written 2026-11-18; approved with the CDD Analysis and the revised D-P1-3, 2026-11-18):
- [x] `FAR_BANK` / `FAR_USER` at the set sites of the user-memory
  pointers (`rp_ptr`, `rp_ptr2`, `_dasm_ptr`, `asm_out`, `asm_pc`):
  a **user address** is the address the program sees under the user
  map, translated by `FAR_USER` (four rows: bank 0, the interface ROM
  `2.C000`, the I/O bank `FFD.3000`, the KERNAL `3.E000`), each
  pointer's sites by role in [zp.md](modules/zp.md);
  [platform_layer.md § Far memory](platform_layer.md#far-memory),
  [mem.md § far_user](modules/mem.md#far_user-far_user_w-m65-only).
- [x] [userland_contract.md](userland_contract.md) for m65 in full:
  the mode model in two-map terms (§ 1), the state tiers with the
  bank state preserved (§ 2 On m65), base page 0 live, the port's
  image and the addresses (§ 3), the 8-byte frame in the stack budget
  (§ 4), the hazards in vector-table terms, reachability and `E`
  (§ 5.5), the must-list (§ 7).  What survives `Q` was stated with
  P0.
- [x] The **bank state** (D-P1-3, revised 2026-11-18): the program's
  `MAP` setting, CPU port and `$D030` captured at every break — the
  map through `hyppo_get_mapping` in the resident stub, into the
  first six bytes of CSE's base page — and installed at every resume;
  the run premise's at a fresh start;
  [platform_layer.md § User transitions](platform_layer.md#user-transitions),
  [mem.md](modules/mem.md) (the stub's shared CSE entry, `stub_user`'s
  two `MAP`s, `um_map`, `um_d030`, the port as a two-byte
  `userland_zp_buf`), [zp.md](modules/zp.md),
  [glossary.md](glossary.md) (*bank state*).
- [x] [platform_layer.md](platform_layer.md): the user-ZP view's m65
  body (§ Base page), `FAR_USER` and `FAR_BANK`'s megabyte (§ Far
  memory), the transition's map and its interrupt window (§ User
  transitions), `reg_z` / `reg_b` from the frame (§ Interrupt frame),
  the workspace's upper bound (§ Constants).
- [x] [main.md](modules/main.md) (`cse_brk_handler`, `cse_nmi_handler`
  on m65; § BRK dispatch, § NMI dispatch), [debugger.md](modules/debugger.md)
  (`dbg_init`, `save_userland_state`, `restore_userland_state` through
  `PLAT_TO_USER`, `brk_stub`, `step_next_pc`, `r` with `z:` and `b:`,
  the caveats), [breakpoints.md](modules/breakpoints.md) (bank 0 once
  per loop), [repl.md](modules/repl.md) (the user-ZP view, the range
  gates, `emit_reg`), [design_cse_as_kernel.md](design_cse_as_kernel.md)
  (§ 3 and § 4 in two-map terms), [assembler_syntax.md](assembler_syntax.md)
  (`.bas` at `BASIC_START`).
- [x] [testing.md § The m65 PRG on M65Emu](testing.md#the-m65-prg-on-m65emu):
  the debugger at the routine level on M65Emu, the two flat facts and
  the NMI line in M65Emu, Tier X's break in user code.

**P1 analysis record (2026-11-18), doc against code — approved 2026-11-18.**
An inventory of every set site of the five pointers (66 sites;
recorded by role in zp.md) and of the pending sites (P1: 4).  Found:

- **`rp_ptr` is mostly CSE's line parser**, not a user pointer: 22
  of its 35 sites walk `line_buf` (bank 3), rooted at one `exec_line`
  site and three restores from `expr_ptr` / `rp_addr`.  On m65 today
  every parse reads bank 0 — the bank the loader left — so the m65
  REPL could not have parsed a line; the four root sites get `FAR_BANK
  rp_ptr, BANK_CSE`.  Its user sites (`brk_skip_user`, `step_next_pc`,
  the breakpoint loops) all run after the line is parsed.  Four sites
  are the screen (P2).
- **A user address needs a translation, not a bank**: `$C000–$FFFF`
  under the user map is the interface ROM, I/O and the KERNAL, which
  a bank-0 flat access misses (a `t` at a break inside a KERNAL call
  would disassemble RAM).  The MEGA65 personality's I/O is at
  `FFD.3000` (recorded with T1).  T1's recording overruled the xemu
  source on the other point: a flat access to `0`/`1` reaches the RAM
  beneath the port, never the port.
- **The workspace gates compare against `buf_base`** (`b`, the step
  gate, the assembler's emit gate), which on m65 is an offset in the
  source bank: the upper bound becomes a platform fact (`buf_base` /
  `HIMEM`).  `bp_range_check`'s `cpx #$08` is `WORKSTART`'s literal.
- **`.bas` hard-codes `$0801`** (asm_src.s `d_bas`), a literal the
  audit's address classes miss: it becomes `BASIC_START`.
- `asm_pc` and `_dasm_ptr` need no set site (gated / not read in the
  product); `asm_out` switches between a user address (`.`) and CSE's
  buffers (`a`); `compose_disk_name` reads `rp_ptr2` set either in
  bank 3 or in CSE's base page (bank 0).
- `hygiene_after_userland` (`PLAT_HYGIENE`, the display) is P2's, so
  on m65 every return from user code ends at a pending body until P2:
  P1's tests stop there (testing.md).

Decisions for approval:
- **D-P1-1** User addresses through the user map (`FAR_USER`, four
  rows), not bank 0 only — +~35 B on m65, nothing on c64.
- **D-P1-2** A run past a row's edge is not translated again (`m
  bffc`'s last columns show `0.C000`; past `$FFFF` reaches `4.0000`):
  documented, not handled.
- **D-P1-3** (revised; operator, 2026-11-18: "the debugger must
  remain transparent … we go the hyppo route") The program's bank
  state is captured at every break and installed at every resume:
  the map through `hyppo_get_mapping` (the CPU has no instruction
  that reads `MAP`, book 14-42; the KERNAL's own convention — whoever
  sets `MAP` keeps its record, I-31, I-79/80 — cannot be asked of a
  debugged program), and with it the CPU port, which the trap needs
  (it is an I/O store) and which makes `m 00`/`m 01` the program's as
  on c64, and `$D030`.  The first draft's "the map is lost at a
  break, it cannot be read" was a claim from memory, not checked
  against the book — withdrawn.  Costs: one Hypervisor trap per
  break; the stub's shared CSE entry (≈ 80 of 80 bytes — if it does
  not fit, `STUB_BASE` moves down); M65Emu models the trap, recorded
  on both ROMs.
- **D-P1-4** `r` shows `z:` and `b:` on m65; bit 5 (`E`) stays `-`.
  The layout depends on the width (operator, 2026-11-18): the one-line
  80-column form now, the 40-column form a P2 item.
- **D-P1-5** The gate below is met at the routine level; the typed
  commands on m65 move to P2's gate.

Gate: every debugger contract that is platform-neutral passes on the
m65 build at the routine level — a fresh start, `RTS`, a user `BRK`,
a breakpoint and its resume, the NMI in user and kernel code, the `t`
/ `o` chain — in M65Emu, and a break in user code in xmega65; the
pending count for P1 at zero; the C64 PRGs byte-identical.  The same
commands typed at the prompt are P2's gate.

**P1 TDD analysis (2026-11-18) — approved 2026-11-18**, with `r`'s
layout split by width (80 columns now, 40 columns a P2 item).  The tests, written
first, in this order; each is red until its code lands.  Automation
judgement: everything P1 states is automatable on M65Emu with the real
ROM and the installed PRG — the BRKs, NMIs and `MAP`s run through the
real KERNAL's interrupt entry, so no frame is faked (unlike the C64's
`_fake_brk_at`); only what is *rendered* waits, because `io_putc`
writes the screen through P2's row tables.  Tier X confirms the two
recorded behaviours M65Emu models and one round trip end to end.

- [x] T1. M65Emu, flat accesses: `capture_m65_mem.py` records a flat
  read and write of `0.0000`/`0.0001` (with block 0 unmapped and
  mapped) and of the windows `FFD.0000–FFD.3FFF` under each `$D02F`
  key; `M65Memory` models both; `test_m65memory.py` replays them.
  (Harness, `tests/m65emu/`.)  Recorded 2026-11-18, feedback round:
  `0`/`1` flat are the RAM beneath the port (the delta had said the
  port; platform_layer.md and testing.md corrected); every window
  shows the one register bank, as `M65Memory` already models it.
- [x] T2. M65Emu, `hyppo_get_mapping`: `capture_m65_premise.py`
  records, on both ROMs, the six bytes for the user map, the CSE map
  and a map with a megabyte offset (the Attic's `$80`; MB `$08`
  crashes xmega65), whether `Y` names a CPU-view or a flat bank-0
  page, the registers and SP after the trap, and the trap from an
  interrupt handler with I set; the `Hypervisor` device answers it,
  every other trap still raises (`test_m65devices.py`).  A recording
  that contradicts the delta (the destination, a clobber) is a
  feedback round before the stub is written.  Recorded 2026-11-18,
  identical on 920413 and 920421: the six bytes are `MAP`'s X A Z Y
  operands and the two megabytes; the page is a CPU-view address
  under the current map (the stub's `$1F00` needs block 0 unmapped,
  which § 5.5 already asks); registers, flags and stack kept — no
  contradiction.
- [x] T3. M65Emu, the NMI: `schedule_nmi` on the m65 snapshot enters
  the KERNAL's NMI entry, which pushes the five-byte frame and jumps
  through `INMI`; and `MAP` holds an NMI until `EOM` (T9's stress case
  relies on it).  Done 2026-11-18 in `tests/integration/test_m65emu.py`
  (it needs the snapshot's ROM, so not `test_m65emu_harness.py`).
  Green at once: `MPU45GS02` already modelled both; the tests pin them
  (a mutant without the `MAP` hold fails).
- [x] T4. `FAR_USER` / `far_user` and `FAR_BANK`'s megabyte, in the m65
  macro bundle on M65Emu in clean mode (`test_platform_m65.py`): each
  row's edges — `$0000`, `$0001` (the RAM beneath the port), `$1F00`, `$BFFF`,
  `$C000`, `$CFFF`, `$D000`, `$D020`, `$DFFF`, `$E000`, `$FFFF` — read
  and written through the pointer; A, X, Y preserved by the routine;
  a pointer set to I/O and then `FAR_BANK`'d reaches bank 3, not
  `FFD.xxxx`; D-P1-2's edge pinned (`$BFFC` + Y = 4 reaches `0.C000`).
  Done 2026-11-18; plan change: `far_user` is mem.s's, which the macro
  bundle cannot link, so its rows run on the installed PRG
  (`test_m65_debugger.py`, against `M65Memory`'s user-map view); the
  megabyte and the edge stay in the bundle.
- [x] T5. The workspace bound on m65, on the installed PRG by `jsr`
  (`tests/integration/test_m65_debugger.py`): `bp_range_check` refuses
  `$1FFF` and `$C000` and takes `$2000` and `$BFFF`;
  `bp_range_check_step` also takes `brk_stub`; `_emit_byte` writes
  `$2000` and `$BFFF` and drops `$C000` with `_oor` set.  The c64 side
  is the existing suite plus the hash gate.
- [x] T6. The line parser in bank 3: `exec_line` on m65 with `r z:12
  b:16 x:05` in `line_buf`, stopped at `emit_reg` (rendering is P2's):
  `reg_x` = 5, `reg_z` = `$12`, `reg_b` = `$16`; a malformed field
  changes nothing (`;?syntax` path reached).  Red today: the parser
  reads bank 0.  Step (2) done 2026-11-18: `r x:05 a:3c` applies both
  fields (it timed out in the KERNAL before the root's `FAR_BANK`);
  `z:` / `b:` and the malformed field join with step (4).  Step (4)
  done: `r z:12 b:16 x:05` sets all three (`reg_z`, `reg_b` follow
  `reg_p` on m65, the labels `z b` extend `reg_labels`); `r z:12 b:1g`
  changes nothing.  `emit_reg`'s 80-column line is P2's (a vocal skip).
- [x] T7. The user-ZP view on m65 (`jsr` on the installed PRG):
  `zp_stage_prep` and `peek_user` take `$00`/`$01` from the captured
  port and every other base-page byte live from base page 0;
  `zp_poke` to `$00`/`$01` lands in the captured port, to `$02` in
  base page 0; a run from `$FFFC` stages the port from the image for
  its wrapped part (the c64 code's wrap) — the live part follows
  D-P1-2.
- [x] T8. The transitions (`test_m65_debugger.py`, each ROM; the m65
  counterpart of `test_kernel_transition.py`, real user code entered
  through `return_to_userland` / `restore_userland_state`, stopped at
  `hygiene_after_userland`, or at `cse_refresh` / `cse_recover`): a.
  fresh start and `RTS` (`DBG_RTS`, `brk_pc` = `cur_addr`, the sentinel
  at `$01F0`/`$01F1`); b. a user `BRK` with every register non-zero,
  `Z` and `B` among them (`B` set to a page of the program's); c. a
  breakpoint hit, the byte restored, then the resume running on to
  the `RTS`; d. an NMI in user code (`DBG_NMI`, the exact PC); e. an
  NMI in kernel code → `cse_refresh`, a live session's captured
  state unchanged; f. a `BRK` in kernel code → `cse_recover`, likewise;
  g. a `t` / `o` chain over a `JSR` and a taken branch, with
  `step_next_pc` and `arm_step_bp` as `cmd_step` uses them, SP bounded
  over 20 steps; h. user pushes above SP survive a break and a resume;
  i. `reg_sp` = the SP before the BRK (the 8-byte frame); j. base page
  0 untouched by the kernel across a break and resume (all 256 bytes,
  a pattern).
- [x] T9. The bank state (`test_m65_debugger.py`, each ROM; Principle
  7's stress shape): parametrised over a program that maps its own
  window (MAPLO offset, MAPHI with the Attic megabyte), one that banks
  the I/O out through the port, one that changes `$D030`, and all
  three; each breaks by breakpoint, step, user `BRK` and NMI, and after
  the resume reads back exactly what it set (`memory.flat_of()` over
  the CPU view, the port, `$D030`).  A `j` after such a run starts with
  the run premise's state.  The stress case: an NMI scheduled at each
  instruction from `PLAT_TO_USER`'s first store to `stub_user`'s `RTI`,
  each run resumed with `c` — the program completes as without it.
  Step (3) done 2026-11-18 (T7–T9 green on both ROMs).  The stress
  case found a real bug: an NMI in `PLAT_TO_USER` before the stub's
  `MAP` recorded the CSE map and CSE's registers as the program's —
  fixed by opening the m65 tail with a `MAP` hold and setting
  `in_userland` inside it.  Feedback round, into the docs: a megabyte
  outlasts a one-`MAP` switch, so the stub's switch to the CSE map is
  the two-`MAP` form; the stub's targets live in CSE's base page (the
  stub's 80 bytes are full); `$D030` is captured in
  `save_userland_state`; `setup_interrupts` holds interrupts itself;
  `BP_ABS` needs `a:` where the instruction has a zero-page form.
  P1's pending count is 0.
- [x] T10. Tier X (`tests/emulator/test_m65_break.py`, each ROM): a
  user `BRK` stopped at `hygiene_after_userland` with the snapshot, the
  CSE map and `B = CSE_BP` as M65Emu has them; a program that maps a
  window and banks the I/O out, breaks, is resumed through
  `restore_userland_state` from the monitor, and stores what it reads
  back where the test finds it.  Done 2026-11-18 on 920413 and 920421:
  the snapshot and the real Hypervisor's capture equal M65Emu's; the
  banked program reads back its window, `$34` and `$00` after `c`.
- [x] T11. The gates: the P1 pending count zero
  (`test_platform_audit.py`'s recorded counts: P1 4 → 0); the C64
  release PRGs byte-identical after every commit (T1 of P0); the m65
  areas bounded (P0's T4 — the stub's 80 bytes among them).

Not automated now, by design (vocal skips in `test_m65_debugger.py`,
pattern A, pointing at P2): the break panel, `emit_reg`'s line with
`z:` and `b:`, `m`'s and `.`'s rendering, and every command typed at
the prompt — P2's gate (D-P1-5).  `.bas` at `$2001` runs only through
`a`, whose source side is P2's: the c64 bytes are pinned by the hash
gate now, the m65 address by P2's `a` test.

Then the code, in this order — (1) the harness: T1, T2, T3; (2) the
far pointers: `far_user` and `FAR_USER`, `FAR_BANK`'s megabyte, the
set sites by zp.md's roles, the workspace bound, `.bas` — T4, T5, T6;
(3) the bank state, the stub and the handlers: `um_map`, `um_d030`,
the port image (`ZP_SAVE_LEN` 2), the stub's shared entry and
`stub_user`, `PLAT_TO_USER`, `setup_interrupts` through `VECTOR`, the
handlers' m65 bodies, `save_userland_state`'s `Z` and `B`, the seeds
— T7, T8, T9; (4) `r`'s `z:` / `b:` fields (T6's last part), Tier X
(T10), the pending count (T11).  One commit per step at least, the
hash gate green in each; optimization.md applies to every m65 body
(the stub first: it must fit its 80 bytes).

**P2 — the KERNAL API layer: screen and keyboard.**  **Gate met (2026-11-19)** — below, after the TDD plan.

Step-1 delta (written 2026-11-19; approved with the CDD Analysis,
2026-11-19; it builds on A1):
- [x] `FAR_BANK` at the set sites of the screen, string and source
  pointers (`ed_scr`, `_io_tmp`, `gap_lo`, `gap_hi`, `buf_base`,
  `ed_top_ptr`, `read_ptr`, `ed_tmp`, and `_io_scr` / `scr_src`, far
  from P2), with the screen's bank by mode (`FAR_BANK_SCREEN`) and the
  source region's `BANK_SRC` ([platform_layer.md § Far memory](platform_layer.md#far-memory),
  [zp.md](modules/zp.md)).
- [x] [platform_layer.md](platform_layer.md) § Terminal and
  § Display: the m65 bodies (A1's means), `screen_mode_set` and
  `io_geometry`, *The geometry* (run-time cells, operand defines), the
  MEGA65's keys; § Screen save (DMA, 80 × 50, refused mode change);
  § Info map (the m65 rows, `b.aaaa-bbbb`); § User transitions (the
  program's `SYSFLAGS`); § Constants (geometry, VIC-IV).
- [x] [cse_io.md](modules/cse_io.md), [screen.md](modules/screen.md):
  the m65 entries (`io_geometry`, the lookahead, far screen pointers,
  DMA fill / copy).
- [x] [editor.md](modules/editor.md) (§ On m65: the layout follows the
  mode, `LINE_MAX` 79), [repl.md](modules/repl.md) (`m` rows by width,
  `line_buf`, `emit_reg`, the panel's height), [debugger.md § `r`](modules/debugger.md#r)
  (40 columns: two rows), [gap_buffer.md](modules/gap_buffer.md) and
  [asm_src.md](modules/asm_src.md) (`LINE_MAX`).  log.md needs nothing:
  its rows are at most 28 columns and pad to the width.
- [x] [README.md § On the MEGA65](../README.md#on-the-mega65): the
  modes, the wider rows, the editor, the keys, the program's state.
- [x] [userland_contract.md § 2 On m65](userland_contract.md#on-m65):
  the clobbered screen-side list, `SYSFLAGS` preserved.
- [x] [testing.md § The m65 PRG on M65Emu](testing.md#the-m65-prg-on-m65emu):
  the REPL on m65, M65Emu against the editor recording, Tier X's REPL
  and `Q`.

**P2 analysis record (2026-11-19), doc against code — approved 2026-11-19.**
An inventory of every geometry and display site (all of `src/`): about
35 width sites (40, 39, 38), 11 height sites, 20 editor-row sites (22
rows, row 22, rows 23–24), the 1000-, 920-, 880- and 80-byte copies, 14
walks of `scr_lo` / `scr_hi`, 3 routines on VIC registers, 1 on colour
RAM; 9 pending bodies and 4 pending macros of P2.  Found:

- **`line_buf` overflows on m65** (42 bytes; `read_line` writes the
  width + 1): 82 bytes.
- **The source-line cap disagrees on m65**: the editor caps at the
  width − 1, the assembler at 39 (`ed_read_line`, `_line_buf`,
  `warn_long_lines`) — `LINE_MAX`, one platform constant.
- **`_io_scr` and `scr_src` are 16-bit** and cannot reach the 80 × 50
  screen in bank 4 (P0's finding); and about 20 far screen-pointer
  sites (the editor, `read_line`, main's INS / DEL, log's row tail,
  disk's `@putc_inv`) set no bank: `FAR_BANK_SCREEN`.
- **`vic_reset` clears `$D01A`** — on the MEGA65 that is the KERNAL's
  raster IRQ: the KERNAL's value instead.
- `cmd_step` moves up 3 rows for the break panel; the editor's status
  bar has its columns as literals; `emit_reg` has no m65 form;
  `BANK_SCREEN50` is used nowhere; the documented
  `screen_mode_set` / `screen_geometry` did not exist.
- Two edge bugs on both platforms, filed, not P2's: `io_puthex2`
  writes its second digit past the last column into the next row;
  disk.s's `@putc_inv` inverts the wrong cell when the clamp held the
  cursor at the last column.

Decisions (operator, 2026-11-18):
- **D-P2-1** An `m` row follows the width: 16 bytes in 80 columns, 8
  in 40; an edit takes up to 16 on m65.
- **D-P2-2** The display reset rewrites the VIC-IV registers to the
  KERNAL's set for the current mode (recorded per ROM) and keeps the
  screen's content.
- **D-P2-3** Function-key macros off while CSE reads keys; the
  program's `SYSFLAGS` is captured and restored with its bank state;
  a fresh start gets `$00`.  (Settles D-A1-5.)
- **D-P2-4** The editor uses the whole screen of the mode.
- **D-P2-5** `LINE_MAX` = 79 on m65 in every mode (c64 39); in 40
  columns a longer line shows `>` and cannot grow.

Decisions (approved 2026-11-19):
- **D-P2-6** `r` in 40 columns on m65: two rows, the c64 line and `r
  z:XX b:XX` — each re-executes on its own.
- **D-P2-7** The MEGA65's extra keys in P2: TAB is the editor's tab;
  HELP, F9–F14 and the ALT / MEGA combinations do nothing yet.
- **D-P2-8** The geometry as base-page cells set by `io_geometry`,
  named at inline sites through operand defines (`cpy WIDTH`:
  `#40` on c64, `scr_width` on m65), so the C64 builds stay
  byte-identical.
- **D-P2-9** A mode switch is `ESC 4` / `5` / `8` at the prompt (CSE
  obeys the sequence itself), clears the screen, and is refused in
  the editor.
- **D-P2-10** Clears, colour fills, scrolls and the screen save are
  one DMA job each on m65 (width × height, and 80 × 50 is 4000 bytes).

**P2 TDD analysis (2026-11-19) — approved 2026-11-19.**  The tests, written
first, in this order; each is red until its code lands.  Automation
judgement: all of P2 is automatable on M65Emu (the real ROM; the
typing queue takes `inject_keys`; the screen is read where the VIC-IV
shows it), provided M65Emu answers the editor calls as xmega65 does —
T1 checks that first.  Tier X confirms the prompt, the typed commands
and `Q`; what a human sees (colours, flicker) stays manual.

- [x] T1. M65Emu against the editor: `capture_m65_editor.py` also
  records the VIC-IV register set (`$D011`, `$D016`, `$D018`, `$D01A`,
  `$D031`, `$D054`, `$D058–$D05E`, `$D060–$D065`, `$D07B`) and the
  colour-RAM offset the KERNAL leaves after `ESC 4` / `5` / `8`;
  `tests/integration/test_m65_editor.py` replays every probe of
  `m65_editor.json` on M65Emu with each snapshot's ROM — the jump table,
  `SCRORG` / `PLOT` per mode and window, logical lines, the interrupted
  `BSOUT` (a sample), quote and insert mode, the keyboard calls, the
  base-page cells, the register sets.  A mismatch is an M65Emu fix
  (or a feedback round) before any P2 code.  Done 2026-11-19: the
  register sets are identical on both ROMs (the modes differ in
  `$D016`, `$D031` `$E0 / $E8 / $60`, `$D058` / `$D05E` 80 / 40, `$D062`,
  `$D07B` 24 / 49; the colour RAM at offset 0 in every mode, `$D01A`
  `$E1`).  Two mismatches, both fixed: M65Emu lacked the VIC-IV's hot
  registers (a write to `$D011` / `$D016` / `$D018` / `$D031` re-derives
  the text layout; the KERNAL's mode switches rely on it — the
  `VICHotRegisters` device, after xemu's vic4.c); the base-page probe
  measured from an arbitrary state (now from a fixed one).
- [x] T2. The MEGA65's keys: `GETIN`'s PETSCII for TAB, HELP, F9–F14
  and the ALT / MEGA / CTRL combinations, from the KERNAL's key table
  on M65Emu (typing events injected as the hardware queue presents
  them, xemu's mapping), recorded as a fixture the REPL and editor
  tests share; `$D60A`'s modifier bits per the book (F-3).  Done:
  the hardware, not the KERNAL, translates keys (`$D619`); the codes
  from xemu's tables in `tests/fixtures/m65_keys.json`; `GETIN` passes
  each through with the macros off and expands F1 with them on.
  Found: F9–F14 send CTRL + P / U / V / W / Y / Z's codes.
- [x] T3. The geometry (`test_m65_terminal.py`, new, each ROM, the installed
  PRG): `io_geometry` in 80 × 25, 40 × 25 and 80 × 50 sets `scr_width`,
  `scr_height`, `scr_last_col`, `scr_last_row`, `scr_ed_rows`,
  `scr_size`, `scr_bank` and the row tables as `SCRORG` and `$D062`
  give them; under a program's window it first leaves it.
- [x] T4. The terminal on m65: `io_putc`, `io_puts`, `io_puthex2`,
  `io_clear_eol` land in the mode's screen (bank 4 in 80 × 50) and
  clamp at its last column; `io_sync` puts the KERNAL's cursor where
  CSE's is (a `BSOUT` after it lands there); `io_kbhit` / `io_getc` /
  `IO_KBD_FLUSH` over a key typed into the queue and one `ADDKEY`ed;
  `IO_STOP_DOWN` with STOP held and released (`press_stop`).  Step (2)
  done 2026-11-19: T3 and T4 in `tests/integration/test_m65_terminal.py`
  (owner cse_io.md; the plan's `test_m65_repl.py` is for T8),
  `IO_STOP_DOWN` in the m65 macro bundle with a stand-in `ScanStopKey`.
  Feedback round: the base page could not take all the geometry —
  `scr_width` / `scr_last_col` stay there (the clamp's), the rest is
  cse_io's BSS, and `BP_PENDING` moved to `$AD`; `TZA` joined the
  raw-byte macros (`SCRORG`'s address high byte comes in Z);
  `ScanStopKey` joined the loader's gate.  P2's pending count 18 → 11.
- [x] T5. The display on m65: `vic_reset` after a program changed the
  VIC-IV registers (bitmap, 40 columns, raster IRQ off) writes the
  mode's recorded set back and keeps the screen's content;
  `restore_colors` fills the mode's colour RAM (width × height) and
  sets border and background; `reset_screen` clears width × height in
  the mode's bank; `scroll_up` in each mode; `kernal_screen_reset` turns
  a program's quote mode and window off; `screen_mode_set` round trips
  4 → 5 → 8; `PLAT_HYGIENE` gates the SID voices and sets CSE's
  `SYSFLAGS` bits.  Step (3) done 2026-11-19 in
  `tests/integration/test_m65_display.py` (owner screen.md).  Found:
  `$D018`'s hot write resets the character pointer, so `vic_reset`
  ends with `$0E` through `BSOUT` (the KERNAL's lowercase switch moves
  `$D069` only); M65Emu's hot-register model gained the character
  pointer; a char literal `'O'` under `-t c64` is `$CF` — ESC O is
  written `$4F`.
- [x] T6. The program's `SYSFLAGS` (`test_m65_debugger.py`, T9's
  shape): a program that sets bits 4–7, breaks and resumes reads them
  back; CSE reads raw function keys meanwhile; a fresh start gets
  `$00`.  Done: the KERNAL keeps `SYSFLAGS` in base page 0, so a fresh
  start's `$00` writes that cell — the program's state, not a clobber
  (the base-page test takes its snapshot with it set).  `um_sysflags`
  is BSS (the base page is full).
- [x] T7. Cold start on m65: `_main` to `main_loop_top` with Principle
  16's watchers (no `cse_brk_handler`, no `cse_recover`); the splash
  and the prompt at 80 × 25 as screen rows; the pending count's P2
  sites gone from the path.
- [x] T8. The REPL typed: `?`, `m` (16 bytes a row in 80 columns, 8 in
  40; a 16-byte edit in either), `.`, `d`, `r` (one row in 80, two in
  40, each re-executing), `i` (the m65 rows, `b.aaaa-bbbb`), a command
  line 80 columns wide (`line_buf`), `ESC 4` / `5` / `8` at the prompt,
  the break panel and `t`'s re-print in 40 and 80 columns.
- [x] T9. The debugger typed (moved from P1, D-P1-5): `j`, `g`, `c`,
  `t`, `o`, `b`, `r`, `d` at the prompt and the
  [dbg_reason × command matrix](modules/debugger.md#dbg_reason--command-matrix)
  through the REPL on the m65 PRG — the C64 suites' rows, parametrised
  over the platform where their assertions are platform-neutral.
  Step (4) done 2026-11-19: T7–T9 in `tests/integration/test_m65_repl.py`
  (owner repl.md; `M65Session`, the C64 Session on M65Emu — the C64
  rows re-stated there rather than parametrised, since the C64 suites
  drive `$C6` / `$D3` directly).  The code: `cmd_info`'s m65 rows (the
  `info_m65` table, `info_m65_rows`, `b.aaaa-bbbb` by `info_bank`, a
  whole bank's `65536b`); the splash and prompt rows, main_loop's keys,
  `read_line` and log's row tail on the run-time geometry with the
  screen's bank; `line_buf` `2 + SCREEN_WIDTH_MAX`; `m` rows by width
  (`mem_row`), edits up to `MEM_ROW_MAX`; `emit_reg`'s m65 rows and
  `cmd_step`'s panel height; ESC 4 / 5 / 8 at the prompt
  (`esc_armed`); `cur_addr` = `workstart`; the C64-only info strings
  and `info_emit_rows` gated off m65.  Found: **`io_kbhit` left Z from
  X** on m65 (`ldx #0` last), so main_loop's `beq @wait` never saw a
  key — fixed, Z from A as `IO_KBHIT`'s `lda $C6`; **`io_puts` set no
  bank** for its far `_io_tmp` — now `BANK_CSE`.  P2's pending count
  4 → 3 (the three values, T12).
- [x] T10. The editor on m65, each mode: its rows (`ED_ROWS`), the
  status bar (fields anchored right), typing up to `LINE_MAX` 79 and
  the cap at the last column in 40 × 25 with `>`, the screen saved and
  restored, `ESC 4` / `5` / `8` refused; the assembler reads 79
  columns (`;!N: truncated` past them), `warn_long_lines` at 79.
  Step (5) done 2026-11-19 in `tests/integration/test_m65_source_editor.py`
  (owner editor.md, 25 tests × 2 ROMs).  The code: the editor's rows
  and caps through the operand defines (`ED_ROWS`, `ED_STATUS_ROW`,
  the new `ED_LAST` / `scr_ed_last`, `WIDTH`, `LAST_COL`); the status
  bar's right fields by `_ed_status_right`, `free:` the program
  region; `screen_save` / `screen_restore` (screen.s, one DMA copy
  each); the context rows from the save; `LINE_MAX` (platform.inc)
  in `ed_read_line`, `_line_buf`, `warn_long_lines`.  Found: **the
  source text had no bank** — the gap buffer's far pointers were never
  given `BANK_SRC`, so the text landed in bank 0's program region
  (`$4000–$BFFF`) — now set by `gb_init` for the four that live in the
  text and per routine for the shared scratch pointers (`gb_home`'s
  `ed_tmp` was the last found, by the cursor-up test); **`workend`
  followed `buf_base`** on m65 — now `PROG_HI`.  Feedback round (CDD
  amendment, editor.md): a cursor left past the last column or below
  the last row by a mode change between editor visits is brought back
  on entry.  D-P2-10 read as the REPL's scroll: the editor's row
  scrolls stay the row loop on far pointers (editor.md, *The m65
  bodies*).
- [x] T11. Tier X (`tests/emulator/test_m65_boot.py`): the PRG to the
  prompt; xmega65's screen rows equal M65Emu's after the same commands
  (typed through `ADDKEY` from a driver); `Q` ends in BASIC 65 at
  READY with banks 2–3 reloaded.  Done 2026-11-19: one key per driver
  call (registers, P and `B` kept; back to where `main_loop` stopped),
  the run on to `main_loop`; 11 screens compared as text — the splash,
  `?`, `i`, `m`, `r`, `.`, `@`, `d`, the editor and back, 80 × 50 and
  back — equal on both ROMs; `Q` (shifted, `$D1`) and `y` reach READY.
  `wait_for_basic` cannot tell BASIC 65's map from CSE's (CSE's map is
  BASIC's), so the test waits for READY on the screen.
- [x] T12. The gates: the P2 pending count (18) to 0 — the bodies and
  the five values `IO_CX`, `IO_CY`, `SCREEN`, `SCREEN_WIDTH`,
  `SCREEN_HEIGHT`; the C64 PRGs byte-identical after every commit; the
  m65 budget raised in commits of their own.  Done: the three screen
  values are no placeholders but c64 constants only — no m65 code
  names them (screen.s's `SCR_W` / `SCR_H` gated to c64); the count
  is 0; m65-6502 22 753 B (unchanged by the step).

Not automated: what the screen looks like (colours, the 80 × 50
font, flicker) — manual in xmega65 and on hardware, a checklist row.

Then the code, in this order — (1) the harness: T1, T2; (2) the
geometry and the terminal: the operand defines (byte-identical on
c64), `io_geometry`, the far screen pointers and `FAR_BANK_SCREEN`,
cse_io's m65 bodies, the lookahead, `ScanStopKey` — T3, T4; (3) the
display: screen.s's m65 bodies, the DMA jobs, the VIC-IV tables, the
mode switch, `PLAT_HYGIENE`, `SYSFLAGS` in the bank state — T5, T6;
(4) the cold start and the REPL: `_main`'s steps, `set_charset`, the
splash, `line_buf`, `m`, `r`, `i`, the panel — T7, T8, T9; (5) the
editor and `LINE_MAX` — T10; (6) Tier X and the gates — T11, T12.  One
commit per step at least, the hash gate green in each; optimization.md
applies to every m65 body.

Gate: `?`, `m`, `.`, the editor and `Q` at 80 × 25 in M65Emu and
xmega65; 40 × 25 and 80 × 50 render; the debugger commands typed at
the prompt (`j`, `g`, `c`, `t`, `o`, `b`, `r`, `d`) and the lifecycle
matrix through the REPL (moved from P1, D-P1-5).

- **P2 gate met (2026-11-19):** T1–T12 green on 920413 and 920421 in
  M65Emu (`test_m65_editor.py`, `test_m65_terminal.py`,
  `test_m65_display.py`, `test_m65_repl.py`, `test_m65_source_editor.py`,
  the T6 rows of `test_m65_debugger.py`) and in xmega65
  (`test_m65_boot.py`, `test_m65_break.py`); the P2 pending count 0;
  the C64 PRGs byte-identical; m65-6502 22 753 B.  Code commits
  a09f7ff, 254841c, d71093c, e7fd330, 9caf1c6 and step (6).  Found on
  the way, fixed: `io_kbhit`'s Z, `io_puts`' bank, the source text's
  bank, `workend`; filed, not P2's: the two edge bugs of the analysis
  record (`io_puthex2`, disk.s's `@putc_inv`).  Left manual: what the
  screen looks like (colours, the 80 × 50 font, flicker).
- **Review of the P2 commits (2026-11-19):** one platform divergence
  fixed — the m65 `kernal_screen_reset` did not drop the keys typed
  while a program ran (the c64 body's `$C6` = 0 does), so they reached
  the REPL: now `io_kbd_flush` ends it.  Simplifications: `FAR_BANK` /
  `FAR_BANK_SCREEN` no longer save A (no site needs it), `scr_dma`
  writes only the job fields that vary, `screen_mode_set` ends in
  `reset_screen`, `gb_init` shares one `lda #0`, the m65 `io_kbhit`
  drops a meaningless `ldx #0`; the test helpers `cell` and the text
  modes moved into `M65Emu` / `harness.TEXT_MODES`; stale c64 numbers
  in shared comments (rows, columns, byte counts) rewritten in the
  operand defines' terms.  m65-6502 22 753 → 22 665 B.  Second pass
  (the review's open items): `i` and the splash list bank 5 in 80 × 50
  too — measured on M65Emu on both ROMs, the KERNAL's 80 × 50 (mode
  switches, scrolling, the editor's save and restore) writes nothing in
  banks 4–5 but its screen, 4.0800–4.179F, so the delta's "banks 4–5
  in 40 × 25 and 80 × 25" hid a free bank (amended: platform_layer.md
  § Info map, memory_design.md, repl.md); `warn_long_lines`' comments in
  `LINE_MAX` terms.  Not changed: a fresh start's `SYSFLAGS` is the
  premise's `$00` whole — D-P2-3, the operator's ruling, and the
  recorded premise.

**P3 — the disk and the distribution formats (PRG and D81).**  **Gate
met (2026-11-19)** — below, after the TDD plan.  Operator, 2026-11-19: "Postpone CRT to a later release, first release
will be PRG/D81 only" — the cartridge leaves P3 (§ Later release:
the m65 cartridge, below).

Step-1 delta (written 2026-11-19; approved 2026-11-19 with the
analysis):
- [x] [disk.md § On m65](modules/disk.md#on-m65): the units (8/9
  CBDOS's, the others IEC — the KERNAL routes), `ST` through `READSS`,
  the probe without clearing `ST`, `ptr` = `disk_local_ptr`, the
  directory into `DIR_BUF` `2.D000` (`PLAT_SETBNK DIR_BANK`, `FAR_BANK
  disk_ptr`), the pointer banks (`FAR_USER _io_tmp` in `disk_save_prg`,
  `FAR_BANK_SCREEN _io_tmp` in `@putc_inv`), the load targets.
- [x] [platform_layer.md](platform_layer.md): § Constants
  (`DISK_LOCAL_PTR`, the directory buffer), § Disk bank (`PLAT_SETBNK
  [bank]`, the units), § Pending bodies (no pending value left;
  `BP_PENDING` and `PLAT_PENDING_VALUE` go).
- [x] [zp.md](modules/zp.md) (`disk_local_ptr`; the segment bound back
  to `$B0`), [memory_design.md](memory_design.md) (`2.D000–2.FFFF` the
  directory buffer).
- [x] [build_system.md](build_system.md): every target works on m65;
  the D81 from `release` and `disk` (`c1541`, `cse <version>,01`, the
  PRG as `cse-m65`); `make run` adds `-8 cse-m65.d81`; `make size` on
  m65; the guard test's row.
- [x] [testing.md § The m65 PRG on M65Emu](testing.md#the-m65-prg-on-m65emu),
  *The disk on m65*: the virtual drive moved to `EmuBase`, M65Emu's
  traps at the jump table (recorded), `ST` at `0.0090` (recorded),
  `$D012` advancing, `test_m65_disk.py` on unit 10; Tier X on the
  D81, unit 8.
- [x] [README.md § On the MEGA65](../README.md#on-the-mega65): starting
  from the D81, `make run`'s keys, `Q`, `$` / `l` / `s` on any unit.
- [x] The cartridge out of the first release: build_system.md (the
  targets, the tree, the CRT paragraph rewritten from A3's record),
  platform_layer.md § Loader, loader.md, memory_design.md,
  testing.md, README.md.
- [x] D-P3-8's feedback round (step (5)): the KERNAL's map record in
  the bank state — [platform_layer.md § User transitions](platform_layer.md#user-transitions),
  [debugger.md](modules/debugger.md) (`bank_state_swap`, `um_kmap`),
  [main.md](modules/main.md), [glossary.md](glossary.md) (*bank
  state*), [userland_contract.md](userland_contract.md), testing.md
  (the run premise's record).

**P3 analysis record (2026-11-19), doc against code — approved 2026-11-19**
(D-P3-1 as amended by the operator: no cartridge in the first release).
Recorded on M65Emu with both ROMs (920413, 920421):

- **The disk path.**  `$` on unit 8 hangs in M65Emu: the KERNAL hands
  unit 8 to CBDOS, which polls the floppy controller in the interface
  ROM (`$C9E7–$CB06`), and M65Emu models none.  On unit 10 (IEC) the
  KERNAL reaches `LISTEN` through the jump table (`OPEN` → `$F426` →
  `jsr $FFB1` → `JMP ($0336)` → `$CC69`, the interface ROM); all eight
  serial entries are `JMP (vector)` into `$0334–$0343` on both ROMs.
  So C64Emu's virtual drive (traps at the jump table) serves IEC units
  on M65Emu unchanged.  Without a drive, the KERNAL's IEC delay loop
  polls `$D012` (`$CB9A`) — static in M65Emu, so it hangs: M65Emu needs
  a raster line that advances.
- **`ST`.**  `READST` (`$FFB7`) is `JMP` to `lda $90` · `rts` on both
  ROMs: the MEGA65 KERNAL keeps `ST` in base page 0's `$90`.  disk.s
  writes `ST` (the probe clears it) and reads it directly — no KERNAL
  cell on m65: `READSS` only (D-A1-1's rule).
- **`DISK_LOCAL_PTR`.**  `ptr` reads only filenames in CSE's view —
  `str_setup`'s `(ptr),y`, then `SETNAM` with `ptr`'s value — so a
  plain 2-byte base-page cell does: not a far pointer, as the delta
  had it.  CSE's base page uses `$00–$AB`; with it, `$00–$AD`.
- **The directory.**  `list_directory` loads `$` to `BASIC_START`
  (`0.2001` on m65, the user's program region) and walks it through
  `disk_ptr`, whose bank nothing sets.  A full D81 directory is under
  10 K; `2.D000–2.FFFF` is CSE's unused 12 K reserve.
- **The pointer banks.**  `disk_save_prg` reads the program through
  `_io_tmp`, left at `BANK_CSE` by `io_puts` — so the m65 `s` would
  save CSE's bank 3, not the user's program; `@putc_inv` writes the
  screen through `_io_tmp` without the screen's bank (bank 4 in
  80 × 50).  And the filed edge bug: `@putc_inv` inverts the wrong cell
  when the clamp held the cursor at the last column (both platforms).
- **The build.**  `make disk` / `size` with `PLATFORM=m65` are refused;
  `size_report.py` prints a C64 memory map whatever the build.
- **The cartridge** (P3's third format): A3's record (§ Analysis
  tasks) — the ROM copies 8 K and jumps to `$8000`; a hardware
  cartridge shows 16 K unbanked; `Q` from a cartridge start would
  restart CSE (the reset path finds the cartridge again).  Postponed
  to a later release (the operator's ruling above).

Decisions (approved 2026-11-19):
- **D-P3-1** P3 is the disk on m65 and the D81 (this delta); the
  cartridge is a later release's (operator: the first release is PRG
  and D81 only).
- **D-P3-2** M65Emu's disk tests use an IEC unit (10) and the shared
  virtual drive; CBDOS (units 8/9) is Tier X with `cse-m65.d81`.
  (Alternative: model the floppy controller and a D81 in M65Emu — the
  CBDOS path in Tier I, at the cost of a device model.)
- **D-P3-3** The directory buffer is `2.D000–2.FFFF`: `$` leaves the
  user's memory alone on m65.  (Alternative: the C64's way, the
  program region from `BASIC_START`.)
- **D-P3-4** `DISK_LOCAL_PTR` = `disk_local_ptr`, a plain 2-byte cell.
- **D-P3-5** `make run PLATFORM=m65` = `-prg` as now plus `-8
  cse-m65.d81` (CSE starts at once; the D81 is there for `$` / `l` /
  `s`).  (Alternative: `-8` with `-autoload`, the D81's own start.)
- **D-P3-6** Fix the filed `@putc_inv` bug in P3 on both platforms,
  since the routine changes anyway: the C64 PRGs change by that fix
  alone (their hashes re-recorded in its own commit).  (Alternative:
  leave it filed.)  **Amended in step (2), on a new fact:** the bug
  is unreachable — the header it inverts is at most 32 columns
  (`fl_buf` keeps 30 characters) — so it is closed, not fixed, and the
  C64 PRGs stay byte-identical (§ Bugs).
- **D-P3-7** `make size PLATFORM=m65`: `size_report.py` takes the
  platform and prints the segment and module parts only.
- **D-P3-8** (feedback round, step (5); operator 2026-11-19: "Swap
  the map record").  Tier X on the D81 found: a KERNAL disk call
  through CBDOS (unit 8) returns under the KERNAL's map record
  `0.011C–011F` — the interface ROM's IEC / DOS wrapper and the
  KERNAL's far-call return end in `LDQ $011C` · `MAP` (both ROMs) — and
  the record holds the `SYS` map, so a PRG `s` / `l` came back with
  CSE's code mapped away (a BRK in bank 0's zeros).  M65Emu's IEC unit
  never takes that path.  The fix: the record is part of the bank
  state — the CSE map while CSE runs (`bank_state_swap` at every break
  and, through `dbg_init`, at the cold start), the program's own at
  every resume (`um_kmap`, written inside `PLAT_TO_USER`'s hold — the
  P3 code review), the user map at a fresh start.  The one KERNAL cell CSE writes on m65;
  the alternative, a bank-0 trampoline restoring CSE's map after each
  call, needed bank-0 space CSE does not have.

**P3 TDD analysis (2026-11-19) — approved 2026-11-19.**  The tests, written
first, in this order; each was written red, before its code.
Automation judgement: everything but real drive timing is automatable — the
KERNAL's IEC path on M65Emu (a virtual drive behind the jump table),
CBDOS on the D81 in xmega65 (Tier X).

- [x] T1. The virtual drive, shared (`tests/emu_base.py`): C64Emu's
  `attach_drive`, `Drive1541`, `IECBus` move to `EmuBase`, behaviour-
  neutral — every C64 disk test (`test_disk.py`, `test_repl_disk.py`,
  `test_editor.py`'s) green unchanged.  The bus accepts a `JMP` or a
  `JMP (vector)` at each of the eight entries and returns through the
  platform's stack (M65Emu: the 45GS02's, E = 1); `ST` is the KERNAL's
  `$90` on both.  New, on M65Emu (each ROM): `attach_drive(10)` serves
  `OPEN` · `CHKIN` · `CHRIN` of a file through the real KERNAL;
  `READSS` reports EOI at its end; with no drive on unit 10 `OPEN`
  fails with device not present instead of hanging — M65Emu's `$D012`
  advances (a raster counter beside the latch), which the KERNAL's IEC
  delays poll.
- [x] T2. disk.s on m65 (`tests/integration/test_m65_disk.py`, new,
  owner disk.md, each ROM, unit 10): `test_disk.py`'s contract —
  without a drive: the error codes, no file left open, an empty
  status, no hang; with one: a PRG loaded to its header address and to
  a given one in bank 0, saved from bank 0 (the bytes of the user's
  program, not CSE's bank 3), replaced with `@`; SEQ save and load with
  their counts; the status line; `list_directory`'s header, entries,
  blocks free and the STOP break — into `DIR_BUF` (`2.D000`) with the
  program region `0.2000–0.BFFF` untouched, its reversed header in the
  screen's bank in 80 × 25, 40 × 25 and 80 × 50.
- [x] T3. The REPL over it (`test_m65_disk.py`, typed through
  `M65Session`): `$10` (and `cur_device` 10 after it), `s` / `l` of a
  PRG range and of the source (the editor's text back in bank 2),
  `;!long` after a SEQ load at `LINE_MAX`.
- [x] ~~T4. `@putc_inv` (D-P3-6, both platforms): the directory's header
  reversed at the right cells when the clamp holds the cursor at the
  last column — a C64 test in `test_disk.py` and its m65 twin in T2.~~
  Dropped with D-P3-6's amendment: no directory header reaches the
  last column.
- [x] T5. The build (`test_makefile_guards.py`): `make disk` and
  `make release PLATFORM=m65` write `build/cse-m65.d81` with `c1541
  -format "cse <version>,01" d81` and the PRG as `cse-m65`; `make run
  PLATFORM=m65` adds `-8` with it; `make size PLATFORM=m65` runs
  `size_report.py` for the m65 PRG (segments and modules, no C64 map).
- [x] T6. Tier X (`tests/emulator/test_m65_d81.py`, each ROM): the
  D81 (`-8`, `-autoload`) starts CSE to the prompt; on unit 8, through
  CBDOS, typed as in `test_m65_boot.py`: `$` lists `cse-m65` as
  `c1541 -list` does, the display keeping the VIC-IV's own font
  (CHARPTR `$001800`); `s` of a PRG range and `l` back (the bytes
  equal, the file as `c1541` reads it); the source saved from the
  editor, read back by `c1541`; CBDOS's status `00,ok,00,00` (no
  space after the code, unlike a 1541's).  It found D-P3-8.
- [x] T7. The gates: P3's pending count 2 → 0 (`PLAT_PENDING_VALUE`,
  `BP_PENDING` gone); the C64 PRGs byte-identical; the m65 budget
  held (22 750 B within 22 753 B: no raise).

The code went in this order — (1) the harness: T1; (2) the C64
`@putc_inv` fix: T4 (dropped, D-P3-6 amended); (3) disk.s on m65 — `READSS`, `disk_local_ptr`, `DIR_BUF`, the pointer
banks, `PLAT_SETBNK [bank]`, the pending values gone: T2, T3, T7; (4)
the build: T5; (5) Tier X: T6; then the P3 close (Step 5, the gate).

- **P3 gate met (2026-11-19):** T1–T3 and T5–T7 green on 920413 and
  920421 — in M65Emu (`test_m65_disk.py` on IEC unit 10, the IEC rows
  of `test_m65emu.py`, the map-record rows of `test_m65_debugger.py`)
  and in xmega65 (`test_m65_d81.py`: the D81 through CBDOS on unit 8,
  with `test_m65_boot.py` and `test_m65_break.py`); the P3 pending
  count 0, no pending value left; the C64 PRGs byte-identical;
  m65-6502 22 750 B, within the P2 budget (22 753 B: no raise in P3).
  Code commits 016f9aa, ffd9b1d, d1c86a4, b92b388, f9e3ddf.  Found on
  the way, fixed: D-P3-8 (CBDOS's calls return under the KERNAL's map
  record), `M65Session.idle()` stepping past the harness's traps (P2's
  harness); recorded on both ROMs: the KERNAL's serial entries are
  `JMP (vector)`; `LISTEN` / `TALK` note a slow device in `$A2` bit 7
  and `LOAD` reads byte by byte only then (else its fast loader); `ST`
  and `LDTND` are base page 0's `$90` and `$98`; a `RUN`-started PRG
  has `MSGFLG` `$00` (the snapshot `$80`) and the `SYS` map in the
  KERNAL's map record; a filename for `SETBNK`'s filename bank must be
  in CSE's view (`$2000` and up — all of CSE's are); CBDOS's status
  reads `00,ok,00,00`.  Closed, not fixed: `@putc_inv`'s
  last-column case (unreachable, D-P3-6).  The cartridge is a later
  release's (below).  Left manual: real drive timing, a physical
  MEGA65's internal drive.

**Later release: the m65 cartridge** (not in R7's first release;
operator, 2026-11-19).  Starts from A3's record (§ Analysis tasks):
its own delta settles the bootstrap that fetches past the ROM's 8 K,
a banked type for the hardware (an unbanked cartridge shows 16 K) or
xmega65's flat 32 K, `Q`'s exit (a reset restarts the cartridge), the
`.CRT` writer in `dev/`, and Tier X with `-cart`.

**P4 — the CPU layer on the platform.**  **Gate met (2026-11-19)** —
below, after the TDD plan.  P4 = slice 1 Phase B (B1–B7,
B4b, its prerequisite bugs) and the debugger's 45GS02 step, now with
an m65 build to run on: the m65-45gs02 build replaces m65-6502.  Its
deltas are slice 1's ([assembler_syntax.md](assembler_syntax.md),
the CPU-layer module docs), brought up to slice 2's reality below.

Operator, 2026-11-19 ("Go for P4.  Mind that the line disassembler
needs to make room for up to five hex bytes"), and the rulings asked
for in the analysis:
- **D-P4-1** `d` / `.` rows on m65 always have five byte columns —
  every `u` view, every screen mode; the mnemonic at column 24, a row
  38 columns at most, so 40 columns hold it.  C64 stays at three.
- **D-P4-2** A `.` row re-entered over matching bytes keeps its width:
  a 16-bit branch lists like an 8-bit one, so `.` passes `asm_rel16`
  and the unchanged row writes the same bytes.
- **D-P4-3** The debugger's step is in P4 and follows the real 45GS02
  whatever `u` selects (prefixes, 16-bit branches, `BSR`, `JSR (ind)`
  / `(abs,X)`, `RTN #`); with it the c64-65c02 `BBR` / `BBS` step bug.
- **D-P4-4** A3b stays deferred, its own cycle.
- **D-P4-10** (operator, 2026-11-19, after the analysis; its 65C02
  member dropped by D-P4b-1) The m65 CPU
  set is every CPU but the 6510: {6502, 65C02, 4510, 45GS02} (`asm_cpu`
  0, 2, 3, 4; 45GS02 the default) — the 45GS02 runs none of the
  6510's illegal opcodes.  `u` selects the assembler's CPU and the
  disassembler's view, as on the C64.  The 65C02 member: one
  generated bitmap, `mn7_c02` (16 B), marks the keys and extensions
  the 65C02 has; at `asm_cpu` 2 the 4510-only modes (`(e,sp),y`,
  far, a written `,z`, `REL16`) are refused and `(e)` is the eight
  `(zp)` opcodes; the disassembler's 65C02 view is a second bitmap
  over the 4510 map, listing `ZPIZ` as `($nn)`.  (An intermediate
  ruling, a 45GS02-only listing, was withdrawn the same day.)

Step-1 delta (written 2026-11-19; approved 2026-11-19 with the analysis):
- [x] [repl.md](modules/repl.md): five byte columns on m65 (the block
  dump, § Line format, `emit_dot`), `.` takes up to 5 pairs, mode 2
  keeps the width (`asm_rel16`), `dot_assemble`'s word with a digit
  and the m65 forms, `u` per build (6510 on c64-65c02, D2).
- [x] [README.md](../README.md): the poke's 1–5 bytes on the MEGA65;
  § On the MEGA65 *The CPU*.
- [x] [asm_line.md](modules/asm_line.md): the suffixes as built (no
  "planned"), `_asm_sink` 4 B on `MEGA_SUPPORT`, zone B a range on
  m65, zones D/E assembled, `asm_rel16`.
- [x] [opcode_lookup.md](modules/opcode_lookup.md) (`mn_modes_x`, the
  m65 `oplen_tbl` block — retired in step (9)), [dasm.md](modules/dasm.md) (KDATA map blocks
  on m65, the 6502 and 65C02 views over the 4510 map — D-P4-10 — no
  "planned"), [addr_mode.md](modules/addr_mode.md),
  [mn_classify.md](modules/mn_classify.md), [symtab.md](modules/symtab.md):
  "planned" gone; [assembler_syntax.md](assembler_syntax.md): `ldq
  ($fb),z` (LDQ's row is `ZPIZ`).
- [x] [debugger.md](modules/debugger.md) § Next-PC: the m65 table,
  `BBR` / `BBS`, the ROM boundary per platform.
- [x] [build_system.md](build_system.md): m65-45gs02 the one m65 build
  (m65-6502 retired), the consumer matrix's debugger row, golden files
  per CPU set (`asm_dasm_45gs02.json`); [platform_layer.md](platform_layer.md);
  [testing.md](testing.md) (the m65 `asm_core` / `dasm` bundles).
- [x] Slice 1's list: B3 (the wide immediate is B4's), B4b (the stamp
  landed in f13e739), A3b deferred.

**P4 analysis record (2026-11-19), doc against code — approved 2026-11-19.**
- **The build.**  The Makefile forces `CPU := 6502` on m65; no source
  defines or reads `MEGA_SUPPORT` / `CPU_45GS02`; `CPU_CEIL` is passed
  and read by nothing.  `conftest.PROD_DEFS` has the C64 sets only;
  `Bundle(platform="m65")` works.  The m65 asm bundles must run on
  `MPU45GS02` (`_asm_emit` stores through `FAR_STA`, `[ptr],z`).
- **The generators.**  `dev/mnemonic_tables.py` knows the C64 sets
  only; given the 45gs02 set it dies in validation (no m65
  categories, no Q zone, two mask planes for 20 modes, zone B a single
  profile — the m65 branches are a range: `REL`, `REL`+`REL16`,
  `REL16`).  `dev/dasm_tables.py` dies on 20 modes in nibbles, has no
  Q map, and its subset test fails on `$EA` (the 6502 view's `NOP`
  against the 4510 map's `EOM`, D3); with the 65C02 view (D-P4-10)
  the eight `(zp)` opcodes differ too (`ZPI` against `ZPIZ`).  `instruction_set.py` serves the
  `4510` / `45gs02` views (98 keys); the model is 36 profiles, 7 delta
  rows × 20 modes, 284 B (up to 45 profiles, 320 B, if adjacency
  forces copies).  `oplen_tbl` has one C64 content, linked on m65 too.
- **The classifier.**  mn6 on m65 today; mn7 over the m65 keys needs
  its own `T` (bbbc64's `mn7gs` search is the reference).
- **The assembler.**  No suffix scan; zones D/E are `jmp asm_error`
  (the prerequisite bug — on m65 the 4510 keeps all four bit-ops);
  zone B handles `REL` only; the gate has the CMOS `cmp #2` path only;
  `_asm_sink` is 3 B (`cpx #3`), short for a 5-byte instruction at
  `$FFFF`; addr_mode has none of the m65 forms.  `asm_pc` / `asm_out`
  are far pointers already and `_asm_emit` stores far.
- **`.cpu` / `u`.**  `set_cpu` accepts `65xx` only and checks no set
  (`.cpu 65c02` works on m65-6502); `u` cannot parse `4510` /
  `45gs02` and masks by build.
- **The disassembler.**  No peel, no IMM16 / REL16 formats, no `,z` /
  `,sp),y` suffixes (an unknown suffix falls into `),y`), no `[ ]`,
  8-bit branch targets only, 4-bit modes; `_dasm_in` 3 B.
- **The REPL.**  `emit_dot` hard-codes 3 columns; `.` parses 3 pairs
  (`rp_hexbuf` 3 B, the poke's `cmp #3`), so a 5-byte row re-entered
  would hand bytes to `dot_assemble`; `dot_assemble` stops at a digit.
  A REL16 branch re-entered unchanged would shrink (D-P4-2).
- **The debugger.**  `step_next_pc` uses the C64 `oplen_tbl` and the
  `(op & $1F) = $10` branch test; its BRA / `JMP (a,X)` paths are
  `CMOS_SUPPORT` only, absent on m65; `BBR` / `BBS` are linear, so a
  taken one escapes the step on c64-65c02 too.
- **Room.**  m65-6502 is 22 750 B (budget 22 753).  Code window
  `$2000–$7FFF`: 2 529 B free; data window `3.8000–3.A0FF`: about
  7 200 B free; CSE's base page: 2 B free (P4 needs none).  Estimated
  growth: classifier +150, asm tables +250, asm_line / addr_mode
  +250–400, dasm tables +250 (KDATA) and peel / formats +150, REPL and
  debugger +200 — roughly 1.2–1.5 K, most of it code.

Decisions (approved 2026-11-19):
- **D-P4-5** The generators: cse's `mnemonic_tables.py` and
  `dasm_tables.py` gain the m65 set {6502, 65C02, 4510, 45GS02} — m65
  categories, the Q zone, zone B as a range, a third mask plane;
  byte-wide modes, the Q map, the listing-name rule across views,
  the 6502 and 65C02 subset views (D-P4-10), five view entries,
  `mn7_c02`; an m65 `oplen_tbl` block (retired in step (9): the step
  takes the disassembler's length).  bbbc64's `asm_tables.py`
  and `mn7gs` are the reference, not the source (cse selects the CPU at
  run time; bbbc64 does not).
- **D-P4-6** On m65 the generated tables live in KDATA (the data
  window, always mapped while CSE runs), the code window kept for code.
- **D-P4-7** The two prerequisite bugs land first, each in its own
  step: the bit-op mnemonics (c64-65c02 assembles `RMB` … `BBS`;
  the 65c02 golden file re-recorded) and the `.cpu` / `u` CPU set (D2).
  Each C64 build they grow gets its budget raise in a commit of its
  own.  The KDATA-bound bug is C64-only and stays out of P4.
- **D-P4-8** `_asm_sink` is 4 B on `MEGA_SUPPORT` only.
- **D-P4-9** m65-45gs02 gets its golden file and speed baseline in P4
  (`asm_dasm_45gs02.json`, cycles from `MPU45GS02`); its size budget
  is raised in a commit of its own before each step that grows it.

The code, in this order — (1) the bit-op mnemonics (D-P4-7); (2) the
CPU set of `.cpu` / `u` (D2); (3) the generators' m65 set, host tests
only (D-P4-5, D-P4-6); (4) the m65-45gs02 build: defines, the m65
bundles on `MPU45GS02`, mn7 over the m65 keys, m65-6502 retired (B1,
B2); (5) mode_parse and asm_line on m65 (B3, B4, B4b, D-P4-8); (6)
`.cpu` / `u` on m65 (B5); (7) the disassembler (B6); (8) the REPL's
five columns, `.` with five pairs and `asm_rel16` (B7, D-P4-1, D-P4-2);
(9) the 45GS02 step (D-P4-3); (10) the golden file, Tier X, the P4
close (D-P4-9).

Step (1) done 2026-11-19 (budget e24cc75, then the feature commit):
every mn7 build reads the digit; zones D / E assemble on c64-65c02;
mode_parse's ZPREL now hands asm_line the whole target (`asm_opr`)
and the zero-page byte (`asm_tmp2`) — the old low-byte-only output
could not compute a far offset (a contract change found while
coding, addr_mode.md).  Measured: c64-6510 +24 B, c64-65c02 +89 B
(budgets raised), c64-6502 −12 B and m65-6502 −15 B (the shared
offset helper; budgets lowered); asm sweep cycles over the old cases
6502 −0.02 %, 6510 +1.9 %, 65c02 +2.5 %, worst case +9.4 %; the three
golden files re-recorded with the 768 digit rows (96 accepted on
65c02).  Found on the way, fixed in its own commit (853a533):
`disk.s`'s `jmp (callback)` vector at `$CEFF` in the debug c64-65c02
build — the BSS segment is now 2-aligned.

Step (2) done 2026-11-19: one table, `cpu_names` (the build's members,
value + name), and one scan, `cpu_lookup` (asm_src.s), serve `.cpu`,
`u` and `u`'s listing; c64-65c02 offers the 6510 (D2).  Every build
shrank: c64-6502 −40, c64-6510 −61, c64-65c02 −55, m65-6502 −49 B
(budgets lowered).

Step (3) done 2026-11-19, host-side: `mnemonic_tables.py` builds the
m65 set (45 profiles — G pairs and Q groups repeat their members — 7
rows × 20 modes, three mask planes, zones B 1–3 F 4 C 5 D 6 E 7 G 8
Q 16 H 35; `mn7gs`, 0 false positives; `mn7_c02`; the 4510's
`oplen_tbl` block), validated derive-or-die over the four views and
the prefixed rows; `dasm_tables.py` the one 4510 map with the 6502 and
65C02 bitmaps, the Q map, byte modes, 98 names, all in KDATA (695 +
196 B), the view tables padded per platform so the C64 blocks stay
byte-identical.  The bundle-driven sweeps take a set once it has a
bundle (`PROD_DEFS`, step (4)).

Step (4) done 2026-11-19: the m65 build is m65-45gs02 (`_45gs02_DEFS`;
m65-6502 retired), 23 642 B (budget eaa3662).  dasm.s reads the m65
map — byte-wide modes, the bitmap offset in `dasm_cpu_bm` — and the
C64 gate makes the build a 6502 assembler until step (5); `$EA` lists
`eom` (D3).  The m65 `asm_core` and `dasm` bundles (`M65_CONFIGS`)
link by `dev/m65_test.cfg` and run on M65Emu in clean mode through
`asm_dasm_runner`; the classifier sweep and table check over the 98
keys pass.  Found on the way: `mnemonic_tables.py` iterated a
frozenset, so the m65 profile numbering changed with Python's hash
seed — sorted now, and a test generates under two seeds.  Tier I and
Tier X (52) green on the new build.

Step (5) done 2026-11-19: mode_parse reads `(e),z`, `(e,sp),y` /
`(e,s),y`, `[e]`, `[e],z` (`_au_far`); asm_line on `MEGA_SUPPORT` reads
the `q` suffix, gates by the m65 matrix (the 65C02 row through
`mn7_c02`), takes the Q profile at effective + 1, dispatches the
zone-B range, chooses REL / REL16 from one 16-bit distance (forward:
REL; the `asm_rel16` request), applies the far / 65C02 / IMM16 rules
and emits `$42 $42` / `$EA` before the opcode; `_asm_sink` is 4 B;
`asm_opcode_lookup` reads the third plane.  test_asm_m65.py: all 950
rows of the four views assemble at their CPU, the gate matrix, the
word, the Z rule, far, stack-relative, IMM16, branch width, the
`$FFFF` edge; test_opcode_lookup's sweep and a pass-stable far branch
in a source (test_m65_asm_src.py) on m65 too.  Found while coding:
`asm_opcode_lookup`'s new third-plane test cleared C on the hi-plane
rejection path (a rejected mode 8–15 read as accepted, opcode `$00`).
m65-45gs02 24 141 B.  C64 PRGs byte-identical.

Step (6) done 2026-11-19 by step (2)'s table: `cpu_names` holds the m65
set under `CPU_45GS02`, so `.cpu` and `u` take 6502, 65c02, 4510 and
45gs02 and refuse 6510 on m65 — tests only (T6).

Step (7) done 2026-11-19: dasm.s on `MEGA_SUPPORT` snapshots 5 bytes,
peels the prefixes at `asm_cpu` 4 (Q by the Q map, far by the map's
`ZPIZ`, both; the snapshot shifted, `_dasm_pfx`), adds them to the
length, lists Q names and `q` stems, and formats `#$1234`, 16-bit
targets, `),z`, `,sp),y`, `[ ]`, `ZPIZ` as `($nn)` (the 65C02 view, the
Q-map-2 forms) and the accumulator bare.  test_dasm_m65.py: every
opcode at `asm_cpu` 0 / 2 / 3 / 4 as its view, every prefixed row at
4, no peel below, and the asm → dasm → asm round trip over the 45GS02
view.  m65-45gs02 24 484 B.

Step (8) done 2026-11-19: `DOT_MAX` (3 c64, 5 m65) sizes `.`'s pairs,
`rp_hexbuf`, `emit_dot`'s copy and columns; `.` re-entered over
matching bytes disassembles them first and passes `asm_rel16` for a
16-bit branch; `dot_assemble` keeps `[`.  M65Session tests: five
columns in every mode (the 38-column row at column 24 in 40), a
five-byte poke, unchanged rows re-entered byte for byte (16-bit
branches in reach among them), an edited branch by distance, the m65
forms through `.`; test_m65_repl's rows are five columns wide.  Found
on the way, in the harness: the screen-text helpers knew no `[` `]`
(`_scr`, `decode_screen_codes`).  m65-45gs02 24 510 B.

Step (9) done 2026-11-19: on `MEGA_SUPPORT` `step_next_pc` reads the
instruction's length and base opcode from the disassembler at
`asm_cpu` 4 (`dasm_insn_pre`, `step_len`), whatever `u` lists; a
prefixed instruction is linear; `$x3` 16-bit branches, `BRA` `$83`,
`BSR`, `JSR (ind)` / `(abs,X)`, `RTN #` and `JMP (ind)` without the
wrap follow debugger.md's m65 table; `$7C`, `$80` and `$xF` need no
`asm_cpu` check.  m65 links no `oplen_tbl` (the generator's m65 block
retired).  c64-65c02: `BBR` / `BBS` step as branches (they were
linear, so `t` ran a taken one through) — one `asm_cpu` check now
guards `$7C`, `$80` and `$xF`; the 3-byte branches put `PC + 3` in
`step_next_lo` through the linear add (the two slots are alike).
cse-cmos.prg re-recorded (the deliberate C64 change); 6510 and 6502
byte-identical.  Found on the way: `.`'s width check (step 8) read the
bytes with `dasm_insn`, whose far pointer kept stale bank bytes and
which skips the user-ZP image — it now shares `emit_dot`'s staged read
(`DOT_DASM`).  Tier X `test_m65_step.py`: a typed program stepped in
xmega65 lands where M65Emu does, `JMP ($30FF)` included (no wrap on
the real CPU).  c64-65c02 21 879 B, m65-45gs02 24 714 B.

Step (10) done 2026-11-19: the golden sweeps take the m65 set's cases
(every opcode behind each prefix; every 4510 and 45GS02 row with each
spelling of its mode) and `asm_dasm_45gs02.json` is recorded from
063220c; `test_golden_asm_dasm.py` holds it.  Tier X
`test_m65_asm_run.py`: a program typed with `.` (`PHW #`, `PLA`, `LDQ`
/ `STQ`, a far `LDA`, a taken 16-bit `BEQ`) and run with `j` stores
the predicted bytes in xmega65 and M65Emu; the typed-run loop is
`test_m65_boot.typed_run`, shared with `test_m65_step.py`.

**P4 TDD analysis (2026-11-19) — approved 2026-11-19.**  The tests, written
first, step by step; each is red until its code lands.  Automation
judgement: all of it is automatable — the generators on the host,
the assembler and disassembler as bundles (py65 for the C64 sets,
`MPU45GS02` for the m65 set), the REPL and the debugger on the PRGs
(C64Emu, M65Emu), the real CPU in xmega65 (Tier X).  Left to the
hardware: O1 and O3, as before.

- [x] T1. Bit-op mnemonics (step 1; `test_asm_line.py`, the c64-65c02
  bundle): `rmb0`–`rmb7` / `smb0`–`smb7 $12` assemble the opcode with
  the digit in bits 6:4; `bbr0`–`bbs7 $12,target` likewise, the
  target as zone B's (`REL` only, out of reach `;?syntax`); `rmb $12`,
  `rmb8`, `lda3`, `rmb0x` are `;?syntax`; on c64-6510 `rmb0` is
  `;?cpu`, on c64-6502 `;?syntax`.  `dot_assemble` passes `rmb3 $12`
  (`test_repl.py`); a source line `bbs7 $12,label` assembles in both
  passes (`test_asm_src.py`).  The 65c02 golden file is re-recorded
  with the digit rows (their asm cases were `;?syntax` before).
- [x] T2. The CPU set of `.cpu` / `u` (step 2; on each C64 PRG):
  `.cpu` accepts exactly the build's set and refuses any other value
  as it refuses an unknown one today; `u 6510` works on c64-65c02; `u`
  lists the set, the active one marked.
- [x] T3. The generators' m65 set (step 3; host tests, the
  `model` fixtures of `test_mnemonic_tables.py` and
  `test_dasm_tables.py` parametrised over it): every existing rule
  holds for the m65 set; three mask planes; zone B a range in the
  order `REL`, `REL`+`REL16`, `REL16`; the Q zone's groups adjacent;
  the categories of mn_classify.md; byte-wide modes; the Q map equal
  to `instruction_set.py`'s Q forms (the seven `($nn)` ones flagged
  2); the m65 set's one map with the 6502 and 65C02 views as bitmaps
  over it (`ZPI` = `ZPIZ` for the 65C02 view), `$EA` `EOM` in every
  view; five view entries; `mn7_c02` equal to the 65C02 view's keys
  and extensions; the m65 `oplen_tbl` block = the 4510's
  lengths (retired in step (9) with its test); the m65 `mn7` `T` with no false positive over the invalid
  strings (as the C64 test).  The C64 blocks byte-identical (the C64
  PRG hashes hold).
- [x] T4. The m65-45gs02 build (step 4; `test_makefile_guards.py`,
  `conftest.PROD_DEFS`): `PLATFORM=m65` passes `CPU_45GS02`
  `MEGA_SUPPORT` `CPU_CEIL=4` `DEFAULT_CPU=4`; the m65 `asm_core` and
  `dasm` bundles link and run on `MPU45GS02` in clean mode; the
  classifier test over every m65 key and the invalid strings; after
  the cold start `asm_cpu` = 4.  Every m65 Tier I and Tier X suite of
  P0–P3 stays green on the new build.
- [x] T5. The assembler on m65 (step 5; the m65 `asm_core` bundle):
  every row of the 6502, 65C02, 4510 and 45GS02 views through
  `asm_line` at each `asm_cpu` gives the oracle's bytes or error (the
  sweep the golden file records); targeted: the m65 gate matrix cell
  by cell, its `asm_cpu=2` row by `mn7_c02`; at `asm_cpu` 2 `lda ($12)`
  is `$B2 $12`, `lda ($12),z` `;?syntax`, `lda ($12,sp),y` and
  `lda [$12]` `;?cpu`, `jsr ($1234)` and `stx $1234,y` refused as on
  a 65C02, `bra` out of reach `;?syntax`;
  the suffix rules (`q`, digit, `staq` = `stq`, `nop` = `eom` = `$EA`);
  the Z rule (`(e)` / `(e),z` per Q form, `,z` where Z is not added
  refused); `(e,sp),y` and `(e,s),y`; `[e]` / `[e],z` and their
  `;?cpu` at `asm_cpu` 0 / 3; the prefix order `$42 $42 $EA op`;
  `PHW #$1234`; branch width — in reach `REL`, out of reach `REL16`,
  a forward target `REL`, `BSR` `REL16` only, `asm_rel16` forcing
  `REL16` and cleared after the instruction; the sink — a 5-byte
  instruction ending at `$FFFF` accepted, one byte later refused,
  nothing at `$0000`/`$0001`.  Source assembly (`test_asm_src.py`,
  m65): a forward and a backward far branch give the same addresses
  in both passes.
- [x] T6. `.cpu` / `u` on m65 (step 6; M65Session): `.cpu 6502`,
  `65c02`, `4510`, `45gs02` set 0 / 2 / 3 / 4, `6510` refused;
  `u` lists `6502 65c02 4510 45gs02` with the active one marked.
- [x] T7. The disassembler on m65 (step 7; the m65 `dasm` bundle):
  every opcode at `asm_cpu` 0 / 2 / 3 / 4 and every prefix sequence
  the peel accepts (`$42 $42` + each Q opcode, `$EA` + each
  far-capable one, both) lists as the oracle, with its length; the
  peel only at `asm_cpu` 4 (`$42` alone `neg`, a lone `$EA` `eom` in
  every view); the 65C02 view lists `$B2 $12` as `lda ($12)` and a
  4510-only opcode as `...`;
  the formats: `#$1234`, a 16-bit branch target counted from the last
  byte, `($12),z`, `($12,sp),y`, `[$12],z`, the Q names and
  decorations, the seven `($nn)` Q forms.  Round trip: every row
  assembled, listed and assembled again gives the same bytes (A5's
  round trip, on the m65 set).
- [x] T8. The REPL on m65 (step 8; M65Session, each mode): `d` rows
  with five columns, the mnemonic at column 24, the longest row
  within 40 columns; `. 42 42 ea b2 10` pokes five bytes; RETURN on an
  unchanged `d` row writes the same bytes for a sample of every mode
  and prefix, a 16-bit branch in reach among them; an edited row
  assembles by the usual rules; `dot_assemble` takes `rmb3`, `ldq`,
  `staq`, `[`, `,z`, `,sp),y`; the break panel and `t`'s row show five
  columns.  `test_m65_repl.py`'s `3001:.  ea        nop` row becomes
  the five-column `eom` row.  The C64 rows are unchanged (the
  existing tests).
- [x] T9. The 45GS02 step (step 9; `test_m65_debugger.py`): every row
  of debugger.md's m65 Next-PC table through `step_next_pc`, at
  `asm_cpu` 0, 2, 3 and 4 alike — prefixed lengths (Q, far, both), the
  16-bit branches under `t` and `o`, `BRA`, `BSR`, `JSR (ind)` /
  `(abs,X)`, `RTN #`, `JMP (ind)` without the page wrap — and `t` /
  `o` run on M65Emu landing where the CPU goes.  On c64-65c02 (C64Emu)
  `BBR` / `BBS` under `t` and `o`, taken and not.  Tier X: a stepped
  program with a Q, a far and a 16-bit branch in xmega65 stops where
  M65Emu stops — `JMP (ind)` at `$xxFF` among them, the real CPU's
  answer on the wrap.
- [x] T10. The close (step 10): `asm_dasm_45gs02.json` recorded and
  held by `test_golden_asm_dasm.py`; `test_size_budget.py`'s
  m65-45gs02 entry; Tier X — a program assembled by CSE (Q, far,
  16-bit branches, `PHW`) runs in xmega65 with the results the oracle
  predicts.

- **P4 gate met (2026-11-19):** T1–T10 green — Tier U and I on
  M65Emu and the C64 bundles (6195 passed), Tier X on 920413 and
  920421 in xmega65 (164 passed)
  (`test_m65_boot.py`, `test_m65_break.py`, `test_m65_d81.py`, and
  P4's `test_m65_step.py`, `test_m65_asm_run.py`).  The m65 build is
  m65-45gs02 (m65-6502 retired): the CPU set {6502, 65C02, 4510,
  45GS02}, `asm_cpu` 4 by default; five byte columns in `d` / `.`;
  the debugger steps the 45GS02 whatever `u` lists.
  `asm_dasm_45gs02.json` recorded (1792 dasm + 6520 asm cases; a
  cycle on M65Emu is an instruction).  Sizes: m65-45gs02 24 714 B;
  c64-6510 21 192 B, c64-6502 20 834 B, c64-65c02 21 879 B — every
  C64 change deliberate and recorded (steps (1), (2), (9)).  Code
  commits 853a533, 5de8c9e, f4cbc93, fe0eabe, 98965a0, 2b3dd38,
  7cd6ed4, 035bb97, 7a931c5, 60c2c1c, 063220c and the close.  Found
  on the way, fixed: the bit-op mnemonics and the CPU-set gate (the
  prerequisite bugs), disk.s's callback on an odd address (BSS
  2-aligned), mode_parse's ZPREL output (the whole target),
  opcode_lookup's third-plane C, the generators' iteration order
  (hash-seed test), `.`'s width-check read (`DOT_DASM`), c64-65c02's
  `BBR` / `BBS` step.  Recorded: `aslq a` is `ASLQ` with the label
  `a` (a Q form takes no explicit accumulator, asm_line.md); `PHW`
  pushes the low byte first; the real CPU's `JMP ($xxFF)` does not
  wrap.  Deferred: A3b (D-P4-4).

**P4b — no 65C02 on the targets.**  **Gate met (2026-11-19)** — below,
after the TDD plan.  Operator, 2026-11-19: "Drop cmos
support from both our targets, but assembler and disassembler are to
retain a fully supported and tested cmos mode for later ports").  No
CBM machine has a 65C02; what it cost was measured first (P4 review
follow-up): on m65 about 130 B and the hardest special cases (`(e)`
as `ZPIZ`, `mn7_c02`, a second view bitmap); on the C64 a whole build
with its fixtures, golden file, hash and budget, but almost no code —
the 4510 is a 65C02 with additions, so the 65C02's machinery stays
for m65 either way.

Rulings (operator, 2026-11-19):
- **D-P4b-1** The targets have no 65C02: the c64-65c02 build is
  dropped (`make CPU=65c02` is refused like any unknown CPU), and the
  m65 set is {6502, 4510, 45GS02} (`asm_cpu` 0, 3, 4) — D-P4-10's
  65C02 member goes.
- **D-P4b-2** The assembler and the disassembler keep a **CMOS mode**,
  fully supported and tested, for a later 65C02 port: the CPU set
  reshaped to {6502, 65C02} (`asm_cpu` 0, 2 — no 6510 member, whose
  illegals no 65C02 machine runs), built only as test bundles
  (`asm_core`, `dasm`, `mn7`, `asm_src`) and held to its golden file.
- **D-P4b-3** The debugger's 65C02 step paths go (platform code; a
  later port writes its own step); the 45GS02 step keeps its rows.

Step-1 delta (written 2026-11-19; approved 2026-11-19 with the analysis):
- [x] [build_system.md](build_system.md) (the builds table and the
  CMOS mode, the consumer matrix, the classifier keys rule, the
  `oplen_tbl` content, the directory layout, the default test PRG),
  [testing.md](testing.md) (the default PRG, the bundle variants, the
  per-CPU fixture), [asm_line.md](modules/asm_line.md) (variants, the
  gate matrices, the word),
  [mn_classify.md](modules/mn_classify.md) (key sets per set, no
  `mn7_c02`), [dasm.md](modules/dasm.md) (one subset view per set),
  [opcode_lookup.md](modules/opcode_lookup.md) (`oplen_tbl`, zone C in
  the CMOS mode), [debugger.md](modules/debugger.md) (no 65C02 rows),
  [repl.md](modules/repl.md), [assembler_syntax.md](assembler_syntax.md),
  [project.md](project.md), README, glossary, asm_err.md,
  addr_mode.md, architecture.md, optimization.md, project_layout.md,
  [vice_test_plan.md](vice_test_plan.md) (two C64 variants).

**P4b analysis record (2026-11-19), doc against code — approved
2026-11-19.**
- **Build.**  The Makefile builds c64-65c02 (`_65c02_DEFS`, the
  `release` / `debug` / `_dist` / `disk` / `size` rules, `cmos/`
  dirs, `cse-cmos` on the D64); `test_size_budget.py` and
  `c64_prg_sha256.json` hold it; `test_build_parity.py` compares every
  `PROD_DEFS` set to the Makefile.
- **Generators.**  `CPU_SETS['65c02']` has the views 6502, 6510,
  65c02; both C64 `mn7` blocks hold all 114 names; `oplen_lengths()`
  merges the 6510 and 65C02 rows with the crash-yield rule; the 65c02
  set's disassembler has two maps (65C02, 6510); fixed zones are
  numbered as a prefix of A B F C D E, which the reshaped set breaks
  (D and E without a C key).  On m65: the 65c02 view, `mn7_c02` /
  `key_c02`, `C02_REFUSED`, the `ZPI` = `ZPIZ` view rule, two view
  bitmaps (`dasm_cpu_bm` = 1 + offset).
- **asm_line.**  The C64 gate's `cat` 11 reject and the digit scan
  are compiled into c64-6510, which then has no `cat` 01 / 11 or digit
  key; m65: `_asm_c02`, the gate's `asm_cpu` 2 branch, the 65C02 block
  of `_asm_m65_mode`, `@b_try16`'s 65C02 check.
- **dasm.**  m65: `@paren_z`'s `asm_cpu` 2 check and the two-bitmap
  offset path.
- **asm_src.**  `cpu_names` offers 6510 on `CPU_65C02` and 65c02 on
  `CPU_45GS02`.
- **debugger.**  `.if CMOS or MEGA` blocks with their C64 `asm_cpu`
  checks, the `CMOS_SUPPORT` `JMP ($xxFF)` path, and P4 step (9)'s
  c64-65c02 `BBR` / `BBS` step.
- **Tests.**  `cse_prg` / `cse_release_prg` are the CMOS PRGs and
  `cse_prg_per_cpu` has a `cmos` member; tests run 65C02 behaviour on
  the PRG (the step's `JMP (abs,X)`, `BBR` / `BBS` and no-wrap rows,
  `.cpu` / `u` per build, the REPL's bit-op `.`); the 6510 and 45gs02
  golden files hold the present answers (`STZ` `;?cpu` on c64-6510,
  `asm_cpu` 2 cases on m65).
- **Measured cost** (P4 review follow-up): m65 ≈ 130 B; c64-65c02's
  own code 12 sites; 910 of 6278 collected tests are its variants.

Decisions (approved 2026-11-19):
- **D-P4b-4** Every set's classifier holds exactly its own keys: the C64
  `mn7` exception goes; c64-6510 answers `stz` with `;?syntax` (no CPU
  of its set has it), as c64-6502 already does.  One `T` serves the
  6510 and CMOS blocks.
- **D-P4b-5** `oplen_tbl` is the 6510 view's lengths: the crash (JAM)
  opcodes `$x2` are 1 byte, the conflict check and the crash-yield
  rule go.  A deliberate C64 change (the C64 hashes re-recorded).
- **D-P4b-6** The CMOS mode keeps the zone order A B F C D E with one
  unused zone-C profile, so asm_line's fixed-zone table stays indexed
  by `pidx`.
- **D-P4b-7** The digit scan is compiled where the set has digit keys
  (`BIT_OPS`: the CMOS mode, m65), not into c64-6510.
- **D-P4b-8** The default C64 test PRG is the 6510 build (debug and
  release); `cse_prg_per_cpu` is {6510, 6502}.  The un-suffixed
  bundle names stay the `65c02` set's, now the CMOS mode, so the
  bulk of the asm tests keep it exercised; 65C02 behaviour tested on
  the PRG moves to the bundles, the debugger's goes with its code.
- **D-P4b-9** Goldens: `asm_dasm_65c02.json` (reshaped set),
  `asm_dasm_6510.json` (D-P4b-4) and `asm_dasm_45gs02.json` (no
  `asm_cpu` 2) re-recorded, each in the commit that changes it;
  `asm_dasm_6502.json` unchanged.  Budgets: c64-65c02 leaves
  `BUDGET`; the others are lowered to their new sizes in the commits
  that shrink them.

Code order: (1) the generators — the CMOS mode reshaped, per-set
keys, `oplen_tbl`, zone C, the m65 set without the 65C02 — with the
bundle tests; (2) asm_line and asm_src on the C64 and in the CMOS
mode (gate, digit scan, `cpu_names`); (3) m65 without the 65C02
(asm_line, dasm, asm_src); (4) the build and the fixtures (Makefile,
default PRG, budget, hashes, parity); (5) the debugger's 65C02 paths;
(6) the close — full suite, Tier X, Step 5, the P4b record.

**P4b TDD analysis (2026-11-19) — approved 2026-11-19.**  The tests,
written first, step by step; each is red until its code lands.  Where
a test holds today's 65C02 answer it is rewritten to the new contract,
not deleted, unless its subject goes (the debugger's 65C02 paths).
- [x] T1. The generators (step 1; `test_mnemonic_tables.py`,
  `test_dasm_tables.py`, `test_mn_classify.py`): the `65c02` set's
  views are 6502 and 65c02; each set's classifier block holds exactly
  its keys (6510 102, CMOS 68, the m65 98), the C64 and CMOS blocks
  over one `T`, no false positive in either; `oplen_tbl` is the 6510
  view's lengths (`$x2` 1, no conflict path left); the CMOS mode's
  zones A B F C D E with an unused C; the m65 set's views 6502, 4510,
  45gs02, no `mn7_c02`, one view bitmap; the CMOS set's disassembler
  one map and a 6502 bitmap.  `test_m65_c02_marks_what_the_65c02_has`
  goes with `mn7_c02`; the `mn7` bundle has `6510` and `65c02`
  variants.
- [x] T2. The assembler on the C64 sets and in the CMOS mode (step 2;
  `test_asm_line.py`, `test_asm_src.py`, the golden files): every
  cell of asm_line.md's C64 / CMOS gate matrix per bundle — on
  `asm_6510_syms` a 65C02 key (`stz`, `rmb0`, `bra`) is `;?syntax`,
  on the CMOS bundle a 6510 illegal (`lax`) is `;?syntax` and `.cpu
  6510` an error; the digit scan absent from c64-6510 (`rmb0`, `lda4`
  `;?syntax`); `.cpu` takes exactly each set.  The CMOS bundle's
  existing tests that use 6510 illegals move to `asm_6510_syms`.
  `asm_dasm_65c02.json` and `asm_dasm_6510.json` re-recorded (D-P4b-9).
- [x] T3. m65 without the 65C02 (step 3; `test_asm_m65.py`,
  `test_dasm_m65.py`, `test_m65_repl.py`): the views 6502, 4510,
  45gs02 (`asm_cpu` 0, 3, 4); the gate matrix without the `asm_cpu`
  2 row; `u 65c02` and `.cpu 65c02` refused, `u` listing `6502 4510
  45gs02*`; the lower-CPU refusals 6502 → 4510 and 4510 → 45gs02.
  `asm_dasm_45gs02.json` re-recorded.
- [x] T4. The build and the fixtures (step 4; `test_makefile_guards.py`,
  `test_build_parity.py`, `test_build_freshness.py`,
  `test_clean_build.py`, `test_size_budget.py`, `test_platform_audit.py`,
  conftest): `make CPU=65c02` refused; `make release` / `debug` build
  the 6502 and 6510 PRGs (and m65), the D64 two files; parity over the
  Makefile's sets (the CMOS mode excluded by name); `BUDGET` and the
  hashes without c64-65c02, the 6510 and 6502 hashes re-recorded
  (D-P4b-5); `cse_prg` / `cse_release_prg` the 6510 PRGs,
  `cse_prg_per_cpu` {6510, 6502}; the bundles with no CPU-gated code
  on the `6510` `-D` set.  The C64Emu tests that ran 65C02 behaviour on
  the PRG (test_repl's `u` / bit-op `.`, test_asm_src's per-build
  `.cpu`) hold the two C64 sets; their 65C02 cases live in the CMOS
  bundles (T2).
- [x] T5. The debugger (step 5; `test_kernel_transition.py`): on the
  C64 builds the opcodes the 65C02 gives other meanings are the
  6510 view's — `$0F` (`SLO` abs) 3 bytes, `$80` (`SKB` #) 2, `$7C`
  1 (no row names it; `d` lists `...`) — and `JMP ($xxFF)` wraps,
  whatever `asm_cpu` holds; `TestStepBitBranch`, `test_jmp_ind_no_wrap_65c02` and
  `test_jmp_abs_x_vector_from_user_zp_65c02` go with the code they
  test.  The m65 step tests (`test_m65_debugger.py`) hold unchanged
  at `asm_cpu` 0, 3, 4.
- [x] T6. The close (step 6): the full suite, Tier X, the C64 hashes
  and budgets at their new values, the audits clean.

Steps (1), (2) and (4) done 2026-11-19, one commit: the generators'
set change moves the assembler and the PRGs at once, so they could not
land apart.  `mn7_6510` / `mn7_cmos` (mn7 over each set's categories,
one `T`; `hashes.py` untouched, it is shared with bbbc64); a legal key
is `cat` 1 only in a set with the 65C02, so the C64 blocks — c64-6502's
too — hold `cat` 00 and 10 alone; the CMOS mode's unused zone-C
profile; `oplen_tbl` from the 6510 view (`$7C` is 1 byte: no 6510 row
names it, and `d` lists `...` — before P4b the 65C02's `JMP (a,X)` made
it 3).  asm_line: a gate per set (none on c64-6502), the digit scan
under `BIT_OPS`; asm_src: `.cpu 6510` only on `CPU_6510`.  The Makefile
builds 6502 and 6510 and refuses any other C64 `CPU` (there was no
such guard; `CPU=6503` built a broken PRG).  Tests: the gate matrices
assert the error category; `test_assemble` runs an illegal on the 6510
bundle; `TestDotBitOps` went (no C64 set has a digit key; m65 covers
`. rmb3`); the debugger's 65C02 tests went and `TestNmosStep` (T5's)
holds the C64 step at `asm_cpu` 0, 1, 2.  Goldens re-recorded: 6510
(294 CMOS cases `;?cpu` → `;?syntax`, disassembly identical) and the
CMOS mode (the `asm_cpu` 1 cases gone, 1068 illegals `;?cpu` →
`;?syntax`).  c64-6510 21 192 → 21 153 B, c64-6502 20 834 → 20 808 B,
both hashes re-recorded (the deliberate C64 change); m65 unchanged.

Step (3) done 2026-11-19: the m65 set is {6502, 4510, 45GS02} —
`mn7_c02`, `key_c02`, `C02_REFUSED` and the `ZPI` = `ZPIZ` view rule
gone from the generators, one view bitmap (the disassembler's
two-bitmap offset path gone), `_asm_c02` and the gate's `asm_cpu` 2
branch, the 65C02 block of `_asm_m65_mode`, `@b_try16`'s 65C02 check
and `@paren_z`'s gone; `cpu_names` offers 65c02 on `CPU_65C02` only.
`asm_dasm_45gs02.json` re-recorded (only the `asm_cpu` 2 cases gone,
the rest identical).  m65-45gs02 24 595 → 24 458 B.

Step (5) done 2026-11-19: the debugger's `.if CMOS or MEGA` blocks
are `.ifdef MEGA_SUPPORT`, the C64 `asm_cpu` checks and the
`CMOS_SUPPORT` no-wrap path gone, `asm_cpu` imported on m65 only — no
build assembled them since step (4), so all three PRGs are
byte-identical (T5's tests, `TestNmosStep`, landed with step (4)).

- **P4b gate met (2026-11-19):** T1–T6 green — 5958 passed, Tier X
  168 passed on 920413 and 920421, the gating doc audits clean.  The
  builds are c64-6502, c64-6510 and m65-45gs02 ({6502, 4510, 45GS02});
  the CMOS mode {6502, 65C02} lives in its bundles and its golden file.
  Sizes: c64-6510 21 153 B, c64-6502 20 808 B (both hashes
  re-recorded, deliberate), m65-45gs02 24 458 B; c64-65c02 left
  `BUDGET`.  Code commits 7b8eefd, f51fbe3, 4d3bf53 and the close.
  Found on the way: the Makefile had no guard against an unknown C64
  `CPU` (`CPU=6503` built a broken PRG), now refused; the doc audits
  read the cmos debug build (now the 6510's).

- **P4b review (2026-11-20, operator: "The entire assembly and
  disassembly chain needs a full review after the cmos surgery"):**
  four reviewers (generators, assembler, dasm / REPL / debugger, docs
  and tests), each finding checked against the live code.  The
  generator now writes `cpu_set.inc` — the mode index, the `asm_cpu`
  values and per set `INSN_MAX`, `SET_EXT`, `HAS_ZONE_C` / `HAS_ZONE_D`
  — so asm_line.s, addr_mode.s, dasm.s, repl.s and debugger.s share
  one source for what four of them typed by hand (`MODE_*`, `DOT_MAX`
  / `DASM_INSN_MAX`, `cpx #4`), and derive their `.ifdef`s from the
  set instead of from `USE_MN6` / `CMOS_SUPPORT` / `MEGA_SUPPORT`
  by hand (`BIT_OPS` became `HAS_ZONE_D`).  Stripped: the CMOS and m65
  gates into one body (the Q-name lines MEGA-only); c64-6502's zone C
  and c64-6510's D / E dispatch entries and bodies; the C64 ZPREL
  parse (no C64 set has the form); the dead `asm_slot` store (a
  write-only ZP cell since before m65) and `_dasm_opc` (a copy of
  `_dasm_in[0]`), both cells held unallocated; the disassembler's
  `dasm_cpu_bm` table (one subset view per set: the generated
  `DASM_SUBSET_CPU` names it) and two m65 branch-range forks that no
  longer needed the range; the debugger's three hand-written
  `brk_pc + n` adds and a copy of `@jmp_abs`.  Generators: the
  C64-platform ladder (`PLATFORM_VIEWS`, `EXT_VIEW`, `key_category`)
  and a duplicate Entry construction replaced by one `_entry`, the
  multi-bitmap generality gone — every table byte-identical.  Stale
  comments and docs (114 mnemonics, 65C02 build, two bitmaps, the
  debugger's duplicated Next-PC rows) rewritten; tests derive the CPU
  sets from the generator's registry.  Deliberate C64 change (hashes
  re-recorded): c64-6510 21 153 → 21 080 B, c64-6502 20 808 →
  20 732 B; m65-45gs02 24 458 → 24 400 B.  5959 passed, Tier X 168.

**P5 — the contract closed:** the ROM versions the port is verified
on (920413, the floor, and the current one; the Open ROMs boot to C64
mode and cannot run the m65 build — [build_system.md § MEGA65 ROM](build_system.md#mega65-rom)) in Tier I; the
m65 size and cycle gates; every *stated with P<n>* resolved; the CDD
Report.

Step-1 delta (written 2026-11-20; approved 2026-11-20 with the analysis):
- [x] [build_system.md](build_system.md) § MEGA65 ROM: *the verified
  ROMs* (920413 the floor, 920421 the current one) and how a newer
  joins; § Golden files: the m65 speed gate is an instruction-count
  gate (no cycle model); the `test_m65_roms.py` row.
  [testing.md](testing.md) § M65Emu: the m65 tiers need every verified
  ROM's snapshot; the pending-body count gone from Tier U.
  [platform_layer.md](platform_layer.md): every seam has its m65 body;
  § Pending bodies a history note (the macros and the count retired).
  [memory_design.md](memory_design.md): verified on 920413 and 920421.
  [dasm.md](modules/dasm.md): test_dasm holds the round trip of every
  set.

**P5 analysis record (2026-11-20), doc against code — approved
2026-11-20.**
- **ROMs.**  Snapshots exist for 920413 and 920421 (`build/m65_state/`,
  format 3); `rom/mega65.rom` is V920421.  Every m65 Tier I fixture
  and every Tier X fixture runs on each snapshot present
  (`snapshot_dirs()`), but nothing names the verified ROMs: a machine
  with only one snapshot runs half the matrix and reports green.
- **Gates.**  Size: `BUDGET` holds m65-45gs02 (24 400 B).  Speed:
  `test_golden_asm_dasm.py` holds `asm_dasm_45gs02.json`'s totals and
  per-case limits — in instructions, as `MPU45GS02` counts one per
  instruction; no m65 gate is in cycles, and M65Emu has no cycle
  model.  Behaviour: the 45gs02 golden file.  A5's round trip exists
  for the m65 set only (`test_round_trip_over_the_45gs02_view`), not
  for the C64 sets or the CMOS mode.
- **Pending bodies.**  No `PLAT_PENDING` site since P3; the macro
  (`platform.inc`), the audit's `pending_counts()` and two tests in
  `test_platform_audit.py` hold a count of zero and guard nothing.
- **CDD Report.**  Neither slice has one.
- **Open items carried past R7's first release** (not P5's work; the
  report lists them): A3b (ZP recompaction, D-P4-4), the KDATA linker
  bound (C64), bbbc64's shared-file contract, the hand-numbered profile
  scheme in `instruction_set.py`, the m65 cartridge.

Decisions (approved 2026-11-20):
- **D-P5-1** The verified ROMs are 920413 and 920421, named in
  build_system.md § MEGA65 ROM; `test_m65_roms.py` fails a run that has
  any snapshot but not every verified ROM's (naming the capture
  command), and passes vacuously with none (the m65 tests skip).
- **D-P5-2** The m65 speed gate is the instruction-count gate it is;
  no cycle model is added to M65Emu (the 45GS02's timing — 40 MHz,
  wait states, the bus — is not what the gate guards: a regression in
  work done).
- **D-P5-3** `PLAT_PENDING`, its count and its tests are retired.
- **D-P5-4** A5 closes in P5: the asm → dasm → asm round trip over
  every row of every set (the C64 sets and the CMOS mode on py65), and
  gates 1–3 measured for every build and recorded under A5.
- **D-P5-5** The CDD Report of R7's CPU and platform layers is an entry
  of [cdd_log.md](cdd_log.md) — the changes, the unplanned ones, the
  follow-ups — and the slice-2 status line closes.

**P5 TDD analysis (2026-11-20) — approved 2026-11-20.**
- [x] T1. The verified ROMs (`tests/integration/test_m65_roms.py`, owner
  build_system.md): the list equals build_system.md's; with the real
  `build/m65_state/` each verified ROM has a snapshot of the current
  format; on a temporary directory holding one of the two, the check
  fails and names the missing ROM; on an empty one it skips.
- [x] T2. The round trip (`test_dasm.py`): every row of every view of
  the 6502, 6510 and CMOS sets assembled, listed and assembled again
  gives the same bytes and the listed length is the row's.
- [x] T3. The pending mechanism gone (`test_platform_audit.py`): its
  two tests removed; the platform-literal audit names no
  `PLAT_PENDING`; `platform.inc` defines neither macro.
- [x] T4. The close: the gates measured (sizes, golden totals per set)
  recorded under A5; full suite, Tier X on both ROMs, audits clean.

Code order: (1) T1 and the ROM list; (2) T2; (3) the pending
mechanism retired; (4) the gate record, the CDD Report, the close.

- **P5 gate met (2026-11-20):** T1–T4 green — 5968 passed, Tier X 168
  passed on 920413 and 920421, the gating doc audits clean.  The
  verified ROMs named and held (`test_m65_roms.py`); the m65 size gate
  (24 400 B) and instruction-count speed gate (`asm_dasm_45gs02.json`)
  in place; no pending body and no pending mechanism; A5 closed (its
  record above, with the round trip over every set — 944 C64 and CMOS
  rows, 332 m65).  Code commits f001a69, 9bb2f3c, 6967f90 and the
  close.  The CDD Report: [cdd_log.md § R7 — CDD Report](cdd_log.md#r7--cdd-report-the-mega65-ports-cpu-and-platform-layers-2026-11-1620).

#### Analysis tasks (own cycles; their results are doc deltas)

*All settled: A1 and A3 done in place; A2 moved live to § M65 › Analysis and design (2026-11-27 clean-up).*

- [x] **A1. KERNAL API survey** (before P1 and P2).  For every KERNAL
  call, ROM internal and KERNAL cell the C64 build uses, the MEGA65
  jump-table replacement, its prerequisites (bank, `B`, interrupts)
  and its behaviour on the MEGA65 ROM versions in use — from the
  book's Appendix I, confirmed in xmega65 against both ROMs.  Output:
  the m65 column of every seam in
  [platform_layer.md](platform_layer.md) that still says *stated
  with P<n>*.

  **A1 record (2026-11-18) — approved 2026-11-18**, D-A1-1..5 as below.  The inventory: 14 jump-
  table calls (the same addresses on the MEGA65, under `KCALL`), 3
  ROM internals (gone on m65 since P0), 16 KERNAL cells.  The book
  documents the screen editor only through the jump table, the editor
  vectors, the ESC sequences and the VIC-IV registers, and says so:
  "Except where explicitly documented, programs are not expected to
  read or modify KERNAL variables directly" (14-13); the ROM is still
  developed.  So no KERNAL cell crosses to m65; each has a documented
  replacement, recorded in xmega65 on 920413 and 920421 by
  `dev/capture_m65_editor.py` (`m65_editor.json`; identical on both
  ROMs except as noted):

  | C64 | m65 means | Recorded |
  |---|---|---|
  | the cursor in `$D3` / `$D6` (`IO_CX`, `IO_CY`) | CSE's own two cells in its base page; `PLOT` (C = 0) tells the KERNAL | `PLOT` is relative to the editor's *window* (`ESC T` / `ESC B` / BASIC's `WINDOW`), sets C outside it; `HOME HOME` (`$13 $13` through `BSOUT`) leaves the window |
  | the line pointers (`io_sync`) | `PLOT` | — |
  | `kernal_screen_reset` (`$C6 $CE $D4 $D5 $D8`, the line links `$D9–$F1`) | `ESC O`, `HOME HOME`, `PLOT` | logical lines follow the screen's content, no table survives CSE's direct writes (a RETURN after printing past the margin skips the linked row; after the rows were rewritten in screen RAM it does not); a scrolling `BSOUT` (5464 steps) abandoned at any of 51 points spread over it recovers with `PLOT` alone (`ESC O` + `PLOT` too): the next print lands where `PLOT` put it and RETURN goes to the next row.  Quote and insert mode, left on by a program, survive `PLOT` and every later `BSOUT` (a later `ESC 8` is then printed, not obeyed); `ESC O` cancels both, as RETURN and shifted RETURN do; a second `"` ends quote mode only (each case on a fresh machine) |
  | the key count `$C6` (`IO_KBHIT`, `IO_KBD_FLUSH`), `GETIN` | `GETIN` over its three sources (the macro, the KERNAL buffer `ADDKEY` feeds, the hardware typing queue); drain = `GETIN` until 0; a peek has no KERNAL means — `ASCIIKEY` `$D610` ≠ 0 shows the hardware queue only (book F-3) | `GETIN` empty: A = 0, C = 0; `ADDKEY 'Q'` then `GETIN` → `'Q'`, then 0 |
  | the STOP row `$91` (`IO_STOP_DOWN`) | `ScanStopKey` (`$FFEA`): A = `$7F` while STOP is held, `$FF` otherwise — the C64 cell's values; no side effects (`STOP` closes channels and flushes keys) | idle: A = `$FF`, N = 1 |
  | the blink switch `$CC` | nothing: off for code started by `SYS` (book I-21); `CURSOR` exists from 920421 only | `CURSOR` (`$FF35`) is `$FF` on 920413 |
  | `CHRCOLOR` `$0286` | a colour code through `BSOUT` | `$1E` then a character: colour 5 in colour RAM |
  | the charset lock `$0291`; key repeat `$028A` | `SYSFLAGS` bit 7 (Mega + Shift lock), bit 5 (function-key macros off); repeat: the hardware typing queue's, no setting | `SYSFLAGS` at the run premise: `$00` |
  | `SCREEN`, the width and height | `SCRORG`: C = 1 in 40 columns; A / Z the window's top-left address (16 bits); X / Y the window's **right column and bottom row** — the book says width and height; the recording overrules it.  The 80 × 50 screen's bank is not in `SCRORG`: `$D060–$D063` (book Q) | 80 × 25 `$0800`, 79, 24, C = 0; 80 × 50 `$0800`, 79, 49 with `$D060–$D063` = `00 08 04 00`; 40 × 25 39, 24, C = 1; window (2,3)–(10,40): `$08A3`, 40, 10 |
  | `ST` `$90` (disk.s, P3) | `READSS` (`$FFB7`) | — |

  Also recorded: `BSOUT`, `BASIN`, `GETIN` and `STOP` are `JMP ($nnnn)`
  (vectored) in the jump table, every other entry CSE would call a
  `JMP` — the loader's gate accepts both; the base-page-0 cells the
  calls write (the userland contract's clobbered list): `BSOUT` `$EC
  $EF $F0` (a RETURN also `$C4 $C5 $DA $E0 $E1 $EA $EB`), `PLOT` `$C4
  $C5 $DA $E0 $E1 $E8 $E9 $EB $EC` (`$DA` at the read on 920413, at
  the set on 920421), `SCRORG`, `GETIN`, `ScanStopKey`, `SYSFLAGS`
  none.

  Decisions (approved; P2's delta takes them):
  - **D-A1-1** No KERNAL cell on m65: `IO_CX` / `IO_CY` become CSE's
    own base-page cells (the `BP_PENDING` placeholders made real),
    `io_sync` tells the KERNAL with `PLOT`.
  - **D-A1-2** `io_kbhit` = a one-key lookahead fed by `GETIN`, so a
    peek sees all three sources and needs no I/O register; the flush
    drains `GETIN` and empties the lookahead.  (Alternative: `$D610`,
    which misses `ADDKEY`'s keys.)
  - **D-A1-3** `kernal_screen_reset` on m65 = `ESC O` (quote and
    insert mode off — first, so what follows is obeyed, not printed),
    `HOME HOME` (a program's window does not survive a break: CSE needs
    the full screen), then `io_sync`.  No line-link repair: there is
    none to do.
  - **D-A1-4** The screen's address, width and height come from
    `SCRORG` (X + 1, Y + 1 after `HOME HOME`), its bank from `$D062`;
    `screen_mode_set` is `ESC 4 / 5 / 8` through `BSOUT`.
  - **D-A1-5** Function-key macros: open for P2 — `SYSFLAGS` bit 5 set
    while CSE reads keys, and what a program finds (the premise's
    `$00`) — README's P2 item says "off while CSE runs".
- [x] **A3. The MEGA65 cartridge standard** (before P3): the wiki
  page, the ROM's implementation (mega65-rom-public issue 62, the
  `"m65"` magic's last byte — `$34` or `$35`), the test cartridge,
  what xmega65 supports.  Output: the CRT section of
  [build_system.md](build_system.md) — a later release's delta (§ Later release: the m65 cartridge).

  **A3 record (2026-11-19).**  From the ROMs'
  code (920413 and 920421 byte-identical here; disassembled, the key
  bytes re-checked by hand), xemu's `targets/mega65/cart.c`, the
  wiki's draft ("MEGA65 Style Cartridge (Work in Progress)") and
  mega65-rom-public issue 62 (public, closed 2023-12-03):

  | Question | Answer | Source |
  |---|---|---|
  | Where the check runs | the reset path, not `PHOENIX` (`$FF5C` boots the floppy): `3.FFFC` → `$FB1A` → `JMP $C800` (2.C800, the interface ROM): standard C65 map, IOINIT, `JSR $C85E` | ROM code |
  | The signature | through a 28-bit pointer at `$400.8006`: flags bit 0 set (auto-start), then `$4D $36 $35` at `$400.8007–9` — "M65" in upper case; the last byte is `$35` (the wiki's prose and an issue comment say `$34`; its code sample and the ROM say `$35`) | ROM code |
  | The cold start | one F018B DMA copy of **8 K** (`$2000`) from `$400.8000` to `0.8000`; `MAP` with A = X = Y = 0, `Z = $83` (only `$E000–$FFFF` → `3.E000`, the KERNAL; BASIC not mapped); `JMP $8000` — a JMP *instruction* at `$8000`, not a vector | ROM code |
  | The state at `$8000` | A = X = 0, **Z = `$83`**, B = 0, E = 1, SP `$01FF`, interrupts on; RESTOR, CINT and the DOS initialised, BASIC not; `$D030` = `$64` (IOINIT's, inferred) | ROM code |
  | The warm start | RUN/STOP + RESTORE: the KERNAL's NMI path re-inits, `JMP ($1100)` → `2.C892`, which re-copies the 8 K and does `JMP $8003` (a second JMP instruction) — while the program leaves `$0318` and `$1100` alone | ROM code |
  | Hardware visibility | the port decodes /ROML for `$8000–$9FFF` and /ROMH for `$A000–$BFFF` and `$E000–$FFFF` (mirrored): a cartridge without banking shows 8 K + 8 K; `$400.C000–$400.DFFF` reaches neither | mega65-core `expansion_port_controller.vhdl` |
  | xmega65 `-cart` | a `.CRT` with `"MEGA65 CARTRIDGE"` (and only that: C64 CRTs are refused) — header assumed `$40` bytes, of each CHIP packet only the load address and size used — or a raw binary whose bytes 7–9 are `"M65"`, at `$8000`, up to 32 K; seen flat at `$400.0000–$400.FFFF`, no banking, no EXROM / GAME; auto-start by the ROM's own check | xemu `cart.c`, `memory_mapper.c` |
  | The `.CRT` container | VICE's layout (big-endian; signature, header length `$40`, version, hardware type, EXROM, GAME, name; CHIP packets: length, type, bank, load address, size) with the signature `"MEGA65 CARTRIDGE"`; proposed types 0 generic, 1 EasyFlash, 2 GMod2 — a draft its author calls unverified | wiki, issue 62 |

  Found for CSE: (1) the ROM copies **8 K**, not the 32 K the draft
  plan assumed: the bootstrap at `$8000` must fetch the rest itself,
  from `$400.A000` up; (2) on real hardware an unbanked 32 K image
  shows only 16 K (8 K ROML + 8 K ROMH) — the full 32 K is xmega65's
  flat view, so a 32 K cartridge for hardware needs a banked type;
  (3) **`Q` from a cartridge start restarts CSE**: the Hypervisor
  reset runs the reset path, which finds the cartridge again; (4)
  `Z = $83` at entry — CSE's code is clean 6502 but its far
  accesses and `(zp),z` macros assume what `PHY · PLZ` sets, so the
  bootstrap needs no `ldz #0` beyond that, while RESTORE re-entering
  at `$8003` is a path CSE's own NMI vector replaces (it installs
  `INMI`).  These are the later release's decisions (§ Later
  release: the m65 cartridge); build_system.md's CRT paragraph now
  states the first release has none, with these facts.

#### Open design items (settled by a milestone's analysis)

*All settled: P-Q1–P-Q4 in place; P-Q5 moved live to § M65 › Analysis and design (2026-11-27 clean-up).*

- ~~**P-Q3.** The `"m65"` magic's last byte (A3).~~  Settled by A3:
  `$35` — the magic is `$4D $36 $35`, "M65".

**Settled 2026-11-18:** P-Q1 (the source region: `2.4000–2.BFFF`,
32 K), P-Q2 (after `Q`: banks 0, 4, 5 kept, bank 1 cleared, the
source text gone), P-Q4 (CSE has its own base page; base page 0 is the
user's).

#### Done (S2-3, the harness)

- [x] S2-3. M65Emu, the m65 integration harness
  ([testing.md § M65Emu](testing.md#m65emu--the-m65-integration-harness)).
  - [x] S2-3a. `MPU45GS02`: the whole 45GS02 — all 256 4510 opcodes,
    the Q and flat prefixes, `Z`, `B`, the 16-bit stack, the `MAP`
    latch; decoder from the compendium fixture; clean mode.  Golden
    file `m65_cpu.json` recorded in xmega65 by
    `dev/capture_m65_golden.py`; `test_mpu45gs02.py`.  Done
    2026-11-17: 518 recorded cases replay; the recording overruled
    the reading on BCD (NMOS-style) and `BIT #` (sets `N`/`V`).  The
    xmega65 driver is `tests/xmega65.py`.
  - [x] S2-3b. `M65Memory`: the 28-bit store, the `MAP` / `$01` /
    `$D030` / `$D02F` page table (16 × 4 KB), the CPU port, ROM
    protection, colour RAM and its window, flat access;
    `test_m65memory.py` against `m65_mem.json`
    (`dev/capture_m65_mem.py`).  Done 2026-11-17: all 29 recorded
    states replay; a latched `$D030` keeps banking in VIC-II mode;
    the base colour window is 4-bit in VIC-II mode, the extended one
    never; I/O registers are the same in every I/O mode.
  - [x] S2-3c. The post-boot state (`dev/capture_m65_state.py` →
    `build/m65_state/`, captured by hand; holds the ROM, never
    committed) with a reference run; `tests/emu_base.py` shared by
    `C64Emu` and `M65Emu`; the first Tier I test calls `CHROUT` on
    the real MEGA65 KERNAL and matches xmega65.  Done 2026-11-17.
  - [x] S2-3d. Devices as the KERNAL needs them: the DMA controller
    (`m65_dma.json`, a scroll reference run), the keyboard queue and
    `inject_keys()`, the CIA1 matrix port.  Done 2026-11-17.
  - [x] S2-3e. Feature parity with `C64Emu`: the interrupt scheduler
    and jiffy tick, the keyboard matrix with STOP and RESTORE,
    `inject_key()`, `load_prg()` with relocation, `set_cursor()`,
    `init_cse()` in `EmuBase`; the `$D019` and `$DD0D` latches
    (`m65_latches.json`).  Done 2026-11-17: the MEGA65 KERNAL keeps
    no jiffy counter (`RDTIM` reads the CIA1 TOD) and does its frame
    work only when `$D019` bit 7 is set; `test_emu_parity.py` runs
    the shared contracts on both harnesses.
  - Still to check in xmega65 (P0): that the KERNAL's IRQ frame work
    runs on a latched raster bit, the jiffy tick's stand-in for a
    frame.

**Superseded:** the earlier S2-1/2/4/5/6/7/8 items and S2-Q1–Q6 are
folded into the milestones and rulings above.

### Slice 3 — banks

**Flat addresses, the program's map, far starts and 32-bit values on
m65.**  Branch `m65`.  **Status (2026-11-20):** the plan and the
central documents' delta are written (this section;
[userland_contract.md § 3 On m65](userland_contract.md#on-m65-memory-regions) and
§ 5.6, [platform_layer.md § Far memory](platform_layer.md#far-memory),
[repl.md § Banks](modules/repl.md#banks-m65),
[zp.md § The m65 base page](modules/zp.md#the-m65-base-page),
[glossary.md](glossary.md)); F0–F5 have landed (2026-11-20) and the
documents state them as built.  The code review (F5a + F5b) is folded
into F5b's entry; the slice's CDD report is in the
[CDD Log](cdd_log.md) (2026-11-21).  Every passage written ahead of
the code began **Delta (slice 3, F<n>)**; each milestone's Step 5
removed its markers.

**Why.**  The m65 REPL reaches bank 0 only, and only through the
standard user map: an address is a 16-bit address translated by a
fixed four-row table (`far_user`).  A program that maps
`$2000–$BFFF` elsewhere — which the userland contract allows — is
shown the wrong bytes, and banks 1, 4 and 5, which the contract hands
to the user, cannot be inspected, assembled to, or run.

**How this plan is read** — as slice 2's: each milestone is a Step-1
doc delta (the documents written to their desired state, and what
they will state); the analysis, its approval, the TDD plan and the
code follow from the delta.  The central documents carry their delta
already; the module documents named under a milestone are written at
that milestone's Step 1.  The user manual (the root README.md)
follows at each milestone's Step 5, not before: it describes what a
release does.

#### Rulings (operator, 2026-11-20)

- **D-F-1** A new address and prompt format `B.AAAA`, extendable to
  more digits before the dot, for hex-based absolute pointers.
- **D-F-2** The monitor respects the program's `MAP`: its memory
  access goes through the same lens as the CPU's in userland.
- **D-F-3** There is a memory access that deliberately goes around
  `MAP`.
- **D-F-4** `MAP` is part of the register dump.
- **D-F-5** The execution commands support far addresses: code
  assembled to bank 4 runs from the REPL without the user setting
  `MAP` by hand.
- **D-F-6** The 32-bit work on the expression evaluator comes last
  (postponed as far as the rest allows).
- **D-F-7** No new byte accessors for now: bytes 2 and 3 of a value
  are `<(x>>16)` and `>(x>>16)`.
- **D-F-8** `.dd` is the directive for 32-bit words.
- **D-F-9** CSE's base page is cleaned up: the project name out of
  it, the C64's holes closed, on m65 only.

#### Proposed, for the Step-2 analysis to confirm

*All confirmed by the milestones: P-F-1, P-F-5 and P-F-7 at F1, P-F-3 at F2, P-F-2 at F3, P-F-4 at F4, P-F-6 at F5 (2026-11-27 clean-up).*

The operator saw these in the design discussion and built on them
without ruling on each:

- **P-F-1 The dot is the space.**  `AAAA` (no dot) is a *CPU
  address*, read through the program's bank state; `H.AAAA` (a dot)
  is a *flat address*, around `MAP`.  No mode command and no hidden
  mode: the prompt shows the space, and every output row carries its
  own form and re-executes in it.  D-F-1, D-F-2 and D-F-3 in one rule.
- **P-F-2 A flat address given to an execution command means "start
  it as `JSRFAR` would"** (D-F-5): `$2000–$7FFF` mapped to the bank,
  the KERNAL at `$E000`, the KERNAL's map record written, PC the low
  word.  The window is `X.2000–X.7FFF` of banks 1, 4 and 5; bank 0
  starts as today; anything else is a range error.
- **P-F-3 `r` shows `ml:XXXX mh:XXXX`** (MAPLO, MAPHI); a new `M`
  command prints the map as a table and holds the megabyte selectors
  and `$D030`.
- **P-F-4 Breakpoints are stored flat**, so an unpatch finds its
  byte after the program remapped.
- **P-F-5 A write into banks 2–3 is refused** (CSE makes them
  writable; they hold the KERNAL and CSE).  Against it: on the C64 a
  poke into CSE's runtime is the user's own business
  ([§ Records](#records), the 2026-04-28 note on the emit gate); the
  analysis weighs the two.
- **P-F-6 A label's value is flat** (bank and offset); a 16-bit
  operand takes its low word when the value is at most `$FFFF` or
  lies in the bank being assembled, and is an error otherwise.
- **P-F-7 A flat literal in an argument begins with a digit 0–9**
  (`0ffd.3000`), which keeps it apart from a dotted label (`a.beef`);
  the prefix at a line's start needs no such rule.

#### Open points for the analysis

*All settled: O-F-1 at F1, O-F-2 at F0, O-F-3 and O-F-4 at F5a, O-F-5 at F4 (2026-11-27 clean-up).*

- **O-F-1** 40 columns: a flat `m` row with 8 bytes and the ASCII
  column is 41 columns, a `d` row with more than one digit before the
  dot up to 43.  Candidates: flat `m` rows without the ASCII column
  in 40 columns; `d` rows clipped at the edge.  Proposed at F1's Step 1:
  both (repl.md § Banks, *Rows in 40 columns*).
- **O-F-2** Whether `cur_project_name`'s BSS home is repl.s's or a
  lower module's (the editor and asm_src read it; the layer DAG
  decides).  *Settled at F0:* zp.s's BSS (zp.md § The m65 base page).
- **O-F-3** Multiply and divide in 32 bits: software, or the
  MEGA65's hardware math registers — which M65Emu does not model and
  which need a book citation and a recording first.  *Settled at F5a:*
  software, 32-iteration shift-and-add / shift-and-subtract (expr.md §
  32-bit values).
- **O-F-4** The symbol table's 512 more bytes: out of the name heap
  (`3.A700–3.AFFF`, 2304 B today) or out of the KDATA / BSS area.
  *Settled at F5a:* out of the KDATA / BSS area — `SYM_TABLE` at
  `3.9F00`, the data window bounded at `$9F00` (symtab.md § Design).
- **O-F-5** How a breakpoint lists: flat always, or in the 16-bit
  form while it lies in bank 0.

#### Machine facts and their sources

Per [platform_layer.md § Platform references](platform_layer.md#platform-references):
each fact this slice rests on, with its book page or recording.

| Fact | Source |
|---|---|
| `MAP`'s operands, the 8 K blocks, one offset per 32 K half, the megabyte selectors | book 14-21 to 14-23, 14-40/41; M65Emu's `M65Memory`, held to `m65_mem.json` |
| What an unmapped block shows (`$D030`'s ROM bits, the CPU port, I/O at `$D000`) | `m65_mem.json`'s banking states; mem.md states the table from it at F2's Step 1 |
| Reading `MAP`: `hyppo_get_mapping` | book 14-41; platform_layer.md § Constants (recorded) |
| `JSRFAR`'s window `X.2000–X.7FFF` and its inputs | book I-31 |
| `JSRFAR`'s map for bank 4 (`00 E4 00 83`), written into the map record for the call | recorded: `test_m65_map_record.py`, both ROMs |
| The same for banks 1 and 5 (X = `$E0` with the bank in its low nibble) | recorded at F3: `test_m65_map_record.py`, per bank, both ROMs |
| The KERNAL's map record `0.011C–011F` and who reads it | platform_layer.md § User transitions (recorded) |
| The Q instructions (`ADCQ`, `SBCQ`, `ANDQ`, `ORQ`, `EORQ`, `ASLQ`, `LSRQ`, `LDQ`, `STQ`) | `m65_cpu.json` |
| Banks 2–3 are writable while CSE runs | platform_layer.md § Constants, *Hypervisor services* |

#### Milestones

Each is one CDD cycle: delta, analysis, TDD plan — each approved —
then tests first, the code, the differential doc update, the commit.

- [x] **F0 — the base page cleaned up** (D-F-9).  **Done 2026-11-20:**
  the m65 base page ends at `$97` (24 bytes free, was 2); m65
  24 431 B (+10).  C64 PRGs byte-identical.  Delta:
  [zp.md § The m65 base page](modules/zp.md#the-m65-base-page)
  (written), [platform_layer.md § Base page](platform_layer.md#base-page);
  at Step 1 the module documents that name a moved cell.  On m65
  zp.s's layout is its own: no holes, `cur_project_name` (17 bytes) in
  BSS, and non-pointer scratch out of the page only where a later
  milestone needs the room.  Done when the m65 base page has at least
  20 free bytes below the stub, the C64 layout and PRGs are unchanged,
  and every m65 suite passes.  Tests first: the free-byte count from
  the m65 map file (`test_platform_audit.py`), the base-page check
  there kept.

  **Found at F0's Step 1 (2026-11-20), fixed by F0:** on m65 `a`'s
  save line prints garbage for a set project name — `3000:s
  "???…` to the row's end.  asm_src passes `BP_ABS(cur_project_name)`
  (`$1F90`) to `io_puts`, which reads CSE strings in `BANK_CSE`: it
  reads `3.1F90`, the monitor ROM, not CSE's page `0.1F90`.  No m65
  test runs `a` with a name.  With the name in BSS, `BANK_CSE` is
  its bank; a regression test types `a` with a name set.

  **Escape Analysis (F0's close).**  *Test miss:* no m65 test ran `a`
  with a project name — the save line was covered on c64 only.
  *Contract miss:* cse_io.md's `io_puts` said it reads in `BANK_CSE`
  but not that this excludes CSE's own base page; platform_layer.md's
  rule (a `BP_ABS` address is bank 0) was right, and the caller broke
  it unseen.  Amended: `io_puts` states the region its strings must
  lie in.  *Class sweep:* every other `BP_ABS` site (debugger.s,
  loader.s, mem.s, repl.s's `jmp (BP_ABS(rp_ptr2))`) reads in bank 0
  or jumps in the CPU view; none reaches a fixed-bank consumer.
  *Principle:* testing.md Principle 18 (multi-CPU integration-test
  parity) already asks that every production build run the paths; the
  m65 column of a user-visible output path needs its own test, which
  F1–F5's tests-first lists now name for every row they add.
- [x] **F1 — flat addresses in the REPL** (D-F-1, D-F-3; P-F-1,
  P-F-5, P-F-7).  Delta: [repl.md § Banks](modules/repl.md#banks-m65)
  (written), [userland_contract.md § 3 On m65](userland_contract.md#on-m65-memory-regions)
  *Addresses* (written), [glossary.md](glossary.md) (written); at
  Step 1 repl.md's interface, memory and row-format sections,
  asm_line.md (`.` at a flat prompt), dasm.md (`d` in flat space).
  The current address becomes a far pointer with its space; the
  prompt and the prefix take both forms; `@`, `m`, `.` and `d` work
  in flat space; a flat literal is recognised by its shape, before
  and without the expression evaluator.  The CPU space still uses
  the fixed table.  Tests first (`test_m65_repl.py`, then Tier X):
  the two prompt forms and their re-execution; `@ 4.2000`; `m` dump
  and edit in banks 1 and 4; `.` at a flat prompt (the bytes land
  flat, a branch is computed in the low word); `d` rows; the carry
  from `4.FFFF` to `5.0000`; the write refusal; a dotted form on the
  C64 is `;?syntax`.

  **Done 2026-11-20.**  repl.s keeps the space beside `cur_addr` and
  `rp_addr` (`cur_flat` / `cur_bank`, `rp_flat` / `rp_bank`, BSS);
  `FAR_CUR` at the four command sites; `put_bank` prints the prefix;
  `parse_flat_ptr1` / `parse_flat_arg` read it; `far_write_ok`
  (mem.s) guards `m`, `.` and `.`'s assembly — in CPU space too:
  `m e000 00` no longer writes the running KERNAL's copy.  Interim
  until F3: `j` without an argument and a cold `t` / `o` at a flat
  address answer `;?range`.  O-F-1 settled as proposed (flat `m`
  rows in 40 columns without the ASCII column; `d` rows clipped).
  P-F-1, P-F-5 and P-F-7 confirmed by the approval.  m65 25 053 B
  (+622).  On the C64 `4.2000:m` is `;?cmd` (`4` is no command) and
  `@ 4.2000` `;?syntax`.  Found and filed: `*` in `.`'s operand is
  the previous instruction's address (fixed 2026-11-20, d9e5c83).
- [x] **F2 — the program's map** (D-F-2, D-F-4; P-F-3).  Delta:
  [platform_layer.md § Far memory](platform_layer.md#far-memory)
  (written); at Step 1 mem.md (`far_user` through the bank state, the
  table of what an unmapped block shows), repl.md (`r`, `M`, the row
  walks), debugger.md (the break panel), testing.md (the oracle).
  `FAR_USER` resolves through the captured bank state and is renewed
  at every 8 K block edge; `r` shows and sets `ml` / `mh`; `M` prints
  the map.  Tests first: `far_user` against `M65Memory` over every
  block of every banking state in `m65_mem.json` (unit); `m` and `d`
  rows across block edges; a program that maps bank 4 into
  `$2000–$7FFF` and breaks — `m 2000` shows bank 4; `r ml:` edits;
  `M`'s rows; Tier X: the same session against xmega65's CPU view
  (`read_cpu`).

  **Done 2026-11-20.**  `far_user` / `far_user_w` (mem.s, `KCODE`)
  translate through the captured bank state per 4 K page, held to
  every non-VIC-II banking state of `m65_mem.json` (104 cases); the
  REPL's CPU-space rows translate every byte (`lens_stage`,
  `lens_poke`), a write going where the CPU's goes — `m c000 77`
  writes the RAM beneath the interface ROM (operator, 2026-11-20),
  the guard checks the write target; `r` shows and edits `ml:` /
  `mh:`; `M` lists the map and edits `mb:` / `d030:`.  The new
  `KCODE` segment (code in the data window, build_system.md) holds
  the m65 helpers: the code window has 1.7 K free again.  Caveat: an
  instruction `.` assembles across a 4 K page edge is written where
  its first byte translates.  m65 26 025 B (+972).
- [x] **F3 — far starts** (D-F-5; P-F-2).  **Approved at F3's Step 2
  (2026-11-20):** the REPL's far starts (`j`, a cold `t` / `o`) and the
  breakpoint patch through the lens stay in F3; `.org H.AAAA` and `g`
  in `main`'s bank move to F5, where the flat literal becomes an
  expression factor the assembler can use (asm_src cannot call the
  REPL's parser: the layer DAG).  Delta:
  [userland_contract.md § 3 On m65](userland_contract.md#on-m65-memory-regions) *A
  run starts* and § 5.6 (written); at Step 1 debugger.md
  (`seed_bank_state`, `return_to_userland`), repl.md (`j`, `g`, `t`,
  `o`), asm_src.md and assembler_syntax.md (`.org H.AAAA`: the bank
  the bytes go to, labels still 16-bit until F5; `g` runs `main` in
  the bank it was assembled to).  Tests first: the Tier X map-record
  test extended to banks 1 and 5 (the fact F3 rests on); a program
  assembled at `4.2000` that calls `BSOUT`, opens and closes a file
  and returns — started by `j 4.2000`, by `t` from a flat prompt, by
  `g`; the map and the map record at its first instruction; the range
  errors (outside the window, banks 2–3, a megabyte); a break inside
  it shows the CPU view of bank 4.

  **Done 2026-11-20.**  `run_bank` (debugger.s) is the fresh start's
  bank: `seed_bank_state` puts it into MAP's X and the map record's
  image after the premise; `start_bank` (repl.s, `KCODE`) checks the
  window (banks 1, 4, 5; `$2000–$7FFF`; bank 0 the plain start) for
  `j` (a flat argument or the flat current address) and a cold `t` /
  `o`, which seeds the bank state before its panel.  `patch_all` /
  `unpatch_all` reach each slot through the program's bank state, so
  step BRKs and breakpoints work in far-started code.  Recorded first:
  `JSRFAR`'s map for banks 1 and 5 (test_m65_map_record.py, now per
  bank).  Tier X test_m65_far_start.py runs a typed bank-4 program
  through a CBDOS call (xmega65 alone; `typed_run` gains
  `reference=False`).  `.org H.AAAA` and `g`'s bank moved to F5.
  m65 26 139 B (+114).
- [x] **F4 — flat breakpoints and steps** (P-F-4).  Delta at Step 1:
  breakpoints.md (the slot holds a flat address: 6 bytes a slot on
  m65, 4 on c64), debugger.md (the step BRK armed at the next PC's
  flat address; the hit test), memory_design.md (the breakpoint
  invariant), userland_contract.md (breakpoints and step targets in
  any user memory, replacing "the program region").  Tests first: a
  breakpoint in bank 4 hit after a far start; a program that remaps
  after the patch — the unpatch restores the right byte; `b` given
  either form; a step over an instruction that changes the map; the
  C64 breakpoint suites unchanged.

  **Done 2026-11-20.**  The slot layout is `src/bp.inc` (`SLOT_SIZE`
  4 / 6, `BP_SAVED`, `BP_FLAGS`): on m65 a slot holds a flat address,
  set from a CPU address through the bank state (`dbg_bp_set` /
  `dbg_bp_find` translate) or from `b H.AAAA` (`*_flat`); patch and
  unpatch reach the slot's flat address itself; the handler matches a
  break's PC through the bank state it captured (`dbg_step_find` for
  the step slots); `arm_step_bp` arms flat (`step_bp_arm`).  Targets:
  `0.2000–0.BFFF`, `1.2000–1.F6FF`, `4.0000–5.FFFF` (operator); the
  list shows every slot flat (operator; O-F-5 settled).  The remap
  case is tested as a far start that runs bank 4 past a breakpoint on
  `0.2005`; the step-over-a-map-change case is a documented caveat
  (debugger.md § b), not a test.  The C64 breakpoint code is the same
  source, byte-identical.  m65 26 407 B (+268).
- [x] **F5 — 32-bit values** (done 2026-11-20: F5a, F5b, F5c) — **proposed at F5's Step 2 (2026-11-20)
  as three cycles**, each its own delta, tests and commit: **F5a** the
  evaluator and the symbol table in 32 bits (expr.md § 32-bit values,
  symtab.md; `?`; every 16-bit consumer's range check, so nothing
  truncates); **F5b** the assembler's banks (`.org` flat, flat labels,
  the same-bank rule, `.dd`, the emit gate, `a` / `g` in `main`'s
  bank: assembler_syntax.md); **F5c** the REPL's address arguments as
  expressions (repl.md § Banks; `m EXPR`).  The original entry
  follows.

  - [x] **F5a — the evaluator and the symbol table in 32 bits**
    (2026-11-20).  On m65 `expr_val` and `sym_val` are 4 bytes; every
    operator computes in 32 bits by 4-byte loops (`*` / `/` 32
    iterations), the pending left operands on a BSS operand stack (6
    bytes an entry, 33 at the depth limit), so the hardware stack
    holds only return addresses; literals to 8 hex digits, $FFFFFFFF,
    32 binary digits; the flat literal `H.AAAA` as a factor; `expr_wide`
    3 = FAR.  `expr_eval` refuses a value outside −$FFFF…$FFFF with rc 7
    `range` (`;?N: range`, `;?N: bad val`, `;?expr range`);
    `expr_eval32` — `.const` and `?` — takes 32 bits.  Symbol entries
    8 bytes, SYM_TABLE `3.9F00`, the data window bounded at `$9F00`.
    `?` prints `$xxxxxxxx` and the decimal outside 16 bits.  The base
    page keeps its 20 free bytes: `_ex_tmp`, `_ex_digits` and
    `_asm_saved_sp` moved to BSS.  Tests: `test_expr_m65.py` (the 16-bit
    vectors' low words and the range, the 32-bit values, the symbol
    table) and the REPL / assembler rows in `test_m65_repl.py`.  C64
    byte-identical.  m65 26 680 B (+273).
  - [x] **F5b — the assembler's banks** (2026-11-20).  `.org` takes
    a 28-bit expression; a flat origin puts `asm_pc`'s bank bytes to
    the segment's bank, so `_emit_byte` writes into the bank, labels
    are flat, and `expr_bank` lets the 16-bit consumers take that
    bank's values as low words (the same-bank rule; `.` too, through
    `dot_bank`).  The gate: bank 0 `$2000–$BFFF`, bank 1
    `$2000–$F6FF`, banks 4 and 5.  Segment lines name the bank; the
    save suggestion is bank 0's.  `.dd`.  `a` leaves a flat `main` flat
    and `g` far-starts it.  Found: `.`'s own operand errors take a
    stale tag (fixed 2026-11-20, d9e5c83).  Tests: test_m65_asm_src.py
    (the banks) and test_m65_repl.py (`g`, `.`).  C64 byte-identical.
    m65 26 872 B (+192).  **Code review of F5a + F5b** (2026-11-20, 7
    findings, each reproduced by a test before its fix): `.bas` after
    a flat `.org` kept the bank (now `_bank_0`); `a` at a flat current
    address assembled into bank 0 (now `asm_def_bank`, `a_bank`);
    `info_bank` stayed at the last flat segment's bank, so `l`'s
    `; prg` line could name bank 4 (now reset after the segment line);
    RESTORE during `a` or an `expr_eval32` left `expr_bank` /
    `_ex_far` set (now `expr_reset` in `refresh_body`); a negative
    `.org` was `bad val` (now its low word, as F5a reads −$FFFF…−1).
    Filed, not fixed: a refused data value drops bytes pass 0 counted
    (fixed 2026-11-20, 8c34447).  m65 26 945 B (+73).
  - [x] **F5c — the REPL's address arguments as expressions**
    (2026-11-20).  `@`, `j`, `b` and `m` read their address through
    `try_addr_or_err`: `try_expr`'s address mode evaluates with
    `expr_eval32`, `addr_flat` makes it flat when the width is FAR (28
    bits at most; −$FFFF…−1 a CPU address; else `;?expr range`).  `m`
    keeps its word shapes (four hex digits a CPU address, two an edit
    byte, else an expression).  `parse_flat_arg` retired;
    `parse_flat_ptr1` still reads a row's prefix.  F5a's
    `;?expr range` test keeps the 16-bit-only commands (`t`, `B`).
    Tests: test_m65_repl.py (`@` flat or CPU by width, 28 bits, flat
    labels for `@` / `j` / `b`, `m`'s shapes and edits, undefined).
    C64 byte-identical.  m65 27 009 B (+64).

  F5 (D-F-6, D-F-7, D-F-8; P-F-6), and from
  F3: `.org H.AAAA` (the bytes go to the bank, the gate admits banks
  1, 4 and 5) and `g` / `a` in the bank `main` was assembled to (a far
  start).  Delta at
  Step 1: expr.md (a 4-byte value on m65; the third width class,
  *far*; literals up to 8 hex digits; the flat literal as a factor;
  the operator stack's 5 bytes a level), symtab.md (8-byte entries,
  the table 2048 bytes), memory_design.md (the data window re-cut),
  asm_src.md and assembler_syntax.md (`.dd`; labels flat; the
  same-bank rule; `.org` with an expression), asm_line.md and
  addr_mode.md (one range check for every 16-bit consumer), repl.md
  (`?` in 32 bits; `m EXPR`, which closes the Planned item), the
  README.  Tests first: the m65 `asm_core` bundle's expression
  vectors in 32 bits; every consumer's range error; `.dd`; the
  same-bank rule; 256 symbols of 8 bytes; the C64 bundles unchanged.
  The m65 speed gate (`asm_dasm_45gs02.json`) is re-recorded by the
  commit that widens the evaluator, with the measured change stated
  ([build_system.md § Golden files](build_system.md#golden-files)).

#### Gates

- The C64 release PRGs stay byte-identical at every commit
  (`c64_prg_sha256.json`): every change is under `.ifdef` or in a
  width constant that is 2 on c64.
- The m65 budget moves by the ratchet
  ([build_system.md § Size gate](build_system.md#size-gate)): growth
  in a commit of its own, stating the feature and the bytes.
- Every milestone closes with the full suite, Tier X on both ROMs
  and the gating audits green; a new machine fact is recorded before
  the code relies on it.

### CDD amendments — landed

**2026-11-26 — the Maintenance round's CDD Log entry** (operator, "land
the pending amendments"):
- [x] ~~A15, a deferred item is a finding~~ — README § The CDD Method,
  *A deferred item is a finding*; § CDD Code Review, *Output*.
- [x] ~~A16, stack is a cost axis; a watermark takes the worst
  shape~~ — README Step 1, *Cost line*; testing.md Principle 23;
  observed by `TestKernelStackDepth::test_deepest_line`.
- [x] ~~A17, one scratch directory per prober; `git status` after
  each~~ — README § CDD Quality Sweep, *Discipline*.
- [x] ~~C6, the editor's sequence test compares the render~~ —
  `editor_seq.py` checks every source row; testing.md Principle 22;
  run against the pre-fix editor (2e4e416) it fails five of eight
  seeds at the stale row.
- [x] ~~C7, a warm-start reset table~~ — main.md § Warm-start reset
  table; test_kernel_transition.py `TestWarmStartResetTable` (every
  column), test_m65_repl.py `test_warm_start_reset_table_m65_rows`.

**2026-11-26 — the v1.1 code review's size escape analysis**
([CDD Log](cdd_log.md), 2026-11-26; operator, "they stand"), with the
two items pending since the 2026-11-21 sweep:
- [x] ~~A10, a cost line in every cycle~~ — README § The CDD Method,
  Steps 1, 4 and 7; build_system.md § Size gate, *Cost line*.
- [x] ~~A11, CDD Code Review as a standing gate~~ — README § CDD Code
  Review (trigger, objectives, lenses, discipline, output), its rows in
  the process tables; glossary.
- [x] ~~A12, the size gate gets a trigger and a trend~~ —
  `dev/size_trend.py`, `dev/size_baseline.json`, `make size-trend` /
  `size-baseline`, `test_size_trend.py`; README § CDD Maintenance item
  11; build_system.md § Size gate, *Size trend*.
- [x] ~~A13, size escape analysis~~ — README § Escape Analysis, *Size
  escapes*.
- [x] ~~A14, test-only surface is dead surface~~ — testing.md
  Principle 2, § Test-only surface, the TDD Analysis's first step;
  `dev/audit_test_only.py` gated by `test_audit_test_only.py`; README
  § CDD Maintenance item 7.  Its first run refuted the review's own
  deferred `io_repc` item (`?`'s signed column calls it) and found
  `ed_insert_string`, a test-only routine a 2026-11-18 ruling had kept.
- [x] ~~B3, a byte-identity gate comes with a backport round~~ —
  platform_layer.md § Gates, item 4.
- [x] ~~B4, a port is a baseline~~ — templates/module.md, *Ported
  status*; README Step 7.  No module carries the line: the code review
  had every module.
- [x] ~~B5, macro and seam cost accounting~~ — `dev/macro_cost.py`,
  `make macro-cost`, `test_macro_cost.py`; platform_layer.md § Gates,
  item 5.  Landed refined: the numbers live in the tool's output, not
  in platform_layer.md's prose (Principle 3, single source of truth).
- [x] ~~C4, optimization.md by yield class~~ — Part I the yield
  ladder, Part II the survey, Part III the peephole catalog (its
  numbers kept, since other documents cite them).
- [x] ~~C5, the *Measured* lines carry the verdict~~ — TODO § v1.1 —
  plan's head.
- [x] ~~A fix's Step 5 greps the old fact~~ (pending since 2026-11-21)
  — README Step 5, *Old-fact grep*.
- [x] ~~The BSS audit reads the m65 map too~~ (pending since
  2026-11-21) — `dev/audit_doc_module_bss.py`.

**2026-11-21 — the clipboard Escape Analysis** (operator, a hardware
test; "approve"):
- [x] ~~Interactive state gets a model-based sequence test~~ —
  testing.md Principle 22; `editor_seq.py` on the c64 and m65.

**2026-11-21 — the editor cap Escape Analysis** (operator, "land
all four"):
- [x] ~~A doc pass files a behavioural disagreement, it does not
  rewrite it~~ — README.md § CDD Maintenance, audit item 3, *The
  direction of a fix*.
- [x] ~~An invariant is stated and tested as an invariant~~ —
  testing.md Principle 11, *Invariants over state*.
- [x] ~~Retiring a test re-homes its clauses~~ — testing.md
  Principle 21.
- [x] ~~A known limitation lives in the corpus~~ — README.md § The
  CDD Method, Step 6, *Known-limitation rule*.

Session retrospective findings (debugger trace workflow,
2026-04-22 to -24) and 2026-04-25 CDD Maintenance round.

**Status (2026-04-27):** Tier A landed three amendments to
README.md (CDD Method + Escape Analysis); Tier B landed two
principles in testing.md (14 + 15) and one in README.md
(Principle 7); Tier C1 was *initially* closed with a documented
"harness limitation" in testing.md, then **re-opened** when
deeper RCA showed the diagnosis was wrong, and finally **closed
2026-04-27 by Phase 24** — the cold-init bug fix landed (F1 +
F2), the testing.md harness-limitations entry was retired, and
three new Escape-Analysis principles (16: cold-init terminal-
state assertion; 17: sequence-prerequisite declaration; 18:
multi-CPU integration-test parity) were promoted from the
bug-entry candidates into testing.md.  `mn_config.s` retirement
closed cleanly under § Architecture.

#### Tier A — Universal CDD System amendments

*Apply to any project under CDD discipline, regardless of domain.
These amendments belong in [doc/README.md](README.md) (CDD Method
/ Escape Analysis) or [doc/testing.md](testing.md) at the
process-level layers, not at the principle-list layer.*

- [x] ~~**Escape Analysis "triage" gate between sweep and commit**~~
  (closed 2026-04-25).  README.md § Escape Analysis: step 5
  rewritten to produce a *candidate list* (not yet decisions); new
  step 6 *Triage the sweep* sits between sweep and commit, splitting
  candidates into mechanical-inline / queued-TODO / skip-worthy
  buckets.  Step 6 (commit) renumbered to step 7.

- [x] ~~**Cycle-detection heuristic**~~ (closed 2026-04-25).
  README.md § CDD Method step 4 (Implementation) gained the
  *Cycle-detection rule*: ≥3 modifications of the same proc/section
  in one session for the same concern signals an unclear spec —
  pause and clarify before iterating.

- [x] ~~**Commit granularity rule**~~ (closed 2026-04-25).
  README.md § CDD Method step 6 (Commit) gained the *Granularity
  rule*: one fix per commit unless the fixes are trivially
  co-dependent.  Escape Analysis step 7 explicitly suspends the
  rule (the value of an EA closure is in seeing the bug fix, the
  missing test, and the contract/principle amendment land as one
  auditable unit).

- [x] ~~**Filing dedup** (A-R7, [CDD Log R7](cdd_log.md))~~ (closed
  2026-11-20).  Landed as *File each defect once* in README.md § CDD
  Quality Sweep, Discipline.

#### Tier B — Domain-class amendments

*Apply only to projects of a particular shape.  Not universal:
a project outside the named class does not need the amendment.
Each item names the class it depends on.*

##### B1. State-machine projects

*Projects with enumerated states consumed by multiple sites:
compilers, debuggers, protocol implementations, workflow engines,
game logic.  Pure libraries and stateless tools are out of class.*

- [x] ~~**State-introduction principle** (proposed testing.md
  Principle 14)~~ (closed 2026-04-25).  Landed as testing.md
  Principle 14 (*Enumerated-state introductions enumerate the
  cross-product*) with the dbg_reason × command escape as
  cautionary example.  Scope-limited to projects with enumerated
  states consumed by multiple sites — explicitly NOT universal
  per the Tier B1 classification.

##### B2. Projects with rendered output / UX

*Projects whose contract surface includes pixels, screen layout,
or stream-formatted output: TUI tools, GUIs, REPLs with on-screen
panels.  Pure libraries with structured-data return values are
out of class.*

- [x] ~~**Display-content vs state-content test distinction**
  (proposed testing.md Principle 15)~~ (closed 2026-04-25).
  Landed as testing.md Principle 15 (*Display-content and
  state-content are different contracts*) with the DBG_RTS
  panel-render escape as cautionary example.  Cross-references
  README.md Principle 7 (*Contract the model, not the render*)
  for the doc-side complement.

- [x] ~~**CDD-Lite for UX**~~ (closed 2026-04-25).  Landed as
  README.md Principle 7 (*Contract the model, not the render*)
  with the debugger.md "Step output semantics" appendix as
  cautionary example.  Names testing.md Principle 15 as the
  test-side complement.  Together the two principles draw the
  line: docs specify abstract behaviour, tests assert abstract
  visible results, code owns the render.

#### Tier C — Project-specific (CSE)

##### C1. Process / methodology debt

- [x] ~~**Test-harness layout fragility investigation**~~
  (closed 2026-04-27 alongside the cold-init bug fix).  The
  2026-04-25 closure attributed the fragility to a py65 step-
  engine artifact (wrong diagnosis); the 2026-04-25 RCA pass
  showed it was a production cold-init bug; the Phase-24
  dedicated session landed F1 (cold-init order swap) and F2
  (`gb_init` becomes a leaf, `update_workend` lifts to
  `ed_init`'s wrapper).  All 17 previously-fragile tests in
  `test_kernel_transition.py` are stable green without
  per-test triage — exactly as the bug-entry prediction table
  forecast.  See [§ Bugs](#bugs) for the closed bug entry.

- [x] ~~**The doc side of the pending count** (P1 Step 5, 2026-11-18).~~
  (Closed 2026-11-20, superseded.)  P5 retired `PLAT_PENDING` and its count
  (D-P5-3), so there is no count to extend; the class it targeted —
  *stated with P<n>* left in the docs — is now CDD Maintenance item 10
  (*Milestone-close tense*) in README.md.
  The pending-body count (`test_platform_audit.py`) counts
  `PLAT_PENDING` sites in the code only; a seam whose m65 body is
  shared code but whose doc still says *stated with P<n>* escapes it.
  P1 closed with two such markers left (main.md `hw_reinit_body`,
  `refresh_body`), found by Step 5's grep, not by a gate.  Proposal:
  the audit also counts *stated with P<n>* in `doc/`, recorded per
  milestone beside the code count, zero when the milestone closes.
- [x] ~~**Machine facts are cited or recorded before they enter a
  delta** (P1, 2026-11-18).~~  (Closed 2026-11-20.)  Landed as *A new machine
  fact names its source before it enters a delta* in platform_layer.md
  § Platform references.  Two P1 claims entered the delta
  unverified: "the 45GS02 cannot read `MAP`, so the map is lost at a
  break" (from memory; the book's `hyppo_get_mapping` answers it —
  the operator caught it at Step 2), and "a flat access to `0`/`1`
  reaches the CPU port" (from the xemu source; T1's recording
  overruled it).  Proposal: platform_layer.md § Platform references
  gains the rule that a Step-1 delta names, for each new machine
  fact, its book page or the recording that will confirm it; Step 2
  checks the list.

##### C2. Corpus-coverage gaps (CDD Maintenance 2026-04-25)

*Tracked further down under § Planned / Corpus.  The items
there are mechanical fixes; this header just acknowledges they
belong in the same taxonomy.*

##### C3. Parallel fix tracks (CDD Log R7, 2026-11-18)

- [x] (Closed 2026-11-20.)  Landed as *Parallel fix tracks* in
  build_system.md § Size gate.  ~~Cut every fix worktree from the integration branch; re-measure
  `BUDGET` once at the merge, in its own commit; after the merge run
  the ownership audit (a modify/delete conflict can resurrect a
  deleted file) and the full suite before ticking.  Home:
  build_system.md § size gate and testing.md.~~

#### Phase 24 retrospective — amendment candidates (2026-04-27)

*Findings from the Phase-24 session retrospective (cold-init bug
fix + warm/cold init survey).  These are candidates for a future
CDD Review round; not yet triaged into Tier A / B / C.*

- [x] ~~**Optimization survey checklist: fall-through opportunities
  across reorderable proc boundaries.**~~  (Closed 2026-11-20.)  Landed as
  optimization.md § 38 (*Reorder procs so a `jmp` becomes a
  fall-through*) with its survey checklist.  The Phase-24 init survey
  initially missed the warmstart fall-through (`cse_refresh` →
  `main_loop_top`) on the first pass and only caught it after the
  user prompted for a second look.  Candidate addition to
  [doc/optimization.md](optimization.md): when surveying a code
  region, explicitly list adjacent procs whose reorder would
  enable a `jmp foo` → fall-through conversion (saves 3 B per
  collapsed jump).  Likely **Tier A** (universal optimization
  technique, applies to any assembly project).

- [x] ~~**CDD Maintenance: flag stale "Moved from …" historical
  headers after a time threshold.**~~  (Closed 2026-05-02 by
  Step 1E of the doc-audit pass.)  Phase-24 had retired three
  "Moved from editor.s 188..208 / 210..228 / 230..356" comment
  blocks in `gap_buffer.s` that had outlived their refactor
  context.  Step 1E mechanised the grep via
  `dev/audit_phase_markers.py` and surfaced ten more
  `; Moved from editor.s ...` comments still in `gap_buffer.s`
  (rows 296, 331, 365, 393, 423, 465, 480, 520, 573, 591) —
  all retired in the same commit.  The script remains as
  permanent infrastructure for the next maintenance round.

  Note for the next CDD Review: this audit class still belongs
  in the README.md § CDD Maintenance "8-item audit" list
  (currently item 9 candidate per **A3** above).  The script
  generalises **A3** mechanically — anything matching `Phase \d`,
  `Move \d`, `moved to`, `previously`, `was formerly`, or
  `TODO:` shows up in the report sorted by frequency, ready for
  human triage.

- [x] ~~**TDD principle: probe assumptions before encoding them in
  tests.**~~  (Closed 2026-11-20.)  Landed as testing.md Principle 19
  (*Probe before you pin*), Tier B.  Phase-24 hit three test-bugs in succession from
  unverified assumptions: (a) PETSCII vs screencode encoding for
  `"workend"` ($57 vs $17); (b) `WORKSTART` value (0x07FF vs
  0x0800 = TXTTAB-1); (c) `cse_start` / `cse_zp_end` treated as
  byte-valued symbols when they're routine entry points.  Each
  cost a red-bar cycle.  Candidate addition to testing.md as a
  new principle: *Probe before you pin.*  When a test asserts a
  numeric value derived from a memory map, encoding, or symbol
  semantic, prove the value with a one-liner probe (read the
  PRG, jsr the routine and read A) before hardcoding it.
  Cautionary example: Phase-24 cold-init tests.  Likely
  **Tier B** (domain-class: low-level systems with multiple
  encoding/layout layers; less relevant to high-level apps).

- [x] ~~**CDD pattern: pre-draft Escape-Analysis principles inside
  the bug entry.**~~  (Closed 2026-05-08.)  Landed as the
  *Pre-drafted principles* italic note in README.md § Escape
  Analysis step 4 (Trace to the principle miss), with the
  Phase-24 cold-init bug entry's pre-drafted Principles 16 / 17 /
  18 text as cautionary example.  The Phase-24 bug entry's
  Phase-4 section contained pre-drafted principle text before
  the principles were promoted; step-4 transcription was trivial
  because the drafts were already publication-quality by the
  time the fix landed — the evidence the new note cites.

- [x] ~~**CDD Method: build-cache awareness for tests targeting
  debug builds.**~~  (Closed 2026-11-20, superseded.)  The PRG fixtures in
  `tests/conftest.py` run `make debug` themselves (`_ensure_debug_built`,
  `_ensure_all_debug_built`), and `test_build_freshness` holds the
  build outputs to their sources, so a stale debug PRG can no longer
  reach a test.  Phase-24 lost a debugging cycle to a stale
  debug PRG: `make` rebuilt only release variants, leaving the
  debug PRG (which `cse_prg` fixture uses) at the pre-fix
  binary.  Candidate addition to build_system.md or testing.md:
  when a fix targets behaviour observable only under debug
  symbols, run `make debug` (or equivalent) explicitly before
  running the test suite — `make` alone is not sufficient.
  Likely **Tier C** (CSE-specific: depends on this project's
  build target layout).

#### Phase 25 retrospective — amendment candidates (2026-04-29)

*Findings from the Phase-25 release-polish session CDD Log.
See [doc/cdd_log.md § Phase 25](cdd_log.md) for the full
self-review and motivating evidence behind each candidate.
Not yet triaged into Tier A / B / C; the Log frames all five
as universal (Tier A).*

- [x] ~~**A1. Agent-finding verification principle.**~~  (Closed
  2026-05-08.)  Landed as the *Agent-finding verification* italic
  sub-rule in README.md § CDD Method step 4 (Implementation),
  alongside the existing *Cycle-detection rule*, with the
  Phase-25 false-positive optimisation findings (set_cpu
  carry-preservation; `_asm_line_core` / `asm_org` / `asm_size` /
  `asm_errors` "dead" exports actually consumed via test label
  lookups; `_expr_eval_inner` inlining blocked by dual-entry
  label `expr_eval_nb`) as cautionary example.

- [x] ~~**A2. TODO closure-with-commit rule.**~~  (Closed
  2026-05-08.)  Landed as the *TODO closure rule* italic sub-rule
  in README.md § CDD Method step 6 (Commit), alongside the
  existing *Granularity rule*, with the *Loader reverse-direction
  copy* entry as cautionary example.

- [x] ~~**A3. Stale historical markers as a CDD Maintenance
  audit item.**~~  (Closed 2026-05-08.)  Landed as audit item 9
  (*Historical-marker drift*) in README.md § CDD Maintenance,
  citing the existing `dev/audit_phase_markers.py` mechanism that
  Phase-24 already deployed.  The Phase-24 candidate "flag stale
  'Moved from …' historical headers after a time threshold"
  (closed 2026-05-02) is the same audit class — both surface the
  same drift category and are now jointly retired.  Motivating
  evidence: stale-marker cleanup recurred in three distinct
  Phase-25 sessions despite each being thorough at the time.

- [x] ~~**A4. Prefer enumeration codes over boolean flags.**~~
  (Closed 2026-05-08.)  Landed as Principle 8 in README.md §
  Principles, with `asm_expr_err` → `asm_err_code` (Phase-25
  rename through four files) as cautionary example.  The
  principle is a code-design discipline (sibling to Principle
  7's *Contract the model, not the render*), not a corpus-
  discipline principle.

- [x] ~~**A5. Cross-module handoff sweep in Step 2, not after
  the fact.**~~  (Closed 2026-05-08.)  Landed as the *Cross-module
  handoff audit* italic sub-rule in README.md § CDD Method step 2
  (CDD Analysis), with the `.` REPL command's missing ACC
  label-shadow warning as cautionary example.  The proactive
  step-2 audit complements the reactive step-5(b) sweep that
  Escape Analysis already prescribes.

- [x] ~~**Meta: CDD Log cadence.**~~  (Closed 2026-11-20.)  Landed in the
  glossary entry for *CDD Log*, matching README.md § CDD Log's
  trigger.  The glossary entry for *CDD
  Log* (added Phase 25) describes the practice but does not
  fix a cadence.  The Log itself recommends: *performed at each
  milestone, alongside CDD Maintenance — the Log is the
  reflective half of the milestone gate (CDD Maintenance audits
  the artefact; the Log audits the process).*  Candidate
  amendment to the glossary entry to lock that cadence in.
  Likely **Tier A**.

#### Milestone-log amendments (P3–P4b, Phase 26)

*Suggested in the [CDD Log](cdd_log.md) entries named, not filed
here before; landed 2026-11-20.*

- [x] ~~**Milestone-close greps** (P3, P4; Tier C).~~  Landed as CDD
  Maintenance item 10 (*Milestone-close tense*) in README.md.
- [x] ~~**A test proves the effect from a state the effect changes**
  (P4).~~  Landed as testing.md Principle 20.
- [x] ~~**Write-only cells and hand-restated generated facts** (P4b;
  Tier C).~~  Landed as two finding techniques in README.md § CDD
  Quality Sweep, technique inventory.
- [x] ~~**A7. Pre-publish release checklist; A9. gating audits
  required for a release tag** (Phase 26).~~  Landed as
  build_system.md § Release pre-flight.
- [x] ~~**A8. Semantic correctness of user-facing addresses**
  (Phase 26).~~  The rule is CDD Maintenance item 8 (*Semantic
  verification*) and § Release pre-flight item 4; the mechanical
  memory-map-aware scanner it asks for belongs to *Doc-audit Step 5 —
  examples-as-tests* (retired 2026-11-27, § Done from Planned and
  Ideas › Retired).

### CDD Maintenance + Quality Sweep findings (2026-11-17/18)

Findings of the repo-wide CDD Maintenance pass (eight doc-vs-code
reviewers) and the first CDD Quality Sweep
([README.md § CDD Quality Sweep](README.md#cdd-quality-sweep): source
edge-probes, lifecycle matrix, cross-doc fact clusters, task-driven
cold reader, live example execution).  Every **code bug** below was
reproduced live on the debug PRG under C64Emu (repro scripts kept with
the sweep notes); every doc item was read on both sides.  Code and
test items go through the CDD Method; doc-drift items are fixed in the
documentation round that follows this filing.

#### Code bugs — debugger and breakpoints

- [x] **A breakpoint that never ran writes `$00` into user code.**
  `dbg_bp_set` stores `saved = 0` (`breakpoints.s` set path) and
  `unpatch_all` restores `saved` for every enabled slot, patched or
  not, so `b ADDR` followed by any `end_debug_body` (`R`, the
  `a`/`j`/`g` end-debug gate) writes `$00` at ADDR.  Track "patched"
  per slot or skip unpatched slots.
  Fixed 2026-11-18: flags bit 7 marks a patched slot; `patch_all`
  sets it (and skips patched slots), `unpatch_all` restores and
  clears only patched ones, tests `TestBpPatchedFlag`,
  `TestBreakpointNeverRun`.
- [x] **`cse_recover` wipes the breakpoint table and leaves patched
  `$00` bytes behind.**  `hw_reinit_body` → `dbg_init` → `bp_init`
  zeroes `bp_table` before `end_debug_body` runs, so breakpoints
  patched in at the fault are never unpatched; contradicts
  memory_design.md § Breakpoint invariant ("survives every
  warmstart").  `reset_globals` also resets `cur_addr`,
  `block_size`, `cur_device` on recovery (undocumented).
  Fixed 2026-11-18: `dbg_init` no longer calls `bp_init`; `_main`
  zeroes the table once at cold init, so `cse_recover`'s
  `end_debug_body` unpatches with the table intact; the
  `reset_globals` reset on recovery is now documented
  (memory_design.md § Warmstart entry points), test
  `TestRecoverKeepsBreakpoints`.
- [x] **The decimal flag leaks from user code into the kernel.**
  `SED; RTS` → `save_userland_state`'s `adc #8` and the brk_pc
  `sbc #2` run in decimal → bad `reg_sp`, missed brk_stub match →
  kernel BRK → `cse_recover`; D stays set afterwards (`+ $0a` gives
  `$0314`).  No `cld` on any kernel entry (BRK, NMI, IRQ early entry).
  Fixed 2026-11-18: `cld` first in `cse_brk_handler` and
  `cse_nmi_handler` (the user's D stays in `reg_p`), test
  `TestDecimalFlag`.
- [x] **A cold preview (`t` with no session) counts as resumable.**
  It promotes `dbg_reason` to DBG_BRK with `reg_sp = $FF` and no
  sentinel; `c` then resumes and the user's RTS jumps into zero page
  (`;!stk 1`, `brk at $fffe`).
  Fixed 2026-11-18: `c` and `t`/`o` share `set_run_mode`: after a
  cold preview the first run is MODE_JUMP (sentinel pushed) and
  consumes `cold_preview_done`, test `TestColdPreviewSession`.
- [x] **`cold_preview_done` survives `end_debug_body`.**  A later real
  step uses MODE_JUMP and pushes a second sentinel; the subroutine's
  RTS ends the session early (`; rts`).
  Fixed 2026-11-18: `end_debug_body` clears `cold_preview_done`
  (exported by repl.s), test
  `TestColdPreviewSession::test_end_debug_clears_cold_preview`.
- [x] **A refused step (`;!range`) leaves the hit breakpoint disabled
  and `step_state` set** (`cmd_step` writes them before the range
  gate; `@oor_warn` undoes nothing; `end_debug_body` does not
  re-enable the slot).
  Fixed 2026-11-18: new `step_cleanup` (repl.s) undoes a step — step
  state, step slots, the disabled bp — and runs on the refusal,
  after a step lands, and in `end_debug_body` (after its
  `unpatch_all`), test `TestRefusedStep`.
- [x] **`dbg_bp_hit` survives `b *` / `b ADDR`**: `c` then deletes the
  unrelated breakpoint now in that slot.
  Fixed 2026-11-18: `dbg_bp_del` of the hit slot and `dbg_bp_clear`
  set `dbg_bp_hit = $FF`, tests `TestBpHitInvalidation`,
  `TestBpHitAfterTableEdit`.
- [x] **RUN/STOP+RESTORE in the editor** redraws the REPL but leaves
  `state = ST_EDIT`; the next keys silently edit the source.
  Fixed 2026-11-18: `refresh_body` sets `state = ST_REPL` (the view
  it draws; the source is kept), test `TestRefreshInEditor`.
- [x] **RUN/STOP+RESTORE during `a`** refreshes with `kernal_out = 1`
  and `$01 = $34` → kernel BRK → `cse_recover` (assembly abandoned,
  globals and breakpoints reset).
  Fixed 2026-11-18: `refresh_body` banks the KERNAL in (`$01` = $36,
  `kernal_out` = 0; moved there from `end_debug_body`), so RESTORE
  abandons the assembly and lands at a working prompt, test
  `TestRestoreDuringAssembly`.
- [x] **`j <bad expression>` runs anyway**: `try_expr` returns C=0 for
  both empty and error, so `j nosuchsym` prints `;?expr undef` and
  jumps to the old `cur_addr`.  Same shape in `+`/`-` (moves by
  `block_size` after the error).
  Fixed 2026-11-18: `try_expr` returns Z=0 for an error, Z=1 for
  empty; `j` runs only on success or empty, `expr_or_blocksize`
  drops the `+`/`-` handler on an error, test
  `TestBadExpressionAborts`.
- [x] **`cse_zp_end` returns `$79`, not the first free byte `$78`**
  (`mem.s` `<(__ZP_LAST__ + 1)`; ld65's `__ZP_LAST__` already is the
  first free byte); cold init leaves `$78` unfilled.
  `test_mem.py` pins the `+ 1`.
  Fixed 2026-11-18: `cse_zp_end` returns `<__ZP_LAST__` (immediate;
  the RODATA byte is gone), so cold init fills $78; tests `TestColdI
  nitTerminalState::test_zp_end_is_first_byte_after_cse_zp`,
  `TestCseZpEnd::test_returns_zp_last_low_byte`.
- [x] **Edits past `$FFFF` wrap into the live CPU port.**  `m`, `.`
  and assembly wrap `(zp),y` / `asm_out` to `$0000`/`$0001` — not the
  user-ZP image — e.g. `m fffc 00 00 00 00 2f 30` banks out KERNAL and
  I/O and crashes; `ffff:. 4c 2f 30` sets `$01` to `$32`; CSE's own ZP
  `$02`–`$07` is overwritten.  The user-ZP redirect applies only when
  the base's high byte is 0.
  REPL side fixed 2026-11-18: `zp_poke` (`m` edit, `.` hex poke) computes the
  16-bit effective address, so a run wrapping past `$FFFF` lands in
  `userland_zp_buf`, test `TestEditWrapPastFFFF`.  Assembler side fixed
  2026-11-18 (30e963f on the assembler track): output past `$FFFF` is
  refused.  Open: the `m`/`.` display of a wrapping run still reads live
  ZP (`zp_stage_prep` stages only page-0 bases).
  Fixed 2026-11-18: `zp_stage_prep` stages page-$FF bases with the 16-bit effective address, and `emit_dot` hands `dasm_insn_pre` the real PC (staged branch targets were relative to `zp_stage_buf`), tests `TestEditWrapPastFFFF::test_wrapped_display_reads_user_zp` / `test_staged_branch_target_is_the_real_pc`.
- [x] **INS at column 0 of the REPL hangs and writes the workspace**
  (`main.s` `@ins_loop`: unsigned `cpy CUR_COL` with CUR_COL = 0 never
  ends; Y wraps over `(rp_ptr)+0..255`).
  Fixed 2026-11-18: the shift loop ends on `Y == CUR_COL` (col 39
  skips it), then blanks that column, test `TestReplInsKey`.
- [x] **The IRQ early-entry stub forces `$01 = $34`** on return
  (`bank_out_stub`), so user code running with KERNAL out and I/O in
  (`$35`) loses I/O after the first IRQ; contradicts
  userland_contract.md § 5.3.
  Fixed 2026-11-18: `@irq_path` pushes the interrupted `$01` under
  the second frame and `bank_out_stub` restores it, test
  `TestIrqKeepsBanking`.
- [x] **`r` parses its fields by position, not by label**: `r x:05`
  sets A, `r a:zz` / `r a` set every register to `$FF` with no error;
  a following `c` resumes with SP = `$FF` and crashes.
  Fixed 2026-11-18: `cmd_reg` matches fields by label (`a:` `x:`
  `y:` `s:` `pc:`, 8-char flags), any order and subset; the line is
  checked in full before anything is applied, a bad field is
  `;?syntax`, tests `TestRegisterFieldsByLabel`.
- [x] **Step over `JMP ($xxFF)` ignores the NMOS page wrap**: the step
  BRK is armed at the wrong target, user code runs free, and `$00`
  stays patched there.
  Fixed 2026-11-18: `step_next_pc` reads the high byte from $xx00
  (only the low byte of the vector address is incremented) unless
  `asm_cpu` is 65C02, tests
  `TestStepIndirectJump::test_jmp_ind_page_wrap_nmos` /
  `test_jmp_ind_no_wrap_65c02`.
- [x] **Step over `JMP (zp)` / `JMP (abs,X)` reads the vector from the
  kernel's ZP**, not `userland_zp_buf` (refused with `;!range`, or a
  wrong target).
  Fixed 2026-11-18: `step_next_pc` reads the vector through
  `peek_user` (`userland_zp_buf` for $00-$7F), tests
  `TestStepIndirectJump::test_jmp_zp_vector_from_user_zp` /
  `test_jmp_abs_x_vector_from_user_zp_65c02`.
- [x] **`t N` / `o N` take N mod 256** (`t 257` steps 1, `t 300`
  steps 44): `step_remaining` is one byte.
  Fixed 2026-11-18: `step_remaining` is 16-bit (cmd_step stores both
  bytes, the handler tests and decrements both), test
  `TestStepCount`.
- [x] **`b` accepts a duplicate address**: a second slot re-breaks at
  the same place after `c`; duplicates fill the table.
  Fixed 2026-11-18: `dbg_bp_set` returns the slot that already holds
  the address, tests `TestBpSetDuplicate`,
  `TestDuplicateBreakpoint`.
- [x] **The editor status bar shows lines ≥ 1000 as garbage**
  (`:00`, `<34`, `t00`) — no clamp on the 3-digit field.
  Fixed 2026-11-18: `ed_status_pos` writes the line right-aligned in
  cols 33-36 (blank-padded, clamped at 9999) with a div10 loop, test
  `TestStatusLineNumber` (test_editor.py).
- [x] **Chained steps skip the `;!range` gate**: `t N` / `o N`
  (N > 1) range-checks only the first step (`cmd_step`); the
  handler's step chain arms every later step BRK unchecked, so a
  chained step can patch `$00` into I/O, ROM-shadow or CSE memory.
  Fixed 2026-11-18: the gate is `repl.s::step_targets_check`, called
  by `cmd_step` and by main.s's `@chain`; a refused chained step
  stops the chain at the instruction that would have run
  (`step_state` bit 7 → `post_run_cleanup` prints `;!range` with the panel),
  session kept, test `TestChainedStepRange`.

#### Code bugs — assembler

- [x] **A lone `:` hangs `a`** (`:`, ` : nop`, `x: : nop`): a
  zero-length label re-scans the same word forever (`asm_src.s`
  `@adv_lbl`).
  Fixed 2026-11-18: a ':' with no name is `;?N: exp id` (shared
  _exp_name_err tail), test test_errors[lone colon*].
- [x] **Symbol-heap overflow corrupts KDATA.**  `heap_copy_name`
  advances `_st_heap` before its bound check and never rolls back;
  enough long labels overwrite `$F100`+ (KDATA) and the REPL screen
  save — the assembler and disassembler stay broken until reload
  (`NOP` disassembles as `VBX`).  symtab.md claims the check prevents
  it.
  Fixed 2026-11-18: heap_copy_name measures the name and refuses it
  before writing; _st_heap never passes $EF00. Test TestHeapOverflow
  (test_symtab.py, replaces the vocal skip).
- [x] **Long labels overrun BSS.**  A global label of ≥ 24 characters
  followed by a local overruns `_scope_name` / `_full_label` /
  `_expr_buf` (no bounds), corrupting `_seg_pc`, `_min_pc`,
  `_max_pc`, `kernel_zp_buf`, `userland_zp_buf`.  No label-length
  limit is documented.
  Fixed 2026-11-18: labels are at most 23 characters (local: after the
  dot) and the expanded instruction text at most 57, else `;?N: too
  long` (assembler_syntax.md § Labels); the operand is expanded
  straight into a bounded _insn_buf (_expr_buf gone). Test
  TestLabelLength.
- [x] **Expression nesting has no depth limit**: ~30 `(` wrap the
  hardware stack (`expr.s` parse_factor recursion).
  Fixed 2026-11-18: at most 10 nested levels (each `(` or unary
  prefix); the 11th returns 3 (overflow) — parse_factor counts its
  entries; errors under unary -/! now propagate. Test TestNestingDepth
  (test_expr.py).
- [x] **Pass-0 forward references with an offset size to 0 bytes.**
  `lda tbl+1` (also `jsr fwd+3`, `bne fwd+2`, `sta fwd+1,x`)
  substitutes `asm_pc + 2` but leaves `expr_ptr` after the name, so
  the operand is a syntax error on pass 0 (silent there) and later
  labels shift: `.org $c000 / lda tbl+1 / jmp end / end: rts /
  tbl: .db 1,2` → `ad 05 c0 4c 03 c0`, 0 errors.
  Fixed 2026-11-18: an undefined symbol reads as 0 (wide), sets
  expr_fwd and the parse continues to the end of the expression (rc 5
  unless a hard error follows), so pass 0 sizes `tbl+1` like pass 1.
  Tests TestUndefinedParsesOn (test_expr.py), test_assemble[forward
  ref with offset*] (test_asm_src.py).
- [x] **Pass-0/pass-1 width mismatch for later-defined ZP constants.**
  `lda zp` with `.const zp $10` after it is sized ABS on pass 0 and ZP
  on pass 1; following labels are one byte off (`jmp` into its own
  operand), 0 errors.  Pass 0 also writes bytes.
  Fixed 2026-11-18: the pass stamp now runs on every build: labels and
  .const are defined on both passes, a pass-1 read of a symbol still
  stamped by pass 0 is forward and sized ABS (as pass 0 did); a .const
  reading a later symbol is `fwd ref`; pass 0 writes nothing (emission
  commit). Tests test_assemble[later-defined ZP constant*],
  TestPassStamp (test_symtab.py), TestPassZeroWritesNothing.
- [x] **Code before the first `.org`** gets labels from the pass-0
  layout (default origin) while pass 1 emits at the first `.org`
  (`_set_first_org` overwrites `asm_org`; every pass starts at it).
  Fixed 2026-11-18: every pass starts at the default origin
  (_def_org); asm_org is the first .org only when nothing was emitted
  before it. Test TestCodeBeforeFirstOrg.
- [x] **Emitting past `$FFFF` wraps into `$0000`/`$0001`** (the CPU
  port) — no wrap check in `_asm_emit` / `_emit_byte`.
  Fixed 2026-11-18: asm_src assembles each instruction into a scratch
  buffer and emits every byte through _emit_byte, which drops bytes
  once asm_pc wrapped (`;?N: range`, once per line); asm_line parks
  bytes after a wrap in _asm_sink and refuses (`;?expr ovfl`). Tests
  TestNoWrapPastFFFF, TestAsmLineNoWrap (test_asm_src.py).
- [x] **A full symbol table is silent**: 300 labels → 0 errors, 44
  dropped; `sym full` is reported only on pass 0, where `emit_error`
  is silent.
  Fixed 2026-11-18: labels and .const are defined on pass 1 too (pass-
  stamp commit), so a symbol that does not fit is `;?N: sym full`
  where errors are vocal; contract in assembler_syntax.md § Labels.
  Test TestSymbolTableFull.
- [x] **Directives read past their NUL**: `.o…` matches `.org` on the
  first letter (`.oops` = `.org`), `.co`/`.cp` likewise; `.const k`
  with no value reads stale `_line_buf` bytes.
  Fixed 2026-11-18: process_directive matches the whole word against a
  name table (ending at whitespace, ';' or NUL), unknown words are
  `bad insn`; `.const k` without a value is `bad val`
  (assembler_syntax.md § Directives). Tests test_errors[directive *,
  .const without a value].
- [x] **`.cpu` in source changes `asm_cpu` for pass 1 from the start**
  (lines before the directive) and leaks into the REPL afterwards; not
  restored by `asm_assemble`.
  Fixed 2026-11-18: asm_assemble saves the caller's asm_cpu, starts
  every pass with it and restores it at the end (assembler_syntax.md §
  .cpu). Test TestCpuDirectiveScope.
- [x] **REPL `.` with a symbol operand reads tables from ROM.**
  `sym_lookup`'s `kernal_bank_in` really banks in inside `asm_line`
  (non-nesting helpers), so `.asl $12,zz` emits `A2 12 02`, 0 errors.
  Fixed 2026-11-18: sym_define/sym_lookup save $01 on entry and
  restore it on every exit (never bank_in), so asm_line's bank-out
  survives a symbol lookup; mem.s unchanged. Tests TestBankGuardNests
  (test_symtab.py), TestReplDotAfterSymbol (test_asm_src.py).
- [x] **Non-letters reach the mnemonic hash**: 906 false positives on
  mn7 builds (`ld8` → DEX, `xb` → BCC, `fo0` → NOP), 884 on mn6;
  `_asm_rd_upper` passes bytes below `$41`, and the tables are indexed
  out of range.  An empty line assembles to BRK on mn7 builds.
  Fixed 2026-11-18: _asm_rd_upper accepts letters only ($41-$5A,
  $61-$7A, $C1-$DA; AND #$5F) and refuses anything else with ;?syntax
  before mn_classify, so an empty line no longer assembles to BRK.
  Test TestNonLetterKeys (test_asm_line.py).
- [x] **Implied instructions ignore their operand**: `rts garbage`,
  `nop $1234`, `inxy` assemble silently (zone A has no end check;
  asm_line.md says a fifth character is `;?syntax`).
  Fixed 2026-11-18: zone A requires an empty operand (end, ';' or
  '//'), and the character after the three-letter key must be
  whitespace, end or ';' (asm_line.md § Mnemonic word, § Zone
  dispatch). Test TestImpliedAndWordEnd (test_asm_line.py).
- [x] **A narrow branch operand is emitted as a raw offset**:
  `BNE $10` → `D0 10` (asm_line.md: the operand is the target).
  Fixed 2026-11-18: zone B treats a narrow operand as a zero-page
  target like a wide one (-4 B). Test TestNarrowBranchTarget
  (test_asm_line.py).
- [x] **`expr` loses the wide flag after a nested `<`/`>`**:
  `$0000+(<$12+1)` returns narrow (the saved flag is not stacked).
  Fixed 2026-11-18: each binary operator pushes its left operand's
  width with the operand (expr.md § Width propagation); _ex_wide_tmp
  is unused. Test test_positive[wide left, *] (test_expr.py).
- [x] **Immediate values > 255 are truncated silently**
  (`lda #$1234` → `A9 34`).
  Fixed 2026-11-18: an IMM operand must fit a byte ($00-$FF or
  -128..-1), else expression overflow (asm_line.md § Immediate range);
  _asm_imm_chk in zones C and G/H. Tests TestImmediateRange
  (test_asm_line.py), test_errors[immediate *] (test_asm_src.py).
- [x] **`//` comments are parsed as division** (`lda #1 // c` → expr
  error), though addr_mode.md lists `//` as end-of-expression.
  Fixed 2026-11-18: parse_mul treats '/' followed by '/' as the end of
  the expression, not a divide (expr.md § Partial-mode contract).
  Tests test_stop_position[// is a comment*] (test_expr.py),
  test_double_slash_comment (test_asm_line.py).
- [x] **Shift counts ignore their high byte**: `1<<256` = 1,
  `$8000>>256` = `$8000`.
  Fixed 2026-11-18: the shift count is the full 16-bit operand; 16 or
  more gives 0 (expr.md § Caveats). Tests test_positive[shl/shr by *]
  (test_expr.py).
- [x] Latent: `mode_parse`'s accumulator test assumes `A` at offset 0
  (`ldy #1`) and has no CR/LF in its peek; production strips leading
  whitespace first.
  Fixed 2026-11-18: the ACC peek commits the leading whitespace first
  (_au_commit) and tests the following char with _au_is_end (NUL, CR,
  LF, ';', '//') plus whitespace and '#' (addr_mode.md § ACC vs
  label). Tests test_parse_ok[ A, A\\r, ...], test_stop_position[ACC
  after leading ws].

#### Code bugs — editor, build, tooling

- [x] **`TAB_WIDTH` accepts 1..32 but only powers of two work**
  (`and #TAB_MASK`); add a power-of-two `.error` and narrow the doc.
  Fixed 2026-11-18: editor.s refuses any TAB_WIDTH but 1/2/4/8/16/32 at build time; editor.md and build_system.md narrowed, test test_tab_width_must_be_power_of_two.
- [x] **RETURN at one byte of room**: the gutter-tab insert ignores
  carry; `ed_cur_col` drifts (editor.md says it cannot).
  Fixed 2026-11-18: a failed gutter-tab insert leaves `ed_cur_col` = 0 (CR kept, no indent), test test_return_with_one_byte_of_room_opens_line_without_indent.
- [x] **Tier I tests run against a stale PRG**: `conftest.py` calls
  `make` only when the PRG or map is missing; `.inc` files are not
  prerequisites in the Makefile or the bundles.
  Fixed 2026-11-18: conftest runs `make` once per session unconditionally; objects depend on their includes (`ca65 --create-dep`); bundles on `src/*.inc`, test test_build_freshness.py.
- [x] **`make … PLATFORM=m65` silently builds the C64 PRGs** — add a
  refusal guard until S2-1 (or fold into B1).
  Fixed 2026-11-18: the Makefile stops every PRG target with an error when PLATFORM≠c64, test test_makefile_guards.py.
- [x] **`oplen_tbl` keeps the last row where a 6510 and a 65C02
  opcode share a byte**; the generator should refuse a conflict.
  Fixed 2026-11-18: `oplen_lengths()` refuses a length conflict; a crash (JAM) row yields, so `$D2` is 2 (65C02 `CMP (zp)`, was 1), tests test_oplen_*.
- [x] **Mutable bytes in CODE**: `main.s` `@key`, `dasm.s` `@adj`,
  `disk.s` `disk_save_prg`'s `@size_lo`/`@size_hi`
  (blocks a ROM/CRT build; memory_design.md "no self-modifying code").
  `dasm.s` `@adj` fixed 2026-11-18: _compute_branch_target folds the
  adjustment into its arithmetic, test TestCodeIsReadOnly (test_dasm.py).
  `main.s` `@key` fixed 2026-11-18: now `main_key` in BSS, test
  `TestMainCodeReadOnly`.  Open: `disk.s` `disk_save_prg`'s size bytes.
  `disk.s` fixed 2026-11-18: `disk_save_prg`'s size bytes and the other 15 proc-local bytes in disk.s's CODE (`str_setup`, `build_open_str`, `list_directory`) moved to BSS (-17 B), test `test_save_prg_payload_leaves_code_read_only` (test_disk.py; OPEN / CHKOUT / CHROUT redirected through the KERNAL vectors).
- [x] `disk.s` closes LFN 1 on an OPEN failure although the file is
  LFN 2; the SEQ error paths close nothing.
  Fixed 2026-11-18: `_disk_open_buf` closes LFN 2 when OPEN fails (dead `@err_close` removed); C64Emu models an empty serial bus, test test_disk.py.
- [x] Dead code and imports: `kernel_stack_budget` (exported, unused;
  repl.s duplicates it as `KSTK_MIN`), `str_end_dbg`, `str_no_name`,
  `io_color` (written, never read), `mn_vars.s` (empty shell); dead
  imports in `asm_src.s` (`buf_base`, `dec_pow_lo/hi`), `symtab.s`
  (`kernal_out`), `editor.s` (seven), `disk.s` (`io_color`, `io_puts`,
  `io_puthex2/4`), `repl.s` (`oplen_tbl`), `asm_src_test_stub.s`
  (`_min_pc`, `_max_pc`); `test_asm_src.py`'s dead `xfail` path.
  Fixed 2026-11-18: `kernel_stack_budget` defined once in repl.s; `str_no_name` and `io_color` deleted; `mn_vars.s` retired; the listed imports and a further sweep (asm_line, expr `err_*`, main, test stubs) dropped; `asm_src.s` `buf_base` is in use (workspace range check), kept.  `_ex_wide_tmp` / `asm_bit` ZP holes left to the parallel track that freed them.  Checked by the full suite (no behaviour change).
- [x] `ed_insert_string` has no production caller and ignores
  `gb_insert`'s carry — keep as a test-only export (documented) or
  retire.
  Fixed 2026-11-18: kept as a documented test-only export (gap_buffer.md: ignores the carry, drops the rest on a full buffer), test TestEdInsertStringFull.
- [x] `dbg_reason` enum defined twice (`main.s`, `repl.s`).
  Fixed 2026-11-18: the enum lives in `src/dbg_reason.inc` (owner
  debugger.md), included by main.s and repl.s, test
  `TestDbgReasonSingleDefinition`.

#### Code bugs — found by the live example run (2026-11-18)

- [x] **`.const` with a symbol in its expression defines nothing**:
  `.const vic $d000 / .const border vic + $20 / sta border` →
  `;?…: undef` (expr's label lookup overwrites `sym_name`, which the
  `.const` handler still holds).  assembler_syntax.md's own example.
  Fixed 2026-11-18 (ac1f426 on the assembler track: the .const name is kept across expr_eval).
- [x] **The `;!a shadow` warning crashes `a`**: printed while the
  KERNAL is banked out, `newline` → `io_sync` calls into the KERNAL
  area (CSE data there) → BRK → `cse_recover`.
  Fixed 2026-11-18 (e1211d7 on the assembler track: the warning banks the KERNAL in).
- [x] **CLR/HOME or ESC at a breakpoint, then `c`, hangs**:
  `cse_refresh` resets SP to `kernel_init_sp`, and kernel `jsr`s
  overwrite the user's `brk_stub` sentinel at `$01FE/$01FF`; README
  promises the debug context is preserved.
  Fixed 2026-11-18 (runtime track): `cse_refresh` resets SP to `reg_sp`
  in a live session, test in test_kernel_transition.py.
- [x] **Dotted global labels**: `jmp main.loop` is `undef`; a global
  label with an embedded dot is defined but cannot be referenced (the
  operand expansion prefixes the scope at every `.`); `a_b:` is
  accepted though `_` is not a label character, and the reference
  fails.  Settle the label grammar (assembler_syntax.md) and enforce it.
  Fixed 2026-11-18 (737b1ab on the assembler track: label grammar settled in assembler_syntax.md and enforced).
- [x] **`.db` values > 255 truncate silently** (`.db 256` → `$00`);
  **`.const 5 5`** defines a symbol named `5` (no `exp id`).
  Fixed 2026-11-18 (841c27c on the assembler track: `.db` byte range and `.const` name checks).
- [x] **The assembler writes outside the workspace**: `.org $c000`
  assembles over CSE's own code with no error (the breakpoint range
  gate already refuses such addresses); add the same guard to emit.
  Fixed 2026-11-18 (ad3b42c on the assembler track: emit outside $0800..buf_base is `;?N: range`).
- [x] **`scroll_up` uses `$FB–$FE`** — the C64's free user ZP —
  although userland_contract.md promises CSE never writes `$80–$FF`
  beyond the listed KERNAL cells; use CSE's own ZP.
  Fixed 2026-11-18 (d01cc76 on the track branch): `scr_src` at `$78–$79`,
  destination reuses `_io_scr`; user-free ZP is now `$7A–$7F`.

#### Code bugs — found by the doc-drift round (2026-11-18)

- [x] **`?` shows a 16-bit value whose low byte is 0 in the 8-bit
  form**: `? $1000` prints `;   $00   4096` (`@calc_16bit` falls back
  to the 8-bit form when the low byte is 0).
  Fixed 2026-11-18: the low-byte fallback is gone, a value ≥ 256 always shows `$xxxx` (−10 B, budget lowered), test test_calc_hex_form_follows_the_value.
- [x] **`t nosuchsym` / `o nosuchsym` step anyway** after `;?expr
  undef` (or do a cold preview) — the shape of the fixed `j` bug:
  `cmd_step` treats an error as an empty argument.
  Fixed 2026-11-18: `cmd_step` returns on try_expr's Z=0 (error) before the gate, as `j` does (+2 B), test test_bad_step_count_neither_steps_nor_previews.
- [x] **`b nosuch` prints `;?expr undef` and then an extra `;?syntax`.**
  Fixed 2026-11-18: `cmd_brk` returns on try_expr's Z=0; only the empty case is `;?syntax` (±0 B), test test_bad_expr_is_one_error_row.
- [x] **`;!N: truncated` fires for a line of exactly 39 characters**,
  which is not truncated.
  Fixed 2026-11-18: `ed_read_line` returns X ≠ 0 when it dropped characters past the 39th and `do_pass` warns on that flag, not on length 39 (−17 B, budget lowered; README corrected to "more than 39"), tests test_dropped_characters_set_x, test_warns_only_when_characters_were_dropped.
- [x] **Steps chained inside the handler (`t N`, N > 1) skip the
  `;!range` gate** — only the first step is range-checked, so a chained
  step can patch `$00` into I/O or ROM-shadow memory.
  Fixed 2026-11-18 (b5d31eb; the same item, filed again under § Code bugs "Chained steps skip the `;!range` gate"), test TestChainedStepRange.
- [x] **`warn_long_lines` keeps mutable bytes in CODE** (`@vcol`,
  `@line`, `@tw`) — the same class as "Mutable bytes in CODE".
  Fixed 2026-11-18: the counters are `wl_vcol` / `wl_line` in BSS and the tab step is `(vcol | TAB_MASK) + 1`, so `@tw` is gone (−14 B, budget lowered), test TestWarnLongLines::test_counts_in_bss_and_warns.
- [x] **A clean `make release debug` fails** with "No rule to make
  target …/src/loader.o" (the `.d` dependency bootstrap); a second run
  succeeds.
  Fixed 2026-11-18: not the `.d` files — the objects' order-only directory prerequisite `$(BUILD)/src/` had a trailing slash, which make 3.81 stops matching once the first object created the directory; now `$(BUILD)/src`, test test_fresh_worktree_builds_in_one_make.

#### Code bugs — found by the editor/disk doc group (2026-11-18)

- [x] **`l` of a SEQ file reports every failed load as a success**:
  `ed_load_source` ends with `ldx #0` (Z=1 on every path) and
  `cmd_load` tests `beq`, so a disk error, an empty file or an
  oversize file prints the stats instead of `;?fail` / `;?too big` —
  the pattern fixed for `ed_save_source`.
  Fixed 2026-11-18 (aae55f8 on the IEC track: `ed_load_source` sets Z from A; `;?fail` / `;?too big` shown, test on the virtual drive).
- [x] **Mutable bytes in CODE, the full set**: besides `disk_save_prg`,
  editor.s has ~15 `.byte` locals, disk.s ~16, repl.s ~4
  (`warn_long_lines`' among them) — all to BSS/ZP scratch.
  Fixed 2026-11-18: disk.s (d153321), repl.s (953405d), main.s (be86231) and now editor.s's 15 locals are BSS (−15 B, budget lowered); no `.byte` scratch is left in any CODE segment, test TestCodeReadOnly::test_editing_session_leaves_code_unchanged.
- [x] **A disk write error after a successful OPEN is not detected**:
  SEQ and PRG saves report success and clear `ed_dirty`; read the
  status (ST / the command channel) after the write.
  Fixed 2026-11-18 (fa20f2e on the IEC track: every disk.s transfer reads the drive status into `fl_buf`; a refused save fails and keeps `ed_dirty`).
- [x] `ed_status_dirty` is effectively dead: `gb_insert` /
  `gb_backspace` set `ed_dirty` before `ed_mark_edited` checks it.
  Fixed 2026-11-18: not only dead — a RETURN that scrolled (ed_scroll_up redraws no status) left a clean source without its `*`. `ed_mark_edited` now always draws the marker, `ed_status_dirty` is folded into it (−17 B, budget lowered), tests TestDirtyMarker.

#### Test gaps

*All settled (2026-11-27 clean-up); some tests cited below were removed or renamed by that day's catalog pass (675d795, 4b31374, 72e4864).*

- [x] The loader never runs in a test (`load_prg` relocates in
  Python); add one Tier I test running `loader_entry`.
  Fixed 2026-11-18: `loader_entry` runs on each unrelocated C64 PRG and is compared with `_relocate_segments()`, test test_loader.py.
- [x] `test_mem.py`'s TOP-RISK CPU-port skip is closable — C64Emu
  models the DDR; add the Tier I test.
  Fixed 2026-11-18: the skip is a C64Emu test on the PRG (fails if save_userland_zp skips the DDR unmask), test test_dollar_01_reads_fully_latched_under_ddr_ff.
- [x] No oracle test for `oplen_tbl` (testing.md claims test_dasm
  guards it; no bundle links it).
  Fixed 2026-11-18: the table is read out of each C64 PRG and held to instruction_set.py per opcode, test test_oplen_tbl_in_each_prg_matches_instruction_set.
- [x] Untested contracts: `dbg_step_clear`, `dbg_init`'s outputs,
  breakpoint overlap and step slots 8–9; `leave_editor`,
  `ed_save_source`, `ed_load_source` (return codes 1/2);
  `seg_print_save`; `info_line`; REPL `k`, `Q`, `R`, `x`, `$`, `i`
  (full), `c`, `C` colours, `b` through `cmd_brk`, every `query_user`
  yes/no outcome; `cse_exit_to_basic`; `$A0` / leading whitespace in
  `test_addr_mode`.
  Editor part, 2026-11-18: `leave_editor` and `ed_load_source` code 1 tested (TestLeaveEditor, TestEdDiskErrors on C64Emu's empty serial bus); code 2 and the success paths are an explained skip until a virtual IEC disk exists.
  `ed_save_source` code 1, 2026-11-18: it reported success on a disk error (Z taken from `disk_save_seq`'s `ldx #0`) and cleared `ed_dirty`; fixed, test test_save_with_no_drive_returns_1_and_keeps_buffer_dirty.
  Runtime part covered 2026-11-18: `dbg_step_clear`, step slots 8-9
  and overlap (TestStepSlots / TestStepClear / TestOverlap),
  `dbg_init` (TestDbgInitOutputs), `k` `Q` `R` and every
  `query_user` outcome (TestQueryUserOutcomes), `x` and `C`
  (TestClearScreen / TestColorApply), `$` devices (TestDirDevice; it
  revealed `$ 260` selecting device 4, fixed), `i` full mode
  (TestInfoFullMode), `c` (TestContinueCommand), `b` via `cmd_brk`
  (TestBreakCommand), `cse_exit_to_basic` (TestExitToBasic).  Still
  open: the editor, asm_src, log and addr_mode contracts of this
  item.
  Assembler-track part closed 2026-11-18: `seg_print_save`
  (test_asm_src.py::TestSegPrintSave), `info_line`
  (test_log.py::TestInfoLine), `$A0` / leading whitespace
  (test_addr_mode.py test_parse_ok / TestModeParseStopContract cases).
  Fixed 2026-11-18: the editor's remaining part runs on C64Emu's virtual 1541 — ed_save_source / ed_load_source success, code 1 on a missing or empty file, code 2 (file too large) — the explained skip is gone, tests test_editor.py::TestEdDiskOnADrive.
- [x] Bundle hygiene: `test_repl_disk.py` still builds its own
  bare-MPU binary with stubbed disk calls and a map regex (Tranche 4);
  behavioural stubs in `asm_core_test_stub.s` (`log_warn`) and
  `asm_src_test_stub.s` (log, cse_io, editor, gap_buffer routines)
  are outside the mock policy; the mem, log, gap_buffer, symtab,
  breakpoints and cse_io bundles are hand-rolled, not `Bundle`;
  `cse_release_prg` is unused.
  Done 2026-11-18 except Tranche 4: the six bundles are `conftest.Bundle` with `PROD_DEFS` and `-t c64`; the stubs' mocks are recorded in testing.md § Shared slim mocks; `cse_release_prg` feeds test_release_smoke.py.  Open: `test_repl_disk.py` — blocked on a virtual IEC disk (C64Emu models only an empty serial bus).
  Fixed 2026-11-18: C64Emu has a virtual 1541 (attach_drive); test_repl_disk.py runs on it with the production PRG, dev/repl_test_stub.s and dev/repl_test.cfg are deleted, tests test_repl_disk.py (TestSaveCommand, TestLoadCommand, TestDirDevice).

#### Doc drift (fixed in the documentation round, 2026-11-18)

Stale against the code, by document (each item verified both ways).  **Closed 2026-11-18** by the documentation round (`e1c0e1d` and the commits before it); spot-checked 2026-11-20 against the current docs.

- **debugger.md** — next-PC table and RTS/RTI stepping; the
  `_rtu_need_sentinel` description; NMI in kernel mode (refresh, not
  swallow); the `return_to_userland` listing (push order, `$80`);
  `dbg_bp_*` entries and the Memory table (owned by breakpoints.s /
  asm_line.s); seven undocumented exports; the step chain; callers of
  the gate; phantom `dbg_brk_capture` / `dbg_nmi_capture`; "N-iteration
  loop"; the `;!range` gate; SP at entry (−6); `kernel_zp_buf`
  direction; example output; history.
- **breakpoints.md** — `rp_ptr` clobbers; `dbg_bp_set($0000)`; test
  class names.  **mem.md** — Depends-on; history.
- **editor.md** — overflow `>` (normal); Tab is SHIFT+SPACE (also
  test comments); `BUF_FLOOR` computed; strip one leading tab; status
  bar; state and tests now in gap_buffer; `ed_init` not exported;
  workspace map; load can fail; `line_vwidth`; history.
- **gap_buffer.md** — clobber lists; `ed_read_line` 39 + NUL;
  `ed_insert_string`; 36 tests.  **cse_io.md** — `scr_to_pet` mapping;
  `dec_buf[5]`; `io_init`; `io_color`; Depends-on.  **screen.md** —
  default theme GREENLAND; `theme_init`; `$0286`; `$FB–$FE`; source
  comments.
- **asm_src.md** — `_min_pc`/`_max_pc` not exported; `asm_pass` in
  asm_err; `asm_line` not `_asm_line_core`; `.res`/`.align`
  pass-stability; Depends-on; history.  **symtab.md** — SEI/CLI
  snippet; hash before bank-out.  **strings.md** — five undocumented
  labels; aliases; `s_workstart` consumer; `str_qynq`.  **log.md** —
  `log_open`/`log_close` clobbers; `seg_line`/`prg_line`/`free_line`
  inputs; `puts` macro location.  **zp.md** — flag writer/reader
  table; **zp.s** header comment and flag comments.  **dasm.md** —
  `@adj`; Depends-on.
- **asm_line.md** — BSS 5 bytes; `-D` column; profile number; caller
  of `asm_error`; history.  **addr_mode.md** — `(expr),Y`; REL never
  returned; `#` comments; asm_line and Y.  **mn_classify.md** —
  Memory table; mn6 `T[0]`.  **asm_err.md** — callers; 13-byte body.
  **expr.md** — case folding writes the input; clobbers;
  `expr_eval_nb`; `last_err` ≥ 7; Depends-on.
- **repl.md** — the debug-gate matrix (debugger.md is right); `B`
  takes an expression; `$` device range, no drive commands; `i` map
  and splash; `cur_addr` default `$0800`; phantom `f`, `>`, `/`;
  `x` and `Q`; `+`/`-` covered; `C`; `m` row format; error examples;
  undocumented exports; Depends-on; test-file descriptions; history.
- **main.md** — BRK longjmp to `reg_sp`; `main_loop_top`;
  `cse_nmi_handler`; `in_userland = $80`; `stop_cooldown` / `warm_cont`
  location; the IRQ early-entry listing; "cold-init handoff";
  undocumented exports; Depends-on.  **disk.md** — ZP, `cur_device`,
  save path, `floppy_status`; clobbers.  **loader.md** — does not
  bank ROM.
- **memory_design.md** — stack contract (longjmp to `reg_sp`); the
  rejected cold-start sentinel; KBSS not zeroed; I flag around bank
  toggles; flags in ZP; runtime start and slack; mem.s role; KDATA
  1010 B is the reserved window; group tables; ws_buf / `_dasm_buf` /
  line cites / `gap_sz`; warmstart body details; `;!stk` landed;
  `DBG_RTS`; vector early-entry; `workend`; history.
- **architecture.md** — dependency table and rule 7; `asm_src →
  editor` edge gone; `debugger → asm_line`; `dev/check_deps.py` does
  not exist.  **userland_contract.md** — page 3: `$0334–$03FF` is
  free, 204 B (researched 2026-11-18: no KERNAL/BASIC access to
  `$03FC–$03FF`; the "BSOUT save" row has no source); SID control
  registers zeroed whole; first-entry SP `$FD`; stack diagram;
  cold-start sentinel; `;!stk` landed; `j`/`g` gate; CSE's writes to
  `$80–$FF`; sprites; § 5 pointer.  **design_cse_as_kernel.md** —
  status ledger stale; `g`/`o` semantics.
- **glossary.md** — block size; KDATA; BSS zeroing; flags' storage;
  "swallow"; `KERNAL_VECTOR`; cold entry; workend; orphans.
- **README.md** (user manual) — **unsafe** `@ $C000` (inside CSE);
  `b $C010` is rejected; `C` syntax; workstart; gating prompts;
  `;?full`, `;?bad val`, `;?no name`, `;?no ctx`; splash rows;
  fixed tab quirk; `m` rows; `r` syntax; workspace; runtime start;
  `£`; SHIFT+CLR/HOME; `;!N: truncated` and `;!long`; `bad val`;
  error prefix; status bar; patched-byte address; lowercase hex.
  userland_contract.md's hello-world uses ca65 `@l:` locals (CSE:
  `.l`) and omits the `; rts` / register lines of the transcript;
  README's capitals (`$C000`, `LDA`) typed with SHIFT fail — show the
  lowercase convention; `t` cold preview missing from the manual;
  `;?full` also means the breakpoint table; expr.md says no case
  folding but shifted names resolve.
  **assembler_syntax.md** — **unsafe** `.org $c000` ×2; `a = $2000`
  (no such syntax); save line; `; N err`; BASIC stub size; `.bas`
  implies `.org $0801`; default origin.
- **build_system.md** — conftest rebuild; RUNTIME_START formula;
  targets table; `_parse_map`; symbol counts; BUILD_FLAGS /
  version.inc / INTROSPECT; `oplen_tbl` has no per-CPU block; size
  figures; size-gate growth procedure.  **testing.md** — phantom
  `test_debugger.py`; finished migrations; `_AC_FLAGS`; bundle table;
  `oplen_tbl` claim; mock policy vs stubs; MID-RISK tier; xfail
  convention; dead `cse` fixture recipe; C64Emu API details.
  **project_layout.md** — phantoms (`tests/retired/`,
  `build/6510/`) and about 60 unlisted paths.  **vice_test_plan.md**
  — a closed v0.1 checklist.  **optimization.md** — seven stale
  symbols.

#### Duplication and layering (systemic; a scoped arc each)

*All settled: each arc landed, its commits in place (2026-11-27 clean-up).*

- [x] Facts restated in many docs, several already contradicting each
  other: the ZP allocation table, the KERNAL-RAM banked layout, the
  interrupt vectors, the stack contract, the cold-init sequence, the
  user memory regions, the cross-module flags, the `dbg_reason` enum,
  the breakpoint table, warmstart bodies, the runtime start address.
  Keep one owner each; the copies become pointers.
  Fixed 2026-11-18 by the doc-drift round: each fact has one owner (zp.md 108f742, memory_design.md eac9ca1, main.md 5704c74, debugger.md df2fe92, breakpoints.md 0136ba8, userland_contract.md 74a2dd5, build_system.md 72d5863); project.md (afec8cc), glossary.md (f35cc50) and the module docs link to them.
- [x] memory_design.md restates module interfaces (mem.s exports,
  loader steps, warmstart bodies, `return_to_userland` and the BRK
  handler) — move to the module docs, keep the invariants.
  Fixed 2026-11-18 (eac9ca1): memory_design.md keeps the maps, banked layout and invariants and links mem.md, loader.md, main.md and debugger.md for the mechanisms.
- [x] The user manual carries mechanism (gap buffer, internal names,
  runtime start) and lacks a REPL-keys table; project.md and the
  glossary restate addresses and sizes.
  Fixed 2026-11-18: README.md speaks of the workspace and has a REPL-keys table (c76280c, bd2825c); project.md (afec8cc) and glossary.md (f35cc50) link instead of restating addresses.
- [x] Missing guidance for agents: the REPL command-dispatch table
  and handler entry contract (`rp_ptr`, `try_expr`'s C=0 meaning, the
  one-jsr-deep rule, the repeat list); the asm_src directive switch
  and its helper contracts (`_emit_byte`, `emit_error`,
  `_bad_val_err`, `_vocal_fwd_err`); the asm_src test input format;
  the size gate's growth procedure.
  Fixed 2026-11-18: repl.md § dispatch table, handler entry, `try_expr`, one-jsr-deep rule and repeat list (bc55a57); asm_src.md § helper specs and directive recognition (eb8495d); testing.md the asm_src case format (cf1985a); build_system.md the size gate's growth procedure (72d5863).
- [x] Audit tooling: `audit_doc_depends_on.py` checks only doc →
  import (add import → doc); `dev/check_deps.py` (architecture.md
  cites it) does not exist.
  Fixed 2026-11-18: `audit_doc_depends_on.py` check (c) names every imported-from module in the Depends-on block; `dev/check_deps.py` parses the layers from architecture.md § Modules and refuses upward imports; both run in `dev/audit_doc.py`, test `test_check_deps.py`.

### Fixed bugs

- [x] (fixed 2026-11-28) **m65: a break with the stack in `$2000–$BFFF`
  wrote into CSE's bank 3.**  The stub carried its entry index on the
  stack (`pha` / `pla`) across its `MAP`s and the handlers' `jsr
  take_break` pushed before the stack's page was tested, so a program
  with a 16-bit stack at `$40FF` reached `;!stk 0` with ten bytes of
  CSE's code at `3.40EE–3.40F7` overwritten (M65Emu; it survived by
  luck).  Now the stub keeps the index in `stub_x` (CSE's base page)
  and the handlers test `SPH` before any `jsr`; `take_break`'s row
  selection is a `jmp`, the `.byte $2C` skip and its I/O-read assert
  gone.  The stub is `0.1FA0–0.1FFF`, the base page has 3 free bytes.
  Docs: userland_contract.md § 4, mem.md, main.md, zp.md, the bounds in
  build_system.md and memory_design.md.  Test: `test_a_break_with_the_
  stack_in_the_program_region_writes_nothing_of_cses`.  Cost: m65
  +14 B (handlers +14, stub +1, `take_break` −1); base page −2.
  Phase V, V10(b).

- [x] (fixed 2026-11-28) **m65: a `MAP`ped alias of a swapped cell
  read and wrote CSE's live cell** (`swap_image` keyed on the lens
  kind, so a program that mapped `$2000–$3FFF` onto `0.0000` saw CSE's
  `IIRQ` at `$2314`, and an edit there went live).  It matches the
  translated address now.  Docs: repl.md *The swapped cells*,
  userland_contract.md § 2 On m65, debugger.md § swap_image.  Test:
  `test_a_mapped_alias_of_a_swapped_cell_reaches_the_copy`.  Cost: m65
  +11 B.  Phase V, V8.

- [x] (fixed 2026-11-28) **m65: after `;!map` / `;!stk 0` the monitor
  read through the aborted capture** — `um_map` held the stub's marker
  as the program's map (`E0 00 53 …`), so `m 8000` showed CSE's
  `3.8000` and `r` `mh:5300` until the next `j`.  The end path seeds
  the premise's bank state (`seed_bank_state` in place of
  `bank_state_swap`, same size).  With it, zp.s's C64-only `$3F–$40`
  hole left the m65 base page (2 bytes freed, 5 below the stub).  Docs:
  userland_contract.md § 4, main.md § cse_brk_handler, debugger.md
  § Cold preview, zp.md.  Cost: 0 B.  Phase V, V7.

- [x] (fixed 2026-11-28) **m65: an NMI-caused `;!stk 0` / `;!map` left
  the STOP cooldown unarmed**, so the RUN/STOP still held opened the
  editor at the prompt (`end_debug_body` zeroed `dbg_reason` before the
  hygiene's `DBG_NMI` test).  The end path arms it itself.  Docs:
  main.md § cse_brk_handler, repl.md § hygiene_after_userland.  Test:
  `test_an_nmi_that_ends_the_session_arms_the_stop_cooldown`.  Cost:
  m65 +3 B.  Phase V, V6.

- [x] (fixed 2026-11-28) **both: a kernel NMI in a break's tail left
  breakpoints patched — in a six-instruction window for good.**
  `handler_finalize` cleared the transition flag before `unpatch_all`
  and the hygiene, so RUN/STOP+RESTORE there refreshed with the
  program's bytes still `$00` at its breakpoints; and `unpatch_all`
  cleared a slot's flag before writing its byte back, so an NMI between
  the two lost the byte (the next `patch_all` saved `$00`).  Now the
  flag clears at the `txs` and the byte is written first.  The m65's
  kernel-mode paths end the stub's hold themselves.  Docs: main.md
  § BRK dispatch, userland_contract.md § 1, breakpoints.md
  § unpatch_all, zp.md, platform_layer.md, mem.md.  Test:
  `TestNmiDuringATransition.test_on_the_breaks_tail`.  Cost: C64 +3 B
  each, m65 +5 B.  Phase V, V5.

- [x] (fixed 2026-11-28) **m65: the break entry had no hold.**  The
  stub's `EOM` ended its `MAP` hold at once, so from there to
  `bank_state_swap`'s end the program's `INMI`, `IIRQ`, map record and
  `$D030` were live under the CSE map: RUN/STOP+RESTORE there hung CSE
  or lost the port and map, RESTORE alone ran a program's NMI handler
  under CSE's map.  Now the hold runs on into the kernel and ends in
  `bank_state_swap` once CSE's state is in place (`_main` and
  `main_loop_top` end the cold and kernel-mode holds), and the NMI the
  hold delivers meets the `$40` transition state, which the m65 now has
  as the c64 does, and is ignored.  Docs: platform_layer.md § User
  transitions *The entry hold*, userland_contract.md § 1 and § 5.4
  (the pre-`MAP` capture as a limit), mem.md, main.md, debugger.md,
  zp.md, glossary.md, design_cse_as_kernel.md.  Tests: the entry sweep
  and the program-owned `INMI` sweep.  Cost: m65 +11 B.  Phase V, V3.

- [x] (fixed 2026-11-28) **c64: a resume ran with interrupts on.**
  `_rtu_body` is reached from `main_loop` with I clear, so an IRQ
  during the zero-page swap ran the program's `$0314` handler; a
  breakpoint in it was a BRK in a transition (`$40`) → `cse_recover`
  on the user's zero page: the KERNAL cold start when the user's `$0F`
  was nonzero, the editor's `buf_base` lost otherwise.  Now `sei` is
  `_rtu_body`'s first instruction; the `rti` loads the program's I.
  Docs: debugger.md § restore_userland_state, userland_contract.md
  § 1, main.md § BRK dispatch.  Test:
  `test_an_irq_during_a_resume_waits_for_the_program`.  Cost: +1 B
  each C64 build.  Phase V, V2.

- [x] (fixed 2026-11-28) **c64: the border's code lay under BASIC
  ROM.**  CODE ran to `$C7D1`, so a program with `$01` = `$37` (the
  stock value) could not break (`save_userland_state` at `$A9BE` read
  as ROM), exit (`brk_stub` `$AA2E`: a runaway) or resume.  Now the
  code that runs with the user's `$01` live is the `BORDER` segment,
  first in the runtime and asserted below `$A000`; `__BORDER_RUN__` is
  the runtime's anchor.  Docs: build_system.md § Main build pipeline,
  userland_contract.md § 5.3, memory_design.md, main.md, debugger.md,
  mem.md, loader.md, gap_buffer.md, editor.md, platform_layer.md,
  testing.md.  Tests: `TestBasicRomBankedIn`,
  `test_c64_border_code_lies_below_basic_rom`.  Cost: 0 B.  Phase V, V1.

- [x] (fixed 2026-11-28) **m65: a kernel NMI before the resume's hold
  left the program's `SYSFLAGS` at the prompt** (the function keys
  expanding BASIC's macros until the next return).  `refresh_body`
  calls `io_cse_keys`.  Test: test_m65_debugger.py
  `test_a_kernel_nmi_gives_cse_its_own_sysflags`.  Cost: m65 +3 B.
  Phase U, U6(c).

- [x] (fixed 2026-11-28) **m65: a step read a mapped vector's bytes
  from the port image.**  `peek_user` tested for the CPU port on the
  translated pointer, so `JMP ($4000)` with block 2 mapped to
  `4.0000` armed the step at `$85FF`.  It now takes the CPU address
  and translates each byte itself.  Test: test_m65_debugger.py
  `test_a_step_over_jmp_indirect_reads_a_mapped_vector_not_the_port`.
  Cost: m65 −3 B.  Phase U, U6(a).

- [x] (fixed 2026-11-28) **m65: a missed `hyppo_get_mapping` went
  undetected.**  With the program's `MAP` covering block 6 the I/O is
  hidden, the stub's knock and trap land in the program's RAM, and the
  break went on with the previous `um_map`: `c` installed a stale map.
  Now the stub leaves a marker the trap must overwrite (block 6's
  mask bit in `um_map + 2`) and `take_break` ends such a break's
  session with `;!map`, the I/O knocked to the VIC-IV personality
  under the CSE map.  The stub moved to `0.1FA1` (3 base-page bytes
  free).  Docs: userland_contract.md § 4, § 5.4; mem.md; main.md;
  platform_layer.md; repl.md; strings.md; zp.md, memory_design.md,
  build_system.md, debugger.md (the bounds); README (`;!map`).  Test:
  test_m65_debugger.py
  `test_a_break_under_a_map_that_hides_the_io_ends_the_session`.
  Cost: m65 +35 B (and −3 for the `stk_warn` inline, every build).

- [x] (fixed 2026-11-28) **m65: `INMI` was not swapped as `IIRQ` is.**
  `bank_state_swap` and `PLAT_TO_USER` swapped `0.0314–0317` only, so
  a program's NMI handler in `$2000–$BFFF` ran CSE's bytes when RESTORE
  was pressed at the prompt.  Now `IIRQ`, `IBRK` and `INMI` are the
  program's while it runs and the cold start's while CSE has the
  machine; `m 0318` shows the program's copy.  Docs:
  userland_contract.md § 2 On m65, § 5.1, § 5.4; platform_layer.md;
  debugger.md; repl.md; main.md; zp.md.  Test: test_m65_debugger.py
  `test_a_programs_irq_and_nmi_vectors_are_swapped_out_while_cse_runs`.
  Cost: m65 +8 B, BSS +2; C64 0.

- [x] (fixed 2026-11-28) **c64: RUN/STOP+RESTORE during a zero-page
  swap corrupted CSE.**  `in_userland` read 0 from a handler's entry
  to `_rtu_body`'s end, so an NMI inside a break's or a resume's swap
  (2 × 128 bytes, ~3.5 ms each way; `t N` does two a step) took
  `cse_refresh` onto a half-swapped zero page: the session lost, the
  next `c` made the user's bytes CSE's.  Now a transition is a third
  state, `$40`: both handlers set it at their userland entry,
  `handler_finalize` clears it, `_rtu_body` sets it at its entry and
  `PLAT_TO_USER` shifts it to `$80` (`asl`) just before the `rti`;
  `cse_nmi_handler` returns from a `$40` NMI as from RESTORE alone,
  and the user presses again (userland_contract.md § 1, § 5.1).  Docs:
  userland_contract.md, main.md, debugger.md, platform_layer.md,
  zp.md, glossary.md, design_cse_as_kernel.md.  Tests:
  test_kernel_transition.py `TestNmiDuringATransition`.  Cost: 6510
  and 6502 +10 B; m65 0.

- [x] (fixed 2026-11-28) **c64: `in_userland` was zero-page `$57`,
  inside the user's `$00–$7F`.**  The handlers read it while the
  program's zero page is live: a program that left `$57` = 0 before a
  BRK was taken for a kernel fault (`cse_recover` ran on the user's
  bytes and hung), and `_rtu_body` wrote `$80` into the program's
  `$57` at every resume.  Now the flag is zp.s's BSS on c64 (m65: the
  base page, unchanged) and zp.md § What the handlers read states the
  rule; `$57` is `ed_cur_col`.  Docs: zp.md, main.md, debugger.md,
  editor.md, memory_design.md, glossary.md.  Test:
  test_kernel_transition.py
  `test_the_users_zero_page_survives_a_break_and_a_resume`.  Cost:
  6510 and 6502 −18 B (U1 +6, `ed_cur_col` −24); m65 0.

- [x] (fixed 2026-11-28) **m65: the monitor showed and edited CSE's
  copy of the swapped cells.**  A CPU address reads "what the
  program's CPU sees" (repl.md § Banks), but at a break `m` showed
  CSE's `$D020`, `$D021`, `$D070`, `$D030`, `$0314–$0317` and
  `$011C–$011F`, an edit there was lost when the resume installed the
  program's copy, and `t` over `JMP ($0314)` stopped at CSE's IRQ
  handler.  S6 and S7 made `$0314` and the display's selection so;
  `$D030` and the map record predated Phase S.  Now `swap_image`
  (debugger.md § swap_image: five runs, the I/O ones under `LENS_IO`,
  the RAM ones under `LENS_RAM`) turns a translated pointer at a
  swapped cell into one at its copy; `lens_peek`, `lens_poke` (a copy
  write past the banks guard) and `peek_user` call it.  Flat addresses
  keep the live cells; `d`, the assembler and `l` / `s` stay live
  (repl.md § Banks, *The swapped cells*).  The lens kinds moved to
  platform.inc.  Docs: repl.md (§ Banks, the commands' table, § User-ZP
  view), debugger.md (§ swap_image, § step_next_pc),
  userland_contract.md § 2 On m65, mem.md.  Tests: test_m65_debugger.py
  `test_the_monitor_reads_the_programs_copy_of_each_swapped_cell`,
  `test_a_step_over_jmp_indirect_takes_the_programs_vector` and
  `test_an_edit_of_a_swapped_cell_is_what_the_program_gets_back`
  (each failed before: the live `$A0`, `$3100`, `m d020` showing
  `0f`).  Cost line: m65 29 707 → 29 824 B (+117; estimate ~115), in
  block 117; BSS and base page 0; C64 unchanged.

- [x] (fixed 2026-11-28) **m65: the break's mapping call preceded the
  VIC-IV knock.**  `stub_brk` (mem.s) asked the Hypervisor for the
  program's map (`$D640` ← `$74`) before `bank_state_swap` knocked the
  I/O back to the VIC-IV personality, and only the MEGA65 personality
  takes the trap: a program that broke in the VIC-II or VIC-III
  personality left `um_map` as it was, so `c` resumed under that map.
  Probed in xmega65 (a program fills `um_map` with `$EE`: it stayed
  after `$D02F` = 0 or `$A5 $96`, the user map in the VIC-IV
  personality).  Now the stub knocks after the premise's port and
  before the trap — the NMI path shares it — and `bank_state_swap`
  no longer does.  The stub's area moved 4 bytes down, `0.1FA8` →
  `0.1FA4` (`$5C`, full), the base page's bound with it.  M65Emu's
  Hypervisor traps only in the MEGA65 personality, as probed.  Docs:
  mem.md § stub_brk / stub_nmi, platform_layer.md § User transitions,
  debugger.md, testing.md § M65Emu and the Tier X paragraph,
  build_system.md, memory_design.md, zp.md, main.md.  Tests:
  test_m65devices.py `test_no_trap_outside_the_mega65_personality`
  (failed before: the trap fired); test_m65_debugger.py
  `test_a_program_in_the_vic_ii_personality_breaks_into_cse`, VIC-II
  and VIC-III (failed before: `um_map` `$EE`); test_m65_break.py
  `test_a_program_in_the_vic_ii_personality_breaks_to_the_prompt`,
  VIC-III and VIC-II (failed before, the same); test_platform_audit's
  free-byte guard follows zp.md, 10 → 6.  Cost line: m65 29 707 B
  unchanged (+10 B in `STUB`, −10 B in `bank_state_swap`, as
  estimated); the base page's free bytes 10 → 6; C64 unchanged.

- [x] (fixed 2026-11-28) **c64: the VIC bank in `$DD00` was never
  reset.**  CSE wrote no `$DD00`, so a program that ran in VIC bank 1–3
  broke into a REPL the VIC did not show (CSE writes `$0400`, the VIC
  showed bank N).  Now the c64 `vic_reset` ends with `lda $DD00` · `ora
  #3` · `sta $DD00`: VIC bank 0, the serial and RS-232 lines in bits
  2–7 kept.  `$DD02` needs no write (a bank bit the program made an
  input reads high through the CIA's pull-up: bank 0 too), so the
  filed "+8 B for `$DD02`" was not spent.  A program resumed with `c`
  runs in bank 0, as it runs in CSE's `$D018` (the c64 contract
  clobbers the VIC registers).  Docs: userland_contract.md
  § Clobbered and § Untouched, screen.md § vic_reset,
  platform_layer.md (the VIC row, `vic_reset`).  Test: test_screen.py
  `test_vic_reset` gains `$DD00` (failed before: `$1A` kept).  The
  VIC's display itself is the VICE checklist's (C64Emu does not draw).
  Cost line: 6510 20 378 → 20 386 B, 6502 20 110 → 20 118 B (+8 each,
  as estimated; blocks 80 and 79); m65 unchanged.

- [x] (fixed 2026-11-27) **m65: `Q` from the D81 started CSE again.**
  `Q` is a Hypervisor reset, and the reset boots the disk in drive 8:
  from the release D81 `autoboot.c65` ran `cse` again within a second
  (seen in xmega65), so the README's "quit, then `DLOAD
  "AUTOBOOT.C65"`" could not be done.  Now `cse_exit_to_basic` leaves a
  quit marker, `$51 $AE` at `0.1EFD–0.1EFE` (bank 0 survives the
  reset), and the stub's new line 5 clears it and ends at READY; the
  loader clears it at every start (operator: "CSE should clear the
  marker on bootup"), so one left by a CSE started some other way does
  not stop a later boot.  Docs: main.md § Exit path, loader.md,
  userland_contract.md § 3, memory_design.md, build_system.md
  (*Distribution*), README.  Tests: test_m65_d81's
  `test_q_from_the_d81_ends_in_basic_65` (failed before: CSE's
  splash), test_loader's `test_m65_loader_clears_the_quit_marker`
  (failed before), the stub's line 5 in test_m65_theme.  Cost line:
  m65 29 506 → 29 519 B (+13: 10 at the quit, 3 in the loader;
  estimate ~10 + the clear); C64 unchanged.

- [x] (fixed 2026-11-27) **m65: `eom` listed where it is refused.**
  The m65 set listed `$EA` as `eom` in every view (D3), but the 6502
  view's assembler refuses `eom` (`;?cpu`): a `d` row of `$EA` at
  `asm_cpu` 0 could not be entered again.  Found by the test-suite
  round's instruction-set sweep, which had assembled that one row by
  its name, `nop`.  The operator's call: the 6502 view lists `nop`, the
  4510 and 45GS02 views keep `eom` (D3 amended).  dev/dasm_tables.py
  names the one opcode the subset view lists apart from its map
  (`DASM_SUBSET_RENAME_OP` / `_MNE`, one, of mode IMP) and adds `NOP`
  to the m65 strings; `dasm_insn` lists it under that name.  Docs:
  dasm.md § Listing name, asm_line.md § Mnemonic word.  Tests:
  test_dasm_m65's row sweep at the 6502 view now assembles every
  listing as listed, and `test_no_peel_below_the_45gs02[0]` expects
  `nop` (both failed before).  Cost line: m65 29 494 → 29 506 B (+12:
  10 B of code, the 2-byte string; estimate ~12 B); C64 unchanged.

- [x] (fixed 2026-11-27) **m65: the boot stub's PALETTE example was a
  syntax error.**  Its REM (and build_system.md) suggested `palette
  color 11,0,5,5,5`; BASIC 65 takes `PALETTE COLOR colour, red, green,
  blue`, four numbers, each channel 0–15 — checked in xmega65:
  `palette color 11,1,2,3` sets `$D10B $D20B $D30B` to 1, 2, 3, the
  five-number form is `?syntax error`.  Now `palette color 11,3,3,3`;
  the README's theme section explains it.

- [x] (2026-11-27, operator) **`//` dropped as a comment, everywhere.**
  "Drop // support everywhere … `;` is the standard in all of assembly
  world."  `//` had worked only where the operand's parser ended at it
  (after an instruction or a directive's arguments), never at a
  statement's start — confusing, and no source relies on it.  Gone
  from `parse_mul` (the `//` stop), `_au_is_end` (with its lookahead
  and the A save it needed), `asm_line`'s zone A, `process_line`'s
  directive end, and the highlighter's comment rule: `//` is now two
  `/` — in an operand an expression error, at a statement's start
  `bad insn`, in the highlighter the rest.  Docs: assembler_syntax.md,
  addr_mode.md, asm_line.md, asm_src.md, expr.md, hilite.md, repl.md,
  optimization.md § 31.  Tests: the `//` cases of test_expr.py,
  test_addr_mode.py, test_asm_line.py, test_asm_src.py and
  test_m65_hilite.py turned into errors and plain `/` (failed before).
  Cost line: 6510 20 409 → 20 376 B, 6502 20 141 → 20 108 B (−33
  each), m65 29 553 → 29 496 B (−57, the highlighter's rule too);
  no estimate was written before the code.  C64 hashes re-recorded.

- [x] (fixed 2026-11-27, operator) **m65: `//` coloured as a comment
  where the assembler does not take it.**  The lexer's comment rule took
  `//` anywhere; the assembler ends an operand at `//` (after an
  instruction or a directive's arguments) but rejects it at the start of
  a statement (`// note`, `main: // note`: `;?N: bad insn`).  The lexer
  now takes `//` as a comment only after the statement's first word;
  assembler_syntax.md says where `//` works (it said so for directives
  only).  Test: test_m65_hilite.py — the model's rule,
  `test_the_model_colours_slashes_as_the_assembler_reads_them`, a
  `// note` source row (failed before).  Cost line: m65 +5 B; no
  estimate was written before the code; C64 PRGs byte-identical.
  The fix's 5 bytes exposed a Tier X race: on ROM 920421, after the
  ESC 5 mode switch, `typed_run` stopped at `main_loop` before the
  KERNAL had handed over the RETURN (its buffer count `$D0` still 1;
  let run on, CSE showed exactly M65Emu's screen).  Fixed in the
  harness: `XMega65.type_key()` runs on until the key is taken
  (testing.md § Tier X, *Input and state*); test_m65_boot.py and
  test_m65_d81.py type through it.

- [x] (fixed 2026-11-27, operator) **The `$` listing wrote its `;`
  lines by hand.**  `list_directory` printed the header's and the
  blocks-free line's `; ` with `puts str_semi_sp`, bypassing
  `log_open` — so on m65 (syntaxhl) those lines missed the info
  lines' colour.  Both now open with `log_open` at `LOG_INFO`; no
  other module writes a `;` line itself (swept: `str_semi_sp` remains
  only for a file line's trailing `; N blocks`).  Test: Tier X
  test_m65_d81.py `test_the_listings_log_lines_take_the_info_colour`
  (failed before).  *Escape:* the logger's contract ("no module
  above Layer 2 reaches sideways for log-type output") had no check
  for hand-written `;` rows.  Cost line: +5 B on every build (the
  blocks-free line's extra call; the header's `log_open` is a `puts`'s
  size); estimate +5, on the mark.

- [x] (fixed 2026-11-27, operator) **m65: DEL deletes into a flat
  address prompt.**  `main_loop`'s DEL found the prompt by a `:` in
  column 4, `AAAA:`'s; a flat prompt (`4.2000:`, after `@ 4.2000` or
  an assembly into a bank) has it in column 6, so DEL from column 7
  took the colon and the address.  The m65 body finds the prompt by its
  shape (hex digits and `.`, then `:` in columns 4–8); the C64 body
  keeps its column-4 test (its prompt is always `AAAA:`).  The sweep
  for other fixed prompt columns found none (`exec_line` reads both
  prefixes; the other `:` tests are register fields and labels).
  Test: test_m65_repl.py `test_del_keeps_a_flat_prompt` (failed
  before).  Cost line: m65 28 390 → 28 424 B (+34, the shape scan); no
  estimate was written before the code (a miss of the method, not of
  the bytes); C64 PRGs byte-identical.  *Escape:* the DEL guard predates flat addresses (slice 3,
  F5b), and their tests drove commands, not the prompt row's keys.

- [x] (fixed 2026-11-26, the sweep's bug round) **C64: the assembler's
  deep-nesting stack use exceeded its stated 160 B ceiling.**  The code
  review's one operator engine (e24eada) holds a pending binary operator
  in 8 hardware-stack bytes, not 5, so the deepest 39-character line
  (`.db 1+1*(1+1*(1*(1*(…`) takes 200 B from SP = `$FF`.  Decided:
  keep the engine — the three bytes are its two return addresses, and
  taking them back means undoing the shared engine's −387 B of code,
  which is workspace — and state the real ceiling: 208 B for the
  deepest line, 200 B of the 256-byte page, no wrap from a fresh SP
  (userland_contract.md § Kernel stack budget, with the break-time
  condition: a user SP above about `$D8`).  No code change.  Test:
  test_asm_src.py `TestKernelStackDepth::test_deepest_line` (the worst
  shape: an operator pending at every level).  *Escape.*  The depth
  test nested plain parentheses, the one shape with no pending
  operator; the review re-measured the break path but not this ceiling
  (A16, pending: stack as a cost axis, a watermark takes the worst
  shape).

- [x] (fixed 2026-11-26, the sweep's bug round) **`.const` took any
  character after the name as the separator.**  `d_const` skipped the
  byte after the name whatever it was, so `.const x+5`, `.const x=5`
  and `.const x;5` defined x = 5 without a word.  Fix: white space
  (`io_is_blank`) must part the name from the value, else `;?N: bad
  val` (assembler_syntax.md § Constants).  +8 B on every build
  (estimate +5: the moved `bcs` to `_bad_val_err` needed a local `jmp`).
  Tests: test_asm_src.py's three separator cases (failed before).
  *Escape.*  The error table tried a missing value and bad names, never
  a missing separator; the grammar's "name expression" had no clause on
  what lies between.

- [x] (fixed 2026-11-26, the sweep's bug round) **RETURN on the
  editor's bottom row left the row above stale.**  `@enter_scroll` ran
  `ed_scroll_up`, which copies the rows up and draws only the new bottom
  row, so the row above kept the whole pre-split line instead of its
  first half (or an empty line at col 0) until the next redraw; the
  buffer was right.  Since the editor's port.  Fix: the row above is
  drawn after the scroll (`ed_render_range`, rows `ED_LAST` − 1 ..
  `ED_LAST`); editor.md's keystroke table states both halves.  +8 B on
  both C64 builds, +9 B m65.  Tests: editor_clip.py
  `return_on_the_bottom_row`, from test_editor.py and
  test_m65_source_editor.py (every mode, col 3 and col 0; the col 3
  cases failed before).  *Escape.*  `editor_seq.py`'s model checks the
  buffer and the view's numbers, not the rows (C6, pending, adds the
  render).

- [x] (fixed 2026-11-26, the sweep's bug round) **C64: `Q` left every
  key repeating in BASIC.**  Cold init sets `KEY_REPEAT` (`$028A`) to
  `$80`; `cse_exit_to_basic` reset `$0291` but not `$028A`, and CINT
  leaves it.  Fix: both back to the KERNAL's 0, as `$0291` already was
  (main.md § Exit path), +3 B on both C64 builds.  Test:
  test_kernel_transition.py `test_Q_gives_basic_its_keyboard_bytes`
  (runs `Q` to CINT's entry; failed before).  *Escape.*  The `Q` tests
  stopped at `cse_exit_to_basic`'s entry and checked `state`; the exit
  obligation (memory_design.md) listed the ZP snapshot, not the page-2
  bytes cold init changes (C7).

- [x] (fixed 2026-11-26, the sweep's bug round) **m65: `esc_armed`
  survived `cse_refresh`.**  ESC, then RUN/STOP+RESTORE, then `4`
  switched to 40 columns instead of typing `4` (filed as latent: on the
  machine the held RUN/STOP may reach `main_loop` as a key first).  Fix:
  `refresh_body` clears it with the other key state (main.md §
  refresh_body), +2 B m65.  Test: test_m65_repl.py
  `test_restore_disarms_esc` (failed before).  *Escape.*  As the
  `.cpu` leak's: the warm starts' reset set was never enumerated (C7).

- [x] (fixed 2026-11-26, the sweep's bug round) **`.cpu` leaked into
  the REPL when an assembly was abandoned.**  `asm_assemble` put the
  caller's CPU back only at its normal end, so RUN/STOP+RESTORE during
  `a` past a `.cpu` line left the source's CPU active: `u` showed it,
  `.` and `d` used its set (against asm_src.md's `.cpu` scope).  Fix:
  asm_src.s keeps the REPL's CPU in `_cpu_save` outside an assembly —
  `asm_set_cpu` sets both (cold init, `u`), `asm_abort` puts it back
  (main.s's `refresh_body`).  +14 B on every build (estimate +14; the
  m65's +14 B was budgeted a commit late, a stale m65 object having hid
  it).  Tests: test_kernel_transition.py
  `TestRestoreKeepsTheReplsCpu` (the mid-assembly case failed before;
  `u`'s choice survives a RESTORE at the prompt), test_m65_repl.py
  `test_restore_mid_assembly_keeps_the_repls_cpu` (both ROMs; failed
  before).  *Escape.*  The `.cpu` scope tests ran assemblies to their
  end; the RESTORE-during-`a` test checked the KERNAL banking, not the
  state the assembly changes (C7's reset table, pending).

- [x] (fixed 2026-11-26, the sweep's bug round) **RUN/STOP+RESTORE
  during disk I/O left the KERNAL's channel and the file open.**
  `cse_refresh` and `cse_recover` called neither `CLRCHN` nor `CLOSE`:
  after RESTORE during `l` of a SEQ file the input channel stayed the
  drive and `main_loop`'s next `GETIN` ran the rest of the file as
  REPL lines (on m65 without a key, `io_kbhit` polling `GETIN`); during
  `s` LFN 2 stayed open and the next `s` failed.  Fix: disk.s's
  `disk_abort` (`CLRCHN`, `CLOSE` 14, 3 on the c64, 2), called by
  main.s's `refresh_body` (disk.md § disk_abort).  +16 B on both C64
  builds, +11 B m65 (estimate ≈ +18; budget raised in its own commit).
  Tests: test_kernel_transition.py `TestRestoreDuringDiskIO` (load and
  save on the C64), test_m65_disk.py
  `test_restore_during_a_seq_load_closes_the_file` (both ROMs); each
  failed before (the file count 1).  *Escape.*  The RESTORE tests
  interrupt computation (`a`, loops, `g`), never a transfer; the warm
  starts' contracts listed what they reset and were silent on the
  KERNAL's channels, so no test asked (the lifecycle matrix, 2026-11-26
  sweep; C7's reset table, pending, closes the class).  The VICE plan's
  G3 stays for the hardware walk.

- [x] (fixed 2026-11-26, the v1.1 code review) **Cold init left
  BASIC's bytes in CSE's C64 zero page.**  `_main` saved `$01–$7F` to
  `COLD_ZP` but cleared only `warm_guard` and `stop_cooldown`; the
  loader zeroes BSS only.  After `RUN`, CHRGET's code at `$73–$8A`
  gave `ed_prompt` = $C9, `fk_chain` = $3A, `ed_quote` = $B0 at the
  first prompt, and `in_userland`, `warm_cont`, `kernal_out` held the
  FP work area's bytes (`$57–$60`) — with a non-zero `kernal_out`
  cold init reached KCODE with the KERNAL in.  The m65 was never
  affected (its loader clears CSE's base page).  Fix: `$02–$7F` = 0
  after the save (main.md § Layer 1, step 2), +4 B on both C64 builds
  (budget raised in its own commit).  Tests: test_kernel_transition.py
  `TestColdInitZeroPage` (a boot with BASIC's bytes planted reaches
  the prompt with a zeroed-RAM boot's ZP; `COLD_ZP` keeps BASIC's).
  *Escape.*  Every C64Emu test boots from zeroed RAM, so no test saw a
  ZP cell's first value; the cells that moved into ZP over time (v1.1:
  `ed_prompt`, `fk_chain`, `ed_quote`, `ed_undo`; the code review:
  main.s's four) each assumed BSS's zero.

- [x] (fixed 2026-11-25, the v1.1 doc review) **An instruction
  operand's quoted `;` cut the line** (`lda #";"` → `exp val`), and a
  quoted `.name` was expanded as a local label (`jmp ".a"` after
  `main:` read `"main.a"`): asm_src.s's `@exp` copy into `_insn_buf`
  knew no quotes.  Directives and the REPL's `.` were fine (they hand
  `asm_line` the whole text).  Fix: the copy keeps a quote state
  (`_as_q`, aliasing `.bas`'s `_eb_end`): inside quotes `;` and `.`
  are characters, and the first character after the opening quote is
  taken whatever it is (`"""` is the quote), as expr.md's character
  literals read them.  +32 B resident on every build (budget
  017a23d).  Tests: test_asm_src.py's three quoted-operand cases,
  test_m65_asm_src.py `test_an_operands_quotes_keep_a_semicolon_and_a_dot`.
  *Escape.*  B7 (`?"A"`, character literals) taught the expression
  evaluator quotes; the source assembler's operand copy predates it
  and its tests had no quoted operand with a `;` or a `.`.

- [x] (fixed 2026-11-21, Escape Analysis) **The editor's cap let a line
  pass the last column, and RIGHT followed it into the next row.**  A
  character typed before a tab pushes the tab to the next stop, the
  line by up to 8 columns at once; the cap compared the width *before*
  the insert (32 spaces before the seeded tab: 40 columns, `>`; m65 72
  → 80).  RIGHT checked only `ed_cur_col < LAST_COL`, so crossing that
  tab landed on col 40, the next screen row.  Siblings: INS (the same
  pre-check), RETURN's split (the new line's tab moved the rest right:
  a 39-column line split at col 1 became 46), the DEL join (the cursor
  at a wider previous line's end).  Fix: `_ins_capped` measures after
  the insert and takes it back (printable, INS, TAB, RETURN's tab);
  RIGHT checks the column after the step; the join clamps the cursor.
  Tests: test_editor.py `TestTheCap` (c64), test_m65_source_editor.py
  (80 × 25, 40 × 25).
  *Escape.*  The contract was right and was never implemented.  From
  `ff01621` (2026-04-12) editor.md said "interactive input (printable
  characters, tabs) is refused when it would push a line past 39
  visual columns" (and since `e1297df`, a tab "whose expansion
  crosses" col 39).  The code always compared the width *before* the
  insert, on a false premise its own comment states (`0433634`: "each
  printable adds exactly one column, so any insert into a full line
  would overflow") — before a tab a printable adds 0 to 8 columns.
  `0433634`'s message accepted that a TAB "may under-refuse" — in the
  message only, never in a doc.  RETURN's cap regressed outright:
  `ff01621` restored the auto-indent truncation, `8e56848` (04-14)
  replaced auto-indent by the one-tab smart indent and dropped it.
  *Test miss:* the April cap tests were Python mirror tests
  (`TabGapBuffer`) encoding the code's pre-check, every row a tab-free
  line (`bytes([CH] * N)`), so "would push" was never exercised;
  `6066d8e` (04-19) moved them to tests/retired/ and `e3c6f4e` (04-27)
  deleted them ("active coverage already lives in
  tests/integration/test_editor.py") — true for the render and scroll
  mirrors, not for the cap: from 04-19 the c64 cap had no test; m65's
  P2 tests typed only at the end of tab-free lines.
  *Contract miss — the decisive step:* `062863e` (2026-11-18, a doc
  pass "interface and behaviour match editor.s") rewrote the keys
  table and § Long lines to the code's mechanism ("refused if the line
  is already 39 columns wide") and dropped the "would push" sentence:
  a doc/code disagreement resolved toward the code, against README §
  Preface, goal 3 ("never the reverse").  From then on doc and code
  agreed and no audit could see the bug.  editor.md now states the
  invariant again, and the measure after the insert.
  *Principles:* four amendments, landed 2026-11-21 (§ Records › CDD
  amendments — landed).
- [x] (fixed 2026-11-21: tests/unit/test_breakpoints_m65.py — the zp + mem + breakpoints bundle on M65Emu, 21 tests; mutations of the count's bank check and del's × 6 caught) **m65 breakpoints at Tier U.**  test_breakpoints.py is c64-only;
  the 6-byte slots, `dbg_bp_del`'s slot × 6, `dbg_bp_count`'s bank
  check, `dbg_step_find` and `step_bp_arm` are covered only at Tier I
  (test_m65_repl.py, test_m65_debugger.py).

- [x] (fixed 2026-11-21: test_name_heap_stops_below_the_repl_screen — 59 names of 39 B fill 3.A700–3.AFFF, the 60th refused with $B000+ untouched) **m65: the name heap's bound.**  test_symtab.py pins only the
  c64's `$EF00`; on m65 `SYM_HEAP_END` is `$B000`, where `REPL_SCREEN`
  begins.  An m65 bundle test that fills the heap and checks `$B000+`.
- [x] (fixed 2026-11-21: measured from `reg_sp` over the break and `r @ m d . ? t b` typed at it — 31 B c64, 32 B m65; TestKernelStackBudget, test_break_path_stays_within_64_bytes) **The 64-byte break-path stack budget is never measured.**
  userland_contract.md § Kernel stack budget says the 64 bytes hold the
  BRK frame, the handler and the REPL commands typed at a break;
  `TestKernelStackDepth` measures only the source assembler from a
  fresh SP (ceilings 80 / 160 B), and repl.s calls the figure
  "conservative-pending-empirical".  A watermark test of `.`, `m`, `d`,
  `t` at a break, from `reg_sp`, on both platforms.
- [x] (fixed 2026-11-21: m65 runs 80 rounds of the 200 dex/bne, ~0.8–1.2 ms at 40 MHz (+7 B); test_io_blip_waits_about_a_millisecond_at_40_mhz) **`io_blip` on the MEGA65 is ~25 µs.**  Its wait is `ldx #200` /
  `dex` / `bne`, about 1000 cycles: ~1 ms on the C64, ~25 µs at 40 MHz
  — likely inaudible (source; not yet listened to).  Decide the m65
  length (cse_io.md § io_blip).

- [x] (fixed 2026-11-21: `STEP_STATE_SIZE` = `_step_state_end − brk_pc` (11 c64, 13 m65), asserted ≤ 128; test_dbg_init_zeroes_the_whole_step_state_block) **`STEP_STATE_SIZE` is 11, the block 12 on m65.**  `step_len`
  (MEGA_SUPPORT) sits inside `brk_pc … _rtu_need_sentinel`, so
  `dbg_init`'s sweep zeroes `step_len` and misses
  `_rtu_need_sentinel` (source; latent — both doors write the flag
  before it is read).  Fix: compute the size from the labels, with an
  assert.
- [x] (fixed 2026-11-21: `run_bank` moved into the step-state block, which `dbg_init` sweeps; test_hw_reinit_after_a_far_start_seeds_the_run_premise) **`run_bank` survives `cse_recover`.**  `dbg_init` falls into
  `seed_bank_state`, which applies the far map whenever `run_bank` ≠ 0,
  and nothing but `start_bank` writes `run_bank`: after a far start,
  `hw_reinit_body` (`cse_recover`) seeds `um_map` = `$E4…` and the
  record with the far map instead of the run premise, so the CPU lens
  shows the far bank (reproduced by calling `hw_reinit_body` after `j
  4.2000`).  Fix: zero `run_bank` in `dbg_init`.
- [x] (fixed 2026-11-21: removed, both builds -4 B) **expr.s: an unreachable compare.**  `@chk_label`'s `cmp #'.' /
  beq @to_label` cannot be reached (`.` is below `$41` and rejected
  first); a `.name` reaches the evaluator already scoped.  Remove it
  (both builds change by 4 bytes).

- [x] (fixed 2026-11-21: the export dropped; the routine is breakpoints.s's own) **breakpoints.s: `dbg_bp_find_flat` is exported, nothing imports
  it** (m65; source).  Drop the export, or the routine if nothing
  calls it inside breakpoints.s either.
- [x] (fixed 2026-11-21: `_vocal_fwd_err` reports on pass 0 only) **`.res` / `.align` with a never-defined symbol report `fwd ref`
  twice.**  On pass 1, rc 5 also goes to `_vocal_fwd_err`, so `.res
  nosuch` counts 2 errors and never says `undef` (prober-reproduced).
- [x] (fixed 2026-11-21: `process_line` checks a directive's line end on pass 1 (`bad val`); an open string is `exp "`) **Directives accept trailing text.**  `emit_data_bytes`,
  `emit_string`, `d_org`, `d_const`, `set_cpu`, `emit_reserve`,
  `emit_align` stop at the first unexpected character and return
  quietly: `.db 1 2` emits `01`, `.org $c000 junk`, `.const k 5 6`, `.cpu
  6502 junk`, `.res 2 3`, an unterminated `.db "ab` — all 0 errors
  (prober-reproduced).  Instruction operands do check the end
  (`_au_check_end`).  Fix: an end-of-statement check, `bad val`.
- [x] (fixed 2026-11-21: `_au_fwd_narrow` sizes a forward reference narrow where the shape is zero-page-only — `(e),y`, BBR/BBS, m65 `(e),z`, `(e,sp),y`, `[e]`; `(e,x)` and the CMOS `(e)` still need the pointer defined above) **A forward zero-page pointer in an indirect form never
  assembles.**  Pass 0 sizes a forward reference wide (`asm_pc`+2), and
  a `sym_fwd` read stays wide on pass 1, so `(e),y`, `(e,x)`, ZPREL's
  byte and (m65) `(e),z`, `[e]`, `(e,sp),y` — forms with no absolute
  variant — are `;?N: bad insn` on both passes: `lda (ptr),y` with
  `.const ptr $fb` below it (prober-reproduced, c64 bundle).  Fix: a
  forward reference in a narrow-only form sizes narrow; until then the
  docs say to define such a pointer above its use.
- [x] (fixed 2026-11-21: `rp_carry` and the `-` borrow wrap the bank word at 12 bits) **Flat walks leave the 28-bit space.**  The `-` borrow and
  `rp_carry` do not wrap at 28 bits: `@ 0.0010` then `- $20` shows
  `fff.fff0:` (`cur_bank` = `$FFFF`); `0fff.fff8:m` gives `0.0008:`
  (`cur_bank` = `$1000`) — addresses `@` itself refuses
  (prober-reproduced).
- [x] (fixed 2026-11-21: a pair past `INSN_MAX` is `;?syntax` and writes nothing; text after the pairs stays ignored by design — a `d` row's disassembly column) **`.`'s hex poke ignores what follows.**  Over bytes that differ,
  every parsed pair is written and trailing text is dropped without a
  check: `. a9 42 ea ea ea ea` writes 5 bytes and drops the 6th (m65,
  prober-reproduced; `INSN_MAX` pairs).
- [x] (fixed 2026-11-21: `parse_ls_args` returns past the command on an expression error or a third word) **`l` / `s` go on after a bad argument.**  `parse_ls_args` drops
  to fewer arguments on an expression error and takes no end-of-input
  check: `s "demo" 1/0` prints `;?expr div0`, then saves the source as
  SEQ; `s "demo2" $1000 $1010 junk` saves and ignores `junk`; m65 `s
  "q" 4.2000` → `;?expr range`, then a SEQ save (prober-reproduced) —
  repl.md: "a bad expression is not an empty one".
- [x] (fixed 2026-11-21: an end-of-input check after `*` and after the slot digit) **`b -N` and `b *` take trailing garbage.**  `@delete_one` /
  `@clear_all` have no end-of-input check: `b -12` deletes slot 1 and
  prints `; bp 1 del`, `b *xyz` clears all (reproduced) — repl.md:
  trailing garbage is `;?syntax`.
- [x] (fixed 2026-11-21: `cmd_disasm` counts `block_size` bytes down and stops on the carry out of `$FFFF`) **`d` at the top of memory lists nothing.**  `cmd_disasm` clamps
  the end to `$FFFF` on overflow, so the byte at `$FFFF` is never
  listed: `4.ffff:d` prints no row and does not advance (reproduced);
  the bank carry happens only when an instruction ends exactly at
  `$10000`.
- [x] (fixed 2026-11-21: `j` / `g` stash the current address, `cmd_jmp` restores it on a cancel or a refusal) **A refused or cancelled `j` still moves the current address.**
  `@h_j` stores `cur_addr` before `cmd_jmp`'s session gate and before
  `start_bank`: `j 4.8000` answers `;?range` and the prompt becomes
  `4.8000:` (m65, reproduced); in a resumable session `j $1234` then N
  leaves `$1234` (c64, prober-reproduced) — repl.md: a cancel changes
  nothing.
- [x] (fixed 2026-11-21: the sum's low word is kept; `m` also parses
  every byte before writing any) **An `m` edit that wraps leaves the current address at 0.**  On a
  carry past `$FFFF` the code sets `cur_addr` to 0, not addr + n:
  `fffc:m 01 … 08` leaves `$0000` (c64), `4.fffc:m …8 bytes` gives
  `5.0000:` (m65; reproduced) — expected `$0004` / `5.0004:`.
- [x] (fixed 2026-11-21: the whole run is checked first, `run_write_ok`) **A CPU-space `m` run into banks 2–3 drops bytes silently.**
  `lens_poke` skips a byte that translates into the ROM banks and says
  nothing: `m dffe 11 22 33 44` wrote `$DFFE–$DFFF`, dropped
  `$E000–$E001`, printed no `;?range` and advanced to `e002:`
  (prober-reproduced).  Fix: refuse the whole run up front.
- [x] (fixed 2026-11-21: `run_write_ok` checks the run's first and last
  byte before any is written) **A flat `m` / `.` run can write into banks 2–3.**  `cur_write_ok`
  checks only the run's first byte, and flat-space pokes go straight to
  memory: `1.fffe:m 11 22 33 44` wrote `33 44` at `2.0000`, and
  `1.fffe:. ea ea ea` wrote `2.0000`, with no `;?range` (reproduced).
  Fix: check the run's last byte too (or every byte), before writing
  any (repl.md § Banks: "before any byte is written").
- [x] (fixed 2026-11-21: `dot_assemble` assembles an instruction
  starting below `$80` into `rp_hexbuf` and writes it through `zp_poke`;
  test_repl.py `TestDotInTheZeroPage`) **`.` at `$00–$7F` writes CSE's live zero page.**  The userland
  contract (§ 3, *Zero page*) says `m` and `.` on `$00–$7F` edit the
  user's image between runs; `m` does (`zp_poke`), but `.`'s mnemonic
  path writes through `asm_out` straight to the live cell: `0010:. nop`
  put `$EA` into CSE's own `$10` (`asm_prof`) and left the user's image
  unchanged (reproduced, 2026-11-21).  Fix: `.` stages into the user's
  image as `m` does (or refuses below `$80`), with a C64Emu test.  m65
  is not affected (CSE's base page is its own).

- [x] (fixed 2026-11-20: the C64 listing streams — OPEN / CHKIN /
  CHRIN, no buffer; test_disk.py checks `$0801–$3FFF` untouched and no
  file left open; the Open ROMs' C64 build loses `$` until
  open-roms#116 / #117 are fixed, § OR1) **`$` can overwrite the source text.**  On the C64 `$` loads the
  directory with KERNAL `LOAD` at `$0801` (`DIR_BUF`; disk.s
  `list_directory`), with no upper bound, while the gap buffer may
  grow down to `BUF_FLOOR` (`$1500` in the 6510 release build: 3.3 K
  above `$0801`).  A full 1541 directory is about 4.6 K, a 1581's up
  to about 9.5 K; once the source is large enough that `buf_base` lies
  below the listing's end (roughly 19–24 K of source), `$` overwrites
  the start of the source text silently.  Derived from the layout
  (2026-11-20), not yet reproduced.  Fix options: refuse the listing
  when it could reach `buf_base`; or read the directory through `OPEN`
  / `CHRIN` with no buffer, which would also end `$` overwriting the
  workspace (README § On the MEGA65, *Disks*).  m65 is not affected:
  its `DIR_BUF` is CSE's own reserve.  (Replaces the Planned › Editor
  item *Gap buffer floor above directory load area*.)

- [x] (fixed 2026-11-20: pass 1 reports the value with `jsr
  _bad_val_err` and lays out its bytes; tests in test_asm_src.py and
  test_m65_asm_src.py) **A refused `.db` / `.dw` value moves the layout.**  On pass 1
  `emit_data_bytes` jumps to `_bad_val_err` before emitting, and the
  error tail returns past the directive, so the value — and every
  value after it on the line — lays out no bytes, while pass 0 counted
  them.  The labels after it then sit lower in pass 1 than pass 0 put
  them, and branches and forward references computed from pass 0
  shift (cascading errors; the assembly has failed already).  The
  `.db` overflow path shows the fix: report, then emit the bytes
  anyway.  On m65 also `.dd`, and F5a/F5b add triggers (`.dw` of
  another bank's value, `.dw $12345`).  Found by the F5 code review
  (2026-11-20).

- [x] (fixed 2026-11-20: `dot_assemble` hands `asm_line` the line
  itself — no pre-evaluation, `asm_pass` = 1; tests in test_repl.py and
  test_m65_repl.py) **`.` refuses `asl a` and never warns of an `a` label.**  The
  REPL's `.` takes the accumulator form only bare: `. asl` assembles
  `$0A`, `. asl a` (`rol a`, `lsr a`, `ror a`; on m65 also `inc a`,
  `dec a`) is `;?syntax` (checked 2026-11-19; `dot_assemble` unchanged
  since).  So RETURN on a `d` row that lists `asl a` fails, and
  README.md § REPL states the limit.  The source assembler takes both
  forms (asm_line.md § ACC mode handling) and, when a label `a`
  exists, warns `;!a shadow`; `.` with a label `a` instead assembles
  the label's address, silently.

  One cause: `dot_assemble` (repl.s) evaluates the operand with
  `expr_eval` before `asm_line` sees it and rebuilds it as a `$xxxx`
  literal, so `mode_parse`'s accumulator path and `_au_warn_shdw`
  never see the bare `a`.  Options: (a) skip the pre-evaluation for a
  bare `a` when the mnemonic has an accumulator mode — a small special
  case; (b) drop the pre-evaluation and let `asm_line` evaluate, as
  the source assembler does — larger, and it closes the other
  asymmetries too.  Done when `. asl a` assembles the accumulator
  opcode on every build, a defined `a` still reaches mnemonics without
  an accumulator mode (`lda a`) and warns where the source assembler
  warns, a `d` row with `asl a` re-executes, and the README's limit
  paragraph is gone.  (Merges two Planned › Assembler items,
  2026-11-20.)

  The same cause, a third symptom (found at slice 3's F1,
  2026-11-20): `*` in `.`'s operand is the *previous* instruction's
  address — `dot_assemble` evaluates the operand before it sets
  `asm_pc` — so `. lda #$01` then `. bne *` at `$3000` assembles
  `d0 fc` (to `$3000`) where the source assembler gives `d0 fe`.
  Both platforms.

- [x] (fixed 2026-11-20: `dot_assemble` hands `asm_line` the line
  itself — no pre-evaluation, `asm_pass` = 1; tests in test_repl.py and
  test_m65_repl.py) **`.` tags its own operand errors by a stale `asm_err_code`.**
  An operand expression error that `dot_assemble`'s pre-evaluation
  finds (before `asm_line`) returns 0 without setting `asm_err_code`,
  so the tag is whatever the last `asm_line` left: `. jmp nosuch` and,
  on m65, `. lda $12345` or `. jmp 5.0000` at `4.2000` print
  `;?syntax`, not `;?expr undef` / `;?expr range` (checked 2026-11-20;
  repl.md § Error tag dispatch stated it).  Same cause as the `asl a`
  entry (the pre-evaluation); the fix removed the pre-evaluation
  rather than tagging it.

- [x] ~~**C64: disk.s wrote `$FD`/`$FE`, which the userland contract
  keeps free.**~~  Fixed 2026-11-20: `DISK_LOCAL_PTR` is zp.s's
  `disk_local_ptr` on c64 too, at `$7A`; test_disk.py checks `$FB–$FE`
  across every load, save and `$`; the C64 PRGs' hashes re-recorded
  (same sizes).  The report:  [userland_contract.md](userland_contract.md) § 2, § 3 and §
  7 promise that CSE never writes the C64's free cells `$FB–$FE`;
  disk.s's private pointer is `DISK_LOCAL_PTR = $FD` (platform.inc;
  `str_setup` stores it on every load and save, PRG or SEQ), outside
  the swapped `$00–$7F`, so a disk command clobbers the user's
  `$FD`/`$FE`.  Found by the P0 quality pass, 2026-11-18; still so
  2026-11-20.  Fix: the C64 takes zp.s's `disk_local_ptr` too, as m65
  does — it lands in CSE's free `$7A–$7B`, inside the swap; both C64
  PRGs change, their size should not.

- [x] ~~**C64: the linker did not bound KDATA.**~~  Fixed 2026-11-20:
  both C64 configs (`c64_cse.cfg.in`, `c64_trial.cfg`) give KDATA
  `size = $03F2`, to `REPL_SCREEN`; test_makefile_guards.py pins it;
  the PRGs byte-identical.  The report:  memory_design.md gives
  KDATA `$F100–$F4F1` (1010 B), with KBSS (the REPL screen save) from
  `$F4F2`, but `src/c64_cse.cfg.in` declares the KDATA area `size =
  $0EFA`, so a KDATA overflow would silently overwrite the KBSS area
  instead of failing the link.  Latent: usage on 2026-11-20 (release
  builds) is 681 B (6510) and 400 B (6502).  Fix: `size = $03F2`, plus
  KBSS in the config so the linker sees both — a config change only,
  the PRGs byte-identical.  Filed 2026-11-16 (slice 1, B4's
  prerequisites).

- [x] ~~**m65: the TAB key did nothing in the editor.**~~  Fixed
  2026-11-20: `io_getc` (m65) returns `$09` as `$A0`;
  test_m65_source_editor.py types the MEGA65's own `$09`, in the
  editor and at the prompt.  The report:  D-P2-7 and the user
  manual (README § On the MEGA65, *Keys*) say TAB is the editor's tab,
  as SHIFT+SPACE.  The MEGA65's TAB reaches `GETIN` as `$09`
  ([platform_layer.md § Terminal](platform_layer.md#terminal),
  `m65_keys.json`), and `ed_handle_key` ignores every code below
  `$20`, so only SHIFT+SPACE (`$A0`) inserts a tab.  Reproduced on
  M65Emu (2026-11-20): in a fresh editor, `$09` then `A` leaves the
  buffer as the smart-indent seed's `$A0` and `A`; `$A0` then `A`
  gives `$A0 $A0 A`.  No test caught it because
  test_m65_source_editor.py types `$A0` as its "TAB".  Fix: take `$09`
  as `$A0` on m65 at the key read, with a test that types the MEGA65's
  own code.

- [x] ~~**disk.s's `@putc_inv` inverts the wrong cell at the last
  column.**~~  Closed 2026-11-19 (P3, step 2) as unreachable: its only
  caller is `list_directory`'s header, a line `fl_buf` truncates to 30
  characters (`cpy #30`), after `"; "` — it ends by column 31, so the
  clamp never holds the cursor there, in 40 columns or 80.  Fixing it
  would cost every build bytes for a path that cannot run.  Reopen if
  `@putc_inv` gets a caller that can reach the last column.

- [x] ~~**BUG** `m` dump line is not re-executable — cursor-up
  + RETURN on a memory-dump row logs `;?syntax`.~~  (v0.1-rc3
  VICE-testing fix, 2026-05-05.)  Cursor-up onto an `m` dump
  line and pressing RETURN logged `;?syntax` instead of
  re-writing the 8 bytes.  The `m` edit path's
  `_require_eoi_or_err` correctly rejected the trailing ASCII
  column as garbage — but the dump format was the problem:
  `emit_mem` separated hex from ASCII with a single space,
  leaving no comment marker.  Fix: swap the space for `;`
  (same width, since the line is already at 39/40 cols).
  `_require_eoi_or_err` recognises `;` as valid EOI, so the
  trailing ASCII column is treated as a comment.

  - **`src/repl.s::emit_mem`** — `lda #' ' / jsr io_putc` →
    `lda #';' / jsr io_putc`.  Single-byte swap; output line
    width unchanged.
  - **`tests/integration/test_repl.py::TestMemoryEdit::test_m_dump_line_is_re_executable`**
    — regression test that feeds the literal dump-line shape
    `m 2f 36 00 00 00 00 00 00;/6......` to exec_line and
    asserts the 8 bytes are written.
  - **`doc/modules/repl.md`** — output-format description
    updated to show the `;` separator and explain the
    re-executability contract.
  - **Cost:** zero source bytes.

- [x] ~~**BUG** Disassembling KERNAL ROM (`$E000-$FFFF`) produces
  only "BRK" / "..." instead of real instructions.~~  (v0.1-rc5
  VICE-testing fix, 2026-05-02.)

  **Symptom.**  `d $E000` (or any address `>= $E000`) shows every
  byte as the BRK opcode (or `...` from filler $FF), regardless of
  what's actually in KERNAL ROM.

  **Root cause.**  `dasm_insn` (`src/dasm.s`) banks KERNAL OUT at
  entry so its internal tables — `mn_modes`, `mode_offset`,
  `dasm_mne_str` — which live in the KDATA segment under KERNAL
  ROM are accessible.  All `lda (_dasm_ptr),y` reads of the user's
  target address therefore see RAM under KERNAL (mostly $00, hence
  BRK), never the actual ROM bytes.

  **Resolution.**  Snapshot 3 max-insn bytes from the user's
  address into a new BSS buffer `_dasm_in` BEFORE banking out,
  using whatever bank state the caller had in force:

  - At the REPL prompt that's KERNAL-in, so `d $E000` snapshots
    real ROM bytes.
  - Inside `asm_assemble` (kernal_out=1 batch) that's KERNAL-out,
    so user RAM under KERNAL is what the user wrote.

  Either way, the user's "current view" of memory is what gets
  disassembled.  `_dasm_ptr` stays pointing at the user's actual
  address (used by branch-target arithmetic in `_compute_branch_target`
  for `bcc $XXXX` / `bne $XXXX` / BBR / BBS); the 8 byte reads of
  opcode/operand inside the decoder switch from
  `lda (_dasm_ptr),y` (zp,y indirect) to `lda _dasm_in,y` (abs,y
  direct).
  - **`src/dasm.s::dasm_insn`** — pre-bank-out snapshot loop +
    new `_dasm_in: .res 3` BSS slot.
  - **`src/dasm.s` decode + format_operand + cc11 paths** — 8
    reads switched to `lda _dasm_in,y`; the branch-offset read
    in `_compute_branch_target` switches but its `adc _dasm_ptr`
    is preserved so target addresses match the user's PC.
  - **`tests/integration/test_dasm_rom.py`** — new file, 7
    tests against real C64 KERNAL ROM (`$E000`, `$FF8A`, `$FFD2`,
    `$FFE4`).  Pre-fix 6 of 7 fail (length=1, mnemonic="BRK");
    post-fix all 7 pass.  Plus a regression-net test pinning
    `RAM disassembly still works` — the fix didn't break the
    non-ROM path.
  - **Cost.**  +16-18 B per production variant (`abs,y` reads
    are 1 byte longer than `zp,y` indirect, ×8 sites).
  - **Discovered via** v0.1-rc5 VICE testing (2026-05-02).

- [x] ~~**BUG** `a+g+NMI(in kernelland)+g` runs straight into a
  phantom brk on the first replay after the "go? y/n"
  prompt.~~  (v0.1-rc4 VICE-testing fix, 2026-05-01, commit
  `5bd916b`.)  Sequence: assemble code with `a`, run with
  `g`, press RESTORE during user code's CHROUT loop (`NMI in
  kernelland` = NMI lands inside the KERNAL ROM region — the
  user's program had called `$FFD2`), then `g` to run again.
  CSE prompts `;!debug` + `go? y/n`; user confirms; CSE
  appears to immediately hit a brk at the program's start
  address, even though no user code actually executed.
  Subsequent `g` commands work normally (one-shot bug).

  **Root cause.**  `main_loop_top`'s warm-cont path
  (`@live` branch, runs after `cse_end_debug` consumes the
  debug session) did `jsr exec_line; jmp main_loop_top`.
  When the replayed `g` set `run_user_pending = MODE_JUMP`,
  the bare `jmp main_loop_top` re-entered at the top —
  where `@check_post_run` interprets `run_user_pending` as
  a "just-returned-from-userland" signal (its dual purpose,
  the same byte serves both pre-dispatch and post-return)
  and falsely runs `post_run_cleanup` against `brk_pc =
  cur_addr`.  User code never ran.  The RETURN-key path in
  `main_loop @not_enter` had the missing dispatch since
  forever; the warm-cont path didn't.

  **Why "only the first time".**  After the phantom
  cleanup, `dbg_reason` is reset; the user's next `g` goes
  through the regular RETURN-key path, which dispatches
  correctly.

  **Resolution.**  `main.s::main_loop_top @live` now
  replicates the @not_enter post-exec dispatch:

  - Clear `run_user_pending` before `jsr exec_line` so the
    post-exec check sees only what THIS cycle's command
    produced.
  - After `jsr exec_line`, read `run_user_pending`; if
    `MODE_JUMP` → `jmp return_to_userland`; if `MODE_RESUME`
    → `jmp restore_userland_state`; else fall through to
    `jmp main_loop_top` (no userland was requested).

  - **`tests/integration/test_kernel_transition.py::TestWarmCont::test_warm_cont_replay_dispatches_userland`**
    — pre-fix fails with `TimeoutError` (idle in
    `main_loop @wait` after the phantom cleanup); post-fix
    passes (PC reaches user code).
  - **`tests/integration/test_kernel_transition.py::TestNmiKernelMode::test_refresh_preserves_run_user_pending`**
    — contract-pin: cse_refresh deliberately preserves
    `run_user_pending` / `dbg_reason` / `step_state`.  Any
    future change to that contract must flip the assertion.

  **Audit follow-ups** (filed in [§ Architecture](#architecture)):
  - "Split `run_user_pending` into pre-dispatch and post-
    return flags" — removes the dual-purpose ambiguity that
    enabled this bug class.
  - "Close the `cse_refresh` micro-race on `run_user_pending`"
    — the only remaining path where rc4-shape false signals
    can manifest (microseconds-window race; not exploitable
    in practice but worth closing alongside the split).

  **Cost:** +18 B per production variant.

- [x] ~~**BUG** RESTORE-during-CHROUT corrupts KERNAL screen-edit
  state.~~  (v0.1-rc1 VICE-testing fix, 2026-04-30, Approach B
  per the analysis below.)  Symptoms (v0.1-rc1 VICE testing,
  2026-04-29):
  1. In the editor: after RESTORE during a tight `$FFD2` (CHROUT)
     loop (NMI fires inside the KERNAL, e.g. PC=$E9D6), the first
     cursor-up / cursor-down keystroke produces no visible
     movement; the second keystroke moves *two* lines.
  2. In the REPL: cursor movements during line editing become
     erratic — the cursor can drift off-screen, line-wrap
     handling misbehaves, characters appear at wrong columns.

  **Root cause (working hypothesis).**  KERNAL CHROUT mid-write
  maintains transient state across several zero-page bytes:
   - `$D5` (LNMX) — current logical-line max column, mid-update
     during line wraps.
   - `$D9–$F1` (line-link table, 25 bytes) — flips $80 ↔ 0 to
     mark logical-line starts; mid-write may have a partial
     update.
   - `$D8` (QTSW) — quote-mode flag, toggled by `"` chars.
   - `$D4` (INSRT) — insert-mode pending count.
   - `$CE` (GDBLN) — char under cursor, used by blink and
     by `^` (CHR$(94)) handling.
   - `$C6` (NDX) — keyboard buffer count; a key typed *during*
     the interrupted CHROUT sits here unconsumed.

  When CSE's NMI handler `cse_nmi_handler` (`src/main.s`
  line 944) is in kernel mode (`in_userland=0`), it `jmp`s
  directly to `cse_refresh`, which calls `reset_screen` →
  `io_sync` (KERNAL PLOT).  PLOT resets `$D1/$D2/$D3/$D6/$F3/$F4`
  but does **not** touch `$D5`, the line-link table, `$D8`,
  `$D4`, `$CE`, or `$C6`.  Subsequent CHROUT / cursor / line-
  editing operations read the stale values and produce wrong
  positions; the buffered key in `$C6` is consumed without
  being routed to the cursor handler in editor mode.

  **Verification path.**  In VICE: monitor-set PC=$E9D6
  (mid-CHROUT), trigger NMI via RESTORE, examine
  `m d5`, `m d9..f1`, `m c6` — confirm transient values
  visibly survive `cse_refresh`.

  **Proposed approaches** (one named alternative each, per
  CDD Method Step 2 — pick before implementing):

  - **A. Defer NMI dispatch in kernel mode.**  Re-introduce a
    `nmi_pending` flag (the Phase-18 swallow-in-kernel model
    eliminated this; reversing).  `cse_nmi_handler` while
    `in_userland=0` sets the flag and RTIs immediately.  Output
    paths (`io_puts`, `log_line`, `log_close`, `cursor_show`,
    `cursor_hide`) check the flag at safe points and dispatch
    `cse_refresh` from there.  Pros: bullet-proof — atomic
    CHROUT semantics restored; no KERNAL-state archaeology
    needed.  Cons: reverses Phase-18 decision; RESTORE response
    is delayed until next safe point; adds polling overhead at
    every output point; needs an audit of every output path.

  - **B. Sanitize KERNAL screen-edit ZP on `cse_refresh`.**
    Extend `reset_screen` (or its caller) to explicitly reset
    `$D5 ← 39`, `$D9-$F1 ← $80` (25 bytes, every row a logical-
    line start), `$D8 ← 0`, `$D4 ← 0`, `$CE ← 0`, `$C6 ← 0`
    before `io_sync`.  Pros: local, surgical, ~30 B; no
    architectural change.  Cons: requires correctly enumerating
    every KERNAL ZP byte CHROUT touches — the list above is a
    best-effort survey and could be incomplete; future KERNAL
    CHROUT changes (none expected on stock C64) wouldn't be
    covered.

  Recommendation: **B for v0.1-rc2**, with A as a follow-up
  candidate if rc2 testing surfaces residual cases B doesn't
  catch.  B's downside (incomplete enumeration) is testable —
  if we list a byte CHROUT touches and don't cover it, the
  symptom remains and we add the byte.

  **Resolution (Approach B, third-landing 2026-05-01).**

  This bug went through three landings before reaching the right
  call site — a worked example for the Phase-25 CDD Log
  amendment "A1 Agent-finding verification principle" (don't
  trust enumeration without a probe).

  - **rc2 attempt 1 (2026-04-30, commit 207a704):** put
    `kernal_screen_reset` inside `reset_screen`.  Regressed
    userland CHROUT positioning during repeated `g` runs —
    cold init and the `x` command also call `reset_screen`,
    neither of which has a mid-CHROUT KERNAL state to recover
    from.  Wiping LDTB1 / `$D5` on those paths left KERNAL's
    line-link view disagreeing with the displayed content.
  - **rc2 attempt 2 (2026-04-30, commit f53f2f7):** narrowed
    to `refresh_body` (cse_refresh / kernel-mode NMI dispatch).
    No regression but cursor still janky — symptom unchanged.
    The fix wasn't actually running on the bug's path.
  - **rc3 attempt 3 (2026-05-01, this entry):** root-caused via
    py65 probe.  CSE's own screen output (`io_putc`) writes
    screen RAM directly and bypasses KERNAL CHROUT entirely,
    so kernel-mode NMI cannot corrupt KERNAL ZP.  The rc1
    scenario is *userland* NMI: user's program calls `$FFD2`
    in a loop, RESTORE fires NMI inside KERNAL at `$E9D6`,
    dispatch goes through `cse_nmi_handler @userland_nmi →
    save_userland_state → handler_finalize →
    hygiene_after_userland → main_loop_top` — never through
    cse_refresh.  Mechanism witness via
    `tests/integration/test_screen.py::TestPlotAgainstCorruptLdtb1`:
    PLOT(10, 5) with corrupt LDTB1 lands on row 9 col 45
    instead of row 10 col 5, reproducible in py65 against the
    real C64 KERNAL ROM.
  - **`src/screen.s::kernal_screen_reset`** — exported helper
    that resets `$C6/$D4/$D5/$D8/$CE` to post-init values and
    rewrites the 25-byte line-link table at `$D9-$F1` to all
    `$80`.  PLOT-set bytes (`$D1/$D2/$D3/$D6/$F3/$F4`)
    deliberately untouched — the following `io_sync` sets them.
  - **`src/repl.s::hygiene_after_userland`** — calls `jsr
    kernal_screen_reset` immediately before its tail-call to
    `io_sync`.  Replaces the prior manual `lda #0; sta $C6`
    drain (kernal_screen_reset clears $C6 anyway).
  - **`src/main.s::refresh_body`** — restored to the pre-rc2
    shape (no kernal_screen_reset call).  Kernel-mode NMI
    cannot have mid-CHROUT KERNAL state to recover from
    because CSE bypasses KERNAL CHROUT for screen output.
  - **`src/screen.s::reset_screen`** — unchanged from rc1; a
    regression-net test pins this.
  - **`dev/repl_test_stub.s::kernal_screen_reset`** — no-op
    stub so the repl test bundle links (real-screen-ZP
    contracts are pinned in test_screen.py against the real
    screen.o, not the bundle).
  - **`tests/integration/test_screen.py::TestKernalScreenReset`**
    — 7 contract tests on the helper itself.
  - **`tests/integration/test_screen.py::TestPlotAgainstCorruptLdtb1`**
    — 3 mechanism-witness tests demonstrating the rc1 jank
    (PLOT lands wrong with corrupt LDTB1) and the defence
    (kernal_screen_reset before PLOT recovers).
  - **`dev/probe_chrout_zp.py`** + **`dev/probe_plot_with_corrupt_ldtb1.py`**
    — investigation scripts that produced the root-cause
    diagnosis.  Kept as future reference for similar
    "enumeration vs probe" debugging.
  - **`doc/modules/screen.md`** — `kernal_screen_reset`
    section rewritten with the user-NMI scenario, the
    mechanism witness pointer, and the historical detour
    (three landings before it landed right).
  - **Cost:** +27 B per production variant (rc2 size unchanged
    — moving the call site preserves byte count, the
    optimisation in commit 44754fd already shaved 4 raw B).
  - **Generalisation candidate:** see [§ Architecture](#architecture)
    for the C-split TODO that promotes the pattern from a fixed
    enumeration into a buffered swap (covers any KERNAL byte in
    the `$C0-$FF` zone, not just the enumerated ones).

- [x] ~~**BUG** Expression parser: symbols cannot start with a
  capital (SHIFTed) letter.~~  (v0.1-rc1 VICE-testing fix,
  2026-04-29.)  In `src/expr.s::parse_factor::@chk_label`, the
  first-character classifier tested only `$41-$5A` (unshifted
  PETSCII letters) and rejected anything outside that range.
  The continuation loop `@lscan` already folded shifted-uppercase
  `$C1-$DA → $41-$5A` in-place, but the entry check did not — so
  a symbol whose first byte was a SHIFT+letter on the C64
  keyboard (`$C1-$DA`) failed with `;?<line>: expected` before the
  fold ever ran.  Affected every consumer of `expr_eval`: the
  source assembler operand parser, the `.` REPL command, `.const`
  values, `.org`, `.dw` / `.db` lists, etc.  Label *definitions*
  were unaffected (asm_src calls `fold_block` before
  `define_label`).  Found during VICE user-testing of v0.1-rc1.
  - **`src/expr.s::parse_factor::@chk_label`** — fold inserted
    before the `$41-$5A` range check, mirroring `@lscan`'s
    in-place fold pattern (sta back so `sym_lookup` sees the
    folded byte).
  - **Tests** — 5 new POSITIVE entries in
    `tests/unit/test_expr.py` exercising uppercase / mixed-case
    first chars (`START`, `Start`, `TOP`, `PORT+1`, `<PORT`) —
    `_petscii()` already encoded `A-Z → $C1-$DA`, so the test
    inputs map straight onto the failing path.  Pre-fix all 5
    failed with `rc=ERR_EXPECTED`; post-fix all 5 pass.
  - **Cost:** +15 B per production variant for the inline fold
    (6510 21159→21174, 6502 20717→20732, cmos 21613→21628).

- [x] ~~**BUG** Source assembler: `;<line>: truncated` warning
  never fires.~~  (Phase 25 fix.)  In `asm_src.s::do_pass`,
  `txa` clobbered the length returned by `ed_read_line` (A=lo,
  X=hi=0 for non-EOF) before the saved-for-truncation `pha`.
  The subsequent `cmp #39` always saw 0, so `bne @no_trunc`
  always took and the truncation log line was dead code.  Lines
  ≥39 chars were silently truncated.  Found during the
  optimization-round pha/pla audit 2026-04-28.
  - **`src/asm_src.s::do_pass`** — `pha` now precedes `txa` so
    the length is saved before A is clobbered with the sign byte;
    EOF takes a new `@done_pop` trampoline that pulls and falls
    into `@done`.
  - **`dev/asm_src_test_stub.s`** — log_open stub now increments
    `_warn_witness` on `LOG_WARN` calls (only path that triggers
    inside asm_src is the truncation warning), giving tests a
    counter.
  - **Tests** — `TestTruncationWarning` (3 cases) in
    `tests/unit/test_asm_src.py`: 38-char line emits 0 warnings,
    39-char line emits 1, two 39-char lines emit 2.  Pre-fix all
    three would have asserted 0 (regression net for the silent-
    drop bug).
  - **Cost:** +1 B per production variant (the new `pla` at
    `@done_pop`).
  - **Test suite:** 3112 passed / 18 skipped.

- [x] ~~**★ HIGH — Cold-init silently faults and recovers on CMOS;
  6510 build is fully broken in test path.**~~  **Closed
  2026-04-27, Phase 24.**  Fixed by:

  - **F1** (commit d9cac91 — *Phase 24 F1: order sym_clear before
    ed_ensure_init in cold init*).  Reorders `_main` cold-init
    so `sym_clear` precedes `ed_ensure_init`.  `_st_heap` is
    valid by the time `gb_init`'s tail-call to `update_workend`
    fires; `heap_copy_name` writes to SYM_HEAP ($E600) rather
    than $0000-$0007; the `$01` corruption + BASIC-shadow BRK
    chain is gone.
  - **F2** (this commit — *Phase 24 F2: …*).  Removes
    `gb_init`'s `jmp update_workend` tail-call (gb_init becomes
    a pure leaf with no symbol-table contact); lifts the
    workend publication to `editor.s::ed_init` as an explicit
    `jmp update_workend` tail-call.  Eliminates the layering
    inversion (gap buffer reaching into the symbol table) that
    let the bug exist.

  Net code delta: gap_buffer.s -2 B (jmp→rts), editor.s +3 B
  (added jmp), main.s ±0 B (reorder).  Total +1 B.

  Tier I tests pinning the new contract (testing.md
  Principle 16, *Cold-init terminal-state assertion*) added
  in `test_kernel_transition.py::TestColdInitTerminalState`:
  no-BRK/no-recover, workstart/workend resolvable, $0000-$0007
  uncorrupted, free-ZP `$FF` fill, free-workspace `$00` fill.
  Tier U test pinning F2's leaf contract added in
  `test_gap_buffer.py::TestGbInitLeaf`.

  Verification: full suite 3057 passed / 18 skipped; the 17
  previously-fragile tests now stable green.  6510 build no
  longer enters the BASIC ROM shadow during cold init (the
  fault chain is gone in all variants because the corruption
  itself is gone).  Multi-CPU integration-test parity is
  tracked separately under § Architecture as a follow-up.

  Original symptom + RCA preserved below for the audit trail.

  ### Original RCA (pre-fix)

  #### Symptom

  After `_cold_init_to_prompt(emu)` runs against the production
  CMOS PRG via the integration-test harness, `$01` reads `$36`
  and tests pass.  Pretty-printed banking looks normal.  But the
  intended `_main` flow has not actually completed — control has
  jumped through a kernel-fault recovery path and arrived at
  `main_loop_top` via an entirely different route than `_main`'s
  source code suggests.

  The 17-test fragility under `_cold_init_to_prompt` (previously
  attributed to a py65 step-engine edge case) is in fact this
  bug: the fault chain is layout-dependent because the byte
  patterns in BASIC ROM determine whether the BRK fires cleanly,
  whether `cse_brk_handler` reaches `cse_recover` cleanly, and
  whether `cse_recover`'s subsequent path stays out of the
  shadow.  Real silicon and VICE were never tested against this
  flow because both auto-bank correctly via the `$01` write CSE
  *thinks* it's making — but on emulator + py65 the wild ride
  through BASIC ROM bytes is observable.

  #### Reproduction

  Three probes against `build/debug/cmos/cse-cmos.prg`:

  **Probe 1** — `_cold_init_to_prompt`, then read `$01`:
  ```
  After cold-init: PC=$7C94 (main_loop_top) $01=$36
  ```
  Looks normal.

  **Probe 2** — same, hooking every write to `$01`:
  ```
  [0] save_zp+0xf            $36 →  $36
  [1] kernal_bank_out+0x9    $36 →  $34
  [2] heap_copy_name+0xd     $34 → ★$4F   ← corruption
  [3] kernal_bank_in+0x9     $4F →  $47   ← LORAM=1, BASIC banked IN
  [4] hw_reinit_body+0x3     $47 → ★$36   ← fault recovery resets $01
  ```

  **Probe 3** — same, watching for CPU entries to fault paths:
  ```
  cyc=1137  $A4F4   BRK at define_ws_syms+0x1
  cyc=1148  $7EBD   enter cse_brk_handler  in_userland=0 → fault
  cyc=1151  $7F8C   enter cse_recover
  cyc=1157  $7FC3   enter hw_reinit_body
  cyc=6464  $7C94   REACHED main_loop_top
  ```

  #### Full chain

  1. **Order bug in `main.s` cold-init.**  Line 224 calls
     `ed_ensure_init` before line 227 calls `sym_clear`.
     `ed_ensure_init` → `gb_init` → `update_workend` →
     `sym_define` → `heap_copy_name`.  `heap_copy_name` reads
     `_st_heap` (zp `$3D-$3E`) which is BSS-zero ($0000) at this
     point — `sym_clear` hasn't run.  The inner copy loop
     `sta (_st_heap),y` writes the source name `"workend\0"`
     across `$0000-$0007`.

  2. **DDR + CPU-port corruption.**  `$0000` (DDR) gets the first
     name byte ($57 = `'W'` screen-code).  `$0001` (CPU port latch)
     gets the second ($4F = `'O'`).  After the next
     `kernal_bank_in` ORs bit 1 in, the latch is `$47`: LORAM=1
     (BASIC banked IN), HIRAM=1, CHAREN=1, plus stray bit 6.

  3. **`define_ws_syms` falls in the BASIC shadow.**  At
     `main.s:228` the next instruction is `jsr define_ws_syms`.
     `define_ws_syms` lives at `$A4F3` (CMOS) — inside `$A000-$BFFF`.
     With LORAM=1 the CPU fetches BASIC ROM at `$A4F3`, not the
     real `define_ws_syms`.  BASIC ROM byte at offset `$04F3` is
     a one-byte instruction; PC advances to `$A4F4`; BASIC ROM
     byte at offset `$04F4` is `$00` → BRK fires.

  4. **Kernel-mode BRK trap.**  `cse_brk_handler` reads
     `in_userland`, finds it `0`, takes the kernel-fault branch:
     `jmp cse_recover`.

  5. **Fault recovery as accidental cold-init.**  `cse_recover`
     resets SP to `$FF`, calls `hw_reinit_body` (which writes
     `$36` to `$01` — fixing the banking — then runs
     `setup_interrupts`, `dbg_init`, `reset_globals`, `io_init`,
     `theme_init`, `restore_colors`, `set_charset`), then
     `end_debug_body`, then `refresh_body`, then
     `jmp main_loop_top`.

  #### What this means

  **`main.s` cold-init never reaches lines 227+ on CMOS.**  The
  intended cold-init flow from `sym_clear` onward (sym_clear,
  define_ws_syms, CPU-mode default, free-ZP fill, free-workspace
  fill, the splash sequence, the first userland transition,
  global state init) is dead code in practice.  The production
  CMOS build always cold-boots through the recovery path.

  **6510 build is broken differently.**  Probe against
  `build/debug/6510/cse.prg` shows the same corruption (writes
  [0]–[3] identical) but no write [4] — `hw_reinit_body` never
  fires because the BASIC ROM bytes at 6510's `define_ws_syms`
  address don't produce a clean BRK.  `$01` stays at `$47`.
  `dbg_bp_clear` (`$A226`) and `return_to_userland` (`$A333`) are
  in the shadow and unreachable; the CPU times out wandering
  through BASIC ROM.  Integration tests don't exercise the 6510
  PRG so this is currently invisible.

  **Test suite is only green because** the integration tests
  use only the CMOS PRG, and CMOS happens to fault in a way
  that recovers cleanly.  Layout shifts that change BASIC ROM
  byte patterns at the affected addresses can:
  - move the fault from the clean `BRK at $A4F4` to a different
    address, possibly one where recovery doesn't reach
    `main_loop_top`;
  - cause the recovery path to itself land in the shadow at a
    bad byte;
  - mask the fault entirely (BASIC ROM byte happens to be a
    benign instruction sequence that returns to RAM).

  This is exactly the "fluctuates pass/fail at $B5xx / $7Dxx"
  symptom the C1 entry described — but it's the *production*
  cold-init that's fragile, not the harness.

  #### Fix candidates

  - **F1 — Reorder cold-init.**  Swap `main.s:224` and `:227`:
    `sym_clear` before `ed_ensure_init`.  Prevents the heap
    corruption, prevents the BRK, prevents the silent recovery.
    One-line change.  Low-risk if the rest of cold-init is sound.

  - **F2 — Decouple `gb_init` from the symbol table.**  Remove
    the `jmp update_workend` tail call from `gap_buffer.s::gb_init`.
    Make `update_workend` an explicit call at every cold-init /
    `ed_new` / disk-load site.  Cleaner separation of concerns.
    Subsumes the F1 fix.  More call-site churn.

  - **F3 — Defend `heap_copy_name`.**  If `_st_heap < SYM_HEAP`,
    refuse to write or fall through to `sec; rts`.  Mask only;
    doesn't fix the upstream ordering issue.  Useful as a
    belt-and-braces against future regressions.

  #### Phased landing plan

  Per session CDD Method.  Each phase has an explicit gate.

  **Phase 0 — Read past `main.s:266`.**  Tabulate everything
  `_main` does between line 227 (`sym_clear`) and the final
  `jmp main_loop_top`.  Tabulate everything `cse_recover` does
  between its entry and its `jmp main_loop_top`.  Diff the two.
  The diff is the body of state changes that **today never
  occur on CMOS cold-init**.  Outcome: a delta table that
  predicts what F1 will newly observe.

  **Phase 1 — Predict latent issues from the delta.**  For each
  delta entry, decide: (a) does it matter?  (b) does any test
  assert it post-cold-init?  Likely candidates for surprise:
  - free-ZP fill with `$FF` (lines 237–244)
  - free-workspace fill with `$00` (lines 246–259)
  - the splash + first-userland-transition pair (after line
    266, unread)
  - the symbol table actually getting a real `workstart` /
    `workend` instead of corrupted `$0000` ZP pointers

  **Phase 2 — Apply F1.**  One-line swap.  Run the full test
  suite.  Triage any new failures: they're the latent issues
  Phase 1 predicted (or didn't).

  **Phase 3 — Decide F2.**  After F1 is green, evaluate whether
  `gb_init`'s tail call to `update_workend` should be removed.
  `gb_init` is called from at least three places (`ed_init`,
  `ed_ensure_init`, and possibly disk-load); each needs an
  explicit `update_workend` if F2 lands.

  **Phase 4 — Escape Analysis pass.**  This bug class —
  *layout-dependent silent fault during cold-init recovers
  transparently and the test suite reads recovery state as if
  it were intended behaviour* — escaped because:
  (a) tests don't compare cold-init paths against expected
      sequences;
  (b) `cse_recover` is too willing to act as a cold-init
      fallback (it runs the full hw_reinit + soft-reset
      sequence, which is everything cold-init needs);
  (c) the test suite runs only CMOS, so the 6510 break is
      invisible.

  Candidate principles to amend (testing.md / README.md):
  - **Cold-init terminal-state assertion.**  `_main` must
    reach `main_loop_top` without `cse_brk_handler` or
    `cse_recover` ever being entered.  Asserted by a Tier I
    test that hooks both entry points and fails if either
    fires during cold-init.
  - **Sequence-prerequisite declaration.**  Modules whose
    entry points depend on prior init (e.g. `gb_init` requires
    sym table to be initialised because of its tail call) must
    declare the prerequisite in their module doc and assert it
    in tests if any caller could violate it.
  - **Multi-CPU integration-test parity.**  At least one
    integration test should run against each production PRG
    variant (6502/6510/cmos), not just CMOS.  Otherwise CPU-
    specific cold-init breakage is invisible.

  #### Latent issues F1 may surface

  After F1 lands, anything `_main` 227+ does that `cse_recover`
  doesn't may newly become observable.  Known differences:

  | Step | What `_main` does (line) | Done by `cse_recover`? |
  |------|--------------------------|------------------------|
  | `sym_clear` (227) | clears 256 hash slots, resets `_st_heap` | **No** |
  | `define_ws_syms` (228) | defines `workstart`/`workend` | **No** |
  | `sta asm_cpu` (234) | sets default CPU mode | maybe via `reset_globals` — verify |
  | free-ZP fill `$FF` (237–244) | scratch sentinel | **No** |
  | free-workspace fill `$00` (246–259) | clears user RAM | **No** |
  | `io_init`, `theme_init` (262–263) | I/O + theme | **Yes** (in `hw_reinit_body`) |
  | `reset_screen`, `set_charset` (264–265) | screen + charset | **Yes** (in `hw_reinit_body`) |
  | rest (266+) | unread; tabulate in Phase 0 | ? |

  #### Investigation artifacts

  Probes used during the 2026-04-25 RCA (now removed but
  reproducible):

  - `_rca_probe.py` — confirm `$01=$47` after cold-init, trace
    8 instructions from `return_to_userland`.
  - `_rca_probe2.py` — hook every `$01` write during cold-init,
    log the call site.
  - `_rca_probe3.py` — capture `_st_heap` at the moment of the
    offending `sta (_st_heap),y`.
  - `_rca_probe4.py` — log every write to `$3D`/`$3E` during
    cold-init (proves `sym_clear` runs *after* the corruption).
  - `_rca_callchain.py` — watch every CPU step for entries to
    `cse_brk_handler`, `cse_recover`, `hw_reinit_body`; dump
    BRK frame to identify origin.

- [x] ~~Disable C64 SHIFT+C= mode switch on CSE init~~ (fixed: main.s)

- [x] ~~`i` command output shows stale memory map~~ (fixed: repl.s
  tail table now shows sym $E000-$EEFF, cse $EF00-$F8D9 banked,
  rom $F8DA-$FFFF instead of single rom $E000-$FFFF)

- [x] ~~`.const FOO` then `sta FOO` not found~~ (fixed: expr.s label
  scanner now folds $C1-$DA → $41-$5A in-place; shifted uppercase
  letters from the lowercase/uppercase charset are accepted)

- [x] ~~Uppercase REPL commands parsed as lowercase.~~  (fixed:
  `scr_to_pet` now maps screen code $40–$5F → PETSCII $C0–$DF.
  Latent bug from Phase 6 — `read_line`'s screen→PETSCII
  conversion always collapsed uppercase into the lowercase
  range.  Dispatch table entries $C2/$C3/$D1 were unreachable.
  Phase 17)

- [x] ~~INS in REPL: overwrites char under cursor~~ (fixed: main.s
  INS shift loop had off-by-one — `beq` exited before copying the
  char at cursor position; removed the early exit)

- [x] ~~`?` calculator wrong decimal for >= $2000~~ (fixed: repl.s
  `put_dec5_sp` replaced with `io_putdec` delegation; `utoa_sub`
  rewritten with pha/pla pattern from io_putdec)

- [x] ~~`a` save line writes filename "oup"~~ (fixed: asm_src.s
  seg_print_save now checks for `,s` suffix before poking; if no
  suffix, appends `,p` instead of overwriting last char)

- [x] ~~`l "out,p" $2000` doesn't load to $2000~~ (fixed: disk.s
  SETLFS secondary address was inverted — SA=0 means use X/Y addr,
  SA=1 means use PRG header addr; code had them backwards)

- [x] ~~RUN/STOP debounce~~ (already debounced: `@deb_wait` polls
  $91 until key released, then drains keyboard buffer)

- [x] ~~`.` and `m` show CSE ZP instead of user ZP after j/debugger
  context.~~  (Phase 19 — fixed: unified user-ZP redirect for
  both read and write across `m` and `.` via `zp_stage_prep` /
  `zp_poke` helpers in repl.s.  See [repl.md § User-ZP view](modules/repl.md#user-zp-view).
  Inline mnemonic assembly into ZP during a break remains
  unredirected by design — the hex-poke form handles the real
  use case.)

- [x] ~~**CRITICAL**: save writes wrong memory region~~ (fixed:
  disk.s had a local `_io_tmp = $FB` shadowing the canonical
  symbol in zp.s at `$2D`.  Commit `278a2f6` changed repl.s's
  `sta $FB` → `sta _io_tmp` which resolved to `$2D`, but
  disk.s still read from `$FB`.  Fix: removed the local
  define; disk.s now imports `_io_tmp` from zp.s.  Phase 17.)

- [x] ~~One too many newline before floppy status~~ (fixed:
  disk_done's `log_close` was redundant — callers (prg_line,
  log_err) already close their line with a newline.  Phase 17.)

- [x] ~~l/s accumulates `,p,p,p...` in cur_filename~~ (fixed
  twice in Phase 17.  First pass: `seg_print_save` recognised an
  existing `,p` suffix.  Final fix: the project-name refactor —
  `cur_project_name` stores a clean stem (no suffix, no trailing
  dot), so accumulation is impossible at the source.  See the
  "Refactor internal default filename" item below.)

- [x] ~~`r` command flags decode: the dash becomes a strange char~~
  (fixed: added `cmp #'a'; bcc @fp` before the `and #$DF` so
  non-alphabetic chars like `-` pass through unchanged.  The
  dash now displays as `-` regardless of P-bit state.  The
  deeper convention/flip bug is tracked separately.  Phase 17.)

- [x] ~~`r` command flags handling inverted/broken~~ (fixed:
  display now `cmp #'a'; bcc; ora #$80` for alphabetic letters
  only (lowercase → canonical uppercase $C0-$DF); parser now
  sets bit=1 only when typed char is uppercase ($80 bit set
  after scr_to_pet fold).  Lowercase → bit=0, dash or missing
  → bit=0.  Input is position-based: each slot checks only its
  own flag letter.  Userland update works automatically via
  `@tramp` in dbg_enter which reads reg_a/x/y/p at JSR-to-
  user-code time.  Phase 17.)

- [x] ~~NIT: `.bas` stub lacks a space after `REM`~~ (fixed:
  asm_src's emit_bas now emits a space byte between the REM
  token and the string text.  Stub length adjusted +1.  Phase 17.)

- [x] ~~NIT: unsaved-changes prompt appears twice~~ (fixed:
  merged `check_unsaved` and per-command prompts into a shared
  `confirm_action` helper.  `k`, `q` show `"; del src? y/n"` /
  `"; quit? y/n"` when clean, `";!unsaved. del src? y/n"` /
  `";!unsaved. quit? y/n"` when dirty.  LOG_WARN level when
  dirty, LOG_INFO when clean.  Phase 17.)

- [x] ~~`s:name` overwrite~~ (fixed: PRG save now uses OPEN+CHKOUT+
  CHROUT+CLOSE like SEQ save, with `"@:<name>,p,w"` constructed
  via the shared `build_open_str` helper.  Both paths now have
  symmetric KERNAL call structure and consistent overwrite
  semantics.  PRG payload writes a 2-byte load-address header
  then the bytes.  `build_open_str` generalised to take type
  ('s' or 'p') in X in addition to mode in A.  Phase 17.)

- [x] ~~Debugger: stepping into a subroutine then `c` (continue)
  cannot return through the original JSR's pushed return address.~~
  (fixed via the Phase 18 shared-stack model: user and kernel share
  the hardware stack; kernel never writes below user's SP, so JSR
  return addresses pushed during stepping stay intact across
  break/resume cycles.  The old two-image swap design was
  superseded before implementation.  See
  [memory_design.md § Stack contract](memory_design.md#stack-contract).)

- [x] ~~Assembler: `bne <nonexisting>` reports "bad insn"~~ (fixed:
  `asm_expr_error` entry point sets `asm_expr_err=1`; `.` command
  and source assembler now print `expr_error_str` detail e.g. "undef")

- [x] ~~**TDD Maintenance finding** (Principle 13 sweep 2026-04-20):
  `editor.ed_read_line` has no position-pinning witness.~~  (resolved
  via option b: four new test methods in
  `tests/integration/test_editor.py::TestEdReadLine` pin read_ptr
  advancement — exact-delta for CR-terminated lines, empty-line
  edge case, no-CR-last-line scan-to-EOF behaviour, and post-EOF
  idempotency.  The contract in editor.md was also tightened:
  the earlier "at EOF returns without advance" phrasing was
  imprecise — the *first* EOF call may advance (to cross the gap
  and reach BUF_END); what callers rely on is that subsequent EOF
  calls are idempotent.  Closes L4 TDD parity with L0–L3.)

- [x] ~~**BUG** (class-wide, Escape Analysis 2026-04-20): REPL commands
  that take a single expression silently accept trailing garbage.~~
  (resolved: extracted `_require_eoi_or_err` helper in repl.s and
  applied to `@` (seek), `B` (block size), `C` (color), and `j`
  (jump) — all now reject trailing non-whitespace/non-comment
  content as `;?syntax`.  Tests parametrised in test_repl.py across
  TestAddressCommands / TestBlockSize / TestColorCommand /
  TestCalculator.  repl.md § Single-expression command contract
  updated to list all five commands (`?` `@` `B` `C` `j`) as
  covered.  Remaining: `+` and `-` share the class but are
  complicated by their `expr_or_blocksize` fallback — tracked as a
  follow-up below.)

- [x] ~~**Escape Analysis follow-up** (Principle 11 class closure):
  apply the `_require_eoi_or_err` pattern to `+` and `-`.~~
  (resolved: commit 805ece5 added an unconditional EOI check after
  `expr_or_blocksize` in both `@h_plus` and `@h_minus`.  The double-
  error concern in the original entry turns out to be narrower than
  feared — `try_expr` advances `rp_ptr` past the expression even on
  error, so the EOI check on `+ undefsym\0` sees NUL at rp_ptr and
  passes silently (one error only).  Double-error only fires on
  `+ undefsym GARBAGE` where there's actual trailing content after
  the bad expression — acceptable: the user typed two distinct
  errors and gets one complaint per.  The same migration also
  covered `t`/`o` (via `try_expr_or_err` wrapper — see § 37 of
  optimization.md), `b ADDR`, `m` (both @dump and @ed_done),
  and `d`.  Full Principle 11 class closure on single-expression
  commands.)

- [x] ~~**BUG** Disk: `l "foo` (filename with missing closing quote)
  errs `;?expr undef` but loads the file anyway.~~  (Phase 25 fix.)
  Root cause: `parse_filename` (repl.s) treated NUL during the
  scan-for-closing-quote loop as a successful close.  The "name"
  was extracted (`"foo"` between opening quote and NUL) but
  `rp_ptr` was *not advanced* past it, so `parse_ls_args` then
  re-parsed the same bytes via `try_expr` — which raised
  `;?expr undef` on the undefined symbol `foo` while
  `parse_filename` had already declared success and the load
  proceeded with name `FOO`.  Two layered defects: wrong error
  class (expr undef vs syntax), and load-despite-error.
  Resolved by:
  - **`src/repl.s`** — `parse_filename` splits the NUL-during-scan
    path from `@close`: NUL → `@unterm` (new), which uses the
    multi-level pop-trick (extension of optimization.md § 36) to
    discard three caller frames (`get_filename`, `parse_ls_args`,
    `cmd_load` / `cmd_write`) and tail-jump to `log_err` with
    `str_syntax`.  The `;?syntax` message is emitted; `log_err`'s
    rts pops `main_loop`'s return → next prompt.  No disk I/O.
  - **`doc/modules/repl.md`** — § Argument parsing now declares
    the unterminated-quote rule explicitly.
  - **Tests** — `TestUnterminatedQuote` in
    `tests/integration/test_repl_disk.py` (3 cases):
    `l "foo` → no load, `s "foo` → no save, project name
    untouched after aborted parse.
  - **Cost:** +13 B per production variant.
  - **Test suite:** 3088 passed / 18 skipped (was 3085 / 18).

- [x] ~~**BUG** Assembler: `.dw` / `.db` with a forward-ref label
  silently sizes as zero bytes on pass 0, causing labels defined
  afterward to drift to too-low addresses; pass 1 then emits both
  the data bytes and any jump/branch operands using those wrong
  addresses.~~  (Phase 25 fix — discovered during a PC-advance
  audit, originally suspected by the user but not reproducible
  without targeted tests.)  Root cause: `emit_data_bytes` checked
  `expr_eval`'s rc and tail-jumped to `emit_error` on any
  rc ≥ 2 — including ERR_UNDEFINED — bypassing `_emit_word` /
  `_emit_byte` and their pass-aware PC advance.  Pass 0 errors are
  silent (intended), but the PC advance was a casualty.  Resolved by:
  - **`src/asm_src.s::emit_data_bytes`** — on rc==5 (ERR_UNDEFINED)
    AND pass 0, fall through to the emit path.  `_emit_byte` /
    `_emit_word` skip the store on pass 0 and advance asm_pc by
    `_as_wsize`, so two-pass sizing stays consistent.  Pass 1 +
    undef still errors.  Other error classes (parse, paren,
    overflow, divzero) fall through to `emit_error` unchanged.
  - **Tests** — three new MANUAL_TESTS cases in
    `tests/unit/test_asm_src.py`: `.dw target / target:` resolves
    correctly; `.db <target / target:` (lo-byte forward ref);
    `.dw target / jmp target / target:` (jump across the .dw
    lands at the right address — the user's recollected
    symptom).
  - **Doc** — `asm_src.md` § Design now spells out the pass-0
    forward-ref rules for both instruction operands (via
    `_au_read_val`) and data directives (via `emit_data_bytes`).
  - **Cost:** +9 B per production variant.
  - **Test suite:** 3094 passed / 18 skipped.

- [x] ~~**Sibling bug class** (Escape Analysis sweep — same shape
  as the `.dw` forward-ref drift): `.res N` and `.align M` use
  the expression *value* to determine pass-0 size.~~  (Phase 25
  fix — landed alongside a refinement of the `.db`/`.dw` fix.)
  Resolution: forward refs in `.res`/`.align` are now a hard
  error on BOTH passes (vocal pass 0 + vocal pass 1).  The new
  `_vocal_fwd_err` helper in `asm_src.s` temporarily promotes
  `asm_pass = 1` across the `emit_error` call to bypass the
  silent-pass-0 guard for this specific case; the directive
  aborts (no PC advance) so layout stays pass-stable.  Covers
  count, fill (.res second arg), and boundary (.align).  New
  string `s_fwd_ref` ("fwd ref") in strings.s.  Test coverage:
  three new ERROR_TESTS cases pin the vocal-error contract.

  Same commit also simplified the `.db`/`.dw` fix per design
  feedback: pass 0 size is value-independent for these (every
  arg is exactly `_as_wsize` bytes), so pass 0 skips the rc
  check entirely and just lets `_emit_byte`/`_emit_word`'s
  pass-aware advance handle size — saves the cmp-#5 special
  case from the previous attempt and keeps multi-arg lists
  (`.dw $1234, FORWARD, $5678`) consistent across passes.
  Cost +49 B per variant net; suite 3097 passed / 18 skipped.

- [x] ~~**BUG** Editor: switching to the editor after `l` always
  inserts a tab on entry, even when the buffer already has
  source loaded (so the first line gets a leading tab where it
  shouldn't).~~  (Phase 25 fix.)  Root cause: `enter_editor`'s
  smart-indent seed test checked only `gap_lo == buf_base` ("no
  content before the gap").  After `ed_load_source` the cursor
  is rewound to the start, so `gap_lo == buf_base` holds even
  though loaded content fills `[gap_hi, BUF_END)` — the test
  fired falsely and a tab was inserted into the just-loaded file.
  Resolved by:
  - **`src/editor.s`** — `enter_editor`'s emptiness check now
    requires BOTH halves of the gap envelope: `gap_lo == buf_base`
    AND `gap_hi == BUF_END`.  Both fences must be at their init
    positions for the buffer to be truly empty.
  - **`doc/modules/editor.md`** — § enter_editor step 4 now
    spells out the two-half rule and names the post-`l`
    failure mode as the regression class.
  - **Tests** — `TestEnterEditorSeed` (3 cases) in
    `tests/integration/test_editor.py`: tab seeded only when
    truly empty; not seeded after a simulated load (insert +
    rewind to buf_base); not seeded when content lives before
    the gap.
  - **Cost:** +12 B per production variant.
  - **Test suite:** 3091 passed / 18 skipped (was 3088 / 18).

- [x] ~~**BUG** Debugger: regular RTS from userland with debug
  off prints a bogus `; rts at $<main_addr>` info line~~ — the
  address shown is the j-target (cur_addr the handler reset
  brk_pc to), not the actual rts instruction's location.
  Reproduce: `j main` on a program that returns cleanly; the
  panel reads e.g. `; rts at $0800` even though main's rts
  is at $0814.  Three possible fixes (in order of effort):
    (a) Pure `; rts` (drop the address) — cheapest; clear
        signal that the program returned, no misleading addr.
    (b) Drop the info line entirely, show just the reg dump
        — minimal "session ended" panel.
    (c) `; rts at <real rts addr>` — would need to track the
        actual rts PC at handler entry (before the brk_stub
        reset) and surface it; doable but more state.
  The current behaviour came from the DBG_RTS handler classifier
  (fd1c67b) resetting brk_pc := cur_addr so the disas line in
  the panel showed user-meaningful code; the info-line address
  inherited that reset and now misrepresents.
  (Fixed 1ecc863: option (a) — show_break_result skips the
  " at $PC" emit for DBG_RTS.  Pure "; rts" + reg row.)

- [x] ~~**BUG** Debugger: repeated `t` after a clean-exit RTS
  alternates between `; brk` and `; rts` (visible on tight loops
  like a one-rts test program).  Cause: clean exit lands at
  brk_stub → handler sets DBG_RTS + clears last_cmd.  User must
  type `t` (RETURN no longer repeats).  cmd_step gates DBG_RTS
  to cold-preview path → emits `; dbg`, promotes dbg_reason to
  DBG_BRK, arms cold_preview_done.  Next `t` steps the rts via
  @rts → lands at brk_stub again → DBG_RTS again.  Result: the
  user perceives an alternating `; brk` / `; rts` pattern (the
  `; dbg` cold-preview tag may be misread as `; brk`, or the
  next step's actual `; brk` panel from a non-trivial program
  alternates with the `; rts` clean exit).  Reproduce: tight
  test with `j main / t / t / t / ...` after the program has
  already returned once.  Investigation: cmd_step's cold-preview
  re-firing after every clean exit may be the wrong UX — once a
  session has terminated, perhaps subsequent `t` should be
  rejected entirely (mirroring `c` after DBG_RTS) instead of
  silently restarting.  Or: the cold-preview path could detect
  "this is a re-entry to the same brk_pc" and skip the preview
  emit, going straight to step.  Tied to the broader question
  of "what does `t` mean when the session is terminal?".~~
  (Fixed 1ecc863: cmd_step now rejects t/o on DBG_RTS with
  "; ?no ctx", mirroring cmd_continue.  DBG_NONE still triggers
  cold preview as before; DBG_RTS terminal session needs j/g
  to restart.)

- [x] ~~**Escape Analysis sibling (bug 2)**: enumerate the
  `dbg_reason × command` matrix in doc/modules/debugger.md and
  ensure every cell is specified + tested.~~  (Matrix landed in
  debugger.md § dbg_reason × command matrix; code aligned in
  the same commit.  Three behavioural patterns per command:
  *transparent* (r, l, s, R — no debug gating), *gated by
  reason* (c, t, o), *end-debug-and-replay* (j, g, a — warn,
  ask, end debug, replay command).  Code changes: cmd_jmp got
  the warn+ask gate (covers j and g); cmd_load lost its
  warn_if_debug (l/s now transparent); @h_reset simplified to a
  single "init? y/n" + idempotent end_debug_body.  str_go added
  for the j/g prompt.  Tests still need cell-by-cell coverage —
  separate TODO if pursued.)

- [x] ~~**★ MUST — BUG** Assembler: single-letter label resolution
  fails as an instruction operand, reporting "bad insn".~~  (Phase 25
  fix.)  Root cause: `mode_parse` had a fixed peek-ahead at the
  SC_A character that classified bare `A` as MODE_ACC unconditionally,
  even for mnemonics whose profile rejects ACC (JMP, JSR, LDA, BNE,
  …).  `asm_validate_mode` then errored with `;?bad insn` and the
  defined label `A` was never consulted.  The expression calculator
  worked because it never goes through this peek-ahead — it calls
  `expr_eval` directly.  Resolved by:
  - **`addr_mode.s`** — new `_au_no_acc` BSS flag.  The SC_A path
    is gated on it: profile rejects ACC → `A` falls through to
    label parse.
  - **`asm_line.s`** — sets `_au_no_acc` once per instruction from
    `mn_modes_lo[asm_pidx] & MODE_ACC_BIT`, before zone dispatch.
    Adds an IMP→ACC promotion in zone G/H so bare `ASL` / `LSR` /
    `ROL` / `ROR` (and CMOS bare `INC` / `DEC`) emit the ACC opcode
    without requiring the explicit `A` form.
  - **Shadow warning** — when the user defines `A:` and writes the
    explicit `<acc-mne> A` form, ACC wins (the contract is
    pass-invariant; cannot depend on transient symtab state).
    `mode_parse` calls `sym_lookup("A")` on pass 1; on hit, emits
    `;!a shadow` directly via `log_warn`.  No cross-module flag.
  - **Tests** — four new classes in `test_asm_line.py`
    (TestAccBareForm, TestSingleLetterLabelResolution,
    TestAccLabelShadow, TestNoAccFlagSetByAsmLine) — 25 cases
    pinning the matrix.
  - **Docs** — addr_mode.md § ACC vs label disambiguation,
    asm_line.md § ACC mode handling, asm_src.md (warning emit
    contract), assembler_syntax.md § Accumulator addressing —
    bare and explicit forms (user-facing rule + shadow example).
  - **Cost:** +67 B per production variant (6510/6502/cmos), 1 BSS,
    2 RODATA bytes for `"A\0"` probe + `"a shadow"` string in
    strings.s.
  - **Test suite:** 3088 passed / 18 skipped (was 3057 / 18).

- [x] ~~**BUG**: `. .` is accepted as a valid dot-assemble source~~
  (fixed via Escape Analysis c8501d2: the actual symptom was
  "silent no-op" not "emits $00" — the cmd_dot @try_mne gate in
  repl.s silently fell through to the display-only @show path for
  non-letter input.  Fixed by splitting the gate: NUL/`;` →
  @show (valid silent redisplay), letter → dot_assemble, anything
  else → @syn_err.  repl.md now documents the `.` command's input-
  shape matrix as a four-cell commitment; testing.md Principle 11
  gains this as a second cautionary example after the asm_cpu gate.)

- [x] ~~**BUG**: not all log functions honour the "enter anywhere,
  exit at col 0" contract~~ (resolved via Escape Analysis: the
  bug turned out to be under-testing, not under-implementation —
  a probe of all 9 line-starters at CUR_COL=12 showed every one
  auto-advances correctly.  The invariant was transitively honoured
  through composition (log_line/err/warn/info → log_open;
  seg/prg/free_line → info_line_head) but only pinned at
  log_open directly.  Fixed by TestEnterAnywhereContract in
  test_log.py: a parametrised sweep over all 9 line-starters,
  each asserting (a) cursor advanced past TEST_ROW, (b) TEST_ROW
  at cols 12+ untouched.  log.md's Contract section now
  enumerates the per-function behaviour as a table (enter-anywhere
  × exit-at-col-0 matrix), turning the compositional guarantee
  into a per-function commitment per Principle 8.)

- [x] ~~Userland exit does not restore screen state.~~ (fixed:
  `vic_reset` in screen.s forces $D011=$1B, $D016=$C8, $D018=$15,
  $D015=0, $D01A=0, $D019=$0F on every userland → kernel
  transition.  Wired into `hygiene_after_userland`; the old
  `ora #$02` on $D018 replaced by absolute `lda #$15 / sta`.
  `restore_colors` still applies theme + colour RAM.  Promotes
  the Planned `vic_reset` item below to Done.)

- [x] ~~Debugger: what do we do if we trace into an actual BRK?~~
  Resolved (see debugger.md § User BRK workflow).  Rules: `o` and
  `c` skip past via `brk_skip_user` (advance brk_pc by 2 — past
  BRK + signature byte, matching CPU's RTI semantics).  `t`
  deliberately hangs to interrupt the return-step workflow for
  inspection.  No new `dbg_reason` value — opcode peek at command
  time distinguishes user BRK from step BRK / user BP via the
  centralised `brk_skip_user` helper.  IRQ vector is never
  invoked — we side-step BRK entirely.

- [x] ~~**Phase 18 — CSE as a Kernel.**~~  (done.  ISR-style kernel
  model: shared flat stack with 64-byte kernel headroom contract,
  direct vector patching via `setup_interrupts`, unified
  `save_userland_state` / `restore_userland_state` / `return_to_userland`
  gate primitives, command-loop flag-and-rts pattern, CPU-port-aware
  ZP save/restore primitives in mem.s, `vic_reset`, single
  `hygiene_after_userland` in `handler_finalize`.  See
  [design_cse_as_kernel.md](design_cse_as_kernel.md),
  [userland_contract.md](userland_contract.md),
  [memory_design.md § Stack contract](memory_design.md#stack-contract).)

  Sub-item status (all resolved unless marked [ ]):

  - [x] ~~Stack contract — drop the two-image stack swap.~~  (flat
    shared-stack; −512 B KBSS, ~−100 B CODE, ~−1500 cycles per
    transition.)
  - [x] ~~`return_to_userland` helper.~~  (in debugger.s; shares
    `_rtu_body` with `restore_userland_state`.)
  - [x] ~~`brk_stub` and clean userland exit.~~
  - [x] ~~Cold-init userland handoff.~~  (splash stays visible —
    cold init `jmp`s directly to `main_loop_top` after drawing
    the splash; main_loop_top does not clear the screen.)
  - [x] ~~`in_userland` flag.~~  ($80/0 convention for `bit/bmi`
    dispatch; owned by main.s.)
  - [x] ~~`setup_interrupts` — unified vector setup.~~  (direct
    stores to $0316/$0318/$FFFA/$FFFE.)
  - [x] ~~Direct vector patching — no separate trampolines.~~
  - [x] ~~IRQ early-entry bank-out mechanism.~~  (`bank_out_stub`
    in main.s; second-RTI-frame surgery.)
  - [x] ~~Kernel stack-depth measurement.~~  (Phase 19 — done:
    `TestKernelStackDepth` in tests/unit/test_asm_src.py measures the
    `asm_src → asm_line → expr_eval` chain from a fresh SP.
    Current numbers: ~30 B trivial, ~50 B realistic, ~130 B at
    8 levels of paren nesting in an operand.  The contract stays
    at 64 B; those numbers characterise the pipeline and catch
    regressions, not the BRK-tail re-entry path.  See
    [userland_contract.md § Kernel stack budget](userland_contract.md#kernel-stack-budget).)
  - [x] ~~CSE re-entry stack-headroom warning.~~  (Phase 19 — done:
    `post_run_cleanup` (repl.s) checks `reg_sp < 64` on every
    userland exit; emits `;!stk N` where N is the decimal
    headroom.  Three tests in
    `TestStackHeadroomWarning` cover the trigger, the at-budget
    boundary, and the healthy-SP no-warn path.)
  - [x] ~~VIC sanity reset (`vic_reset`).~~  (in screen.s; called
    from `hygiene_after_userland`.  $D011/$D015/$D016/$D018/$D019/
    $D01A.)
  - [x] ~~SID silence at boundary.~~  (Phase 19 — done:
    `hygiene_after_userland` (repl.s) writes $00 to $D404/$D40B/
    $D412, releasing all three voice gates and clobbering the
    waveform selection (SID is write-only so read-modify-write of
    just bit 0 isn't possible; clobber is the practical silence
    primitive).  +11 B.)
  - [x] ~~Userland contract document — published.~~  See
    [userland_contract.md](userland_contract.md).  Three-tier state
    model, kernal-as-terminal affordance, vector/banking hazards.

  Phase 18 tail is complete.

- [x] ~~**Loader reverse-direction copy.**~~  (Phase 19 — done:
  `copy_pages_back` in loader.s, payload-end sanity check
  dropped from `compute_layout.py`.  CODE + RODATA can now grow
  up to `runtime_start`.  See [build_system.md § Copy direction](build_system.md#the-ld65-loadrun-split).
  +11 B in the discardable LOADER segment.)

- [x] ~~Debugger: refuse to write breakpoints outside workspace memory~~
  (fixed: cmd_brk now rejects BP addresses outside [$0800, __CODE_RUN__)
  with a "; ? range" error before calling dbg_bp_set.  Phase 17.)

- [x] ~~**Phase 21 — Dependency-tree simplification.**~~
  (done, commits `45ab846` → `81aaa78`.  Five moves eliminated the
  planned back-edges and established a 7-layer almost-strict DAG.
  See [architecture.md § Layer Diagram](architecture.md).)

  Five moves (as landed):

  - [x] **Move 5 — Rename `au_mode.s` → `addr_mode.s`.** Pure rename.
  - [x] **Move 1 — `mem.s` sheds `define_ws_syms`.** −49 B (6510/6502), −24 B (cmos).
  - [x] **Move 4 — Cross-module flags → `zp.s`.** Seven 1-byte flags
    (`in_userland`, `state`, `warm_cont`, `kernal_out`, `ed_dirty`,
    `dbg_reason`, `cur_device`).  −58 B per build (BSS→ZP access
    shortens every use).
  - [x] **Move 2 — Extract `asm_err.s` (Layer 2).** Owns
    `asm_syntax_error`, `asm_expr_error`, `asm_error`, `asm_expr_err`,
    `asm_pass`.  Size-neutral (pure relocation).
  - [x] **Move 3 — Extract `log.s` (Layer 2, partial).** Owns
    `log_open/close/line/err/warn/info`, `puts_imm`, log.inc.  Size-
    neutral.  Range-line formatters (`seg_line`/`prg_line`/`free_line`)
    stayed in repl.s — see follow-up below.

  **Totals:** −107 B (6510/6502), −82 B (cmos).  2681/2681 tests
  green at every commit.  Every back-edge in the Step-2 CDD Analysis
  was eliminated except the residuals listed below.

  Residual back-edges — **all cleared in Phase 21.1** (commits
  `1362bb6` + `647f0f2`):

  - [x] ~~`asm_src → repl` via `seg_line` + BSS scratch.~~  Phase 21.1
    Move 3B: shared scratch pool (`rp_addr`, `rp_cnt`, `rp_save`,
    `rp_save2`, `rp_next_lo`, `_info_mode`) migrated to `zp.s`;
    range-line formatter family (`seg_line`/`prg_line`/`free_line` +
    `info_line_*` + `_range_core` + `log_err_eol` + `log_close_eol`)
    hoisted from `repl.s` to `log.s`.  −224 to −232 B per build
    (the scratch ZP promotion hits ~209 access sites).
  - [x] ~~`asm_src → repl` via `cur_project_name`.~~  Phase 21.1
    Move 6a: 17-byte filename-stem buffer moved to `zp.s` at
    $5E-$6E.  Y→X refactor in `editor.s::ed_status` filename scan
    recovers 2 extra bytes that would otherwise fall back to abs,Y.
    −8 B per build; 17 ZP bytes spent.
  - [x] ~~`editor → repl` via `cur_project_name`.~~  Same commit.

  **Phase 21 total (including 21.1):** −339 B 6510 / −339 B 6502 /
  −314 B cmos; zero back-edges; workspace gained 256 B (runtime
  start shifted up one page).

  Revisit items:

  - [x] ~~**If ZP space gets tight, reconsider `cur_project_name`
    placement.**~~
    **Moved 2026-11-25** to § Planned › Architecture, *ZP compaction
    (c64)*: the C64 zero page is full since v1.1 Phase F, so the
    condition below has come; the `$78–$7F` margin it names is gone.
    The 17-byte buffer in ZP at $5E-$6E claims space that could
    host hotter single-byte flags or 2-byte pointers.  ~40% of
    the buffer's accesses (the `(rp_ptr2),y` loops in
    `copy_stem_to_project`) can't benefit from zp encoding.
    If user-ZP pressure ever exceeds the current 8-byte free
    margin ($78-$7F), move `cur_project_name` to `disk.s` BSS
    — cost 0 ZP, code-size penalty ~8 bytes, restores no
    back-edge regression.

  Deferred Phase-21 test additions (written up in the TDD Analysis,
  scheduled for a separate commit after the phase lands):

  - [x] ~~`dev/check_deps.py`~~ — **done** (bd7c676; audit 5 of
    `dev/audit_doc.py`, tests/unit/test_check_deps.py): mechanical
    scanner that parses every
    `.import` / `.importzp` in `src/*.s`, resolves each against
    per-module `.export`s, and asserts every edge is strictly
    downward per the [layer table](architecture.md#modules).
    Permanent enforcement of the strict-DAG invariant.  ~50 LOC
    Python.  Run in CI.
  - [x] ~~`tests/unit/test_asm_err.py`~~ — landed as test-restructure
    Tranche 2 (commit `ee01914`, 7 Tier-U tests covering the
    longjmp unwind contract).
  - [x] ~~`tests/integration/test_log.py`~~ — landed as Tranche 2
    (10 Tier-I tests for log primitives + range-line family via
    C64Emu screen-RAM assertions).

- [x] ~~**Phase 20 — Warmstart restructure and debug-session lifecycle.**~~
  (done, commits `c4c1992` + `08e9756`.  Reason-named entry points
  `cse_recover`/`cse_end_debug`/`cse_refresh` compose from rts-returning
  body subs.  Gates on `a`/`l`/`R` let the user end the current debug
  session cleanly.  `R` command added.  `c` errors out without an
  active debug session.  NMI in kernel mode routes to `cse_refresh`.
  Gating strings decomposed: `warn_if_unsaved` / `warn_if_debug` emit
  `;!unsaved` / `;!debug` log lines ahead of a simple "action? y/n"
  prompt; two warnings stack (unsaved before debug).  +229 B total,
  2681 tests green.  See
  [main.md § Layer 3](modules/main.md),
  [memory_design.md § Warmstart entry points](memory_design.md#warmstart-entry-points),
  [repl.md § Gating pattern](modules/repl.md#gating-pattern).)

  Follow-ups (size + coverage) — each is isolated and post-v0.1:

  - [x] ~~**Gate shape consolidation.**~~  **Moved 2026-11-25** to
    § Planned › Size optimization, restated for today's gates.
    `cmd_asm`/`cmd_load`/`cmd_reset`
    share a near-identical skeleton (warn → prompt → on-yes:
    either `end_debug_body + refresh/jmp` or `warm_cont := 1 + jmp
    cse_end_debug`).  A shared `_gate_debug(prompt_str, yes_vec)`
    helper could factor this.  Worth attempting only if the
    per-command continuation differences can be expressed as one
    dispatch byte rather than multiple branches; estimate ~20-30 B
    savings if the shape works out.

  - [x] ~~**`end_debug_body` zero-loop.**~~  **Closed 2026-11-25:**
    obsolete — `end_debug_body` is now `unpatch_all`, six zero stores
    (`dbg_reason` and `in_userland` in ZP), `reg_sp`, `dbg_bp_hit` and
    a tail call to `step_cleanup` (~20 B of stores); a loop over a
    contiguous block would save a few bytes at most.  Was: 8 × 3 B of
    `sta abs` (zero stores) + 3 × 3 B of `sta abs` (`$FF` stores)
    = ~33 B of straight-line stores.  Could drop to ~10 B if the
    11 fields lived contiguously in BSS.  Requires coordinating
    layout across `main.s`/`mem.s`/`repl.s`/`debugger.s` — invasive
    refactor for a ~20 B saving.  Defer until the next BSS
    reshuffle pass.

  - [x] ~~**Warmstart fall-through from `cse_refresh` into
    `main_loop_top`.**~~  **Done** (1192d8f, Phase 24 follow-up:
    `cse_refresh` falls through, main.s § Layer 3).  Placing the
    three warmstart entry points immediately before `main_loop_top`
    in the file would let `cse_refresh` drop its
    `jmp main_loop_top` (-3 B).  Reorder and verify branch ranges
    don't regress anywhere.

  - [x] ~~**Shared `@*_cancel` exit in `exec_line` dispatch.**~~
    Closed 2026-04-27 with partial gain.  Investigation showed
    the headline ~12 B saving via "single shared label" was not
    achievable: the 5 cancels span ~500 lines inside `exec_line`
    and `bcc`'s ±127-byte range can't fold them all.  Each of
    the 4 in-`exec_line` cancels (`k`/`a`/`Q`/`R`) is already at
    the minimum 5-byte shape (`bcc @x_cancel` 2 B + trailing
    `@x_cancel: jmp nl_clear` 3 B).  The 5th cancel
    (`cmd_load::@l_cancel`) was 8 B (`jcc` 5 B + trailing label
    + jmp 3 B); inverted polarity to `bcs @do_load / jmp nl_clear`
    inline (5 B) saves 3 B.  Q/R cancel chaining was also viable
    for another -3 B but adds a cross-handler label dependency
    that exceeds its byte value.  Net result: -3 B landed on
    cmd_load only.

  - [x] ~~**End-to-end gate tests (keypress injection).**~~  **Done**
    (1e19f5d: `TestQueryUserOutcomes`, test_kernel_transition.py —
    `k`, `Q`, `R`, `j`, `a`, `l` typed through `y`, `n` and another
    key).  Current
    `TestGating` covers only the `warn_if_*` helpers directly.
    The full `R`/`a`/`l` flows (warn → prompt → y/n → outcome)
    would benefit from integration tests that inject keys via
    `C64Emu.inject_key`.  Coverage, not size.

  - [x] ~~**String aliasing for new gating strings.**~~  (Done in
    the polish pass — `confirm_action` renamed to `query_user`,
    `"? y/n"` folded into a shared `str_qynq` trailer printed by
    the helper, and each action string shortened to its verb stem.
    -25 B per build.)

  - [x] ~~**Cold init ↔ `hw_reinit_body` sharing.**~~  Closed
    2026-04-27 as **considered, not worth it.**  Re-examined
    during the Phase-24 follow-up survey of the init paths.
    The overlap looks tempting (six shared steps), but the
    *order* differs meaningfully: cold init runs
    `setup_interrupts` and `dbg_init` early (before any code
    that could fault), then sym/editor/workspace setup, then
    I/O + screen + globals at the end.  `hw_reinit_body`
    bundles HW + globals together because fault recovery
    doesn't have to interleave with sym/editor init.  Forcing
    a shared pipeline would either break cold init's
    ordering constraint or carry a configurable-middle-step
    parameter through both call sites — net cost in clarity
    likely exceeds the ~9-12 B saving.  Decision recorded.

#### Fixed bugs (reference)

<details>
<summary>Click to expand</summary>

- [x] `s` command PRG save address stale ZP ref — repl.s wrote to
  hardcoded `$FB/$FC` instead of `_io_tmp`; stale from Phase 12.
- [x] Editor INS key ignored — inserts space via `gb_insert` +
  `gb_cursor_left`; refused at 39-col cap.
- [x] 13 CMOS mnemonic gate bugs — fixed in `2939a94`.
- [x] expr.s test harness: 12 xfails — resolved, 146 tests pass.
- [x] asm_cpu 3-valued semantics — fixed.
- [x] `j` command: reset colors after user code returns.
- [x] `print_load_split_warning` leading-comma bug.
- [x] `ed_scroll_down` memmove broken — rewrote as row-by-row copies.
- [x] Revise TDD framework — Principle 6 + Anti-patterns section.
- [x] 8 xfailed `TestStepIntoJSR_ROMFallback` — ported to
  `test_step_rom.py` using C64Emu.  0 xfails remain.
- [x] Clean up `dev/test.d64`.
- [x] Review all user-facing strings — terse convention established.
- [x] Line-break warnings on file load — one per split.
- [x] `theme_border`/`theme_bg`/`theme_fg` in RODATA — moved to BSS.
- [x] `.` and `m` show CSE ZP — fully resolved in Phase 19 via the user-ZP redirect (see open-section entry above).
- [x] Stack-snapshot revisit under KERNAL — resolved.
- [x] BASIC SYS residue on hardware stack — SP reset at startup.
- [x] `dbg_enter` ZP save buffer sizing — fixed.
- [x] cc65 -O ternary miscompilation — eliminated (pure asm).
- [x] cc65 -O zero-extension bug — eliminated (pure asm).
- [x] User CHROUT overwrites prompt row — newline before run_user.
- [x] asm_src test stub blank line truncation — $FF EOF sentinel.
- [x] `dev/test.d64` T-COUNT: renamed from COUNTDOWN, loads and
  displays correctly after page-alignment fix.
- [x] NMI trampoline corrupted $01 — trampoline no longer modifies
  $01; handler chain runs in main RAM.  Added IRQ/BRK trampoline
  at $FF04 (defensive).  Phase 14.
- [x] IRQ/BRK trampoline verified safe — IRQs blocked by SEI,
  user BRK path returns through `run_user` which restores $01.
- [x] `t1` step over taken branches — `compute_rel_target` clobbered
  N flag with `ldy #0` before `bpl`.  Negative offsets treated as
  positive.  Fixed with BIT-abs skip trick.  Phase 14.

</details>

### Phase 9 — Test harness rewrite

`C64Emu` emulator class + production PRG replaces per-test build
systems, ASM stubs, and test-specific linker configs.

#### Done

- [x] `tests/c64emu.py` — C64Emu class: py65 + KERNAL ROM overlay,
  $01 bank switching, screen RAM, jsr(), sym(), keyboard injection.
- [x] `tests/integration/test_c64emu.py` — 34 smoke tests.
- [x] `tests/integration/test_editor.py` — 10 ASM-level editor tests
  (gap buffer, ed_new, dirty flag, ed_read_line).
- [x] `tests/integration/test_screen.py` — 15 ASM-level screen tests
  (scroll_up, newline, restore_colors, reset_screen, cursor toggle).
- [x] `tests/integration/test_step_rom.py` — 8 debugger step-into ROM tests
  (replaced xfailed tests).
- [x] Makefile: `-Ln` label file, `check-roms` gate, `cse_prg` fixture.
- [x] KERNAL ROM setup: screen line link table ($D9-$F1), HIBASE,
  page-3 vectors via RESTOR.
- [x] `c64emu.py` load/run segment relocation: auto-copies segments
  with load ≠ run addresses (mirrors loader.s).

#### Closed (Phase 9 open list)

- [x] ~~Review l/s command tests~~ (fixed: test_repl.py now resolves
  `save_addr`/`save_size`/`load_result` via RODATA `sym_refs` table
  slots 11–13, replacing fragile hardcoded BSS offsets)

- [x] Use debug builds and `od65 --dump-all foo.o` for extracting
  all symbols (exported and unexported) from object files for
  testing.  Use stripped production builds only for superficial
  end-to-end integration tests.  This eliminates fragile BSS
  offset computation and map-file parsing in test harnesses.
  **Closed 2026-11-20:** superseded — the bundles and the C64Emu /
  M65Emu tests read every symbol, exported or not, from ld65's map and
  `.lbl` files (`conftest`'s map-file exports).

- [x] Migrate remaining test files to C64Emu + full PRG.  Each old
  test file (test_repl, test_cse_io, test_expr, test_symtab,
  test_debugger, test_addr_mode, test_mn_classify, test_asm_line,
  test_dasm, test_asm_src) has its own build system, map parser,
  and run loop.  Migration removes ~1200 lines of harness code,
  9 ASM stub files, and 3 linker configs.
  **Closed 2026-11-20:** superseded — the per-module binaries became
  the bundles of bundled unit testing on purpose (testing.md Principle
  10); the REPL tests moved to C64Emu (Tranche 4).

- [x] Retire `test_editor.py` mirror tests once ASM-level coverage
  is complete.
  **Closed 2026-11-20:** done — test_editor.py runs the real editor on
  C64Emu; testing.md § Mirror tests records the anti-pattern as
  retired.

#### Test restructure Tranche 4 — `test_repl.py` → C64Emu

- [x] **Migrate `tests/integration/test_repl.py` from the bare-MPU +
  `dev/repl_test_stub.s` harness to full C64Emu + production PRG.**
  Blocked on the C64Emu virtual-IEC-disk extension (see the
  C64Emu extension roadmap below) because `TestSaveCommand` and
  `TestLoadCommand` (~30 tests, ~300 lines) currently observe
  behaviour via the stub's `_save_addr` / `_save_size` / `_save_name` /
  `_load_result` / `_load_name` / `_op_witness` BSS instrumentation
  that records what the commands *would have done*.  Without a
  virtual disk, C64Emu tests for these commands have no way to
  assert success.

  Non-disk classes (17 of 20, ~50 tests covering prompt / read_line /
  address / memory / disasm / calculator / register / block / repeat /
  semicolon / unknown / cpu / dothex) migrate cleanly to C64Emu —
  they already use real production code paths.  Splitting into
  two files to migrate the non-disk half immediately is possible
  but creates a maintenance burden until the disk half can follow.

  Prerequisite: C64Emu virtual IEC disk (below).
  Payoff: drops `dev/repl_test_stub.s` (~300 lines), `dev/repl_test.cfg`,
  the bare-MPU `_build()` / `_parse_map()` / `ReplSymbols` scaffolding
  in test_repl.py, and the `sym_refs` RODATA table workaround.
  Net: -400–500 LOC of test harness, zero new test logic.
  Fixed 2026-11-18: the non-disk half had moved already; the disk half (test_repl_disk.py) now runs on C64Emu's virtual 1541, the stub and its config are deleted, tests test_repl_disk.py.

#### C64Emu extensions landed

Planned emulator feature additions (scoped during test-restructure
discussion).  Each block is independent; do in any order.

- [x] ~~**Full `$01` banking**~~ — landed as C64Emu extension 1
  (commit `77ef7a4`).  Three-bit banking (LORAM/HIRAM/CHAREN) with
  BASIC + CHARGEN ROM overlays.  Default `$01` now `$36` (CSE
  runtime config) instead of `$37`.

- [x] ~~**DDR-aware `$00`/`$01` model**~~ — landed with extension 1.
  `$01` read returns `(latched & DDR) | (external & ~DDR)`.

- [x] ~~**Scheduled interrupts**~~ — landed as extension 2 (commit
  `a755c9d`).  `schedule_irq` / `schedule_nmi` / `cancel_pending_interrupts`
  + cycle-accurate pending queue honouring I flag + NMI edge.

- [x] ~~**CIA1/CIA2 register shadows + keyboard matrix**~~ — landed
  as extension 3 (commit `30d9dbf`).  `$DC00/$DC01` 8×8 matrix,
  `press_key` / `release_key` / `press_stop` / `press_restore`,
  CIA2 `$DD0D` NMI latch.

- [x] ~~**Jiffy clock tick**~~ — landed as extension 4 (commit
  `d426040`).  `enable_jiffy_clock` / `disable_jiffy_clock` on top
  of the scheduled-IRQ infra; default 16421 cycles matches KERNAL.

- [x] **Virtual IEC disk (D64-backed)** — intercept KERNAL IEC entry
  points (`$FFC0` OPEN, `$FFD5` LOAD, `$FFD8` SAVE, `$FFCF` CHRIN,
  `$FFD2` CHROUT, etc.) with a Python callback backed by a virtual
  D64 image.  Unlocks Tranche 4 (test_repl migration) + hazard tests
  (overwrite, file-not-found, device-not-present).  Moderate-to-high
  effort; timing-accuracy concerns — flagged as out-of-scope at
  extension-planning time.
  Fixed 2026-11-18: traps one level lower, on the KERNAL's serial routines (TALK…UNLSN), so OPEN/CHKIN/LOAD/SAVE stay the ROM's own; Drive1541 is an in-memory 1541 (channels, command channel, DOS status, `$`, write protect, disk full) with a .d64 reader; no timing; contract testing.md § Virtual IEC drives, tests tests/unit/test_c64emu_disk.py.

### Done from Planned and Ideas

#### Done — Corpus

- [x] ~~**CDD follow-up for the 2026-04-22 Design Priorities expansion.**~~
  Closed 2026-04-25 by Phase 23 CDD Streamlining maintenance round.
  Six absorption gaps from `background.md` folded into corpus voice in
  `doc/project.md`: §4 keyboard rule gained its "shared surface" *why*;
  §6 Transparency gained an exclusion paragraph (BASIC-like wrappers,
  scripting layers, pseudo-register/pseudo-address illusions); §7 Two
  audiences gained the "fits in the user's head" justification and the
  no-unlearning-step feature filter; § *What Is CSE?* gained a pointer
  to background.md for motivating context.  Principle-3 hygiene:
  `**Dependants:**` annotation added under § Design Priorities;
  background.md indexed in `doc/README.md` § *User-facing behaviour* as
  a derived document.  No corpus contradictions found.  TDD delta
  confirmed nil (priorities are design constraints, no behavioural
  contract).  No copies of the priorities list exist elsewhere
  (verified by grep over `doc/`); architecture.md intro stays focused
  on kernel framing, no drift introduced.

- [x] ~~**L0 data modules unowned** (CDD Maintenance 2026-04-25, item 2).~~
  Closed 2026-04-25.  Each generated table is now claimed by the
  module that consumes it: `mn7_tables.s`, `mn6_tables.s`,
  `mn_config.s` → `mn_classify.md`; `mn_asm_tables.s`, `mn_modes.s`,
  `oplen_tbl.s` → `opcode_lookup.md`; `dasm_tables.s`,
  `dasm_mne_idx.s` → `dasm.md`; `loader.s` → new `loader.md`;
  `mn_vars.s` was already in `mn_classify.md`.  `architecture.md`'s
  L1 module table and Generated-files table now link every L0 file
  to its owning doc.  `mn_config.s` flagged in its claim row as a
  vestigial 256-byte table (predecessor of `mn7_tables.s`); follow-up
  TODO under § Architecture to retire the file from the build.

- [x] ~~**dev/ tooling unowned** (CDD Maintenance 2026-04-25, item 2).~~
  Closed 2026-04-25.  `build_system.md` § Owned files extended to
  claim every previously-unowned `dev/` file: `scs_analysis.py`,
  `scs_pack.py`, `gen_asm_tests.py`, `strings.txt`, `test.cfg`, the
  six test-bundle stubs (`asm_core_test_stub.s`, `asm_src_test_stub.s`,
  `breakpoints_test_stub.s`, `cse_io_test_stub.s`, `dasm_test_stub.s`,
  `repl_test_stub.s`, `symtab_test_stub.s`), the two test-bundle
  configs (`asm_src_test.cfg`, `repl_test.cfg`), the `dev/search/`
  exploration scripts (claimed wholesale as historical hash-search
  provenance), and the two committed disk images (`src.d64`,
  `test.d64`).

- [x] ~~**Tests unclaimed** (CDD Maintenance 2026-04-25, item 2).~~
  Closed 2026-04-25.  Test files added to module-doc Owned files
  blocks: `test_asm_err.py` → `asm_err.md`; `test_gap_buffer.py` →
  `gap_buffer.md` (existing transitive-via-editor row preserved);
  `test_log.py` → `log.md`; `test_repl.py` and `test_repl_disk.py`
  → `repl.md`; `test_screen.py` → `screen.md`.  The five C64Emu
  harness tests (`test_c64emu*.py`) added to `build_system.md`
  alongside `c64emu.py`.  `tests/retired/` was initially claimed by
  `testing.md § Mirror tests` as a worked-example archive, then
  retired entirely (its anti-pattern descriptions inlined into the
  same section); the tree itself was removed when it was found to
  shadow `tests/conftest.py` and break `pytest tests/`.

- [x] ~~**`main.s` lacks dedicated unit tests** (CDD Maintenance
  2026-04-25, item 7).~~  Closed 2026-04-25.  `doc/modules/main.md`
  now declares Pattern A coverage explicitly: dispatcher
  classification (`cse_brk_handler`, `cse_nmi_handler`) covered at
  Tier I via `test_kernel_transition.py` + `test_step_rom.py`;
  vector installation and cold-init covered transitively by every
  integration test that boots the production PRG.  Unit-tier
  isolation rejected as not productive — the synthesised state
  needed to drive the dispatcher is essentially the integration
  setup.

- [x] ~~**`disk.s` coverage gap undocumented** (CDD Maintenance
  2026-04-25, item 7).~~  Closed 2026-04-25.  `doc/modules/disk.md`
  now declares Pattern C coverage explicitly: KERNAL IEC entry
  points are not modelled by py65 + C64Emu (no virtual IEC bus, no
  D64 backend), so coverage is manual VICE walks of `l` / `s` / `$`
  paths.  Cross-references the queued
  § C64Emu extension roadmap → Virtual IEC disk item.

- [x] ~~**`loader.s` triple gap** (CDD Maintenance 2026-04-25, items
  2, 6, 7).~~  Closed 2026-04-25 by the new `doc/modules/loader.md`
  (interface + design + caveats + Pattern A coverage statement) and
  the architecture.md ownership-link update.  The legacy duplicate
  entry under § Architecture (line ~1285, "Missing module doc:
  `src/loader.s`") is now obsolete and removed.

- [x] ~~**Full CDD Maintenance and Quality Sweep.**~~  (From § Next.)
  The first whole-repository pass since R7, after slice 3 and the
  pre-release bug round: Maintenance items 1–10, then a Quality Sweep
  on six axes, output mode fix-the-docs.  **Closed 2026-11-25:** done
  2026-11-21 (10d942b; [CDD Log](cdd_log.md), *Full CDD Maintenance
  and Quality Sweep (2026-11-21)*) — ~100 doc fixes, 21 code and test
  findings filed and fixed since; the entry stayed open in § Next
  until this pass (the closure rule's cautionary case again).

#### Done — REPL

- [x] ~~`.` without args: behave like `d` (disassemble one instruction).~~
  (already the behaviour: `cmd_dot` falls through to `emit_dot`
  when no hex bytes and no mnemonic were parsed.)

- [x] `r` command: uppercase set flags (`Nv-bDizc` vs `nv-bdizc`). (Phase 16)

- [x] ~~VIC sanity reset on kernel/userland boundary.~~ (done:
  `vic_reset` in screen.s forces $D011=$1B, $D016=$C8, $D018=$15,
  $D015=0, $D01A=0, $D019=$0F.  Called from `hygiene_after_userland`
  on every break/resume cycle.  Future work: call from
  `cse_refresh` too so ESC/CLR recovers from a kernel-resident
  program that glitched VIC.)

- [x] `l` command PRG mode: report actual load address in stats
  line.  Currently shows `cur_addr` which may be wrong when the
  PRG loads at its own header address (addr=0 path).
  **Closed 2026-11-20:** done — `cmd_load` reports where the file
  landed (`_io_tmp`, set by `disk_load_prg`), not `cur_addr`.

- [x] PRG range display: unify format to `AAAA-EEEE  NNNb` (range
  first, size second).  Currently `l` PRG stats prints `NNNb AAAA-EEEE`
  (size first).  Shared `print_prg_range` should use the same
  order as the assembler `; org` lines and the splash screen.
  **Closed 2026-11-20:** done — `prg_ok_done` prints `; prg AAAA-BBBB
  NNNb` (range first) through `prg_line`.

- [x] ~~Refactor internal default filename to a project name~~
  (Phase 17.  `cur_filename` → `cur_project_name`, stem only
  (no `,s`/`,p` suffix, no trailing dot).  Derivation: SEQ = stem,
  PRG = stem + `.`.  Shared argument parsing between `l` and `s`
  via `parse_ls_args` — positional, expression parser, 0-2 numeric
  args.  Verbatim names (`,s`/`,p` suffix at tail) bypass
  derivation.  See `doc/modules/repl.md` § Project-name and
  filename semantics.)

- [x] ~~`/` command: search for byte pattern in memory.~~
  ~~`f` command: fill memory range with byte.~~  ~~`>` command:
  transfer/copy memory block.~~  **Closed 2026-11-25:** done as v1.1
  Phase E (38bdb29) — `h` hunt, `f` fill (a pattern, not only a
  byte) and `T` transfer (repl.md § `h`, `f`, `T`).

- [x] Floppy status consistency between `$` and `l`/`s`: `$` ends in
  `floppy_read_status` and `disk_done`, the same `log_info` row as
  `l`/`s` (74b5445); disk.s's unused `floppy_status` deleted
  (3fdd737).  (From § Planned › REPL; closed 2026-11-27.)

#### Done — Debugger

- [x] ~~BRK tracer rewrite: use BRK's signature byte ($00 XX)~~
  Scratched: BRK must remain 1 byte only.  The 6502 BRK
  instruction is documented as 1 byte; the byte at PC+1 is a
  user-controlled signature for their own purposes (e.g. the
  ".db" pattern in user BRK debug breakpoints — see "user BRK
  workflow" below).  Encoding metadata into that byte would
  collide with user code.  step BRK / user BP discrimination
  stays via the dbg_bp_find address search.

- [x] ~~Single-RETURN single-step workflow~~  (done: combined
  effect of ef667ce — bare `t` defaults to 1 step (not block_size)
  — and the cold-preview / warm-step / step-through-rts work
  in 9c6abaf..d591a13.  `t / RETURN / RETURN / ...` now does
  rapid single-stepping with full panel after each step.)

- [x] ~~Extend userland ZP backup to $00–$7F~~  (done: Phase 17.
  ZP_SAVE_LO/HI widened to $00/$7F (128 B), covering the full
  user-accessible half.  `m`/`.` now read a uniform user-ZP view —
  the redirect's range check in repl.s simplified from the $02/$5A
  double bounds + subtract to a single `cmp #$80`.  run_user's
  external `lda $01/pha` pair dropped (banking now round-trips via
  zp_save_buf since $01 is inside the saved range).  +80 B BSS,
  −7 B CODE in repl.s, −4 B CODE from the removed $01 dance.)

#### Done — Assembler

- [x] `.bas` directive: emit a BASIC SYS stub.  (Phase 12, done)
  Single BASIC line: `.bas` → `0 SYS NNNNN`.
  `.bas "TEXT"` → `0 SYS NNNNN:REM TEXT`.
  Always 5 decimal digits (260 B).  2799 tests.

- [x] ~~**Error-category tables are part of the contract.**~~
  (Phase 25 fix.)  Resolved by:
  - **`src/asm_err.s`** — boolean `asm_expr_err` replaced with
    a 3-state `asm_err_code` byte (0=syntax, 1=expr, 2=cpu).
    New `asm_cpu_error` entry point added to the BIT-abs-skip
    cascade so all four exits share the same SP-restore/bank-in
    tail.
  - **`src/asm_line.s`** — CPU-gate rejects (cat=11 on non-CMOS,
    cat=10 on non-6510) now `jmp asm_cpu_error` instead of
    `jmp asm_error`.
  - **`src/strings.s`** — new `str_cpu_err: "cpu"` string.
  - **`src/asm_src.s::process_line @bad`** + **`src/repl.s::cmd_dot`**
    — both error dispatchers now branch on `asm_err_code` (0/1/2)
    to pick the right user-visible tag.
  - **Tests** — `test_asm_err.py` updated for the rename, gains
    `test_asm_cpu_error_writes_code_2`.  New
    `TestErrorCategoryDispatch` in `test_asm_line.py` (5 cases)
    pins the asm_err_code matrix end-to-end via the assembly
    pipeline (unknown mnemonic, bad mode, undef symbol, pure-CMOS
    on 6502, illegal NMOS on 65C02).
  - **Docs** — `asm_err.md` § Error categories now lists the table
    as a first-class contract.  `asm_line.md`, `asm_src.md`,
    `repl.md`, `addr_mode.md` cross-reference the table; `repl.md`
    § cmd_dot gains the dispatch table for the user-visible tags.
  - **Cost:** +29 B per production variant.  Suite 3103 passed /
    18 skipped (was 3097 / 18; +6 new asm_err + dispatch tests).

- [x] Per-segment assembly summary — bug fixes + streaming design.
  Fixed bugs (pass-0 output, stale asm_pc, asm_org clobber,
  expr_val clobber, filename `,s`→`,p`).  Streaming segment lines
  during pass 1, `; ok` + save command after.  +70 B, 6 tests.

#### Done — Editor

- [x] ~~Handle files > gap buffer capacity (show error, don't crash).~~
  (Phase 25 fix.)  Two paths covered:
  - **Load path** was already safe — `_load_overflow` flag in
    `editor.s::load_insert` short-circuits subsequent bytes,
    `ed_load_source` resets the buffer and returns code 2 → REPL
    shows `;?too big`.  Now pinned by tests.
  - **Keystroke path** was the actual crash class — `gb_insert`
    sites in `ed_handle_key` ignored the C=0 (full) signal and
    advanced `ed_cur_col` / `ed_cur_line` regardless, drifting
    bookkeeping from buffer contents and corrupting all
    subsequent rendering.  Fixed by adding `jcc @reject` after
    each gb_insert in the RETURN, INS, TAB, and printable paths.
    Refuse semantics: audible blip + cursor resync, no col/line
    advance.
  - **Tests** — `TestBufferOverflow` in
    `tests/integration/test_editor.py` (6 cases) pins both
    halves: `_load_overflow` set/sticky behaviour and per-key
    refuse for printable / TAB / RETURN / INS.  Setup pokes
    `buf_base = BUF_FLOOR` + zero-byte gap directly so the test
    runs in milliseconds rather than fill-loop seconds.
  - **Doc** — `editor.md` § Buffer-full refuse spells out the
    contract and the load-path mechanism.
  - **Cost:** +25 B per production variant (5 × `jcc @reject`).
  - **Test suite:** 3109 passed / 18 skipped.

- [x] ~~Page up/down with shift+cursor or F-keys.~~  ~~Search (ctrl+f
  equivalent via F-key).~~  ~~Goto line number (see `e` command).~~
  **Closed 2026-11-25:** done as v1.1 Phase C (688ffa1) on other keys:
  C=+U / C=+D page, C=+F find, C=+G go to line, C=+T / C=+E top and
  end (editor.md § Find and go-to, § Page, top and end).  `e N` from
  the REPL stays open (§ Planned › REPL).

- [x] **Copy, cut, paste and line swaps in the editor** — done
  2026-11-21 (operator: "the last feature the m65 port really needs";
  both platforms): editor.md § Clipboard and line moves, gap_buffer.md
  § The clipboard in the gap.  Decisions (approved):
  - **P-C-1 Keys.**  C= (MEGA) + B mark, + X cut, + C copy, + V paste,
    + K / + J swap with the line above / below: plain `GETIN` codes
    `$BF $BD $BC $BE $A1 $B5`, the same on both platforms — no
    modifier read (operator: no low-level keyboard code).  CTRL+X / C
    / V reach both too (`$18 $03 $16`), but CTRL+C is RUN/STOP's `$03`;
    C=+CRSR is SHIFT+CRSR and CTRL+CRSR no key; K / J are vi's.
  - **P-C-2 Selection.**  Whole lines, the mark's to the cursor's.  As
    built: the cursor keys and HOME keep the mark, cut and copy use and
    clear it, every other key clears it.  The selected lines are shown
    inverted (operator, 2026-11-21: "block selection needs a visual
    invert of the selected area, not just a marker in the bar"); the
    first build's status-bar `m` is gone.
  - **P-C-3 The clipboard lives below the text** — `[clip_base,
    buf_base)`, the bottom of the gap buffer's region, carried down by
    its growth; cursor moves and inserts never see it.  As first built
    it floated inside the gap (`clip_lo` / `clip_len`, moved out of a
    write's way by rotations, cut free by moving `gap_hi`); the size
    pass moved it (operator, 2026-11-21: the floating clipboard taxed
    every cursor move and insert, ~430 B of the gap buffer's ~1 000).
    On the c64 the workspace's bound is `clip_base` (`workend`, the
    emit gate, `b`, `free:`).
  - **P-C-4 The document wins** (operator): an insert that finds no
    room drops the clipboard and grows into its bytes; a paste, whose
    source it is, is refused instead.
  - **P-C-5** Paste above the cursor's line (it stays on its line);
    cut is copy + delete (`gb_clip_copy`, `gb_delete`), cutting the last
    line adding the clipboard's CR; swaps exchange line contents in
    place by three reversals (`gb_rev`) — no free byte needed.
  - **P-C-6** Editor only; the m65 help popup lists the keys.
  - **P-C-7 The view** after a cut, paste or swap moves as little as it
    can, as the cursor keys move it (operator, a hardware test: a paste
    or a swap down on the bottom row made the cursor's line the top one).
  Escape Analysis (the hardware test of the build before the size
  pass): a swap after a copy and paste reversed a line — the swap's
  cursor moves counted in `ed_tmp`, which `gb_cursor_left` used as
  scratch while a clipboard sat in the gap; gone with the clipboard
  below the text, and caught now by the swaps-with-a-clipboard cases
  and the sequences.  The view's jump was the documented rule
  (`_view_fix`: off-view → top line); the doc now states the least
  move.  Both escaped because every clipboard case began from a load
  on a short text: testing.md Principle 22.
  Sizes (release PRGs): c64-6510 21 164 → 22 479 B, c64-6502 20 816 →
  22 131 B (+1 315; the first build took +2 225, the size pass — the
  clipboard below the text, shared helpers, one key table, the
  selection's bounds computed once — took 926 B off, the view's least
  move added 16); m65 29 250 → 30 704 B.  On the way (operator):
  the m65 code and data windows became one linker area and the help
  text moved to the reserve 3.C000 (`58b4a1c`), so no code is placed
  per window; KCODE stays the cold-code marker.
  Tests: test_gap_buffer.py `TestClipboard`, `TestGbRev`;
  editor_clip.py's matrix (the view on forty lines, swaps with a
  clipboard present) on the c64 (test_editor.py, with the full-buffer
  cases) and m65 (test_m65_source_editor.py); editor_seq.py's seeded
  key sequences against a line model on both.
  (Moved from § Planned › Clipboard and line moves, 2026-11-25.)

- [x] ~~`$09` in source text~~ (done 2026-11-24, v1.1 TAB: `$09` is a
  tab to the editor, the assembler and the REPL, `io_is_blank` /
  `io_is_tab`).  The assembler's whitespace was `$20` and
  `$A0` only (`asm_skip_ws`), and the editor renders only `$A0` as a
  tab, so a SEQ file written elsewhere with ASCII tabs does not read
  as indented source.  Treat `$09` as `$A0` — at load time, or in the
  assembler and the editor.  (The keyboard half — the MEGA65's TAB key
  — was fixed 2026-11-20, 607a880: `io_getc` returns it as `$A0`.)
  (Moved from § Planned › Editor, 2026-11-25.)

- [x] ~~Editor scroll and render tests on the C64: no test drives
  `ed_scroll_down` / `ed_render_line` through screen RAM.~~  (From
  § Planned › Tests and harness.)  **Closed 2026-11-25:** done by the
  clipboard's matrix (a6b2de2, 2026-11-21): editor_clip.py runs on
  the c64 through `ed_handle_key` (test_editor.py's `C64Ed`, the
  screen at `$0400`), its view cases on forty lines scroll down and
  up (cursor keys, swaps, pastes, page up / down) and check the
  rows; editor_seq.py's random sequences check the view after every
  key.

#### Done — Architecture

- [x] ~~**Multi-CPU integration-test parity.**~~  Closed
  2026-04-27.  Implemented as a coarse smoke check
  rather than a full per-CPU re-run of detailed contract
  tests, per the principle's actual intent (proving the
  boot path *executes* on every variant, not duplicating
  per-target contract assertions).  Detailed contract
  tests remain on the canonical CMOS-only `emu` fixture.
  Landed:
  - `cse_prg_per_cpu` fixture in
    [tests/conftest.py](../tests/conftest.py)
    (params=`["6510", "6502", "cmos"]`).
  - `emu_per_cpu` fixture +
    `TestBootsCleanly::test_cold_init_completes` in
    [tests/integration/test_kernel_transition.py](
    ../tests/integration/test_kernel_transition.py) —
    pytest expands to 3 invocations.
  - [doc/testing.md § Principle 18](
    testing.md#principles) clarified to spell out the
    coarse-vs-detailed division of labour.

  All three variants currently pass.  Confirms the
  Phase-24 prediction that the heap-corruption root
  cause was CPU-agnostic; F1 + F2 fixed all three even
  though only CMOS was directly tested at fix time.

- [x] ~~**Triage the 17 cold-init-fragile tests in
  test_kernel_transition.py.**~~  Closed 2026-04-27 as a no-op:
  all 17 tests have been stable green across the F1, F2,
  multi-CPU smoke, and cleanup commits with no per-test
  changes — exactly as the bug entry's prediction table
  forecast.  The fragility was a manifestation of the
  cold-init heap-corruption bug; with the corruption fixed,
  the underlying contracts each test asserts are sound and
  the tests pass cleanly.  No `_minimal_init` rewrites, no
  Pattern A skips, no retentions-with-caveats needed.

- [x] ~~**Retire `src/mn_config.s`**~~ (closed 2026-04-25).
  Removed from `Makefile` (ASM_SRCS + TABLE_OUTS), from
  `dev/mnemonic_tables.py` (deleted dead `write_config_table`
  function and its caller stub; tidied generator-doc comments
  that referenced it), and from `dev/size_report.py`.  Source
  file deleted.  Doc updates: `mn_classify.md` Owned files row
  removed, `architecture.md` Generated-files + L0 leaves listings
  pruned, `testing.md` Principle 12 + per-module tier table
  pruned, `build_system.md` generator outputs row corrected
  (also gained `oplen_tbl.s` which was missing).  Build verified:
  `make tables` clean, `make CPU=6510` produces a 21031-byte
  PRG (was 21287, exactly **−256 B saved per build variant**;
  3051 tests pass, 18 expected skips).

- [x] Relocating startup: done (Roadmap R2, Session 10).

- [x] **PETSCII pipeline unification + expr_eval in line assembler.**
  Phase-level work (~2-3 sessions).  Estimated savings: ~474 B
  CODE + 80 B BSS.  Eliminates the VICII/PETSCII encoding split,
  the `_insn_buf` round-trip, and the duplicate hex parser.  Gives
  the `.` command full expression support (labels, arithmetic) for
  free.  Four steps:

  **Step 1 — Hash encoding: resolved, no work needed.** (Phase 12)
  AND #$1F normalization in `_asm_rd_upper` maps PETSCII
  uppercase ($41–$5A), PETSCII lowercase ($61–$7A), and VICII
  screen codes ($01–$1A) identically to 1–26.  All hash tables,
  fingerprint tables, and T arrays are encoding-agnostic.

  **Step 2 — Switch assembler pipeline to PETSCII + rename.** (Phase 12, done)
  Merged asm_bridge.s into asm_line.s (KERNAL banking, error
  recovery, SP save/restore).  Deleted PETSCII→VICII conversion
  loop.  au_mode.s operates on PETSCII: SC_* constants updated
  (A=$41, X=$58, Y=$59), hex ranges ($41–$46 for A–F).
  Renamed: `al_` → `asm_`, `au_` → `asm_`/`mode_` across all
  source, test, stub, and doc files.  2788 tests pass.

  **Step 3 — Replace mode_parse hex parser with expr_eval.** (Phase 12, done)
  Removed `_au_rd_nib`, `_au_rd_byte`, `_au_is_hex` (-73 B).
  mode_parse calls `_au_read_val` → `expr_eval_nb` (no-banking
  variant).  Operands now accept `$hex`, `%binary`, decimal,
  labels, `*`, and arithmetic.  Fixed `hex_nybble` in expr.s
  to accept uppercase A-F (`ora #$20` case fold; numeric constants
  for portability across ca65 `-t c64` and plain `--cpu 6502`).
  Test framework: asm_core bundle replaces per-module test binaries.
  Pass flag deferred to Step 4.  2797 tests pass.

  **Step 4 — Unify source assembler with line assembler.** (Phase 12, done)
  asm_src.s passes expanded source text directly to asm_line instead
  of pre-evaluating expressions and reconstructing hex.  Removed:
  hex_tab (16 B RODATA), mode detection (#/( flags), expression
  evaluation, hex formatting, suffix copying (~197 B total).
  Local label expansion (.name → scope.name) stays in asm_src.
  Forward-reference handling: pass flag (asm_pass) in _au_read_val
  substitutes asm_pc+2 on pass 0 when symbols are undefined.
  DEFAULT_CPU moved from asm_line.s to main.s init.
  ACC detection in mode_parse hardened: bare 'A' only if followed
  by end/whitespace (not identifier chars like label names).
  2797 tests pass.

- [x] ~~BSS optimization: overlap with `ws_buf`~~ (moot: `ws_buf`
  removed in smart indent rewrite, Phase 15)

- [x] **Back-links for every test file.**  Only 16 of the 44
  Python files under `tests/` carry the `Owner:` line the
  back-link convention requires
  ([README.md § Ownership](README.md#ownership)); the files the
  M65Emu work touched have theirs (CDD audit, 2026-11-17).  Add
  the line (and `Contract source:`) to the rest, owner
  `doc/build_system.md`, or exempt a file explicitly in its row.
  Done 2026-11-17, with the next item: every non-exempt file under CDD
  regime (src/, tests/, dev/, rom/, the Makefile) carries its
  back-link; generated tables, binaries, the two files shared verbatim
  with bbbc64 and the hash-search outputs are exempt in their rows.

- [x] **Ownership audit outside `src/`.**  `dev/audit_doc_owned_files.py`
  checks module docs against `src/` only; nothing checks the Owned
  files table of `doc/build_system.md` (`tests/`, `dev/`, `rom/`,
  fixtures) for completeness, uniqueness or back-links, which is how
  an unclaimed `rom/README.md`, missing back-links and binary rows
  without `back-link-exempt` went unnoticed until the 2026-11-17 CDD
  audit.  Extend the script to every Owned files table and every
  file under CDD regime.  Done 2026-11-17 (`test_audit_owned_files.py`);
  the first run found 14 unclaimed files, 4 files with two owners
  (resolved by owner-of-record: the earlier claim stays, the later one
  became a cross-reference), 82 missing back-links and 2 binaries
  without exemption — all fixed.

- [x] **Historical-marker sweep outside `doc/` and `src/`.**
  `dev/audit_phase_markers.py` (CDD Maintenance item 9) scans `doc/`
  and `src/` only; source comments and docstrings under `tests/` and
  `dev/` are not swept (CDD audit, 2026-11-17).  Add them.  Done
  2026-11-17 (`dev/search/` excepted); of the 40 new hits, 23 stale
  ones were retired, the 17 left are load-bearing (named design
  phases, quoted docs) or the sweep's own patterns.

- [x] Test framework: migrate dasm, expr, repl test binaries to bundle
  pattern or C64Emu integration tests.  Eliminates per-module stubs.
  See testing.md § Test bundle architecture.
  **Closed 2026-11-20:** done — the disassembler runs as the `dasm`
  bundle, `expr` inside the `asm_core` bundle, and the REPL tests on
  C64Emu with the production PRG (testing.md § Test bundle
  architecture).

- [x] Central `zp.s` owning the entire zero-page layout.  (Phase 12, done)
  All 85 ZP bytes defined in `src/zp.s` with `.exportzp`.  13 modules
  migrated from local `.segment "ZEROPAGE"` to `.importzp`.  `asm_vars.s`
  deleted (role absorbed by zp.s).  All test stubs and configs updated
  to link zp.s.  Pure refactor: 0 bytes size change, 2797 tests pass.

- [x] ~~CDD template drift~~ (fixed: moved `### Memory` before
  `**Depends on:**` in 11 module docs; Phase 15 audit remediation)

- [x] ~~Missing module doc: `src/mem.s`~~ (fixed: `doc/modules/mem.md`
  created; Phase 15 audit remediation)

- [x] ~~Missing module doc: `src/loader.s` has no `doc/modules/*.md`.~~
  (fixed 2026-04-25: `doc/modules/loader.md` created during Phase 23
  CDD Maintenance round.)

- [x] ~~debugger.md: all symbol names use `_` prefix~~ (fixed:
  stripped `_` prefix from all symbol names throughout the document
  to match actual exports; Phase 17 CDD Maintenance)

- [x] ~~README: missing `.bas` directive~~ (fixed: Phase 15 audit)

- [x] ~~README: `a` command description says "advances past assembled
  code"~~ (fixed: README now reads "Assemble source from editor
  at current address")

- [x] ~~README: "gap buffer grows down from $D000"~~ (fixed: Phase 15)

- [x] ~~editor.md + memory_design.md: `BUF_END` / gap buffer described
  as `$D000`~~ (fixed: updated to `__CODE_RUN__` in editor.md ×3
  and memory_design.md Design Principle 5; Phase 17 CDD Maintenance)

- [x] Export `LOG_INFO`, `LOG_WARN`, `LOG_ERR` from repl.s so
  consumers (main.s, asm_src.s, disk.s) can import them instead
  of redefining locally.
  **Closed 2026-11-20:** done — `log.inc` defines `LOG_INFO`,
  `LOG_WARN` and `LOG_ERR` for every module that logs.

- [x] ~~Dedup asm_src segment formatter with cmd_info free-line~~
  (fixed: shared `range_line` with two entry points `free_line`
  (suffix "b free") and `seg_line` (suffix "b").  Right-aligned
  5-digit decimal, 1-space gutter.  `s_seg_pfx` removed.  Phase 17)

- [x] ~~Rework `asm_src.s` newline handling~~ (fixed: removed 4
  redundant `jsr newline` calls; `log_close` provides trailing
  newline.  "asm..." line now uses `log_close` instead of bare
  `io_clear_eol`.  `seg_print_save` no longer needs its own
  newline.  Phase 17)

- [x] ~~Global release version: single `VERSION` propagation.~~
  (Phase 19 — done: Makefile generates `build/version.inc`
  per-build; strings.s `.include`s it and composes
  `VERSION_STR` as `"cse v" + VERSION_STRING + " by cr"`.  The
  D64 label format became `cse $(VERSION),01`.  PRG filenames
  stay stable.  See [build_system.md § Version propagation](build_system.md#version-propagation).)

- [x] ~~**The release bundle and the CI**~~ (v0.2; moved from § M65 ›
  The first release, 2026-11-25) — `make bundle`
  gathers both platforms' PRGs as `cse-<platform>[-<cpu>[-exo]].prg`
  and the disk images `cse-c64.d64` / `cse-m65.d81`, each holding its
  platform's default build as `cse`; `.github/workflows/ci.yml` runs
  Tier U + I on Linux without CBM ROMs (`CSE_ROMLESS`), builds the
  bundle as an artifact and drafts a tag's release
  ([build_system.md § The release
  bundle](build_system.md#the-release-bundle)).

- [x] **Full code review.**  Done 2026-11-26 as the v1.1 code review
  (§ v1.1 — plan › Code review; recorded in 55e1c32): every module on
  both platforms, the generators and the harnesses, in eight rounds;
  its cold-init zero-page bug fixed (§ Records › Fixed bugs).  (Moved
  from § Next, 2026-11-27.)

#### Done — Keyboard & input

- [x] Revise RUN/STOP+RESTORE and NMI handling.  (Phase 14, done)
  Permanent NMI dispatcher (`cse_nmi_handler`) at $0318.
  NMI-in-REPL → `cse_warm_screen` (clean screen recovery).
  Internal BRK → `cse_warm_start` (idempotent hard recovery).
  Warm-start re-entry guard prevents infinite BRK loops.
  NMI trampoline no longer corrupts $01.

- [x] ~~C=+CLR/HOME in REPL: clear from the cursor to the end of the
  screen.~~  **Closed 2026-11-25:** obsolete — C= with HOME gives
  SHIFT's code, `$93` (v1.1 Phase C's finding), which is SHIFT+CLR's
  redraw (main.md § REPL mode keys); without reading the keyboard
  matrix (P-C-1: no low-level keyboard code) CSE cannot tell them
  apart.
  (Moved from § Ideas › Keyboard & input.)

#### Done — Features

- [x] PRG load: auto-detect load address from PRG header.
  **Closed 2026-11-20:** done — `l "name" 0` loads a PRG at its own
  header address (README § Disk).

- [x] NMI during `j` user code.  (Phase 14, done)
  `cse_nmi_handler` dispatches on `dbg_running` — user-code
  NMI breaks into debugger immediately via `dbg_nmi_break`.

- [x] Assembler: `a` source-assemble warn+ask when emit
  destination is outside [workstart, workend].  `.org $f100\nlda #0`
  silently writes to KDATA today.  Same risk class as bug 3
  (CSE state corruption during a debug workflow), same gate
  range.  Pattern: per-segment check at `_seg_log_open` time
  (or per-byte at emit time, whichever has the lower overhead);
  if first emit address is out-of-range, prompt
  `;!range / asm? y/n`.  Yes proceeds (user override); no
  cancels the assemble.  This is the only sibling from bug 3's
  sweep judged worth chasing — other footguns (m-poke,
  .-assemble at `@`-set cur_addr, l-to-address) are explicit
  user actions and stay un-gated; the assemble case is special
  because `.org` lives in source code and is easy to typo into
  CSE-shadow ranges without realising.
  *(Demoted from Bugs 2026-04-28: not release-relevant — the
  user can see workmem and is expected to comply.)*
  **Closed 2026-11-20:** superseded — the assembler refuses every emit
  outside the workspace with `;?N: range` (ad3b42c, 2026-11-18).

- [x] ~~**RESTORE-only screen recovery.**~~  (Phase 20 — done
  alongside the warmstart restructure.  NMI in kernel mode now
  routes directly to `cse_refresh` instead of swallowing, so
  RUN/STOP+RESTORE at the REPL gets the user their view back —
  the classic C64 affordance.  Debug context is preserved across
  the NMI.  See [main.md § cse_nmi_handler](modules/main.md)
  and [memory_design.md § Warmstart entry points](memory_design.md#warmstart-entry-points).)

- [x] **The m65 help popup** — done 2026-11-21 (operator's request):
  HELP opens a bordered window over the REPL or the editor with the
  cheat sheet of the REPL commands, the keys, the directives and the
  expressions ([help.md](modules/help.md)).  Decisions (approved):
  - **P-H-1** One 40-column window, the screen's full height, centred
    in the 80-column modes; 37 columns of text.
  - **P-H-2** CRSR ↑/↓ scroll a line (a blip at the ends), HOME to the
    top, HELP / ESC / RUN/STOP close, other keys ignored; it opens at
    the top.
  - **P-H-3** The screen under it saved whole into the directory
    buffer `2.D000` (`REPL_SCREEN` is the editor's); the colour RAM
    untouched.
  - **P-H-4** `src/help.txt` → `src/help_text.s` by `dev/help_text.py`
    under `make tables`; code in KCODE, text in KDATA.
  - **P-H-5** test_help_text.py holds the text to repl.md's commands
    and assembler_syntax.md's directives.
  - **P-H-6** m65 only.
  Found on the way: the ROM's font at `3.D000` (M65Emu's only font)
  is not the one the VIC-IV shows — its lower/upper half has `` ` ``
  and `}` at `$40` / `$5D`; the character ROM at `$FF7E000` has the
  line graphics there, so the border's glyphs are checked at Tier X.
  m65 PRG 27 092 → 29 232 B; the c64 builds unchanged.
  (Moved from § Planned › Help, 2026-11-25.)

#### Done — Size optimization

**Post-Phase-18 optimization sweep.**  Exhaustive three-agent review
after Phase 18 landed.  Ongoing — see commits `7351292` (A),
`fc52046` (B), `8e60b62` (SEI/CLI), `778a1f4` (disk) for progress.
Net so far: ~−80 B across all builds.

*Done:*

- [x] ~~Phase A: repl.s stale TODO comment removed; loader.s
  `copy_pages` + `zero_pages` helpers; debugger.s `dbg_init` /
  `clear_bp_x` unified sweep; repl.s `peek_brk_opcode` dedup.~~
  (`7351292`)

- [x] ~~Phase B: repl.s `pre_userland_run` helper; dasm.s
  `_compute_branch_target` + `_emit_target` helpers.~~  (`fc52046`)

- [x] ~~SEI/CLI guards dropped from mem.s `kernal_bank_in/out` and
  asm_src.s `_bank_in_tmp` / `_bank_out_tmp` — the Phase 18 IRQ
  early-entry + `bank_out_stub` handles IRQ-during-bank-out
  transparently, so the I-flag management is redundant.~~
  (`8e60b62`)

- [x] ~~disk.s `_disk_open_buf` helper for the three SEQ/PRG OPEN
  sites (disk_load_seq, disk_save_seq, disk_save_prg).~~  (`778a1f4`)

- [x] Disassembler opcode table: investigate replacing the
  `aaabbbcc` bit-slice decoder with a compact 256-byte opcode
  lookup table.  Trades CODE (~350 B decode_cc00_mem alone)
  for RODATA (256 B).  Changes the architecture fundamentally.
  **Closed 2026-11-20:** done — slice 1's A4 replaced the bit-slice
  decoder with the generated opcode-map decoder (dasm.md).

- [x] ~~Table-drive `cmd_info`: replace procedural line-by-line
  memory map display with a data table + loop (~50-80 B saving).~~
  (From § Planned › Size optimization.)  **Closed 2026-11-25:** done
  — `i` emits its rows from the `info_tbl_*` tables through
  `info_emit_rows` (since 317e85e), and v1.1 A3's first landing
  (38515f9) moved the body and the tables into KCODE behind a 9-byte
  resident `cmd_info`.

- [x] Promote hot state out of BSS into ZP and out of the hardware
  stack into ZP scratch: `stop_cooldown` and `run_user_pending` in
  the C64 ZP holes (31d097e), `scroll_up` without `pha`/`pla`
  (9af54ce), `.const`'s name in `asm_tmp`/`asm_tmp2` (c3060e2).
  (From § Planned › Size optimization; closed 2026-11-27.)

- [x] `_rtu_body`'s sentinel push tighter: `return_to_userland`'s
  `sta` + `jmp _rtu_body` folded into a `.byte $2C` skip (558a88e).
  (From § Planned › Size optimization; closed 2026-11-27.)

- [x] PRG/SEQ save dedup in `cmd_write` / `cmd_load`: shared
  `parse_ls_args`, `print_op_name`, `compose_disk_name` and the
  `seq_ok_done` / `prg_ok_done` / `disk_done` tails (15752b3).
  (From § Planned › Size optimization; closed 2026-11-27.)

- [x] Disassembler `format_operand` table-driven: a format byte per
  mode and the `_sfx_str` table, 220 → 132 B on the 6510 (2b802a9).
  (From § Planned › Size optimization; closed 2026-11-27.)

*Evaluated and declined:*

- ~~Phase A: cse_exit_to_basic `and #$FD` removal — **false
  positive**.  That bank-out is required so the subsequent COLD_ZP
  reads resolve to the saved RAM copy at $F8DA (under KERNAL ROM),
  not to the ROM bytes.~~

- ~~Phase A: step_next_pc CMOS gating — **already done**.~~

- ~~Phase B: centralize `_bank_in_tmp` / `_bank_out_tmp` into mem.s
  — **false positive**.  They bypass mem.s's flag-gated helpers on
  purpose (asm_src runs inside a batch with `kernal_out = 1`).~~

- ~~Phase B: skipws_ep / skipws_as consolidation — **no net
  saving**.  Wrapper/macro approaches match or exceed current
  size.~~

- ~~Phase B: patch_all / unpatch_all shared skeleton — **load-
  bearing by design**.  The forward/reverse order is a correctness
  contract for overlapping user-bp / step-bp slots at the same
  address: forward-patch saves the real byte first (later slots
  save $00); reverse-unpatch writes the $00s first and the real
  byte last, leaving the user's RAM correct.  Uniform direction
  would corrupt overlapping addresses.~~

- ~~Phase D: editor.s ed_handle_key table dispatch — **not a size
  win**.  ~10-key cmp/bne chain is ~40 B; table + scan loop +
  indirect-jump glue would be ~56 B.  Could be a clarity win paired
  with handler-tail consolidation, but that's a separate refactor.~~

#### Retired 2026-11-27 (TODO clean-up)

Wishes for the test suite that the criterion catalog
([testing.md § What earns a test](testing.md#what-earns-a-test))
retires; a net among them, if still wanted, comes back as an audit in
`dev/audit_doc.py`, not a test.

- ~~**README cross-reference tests**~~ (from § Planned › Tests and
  harness): a doc-vs-repo check as a test (C8); test_help_text.py
  already holds the help text to repl.md's command tables (C5), and
  README-vs-dispatch is CDD Maintenance item 8.
- ~~**Doc-audit Step 5 — examples-as-tests**~~ (from § Planned › Tests
  and harness): a pytest fixture over every fenced block is a sweep
  (C3) and a doc audit as a test (C8), paid against the suite's 60 s
  budget; A8's memory-map scanner would go with it into
  `dev/audit_doc.py` if re-filed.
- ~~**VIC raster counter auto-increment**~~ (from § Planned › Tests and
  harness): harness work for its own sake (C7); CSE needs no raster
  and no test asks for one.
