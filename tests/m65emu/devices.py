"""devices.py — M65Emu's devices (layer 3): DMA, keyboard queue, CIA ports,
the VIC interrupt latch, the Hypervisor traps.

Owner: doc/build_system.md

Contract source: [doc/testing.md § M65Emu](../../doc/testing.md#m65emu--the-m65-integration-harness).

Each device (`Device`) claims I/O registers in M65Memory (`attach()`),
answers read(off) / write(off, value) for them, and load(io) restores
its state from a snapshot's I/O page without side effects.  The DMA
controller is checked against jobs recorded in xmega65
(tests/fixtures/golden/m65_dma.json); the keyboard queue follows
xemu's source (the monitor cannot type a key).  The CIA1 port reads
the key matrix C64Emu reads (emu_base.KeyMatrix); the VIC latch and
the CIA2 interrupt register hold what the jiffy tick and RESTORE raise
— no raster timing, no CIA timers, as in C64Emu.  Of the Hypervisor,
the two services the m65 loader uses are modelled; any other trap
raises.
"""

import collections

from .memory import VIC4

_M28 = (1 << 28) - 1
COPY, MIX, SWAP, FILL = range(4)


class Device:
    """What M65Memory asks of a device; a device overrides what it has."""

    def load(self, io):
        """Restore from a snapshot's I/O page (default: nothing kept)."""

    def read(self, off):
        raise NotImplementedError

    def write(self, off, v):
        """A register write (default: ignored)."""


class DMANotModelled(Exception):
    """A DMA mode M65Emu does not model: line drawing, modulo, lists
    read through the CPU's view ($D706, $D707)."""


class _Channel:
    """One side of a DMA job: a fixed-point address (8 fraction bits)
    within a megabyte `base`, stepping by `step`."""

    def __init__(self, field, mb, revision, step, frac):
        self.base = ((mb << 20) + (field & 0x700000 if revision else 0)) & 0xFF00000
        self.addr = ((field & 0xFFFFF) << 8) + frac
        self.step = step
        self.io = bool(field & 0x800000)

    def at(self):
        return ((self.addr >> 8) & 0xFFFFF) + self.base

    def advance(self, mb_cross):
        self.addr += self.step
        if mb_cross and not 0 <= self.addr <= 0xFFFFFFF:
            self.addr &= 0xFFFFFFF
            self.base = (self.base + (0x100000 if self.step >= 0 else -0x100000)) & _M28


class DMAController(Device):
    """The F018A/B DMA controller at $D700-$D70F (claimed by M65Emu).
    A job list runs to its end when it is started."""

    def __init__(self, mem):
        self.mem = mem
        self.regs = bytearray(16)
        self.list_addr = 0
        self.revision = 0             # default list format: 0 F018A, 1 F018B
        self.mb_cross = False

    def load(self, io):
        r = self.regs
        r[:] = io[0x700:0x710]
        self.list_addr = r[0] | r[1] << 8 | (r[2] & 0x7F) << 16 | r[4] << 20
        self.revision, self.mb_cross = r[3] & 1, bool(r[3] & 2)

    def read(self, off):
        return self.regs[off & 0xF]

    def write(self, off, v):
        reg = off & 0xF
        self.regs[reg] = v
        a = self.list_addr
        if reg == 0x1:
            self.list_addr = (a & 0xFFF00FF) | v << 8
        elif reg == 0x2:              # bits 16-22; clears the megabyte
            self.list_addr = (a & 0xFFFF) | (v & 0x7F) << 16
        elif reg == 0x3:
            self.revision, self.mb_cross = v & 1, bool(v & 2)
        elif reg == 0x4:
            self.list_addr = (a & 0xFFFFF) | v << 20
        elif reg == 0xE:              # bits 0-7 without starting
            self.list_addr = (a & 0xFFFFF00) | v
        elif reg == 0x0:              # start, in the default format
            self.list_addr = (a & 0xFFFF00) | v
            self._run(enhanced=False)
        elif reg == 0x5:              # start an enhanced list
            self.list_addr = (a & 0xFFFFF00) | v
            self._run(enhanced=True)
        elif reg in (0x6, 0x7):
            raise DMANotModelled(f"DMA list read through the CPU's view (${0xD700 + reg:04X})")

    # ── a session: one started list, its chained jobs ─────────────

    def _next(self):
        v = self.mem.read_flat(self.list_addr)
        self.list_addr = (self.list_addr + 1) & _M28
        return v

    def _run(self, enhanced):
        s = dict(revision=self.revision, mb_cross=self.mb_cross,
                 transparency=0x100,      # bit 8 set: off; else the byte skipped
                 src_mb=0, dst_mb=0, src_int=1, src_frac=0, dst_int=1,
                 dst_frac=0, src_init=0, dst_init=0, len3=0)
        while True:
            if enhanced:
                self._options(s)
            if not self._job(s):
                return

    def _options(self, s):
        """An enhanced option list; its settings stay for the rest of
        the session, chained jobs included (as recorded)."""
        while True:
            opt = self._next()
            if opt == 0x00:
                return
            val = self._next() if opt & 0x80 else None
            if opt == 0x01:
                s["mb_cross"] = True
            elif opt == 0x06:
                s["transparency"] |= 0x100
            elif opt == 0x07:
                s["transparency"] &= 0xFF
            elif opt in (0x0A, 0x0B):
                s["revision"] = opt & 1
            elif opt == 0x86:
                s["transparency"] = (s["transparency"] & 0x100) | val
            elif opt in _OPTION_FIELDS:
                s[_OPTION_FIELDS[opt]] = val
            elif 0x87 <= opt <= 0x8F or 0x97 <= opt <= 0x9F:
                raise DMANotModelled(f"DMA line drawing (option ${opt:02X})")
            # any other option is ignored, as xemu ignores it

    def _job(self, s):
        """Fetch and run one job; return whether one is chained."""
        n = self._next
        cmd, length = n(), n() | n() << 8 | s["len3"] << 16
        src = n() | n() << 8 | n() << 16
        dst = n() | n() << 8 | n() << 16
        sub = n() if s["revision"] else 0
        n(), n()                                          # modulo
        op = cmd & 3
        if s["revision"]:                                 # F018B
            hold_s, dec_s, mod_s = sub & 2, cmd & 16, sub & 1
            hold_d, dec_d, mod_d = sub & 8, cmd & 32, sub & 4
            minterms = sub >> 4
        else:                                             # F018A
            hold_s, dec_s, mod_s = src & 0x100000, src & 0x400000, src & 0x200000
            hold_d, dec_d, mod_d = dst & 0x100000, dst & 0x400000, dst & 0x200000
            minterms = cmd >> 4
        if mod_s or mod_d:
            raise DMANotModelled("DMA modulo mode")

        def step(hold, dec, integer, frac):
            if hold:
                return 0
            v = integer << 8 | frac
            return -v if dec else v
        source = _Channel(src, s["src_mb"], s["revision"],
                          step(hold_s, dec_s, s["src_int"], s["src_frac"]), s["src_init"])
        target = _Channel(dst, s["dst_mb"], s["revision"],
                          step(hold_d, dec_d, s["dst_int"], s["dst_frac"]), s["dst_init"])
        fill = src & 0xFF
        for _ in range(length or 0x10000):
            if op == FILL:
                self._put(target, fill, s)
            elif op == COPY:
                self._put(target, self._get(source), s)
            elif op == SWAP:
                a, b = self._get(source), self._get(target)
                self._put(source, b, s)
                self._put(target, a, s)
            else:                                         # MIX
                a, b = self._get(source), self._get(target)
                v = 0
                for k, mask in enumerate((~a & ~b, ~a & b, a & ~b, a & b)):
                    if minterms >> k & 1:
                        v |= mask
                self._put(target, v & 0xFF, s)
            if op != FILL:
                source.advance(s["mb_cross"])
            target.advance(s["mb_cross"])
        return bool(cmd & 4)

    def _get(self, ch):
        a = ch.at()
        if ch.io and a & 0xF000 == 0xD000:
            return self.mem.io_read(a & 0xFFF)
        return self.mem.read_flat(a)

    def _put(self, ch, v, s):
        if v == s["transparency"]:
            return
        a = ch.at()
        if ch.io and a & 0xF000 == 0xD000:
            self.mem.io_write(a & 0xFFF, v)
        else:
            self.mem.write_flat(a, v)


_OPTION_FIELDS = {0x80: "src_mb", 0x81: "dst_mb", 0x82: "src_frac",
                  0x83: "src_int", 0x84: "dst_frac", 0x85: "dst_int",
                  0x90: "len3", 0x91: "src_init", 0x92: "dst_init"}


def _petscii_to_ascii(p):
    """What the MEGA65 keyboard scanner reports for a key typed as the
    PETSCII byte `p`: unshifted letters lower case, shifted upper."""
    if 0x41 <= p <= 0x5A:
        return p + 0x20
    if 0xC1 <= p <= 0xDA:
        return p - 0x80
    return p


class KeyboardQueue(Device):
    """The hardware keyboard scanner's queue: $D610 (ASCII), $D619
    (PETSCII), $D60A (modifiers), $D611 (keys held now)."""

    REGISTERS = (0x60A, 0x610, 0x611, 0x619)

    def __init__(self):
        self.queue = collections.deque()      # (ascii, petscii, modifiers)

    def push(self, petscii, modifiers=0):
        self.queue.append((_petscii_to_ascii(petscii), petscii, modifiers))

    def read(self, off):
        head = self.queue[0] if self.queue else None
        if off == 0x610:
            return head[0] if head else 0x00
        if off == 0x619:
            return head[1] if head else 0xFF
        if off == 0x60A:
            return (head[2] & 0x7F) | 0x80 if head else 0x00
        return 0x00                           # $D611: no key held

    def write(self, off, v):
        if off in (0x610, 0x619):
            if self.queue:
                self.queue.popleft()
        elif off == 0x60A and not v & 0x80:
            self.queue.clear()


class CIA1Ports(Device):
    """CIA1's keyboard matrix ports: port A ($DC00) selects columns and
    reads back; port B ($DC01) reads the held keys of `keys` (a
    KeyMatrix) in the selected columns.  (The CIAs are not captured in
    a snapshot.)  Port A starts at $7F, column 7, as the KERNAL's IOINIT
    leaves it (`sta $DC0D / $DD0D / $DC00` at 3.F09E, both ROMs) and as
    SCANSTOPKEY needs it to see the STOP key."""

    def __init__(self, keys):
        self.keys = keys
        self.port_a = 0x7F

    def read(self, off):
        return self.port_a if off == 0xC00 else self.keys.rows(self.port_a)

    def write(self, off, v):
        if off == 0xC00:
            self.port_a = v


class CIA2InterruptControl(Device):
    """CIA2's interrupt control register ($DD0D), as far as RESTORE
    goes: bit 4 latched by `latch()`, returned and cleared by a read.
    Writes (the mask) are ignored: there are no timers to mask."""

    def __init__(self):
        self.latched = 0

    def latch(self, bits):
        self.latched |= bits

    def read(self, off):
        v, self.latched = self.latched, 0
        return v


class IECPort(Device):
    """CIA2's port A ($DD00) as the serial (IEC) bus with no device on
    it — C64Emu's model: the open-collector lines float high unless the
    machine pulls them low through its inverting drivers, so CLK IN
    (bit 6) = NOT CLK OUT (bit 4) and DATA IN (bit 7) = NOT DATA OUT
    (bit 5).  The KERNAL's serial routines then see "device not
    present" at once.  A unit served by the virtual drive never gets
    here: its routines are trapped above the port."""

    def __init__(self, mem):
        self.mem = mem

    def read(self, off):
        v = self.mem.io[off]
        return (v & 0x3F) | ((~v << 2) & 0xC0)

    def write(self, off, v):
        self.mem.io[off] = v


class VICInterruptLatch(Device):
    """The VIC's interrupt latch ($D019), as xmega65 shows it
    (tests/fixtures/golden/m65_latches.json): bits 0-3 latched by
    `latch()` (the jiffy tick latches bit 0, the raster interrupt) and
    cleared by writing 1s to them; bits 5-6 read as 1; bit 7 the IRQ
    line — whether a latched bit is enabled in the mask ($D01A, plain
    storage), computed when a bit latches and when $D019 is written,
    not when the mask changes."""

    def __init__(self, mem):
        self.mem = mem
        self.latched = 0
        self.irq = False

    def _update(self):
        self.irq = bool(self.latched & self.mem.io[0x01A] & 0x0F)

    def latch(self, bits):
        self.latched |= bits & 0x0F
        self._update()

    def read(self, off):
        return 0x60 | self.latched | (0x80 if self.irq else 0)

    def write(self, off, v):
        self.latched &= ~v & 0x0F
        self._update()


class RasterLine(Device):
    """The VIC's raster line ($D012): it advances with the CPU's steps,
    `STEPS_PER_LINE` a line, so the KERNAL's delays that wait for the
    next line (its IEC code, `$CB9A`: `ldx $D012` · `cpx $D012` · `beq`)
    end; a write sets the compare value, plain storage.  No timing is
    modelled — a line is a few steps, not 63 µs."""

    STEPS_PER_LINE = 8

    def __init__(self, mem, steps):
        self.mem = mem
        self.steps = steps                  # the emulator's step counter

    def read(self, off):
        return (self.steps() // self.STEPS_PER_LINE) & 0xFF

    def write(self, off, v):
        self.mem.io[off] = v


class VICHotRegisters(Device):
    """The VIC-IV's "hot registers" ($D011, $D016, $D018, $D031), after
    xemu's vic4.c: with HOTREG on ($D05D bit 7), a write to $D011 or
    $D016 that changes it, or any write to $D018 or $D031, re-derives
    the legacy text layout — the character pointer $D068-$D06A from
    $D018's charset bits, the character count $D05E and the line
    step $D058-$D059 (80 with H640, $D031 bit 7, else 40), the screen
    pointer $D060-$D063 from $D018's screen bits, the sprite pointer
    $D06C-$D06E, the colour-RAM base $D064-$D065 (0) and the display
    rows $D07B (49 with V400, $D031 bit 3, else 24).  The KERNAL's mode
    switches (ESC 4 / 5 / 8) rely on it; m65_editor.json's vic_modes
    are the check.  Simplified: the VIC bank from $DD00 is taken as 0
    and V400 as effective (no $D051 / Y-scale exception)."""

    REGISTERS = (0x011, 0x016, 0x018, 0x031)

    def __init__(self, mem):
        self.mem = mem

    def read(self, off):
        return self.mem.io[off]

    def write(self, off, v):
        io = self.mem.io
        touched = off in (0x018, 0x031) or io[off] != v
        io[off] = v
        if touched and io[0x05D] & 0x80:
            self._interpret()

    def _interpret(self):
        io = self.mem.io
        h640, v400 = io[0x031] & 0x80, io[0x031] & 0x08
        width = 80 if h640 else 40
        screen = io[0x018] >> 4
        io[0x068], io[0x069], io[0x06A] = 0, (io[0x018] & 14) << 2, 0  # charset
        io[0x05E] = width
        io[0x058], io[0x059] = width, 0
        io[0x060] = 0
        io[0x061] = (io[0x061] & 0xC0) | (((screen & 14) << 2) if h640 else (screen << 2))
        io[0x062] = 0
        io[0x063] &= 0xF0
        io[0x06C] = 0xF8
        io[0x06D] = ((screen << 2) | 0x03 | (0x04 if h640 or v400 else 0)) & 0x3F
        io[0x06E] &= 0x80
        io[0x064] = io[0x065] = 0
        io[0x07B] = 49 if v400 else 24


# hyppo_getversion's answer: A.X = Hyppo 1.2, Y.Z = HDOS 1.3, as
# tests/fixtures/golden/m65_premise.json recorded it on both ROMs
HYPPO_GETVERSION = (1, 2, 1, 3)


class HypervisorNotModelled(Exception):
    """A Hypervisor trap or register M65Emu does not model: Tier X."""


class Hypervisor(Device):
    """The Hypervisor traps ($D640-$D67F): a store there traps.  Only
    the services CSE uses are modelled — hyppo_getversion ($D640 <- $00)
    sets A X Y Z, hyppo_rom_writeenable ($D641 <- $02) lifts
    M65Memory's ROM protection, hyppo_get_mapping ($D640 <- $74) writes
    MAP's X A Z Y operands and the two megabytes at Y's page in the CPU
    view, keeping every register (recorded); anything else, its error
    path (Y > $7E) and any read raise.  Only the MEGA65 personality
    traps: in the VIC-II's and VIC-III's a store changes nothing
    (xmega65, 2026-11-28).  `cpu` is set once the CPU exists; `version` is
    what hyppo_getversion answers (a test may set an older one)."""

    FIRST, LAST = 0x640, 0x67F

    def __init__(self, mem):
        self.mem = mem
        self.cpu = None
        self.version = HYPPO_GETVERSION

    def read(self, off):
        raise HypervisorNotModelled(f"read of $D{off:03X}")

    def write(self, off, v):
        if self.mem.io_mode != VIC4:
            return
        if (off, v) == (0x640, 0x00):
            self.cpu.a, self.cpu.x, self.cpu.y, self.cpu.z = self.version
        elif (off, v) == (0x641, 0x02):
            self.mem.rom_protect = False
        elif (off, v) == (0x640, 0x74):
            cpu = self.cpu
            if cpu.y > 0x7E:
                raise HypervisorNotModelled("hyppo_get_mapping's error path (Y > $7E)")
            for k, b in enumerate((cpu.mapl >> 8, cpu.mapl, cpu.maph >> 8,
                                   cpu.maph, cpu.map_lo_mb, cpu.map_hi_mb)):
                self.mem[cpu.y << 8 | k] = b & 0xFF
        else:
            raise HypervisorNotModelled(f"trap ${v:02X} through $D{off:03X}")
