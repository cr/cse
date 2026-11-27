"""test_mnemonic_tables.py — what dev/mnemonic_tables.py hands the builds.

Owner: doc/build_system.md

Contract source: [doc/build_system.md § Builds and CPU sets](../../doc/build_system.md#builds-and-cpu-sets),
[§ Table generation](../../doc/build_system.md#table-generation);
[doc/modules/mn_classify.md](../../doc/modules/mn_classify.md) (the key counts).

Tier: generator (pure Python), plus the 6502 PRG's oplen_tbl.  The
model's placement and merging rules are the generator's own
derive-or-die (`validate_asm_model`, the 64-pidx and 256-row-byte
raises); that the emitted bytes reproduce every instruction-set row is
test_dasm / test_dasm_m65's row sweep and test_opcode_lookup's refusal
sweep.  Kept here: each set holds exactly its keys, the 6502 PRG's
length table, and generation independent of the hash seed.
"""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "dev"))
import mnemonic_tables as M                      # noqa: E402
import instruction_set as I                      # noqa: E402


def _set_keys(cpu_set):
    return {r.key for v in M.CPU_SETS[cpu_set][1] for r in I.instructions(v)}


@pytest.mark.parametrize("cpu_set,n", [("6502", 56), ("6510", 102), ("65c02", 68),
                                       ("45gs02", 98)])
def test_each_set_holds_exactly_its_keys(cpu_set, n):
    """No key of a CPU outside the set (D-P4b-4): its classifier block
    and its model hold the set's keys and no other."""
    cls = M.CPU_SETS[cpu_set][2]
    assert set(cls.build_slot_map().values()) == _set_keys(cpu_set)
    assert set(M.build_asm_model(cpu_set).key_prof) == _set_keys(cpu_set)
    assert len(_set_keys(cpu_set)) == n


# ── oplen_tbl: the 6502 PRG's lengths against instruction_set.py (D-P4b-5) ──

def test_oplen_tbl_in_the_6502_prg_matches_instruction_set():
    """The 6502 build's debugger steps with the `oplen_tbl` linked into
    its PRG.  Read it from the PRG and hold every opcode to
    dev/instruction_set.py, the independent source: each row of the
    6510 view has length 1 + its mode's operand bytes; an opcode no row
    names has length 1."""
    from conftest import _PER_CPU_PRG, _ensure_all_debug_built, SymbolTable
    _ensure_all_debug_built()
    prg_path, map_path = _PER_CPU_PRG["6502"]
    data = prg_path.read_bytes()
    load = data[0] | data[1] << 8
    s = SymbolTable(map_path.with_suffix(".lbl"))
    # oplen_tbl is RODATA: in the PRG at its load position.
    off = s["oplen_tbl"] - s["__RODATA_RUN__"] + s["__RODATA_LOAD__"] - load + 2
    tbl = data[off:off + 64]
    length = [(tbl[op >> 2] >> ((op & 3) * 2)) & 3 for op in range(256)]

    named = set()
    for r in I.instructions('6510'):
        named.add(r.opcode)
        assert length[r.opcode] == 1 + I.MODE_OPERAND_BYTES[r.mode], \
            f"${r.opcode:02X} {r.key} {r.mode}: oplen {length[r.opcode]}"
    for op in set(range(256)) - named:
        assert length[op] == 1, f"${op:02X} (no instruction): oplen {length[op]}"


def test_generation_does_not_depend_on_the_hash_seed(tmp_path):
    """Python randomises str hashes per process: a model built by iterating
    a set would number its profiles differently from run to run.  Both
    generators, under two seeds, write the same files."""
    import os
    import subprocess
    dev = pathlib.Path(__file__).resolve().parents[2] / "dev"
    outs = []
    for seed in ("1", "2"):
        out = tmp_path / seed
        env = dict(os.environ, PYTHONHASHSEED=seed)
        for gen in ("mnemonic_tables.py", "dasm_tables.py"):
            subprocess.run([sys.executable, gen, "--out", str(out)], cwd=dev, env=env,
                           check=True, capture_output=True)
        outs.append({p.name: p.read_bytes() for p in sorted(out.iterdir())})
    assert outs[0] == outs[1]
