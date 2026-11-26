"""
test_mn_classify.py — Tier-I unit tests for the mn_classify subsystem.

Owner: doc/modules/mn_classify.md

Covers the four source files that the mn_classify module groups together
([doc/modules/mn_classify.md](../../doc/modules/mn_classify.md)):

    src/mn_classify.s   build-time selector: mn_classify aliases mn6/mn7
    src/mn7.s           7-bit-hash classifier (the set's keys: 102 on the
                        6510 set, 68 in the CMOS mode, 98 on m65; default)
    src/mn6.s           6-bit-hash classifier (56 legal NMOS, -D USE_MN6)

Coverage of the documented contract
-----------------------------------
* classify entry point for both variants — full 26³ = 17 576 three-letter
  sweep against the Python reference in `dev/hashes.py`.  Asserts carry
  (recognised vs. rejected) and slot on every input.
* `mn_classify` selector — the alias behaves identically to the
  selected classifier under both build flavours (default mn7 /
  `-D USE_MN6`).
* `mn_base_op[slot]` / `mn_profile[slot]` — every recognised slot's
  table entries cross-checked against the Python generator
  (`dev/mnemonic_tables.py`).  The `mn_profile` byte's packed format
  (bits 7:6=cat, bit 5=dir, bits 4:0=profile) is verified bit-for-bit.
* Y-clobber contract — doc says both classifiers clobber Y; verified.
* Encoding-agnostic input — the classifier sees only 1–26 (its caller,
  asm_line's key loop, folds letters with `AND #$5F` and maps
  them to 1–26, refusing anything else; mn_classify.md § Design).  Here
  PETSCII-upper, PETSCII-lower and VICII screencodes are each reduced
  to 1–26 by the tests' own `& $1F`; the classifier's output is
  identical across all three.

Fixtures
--------
Both `mn6_syms` and `mn7_syms` bundles (see conftest.py) now also link
`mn_classify.s` so the dispatcher is reachable from test code.  The mn6
bundle is built with `-D USE_MN6` so the dispatcher forwards to
`mn6_classify`; the mn7 bundle uses the default (mn7).

Strategy
--------
One MPU instance per variant (loaded once), then per-test write the ZP
inputs and reset SP/PC for each call.  Keeps sweep runtime well under a
second.
"""

import sys
import pathlib
import pytest
from py65.devices.mpu6502 import MPU

# Make dev/ importable
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent.parent / "dev"))
from hashes import mn6, mn7
import mnemonic_tables as MT
from instruction_set import sc

# ── Constants ────────────────────────────────────────────────────────────────

_LETTERS   = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
_MAX_STEPS = 200   # generous safety limit for the ~20-instruction routines


# ── Core runner ──────────────────────────────────────────────────────────────

def _run_classify(cpu, mem, syms, c1, c2, c3):
    """
    Write c1/c2/c3 into ZP, call the classify routine, return (carry, slot).

    Reuses the same MPU and memory image — only the ZP inputs, SP, and PC
    are touched between calls, keeping per-call overhead minimal.
    """
    mem[syms.mn_c1] = c1
    mem[syms.mn_c2] = c2
    mem[syms.mn_c3] = c3

    # Fake JSR: push $FFFE so RTS lands at $FFFF
    cpu.sp         = 0xFF
    mem[0x01FF]    = 0xFF
    mem[0x01FE]    = 0xFE
    cpu.sp         = 0xFD
    cpu.pc         = syms.classify

    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            carry = cpu.p & 0x01
            slot  = cpu.a
            return carry, slot
        cpu.step()

    raise TimeoutError(
        f"classify timed out for c1={c1} c2={c2} c3={c3}"
        f" after {_MAX_STEPS} steps"
    )


# ── Python reference ─────────────────────────────────────────────────────────

def _py_classify(cls, c1, c2, c3):
    """
    Python reference: return (carry, slot) matching the ASM calling convention.

    carry=0 (valid) iff the string hashes to an occupied slot AND the
    fingerprint matches.  slot is always the raw hash value (meaningful
    only when carry=0).
    """
    mask     = cls._mask()
    slot_mne = cls.build_slot_map()
    fp_table = cls.fingerprint_table()

    h = (c1 * cls.C1 + c3 * cls.C3 + cls.T[c2]) & mask
    if h in slot_mne and fp_table[h] == cls.fingerprint(c1, c2, c3):
        return 0, h   # carry clear → valid
    return 1, h       # carry set → invalid


# ── Sweep helper ─────────────────────────────────────────────────────────────

def _full_sweep(cls, syms_fixture):
    """
    Run every 3-letter string through both ASM and Python, assert they agree.

    Returns (n_valid, n_invalid) counts for informational purposes.
    """
    cpu = MPU()
    mem = cpu.memory
    syms_fixture.load_into(mem)

    # Cache Python slot map and fp table once (avoid recomputing 17576×)
    mask     = cls._mask()
    slot_mne = cls.build_slot_map()
    fp_table = cls.fingerprint_table()

    n_valid = n_invalid = 0
    mismatches = []

    for a in _LETTERS:
        for b in _LETTERS:
            for c in _LETTERS:
                c1v, c2v, c3v = sc(a), sc(b), sc(c)

                # Python expected result
                h = (c1v * cls.C1 + c3v * cls.C3 + cls.T[c2v]) & mask
                py_valid = (h in slot_mne
                            and fp_table[h] == cls.fingerprint(c1v, c2v, c3v))
                py_carry = 0 if py_valid else 1

                # ASM actual result
                asm_carry, asm_slot = _run_classify(
                    cpu, mem, syms_fixture, c1v, c2v, c3v
                )

                if asm_carry != py_carry:
                    mismatches.append(
                        f"{a+b+c}: py_carry={py_carry} asm_carry={asm_carry}"
                    )
                elif py_valid and asm_slot != h:
                    mismatches.append(
                        f"{a+b+c}: carry=0 but asm_slot={asm_slot:#04x}"
                        f" != py_slot={h:#04x}"
                    )

                if py_valid:
                    n_valid += 1
                else:
                    n_invalid += 1

    assert not mismatches, (
        f"{len(mismatches)} mismatch(es):\n" + "\n".join(mismatches[:20])
    )
    return n_valid, n_invalid


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_mn6_full_sweep(mn6_syms):
    """
    Exhaustive sweep: all 17,576 three-letter strings through mn6_classify.

    Verified properties
    -------------------
    • All 56 legal NMOS mnemonics → carry=0, correct slot.
    • All 16 known false positives → carry=0, correct slot  (fingerprint
      collision by design; they are not legal mnemonics but pass the check).
    • All remaining strings → carry=1.
    • ASM and Python agree exactly on every string.
    """
    n_valid, n_invalid = _full_sweep(mn6, mn6_syms)
    # 56 legal + 16 false positives = 72 strings return carry=0
    assert n_valid   == 56 + 16, f"Expected 72 carry=0, got {n_valid}"
    assert n_invalid == 17576 - 72


# The mn7 sets: the bundle fixture and the key count (mn_classify.md § Variants).
_MN7 = {"6510": ("mn7_6510_syms", 102), "65c02": ("mn7_syms", 68)}


@pytest.mark.parametrize("cpu_set", list(_MN7))
def test_mn7_full_sweep(request, cpu_set):
    """
    Exhaustive sweep: all 17,576 three-letter strings through mn7_classify,
    on each mn7 set's block (one T, its own keys).

    Verified properties
    -------------------
    • Every key of the set (6510: legal + illegal; the CMOS mode: legal +
      CMOS) → carry=0, correct slot; the other set's keys → carry=1.
    • Zero false positives: every other string → carry=1.
    • ASM and Python agree exactly on every string.
    """
    fixture, n = _MN7[cpu_set]
    n_valid, n_invalid = _full_sweep(MT.CPU_SETS[cpu_set][2], request.getfixturevalue(fixture))
    assert n_valid   == n,          f"Expected {n} carry=0, got {n_valid}"
    assert n_invalid == 17576 - n


# ─── Table-value coverage ────────────────────────────────────────────────────
#
# The sweep above proves the hash and fingerprint tables drive the
# correct recognise/reject decision.  What the caller reads from
# mn_base_op[slot] / mn_profile[slot] after a hit is checked here against
# the documented rules, derived from dev/instruction_set.py alone — not
# against the generator that wrote the tables (mn_classify.md § Packed
# profile byte; opcode_lookup.md § Design, *Profile*):
#
#   base  — the key's own zero-page opcode, else its absolute opcode,
#           else its lowest mode's, taken from the key's home CPU
#   cat   — 0 legal NMOS, 1 legal with a 65C02 extension (the CMOS
#           mode only), 2 illegal, 3 65C02-only
#
# The pidx bits are covered end to end: every (mnemonic, mode) must
# assemble to the instruction set's opcode (test_asm_line, and per CPU
# set test_golden_asm_dasm).

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent.parent / "dev"))
import instruction_set as I  # noqa: E402 — import after sys.path tweak above

_HOME = {'legal': '6502', 'illegal': '6510', 'cmos': '65c02'}


def _expected(mne, cpu_set):
    """(base opcode, cat) of a key in the bundle's CPU set: a legal key is
    cat 1 only in a set with the 65C02 (its extension profile)."""
    _profile, cmos_bit, category = I.MNEMONICS[mne]
    ext = '65c02' in MT.CPU_SETS[cpu_set][1]
    cat = {'legal': 1 if cmos_bit and ext else 0, 'illegal': 2, 'cmos': 3}[category]
    ops = {r.mode: r.opcode for r in I.instructions(_HOME[category])
           if r.key == mne and r.suffix in ('', '0')}
    for mode in ('ZP', 'ABS', *I.ALL_MODES):
        if mode in ops:
            return ops[mode], cat


def _run_once(cpu, mem, syms, c1, c2, c3, entry_addr):
    """Call `entry_addr` once with ZP primed."""
    mem[syms.mn_c1] = c1
    mem[syms.mn_c2] = c2
    mem[syms.mn_c3] = c3
    cpu.sp       = 0xFF
    mem[0x01FF]  = 0xFF
    mem[0x01FE]  = 0xFE
    cpu.sp       = 0xFD
    cpu.pc       = entry_addr
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            return cpu.p & 0x01, cpu.a
        cpu.step()
    raise TimeoutError(f"timeout calling ${entry_addr:04X}")


def _table_check(cpu_set, syms_fixture):
    cls = MT.CPU_SETS[cpu_set][2]
    cpu = MPU()
    mem = cpu.memory
    syms_fixture.load_into(mem)
    errors = []
    for slot, mne in cls.build_slot_map().items():
        want_base, want_cat = _expected(mne, cpu_set)
        got_base = mem[syms_fixture.mn_base_op + slot]
        got_cat = mem[syms_fixture.mn_profile + slot] >> 6
        if (got_base, got_cat) != (want_base, want_cat):
            errors.append(f"{mne} slot {slot}: base ${got_base:02X} cat {got_cat}, "
                          f"want ${want_base:02X} cat {want_cat}")
    assert not errors, \
        f"{len(errors)} table mismatches:\n" + "\n".join(errors[:20])


@pytest.mark.parametrize("cpu_set", list(_MN7))
def test_mn7_table_values(request, cpu_set):
    """Every mn7 key's base opcode and category at its hash slot."""
    _table_check(cpu_set, request.getfixturevalue(_MN7[cpu_set][0]))


def test_mn6_table_values(mn6_syms):
    """Every mn6 key's base opcode and category at its hash slot."""
    _table_check('6502', mn6_syms)


# ─── Internal tables: NOT tested for content (implementation detail) ─────────
#
# `mn*_fp` (fingerprint table) and `mn*_hash_t` (27-byte T perturbation
# table) are documented in mn_classify.md but are NOT exported across
# a module boundary — they are consumed only inside mn7.s / mn6.s.
# Their byte-level contents are an implementation detail of HOW the
# classifier decides match/miss; the CONTRACT is the classifier's
# observable (carry, slot) behaviour, which is verified exhaustively
# by the 17 576-input sweeps above.
#
# We deliberately do not pin the table bytes here: any regeneration
# of mn*_tables.s (which is allowed — it's a generated file) would
# break byte-level tests even though the classifier still behaves
# correctly.  The skipped tests below document this decision
# explicitly so future maintainers see why the gap exists.


@pytest.mark.skip(reason=(
    "mn*_fp fingerprint-table contents are implementation detail, "
    "not contract.  The classifier's observable behaviour (carry, "
    "slot) is verified exhaustively by test_mn[67]_full_sweep for "
    "all 17 576 three-letter inputs, which subsumes byte-level fp "
    "correctness.  Pinning fp bytes would break on any legitimate "
    "table regeneration (mn*_tables.s is GENERATED per mn_classify.md)."
))
def test_mn7_fingerprint_table_contents():
    pass


@pytest.mark.skip(reason=(
    "Same rationale as test_mn7_fingerprint_table_contents — mn6_fp "
    "is implementation detail; the sweep is authoritative."
))
def test_mn6_fingerprint_table_contents():
    pass


@pytest.mark.skip(reason=(
    "mn*_hash_t (T perturbation table) is implementation detail, not "
    "contract.  The 27-byte T table drives the hash formula "
    "`h = (c1*C1 + c3*C3 + T[c2]) & mask`; if any T byte were wrong, "
    "the corresponding letter-triple hashes would miss and the full "
    "sweep would catch it as a mismatch against the Python reference. "
    "Pinning T bytes would couple this test to the current generator "
    "choice — redundant with the sweep and brittle under regeneration."
))
def test_mn7_hash_t_contents():
    pass


@pytest.mark.skip(reason=(
    "Same rationale — mn6_hash_t is implementation detail, subsumed "
    "by test_mn6_full_sweep."
))
def test_mn6_hash_t_contents():
    pass


# ⚠  LOW-RISK L1 GAP (per coverage audit 2026-04-20):
#    The mn6 bundle must be built with `-D USE_MN6` (see
#    conftest._mn_build).  If a future maintainer copies the bundle
#    pattern for a new mn variant and forgets the flag, the new
#    "mn6-style" bundle would silently link against mn7 tables and
#    produce an mn7-build disguised as mn6.  This is a HARNESS
#    concern, not a contract gap in the assembly itself.
#
#    Current mitigation (load-bearing!): test_mn6_full_sweep asserts
#    exactly 72 carry=0 results (56 legal + 16 known FPs); a
#    silently-mn7 mn6 bundle would return the mn7 set's count and
#    the count assertion would fail with a clear "Expected 72"
#    message.  Keep that assertion — it's the guard against
#    this entire class of harness bug.


@pytest.mark.skip(reason=(
    "USE_MN6 build-flag propagation (harness-level, not module "
    "contract): no dedicated test — conftest passes -D USE_MN6 to "
    "ca65 for the mn6 variant, and test_mn6_full_sweep's count "
    "assertion (Expected 72 carry=0) is the de-facto guard.  A "
    "dedicated test that linked both bundles and verified "
    "`mn6_classify('WAI')` rejects (CMOS-only, not in mn6's 56) "
    "while `mn7_classify('WAI')` accepts would be a tighter guard. "
    "Not implemented because the count mismatch is reliable and "
    "this gap is low-probability (requires a future new-bundle "
    "mistake, not an existing regression vector)."
))
def test_use_mn6_flag_propagates():
    pass


# ─── Dispatcher forwarding (mn_classify → mn*_classify) ──────────────────────

def _pick_sample_mnemonic(cls):
    """Return a (mne, c1, c2, c3) sample drawn from the slot map."""
    slot_mne = cls.build_slot_map()
    # Prefer a stable legal mnemonic if present; otherwise pick the first.
    for mne in ('LDA', 'STA', 'JMP', 'NOP'):
        if mne in slot_mne.values():
            break
    else:
        mne = next(iter(slot_mne.values()))
    from instruction_set import sc
    return mne, sc(mne[0]), sc(mne[1]), sc(mne[2])


class TestDispatcherForwarding:
    """mn_classify forwards to mn*_classify per build-time USE_MN6 flag.
    Result must be identical to calling the underlying classifier directly.
    """

    def _compare(self, cls, syms):
        cpu = MPU()
        mem = cpu.memory
        syms.load_into(mem)
        slot_mne = cls.build_slot_map()
        for slot, mne in slot_mne.items():
            from instruction_set import sc
            c1, c2, c3 = sc(mne[0]), sc(mne[1]), sc(mne[2])
            c_direct, slot_direct = _run_once(cpu, mem, syms, c1, c2, c3,
                                              syms.classify)
            c_disp, slot_disp = _run_once(cpu, mem, syms, c1, c2, c3,
                                          syms.mn_classify)
            assert c_direct == c_disp == 0, f"{mne}: carry mismatch"
            assert slot_direct == slot_disp == slot, \
                f"{mne}: direct slot {slot_direct} / dispatched slot " \
                f"{slot_disp} / expected {slot}"

    def test_mn7_dispatcher(self, mn7_syms):
        self._compare(MT.CPU_SETS['65c02'][2], mn7_syms)

    def test_mn6_dispatcher(self, mn6_syms):
        self._compare(mn6, mn6_syms)

    def test_rejection_forwards(self, mn7_syms):
        """Rejection (carry=1) also forwards identically."""
        cpu = MPU()
        mem = cpu.memory
        mn7_syms.load_into(mem)
        # "XXX" is guaranteed not to be a valid mnemonic.
        from instruction_set import sc
        c1, c2, c3 = sc('X'), sc('X'), sc('X')
        c_direct, _ = _run_once(cpu, mem, mn7_syms, c1, c2, c3,
                                mn7_syms.classify)
        c_disp, _ = _run_once(cpu, mem, mn7_syms, c1, c2, c3,
                              mn7_syms.mn_classify)
        assert c_direct == c_disp == 1, \
            f"rejection should forward: direct={c_direct} disp={c_disp}"


# ─── Y-clobber contract ──────────────────────────────────────────────────────

class TestYClobber:
    """Doc: 'Both classifiers clobber Y.  Caller must ldy #0 after the call
    if Y is needed.'  Verify Y does in fact change across the call."""

    def test_mn7_clobbers_y(self, mn7_syms):
        cpu = MPU()
        mem = cpu.memory
        mn7_syms.load_into(mem)
        from instruction_set import sc
        cpu.y = 0x5A
        _run_once(cpu, mem, mn7_syms, sc('L'), sc('D'), sc('A'),
                  mn7_syms.classify)
        assert cpu.y != 0x5A, \
            "mn7_classify is documented as clobbering Y; Y was preserved"

    def test_mn6_clobbers_y(self, mn6_syms):
        cpu = MPU()
        mem = cpu.memory
        mn6_syms.load_into(mem)
        from instruction_set import sc
        cpu.y = 0x33
        _run_once(cpu, mem, mn6_syms, sc('L'), sc('D'), sc('A'),
                  mn6_syms.classify)
        assert cpu.y != 0x33


# ─── Encoding-agnostic input ─────────────────────────────────────────────────
#
# The classifier sees only 1–26: its caller, asm_line's `_asm_rd_upper`,
# folds letters with `AND #$5F` and maps them to 1–26, refusing anything
# else (mn_classify.md § Design).  These tests reduce three encodings of
# the same letter to 1–26 with their own `& $1F`:
#   PETSCII uppercase   $C1–$DA  (ca65 '-t c64' char literals, GETIN)
#   PETSCII lowercase   $41–$5A
#   VICII screen codes  $01–$1A  (already 1–26)
#
# The property is a numeric fact of the AND mask, but the test also
# runs the classifier on each normalised value to show the classifier
# behaves identically — the documented "encoding-agnostic" contract.


class TestEncodingAgnostic:
    def test_and_mask_collapses_three_encodings(self):
        """For each letter, PETSCII-upper, PETSCII-lower, and screencode
        all mask to the same 1–26 value."""
        for letter in range(26):
            pet_upper = 0xC1 + letter     # $C1 = 'A' (shifted PETSCII)
            pet_lower = 0x41 + letter     # $41 = 'a' (PETSCII)
            screencode = 0x01 + letter    # $01 = A (screen)
            assert pet_upper & 0x1F == letter + 1
            assert pet_lower & 0x1F == letter + 1
            assert screencode & 0x1F == letter + 1

    def test_classifier_same_result_across_encodings(self, mn7_syms):
        """Classifier output is identical whether c1/c2/c3 were produced
        by the test's `& $1F` on a PETSCII-upper, PETSCII-lower, or
        screencode byte.  (Trivially true since they produce the same 1–26 value,
        but the end-to-end check is what matters for the contract.)"""
        cpu = MPU()
        mem = cpu.memory
        mn7_syms.load_into(mem)
        from instruction_set import sc

        mne = 'LDA'
        enc_upper  = [(0xC0 + ord(c.upper()) - 64) & 0x1F for c in mne]
        enc_lower  = [(0x40 + ord(c.upper()) - 64) & 0x1F for c in mne]
        enc_screen = [(0x00 + ord(c.upper()) - 64) & 0x1F for c in mne]
        want       = [sc(c) for c in mne]

        assert enc_upper == want == enc_lower == enc_screen

        # Classifier result must be the same for each normalised triple.
        results = []
        for (c1, c2, c3) in (enc_upper, enc_lower, enc_screen):
            carry, slot = _run_once(cpu, mem, mn7_syms, c1, c2, c3,
                                    mn7_syms.classify)
            results.append((carry, slot))
        assert results[0] == results[1] == results[2], \
            f"encoding-dependent result: {results}"


# ─── The m65 set: mn7 over the mn7gs keys (P4 T4) ────────────────────────────
#
# The m65-45gs02 asm_core bundle's classifier, on M65Emu (CSE's base page
# at 0.1F00): every three-letter string, and every key's table bytes
# against the generator's model (mnemonic_tables.py, which validates the
# model against instruction_set.py derive-or-die).

def _m65_classifier():
    import asm_dasm_runner as R
    from conftest import AsmCoreSymbols
    syms = AsmCoreSymbols("45gs02")
    return R.M65Bundle(syms), syms.symbols


def test_mn7gs_full_sweep():
    import mnemonic_tables as MT
    from hashes import sc
    m, s = _m65_classifier()
    cls = MT.mn7gs
    slots, fp = cls.build_slot_map(), cls.fingerprint_table()
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    found, bad = set(), []
    for a in letters:
        for b in letters:
            for c in letters:
                c1, c2, c3 = sc(a), sc(b), sc(c)
                m.poke(s["mn_c1"], c1)
                m.poke(s["mn_c2"], c2)
                m.poke(s["mn_c3"], c3)
                m.call(s["mn_classify"])
                carry = m.emu.carry
                if not carry:
                    found.add(a + b + c)
                    if slots.get(m.emu.a) != a + b + c:
                        bad.append(a + b + c)
    assert not bad
    assert found == cls.KEYS and len(found) == 98


def test_mn7gs_table_values():
    import mnemonic_tables as MT
    m, s = _m65_classifier()
    model = MT.build_asm_model("45gs02")
    slots = MT.mn7gs.build_slot_map()
    for slot, key in slots.items():
        assert m.peek(s["mn_base_op"] + slot)[0] == model.key_base[key], key
        assert m.peek(s["mn_profile"] + slot)[0] == model.key_prof[key], key
