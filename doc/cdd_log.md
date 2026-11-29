# CDD Log

Self-review of how the CDD System (Method, Corpus, Maintenance,
Escape Analysis, test framework) served each milestone.  Per
[glossary § CDD Log](glossary.md) and the full process spec at
[README § CDD Log](README.md#cdd-log): distinct from the CDD
Report (which summarises *what* changed) and from Escape Analysis
(which reacts to a single escape) — the Log evaluates the *system
itself* against the lived experience of the session.

**Cadence.**  One entry per milestone, alongside CDD Maintenance.
Mid-milestone entries are permitted when a session surfaces
significant methodology friction worth capturing at the moment.

**Entry shape.**  Four sections — *What worked* / *What didn't* /
*Suggested amendments* / *Closing summary* — per
[`templates/cdd_log_entry.md`](templates/cdd_log_entry.md).
Existing entries (Phase 25 / 26) predate the template and use
slightly different shapes; retro-conform pass is a CDD Maintenance
task, not a precondition for the template.

**Amendment flow.**  Suggested amendments land in
[`TODO.md` § CDD amendments pending](TODO.md#cdd-amendments-pending)
under their tier subsection (A / B / C).  The next CDD Maintenance
round triages and lands or defers each.

**Handovers.**  Session-bridging Handovers
(see [README § CDD Handover](README.md#cdd-handover)) live in the
project's working area, separately from this Log.  This Log is
per-milestone, the methodology's own retrospective; the Handover
is per-session, the project's working state recap.

**Newest entries on top.**

---

## v1.1 release (2026-11-29)

The milestone's close: `main` fast-forwarded to `dev` (280 commits
since v1.0, 2026-11-24 … 2026-11-29), the tag `v1.1`, the release
bundle through CI's draft release, published by hand after the
[pre-flight](build_system.md#release-pre-flight).  Sizes 6510
20 214 B, 6502 19 939 B, m65 29 601 B (budgets 79 / 78 / 116 blocks);
suite 1 540 in ~58 s, Tier X 41 on both ROMs.  The operator released
over [TODO § Pre-release](TODO.md#pre-release)'s open test gaps, two
latent items and the doc leftovers.

### What worked

- The six-item pre-flight held as written and took minutes: the
  fresh-worktree first-run build on make 3.81 — the one item that
  could have bitten — built both platforms to the same bytes.
- Release day still ran full CDD cycles (HOME / CLR, Code review 3,
  the pre-release bug batch) without the pre-flight having to be
  redone beyond the suite each time.
- The pull request's body as the changelog, amended at every push,
  meant the release notes existed before the tag — and the rule
  "omit fixes for bugs that never shipped" was applied against v1.0's
  source, commit by commit, not from memory.

### What didn't

- The release item named "every item of § Pre-release" as its
  precondition, and § Pre-release's own rule sends deferred items to
  § Planned or § Ideas.  Neither held: eight items (test gaps, two
  latent, doc leftovers) were released over and left in place, because
  moving them on release day is mechanical work with no gate behind
  it.  The record says so in the section's intro instead.
- The hardware walk of the last commits stayed partial: the device
  ran 12b76ab and 17cccbf today, driven by the operator's typing
  alone (no screen read-back without a USB adapter).

### Suggested amendments

- **Tier C:** § Pre-release's deferral rule should allow the open
  items to stay as the next release's queue when the operator releases
  over them, the release recorded in the section's intro — the shape
  used here.  Lands at the next Maintenance round.

### Closing summary

v1.1 is tagged with the record in the tag; the next cycle starts from
§ Pre-release's queue and the hardware walk.

## Code review 3 — the pre-release changes (2026-11-29)

Operator-invoked ("Activate the code review skill for the changed
files"; "Go, all four") on the source changed since Code review 2:
the write guard, the editor's capped column and find position, the
m65 cursor read-back and the pre-release bug batch.  A single-scope
round by the lead, no worktree agents; −16 / −16 / −22 B, the 6510
from 2 B to 18 B under its 79 blocks.  No module lost 5 %: no size
escape.  Record: TODO § v1.1 — plan › Code review 3.

### What worked

- **A fix's new helper is a review's first lead.**  Three of the four
  items were the fixes' own helpers met by older code that did their
  first half (`_cap_col` against three `visual_col` stores) or their
  whole (`PR_POS` stored twice).  A fix adds a body; the next look asks
  who already did part of it.
- **verify.sh per commit** caught nothing this time and cost a minute.

### What didn't

- **Estimates by instruction count missed the zero page.**  E1's three
  stores were 2-byte ZP stores on the C64, not 3: −6, not −9.  E4's
  front needs its own test: −3, not −8.  The survey should read the
  listing's bytes, not count instructions.
- **verify.sh is zsh** (`${(s:;:)…}`); `bash verify.sh` fails at once.
  The skill's text should say how to run it.

### Suggested amendments

- None for the Corpus.  The skill's cse.md: run verify.sh with zsh;
  estimate from the listing's bytes.

### Closing summary

Four commits (8411405, fc8671c, 12bd328, 098c236), each clean-verified;
PRGs 20 206 / 19 931 / 29 589 B; budgets and floor unchanged; the size
baseline re-recorded.

---

## CDD Maintenance and Quality pass at the v1.1 close (2026-11-29)

Operator-invoked: "One final CDD Maintenance and Quality pass."  The
Maintenance items 1–11 and a Quality Sweep on four lenses, as nine
read-only provers on Opus, each in its own scratch directory, after
the lead's own items (the audits, the ownership walk, the size trend,
the test-only surface, the historical markers: all clean; the size
trend quiet, its baseline reset by Code review 2 the same day).  Every
finding was verified before use — by a rerun of the prover's probe,
a read of the code, the maps or `git log` — and every release PRG
stayed byte-identical (rebuilt and compared).

**The provers.**  Item 3 in three slices (the docs the code review
and the day's features rewrote: screen / hilite / help / cse_io / zp /
platform layer; debugger / main / mem / breakpoints and the contract
docs; repl / editor / dasm / addr_mode / asm_src / assembler syntax);
item 8 with every runnable README example run live on both platforms
(~220 inputs); items 5, 6 and 10 with the status/structure lens; and
three sweep lenses — *source-first edge-probe* (the REPL's new
argument parser; the editor, the help popup and the lexer), *contract*
(the 26 commits of Code review 2 against their callers), and a
*depth-first read* of screen.md, the doc the round rewrote most.

### What worked

- **The edge probes found what no doc slice could.**  Three severe
  bugs, all live: the MEGA65's write guard leaves CSE's own page
  `0.1F00` writable (`m $1f00` then a `j` hangs); find and END put the
  editor's cursor past the line cap, and on the C64 the idle cursor's
  XOR flips a byte of the user's program; a MEGA65 program's output is
  overwritten when the prompt is not on the bottom row (found by the
  README run, the one transcript that started after an `x`).
- **Lenses stayed disjoint.**  Fidelity found clobber lists, callers
  and counts by the dozen (`_io_col` in six lists, `rp_tmp`, the
  KCODE size, `theme_defaults` 12 → 16); the status lens found two
  TODO entries whose heads a later edit had deleted — an open bug
  glued into a closed one, invisible to every audit; the contract
  lens re-measured the code review's own claims and corrected three
  (the newline's +23 is `scroll_up`'s, the m65 stack figure's test,
  the survey's accuracy); the deep read found the accent rule wrong
  for backgrounds 16–255.
- **Verify before filing, still.**  One hypothesis became a bug by
  reading (the m65 resume's first instructions take a kernel NMI with
  the breakpoints patched) and is filed as confirmed by reading, not
  live; one was marked unreached (a refused undo that drops the
  clipboard needs a poked record) and is filed as "reach first".

### What didn't work

- **The milestone's own record had errors the same day.**  The Code
  review 2 entry, written hours earlier, claimed the survey "within
  1 %" and "no gate miss": the m65 landed 10–25 % past the survey, and
  mem.s's −27 % was Phase 18 code the first review read and kept — a
  lens miss, now in the analysis.  A record's numbers want the same
  check as a doc's.
- **TODO edits that cut across entry boundaries.**  Two commits of the
  day replaced a block that ended on the next entry's first line.
  Nothing gates the shape of TODO's entries; a `**`-parity check found
  both.

### Suggested amendments

- **C9 (tier C).**  `dev/audit_doc_structure.py` checks TODO.md's
  entries: every `- [ ]` / `- [x]` line opens a bold head, and every
  bold run closes in its entry.  Motivating evidence: the two lost
  heads (dd17e6e, ce35b5a).
- **A18 (tier A).**  A contract row that says "No" — a region, a
  register, a state the program may not touch — gets a test that a
  command which writes memory refuses it.  Motivating evidence: CSE's
  own page, listed "No" in userland_contract.md § On m65 and writable
  by four commands.

### Closing summary

Fixed inline: about 90 doc and comment defects across 31 files (the
module docs of the slices, the contract and memory docs, README,
glossary — ten new entries: theme, highlighting palette, help popup,
address argument, block budget, runtime floor, boot stub, theme
hand-off, quit marker, zp_exchange — two test comments, the stale
source comments of screen.s, debugger.s, repl.s, editor.s, hilite.s,
addr_mode.s, breakpoints.s, run_state.inc, zp.s), TODO's two lost heads
and its closed or stale items, the Code review 2 record's claims.
Filed in TODO § Bugs: eleven behavioural defects (three severe: the
m65 write guard, the editor's cursor past the cap, the m65 program
output; then the m65 resume's NMI window, the m65 SP `$24–$28` break,
the refused copy's mark, the refused undo's clipboard, the one-byte
save line, the frame wrap, the accents above background 15 joined to
the `pet_colour` entry), two decisions (`C`'s repaint, the all-flat
assembly's save line), one test gap (the editor's sequence model) and
the doc leftovers.  Still open before v1.1: those bugs, the hardware
walk, the merge (pull request cr/cse#2), the tag.

---

## Code review 2 — the v1.1 milestone gate (2026-11-29)

Operator-invoked ("Do the code review gate" … "Go, all rounds") after
`make size-trend` fired on 2026-11-28 (m65 +6.4 % since the 2026-11-26
baseline: screen +97 %, hilite new, help +49 %, debugger +21 %, main
+12 %).  Three read-only survey agents measured rounds A (screen) and B
(hilite, help) in scratch trees and estimated C (debugger, main) from
listings; the delta stood in TODO for the operator's go.  Then three
worktree agents on Opus, one a round, each commit landed alone on
`dev` by the lead with the block check, clean-built and checked in a
scratch tree (26 of 26), the suite, Tier X and the audits at the close.
Measured −155 / −160 / −578 B (the survey −154 / −157 / −500); budgets
79 / 78 / 116 blocks; both C64 builds won a runtime page.  Record:
[TODO § v1.1 — plan › Code review 2](TODO.md#code-review-2--the-milestone-gate-operator-2026-11-29).

### What worked

- **The trigger did its job.**  hilite, help and the m65 debugger, the
  modules the round shrank most, were written or reshaped after the
  2026-11-26 baseline; item 11 fired at the first Maintenance round
  after it and the review followed within a day.  No gate miss in the
  size escape analysis; one lens miss of the earlier round — mem.s's
  four ZP copy loops, from Phase 18, read and kept on 2026-11-26
  (corrected in the analysis by the Maintenance pass of the same day).
- **Survey first, go second.**  The measured survey (A and B built in
  scratch trees, their tests green) made the operator's decision a
  reading of numbers.  The landed figures matched the survey on the
  C64 and beat it on the m65 (A −164 → −184, B −159 → −199); C's
  estimate from listings (−177 → −195) was as close as the measured
  ones.
- **Differential runs against the base, not tests alone.**  A's 572
  screen states × 320 DMA jobs and C's 71 680 step cases ran against
  the base build after every landing; the suite's goldens could not
  have told a changed DMA option order or a shifted step slot from a
  pass.  The `C` command's twelfth-byte overrun (`$FF` into `sj_opt`)
  came out of A's differential, not out of any test — it is fixed in
  the same round (c85b9df) and no test pinned the cell.
- **One commit a landing, with the block check.**  Two surveys' worth
  of estimates landed as 26 bisectable commits; land.sh's one conflict
  (three comment lines in cse_io.md, help.md and cse_io.s, A against
  C's main.s) was resolved in place and verified again.
- **Stack budgets re-measured before the shape changed.**  C's
  `main_loop` as a called iteration puts the key handlers 2 B deeper;
  the break path's depth was measured first (C64 36 → 38 B,
  TestKernelStackBudget; m65 32 → 34 B, test_m65_repl.py; the budget
  64) with the deepest line 188 → 190, and the contract doc updated
  with them.

### What didn't work

- **Worktrees cut from `main`.**  The harness cuts an agent's worktree
  from `main`, not from `dev`'s base; the briefs had to say "fast-forward
  to the base first" and one agent lost a build to a stale tree
  (make's second-granular mtimes after `git stash pop`: `touch` the
  sources).  Recorded in the skill's reference.
- **The retired speed gate.**  Three agents looked for
  `test_golden_asm_dasm.py::test_speed_within_golden` because the
  skill's reference still named it; the test-suite round of 2026-11-27
  had retired it.  The agents measured instruction counts from the
  emulator instead — which is how the step's +37 instructions and the
  newline's +23 were seen at all.  No cycle gate guards the hot paths
  today; the reference now names the loops to keep level by reading
  the listing.
- **`rm -rf build/release` refused.**  The clean-verify's first step
  was denied by the permission classifier; `touch src/*.s src/*.inc`
  and a rebuild served.  verify.sh should take that route itself.

### Suggested amendments

- **C8 (tier C).**  A module written fresh ends its first phase
  *structural review pending*, as a port does; the Code Review round
  that reads it whole clears the line.  Filed in TODO § CDD amendments
  pending.
- **The skill's cse.md** (not a Corpus amendment): the speed gate's
  retirement, the current budgets and the worktree base — updated
  2026-11-29.

### Closing summary

Landed: 26 review commits (B 8, A 10, C 8), the budgets 80 / 79 / 118
→ 79 / 78 / 116 and the C64 runtime floor `$8C00` → `$8D00`
(d673728), the size baseline (5c92dec).  PRGs 20 347 / 20 079 /
30 147 → 20 192 / 19 919 / 29 569 B; hilite 332 → 275, help 619 →
477; the C64 BSS −129 (`kernel_zp_buf`, `step_save`).  Behaviour
byte for byte by the differential runs; cycles: steps slower by the
table dispatch, the m65 scrolling newline +23 (`scroll_up`), `hl_row`
faster.  Found and fixed:
the `C` overrun.  Filed: `C`'s foreground 16–31 past `pet_colour`,
seven deferred items each verified against the landed tree, amendment
C8.  Still open before v1.1: the hardware walk (the MEGA65 is on
831a8df), the merge of `dev` into `main`, the tag, `make bundle`.

---

## CDD Maintenance and Quality Sweep after Phase V (2026-11-28)

Operator-invoked: "Do a CDD Maintenance and Quality pass.  No
shortcuts."  The Maintenance items 1–11 (README § CDD Maintenance) and
a Quality Sweep on four lenses, as ten read-only provers on Opus, each
in its own scratch directory, plus the lead's own items; every finding
verified against the live source, the maps or a rerun of the prover's
probe before it was applied or filed.

**Maintenance.**  Items 2, 4 (links), 6 (part), 7, 9 and 11 by the
lead and the audits; item 3 (doc-code fidelity) by four provers over
all 25 module docs and the platform layer and configs; items 4 (the
prose), 5 and 8 by one; 6, 9 and 10 by one.  The size trend (item 11)
fires — build +5.5 %, screen +97 %, hilite new, debugger +21 %, main
+12.6 % — and widens § Next's Code Review round to debugger.s and
main.s.

**The sweep's lenses.**  (S1) *reader / completeness*: every worked
example run live on both builds (~120 runs), three task-driven cold
reads, terminology against code.  (S2) *tests-as-corpus*: the session's
new tests read against their asserts and clauses, the rest by three
sub-readers.  (S3) *cross-doc fact clusters*, *phantom constants* (the
source comments, which no audit covers) and *write-only cells* from the
three builds' debug info.  (S4) a *depth-first deep read* of
userland_contract.md, the document today's eleven commits edited most.

### What worked

- **Disjoint lenses, disjoint yields, once more.**  Fidelity found
  stale clobbers, sizes and callers by the dozen; the live runs found
  the far-branch example that fails on the MEGA65 and the README's
  stale memory banner; the deep read found the contract contradicting
  itself (CSE "hooks by chaining" — it takes the entries over; the m65
  stack ceiling measured 188 B, not the 208 B extrapolated from the
  c64); write-only cells found three dead stores; tests-as-corpus found
  gates that cannot fail.
- **The fresh edits are where the residue is.**  The border's own
  commits left the most findings: `brk_stub`'s m65 address written as
  `0.1FFE` (it is `0.1FFD`) in two places, the BORDER segment missing
  from eleven doc sites, the runtime-floor gate and the
  no-self-modifying-code guard both still reading CODE as the
  runtime's start — 053ddef's Step-5 miss, found by two provers
  independently.
- **Verify before applying, still.**  One prover finding was refuted by
  an audit (debugger.md's Depends-on listing names that reach it only
  through the `FAR_USER` / `KCALL` macros); the m65 stack figure was
  re-measured by the lead before the contract changed.

### What didn't work

- **The prover limit.**  One prover was stopped by the usage limit
  and resumed from its transcript; its sub-readers left four test
  files unread (filed).
- **The lead's own batches.**  Long multi-file edit scripts aborted at
  their first mismatched sentence and left a half-applied tree twice;
  `git status` and a re-read before each retry kept it straight.

### Suggested amendments

- **A3 (tier B).**  After a change that adds a segment or moves the
  first one, grep the tests for the segment names they read from the
  map (`"CODE"`, `CODE|RODATA`): two gates silently kept the old model.
  This is *Old-fact grep* applied to tests; recorded here as a cautionary
  example for it, not as a new rule.

### Closing summary

Fixed inline: about 120 doc and comment defects across 30 files, the
runtime-floor gate and the self-modifying-code guard (BORDER), the m65
test link's base-page bound (`$A8` → `$A0`).  Every release PRG
byte-identical.  Filed in TODO: four behavioural bugs (the editor's
refused operations change state; `.res nosuch, 1` counts twice; the
`#` comment rule the docs disagree on; a failed assembly's fill), the
m65 `;!stk` threshold, four dead cells or stores, two probes (c64
RS-232 under CSE; a false `;!map` with the ROM over block 7), the
tests-as-corpus list, the leftover doc work, the code review's deferred
list, two amendments of the first border review.  Refuted: the m65
assembler's deepest line reaching the KERNAL's page-1 cells.

---

## The border re-reviewed (2026-11-28)

Operator-invoked right after Phase U: "Re-review the new borderland.
Consistent?  Correct?  Complete?"  The same shape as the first review
— a lead trace and three unanchored reviewers (c64 border, m65 border,
doc-vs-code), the reviewers given the code and the contract, not the
lead's conclusions — and every finding reproduced by the lead on
C64Emu / M65Emu or read in the live source before it counted.  The
programme is TODO § Phase V.

### What worked

- **Unanchored reviewers on a border the lead had just built.**  The
  lead's own trace found three things (the m65 `INMI` window, the
  cooldown gap, the stale map after `;!map`); the reviewers found the
  four severe ones, all older than Phase U and all outside what the
  first review had traced: the C64's `$01` = `$37` at a break (CSE's
  own code under BASIC ROM), the resume with I clear, the KERNAL's
  vectors beyond `$0314–$0319`, the m65 entry without a hold.  A
  reviewer who starts from the contract reads "what may a program do
  at a break" and tries it; the author reads the code paths.
- **Reproduce before it counts** (README § The CDD Method,
  *Agent-finding verification*): every reviewer finding was re-run
  from its probe or re-read; all held.  One predicted symptom (the
  cooldown's editor toggle) did not show on M65Emu — because the
  model does not scan the keyboard — and is filed as the mechanism
  with the symptom for Tier X, not as "not reproduced".
- **The probes are kept** in the scratchpad per reviewer and named in
  TODO's items, so the Phase V session starts from a running
  reproduction, not a description.

### What didn't work

- **The model's safety filter.**  Two reviewers' briefs (interrupt
  handlers, vectors, "the program's handler runs CSE's bytes") were
  stopped by Fable 5.1 mid-read; the relaunch on Opus went through.
  Rule for this project: review agents run on Opus.
- **A rate limit** stopped one relaunch; it resumed from its saved
  transcript.  Both cost an hour of wall-clock; no work was lost.
- **The first review's blind spot is now visible:** it traced the
  code's paths and the m65 adaptations, and never asked what a
  *program* may legally do to the machine before a break ($01, the
  vectors, the stack's page).  The first review's own charter was
  narrower ("its recent fixes and m65 adaptations"), but the finding
  that CSE's code lies under BASIC ROM has been true since the C64
  build grew past `$A000`, and no test ever ran a program with the
  stock `$01`.

### Suggested amendments

- **A1 (tier B).**  A review of a kernel/user border includes a
  "hostile legal program" pass: for every machine resource the
  contract leaves to the program (banking, vectors, the stack's page,
  interrupts), a probe that sets it to a legal-but-unusual value and
  breaks.  The first review had none; the second found four severe
  defects with it.
- **A2 (tier C, this project).**  Review agents run on Opus
  (`model: "opus"`); the briefs' vocabulary trips Fable 5.1's filter.

### Closing summary

Phase U holds; the border does not.  Phase V (TODO) carries eleven
items with their evidence, desired state, decisions and cost; V1–V3
are crashes a common program idiom or a keypress provokes, V4 is the
operator's design decision (swap the KERNAL's whole vector table, or
forbid changing it), the rest are small.  Nothing in the code changed
in this round.

**Addendum — Phase V executed (2026-11-28, 053ddef..).**  Eleven
cycles, one commit each.  Sizes: 6510 20 376 → 20 380 B, 6502 20 108
→ 20 112 B, m65 29 864 → 29 908 B, every build in its block; the suite
1 471 → 1 489 tests, ~55 s of its 60; Tier X 41.  What the execution
taught beyond the plan: (1) a `MAP` hold *delivers* its NMI at the
`EOM` — the lead's framing of V3 missed it, the sweep's first step
caught it, and the m65 got the c64's `$40` state after all; (2) the
hold must be ended by the handler's own branches before CSE's code
runs — `main_loop_top`'s `EOM` was too late for a `KCALL` thunk that
loops without a `NOP` (V5's sweep found it); (3) a plan's "0 B,
placement" hid that the runtime's anchor is the first segment's
address (V1); (4) the `.byte $2C` skip's I/O-read assert fires on an
unrelated layout shift — a `jmp` is two bytes and robust (V10);
(5) three test-fixture lessons for M65Emu: a run that stops at
`hygiene_after_userland` is mid-transition now that the flag clears at
the `txs`; stepping the CPU directly bypasses the harness's interrupt
queue; a stash/pop within make's one-second mtime granularity leaves a
stale object.  The operator's decisions: V4 as the contract's
*compliance principle* (hook, don't rewrite) rather than a 56-byte
table swap; V3's pre-`MAP` capture window as a documented limit;
V8's aliases routed to the copy.  Open after the phase: real hardware
for everything (V10(c) was completed for `s`, `$` and both ROMs the
same day: none of CSE's disk commands switches the map).

---

## Phase U — the userland border, executed (2026-11-28)

The review's fix programme (TODO § Phase U), run in one session as
eight CDD cycles, one commit each (088065e..): U1 `in_userland` to the
c64's BSS, U2 the c64 transition state, U3 `INMI` swapped on m65, U4
the trap-miss marker and `;!map`, U5 the docs sweep, U6 (a), (c), (e);
(b) refuted by an xmega65 recording, (d) decided not done.  Sizes: 6510
20 386 → 20 376 B, 6502 20 118 → 20 108 B, m65 29 824 → 29 864 B;
every build in its block.  Suite 1 471 → 1 477 tests, ~53 s; Tier X
41, ~18 s.

### What worked

- **A plan written for a fresh session.**  Each item's evidence,
  desired state, open decisions and red test were in the TODO text;
  the session re-read the code against them and asked only the open
  decisions — in two rounds of questions, not one per item.
- **Verifying the plan's own claims** (README § The CDD Method,
  *Agent-finding verification*; *A deferred item is a finding*).
  Three of the plan's premises did not hold and were caught at Step 2,
  before any code: U3's "0 code" (the map record shares the vectors'
  loop), U4's "the upper megabyte, never `$FF`" (MB `$FF` is a legal
  map: colour RAM and the I/O), and U4's room (the knock's own `$53`
  is a marker for 3 B, not 5).  Each became a smaller or sounder
  shape the operator chose.
- **The red test found the design's gap.**  U2's sweep failed after
  the planned fix at the steps inside `patch_all`, which the plan had
  outside the transition: an NMI there refreshed with the breakpoints
  half patched.  The flag moved to `_rtu_body`'s entry; the sweep,
  not a review, set the boundary.
- **A cheap oracle for an interrupt sweep:** the same run without the
  NMI, compared at the transition's end (both zero pages, the
  images, the break); only the runs that differ pay for a full
  resume, and of those only the first and the last of a straight-line
  stretch (~2.8 s for ~360 runs).
- **Optimising in passing paid for the fixes.**  `ed_cur_col` took
  U1's freed ZP byte (−24 B), the `stk_warn` inline (−3 B every
  build) and U6(a)'s per-byte translation (−3 B against a planned
  +8): the C64 builds end 10 B smaller than they started, with U1 and
  U2 in them.

### What didn't work

- **One test shape cost a 300-s hang:** `jsr refresh_body` on M65Emu
  outside a session did not return within the harness's step bound
  as expected; the session-level RESTORE (as test_m65_repl.py drives
  it) was the right shape from the start.
- **U4 overshot its estimate** (+35 B against ~+22), within the
  scope-creep bound: the `;!map` path needs its own VIC-IV knock
  (the stub's missed too), which the plan had not seen.

### Suggested amendments

None new: the three caught premises are the existing rules working.

### Closing summary

The c64's two severe border defects are fixed and swept; the m65's
vectors, trap miss and two small gaps are closed, and the third
(U6(b), `SPH` under `E` = 1) was refuted by a recording, now a golden
case; the docs carry no pre-Phase-S residue the review listed.  Open
from the review: the CBDOS NMI probe (TODO § Pre-release › Test gaps).

---

## Userland border review (2026-11-28)

Operator-invoked after Phase S and the three fixes that followed it
(`$DD00` on c64, the knock before the trap, the swapped cells): "a
full review of the userland border, its policy and implementation
and especially its recent fixes and m65 adaptations — consistent?
correct?  does it let CSE do its job without destroying more
userland state than necessary?"  Method: the lead traced every
transition path; three unanchored reviewers (c64 border, m65 border,
doc-vs-code) read the same code with no sight of the lead's
conclusions; every finding was checked against the live source and
the two severe ones reproduced in C64Emu before they were taken.
The result is [TODO § v1.1 — plan › Phase U](TODO.md), written for a
fresh session to execute.

### What worked

- **The m65 border held.**  Every ordering question (the port, the
  knock, the trap, the maps, the vectors, `$D030`, the display, `E`,
  SYSFLAGS, the off-page break, `swap_image`) came back correct from
  three independent reads, and every cell's contract class matched
  the code.  Phase S's CDD cycles — docs first, red tests, the
  measured cost — produced code that a hostile re-read could not
  fault.
- **Unanchored reviewers earn their cost.**  The lead's trace missed
  the c64's worst defect (`in_userland` at `$57`, inside the swapped
  user ZP) because the lead had read `in_userland` as a flag, not as
  an address; the c64 reviewer, told nothing of the lead's view,
  asked where the byte lives.  The doc reviewer found eight documents
  with pre-Phase-S residue the Step-5 deltas had not reached.
- **Reproduce before reporting.**  Both severe c64 claims went through
  C64Emu (`Session`, `schedule_nmi`, a BRK program) before the report:
  one became "taken as a kernel fault", the other "15 cells the
  user's" — not "plausible".  Two m65 claims (an NMI during CBDOS; SPH
  under `E` = 1) could not be verified and are reported as such, with
  the probe that would decide them.

### What didn't work

- **The Step-5 doc delta's reach.**  Phase S updated the contract, the
  module docs and the platform layer, but not design_cse_as_kernel.md,
  glossary.md, main.md's bank-state lists, a debugger.md caveat and
  testing.md's m65 paragraph — the secondary places that *describe* the
  same mechanism in other words.  The 2026-11-27 amendment (the
  doc-delta scope spans the whole affected doc and its siblings) was
  followed for the siblings named in it and not for the ones found by
  grep.  U5 is the sweep; the amendment below is the rule.
- **A test that pins the defect.**  `test_restore_alone_keeps_the_program_running`
  asserts `in_userland & $80` while the program runs — it reads the
  flag from the user's live ZP and passes, so the suite agreed with the
  bug.  No c64 test writes `$02–$7F` through a round trip, the one test
  that would have failed at `$57` for years.
- **The m65's NMI sweep stopped at the hold.**  It sweeps from
  `PLAT_TO_USER`'s first instruction; the c64 has no sweep at all, and
  its windows are a hundred times longer (the ZP swaps).  A principle
  tested on one platform was assumed on the other.

### Suggested amendments

- **A1 (tier A).**  Step 5's doc delta ends with `grep` of the
  mechanism's names (a register, a cell, a routine) over `doc/`,
  `src/` comments and `tests/` docstrings, and either updates every hit
  or lists it as deliberately unchanged in the commit.
- **A2 (tier B).**  A contract bullet of the form "Preserved: X" gets
  a round-trip test on every platform the contract covers — a program
  that sets X, breaks, and reads X back after `c` — as part of the
  bullet's TDD, not a later sweep.
- **A3 (tier B).**  A transition-safety test (an NMI at every
  instruction) exists per platform; where one platform's window is
  longer, its sweep is the one that matters.

### Closing summary

Nothing changed in the code this round; the review is recorded in
TODO § Bugs (two c64, reproduced; three m65, from the source), § Test
gaps, § Ideas (the SID decision, the audio DMA, a c64 display round
trip) and Phase U, whose items U1–U6 carry each finding's evidence,
the desired doc state, the DDD decisions left to the operator, the red
tests and the cost estimate.  The m65 adaptations of Phase S are
confirmed consistent and correct; the c64's two defects predate them.

---

## CDD Maintenance and Quality Sweep: the amendments landed and observed (2026-11-26)

Operator-invoked after the size escape analysis below ("do the CDD
Maintenance and Quality rounds now, land the amendments and observe
them").  Three parts: the twelve pending amendments landed (04c5855);
Maintenance items 1–11 run under them, item 7's test-only audit and
item 11's size trend for the first time; a Quality Sweep on three
axes no earlier sweep ran.  Output mode as before: docs fixed, code
and test findings filed, except where a landed amendment itself
decides the code (A14's retirements).

**What observing each amendment did:**

| Amendment | Observed | Result |
|---|---|---|
| A10 cost line | both A14 code commits state estimate and measurement | −40 / −37 B against ≈ −45 / −50: within the bound |
| A11 Code Review gate | this milestone's gate | satisfied: the review closed today; the trend fires nothing |
| A12 size trend | `make size-trend`, then the baseline re-recorded at the round's close (d98f174) | −77 B on each C64 build, −82 B on m65 |
| A13 size escape | `scroll_up`'s cut is 14 % of screen.o, over 5 % | traced: dead state (test-only surface); the gate miss was A14's missing audit; already amended |
| A14 test-only surface | the audit's first run | refuted the review's own `io_repc` item; found `ed_insert_string`, retired (e098ae6); `scroll_up`'s row count, retired (7b20c81) |
| B3 backport round | no port in flight | nothing to schedule |
| B4 ported status | every module had the review | no module carries the line |
| B5 macro cost | `make macro-cost` | its heuristic refined (a call-shaped expansion is no candidate); the m65's `FAR_LDA` / `FAR_STA` filed as a Code Review candidate |
| C4 yield ladder | optimization.md restructured | its *Used in* lines checked: § 22 and § 25 were stale |
| C5 verdict line | no phase measured since | rule in place |
| Step 5 old-fact grep | applied backwards to the review's 50 commits | eight stale comments, the manual's 29 K workspace |
| m65 BSS audit | both maps | eight docs normalised to the checked form; no count was wrong |

PRGs after the round: 6510 20 355 B, 6502 20 087 B, m65 28 346 B; the
6502's runtime start rose to `$8C00` (its floor with it).

**The sweep's lenses.**  (1) *Deleted-identifier grep* — every symbol
defined at the review's base and gone at its head, grepped across
docs, comments and tests (the lead).  (2) *Lifecycle matrix* on both
platforms (a prober).  (3) *Source-first edge probe* of the modules
the review rewrote (a prober: expression and editor fuzzers against
models, a blank at every position of every mode, every REPL command ×
16 argument shapes).  Every prober finding was reproduced by the lead
before filing.  Filed in TODO § Bugs: RUN/STOP+RESTORE during disk
I/O leaves the channel and the file open (the rest of a SEQ file runs
as REPL commands; VICE G3); `.cpu` leaks into the REPL after an
abandoned `a`; `Q` leaves every key repeating in BASIC; the
assembler's deep nesting at 200 B against a stated 160 B ceiling (the
review's 8-byte pending operator); RETURN on the editor's bottom row
leaves the row above stale; `.const` takes any separator; m65
`esc_armed` across `cse_refresh` (latent).

### What worked

- **The amendments caught their own author's work.**  The test-only
  audit refuted an item in the code review's deferred list written
  hours earlier; the old-fact grep found eight comments and one manual
  figure the review's per-commit Step 5 had passed.  A rule observed
  the same day it lands is the cheapest test of the rule.
- **Observation refined a tool.**  `make macro-cost`'s first run marked
  `puts` and `KC_THUNK`, macros that are calls already; the heuristic
  learned it before anyone acted on a false candidate.
- **Disjoint lenses, disjoint yields, again.**  The deleted-identifier
  grep found only doc and comment drift; the lifecycle matrix only
  state left across warm starts; the edge probe only boundary
  behaviour.  No finding was found twice.
- **Reproduce before filing held:** all eight filed findings ran live
  for the lead; one prober claim that could not be reproduced (STOP
  queued during `a`) stays a candidate, not a bug.

### What didn't

- ***A review's deferred list is a set of findings, and was not
  verified as one.***  `io_repc` "has no caller left" came from a
  round agent's summary and went into the record unverified.
  *Gap:* Agent-finding verification covers findings acted on, not
  findings recorded for later.  *Evidence:* bf71f89's message; the
  audit's first run.
- ***A cost on a third axis went unmeasured.***  The review stated the
  8-byte pending operator and re-measured the break path (31 → 36 B),
  but not the assembler's deep ceiling, whose test nests plain
  parentheses — the one shape with no pending operator.  *Gap:* the
  cost line names bytes and cycles, not stack; a watermark test
  measured the deepest-looking input, not the worst-shaped one.
  *Evidence:* the edge probe's 200 B; TestKernelStackDepth.
- ***A model test checked the model's numbers, not the screen.***
  `editor_seq.py` (testing.md Principle 22) compares the buffer and
  the view's line numbers after every key; the stale row after a
  bottom-row RETURN, there since the editor's port, never showed.
  *Evidence:* the edge prober's render-model fuzzer, seed 198.
- ***The warm starts have no reset contract a test enforces.***  Four
  of the eight findings are state a warm start leaves: the KERNAL's
  channel, `asm_cpu`, `esc_armed`, the key-repeat byte on exit.  The
  2026-11-21 entry asked for a lifecycle matrix on the m65 bank state;
  run now on everything, it is the sweep's richest lens two sweeps
  running.  *Evidence:* TODO § Bugs.
- ***Probers shared a scratch directory.***  One overwrote the
  other's helper, and a failed `cd` wrote one probe into the repository
  root (deleted at once, reported).  *Evidence:* the edge prober's
  report.

### Suggested amendments

- **A15. A deferred item is a finding.**  A review's or a sweep's
  deferred list is verified like any finding before it enters the
  record: the claim reproduced or read in the live code, its evidence
  named.  Home: README § The CDD Method, *Agent-finding verification*;
  § CDD Code Review, *Output*.  Tier A.
- **A16. Stack is a cost axis; a watermark takes the worst shape.**
  The cost line names stack depth where a change touches a recursive
  or stack-holding path, and a depth test drives the worst-shaped
  input the grammar admits (pending operators at every level, the
  longest line), not the deepest-looking one.  Home: README Step 1
  *Cost line*; testing.md (a principle beside 22).  Tier A.
- **C6. The editor's sequence test compares the render.**
  `editor_seq.py` checks every screen row against a model render after
  every key, beside the buffer and the view's numbers.  Home:
  testing.md Principle 22; tests/integration/editor_seq.py.  Tier C.
- **C7. A warm-start reset table.**  main.md states, per warm start
  (`cse_refresh`, `cse_recover`, `cse_end_debug`, `R`, `Q`), what it
  resets — the KERNAL's channels, the REPL's CPU, the key state, the
  bytes CSE changed in the KERNAL's area — and one test per row enters
  the warm start with every listed cell dirty.  Home: main.md;
  test_kernel_transition.py, test_m65_repl.py.  Tier C.
- **A17. One scratch directory per prober; `git status` after each.**
  README § CDD Quality Sweep, *Discipline*.  Tier A.

### Closing summary

The twelve amendments are in the corpus and each was exercised once:
the cost line, the trend and the test-only audit worked as written,
the macro-cost tool needed one refinement, and the old-fact grep and
the new audit both found errors in the code review that motivated
them.  The sweep confirmed the methodology's standing lesson — a new
axis finds what the old ones cannot — and named the next gaps: stack
as a cost, the render in the editor's model test, and a reset
contract for the warm starts, which hold four of today's eight bugs.
The next round inherits A15–A17, C6, C7 and the filed bugs, each its
own CDD cycle.

---

## v1.1 code review — the 4 KB: a size escape analysis (2026-11-26)

The operator's question after the review (TODO § Code review): a
code base held to be highly optimized, written under the standing
rule of small, efficient code, gave up 4 112 B on the 6510 (16.8 %),
4 032 B on the 6502 and 4 785 B on the m65 with every message,
opcode, KERNAL sequence and frame unchanged.  How was that possible,
and what stops it from happening again?  This entry is the first
*size* escape analysis: the review's commits are the evidence, read
as a bug's escape is read — which lens missed, which step should have
asked, which rule follows.

**Where the bytes were** (6510 PRG bytes, read from the rounds'
commit messages, not re-measured; the per-round table is in TODO
§ Code review):

| Class | ≈ B | Share | The review's instances |
|---|---|---|---|
| A second implementation of one thing | 1 900 | 46 % | the c64's and the m65's operator engines (e24eada, −387); the directives' own scanners, prologues and tails (c3060e2, −629); four hand-written KERNAL open sequences (0916452, −233); the REPL's `jmp` trampolines and per-handler blank skips (8e6d9a3, −112); message tails (b13b235, −86); the render paths beside `ed_render_line` (b9a23e2, −192); the c64's `i` rows as code beside the m65's table (9784b27, −115) |
| The shape of a contract or of its data | 700 | 17 % | hex tests answering in C, one pair test (3e63430, −235); `mode_parse`'s mode in X through one tail (d9b7261, −192); a tag by `dbg_reason` index (08c8ba6, −98); the dasm suffixes as one string table (2b802a9, −102); a fixed status field as a RODATA template, `st_hex4` by arithmetic (26c89b4, −107) |
| Checks of invariants already held; dead state; unread returns | 500 | 12 % | thirteen `BUF_END` low-byte compares on a page-aligned bound (1b6a72c, −295 with `gb_home`); `oplen_tbl` beside a disassembler that knows the length (558a88e, −134); `dbg_bp_count`, zones F and C, `FAR_BANK`s nobody read, `kernel_init_sp`, a `cmp #0` after `dex` |
| Layout: tails within branch reach, fall-throughs | 100 | 2 % | asm_src's error tails beside the directive lookup (2851067, −17); `cse_exit_to_basic` in `main_loop`'s branch range; `@reject` in every key's range |
| The rest: the editor's helpers, 16-bit rows, columns in registers | 900 | 22 % | ad5235d (−352), 24880c8 (−80) |
| m65 only: `KCALL` 13 B inline at every site → a 3 B thunk | 497 | — | f03084e |

Five sixths of the saving is structure — the first four rows and
the thunks — and almost none of it is the peephole class
optimization.md catalogues (a tail call, a `dex; bpl`, a branch over
a `jmp`: 1–3 B a site).

**When the bytes were written.**  A `git blame` of the lines the
review removed from `src/`, at the review's base `aa58026`
(6 894 lines of 26 342):

| Written | Lines removed | Of that month's surviving lines |
|---|---|---|
| 2026-03 | 1 794 (26 %) | 53 % |
| 2026-04 | 3 008 (44 %) | 30 % |
| 2026-11 | 2 069 (30 %) | 16 % |

Seventy per cent of what the review took out predates v1.1, and the
oldest code was the loosest.  The top origin commits are the ports:
Phase 7 (editor.c → editor.s, 531 lines), the asm_src port (423),
Phase 6 (repl.c → repl.s, 285), the expression parser (245 + 181 +
152).  The "highly optimized" state of April 2026 was measured
against cc65's output (R6: −25.6 %) and then tightened at the
instruction level — the optimization rounds of 2026-04-12/28 are
−3, −4, −11, −27, −51, −131 and one −660 B — while the C shape
stayed: a proc per C function, a result in a memory cell, a compare
chain per `if`, a prologue and an epilogue per directive.

**What v1.1 added.**  Every phase overshot its own estimate and
said so: Phase B 171 B against ~67, Phase C 943 B of KCODE against
~550, Phase D 109 against ~60, Phase E 543 against ~340, Phase F
227 against ~170 (TODO § v1.1 — plan, the *Measured* lines).  On
2026-11-18 about forty budget raises of +1 to +118 B landed in one
day, ≈ +700 B, each justified on its own.  Between Phase 8
(21 077 B) and the review (24 540 B) the 6510 grew 3 463 B with the
m65 port, the clipboard, undo, find and the fixes; no step of the
Method and no gate asked whether that was the price.  The one size
review before this one, A3, was the operator's own call after
Phase B's miss.

### What worked

- **The goldens made an aggressive review safe.**  The asm/dasm
  goldens, the virtual drive's KERNAL traps, the frame goldens and
  the PRG hashes held every message, opcode, KERNAL sequence and
  frame byte for byte through fifty commits; two differential sweeps
  (76 sources and 7 781 expressions against `aa58026`; every key ×
  51 operands × each CPU) proved the two biggest rewrites.  Without
  the test corpus the review would have been a dozen cautious cuts.
- **The ratchet made each landing measurable.**  Every commit
  carries its three sizes; the floors rose with the rounds; the
  budget never moved inside a commit that caused it.  The data this
  entry is built on exists because the gate demanded the numbers.
- **The brief's lenses were new and they paid.**  Size and
  efficiency first, then cycles, then simpler and more elegant,
  readability, stale comments, dead code, duplication, algorithms —
  and *across* modules and platforms, not per proc.  The P4b entry
  had already recorded that a cross-module reviewer found what a
  per-module review missed twice; this round found it nine times.
- **Contract loosenings went tests-first**, each listed in the
  delta, each test changed before the code (`mode_parse`'s X,
  `_asm_emit`'s C, `dbg_bp_count`, the zone F/C categories).
- **Two real bugs fell out of a structural read** (`prev_line_start`
  reading the gap's first byte; a selected trailing empty line not
  inverted) and went through Escape Analysis as any bug does.  A
  structural review is a correctness lens too.

### What didn't

- ***"Optimized" meant the instruction level.***  optimization.md's
  38 strategies are a peephole catalog with April byte counts; the
  classes that gave five sixths of the review — one engine for N
  variants, answers in flags and registers, data in place of code,
  invariants moved to link time — have no entry, so no survey was
  asked to look for them.  *Gap:* no yield ladder; no survey method;
  the catalog is a list of tricks, not a way of looking.  *Evidence:*
  optimization.md; the April commit list; the table above.
- ***A hand port was taken for a baseline.***  The ports were
  measured against the C they replaced and the result was called
  optimized; nothing scheduled the structural pass a port needs.
  *Gap:* no status marks a module "ported, structural review
  pending".  *Evidence:* the blame table — 70 % of the removed lines
  from the March/April ports.
- ***The size gate records and never asks.***  Shrink lowers, growth
  raises in its own commit with a reason; v1.1's estimate misses
  (1.3–2.6×) were written down with nothing attached to them; the
  per-module breakdown `make size` prints is recorded nowhere
  between milestones.  *Gap:* no threshold, no trigger, no trend.
  *Evidence:* 2026-11-18's ≈ +700 B in forty commits; 21 077 →
  24 540 B with no review until the operator ordered one.
- ***The Method has no cost step.***  Steps 1–7 move docs, tests and
  code; the Quality Sweep's four criteria are correctness,
  readability, duplication *of docs* and layering.  Size, cycles and
  duplicated code appear in no step and no criterion, and a code
  review has no process home: Maintenance audits the corpus, the
  Sweep the corpus from another angle, the Log the process.
  *Gap:* a code-side gate.  *Evidence:* README § The CDD Method,
  § CDD Quality Sweep.
- ***The byte-identity gate froze the fork.***  Platform gate 1
  forbade any C64 change while the m65 was ported — right for
  safety — so the m65 got the better shape (one `_ex_binop`, the
  table-driven `i` rows, one slot compare) and the c64 kept the old
  one; the review's two largest commits are "the c64 takes the m65's
  shape".  *Gap:* a gate against change with no scheduled backport
  institutionalizes two implementations.  *Evidence:* e24eada,
  9784b27, dc747ee; platform_layer.md § Gates.
- ***Tests pinned surface nobody used.***  `mode_parse`'s operand
  count, `dbg_bp_count`, the zone F/C error categories,
  `scroll_up`'s n rows, `_au_is_end`'s CR/LF test — each kept alive
  by its test alone.  TDD Principle 2 forbids asserting internal
  state and is silent on *exported* surface whose only consumer is a
  test.  *Gap:* test-only surface is not recognised as dead.
  *Evidence:* TODO § Code review › Contracts loosened and Deferred.
- ***A macro's cost was invisible.***  `KCALL` expanded to 13 B at
  every m65 site; no tool sums a macro's expansions and `make size`
  stops at modules.  *Gap:* seam cost accounting.  *Evidence:*
  f03084e, −497 B in one commit.
- ***The one rule about optimization surveys is a brake.***
  Step 4's *Agent-finding verification* (from Phase 25's three false
  positives) teaches to distrust a survey's findings; nothing taught
  the survey to look elsewhere, so it kept the per-proc lens.
  *Gap:* verification without a better survey.  *Evidence:* README
  § The CDD Method Step 4; the Phase 26 entry.

### Suggested amendments

- **A10. A cost line in every cycle.**  Step 1's delta states the
  expected cost of the change (resident and KCODE bytes per build;
  cycles where a hot path is touched); Step 7's report states the
  measured cost beside it, and the budget-raise commit carries both.
  A miss beyond 50 % or 64 B, whichever is larger, is a Scope Creep
  trigger: the shape is reviewed before Step 6, not recorded and
  passed.  Home: README § The CDD Method, Step 1, Step 4 (the Scope
  Creep paragraph) and Step 7.  Evidence: v1.1 Phases B–F.  Tier A.
- **A11. CDD Code Review, a standing gate.**  A new README section
  after § CDD Quality Sweep: the code-side parallel of CDD
  Maintenance, cadenced at every milestone and triggered by A12, by
  module on every platform.  Fixed objectives in order — size and
  efficiency, cycles, simpler and more elegant, readability, stale
  comments, dead code, duplication, better algorithms — and fixed
  lenses: *who else does this* (cross-module), *does the other body
  do it better* (cross-platform), *who reads this return*
  (cross-caller), *data or code*, *invariant or check*, *what does
  this macro cost at its sites*.  Output: one commit per item with
  its sizes, contract loosenings tests-first, behaviour changes
  deferred to their own decision, a Log entry.  The Escape Analysis
  relationship table gets its row.  Home: README; glossary.
  Evidence: this review; the P4b entry.  Tier A.
- **A12. The size gate gets a trigger and a trend.**  Beside the
  ratchet: `dev/size_report.py` records a per-module snapshot at
  each milestone (committed, as the hashes are) and diffs against
  it; CDD Maintenance gains item 11, *size trend*, which prints the
  per-module deltas.  Threshold: a build grown 4 % (≈ 800 B on the
  C64 builds) since the last Code Review, or one module grown 10 %,
  puts a Code Review round of the grown modules on the next
  milestone gate.  Home: build_system.md § Size gate; README § CDD
  Maintenance; dev/.  Evidence: 2026-11-18; 21 077 → 24 540 B.
  Tier A (the rule), Tier C (the tool).
- **A13. Size escape analysis.**  README § Escape Analysis gains the
  size escape: a review that removes more than 5 % of a module
  traces the miss as a bug's is traced — which optimization.md class
  (or none: a new class), which Code Review lens, which Method step
  should have asked — and ends in an amendment or a catalog entry.
  This entry is the first instance.  Home: README § Escape Analysis.
  Tier A.
- **A14. Test-only surface is dead surface.**  testing.md Principle
  2 gains the clause: an export, return value, flag or count whose
  only consumer is a test is not a contract; the TDD Analysis
  (Step 3) names every test-only consumer a change adds, and
  Maintenance item 7 sweeps `.export`s with no product `.import`
  (a dev/ audit).  A test that pins such surface is retired with it,
  as *Anti-patterns* already says of implementation-detail tests.
  Home: testing.md § The TDD Method, § Anti-patterns; README § CDD
  Maintenance item 7.  Evidence: `dbg_bp_count`, `mode_parse`'s
  count.  Tier A.
- **B3. A byte-identity gate comes with a backport round.**  When a
  port gives the new platform a shape the old one lacks (one engine,
  a table, a helper), the port files a *shape backport* item at
  once, and the port's close schedules a Code Review round of the
  forked modules under the normal size gate (growth refused, shrink
  welcome).  Home: platform_layer.md § Gates; TODO § M65.  Evidence:
  e24eada, 9784b27, dc747ee.  Tier B (any multi-platform or
  multi-variant project).
- **B4. A port is a baseline, not an optimized state.**  A module
  ported from another language or shape carries "ported YYYY-MM,
  structural review pending" in its module doc's status until a Code
  Review round has had it; the saving against the source is the
  port's yield, not the module's state.  Home: templates/module.md;
  README § The CDD Method Step 7.  Evidence: the blame table.
  Tier B.
- **B5. Macro and seam cost accounting.**  Every macro that expands
  to more than a 3-byte call states its expansion size per platform
  and its site count in platform_layer.md; `dev/size_report.py` sums
  macro expansions per build from the listing; a macro whose
  expansions exceed 128 B on a build is a thunk candidate.  Home:
  platform_layer.md; build_system.md § make size; dev/.  Evidence:
  f03084e.  Tier B.
- **C4. optimization.md by yield class.**  Restructure the catalog
  as a way of looking, largest yield first.  Part I, *the yield
  ladder*, one section per class with the review's measured
  instances and typical yields: (1) a second implementation of one
  thing — platform bodies, per-command and per-directive handlers,
  repeated KERNAL and I/O sequences, scanner copies, render paths,
  message tails; (2) contract shape — answers in C or in N/Z from
  the load, results in registers, the callee clears once, unread
  returns removed, variant entries by `.byte $2C`, RTS dispatch on
  addresses − 1, an alias instead of a `jmp`; (3) data in place of
  code — index-selected tags, NUL string tables with shared
  suffixes, RODATA templates copied, one writer over per-platform
  tables — and its inverse, arithmetic in place of a 16-byte table;
  (4) invariants to link time — `.assert` page alignment, contiguity
  and adjacency, and the runtime checks go; loops over asserted
  blocks; (5) dead state — write-only cells, banks set for nobody,
  counts kept for nobody, guards after a transfer; (6) layout —
  tails beside their densest users, fall-throughs, branches over
  `jmp`s; (7) macro and seam cost; (8) the peephole catalog, today's
  38 entries renumbered under it, the April byte counts marked
  historical and the *Used in* lines kept by Maintenance item 3 or
  dropped.  Part II, *the survey*: the Code Review lenses as
  questions per module and per proc, measure first (listing, map,
  `make size`), a differential sweep as the proof of a rewrite.
  Home: optimization.md (a CDD cycle of its own); build_system.md's
  index row.  Tier C.
- **C5. The TODO's *Measured* lines carry the verdict.**  Each
  phase's *Measured* line states the estimate, the measured cost
  and A10's verdict (within bound, or the Scope Creep round it
  opened).  Home: TODO § v1.1 — plan and its successors.  Tier C.

### Closing summary

The Method held the corpus and the tests held the behaviour, which is
what let the review cut a sixth of the code without a regression;
the Method had no eye for cost, so the sixth accumulated — most of it
in the ported code it had declared optimized seven months earlier,
the rest in v1.1 phases whose estimate misses it recorded and
ignored.  Two eyes are proposed: a cost line in every cycle with a
trigger on a miss (A10, C5), and a standing Code Review with a size
trend and threshold behind it (A11, A12), fed by a catalog
reorganised to look for structure before idiom (C4) and by rules
that stop a port or a platform gate from freezing a shape (B3, B4,
B5) and tests from keeping dead surface alive (A14).  The next
Maintenance round triages them from TODO § CDD amendments pending;
the first size escape analysis is this entry (A13).

---

## Full CDD Maintenance and Quality Sweep (2026-11-21)

The first whole-repository round since 2026-11-18, after slice 3 and
the pre-release bug round.  Operator-invoked; output mode
*fix-the-docs* (TODO § Next): doc defects fixed inline, code and test
findings filed under TODO § Bugs, every release PRG byte-identical.

**Lenses.**  Maintenance items 1–10 mechanically (`audit_doc.py`,
`audit_platform_literals.py`, `audit_phase_markers.py`), then six
read-only probers at once, each on its own axis: doc-slice ×2 (the
assembler modules; the kernel and I/O modules), *contract / perf*
(error semantics, seams, the userland contract, size and cycle
claims, build variants), *status / structure* (temporal accuracy,
tables and maps against the linker maps, tests-as-corpus), one
depth-first adversarial read of `repl.md`, and items 5 / 6 / 8 (the
glossary, TODO, the user manual run on both emulators).  The first
three of these axes had not been used before.

**Yield.**  About 140 hypotheses.  Doc fixes: ~100, made by four
fixers on disjoint file groups (repl.md; the assembler docs; the
kernel and I/O docs; the system docs, the README and the glossary),
each re-verifying its items against the live code first (2 skipped
as already right), plus the lead's TODO hygiene and source comments.
Code and test findings filed: 1 C64, 6 m65, 11 both-platform, 3 test
gaps — among them `.` writing CSE's live zero page on the C64, a flat
`m` run spilling into the ROM banks, `run_bank` surviving
`cse_recover`, and forward zero-page pointers in indirect forms
never assembling.  The 1B symbol scanner learned `.macro` names and
Python module constants: 30 false misses down to 13.

### What worked

- **Disjoint lenses again found disjoint classes.**  The deep read
  of one doc found eight live code bugs no doc-slice saw (end-address
  arithmetic, guards checking only a first byte, a cancel that still
  moves state); the status lens found the post-close leftovers (the
  `$FD` → `$7A` move left C64 ZP ranges stale in three docs); the
  contract lens found the one serious contract breach (`.` at
  `$00–$7F`); the manual run found the m65 user-facing gaps (`M`,
  `ml:` / `mh:`, `workstart`).
- **Reproduce before filing.**  The lead re-ran every serious code
  claim live before filing it (B1, B2, B4, B5, B7, B8, B16 on the
  emulators; B15 in the source); the probers' own reproductions were
  kept as scripts.  One prober claim the lead re-ran first turned out
  to describe a different path (a RESTORE into a session, not
  `cse_recover`) — the precise reproduction then confirmed the bug.
- **Fixers by file partition.**  Four writers, no conflicts; the one
  cross-group dependency (renaming userland_contract.md § 3's
  heading, which other groups link) was declared in the ledger with
  its new anchor, so every group could repoint in parallel.
- **Byte identity proven by a worktree build of HEAD** — all three
  release PRGs compared, not just the C64 hashes.

### What didn't

- **The bug round's Step 5 was too narrow, again.**  Each fix updated
  its module doc and TODO but left sibling facts: the C64 ZP range in
  memory_design.md and platform_layer.md after `disk_local_ptr` moved,
  memory_design.md's KDATA paragraph after the linker bound, the
  repl.md sentence on the `.` pre-evaluation.  The doc-delta-scope
  lesson (a change's Step 5 spans every doc that states the fact)
  was known and still missed under pace.
- **Milestone-progress wording outlived slice 3** (repl.md's status
  banner, "(F5)" futures, glossary tags) despite Maintenance item 10.
- **m65-only facts lag the c64 ones** in BSS tables and Interface
  text: P2–F5 added cells and paths without the platform-qualified
  rows.

### Suggested amendments

- **A bug fix's Step 5 greps the old fact.**  Before committing a fix
  that changes a stated value (an address, a size, a range), grep the
  corpus for the old value and its phrasing; every hit is updated or
  justified.
- **BSS tables per platform.**  The BSS audit checks only the c64
  map; teach it the m65 map, so an m65 cell without a row fails.
- **Next sweep's axes:** source-first edge-probe (not run this time)
  and a lifecycle matrix for the m65 bank state.

### Closing summary

The corpus and the code agree again on both platforms, as far as six
lenses reach; 21 code and test findings wait in TODO § Bugs, eight of
them (B1–B8 in the ledger) user-visible on the release path.  Every
release PRG is unchanged.

---

## M65 slice 3 — banks: CDD Report (2026-11-20)

Branch `m65`, `f84e5a7` (the delta) to `a1e229a` (F5c): 19 commits,
then the F5 code review (`a22544d`).  Under the CDD Method, milestone
by milestone, each Step 2 and Step 3 approved by the operator.

### What slice 3 delivered

- **F0** — the m65 base page cleaned: the C64's held holes and the
  project name gone, 24 bytes free.
- **F1** — flat addresses `H.AAAA` in the REPL: the prompt, `m`, `.`,
  `d`, `+` / `-` with the bank carry, the write refusal into the ROM
  banks.
- **F2** — the program's map: the monitor reads and writes through
  the captured bank state (`far_user`, the lens, KCODE in the data
  window); `r` and `M` show and edit it.
- **F3** — far starts: `j 4.2000` runs a bank as `JSRFAR` would, the
  map record written as the KERNAL expects.
- **F4** — flat breakpoints and steps: a breakpoint belongs to its
  physical byte.
- **F5** — 32-bit values in three cycles: F5a the evaluator and the
  symbol table (8-byte entries, rc 7 `range`, `expr_eval32`, the BSS
  operand stack), F5b the assembler's banks (flat `.org`, the emit
  gate, flat labels, the same-bank rule, `.dd`, `a` / `g` in a
  bank), F5c the REPL's address arguments as expressions.

### The changes in numbers

- m65-45gs02 24 421 → 27 009 B; the C64 PRGs byte-identical through
  the slice.
- 60 files, +10 133 / −5 092 lines (`f84e5a7^..a1e229a`).
- Tests (Tier U and I) 5968 → 6563 since R7's report; Tier X 168 →
  258 (both ROMs), among them the map record (banks 1, 4, 5), far
  starts and flat breakpoints on xmega65.

### Unplanned changes

- **F5's split** into three cycles at its Step 2.
- **The F5 code review** found four F5b bugs, each reproduced by a
  test before its fix: `.bas` kept a flat bank, `a` at a flat prompt
  assembled into bank 0, `info_bank` leaked into `l`'s line, RESTORE
  left `expr_bank` / the 32-bit opt-in set.
- **The base page** — F5a needed 4 bytes the 20-byte rule protected;
  plain scratch (`_ex_tmp`, `_ex_digits`, `_asm_saved_sp`) moved to
  BSS instead, as zp.md had planned.
- **A process slip** — a `git stash` during a background test run, with
  make's one-second timestamps, left stale objects; caught, the run
  discarded, rebuilt clean.  Then `make clean` removed the M65Emu
  snapshots and ~560 tests skipped silently until they were recaptured.

### Follow-ups

- The bug round that followed (2026-11-20/21, TODO § Records › Fixed
  bugs) and this log's sweep entry above.
- The hardware walk (TODO § The first release).

## R7 — CDD Report: the MEGA65 port's CPU and platform layers (2026-11-16/20)

Branch `m65`, `910d96d..` the P5 close: 338 commits over five days,
under the CDD Method, milestone by milestone (doc delta, analysis,
TDD plan — each approved — then code tests-first, the differential
doc update and a record in TODO).

### What R7 delivered

- **Slice 1, Phase A** — every opcode fact from one source,
  `dev/instruction_set.py`: per-CPU-set generated tables for the
  assembler (profile rows) and an opcode-map disassembler, with size,
  speed and behaviour gates against golden files.
- **Slice 2** — a native MEGA65-mode build: P0 the PRG that installs
  itself in the ROM banks and reaches `_main`; P1 user code, maps,
  vectors and the debugger; P2 the screen, keyboard, REPL and editor
  through the KERNAL API; P3 the disk and the D81; P4 (slice 1's
  Phase B) the 45GS02 assembler, disassembler and debugger step, five
  byte columns; P4b no 65C02 on either target, the assembler's CMOS
  mode kept as test bundles; P5 the verified ROMs, the gates recorded,
  the pending mechanism retired.
- **The harness** — M65Emu, a 45GS02 emulator held to xmega65
  recordings (CPU, memory, DMA, latches, the run premise, the editor
  API), and Tier X tests driving xmega65 itself on both ROMs.

### The changes in numbers

- Builds: c64-6502 20 790 → 20 732 B, c64-6510 21 232 → 21 080 B,
  m65-45gs02 24 400 B (new); c64-65c02 (21 688 B) dropped.  Every C64
  byte change was deliberate and recorded (hashes, budgets).
- Repository: 247 files, +100 692 / −14 068 lines — source 42 files
  (+6 800 / −3 868), tests 97 files (+76 378, most of it golden
  recordings), docs 42 files (+13 064 / −5 641).
- Tests: 5968 (Tier U and I) and 168 Tier X on 920413 and 920421.

### Unplanned changes

- **P4b** — dropping the 65C02 from both targets came mid-way, after
  P4 had added it to the m65 set (D-P4-10); it took a delta, two
  approvals and five code steps, and simplified more than it removed.
- **Prerequisite bugs** found by P4's analysis and fixed first: the
  bit-op mnemonics were never assembled; `.cpu` / `u` did not enforce
  the build's CPU set.
- **Found while coding, fixed**: CBDOS's calls return under the
  KERNAL's map record (D-P3-8); disk.s's `jmp (callback)` could sit on
  `$xxFF` (BSS 2-aligned); mode_parse's ZPREL kept only a low byte;
  the Makefile accepted any `CPU` (`CPU=6503` built a broken PRG).
- **Found by the reviews**: a failed `.` re-entry left a REL16 request
  set; `t` on `JSR (ind)` into ROM did not step over; `dasm_insn` read
  through a far pointer with stale bank bytes; a test that could not
  fail; `asm_slot`, a write-only ZP cell since before m65.
- **Outside the plan, at the operator's request**: the themes
  (CLOUDY the default everywhere).

### Follow-ups

- **A3b** — recompact ZP over the freed bytes ($0F, $13, $2C, $43): a
  userland-contract change, its own cycle (D-P4-4).  *(2026-11-20:
  moved out of R7 as a C64-only item, TODO § Planned, ZP compaction
  (c64); it changes no user contract — the C64 swaps all of
  $00–$7F.)*
- **The C64 KDATA bound** — the linker does not stop a KDATA overflow
  into KBSS (TODO § M65, known issues).
- **bbbc64** — its golden copies of cse's tables are stale, and the
  hand-numbered profile scheme in the shared `instruction_set.py` no
  longer drives anything; one coordinated cycle in both repositories.
- **The m65 cartridge** — a later release (TODO § Later release).
- **Hardware** — real MEGA65 drive timing and the VICE walk
  ([vice_test_plan.md](vice_test_plan.md)) stay manual.
- **The method** — the amendments the P3, P4 and P4b entries below
  suggest (the milestone-close greps, the dead-cell grep, the
  generated-fact `.ifdef` check) landed after the close, with every
  other open item of TODO § CDD amendments pending (2026-11-20).

---

## P4b — review of the assembly and disassembly chain (2026-11-20)

Operator-invoked after P4b ("the cmos surgery"): strip obsolete
complexity and duplication, update comments and docs.  Four
reviewers at once (generators; the assembler chain; dasm, REPL and
debugger; docs and tests), findings verified against the live code
and, for the generators, by byte-identical regeneration.

### What worked

- Asking each reviewer to measure (listings, `cmp` of regenerated
  tables, which builds' bytes a change touches) made the findings
  actionable without a second pass: every "byte-identical" claim held.
- The cross-file duplication (mode numbers in four files, the longest
  instruction in two, `cpx #4` for the 45GS02) was visible only to a
  reviewer told to look across modules; a per-module review had
  missed it twice.  One generated include ended it.

### What didn't

- `asm_slot` had been a write-only ZP cell since before the m65 work:
  dead stores are invisible to tests and to a reader who trusts a
  name.  A dead-symbol grep belongs in the Quality Sweep.
- Hand-derived `.ifdef` switches (`BIT_OPS` from `CMOS_SUPPORT` /
  `MEGA_SUPPORT`) encoded a coincidence, not the rule; the generator
  knows the rule and now emits the switch.

### Suggested amendments

- **Tier C:** the Quality Sweep greps for write-only ZP / BSS cells
  and for `.ifdef` conditions that restate a generated fact by hand.

---

## P4 — Quality Sweep and code review of the milestone (2026-11-19)

Operator-invoked over P4's commits (`c339e39^..86d5f2f`): five
independent reviewers at once — two doc lenses (doc slice → code,
measured; defect classes: status, superseded rulings, duplication,
layering, readability), the assembler side, the disassembler / REPL /
debugger side, the tests — each finding verified against the live
code before it was resolved.  Output mode: resolve, one commit for
the docs, one for the code and tests.

### What worked

- The two doc lenses agreed where they overlapped (the README `u`
  row, the prefixed length "2–5" that is 3–5, dasm's KDATA) and
  otherwise found disjoint classes: measured facts (asm_line's BSS is
  13 B on m65, the `$x3` branch class is `(op & $1F) = $13`, a stale
  "mutable locals in CODE" caveat from before P3) against structure
  (rulings D-P4-10 amended but quoted unamended in four places, the
  retired m65 `oplen_tbl` still promised by D-P4-5 and T3).
- The code reviewers reproduced their two bugs on M65Emu: a failed
  `.` re-entry left `asm_rel16` set for the next branch; `t` on
  `JSR (ind)` into ROM did not step over as `JSR` and `BSR` do.
- The test reviewer mutated a copy and found a test that could not
  fail (`assert x == a if c else b` parses as a conditional assert)
  — the Q peel enabled at `asm_cpu` 3 passed every behaviour test;
  only the golden file's speed total caught it, by chance.

### What didn't

- The milestone's Step 5 again left future tense ("`6502` until P4")
  and slice 1's header as plan; the P3 amendment (grep the milestone's
  name in future tense) was not run at the close.
- Rulings amended mid-milestone (D-P4-10 adding the 65C02) were
  amended where decided, not where restated — the P3 lesson again.
- Tests written against a new contract checked the error count, not
  the effect (`.cpu`, `u` starting from the value they set).

### Suggested amendments

- **Tier C:** the milestone close runs the P3 grep, and for each
  ruling amended during the milestone a grep of its old wording.
- **Testing:** a selection test starts from a state the selection
  changes; a contract test asserts the effect, not only "no error".

### Closing summary

About 60 doc findings resolved; on the code side two bugs fixed with
tests, `dasm_insn` made bank-correct and the debugger's caller, m65
code simplified (MEGA-only, C64 PRGs byte-identical), one cannot-fail
test fixed and the weak ones strengthened.

---

## P3 — Quality Sweep and code review of the milestone (2026-11-19)

Operator-invoked over P3's commits (`654b442..678c93b`): a scoped
Quality Sweep with two doc lenses, *doc-slice + code-first → doc* and
*doc-defect-class fan-out* (duplication, layering, status/temporal,
readability, the cartridge ruling), then a code review of the same
range.  Output mode: resolve, one commit for the docs, one for the
code.

### What worked

- Two lenses, disjoint finds.  The doc-slice prober measured (map,
  `.lbl`, ROM bytes) and found wrong facts: `3.F263` is 920413's
  address, not both ROMs'; the Tier X D81 test boots the *debug* PRG
  on its own D81, not the release image; `kmap_swap` runs at every
  fresh start too; `make size` on m65 omits 689 B of segments.  The
  defect-class prober found structure: the cartridge postponement
  restated nine times, `PLAT_CRT` binding to nothing, the CBDOS unit
  rule in five docs, milestone history inside module contracts.
- Verifying a prober's suspect against the ROM images settled it in
  one script (both snapshots' `LDQ $011C` sites).
- The code reviewer reproduced its one correctness finding on
  M65Emu (an NMI in `_rtu_body`'s window) instead of reporting a
  smell.

### What didn't

- The milestone's own Step 5 left the status line two milestones
  stale, the P3 block half plan, half record, and a ruling ("32 K
  type-0 CRT") its own analysis had refuted.  A ruling amended by
  the operator was amended where it is quoted, not everywhere it is
  restated.
- Restating a decision "for context" in every doc it touches is the
  duplication that decays: each restatement of "a cartridge is a
  later release's" had to be found and deleted.

### Suggested amendments

- **Tier C:** at a milestone's close, grep the corpus for the
  milestone's own name in future tense ("with P<n>", "P<n> adds",
  "until P<n>") and for every operator ruling it amended.

### Closing summary

About 40 doc findings resolved (status, duplication, layering, wrong
facts); the code findings went to the code-review commit.

---

## R7 — CDD Maintenance + first Quality Sweep (2026-11-18)

A repo-wide CDD Maintenance pass ("the contract drives the code, not
the other way around"), then the first CDD Quality Sweep after its
backport from bbbc64.  Output mode: file everything in TODO.md
§ "CDD Maintenance + Quality Sweep findings", then fix every item,
one commit each.  About 80 items, closed in ~220 commits on `m65`
by parallel worktree tracks (debugger, assembler, editor/build, IEC
drive, cleanup, REPL leftovers, six doc groups) and a final merge.

### What worked

- **Six lenses, disjoint yields.**  Doc-slice (Maintenance item 3)
  found the doc drift; the source-first assembler edge probe 13 code
  bugs; the lifecycle matrix 8 (state left behind: `bp_table` wiped
  by `cse_recover`, `$00` left in user code by `unpatch_all`); live
  example execution 7; cross-doc fact clusters the restated-facts
  families; the task-driven cold reader the missing guidance (REPL
  dispatch, asm_src helpers, size-gate procedure).  No lens found
  another's class.
- **Reproduce before filing.**  Every prober finding was re-run from
  a script under the session scratchpad before it reached TODO.md;
  none filed that way was refuted later.
- **The ownership audit as merge oracle.**  After the merge it flagged
  `dev/repl_test_stub.s` as unclaimed: a modify/delete conflict had
  resurrected a file the disk track deleted.  No test noticed (nothing
  links it).
- **A "dead code" item hid a bug.**  `ed_status_dirty` was filed as
  dead.  Asking which path it was meant to cover found RETURN on the
  bottom row: `ed_scroll_up` redraws no status, so a clean source
  stayed without its `*`.  The fix pinned the scroll path first.
- **Separate budget commits.**  Every fix that grew a PRG left the
  budget to its own commit, so the merged re-measure
  (20 918 / 21 261 / 21 841 B) was one auditable step, and the CODE→BSS
  and dead-code fixes lowered it again (20 886 / 21 229 / 21 809 B).

### What didn't

- ***Tracks cut from the wrong base.***  The worktrees were created
  from `main`, not `m65`; every agent had to reset first.  Evidence:
  the setup step added to the fix and doc briefs.
- ***Per-branch ratchets do not compose.***  Each track lowered or
  raised `BUDGET` against its own base, so the merged file held the
  last branch's number, not the merged size.  The gate failed until
  re-measured.
- ***Tests written against a stub of a layer another track replaced.***
  `test_save_prg_payload_leaves_code_read_only` stubbed the KERNAL
  vectors because C64Emu had no drive; the IEC track's status read
  then made it fail at the merge.  It now saves to the virtual 1541.
- ***Duplicate filing.***  "Chained steps skip the `;!range` gate"
  was filed in two subsections; one track ticked one copy.
- ***Renames leave audit exclusions behind.***  `ddd_log.md` →
  `cdd_log.md` left the numbers and phase-marker audits excluding a
  file that no longer exists, so the log's quotes read as drift.

### Suggested amendments

- **C3. Parallel tracks: base, budget, merge check.**  Cut every fix
  worktree from the integration branch; re-measure `BUDGET` once at
  the merge in its own commit; after the merge run the ownership
  audit (it catches resurrected files) and the full suite before
  ticking.  Home: [testing.md](testing.md) or
  [build_system.md § size gate](build_system.md).  Likely **Tier C**.
- **A-R7. Filing dedup.**  Before filing a finding, search the open
  findings section for the same defect; one item per defect, with
  cross-references.  Home: [README § CDD Quality Sweep](README.md#cdd-quality-sweep)
  discipline.  Likely **Tier A**.

### Closing summary

The contract now drives the code again: every finding is fixed or
ticked with its commit, every gating audit is clean (no known link
suspects left), and no CODE segment holds mutable bytes.  The sweep
proved the six-lens fan-out and added one technique to the inventory
(dead-code purpose).  The next round inherits the m65 slice-2 work
and amendments C3 / A-R7.

---

## Phase 26 — v0.1 Release

**Scope:** the v0.1 release-cycle session covering rc1 → rc4 → v0.1.
Five rc1-VICE bugs caught, fixed, and re-tested through three
release candidates; eight permanent documentation-audit scripts
landed under `dev/`; ~50 doc drift fixes; the project published
to `github.com/cr/cse` with MIT licensing and a v0.1 GitHub
Release carrying disk-image + per-CPU PRG artifacts.

### What worked

#### Probe-first debugging unblocked the recurring CHROUT-jank fix

The cursor-jank bug went through THREE landings before reaching
the right code — and the first two were *enumeration-driven*
(rc2 attempt 1 in `reset_screen`; rc2 attempt 2 in `refresh_body`).
The third (rc3) was *probe-driven*: I wrote
`dev/probe_chrout_zp.py` to enumerate which ZP bytes KERNAL
CHROUT actually mutates, and `dev/probe_plot_with_corrupt_ldtb1.py`
to demonstrate the PLOT-with-corrupt-LDTB1 mechanism.  Both
probes ran in py65 against the real C64 KERNAL ROM.  The first
probe revealed that CSE's `io_putc` *bypasses KERNAL CHROUT
entirely* — so the kernel-mode NMI path I'd been patching could
never have been corrupting KERNAL ZP in the first place.  The
second probe demonstrated that PLOT(10, 5) lands on row 9 col 45
when LDTB1 is corrupt, which IS the user-visible jank.

After two enumeration-based attempts that fixed nothing, one
~30-line py65 probe gave the answer in 5 minutes.  This is
exactly the discipline the Phase-25 A1 amendment proposed.  The
amendment paid for itself within one session of becoming policy.

#### Mechanical doc audits surfaced real drift the eye missed

Eight audit scripts landed under `dev/` (umbrella `audit_doc.py`).
Combined, they caught ~50 documentation drift issues that
manual reading had missed across multiple Phase-25-Maintenance
passes.  Notable wins:

- ZP overview claimed "85 bytes ($02-$56)" — actual is 118 bytes
  ($02-$77).  Phase-21 added 33 bytes that no doc touched.
- BSS counts in `dasm.md` and `main.md` off by 3 and 3 bytes
  respectively (added but unaccounted-for `.res` directives).
- "Depends on" lists in `editor.md`, `asm_src.md`, `mn_classify.md`
  named modules that had been refactored away.
- Symbol renames (io_cx/io_cy → CUR_COL/CUR_ROW, _expr_eval →
  expr_eval, clear_eol → io_clear_eol, etc.) — 25+ stale refs.
- `kernal_bank_*` attributed to `symtab.s` but lived in `mem.s`.

The umbrella now gates release-readiness mechanically.  A
maintainer running `dev/audit_doc.py --quiet` before a tag gets
a 30-second guarantee against the entire class of structural
drift.  This is the Phase-25 amendment direction made permanent
infrastructure.

#### Linker-map source-of-truth beat text parsing

The first version of `audit_doc_module_bss.py` parsed `.res`
directives from `src/*.s` directly — and false-positived on
`.res (BP_SLOTS + STEP_SLOTS) * SLOT_SIZE` (breakpoints.s) and
`.res FILENAME_MAX + 2` (repl.s) because expressions need
constant evaluation.  Switched to reading the linker map
(`build/debug/cmos/cse.map` "Modules list" section) which has
the post-evaluation byte counts.  False positives → zero.

Lesson catalogued: when auditing assembled code for size /
layout claims, the linker map is the source-of-truth.  Don't
re-implement what the assembler/linker already computed.

#### CDD discipline survived all four rc cycles

Every fix went through the seven steps: doc → CDD analysis →
TDD analysis → implement → differential CDD → commit → report.
Even the failed CHROUT landings went through their full cycles
— each had an honest commit message acknowledging why the
*previous* attempt was wrong.  Result: the bug entry in
`doc/TODO.md § Bugs` reads as a worked example of the
"three-landings-before-it-landed-right" pattern, which is
*more useful* than a single clean fix would have been.

The system worked exactly as designed: wrong attempts get
DOCUMENTED, not hidden.

#### VICE test plan generalised from per-rc fix-list to permanent gate

Initial intent was a checklist for v0.1 final readiness.  Once
written, the structure obviously generalised: `doc/vice_test_plan.md`
is now a permanent test-plan reference where § E (rc-fix
verifications) refreshes per release but A–D, F–H stay constant.
Future v0.2 / v0.3 inherit it.

The Phase-25 A2 amendment (TODO closure with commit) and the
new permanent test plan together close the loop:
findings → bug entries → fixes → permanent VICE-verifiable
contract.

#### Public-publication mechanics were trivial after the discipline

The transition from "tagged v0.1 locally" to "live at
github.com/cr/cse" was three commands: `gh repo create`,
`git push -u origin main`, `git push origin v0.1` (plus
`gh release create` for the binary release page).  Total
elapsed time: ~3 minutes once SSH→HTTPS auth was configured.

The reason this was trivial is that everything was already
in shape: README rendered correctly with screenshots,
LICENSE auto-detected by GitHub for the sidebar badge, all
audits green, all rc tags accumulated as a public tag history.
The discipline did the publish.

### What didn't work

#### Same-bug-class multi-landing is a correctness smell I missed in real time

Three landings on the CHROUT-jank bug.  Phase-25 had A1 (probe
before enumerating) but I didn't internalise the principle as
a *real-time signal*.  The pattern: when a fix doesn't resolve
the user-reported symptom on first try, the second attempt
should NOT be "narrow the scope of the same enumeration" —
it should be "stop, write a probe, reset assumptions."  I did
attempt 2 (narrow scope) and only after that failed did I
write the probe.

Lesson for amendment: explicit "second-landing trigger" — if a
fix doesn't resolve the reported symptom, the *next* action is
mandatory probe-writing, not another enumeration attempt.

#### Audit-suite false positives delayed the initial value

Step 1B (symbol existence) initially flagged 198 names.  Most
were false positives: module file names referenced as concepts
("the asm_src module"), build-time `-D` macros, KERNAL ROM
addresses CSE references but doesn't define, conceptual handler
names (`cmd_continue` is `@h_c` in code).  Spent ~30% of the
audit-development time iterating filters before the audit gave
clean signal.

The right pattern, in retrospect: pick mechanical-fail gating
tests EARLY (false negatives are fine — bug entries can be
filed for residuals), then refine.  Don't try to ship a
zero-false-positive audit on the first cut.  The Phase-25 A4
amendment direction (enum codes over booleans) generalises:
report-only audits should escalate to gating only when their
false-positive rate is genuinely low.

#### License + ROM attribution were caught by the user, not by the corpus

The user caught the missing LICENSE during pre-tag.  I caught
the MEGA65-ROM-without-attribution on `gh repo create`.  Both
should have been gated by a `release_checklist.md` (mechanical
pre-flight).  Both are exactly the kind of "we forgot something
obvious" issue that a checklist catches and a verbal "I think
we're ready" doesn't.

#### Semantic correctness of user-facing examples is a class the audits don't catch

The README's `.org $C000` examples would have crashed CSE if
pasted by a user (CSE runtime is at `$7B00-$CFFF`; user code
at `$C000` corrupts CSE's own BSS).  The structural audits
catch broken cross-refs and stale numbers but not "this
example, if executed, breaks the system."  This is a different
drift class — *semantic* validity of examples — and warrants
its own audit step.

The user caught the C000 issue and asked me to double-check;
I found 3 residuals beyond the user's pass.  This is the kind
of finding a Step-5-style "examples-as-tests" audit would
catch automatically.

### Suggested amendments

These are concrete proposals, none of which landed in this
session.  They feed the next Maintenance round.

#### A6.  Probe-first debugging: second-landing trigger

**Proposal**: amend `doc/README.md` § CDD Method Step 4
(Implementation) or a new subsection: "When a fix does not
resolve the reported symptom on first attempt, the next action
is *mandatory probe-writing* — not another enumeration-based
fix.  Multi-landing fixes (more than one attempt at the same
bug class in a session without a probe in between) are a
correctness smell.  The probe is what reveals which assumption
was wrong; without it, the second attempt is just noise."

The motivating evidence is in this Log § Same-bug-class
multi-landing.  The Phase-25 A1 amendment proposed probe-driven
verification of *findings*; A6 extends it to probe-driven
verification of *root causes* before re-attempting fixes.

#### A7.  Pre-publish release checklist

**Proposal**: add a new `doc/release_checklist.md` (or section
of `doc/vice_test_plan.md`) covering the mechanical pre-flight
before any tag intended for public release:

- LICENSE file present + author/year correct.
- All committed binary artifacts have provenance documented
  (rom/README.md style).
- README user-facing examples use only addresses in
  workspace ($0800-workend) or KERNAL ranges; no examples
  referencing CSE runtime ($7B00-$CFFF).
- `dev/audit_doc.py --quiet` reports all gating audits green.
- All rc tags pushed to remote.
- v0.x release page exists with binary artifacts attached.

Both LICENSE and ROM attribution were caught last-minute this
session — exactly the class of issue a checklist catches.

#### A8.  Semantic-correctness audit for user-facing examples

**Proposal**: Step 5 of the doc-audit plan
(`examples-as-tests`, currently filed as v0.2 candidate)
gains a *semantic correctness* dimension beyond mere
assembleability: every `$XXXX` in user-facing prose
(README.md, doc/assembler_syntax.md) that names a memory
location should be classified safe / unsafe based on the
runtime memory map.  Unsafe addresses (CSE runtime, BSS,
KERNAL ROM under-RAM) flag for review.

The motivating evidence: three `$C000` residuals in README
this session, all of which would have crashed CSE if
executed.  The user's `.org $C000` cleanup pass caught
some; the others survived.  A mechanical scanner that
knows the memory map would catch all of them.

#### A9.  Audit-suite gates for v0.x final tags

**Proposal**: amend `doc/release_checklist.md` (per A7) to
formally require all gating audits in `dev/audit_doc.py`
green before any tag without an `-rc` suffix.  Currently the
umbrella exists and is recommended; A9 makes it required for
release tags.  Combined with A7, it converts a discipline
into a process.

### Closing summary

Phase 26 closed cleanly: v0.1 published at github.com/cr/cse,
five rc1-VICE bugs all closed and retested, ~50 doc drift
fixes, eight permanent audit scripts under `dev/`, MIT
licensing applied, ROM attribution documented, release page
with disk-image + 3 PRG variants.  The CDD System held
through four rc cycles.  Every bug entry traceable from
symptom → root-cause-via-probe → fix → regression test →
public release.

Phase 25's five amendments (A1-A5) all landed implicitly via
the work this session demanded.  A1 (probe-first) was
internalised the hard way (three landings before it stuck).
A2 (TODO closure with commit) was honoured automatically.
A3 (stale-marker grep) became `audit_phase_markers.py`.  A4
(enum codes) didn't apply directly but informed the
report-only-vs-gating audit distinction.  A5 (cross-module
handoff in Step 2) showed up as the audit infrastructure
itself.

The four new amendments above (A6-A9) extend the system from
*correctness discipline* into *release-readiness gating* —
the mechanical pre-flight that closes the loop between
"tested" and "shipped."

Next is v0.2: the audit suite catches its first generation
of drift, the new amendments apply at every release, and
the CDD whitepaper takes the methodology where the corpus
documentation can't reach.

---

## Phase 25 — Release Polish

**Scope:** the v0.1 release-polish session covering ~18 commits from
the single-letter-label fix through the Phase 25 CDD Maintenance pass.

### What worked

#### The Step 2/3 approval gate caught multiple wrong directions

The CDD Method's mandatory analysis-and-approval gate before
implementation paid for itself several times:

- **Single-letter label fix.**  My first proposal was a per-call
  `_au_no_acc` flag.  The approval gate forced me to articulate an
  alternative ("Approach 1: ACC takes precedence" vs "Approach 2:
  symbol takes precedence with ACC fallback").  The articulation
  itself revealed Approach 2 was infeasible in a two-pass assembler
  (forward-ref symbols defeat pass-invariant decisions) — a
  conclusion I hadn't reached before being asked.
- **`.dw` / `.res` differential.**  Initial fix tolerated all error
  classes on pass 0; the user pointed out pass 0 *needs no warn at
  all* because size is value-independent for `.db`/`.dw`.  That
  insight didn't survive my first design pass; it survived the
  pushback at the gate.

The lesson: presenting two named approaches (with explicit feasibility
claims) is much more useful than presenting one and asking "OK?".  The
contrast surfaces hidden assumptions.

#### Doc-first made implementations mechanical

Writing the "ACC vs label disambiguation" matrix in `addr_mode.md`
*before* touching code turned the implementation into a translation
exercise.  Each table cell mapped to a code path; tests targeted
cells; the doc and the code converged automatically.  The same
worked for the error-category cleanup (asm_err.md error code table
was the spec, code followed).

#### Differential CDD Analysis (Step 5) caught real drift

Several times Step 5 found a doc-code mismatch I'd introduced
during implementation:

- The shadow-warning emission was documented as "asm_line emits"
  but the implementation had `asm_src` doing it.  Step 5 caught it;
  asm_src.md and asm_line.md got reconciled.
- The optimization-round helper extraction (`_bad_val_err`) updated
  call-site code but I'd forgotten to update the count in the
  `### Memory` table of the affected modules — Step 5 caught it.

#### Escape Analysis discipline preserved evidence

When the truncation bug surfaced during a pha/pla audit, the
CDD-trained instinct was "file the bug, don't conflate with the
optimization commit."  That kept the optimization commit clean and
let the truncation fix get its own first-class entry, test, and
explanation.  The principle worked: discoveries are evidence, not
opportunistic patches.

#### Bundled testing held up

The asm_core / asm_src bundles continued to pay off.  When the
error-category refactor renamed `asm_expr_err` → `asm_err_code`,
the failure surface was *exactly* the bundle that linked the
renamed symbol — three short link-error iterations and the test
suite was green.  No mock / stub gymnastics.

### What didn't work

#### Agents over-promised, often confidently

This is the strongest finding of the session.  Three different
optimization-survey agents returned HIGH-confidence findings that
were false positives on verification:

- "`set_cpu` uses lda/cmp/sta only, all preserve C" — but `cmp`
  affects C.  An hour saved by NOT applying the agent's "carry-
  preserving tail-call" suggestion.
- "`_asm_line_core` dead export" — actually used by tests via the
  label-file lookup (`emu.sym("_asm_line_core")`).  Agent's
  `.import` grep didn't model that consumption mode.
- "`asm_org` / `asm_size` / `asm_errors` dead exports" — same
  pattern.  Tests consume them via `s["..."]` lookups.
- "Inline `_expr_eval_inner` saves ~17 B" — the proc has a *dual
  entry label* (`expr_eval_nb`) sharing the body; you can't inline
  without losing the public alias.

The common shape: agents trace control flow shallowly and don't
account for non-source-call consumers (test fixtures, dual-entry
labels, multi-exit-rts shapes).  Verification was always required;
in some rounds verification turned every HIGH finding into a
false positive.

#### Stale-comment cleanup is iterative; one sweep doesn't catch all

I cleaned up Phase 21 / Move N comments in repl.s during the broad
optimization round.  A later CDD Maintenance pass surfaced more
of the same shape in `dev/repl_test_stub.s` that I'd missed.  An
even later session-internal pass surfaced still more in the same
file.  The pattern: stale historical markers accumulate everywhere
they can hide, and a single grep against a single area is never
exhaustive.

#### TODO.md drift between fix and closure

The "Loader reverse-direction copy" entry was open in TODO.md long
after Phase 19 had landed the fix.  The closure was elsewhere in
the file (in the closed-bugs reference block) but never propagated
to retire the open entry.  This is the same shape as the
`_expr_error_str` doc typo — corpus drift between when work lands
and when the references catch up.

#### Semantic correctness of user-facing examples is a class the audits don't catch

#### Boolean abstractions outgrew their semantics

`asm_expr_err` started as a 0/1 flag for "was this error from the
expression evaluator or a syntax error?"  When the CPU-gate
escape revealed a *third* error category (`;?cpu`) was needed, the
boolean had to grow into a 3-state code.  Renaming to
`asm_err_code` propagated through 4 files.  The abstraction would
have been better as a code byte from day one — the cost of
"unused enumeration values" is zero, the cost of "rename a
public flag" is non-trivial.

#### Cross-module handoff sweep happens too late in the Method

The `.` REPL command's missing ACC label-shadow warning (an
asymmetry filed as feature work, not a bug) was discovered only
*after* the fix landed and got documented.  The cross-module
handoff — that mode_parse's flag is read by asm_src but the `.`
path bypasses mode_parse via `expr_eval` pre-evaluation — would
have been caught earlier if the CDD Analysis step (2) had been
required to include "for every code path that consumes the new
contract, identify whether it actually flows through".  Step 5
catches the doc-code drift after the fact; Step 2 should catch
the design gap before the fact.

### Suggested amendments

These are concrete proposals.  None landed in this session
(per the CDD Log's role: feed the next Maintenance round); they are
candidates for a future testing.md / README.md amendment pass.

#### A1.  Agent-finding verification principle

**Proposal**: amend `doc/README.md` § CDD Method Step 4 (Implementation)
or add a new subsection: "Findings produced by an agent are
*candidates*, not conclusions.  Each finding must be verified by an
independent grep / read / test before being acted on.  Verification
checks at minimum: (a) all consumption modes (jsr, jmp, .import,
test-fixture label lookup, indirect dispatch, dual-entry labels),
(b) the assumption underlying the finding's claim (e.g. "X preserves
C" requires reading X's body)."

The motivating evidence is in this Log § Agents over-promised.

#### A2.  TODO closure-with-commit rule

**Proposal**: amend `doc/README.md` § CDD Method Step 6 (Commit) to
require: "if the commit closes one or more entries in `doc/TODO.md`,
the same commit ticks (`[x]` and strikes-through) those entries.  A
commit that lands a fix without retiring the corresponding TODO
entry is incomplete."

The rationale is the "Loader reverse-direction copy" pattern: closed
work that stays open in the queue rots into stale documentation.

#### A3.  Stale-marker grep as a CDD Maintenance item

**Proposal**: add a new item to `doc/README.md` § CDD Maintenance
audit scope: "**Stale historical markers** — grep the corpus
(source comments AND prose) for `Phase \d`, `Move \d`, `moved to`,
`previously`, `was formerly`, `TODO:` and confirm each is either
load-bearing (describing a still-current invariant) or stale (and
therefore retired in this audit).  This is item 9, complementing
items 6 (TODO hygiene) and 8 (User manual fidelity)."

The motivating evidence: stale-marker cleanup recurred in 3 distinct
sessions despite each being thorough at the time.

#### A4.  Prefer enumeration codes over boolean flags

**Proposal**: add a new principle to `doc/testing.md` (or the
glossary): "When adding a flag byte, if there is *any* prospect of
a third state (a future error class, mode, level, etc.), encode as
a single-byte enumeration from day one.  Boolean (0/1) flags are
correct only when the underlying domain is genuinely binary and
will stay so."

The motivating evidence: `asm_expr_err` → `asm_err_code` rename in
this session.  The cost of an unused enumeration value is one byte
of code (`cmp #2`); the cost of a rename is propagation through
the entire consumer chain.

#### A5.  Cross-module handoff sweep in Step 2, not just after the fact

**Proposal**: amend `doc/README.md` § CDD Method Step 2 (CDD
Analysis) to add: "For every code path that will consume the new
contract or signal, walk the path explicitly: does the consumer
actually receive the signal under all conditions, or are there
intermediate transformations (pre-evaluation, mock paths, build-
variant differences) that bypass it?  Document the answer; if any
path bypasses, file as a known asymmetry before implementation."

The motivating evidence: the `.` REPL command's missing
ACC-shadow warning was an asymmetry that survived implementation
because Step 2 didn't audit the dot-command pre-eval path.

### Meta: should CDD Logs be regular?

The glossary entry I added describes the CDD Log as a self-review
practice; it doesn't say *when* to do one.  Three plausible cadences:

1. **Every commit** — too noisy.  Not every commit changes the
   system enough to retrospect on.
2. **Every milestone (alongside CDD Maintenance)** — natural
   pairing with the milestone audit; the Log's findings feed the
   next round.  This is the cadence I'd recommend.
3. **Every Escape Analysis** — already covered by Escape Analysis
   itself; a separate Log would duplicate.

Recommendation: amend the glossary entry to say "performed at each
milestone, alongside CDD Maintenance" — the Log is the
*reflective* half of the milestone gate (CDD Maintenance audits
the artefact; the Log audits the process).

### Closing summary

Phase 25 closed cleanly: 5 user-facing bugs fixed, 1 directive class
expanded (bare ACC), error-category surface expanded with `;?cpu`
and `;!a shadow`, ~120 B added per production variant, 55 new tests
(3057 → 3112), all CDD Maintenance items reconciled.  The CDD
System held throughout — every commit is doc + tests + code, every
audit went through Steps 2/3 approval, every escape produced
permanent corpus tightening.

The five amendments above (A1–A5) represent the *next* tightening
the system needs.  None block v0.1; all should be considered before
the next milestone.
