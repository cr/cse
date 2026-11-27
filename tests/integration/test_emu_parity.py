"""test_emu_parity.py — what C64Emu and M65Emu share, tested on both.

Owner: doc/build_system.md

Contract source: [doc/testing.md § M65Emu, Interface](../../doc/testing.md#m65emu--the-m65-integration-harness).

Tier I.  The silent-failure guards (testing.md § What earns a test, K5)
the interrupt-driven tests rely on, each on a blank C64Emu (the C64
KERNAL, the synthesised state) and a blank M65Emu (no ROM, no
snapshot): a scheduled NMI fires (whatever I), an IRQ waits for CLI,
the jiffy tick keeps its interval, STOP sits at row 7 / column 7 of
the matrix (the irq-off break-in reads it there), RESTORE raises an NMI
and latches CIA2's ICR.  The same `$01` value banks the RAM vectors in
on both.  The MEGA65 KERNAL's side (the tick's frame work, RESTORE,
MAP) is in test_m65emu.py.
"""

import pytest

from c64emu import C64Emu
from m65emu import M65Emu

USER_CODE = 0x3000
IRQ_HANDLER = 0x3100
NMI_HANDLER = 0x3200
DONE = 0xDFE0                  # run_until stops before fetching here
IRQ_COUNT, NMI_COUNT = 0x2000, 0x2001
RAM_VECTORS = 0x34             # $01: KERNAL out on both, RAM at $E000-$FFFF


@pytest.fixture(params=["c64", "m65"])
def emu(request):
    return {"c64": C64Emu, "m65": M65Emu}[request.param]()


def poke(emu, addr, data):
    for k, v in enumerate(data):
        emu.memory[addr + k] = v


def install(emu):
    """A `JMP self` user loop, IRQ and NMI handlers that count and
    jump to DONE, their vectors in RAM, and the KERNAL banked out."""
    poke(emu, USER_CODE, [0x4C, USER_CODE & 0xFF, USER_CODE >> 8])
    for handler, count in ((IRQ_HANDLER, IRQ_COUNT), (NMI_HANDLER, NMI_COUNT)):
        poke(emu, handler, [0xEE, count & 0xFF, count >> 8,        # INC count
                            0x4C, DONE & 0xFF, DONE >> 8])         # JMP DONE
    emu.memory[0x01] = RAM_VECTORS
    emu.write_word(0xFFFE, IRQ_HANDLER)
    emu.write_word(0xFFFA, NMI_HANDLER)
    emu.memory[IRQ_COUNT] = emu.memory[NMI_COUNT] = 0
    emu.pc = USER_CODE


def install_ticker(emu):
    """The user loop and an IRQ handler that counts and returns (RTI)."""
    install(emu)
    poke(emu, IRQ_HANDLER, [0xEE, IRQ_COUNT & 0xFF, IRQ_COUNT >> 8, 0x40])


def irq_on(emu, on=True):
    if on:
        emu.cpu.p &= ~emu.cpu.INTERRUPT
    else:
        emu.cpu.p |= emu.cpu.INTERRUPT


# ── scheduled interrupts ──────────────────────────────────────────

def test_nmi_fires_when_due_whatever_i(emu):
    install(emu)
    irq_on(emu, False)
    emu.schedule_nmi(10)
    assert emu.run_until(DONE, max_cycles=1000) >= 10
    assert (emu.memory[NMI_COUNT], emu.memory[IRQ_COUNT]) == (1, 0)


def test_irq_waits_while_i_is_set_then_fires_after_cli(emu):
    install(emu)
    poke(emu, USER_CODE, [0x78, 0x4C, USER_CODE & 0xFF, USER_CODE >> 8])  # SEI; JMP *-1
    emu.schedule_irq(5)
    emu.run_steps(500)
    assert emu.memory[IRQ_COUNT] == 0
    emu.memory[USER_CODE] = 0x58                                 # CLI
    emu.run_until(DONE, max_cycles=1000)
    assert emu.memory[IRQ_COUNT] == 1


# ── the jiffy tick ────────────────────────────────────────────────

def test_jiffy_ticks_once_per_interval(emu):
    install_ticker(emu)
    irq_on(emu)
    emu.enable_jiffy_clock(interval=1000)
    emu.run_steps(5000)
    assert 4 <= emu.memory[IRQ_COUNT] <= 6


# ── the keyboard matrix ───────────────────────────────────────────

def scan(emu, col=None):
    """$DC01 with one column selected (a 0 bit in $DC00), or all."""
    emu.memory[0xDC00] = 0x00 if col is None else ~(1 << col) & 0xFF
    return emu.memory[0xDC01]


def test_stop_is_row_7_column_7(emu):
    emu.press_stop()
    assert scan(emu, 7) == 0x7F
    emu.release_stop()
    assert scan(emu, 7) == 0xFF


# ── RESTORE ───────────────────────────────────────────────────────

def test_restore_raises_an_nmi_and_latches_cia2_icr(emu):
    emu.press_restore()
    assert emu.memory[0xDD0D] & 0x10                             # until read
    assert emu.memory[0xDD0D] == 0
    install(emu)                                                 # (the I/O banked out)
    irq_on(emu, False)
    emu.run_until(DONE, max_cycles=100)
    assert emu.memory[NMI_COUNT] == 1
