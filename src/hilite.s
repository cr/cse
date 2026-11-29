; hilite.s — syntax highlighting of screen rows (m65)
; Owner: doc/modules/hilite.md
;
; One lexer for the editor's source rows and the disassembler's rows: it
; reads a row's screen codes (bit 7 masked: the cursor, a selection) and
; writes each cell's colour from the theme's highlighting palette
; (screen.s's hl_pal) — hilite.md § The grammar.  Reading the screen,
; not the source, keeps it free of the gap buffer and of tabs (already
; expanded), and the colours match what is shown.  m65 only (the
; Makefile builds it for PLATFORM=m65).

        .setcpu "6502"
        .include "platform.inc"

        .export hl_row, hl_comment, hl_string, hl_keyword, hl_symbol, hl_number
        .export hl_plain

        .import _io_row_x                       ; cse_io.s
        .import hl_pal                          ; screen.s
        .importzp _io_scr, _io_col, scr_width   ; zp.s

; the palette's classes (screen.md § The highlighting palette)
CL_DEFAULT = 0
CL_LABEL   = 1
CL_KEYWORD = 2
CL_NUMBER  = 3
CL_STRING  = 4
CL_COMMENT = 5
CL_SYMBOL  = 6

; screen codes
SC_SPACE  = $20
SC_HASH   = $23
SC_LT     = $3C
SC_GT     = $3E
SC_QUOTE  = $22
SC_DOLLAR = $24
SC_PCT    = $25
SC_DOT    = $2E
SC_COLON  = $3A
SC_SEMI   = $3B

        .segment "BSS"
hl_kw:  .res 1                  ; the statement's first word seen
hl_beg: .res 1                  ; a token's first column
hl_end: .res 1                  ; _hl_paint's end
hl_x:   .res 1                  ; hl_row's row
hl_lim: .res 1                  ; the column the lex stops at

        .segment "CODE"

; ── hl_row — the colours of row X from column Y on, by the grammar
; (hilite.md), to column A (the text's end; WIDTH for the whole row);
; from A to the row's end the default colour.  Clobbers A, Y, _io_scr,
; _io_col.  X kept.
hl_row:
        sta hl_lim
        stx hl_x
        lda #0
        sta hl_kw
        jsr _io_row_x           ; _io_scr, _io_col at row X (Y kept)
@tok:   cpy hl_lim
        bcc @go
        sty hl_beg              ; the text's end: the rest the default
        ldy WIDTH
        lda #CL_DEFAULT
        jsr _hl_paint
        ldx hl_x
        rts
@go:    sty hl_beg
@peek:  jsr _hl_peek
        cmp #SC_HASH            ; a run of # < > joins the token after it
        beq @pre
        cmp #SC_LT
        beq @pre
        cmp #SC_GT
        bne @npre
@pre:   iny
        cpy hl_lim
        bcc @peek
        bcs @one_at             ; always: a prefix at the text's end
@npre:  cmp #SC_SPACE           ; a run of blanks, painted at once (most
        bne @nsp                ;   of a row is the padding after its text)
@sp:    iny
        cpy hl_lim
        bcs @one_at
        jsr _hl_peek
        cmp #SC_SPACE
        beq @sp
        bne @one_at             ; always
@nsp:   cmp #SC_SEMI
        beq @comment
        cmp #SC_QUOTE
        beq @string
        cmp #SC_DOLLAR
        beq @number
        cmp #SC_PCT
        beq @number
        jsr _hl_digit
        bcs @number
        cmp #SC_DOT
        beq @word
        jsr _hl_letter
        bcs @word
        iny                     ; anything else: one cell, the rest
@one_at:
        lda #CL_DEFAULT
        beq @paint              ; always
@comment:
        ldy hl_lim              ; to the text's end
        lda #CL_COMMENT
        bne @paint              ; always
@string:
        iny
@s:     cpy hl_lim               ; to the next quote, inclusive
        bcs @s_end
        jsr _hl_peek
        iny
        cmp #SC_QUOTE
        bne @s
@s_end: lda #CL_STRING
        bne @paint              ; always
@number:
        iny
@n:     cpy hl_lim               ; the letters and digits that follow
        bcs @n_end
        jsr _hl_peek
        jsr _hl_alnum
        bcc @n_end
        iny
        bne @n                  ; always
@n_end: lda #CL_NUMBER
        bne @paint              ; always
@word:
        iny
@w:     cpy hl_lim               ; letters, digits and dots
        bcs @w_kind
        jsr _hl_peek
        cmp #SC_COLON
        beq @label
        cmp #SC_DOT
        beq @w_more
        jsr _hl_alnum
        bcc @w_kind
@w_more:
        iny
        bne @w                  ; always
@label: iny                     ; the colon with it
        lda #CL_LABEL
        bne @paint              ; always
@w_kind:
        lda hl_kw               ; the statement's first word: a mnemonic
        bne @w_rest             ;   or a directive; a later one a symbol
        inc hl_kw
        lda #CL_KEYWORD
        bne @paint              ; always
@w_rest:
        tya                     ; one cell: a register (`,x`), the rest
        clc
        sbc hl_beg
        beq @one_at
        lda #CL_SYMBOL
@paint: jsr _hl_paint
        jmp @tok

; ── hl_comment / hl_string / hl_keyword / hl_symbol / hl_number /
; hl_plain — row X's cells from column A to Y-1 the comment / string /
; mnemonic / symbol / number / default (foreground) colour, no lexing (hilite.md: the monitor's bytes
; and an `m` row's characters; the HELP popup's parts of a line).
; Clobbers A, _io_scr, _io_col.  X, Y kept.
hl_plain:
        sta hl_beg
        lda #CL_DEFAULT
        beq _hl_span            ; always
hl_number:
        sta hl_beg
        lda #CL_NUMBER
        bne _hl_span            ; always
hl_keyword:
        sta hl_beg
        lda #CL_KEYWORD
        bne _hl_span            ; always
hl_symbol:
        sta hl_beg
        lda #CL_SYMBOL
        bne _hl_span            ; always
hl_string:
        sta hl_beg
        lda #CL_STRING
        bne _hl_span            ; always
hl_comment:
        sta hl_beg
        lda #CL_COMMENT
_hl_span:
        stx hl_x
        pha
        jsr _io_row_x           ; _io_scr, _io_col at row X (Y kept)
        pla
        jsr _hl_paint
        ldx hl_x
        rts

; ── _hl_paint — cells hl_beg .. Y-1 := hl_pal[A].  Y kept.  Clobbers A, X.
_hl_paint:
        tax
        lda hl_pal,x
        sty hl_end
        ldy hl_beg
@p:     cpy hl_end
        bcs @r
        FAR_STA _io_col
        iny
        bne @p                  ; always
@r:     rts

; ── _hl_peek — A = the screen code at Y, bit 7 masked.
_hl_peek:
        FAR_LDA _io_scr
        and #$7F
        rts

; ── _hl_alnum / _hl_letter / _hl_digit — C = 1 when A is a letter or a
; digit / a letter ($01-$1A, $41-$5A) / a digit ($30-$39).  A kept.
_hl_alnum:
        jsr _hl_digit
        bcs _hl_r
_hl_letter:
        cmp #$5B
        bcs _hl_no
        cmp #$41
        bcs _hl_r               ; $41-$5A
        cmp #$1B
        bcs _hl_no
        cmp #$01                ; $01-$1A: C = 1
        rts
_hl_digit:
        cmp #$3A
        bcs _hl_no
        cmp #$30                ; $30-$39: C = 1
_hl_r:  rts
_hl_no: clc
        rts
