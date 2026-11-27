"""test_asm_src.py — Two-pass source assembler integration tests.

Owner: doc/modules/asm_src.md

Tests the full pipeline: source text → _test_src_buf → _asm_assemble → memory.

The test binary links asm_src.s with the complete assembler core (asm_line,
expr, symtab, mn7, etc.).  asm_src_test_stub.s provides mock
implementations of ed_read_line, io_puts, cse_end, pushax, cse_popax.

Source text is written as PETSCII: ASCII uppercase = C64 uppercase PETSCII.
Lines are NUL-terminated; a $FF sentinel marks EOF for the mock reader.
Blank lines (lone NUL) are preserved correctly.
"""

import re
from pathlib import Path

import pytest
from py65.devices.mpu6502 import MPU

BUILD = Path(__file__).resolve().parent.parent.parent / "build"


_MAX_STEPS  = 1_000_000  # safety limit for two-pass assembly
_ZP_START   = 0x0000
_CODE_START = 0x4000
_ZP_SIZE    = 0x0100


# ── PETSCII encoding ──────────────────────────────────────────────────────────

def _petscii(text: str) -> bytes:
    """Encode Python ASCII source text to C64 PETSCII uppercase.

    Lowercase a-z → uppercase $41-$5A (same as ASCII A-Z).
    Everything else passes through unchanged.
    Line separator: NUL ($00).  Blank lines are a lone NUL.
    EOF marker: $FF (cannot appear in legitimate assembly source —
    it's a C64 graphic glyph, not a syntax character).  See
    asm_src_test_stub.s::ed_read_line for the matching decoder.
    """
    result = bytearray()
    for ch in text:
        if ch == '\n':
            result.append(0x00)     # line separator for ed_read_line mock
        elif 'a' <= ch <= 'z':
            result.append(ord(ch) - 0x20)   # lowercase → uppercase PETSCII
        else:
            result.append(ord(ch))
    result.append(0x00)     # terminate the final line
    result.append(0xFF)     # EOF sentinel
    return bytes(result)


# ── py65 runner ───────────────────────────────────────────────────────────────

def _run(as_syms, source: str, max_steps=_MAX_STEPS):
    """Run the two-pass assembler over source and return (org, bytes, errors).

    Returns:
        org    — assembled origin address (uint16)
        data   — bytes list read from memory at org
        errors — error count (uint16)
    """
    cpu = MPU()
    mem = cpu.memory

    as_syms.load_into(mem)

    # Write source text to _test_src_buf
    encoded = _petscii(source)
    for i, b in enumerate(encoded):
        mem[as_syms.test_src_buf + i] = b

    # Fake JSR: push sentinel return address $FFFE so RTS lands at $FFFF
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD

    cpu.pc = as_syms.asm_src_test_entry

    for _ in range(max_steps):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError(f"exceeded {max_steps} steps")

    org    = mem[as_syms.asm_org] | (mem[as_syms.asm_org + 1] << 8)
    size   = mem[as_syms.asm_size] | (mem[as_syms.asm_size + 1] << 8)
    errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
    data   = list(mem[org : org + size])
    return org, data, errors


# ── Test cases ────────────────────────────────────────────────────────────────

MANUAL_TESTS = [
    {
        "name": "basic instructions",
        "source": ".org $c000\n  lda #0\n  sta $d020\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "constants",
        "source": ".const border $d020\n.org $c000\n  lda #0\n  sta border\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "global labels",
        "source": ".org $c000\nstart:\n  lda #0\n  jmp start",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x4C, 0x00, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": "forward label reference",
        "source": ".org $c000\n  jmp done\n  nop\ndone:\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0x4C, 0x04, 0xC0, 0xEA, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "branch forward",
        "source": ".org $c000\n  lda #0\n  beq skip\n  nop\nskip:\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0xF0, 0x01, 0xEA, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "branch backward",
        "source": ".org $c000\nloop:\n  inc $d020\n  jmp loop",
        "expect_org": 0xC000,
        "expect_bytes": [0xEE, 0x20, 0xD0, 0x4C, 0x00, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": "local labels",
        "source": ".org $c000\nmain:\n  lda #0\n.loop:\n  sta $d020\n  beq .loop\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x8D, 0x20, 0xD0, 0xF0, 0xFB, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "label on same line as instruction",
        "source": ".org $c000\nstart: lda #$ff\n       rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0xFF, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "decimal immediate",
        "source": ".org $c000\n  lda #42\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x2A, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "expression in operand",
        "source": ".const base $d000\n.org $c000\n  lda base+$20\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xAD, 0x20, 0xD0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": ".db directive",
        "source": ".org $c000\n.db $41, $42, $43, 0",
        "expect_org": 0xC000,
        "expect_bytes": [0x41, 0x42, 0x43, 0x00],
        "expect_errors": 0,
    },
    {
        "name": ".dw directive",
        "source": ".org $c000\n.dw $1234, $5678",
        "expect_org": 0xC000,
        "expect_bytes": [0x34, 0x12, 0x78, 0x56],
        "expect_errors": 0,
    },
    {
        # Regression for the .dw forward-ref PC-advance bug:
        # On pass 0, a `.dw forward_label` operand was undefined →
        # emit_data_bytes tail-jumped to emit_error → silent on pass 0
        # but skipping _emit_word, so asm_pc was NOT advanced.  Any
        # label defined AFTER the .dw got the wrong (low) address;
        # pass 1 then emitted that wrong address into the .dw bytes
        # AND landed jumps/branches at the wrong PC.
        "name": ".dw with forward-ref label (PC advance)",
        "source": ".org $c000\n.dw target\ntarget:\n  rts",
        "expect_org": 0xC000,
        # .dw at $C000 (2 bytes) → target at $C002 → bytes are $02 $C0,
        # then RTS at $C002.
        "expect_bytes": [0x02, 0xC0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": ".db with forward-ref label (PC advance)",
        "source": ".org $c000\n.db <target\ntarget:\n  rts",
        "expect_org": 0xC000,
        # .db at $C000 (1 byte) → target at $C001 → byte is $01 (lo of $C001),
        # then RTS at $C001.
        "expect_bytes": [0x01, 0x60],
        "expect_errors": 0,
    },
    {
        "name": ".dw forward + jmp across (PC advance)",
        "source": ".org $c000\n.dw target\n  jmp target\ntarget:\n  rts",
        "expect_org": 0xC000,
        # Layout: .dw (2) + jmp abs (3) + rts (1).  target = $C005.
        # .dw bytes: $05 $C0; jmp: $4C $05 $C0; rts: $60.
        "expect_bytes": [0x05, 0xC0, 0x4C, 0x05, 0xC0, 0x60],
        "expect_errors": 0,
    },
    # ── Forward references with an offset size like pass 1 ──────────
    # (expr.md § Undefined symbols): pass 0 used to stop at the name
    # and size `lda tbl+1` as 0 bytes, shifting every later label.
    {
        "name": "forward ref with offset (abs)",
        "source": ".org $c000\n lda tbl+1\n jmp end\nend: rts\ntbl: .db 1,2",
        "expect_org": 0xC000,
        "expect_bytes": [0xAD, 0x08, 0xC0, 0x4C, 0x06, 0xC0, 0x60, 0x01, 0x02],
        "expect_errors": 0,
    },
    {
        "name": "forward ref with offset (jsr, bne, abs,x)",
        "source": ".org $c000\n jsr fwd+3\n bne fwd+2\n sta fwd+1,x\nfwd: rts",
        "expect_org": 0xC000,
        "expect_bytes": [0x20, 0x0B, 0xC0, 0xD0, 0x05, 0x9D, 0x09, 0xC0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "forward ref with offset in .db list",
        "source": ".org $c000\n.db <fwd+1, 2\nfwd: rts",
        "expect_org": 0xC000,
        "expect_bytes": [0x03, 0x02, 0x60],
        "expect_errors": 0,
    },
    # ── A forward read is ABS on both passes (symtab.md § Pass stamp) ─
    {
        "name": "later-defined ZP constant sized ABS on both passes",
        "source": ".org $c000\n lda zp\nlbl: jmp lbl\n.const zp $10",
        "expect_org": 0xC000,
        "expect_bytes": [0xAD, 0x10, 0x00, 0x4C, 0x03, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": "backward ZP constant stays ZP",
        "source": ".const zp $10\n.org $c000\n lda zp\nlbl: jmp lbl",
        "expect_org": 0xC000,
        "expect_bytes": [0xA5, 0x10, 0x4C, 0x02, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": "forward ZP label in a branch-free table",
        "source": ".org $c000\n.dw zp\n lda zp,x\nend: rts\n.const zp $20",
        "expect_org": 0xC000,
        "expect_bytes": [0x20, 0x00, 0xBD, 0x20, 0x00, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "immediate lo byte of a forward label",
        "source": ".org $c000\n lda #<fwd\n ldx #-1\nfwd: rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x04, 0xA2, 0xFF, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "directives followed by a comment",
        "source": ".org $c000 ;x\n.db 1;x\n.dw 2 ; x\n.res 1;x\n.align 2;x",
        "expect_org": 0xC000,
        "expect_bytes": [0x01, 0x02, 0x00, 0x00],
        "expect_errors": 0,
    },
    # .const whose expression reads a symbol (assembler_syntax.md § Constants)
    {
        "name": ".const from another constant",
        "source": ".const vic $d000\n.const border vic + $20\n.org $c000\n sta border",
        "expect_org": 0xC000,
        "expect_bytes": [0x8D, 0x20, 0xD0],
        "expect_errors": 0,
    },
    {
        "name": ".const from a label",
        "source": ".org $c000\nstart: nop\n.const here start+1\n jmp here",
        "expect_org": 0xC000,
        "expect_bytes": [0xEA, 0x4C, 0x01, 0xC0],
        "expect_errors": 0,
    },
    # label grammar and qualified references (assembler_syntax.md § Labels)
    {
        "name": "qualified local reference",
        "source": ".org $c000\nmain:\n.loop: nop\n jmp main.loop",
        "expect_org": 0xC000,
        "expect_bytes": [0xEA, 0x4C, 0x00, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": "qualified local from another scope",
        "source": ".org $c000\nmain:\n.loop: nop\nother:\n.loop: jmp main.loop\n jmp other.loop",
        "expect_org": 0xC000,
        "expect_bytes": [0xEA, 0x4C, 0x00, 0xC0, 0x4C, 0x01, 0xC0],
        "expect_errors": 0,
    },
    {
        "name": ".db byte range edges",
        "source": ".org $c000\n.db 255, -1, -128, 0\n.dw 256",
        "expect_org": 0xC000,
        "expect_bytes": [0xFF, 0xFF, 0x80, 0x00, 0x00, 0x01],
        "expect_errors": 0,
    },
    {
        "name": ".res directive",
        "source": ".org $c000\n.res 4, $ea\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xEA, 0xEA, 0xEA, 0xEA, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "zp vs abs from constant width",
        "source": ".const zpvar $42\n.const absvar $0042\n.org $c000\n  lda zpvar\n  lda absvar",
        "expect_org": 0xC000,
        "expect_bytes": [0xA5, 0x42, 0xAD, 0x42, 0x00],
        "expect_errors": 0,
    },
    {
        "name": "comment only lines",
        "source": "; this is a comment\n.org $c000\n  ; another comment\n  nop ; inline comment\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xEA, 0x60],
        "expect_errors": 0,
    },
    # ── $A0 tab whitespace ──────────────────────────────────────────
    {
        "name": "tab-indented instruction",
        "source": ".org $c000\n\xa0lda #0\n\xa0rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab between mnemonic and operand",
        "source": ".org $c000\n  lda\xa0#0\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab after hash prefix",
        "source": ".org $c000\n  lda #\xa0$42\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x42, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab after open paren",
        "source": ".org $c000\n  lda (\xa0$42),y\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xB1, 0x42, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab in .const directive",
        "source": ".const\xa0border\xa0$d020\n.org $c000\n  lda border\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xAD, 0x20, 0xD0, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab in expression spaces",
        "source": ".org $c000\n  lda #$10\xa0+\xa0$20\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x30, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "tab before label definition",
        "source": ".org $c000\n\xa0start:\n\xa0lda #0\n\xa0rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "mixed spaces and tabs",
        "source": ".org $c000\n \xa0 lda\xa0 #0\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x00, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "local label after branch",
        "source": ".org $8000\nmain: ldx #20\n.l: dex\n  bne .l\n.b: lda #$55\n  rts",
        "expect_org": 0x8000,
        "expect_bytes": [0xA2, 0x14, 0xCA, 0xD0, 0xFD, 0xA9, 0x55, 0x60],
        "expect_errors": 0,
    },
    # ── Blank lines (regression: old stub treated \n\n as EOF) ──
    {
        "name": "single blank line between sections",
        "source": ".org $c000\n  lda #$42\n\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x42, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "multiple consecutive blank lines",
        "source": ".org $c000\n  lda #$42\n\n\n\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x42, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "blank line before .org",
        "source": "\n.org $c000\n  rts",
        "expect_org": 0xC000,
        "expect_bytes": [0x60],
        "expect_errors": 0,
    },
    {
        "name": "blank lines around label block",
        "source": ".org $c000\n\nmain:\n\n  lda #$42\n\n  rts\n\nend:",
        "expect_org": 0xC000,
        "expect_bytes": [0xA9, 0x42, 0x60],
        "expect_errors": 0,
    },
    {
        "name": "hello-world style (blank between sections)",
        "source": (
            ".cpu 6502\n"
            ".const chrout $ffd2\n"
            ".org $c000\n"
            "\n"
            "main:\n"
            "  ldx #0\n"
            ".lp:\n"
            "  lda msg,x\n"
            "  beq .done\n"
            "  jsr chrout\n"
            "  inx\n"
            "  bne .lp\n"
            ".done:\n"
            "  rts\n"
            "\n"
            "msg:\n"
            '  .str "hello"\n'
            "  .db $00"
        ),
        "expect_org": 0xC000,
        "expect_bytes": [
            0xA2, 0x00,             # ldx #0
            0xBD, 0x0E, 0xC0,       # lda msg,x
            0xF0, 0x06,             # beq .done
            0x20, 0xD2, 0xFF,       # jsr chrout
            0xE8,                   # inx
            0xD0, 0xF5,             # bne .lp
            0x60,                   # rts
            0x48, 0x45, 0x4C, 0x4C, 0x4F,  # "hello"
            0x00,                   # NUL terminator
        ],
        "expect_errors": 0,
    },
    {
        "name": ".bas SYS only",
        "source": ".org $0801\n.bas\n  nop",
        "expect_org": 0x0801,
        # Always 5 characters, space-padded.  Stub = 13 bytes (8 + 5).
        # SYS address = $0801 + 13 = $080E = 2062.
        # link → $080E - 2 = $080C.
        "expect_bytes": [
            0x0C, 0x08,             # link pointer → $080C
            0x00, 0x00,             # line number 0
            0x9E,                   # SYS token
            0x20, 0x32, 0x30, 0x36, 0x32,  # " 2062": 5 characters, space-padded (io_utoa SEC)
            0x00,                   # NUL terminator
            0x00, 0x00,             # end of BASIC
            0xEA,                   # nop (user code starts at $080E)
        ],
        "expect_errors": 0,
    },
    {
        "name": ".bas with REM",
        "source": '.org $0801\n.bas "HI"\n  nop',
        "expect_org": 0x0801,
        # Single-line: `0 SYS NNNNN:REM HI`
        # Stub = 16 + 2 (len "HI") = 18 bytes.
        # SYS address = $0801 + 18 = $0813 = 2067.
        # Link → end marker = $0813 - 2 = $0811.
        "expect_bytes": [
            0x11, 0x08,             # link → $0811
            0x00, 0x00,             # line number 0
            0x9E,                   # SYS token
            0x20, 0x32, 0x30, 0x36, 0x37,  # " 2067": 5 characters, space-padded
            0x3A,                   # ':'
            0x8F,                   # REM token
            0x20,                   # ' ' (space after REM)
            0x48, 0x49,             # "HI" (PETSCII H=$48, I=$49)
            0x00,                   # NUL terminator
            0x00, 0x00,             # end of BASIC
            0xEA,                   # nop (user code starts at $0813)
        ],
        "expect_errors": 0,
    },
]

# The MEGA65's TAB, $09, is white space as $A0 is (assembler_syntax.md
# § Lines): every $A0 white-space case again with $09.
MANUAL_TESTS += [dict(tc, name=tc["name"] + " ($09)", source=tc["source"].replace("\xa0", "\x09"))
                 for tc in MANUAL_TESTS if "\xa0" in tc["source"] and "tab" in tc["name"]]

# Inside quotes both are bytes like any other (editor.md § Tab
# character, Inside quotes too); `.scr` converts as pet_to_scr does.
MANUAL_TESTS += [
    {"name": "tabs in a .db string are bytes",
     "source": '.org $c000\n  .db "\xa0\x09"',
     "expect_org": 0xC000, "expect_bytes": [0xA0, 0x09], "expect_errors": 0},
    {"name": "tabs in a .str string are bytes",
     "source": '.org $c000\n  .str "\x09 \xa0"',
     "expect_org": 0xC000, "expect_bytes": [0x09, 0x20, 0xA0], "expect_errors": 0},
    {"name": "tabs as character literals",
     "source": '.org $c000\n  lda #"\xa0"\n  lda #"\x09"',
     "expect_org": 0xC000, "expect_bytes": [0xA9, 0xA0, 0xA9, 0x09], "expect_errors": 0},
    {"name": ".scr converts as pet_to_scr",
     "source": '.org $c000\n  .scr "\xa0\x09\xe1\xc1@ab"',
     "expect_org": 0xC000, "expect_bytes": [0x60, 0x89, 0x61, 0x41, 0x00, 0x01, 0x02],
     "expect_errors": 0},
]

# An instruction's operand is copied with its quotes (assembler_syntax.md
# § Comments, § Character literals): a `;` inside quotes is a character,
# not a comment; `.name` inside quotes is not a local label; the first
# character after the opening quote is always taken (`"""` is $22).
MANUAL_TESTS += [
    {"name": "a quoted ; in an operand is a character",
     "source": '.org $c000\n  lda #";"\n  lda #";" ; and a comment',
     "expect_org": 0xC000, "expect_bytes": [0xA9, 0x3B, 0xA9, 0x3B], "expect_errors": 0},
    {"name": "a quoted quote in an operand",
     "source": '.org $c000\n  lda #"""\n  lda #""" ; ";"',
     "expect_org": 0xC000, "expect_bytes": [0xA9, 0x22, 0xA9, 0x22], "expect_errors": 0},
    {"name": "a quoted .name in an operand is no local label",
     "source": '.org $c000\nmain:\n  jmp ".a"\n  jmp .b\n.b: rts',
     "expect_org": 0xC000, "expect_bytes": [0x4C, 0x2E, 0x41, 0x4C, 0x06, 0xC0, 0x60],
     "expect_errors": 0},
]

ERROR_TESTS = [
    {
        "name": "undefined symbol",
        "source": ".org $c000\n  lda nowhere",
        "expect_min_errors": 1,
    },
    {
        "name": "bad directive",
        "source": ".org $c000\n.bogus",
        "expect_min_errors": 1,
    },
    {
        # .res's count drives pass-0 size, so a forward-ref count is
        # rejected vocally on pass 0 (not silent there like other
        # expression errors).  Without this rule, pass 0 sizes
        # the directive as 0 bytes and any label defined after it
        # drifts; the user's binary is silently wrong.  See
        # asm_src.s::emit_reserve and _vocal_fwd_err.
        "name": ".res with forward-ref count rejects vocally",
        "source": ".org $c000\n.res N\ntarget:\n  rts\n.const N $04",
        # Pass 0 emits ";?N: fwd ref" and counts it; the strict count
        # isn't important — we just need the error to be VISIBLE
        # (silent pass-0 drift is the bug).
        "expect_min_errors": 1,
    },
    {
        "name": ".align with forward-ref boundary rejects vocally",
        "source": ".org $c000\n.align M\ntarget:\n  rts\n.const M $04",
        "expect_min_errors": 1,
    },
    {
        "name": ".res fill expr with forward-ref rejects vocally",
        "source": ".org $c000\n.res 4, FILL\n.const FILL $42",
        "expect_min_errors": 1,
    },
    {"name": ".const reading a later label", "expect_min_errors": 1,
     "source": ".org $c000\n.const k later\n rts\nlater: rts"},
    # implied takes no operand; the key is one word (asm_line.md)
    {"name": "implied with operand", "source": ".org $c000\n nop $1234",
     "expect_min_errors": 1},
    {"name": "key with a fourth letter", "source": ".org $c000\n inxy",
     "expect_min_errors": 1},
    # an immediate must fit a byte (asm_line.md § Immediate range)
    {"name": "immediate > 255", "source": ".org $c000\n lda #$1234",
     "expect_min_errors": 1},
    {"name": "immediate of a forward label", "source": ".org $c000\n lda #fwd\nfwd: rts",
     "expect_min_errors": 1},
    # a directive is the exact word (assembler_syntax.md § Directives)
    {"name": "directive .oops", "source": ".org $c000\n.oops $1000\n rts",
     "expect_min_errors": 1},
    {"name": "directive .o", "source": ".org $c000\n.o $d000\n rts",
     "expect_min_errors": 1},
    {"name": "directive .rx", "source": ".org $c000\n.rx 2\n rts",
     "expect_min_errors": 1},
    {"name": "directive .co", "source": ".org $c000\n.co x 1\n rts",
     "expect_min_errors": 1},
    {"name": "directive .cp", "source": ".org $c000\n.cp 6502\n rts",
     "expect_min_errors": 1},
    {"name": "directive .dbx", "source": ".org $c000\n.dbx 1\n rts",
     "expect_min_errors": 1},
    {"name": "directive .orgy", "source": ".org $c000\n.orgy $1000\n rts",
     "expect_min_errors": 1},
    {"name": ".const without a value", "source": ".org $c000\n.const k\n rts",
     "expect_min_errors": 1},
    {"name": ".const with + after the name", "source": ".org $c000\n.const k+5\n rts",
     "expect_min_errors": 1},
    {"name": ".const with = after the name", "source": ".org $c000\n.const k=5\n rts",
     "expect_min_errors": 1},
    {"name": ".const with ; after the name", "source": ".org $c000\n.const k;5\n rts",
     "expect_min_errors": 1},
    {"name": "label with underscore", "source": ".org $c000\na_b: nop",
     "expect_min_errors": 1},
    {"name": "label starting with a digit", "source": ".org $c000\n5x: nop",
     "expect_min_errors": 1},
    {"name": "global label with a dot", "source": ".org $c000\na.b: nop",
     "expect_min_errors": 1},
    {"name": "local label without a name", "source": ".org $c000\nm:\n.: nop",
     "expect_min_errors": 1},
    {"name": ".db value > 255", "source": ".org $c000\n.db 256", "expect_min_errors": 1},
    {"name": ".db value < -128", "source": ".org $c000\n.db -129", "expect_min_errors": 1},
    {"name": ".str tail value > 255", "source": '.org $c000\n.str "a", $100',
     "expect_min_errors": 1},
    {"name": ".const named with a digit", "source": ".const 5 5\n.org $c000\n rts",
     "expect_min_errors": 1},
    {"name": ".const named with a dot", "source": ".const a.b 5\n.org $c000\n rts",
     "expect_min_errors": 1},
    # A `:` with no name is `exp id`, not an endless re-scan of the
    # same word (assembler_syntax.md § Labels).
    {"name": "lone colon", "source": ".org $c000\n:\n rts",
     "expect_min_errors": 1},
    {"name": "lone colon before insn", "source": ".org $c000\n : nop",
     "expect_min_errors": 1},
    {"name": "lone colon after label", "source": ".org $c000\nx: : nop",
     "expect_min_errors": 1},
]

# The bit-op mnemonics (asm_line.md § Mnemonic word): the digit is the
# bit; a BBR / BBS target forward and backward, the same in both passes.
MANUAL_TESTS += [
    {"name": "bit-ops forward and backward",
     "source": ".cpu 65c02\n.org $c000\nl0: bbs7 $12,l1\nrmb0 $34\nl1: smb7 $56\nbbr3 $78,l0",
     "expect_errors": 0, "expect_org": 0xC000,
     "expect_bytes": [0xFF, 0x12, 0x02, 0x07, 0x34, 0xF7, 0x56, 0x3F, 0x78, 0xF6]},
]


# ── Parametrised tests ────────────────────────────────────────────────────────

@pytest.mark.parametrize("tc", MANUAL_TESTS, ids=lambda t: t["name"])
def test_assemble(as_syms, tc):
    org, data, errors = _run(as_syms, tc["source"])
    assert errors == tc["expect_errors"], (
        f"error count: got {errors}, expected {tc['expect_errors']}"
    )
    assert org == tc["expect_org"], (
        f"org: got ${org:04X}, expected ${tc['expect_org']:04X}"
    )
    n = len(tc["expect_bytes"])
    assert data[:n] == tc["expect_bytes"], (
        f"bytes: got {bytes(data[:n]).hex()} expected {bytes(tc['expect_bytes']).hex()}"
    )


@pytest.mark.parametrize("tc", ERROR_TESTS, ids=lambda t: t["name"])
def test_errors(as_syms, tc):
    _, _, errors = _run(as_syms, tc["source"])
    assert errors >= tc["expect_min_errors"], (
        f"expected >= {tc['expect_min_errors']} errors, got {errors}"
    )


def _run_and_lookup(as_syms, source, sym):
    """Run assembly, then call sym_lookup on sym.  Returns (data, sym_val)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    encoded = _petscii(source)
    for i, b in enumerate(encoded):
        mem[as_syms.test_src_buf + i] = b
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD
    cpu.pc = as_syms.asm_src_test_entry
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError("assembly exceeded step limit")
    org = mem[as_syms.asm_org] | (mem[as_syms.asm_org + 1] << 8)
    size = mem[as_syms.asm_size] | (mem[as_syms.asm_size + 1] << 8)
    data = list(mem[org: org + size])

    # Look up symbol addresses from map file
    exports = {}
    in_exports = False
    for line in (BUILD / "asm_src_test.map").read_text().splitlines():
        if "Exports list by name" in line:
            in_exports = True
            continue
        if in_exports:
            if line.strip() == "":
                break
            for name, addr in re.findall(r"(\w+)\s+([0-9a-fA-F]{6})\s+\w+", line):
                exports[name] = int(addr, 16)

    sym_lookup_addr = exports["sym_lookup"]
    sym_name_zp = exports["sym_name"]
    sym_val_zp = exports["sym_val"]

    # Write symbol name as PETSCII NUL-terminated string at a scratch area
    scratch = 0x0300  # safe scratch area
    sym_pet = _petscii(sym)  # includes trailing NUL
    for i, b in enumerate(sym_pet):
        mem[scratch + i] = b

    # Set sym_name ZP pointer
    mem[sym_name_zp] = scratch & 0xFF
    mem[sym_name_zp + 1] = scratch >> 8

    # Call _sym_lookup: returns C=0 found (val in sym_val), C=1 not found
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD
    cpu.pc = sym_lookup_addr
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError("sym_lookup exceeded step limit")
    found = not (cpu.p & 1)  # C flag: 0 = found
    val = mem[sym_val_zp] | (mem[sym_val_zp + 1] << 8) if found else None
    return data, val


def test_local_label_value_after_branch(as_syms):
    """Regression: main.b must be at $8005, not $8004 (off-by-one in pass 0).

    Source layout:
      $8000: A2 14    ldx #20     (main:)
      $8002: CA       dex         (.l:)
      $8003: D0 FD    bne .l
      $8005: A9 55    lda #$55    (.b:)  ← must be $8005
      $8007: 60       rts
    """
    source = ".org $8000\nmain: ldx #20\n.l: dex\n  bne .l\n.b: lda #$55\n  rts"
    data, sym_val = _run_and_lookup(as_syms, source, "main.b")
    assert data == [0xA2, 0x14, 0xCA, 0xD0, 0xFD, 0xA9, 0x55, 0x60]
    assert sym_val == 0x8005, f"main.b should be $8005, got ${sym_val:04X}"


def test_label_after_imm(as_syms):
    """Check: is ldx #20 (2 bytes) causing the off-by-one?"""
    source = ".org $8000\nmain: ldx #20\n.b: rts"
    data, sym_val = _run_and_lookup(as_syms, source, "main.b")
    assert data == [0xA2, 0x14, 0x60]
    assert sym_val == 0x8002, f"main.b should be $8002, got ${sym_val:04X}"


def test_label_after_branch(as_syms):
    """Regression: define_label clobbered Y, corrupting line buffer.

    When a label and instruction share a line (.l: dex), the ':'
    restore after define_label wrote at the wrong Y offset on pass 0,
    overwriting the first chars of the mnemonic.  This caused wrong
    instruction sizes and wrong symbol values for subsequent labels.
    """
    source = ".org $8000\nmain: nop\n.l: dex\n  bne .l\n.b: rts"
    # $8000: EA nop, $8001: CA dex, $8002: D0 FD bne, $8004: 60 rts
    data, sym_val = _run_and_lookup(as_syms, source, "main.b")
    assert data == [0xEA, 0xCA, 0xD0, 0xFD, 0x60]
    _, sym_l = _run_and_lookup(as_syms, source, "main.l")
    assert sym_l == 0x8001, f"main.l should be $8001, got ${sym_l:04X}"
    assert sym_val == 0x8004, f"main.b should be $8004, got ${sym_val:04X}"


def test_label_after_two_imms(as_syms):
    """Check: two immediates before the label."""
    source = ".org $8000\nmain: ldx #20\n  lda #$55\n.b: rts"
    # $8000: A2 14, $8002: A9 55, $8004: 60
    data, sym_val = _run_and_lookup(as_syms, source, "main.b")
    assert data == [0xA2, 0x14, 0xA9, 0x55, 0x60]
    assert sym_val == 0x8004, f"main.b should be $8004, got ${sym_val:04X}"


# ── Direct asm_line calls (single-line REPL `.` command path) ───────────────
#
# asm_line owns its own KERNAL banking.  asm_assemble holds the KERNAL
# banked out across the source-pass batch (kernal_out=1), in which case
# asm_line's inner bank helpers short-circuit; the cases above all
# exercise that path.  These tests drive asm_line *directly* with
# kernal_out=0, exercising the bracketed bank path used by the REPL `.`
# command (repl.s::dot_assemble).
#
# Verifies the asm_line bridge's invariants:
#   - returns the correct byte count
#   - writes the correct bytes to *asm_out
#   - leaves $01 bit 1 = 1 (KERNAL banked back in)
#   - leaves I flag clear (interrupts re-enabled)
#   - leaves kernal_out untouched (still 0)


_AL_TEXT_BUF = 0x2400       # PETSCII text buffer (above test BSS, below heap)
_AL_OUT_BUF  = 0x3000       # output bytes land here
_AL_PC       = 0xC000       # pretend assembled PC


def _direct_asm_line(as_syms, text: str):
    """Call asm_line(text) directly.  Returns (n_bytes, output_bytes, p_after, port01_after, kernal_out_after)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)

    # Write PETSCII text into a buffer in main RAM.
    encoded = _petscii(text).rstrip(b'\x00') + b'\x00'  # NUL-terminated, no extras
    for i, b in enumerate(encoded):
        mem[_AL_TEXT_BUF + i] = b

    # Set ZP: asm_pc, asm_out
    mem[as_syms.asm_pc]     = _AL_PC & 0xFF
    mem[as_syms.asm_pc + 1] = (_AL_PC >> 8) & 0xFF
    mem[as_syms.asm_out]    = _AL_OUT_BUF & 0xFF
    mem[as_syms.asm_out + 1] = (_AL_OUT_BUF >> 8) & 0xFF

    # Pre-condition: kernal_out flag = 0 (single-line path, NOT a batch)
    mem[as_syms.kernal_out] = 0

    # Pre-condition: $01 bit 1 = 1 (KERNAL banked in), I flag = 0 (interrupts on)
    mem[0x01] = 0x37        # default 6510 port: KERNAL+BASIC+IO mapped
    cpu.p &= ~0x04          # clear I flag

    # Fake JSR: push sentinel return address
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD

    # Set A/X = text pointer, then call asm_line
    cpu.a = _AL_TEXT_BUF & 0xFF
    cpu.x = (_AL_TEXT_BUF >> 8) & 0xFF
    cpu.pc = as_syms.asm_line

    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError(f"asm_line direct call exceeded {_MAX_STEPS} steps")

    n = mem[as_syms.asm_len]
    out = bytes(mem[_AL_OUT_BUF : _AL_OUT_BUF + n])
    return n, out, cpu.p, mem[0x01], mem[as_syms.kernal_out]


class TestAsmLineDirect:
    """Drive asm_line directly with kernal_out=0 — REPL `.` command path."""

    def test_direct_lda_imm(self, as_syms):
        n, out, p, port01, kout = _direct_asm_line(as_syms, "lda #$42")
        assert n == 2
        assert out == bytes([0xA9, 0x42])
        # Bank state restored
        assert (port01 & 0x02) == 0x02, \
            f"$01 bit 1 not set after asm_line: ${port01:02X}"
        # Interrupts re-enabled
        assert (p & 0x04) == 0, \
            f"I flag still set after asm_line: ${p:02X}"
        # kernal_out flag untouched
        assert kout == 0, f"kernal_out clobbered: {kout}"

    def test_direct_sta_abs(self, as_syms):
        n, out, p, port01, kout = _direct_asm_line(as_syms, "sta $d020")
        assert n == 3
        assert out == bytes([0x8D, 0x20, 0xD0])
        assert (port01 & 0x02) == 0x02
        assert (p & 0x04) == 0
        assert kout == 0

    def test_direct_implied(self, as_syms):
        n, out, p, port01, kout = _direct_asm_line(as_syms, "rts")
        assert n == 1
        assert out == bytes([0x60])
        assert (port01 & 0x02) == 0x02
        assert (p & 0x04) == 0
        assert kout == 0

    def test_direct_error_restores_bank(self, as_syms):
        # Garbage mnemonic — asm_line should jmp asm_error, which must
        # also bank the KERNAL back in and re-enable interrupts.
        n, _out, p, port01, kout = _direct_asm_line(as_syms, "xyz")
        assert n == 0, "garbage mnemonic should error"
        assert (port01 & 0x02) == 0x02, \
            f"$01 bit 1 not set after asm_error: ${port01:02X}"
        assert (p & 0x04) == 0, \
            f"I flag still set after asm_error: ${p:02X}"
        assert kout == 0


# ── asm_assemble bank-state regression test ────────────────────────────────
#
# Regression: a previous attempt at asm_assemble's bank-out batch did
#
#     lda #1
#     sta kernal_out
#     jsr kernal_bank_out      ; ← short-circuited because kernal_out=1
#
# After kernal_bank_out was made symmetric (honours kernal_out like
# kernal_bank_in does), the call became a no-op when the flag was set
# first.  KERNAL stayed banked IN for both passes, every KDATA read
# returned ROM bytes, and source assembly produced "bad insn" for
# every line.  py65 didn't catch it because banking has no semantic
# effect there — KDATA tables sit at the same RAM addresses regardless
# of $01 bit 1.
#
# The witness: the test stub's ed_read_line OR's the live $01 into
# _bank_witness on every entry.  In a correct run, KERNAL is banked
# out for the duration of both passes, so every ed_read_line call
# sees $01 bit 1 = 0 and the witness retains 0 in bit 1.  If the
# bug regresses, every call sees $01 bit 1 = 1 and the witness OR's
# it in.

class TestAsmAssembleBankState:
    """Verify asm_assemble actually banks KERNAL out for the source passes."""

    def test_passes_run_banked_out(self, as_syms):
        cpu = MPU()
        mem = cpu.memory
        as_syms.load_into(mem)

        # Pre-set $01 to KERNAL-mapped state ($35 = the C64 default with
        # KERNAL+BASIC+IO).  asm_assemble must clear bit 1 before do_pass
        # runs; ed_read_line then witnesses bit 1 = 0 on every call.
        mem[0x01] = 0x35

        # Tiny source — three instructions are enough to call ed_read_line
        # several times across both passes.
        encoded = _petscii(".org $c000\n  lda #$42\n  sta $d020\n  rts")
        for i, b in enumerate(encoded):
            mem[as_syms.test_src_buf + i] = b

        cpu.sp = 0xFF
        mem[0x01FF] = 0xFF
        mem[0x01FE] = 0xFE
        cpu.sp = 0xFD
        cpu.pc = as_syms.asm_src_test_entry

        for _ in range(_MAX_STEPS):
            if cpu.pc == 0xFFFF:
                break
            cpu.step()
        else:
            raise TimeoutError("asm_assemble exceeded step limit")

        # Sanity: assembly succeeded.
        errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
        assert errors == 0, f"asm_assemble reported {errors} errors"

        # Bank witness: $01 at every ed_read_line call OR'd together.
        # If asm_assemble banked out correctly, bit 1 was 0 on every call,
        # so the witness has bit 1 = 0.  If it forgot to bank out, the
        # witness has bit 1 = 1.
        witness = mem[as_syms.bank_witness]
        assert (witness & 0x02) == 0, (
            f"asm_assemble did not bank KERNAL out during passes: "
            f"witness=${witness:02X} (bit 1 should be 0)"
        )

        # And after asm_assemble returns, $01 bit 1 must be set again.
        assert (mem[0x01] & 0x02) == 0x02, (
            f"asm_assemble did not bank KERNAL back in: "
            f"$01=${mem[0x01]:02X}"
        )

        # And kernal_out flag must be cleared on exit.
        assert mem[as_syms.kernal_out] == 0, \
            f"kernal_out flag not cleared on exit: {mem[as_syms.kernal_out]}"


# ── Segment tracking tests ───────────────────────────────────────────────────

def _run_segs(as_syms, source: str):
    """Run assembly and return (org, data, errors, seg_info).

    seg_info is a dict with min_pc and max_pc (exclusive).
    """
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)

    encoded = _petscii(source)
    for i, b in enumerate(encoded):
        mem[as_syms.test_src_buf + i] = b

    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD
    cpu.pc = as_syms.asm_src_test_entry

    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError(f"exceeded {_MAX_STEPS} steps")

    org    = mem[as_syms.asm_org] | (mem[as_syms.asm_org + 1] << 8)
    size   = mem[as_syms.asm_size] | (mem[as_syms.asm_size + 1] << 8)
    errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
    data   = list(mem[org : org + size])

    min_pc = mem[as_syms.min_pc] | (mem[as_syms.min_pc + 1] << 8)
    max_pc = mem[as_syms.max_pc] | (mem[as_syms.max_pc + 1] << 8)

    seg_info = {"min_pc": min_pc, "max_pc": max_pc}
    return org, data, errors, seg_info


class TestSegmentTracking:
    """Verify min_pc, max_pc, asm_org after assembly."""

    def test_single_org(self, as_syms):
        """Single .org block: min/max bracket the segment."""
        _, _, errors, seg = _run_segs(as_syms, ".org $c000\n  nop\n  rts")
        assert errors == 0
        assert seg["min_pc"] == 0xC000
        assert seg["max_pc"] == 0xC002

    def test_two_orgs(self, as_syms):
        """Two .org blocks: min = lowest, max = highest."""
        source = ".org $c000\n  nop\n.org $d000\n  lda #$42\n  rts"
        _, _, errors, seg = _run_segs(as_syms, source)
        assert errors == 0
        assert seg["min_pc"] == 0xC000
        assert seg["max_pc"] == 0xD003

    def test_asm_org_not_clobbered(self, as_syms):
        """asm_org reflects the first .org, not the last."""
        source = ".org $c000\n  nop\n.org $d000\n  rts"
        org, _, errors, _ = _run_segs(as_syms, source)
        assert errors == 0
        assert org == 0xC000, f"asm_org should be $C000, got ${org:04X}"

    def test_bas_implicit_org(self, as_syms):
        """'.bas' opens a segment at $0801."""
        source = ".bas\n  nop"
        _, _, errors, seg = _run_segs(as_syms, source)
        assert errors == 0
        assert seg["min_pc"] == 0x0801

    def test_t_org_scenario(self, as_syms):
        """.bas + two .org blocks — the t-org,s test case."""
        source = '.bas "hello"\n.org $1000\nmain:\n  lda #$55\n  rts\n.org $2000\ndata:\n  .db 1,2,3,4'
        _, _, errors, seg = _run_segs(as_syms, source)
        assert errors == 0
        assert seg["min_pc"] == 0x0801
        assert seg["max_pc"] == 0x2004

    def test_empty_org_suppressed(self, as_syms):
        """Consecutive .org with no code — min/max from non-empty segment."""
        source = ".org $c000\n.org $d000\n  nop"
        _, _, errors, seg = _run_segs(as_syms, source)
        assert errors == 0
        assert seg["min_pc"] == 0xD000
        assert seg["max_pc"] == 0xD001


# ── Kernel stack-depth measurement (B2) ────────────────────────
#
# The assembler pipeline (asm_src → asm_line → mode_parse →
# expr_eval → recursive descent) is documented as the deepest
# kernel call chain in the system; see userland_contract.md §
# Kernel stack budget.  The user contract is 64 bytes of
# headroom.  These tests fill the stack with a sentinel byte,
# run the worst-case assembly paths we can construct, then
# measure how deep the kernel actually pushed.  The watermark
# feeds the B3 runtime warning threshold and flags any future
# refactor that grows the chain past the contract.

SENTINEL = 0xA5


def _stack_watermark(cpu) -> int:
    """Return lowest stack address ($0100..$01FF) with a non-sentinel byte.

    The watermark represents the deepest point the stack reached
    during the run.  Higher = more headroom used.  (Addresses
    below watermark are untouched sentinel.)
    """
    for addr in range(0x0100, 0x0200):
        if cpu.memory[addr] != SENTINEL:
            return addr
    return 0x0200   # whole stack untouched


def _run_with_watermark(as_syms, source: str):
    """Run the two-pass assembler; return (errors, kernel_depth_bytes)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    encoded = _petscii(source)
    for i, b in enumerate(encoded):
        mem[as_syms.test_src_buf + i] = b

    # Fresh SP = $FF; fill entire stack page with sentinel except the
    # two bytes we're about to use for the fake return address.
    for addr in range(0x0100, 0x0200):
        mem[addr] = SENTINEL
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD

    cpu.pc = as_syms.asm_src_test_entry
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError(f"exceeded {_MAX_STEPS} steps")

    errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
    watermark = _stack_watermark(cpu)
    # Initial entry frame: 2 bytes for fake return address at $01FE/$01FF.
    # kernel_depth counts from the top of stack ($0200) down to watermark.
    kernel_depth = 0x0200 - watermark
    return errors, kernel_depth


class TestKernelStackDepth:
    """B2: characterise the assembler pipeline's stack usage and
    guard against future depth regressions.  These numbers are the
    stack eaten by asm_src → asm_line → mode_parse → expr_eval
    (recursive descent) — the deepest documented kernel path — when
    invoked from a fresh SP.  They DO NOT directly reflect the
    reg_sp-based user contract (userland_contract.md § Kernel stack
    budget), which measures kernel re-entry depth starting from
    main_loop's SP, not top-of-stack.

    The ceilings catch growth, not exact numbers.  The worst shape is
    a pending operator at every precedence level of every nesting
    level (8 stack bytes each on the c64: the operator engine's two
    return addresses and the left operand), not plain parentheses:
    the deepest 39-character line takes 200 B (test_deepest_line).
    """

    CEILING_TYPICAL = 80    # simple/realistic programs
    CEILING_DEEP    = 208   # the deepest line a source can hold
                            # (userland_contract.md § Kernel stack budget)
    DEEPEST_LINE = ".db 1+1*(1+1*(1*(1*(1*(1*(1*(1*(1*(1*(1"

    def test_trivial_source(self, as_syms):
        """Baseline: minimum-content assembly."""
        errors, depth = _run_with_watermark(as_syms, ".org $c000\n  rts")
        assert errors == 0
        assert depth < self.CEILING_TYPICAL, \
            f"trivial depth {depth} exceeds ceiling {self.CEILING_TYPICAL}"

    def test_realistic_program(self, as_syms):
        """A representative short program — typical user workload."""
        source = (
            ".cpu 6502\n"
            ".const chrout $ffd2\n"
            ".const border $d020\n"
            ".org $c000\n"
            "main:\n"
            "  lda #$07\n"
            "  sta border\n"
            "  ldx #0\n"
            ".lp:\n"
            "  lda msg,x\n"
            "  beq .done\n"
            "  jsr chrout\n"
            "  inx\n"
            "  bne .lp\n"
            ".done:\n"
            "  rts\n"
            "msg:\n"
            '  .str "hello, world!", 0\n'
        )
        errors, depth = _run_with_watermark(as_syms, source)
        assert errors == 0
        assert depth < self.CEILING_TYPICAL, \
            f"realistic depth {depth} exceeds ceiling {self.CEILING_TYPICAL}"

    def test_deep_nested_parens(self, as_syms):
        """Degenerate: plain 8-level paren nesting.  Exercises
        parse_expr → parse_primary recursion down to the literal."""
        expr = "(" * 8 + "42" + ")" * 8
        src  = f".org $c000\n  lda #<{expr}\n  rts"
        errors, depth = _run_with_watermark(as_syms, src)
        assert errors == 0, f"unexpected errors: {errors}"
        assert depth < self.CEILING_DEEP, \
            f"8-paren depth {depth} exceeds ceiling {self.CEILING_DEEP}"

    def test_deepest_line(self, as_syms):
        """The worst shape a source line can hold: LINE_MAX (39)
        characters of nesting with an operator pending at each level
        (testing.md, the worst-shape watermark).  The plain-paren test
        above never left an operator pending, which hid the operator
        engine's 8 bytes a pending operator (2026-11-26 sweep)."""
        assert len(self.DEEPEST_LINE) == 39
        _, depth = _run_with_watermark(as_syms, f".org $c000\n{self.DEEPEST_LINE}\n rts")
        assert 180 <= depth < self.CEILING_DEEP, depth

    @pytest.mark.parametrize("levels", [1, 3, 5, 8])
    def test_depth_scales_with_nesting(self, as_syms, levels):
        """Characterise: deeper nesting uses proportionally more
        stack.  Bounded by CEILING_DEEP for regression protection."""
        expr = "(" * levels + "42" + ")" * levels
        src  = f".org $c000\n  lda #<{expr}\n  rts"
        errors, depth = _run_with_watermark(as_syms, src)
        assert errors == 0
        assert depth < self.CEILING_DEEP, \
            f"levels={levels} depth={depth} exceeds ceiling {self.CEILING_DEEP}"


# ── Truncation warning (asm_src.md § Caveats) ──────────────────────────────
#
# The line buffer holds 39 characters + NUL.  ed_read_line returns X != 0
# when it dropped characters past the 39th; do_pass warns
# `;!<line>: truncated` exactly then.  A line of exactly 39 characters is
# read whole: no warning (pre-2026-11-18 the warning keyed on "length ==
# 39" and fired for it).  An earlier bug (fixed 2026-04-28) never warned:
# `txa` clobbered the saved length before the `cmp #39`.
#
# Witness: dev/asm_src_test_stub.s::log_open increments _warn_witness on
# every `log_open(LOG_WARN)` call.  Truncation is the only path that
# emits LOG_WARN inside asm_src; we can compare counts directly.

class TestTruncationWarning:
    """`;!N: truncated` fires exactly for lines longer than 39 characters."""

    def _assemble(self, as_syms, source):
        cpu = MPU()
        mem = cpu.memory
        as_syms.load_into(mem)
        encoded = _petscii(source)
        for i, b in enumerate(encoded):
            mem[as_syms.test_src_buf + i] = b
        cpu.sp = 0xFF
        mem[0x01FF] = 0xFF
        mem[0x01FE] = 0xFE
        cpu.sp = 0xFD
        cpu.pc = as_syms.asm_src_test_entry
        for _ in range(_MAX_STEPS):
            if cpu.pc == 0xFFFF:
                break
            cpu.step()
        else:
            raise TimeoutError(f"exceeded {_MAX_STEPS} steps")
        return mem[as_syms.warn_witness]

    @pytest.mark.parametrize("n,warnings", [(38, 0), (39, 0), (40, 1),
                                            (50, 1)])
    def test_warns_only_when_characters_were_dropped(self, as_syms, n,
                                                     warnings):
        """A comment line of n characters: 39 fit the buffer whole."""
        line = ";" + "x" * (n - 1)
        src = ".org $c000\n" + line + "\n  rts"
        assert self._assemble(as_syms, src) == warnings

    def test_two_long_lines_two_warnings(self, as_syms):
        """Two 40-char lines each fire."""
        line = ";" + "x" * 39
        src = ".org $c000\n" + line + "\n" + line + "\n  rts"
        assert self._assemble(as_syms, src) == 2


# ── Label length bound (assembler_syntax.md § Labels) ───────────────────────
#
# A label name is at most 23 characters (a local: after its dot); a longer
# one is `too long`, and an instruction whose operand expands (local
# references → scope.name) past the 57-character instruction buffer is
# `too long` too.  Before the bound, a long global plus a local overran
# _scope_name / _full_label / _expr_buf into the segment-tracking BSS.

_G23 = "abcdefghijklmnopqrstuvw"            # 23 chars
_G24 = _G23 + "x"                           # 24 chars


class TestLabelLength:

    def test_23_char_global_and_local_accepted(self, as_syms):
        src = f".org $c000\n{_G23}:\n.{_G23}: nop\n jmp .{_G23}"
        data, val = _run_and_lookup(as_syms, src, f"{_G23}.{_G23}")
        assert data == [0xEA, 0x4C, 0x00, 0xC0]
        assert val == 0xC000

    def test_24_char_global_is_too_long(self, as_syms):
        _, _, errors, seg = _run_segs(
            as_syms, f".org $c000\n{_G24}:\n.l: nop\n rts")
        assert errors >= 1
        assert seg == {"min_pc": 0xC000, "max_pc": 0xC002}

    def test_24_char_local_is_too_long(self, as_syms):
        _, _, errors, seg = _run_segs(
            as_syms, f".org $c000\n{_G23}:\n.{_G24}: nop\n rts")
        assert errors >= 1
        assert seg == {"min_pc": 0xC000, "max_pc": 0xC002}

    def test_long_global_is_not_defined(self, as_syms):
        _, val = _run_and_lookup(as_syms, f".org $c000\n{_G24}: rts", _G24)
        assert val is None

    def test_expanded_operand_too_long(self, as_syms):
        # 20-char scope, three local references: 3 × 23 + 5 > 48
        g = _G23[:20]
        _, _, errors, seg = _run_segs(
            as_syms, f".org $c000\n{g}:\n.ab: lda .ab+.ab+.ab\n rts")
        assert errors >= 1
        # the refused lda emits nothing (both passes); only rts remains
        assert seg == {"min_pc": 0xC000, "max_pc": 0xC001}

    def test_expanded_operand_that_fits(self, as_syms):
        g = _G23[:20]
        src = f".org $c000\n{g}:\n.ab: lda .ab+.ab\n rts"
        org, data, errors = _run(as_syms, src)
        assert errors == 0
        assert data == [0xAD, 0x00, 0x80, 0x60]


# ── No emission past $FFFF (asm_src.md § Emission, asm_line.md) ─────────────
#
# Output that would run past $FFFF used to wrap to $0000/$0001 — the
# CPU port on a C64.  asm_src refuses the bytes (`range`, once per
# line); asm_line (the REPL `.` path) refuses the instruction.

def _run_mem(as_syms, source):
    """Like _run, but also return the whole memory image."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    for i, b in enumerate(_petscii(source)):
        mem[as_syms.test_src_buf + i] = b
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD
    cpu.pc = as_syms.asm_src_test_entry
    mem[0x00], mem[0x01] = 0xA5, 0x35       # sentinels (bit 1 = banking)
    zp_before = [0xA5, 0x37]
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    else:
        raise TimeoutError
    errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
    return errors, mem, zp_before


class TestNoWrapPastFFFF:

    @pytest.mark.parametrize("src", [
        ".org $fffe\n nop\n nop\n nop",
        ".org $fffe\n lda $1234",
        ".org $ffff\n.dw $4242",
        ".org $fffe\n.res 4, $42",
        '.org $fffe\n.str "abcd"',
    ])
    def test_refused_and_cpu_port_untouched(self, as_syms, src):
        errors, mem, zp_before = _run_mem(as_syms, src)
        assert errors >= 1
        assert [mem[0], mem[1] | 2] == zp_before, "wrapped into $0000/$0001"

    def test_one_error_per_line(self, as_syms):
        errors, _, _ = _run_mem(as_syms, ".org $ffff\n.res 8, $42")
        assert errors == 1

    def test_org_after_wrap_emits_again(self, as_syms):
        errors, mem, _ = _run_mem(
            as_syms, ".org $ffff\n nop\n nop\n.org $c000\n rts")
        assert errors == 2                  # both nops: outside, wrapped
        assert mem[0xC000] == 0x60

    def test_wrap_does_not_reach_the_workspace(self, as_syms):
        # 2051 bytes from $FFFF: past the wrap, $0000-$07FF and then
        # $0800+ — the wrapped tail must not land in the workspace.
        errors, mem, _ = _run_mem(as_syms, ".org $ffff\n.res 2051, $42")
        assert errors == 1
        assert mem[0x0800] != 0x42


# ── Workspace guard (assembler_syntax.md § .org, asm_src.md § Emission) ─────
#
# Output lands only in the workspace, $0800 <= addr < clip_base (the
# bundle stub sets clip_base = $E000; production: the clipboard's base,
# the gap buffer's own when the clipboard is empty).

class TestWorkspaceGuard:

    def test_ends_at_workend(self, as_syms):
        errors, mem, _ = _run_mem(as_syms, ".org $dffd\n lda $1234")
        assert errors == 0
        assert list(mem[0xDFFD:0xE000]) == [0xAD, 0x34, 0x12]

    def test_straddling_workend_refused(self, as_syms):
        errors, mem, _ = _run_mem(as_syms, ".org $dffe\n lda $1234")
        assert errors == 1
        assert mem[0xE000] != 0x12

    @pytest.mark.parametrize("org", ["$e000", "$f100", "$07ff", "$0400", "$0002"])
    def test_outside_refused(self, as_syms, org):
        before = None
        errors, mem, _ = _run_mem(as_syms, f".org {org}\n.db $5a")
        assert errors == 1
        assert mem[int(org[1:], 16)] != 0x5A

    def test_workstart_accepted(self, as_syms):
        errors, mem, _ = _run_mem(as_syms, ".org $0800\n nop")
        assert errors == 0 and mem[0x0800] == 0xEA

    def test_pc_still_advances(self, as_syms):
        # nop at $07ff is refused, but x: is still $0800 and rts lands there
        errors, mem, _ = _run_mem(as_syms, ".org $07ff\n nop\nx: rts\n jmp x")
        assert errors == 1
        assert list(mem[0x0800:0x0804]) == [0x60, 0x4C, 0x00, 0x08]


def _asm_line_at(as_syms, text, addr):
    """asm_line(text) with asm_pc = asm_out = addr (the REPL `.` path)."""
    cpu = MPU()
    mem = cpu.memory
    as_syms.load_into(mem)
    enc = _petscii(text).rstrip(b"\x00") + b"\x00"
    for i, b in enumerate(enc):
        mem[_AL_TEXT_BUF + i] = b
    for zp in (as_syms.asm_pc, as_syms.asm_out):
        mem[zp] = addr & 0xFF
        mem[zp + 1] = addr >> 8
    mem[as_syms.kernal_out] = 0
    mem[0x01] = 0x37
    zp_before = list(mem[0:2])
    cpu.sp = 0xFF
    mem[0x01FF] = 0xFF
    mem[0x01FE] = 0xFE
    cpu.sp = 0xFD
    cpu.a = _AL_TEXT_BUF & 0xFF
    cpu.x = _AL_TEXT_BUF >> 8
    cpu.pc = as_syms.asm_line
    for _ in range(_MAX_STEPS):
        if cpu.pc == 0xFFFF:
            break
        cpu.step()
    return cpu.a, mem, zp_before


class TestAsmLineNoWrap:

    @pytest.mark.parametrize("text,addr", [
        ("lda #$42", 0xFFFF), ("lda $1234", 0xFFFE), ("lda $1234", 0xFFFF)])
    def test_wrapping_instruction_refused(self, as_syms, text, addr):
        n, mem, zp_before = _asm_line_at(as_syms, text, addr)
        assert n == 0
        assert list(mem[0:2]) == zp_before, "wrote the CPU port"

    def test_ending_at_ffff_accepted(self, as_syms):
        n, mem, _ = _asm_line_at(as_syms, "lda #$42", 0xFFFE)
        assert n == 2
        assert list(mem[0xFFFE:0x10000]) == [0xA9, 0x42]


# ── `.cpu` takes exactly the build's CPU set (assembler_syntax.md § .cpu) ──

import asm_dasm_runner as _R
_SETS = {c: set(_R.MT.CPU_SETS[c][1]) for c in ("6502", "6510")}      # the C64 builds


@pytest.mark.parametrize("name", ["6502", "6510", "65c02", "4510", "45gs02", "6503", "65c0"])
def test_cpu_directive_takes_the_build_set(cse_prg_per_cpu, name):
    """A member is taken and governs the lines after it (`lax` is the
    6510's); anything else is one error and the CPU the assembly
    started with stays.  `stz` is no word on either C64 set (the
    65C02's), one error at any CPU."""
    build = cse_prg_per_cpu[0].parent.name
    _, errors = _c64_assemble(cse_prg_per_cpu, f".cpu {name}\n.org $1000\nlax $12\nstz $12")
    taken = name in _SETS[build]
    cpu = name if taken else "6502"             # the REPL's (init_cse: asm_cpu 0)
    assert errors == (not taken) + (cpu != "6510") + 1


# ── The same guard on the production PRG (C64Emu) ───────────────────────────
#
# Real memory map: CSE's code sits above the source text, so `.org` at a
# CSE routine must not overwrite it (it used to, silently).

def _c64_assemble(cse_prg, source):
    """Insert `source` into a fresh editor buffer and run asm_assemble.
    Returns (emu, error count)."""
    from c64emu import C64Emu
    emu = C64Emu()
    emu.load_prg(*cse_prg)
    emu.init_cse(editor=True)
    emu.insert_text([0x0D if ch == "\n" else
                     (ord(ch) - 0x20 if "a" <= ch <= "z" else ord(ch))
                     for ch in source])
    emu.jsr(emu.sym("asm_assemble"), a=0x00, x=0x08, max_cycles=20_000_000)
    return emu, emu.a | (emu.x << 8)


class TestWorkspaceGuardC64:

    def test_org_over_cse_code_refused(self, cse_prg):
        from c64emu import C64Emu
        probe = C64Emu()
        probe.load_prg(*cse_prg)
        target = probe.sym("asm_assemble")
        emu, errors = _c64_assemble(
            cse_prg, f".org ${target:04x}\n nop\n nop\n rts")
        assert errors == 3
        assert list(emu.memory[target:target + 3]) == \
            list(probe.memory[target:target + 3])

    def test_workspace_output_written(self, cse_prg):
        emu, errors = _c64_assemble(cse_prg, ".org $1000\n lda #1\n rts")
        assert errors == 0
        assert list(emu.memory[0x1000:0x1003]) == [0xA9, 0x01, 0x60]


class TestPassZeroWritesNothing:
    """asm_src.md § Emission: pass 0 writes no byte — a line refused on
    pass 1 leaves its memory untouched (pass 0 used to write the
    instruction with its dummy operand there)."""

    def test_refused_line_leaves_memory(self, as_syms):
        errors, mem, _ = _run_mem(as_syms, ".org $1000\n lda nosuch")
        assert errors == 1
        assert list(mem[0x1000:0x1003]) == [0, 0, 0]


class TestSymbolTableFull:
    """assembler_syntax.md § Labels: a symbol that does not fit the
    table is `;?N: sym full` on pass 1 — it used to be reported only
    on pass 0, where errors are silent (300 labels: 0 errors)."""

    def test_each_dropped_label_is_an_error(self, as_syms):
        src = ".org $c000\n" + "\n".join(f"l{i:03d}:" for i in range(300))
        _, _, errors = _run(as_syms, src, max_steps=40_000_000)
        assert errors == 300 - 256          # 256 slots, no built-ins here

    def test_dropped_const_is_an_error(self, as_syms):
        src = "\n".join(f"l{i:03d}:" for i in range(256)) + "\n.const k 1"
        _, _, errors = _run(as_syms, src, max_steps=40_000_000)
        assert errors == 1


class TestCodeBeforeFirstOrg:
    """asm_src.md § asm_assemble: each pass starts at the default origin,
    so code before the first `.org` is laid out and emitted at the same
    addresses (pass 1 used to start at the first `.org` while labels
    kept their pass-0 addresses)."""

    def test_emitted_at_default_origin(self, as_syms):
        errors, mem, _ = _run_mem(as_syms, " nop\nx: jmp x\n.org $c000\n jmp x")
        assert errors == 0
        assert list(mem[0x0800:0x0804]) == [0xEA, 0x4C, 0x01, 0x08]
        assert list(mem[0xC000:0xC003]) == [0x4C, 0x01, 0x08]

    def test_asm_org_is_the_default_segment(self, as_syms):
        org, _, errors, seg = _run_segs(as_syms, " nop\n.org $c000\n rts")
        assert errors == 0
        assert org == 0x0800
        assert seg == {"min_pc": 0x0800, "max_pc": 0xC001}


class TestReplDotAfterSymbol:
    """symtab.md § KERNAL banking: on the REPL `.` path (asm_line with
    kernal_out = 0) a symbol operand must not bank the KERNAL back in —
    the opcode tables read afterwards live in RAM under it (C64Emu
    models the banking; the instruction used to come out wrong)."""

    @pytest.mark.parametrize("text,expect", [
        ("lda zz", [0xAD, 0x00, 0x10]),
        ("lda zz,x", [0xBD, 0x00, 0x10]),
        ("jmp (zz)", [0x6C, 0x00, 0x10]),
    ])
    def test_symbol_operand(self, cse_prg, text, expect):
        emu, errors = _c64_assemble(cse_prg, ".org $1000\nzz: rts")
        assert errors == 0
        data = [ord(c) - 0x20 if "a" <= c <= "z" else ord(c) for c in text] + [0]
        emu.memory[0x3000:0x3000 + len(data)] = data
        emu.write_word(emu.sym("asm_pc"), 0x2000)
        emu.write_word(emu.sym("asm_out"), 0x2000)
        emu.memory[emu.sym("kernal_out")] = 0
        emu.jsr(emu.sym("asm_line"), a=0x00, x=0x30)
        assert emu.a == len(expect)
        assert list(emu.memory[0x2000:0x2000 + len(expect)]) == expect


class TestCpuDirectiveScope:
    """assembler_syntax.md § .cpu: `.cpu` applies from its line on, the
    same on both passes, and asm_cpu is restored after the assembly
    (it used to stay changed for pass 1 from the start, and leak into
    the REPL)."""

    def _cpu_addr(self):
        from conftest import SymbolTable, _AS
        return SymbolTable(_AS.ensure().lbl)["asm_cpu"]

    def _run_cpu(self, as_syms, src, cpu):
        cpu_zp = self._cpu_addr()
        mpu = MPU()
        mem = mpu.memory
        as_syms.load_into(mem)
        for i, b in enumerate(_petscii(src)):
            mem[as_syms.test_src_buf + i] = b
        mem[cpu_zp] = cpu
        mpu.sp = 0xFF
        mem[0x01FF] = 0xFF
        mem[0x01FE] = 0xFE
        mpu.sp = 0xFD
        mpu.pc = as_syms.asm_src_test_entry
        for _ in range(_MAX_STEPS):
            if mpu.pc == 0xFFFF:
                break
            mpu.step()
        errors = mem[as_syms.asm_errors] | (mem[as_syms.asm_errors + 1] << 8)
        return errors, mem, mem[cpu_zp]

    def test_lines_above_use_the_start_cpu(self, as_syms):
        errors, mem, _ = self._run_cpu(
            as_syms, ".org $c000\n phy\n.cpu 65c02\n phy", cpu=0)
        assert errors == 1                     # the first phy only
        assert mem[0xC000] == 0x5A

    @pytest.mark.parametrize("name,errors", [("6502", 1), ("65c02", 0), ("6510", 2)])
    def test_the_cmos_mode_takes_its_set(self, as_syms, name, errors):
        """The CMOS mode is {6502, 65C02} (D-P4b-2): `.cpu 6510` is an
        error and the lines after it stay at the start CPU (6502), where
        `phy` is `;?cpu`; `lax` is no word in any of its CPUs."""
        got, _, _ = self._run_cpu(
            as_syms, f".cpu {name}\n.org $c000\n phy\n lax $12", cpu=0)
        assert got == errors + 1               # + the lax

    def test_cpu_restored_after_assembly(self, as_syms):
        errors, _, after = self._run_cpu(
            as_syms, ".cpu 65c02\n.org $c000\n phy", cpu=0)
        assert errors == 0
        assert after == 0


class TestSegPrintSave:
    """asm_src.md § Interface: seg_print_save prints the executable save
    line `AAAA:s "name" $BBBB` — lowest origin, project name (or "out"),
    inclusive end — and nothing when no byte was emitted."""

    def _print(self, cse_prg, source, project=None):
        emu, errors = _c64_assemble(cse_prg, source)
        assert errors == 0
        if project:
            name = emu.sym("cur_project_name")
            data = [ord(c) - 0x20 if "a" <= c <= "z" else ord(c) for c in project]
            emu.memory[name:name + len(data) + 1] = data + [0]
        emu.set_cursor(10, 0)
        emu.jsr(emu.sym("seg_print_save"))
        return emu

    def test_default_name(self, cse_prg):
        emu = self._print(cse_prg, ".org $1000\n nop\n rts")
        assert emu.screen_text(10) == '1000:s "out" $1001'
        assert emu.screen_text(11) == ""

    def test_project_name(self, cse_prg):
        emu = self._print(cse_prg, ".org $1000\n nop", project="demo")
        assert emu.screen_text(10) == '1000:s "demo" $1000'

    def test_spans_all_segments(self, cse_prg):
        emu = self._print(cse_prg, ".org $2000\n nop\n.org $1000\n.db 1,2")
        assert emu.screen_text(10) == '1000:s "out" $2000'

    def test_nothing_emitted_prints_nothing(self, cse_prg):
        emu = self._print(cse_prg, "; only a comment")
        assert emu.screen_text(10) == ""


class TestShadowWarningOnC64:
    """addr_mode.md § ACC vs label: the `;!a shadow` warning is printed
    with the KERNAL banked in — mode_parse runs banked out, and printing
    there used to call into the RAM under $FFF0 (crash → cse_recover)."""

    def test_assembles_and_warns(self, cse_prg):
        emu, errors = _c64_assemble(
            cse_prg, ".org $1000\n.const a $2000\n asl a\n nop")
        assert errors == 0
        assert list(emu.memory[0x1000:0x1002]) == [0x0A, 0xEA]
        text = [emu.screen_text(r) for r in range(25)]
        assert any(t.startswith(";!") and "shadow" in t for t in text), text


# ── A refused data value keeps the layout (TODO § Bugs › Both platforms,
#    fixed 2026-11-20): pass 1 reports it and still lays out its bytes,
#    as pass 0 counted them, and the line's later values follow ──────

class TestRefusedDataKeepsTheLayout:

    def test_a_refused_word_keeps_the_later_label(self, as_syms):
        errors, mem, _ = _run_mem(
            as_syms, ".org $c000\n jmp after\n.dw nosuch\nafter:\n rts")
        assert errors == 1
        assert list(mem[0xC000:0xC003]) == [0x4C, 0x05, 0xC0]
        assert mem[0xC005] == 0x60                  # where pass 0 put `after`

    def test_the_values_after_a_refused_one_are_laid_out(self, as_syms):
        errors, mem, _ = _run_mem(
            as_syms, ".org $c000\n.dw $1111, nosuch, $2222\n.db 7, nosuch, 9\n rts")
        assert errors == 2
        assert list(mem[0xC000:0xC002]) == [0x11, 0x11]
        assert list(mem[0xC004:0xC006]) == [0x22, 0x22]
        assert (mem[0xC006], mem[0xC008], mem[0xC009]) == (7, 9, 0x60)


# ── a forward zero-page pointer in a zero-page-only form (TODO § Bugs ›
#    Both platforms, fixed 2026-11-21) ────────────────────────────────

class TestForwardZeroPagePointer:

    @pytest.mark.parametrize("insn,code", [("lda (ptr),y", [0xB1, 0xFB]),
                                           ("sta (ptr),y", [0x91, 0xFB])])
    def test_a_forward_pointer_takes_the_zero_page_form(self, as_syms, insn, code):
        errors, mem, _ = _run_mem(
            as_syms, f".org $c000\n {insn}\n rts\n.const ptr $fb")
        assert errors == 0
        assert list(mem[0xC000:0xC003]) == code + [0x60]

    def test_a_forward_value_above_ff_is_still_refused(self, as_syms):
        errors, _, _ = _run_mem(as_syms, ".org $c000\n lda (ptr),y\n.const ptr $1234")
        assert errors == 1

    def test_jmp_indirect_x_forward_stays_absolute(self, as_syms):
        # (e,x) with a wide value is jmp ($nnnn,x) on the CMOS set only;
        # a plain forward (e) for jmp stays ($nnnn)
        errors, mem, _ = _run_mem(as_syms, ".org $c000\n jmp (vec)\nvec: .dw $c000")
        assert errors == 0
        assert list(mem[0xC000:0xC003]) == [0x6C, 0x03, 0xC0]


# ── a directive ends its line (TODO § Bugs › Both platforms, fixed
#    2026-11-21): trailing text is `bad val`, an open string `exp "` ──

class TestDirectiveEnd:

    @pytest.mark.parametrize("src", [
        ".org $c000\n.db 1 2", ".org $c000\n.db 1)", ".org $c000 junk",
        ".const k 5 6\n.org $c000", ".cpu 6502 junk\n.org $c000",
        ".org $c000\n.res 2 3", ".org $c000\n.align 2 junk",
        '.org $c000\n.str "ab" x', ".org $c000\n.dw $1234 5",
        '.bas "hi" junk'])
    def test_trailing_text_is_one_error(self, as_syms, src):
        errors, _, _ = _run_mem(as_syms, src)
        assert errors == 1

    @pytest.mark.parametrize("src", ['.org $c000\n.db "ab', '.org $c000\n.str "ab',
                                     '.bas "hi'])
    def test_an_open_string_is_one_error(self, as_syms, src):
        errors, _, _ = _run_mem(as_syms, src)
        assert errors == 1

    @pytest.mark.parametrize("src", [
        ".org $c000 ; origin\n.db 1, 2 ; bytes\n.db 3 ;c\n.dw 4  \n rts",
        ".cpu 6502 ; set\n.const k 5 ; k\n.org $c000\n.res 2 ; gap\n"
        '.align 2 ; a\n.str "ab" ; s\n.bas ; stub\n rts'])
    def test_comments_after_a_directive_are_fine(self, as_syms, src):
        errors, _, _ = _run_mem(as_syms, src)
        assert errors == 0

    @pytest.mark.parametrize("src", [".org $c000 // c\n rts", ".align 2 // a\n rts",
                                     ".cpu 6502 // c\n rts", "// note\n rts",
                                     "main: // note\n rts", " lda #1 // c\n rts"])
    def test_double_slash_is_no_comment(self, as_syms, src):
        """assembler_syntax.md: `;` is the only comment marker."""
        errors, _, _ = _run_mem(as_syms, src)
        assert errors == 1


@pytest.mark.parametrize("src", [".org $c000\n.res nosuch", ".org $c000\n.align nosuch",
                                 ".org $c000\n.res 2, nosuch"])
def test_res_align_with_a_symbol_defined_nowhere_is_one_error(as_syms, src):
    """TODO § Bugs (fixed 2026-11-21): reported once, on pass 0."""
    errors, _, _ = _run_mem(as_syms, src)
    assert errors == 1
