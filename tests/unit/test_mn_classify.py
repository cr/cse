"""test_mn_classify.py — the mnemonic classifier of each CPU set.

Owner: doc/modules/mn_classify.md

Contract source: [doc/modules/mn_classify.md § Variants](../../doc/modules/mn_classify.md)
(the keys per set; 16 / 0 / 0 / 0 false positives).

test_classifier_recognises_exactly_its_keys, per CPU set, on its
asm_core bundle (the classifier as the assembler links it: mn6 on the
6502 set, mn7 on the 6510 set and in the CMOS mode, mn7 over the mn7gs
keys on m65 under M65Emu):

* in Python, over all 26³ = 17 576 three-letter strings, the generated
  tables (dev/hashes.py's formula, dev/mnemonic_tables.py's set) accept
  every key of the set and exactly the documented false positives;
* in assembly, `mn_classify` agrees with that formula (carry and slot)
  on every key and on every 7th string — on every string for the 6510
  set, the exhaustive guard against a hash bug hitting a few untested
  strings.  The 6502 set's count (56 keys + 16 = 72 accepted) also
  guards that its bundle links mn6 (-DUSE_MN6).
"""

import pathlib
import sys

import pytest
from py65.devices.mpu6502 import MPU

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "dev"))
import mnemonic_tables as MT                    # noqa: E402
from hashes import sc                           # noqa: E402

import asm_dasm_runner as R                     # noqa: E402
from conftest import AsmCoreSymbols             # noqa: E402

_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_TRIPLES = [a + b + c for a in _LETTERS for b in _LETTERS for c in _LETTERS]
FALSE_POSITIVES = {"6502": 16, "6510": 0, "65c02": 0, "45gs02": 0}


def _accepted(cls):
    """string → slot for every string the set's tables accept (Python)."""
    slots, fp, mask = cls.build_slot_map(), cls.fingerprint_table(), cls._mask()
    out = {}
    for s in _TRIPLES:
        c1, c2, c3 = sc(s[0]), sc(s[1]), sc(s[2])
        h = (c1 * cls.C1 + c3 * cls.C3 + cls.T[c2]) & mask
        if h in slots and fp[h] == cls.fingerprint(c1, c2, c3):
            out[s] = h
    return out


def _classifier(syms):
    """A function string → (carry, A) calling the bundle's mn_classify."""
    s = syms.symbols
    c1, c2, c3, entry = s["mn_c1"], s["mn_c2"], s["mn_c3"], s["mn_classify"]
    if syms.platform == "m65":
        m = R.M65Bundle(syms)

        def call(t):
            m.poke(c1, sc(t[0]))
            m.poke(c2, sc(t[1]))
            m.poke(c3, sc(t[2]))
            m.call(entry)
            return int(m.emu.carry), m.emu.a
        return call
    cpu = MPU()
    mem = cpu.memory
    syms.load_into(mem)
    mem[0x01FF], mem[0x01FE] = 0xFF, 0xFE           # RTS lands at $FFFF

    def call(t):
        mem[c1], mem[c2], mem[c3] = sc(t[0]), sc(t[1]), sc(t[2])
        cpu.sp, cpu.pc = 0xFD, entry
        for _ in range(200):
            if cpu.pc == 0xFFFF:
                return cpu.p & 1, cpu.a
            cpu.step()
        raise TimeoutError(f"mn_classify did not return for {t}")
    return call


@pytest.mark.parametrize("cpu_set", list(MT.CPU_SETS))
def test_classifier_recognises_exactly_its_keys(cpu_set):
    cls = MT.CPU_SETS[cpu_set][2]
    keys = set(cls.build_slot_map().values())
    accepted = _accepted(cls)
    assert keys <= set(accepted)
    assert len(set(accepted) - keys) == FALSE_POSITIVES[cpu_set]

    probe = _TRIPLES if cpu_set == "6510" else sorted(keys | set(_TRIPLES[::7]))
    classify, bad = _classifier(AsmCoreSymbols(cpu_set)), []
    for t in probe:
        carry, slot = classify(t)
        if (carry == 0) != (t in accepted) or (carry == 0 and slot != accepted[t]):
            bad.append((t, carry, slot, accepted.get(t)))
    assert not bad, f"{len(bad)} strings:\n" + "\n".join(map(str, bad[:20]))
