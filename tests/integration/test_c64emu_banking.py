"""test_c64emu_banking.py — BankedMemory contracts: $01 banking + DDR.

Owner: doc/build_system.md

Contract source: [doc/testing.md § C64Emu](../../doc/testing.md#c64emu--emulator-class).

The silent-failure guards (testing.md § What earns a test, K5) for the
C64Emu $01 banking model: a wrong model would hide CSE's bank-out bugs
(sym_table and the heap under the KERNAL, the IRQ's bank_out_stub).
  * HIRAM (bit 1): KERNAL ROM at $E000-$FFFF, RAM without it
  * LORAM (bit 0): BASIC ROM at $A000-$BFFF, only with HIRAM too
  * CHAREN (bit 2): CHARGEN ROM at $D000-$DFFF when clear
  * the I/O's own bytes, and the RAM under it with neither ROM line
  * $01 input bits (DDR = 0) read the external pins
"""

import pathlib
import pytest
from c64emu import BankedMemory, C64Emu


def _rom(name):
    """Read a ROM image into a bytes object (or None if missing)."""
    p = pathlib.Path(__file__).parent.parent.parent / "rom" / name
    return p.read_bytes() if p.exists() else None


def test_kernal_banked_out():
    emu = C64Emu()
    kernal = _rom("kernal_cbm.bin")
    assert kernal is not None
    assert emu.memory[0xFFFA] == kernal[0x1FFA]   # CSE's $36: HIRAM=1
    emu._mem.ram[0xE000] = 0xA5                  # the RAM under the KERNAL
    emu.memory[0x01] = 0x34                      # clear HIRAM
    assert emu.memory[0xE000] == 0xA5
    emu.memory[0x01] = 0x36                      # HIRAM back in
    assert emu.memory[0xE000] == kernal[0]


def test_basic_needs_loram_and_hiram():
    basic = _rom("basic_cbm.bin")
    if basic is None:
        pytest.skip("basic_cbm.bin not present")
    emu = C64Emu()
    emu._mem.ram[0xA000] = 0x42
    assert emu.memory[0xA000] == 0x42            # CSE's $36: LORAM=0, RAM
    emu.memory[0x01] = 0x35                      # LORAM=1, HIRAM=0
    assert emu.memory[0xA000] == 0x42            # RAM, not BASIC
    emu.memory[0x01] = 0x37
    assert (emu.memory[0xA000], emu.memory[0xBFFF]) == (basic[0], basic[0x1FFF])


def test_chargen_mapped_when_charen_clear():
    chargen = _rom("chargen_cbm.bin")
    if chargen is None:
        pytest.skip("chargen_cbm.bin not present")
    emu = C64Emu()
    emu.memory[0x01] = 0x32      # HIRAM=1, CHAREN=0, LORAM=0
    assert emu.memory[0xD000] == chargen[0]
    assert emu.memory[0xDFFF] == chargen[0x0FFF]


class TestRamUnderIo:
    """The I/O has bytes of its own, read and written while it is
    mapped (CHAREN = 1 and LORAM or HIRAM = 1); with neither ROM line
    set ($34) $D000-$DFFF is the RAM under it."""

    def test_io_mapped_reads_and_writes_the_io(self):
        emu = C64Emu()
        emu.memory[0x01] = 0x35
        emu.memory[0xD020] = 0x0E
        assert emu.memory[0xD020] == 0x0E
        assert emu._mem.io[0x020] == 0x0E and emu._mem.ram[0xD020] == 0

    def test_all_ram_reads_and_writes_the_ram_under_the_io(self):
        emu = C64Emu()
        emu._mem.io[0x020] = 0x0E
        emu.memory[0x01] = 0x34
        assert emu.memory[0xD020] == 0               # not the register
        emu.memory[0xD020] = 0x55
        emu.memory[0xD3E7] = 0xAA
        assert emu.memory[0xD020] == 0x55
        assert emu._mem.ram[0xD020] == 0x55 and emu._mem.ram[0xD3E7] == 0xAA
        assert emu._mem.io[0x020] == 0x0E            # the I/O untouched
        emu.memory[0x01] = 0x36
        assert emu.memory[0xD020] == 0x0E            # the I/O again


def test_input_bit_read_returns_external():
    """Bits configured as input (DDR=0) return the external pin state."""
    emu = C64Emu()
    emu.memory[0x00] = 0x00          # all input
    emu.memory[0x01] = 0x00          # latched doesn't matter
    assert emu.memory[0x01] == BankedMemory.DEFAULT_EXTERNAL_01
