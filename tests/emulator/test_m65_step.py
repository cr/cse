"""test_m65_step.py — the 45GS02 step in xmega65 (Tier X).

Owner: doc/modules/debugger.md

Contract source: [debugger.md § Next-PC](../../doc/modules/debugger.md#next-pc)
(*On m65*); T9 of TODO § M65 slice 2, P4.

On the newest ROM (the step is the CPU's, not the ROM's): a program
and its data are poked into xmega65 and M65Emu's M65Session alike and
stepped with `t` from a cold preview, typed as test_m65_boot.py types
keys (one at a time through `ADDKEY`, compared as screen text): a Q
instruction, a far one, a 16-bit `BRA`, and `JMP ($30FF)`, whose
vector's high byte is at $3100 on the 45GS02 (no page wrap) — $3000
would send it to $4200, where a BRK waits.  Each step stops where
M65Emu's stops, with the same registers: the real CPU's lengths,
targets and wrap answer.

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

WORK = ROOT / "build" / "m65_step"
_MISSING = missing()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))

POKE = [(0x30FF, [0x00, 0x34, 0x00, 0x00, 0x00]),   # $3100: the vector's high byte, Q's bytes
        (0x0012, [0x00, 0x31, 0x00, 0x00]),         # ($12): $00003100
        (0x4200, [0x00]),                           # the wrap's target: a BRK
        (0x3000, [0x42, 0x42, 0xB2, 0x12,           # LDQ ($12),Z
                  0xEA, 0xB2, 0x12,                 # $3004: LDA [$12],Z
                  0x83, 0xF7, 0x01]),               # $3007: BRA $3200
        (0x3200, [0x6C, 0xFF, 0x30]),               # JMP ($30FF)
        (0x3400, [0x1B, 0x60])]                     # INZ · RTS
# the preview, then $3004 $3007 $3200 $3400 $3401, rts
SCRIPT = [b"@ $3000\r"] + [b"T\r"] * 7
NO_WRAP = 6                                         # the screen after JMP ($30FF)


@pytest.fixture(scope="module", **NEWEST)
def stepped(request, cse_m65_prg):
    """The screens after each step of SCRIPT in xmega65 and in M65Emu."""
    d = snapshot_dir(request)
    return typed_run(d, cse_m65_prg, SCRIPT, WORK / d.name, poke=POKE)


def test_the_screen_is_m65emus(stepped):
    """Every step's screen equal; the reference itself stops at $3400,
    so a shared wrong answer (the wrap, $4200) cannot pass."""
    assert any(r.rstrip() == "; brk at $3400" for r in stepped["want"][NO_WRAP])
    assert_screens_are_m65emus(stepped, SCRIPT)
