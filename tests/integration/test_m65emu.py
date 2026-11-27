"""test_m65emu.py — M65Emu on the real MEGA65 KERNAL (Tier I).

Owner: doc/build_system.md

Contract source: [doc/testing.md § M65Emu](../../doc/testing.md#m65emu--the-m65-integration-harness).

The silent-failure guards (testing.md § What earns a test, K5) for the
harness every m65 test runs on, on the post-boot snapshots
dev/capture_m65_state.py records in xmega65 (build/m65_state/<ROM
version>/, never committed); skipped, with the command that makes one,
when there is none.  The snapshot's reference runs are replayed in the
order they were recorded and must leave the registers and memory
xmega65 left: "chrout" (one character) on every ROM — the boot, disk
and mode tests run on both, so M65Emu must be faithful to both — and
"scroll" (30 RETURNs: the KERNAL scrolls by DMA) on the newest, through
modelled I/O only (unmodelled I/O would silently do nothing).  A jiffy
tick runs the IRQ handler's frame work (the STOP scan into $91) and is
acknowledged; press_restore() enters the KERNAL's NMI handler, which
reads $DD0D; MAP holds an NMI until EOM (the premise of the debugger's
NMI-anywhere sweep: platform_layer.md § User transitions).
"""

import pytest

from m65emu import M65Emu

REGS = ("pc", "a", "x", "y", "z", "b", "sp", "p", "mapl", "maph")


def _emu(snapshot):
    emu = M65Emu(snapshot)
    emu.reference = snapshot["reference"]["runs"]
    return emu


@pytest.fixture
def emu(m65_snapshot):
    return _emu(m65_snapshot)


def replay(emu, run):
    """Run a reference run's code as it was planted; the step count."""
    emu.memory.load(run["at"], bytes.fromhex(run["code"]))
    return emu.run_until(run["end"], start_at=run["at"], max_cycles=1_000_000)


def replay_up_to(emu, name):
    for run in emu.reference:
        if run["name"] == name:
            return run
        replay(emu, run)
    raise KeyError(name)


def check_run(emu, name):
    """Replay `name` after the runs before it; it leaves what xmega65 left."""
    run = replay_up_to(emu, name)
    chip = bytearray(emu.memory.chip[:0x20000])
    colour = bytes(emu.memory.read_flat(0xFF80000 + a) for a in range(0x8000))
    emu.memory.io_log.clear()
    steps = replay(emu, run)
    if run["steps"] is not None:
        assert steps == run["steps"]
    assert {r: getattr(emu.cpu, r) for r in REGS} == run["after"]
    code_end = run["at"] + len(bytes.fromhex(run["code"]))
    for a, v in run["chip_changes"].items():
        chip[int(a, 16)] = v
    got = emu.memory.chip[:0x20000]
    diff = {f"{a:05X}": (got[a], chip[a]) for a in range(0x20000)
            if got[a] != chip[a] and not run["at"] <= a < code_end}
    assert not diff, diff
    want_colour = bytearray(colour)
    for a, v in run["colour_changes"].items():
        want_colour[int(a, 16)] = v
    got_colour = bytes(emu.memory.read_flat(0xFF80000 + a) for a in range(0x8000))
    assert got_colour == want_colour


def test_chrout_matches_xmega65(m65_snapshot_each):
    check_run(_emu(m65_snapshot_each), "chrout")


def test_scroll_matches_xmega65_through_modelled_io(emu):
    check_run(emu, "scroll")
    assert all(k.startswith("R $D06") for k in emu.memory.io_log), \
        dict(emu.memory.io_log)


LOOP = 0x1800


def idle(emu, *, cli):
    """Park the CPU in a `JMP self` loop at LOOP, interrupts on or off."""
    emu.memory.load(LOOP, bytes([0x4C, LOOP & 0xFF, LOOP >> 8]))
    emu.pc = LOOP
    if cli:
        emu.cpu.p &= ~emu.cpu.INTERRUPT
    else:
        emu.cpu.p |= emu.cpu.INTERRUPT


def test_jiffy_tick_runs_the_kernals_frame_work(emu):
    idle(emu, cli=True)
    emu.memory[0x91] = 0x00
    handler = emu.read_word(0x0314)
    emu.enable_jiffy_clock(interval=2000)
    hits = emu.run_steps(5000, watch={handler})
    assert len(hits) == 2
    assert emu.memory[0x91] == 0xFF                  # STOP scanned: up
    assert emu.memory[0xD019] & 0x0F == 0            # acknowledged


def test_restore_enters_the_kernals_nmi_handler(emu):
    idle(emu, cli=False)
    handler = emu.read_word(0xFFFA)
    emu.press_restore()
    hits = [pc for pc, _ in emu.run_steps(200, watch={handler, LOOP})]
    assert hits[:2] == [LOOP, handler]
    assert emu.pc == LOOP                            # back in the loop
    assert emu.memory[0xDD0D] == 0                   # the handler read it


NMI_TARGET = 0x1E40                      # a JMP-self loop the test points INMI at


def park_inmi(emu):
    emu.memory.load(NMI_TARGET, bytes([0x4C, NMI_TARGET & 0xFF, NMI_TARGET >> 8]))
    emu.write_word(0x0318, NMI_TARGET)


def test_map_holds_an_nmi_until_eom(emu):
    """An NMI due right after MAP is taken only once EOM has run: the
    stacked PC is the instruction after EOM (book 14-23, K-7/8)."""
    code = 0x1E00
    cpu = emu.cpu
    body = [0x5C, 0xE8, 0xE8, 0xEA]                   # MAP · INX · INX · EOM
    park = code + len(body)
    emu.memory.load(code, bytes(body + [0x4C, park & 0xFF, park >> 8]))
    park_inmi(emu)
    cpu.p |= cpu.INTERRUPT
    cpu.a, cpu.x = cpu.mapl & 0xFF, cpu.mapl >> 8      # MAP onto the same map
    cpu.y, cpu.z = cpu.maph & 0xFF, cpu.maph >> 8
    emu.pc = code
    emu.schedule_nmi(1)
    emu.run_steps(300)
    assert emu.pc == NMI_TARGET
    sp = emu.cpu.sp                                  # the CPU's PCL PCH above A X Y Z B P
    assert [emu.memory[0x100 | (sp + k) & 0xFF] for k in (7, 8)] == [park & 0xFF, park >> 8]
