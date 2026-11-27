# Size Optimization

How CSE looks for bytes, largest yield first.  **Part I**, the yield
ladder, names the classes of slack in the order of the yield the
2026-11 code review measured.  **Part II**, the survey, is how a
[CDD Code Review](README.md#cdd-code-review) round looks for them.
**Part III**, the peephole catalog, holds the instruction-level
techniques, numbered as before (other documents cite them by number).

Work the ladder top down.  The April 2026 optimization rounds applied
Part III across the code, a few bytes a site, and the code was called
optimized; the November review then took 4 112 B off the 6510, five
sixths of it in Part I's classes, almost none of it a peephole
([CDD Log](cdd_log.md), 2026-11-26).  A peephole saves 1–3 B a site;
a second implementation is hundreds.

## Part I — The yield ladder

| Class | The review's yield (6510 PRG) | The question that finds it |
|---|---|---|
| [Second implementations](#second-implementations) | ≈ 1 900 B | Who else does this? Does the other body do it better? |
| [Contract shape](#contract-shape) | ≈ 700 B | What does each caller do right after the call? |
| [Invariants at link time](#invariants-at-link-time) and [dead state](#dead-state) | ≈ 500 B | Can the layout hold this? Who reads this? |
| [Data in place of code](#data-in-place-of-code) | (in the rows above) | Is this a table, or arithmetic? |
| [Layout](#layout) | ≈ 100 B | Can this `jmp` be a branch, or nothing? |
| [Macro cost](#macro-cost) | 497 B (m65 only) | What does this cost at its sites? |
| [The peephole catalog](#part-iii--the-peephole-catalog) | a few B a site | — |

The rest of the review's yield, ≈ 900 B in the editor, mixed these
classes routine by routine (ad5235d, 24880c8).  The commits cited
below carry their measured sizes in their messages.

### Second implementations

Two bodies of one operation: a `.ifdef` pair whose bodies differ in
shape and not only in the machine; a handler per command or directive,
each with its own scanner, prologue and tail; an inline KERNAL or I/O
sequence repeated at its call sites; a special render path beside the
general one.  Each grew for a local reason, and each is invisible to a
per-routine read.

*Find it:* for each routine ask who else does this — grep for the
sequence's distinctive instruction pair; diff the bodies of each
`.ifdef` pair; put the handlers' first and last ten instructions side
by side.  A port leaves this class behind by construction: the new
platform's body gets the better shape while the old one is frozen
([platform_layer.md § Gates](platform_layer.md#gates), *Backport
round*).

*Measured:* one operator engine for both platforms (e24eada, −387 B);
the directives entered past their name, one name lookup, shared tails
(c3060e2, −629 B); one open-string builder and the KERNAL sequences
shared (0916452, −233 B); every row rendered through `ed_render_line`
(b9a23e2, −192 B); the c64's `i` rows table-driven, as the m65's
(9784b27, −115 B); the dispatch straight at the handlers, their
blank skips in `exec_line` (8e6d9a3, −112 B); the shared message
tails (b13b235, −86 B).

*Cost:* a shared body may take a parameter or an index on a hot
path — weigh the cycles (the asm and dasm sweeps' speed gate); a
shared tail must stay within branch reach ([Layout](#layout)).
§ 2, § 11, § 22, § 24 and § 30 are this class at the scale of a few
instructions.

### Contract shape

The interface makes its callers work.  A boolean returned in A that
every caller tests (answer in C, or in N/Z from the last load); a
result stored to a cell every caller reloads (return it in a
register); a flag every caller clears after the call (clear it once in
the callee); a return value nobody reads (drop it); entry variants as
separate procs (fall-through entries, a `.byte $2C` over a two-byte
load); a jump table of `jmp` trampolines (RTS dispatch on the
handlers' addresses − 1); a `jmp` that only selects a variant (an
alias).

*Find it:* for each routine list what each caller does in the three
instructions after the `jsr`; what all of them do belongs in the
callee, what none of them reads goes.

*Measured:* the hex tests answer in C, one pair test (3e63430,
−235 B); `mode_parse` returns the mode in X through one tail (d9b7261,
−192 B); `_asm_emit` returns C = 0, so every zone exit is a bare tail
call (d3a1c09, −47 B); RTS dispatch on the handler table (8e6d9a3);
the classifiers end `eor fp,x / cmp #1` (cdbc153).  § 27, § 31, § 36
and § 37 are instances.

### Data in place of code

Per-case code where one loop over a table would do; per-case strings
where one table with shared suffixes would; a constant field built at
run time where a RODATA template is copied.  And the inverse: a table
that arithmetic replaces.

*Measured:* the dasm suffixes as one NUL-terminated table, the shorter
inside the longer, and `$` printed once (2b802a9, −102 B); the break
panel's tag by `dbg_reason` index (08c8ba6, −98 B); the status bar's
fixed field as a RODATA template, `st_hex4` by arithmetic (26c89b4,
−107 B); `io_puthex2` by arithmetic, `hex_tab` gone (e45a920,
−19 B).  § 23 is an instance.

### Invariants at link time

A run-time check of something the layout already guarantees: a
low-byte compare on a page-aligned bound, a copy loop per block where
the blocks are adjacent, a field-by-field access where the fields are
contiguous.  Make the invariant an `.assert` the linker checks, then
delete the checks — the assert is the documentation and the guard.

*Measured:* `BUF_END` and `BUF_FLOOR` page-aligned by construction,
pinned by an `.assert`: thirteen low-byte compares gone (1b6a72c,
−295 B with `gb_home`); KDATA and KCODE copied as one block, two
asserts pinning the adjacency (c2a4718, −30 B); `mn_c1..c3` read by
one loop over an asserted contiguous block (d3a1c09).

### Dead state

Cells written and never read, a bank set before an access that does
not use it, a count kept for nobody, a guard on a condition a
transfer already decided, a table beside a routine that knows the
answer, and the test-only surface
([testing.md § Test-only surface](testing.md#test-only-surface)).

*Find it:* the Quality Sweep's *write-only cells* technique
([README § CDD Quality Sweep](README.md#cdd-quality-sweep)) and
`dev/audit_test_only.py`; for each `FAR_BANK` or bank store, the next
access through that pointer.

*Measured:* `oplen_tbl` dropped from the 6510 build, which steps by
the disassembler's length (558a88e, −134 B); `dbg_bp_count` and the
stored empty slot (d196f22, −47 B); the `FAR_BANK`s on the command
line and the filenames (74b5445); `kernel_init_sp`, always
`STACK_TOP` (64001c9).  § 28 is an instance.

### Layout

Tails placed beside their densest users, so that `jmp`s become
branches; a routine placed above the one it jumps to, so that the
`jmp` disappears.  Last on the ladder: it saves bytes only after the
classes above have settled what the code is.

*Measured:* asm_src's error tails beside the directive lookup and
`.const` (2851067, −17 B); `@reject` within every key's branch range
in the main loop (961590c).  § 9, § 26 and § 38 are instances.

### Macro cost

A macro's bytes are spread over its sites, where `make size` does not
see them.  `make macro-cost` sums each macro's expansions per release
build and marks a thunk candidate
([platform_layer.md § Gates](platform_layer.md#gates), *Macro cost*).

*Measured:* the m65's `KCALL` was 13 B inline at every site; one thunk
per KERNAL entry made each site a 3-byte call (f03084e, −497 B).

## Part II — The survey

How a [CDD Code Review](README.md#cdd-code-review) round looks at a
module.

1. **Measure.**  `make size` for each build (the module's share),
   the module's listing, `make macro-cost`, `make size-trend` (what
   grew since the last round).
2. **Enumerate** the module's routines, its `.ifdef` pairs, its
   exports and its cells — the survey is an "all of X" task, so the
   list comes before the reading.
3. **Ask the ladder's questions per routine, top down:** who else
   does this, does the other body do it better, who reads this, data
   or code, invariant or check, what does this cost at its sites,
   where does it sit — then Part III's idioms.
4. **Write each candidate with its estimate**, then verify it against
   the live code before acting
   ([README § The CDD Method](README.md#the-cdd-method), *Agent-finding
   verification*): a claim that a routine keeps C needs its body read.
5. **Land one candidate per commit** with its three sizes; prove a
   rewrite by a differential run against the round's base (the same
   inputs through both builds, every output compared) beside the
   goldens and the PRG hashes; keep the hot paths within their speed
   gate (a moved branch can cross a page).
6. **Close the round:** the record in `TODO.md`, the baseline
   re-recorded (`make size-baseline`), a CDD Log entry, and a size
   escape analysis if the round removed more than 5 % of a module
   ([README § Escape Analysis](README.md#escape-analysis)).

## Part III — The peephole catalog

The instruction-level techniques.  Each entry shows the pattern, the
saving and an example from the codebase.  The byte counts of a
before/after comparison were measured when the technique was applied
(most in April 2026) and are historical; the *Used in* lines name the
current sites, which CDD Maintenance item 3 keeps true.

### 1. Tail-call elimination

Replace `jsr SUB; rts` with `jmp SUB`.  Saves 1 byte (the `rts`).

```asm
; before (4 bytes)                ; after (3 bytes)
        jsr _bank_out_tmp                 jmp _bank_out_tmp
        rts
```

Used in: `_emit_word` → `_emit_byte`, `set_cpu` → `expr_add_y`,
`_str_body` → `expr_adv`.

### 2. Extract shared inline sequences

When the same instruction sequence appears 3+ times, extract it into
a subroutine.  Break-even is 3 call sites (the `jsr` overhead = 3 bytes
per site; the subroutine body + `rts` = original_size + 1).

```asm
; before: 6 bytes inline × 3 sites = 18 bytes
        lda $01
        ora #$02
        sta $01

; after: 7 bytes (subroutine) + 3 × 3 bytes (jsr) = 16 bytes
_bank_in_tmp:
        lda $01
        ora #$02
        sta $01
        rts
```

Used in: `expr_add_y` (expr.s; asm_src's line scanner and directives,
the m65's `_ex_flat`), `_word_end` (asm_src.s).  The example's bank
pair is inline again (`BANK_FORCE_IN` / `BANK_FORCE_OUT`): two sites
each are below break-even.

### 3. Downward loop with `dex; bpl`

A loop counting from N-1 down to 0 costs 2 bytes (`dex; bpl @loop`).
An upward loop costs 4 bytes (`inx; cpx #N; bne @loop`).  Saves 2
bytes when the iteration order doesn't matter, or when the data table
can be reversed.

```asm
; before (4 bytes)                ; after (2 bytes)
        inx                               dex
        cpx #5                            bpl @dgt
        bne @dgt
```

Used in: `io_utoa` (cse_io.s; `dec_pow_lo`/`dec_pow_hi` stored low→high
and indexed 4→0).

### 4. Fixed-format output to avoid sizing logic

When the consumer tolerates padding (leading zeros, fixed-width fields),
emit a fixed number of bytes instead of computing the variable length.
Eliminates the length-computation code entirely.

```asm
; before: _count_digits (30 B) + iteration loop (50 B) = 80 B
; after: always emit 5 digits, stub size = constant.  0 B overhead.
```

BASIC `SYS  2062` works identically to `SYS 2062` (BASIC skips the
spaces).  By always emitting 5 characters, the stub's length is a
constant, so the SYS address becomes `asm_pc + constant` — no
digit-count iteration, no `_count_digits` routine.

Used in: `.bas` directive (`emit_bas` emits the 5 characters of
`io_utoa`'s space-padded form, `sec` on entry).

### 5. Merge pass-check into existing register load

When a function needs to check `asm_pass` and also set up a register,
combine them if the check result can serve double duty.

```asm
; before (5 bytes)                ; after (4 bytes)
        pha                               ldy asm_pass
        lda asm_pass                      beq @skip
        beq @skip                         ldy #0
        pla                               sta (asm_pc),y
        ldy #0                    @skip:  jmp inc_pc_size
        sta (asm_pc),y
        jmp inc_pc_size
@skip:  pla
        jmp inc_pc_size
```

The `ldy asm_pass` loads Y with the pass number.  If pass 0, Y is
already 0 — but we branch past the store anyway.  If pass 1, we
reload Y=0 for the indirect store.  Saves the `pha/pla` pair.

Used in: `_emit_byte` (asm_src.s; its workspace range gate sits
between the pass check and the store, also on Y).

### 6. Streaming output instead of collect-then-print

Print results inline as they are computed, instead of collecting into
a table and iterating the table afterward.  Eliminates the table BSS,
the iteration loop, and the index arithmetic.

```
; before: 40 B BSS table + 230 B print loop + 46 B state = 316 B
; after:  7 B BSS state + ~150 B inline print at event sites = 157 B
```

Each segment prints its line during pass 1 as it closes (at the next
`.org` or the end of the pass).  No post-hoc table scan needed.

Used in: per-segment assembly summary.

### 7. Collapse multi-structure output into single structure

When the output format allows combining distinct structures into one,
do so to eliminate the overhead of structure headers and link pointers.

```
; before: 2 BASIC lines (REM + SYS) = 2 link pointers, 2 line numbers
;         separate REM emission branch + SYS emission branch
; after:  1 BASIC line (SYS:REM) = 1 link pointer, 1 line number
;         straight-line emission with optional :REM tail
```

`0 SYS addr:REM text` is one BASIC line.  Eliminates the second link
pointer computation, second line number, and the if/else branch for
the REM-vs-SYS-only case.

Used in: `.bas` directive (single-line `:REM`).

### 8. Register loop counter instead of BSS variable

When a loop counter's lifetime is confined to one subroutine and
the register is free, use X or Y directly instead of a BSS byte.
Saves the `lda`/`sta` memory round-trips (2 bytes each access).

```asm
; before (BSS counter)            ; after (X register)
        lda #0                            ldx #0
        sta _ib_idx               @lp:    cpx _eb_idx
@lp:    lda _ib_idx                       beq @done
        cmp _eb_idx                       txa
        beq @done                         tay
        tay                               lda (expr_ptr),y
        lda (expr_ptr),y                  jsr _emit_byte
        jsr _emit_byte                    inx
        inc _ib_idx                       bne @lp
        bne @lp
```

Used in: `.bas` string copy loop.

### 9. Invert branch sense to eliminate jmp

When a conditional branch goes to a nearby label but the
fall-through path needs a `jmp` to a distant label, flip the
branch condition so the common path falls through.

```asm
; before (5 bytes)                ; after (2 bytes)
        cmp #';'                          cmp #';'
        beq @no_operand                   bne @has_operand
        jmp @has_operand          @no_operand:
@no_operand:
```

Used in: `process_line` operand detection.

### 10. Apply helpers retroactively to old code

When a new helper is created (e.g. `_emit_byte`), audit ALL existing
code for inline patterns that the helper replaces.  Old code written
before the helper exists will still have the inline version.

Used in: `emit_data_bytes`, `_str_body`, `_fill` (`.res`, `.align`)
— their sites all had inline emit+pass-check patterns that were
replaced with `jsr _emit_byte` after `_emit_byte` was introduced for
`.bas`.

### 11. DRY within a module

When the same inline sequence appears twice in one module, extract
it into a local subroutine — even if it's only 2 call sites.  Unlike
cross-module extraction (which adds export/import overhead), within
a module the `jsr` is the only cost.

Used in: `_fill` in asm_src.s, the one fill loop of `.res` and
`.align`.

### 12. Design helpers for maximum reuse

When creating a helper, invest time to make its interface generic
enough to serve all current AND future callers.  A slightly more
general calling convention (e.g. value in A instead of a fixed
BSS location) may cost 1-2 extra bytes in the helper but save
many more across call sites.

Example: `_emit_byte` takes the byte in A, checks `asm_pass`
internally, and advances `asm_pc` and `asm_size` itself.  This interface is generic
enough for every byte the assembler writes — instructions, `.db`,
`.dw`, `.str`, `.scr`, `.res`, `.align`, `.bas` — so one helper is
also the single place the workspace range gate lives.

Counter-example: a helper that reads from `expr_val` directly
would only serve expression-emitting call sites, forcing the
others to set up `expr_val` first or use inline code.

The investment pays compound returns: each new directive or
feature that emits bytes gets the pass-check for free.

### 13. Register as direct character accumulator

When a loop produces a character from a counter (e.g. digit count
→ `adc #$30` → PETSCII), use a register initialized to the base
character code and increment it directly.  Eliminates the separate
counter variable and the post-loop conversion.

```asm
; before (7 bytes init+convert)   ; after (2 bytes init, 0 convert)
        lda #0                            ldy #$30       ; PETSCII '0'
        sta asm_tmp               @sub:   ...subtract...
@sub:   ...subtract...                    iny            ; Y = '0','1',...'9'
        inc asm_tmp                       bne @sub
        bne @sub                  @done:  tya            ; ready to emit
@done:  lda asm_tmp
        clc
        adc #$30
```

**Caveat:** The base value depends on whether leading zeros are emitted
or stripped.  If a post-loop strip phase removes zero-digits, use
`$2F` (one below '0') so stripped positions hold a sentinel.  If all
digits are emitted (fixed-width), use `$30` ('0') so digit=0 emits
'0' correctly.  Getting this wrong produces '/' ($2F) in the output.

Used in: no routine at present.  `io_utoa`, the one decimal
formatter, counts the digit in Y from 0 and converts with
`ora #'0'` (2 bytes), because it stores through Y's other role, the
buffer position.

### 14. Consolidate exit points into shared `@done: rts`

When a proc has multiple early-exit `rts` instructions, replace
them with `jmp @done` (or `beq @done`) to a single shared `rts`.
Combine with a shared `@bad` error handler at the proc tail.

Saves 1 byte per eliminated `rts` minus the `jmp` cost (2 net per
converted site when using conditional branch, 0 net with `jmp`).
The real win is when the shared tail also holds error handling
code that was previously duplicated.

**Caveat on flag-based elimination of `cpy #0` / `cpx #0`:**
Only safe when the Z flag comes from an instruction that operates
on the register being tested.  Safe after: `dey`, `dex`, `iny`,
`inx`, `ldy`, `ldx`, `tay`, `tax`.  UNSAFE after: `cmp`, `beq`/`bne`
fall-through, `adc`, `sbc` — Z reflects the comparison or
arithmetic result, not the register value.

Used in: `process_line` — shared `@done: rts` and `@bad` error tail.
`cpy #0` removed after `dey` (safe); kept after `@wscan` loop exit
(Z from `cmp`, not Y).

### 15. Reuse ZP scratch across non-overlapping phases

When two code paths never execute simultaneously, their ZP scratch
bytes can share the same address.  The 6502's limited ZP is a
scarce resource; overlapping non-concurrent uses maximizes it.

```asm
_as_wsize:  .res 1   ; word size in emit_data_bytes
                      ; reused as scratch in .const, emit_align, etc.
```

Used in: `_as_wsize` (word size, `.res`'s fill byte, `.const`'s name
length),
`asm_tmp`/`asm_tmp2` (instruction scratch, SYS address, close address).

### 16. Extract operator preamble across precedence levels

When a recursive-descent parser has N binary operators at K
precedence levels, and each operator handler starts with the same
setup sequence (advance pointer, skip whitespace, save state, push
left operand), extract that preamble into a shared subroutine.

```asm
; before: the preamble inline at each of 9 operators (6 bytes each)
@add:   jsr _ex_adv_ptr
        jsr skip_sp
        lda expr_wide
        ...push expr_wide, expr_val...
        jsr parse_mul

; after: a 6-byte subroutine + 3 bytes per operator
_ex_op_setup:
        jsr _ex_adv_ptr
        jmp skip_sp

@add:   jsr _ex_op_setup
        lda expr_wide
        ...push expr_wide, expr_val...
        jsr parse_mul
```

**Caveat:** Values pushed onto the hardware stack inside a
subroutine end up *under* the return address.  Either keep the
pushes at the call site (as shown), or use a trampoline that
swaps the return address around the pushed values.

The step after it takes the whole operator path into one routine: the
precedence levels only recognise their operator and pass its index to
a shared `_ex_binop`, which keeps the left operand (pushed with the
operator, so the caveat is met inside the routine), parses the right
operand and enters the operator through an RTS-dispatch table.

Used in: `expr.s` — 9 operators (`& £ ^ + - * / << >>`) across
3 precedence levels (`parse_expr`, `parse_add`, `parse_mul`), one
`_ex_binop` on both platforms (expr.md § The operator engine).

### 17. Extract repeated ZP-to-ZP pointer copies as helpers

When the same `lda src / sta dst / lda src+1 / sta dst+1` copy
appears 4+ times within a module, extract it as a local subroutine.
Each call site shrinks from 8 bytes (ZP) or 12 bytes (absolute) to
3 bytes (`jsr`).

Break-even for ZP→ZP copies (8 B inline):
  subroutine = 9 B; each `jsr` = 3 B; saves 5 B per site.
  Break-even at 2 sites (9 + 2×3 = 15 < 2×8 = 16).

Break-even for absolute-indexed copies (e.g. `lda tbl,x / sta zp`):
  subroutine = 11 B; saves 7 B per site.
  Break-even at 2 sites.

```asm
; before: 8 bytes × 5 sites = 40 bytes
        lda ed_top_ptr
        sta ed_scr
        lda ed_top_ptr+1
        sta ed_scr+1

; after: 9-byte subroutine + 5 × 3 = 24 bytes (the c64 body)
_ed_scr_top:
        lda ed_top_ptr
        sta ed_scr
        lda ed_top_ptr+1
        sta ed_scr+1
        rts
```

Used in: `editor.s` — 5 helpers (`_ed_scr_row`, `_ed_scr_top`,
`_ed_scr_ghi`, `_ed_scr_glo`, `_ed_cur_row`) and their call sites.

### 18. Audit feasibility before applying loop/branch transforms

Not every textbook optimization applies on the 6502.  Before
investing time in a transform, check the constraints:

**Downward loops** (`dex; bpl` replacing `inx; cpx; bne`):
only profitable when the register is a pure counter, not an array
index.  If the loop body uses `lda tbl,x` or `sta buf,y`, reversing
the iteration order changes which elements are accessed first.
Most real loops use the register as an index — the transform
rarely applies in practice.

**Branch inversion** (`bXX+jmp` → `b_inv`): only possible when the
inverted branch can reach the target (±127 bytes).  Cross-module
labels and distant `.proc` entries are usually out of range.
Verify each candidate individually.

Measured (an audit of April 2026): 5 of 8 branch-inversion candidates
were feasible; 0 of 16 downward-loop candidates were profitable (all
used registers as array indices).

### 19. ~~Y=$FF indexed-indirect for adjacent byte read~~ INVALID

**This strategy is wrong.**  `(zp),Y` adds Y as an **unsigned**
offset to the full 16-bit address at `zp`.  With Y=$FF, the
effective address is `ptr + 255`, not `ptr - 1`.  There is no
way to use `(zp),Y` to read backward.

This was applied to `puts_imm` and caused the splash screen
(and all `puts` macro calls) to read garbage for the string
low byte.  Reverted to an explicit 16-bit decrement.

**Regression history:** tried again in a later puts_imm rewrite,
not caught by the existing test suite because no test actually
inspected screen output after a `puts` macro call (log_info / log_err
pass A/X directly to io_puts; TestBlockSize only checked the
block_size variable).  Empirical test via `B` command showed
garbage output → reverted.  `test_puts_imm_reads_inline_word_correctly`
in `test_log.py` now guards this permanently by emitting a known
RODATA string through an injected `jsr puts_imm; .word str; rts`
stub and asserting the string appears on screen.

### 20. Stack replaces BSS for cross-call temporaries

When a value must survive one `jsr` call, `pha`/`pla` replaces
a BSS byte.  Saves the `.byte 0` allocation (1 byte) and often
trades `sty`+`lda` (4 bytes) for `tya`/`pha`+`pla` (3 bytes).

```asm
; before (5 bytes + 1 BSS)          ; after (3 bytes)
        sty @lv                             tya
        jsr some_func                       pha
        lda @lv                             jsr some_func
@lv:    .byte 0                             pla
```

Saves 3 bytes per site (2 code + 1 BSS).  The `pha`/`pla` pair
is also faster (3+4=7 cycles vs 4+4=8 cycles for `sty abs`/
`lda abs`).

Used in: `log_open` — saving the level character across a `jsr io_putc`
call that clobbers Y.

### 21. Branchless boolean via ADC/EOR

Convert a carry or compare result into a 0/1 boolean without
branching.  `cmp #threshold / lda #0 / adc #0` produces A=1
if carry was set (>= threshold), A=0 otherwise.  Follow with
`eor #1` to invert.

```asm
; before (7 bytes)                   ; after (5 bytes)
        cmp #$FF                            cmp #$10
        beq @no                             lda #0
        lda #1                              adc #0
        rts                                 eor #1
@no:    lda #0                              rts
        rts
```

Saves 2 bytes and eliminates the branch penalty.

Not used in the current source: repl.s's hex tests return their
answer in C (`is_hex_at_ptr1`: `cmp #$10` after `_hex_val`), which
needs no conversion at all.

### 22. Extract semantic helpers (compound operations)

Beyond extracting identical instruction sequences (strategy 2),
extract *semantic operations* — named helpers that encapsulate a
meaningful action, even if there are only 1-2 call sites.  The
inline expansion may be 15-30 bytes; the helper body + single
`jsr` is often half that.

Criteria: if the inline code has a clear *what it does* name
(not just *what instructions it runs*), it's a helper candidate.

```
bp_open_slot     — format ";bp N" log prefix           (4 sites)
sym_set_curaddr  — sym_lookup("main") + copy to cur_addr (2 sites)
```

Each helper is 10-15 bytes; each call site shrinks to 3 bytes.
Even at 2 sites the savings are significant because the inline
code is verbose (conditional branches, pointer copies, formatting).

Used in: `repl.s` — the helpers above.  (A third,
`expr_or_blocksize`, went when `+` and `-` came to share one parse:
two sites of one helper are one site of none.)

### 23. Table-driven dispatch replaces cascaded comparisons

When dispatching on N multi-byte keys (e.g. "02","10","c0"),
a scan loop over a packed table beats N×(cmp/bne) chains.
Saves code proportional to N and scales without new branches.

```asm
; one entry per member of the build's CPU set: value, name, NUL
cpu_names: .byte 0, "6502", 0, 1, "6510", 0, $FF          ; c64-6510
```

The table holds only what the build has (`.ifdef` per entry), so it
is the validation too: no companion mask.  One scan loop serves the
parser of both callers; the `u` listing walks the same table.

Used in: `asm_src.s` — `cpu_lookup` for `.cpu` and the REPL's `u`
(one parser and one table where there were two parsers and a pair
table + mask: −40 to −61 B per build, measured 2026-11-19).

### 24. Extract behavioral units, not byte patterns

When looking for extraction candidates, identify *what the code
does* (a semantic operation), not *which instructions repeat*
(a byte pattern).  A gap-buffer traversal always does: skip the
gap if the pointer is at it, then check for end-of-buffer.  That
two-phase operation is the extractable unit — not the individual
pointer assignment embedded inside it.

```asm
; before: 13 bytes inline × 5 sites = 65 bytes
        lda ed_scr
        cmp gap_lo
        bne @no_gap
        lda ed_scr+1
        cmp gap_lo+1
        bne @no_gap
        <assign gap_hi to ed_scr>
@no_gap:
        lda ed_scr+1
        cmp #>BUF_END
        ...

; after: two helpers (skip_gap_scr + check_buf_end) called together
        jsr skip_gap_scr
        jsr check_buf_end
        bcs @eof
```

The two helpers compose into a single logical operation.  Each
call site drops from 13+ bytes to 6+branch.

Used in: `editor.s`'s `skip_gap_scr` with `gap_buffer.s`'s
`check_buf_end` — `ed_render_line` (3 sites), `skip_one_line`,
`ed_render_range`, `ed_scroll_up`, `ed_scroll_down`, `line_vwidth`.

### 25. Swap register roles to eliminate BSS and shuffling

When a loop uses Y for indirect addressing (`lda (ptr),y`) AND as
a counter, the counter must be saved to BSS before each indirect
load and restored after.  If another register (X) is free, swap
their roles: X = counter/index, Y = indirect.  This eliminates
the BSS byte and the save/restore sequence.

```asm
; before (9 bytes per iteration + 1 BSS)
        lda cur_project_name,y      ; Y = filename index
        pha
        txa                     ; X = screen col → Y
        tay
        pla
        sta (ed_scr),y
        tya / tax               ; restore X
        ... inc @fn_idx / ldy @fn_idx

; after (3 bytes per iteration, 0 BSS)
        lda cur_project_name,x      ; X = filename index
        sta (ed_scr),y          ; Y = screen col
        inx
        iny
```

The key insight: `lda abs,x` and `sta (zp),y` can use different
registers simultaneously.  Choose the register assignment that
avoids conflicts.

Used in: `editor.s` — `ed_render_status`'s filename loop (X the
filename index, Y the screen column: no BSS index byte, no
`pha`/`pla` pair); `visual_col` and `line_vwidth` keep the column
in X and take each byte's next column from `next_col` in registers,
so no BSS byte holds it across the call.

### 26. Consolidate exit trampolines within a proc

When a large dispatch proc has N handlers that all end with
`jsr X / jmp @common_exit`, extract the pair into a shared
trampoline label within the proc.  Saves 3 bytes per site
(eliminates the `jsr`, replacing `jsr X / jmp @exit` with
`jmp @X_exit`).

```asm
; before: 5 sites × 6 bytes = 30 bytes
@left:  ...
        jsr ed_status_pos
        jmp @repos

; after: 6-byte trampoline + 5 × 3 bytes = 21 bytes
@left:  ...
        jmp @status_repos

@status_repos:
        jsr ed_status_pos
        jmp @repos
```

Used in: `editor.s` — `ed_handle_key` has `@status_repos`
(5 call sites) and `@edited_repos` (5 call sites).

### 27. Carry-preserving tail-call

When a subroutine does not modify carry (e.g. `INC`, `LDA`, `STA`,
`LDY` — none affect C on 6502), pre-clear carry before the tail-call
`jmp` so the caller receives C=0.  Replaces `jsr SUB; clc; rts` (5B)
with `clc; jmp SUB` (4B).  Saves 1 byte per site.

```asm
; before (5 bytes)                  ; after (4 bytes)
        jsr _asm_emit                       clc
        clc                                 jmp _asm_emit
        rts
```

Key insight: on 6502, `INC` does NOT affect carry.  Verify the entire
subroutine body preserves C before applying.

Used in: none at present — `asm_line.s`'s `_asm_emit` ends with
`clc` itself, so its zone exits are a bare `jmp _asm_emit` (the
pattern's limit: where every caller wants C = 0, clear it once in the
callee).

### 28. Remove no-op mask instructions

When a value is naturally bounded (e.g. 8-bit ZP variable),
`AND #$FF` is a no-op that can be deleted.  Similarly, `AND #SYM_MASK`
where SYM_MASK = $FF.  2 bytes per instance.

```asm
; before (4 bytes)                  ; after (2 bytes)
        lda _st_hash                        lda _st_hash
        and #SYM_MASK                       sta _st_idx
        sta _st_idx
```

Used in: `symtab.s` — 4 instances of `and #$FF` removed (-8 B).

### 29. Dedup through caller-preserving subroutine

When a subroutine is proven not to modify a ZP variable, callers can
set that variable once before a loop of calls instead of re-setting
it each iteration.

```asm
; before: set sym_wide before EACH sym_define call
        lda #1                          ; repeated setup
        sta sym_wide
        jsr sym_define
        ...
        lda #1                          ; redundant
        sta sym_wide
        jsr sym_define

; after: set once, sym_define preserves sym_wide
        lda #1
        sta sym_wide
        jsr sym_define
        ...
        jsr sym_define                  ; sym_wide still valid
```

Prerequisite: trace the called subroutine to confirm it reads but does
not write the variable.

Used in: no routine at present.  `gap_buffer.s`'s `define_ws_syms`
falls through into `update_workend`, which is also an entry of its
own and so sets `sym_wide` again itself.

### 30. Cross-module helper sharing

Export a helper from the module that already computes a value, and
import it in other modules that repeat the same computation.  The
`jsr` (3B) replaces the inline sequence (often 12+ bytes).  No
runtime cost beyond the subroutine call overhead.

```asm
; cse_io.s exports _io_scr_setup (used internally 3×)
; screen.s imports and calls it for cursor_show (saves 9B inline)
```

Apply when: the helper's contract (inputs, outputs, clobbers) is
simple, and the modules are already coupled via other imports.

Used in: `screen.s` — `cursor_show` uses `_io_scr_setup` from
`cse_io.s` (-9 B).  `_col_clamp` shared between `io_putc` and
`io_puthex2` (-6 B).

### 31. Preserve A in predicate subroutines

When a predicate (returns C=1/C=0) only clobbers A on certain
code paths, add a 1-byte register save/restore (`tax`/`txa`) on
those paths so callers skip the `lda (ptr),y` reload after the
predicate returns C=0.

```asm
; _au_is_end: only clobbers A in the '//' lookahead path
; Add tax before lookahead, txa on fall-through (+2 bytes in helper)
; Removes lda (asm_ptr),y reload at 4 call sites (-8 bytes)
; Net: -6 bytes
```

Used in: `addr_mode.s` — `_au_is_end` preserved A when returning C=0,
eliminating 4 reload instructions; since `//` was dropped (2026-11-27)
it has no lookahead, and keeps A on every path.

### 32. Chain 16-bit adds to skip intermediate store

When computing `a + b + c` (all 16-bit), chain the low-byte adds
with a single `clc` instead of storing intermediate results and
reloading.  Exploit known-zero bytes (e.g. base address lo = $00)
to skip one add entirely.

```asm
; entry_ptr: idx×6 + sym_table (where sym_table lo = $00)
        clc
        txa                     ; A = lo(×2), X cached it
        adc _st_nptr            ; + lo(×4) → lo(×6)
        sta _st_ptr
        lda _st_ptr+1           ; hi(×2)
        adc _st_nptr+1          ; + hi(×4) + carry
        adc #>sym_table         ; + base hi (lo was $00, skip)
        sta _st_ptr+1
```

Used in: `symtab.s` — `entry_ptr`'s c64 body, ×6+base with
register caching and chained add (-13 B); the m65 body (×8) shifts
into the high byte and adds the base once.

### 33. PLA+ADC chain for return-address arithmetic

When a subroutine needs to read and bump its own return address
(e.g. to skip inline arguments after a `jsr`), PLA the bytes
directly into A and chain the arithmetic inline: `pla; clc; adc #K`
on the low byte, then `pla; adc #0` on the high byte to propagate
carry.  Combined with `sta` into a ZP pointer and `tay`/`tax`
register-caching (§35), the popped-and-adjusted value serves two
purposes simultaneously — it is both the string-pointer base and
(after another +1 chain) the patched return address for the
eventual RTS.

```asm
; before: pla/sta, pla/sta, arithmetic on ZP, pla/pha reload
        pla                     ; 1 B — ret_lo
        clc
        adc #1                  ; 2 B — +1 to low byte
        sta rp_tmp              ; 2 B — stash low
        tay                     ; 1 B — cache low in Y (see §35)
        pla                     ; 1 B — ret_hi
        adc #0                  ; 2 B — carry propagates
        sta rp_tmp+1            ; 2 B — rp_tmp = adjusted
        tax                     ; 1 B — cache high in X
```

This block is 13 bytes and: pops both return-address bytes, adds a
16-bit constant, stores the result into a ZP pointer, AND caches
both bytes in Y/X for a later re-push.  The absolute-indexed
alternative (`tsx; lda $0101,x; ...; sta $0101,x`) is larger
because each stack-slot access is 3 bytes (`$0101,X` / `$0102,X`).

Used in: `log.s` — `puts_imm` does this twice: once to form
`rp_tmp = str_lo_addr` from the popped return address, once to
push back `str_hi_addr` as the patched RTS target.

### 34. Branchless 16-bit carry propagation with `adc #0`

When adding a small constant to a 16-bit value, the idiomatic
`clc; lda lo; adc #K; sta lo; bcc :+; inc hi; :` uses a branch
for carry propagation.  `adc #0` on the high byte achieves the
same propagation without the branch — 2 bytes saved, same cycle
count, straight-line code (also easier to read).

```asm
; before (11 bytes, branchy)          ; after (9 bytes, branchless)
        clc                                 clc
        lda lo                              lda lo
        adc #K                              adc #K
        sta lo                              sta lo
        bcc :+                              lda hi
        inc hi                              adc #0
:                                           sta hi
```

Works because ADC adds `A + operand + carry`; the carry flag
surviving the first ADC naturally becomes the +1 (or +0) on the
high byte.  Only applicable when you want the carry to propagate
into the next byte — which is the whole point of multi-byte add.

Used in: `log.s` — `puts_imm` does `adc #1` on ret_lo then
`adc #0` on ret_hi, twice, to advance past its inline argument.

### 35. Register-cache via `tax`/`tay` to span arithmetic

When a value needs to survive a sequence of register operations
that would otherwise clobber it, stash it in X or Y with a
single-byte transfer.  `tay` / `tax` are 1 byte each, vs. 2 for
`sta tmp` + 2 for `lda tmp` later.  Works as long as the spanning
code doesn't also need the donor register.

```asm
; before (6 B: stash to ZP, reload)   ; after (2 B: stash to reg)
        sta @low                            sta dst1
        ; ...arithmetic on A...             tay                 ; cache
        lda @low                            ; ...arithmetic on A...
        ; ...reuse low...                   tya                 ; recover
```

Pairs naturally with §33 and §34 when you're producing a value
that needs to go to BOTH a ZP slot AND be usable later in a
different position: `sta rp_tmp; tay` is 3 bytes and leaves the
value in Y for a subsequent `tya` (1 byte) without a reload.

Used in: `log.s` — `puts_imm`'s first arithmetic pass caches the
low byte of `str_lo_addr` in Y and the high byte in X via
`sta rp_tmp; tay` / `sta rp_tmp+1; tax`, so the second +1 pass
can begin from registers with no ZP reloads.

### 36. Pop-trick error escape (two-level RTS via `pla pla / jmp`)

A helper that detects a fatal-but-recoverable error condition can
"escape" both itself AND its caller in one shot by popping its
own return address off the stack and tail-jumping to a logger.
The logger's `rts` then pops the caller's return address — landing
control at the caller's caller, skipping the rest of the caller's
body entirely.

```asm
; helper (10 B body after the scan)
@err:   pla                     ; discard caller-return lo
        pla                     ; discard caller-return hi
        lda #<str_msg
        ldx #>str_msg
        jmp log_err             ; log_err's rts pops two-deep
@ok:    rts

; caller (3 B per site — no abort branch needed)
        jsr helper              ; on err: never returns
        ; ...success-only code follows...
```

vs. the conventional flag-return ABI:

```asm
; helper
@err:   lda #<str_msg
        ldx #>str_msg
        jsr log_err
        sec
        rts
@ok:    clc
        rts

; caller (5 B per site)
        jsr helper
        bcs @abort
        ; ...success...
@abort:                         ; usually rts or jmp shared exit
```

**Saving:** ~2 B per call site (no `bcs <abort>` branch, no shared
abort target needed).  Helper itself is roughly the same size.

**Stack contract (encode in the helper docstring AND in the
optimization-doc section that catalogues each use):** the caller
must be exactly one `jsr` deep from the desired escape point.  In
CSE, "the desired escape point" is `main_loop`'s call to
`exec_line` — so all callers must be top-of-handler-chain
(entered by `exec_line`'s RTS dispatch, which leaves no frame).  A nested sub-proc cannot use the trick — the
pla/pla would discard the wrong frame.

Used in: `repl.s` — `_require_eoi_or_err` is the trailing-garbage
check after expression parsing.  Direct callers: `@h_col`,
`@h_calc`, `cmd_mem` (two sites: `@dump`, `@ed_done`), `cmd_disasm`,
`cmd_brk` (two sites: `@clear_all`, `@delete_one`).  Indirect
callers via `try_expr_or_err` (which tail-jumps to
`_require_eoi_or_err` on success — the `jmp` preserves the same
stack shape as a direct call): `@h_at`, `@h_j`, `@h_pm` (`+` / `-`),
`@h_blk`, `cmd_step`, `cmd_brk`.  All top-of-handler-chain.

The `try_expr_or_err` wrapper exists because the pattern
`jsr try_expr / bcc @skip / ldy #0 / jsr _require_eoi_or_err`
repeated at enough call sites (5) that folding parse+EOI into one
call saved 13 B net (5 sites × 5 B − 12 B wrapper body).  See §
"Parse-and-check fusion wrappers" below.

### 37. Parse-and-check fusion wrappers

When a group of call sites all follow the same parse-then-check
pattern — each pays the call overhead for TWO helpers where ONE
wrapper + tail-call chains them naturally — fuse the two calls
into a single wrapper.  The wrapper's tail-call to the second
helper preserves the stack shape, so any stack contracts of the
second helper (e.g. optimization.md § 36's pop-trick) continue
to hold for callers of the wrapper.

```asm
; before (5 B per call site × N sites)
        jsr try_expr
        bcc @skip
        ldy #0
        jsr _require_eoi_or_err
        ; success path

; after (0 B per call site — subsumed into wrapper call)
        jsr try_expr_or_err     ; 3 B — replaces jsr try_expr
        bcc @skip               ; 2 B — same as before
        ; success path

; wrapper (12 B body)
.proc try_expr_or_err
        jsr try_expr            ; 3 B
        bcc @r                  ; 2 B
        ldy #0                  ; 2 B
        jmp _require_eoi_or_err ; 3 B tail-call
@r:     rts                     ; 1 B
.endproc
```

**Saving:** `N × pattern_cost − wrapper_body`.  Breakeven: 3 sites
for the 5-B pattern above (3 × 5 = 15 > 12).  Linear saving past
that.

**Stack-contract preservation:** if the second helper uses the
pop-trick (§ 36), the wrapper's tail-`jmp` leaves the stack
identical to what a direct `jsr <second_helper>` from the outer
caller would produce.  So wrapper-callers inherit the original
stack contract verbatim.  Document the chain clearly in both the
wrapper's docstring and § 36's "Used in" entry.

Used in: `repl.s` — `try_expr_or_err` chains `try_expr` → (on
success) `_require_eoi_or_err` tail-call.  Callers: `@h_at`,
`@h_j`, `@h_blk`, `cmd_step`, `cmd_brk`.

### 38. Reorder procs so a `jmp` becomes a fall-through

When a routine ends in `jmp foo` and nothing else needs to sit
between it and `foo`, place it directly above `foo` and drop the
jump.  Saves 3 bytes per collapsed jump.

```asm
; before (3 B)                      ; after (0 B)
cse_refresh:                        cse_refresh:
        ...                                 ...
        jmp main_loop_top                   ; falls through
        ...                         main_loop_top:
main_loop_top:
```

**Survey checklist.**  When surveying a code region, list the
adjacent-proc candidates explicitly: for each `jmp` to a label in
the same segment and module, ask whether the two could be
neighbours.  The pass is easy to skip, because the saving sits at a
proc *boundary* that a per-proc read never looks at; the Phase-24
init survey missed this one on its first pass.  A fall-through
makes the order load-bearing, so say so in a comment at both ends.

Used in: `main.s` — `cse_refresh` falls through into
`main_loop_top`.
