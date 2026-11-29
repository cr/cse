; help.s — the HELP popup (m65)
; Owner: doc/modules/help.md
;
; HELP opens a bordered window, 40 columns wide and the screen's full
; height (centred in 80 columns), over the REPL or the editor, showing
; the cheat sheet of help_text.s (generated from src/help.txt); the
; cursor keys scroll it, HELP / ESC / RUN/STOP close it and the screen
; is as it was.  m65 only (the Makefile builds it for PLATFORM=m65).
;
; The text is the HELP segment, in the reserve 3.C000 (the CSE map shows
; the interface ROM there), read through a far pointer (help.md § Where
; it lives); the code and the window's labels are CSE's window's.

        .setcpu "6502"
        .include "platform.inc"

        .export help_popup

        .import help_text                               ; help_text.s
        .importzp HELP_LINES                            ;   (a count: < 256)
        .import screen_stash, screen_unstash            ; screen.s
        .import hl_pal                                  ;   (the palette)
        .import _io_row_x, io_getc, io_blip, scr_height ; cse_io.s
        .importzp scr_width, _io_scr, _io_col, rp_ptr

WIDE    = 40                    ; the window's columns
KEY_HELP = 132                  ; the keys as main.s's CH_* (decimal PETSCII)
KEY_ESC  = 27
KEY_STOP = 3
KEY_DOWN = 17
KEY_UP   = 145
KEY_HOME = 19
SC_TL   = $70                   ; the border: ┌ ┐ └ ┘ ─ │ (help.md § The window)
SC_TR   = $6E
SC_BL   = $6D
SC_BR   = $7D
SC_HL   = $40
SC_VL   = $5D
SC_SPACE = $20
CL_KEYWORD = 2                  ; hl_pal's classes (screen.md § The highlighting palette)
CL_NUMBER  = 3
CL_COMMENT = 5
CL_SYMBOL  = 6

.segment "BSS"
help_top:       .res 1          ; the first text line shown
help_max:       .res 1          ; the last value help_top may take
help_last:      .res 1          ; the window's last column
help_row:       .res WIDE       ; one window row, built before it is written
help_col:       .res WIDE       ;   its colours (put_row leaves the foreground)
help_len:       .res 1          ; help_draw: the line's length (0: a blank row)
help_split:     .res 1          ;   the index its description begins at, 38 none
help_new:       .res 1          ;   bit 7: the next token begins an entry;
                                ;   bit 6 with it: a section header's (the
                                ;   marker on its first code)

.assert HELP_LINES + 2 < 128, lderror, "help.s: help_top must stay below 128"

.segment "KCODE"                ; cold code (in the open on m65)

; ── help_popup — the window until a closing key (help.md § help_popup).
; Out: the screen as before; C = 1 when RUN/STOP closed it.
; Clobbers: A, X, Y, _io_scr, _io_col, rp_ptr, the DMA job, DIR_BUF.
help_popup:
        jsr screen_stash        ; the screen (and its colour) to DIR_BUF
        jsr col_clear           ; help_col the foreground
        lda scr_width
        lsr                     ; (C = 0: the width is even)
        adc #WIDE / 2 - 1
        sta help_last           ; 19 + width / 2: 39, or 59 in 80 columns
        lda #<(HELP_LINES + 2)  ; the lines that do not fit in the height - 2
        sec                     ;   shown
        sbc scr_height
        bcs :+
        lda #0                  ; all fit: no scrolling
:       sta help_max
help_home:                      ; the first line (HOME re-enters here)
        lda #0
        sta help_top
help_redraw:
        jsr help_draw
help_wait:                      ; waiting for a key (the tests stop here)
        IO_KBHIT
        beq help_wait
        jsr io_getc
        cmp #KEY_DOWN
        bne @up
        lda help_top
        cmp help_max
        bcs @blip               ; the last line shown already
        inc help_top
        bcc help_redraw         ; always (C = 0 from the compare)
@up:    cmp #KEY_UP
        bne @home
        lda help_top
        beq @blip               ; the first line shown already
        dec help_top
        bpl help_redraw         ; always (help_top < 128, the .assert)
@home:  cmp #KEY_HOME
        beq help_home
        cmp #KEY_STOP
        beq @shut               ; C = 1: RUN/STOP
        cmp #KEY_HELP
        beq @clc
        cmp #KEY_ESC
        bne help_wait           ; any other key: ignored
@clc:   clc
@shut:  php
        jsr screen_unstash      ; the screen back
        plp
        rts
@blip:  jsr io_blip
        jmp help_wait

; ── help_draw — the window, its text from line help_top.
; Clobbers A, X, Y, _io_scr, _io_col, rp_ptr.
help_draw:
        lda #<help_text         ; rp_ptr := line help_top (walk the lengths),
        sta rp_ptr              ;   a far pointer into the reserve
        lda #>help_text
        sta rp_ptr+1
        FAR_BANK rp_ptr, BANK_CSE
        ldx help_top
        beq @top
@walk:  jsr next_line
        dex
        bne @walk
@top:   ldx #SC_TR              ; the top border
        ldy #title - labels
        jsr bar
        lda help_top            ; " more " while lines are hidden above
        beq :+
        jsr bar_more
:       ldx #0
        jsr put_row
        inx                     ; the text: rows X = 1 .. height - 2
@row:   lda #SC_SPACE           ; │, a blank column, the line, spaces, │
        ldy #WIDE - 2
        sty help_split          ; no description until the line says one
@sp:    sta help_row,y
        dey
        bne @sp
        lda #SC_VL
        sta help_row
        sta help_row + WIDE - 1
        sty help_len            ; (Y = 0) a blank row; no header until
        lda #$80                ;   the line says one: the first token
        sta help_new            ;   begins an entry
        txa
        clc
        adc help_top            ; the line's number + 1
        cmp #<HELP_LINES + 1
        bcs @put                ; past the last line: a blank row
        FAR_LDA rp_ptr          ; (Y = 0) its length
        sta help_len
        beq @adv
@ch:    iny
        FAR_LDA rp_ptr
        bpl @st                 ; bit 7: a marker (help.md § The text) —
        and #$7F                ;   on the first code a header, later
        cpy #1                  ;   where the description begins
        bne @mark
        ror help_new            ; (C = 1) $C0: a header
        bmi @st                 ; always
@mark:  sty help_split
@st:    sta help_row + 1,y      ; from column 2
        cpy help_len
        bcc @ch
@adv:   jsr next_line
@put:   jsr colour_row          ; its colours (help.md § The window), the row
        inx
        inx
        cpx scr_height          ; while X + 1 < height - 1
        dex
        bcc @row
        ldx #SC_BR              ; the bottom border, row height - 1
        ldy #keys - labels
        jsr bar
        lda help_top            ; " more " while lines are hidden below
        cmp help_max
        bcs :+
        jsr bar_more
:       ldx scr_height
        dex
        bne put_row             ; always (X = height - 1)

; ── colour_row — help_col for the text row help_draw built (help.md
; § The window, Colours).  The command column — up to the description
; — holds entries, two or more blanks apart; an entry's first token is
; in the mnemonics' colour (a header's in the numbers'), its other
; tokens, a blank apart, in the symbols'; the description — from the
; marker's index to the line's end — in the comments'; the blanks, and
; a blank row, keep the foreground.  Then put_row.  Clobbers A, Y,
; _io_scr, _io_col; X kept.
colour_row:
        ldy #1                  ; Y = the text's index, from 1
@scan:  cpy help_split
        bcs @desc
        lda help_row + 1,y
        cmp #SC_SPACE
        bne @char
        cmp help_row,y          ; a blank after a blank: the next token
        bne @next               ;   begins an entry
        lda #$80
        sta help_new
        bne @next               ; always
@char:  lda help_row,y          ; after a blank: a token begins
        cmp #SC_SPACE
        bne @same
        lda hl_pal + CL_SYMBOL  ; an entry's other token
        bit help_new
        bpl @t
        lda hl_pal + CL_KEYWORD ; its first
        bvc @t
        lda hl_pal + CL_NUMBER  ; a header's
@t:     lsr help_new            ; the entry's next tokens other ones
        bpl @put                ; always (N = 0)
@same:  lda help_col,y          ; inside a token: the colour of its start
@put:   sta help_col + 1,y
@next:  iny
        bne @scan               ; always
@desc:  lda hl_pal + CL_COMMENT ; Y = help_split: the description, to
@d:     cpy help_len            ;   the line's end (none: 38 > the length)
        beq :+
        bcs put_row             ; the row with its colours
:       sta help_col + 1,y
        iny
        bne @d                  ; always

; ── put_row — help_row and its colours help_col to screen row X, its
; last cell at help_last (the window's cells alone: the screen beside
; it keeps its colours, help.md § The window); help_col the foreground
; again.
; Clobbers A, Y, _io_scr, _io_col; X kept.
put_row:
        jsr _io_row_x           ; _io_scr, _io_col at row X (X, Y kept)
        txa
        pha
        ldy help_last           ; Y = the window's last screen column
        ldx #WIDE - 1
@w:     lda help_row,x
        FAR_STA _io_scr
        lda help_col,x
        FAR_STA _io_col
        dey
        dex
        bpl @w
        pla
        tax
        ; fall through

; ── col_clear — help_col := the foreground (hl_pal's class 0).
; Clobbers A, Y.
col_clear:
        lda hl_pal
        ldy #WIDE - 1
@c:     sta help_col,y
        dey
        bpl @c
        rts

; ── next_line — rp_ptr past the line it points at.  Clobbers A, Y.
next_line:
        ldy #0
        FAR_LDA rp_ptr
        sec                     ; the length byte too
        adc rp_ptr
        sta rp_ptr
        bcc :+
        inc rp_ptr+1
:       rts

; ── bar — help_row := ─ between corner X (the last column) and the label
; at labels + Y (NUL-ended), which begins with the first corner.
; Clobbers A, X, Y.
bar:
        stx help_row + WIDE - 1
        lda #SC_HL
        ldx #WIDE - 2
@hl:    sta help_row,x
        dex
        bne @hl                 ; X = 0: the label from column 0
bar_label:
        lda labels,y
        beq @r
        sta help_row,x
        iny
        inx
        bne bar_label           ; always
@r:     rts

; ── bar_more — " more " ending one column before the right corner.
; Clobbers A, X, Y.
bar_more:
        ldx #WIDE - 1 - MORE_LEN
        ldy #more - labels
        bne bar_label           ; always

.segment "KDATA"
; The labels as screen codes (the lower/upper set), NUL-ended; a
; border's begins with its left corner.
labels:
title:  .byte SC_TL                                                     ; ┌
        .byte $20, $03, $13, $05, $20, $08, $05, $0C, $10, $20, 0        ; " cse help "
keys:   .byte SC_BL                                                     ; └
        .byte $20, $03, $12, $13, $12, $20, $13, $03, $12, $0F, $0C, $0C ; " crsr scroll
        .byte $20, $20, $08, $05, $0C, $10, $20, $03, $0C, $0F, $13, $05 ;   help close "
        .byte $20, 0
more:   .byte $20, $0D, $0F, $12, $05, $20                              ; " more "
MORE_LEN = * - more
        .byte 0
