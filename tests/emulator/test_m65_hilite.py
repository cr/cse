"""
test_m65_hilite.py — syntax highlighting in xmega65 (Tier X)

Owner: doc/modules/hilite.md

Contract source: hilite.md and cse_io.md § Colour on m65.  The same keys
typed into xmega65 and into M65Emu — `d` in the REPL, then a source
line in the editor — leave the same colour RAM, cell for cell: the
colour stores through `_io_col` (a 32-bit pointer to $FF80000) and the
colour-RAM DMA jobs land in xmega65's colour RAM as M65Emu models them.
The accents 18, 20 and 24 are colours 16–31: the bold attribute (bit
6) on colours 2, 4 and 8 (screen.md § The highlighting
palette); no other attribute bit is ever set.
"""

import pathlib
import sys

import pytest

from xmega65 import PER_ROM, missing, snapshot_dir

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "integration"))
from test_m65_repl import M65Session                            # noqa: E402
from test_m65_boot import typed_run                             # noqa: E402
from m65emu.harness import load_snapshot                        # noqa: E402

WORK = ROOT / "build" / "m65_hilite"
COLOUR = 0xFF80000
STOP = 0x03
SCRIPT = [b"d\r", bytes([STOP]), b"main: lda main,x ;y\r"]

_MISSING = missing()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))


@pytest.fixture(scope="module", **PER_ROM)
def coloured(request, cse_m65_prg):
    d = snapshot_dir(request)
    ref = M65Session(cse_m65_prg, load_snapshot(d))
    for keys in SCRIPT:
        ref.keys(keys)
    n = ref.width * ref.height
    want = bytes(ref.e.memory.read_flat(COLOUR + k) for k in range(n))

    def finish(xm, sym, snap):
        return {"colour": xm.read(COLOUR, n)}

    run = typed_run(d, cse_m65_prg, SCRIPT, WORK / d.name, finish=finish,
                    reference=False)
    return want, run["colour"]


def test_the_colour_ram_is_m65emus(coloured):
    want, got = coloured
    assert got == want


def test_the_accents_are_bold_and_no_other_attribute_is_set(coloured):
    want, got = coloured
    assert {0x48, 14, 12} <= set(got)          # mnemonic, symbol, comment (CONCRETE)
    assert all(c & 0xB0 == 0 for c in got)
