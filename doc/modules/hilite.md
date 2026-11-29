# hilite — Syntax highlighting of screen rows (m65)

**Template:** [module](../templates/module.md)

## Owned files

| File | Role |
|------|------|
| [`src/hilite.s`](../../src/hilite.s) | implementation |
| [`tests/integration/test_m65_hilite.py`](../../tests/integration/test_m65_hilite.py) | test contract |

Also in Tier X ([`tests/emulator/test_m65_flat.py`](../../tests/emulator/test_m65_flat.py), owned by repl.md): the same keys in xmega65 and M65Emu leave the same colour RAM (`d`, a source line in the editor); no attribute bit but bold (colours 16–31).

## Purpose

The m65 build colours the source in the editor and the disassembler's
rows by their syntax, and the monitor's bytes by what they are: the
hex bytes of a disassembly row and of an `m` row in the comment
colour, an `m` row's characters in the string colour.  hilite.s holds
the one lexer the syntax uses: it reads
a row **from the screen** — the screen codes the editor or the terminal
has just written — and writes each cell's colour from the theme's
highlighting palette ([screen.md § The highlighting palette](screen.md#the-highlighting-palette-m65)).
Reading the screen rather than the source keeps it free of the gap
buffer and of tabs (already expanded), and the colours always match
what is shown.  The c64 build has no highlighting and does not link
the module.

## Interface

### hl_row
**In:** X = a screen row; Y = the first column; A = the column the
text ends at (`scr_width` for a whole row).
**Out:** the colour RAM cells of row X from column Y to A, one class
each (§ The grammar), the colour `hl_pal[class]`; from A to the last
column the default class (the padding after the text).  The editor
passes the column its padding starts at, so the lexer never reads the
padding (in 80 columns most of a row): a RETURN that redraws the rows
below costs about 1.8× the drawing, not 3×.
**Clobbers:** A, Y, Z, `_io_scr`, `_io_col`, the module's BSS.  X kept.

The editor runs it on every source row it draws (from column 0); the
disassembler's rows — every one: `d`'s, the `.` echo's, the break
and step panels' — from the mnemonic's column, inside `emit_dot`
([repl.md](repl.md)), so the first word there is the mnemonic.  A row the
editor's scroll copies keeps its colours by a copy, not a second lex
(screen.s's `row_copy`): re-lexing every row on each scroll cost twice
the scroll in 80 × 50.

### hl_comment / hl_string / hl_keyword / hl_symbol / hl_number / hl_plain
**In:** X = a screen row; A = the first column; Y = the column after
the last.
**Out:** the colour RAM cells of row X from column A to Y−1 the
comment colour (`hl_comment`, `hl_pal[5]`), the string colour
(`hl_string`, `hl_pal[4]`), the mnemonics' (`hl_keyword`, `hl_pal[2]`),
the symbols' (`hl_symbol`, `hl_pal[6]`), the numbers' (`hl_number`,
`hl_pal[3]`) or the default, the foreground (`hl_plain`, `hl_pal[0]`);
no lexing.
**Clobbers:** A, Z, `_io_scr`, `_io_col`, the module's BSS.  X and Y kept.

`emit_dot` paints a disassembly row's hex bytes with `hl_comment`
before `hl_row` takes the instruction; `emit_mem` paints an `m` row's
bytes and its `;` with `hl_comment` and the characters after the `;`
with `hl_string` ([repl.md](repl.md)).  The address and the command
letter (`AAAA:.`, `AAAA:m`) stay in the foreground.  The HELP popup
paints each row of its window with `hl_plain` and each text line's
entries — a first token with `hl_keyword`
(a header's with `hl_number`), the other tokens with `hl_symbol` — and
its description with `hl_comment` ([help.md § The window](help.md#the-window)).

**State** — **BSS (5 bytes):** transient within a call: `hl_kw` (the
statement's first word seen), `hl_beg` (a token's first column),
`hl_end` (a painted run's end), `hl_x` (the row), `hl_lim` (the text's
end).
**Depends on:** cse_io (`_io_row_x`), screen (`hl_pal`), zp (`scr_width`),
zp (`_io_scr`, `_io_col`).

## The grammar

A row is read token by token; bit 7 (the cursor, a selection) is
ignored.  The classes are the palette's indices:

| Token | Starts with | Runs to | Class |
|---|---|---|---|
| comment | `;` (the assembler's only comment, [assembler_syntax.md](../assembler_syntax.md)) | the text's end | 5 comment |
| string | `"` | the next `"`, inclusive, or the end | 4 string |
| number | `$`, `%` or a digit | the last letter or digit | 3 number |
| word followed by `:` | a letter or `.` | the colon, inclusive | 1 label |
| the statement's first other word | a letter or `.` | the last letter, digit or `.` | 2 mnemonic, directive |
| any later word of two or more cells | a letter or `.` | as above | 6 symbol |
| any later word of one cell (a register: `,x`, `asl a`) | a letter or `.` | itself | 0 the rest |
| a run of `#`, `<` and `>` | `#`, `<` or `>` | the token that follows it, in that token's class (`#<$2233` a number, `#>foo` a symbol); before a blank or other punctuation, the rest | — |
| anything else (blanks, `,`, `(`, operators) | — | one cell | 0 the rest |

Letters are the screen codes `$01–$1A` and `$41–$5A`, digits
`$30–$39`.  So `main: lda #$01 ; go` is a label (`main:`), a mnemonic
(`lda`), the rest (a blank), a number (`#$01`) and a comment; `.org`
first on a line is a directive, `.loop:` a label, `jmp main.loop`'s
operand a symbol, `sta $d020,x`'s `x` the rest.  A one-letter symbol
(`ldx i`) reads as a register: the rest.  `//` is two `/`, the rest,
like any operator: `lda #1 // one` has no comment.

## Test contract

test_m65_hilite.py drives the real editor and the REPL on the m65
PRG: for each row it computes the expected classes from the row's
screen codes with a model of § The grammar, and checks every colour
cell against `hl_pal` — after loading a source, after typing, after the
view scrolls both ways, for `d`'s rows (their bytes the comment
colour) and the `.` echo, `m`'s rows (the bytes and the `;` the
comment colour, the characters the string colour, the address the
foreground) in 80 and 40 columns, the step
panel across a trace, a flat row, the editor's context strip and the
log lines — in 80 × 25 (the grammar does not depend on the width).  A
test pins the model itself to this document's examples.  It writes nine distinct
colours into `hl_pal` first, so a wrong class shows as a wrong colour
(the real palette has six classes in the foreground).

## Caveats

- The lexer knows no context beyond the row: a word continued from a
  long line is not, and the editor never wraps a line.
- Colours only: a row's text is never changed.
