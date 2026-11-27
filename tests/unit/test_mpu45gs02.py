"""test_mpu45gs02.py — MPU45GS02, M65Emu's 45GS02 CPU (layer 1).

Owner: doc/build_system.md

Contract source: [doc/testing.md § M65Emu](../../doc/testing.md#m65emu--the-m65-integration-harness).

Tier U: needs neither xmega65 nor the MEGA65 ROM.  The CPU every m65
test runs on (testing.md § What earns a test, K5):
  - the decoder agrees with the compendium fixture, row for row;
  - every case of the golden file recorded in xmega65
    (tests/fixtures/golden/m65_cpu.json), one for each row, replays
    to the same registers and memory;
  - what the golden file cannot show: MAP latches interrupts until
    EOM (the premise of the NMI sweeps), unmodelled encodings are
    refused loudly, clean mode admits only the allowed set.
"""

import pytest

from m65emu import (FlatRAM, MPU45GS02, ReservedOpcode, UncleanOpcode,
                    UndefinedPrefix)
from m65emu import golden as G
from m65emu import isa
from m65emu.mpu45gs02 import E, P_NEGNEG, P_NEGNEGNOP, P_NONE, P_NOP

TABLE = isa.decode_table()


def cpu_with(code, *, at=0x1800, steps=None, **regs):
    """An MPU with `code` at `at`, registers from `regs`, run `steps`."""
    mem = FlatRAM()
    for k, v in enumerate(code):
        mem[at + k] = v
    cpu = MPU45GS02(mem, pc=at)
    for name, v in regs.items():
        setattr(cpu, name, v)
    for _ in range(steps or 0):
        cpu.step()
    return cpu


# ── decoder ───────────────────────────────────────────────────────

def test_every_4510_opcode_decodes_as_the_compendium_lists():
    cpu = MPU45GS02()
    rows = [r for r in isa.rows() if r.cpu_set == "4510"]
    assert sorted(r.key[0] for r in rows) == list(range(256))
    for r in rows:
        key, entry = cpu.decode(r.key[0], prefix=P_NONE)
        assert (key, entry.row) == (r.key, r)


def test_every_45gs02_row_decodes_under_its_prefix():
    state = {(0xEA,): P_NOP, (0x42, 0x42): P_NEGNEG,
             (0x42, 0x42, 0xEA): P_NEGNEGNOP}
    cpu = MPU45GS02()
    seen = set()
    for r in isa.rows():
        if r.cpu_set != "45GS02":
            continue
        key, entry = cpu.decode(r.key[-1], prefix=state[r.key[:-1]])
        assert key == r.key
        if r.key in seen:      # a reserved encoding listed twice
            assert r.mnemonic in isa.RESERVED
            continue
        seen.add(r.key)
        assert entry.row == r


# ── what the golden file cannot show: MAP / EOM, refusals ──────

def test_map_sets_both_halves_and_latches_interrupts_until_eom():
    cpu = cpu_with([0x5C, 0xEA, 0xA9, 0x00], a=0x00, x=0xE3, y=0x00,
                   z=0xB3, p=E, sp=0x01F0)
    cpu.memory[0xFFFE], cpu.memory[0xFFFF] = 0x00, 0x20
    cpu.step()                                        # MAP
    assert (cpu.mapl, cpu.maph, cpu.map_latch) == (0xE300, 0xB300, True)
    assert not cpu.irq() and not cpu.nmi()
    cpu.step()                                        # EOM: latch released,
    assert not cpu.map_latch                          # but a NOP prefix
    assert not cpu.irq()                              # is now pending
    cpu.step()                                        # LDA #: prefix ends
    assert cpu.irq() and cpu.pc == 0x2000


def test_reserved_q_rows_and_neg_neg_neg_are_refused():
    cpu = cpu_with([0x42, 0x42, 0x81, 0x00], steps=2)
    with pytest.raises(ReservedOpcode):
        cpu.step()
    cpu = cpu_with([0x42, 0x42, 0x42], steps=2)
    with pytest.raises(UndefinedPrefix):
        cpu.step()


# ── clean mode ────────────────────────────────────────────────────

def test_clean_mode_admits_6502_opcodes_and_the_allowed_set_only():
    mem = FlatRAM()
    for k, v in enumerate([0xA9, 0x01, 0x5C, 0xEA, 0xB2, 0x20, 0xA3, 0x00]):
        mem[0x1800 + k] = v
    cpu = MPU45GS02(mem, pc=0x1800, clean=True,
                    allow={(0x5C,), (0xEA, 0xB2)})
    cpu.step()                                        # LDA #: 6502
    cpu.step()                                        # MAP: allowed
    cpu.step()                                        # EOM: 6502 NOP
    cpu.step()                                        # LDA [zp],Z: allowed
    with pytest.raises(UncleanOpcode):
        cpu.step()                                    # LDZ #: refused
    assert cpu.pc == 0x1806


# ── golden file (recorded in xmega65) ─────────────────────────────

GOLDEN = G.load()


def test_golden_file_has_a_case_for_every_row():
    def key_of(code):          # the longest prefix of the code that is a key
        return next(code[:n] for n in (4, 3, 2, 1) if code[:n] in TABLE)
    covered = {key_of(tuple(bytes.fromhex(case["code"])))
               for case in GOLDEN["cases"]}
    missing = {k for k, r in TABLE.items()
               if r.mnemonic not in isa.RESERVED} - covered
    assert not missing, sorted(missing)


def test_golden_cases():
    """Every recorded case, in one test (the case's name in the message)."""
    for case in GOLDEN["cases"]:
        start = G.start_memory(GOLDEN, case)
        mem = FlatRAM()
        for a, v in start.items():
            mem.write_flat(a, v)
        for a, v in G.addrs(case.get("cpu_view", {})).items():
            mem[a] = v
        cpu = MPU45GS02(mem)
        for name in G.REG_NAMES:
            setattr(cpu, name, case["before"][name])
        for _ in range(case["steps"]):
            cpu.step()
        regs = {name: getattr(cpu, name) for name in G.REG_NAMES}
        assert regs == case["after"], case["name"]
        want = start | G.addrs(case["mem_after"])
        diff = {f"{a:05X}": (mem.read_flat(a), v) for a, v in want.items()
                if mem.read_flat(a) != v}
        assert not diff, (case["name"], diff)
