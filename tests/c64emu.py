"""c64emu.py — Minimal C64 emulator for the CSE test harness.

Owner: doc/build_system.md

Contract source: [doc/testing.md § C64Emu](../doc/testing.md#c64emu--emulator-class).

Wraps py65 with:
  - Original C64 KERNAL ROM at $E000–$FFFF (ROM overlay)
  - Bank-switching via $01 processor port (bit 1 = KERNAL)
  - Screen RAM at $0400, color RAM at $D800
  - KERNAL ZP state (cursor, line pointers, keyboard buffer)
  - Unified jsr() run loop with cycle-limit timeout

Usage:
    emu = C64Emu()
    emu.load_prg("build/cse.prg")
    emu.jsr(emu.sym("_asm_line_core"), a=0x42)
    assert emu.a == expected
"""

import os
import pathlib

import pytest
from py65.devices.mpu6502 import MPU

from emu_base import EmuBase, KeyMatrix, register

_ROM_DIR     = pathlib.Path(__file__).parent.parent / "rom"
_ROM_KERNAL  = _ROM_DIR / "kernal_cbm.bin"
_ROM_BASIC   = _ROM_DIR / "basic_cbm.bin"
_ROM_CHARGEN = _ROM_DIR / "chargen_cbm.bin"

# CSE_ROMLESS=1 (the CI's runners, which have no CBM ROMs to copy):
# a missing KERNAL skips the test that needs it, naming the file,
# instead of failing it.  Unset, a missing KERNAL fails loudly
# (build_system.md § KERNAL ROM).
ROMLESS = bool(os.environ.get("CSE_ROMLESS"))


# C64 memory layout constants
SCREEN     = 0x0400
SCREEN_END = 0x07E8   # 1000 bytes
COLOR_RAM  = 0xD800
COLOR_END  = 0xDBE8
COLS       = 40
ROWS       = 25

# KERNAL ZP / page-2 / page-3 locations
CUR_LINE_LO = 0xD1     # current screen line pointer lo
CUR_LINE_HI = 0xD2     # current screen line pointer hi
CUR_COL     = 0xD3     # cursor column
LINE_MAX    = 0xD5     # LNMX: last column of the logical line
CUR_ROW     = 0xD6     # cursor row
COLOR_LO    = 0xF3     # current color RAM pointer lo
COLOR_HI    = 0xF4     # current color RAM pointer hi
CURSOR_FLAG = 0xCC     # 0 = cursor enabled, 1 = disabled
KBD_BUF     = 0x0277   # keyboard buffer (10 bytes)
KBD_COUNT   = 0xC6     # number of keys in buffer
CHR_COLOR   = 0x0286   # current text colour
LDTND       = 0x98     # number of open logical files
DFLTN       = 0x99     # default input device
DFLTO       = 0x9A     # default output device


class BankedMemory:
    """64 KB address space modelling the C64 6510 CPU port + ROM overlays.

    Banking (via `$01` processor port, with `$00` as DDR):
      bit 0 (LORAM)  — BASIC ROM at $A000-$BFFF when set (also needs HIRAM)
      bit 1 (HIRAM)  — KERNAL ROM at $E000-$FFFF when set
      bit 2 (CHAREN) — I/O at $D000-$DFFF when set, else character ROM
                       (either needs LORAM or HIRAM; with neither,
                       $D000-$DFFF is RAM)

    The I/O has bytes of its own (`io`, 4 KB): read and written while
    it is mapped (CHAREN = 1 and LORAM or HIRAM = 1, as $35-$37).
    `ram` is the 64 KB of RAM, the RAM under the I/O included: read
    with $30 / $34, written whenever the I/O is not mapped.  So a test
    sees whether a store went into the VIC's registers or below them.

    CSE runtime default: $01 = $36 = 0011 0110 → LORAM=0 (BASIC
    banked out), HIRAM=1 (KERNAL visible), CHAREN=1 (I/O visible).

    Writes always latch all 8 bits of `$01` (bits 3-7 track cassette
    and are inert for CSE).  Reads of `$01` are DDR-gated:
      output bits (DDR[N]=1) → latched value
      input bits  (DDR[N]=0) → external pin state (default $17 =
                                cassette-sense-released floating)

    `$00` writes latch DDR.  Reads return the latched DDR (the CPU
    port register is always readable).

    Character-ROM overlay at $D000-$DFFF is loaded from
    `rom/chargen_cbm.bin` (4 KB × 2 = 4096 B covering just the
    chargen region).  BASIC ROM from `rom/basic_cbm.bin`.  Both
    are optional — if missing, those overlays stay disabled and
    LORAM/CHAREN have no effect.
    """

    __slots__ = (
        'ram', 'io',
        'rom_kernal', 'rom_basic', 'rom_chargen',
        'loram', 'hiram', 'charen',
        'external_01',
        'keys',                    # KeyMatrix: the held keys
        'cia2_nmi_latch',          # bit 4 of $DD0D — RESTORE-key latch
    )

    # External pin state for input bits on $01 (bits configured as
    # DDR=0).  Default: $17 = bits 0,1,2,4 set — mimics the C64's
    # cassette-sense-no-button / datasette-disconnected state.
    DEFAULT_EXTERNAL_01 = 0x17

    def __init__(self, rom_kernal, rom_basic=None, rom_chargen=None):
        self.ram = [0] * 65536
        self.io  = [0] * 4096                   # $D000-$DFFF registers
        self.rom_kernal  = list(rom_kernal)     # 8 KB $E000-$FFFF
        self.rom_basic   = list(rom_basic)   if rom_basic   else None
        self.rom_chargen = list(rom_chargen) if rom_chargen else None
        # Boot default: $01 = $37 (LORAM=HIRAM=CHAREN=1, BASIC + KERNAL + I/O).
        self.loram  = True
        self.hiram  = True
        self.charen = True
        self.external_01 = self.DEFAULT_EXTERNAL_01
        self.keys = KeyMatrix()         # set via C64Emu.press_key
        self.cia2_nmi_latch = 0         # set when RESTORE triggers NMI

    def __len__(self):
        return 65536

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(65536)
            return [self._read(i) for i in range(start, stop, step or 1)]
        return self._read(key)

    def _read(self, addr):
        # KERNAL ROM overlay (HIRAM)
        if 0xE000 <= addr <= 0xFFFF and self.hiram:
            return self.rom_kernal[addr - 0xE000]
        # BASIC ROM overlay (LORAM + HIRAM both required)
        if 0xA000 <= addr <= 0xBFFF and self.loram and self.hiram and self.rom_basic:
            return self.rom_basic[addr - 0xA000]
        if 0xD000 <= addr <= 0xDFFF:
            return self._read_d(addr)
        # DDR-gated $01 read: output bits return latched, input bits
        # return external pin state.
        if addr == 0x01:
            ddr     = self.ram[0x00]
            latched = self.ram[0x01]
            return ((latched & ddr) | (self.external_01 & (ddr ^ 0xFF))) & 0xFF
        return self.ram[addr]

    def _io_mapped(self):
        return self.charen and (self.loram or self.hiram)

    def _read_d(self, addr):
        """$D000-$DFFF: the I/O, the character ROM or the RAM under."""
        if self._io_mapped():
            # CIA1 keyboard matrix read ($DC01 returns row bits for
            # the column mask written to $DC00; pressed keys = 0 bits,
            # unpressed = 1).  Only when the I/O is mapped.
            if addr == 0xDC01:
                return self.keys.rows(self.io[0xC00])
            # CIA2 ICR read — bit 4 = RESTORE-latched NMI.  Reading ICR
            # clears all latched bits (real-hardware semantics).
            if addr == 0xDD0D:
                val = self.cia2_nmi_latch
                self.cia2_nmi_latch = 0
                return val
            # CIA2 port A: the serial (IEC) bus with no device attached.
            # The open-collector lines are pulled high unless the C64
            # itself pulls them low through its inverting drivers, so
            # CLK IN (bit 6) = NOT CLK OUT (bit 4) and DATA IN (bit 7) =
            # NOT DATA OUT (bit 5).  The KERNAL's serial routines then
            # see "device not present" (ST = $80, error 5) at once.
            if addr == 0xDD00:
                val = self.io[0xD00]
                return (val & 0x3F) | ((~val << 2) & 0xC0)
            return self.io[addr - 0xD000]
        if (self.loram or self.hiram) and self.rom_chargen:
            return self.rom_chargen[addr - 0xD000]
        return self.ram[addr]

    def __setitem__(self, key, val):
        if isinstance(key, slice):
            start, stop, step = key.indices(65536)
            indices = range(start, stop, step or 1)
            if hasattr(val, '__len__'):
                for i, v in zip(indices, val):
                    self._write(i, v)
            else:
                for i in indices:
                    self._write(i, val)
            return
        self._write(key, val)

    def _write(self, addr, val):
        if addr == 0x01:
            # Update banking latches from output-bit writes.  Input
            # bits (DDR=0) still latch (the bit in the register is
            # written) but don't drive the pin.  For simplicity we
            # let all three banking bits reflect the latched state —
            # CSE never configures any banking bit as input.
            self.loram  = bool(val & 0x01)
            self.hiram  = bool(val & 0x02)
            self.charen = bool(val & 0x04)
        elif 0xD000 <= addr <= 0xDFFF and self._io_mapped():
            self.io[addr - 0xD000] = val
            return
        self.ram[addr] = val


class C64Emu(EmuBase):
    """Minimal C64 emulator for testing CSE assembly code.  The
    registers, run loops, word access and symbols come from EmuBase."""

    NAME = "C64Emu"

    # Sentinel address — the RTS target for jsr().
    # Placed in I/O area ($D000–$DFFF) which CSE never executes from.
    SENTINEL = 0xDFF0

    def _load_symbols(self, map_path):
        """The symbols, and with a KCODE segment the guard on it
        (_kcode_guard)."""
        super()._load_symbols(map_path)
        run = self._syms.get("__KCODE_RUN__")
        size = self._syms.get("__KCODE_SIZE__")
        self._kcode = (run, run + size) if run and size else None
        self._high_check = self._kcode_guard if self._kcode else None
        if self._kcode:
            self._kcode_labels = {a for a in self._syms.values()
                                  if run <= a < run + size}
        self._high_step = self._int_step = -2

    def _run(self, stop, max_cycles, watch=(), what="run"):
        """EmuBase._run; a run's first PC is the harness's (jsr(),
        run_steps()), never the ROM's flow, for the KCODE guard."""
        self._high_step = -2
        return super()._run(stop, max_cycles, watch=watch, what=what)

    def _kcode_guard(self, pc):
        """memory_design.md § Banked layout: the cold code (KCODE) runs
        in the RAM under the KERNAL with the KERNAL banked out (CCALL),
        and nothing else does.  With the KERNAL out, a PC under it
        outside KCODE runs RAM that is no code (cold code reached a
        KERNAL routine).  With it in, the ROM's own code runs in
        KCODE's range too (UDTIM; on the 6510 the NMI entry), so a call
        without CCALL is a jump from below $E000, not an interrupt
        entry, to one of KCODE's labels.  A trap on a jump-table entry
        (a virtual drive's) runs the routine without a step and returns
        into the ROM at the same step: the ROM's flow too."""
        if pc >= 0xFFFA:
            return
        lo, hi = self._kcode
        inside = lo <= pc < hi
        if self._mem.hiram:
            if (inside and pc in self._kcode_labels
                    and self._high_step < self._steps - 1
                    and self._int_step != self._steps):
                raise RuntimeError(f"{self.NAME}: ${pc:04X}: KCODE entered "
                                   "with the KERNAL in (a call without CCALL)")
        elif not inside:
            raise RuntimeError(f"{self.NAME}: ${pc:04X}: RAM under the KERNAL "
                               "run outside KCODE (cold code reached a "
                               "KERNAL routine)")
        self._high_step = self._steps

    def __init__(self, rom_path=None):
        # KERNAL is required.  BASIC and CHARGEN are optional — if
        # missing, LORAM / CHAREN banking simply has no ROM to
        # overlay and those regions stay RAM regardless of $01 state.
        kernal_path = pathlib.Path(rom_path) if rom_path else _ROM_KERNAL
        if ROMLESS and not kernal_path.exists():
            pytest.skip(f"CSE_ROMLESS: no {kernal_path.name} (CBM ROM, not "
                        "distributable; rom/README.md)")
        kernal_data = kernal_path.read_bytes()
        assert len(kernal_data) == 8192, \
            f"KERNAL ROM must be 8192 bytes, got {len(kernal_data)}"

        basic_data   = _ROM_BASIC.read_bytes()   if _ROM_BASIC.exists()   else None
        chargen_data = _ROM_CHARGEN.read_bytes() if _ROM_CHARGEN.exists() else None
        if basic_data is not None:
            assert len(basic_data) == 8192, \
                f"BASIC ROM must be 8192 bytes, got {len(basic_data)}"
        if chargen_data is not None:
            assert len(chargen_data) == 4096, \
                f"CHARGEN ROM must be 4096 bytes, got {len(chargen_data)}"

        mem = BankedMemory(kernal_data, basic_data, chargen_data)
        cpu = MPU()
        cpu.memory = mem
        EmuBase.__init__(self, cpu, mem)
        self._keys = mem.keys            # the held keys
        self._ram = mem.ram              # load_prg() writes RAM under any ROM

        # -- processor port --
        # CSE runtime default: $01 = $36 = 0011 0110 → LORAM=0
        # (BASIC banked OUT so $A000-$BFFF is RAM workspace),
        # HIRAM=1 (KERNAL in), CHAREN=1 (I/O in).  Matches what CSE
        # cold-init sets; tests that jump to CSE functions without
        # running cold-init still see the runtime banking.  Tests
        # that need BASIC (or RAM under KERNAL) can write to $01
        # explicitly.
        self._mem.ram[0x00] = 0x2F       # DDR: default C64 mask
        self._mem.ram[0x01] = 0x36       # CSE runtime default
        self._mem.loram  = False         # BASIC out
        self._mem.hiram  = True          # KERNAL in
        self._mem.charen = True          # I/O visible

        # -- screen + color RAM --
        for i in range(SCREEN, SCREEN_END):
            self._mem.ram[i] = 0x20      # space screen code
        for i in range(COLOR_RAM, COLOR_END):
            self._mem.io[i - 0xD000] = 0x01  # white

        # -- KERNAL ZP state --
        self._mem.ram[CUR_COL] = 0
        self._mem.ram[CUR_ROW] = 0
        self._set_line_ptrs(0)
        self._mem.ram[CURSOR_FLAG] = 1   # cursor disabled (CSE convention)
        self._mem.ram[KBD_COUNT] = 0
        self._mem.ram[CHR_COLOR] = 0x01  # white text

        # -- KERNAL I/O defaults, as its cold start leaves them --
        # (RAMTAS zeroes page 0, CINT sets the default devices)
        self._mem.ram[LDTND] = 0         # no open files
        self._mem.ram[DFLTN] = 0         # input: keyboard
        self._mem.ram[DFLTO] = 3         # output: screen
        for addr in (0xB8, 0xB9, 0xBA):  # LA, SA, FA: no file selected
            self._mem.ram[addr] = 0

        # -- screen editor state --
        # HIBASE: screen memory page (high byte of $0400)
        self._mem.ram[0x0288] = (SCREEN >> 8) & 0xFF
        # Screen line link table at $D9–$F1 (25 entries).
        # Each entry: high byte of screen line address (bits 1:0)
        # with bit 7 set = "start of new logical line" (no wrap).
        # The KERNAL PLOT subroutine reads this table to compute
        # screen line addresses and detect line wrapping.
        for row in range(ROWS):
            addr = SCREEN + row * COLS
            hi = (addr >> 8) & 0xFF
            self._mem.ram[0xD9 + row] = hi | 0x80  # bit 7 = no wrap

        # -- page-3 I/O vectors --
        # Run RESTOR ($FF8A) in a temporary CPU to populate the
        # default I/O vectors at $0314–$0333.
        self._init_kernal_vectors(kernal_data)

        # -- stack --
        self._cpu.sp = 0xFF


    def _set_line_ptrs(self, row):
        """Set KERNAL screen/color line pointers for the given row."""
        scr = SCREEN + row * COLS
        col = COLOR_RAM + row * COLS
        self._mem.ram[CUR_LINE_LO] = scr & 0xFF
        self._mem.ram[CUR_LINE_HI] = (scr >> 8) & 0xFF
        self._mem.ram[LINE_MAX] = COLS - 1   # a one-row logical line
        self._mem.ram[COLOR_LO] = col & 0xFF
        self._mem.ram[COLOR_HI] = (col >> 8) & 0xFF

    def _init_kernal_vectors(self, rom_data):
        """Populate page-3 I/O vectors ($0314–$0333) by running
        KERNAL RESTOR ($FF8A) in a temporary CPU.  RESTOR is a pure
        memory copy — no hardware access."""
        tmp = MPU()
        tmp.memory = [0] * 65536
        tmp.memory[0xE000:0x10000] = list(rom_data)
        sentinel = self.SENTINEL
        tmp.memory[sentinel] = 0x00
        tmp.sp = 0xFF
        tmp.memory[0x01FF] = ((sentinel - 1) >> 8) & 0xFF
        tmp.memory[0x01FE] = (sentinel - 1) & 0xFF
        tmp.sp = 0xFD
        tmp.pc = 0xFF8A
        for _ in range(500):
            if tmp.pc == sentinel:
                break
            tmp.step()
        for addr in range(0x0314, 0x0334):
            val = tmp.memory[addr]
            if val != 0:
                self._mem.ram[addr] = val

    sp = register("sp", 0xFF)        # the other registers: EmuBase

    # ── Interrupts (the scheduler: EmuBase) ─────────────────────

    def _enter_irq(self):
        if self._cpu.p & self._cpu.INTERRUPT:
            return False
        self._fire_interrupt("irq")
        return True

    def _enter_nmi(self):
        self._fire_interrupt("nmi")
        return True

    def _fire_interrupt(self, kind):
        """Synthesise the CPU's IRQ/NMI entry: push PCH, PCL, P, set I,
        fetch the vector through BankedMemory, jump."""
        self._int_step = self._steps        # the KCODE guard's interrupt entry
        pc = self._cpu.pc
        self._mem.ram[0x0100 + self._cpu.sp] = (pc >> 8) & 0xFF
        self._cpu.sp = (self._cpu.sp - 1) & 0xFF
        self._mem.ram[0x0100 + self._cpu.sp] = pc & 0xFF
        self._cpu.sp = (self._cpu.sp - 1) & 0xFF
        # Clear B in pushed P (IRQ and NMI both push P with B=0).
        self._mem.ram[0x0100 + self._cpu.sp] = self._cpu.p & 0xEF
        self._cpu.sp = (self._cpu.sp - 1) & 0xFF
        # Set I to mask further IRQs.
        self._cpu.p |= self._cpu.INTERRUPT
        vec_addr = 0xFFFA if kind == 'nmi' else 0xFFFE
        lo = self._mem[vec_addr]
        hi = self._mem[vec_addr + 1]
        self._cpu.pc = (hi << 8) | lo

    # ── Execution (the loops: EmuBase) ──────────────────────────

    def _push_return(self, ret):
        """jsr(): a fresh stack holding `ret`; a NOP marks the sentinel."""
        self._mem.ram[self.SENTINEL] = 0xEA
        self._mem.ram[0x01FF] = (ret >> 8) & 0xFF
        self._mem.ram[0x01FE] = ret & 0xFF
        self._cpu.sp = 0xFD

    # ── Keyboard (the calls: EmuBase) ───────────────────────────

    def _latch_restore(self):
        self._mem.cia2_nmi_latch |= 0x10

    def _queue_key(self, petscii):
        """Into the KERNAL keyboard buffer ($0277, count in $C6)."""
        count = self._mem.ram[KBD_COUNT]
        if count >= 10:
            raise OverflowError("Keyboard buffer full (10 keys)")
        self._mem.ram[KBD_BUF + count] = petscii
        self._mem.ram[KBD_COUNT] = count + 1

    # ── Helpers ─────────────────────────────────────────────────

    def screen_row(self, row):
        """Read screen codes for one row (40 bytes) as a list."""
        base = SCREEN + row * COLS
        return [self._mem[base + c] for c in range(COLS)]

    # ── the virtual drive's hooks (iec_drive.IECBus) ─────────────

    def _kernal_byte(self, addr):
        """The KERNAL ROM's byte at `addr` (`$E000`–`$FFFF`), banked in
        or not."""
        return self._mem.rom_kernal[addr - 0xE000]

