"""test_dasm.py — Tier-U unit tests for dasm.s, and the C64 instruction-set sweep.

Owner: doc/modules/dasm.md

Contract source: [doc/modules/dasm.md](../../doc/modules/dasm.md);
[asm_line.md](../../doc/modules/asm_line.md) (each listing assembles
again); [build_system.md § Builds and CPU sets](../../doc/build_system.md#builds-and-cpu-sets).

  test_every_opcode_lists_and_reassembles — per C64 set and the CMOS
      mode, every opcode at every asm_cpu of the set lists as the
      dev/instruction_set.py oracle (asm_dasm_runner.row_sweep: text,
      length, `...` for none), and each listed row, assembled from its
      listing at DASM_INSN_ADDR, gives its bytes: the oracle for dasm,
      for asm_line, and the round trip (TODO D-P5-4) at once.  (The m65
      set's is test_dasm_m65.py.)
  test_dasm_boundary_operands — a branch's offset sign at its edges.
  test_every_exit_banks_the_kernal_in — dasm_insn's banking on each exit.
  test_code_is_read_only — no byte of CODE written (no SMC).

Bundles: dasm + dasm_tables + dasm_test_stub per set (`dasm_bundle`),
asm_core per set (`AsmCoreSymbols`); `dasm_syms` is the CMOS mode's.
"""

import re

import pytest
from py65.devices.mpu6502 import MPU

import asm_dasm_runner as R
from conftest import _CODE_START, _DASM, AsmCoreSymbols, dasm_bundle

CPU_6502, CPU_65C02 = R.MT.ASM_CPU["6502"], R.MT.ASM_CPU["65c02"]


@pytest.mark.parametrize("config", ["6502", "6510", "65c02"])
def test_every_opcode_lists_and_reassembles(config):
    dsyms, asyms = dasm_bundle(config), AsmCoreSymbols(config=config)
    bad = [b for view in R.MT.CPU_SETS[config][1] for b in R.row_sweep(dsyms, asyms, view)]
    assert not bad, f"{len(bad)} failures:\n" + "\n".join(map(str, bad[:20]))


@pytest.mark.parametrize("operands,target", [
    ([0x00], "$0B02"), ([0xFF], "$0B01"), ([0x80], "$0A82")])
def test_dasm_boundary_operands(dasm_syms, operands, target):
    """A REL offset is signed and counts from the next instruction (the
    text in the set's mnemonic column: R.insn_text)."""
    assert R.run_dasm(dasm_syms, CPU_65C02, [0x90, *operands, 0])[0].rstrip() \
        == R.insn_text(dasm_syms, "BCC", target)


def _run(dasm_syms, insn, cpu=CPU_65C02):
    """dasm_insn on `insn` from a frame with the KERNAL banked in and I clear."""
    mpu = MPU()
    mem = bytearray(0x10000)
    dasm_syms.load_into(mem)
    mem[R.DASM_INSN_ADDR:R.DASM_INSN_ADDR + len(insn)] = bytes(insn)
    mem[dasm_syms.asm_cpu] = cpu
    mem[0x01] = 0x37
    mpu.memory = mem
    mpu.p &= ~0x04
    mpu.sp = 0xFD
    mem[0x01FF] = (R.DASM_RETURN - 1) >> 8
    mem[0x01FE] = (R.DASM_RETURN - 1) & 0xFF
    mpu.pc = dasm_syms.dasm_test_entry
    for _ in range(10000):
        if mpu.pc == R.DASM_RETURN:
            return mpu, mem
        mpu.step()
    pytest.fail(f"dasm_insn did not return for {bytes(insn).hex()}")


@pytest.mark.parametrize("insn,cpu,length", [
    ([0xA9, 0x00], CPU_65C02, 2),           # LDA #: the finish path
    ([0x02], CPU_6502, 1),                  # unknown at the 6502
    ([0x0F, 0x00, 0x00], CPU_65C02, 3),     # BBR0: its own rts
], ids=["finish", "unknown", "bbr0"])
def test_every_exit_banks_the_kernal_in(dasm_syms, insn, cpu, length):
    """dasm.md § dasm_insn: $01 bit 1 set and I clear on every exit."""
    mpu, mem = _run(dasm_syms, insn, cpu)
    assert (mpu.a, mem[0x01] & 0x02, mpu.p & 0x04) == (length, 0x02, 0)


def test_code_is_read_only(dasm_syms):
    """memory_design.md § Principle 2: disassembling a backward branch
    writes nothing into CODE (_compute_branch_target once stashed its
    PC adjustment there)."""
    _mpu, mem = _run(dasm_syms, [0xD0, 0xFE])
    image = bytes(dasm_syms._code_blob)
    mapf = _DASM[dasm_syms.config].ensure().bin.with_suffix(".map")
    m = re.search(r"^CODE\s+([0-9A-F]{6})\s+([0-9A-F]{6})", mapf.read_text(), re.M)
    lo, hi = int(m.group(1), 16), int(m.group(2), 16)
    changed = [a for a in range(lo, hi + 1) if mem[a] != image[a - _CODE_START]]
    assert not changed, f"dasm wrote into CODE at ${changed[0]:04X}"
