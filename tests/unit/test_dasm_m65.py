"""test_dasm_m65.py — the disassembler on the m65 set, and its instruction-set sweep.

Owner: doc/modules/dasm.md

Contract source: [dasm.md § Design](../../doc/modules/dasm.md#design),
[§ Prefix peel](../../doc/modules/dasm.md#prefix-peel);
[asm_line.md § Mnemonic word](../../doc/modules/asm_line.md#mnemonic-word)
(the accepted spellings, *Listed by the disassembler as*).

The m65-45gs02 dasm and asm_core bundles on M65Emu (asm_dasm_runner's
m65 path, clean mode).  The oracle is dev/instruction_set.py
(asm_dasm_runner.row_sweep / prefixed_sweep):
- every opcode at asm_cpu 0, 3 and 4 lists as its view's row (the
  listing-name rule, `$EA` as `eom`, but `nop` in the 6502 view — D3; an opcode
  outside the view as `...`, length 1), and each row's listing,
  assembled at its CPU, gives its bytes — the m65 assembler's row
  sweep and the round trip at once;
- at asm_cpu 4 every prefixed row — Q, far, both — lists by its own
  mnemonic and spelling, with the prefixes in its length, and
  assembles back; below 4 no prefix is peeled.
"""

import pytest

import asm_dasm_runner as R
from conftest import AsmCoreSymbols, dasm_bundle

CPUS = {v: R.MT.ASM_CPU[v] for v in R.MT.CPU_SETS["45gs02"][1]}


@pytest.fixture(scope="module")
def dsyms():
    return dasm_bundle("45gs02")


@pytest.fixture(scope="module")
def asyms():
    return AsmCoreSymbols("45gs02")


@pytest.mark.parametrize("view", list(CPUS))
def test_every_opcode_lists_and_reassembles(dsyms, asyms, view):
    bad = R.row_sweep(dsyms, asyms, view)
    assert not bad, f"{len(bad)} failures:\n" + "\n".join(map(str, bad[:20]))


def test_every_prefixed_row_lists_and_reassembles_at_the_45gs02(dsyms, asyms):
    bad = R.prefixed_sweep(dsyms, asyms)
    assert not bad, f"{len(bad)} failures:\n" + "\n".join(map(str, bad[:20]))


@pytest.mark.parametrize("cpu", [0, 3])
def test_no_peel_below_the_45gs02(dsyms, cpu):
    want = ("...", 1) if cpu == 0 else ("NEG", 1)            # $42: the 4510's NEG
    assert listed(dsyms, cpu, [0x42, 0x42, 0x65, 0x12, 0]) == want
    eom = "NOP" if cpu == 0 else "EOM"                       # D3: no EOM in the 6502 view
    assert listed(dsyms, cpu, [0xEA, 0xB2, 0x12, 0, 0]) == (eom, 1)


def test_a_lone_prefix_byte_is_its_own_instruction(dsyms):
    assert listed(dsyms, 4, [0x42, 0xA9, 0x01, 0, 0]) == ("NEG", 1)
    assert listed(dsyms, 4, [0x42, 0x42, 0xA9, 0x01, 0]) == ("NEG", 1)
    assert listed(dsyms, 4, [0xEA, 0xA9, 0x01, 0, 0]) == ("EOM", 1)


def listed(dsyms, cpu, raw):
    """(the text without its column's trailing blanks, the length)."""
    text, n = R.run_dasm(dsyms, cpu, raw)
    return text.rstrip(), n
