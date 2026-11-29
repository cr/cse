"""test_m65_flat.py — banks in the REPL and the debugger, in xmega65 (Tier X).

Owner: doc/modules/repl.md

Contract source: [repl.md § Banks](../../doc/modules/repl.md#banks-m65),
[mem.md § far_user](../../doc/modules/mem.md#far_user-far_user_w-m65-only),
[debugger.md § `b`](../../doc/modules/debugger.md#b) and
[breakpoints.md](../../doc/modules/breakpoints.md) (*the flat slots*),
[hilite.md](../../doc/modules/hilite.md) and cse_io.md § Colour on m65;
slice 3's F1, F2, F4.

One session on the newest ROM (MAP, flat memory, DMA and the colour RAM
are the hardware's, not the ROM's), typed into xmega65 and M65Emu's
M65Session alike as test_m65_boot.py types keys:

- flat addresses: `@ 4.2000`, `m` and `.` into bank 4, `d`, and a write
  into bank 3 refused (`;?range`) — the bytes land at flat 4.2000 and
  bank 3 is untouched;
- the monitor through the program's map: `r ml:e400` maps
  $2000-$7FFF -> 4.2000, `m 2010 66` edits bank 4, a row across $BFF8
  shows the RAM and then the interface ROM, `M` lists the map;
- a breakpoint on a physical byte: `b 4.2025` and `b $2025`, `j 4.2020`
  hits the bank-4 one only, and after `c` both banks hold their bytes
  again;
- `d`, then a source line in the editor: the colour stores through
  `_io_col` (a 32-bit pointer to $FF80000) and the colour-RAM DMA jobs
  leave M65Emu's colour RAM, cell for cell; no attribute bit but bold
  (bit 6: the accents 18, 20, 24, screen.md § The highlighting palette)
  is set.

Every screen on the way is M65Emu's.

Not collected by a plain `pytest` (testpaths); run it by path:

    pytest tests/emulator
"""

import pathlib
import sys

import pytest

from xmega65 import NEWEST, missing, snapshot_dir

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "integration"))
sys.path.insert(0, str(ROOT / "tests" / "emulator"))
from test_m65_boot import assert_screens_are_m65emus, typed_run  # noqa: E402

WORK = ROOT / "build" / "m65_flat"
_MISSING = missing()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))

STOP = 0x03
BANK4, BANK0, BANK3 = 0x42000, 0x02000, 0x32000
COLOUR, CELLS = 0xFF80000, 80 * 25          # the colour RAM; the REPL's 80 x 25
WANT4 = [0x11, 0x22, 0x33, 0xA9, 0x01, 0xD0, 0xF9]   # BNE at $2005 to $2000: -7
LENS = [0x5A, 0xA5, 0x3C, 0xC3]                      # 4.2010, seen through the map
PROG = [0xA9, 0x48, 0x20, 0xD2, 0xFF, 0xA9, 0x5A, 0x60]   # 4.2020
NOPS = [0xEA] * 8                                          # 0.2020
SCRIPT = [b"@ 4.2000\r", b"M 11 22 33\r", b". LDA #$01\r", b". BNE $2000\r",
          b"@ 4.2000\r", b"D\r",
          b"@ 3.2000\r", b"M 00\r",                         # refused: ;?range
          b"@ $2000\r",
          b"R ML:E400\r", b"M $2010\r", b"M $2010 66\r", b"M $BFF8\r",
          b"\xcd\r",                                        # M: the map
          b"R ML:E000\r",
          b"B 4.2025\r", b"B $2025\r", b"B\r", b"J 4.2020\r", b"C\r",
          b"D\r", bytes([STOP]), b"main: lda main,x ;y\r"]


@pytest.fixture(scope="module", **NEWEST)
def ran(request, cse_m65_prg):
    d = snapshot_dir(request)
    return typed_run(d, cse_m65_prg, SCRIPT, WORK / d.name,
                     poke=[(BANK4 + 0x10, LENS), (BANK4 + 0x20, PROG), (BANK0 + 0x20, NOPS)],
                     peek=[(BANK4, 0x28), (BANK0, 0x28), (BANK3, 1), (COLOUR, CELLS)])


def test_the_bytes_land_in_bank_4(ran):
    """`m` and `.` at 4.2000, `m` through the map at 4.2010, the BRK
    bytes restored at 4.2025 and 0.2025; bank 0 under the map and bank
    3 not written."""
    bank4, bank0, bank3, _ = ran["got_peek"]
    assert bank4[:len(WANT4)] == WANT4
    assert bank4[0x10:0x14] == [0x66] + LENS[1:]
    assert bank0[0x10] != 0x66
    assert bank4[0x20:0x28] == PROG and bank0[0x20:0x28] == NOPS
    assert bank3 != [0x00]
    assert ran["got_peek"][:3] == ran["want_peek"][:3]


def test_the_screen_and_colour_ram_are_m65emus(ran):
    assert_screens_are_m65emus(ran, SCRIPT)
    got, want = ran["got_peek"][3], ran["want_peek"][3]
    diff = next((k for k in range(CELLS) if got[k] != want[k]), None)
    assert diff is None, f"colour RAM +{diff}: xmega65 {got[diff]}, M65Emu {want[diff]}"
    assert all(c & 0xB0 == 0 for c in got), "an attribute bit other than bold"
