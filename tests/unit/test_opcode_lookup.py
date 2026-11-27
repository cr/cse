"""test_opcode_lookup.py — Tier-U unit tests for opcode_lookup.s.

Owner: doc/modules/opcode_lookup.md

Contract source: [doc/modules/opcode_lookup.md](../../doc/modules/opcode_lookup.md).

Coverage of the documented contract
-----------------------------------
1 exported entry point:

  asm_opcode_lookup   — TestAsmOpcodeLookup: for every (pidx, mode) of
                         each C64 CPU set, C=1 exactly where the profile
                         rejects the mode, and otherwise
                         A = asm_base ^ delta as the profile-row model
                         states: the refusal half of "the assembler
                         accepts exactly the instruction set".  End to
                         end, test_dasm / test_dasm_m65's row sweep
                         assembles every row of every view against
                         dev/instruction_set.py.

Internal (not tested directly):
  _bit_tab            — 8-byte RODATA: the mode's bit within its mask
                         plane; covered by the exhaustive sweep.

Bundle: asm_core, one variant per CPU set (the same binaries as
test_asm_line.py).
"""

import functools
import pathlib
import sys

import pytest

from conftest import AsmCoreSymbols, make_cpu, push_rts_sentinel, step_until_pc

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "dev"))
import mnemonic_tables as MT                      # noqa: E402

N_CATALOGUE_MODES = 16      # mode_parse can return any C64 catalogue mode


@functools.lru_cache(maxsize=None)
def _bundle(cpu_set):
    return AsmCoreSymbols(config=cpu_set), MT.build_asm_model(cpu_set)


def _lookup(syms, pidx, mode, base, m=None):
    """Call asm_opcode_lookup; return (carry, A).  The m65 bundle runs on
    M65Emu (`m`, one M65Bundle of `syms`, reused)."""
    if m is not None:
        m.poke(syms.asm_pidx, pidx)
        m.poke(syms.asm_mode, mode)
        m.poke(syms.asm_base, base)
        m.call(syms.asm_opcode_lookup)
        return int(m.emu.carry), m.emu.a
    cpu, mem = make_cpu(syms)
    mem[syms.asm_pidx] = pidx
    mem[syms.asm_mode] = mode
    mem[syms.asm_base] = base
    sentinel = push_rts_sentinel(cpu)
    cpu.pc = syms.asm_opcode_lookup
    step_until_pc(cpu, sentinel, max_steps=200, what="asm_opcode_lookup")
    return cpu.p & 0x01, cpu.a


@pytest.mark.parametrize("cpu_set", list(MT.CPU_SETS))
class TestAsmOpcodeLookup:
    """asm_opcode_lookup: C=1 for a rejected mode, else C=0 and
    A = asm_base ^ asm_delta[asm_row[pidx] + mode]."""

    def test_every_pidx_and_mode(self, cpu_set):
        syms, model = _bundle(cpu_set)
        m = None
        if syms.platform == "m65":
            import asm_dasm_runner as R
            m = R.M65Bundle(syms)
        bad, base = [], 0xA5        # the XOR itself is the row sweep's
        for pidx in range(len(model.profiles)):
            for mode in range(max(N_CATALOGUE_MODES, model.n_modes)):
                accepted = (model.mask(pidx) >> mode) & 1
                carry, a = _lookup(syms, pidx, mode, base, m)
                if not accepted:
                    if carry != 1:
                        bad.append((pidx, mode, 'accepted a rejected mode'))
                    continue
                want = base ^ model.rows[model.row_of[pidx]][mode]
                if carry != 0 or a != want:
                    bad.append((pidx, mode, base, carry, a, want))
        assert not bad, bad[:10]
