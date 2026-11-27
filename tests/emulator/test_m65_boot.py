"""test_m65_boot.py — the m65 PRG boots, runs and quits in xmega65 (Tier X).

Owner: doc/build_system.md

Contract source: [doc/testing.md § The m65 PRG on M65Emu](../../doc/testing.md#the-m65-prg-on-m65emu)
(*Tier X, boot and quit*), [doc/memory_design.md § Memory Map — m65](../../doc/memory_design.md#memory-map--m65-mega65-mode)
(*The installed machine*), [userland_contract.md § 3 On m65](../../doc/userland_contract.md#on-m65-memory-regions)
(*Zero page*); T10/T11 of TODO § M65 slice 2, P0/P2.

One session per ROM that has an M65Emu snapshot (the snapshot holds the
ROM image, so the ROM is taken from it): xmega65 boots that ROM from
the SD clone and RUNs the debug m65 PRG (`-prg`, `-prgmode 65`).

- At `_main` (the hit with `B = CSE_BP`: under the CSE map, BASIC 65's
  own, that address is BASIC's code until the loader replaces it) the
  machine is the one M65Emu's install_prg() makes from the same ROM,
  which test_loader.py holds to the real loader: the CSE map, `B`, SP,
  CSE's base page, the images in bank 3, BSS cleared, banks 2-3
  writable — and the ROM's parts CSE does not take are the given ROM's.
- On to the prompt, commands typed one key at a time — put into the
  KERNAL's buffer by `ADDKEY` from a driver in bank 0 that returns to
  where main_loop stopped — leave the screens M65Emu's M65Session
  leaves after the same keys (the splash, `?`, `i`, `m`, `r`, `.`, `d`,
  the editor and back, a program printing through `BSOUT` stepped with
  `t` and run on with `c`, 80 x 50 and back), compared as text.
- The program's base-page cells ($0A–$8F, $FB–$FF), patterned before
  the script, are unchanged after it: neither CSE nor the KERNAL wrote
  them.
- `Q` and `y` end in BASIC 65 at READY, banks 2-3 the ROM's again
  (`hyppo_reset`: M65Emu raises on it, so Tier X alone).

Not collected by a plain `pytest` (testpaths); run it by path:

    pytest tests/emulator
"""

import pathlib
import shutil
import sys
import time

import pytest

from emu_base import decode_screen_codes
from m65emu import M65Emu
from m65emu.harness import BANK_CSE, CSE_BP, CSE_MAP, STACK_TOP, flat, load_snapshot
from xmega65 import CHIP_ROM, PER_ROM, XMega65, missing, snapshot_dir

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "integration"))
from test_m65_repl import M65Session                            # noqa: E402
WORK = ROOT / "build" / "m65_boot"
RESERVE = flat(BANK_CSE, 0xC000)       # 3.C000-3.CFFF, CSE's unused reserve
# The ROM's parts CSE does not take (memory_design.md § Memory Map —
# m65): CBDOS, the interface ROM, the monitor, character set B and the
# KERNAL.  The loader overwrites CSE's own regions of banks 2-3.
ROM_KEPT = ((0x20000, 0x24000), (0x2C000, 0x2D000), (0x30000, 0x32000),
            (0x3D000, 0x40000))

_MISSING = missing()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))

STOP, ESC = 0x03, 0x1B
USER = [(0x0A, 0x8F), (0xFB, 0xFF)]                 # the program's base-page cells
PATTERN = [(lo, [(k * 37 + 0x5B) & 0xFF for k in range(lo, hi + 1)]) for lo, hi in USER]
PROGRAM = (0x3000, [0xA9, 0x48, 0x20, 0xD2, 0xFF, 0x60])   # LDA #$48 · JSR BSOUT · RTS
SCRIPT = [b"? 1+2\r", b"I\r", b"M\r", b"R\r", b". LDA #1\r", b"@ $2000\r",
          b"D\r", bytes([STOP]) + b"NOP\r" + bytes([STOP]),
          b"@ $3000\r", b"T\r", b"T\r", b"T\r",     # the preview, LDA, over the JSR
          b"C\r",                                    # on through its RTS
          bytes([ESC]) + b"5" + b"? 3\r", bytes([ESC]) + b"8"]
QUIT = bytes([0xD1, 0x0D]) + b"Y"     # `Q` is shifted: PETSCII $D1


def screen_text(read, width, height, bank):
    raw = read(flat(bank, 0x0800), width * height)
    return [decode_screen_codes(raw[r * width:(r + 1) * width]) for r in range(height)]


def geometry_of(read, sym):
    """The REPL's screen: width, height and bank, read from CSE's cells."""
    cell = lambda n: read(flat(BANK_CSE, sym(n)), 1)[0]          # BSS
    width = read(CSE_BP << 8 | sym("scr_width"), 1)[0]
    return width, cell("scr_height"), cell("scr_bank")


def typed_run(snap_dir, cse_m65_prg, script, work, peek=(), finish=None, poke=(),
              at_main=None):
    """Type `script` (key groups) into M65Emu's M65Session and into
    xmega65 on the snapshot's ROM, one key at a time — put into the
    KERNAL's buffer by ADDKEY, run until main_loop polls again.

    Returns the screens, M65Emu's (`want`) and xmega65's (`got`): the
    splash, then one after each group; the bytes at each linear
    (addr, n) of `peek` after the last group (`want_peek`, `got_peek`);
    xmega65's registers at main_loop_top (`cold`); and what
    `at_main(xm, hit)` (at `_main`) and `finish(xm, sym, snap)` (at the
    end) return, run in xmega65.  Each linear (addr, bytes) of `poke`
    is written into both machines at the first idle main_loop, before
    the script."""
    snap = load_snapshot(snap_dir)
    prg, map_path = cse_m65_prg
    ref = M65Session((prg, map_path), snap)
    s = ref.e.sym
    for a, data in poke:
        ref.poke(a, data)
    want = [ref.rows()]
    for keys in script:
        ref.keys(keys)
        want.append(ref.rows())
    want_peek = [list(ref.peek(a, n)) for a, n in peek]

    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    rom = work / "rom.bin"
    rom.write_bytes(snap["chip"][CHIP_ROM])
    try:
        with XMega65(work / "run", rom=rom, prg=prg) as xm:
            hit = xm.run_to_page(s("_main"), CSE_BP)
            start = at_main(xm, hit) if at_main else {}
            cold = xm.run_to(s("main_loop_top"), at_hit=True)
            xm.run_to(s("main_loop"))
            for a, data in poke:
                xm.write(a, bytes(data))
            got = [screen_text(xm.read, *geometry_of(xm.read, s))]
            for keys in script:
                for k in keys:
                    xm.type_key(k, s("main_loop"), idle=[CSE_BP << 8 | s("io_key")])
                got.append(screen_text(xm.read, *geometry_of(xm.read, s)))
            got_peek = [list(xm.read(a, n)) for a, n in peek]
            end = finish(xm, s, snap) if finish else {}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dict(want=want, got=got, want_peek=want_peek, got_peek=got_peek,
                cold=cold, **start, **end)


def assert_screens_are_m65emus(run, script):
    """Every screen of a typed_run equal, the first that is not named."""
    names = ["splash"] + [repr(k.decode("latin-1")) for k in script]
    assert len(run["got"]) == len(run["want"]) == len(names)
    for name, got, want in zip(names, run["got"], run["want"]):
        assert got == want, f"the screen after {name}"


def _quit(xm, sym, snap):
    """`Q` and `y`: BASIC 65 at READY, banks 2-3 the ROM's again."""
    xm.addkeys([QUIT[0]])
    xm.run_to(sym("main_loop"))
    xm.addkeys(QUIT[1:])        # RETURN, then y for the query's io_getc
    xm.cmd("b 0")               # the breakpoint off main_loop (PC never 0)
    xm.cmd("t0")                # run on
    # BASIC 65's map is CSE's, so wait_for_basic cannot tell them
    # apart: wait for READY on the screen instead
    deadline = time.time() + 60
    while True:
        ready = decode_screen_codes(xm.read(0x0800, 80 * 25))
        if "ready." in ready or time.time() > deadline:
            break
        time.sleep(0.5)
    xm.cmd("t1")                # read in trace mode: in t0 the monitor answers once a frame
    return dict(ready=ready, banks_ok=xm.read(0x20000, 0x20000) == snap["chip"][CHIP_ROM])


@pytest.fixture(scope="module", **PER_ROM)
def typed(request, cse_m65_prg):
    """One xmega65 session on one ROM: the machine at _main against
    M65Emu's install_prg(), the screens after each step of SCRIPT in
    xmega65 and in M65Emu, the base page after it, BASIC 65 after QUIT."""
    d = snapshot_dir(request)
    snap = load_snapshot(d)
    prg, map_path = cse_m65_prg
    ref = M65Emu(snap)
    ref.install_prg(prg, map_path)
    s = ref.sym
    regions = {
        "CSE's page 0.1F00": (CSE_BP << 8, 0x100),
        "CODE + RODATA": (flat(BANK_CSE, s("__CODE_RUN__")),
                          s("__CODE_SIZE__") + s("__RODATA_SIZE__")),
        "KDATA + BSS": (flat(BANK_CSE, s("__KDATA_RUN__")),
                        s("__KDATA_SIZE__") + s("__BSS_SIZE__")),
    }

    def at_main(xm, hit):
        installed = {name: xm.read(lo, n) for name, (lo, n) in regions.items()}
        old = xm.read(RESERVE, 1)[0]
        xm.write(RESERVE, [old ^ 0xFF])
        writable = xm.read(RESERVE, 1)[0] == old ^ 0xFF
        xm.write(RESERVE, [old])
        kept = [xm.read(lo, hi - lo) for lo, hi in ROM_KEPT]
        return dict(main=hit, installed=installed, writable=writable,
                    rom_ok=kept == [snap["chip"][lo:hi] for lo, hi in ROM_KEPT])

    run = typed_run(d, cse_m65_prg, SCRIPT, WORK / d.name, poke=PATTERN + [PROGRAM],
                    peek=[(a, len(data)) for a, data in PATTERN],
                    at_main=at_main, finish=_quit)
    run["install_prg"] = {name: bytes(ref.memory.read_flat(a) for a in range(lo, lo + n))
                          for name, (lo, n) in regions.items()}
    return run


def test_the_rom_booted_is_the_one_given(typed):
    """Where CSE leaves it: CBDOS, the interface ROM, the monitor, the
    character set and the KERNAL are the given ROM's."""
    assert typed["rom_ok"]


def test_main_is_entered_under_the_cse_map_with_cses_base_page(typed):
    hit = typed["main"]
    assert (hit["mapl"], hit["maph"]) == CSE_MAP
    assert hit["b"] == CSE_BP
    assert hit["sp"] == 0x0100 | STACK_TOP
    assert hit["p"] & 0x04, "interrupts off"


def test_the_installed_machine_is_install_prgs(typed):
    """CSE's base page, CODE + RODATA, KDATA + BSS byte for byte, and
    banks 2-3 writable."""
    for region, want in typed["install_prg"].items():
        got = typed["installed"][region]
        diff = next((k for k in range(len(want)) if got[k] != want[k]), None)
        assert diff is None, (f"{region} +${diff:04X}: xmega65 ${got[diff]:02X}, "
                              f"M65Emu ${want[diff]:02X}")
    assert typed["writable"], "banks 2-3 writable"


def test_the_screen_is_m65emus(typed):
    """The cold start reaches the prompt under the CSE map, and every
    screen after it is M65Emu's."""
    assert (typed["cold"]["mapl"], typed["cold"]["maph"]) == CSE_MAP
    assert typed["got"][0][24] == "2000:"
    assert_screens_are_m65emus(typed, SCRIPT)


def test_xmega65_keeps_the_programs_base_page(typed):
    assert typed["got_peek"] == [data for _, data in PATTERN]


def test_q_ends_in_basic_65_with_banks_2_3_reloaded(typed):
    assert "ready." in typed["ready"]
    assert typed["banks_ok"]
