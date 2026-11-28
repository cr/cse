"""test_loader.py — loader.s relocates the PRG as the harness assumes.

Owner: doc/modules/loader.md

Contract source: [loader.md § Design](../../doc/modules/loader.md#design).

Every other Tier I test loads the PRG through `EmuBase.load_prg()`,
whose `_relocate_segments()` copies each segment in Python, "as the
loader does".  This test holds the two to each other: it puts the
unrelocated PRG in memory, runs the real `loader_entry` up to the
`jmp _main`, and compares every relocated segment with what
`_relocate_segments()` produces — and checks the BSS is zeroed.  The
loader and `_relocate_segments()` are the same code for both C64
builds: the 6510 build stands for both.
"""

from c64emu import C64Emu


def _segments(emu):
    """(name, run, size) of every segment the loader copies."""
    s = emu.sym
    return [("BORDER+CODE+RODATA", s("__BORDER_RUN__"),
             s("__BORDER_SIZE__") + s("__CODE_SIZE__") + s("__RODATA_SIZE__")),
            ("KDATA", s("__KDATA_RUN__"), s("__KDATA_SIZE__"))]


def test_loader_entry_matches_python_relocation(cse_prg):
    prg_path, map_path = cse_prg

    ref = C64Emu()
    ref.load_prg(prg_path, map_path)                 # Python relocation

    emu = C64Emu()
    load_addr, payload = emu._read_prg(prg_path)
    emu._ram[load_addr:load_addr + len(payload)] = payload
    emu._load_symbols(map_path)                      # symbols only, no copy
    bss, bss_size = emu.sym("__BSS_RUN__"), emu.sym("__BSS_SIZE__")
    emu._ram[bss:bss + bss_size] = [0xA5] * bss_size  # stale RAM
    emu.run_until(emu.sym("_main"), start_at=emu.sym("loader_entry"),
                  max_cycles=2_000_000)

    for name, run, size in _segments(emu):
        assert size > 0
        assert bytes(emu._ram[run:run + size]) == bytes(ref._ram[run:run + size]), \
            f"{name} at ${run:04X} differs from _relocate_segments()"
    assert not any(emu._ram[bss:bss + bss_size]), "BSS not zeroed"
    assert emu.sp == 0xFF


# ── m65: the gate and the install (T8 of TODO § M65 slice 2, P0) ────
# loader.md § Design (m65), memory_design.md § Memory Map — m65 (the
# installed machine), testing.md § The m65 PRG on M65Emu.  On the
# newest ROM's post-boot snapshot, entered with its run premise: the
# loader and its gate are CSE code, the same on every ROM.

from m65emu import M65Emu                                   # noqa: E402
from m65emu.harness import (BANK_CSE, CSE_BP, USER_MAP, flat,  # noqa: E402
                            run_premise)

JUMP_TABLE = flat(BANK_CSE, 0xFF00)      # the KERNAL's $FF00
REFUSAL = "cse needs mega65 rom 920413+ (hyppo 1.2+)"
# what a refused install leaves untouched: CSE's page and its regions of bank 3
UNTOUCHED = {"CSE's page 0.1F00": (CSE_BP << 8, 0x2000),
             "bank 3's CSE regions": (flat(BANK_CSE, 0x2000), flat(BANK_CSE, 0xC000))}


def _at_sys_entry(snapshot, prg_path, map_path):
    """M65Emu at the PRG's SYS entry: the snapshot, the PRG in bank 0
    as LOAD put it, the ROM's run premise; the symbols only."""
    emu = M65Emu(snapshot)
    emu.place_prg(prg_path, map_path)
    premise = run_premise(snapshot["state"]["rom"])
    emu.enter_premise(premise)
    return emu, premise


def _flat(emu, lo, hi):
    return bytes(emu.memory.read_flat(a) for a in range(lo, hi))


def test_m65_install_prg_is_the_loaders_install(cse_m65_prg, m65_snapshot):
    """M65Emu.install_prg() leaves the machine the real loader leaves
    (chip RAM in banks 0-5, the registers that matter, the protection),
    and that is the installed machine: BSS cleared from the ROM's
    bytes, banks 2-3 writable."""
    prg_path, map_path = cse_m65_prg
    emu, _ = _at_sys_entry(m65_snapshot, prg_path, map_path)
    s = emu.sym
    bss, bss_size = flat(BANK_CSE, s("__BSS_RUN__")), s("__BSS_SIZE__")
    assert any(_flat(emu, bss, bss + bss_size)), "the ROM's bytes, not zero"
    emu.run_until(s("_main"), start_at=s("loader_entry"), max_cycles=2_000_000)
    assert not any(_flat(emu, bss, bss + bss_size)), "BSS not cleared"
    assert not emu.memory.rom_protect
    ref, _ = _at_sys_entry(m65_snapshot, prg_path, map_path)
    ref.install_prg(prg_path, map_path)

    for lo in range(0, 0x60000, 0x10000):
        a, b = _flat(emu, lo, lo + 0x10000), _flat(ref, lo, lo + 0x10000)
        diff = next((k for k in range(0x10000) if a[k] != b[k]), None)
        assert diff is None, f"${lo + diff:05X}: loader ${a[diff]:02X}, install_prg ${b[diff]:02X}"
    for r in ("pc", "a", "x", "y", "z", "b", "sp"):
        assert getattr(ref.cpu, r) == getattr(emu.cpu, r), r
    assert (ref.cpu.mapl, ref.cpu.maph) == (emu.cpu.mapl, emu.cpu.maph)
    assert ref.cpu.p & 0x04 == emu.cpu.p & 0x04
    assert ref.memory.rom_protect == emu.memory.rom_protect


def _refused(emu, premise):
    """Run the loader to the premise's SYS return; the gate refused."""
    before = {name: _flat(emu, lo, hi) for name, (lo, hi) in UNTOUCHED.items()}
    emu.run_until(premise["rts_target"], start_at=emu.sym("loader_entry"),
                  max_cycles=2_000_000)
    for name, (lo, hi) in UNTOUCHED.items():
        assert _flat(emu, lo, hi) == before[name], f"{name} written"
    assert emu.memory.rom_protect, "banks 2-3 made writable"
    assert (emu.cpu.mapl, emu.cpu.maph) == USER_MAP and emu.b == 0
    screen = " ".join(emu.screen_text(r) for r in range(25)).lower()
    assert REFUSAL in screen


def test_m65_loader_refuses_hyppo_below_1_2(cse_m65_prg, m65_snapshot):
    emu, premise = _at_sys_entry(m65_snapshot, *cse_m65_prg)
    emu.hypervisor.version = (1, 1, 1, 3)                       # just below
    _refused(emu, premise)


def test_m65_loader_refuses_a_jump_table_entry_that_is_not_a_jmp(
        cse_m65_prg, m65_snapshot):
    """SYSFLAGS, the newest entry CSE needs (the check loop is one)."""
    emu, premise = _at_sys_entry(m65_snapshot, *cse_m65_prg)
    entry = 0xFF47
    emu.memory.rom_protect = False
    emu.memory.write_flat(JUMP_TABLE | entry & 0xFF, 0x60)   # RTS
    emu.memory.rom_protect = True
    _refused(emu, premise)


def test_m65_loader_accepts_hyppo_2(cse_m65_prg, m65_snapshot):
    """Major above, minor below: 2.0 passes the 1.2 gate."""
    emu, _ = _at_sys_entry(m65_snapshot, *cse_m65_prg)
    emu.hypervisor.version = (2, 0, 1, 3)
    emu.run_until(emu.sym("_main"), start_at=emu.sym("loader_entry"),
                  max_cycles=2_000_000)
    assert emu.b == CSE_BP


def test_m65_loader_clears_the_quit_marker(cse_m65_prg, m65_snapshot):
    """A quit marker left in bank 0 (main.md § Exit path) is gone once
    CSE has started, so it cannot stop a later boot of the D81."""
    emu, _ = _at_sys_entry(m65_snapshot, *cse_m65_prg)
    emu.memory.write_flat(0x1EFD, 0x51)
    emu.memory.write_flat(0x1EFE, 0xAE)
    emu.run_until(emu.sym("_main"), start_at=emu.sym("loader_entry"),
                  max_cycles=2_000_000)
    assert _flat(emu, 0x1EFD, 0x1EFF) != bytes([0x51, 0xAE])
