# mn_classify — Mnemonic Classifier

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/mn_classify.s`](../../src/mn_classify.s) | implementation — the selector (aliases, no code) |
| [`src/mn7.s`](../../src/mn7.s) | implementation — 7-bit hash classifier (C64 `mn7` keys; the m65 key set uses it over its own tables) |
| [`src/mn6.s`](../../src/mn6.s) | implementation — 6-bit hash classifier |
| [`src/mn7_tables.s`](../../src/mn7_tables.s) | generated — one block per `mn7` CPU set: `mn7_hash_t` (27 B) + `mn7_fp` / `mn7_base_op` / `mn7_profile` (3×128 B), produced by [`dev/mnemonic_tables.py`](../../dev/mnemonic_tables.py); back-link-exempt (generated) |
| [`src/mn6_tables.s`](../../src/mn6_tables.s) | generated — the `mn6` block (CPU set {6502}): `mn6_hash_t` (27 B) + `mn6_fp_c2` (27 B, `(c2·218) & $FF`) + `mn6_fp` / `mn6_base_op` / `mn6_profile` (3×64 B), produced by [`dev/mnemonic_tables.py`](../../dev/mnemonic_tables.py); back-link-exempt (generated) |
| [`tests/unit/test_mn_classify.py`](../../tests/unit/test_mn_classify.py) | test contract — per CPU set on its asm_core bundle: the keys and the documented false positives over all 17 576 strings (Python, on the generated tables), and `mn_classify` agreeing on every key and every 7th string (every string on the 6510 set) |

## Interface

### mn_classify (selector, mn_classify.s)
An alias of `mn6_classify` (build define `USE_MN6`, the c64-6502
build) or `mn7_classify` (every other build); In / Out / Clobbers are
the classifier's.

### mn6_classify / mn7_classify
**In:** `mn_c1`, `mn_c2`, `mn_c3` (ZP, normalized 1–26: A=1..Z=26);
KERNAL banked out (the fingerprint tables are KDATA).
**Out:** C=0 → recognized, A = X = hash slot.  C=1 → unrecognized
(A = X = the slot the triple hashed to, of no use).
**Clobbers:** A, X, Y (Y = `mn_c2`), `mn7_h_tmp` / `mn6_h_tmp`

On success, index `mn_base_op[slot]` and `mn_profile[slot]` for
the base opcode and operand profile.

**Re-exports:** `mn_base_op`, `mn_profile` — aliases to the selected
classifier's tables.  **Consumer:** `asm_line.s` reads
`mn_base_op[slot]` and `mn_profile[slot]` immediately after a
successful classify to recover the base opcode byte and the packed
(category, profile-index) byte for the matched mnemonic.

**Packed profile byte:** `bits 7:6 = cat`, `bits 5:0 = pidx` (the
profile index, numbered per CPU set by the generator — see
[opcode_lookup.md § Profile index layout](opcode_lookup.md#profile-index-layout)).
`cat` is the key's CPU category; its meaning is per platform:

| `cat` | C64 CPU sets and the CMOS mode | m65 CPU set |
|---|---|---|
| 00 | legal NMOS | legal NMOS |
| 01 | legal NMOS with a 65C02 extension profile at `pidx + 1` (the CMOS mode) | legal NMOS with a 4510 extension profile at `pidx + 1` |
| 10 | 6510 illegal (c64-6510) | Q name (`LDQ` `STQ` `ORQ` `DEQ` `INQ`): `pidx` is the Q profile |
| 11 | 65C02-only (the CMOS mode) | not NMOS: the 4510's (the 65C02's among them) |

A set holds only its own keys, so a category it has no key of never
occurs: the C64 sets have no `cat` 01 or 11 key, the CMOS mode no
`cat` 10 one.  The gate that reads `cat` is
[asm_line.md § asm_cpu × category gate matrix](asm_line.md#asm_cpu--category-gate-matrix).

**Depends on:** zp (`mn_c1`, `mn_c2`, `mn_c3`, `mn7_h_tmp` /
`mn6_h_tmp`), mn7 or mn6 (`mn{7,6}_classify`), mn7_tables or
mn6_tables (GENERATED — `mn7_hash_t`, `mn7_fp`, `mn7_base_op`,
`mn7_profile`; or `mn6_hash_t`, `mn6_fp_c2`, `mn6_fp`, `mn6_base_op`,
`mn6_profile`; selected by `USE_MN6`)

### Memory

| Location | Symbol | Size | Consumers / contract status |
|---|---|---|---|
| zp.s ZP | `mn_c1`, `mn_c2`, `mn_c3` | 1 B each | **Inputs.**  `asm_line.s` writes all three before every `jsr mn_classify`.  Values are 1–26 (A=1..Z=26); the caller refuses non-letters before normalizing. |
| zp.s ZP | `mn7_h_tmp` / `mn6_h_tmp` | 1 B (one address, only one classifier linked) | **Scratch.**  mn7: `c3>>2` during the fingerprint check; mn6: `c1×8` during the hash (the fingerprint is built in A and never stored). |
| mn7_tables.s RODATA | `mn7_hash_t` | 27 B | T[c2] hash perturbation, one per CPU set: the C64 sets' from `dev/hashes.py`, the m65 set's pinned in `dev/mnemonic_tables.py` (`mn7gs`); exported to mn7.s only.  Byte values are an implementation detail subsumed by the classifier's observable behaviour (`test_classifier_recognises_exactly_its_keys`). |
| mn6_tables.s RODATA | `mn6_hash_t`, `mn6_fp_c2` | 27 B each | Same status as `mn7_hash_t`; `mn6_fp_c2` is the fingerprint's c2 term. |
| mn7_tables.s KDATA | `mn7_fp`, `mn7_base_op`, `mn7_profile` | 128 B each | `mn7_base_op` / `mn7_profile` are **re-exported via mn_classify** (see above).  `mn7_fp` is read only by `mn7_classify`. |
| mn6_tables.s KDATA | `mn6_fp`, `mn6_base_op`, `mn6_profile` | 64 B each | Same split: `mn6_base_op` / `mn6_profile` re-exported; `mn6_fp` internal. |

## Variants

|  | mn6 | mn7 (6510) | mn7 (the CMOS mode) | mn7 (m65) |
|--|-----|-----|-----|-----|
| Builds | c64-6502 | c64-6510 | its bundles | m65-45gs02 |
| File | mn6.s + mn6_tables.s | mn7.s + mn7_tables.s | mn7.s + mn7_tables.s | mn7.s + mn7_tables.s |
| Keys | 56 (legal NMOS only) | 102 (legal + illegal) | 68 (legal + CMOS) | 98 (legal + 4510 + the five Q names) |
| Hash bits | 6 | 7 | 7 | 7 |
| Slots | 64 | 128 | 128 | 128 |
| Hash | `(c1*8 + c3*15 + T[c2]) & $3F` | `(c1*4 + c3 + T[c2]) & $7F` | as the 6510's, the same `T` | same as mn7, its own `T` |
| Fingerprint | `(c1 + c2*218) & $FF` | `(c2<<3) \| (c3>>2)` | same as mn7 | same as mn7 |
| False positives | 16 / 17576 (0.09%) | 0 / 17576 | 0 / 17576 | 0 / 17576 |
| Table size | 3×64 + 27 + 27 = 246 B | 3×128 + 27 = 411 B | 411 B | 411 B |
| Build flag | `-D USE_MN6` | default | default | default |

The 6510 and the CMOS mode share mn7's `T`, collision-free over the 114
names of both sets together (legal, illegal and CMOS); each block holds
its own set's keys, and a name of the other set hashes to an empty slot.

The m65 `mn7` is the same routine over the m65 key set's tables (the
generator's `mn7gs`): the form admits no false positive for any key
set on a 7-bit table — the slot and the fingerprint together fix all
three letters — so only `T` differs.  It is pinned in the generator,
which checks that its displacement search over the sorted keys
reproduces it.

Both use the same table layout per slot: fingerprint (1B),
base_op (1B), profile (1B), in KDATA.  Both use a 27-byte T[c2]
lookup in RODATA (index 0 = unused, 1–26 = A–Z); mn6 adds its
27-byte `mn6_fp_c2`.

## Design

1. Compute hash from the three normalized character values (1–26)
2. Index the fingerprint table at the hash slot
3. Compare computed fingerprint against stored fingerprint
4. Match → C=0, return slot in A (and X).  Mismatch → C=1.  The
   compare is `EOR` then `CMP #1` (C = 0 exactly on a zero), with no
   empty-slot test: the generator fills each empty slot with the
   smallest value no letter triple hashing into it yields
   (`fp_table_filled`, asserted) — for mn7 that is `$00`, its computed
   fingerprint being never below 8; mn6's can be 0, so its empty slots
   hold other values.

The fingerprint check eliminates false positives (mn7 has zero;
mn6 has 16, all requiring two simultaneous typos from any legal
mnemonic).

**Encoding normalization:** The classifier input (mn_c1/c2/c3)
uses values 1–26 (A=1..Z=26), not raw character codes.  The
caller (`asm_line`'s key loop) accepts only letters — PETSCII
$41–$5A, $61–$7A, $C1–$DA — and maps them to 1–26; any other
character is refused before the classifier runs.  The classifiers
themselves are encoding-agnostic, and their behaviour for values
outside 1–26 is undefined (the 27-entry tables would be read out of
range).

## Caveats

- Both classifiers clobber Y (Y = `mn_c2`).  Caller must `ldy #0`
  after the call if Y is needed.
- Input values are 1-based (A=1..Z=26).  Index 0 in T[] is never
  read; the generator writes `$FF` there for mn7 and `$00` for mn6.
- mn6 does not recognize CMOS, illegal or 4510 mnemonics.
- The classifier sees the three-letter key only.  A fourth character
  is asm_line's business ([asm_line.md § Mnemonic word](asm_line.md#mnemonic-word)).
- Tables are GENERATED by `dev/mnemonic_tables.py`.  Do not edit
  mn6_tables.s or mn7_tables.s by hand.
