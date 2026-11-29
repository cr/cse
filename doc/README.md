# CSE Documentation

## Preface: Contract-Driven Development

CSE is built under **Contract-Driven Development (CDD)**: documentation is
the source of truth for design intent, interfaces, and behaviour.  Code
implements the docs; tests verify the code matches the docs.

```
  doc/        "what and why"    ← humans read and write here first
    ↓
  src/        "how"             ← implementation follows the docs
    ↓
  tests/      "prove it"        ← tests verify the code matches the docs
```

### Goals

1. **A human can understand the whole system** by reading the docs alone.
   The documentation must be complete enough that someone unfamiliar with
   the code can predict what the code does.

2. **An AI agent can work autonomously** from the docs.  Every interface
   contract, every data layout, every encoding rule must be written down
   explicitly — not left to be inferred from source.

3. **Disagreements are resolved by editing the doc first**, then fixing
   the code to match.  Never the reverse.

### Requirements

- **Terse.**  Say it once, say it precisely, move on.
- **Structured.**  Repeating patterns use repeating forms.
- **Complete.**  Every exported symbol, every ZP variable, every calling
  convention is documented.
- **Current.**  Stale docs are worse than no docs.  When code changes,
  the doc changes in the same commit.

---

## The CDD Method

All development work in this repository follows the CDD Method.
Judgement calls are expected — not every one-line fix needs a full
seven-step cycle — but the bias must always be toward following the
process.  Changes that affect design intent, interfaces, test
coverage, or documentation require the full Method.  When in doubt,
follow the steps.

**Step 1 — Documentation first.**  Update the relevant
documentation to describe the desired *state* — not the change, but
what the system should look like when the work is done.  This
creates a deliberate delta between documentation and code.  The
delta is the work to be done.  (Desired *changes* and their
rationale belong in `TODO.md`, not in the specification documents.)

*Cost line.*  The delta states the change's expected cost: resident
and KCODE bytes per build, cycles where a hot path is touched (the asm
and dasm sweeps, the editor's walkers, the symbol probe), and stack
depth where the change touches a recursive or stack-holding path (the
expression parser, the break path, the warm starts), measured on the
worst-shaped input ([testing.md](testing.md#the-tdd-method),
Principle 23).
Step 7's report and the budget-raise commit
([build_system.md § Size gate](build_system.md#size-gate)) state the
measured cost beside it.  A miss beyond 50 % of the estimate or 64 B,
whichever is larger, is a Scope Creep trigger (Step 4): the shape is
reviewed before Step 6, not recorded and passed.  Cautionary example:
v1.1's Phases B–F overshot their estimates 1.3–2.6× (Phase C's cold
code 943 B against ~550) and each miss was written down with nothing
attached; the code review after them took 4 112 B off the 6510
([CDD Log](cdd_log.md), 2026-11-26).  The same review's one operator
engine cost 3 stack bytes a pending operator, stated for the break path
and never measured for the deepest line, which reached 200 B against a
stated 160 B (TODO § Records › Fixed bugs, 2026-11-26).

**Step 2 — CDD Analysis.**  Before touching code, identify the
relevant documentation and compare it against the existing code
reality.  The analysis covers: documentation quality, coverage,
mismatches between documentation and code (including source comments
and docstrings), and recommends documentation improvements to be
made before proceeding.  The analysis must be presented for
discussion and approval.

*Cross-module handoff audit.*  When the change introduces or
revises a contract or signal that other modules will consume,
walk each consumer path explicitly during this step — not after
the fact.  For each path: does the consumer actually receive the
signal under all conditions, or do intermediate transformations
(pre-evaluation, mock paths, build-variant differences,
conditional dispatch) bypass it?  Document the answer; if any
path bypasses, file the asymmetry as a known issue before
implementation begins.  Step 5 (Differential CDD Analysis)
catches doc-code drift after the fact; step 2 catches design
gaps before code lands.  Cautionary example: the `.` REPL
command's missing ACC label-shadow warning (Phase 25) survived
implementation because step 2 had not audited the dot-command
pre-eval path, which bypassed `mode_parse`'s shadow detection
by pre-evaluating via `expr_eval` (until 2026-11-20, when `.`
began handing its line to `asm_line`).

**Step 3 — TDD Analysis.**  Defined in full in
[testing.md § The TDD Method](testing.md#the-tdd-method).  Identifies test gaps,
recommends test framework changes, and assesses automation
feasibility.  If the TDD Analysis reveals implications for the
intended code change, it must be discussed and approved before
proceeding.  The TDD Analysis must be included in the final report.

**Step 4 — Implementation.**  Tests are written first to match the
documentation (they will fail — this is expected).  Code is then
written to match both the documentation and the tests.  If
implementation requires unexpected significant changes outside the
original scope, or its measured cost misses the Step 1 cost line
beyond the bound, a Scope Creep discussion is triggered: the
unplanned changes (or the costlier shape) are presented for
discussion and approval before being put through the CDD Method
recursively.  Recursion
terminates at the discretion of the approver.

*Cycle-detection rule.*  When the same procedure (or section of
documentation) is modified three or more times in one session for
the same concern, the spec is unclear — pause and clarify with the
approver before iterating again.  Each repetition is evidence the
contract has not been pinned, not a refinement of the
implementation.  Continuing burns commits and obscures the
inflection point at which the contract diverged from the design.

*Agent-finding verification.*  When an agent (LLM, static analyser,
optimisation survey, dead-code probe, …) surfaces findings during
this step or any other Method step, those findings are
*candidates*, not conclusions.  Verify each by independent grep /
read / test before acting.  Verification covers (a) all consumption
modes of the symbol or pattern in question — direct call, `jmp`,
`.import`, test-fixture label lookup, indirect dispatch, dual-entry
labels — and (b) the assumption underlying the finding's claim
(e.g. "X preserves carry" requires reading X's body, not trusting
the finding's summary).  A high-confidence finding that turns out
wrong costs a commit cycle.  Cautionary example: Phase-25
optimisation surveys returned three high-confidence false positives
(`set_cpu` carry-preservation; `_asm_line_core` / `asm_org` /
`asm_size` / `asm_errors` "dead" exports actually consumed via test
label lookups; `_expr_eval_inner` inlining blocked by dual-entry
label `expr_eval_nb`).

*A deferred item is a finding.*  The rule covers findings recorded for
later as well as findings acted on: an item entering a deferred list
(a review's, a sweep's, a TODO's) states a claim that has been
reproduced or read in the live code, with its evidence named, so the
round that picks it up does not start from a false premise.
Cautionary example: the 2026-11 code review deferred "`io_repc` has no
caller left" from a round agent's summary; the test-only audit refuted
it the same day (`?`'s signed column calls it).

*Probe-first debugging: second-landing trigger.*  When a fix
does not resolve the reported symptom on the first attempt, the
next action is **mandatory probe-writing**, not another
enumeration-based fix.  Multi-landing fixes (more than one
attempt at the same bug class in a session without a probe in
between) are a correctness smell, not a refinement: the probe
is what reveals which assumption was wrong; without it, the
second attempt is just noise.  This rule extends
*Agent-finding verification* — which guards against acting on
unverified candidates — into the post-action case where action
was taken and didn't land.  Cautionary example: the Phase-26
CHROUT-jank bug went through three landings before the correct
fix; the first two were enumeration-driven and the third was
probe-driven (`dev/probe_chrout_zp.py`,
`dev/probe_plot_with_corrupt_ldtb1.py`) — the probes revealed
that earlier attempts had been patching the wrong code path
entirely.

**Step 5 — Differential CDD Analysis.**  After implementation, a
second CDD Analysis identifies all documentation discrepancies
created by the development work.  The required documentation
updates are then implemented.

*Old-fact grep.*  When the change alters a stated value — an
address, a size, a range, a count, a routine's or a cell's name, a
mechanism — grep the corpus (`doc/`, the root README, source
comments, test docstrings) for the old value and its phrasing before
Step 6; every hit is updated or justified in the commit.  The update
spans every document that states the fact, not only the module's
own ([§ CDD Maintenance](#cdd-maintenance) item 10 does the same for
a milestone's rulings).  Cautionary example: the 2026-11-21 bug round
moved `disk_local_ptr` and left the C64 ZP range stale in
memory_design.md and platform_layer.md; after v1.1 Phase F, zp.s's
header still gave `$7F` as the first free byte.

**Step 6 — Commit.**  All changes — documentation, tests, and
code — are committed to version control.

*Granularity rule.*  One fix per commit unless the fixes are
trivially co-dependent (one cannot land without the other in the
same diff).  Independent fixes that happen to land in the same
session belong in separate commits: each easier to bisect,
easier to revert individually, easier to credit in a changelog.
Bundling unrelated fixes erases the "which change broke this"
trail without saving any work.

*TODO closure rule.*  When a commit lands work that closes one
or more entries in `TODO.md` — a fix, a feature, a methodology
amendment — the same commit ticks (`[x]`) and strikes through
(`~~…~~`) those entries.  A commit that lands the substantive
work without retiring the TODO entry is incomplete: the open
entry will outlive its purpose and accumulate as noise that the
next CDD Maintenance round must triage.  Closure happens
contemporaneous with the work, not as a separate cleanup pass.
Cautionary example: the *Loader reverse-direction copy* entry
stayed open in `TODO.md` long after Phase 19 had landed the
fix; closure had been recorded only in the closed-bugs reference
block.

*Known-limitation rule.*  A limitation accepted at commit time — a
case the change knowingly leaves unhandled, a check known to be
conservative or incomplete — is written into the owning doc's
Caveats or filed in `TODO.md` in the same commit, never only into
the commit message.  A commit message is not read again; the doc
and the TODO are.  Cautionary example: `0433634` accepted that the
editor's TAB cap "may under-refuse" in its message alone; the same
blind spot in the printable cap (a character before a tab moves the
tab a whole stop) shipped for seven months (TODO § Records › Fixed
bugs, the editor cap, 2026-11-21).

**Step 7 — Final CDD Report.**  A summary of all changes made to
the repository (documentation, tests, code), highlighting any
unplanned changes, stating the measured cost against the Step 1 cost
line, and suggesting future improvements.  A module ported from
another language or another shape is a baseline, not an optimized
state: its module doc carries *ported YYYY-MM, structural review
pending* until a [CDD Code Review](#cdd-code-review) round has had
it ([templates/module.md](templates/module.md)).

The CDD Method does not have an opinion about how the plan that
triggers it was created.  It starts with a plan and ends with a
report.

---

## CDD Maintenance

The CDD Method protects the corpus during active development.  CDD
Maintenance is the complementary recurring process that catches drift,
gaps, and decay that no single change introduced — or that predates
the CDD System entirely.

**Trigger:** at each project milestone, before the milestone commit,
alongside the [CDD Code Review](#cdd-code-review) gate.

**Audit scope:**

1. **Template conformance** — all documents in a templated category
   conform to their template.
2. **Ownership completeness** — every file in the repository is
   claimed by exactly one document.  Unclaimed files are corpus
   gaps.  See [§ Ownership](#ownership) for the full contract.

   (a) **Forward and backward link.**  For each owning document,
   verify every owned file's back-link points to this document.
   Files whose row in the owner's Owned files table carries an
   explicit `back-link-exempt` annotation are skipped at this
   step (the audit script enforces this mechanically).

   (b) **Exempt-file walk.**  For each `back-link-exempt` row in
   any Owned files table, walk the file.  Has it changed since
   the last audit in a way that requires a change to the owning
   document or downstream consumers?  Findings surface in the
   Maintenance Report under the Ownership category, presented
   for operator review at the standard report-stage approval
   gate.  Each exempt-file-walk finding is dated, names the
   file, and either records "no propagation needed" or describes
   the propagation required.  TODO entries arise downstream of
   operator approval, per the standard CDD Maintenance output
   flow.
3. **Doc-code fidelity** — each module doc matches its source file:
   function signatures, ZP addresses, algorithms, clobber rules.

   **The direction of a fix.**  A fidelity pass brings *descriptive*
   clauses in line with the code (a renamed symbol, a moved cell, a
   clobber list).  A *behavioural* clause the code contradicts — what
   a key, a command or a routine promises to do — is not rewritten:
   it is filed as a bug in `TODO.md` § Bugs for the owner, the doc
   unchanged (§ Preface, goal 3: never the reverse).  Rewriting it
   makes the doc and the code agree and erases the only record that
   the code is wrong.  Cautionary example: `062863e` (2026-11-18), a
   pass "interface and behaviour match editor.s", replaced "input is
   refused when it would push a line past 39 visual columns" by the
   code's pre-check ("refused if the line is already 39 columns
   wide"); the cap bug the old sentence described was found three
   days later by hand (TODO § Records › Fixed bugs, the editor cap,
   2026-11-21).
4. **Cross-reference integrity** — all links in the corpus resolve:
   no broken targets, no stale links pointing to renamed or removed
   sections, no missing links where a concept is referenced but not
   linked to its definition or owner.
5. **Glossary health** — all terms used across the corpus are defined;
   no stale or orphaned entries.
6. **TODO hygiene** — completed items checked off; stale items removed;
   Ideas and Planned items reflect current intent.
7. **Test contract health** — xfails reviewed: graduated to bugs or
   confirmed still expected; all documented modules have a test
   contract or an explicit reason they don't.  **Test-only surface**
   ([testing.md § Test-only surface](testing.md#test-only-surface)):
   `dev/audit_test_only.py` lists every exported routine, cell or
   table no product source names besides its definition; each is
   retired with the tests that pin it, or justified in the script's
   exemption list.
8. **User manual fidelity** — the root `README.md` is the user
   reference manual linked from the splash screen.  It is not a
   corpus document (it owns no code), but it derives from corpus
   documents: `assembler_syntax.md`, `modules/repl.md`,
   `modules/editor.md`, `modules/debugger.md`, `modules/expr.md`,
   `memory_design.md`.  Verify that every command, directive,
   addressing mode, and key binding listed in the README matches
   the current code as documented in those source documents.

   **Semantic verification.**  Beyond structural drift (does the
   doc still parse, do cross-references resolve, does the
   command list match), each embedded platform-specific
   identifier — memory address, command syntax, file path,
   environment string — must be checked for *semantic*
   correctness: does the address still point at safe memory,
   does the command still parse against the current grammar,
   does the file path still exist?  A scanner that knows the
   project's runtime memory map / command grammar / file layout
   catches drift that grep-and-eyeball passes miss.
   Cautionary example: three `$C000` residuals in README at v0.1
   would have crashed CSE if executed (the address landed in
   the runtime image after the workspace was widened); a
   memory-map-aware scanner would have flagged all three.

9. **Historical-marker drift** — grep the corpus (source comments
   AND prose) for `Phase \d`, `Move \d`, `moved to`, `previously`,
   `was formerly`, `TODO:`.  Confirm each match is either
   load-bearing (describes a still-current invariant) or stale
   (and therefore retired in this audit).  Stale markers
   accumulate during refactors and feature work; periodic sweep
   keeps the corpus's voice in the present tense.  When a
   project-specific marker pattern beyond the universal set
   recurs, add it to the local sweep config.  Implemented in
   `dev/audit_phase_markers.py`, which sweeps `doc/`, the comments
   of `src/`, and the Python and assembly of `tests/` and `dev/`
   (`dev/search/`, history on purpose, excepted); the script
   reports matches sorted by frequency, ready for human triage.

10. **Milestone-close tense** — at a milestone's close, grep the
    corpus for the milestone's own name in the future tense ("with
    P<n>", "P<n> adds", "until P<n>", "stated with P<n>") and, for
    each operator ruling amended during the milestone, for its old
    wording.  A ruling is amended where it is decided and quoted
    unamended where it is restated; a milestone's Step 5 updates what
    it touched and leaves the promises it kept in the future tense.
    Cautionary example: P3 and P4 each closed with such leftovers
    ("`6502` until P4"; D-P4-10 quoted unamended in four places),
    found only by the review after the close.

11. **Size trend** — `make size-trend` compares each release build,
    module by module, with the baseline the last
    [CDD Code Review](#cdd-code-review) recorded
    (`dev/size_baseline.json`) and prints the deltas.  A build grown
    4 % or more, or a module grown 10 % and 64 B or more, puts a Code
    Review round of the grown modules on this milestone's gate
    ([build_system.md § Size gate](build_system.md#size-gate)).
    Cautionary example: between Phase 8 and v1.1 the 6510 grew from
    21 077 to 24 540 B with no review; the one that came took 4 112 B
    back ([CDD Log](cdd_log.md), 2026-11-26).

**Output:** a CDD Maintenance Report listing findings by category.
Mechanical corrections (broken links, stale comments, formatting)
that don't affect design intent may be fixed inline.  Substantive
findings become TODO items and go through the CDD Method.

---

## Ownership

[Principle 4](#4-explicit-ownership) declares that every file is
owned by exactly one document.  This section owns the ownership
*process* — the contract between owning docs and owned files,
and the audit that proves it holds.

**Trigger:** at each milestone boundary as part of
[CDD Maintenance](#cdd-maintenance) item 2.  Projects with
sufficient corpus volatility may escalate the bidirectional
check to a pre-commit (or pre-push) hook so drift surfaces
continuously rather than only at milestone gates.  The audit
script is the same; only the cadence differs.

**Audit scope:**

1. **Completeness** — every file under CDD regime is claimed by
   at least one document.  Unclaimed files are corpus gaps.

2. **Uniqueness** — every file is claimed by *exactly one*
   document.  Two docs claiming the same file is a contract
   collision; resolve on owner-of-record (the doc whose Owned
   files table landed first; later claims become
   cross-references).

3. **Bidirectional consistency** — every non-exempt owned file
   carries a back-link to its owning document.  The forward link
   (doc → file) and back-link (file → doc) must resolve to the
   same pair.

**Forward-link mechanism.**  Each owning document declares its
owned files in an **Owned files** table — see
[`templates/module.md`](templates/module.md) and
[`templates/subsystem.md`](templates/subsystem.md) for the table
shape.  Each row names the file path, its role
(`implementation`, `test contract`, `generated`, `header`), and
optional inline annotations.

**Back-link convention.**  Every owned file whose syntax permits
text references carries a back-link to its owning document in
its header:

| File type | Back-link form |
|-----------|---------------|
| Source files (`.s`, `.c`, `.py`, …) | First or second header-comment line: `; Owner: doc/modules/<module>.md` (or the language's comment-syntax equivalent). |
| Markdown files | Top-of-file `**Owner:** [path](...)` metadata line, for files owned by a parent doc rather than self-templated. |
| Build files (`Makefile`, comment-bearing configs) | Header-comment line in the language's comment syntax. |

The back-link lets an auditor (human or script) start at the
file and find the owning document, closing the loop the forward
link opens.

**Exemption grammar.**  Files whose syntax does not permit text
references — binary artefacts, generated outputs, no-comment
configs — are exempt from the back-link requirement.  Owners
declare exemptions inline at the row of the Owned files table
that carries the exempt file, by appending `; back-link-exempt
(<reason>)` to the Role cell:

| File | Role |
|------|------|
| `assets/logo.png` | generated; back-link-exempt (binary) |
| `dev/build.cfg` | generated; back-link-exempt (no-comment-syntax) |

The reason field is **required**.  There is no central exception
register: each owner declares its own exemptions next to the
file in question.  A central register would itself drift; local
annotation keeps exemption knowledge with the doc that already
owns the file.

**Audit implementation.**  The audit script reads every Owned
files table of the corpus (`doc/templates/` excepted) with its
exemption annotations; checks that every file under CDD regime —
the git-tracked files of `src/`, `tests/`, `dev/`, `rom/` and the
`Makefile` — is claimed by exactly one document (directly or through
a directory row), that every linked path exists, and that every
non-exempt owned file names its owner in an `Owner:` back-link
(a binary file needs an exemption); and walks exempt rows producing
a Maintenance Report finding per file.  A row whose path is not a
link names a local file kept out of git (a proprietary ROM): it is
neither required to exist nor under regime.  See
`dev/audit_doc_owned_files.py` for the reference implementation.
The script is the implementation of the spec; this section is
the spec.

**Output:** an Ownership audit section in the CDD Maintenance
Report listing findings by category (completeness gaps /
uniqueness collisions / bidirectional mismatches /
exempt-file-walk findings).  Findings flow through the standard
Maintenance Report → operator approval → TODO chain.

**Relationship to other processes:**

| Process | Ownership role |
|---|---|
| [CDD Method](#the-cdd-method) | Step 5 (Differential CDD Analysis) verifies the change did not break ownership invariants. |
| [CDD Maintenance](#cdd-maintenance) | Item 2 invokes this section's audit scope; sub-steps 2(a) and 2(b) are defined there. |
| [Escape Analysis](#escape-analysis) | When a bug traces to ownership ambiguity (no doc, or two), the amendment lands in the relevant Owned files table. |

---

## TDD Maintenance

CDD Maintenance audits prose against code.  **TDD Maintenance** is
its counterpart for the executable half of the Corpus: a periodic
audit of the test suite against the contracts it's supposed to
verify.  Tests drift the same way docs do — they accrete during
feature work, duplicate each other, couple to implementation,
quietly cover one cell of a matrix while claiming to cover the
whole surface.  TDD Maintenance walks the corpus module by module
and tightens the test contracts.

**Trigger:** at each project milestone (shared with CDD
Maintenance), and reactively whenever an Escape Analysis amends
a [testing.md](testing.md) principle — the new principle may
reveal gaps across modules that weren't previously considered
principle-relevant.

**Audit scope:**

1. **Contract-to-test mapping** — every exported symbol in every
   module doc has a matching correctness test OR a vocal skip.
   Walk each module's `.export` / `.exportzp` list; walk each
   documented RODATA / BSS / ZP export; each must resolve to a
   test name or a skip.  No silent gaps.

2. **Test-file naming** — one test file per source module, name
   mirrors the source file (`src/foo.s` → `tests/unit/test_foo.py`
   or `tests/integration/test_foo.py`).  Historical names get
   renamed; cross-module tests move to the module they actually
   cover.

3. **Test-bundle production parity** — every production build
   variant (Makefile `_*_DEFS`) has a matching test bundle.  No
   `.ifdef`-guarded code path lives behind a missing test config.
   This is [testing.md § Principle 10](testing.md); audit
   enforces it across the corpus.

4. **Harness dependency direction** — every test stub links real
   lower-layer modules; any mock of an L<N> symbol from an L<N>
   (or below) test bundle is a dependency-direction violation.
   Stubs provide only linker scaffolding (`__BORDER_RUN__`, test
   entry points) — never re-implement code that exists as a real
   leaf module.

5. **Mock scope** — stubs are minimal.  A stub that duplicates a
   real module's behaviour (even a small one) risks mock/prod
   divergence.  If the real module can link into the bundle, it
   does.

6. **Duplicate coverage** — two tests asserting the same contract
   clause: keep the stronger, retire the weaker with a pointer
   comment naming its replacement.  Pointer comments stay so
   future greps still land on the surviving coverage.

7. **Implementation coupling** — tests that assert internal
   state (exact byte offsets between related labels, ZP scratch
   values, internal table contents consumed only within the
   module) are demoted to vocal skips (Pattern B) or deleted.
   [testing.md § Principle 2](testing.md) is the authority.

8. **Non-contractual retention** — tests that aren't strictly
   contractual stay only if they catch a distinct regression
   class the contract-direct tests don't.  Each such test carries
   a docstring justifying its existence.  If the justification
   can't be written, the test goes.

9. **Skip hygiene** — every `@pytest.mark.skip` / `xfail` has a
   reason string matching Pattern A (out-of-tier) / Pattern B
   (subsumed) / Pattern C (cannot be enforced at any unit tier)
   from [testing.md § Principle 9](testing.md).  No silent `pass`
   bodies, no TODO skips, no unexplained `xfail(strict=False)`.

10. **Risk preamble coverage** — every high-impact gap (a skip
    whose regression could ship silently) has a dated preamble
    `⚠ TOP/HIGH/LOW-RISK L<N> GAP (per coverage audit YYYY-MM-DD)`
    with a named enforcement mechanism (VICE, code review,
    integration tier).  Expired preambles are refreshed or closed
    during the audit.

11. **Partial-result contracts have position-pinning tests** —
    per [testing.md § Principle 13](testing.md).  For every
    module, inventory the functions whose success value depends
    on ancillary state (input-pointer position, counters, residual
    markers) in addition to their return code: parsers, tokenizers,
    stream consumers, partial readers, bulk operations with
    progress counters.  Each must have a test class (or equivalent
    section) that parametrises representative inputs and asserts
    the ancillary state, not just `(rc, value)`.  A partial-result
    function with no position-pinning witness is a findings entry —
    either add the tests inline or flag as a coverage gap.

    Direct `TestStopContract`-style tests and transitive hot-loop
    pinning (Principle 13 § Transitive pinning via hot-loop
    composition) both count as witnesses.  When claiming transitive
    pinning, the vocal skip must name the hot-loop caller explicitly.

    **Dead-code sweep gotcha.**  When auditing whether a symbol has
    callers, grep for all three forms: direct `jsr <symbol>` /
    `jmp <symbol>`, the `.import <symbol>` declaration, AND the
    symbol's appearance as a pytest harness lookup
    (`emu.sym("<symbol>")` or `syms.<symbol>`).  A symbol can look
    dead by direct-call search alone when test harnesses or
    conditional code paths keep it alive.  False-negative audits
    create retirement proposals that would break builds or tests.

**Output:** a TDD Maintenance Report listing findings by category.
Mechanical corrections (rename test file, retire duplicate, move
misplaced test class to its module's file, update stale stub
comment) may be applied inline.  Substantive findings become
either TODO items (follow through via CDD Method) or new Escape
Analysis candidates (if a bug is suspected).

**Relationship to the other processes:**

TDD Maintenance is the test-corpus twin of CDD Maintenance and
inherits the same rhythm.  Escape Analysis produces principle
amendments; TDD Maintenance propagates them.  The CDD Method
continues to use TDD Analysis (step 3) for per-change test
planning — TDD Maintenance is the orthogonal periodic check that
nothing has drifted since the last audit.

---

## CDD Quality Sweep

CDD Maintenance is the **standing gate**: cadenced at every
milestone, mechanised where it can be, its audit categories fixed.
The **CDD Quality Sweep** is its parallel — an **operator-invoked**,
deep, *varied-lens* pass that goes beyond the gate's reach: an
adversarial re-examination of the whole corpus against four quality
criteria, from a **different investigative axis each time**.
Maintenance asks *"has anything drifted since the last gate?"*; a
Quality Sweep asks *"what has never been looked at from **this**
angle?"* — on the working premise that the more you look, the more
you find.  (Backported 2026-11-17 from the sibling project bbbc64,
where the process and its techniques were proven.)

**Trigger — operator-invoked.**  Unlike Maintenance, a Quality Sweep
runs only when the operator calls for one.  It is deliberate and
expensive — a parallel fan-out of adversarial probers — so it is
on-demand, not cadence-bound.  The operator may also set its output
mode (e.g. *"fix the docs, file code and tests as TODOs"*).

**The four quality criteria** (the sweep's rubric):

1. **Correctness** — code ⇔ docs ⇔ tests agree with each other and
   with the oracle: the real KERNAL ROMs under `C64Emu`, VICE and
   hardware for the C64 builds; xmega65's recordings and the hardware
   for the m65 build.
2. **Human and agent readability** — prose and code legible to both
   audiences ([§ Goals](#goals)).
3. **No duplications** — single source
   ([Principle 3](#3-single-source-of-truth)): no restated literals,
   mechanisms or cross-doc copies.
4. **Appropriate abstraction layering** — each fact in the right
   document ([Principle 1](#1-layered-depth): user manual vs module
   contract vs system doc), each routine in the right module and
   layer ([architecture.md](architecture.md)).

**Vary the axis every invocation.**  Re-running the *same* lens has
sharply diminishing returns; each invocation flips to an axis the
prior ones under-covered, and runs **at least two complementary
lenses** — they find disjoint defect classes.  The axes proven so
far (a menu, not a fixed list — grow it):

- *Doc-slice* — read each doc, verify the code matches.  Finds doc
  drift; blind to code bugs that contradict no prose.  (This is also
  CDD Maintenance item 3's lens.)
- *Source-first edge-probe* — hammer runtime boundaries, ignoring the
  docs.  Finds code bugs (crash, hang, corruption, wrong result);
  blind to doc drift.
- *Doc-defect-class fan-out* — one prober per defect **class**
  (numeric/concrete, duplication, layering, code→doc inverse).
- *Reader/completeness* — onboarding coherence, undocumented surface
  (enumerated from the CODE), live execution of the examples,
  terminology consistency.
- *Status/structure* — status-tag and temporal accuracy, structural
  integrity of diagrams, tables and maps, tests-as-corpus, stated
  limits and invariants.
- *Contract/perf* — error semantics, seam and ABI contracts,
  performance claims, build-variant claims.
- *Meta/process + deep-read* — the process corpus, its ledgers and
  the ownership graph, plus one **depth-first** adversarial read of a
  single load-bearing doc to counter the breadth passes.

**Discipline:**

- **A sweep is an "all of X" task — enumerate first.**  The lens
  decides *what* to look for; the enumeration decides *where*, and it
  is derived and checked before the reading starts, not reconstructed
  afterwards.
- **Fan out probers; verify every finding against LIVE source.**  A
  prober's report is a *hypothesis*: a doc's own prose can be fiction,
  and a prober will faithfully relay it.  **Reproduce a bug live
  before filing it** — prove reachability, not a code smell.
- **Output mode (operator-set).**  In the standing *fix-the-docs*
  mode: fix bounded, low-judgment **doc** defects inline; **file**
  code, test and systemic re-layering findings as TODO items, which
  go through the CDD Method.  A doc-, comment- or test-only change
  leaves every release PRG byte-identical (rebuild and compare).
- **One scratch directory per prober; `git status` after each.**  A
  prober writes its probes into a directory of its own, named in its
  brief, never a shared one; when it ends, the lead runs `git status`
  and reads any change in the repository before acting on the report.
  Cautionary example (2026-11-26): one prober overwrote the other's
  shared helper, and a failed `cd` wrote a probe into the repository's
  root (deleted by the prober, reported).
- **File each defect once.**  Before filing a finding, search the
  open findings for the same defect; it gets one item, and the other
  places it was seen are cross-references in that item, not items of
  their own.  Two items for one defect are closed twice or, worse,
  once.
- **Escalate like any finding.**  A confirmed bug gets a standing
  test and an [Escape Analysis](#escape-analysis); a recurring defect
  class an amendment.  A Quality Sweep is **not** a substitute for the
  per-milestone Maintenance gate or the per-change Method — it is the
  deliberate deep pass that finds what a cadenced gate's fixed
  categories and per-change slices structurally miss.
- **Record the sweep** in the [CDD Log](#cdd-log): the lenses run,
  what each found, and any technique it proved; a new technique is
  appended to the inventory below.

**Technique inventory** (the accumulated playbook; grow it as
techniques prove out).

*Verification discipline — the recurring source of near-misses:*

- **Verify every finding against live source** before acting.
- **Reproduce a bug live** — a real missing bound can be unreachable
  given an invariant.
- **Verify status by wiring, not labels** — read the dispatch table
  or the `.ifdef`, not the "done / deferred / planned" prose.
- **Verify what a number counts before "fixing" it** — a subset vs a
  total, a value count vs a slot count; then take the number from the
  tool (linker map, `make size`, `pytest --collect-only`), not from a
  doc that quotes it.
- **Verify a "gated / enforced" claim against the actual gate** — a
  doc claiming machine protection the code does not provide is silent
  false confidence.
- **Do not invent an unverifiable definition** — a terminology drift
  may hide a real *distinction*; verify before normalising.
- **When two probers disagree, resolve from source — not by vote.**
- **Enforced layer vs prose layer** — a test-enforced number cannot
  drift silently; the prose beside it can.
- **Distrust the absolute, not the mechanism** — "no X anywhere" is
  falsified by one deliberate exception; hunt the exception.

*Finding techniques — each surfaces a class the others miss:*

- **Code-first → doc** (the inverse of doc-slice) — start from recent
  commits and changed routines; catches the author's own doc lag.
- **Concrete-claim verification** — every number (sizes, free bytes,
  cycle counts, limits) against the map, the listing or the source;
  numbers decay fastest after code churn.
- **Completeness from code** — enumerate the public surface (exports,
  REPL commands, key bindings, error messages, directives) from
  `src/`, and check that each is documented and classified.
- **Live example execution** — run every worked example through the
  real assembler and REPL; a stale output is a doc fix or a code
  regression (file the bug; do not launder it into the doc).
- **Execute the corpus** — harvest every claim a machine can decide
  (stated results, error conditions, boundaries) and run them; it
  reaches the class where every static artefact is individually
  correct and the defect lies between them.
- **Phantom-constant enumeration** — collect the identifiers used in
  `src/` comments and in docs, subtract what the assembler defines,
  and read the residue: names that bind to nothing.
- **Terminology against code** — a vestigial NAME carries a stale
  model across sibling docs; several spellings of one thing are
  variants (settle on the code's name and sweep every spelling).
- **Status-tag / temporal audit** — "deferred", "planned", "done"
  tags decay silently; a shipped-but-"planned" tag misleads.
- **Diagram and table integrity** — memory maps, byte layouts and
  address tables must add up AND match the code; when a model is
  fixed, its diagram and its source comments are fixed with it.
- **Tests-as-corpus** — audit test docstrings and comments against
  the asserts and the contract clauses they claim to pin.
- **Adversarial boundary battery** — per domain: overflow, minimum,
  empty, maximum length, out-of-bounds, type edges, round-trips; each
  bug found is seeded as a standing test.
- **Lifecycle matrix** — enumerate every lifecycle event from the
  code (cold start, warm start, BRK, NMI, enter/leave editor,
  assemble, run, load, save) and every state cell; per event, list
  what it resets and what it leaves, and judge each survivor.  It
  reaches *state left behind*, which contradicts no sentence and
  never shows on a fresh fixture.
- **Cross-doc fact clusters** — take every identifier stated in three
  or more docs, group by fact family, and read each family side by
  side against the code and the owning doc; per-doc reads miss drift
  between copies.
- **Task-driven cold reader** — an agent performs a concrete task
  (add a REPL command, add a mnemonic, trace an error) from the docs
  alone, then checks each step against the code; it finds wrong
  *guidance*, which no fact check sees.
- **Pointer lands on fact** — follow every pointer to its target and
  judge whether the target *states* what the source relies on, not
  merely that the link resolves.
- **Ownership ≠ resolving link** — the link audit proves anchors
  resolve, not that the target owns the content.
- **Dead-code purpose** — before deleting code that never runs, ask
  which path it was written to cover and drive that path; the code is
  often dead because a sibling path covers the common case, and the
  uncommon one is the bug (`ed_status_dirty`: the scrolling RETURN).
- **Write-only cells** — enumerate every ZP and BSS cell and grep its
  reads; a cell that is stored and never loaded is dead state that no
  test and no trusting reader notices (`asm_slot`, write-only since
  before the m65 work, found in the P4b review).
- **Hand-restated generated facts** — grep `.ifdef` / `.if` conditions
  that combine build switches by hand; when a generator knows the rule
  the condition encodes, it emits the switch instead (`BIT_OPS` once
  derived from `CMOS_SUPPORT` and `MEGA_SUPPORT`, now `SET_EXT` and
  friends in the generated `cpu_set.inc`).
- **Deleted-identifier grep** — after a large change range, collect
  every symbol defined at its base and gone at its head, and grep the
  docs, the source comments and the tests for each; a survivor is the
  range's Step 5 miss (the 2026-11-26 sweep: eight comments after the
  code review).
- **Render-model fuzzing** — random key sequences against a model of
  every screen row, not only of the buffer; a model test that checks
  the state's numbers misses what the screen shows (the stale row
  after a bottom-row RETURN, 2026-11-26).
- **Worst-shape watermark** — measure stack and buffer depth on the
  worst-shaped input the grammar admits at the longest line, not the
  deepest-looking one (pending operators at every level: 200 B where
  plain parentheses gave 130 B, 2026-11-26).
- **Depth-first deep-read** — periodically trade a breadth fan-out
  for one adversarial single-doc read, and re-verify your own earlier
  edits while there.

*Fix discipline:*

- **Fix bounded, file systemic** — clear, low-judgment doc defects
  inline; a corpus-wide re-layering is a scoped arc, not a rushed
  edit.
- **Single-source dedup, machine-checked first** — a duplicate that
  contradicts its declared owner is a real violation; a value a test
  pins cannot drift silently, so do not over-dedup it.
- **Byte-identity** — a doc-, comment- or test-only change must not
  change a release PRG.
- **Escape Analysis on each confirmed bug** — test miss → contract
  miss → principle miss.

---

## CDD Code Review

CDD Maintenance audits the corpus; the **CDD Code Review** audits the
code against its cost.  It is the code-side standing gate: what
Maintenance is to the documents, the Code Review is to the bytes and
cycles of `src/`.  The Method keeps each change correct and
documented; it does not see slack that no single change introduced,
a second body beside a better one, or a check of an invariant the
linker could hold.  Those accumulate between reviews, and only a
pass that looks for them finds them.

**Trigger.**  At each milestone gate, alongside Maintenance, for the
modules Maintenance item 11 (*size trend*) flags, every module whose
doc carries *ported, structural review pending*
([§ The CDD Method](#the-cdd-method), Step 7), and the modules a port
forked ([platform_layer.md § Gates](platform_layer.md#gates)).  A full
round, every module on every platform, when a build has grown 4 %
since the last round or when the operator calls one.

**Objectives, in order:** size and efficiency; cycles; simpler and
more elegant solutions; readability; stale comments; dead code;
duplication; better algorithms.  Behaviour is preserved byte for byte
— every message, opcode, KERNAL call sequence and frame — except
where a deliberate change is listed in the round's delta and pinned
by a test first.

**Lenses** (each a question asked of every module; the method is
[optimization.md § The survey](optimization.md#part-ii--the-survey)):

- *Who else does this?* — cross-module: a scanner, a sequence, a
  tail, a table another module already has.
- *Does the other body do it better?* — cross-platform and
  cross-variant: a `.ifdef` pair whose bodies differ in shape, not
  only in the machine.
- *Who reads this?* — cross-caller: a return value, a flag, a
  count, a cell or a bank setting no caller uses.
- *Data or code?* — a compare chain, a run of per-case writers, an
  inline sequence that a table and one loop would replace (or a table
  that arithmetic would).
- *Invariant or check?* — a runtime test of something the layout
  already guarantees, which an `.assert` holds at link time instead.
- *What does this cost at its sites?* — a macro's expansions summed
  over the build (`make macro-cost`).
- *Where does it sit?* — layout last: tails within branch reach,
  fall-throughs.

**Discipline:**

- **Measure first** — the listing, the map, `make size`; an
  estimate is a hypothesis, and so is an agent's finding
  ([§ The CDD Method](#the-cdd-method), *Agent-finding verification*).
- **One commit per item**, its three sizes (6510 / 6502 / m65) in the
  message; a budget lowered by a won block and the runtime floor
  raised by a won page at the round's close
  ([build_system.md § Size gate](build_system.md#size-gate)).
- **A rewrite is proven by a differential run** against the round's
  base (the same inputs through both builds, every output compared).
- **Contract loosenings go tests-first**, each listed in the round's
  delta; a behaviour change is the operator's decision, deferred to
  the round's record until it is made.

**Output:** the commits; a record in `TODO.md` (measured by round,
the behaviour and contract changes, the deferred items — each verified
before it is written down, [§ The CDD Method](#the-cdd-method), *A
deferred item is a finding*); the size
baseline re-recorded (`make size-baseline`), which resets Maintenance
item 11's trend; a [CDD Log](#cdd-log) entry.  A round that removes
more than 5 % of a module is a size escape
([§ Escape Analysis](#escape-analysis)).

---

## Escape Analysis

The CDD Method protects the Corpus during planned change; CDD
Maintenance catches drift at milestone boundaries.  **Escape
Analysis** is the third entry point — reactive, invoked whenever a
bug is discovered that the test suite failed to catch.  Every such
bug is evidence that the Corpus was silent or ambiguous where it
should have been prescriptive.  Fixing only the bug wastes the
evidence; Escape Analysis turns the escape into a permanent
tightening of the Corpus.

**Trigger:** a bug found in production, by manual inspection, by
a new contributor asking "what should this do?", or by any other
route that exposes behaviour the test suite silently accepts but
should have rejected.  Applies equally to functional bugs, test-
harness bugs, and doc-code fidelity gaps.

**Size escapes.**  A [CDD Code Review](#cdd-code-review) round that
removes more than 5 % of a module's bytes, behaviour unchanged, is an
escape too: the bytes are slack the process let in.  It is traced as
a bug is.  (1) *Capture*: the round's commits with their measured
sizes are the evidence.  (2) *The lens miss*: which class of
[optimization.md § The yield ladder](optimization.md#part-i--the-yield-ladder)
the saving falls in — or none, and the class is added.  (3) *The gate
miss*: which Code Review trigger or Maintenance item 11 threshold
should have scheduled the round earlier.  (4) *The step miss*: which
Method step should have asked — the Step 1 cost line, a port's
*structural review pending*.  It ends in a catalog entry or an
amendment, recorded in the [CDD Log](#cdd-log).  First instance: the
v1.1 code review of 2026-11-26; second: Code review 2 (2026-11-29),
both in the [CDD Log](cdd_log.md).

**Process:**

1. **Capture the escape.**  Write a test that fails against the
   current code.  Confirm it fails for the right reason (the bug
   itself, not a harness quirk).  The failing test is the evidence.

2. **Trace to the test miss.**  Which existing test should have
   caught this?  Three cases:
   - A test exists but passes incorrectly.  The harness is lying
     about what it covers — mirror test, single-bundle coverage of
     a matrix contract, wrong build config, implementation-coupled
     assertion.  Fix the harness before moving on.
   - A test exists for an adjacent case but not this one.  The
     matrix was under-enumerated.  Extend the parametrisation.
   - No test covers the affected clause.  Proceed to step 3.

3. **Trace to the contract miss.**  Which doc clause should have
   prompted a covering test?  Three cases:
   - The clause exists but is ambiguous or prose-buried.  Rewrite
     for enumerability — replace narrative with tables where the
     contract has axes (asm_cpu × category, build-flag × mnemonic-
     class, etc.).
   - The clause is missing.  Add it.  The Corpus is incomplete
     until observable behaviour is documented.
   - The module has multiple variants (`.ifdef` or `-D` flag
     combinations) that the doc treated as one artifact.  Add a
     Variants table.  See `doc/modules/mn_classify.md` for the
     canonical shape.

4. **Trace to the principle miss.**  Which [testing.md](testing.md)
   principle, if applied, would have forced step 3's amendment?
   - If such a principle exists and was followed: the principle
     itself has an edge case it didn't cover.  Refine the principle.
   - If no such principle exists: add one.  This is the deepest
     amendment and prevents the entire class of bug, not just the
     instance.  Reference the specific escape in the new principle
     so future readers see the evidence that produced it.

   *Pre-drafted principles.*  When the bug entry's analysis
   section already contains pre-drafted candidate principle text
   — a pattern that emerges when the entry was written carefully
   while the evidence was fresh — step 4 promotes the drafts
   directly.  Resist re-deriving from scratch; the bug entry's
   draft was written closest to the evidence and is typically
   more precise than a re-derivation.  Cautionary example:
   Phase-24's cold-init bug entry pre-drafted text for
   testing.md Principles 16 / 17 / 18 before they were promoted;
   the step-4 transcription was trivial because the principles
   were already publication-quality by the time the fix landed.

5. **Sweep the corpus — two axes.**  The "same class of bug
   cannot escape twice" guarantee is only real if the class is
   actively hunted, not just the instance.  Sweep along both
   axes:

   **(a) Class-wide sweep.**  What other code in the corpus fits
   this bug's shape?  For a trailing-garbage bug in one REPL
   command, probe the other commands.  For an ifdef-gated reject
   path that was invisible, scan every `.ifdef` in the module.
   For a partial-result contract without position-pinning tests,
   inventory every partial-result function.

   **(b) Cross-module handoff sweep.**  When the fix introduces
   or revises a contract that depends on *ancillary state* — a
   ZP flag, a global variable, a register value at entry — audit
   every upstream caller for whether that state holds as the
   contract assumes.  A contract like "`log_open` auto-advances
   if `CUR_COL != 0`" silently depends on whoever sets `CUR_COL`
   before the call.  If some caller silently sets `CUR_COL = 0`
   (as `main.s`'s RETURN path did, pre-`d65a624`), the contract
   is defeated without any doc being wrong in isolation — the
   bug lives in the composition, not in either side.  For each
   piece of ancillary state the new contract reads: grep every
   write to that state in the call chain; verify each write
   produces a value consistent with the contract's assumption.

   Both sweep axes produce a **candidate list** — sites that share
   the bug's shape, callers whose state provision could defeat the
   contract, or principle proposals raised by the analysis.  The
   list is the input to step 6, not yet a commitment.

6. **Triage the sweep.**  Present the candidate list to the owner
   for scope triage *before* proposing amendments.  For each
   candidate, the triage answers: *in scope for this escape*,
   *queued as a separate `TODO.md` entry*, or *skip-worthy
   entirely*.  Triage produces three buckets:

   - **Mechanical sibling fixes** land in the same commit as the
     original escape.
   - **Non-mechanical siblings** become explicit `doc/TODO.md`
     entries naming the class and cross-referencing the principle.
     Flagged, not forgotten.
   - **Skip-worthy candidates** are dropped — surface-resemblant
     but not the same class.  The triage discussion is the record;
     no entry is filed.

   *Why this gate exists.*  Without it, every escape inflates into
   a multi-site refactor proposal whose cost dwarfs the original
   fix.  Empirically, ~80% of swept candidates trim to skip-worthy
   on triage; spending implementation effort before the gate is
   waste, and — worse — the sweep itself becomes a disincentive to
   do escape analyses thoroughly.

7. **Commit all amendments together.**  A single commit contains:
   the bug fix, the new test that would have caught it, the
   contract amendment, any testing.md principle amendment, the
   sweep findings (inline fixes or queued TODOs), and a commit
   message naming Escape Analysis explicitly so the log preserves
   the chain of reasoning.  The CDD Method's commit-granularity
   rule (one fix per commit) is suspended for Escape Analysis on
   purpose — the value of the closure is in seeing the bug fix,
   the missing test, and the contract/principle amendment land
   together as one auditable unit.

**Output:** a tighter Corpus.  The same class of bug cannot
escape twice — at the corpus level, not just at the reported
instance.  Patterns across escapes (noted in commit messages)
inform future CDD Maintenance audits.

**Relationship to the other processes:**

| Process | Trigger | Direction | Audits |
|---|---|---|---|
| CDD Method | Planned change | Forward | Docs → tests → code for one change |
| TDD Analysis | Step 3 of CDD Method | Forward | Test gaps for that one change |
| CDD Maintenance | Milestone boundary | Cross-cutting | Doc corpus integrity |
| TDD Maintenance | Milestone boundary or post-Escape-Analysis | Cross-cutting | Test corpus integrity |
| CDD Quality Sweep | Operator-invoked | Cross-cutting, varied lens | The whole corpus against the four quality criteria |
| CDD Code Review | Milestone boundary, size trend, or operator | Cross-cutting | The code against its cost: size, cycles, simplicity |
| Escape Analysis | Bug discovered | Backward | Bug → test → contract → principle |

Any Escape Analysis that uncovers multiple missing clauses at
once is still one Escape Analysis, but it is evidence of a
larger CDD/TDD Maintenance gap — log it for the next scheduled
audit.

---

## CDD Log

The CDD Method protects the corpus during planned change;
[CDD Maintenance](#cdd-maintenance) audits artefact integrity at
milestone boundaries; [Escape Analysis](#escape-analysis) closes
contracts that bugs find unprotected.  The **CDD Log** is the
parallel reflective audit: at each milestone, the operator
reviews how the methodology *itself* served the work — what the
process caught, what it missed, what should change.  The Log is
the artefact through which the methodology self-improves.

**Trigger:** at each project milestone, alongside CDD
Maintenance.  The Log is the reflective half of the milestone
gate (Maintenance audits the artefact; Log audits the process).
Mid-milestone entries are permitted when a session surfaces
significant methodology friction worth capturing at the moment of
friction rather than reconstructed later.

**Entry shape:** four sections, in order, codified in
[`templates/cdd_log_entry.md`](templates/cdd_log_entry.md):

1. **What worked.**  Specific instances of process discipline
   that produced value this milestone.  Not a general
   endorsement.

2. **What didn't.**  Process gaps, friction, miscalibrations.
   Each item names the symptom, the underlying gap, and the
   evidence (a session, a bug, a near-miss).

3. **Suggested amendments.**  Concrete changes to the methodology
   the milestone evidence motivates.  Each amendment carries an
   ID (`A<N>` Tier A universal, `B<N>` Tier B domain-class,
   `C<N>` Tier C project-specific) and proposes a home (a
   specific section of `README.md`, `testing.md`, the glossary,
   or a new artefact).

4. **Closing summary.**  One paragraph naming the methodology
   trajectory: what the milestone confirmed, what changed, what
   the next round inherits.

**Output:** suggested amendments flow into
[`TODO.md` § CDD amendments pending](TODO.md#cdd-amendments-pending)
under their tier subsection.  The next CDD Maintenance round
triages and lands or defers each.  No silent omissions.

**Relationship to other processes:**

| Process | Log role |
|---|---|
| [CDD Method](#the-cdd-method) | The Method protects against per-change drift; the Log captures cross-change patterns the Method's per-change discipline misses. |
| [CDD Maintenance](#cdd-maintenance) | The two run in tandem at each milestone: Maintenance audits the corpus; Log audits the process. |
| [CDD Code Review](#cdd-code-review) | Each round gets an entry; a size escape is traced in it. |
| [Escape Analysis](#escape-analysis) | EA amendments and Log-suggested amendments share `TODO.md § CDD amendments pending` and the same triage. |
| [CDD Handover](#cdd-handover) | The Log faces forward (proposed amendments for the next cycle); the Handover reads backward (digest of the prior Log's proposals at session open). |

---

## CDD Handover

The CDD Handover is the bridge between sessions.  Where the
[CDD Log](#cdd-log) faces forward at session close (proposed
amendments for the next cycle), the **Handover** faces backward
at session open: a state recap plus a digest of the prior Log's
forward proposals, framed for whoever (or whichever agent)
starts the next session.

**Trigger:** at session close when the next session is
non-trivial or operator-discontinuous (different person,
different agent, different week).  Routine continuous-thread
sessions need none.

**Audit scope:**

1. **State.**  What is in flight, what was just landed, what is
   blocked, what is decided.  Concrete enough that the next
   session begins without re-discovery.

2. **Forward digest.**  The prior CDD Log's *Suggested
   amendments* surfaced for whoever starts next; explicit
   decisions on which to act on, defer, or close.

3. **Standing rules.**  Methodology constraints active in this
   project that the next session must observe.  Carries forward
   between Handovers; only edited when a constraint changes.

**Output:** a Handover document in the project's working area,
read at session open before any other context.  Handovers are
typically per-thread (a new Handover starts a new thread) and
either supersede or amend the previous one — the prior Handover
remains as historical record but the active one is named
unambiguously.

**Relationship to other processes:**

| Process | Handover role |
|---|---|
| [CDD Log](#cdd-log) | Log writes forward at session close; Handover reads backward at session open.  The Log entry's *Suggested amendments* section is the Handover's forward digest input. |
| [CDD Method](#the-cdd-method) | Handover defines what state the Method's Step 1 (Documentation first) starts from. |

---

## Principles

### 1. Layered depth

Each topic has one document.  Within that document, information flows
from general to specific:

```
  Purpose          — one sentence: what is this module for?
  Interface        — how do callers use it? (inputs, outputs, side effects)
  Design           — how does it work internally? (algorithms, data layouts)
  Caveats          — what surprises lurk? (encoding quirks, clobber rules)
```

### 2. Shared descriptive forms

The same kind of thing is always described the same way.

Document categories that appear more than once in the corpus have a
**template** in [`doc/templates/`](templates/README.md).  Every
document of that category must conform to its template.  The template
is the authoritative definition of the form — the description here is
a summary only.

**Module doc** (one file per module, `doc/modules/<module>.md`):
full template at [`doc/templates/module.md`](templates/module.md).
Sections: Owned files → Interface → Design → Caveats.

Module docs live in `doc/modules/` and are reached through
[architecture.md](architecture.md).  They are not listed in this
index.  Crossing into `doc/modules/` means crossing into technical
specification: the level of detail needed to implement code and
write tests.

**Module summary** (used in architecture.md — one line only, links to module doc):

```
| [module_name](modules/module.md) | one-line purpose |
```

**ZP / BSS variable table** (used in API docs):

```
| Address | Name     | Size | Purpose                 |
|---------|----------|------|-------------------------|
| $xx     | var_name | N    | one-line description    |
```

**Function spec** (used in API docs):

```
### function_name
**In:**  register/ZP inputs
**Out:** register/ZP outputs, carry flag meaning
**Clobbers:** what it destroys
**Notes:** caveats, preconditions
```

**Test case form** (used in test docs):

```
{ source, expected_bytes, expected_errors }
```

### 3. Single source of truth

Every fact has exactly one authoritative location.  If information
appears in two places, one of them is a derived copy and must say so.
When something changes, you fix it in one place — never two.

When data from a document is duplicated into code or another file,
the owning document must list its dependants so that changes
propagate.  Format:

```
**Dependants:** Makefile (_THEME_MAP), src/screen.s (color constants)
```

The dependant is responsible for staying in sync with the owner.
The owner is responsible for listing who depends on it.

This is why module details live in per-module docs, not in the
architecture overview.  The architecture doc links to the module docs;
it does not duplicate their content.

**Where does this fact live?**  Decision tree:

| You're documenting... | It goes in... |
|----------------------|---------------|
| What a user types (syntax, commands, directives) | `assembler_syntax.md` or `modules/repl.md` |
| How a directive/command behaves across passes | `assembler_syntax.md` (it's the language spec) |
| How a module works internally (algorithms, buffers, ZP) | `doc/modules/<module>.md` |
| Which modules exist and how they connect | `architecture.md` (one-line summaries, links only) |
| A term's definition | `glossary.md` |
| Memory addresses and layout | `memory_design.md` |
| A machine-specific address, KERNAL cell or register, or how a seam differs per platform | `platform_layer.md` (the constant or the seam's platform body) |
| Project goals, components, priorities | `project.md` |
| A bug, missing feature, or cleanup task | `TODO.md` |
| Instruction set data (opcodes, profiles, modes) | `dev/instruction_set.py` |
| Hash parameters and table generation | `dev/hashes.py` |
| Build-time options, toolchain, test binaries | `build_system.md` |
| Test method, architecture, conventions | `testing.md` |
| Directory structure, build pipeline | `project_layout.md` |

If you're unsure: ask "who needs to change when this fact changes?"
The answer points to the owner.

### 4. Explicit ownership

Every file in the repository is owned by exactly one document.
The owning document declares every file it owns in an **Owned
files** table; each owned file (where syntax permits) carries a
back-link to its owning document.  Valid roles:

| Role | Meaning |
|------|---------|
| `implementation` | The file implements the behaviour this doc specifies. |
| `test contract` | The file verifies the interface this doc defines. |
| `generated` | The file is produced from data this doc is authoritative for. |
| `header` | The file exposes the C interface this doc describes. |

A file with no owning document is an undocumented file — a corpus
gap that CDD Maintenance must resolve.  The full ownership
*process* — back-link conventions per file type, exemption
grammar, audit specification — lives at [§ Ownership](#ownership).

### 5. Natural reading order

Documents are ordered so each one depends only on documents listed
before it.  A reader going top-to-bottom never hits an undefined term.

### 6. Regular corpus maintenance

The corpus must be audited periodically, independent of feature work,
to catch drift and gaps that individual changes miss.
See [CDD Maintenance](#cdd-maintenance) for the full audit scope and trigger;
the on-demand deep pass beside it is the
[CDD Quality Sweep](#cdd-quality-sweep).

### 7. Contract the model, not the render

*Applies to documents covering modules with rendered output —
TUIs, REPLs, panels, formatted streams.*

Module docs specify *abstract behaviour and invariants*; the code
owns the *render*.  A doc states what the user sees as a property
("the panel shows the new PC value"; "an error line begins with
`?`"); the doc does NOT specify pixel-level mechanics (cursor row
offsets, exact column positions, overwrite sequences, the order
in which characters arrive on screen).

The line between the two is "could the implementation change
without invalidating the contract?"  If yes, the detail is render
and belongs in code comments; if no, the detail is contract and
belongs in the doc — and a test must pin it.

**Why.**  Pixel-level specifications pin implementation choices
that the contract should be free to revise.  When the UX evolves
— a panel layout changes, a status line moves, a render strategy
gets rewritten — every pixel-level clause has to be edited in
lockstep.  The clauses that *should* hold steady (what the user
must see) drown in the clauses that change (where exactly the
cursor lands).  Tests written against pixel-level specs catch
neither real layout bugs (the spec drifted with the bug) nor
contract violations (the spec was never the contract).

This principle is the doc-side complement of
[testing.md § Principle 15](testing.md) (display-content vs.
state-content): tests assert abstract visible results; docs
specify the abstract contract; the render is the
implementation's prerogative.

Cautionary example (Escape Analysis 2026-04-22): debugger.md once
carried a ~240-line "Step output semantics" appendix pinning
"emit, skip, emit", "up 3 lines", "cursor underflow clamp", and
the exact column at which each tag appeared.  Tests scanned for
the tags at those columns.  When the UX evolved (Phase 22), the
appendix had to be ripped out and the tests rewritten — and
during the years it lived, the tests caught zero contract
violations and zero real layout bugs.  They pinned implementation.

### 8. Prefer enumeration codes over boolean flags

When introducing a flag byte or status field, if there is *any*
prospect of a third state — a future error class, mode, level,
or category — encode as a single-byte enumeration from day one.
A Boolean (0 / 1) is correct only when the underlying domain is
genuinely binary and will stay so.

The cost of an unused enumeration value is one byte (`cmp #2` at
the consumer); the cost of widening a Boolean later is a
multi-file rename.  Enumerations also document the shape of the
domain at the declaration site — readers see the value space
without tracing the consumers.

**When a Boolean is right.**  Truly binary state with no
foreseeable extension (`is_initialised`, `is_eof`).  When in
doubt, prefer enumeration.

Cautionary example: `asm_expr_err` (Boolean, two states) became
`asm_err_code` (enumeration, three states) when a parse-error
class was added; the rename propagated through four files.
Encoding as an enumeration from day one would have avoided the
rename at the cost of a single comparison byte at the consumer.

---

## Document Index

### Project

| Document | Scope |
|----------|-------|
| [project.md](project.md) | What CSE is, components, features, design priorities |

### System overview

| Document | Scope |
|----------|-------|
| [architecture.md](architecture.md) | Module map, dependency graph, module summaries → `modules/` |
| [glossary.md](glossary.md) | Shared terminology (instruction, operand, label, ZP, PETSCII, ...) |
| [project_layout.md](project_layout.md) | Directory structure |
| [memory_design.md](memory_design.md) | Memory maps (C64 PRG/CRT, m65), ZP layout, stack contract, banking |
| [design_cse_as_kernel.md](design_cse_as_kernel.md) | Cross-cutting design: CSE-as-kernel framing, RTI/BRK transitions, vector ownership |
| [userland_contract.md](userland_contract.md) | What user code may rely on / must preserve: three-tier state contract, kernel-as-terminal, vector/banking hazards |
| [platform_layer.md](platform_layer.md) | The platform driver layer: the seams between CSE and the machine (KERNAL entries and cells, banking, maps, interrupt frame, screen, keyboard, loader) with each seam's contract per platform (c64, m65, c128) |
| [build_system.md](build_system.md) | Toolchain, build pipeline, targets, options, test binaries |
| [testing.md](testing.md) | The TDD Method, py65 harness conventions |
| [optimization.md](optimization.md) | How CSE looks for bytes: the yield ladder (the classes of slack, largest yield first), the Code Review's survey, the peephole catalog |

### User-facing behaviour

| Document | Scope |
|----------|-------|
| [README.md](../README.md) | User reference manual (REPL commands, editor, assembler, debugger, memory map).  Not a corpus document — maintained via CDD Maintenance item 8.  Derived in part from [project.md § Design Priorities](project.md#design-priorities). |
| [background.md](../background.md) | User-facing long-form motivation: why CSE exists, how it compares to its peers, what keeps the promise honest.  Not a corpus document — derived from [project.md](project.md) (§ *What Is CSE?* and § *Design Priorities*) and [README.md](../README.md).  Maintained under the same drift audit as the README. |
| [assembler_syntax.md](assembler_syntax.md) | Source language: labels, instructions, directives, expressions |

### Project management

| Document | Scope |
|----------|-------|
| [TODO.md](TODO.md) | Outstanding work: bugs, features, cleanup, architecture |
| [templates/README.md](templates/README.md) | Active document templates and their coverage |
| [cdd_log.md](cdd_log.md) | CDD Log — running self-review of how the CDD System serves each milestone (newest entries on top); findings feed the next Maintenance round |
| [vice_test_plan.md](vice_test_plan.md) | The manual VICE checklist the v0.1 release candidates were run against — a closed record, not maintained against the current code |

### Authoritative data files (dev/)

| File | What it defines |
|------|-----------------|
| `dev/instruction_set.py` | OPCODES, MNEMONICS, OPERAND_PROFILES — the instruction set |
| `dev/hashes.py` | The perfect-hash specifications (classes `mn6`, `mn7` and the `mn6` variants): hash formula, fingerprint formula, `T` table |
| `dev/mnemonic_tables.py` | Assembler table generator and the CPU-set registry: reads instruction_set.py and hashes.py, writes src/mn_modes.s, mn_asm_tables.s, mn6/mn7_tables.s, oplen_tbl.s (one block per CPU set) and cpu_set.inc (the constants the modules include) |
| `dev/dasm_tables.py` | Disassembler table generator: reads instruction_set.py and the CPU-set registry, writes src/dasm_tables.s, dasm_mne_idx.s (one block per CPU set) |
| `dev/help_text.py` | Help-text generator: reads src/help.txt (the HELP popup's cheat sheet), writes src/help_text.s |

