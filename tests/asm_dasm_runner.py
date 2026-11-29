"""asm_dasm_runner.py — run asm_line / dasm_insn on a bundle; the row oracle.

Owner: doc/build_system.md

The one place that knows how to drive the two entry points: on py65
for the C64 bundles, on M65Emu for the m65 ones (`M65Bundle`, which
other m65 bundle tests use for their own entry points too).  Used by
the unit tests (test_dasm, test_dasm_m65, test_asm_line, test_asm_m65,
test_opcode_lookup, ...).

`view_rows` and `operand_text` are the listing oracle, from
dev/instruction_set.py alone (dasm.md § Design): test_dasm and
test_dasm_m65 list every opcode of every view against it and assemble
each listing again (the instruction-set sweep, TODO D-P5-4's round trip).
"""

import pathlib
import sys

from py65.devices.mpu6502 import MPU

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dev"))
import instruction_set as I                     # noqa: E402
import mnemonic_tables as MT                    # noqa: E402

# CPU set → the asm_cpu values of its CPUs, from the generator's registry
# (build_system.md § Builds and CPU sets).  Bundle configs and the size
# budget are keyed by the CPU-set name.
CONFIG_CPUS = {c: tuple(MT.ASM_CPU[v] for v in views)
               for c, (_define, views, _cls) in MT.CPU_SETS.items()}
CPU_VIEW = {n: v for v, n in MT.ASM_CPU.items()}       # asm_cpu → view name

# ── dasm ─────────────────────────────────────────────────────────────────────
DASM_INSN_ADDR = 0x0B00     # above the bundle's CODE+RODATA+BSS
DASM_RETURN    = 0x0F00
DASM_OPERANDS  = (0x42, 0x34)


# ── the m65 bundles: M65Emu, CSE's base page at 0.1F00 ─────────────────────

class M65Bundle:
    """An m65 bundle loaded into an M65Emu, run as kernel code runs (B =
    CSE_BP).  `poke` / `peek` take a bundle symbol's address: below $100 a
    base-page offset, else a bank-0 address."""

    def __init__(self, syms):
        from m65emu import M65Emu
        from m65emu.harness import CSE_BP
        self.bp = CSE_BP << 8
        from m65emu import m45_ops
        self.emu = M65Emu()
        syms.load_into_emu(self.emu)
        self.mem = self.emu.memory
        cpu = self.emu.cpu                  # clean mode (testing.md § Tier U, *m65 bundles*):
        cpu.clean = True                    # the 6502's opcodes and m45_ops.inc's
        cpu.allowed = cpu.allowed | m45_ops.allowed_keys()

    def _flat(self, a):
        return self.bp | a if a < 0x100 else a

    def poke(self, a, *vals):
        for k, v in enumerate(vals):
            self.mem.write_flat(self._flat(a) + k, v)

    def peek(self, a, n=1):
        return bytes(self.mem.read_flat(self._flat(a) + k) for k in range(n))

    def call(self, entry, ret=None, *, sp=0xFD, y=0):
        """Run from `entry` until PC = `ret` (the RTS of a frame whose return
        address, ret - 1, sits at $01FE/$01FF; DASM_RETURN by default)."""
        from m65emu.harness import CSE_BP
        ret = DASM_RETURN if ret is None else ret
        cpu = self.emu.cpu
        self.mem.write_flat(0x01FF, (ret - 1) >> 8)
        self.mem.write_flat(0x01FE, (ret - 1) & 0xFF)
        cpu.sp = (cpu.sp & 0xFF00) | sp
        cpu.b, cpu.y, cpu.pc = CSE_BP, y, entry
        self.emu.run_until(ret, max_cycles=200_000)


def _run_dasm_m65(syms, cpu, insn_bytes, m=None):
    m = m or M65Bundle(syms)
    m.poke(DASM_INSN_ADDR, *insn_bytes)
    m.poke(syms.asm_cpu, cpu)
    m.call(syms.dasm_test_entry, DASM_RETURN)
    buf = m.peek(syms.dasm_buf, 24)
    return buf.split(b"\0")[0].decode("latin-1"), m.emu.a


def run_dasm(syms, cpu, insn_bytes, m=None):
    """Disassemble `insn_bytes` at DASM_INSN_ADDR with asm_cpu=`cpu`.
    Returns (text, length).  On m65, `m` reuses an M65Bundle of `syms`."""
    if getattr(syms, "platform", "c64") == "m65":
        return _run_dasm_m65(syms, cpu, insn_bytes, m)
    mpu = MPU()
    mem = bytearray(0x10000)
    syms.load_into(mem)
    for n, b in enumerate(insn_bytes):
        mem[DASM_INSN_ADDR + n] = b
    mem[syms.asm_cpu] = cpu
    mem[DASM_RETURN] = 0x00  # BRK
    mpu.memory = mem
    mpu.sp = 0xFD
    mem[0x01FF] = (DASM_RETURN - 1) >> 8
    mem[0x01FE] = (DASM_RETURN - 1) & 0xFF
    mpu.pc = syms.dasm_test_entry
    for _ in range(10000):
        if mpu.pc == DASM_RETURN:
            break
        mpu.step()
    else:
        raise TimeoutError(f"dasm did not return (PC=${mpu.pc:04X})")
    text = ''
    for n in range(24):
        ch = mem[syms.dasm_buf + n]
        if ch == 0:
            break
        text += chr(ch)
    return text, mpu.a


# ── asm ──────────────────────────────────────────────────────────────────────
ASM_PC       = 0x0000       # asm_pc for REL/ZPREL offsets
ASM_OUT_BUF  = 0x4000
ASM_IN_BUF   = 0x3000
ASM_SENTINEL = 0xFFFF


def _run_asm_m65(syms, source, cpu, *, pc=ASM_PC, out=ASM_OUT_BUF, asm_pass=None,
                 rel16=False, keep=False, m=None):
    """As run_asm; `pc` / `out` place the instruction, `asm_pass` sets the
    pass, `rel16` the caller's width request (asm_rel16).  With `out` or
    `rel16` given, asm_line itself runs (its $FFFF refusal, the request's
    clearing); else _asm_line_core.  `keep` also returns the machine; `m`
    reuses one."""
    m = m or M65Bundle(syms)
    m.poke(ASM_IN_BUF, *source.encode('ascii'), 0)
    m.poke(syms.asm_ptr, ASM_IN_BUF & 0xFF, ASM_IN_BUF >> 8)
    m.poke(syms.asm_pc, pc & 0xFF, pc >> 8, 0, 0)          # far pointers:
    m.poke(syms.asm_out, out & 0xFF, out >> 8, 0, 0)       # bank 0
    m.poke(syms.asm_cpu, cpu)
    m.poke(syms.asm_err_code, 0)
    if asm_pass is not None:
        m.poke(syms.asm_pass, asm_pass)
    if rel16:
        m.poke(syms.asm_rel16, 0x80)
    if out != ASM_OUT_BUF or rel16:
        m.emu.a, m.emu.x = ASM_IN_BUF & 0xFF, ASM_IN_BUF >> 8
        m.call(syms.asm_line, ASM_SENTINEL)
    else:
        m.poke(syms._asm_saved_sp, 0xFD)        # asm_error unwinds to the frame
        m.call(syms._asm_line_core, ASM_SENTINEL)
    n = m.peek(syms.asm_len)[0]
    err = m.peek(syms.asm_err_code)[0]
    got = None if (n == 0 or err) else bytes(m.mem.read_flat(out + k) for k in range(n))
    return (got, err, m) if keep else (got, err)


def run_asm(syms, source, cpu, pc=ASM_PC, **m65):
    """Assemble `source` at asm_pc `pc` with asm_cpu=`cpu` through
    _asm_line_core.  Returns (bytes or None, asm_err_code); None means
    asm_len = 0, i.e. an error exit.  `asm_pass` sets the pass; the m65
    path takes _run_asm_m65's further options."""
    if getattr(syms, "platform", "c64") == "m65":
        return _run_asm_m65(syms, source, cpu, pc=pc, **m65)
    asm_pass = m65.pop("asm_pass", None)
    if m65:
        raise TypeError(f"run_asm: {sorted(m65)} are the m65 path's options")
    mpu = MPU()
    mem = mpu.memory
    syms.load_into(mem)
    for n, b in enumerate(source.encode('latin-1') + b'\x00'):
        mem[ASM_IN_BUF + n] = b
    mem[syms.asm_ptr]     = ASM_IN_BUF & 0xFF
    mem[syms.asm_ptr + 1] = ASM_IN_BUF >> 8
    mem[syms.asm_pc]      = pc & 0xFF
    mem[syms.asm_pc + 1]  = pc >> 8
    mem[syms.asm_out]     = ASM_OUT_BUF & 0xFF
    mem[syms.asm_out + 1] = ASM_OUT_BUF >> 8
    mem[syms.asm_cpu]     = cpu
    mem[syms.asm_err_code] = 0
    if asm_pass is not None:
        mem[syms.asm_pass] = asm_pass
    mem[0x01FF] = (ASM_SENTINEL - 1) >> 8
    mem[0x01FE] = (ASM_SENTINEL - 1) & 0xFF
    mpu.sp = 0xFD
    # asm_error unwinds with `ldx _asm_saved_sp / txs / rts`.
    mem[syms._asm_saved_sp] = mpu.sp
    mpu.pc = syms._asm_line_core
    mpu.y = 0
    for _ in range(50_000):
        if mpu.pc == ASM_SENTINEL:
            break
        mpu.step()
    else:
        raise TimeoutError(f"asm_line did not return for {source!r}")
    n = mem[syms.asm_len]
    got = bytes(mem[ASM_OUT_BUF:ASM_OUT_BUF + n]) if n else None
    return got, mem[syms.asm_err_code]


# asm_err_code (asm_err.md): a refusal's category
SYNTAX, EXPR, CPU = 0, 1, 2


def asm_result(syms, source, cpu, **kw):
    """run_asm's bytes, or ("E", asm_err_code) for a refusal."""
    got, err = run_asm(syms, source, cpu, **kw)[:2]
    return got if got is not None else ("E", err)


# ── the listing oracle and the instruction-set sweep (dasm.md § Design) ──────

_RANK = {k: i for i, k in enumerate(list(I.OPCODES) + list(I.OPCODES_4510_ADDED))}


def view_rows(view):
    """opcode → the unprefixed row it lists as in `view`: where several rows
    name one opcode (the 6510 aliases, NOP/EOM), the row whose key ranks
    last in the listing-name order (`OPCODES`, then `OPCODES_4510_ADDED`)."""
    best = {}
    for r in I.instructions(view):
        if not r.prefix and (r.opcode not in best
                             or _RANK[r.key] >= _RANK[best[r.opcode].key]):
            best[r.opcode] = r
    return best


def operand_text(mode, b, *, m65=False, far=False, at=DASM_INSN_ADDR):
    """A row's operand as dasm_insn lists it at `at` (the C64 accumulator
    as `A`, the m65's bare; a far form in `[ ]`)."""
    o, c = ("[", "]") if far else ("(", ")")
    b = list(b) + [0, 0]
    w, z = f"${b[1]:02X}{b[0]:02X}", f"${b[0]:02X}"
    sx = lambda v: v - 0x100 if v >= 0x80 else v           # noqa: E731
    return {
        "IMP": "", "ACC": "" if m65 else "A", "IMM": f"#{z}", "ZP": z, "ZPX": f"{z},X",
        "ZPY": f"{z},Y", "ABS": w, "ABX": f"{w},X", "ABY": f"{w},Y", "IND": f"({w})",
        "INX": f"({z},X)", "INY": f"({z}),Y", "ZPI": f"{o}{z}{c}", "AIX": f"({w},X)",
        "REL": f"${(at + 2 + sx(b[0])) & 0xFFFF:04X}",
        "ZPREL": f"{z},${(at + 3 + sx(b[1])) & 0xFFFF:04X}",
        "IMM16": f"#{w}", "REL16": f"${(at + 2 + (b[0] | b[1] << 8)) & 0xFFFF:04X}",
        "ISPY": f"({z},SP),Y", "ZPIZ": f"{o}{z}{c},Z",
    }[mode]


def _again(asyms, cpu, listed, want, ma):
    """The listing assembled again at DASM_INSN_ADDR: None if it gives `want`."""
    got = run_asm(asyms, listed, cpu, pc=DASM_INSN_ADDR, **({"m": ma} if ma else {}))[0]
    return None if got == want else ("asm", listed, got and got.hex(), want.hex())


def mne_width(syms):
    """The mnemonic column's width (dasm.md § Design, *The mnemonic
    column*): 4 in a CPU set with four-letter names — the 65c02's and the
    45gs02's bit instructions (rmb3), the m65's Q forms (adcq) — else 3."""
    if getattr(syms, "platform", "c64") == "m65":
        return 4
    return 4 if getattr(syms, "config", "") in ("65c02", "45gs02") else 3


def insn_text(syms, mne, operand):
    """A listing's text as print_mne and format_operand write it: the
    mnemonic in its column, a space, the operand; no trailing blanks."""
    return f"{mne:<{mne_width(syms)}} {operand}".rstrip()


def row_sweep(dsyms, asyms, view):
    """Every opcode at `view`'s asm_cpu lists as the oracle (text, length;
    `...` and 1 for none), and each listed row assembles from its
    listing to its bytes.  Returns the failures.  (The m65 set lists
    `$EA` as EOM in the 4510 and 45GS02 views and as NOP in the 6502
    view, D3.)"""
    m65 = getattr(dsyms, "platform", "c64") == "m65"
    md, ma = (M65Bundle(dsyms), M65Bundle(asyms)) if m65 else (None, None)
    cpu, rows, bad = MT.ASM_CPU[view], view_rows(view), []
    for op in range(256):
        text, n = run_dasm(dsyms, cpu, [op, *DASM_OPERANDS, 0, 0], md)
        r = rows.get(op)
        if r is None:
            want = ("...", 1)
        else:
            mne = "EOM" if m65 and op == 0xEA and view != "6502" else r.mnemonic
            want = (insn_text(dsyms, mne, operand_text(r.mode, DASM_OPERANDS, m65=m65)),
                    1 + I.MODE_OPERAND_BYTES[r.mode])
        if (text.rstrip(), n) != want:
            bad.append(("dasm", view, f"${op:02X}", text, n, want))
        elif r is not None:
            fail = _again(asyms, cpu, want[0], bytes([op, *DASM_OPERANDS][:n]), ma)
            if fail:
                bad.append((view, f"${op:02X}") + fail)
    return bad


def prefixed_sweep(dsyms, asyms):
    """Every prefixed row of the 45GS02 view (Q, far, both) lists at asm_cpu
    4 by its own mnemonic and spelling, the prefixes in its length, and
    its listing assembles to its bytes."""
    md, ma, cpu, bad = M65Bundle(dsyms), M65Bundle(asyms), MT.ASM_CPU["45gs02"], []
    for r in I.instructions("45gs02"):
        if not r.prefix:
            continue
        b = list(DASM_OPERANDS)[:I.MODE_OPERAND_BYTES[r.mode]]
        raw = list(r.prefix) + [r.opcode] + b
        text, n = run_dasm(dsyms, cpu, raw + [0] * (5 - len(raw)), md)
        want = (insn_text(dsyms, r.mnemonic,
                          operand_text(r.mode, b, m65=True, far=I.PREFIX_FAR in r.prefix)), len(raw))
        if (text.rstrip(), n) != want:
            bad.append(("dasm", bytes(raw).hex(), text, n, want))
        else:
            fail = _again(asyms, cpu, want[0], bytes(raw), ma)
            if fail:
                bad.append((r.key,) + fail)
    return bad
