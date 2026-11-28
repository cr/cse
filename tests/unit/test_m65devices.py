"""test_m65devices.py — M65Emu's keyboard queue, CIA ports, VIC latch, Hypervisor traps.

Owner: doc/build_system.md

Contract source: [doc/testing.md § M65Emu](../../doc/testing.md#m65emu--the-m65-integration-harness).

Tier U.  The silent-failure guards (testing.md § What earns a test, K5)
for the devices CSE's m65 tests run on: the CIA1 matrix port reads the
shared key matrix through port A's column selection (STOP, read from
the matrix by the irq-off break-in); the VIC interrupt latch ($D019)
and the CIA2 interrupt control register ($DD0D, RESTORE until read)
read as xmega65 recorded them (tests/fixtures/golden/m65_latches.json)
and the latch holds the jiffy tick until the KERNAL writes 1s back.
The Hypervisor traps: `hyppo_getversion` answers the version a test
sets (the loader's refusals), `hyppo_rom_writeenable` lifts the ROM
protection, `hyppo_get_mapping` as the debugger's stub uses it (each
probe xmega65 recorded on each ROM, tests/fixtures/golden/
m65_premise.json, replayed), anything else raises (the recorded
version answer is pinned in test_m65_premise.py).
"""

import json
import pathlib

import pytest

from m65emu import M65Emu
from m65emu.devices import HypervisorNotModelled
from m65emu.memory import VIC4

PREMISE = json.loads((pathlib.Path(__file__).resolve().parents[1] / "fixtures"
                      / "golden" / "m65_premise.json").read_text())
GET_MAPPING = [(rom["rom"], probe) for rom in PREMISE["roms"]
               for probe in rom["hyppo_get_mapping"]]
LATCHES = json.loads((pathlib.Path(__file__).resolve().parents[1] / "fixtures"
                      / "golden" / "m65_latches.json").read_text())


@pytest.fixture
def emu():
    emu = M65Emu()
    emu.memory.restore(ddr=0xFF, port=0x35, d030=0x00, io_mode=VIC4)
    return emu


def test_cia1_matrix_port_reads_the_key_matrix(emu):
    mem = emu.memory
    for sel in (0xFF, 0x00, 0xFE, 0x7F):
        mem[0xDC00] = sel
        assert mem[0xDC01] == 0xFF
    assert mem[0xDC00] == 0x7F                        # port A reads back
    emu.press_stop()                                  # row 7, column 7
    assert mem[0xDC01] == 0x7F
    mem[0xDC00] = 0xFF                                # no column selected
    assert mem[0xDC01] == 0xFF


def test_vic_latch_as_recorded_and_holding_the_tick(emu):
    """The recorded probe (dev/capture_m65_latches.py), step by step —
    the raster bit latching stands in for the raster line — then the
    jiffy tick raises the latch once and it holds until acknowledged."""
    mem, want = emu.memory, list(LATCHES["reads"].values())
    mem[0xD01A] = want[0]                             # the mask as booted
    emu.vic_irq.latch(0x01)
    mem[0xD019] = 0x0F
    got = [mem[0xD01A], mem[0xD019]]
    mem[0xD01A] = 0x01
    emu.vic_irq.latch(0x01)
    got.append(mem[0xD019])                           # mask on
    mem[0xD01A] = 0x00
    got.append(mem[0xD019])                           # mask off: line kept
    mem[0xD019] = 0x01
    got.append(mem[0xD019])                           # acknowledged
    emu.vic_irq.latch(0x01)
    mem[0xD019] = 0x00
    got.append(mem[0xD019])                           # a 0 clears nothing
    assert got == want[:6]

    mem[0xD019] = 0x0F
    mem.load(0x3000, bytes([0x4C, 0x00, 0x30]))      # JMP self, I set
    emu.pc = 0x3000
    emu.cpu.p |= emu.cpu.INTERRUPT
    mem[0xD01A] = 0x01                                # raster enabled, as the KERNAL has it
    emu.enable_jiffy_clock(interval=100)
    emu.run_steps(99)
    assert mem[0xD019] & 0x81 == 0
    emu.run_steps(1)
    assert mem[0xD019] & 0x81 == 0x81                 # raster + IRQ line
    mem[0xD019] = 0x02                                # not that bit
    assert mem[0xD019] & 0x81 == 0x81
    mem[0xD019] = mem[0xD019]                         # the KERNAL's TSB
    emu.run_steps(50)
    assert mem[0xD019] & 0x81 == 0                    # acknowledged, not raised again


def test_cia2_icr_as_recorded_and_holding_restore(emu):
    """A latched source, its mask off: returned once, then cleared —
    RESTORE's bit too."""
    want = list(LATCHES["reads"].values())[6:8]
    emu.cia2_icr.latch(0x01)                          # timer A underflow
    assert [emu.memory[0xDD0D], emu.memory[0xDD0D]] == want
    emu.press_restore()
    assert [emu.memory[0xDD0D], emu.memory[0xDD0D]] == [0x10, 0]


# ── the Hypervisor traps ($D640-$D67F) ────────────────────────────

def trap(emu, register, service):
    """`lda #service` · `sta register` · `clv`, run on the CPU."""
    code = [0xA9, service, 0x8D, register & 0xFF, register >> 8, 0xB8, 0x60]
    emu.memory.load(0x1800, bytes(code))
    emu.jsr(0x1800)


def test_hyppo_getversion_answers_the_version_a_test_sets(emu):
    emu.hypervisor.version = (1, 1, 1, 3)        # older than the ROM floor's
    trap(emu, 0xD640, 0x00)
    assert (emu.a, emu.x, emu.y, emu.z) == (1, 1, 1, 3)


def test_hyppo_rom_writeenable_lifts_the_rom_protection(emu):
    mem = emu.memory
    mem.write_flat(0x32000, 0x5A)
    assert mem.read_flat(0x32000) == 0                 # protected
    trap(emu, 0xD641, 0x02)
    mem.write_flat(0x32000, 0x5A)
    assert mem.read_flat(0x32000) == 0x5A
    trap(emu, 0xD641, 0x02)                            # idempotent
    assert not mem.rom_protect


def test_any_other_trap_raises(emu):
    for register, service in [(0xD640, 0x7E),          # hyppo_reset: Tier X
                              (0xD640, 0x02), (0xD641, 0x00), (0xD67F, 0x00)]:
        with pytest.raises(HypervisorNotModelled):
            trap(emu, register, service)


@pytest.mark.parametrize("keys", [(0x00,), (0xA5, 0x96)], ids=["vic-ii", "vic-iii"])
def test_no_trap_outside_the_mega65_personality(emu, keys):
    """testing.md § M65Emu: a store to $D640 traps only in the MEGA65
    personality (xmega65, 2026-11-28: um_map kept its fill)."""
    mem = emu.memory
    for k in keys:
        mem[0xD02F] = k
    for k in range(6):
        mem[0x1F00 + k] = 0xEE
    emu.y = 0x1F
    trap(emu, 0xD640, 0x74)                            # hyppo_get_mapping
    trap(emu, 0xD640, 0x7E)                            # hyppo_reset: not taken either
    assert [mem[0x1F00 + k] for k in range(6)] == [0xEE] * 6


def test_hyppo_get_mapping_as_recorded():
    """The six bytes (MAP's X A Z Y operands, then the two megabytes)
    land at Y's page in the CPU view; every register, flag and the
    stack are as the trap's own instructions leave them
    (platform_layer.md § Constants, Hypervisor services).  Every
    recorded probe, on each ROM, in one test."""
    for rom, probe in GET_MAPPING:
        _get_mapping(rom, probe)


def _get_mapping(rom, probe):
    emu = M65Emu()
    emu.memory.restore(ddr=0xFF, port=0x35, d030=0x00, io_mode=VIC4)
    cpu, mem = emu.cpu, emu.memory
    for reg, value in probe["regs_before"].items():
        setattr(cpu, reg, value & 0xFF if reg == "sp" else value)
    cpu.map_lo_mb, cpu.map_hi_mb = probe["mb_lo"], probe["mb_hi"]
    cpu.mapl, cpu.maph = probe["mapl"], probe["maph"]
    dest, cpu_flat = probe["page"] << 8, int(probe["cpu_view_flat"], 16)
    for a in {dest, cpu_flat}:
        for k in range(8):
            mem.write_flat(a + k, 0xEE)
    below = bytes(mem[0x100 | (cpu.sp - 31 + k) & 0xFF] for k in range(32))
    code = ([0x58] if probe["cli"] else []) \
        + [0xA0, probe["page"], 0xA9, 0x74, 0x8D, 0x40, 0xD6, 0xB8]
    mem.load(0x1800, bytes(code))
    cpu.pc = 0x1800
    while cpu.pc != 0x1800 + len(code):
        cpu.step()
    what = (rom, probe["name"])
    assert [mem.read_flat(dest + k) for k in range(8)] == probe["bank0"], what
    assert [mem.read_flat(cpu_flat + k) for k in range(8)] == probe["cpu_view"], what
    after = probe["regs_after"]
    for reg in ("a", "x", "y", "z", "b", "p", "mapl", "maph"):
        assert getattr(cpu, reg) == after[reg], (*what, reg)
    assert 0x100 | cpu.sp & 0xFF == after["sp"]
    assert (bytes(mem[0x100 | (cpu.sp - 31 + k) & 0xFF] for k in range(32))
            == below) == probe["stack_below_sp_kept"]
