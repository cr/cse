"""
test_dasm_rom.py — dasm_insn against KERNAL ROM ($E000-$FFFF).

Owner: doc/modules/dasm.md

Pre-fix bug: dasm_insn banks KERNAL out before reading any byte
from the user's address (so its internal tables under KERNAL ROM
are accessible).  When the user disassembles `$E000+`, the read
falls through to the RAM under KERNAL — typically all $00 ($FF
near reset) — so every instruction comes out as "BRK" or "...".

Fix (commit landing this test): dasm_insn snapshots 3 bytes from
the user's address into a local buffer BEFORE banking out, using
whatever bank state the caller had in force.  At the REPL prompt
that's KERNAL-in (so `d $E000` sees ROM); inside an asm_assemble
batch that's KERNAL-out (so user RAM under KERNAL is what the
user wrote) — either way, the user's "current view" of memory
is what gets disassembled.

Uses C64Emu with the real C64 KERNAL ROM at $E000-$FFFF.
"""

from c64emu import C64Emu


def _emu(cse_prg):
    prg, map_path = cse_prg
    e = C64Emu()
    e.load_prg(prg, map_path)
    e.init_cse()
    return e


def _disassemble(emu, addr):
    """Run dasm_insn at `addr`, return (length, mnemonic-string)."""
    emu.jsr(emu.sym("dasm_insn"), a=addr & 0xFF, x=addr >> 8)
    length = emu.a
    buf = emu.sym("dasm_buf")
    out = []
    for i in range(24):
        b = emu.memory[buf + i]
        if b == 0:
            break
        out.append(b)
    text = bytes(out).decode("latin-1")
    return length, text


def test_dasm_reads_the_kernal_rom_the_user_sees(cse_prg):
    """dasm.md § Caveats: at the REPL prompt the user's view of $E000+
    is KERNAL ROM, and dasm_insn reads all three bytes of it (not the RAM
    under it, $00, which listed as endless BRK)."""
    emu = _emu(cse_prg)
    assert _disassemble(emu, 0xE000) == (2, "STA $56")
    assert _disassemble(emu, 0xFFD2) == (3, "JMP ($0326)")     # CHROUT
