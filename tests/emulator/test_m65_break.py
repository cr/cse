"""test_m65_break.py — a break in user code on the m65 PRG in xmega65 (Tier X).

Owner: doc/modules/debugger.md

Contract source: [doc/testing.md § The m65 PRG on M65Emu](../../doc/testing.md#the-m65-prg-on-m65emu)
(*Tier X, a break in user code*); T10 of TODO § M65 slice 2, P1.

On the newest ROM (CSE's handler and the Hypervisor's
`hyppo_get_mapping`, neither the ROM's), xmega65 RUNs the debug m65
PRG and stops at `_main` (as test_m65_boot.py does).  A driver planted
in bank 0 (visible in the CSE map) then does what `_main` and
`main_loop` would — setup_interrupts, dbg_init, the globals — and
enters user code through run_user; resumes go through
restore_userland_state.  Each break stops at hygiene_after_userland,
the first P2 body on the way back.

- A user BRK with every register set: the snapshot, the bank state,
  the map and B at the stop equal M65Emu's for the same run.
- A program that maps its own window, banks the I/O out and changes
  $D030, then breaks: resumed, it reads back what it set.
- The machine state M65Emu does not model (userland_contract.md § 2
  On m65; a second boot, `machine`): each program breaks and CSE runs
  on to `main_loop_top` — a program in VIC bank 1 (`$DD00`) leaves
  CSE's character pointer CSE's; one whose IRQ handler sits in its
  region (`$3100`, CSE's code under the CSE map) keeps its session — the
  handler stands still at the prompt, `c` ends the program; one in the
  VIC-III or VIC-II personality (`$D02F`) reaches the prompt (it hung
  in the KERNAL) with its map in `um_map` (the stub's knock comes
  before the Hypervisor trap).

Not collected by a plain `pytest` (testpaths); run it by path:

    pytest tests/emulator
"""

import pathlib
import shutil
import sys
import time

import pytest

from m65emu import M65Emu
from m65emu.harness import BANK_CSE, CSE_BP, CSE_MAP, flat, load_snapshot
from xmega65 import CHIP_ROM, DRIVER, NEWEST, XMega65, missing, snapshot_dir

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "integration"))
import test_m65_debugger as T                                   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORK = ROOT / "build" / "m65_break"
WINDOW = 0x44000                 # what the program maps at $4000

_MISSING = missing()
pytestmark = pytest.mark.skipif(_MISSING is not None, reason=str(_MISSING))

# The user BRK: every register non-zero (as test_m65_debugger's T8).
BRK_PROGRAM = [0xA9, 0x16, 0x5B, 0xA3, 0x44, 0xA0, 0x33,
               0xA2, 0x22, 0xA9, 0x11, 0x00, 0x00]
# The bank state: map block 2 to 4.4000, I/O out, $D030 = 0, BRK; then
# store the port, $D030 and $4000 at $1700 and return (test_m65_debugger's).
BANKED = T.BANKINGS["all three"]


def _flat_of(ref, name):
    """A CSE cell's flat address: the base page in 0.1F00, the rest in
    bank 3 behind the CSE map's windows."""
    v = ref.sym(name)
    return CSE_BP << 8 | v if v < 0x100 else flat(BANK_CSE, v)


def _abs(op, addr):
    return [op, addr & 0xFF, addr >> 8]


def _start_driver(ref, entry):
    """setup_interrupts, dbg_init, the globals, brk_pc = entry,
    run_user with A = MODE_JUMP (B = CSE_BP and the CSE map, as at _main)."""
    s, c = ref.sym, ref.cell
    code = _abs(0x20, s("setup_interrupts")) + _abs(0x20, s("dbg_init"))
    code += [0xA9, T.ST_REPL] + _abs(0x8D, c("state"))
    code += [0xA9, 0x00] + _abs(0x8D, c("run_user_pending"))
    for name in ("brk_pc", "cur_addr"):
        code += [0xA9, entry & 0xFF] + _abs(0x8D, c(name))
        code += [0xA9, entry >> 8] + _abs(0x8D, c(name) + 1)
    return code + [0xA9, T.MODE_JUMP] + _abs(0x4C, s("run_user"))


def _resume_driver(ref):
    """`c`: SP back at the user's, then restore_userland_state."""
    return _abs(0xAE, ref.cell("reg_sp")) + [0x9A] + \
        _abs(0x4C, ref.sym("restore_userland_state"))


SNAPSHOT_CELLS = ("reg_a", "reg_x", "reg_y", "reg_z", "reg_b", "reg_p",
                  "reg_sp", "brk_pc", "dbg_reason")


def _snapshot(read, ref):
    out = {n: read(_flat_of(ref, n), 1)[0] for n in SNAPSHOT_CELLS}
    out["brk_pc"] |= read(_flat_of(ref, "brk_pc") + 1, 1)[0] << 8
    out["bank state"] = list(read(_flat_of(ref, "um_map"), 9))
    return out


@pytest.fixture(scope="module", **NEWEST)
def runs(request, cse_m65_prg):
    """xmega65's two runs, and M65Emu's for the first."""
    d = snapshot_dir(request)
    snap = load_snapshot(d)
    prg, map_path = cse_m65_prg
    ref = M65Emu(snap)
    ref.install_prg(prg, map_path)
    s = ref.sym
    stop = s("hygiene_after_userland")

    # M65Emu: the user BRK
    T.ready(ref)
    T.user_code(ref, BRK_PROGRAM)
    T.run_user(ref, T.USER)
    want = _snapshot(lambda a, n: bytes(ref.memory.read_flat(a + k) for k in range(n)), ref)
    want["map"], want["b"] = (ref.cpu.mapl, ref.cpu.maph), ref.b

    work = WORK / d.name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    rom = work / "rom.bin"
    rom.write_bytes(snap["chip"][CHIP_ROM])
    try:
        with XMega65(work / "run", rom=rom, prg=prg) as xm:
            xm.run_to_page(s("_main"), CSE_BP)

            def to_stop():
                return xm.run_to_page(stop, CSE_BP)

            # 1. the user BRK
            xm.write(T.USER, BRK_PROGRAM)
            xm.write(DRIVER, _start_driver(ref, T.USER))
            xm.cmd(f"g {DRIVER:x}")
            hit1 = to_stop()
            got = _snapshot(xm.read, ref)
            got["map"], got["b"] = (hit1["mapl"], hit1["maph"]), hit1["b"]

            # 2. the bank state round trip
            prog = T.program(**BANKED)
            xm.write(T.CODE, prog)
            xm.write(WINDOW, [0xC7])
            xm.write(0x1700, [0] * 4)
            xm.write(DRIVER, _start_driver(ref, T.CODE))
            xm.cmd(f"g {DRIVER:x}")
            to_stop()
            reason_break = xm.read(_flat_of(ref, "dbg_reason"), 1)[0]
            pc = xm.read(_flat_of(ref, "brk_pc"), 2)
            pc = (pc[0] | pc[1] << 8) + 2                 # past BRK + signature
            xm.write(_flat_of(ref, "brk_pc"), [pc & 0xFF, pc >> 8])
            xm.write(DRIVER, _resume_driver(ref))
            xm.cmd(f"g {DRIVER:x}")
            to_stop()
            reason_end = xm.read(_flat_of(ref, "dbg_reason"), 1)[0]
            readback = list(xm.read(0x1700, 4))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return dict(want=want, got=got, reason_break=reason_break,
                reason_end=reason_end, readback=readback)


def test_a_user_brk_stops_with_the_snapshot_m65emu_has(runs):
    got, want = runs["got"], runs["want"]
    assert got["map"] == CSE_MAP and got["b"] == CSE_BP
    assert got == want


def test_a_programs_bank_state_survives_a_break_and_a_resume(runs):
    assert runs["reason_break"] == T.DBG_BRK
    assert runs["reason_end"] == T.DBG_RTS
    assert runs["readback"] == [0xFF, BANKED["port"], BANKED["d030"], 0xC7]


# ── the machine state M65Emu does not model (Phase S) ──────────────

IO = 0xFFD3000                   # the I/O as xmega65's monitor reads it
# VIC bank 1 ($DD00 bits 1-0 = %10), then BRK
VIC_BANK_1 = [0xAD, 0x00, 0xDD, 0x29, 0xFC, 0x09, 0x02, 0x8D, 0x00, 0xDD,
              0x00, 0x42, 0x60]
# IIRQ -> a counting handler at $3100 (INC $1700, then the KERNAL's),
# interrupts on, BRK
IRQ_HANDLER = 0x3100
IRQ_PROGRAM = [0x78, 0xAD, 0x14, 0x03, 0x8D, 0x04, 0x31,
               0xAD, 0x15, 0x03, 0x8D, 0x05, 0x31,
               0xA9, 0x00, 0x8D, 0x14, 0x03, 0xA9, 0x31, 0x8D, 0x15, 0x03,
               0x58, 0x00, 0x42, 0x60]
IRQ_CODE = [0xEE, 0x00, 0x17, 0x4C, 0x00, 0x00]
# um_map := $EE (0.1F00-1F05, which the user map shows), then the
# VIC-III personality ($D02F = 0, $A5, $96) or the VIC-II's ($D02F = 0),
# then BRK
UM_FILL = T.UM_FILL
VIC_III = UM_FILL + [0xA9, 0x00, 0x8D, 0x2F, 0xD0, 0xA9, 0xA5, 0x8D, 0x2F, 0xD0,
                     0xA9, 0x96, 0x8D, 0x2F, 0xD0, 0x00, 0x42, 0x60]
VIC_II = UM_FILL + [0xA9, 0x00, 0x8D, 0x2F, 0xD0, 0x00, 0x42, 0x60]


@pytest.fixture(scope="module", **NEWEST)
def machine(request, cse_m65_prg):
    """One xmega65 boot; each program is started as `j` starts it and
    run on to main_loop_top (a hang there is a TimeoutError)."""
    d = snapshot_dir(request)
    snap = load_snapshot(d)
    prg, map_path = cse_m65_prg
    ref = M65Emu(snap)
    ref.install_prg(prg, map_path)
    s = ref.sym
    work = WORK / (d.name + "-machine")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    rom = work / "rom.bin"
    rom.write_bytes(snap["chip"][CHIP_ROM])
    out = {}
    try:
        with XMega65(work / "run", rom=rom, prg=prg) as xm:
            xm.run_to_page(s("_main"), CSE_BP)          # CSE's own start first:
            xm.run_to_page(s("main_loop_top"), CSE_BP)  #   the REPL draws after
            xm.run_to(s("main_loop"))                   #   each break

            def run(code, timeout=10):
                xm.write(T.CODE, code)
                xm.write(DRIVER, _start_driver(ref, T.CODE))
                xm.cmd(f"g {DRIVER:x}")
                for _ in range(20):
                    hit = xm.run_to(s("main_loop_top"), timeout=timeout, at_hit=True)
                    if hit["b"] == CSE_BP:
                        return hit
                raise TimeoutError("main_loop_top")

            # S4: VIC bank 1
            run(VIC_BANK_1)
            out["vic bank 1"] = list(xm.read(IO + 0x68, 3))
            dd00 = xm.read(IO + 0xD00, 1)[0]
            xm.write(IO + 0xD00, [dd00 | 0x03])

            # S6: an IRQ handler in the program region
            xm.write(IRQ_HANDLER, IRQ_CODE)
            xm.write(0x1700, [0])
            run(IRQ_PROGRAM)
            counter = xm.read(0x1700, 1)[0]
            xm.cmd("b 0")                                # no breakpoint (PC never 0)
            xm.cmd("t0")                                 # 1.5 s at the prompt
            time.sleep(1.5)
            xm.cmd("t1")
            out["irq"] = dict(
                vector=list(xm.read(0x0314, 2)),
                still=xm.read(0x1700, 1)[0] == counter,
                reason=xm.read(_flat_of(ref, "dbg_reason"), 1)[0])
            pc = xm.read(_flat_of(ref, "brk_pc"), 2)
            pc = (pc[0] | pc[1] << 8) + 2
            xm.write(_flat_of(ref, "brk_pc"), [pc & 0xFF, pc >> 8])
            xm.write(DRIVER, _resume_driver(ref))
            xm.cmd(f"g {DRIVER:x}")
            xm.run_to_page(s("main_loop_top"), CSE_BP)
            out["irq"]["end"] = xm.read(_flat_of(ref, "dbg_reason"), 1)[0]

            # S5 and the knock before the trap, last (a hang ends the
            # session): the VIC-III personality, then the VIC-II's
            for name, code in (("vic-iii", VIC_III), ("vic-ii", VIC_II)):
                try:
                    run(code, timeout=8)
                except TimeoutError:
                    out[name] = None
                    break
                out[name] = list(xm.read(_flat_of(ref, "um_map"), 6))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def test_a_program_in_vic_bank_1_leaves_cses_charset(machine):
    """screen.md § vic_reset: the character pointer is written, not
    re-derived from $DD00 (bank 1 would put it at $5800)."""
    assert machine["vic bank 1"] == [0x00, 0x18, 0x00]


def test_a_programs_irq_handler_stands_still_at_the_prompt(machine):
    """userland_contract.md § 5.4: while CSE has the machine IIRQ is the
    KERNAL's; a handler at $3100 ran CSE's bytes there and the session
    was lost within seconds (recorded)."""
    irq = machine["irq"]
    assert irq["vector"] != [IRQ_HANDLER & 0xFF, IRQ_HANDLER >> 8]
    assert irq["still"]
    assert irq["reason"] == T.DBG_BRK
    assert irq["end"] == T.DBG_RTS


@pytest.mark.parametrize("name", ["vic-iii", "vic-ii"])
def test_a_program_in_the_vic_ii_personality_breaks_to_the_prompt(machine, name):
    """mem.md § stub_brk / stub_nmi: the stub knocks the I/O back to the
    VIC-IV personality, then asks the Hypervisor for the map: the break
    reaches the prompt (it hung in the KERNAL without the knock) and
    um_map is the program's (the trap is the MEGA65 personality's: the
    $EE fill stayed when the trap came first)."""
    a, x, y, z = T.MAP_USER
    assert machine[name] == [x, a, z, y, 0, 0]
