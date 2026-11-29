; cse_io.s — Ultra-lean screen I/O library for CSE
; Owner: doc/modules/cse_io.md
;
; Screen I/O functions.  Single arg in A or A/X.
; Cursor position: IO_CX / IO_CY — the KERNAL's $D3 / $D6 on c64, CSE's
; own base-page cells on m65.  Call io_sync after changing IO_CY to
; tell the KERNAL.  m65: the geometry is run-time (io_geometry), the
; screen pointer far, in the screen's bank (doc/modules/cse_io.md).
;
; INVARIANT (c64): $CC must be 1 (KERNAL cursor disabled).  io_init
; enforces this.  All IRQ safety guarantees depend on it.

CSE_IO_S = 1                    ; platform.inc: the BSS geometry is defined here
        .include "platform.inc"
        .export io_init
        .export io_putc, io_repc, io_puts
        .export pet_to_scr, scr_to_pet
        .export io_puthex4, io_puthex2, io_putdec, io_putdec_pd
        .export io_utoa, dec_buf
        .export io_clear_eol
        .export io_getc, io_kbhit
        .export io_is_blank, io_is_tab
        .export io_sync
        .export io_blip
        .export scr_lo, scr_hi  ; shared row address tables (cse_io.md § RODATA)
        .export _io_scr_setup   ; shared row pointer setup (used by screen.s)
.ifdef PLATFORM_M65
        .export _io_row_x       ; the same for row X (hilite.s, help.s, screen.s)
.endif
.ifdef PLATFORM_M65
        .export io_geometry, io_kbd_flush, io_cse_keys
.endif

        .export dec_pow_lo, dec_pow_hi

        .importzp _io_tmp, _io_scr
.ifdef PLATFORM_M65
        .importzp _io_col, io_colour    ; zp.s (§ Colour on m65)
.endif

; ── BSS ─────────────────────────────────────────────────────
.segment "BSS"
dec_buf:  .res 6       ; io_utoa: 5-digit PETSCII decimal + NUL
.ifdef PLATFORM_M65
; the geometry beyond the base page's hot cells (io_geometry sets it)
        .export scr_height, scr_last_row, scr_ed_rows, scr_ed_last, scr_bank, scr_size
scr_height:     .res 1
scr_last_row:   .res 1          ; height - 1
scr_ed_rows:    .res 1          ; height - 3: the editor's source rows,
                                ; and its status row
scr_ed_last:    .res 1          ; height - 4: the editor's last source row
scr_bank:       .res 1          ; the screen's bank (4 in 80 x 50)
scr_size:       .res 2          ; width x height
.endif

; ── RODATA ──────────────────────────────────────────────────
.segment "RODATA"

.ifdef PLATFORM_C64                     ; m65: run-time tables — P2
scr_lo:
        .repeat 25, i
        .byte <(SCREEN + i * 40)
        .endrepeat
scr_hi:
        .repeat 25, i
        .byte >(SCREEN + i * 40)
        .endrepeat
.else
.segment "BSS"                          ; run-time tables, up to 50 rows,
scr_lo: .res 50                         ; filled by io_geometry
scr_hi: .res 50
.segment "RODATA"
.endif

; Powers of 10 (high→low): io_utoa's index is dec_buf's position
dec_pow_lo:     .byte <10000, <1000, <100, <10, <1
dec_pow_hi:     .byte >10000, >1000, >100, >10, >1

; ── CODE ────────────────────────────────────────────────────
.segment "CODE"

; ── io_init — must be called once at startup ──────────────────────────
; Disables KERNAL cursor ($CC=1).  All cse_io IRQ safety depends on this.
; m65: the KERNAL keeps its blink off for code started by SYS; the
; geometry is read (io_geometry, tail call).
io_init:
.ifdef PLATFORM_C64
        lda #1
        sta BLNSW               ; KERNAL cursor off — required invariant
        rts
.else
        ; fall through
.endif

.ifdef PLATFORM_M65
; ── io_geometry — the screen's geometry (cse_io.md § io_geometry) ───
; HOME HOME (out of a program's window), then SCRORG: A / Z the
; top-left address, X / Y the right column and bottom row (A1: not
; the book's width / height); the bank from the VIC-IV.  Fills the
; geometry cells and the row tables.  Clobbers A, X, Y, _io_tmp.
io_geometry:
        lda #$13                ; HOME
        KCALL CHROUT
        lda #$13                ; HOME again: the window is the screen
        KCALL CHROUT
        KCALL SCRORG
        stx scr_last_col
        inx
        stx scr_width
        sty scr_last_row
        iny
        sty scr_height
        dey
        dey
        dey
        sty scr_ed_rows         ; height - 3
        dey
        sty scr_ed_last         ; height - 4
        sta _io_tmp
        M45_TZA
        sta _io_tmp+1
        ldx #0
@row:   lda _io_tmp             ; row x at base + x * width
        sta scr_lo,x
        clc
        adc scr_width
        sta _io_tmp
        lda _io_tmp+1
        sta scr_hi,x
        adc #0                  ; C from the low byte's adc
        sta _io_tmp+1
        inx
        cpx scr_height
        bcc @row
        lda #<(COLOUR_FLAT >> 16) ; _io_col's upper bytes: the colour RAM
        sta _io_col+2
        lda #<(COLOUR_FLAT >> 24)
        sta _io_col+3
        lda _io_tmp             ; size = the end - the base
        sec
        sbc scr_lo
        sta scr_size
        lda _io_tmp+1
        sbc scr_hi
        sta scr_size+1
        lda VIC4_SCREEN_BANK
        sta scr_bank
        rts
.endif

; ── _io_scr_setup — set _io_scr to screen line address for IO_CY ───
; Clobbers A, X.
_io_scr_setup:
        ldx IO_CY
.ifdef PLATFORM_M65
_io_row_x:                      ; (row X: hilite.s's, help.s's)
.endif
        lda scr_lo,x
        sta _io_scr
.ifdef PLATFORM_M65
        sec                     ; the row's offset from the screen's start:
        sbc scr_lo              ;   its first colour RAM cell
        sta _io_col
.endif
        lda scr_hi,x
        sta _io_scr+1
.ifdef PLATFORM_M65
        sbc scr_hi              ; (C from the low byte's sbc)
        sta _io_col+1
.endif
        FAR_BANK_SCREEN _io_scr
        rts

; ── io_sync — update screen/color line pointers from cursor position ──
; Call after changing $D6 (io_cy) or $D3 (io_cx).
; Uses KERNAL PLOT to keep all internal state consistent,
; preventing the IRQ cursor blinker from corrupting pointers.
io_sync:
        ldx IO_CY
        ldy IO_CX
        clc                     ; CLC = set position
.ifdef PLATFORM_C64
        lda CPU_PORT            ; PLOT needs the KERNAL in, whatever the
        pha                     ;   caller's banking (cold code calls
        ora #$02                ;   newline with it out)
        sta CPU_PORT
        KCALL PLOT              ; KERNAL PLOT: sets $D1/$D2/$D3/$D6/$F3/$F4
        pla
        sta CPU_PORT
        rts
.else
        KJMP  PLOT              ; KERNAL PLOT: sets $D1/$D2/$D3/$D6/$F3/$F4
.endif

; ── pet_to_scr — PETSCII → screen code (pure function) ──────
; In:  A = PETSCII byte
; Out: A = screen code
; Clobbers: flags only
;
; CSE display mapping (lower/upper charset), 32-byte chunks:
;   $00-$1F -> $80-$9F    (ORA #$80)
;   $20-$3F -> $20-$3F    (identity)
;   $40-$5F -> $00-$1F    (A - $40)
;   $60-$7F -> $40-$5F    (A - $20)
;   $80-$9F -> $80-$9F    (identity)
;   $A0-$BF -> $60-$7F    (A - $40)
;   $C0-$FF -> $40-$7F    (A - $80)
pet_to_scr:
        cmp #$80
        bcs @ge80
        cmp #$40
        bcs @ge40
        cmp #$20
        bcc @or80              ; $00-$1F -> $80-$9F
                               ; $20-$3F unchanged
        rts

@or80:  ora #$80
        rts

@ge40:  cmp #$60
        bcc @sub40c            ; $40-$5F -> $00-$1F, C=0
        sbc #$20               ; $60-$7F -> $40-$5F, C=1
        rts

@sub40c:
        sbc #$3F               ; C=0 => A-$40
        rts

@ge80:  cmp #$A0
        bcc @done              ; $80-$9F unchanged
        cmp #$C0
        bcc @sub40s            ; $A0-$BF -> $60-$7F
        sbc #$80               ; $C0-$FF -> $40-$7F, C=1
        rts

@sub40s:
        sbc #$3F               ; C=0 => A-$3F-1 = A-$40
@done:  rts

; ── scr_to_pet — screen code → PETSCII (pure function) ──────
; In:  A = screen code (bit 7 must be stripped by caller)
; Out: A = PETSCII byte
; Clobbers: flags only
;
; Mapping (32-byte chunks):
;   $00-$1F -> $40-$5F    (ORA #$40, lowercase a-z)
;   $20-$3F -> $20-$3F    (identity, digits/punctuation)
;   $40-$5F -> $C0-$DF    (ORA #$80, uppercase A-Z)
;   $60-$7F -> $A0-$BF    (EOR #$C0, graphics; SHIFT+SPACE $A0)
scr_to_pet:
        cmp #$40
        bcs @ge40
        cmp #$20
        bcs @done              ; $20-$3F identity
        ora #$40               ; $00-$1F -> $40-$5F
@done:  rts
@ge40:  cmp #$60
        bcc :+
        eor #$C0               ; $60-$7F -> $A0-$BF: as typed (SHIFT+SPACE $A0)
        rts
:       ora #$80               ; $40-$5F -> $C0-$DF
        rts

; ── io_is_blank / io_is_tab — the source's white space ──────
; Z = 1 when A is white space: io_is_blank space, $A0 or $09 (the
; MEGA65's TAB); io_is_tab $A0 or $09.  A, X, Y kept (cse_io.md).
io_is_blank:
        cmp #$20 
        beq :+
io_is_tab:
        cmp #$A0
        beq :+
        cmp #$09
:       rts

; ── io_putc — write PETSCII char at cursor, advance ─────────
; A = PETSCII char
io_putc:
        jsr pet_to_scr         ; A = screen code
        tay
        jsr _io_scr_setup      ; preserves Y
        tya
        ldy IO_CX
        FAR_STA _io_scr
.ifdef PLATFORM_M65
        lda io_colour           ; the cell's colour (Z = Y still)
        M45_FAR_STA _io_col
.endif
        iny
        ; fall through to _col_clamp

; ── _col_clamp — clamp Y to the last column and store to IO_CX ─────
_col_clamp:
        cpy WIDTH
        bcc :+
        ldy LAST_COL
:       sty IO_CX
        rts

; ── io_repc — repeat PETSCII char at cursor, advance  ─────────
; A = PETSCII char, X = number of repetitions
; clobbers X, Y, _io_tmp
io_repc:
        cpx #0
        beq :+
        stx _io_tmp
@lp:    pha
        jsr io_putc
        pla
        dec _io_tmp
        bne @lp
:       rts

; ── io_puts — write NUL-terminated PETSCII string ───────────
; A/X = string pointer (A=lo, X=hi)
io_puts:
        sta _io_tmp
        stx _io_tmp+1
        FAR_BANK _io_tmp, BANK_CSE      ; a string in CSE's view
@loop:  ldy #0
        FAR_LDA _io_tmp
        beq @done
        jsr io_putc
        inc _io_tmp
        bne @loop
        inc _io_tmp+1
        bne @loop               ; always taken
@done:  rts

; ── io_puthex4 — write 4 hex digits ─────────────────────────
; A=lo, X=hi
io_puthex4:
        pha                     ; save lo byte
        txa                     ; A = hi byte
        jsr io_puthex2         ; print hi byte as 2 digits
        pla                     ; A = lo byte
        ; fall through to puthex2

; ── io_puthex2 — write 2 hex digits ─────────────────────────
; A = byte value
io_puthex2:
        pha                     ; save byte
        jsr _io_scr_setup
        pla
        pha                     ; save byte again
        lsr                     ; shift hi nibble down
        lsr
        lsr
        lsr
        ldy IO_CX
        jsr _hex_digit          ; hi nibble
        pla                     ; recover byte
        jsr _hex_digit          ; lo nibble
        jmp _col_clamp

; _hex_digit — the low nibble of A as a screen code ($30–$39, a–f
; $01–$06) at _io_scr + Y; Y + 1.  Clobbers A.
_hex_digit:
        and #$0F
        cmp #10
        bcc :+
        sbc #$39                ; a–f: borrows (C = 0), so the adc
:       adc #$30                ;   makes n − 9; 0–9: n + $30
        FAR_STA _io_scr
.ifdef PLATFORM_M65
        lda io_colour           ; the cell's colour (Z = Y still)
        M45_FAR_STA _io_col
.endif
        iny
        rts

; ── io_utoa — 16-bit unsigned to PETSCII decimal in dec_buf ──
;
; In:  A=lo, X=hi.  Call with:
;        CLC → skip leading zeros, return offset in A
;        SEC → pad leading zeros with spaces, return 0 in A
;
; Out: dec_buf = NUL-terminated PETSCII string
;      A = offset into dec_buf (0..4)
;
; Clobbers: X,Y,flags

io_putdec:
        clc
io_putdec_pd:
        jsr io_utoa            ; A = offset
        clc
        adc #<dec_buf
        pha
        lda #>dec_buf
        adc #0
        tax
        pla
        jmp io_puts

io_utoa:
        php                    ; save C flag for wrapper
        sta _io_tmp            ; dividend lo
        stx _io_tmp+1          ; dividend hi

        ; ── core: 5-digit conversion into dec_buf[0..4] ──
        ; Outer: X = the buf position 0..4, also the power's index
        ;        (dec_pow high→low: X=0→10000, X=4→1)
        ; Inner: Y counts digit value for each power of 10
        ldx #0
@pow:   ldy #0                 ; digit counter
@sub:   lda _io_tmp
        sec
        sbc dec_pow_lo,x
        pha                    ; tentative lo
        lda _io_tmp+1
        sbc dec_pow_hi,x
        bcc @done_digit        ; borrow → digit complete
        sta _io_tmp+1          ; commit hi
        pla
        sta _io_tmp            ; commit lo
        iny                    ; digit++
        bne @sub               ; always (digit ≤ 9)

@done_digit:
        pla                    ; discard tentative lo
        tya
        ora #'0'               ; A = PETSCII digit
        sta dec_buf,x          ; store digit
        inx                    ; next position and power
        cpx #5
        bcc @pow

        lda #0
        sta dec_buf,x          ; NUL terminator at [5]

        ; ── shared post-pass: replace leading '0' with ' ' ──
        ; X ends as first significant offset (or 4 for zero)
        ldx #$ff
@scan:  inx
        lda dec_buf,x
        cmp #'0'
        bne @found
        cpx #4
        beq @found
        lda #' '
        sta dec_buf,x
        bne @scan              ; always

@found: plp
        bcc @retx              ; CLC: return offset
        ldx #0                 ; SEC: padded → offset 0
@retx:  txa
        rts

; ── io_clear_eol — fill spaces from cursor to end of row ────
io_clear_eol:
        jsr _io_scr_setup
        ldy IO_CX
.ifdef PLATFORM_C64
        lda #$20                ; space screen code
.endif
@loop:  cpy WIDTH
        bcs @done
.ifdef PLATFORM_M65
        lda #$20                ; space screen code
.endif
        FAR_STA _io_scr
.ifdef PLATFORM_M65
        lda io_colour           ; and its colour (Z = Y still)
        M45_FAR_STA _io_col
.endif
        iny
        bne @loop               ; always (Y < 256)
@done:  rts

; ── io_getc — blocking keyboard read ────────────────────────
io_getc:
.ifdef PLATFORM_C64
        KCALL GETIN             ; KERNAL GETIN
        beq io_getc            ; loop until key pressed
        ldx #0
        rts
.else
        lda io_key              ; the lookahead first (io_kbhit)
        bne @got
@wait:  KCALL GETIN             ; macro, KERNAL buffer, typing queue
        beq @wait
@got:   ldx #0
        stx io_key
        rts                     ; TAB as $09, the real TAB (cse_io.md § io_getc)
.endif

; ── io_kbhit — non-blocking keyboard check ──────────────────
; A ≠ 0 when a key waits (m65: the key, kept in the lookahead; X is
; the KERNAL's).
io_kbhit:
.ifdef PLATFORM_C64
        lda NDX                 ; keyboard buffer count
        ldx #0
        rts
.else
        lda io_key
        bne @r
        KCALL GETIN             ; no KERNAL means peeks: take one, keep it
        sta io_key              ; (KCALL's PLA: Z from A)
@r:     rts                     ; Z from A, as IO_KBHIT's `lda NDX`

; ── io_cse_keys — SYSFLAGS for CSE (m65; PLAT_HYGIENE, _main) ───────
; Bits 5 (function keys raw, no BASIC macros) and 7 (Mega+Shift locked)
; set, the others kept (the book: preserve the reserved bits 0–3).
; Clobbers A.
io_cse_keys:
        sec
        KCALL SYSFLAGS          ; read
        ora #SYSFLAGS_CSE
        clc
        KJMP SYSFLAGS           ; write

; ── io_kbd_flush — drop every key waiting (m65; IO_KBD_FLUSH) ───────
; Out: A = 0.
io_kbd_flush:
        lda #0
        sta io_key
@drain: KCALL GETIN
        bne @drain
        rts
.endif

; ── io_blip — short audible reject blip ────────────────────
;
; Plays a brief triangle pulse on SID voice 1 as audible
; feedback for refused input (line cap, backspace into the
; left wall, cursor at a screen edge).
;
; The volume register ($D418) is written on every call and stays
; at 10 after it; user code that wants its own SID setup
; reinitializes.
;
; Clobbers: A, X.  Preserves Y.
.proc io_blip
        lda #$00
        sta SID_V1_FREQ_LO
        lda #$80                ; freq hi → ~2200 Hz
        sta SID_V1_FREQ_HI
        lda #10
        sta SID_VOL
        lda #$11                ; gate=1, triangle=1
        sta SID_V1_CTRL
        ; Gate on ~1 ms: 200 dex/bne are ~1000 cycles on the C64; at the
        ; MEGA65's 40 MHz (2-3 cycles a turn) 80 rounds of them.
.ifdef PLATFORM_M65
        lda #80
@round:
.endif
        ldx #200
@wait:  dex
        bne @wait
.ifdef PLATFORM_M65
        sec
        sbc #1
        bne @round
.endif
        lda #$00                ; gate=0
        sta SID_V1_CTRL
        rts
.endproc
