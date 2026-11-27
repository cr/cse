"""test_c64emu_disk.py — C64Emu's virtual IEC drive: the fidelity CSE's
disk tests rest on.

Owner: doc/build_system.md

Contract source: [testing.md § Virtual IEC drives](../../doc/testing.md#virtual-iec-drives).

The rest of the drive model runs under CSE's own tests (test_disk,
test_repl_disk, test_editor).  Pinned here: the directory's bytes as a
1541 sends them (what list_directory parses — a drift would make those
tests agree with the model, not with a 1541), and the empty bus under
the real C64 KERNAL (device not present; CHKIN hangs, which
floppy_read_status's probe exists for).
"""

import pytest

from c64emu import C64Emu
from iec_drive import Drive1541

ST = 0x90
SETLFS, SETNAM, OPEN, CHKIN, LOAD = 0xFFBA, 0xFFBD, 0xFFC0, 0xFFC6, 0xFFD5
NAME = 0x0340


def test_the_directory_is_formatted_as_the_1541_sends_it():
    d = Drive1541(b"MY DISK", b"ID")
    d.put("FOO", bytes(300), "SEQ")
    d.find("FOO").locked = True
    d.open(0, b"$")
    data = bytearray()
    while (got := d.read(0)) is not None:
        data.append(got[0])
        if got[1]:
            break
    hdr = b"\x12\"MY DISK" + b"\xa0" * 9 + b"\" ID\xa02A"
    foo = (b"   \"FOO\"" + b" " * 13 + b" SEQ<").ljust(27, b" ")
    free = b"BLOCKS FREE.".ljust(25, b" ")
    assert bytes(data) == (b"\x01\x04"
                           + b"\x01\x01\x00\x00" + hdr + b"\x00"
                           + b"\x01\x01\x02\x00" + foo + b"\x00"
                           + b"\x01\x01" + (664 - 2).to_bytes(2, "little") + free + b"\x00"
                           + b"\x00\x00")


def _setnam_setlfs(emu, name, lfn, dev, sa):
    emu.memory[ST] = 0
    for i, c in enumerate(name):
        emu.memory[NAME + i] = c
    emu.jsr(SETNAM, a=len(name), x=NAME & 0xFF, y=NAME >> 8)
    emu.jsr(SETLFS, a=lfn, x=dev, y=sa)


@pytest.fixture
def emu():
    e = C64Emu()
    e.attach_drive(8)
    return e


def test_a_device_with_no_drive_is_not_present(emu):
    _setnam_setlfs(emu, b"X", 1, 9, 1)
    emu.jsr(LOAD, a=0, x=0, y=0)
    assert emu.carry and emu.a == 5 and emu.memory[ST] == 0x80


def test_chkin_on_a_device_with_no_drive_hangs_as_on_a_c64(emu):
    """Not served: the KERNAL's TKSA turns the bus round and waits
    for a talker to pull CLK — forever on the empty bus.  OPEN with
    an empty name sends nothing, so it does not notice."""
    _setnam_setlfs(emu, b"", 15, 9, 15)
    emu.jsr(OPEN)
    assert not emu.carry
    with pytest.raises(TimeoutError):
        emu.jsr(CHKIN, x=15, max_cycles=50_000)
