"""
test_mem.py — Tier-I unit tests for mem.s.

Owner: doc/modules/mem.md

Contract source: [doc/modules/mem.md](../../doc/modules/mem.md).
Exercises only the documented API (not implementation details).

Coverage of the documented contract
-----------------------------------
All 6 entry points + the BSS buffer + the 2 exported constants:

    kernal_bank_out / kernal_bank_in
        bit-1-of-$01 toggle, other-bit preservation, the kernal_out
        flag short-circuit.

    zp_exchange
        128-byte ZP swap both ways, each side's DDR ($00) carried
        across (not the transient $FF), $80..$FF untouched.

    cse_start / cse_end / cse_zp_end
        Segment-query accessors; A/X cross-checked against the
        linker-exported `__BORDER_RUN__` / `__ZP_LAST__` values and the
        hardcoded $D000 HIMEM.

    userland_zp_buf                      (BSS, verified via the exchange)
    ZP_SAVE_LO=$00 / ZP_SAVE_LEN=128     (implicit — tests use the values)

CPU port
--------
py65 has no 6510 CPU-port emulation — live $00/$01 behave as flat RAM
with no DDR masking.  The byte-level contract (round-trip, buf[$00]
ordering) is verified on the bundle.  The
hardware guarantee that "`$01` reads fully-latched while DDR=$FF" runs
on C64Emu, which models the port (TestHardwareOnlyContract, Tier I).

Bundle
------
`zp.s + mem.s` (see conftest._MEM_SOURCES).  No stub — mem.s is a
zp-only leaf and needs only the linker-provided `__BORDER_RUN__` and
`__ZP_LAST__` symbols (test.cfg doesn't auto-define `__BORDER_RUN__`,
so conftest passes `-D __BORDER_RUN__=$4000` to ld65).
"""

import pytest
from py65.devices.mpu6502 import MPU


# ── Fresh-CPU helper ──────────────────────────────────────────────

def make_cpu(mem_syms):
    """Return a fresh py65 MPU with the mem bundle loaded."""
    cpu = MPU()
    mem_syms.load_into(cpu.memory)
    return cpu


def jsr(cpu, addr, *, a=None, x=None, y=None, carry=None):
    """JSR to addr, run until RTS pops back to sentinel $0300."""
    if a is not None:
        cpu.a = a & 0xFF
    if x is not None:
        cpu.x = x & 0xFF
    if y is not None:
        cpu.y = y & 0xFF
    if carry is not None:
        cpu.p = (cpu.p | 1) if carry else (cpu.p & ~1)

    ret = 0x0300
    cpu.memory[ret] = 0xEA  # NOP sentinel
    cpu.sp = 0xFD
    cpu.memory[0x01FF] = ((ret - 1) >> 8) & 0xFF
    cpu.memory[0x01FE] = (ret - 1) & 0xFF
    cpu.pc = addr
    for _ in range(200_000):
        if cpu.pc == ret:
            return
        cpu.step()
    raise RuntimeError(f"timeout at ${cpu.pc:04X}")


# ═════════════════════════════════════════════════════════════════
# §1  Banking helpers
# ═════════════════════════════════════════════════════════════════

class TestKernalBankOut:
    """kernal_bank_out clears bit 1 of $01 when kernal_out == 0."""

    def test_clears_bit1_when_set(self, mem_syms):
        cpu = make_cpu(mem_syms)
        cpu.memory[mem_syms.kernal_out] = 0
        cpu.memory[0x01] = 0x37    # BASIC+KERNAL+I/O all in
        jsr(cpu, mem_syms.kernal_bank_out)
        assert cpu.memory[0x01] == 0x35, \
            f"bit 1 not cleared: ${cpu.memory[0x01]:02X}"

    def test_preserves_other_bits(self, mem_syms):
        cpu = make_cpu(mem_syms)
        cpu.memory[mem_syms.kernal_out] = 0
        cpu.memory[0x01] = 0xFF    # all bits set
        jsr(cpu, mem_syms.kernal_bank_out)
        assert cpu.memory[0x01] == 0xFD, \
            f"bits other than 1 changed: ${cpu.memory[0x01]:02X}"


class TestKernalBankIn:
    """kernal_bank_in sets bit 1 of $01 when kernal_out == 0."""

    def test_sets_bit1_when_clear(self, mem_syms):
        cpu = make_cpu(mem_syms)
        cpu.memory[mem_syms.kernal_out] = 0
        cpu.memory[0x01] = 0x35
        jsr(cpu, mem_syms.kernal_bank_in)
        assert cpu.memory[0x01] == 0x37

    def test_preserves_other_bits(self, mem_syms):
        cpu = make_cpu(mem_syms)
        cpu.memory[mem_syms.kernal_out] = 0
        cpu.memory[0x01] = 0x00    # all bits clear
        jsr(cpu, mem_syms.kernal_bank_in)
        assert cpu.memory[0x01] == 0x02, \
            f"bits other than 1 changed: ${cpu.memory[0x01]:02X}"


# ═════════════════════════════════════════════════════════════════
# §2  The ZP exchange
# ═════════════════════════════════════════════════════════════════

ZP_SAVE_LO  = 0x00
ZP_SAVE_LEN = 128


def _prime_zp(cpu, pattern):
    """Write `pattern` (list of 128 bytes) into live ZP $00..$7F."""
    for i in range(ZP_SAVE_LEN):
        cpu.memory[ZP_SAVE_LO + i] = pattern[i]


def _read_zp(cpu):
    return [cpu.memory[ZP_SAVE_LO + i] for i in range(ZP_SAVE_LEN)]


def _read_buf(cpu, base):
    return [cpu.memory[base + i] for i in range(ZP_SAVE_LEN)]


class TestZpExchange:
    """zp_exchange: live ZP ⇄ userland_zp_buf in one pass, the DDR
    ($00) of each side carried to the other."""

    def test_swaps_live_and_buffer(self, mem_syms):
        cpu = make_cpu(mem_syms)
        live = [(i ^ 0x5A) & 0xFF for i in range(ZP_SAVE_LEN)]
        buf = [(i + 0x80) & 0xFF for i in range(ZP_SAVE_LEN)]
        _prime_zp(cpu, live)
        for i, b in enumerate(buf):
            cpu.memory[mem_syms.userland_zp_buf + i] = b
        for i in range(0x80, 0x100):
            cpu.memory[i] = 0xAA                # KERNAL-owned: untouched
        jsr(cpu, mem_syms.zp_exchange)
        assert _read_zp(cpu) == buf             # $00 too: the buffer's DDR
        assert _read_buf(cpu, mem_syms.userland_zp_buf) == live   # [$00]: the kept DDR
        assert all(cpu.memory[i] == 0xAA for i in range(0x80, 0x100))
        jsr(cpu, mem_syms.zp_exchange)          # twice: as it was
        assert _read_zp(cpu) == live
        assert _read_buf(cpu, mem_syms.userland_zp_buf) == buf


# ═════════════════════════════════════════════════════════════════
# §3  Segment-query accessors
# ═════════════════════════════════════════════════════════════════

class TestCseStart:
    def test_returns_code_run_in_ax(self, mem_syms):
        cpu = make_cpu(mem_syms)
        jsr(cpu, mem_syms.cse_start)
        lo, hi = cpu.a, cpu.x
        got = lo | (hi << 8)
        assert got == mem_syms.code_run, \
            f"cse_start returned ${got:04X}, expected ${mem_syms.code_run:04X}"


class TestCseEnd:
    def test_returns_d000_in_ax(self, mem_syms):
        cpu = make_cpu(mem_syms)
        jsr(cpu, mem_syms.cse_end)
        got = cpu.a | (cpu.x << 8)
        assert got == 0xD000, \
            f"cse_end returned ${got:04X}, expected $D000"


class TestCseZpEnd:
    def test_returns_zp_last_low_byte(self, mem_syms):
        """cse_zp_end returns A = low(__ZP_LAST__) (X is not set: mem.md
        § cse_zp_end).  ld65's __ZP_LAST__ already is the first byte
        after the segment."""
        cpu = make_cpu(mem_syms)
        jsr(cpu, mem_syms.cse_zp_end)
        expected = mem_syms.zp_last & 0xFF
        assert cpu.a == expected, \
            f"cse_zp_end A=${cpu.a:02X}, expected ${expected:02X}"


# ═════════════════════════════════════════════════════════════════
# §4  Exported constants
# ═════════════════════════════════════════════════════════════════
#
# ZP_SAVE_LO and ZP_SAVE_LEN are exported compile-time constants.
# Other modules (repl.s::zp_stage_prep, repl.s::zp_poke) use them
# for range checks.  Tests pin them: if either ever changes, the
# callers need a coordinated update.

class TestExportedConstants:
    def test_zp_save_lo_and_len_cover_00_to_7f(self, mem_syms):
        """Proof by construction: an exchange over the full range 0..127
        moves every byte, and none above.  Any change to ZP_SAVE_LO or
        ZP_SAVE_LEN that shifts the range away from ($00, 128) will
        leave some byte of this pattern where it was."""
        cpu = make_cpu(mem_syms)
        _prime_zp(cpu, [(i + 0x10) & 0xFF for i in range(128)])
        for i in range(128):
            cpu.memory[mem_syms.userland_zp_buf + i] = 0xCC
        cpu.memory[0x80] = 0x77
        jsr(cpu, mem_syms.zp_exchange)
        assert _read_zp(cpu) == [0xCC] * 128, (
            "the exchange's range drifted from the doc contract ($00, 128)")
        assert cpu.memory[0x80] == 0x77


# ═════════════════════════════════════════════════════════════════
# §5  Banking edge cases (kernal_out flag variations)
# ═════════════════════════════════════════════════════════════════
#
# The contract says "No-op when kernal_out flag is set".  "Set" in 6502
# parlance means non-zero, not specifically $01.  Verify the short-
# circuit treats any non-zero value as a batch-in-progress marker.

class TestKernalOutFlagValues:
    """Any non-zero kernal_out value short-circuits both helpers: $01
    catches a bmi-only check, $80 a bit-0-only one."""

    @pytest.mark.parametrize("flag", [0x01, 0x80])
    def test_short_circuits_on_any_nonzero(self, mem_syms, flag):
        cpu = make_cpu(mem_syms)
        cpu.memory[mem_syms.kernal_out] = flag
        cpu.memory[0x01] = 0x37
        jsr(cpu, mem_syms.kernal_bank_out)
        assert cpu.memory[0x01] == 0x37, \
            f"flag=${flag:02X} did not short-circuit kernal_bank_out"
        cpu.memory[0x01] = 0x35
        jsr(cpu, mem_syms.kernal_bank_in)
        assert cpu.memory[0x01] == 0x35, \
            f"flag=${flag:02X} did not short-circuit kernal_bank_in"


# ═════════════════════════════════════════════════════════════════
# §6  The 6510 CPU port (on C64Emu: py65 has none)
# ═════════════════════════════════════════════════════════════════

class TestHardwareOnlyContract:

    # Formerly the TOP-RISK L1 GAP: py65 has no CPU port, so the DDR
    # masking of $01 was verified only on VICE.  C64Emu models the
    # 6510 port (input bits read the external pins), so the clause
    # runs at Tier I here, against the production PRG.

    def test_dollar_01_reads_fully_latched_under_ddr_ff(self, cse_prg):
        """mem.md § CPU-port aware ZP exchange: zp_exchange sets DDR=$FF
        before its loop, so buf[$01] holds the fully latched $01 — not
        the DDR-masked view, whose input bits read the external pins —
        and the next exchange writes it back under DDR=$FF before
        re-applying the user's DDR."""
        from c64emu import C64Emu
        emu = C64Emu()
        emu.load_prg(*cse_prg)
        buf = emu.sym("userland_zp_buf")
        emu.memory[buf] = 0x2F                # the kernel's port in the buffer
        emu.memory[buf + 1] = 0x36
        emu.memory[0x00] = 0x2F               # stock DDR: bits 4,6,7 input
        emu.memory[0x01] = 0xE6               # latched: bits 7,6,5 = 1, bit 4 = 0
        masked = emu.memory[0x01]
        assert masked != 0xE6                 # the plain read differs (pins)

        emu.jsr(emu.sym("zp_exchange"))       # the break: the user's port saved
        assert emu.memory[buf + 1] == 0xE6, "buf[$01] must be the fully latched $01"
        assert emu.memory[buf] == 0x2F, "buf[$00] must be the kept DDR"
        assert (emu._mem.ram[0x00], emu._mem.ram[0x01]) == (0x2F, 0x36)

        emu.jsr(emu.sym("zp_exchange"))       # the resume
        assert emu._mem.ram[0x01] == 0xE6     # latch restored in full
        assert emu._mem.ram[0x00] == 0x2F     # user's DDR re-applied
        assert emu.memory[0x01] == masked     # the user's view is back
