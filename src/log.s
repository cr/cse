; ─────────────────────────────────────────────────────────────────────────────
; Owner: doc/modules/log.md
; log.s — Standardised logging API
;
; Owns the logging primitives used across the corpus:
;
;   log_open(Y = level)   — emit ";<level>" at cursor
;   log_close()           — clear rest of line, newline
;   log_open_puts(Y, A/X) — log_open + io_puts(content): the row stays open
;   log_line(Y, A/X)      — log_open_puts + log_close
;   log_err / log_warn / log_info   — convenience wrappers
;   puts_imm              — inline-string print target for the `puts` macro
;
; Three levels (constants in log.inc):
;   LOG_ERR  = '?'   →  ";?"   error
;   LOG_WARN = '!'   →  ";!"   warning
;   LOG_INFO = ' '   →  "; "   info
;
; Symmetric "enter anywhere, exit at col 0" contract: log_open (and
; info_line_head) auto-advance to a fresh row when IO_CX != 0, and
; log_close does `io_clear_eol + newline`.  Callers do NOT need to
; `jsr newline` before opening a log line — the wrappers handle both
; the handler-entry case (already at col 0) and the mid-line case
; (userland return, continuing progress indicator, etc.).
;
; All logging primitives live here.  disk.s / editor.s / asm_src.s /
; main.s / repl.s import from this module; no module above Layer 2
; reaches sideways for log-type output.
; ─────────────────────────────────────────────────────────────────────────────

        .setcpu "6502"
        .include "platform.inc"

        .export log_line, log_open, log_open_puts, log_close
        .export log_err, log_warn, log_info
        .export puts_imm
        .export seg_line, prg_line, free_line
        .export info_line, info_line_head, info_line_tail
.ifdef PLATFORM_M65
        .export info_bank
.endif

        .import io_putc, io_puts, io_puthex4, io_putdec_pd
        .import io_clear_eol, newline
        .import _io_scr_setup
        .importzp _io_scr
        .importzp rp_tmp, rp_ptr, rp_ptr2
        .importzp rp_addr, rp_cnt, rp_save2
        .importzp _info_mode
.ifdef PLATFORM_C64
        .importzp fk_chain
.else
        .import fk_chain                ; zp.s's BSS (zp.md)
        .import hl_pal, theme_fg        ; screen.s (§ The highlighting palette)
        .importzp io_colour             ; zp.s (cse_io.md § Colour on m65)
CL_LOG_ERR  = 7                         ; hl_pal's log classes
CL_LOG_WARN = 8
CL_LOG_INFO = 9
.endif
        .import str_free_suf, str_tag_prg

.include "log.inc"
.include "macros.inc"           ; `puts` macro (calls puts_imm below)

.ifdef PLATFORM_M65
.segment "BSS"
info_bank:      .res 1          ; the bank info_line_head writes before
                                ; the range (b.aaaa-bbbb); 0 but while
                                ; cmd_info writes its rows
INFO_INV_END    = 18            ; the inverted range: cols 7–17
.else
INFO_INV_END    = 16            ; cols 7–15
.endif

.segment "CODE"

; ── Convenience entry points ─────────────────────────────
; Avoid `ldy #LOG_*` at every call site.  A/X = content ptr.  Each
; `.byte $2C` (BIT abs) skips the next entry's `ldy #` — it reads
; $21A0 / $20A0, plain RAM (N, V, Z only).
log_err:
        ldy #LOG_ERR
        .byte $2C
log_warn:
        ldy #LOG_WARN
        .byte $2C
log_info:
        ldy #LOG_INFO
        ; fall through to log_line

; ═══════════════════════════════════════════════════════════
; log_line — complete log line
;   Y = level char, A/X = content string ptr
;   Clobbers: A, X, Y
; ═══════════════════════════════════════════════════════════
.proc log_line
        jsr log_open_puts
        jmp log_close
.endproc

; ── log_open_puts — log_open, then the string A/X; the row stays
; open (the caller adds to it and closes it).  Y = level char.
; Clobbers: A, X, Y (the string pointer waits on the stack across
; log_open).
log_open_puts:
        pha
        txa
        pha
        jsr log_open
        pla
        tax
        pla
        jmp io_puts

; ── log_open — open a log line at current cursor ─────────
; Y = level char
; Clobbers: A, X, Y, _io_scr (+ newline's when mid-line)
; Auto-advances to a fresh row when IO_CX != 0, so callers
; never need a defensive `jsr newline` before log_open.  Paired
; with log_close's clear-eol + newline, this gives the log family
; a symmetric "enter anywhere, exit at col 0" contract.
log_open:
        cpy #LOG_ERR            ; an error row ends a key chain (F1 / F2:
        bne :+                  ;   main.md § Layer 4)
        ldx #0
        stx fk_chain
:       tya                     ; park level char across newline
        pha
        lda IO_CX
        beq :+
        jsr newline
:
.ifdef PLATFORM_M65
        pla                         ; the row's colour by its level, after
        pha                         ;   the advance (log.md § log_open)
        ldx #CL_LOG_INFO
        cmp #LOG_ERR
        bne :+
        ldx #CL_LOG_ERR
:       cmp #LOG_WARN
        bne :+
        ldx #CL_LOG_WARN
:       lda hl_pal,x
        sta io_colour
.endif
        lda #';'
        jsr io_putc
        pla
        jmp io_putc

; ═══════════════════════════════════════════════════════════
; puts_imm — print an inline RODATA string pointer.
;
; Called by the `puts str` macro:
;     jsr puts_imm
;     .word str_label
;
; Reads the str pointer from the two bytes immediately after
; the jsr, advances the stacked return address past them, and
; tail-calls io_puts.
;
; ⚠ FOOTGUN: Clobbers rp_tmp (plus A, X, Y).  Callers that
;   need to preserve a pointer across a `puts` should park it
;   on the 6502 stack (pha/pla), NOT in rp_tmp — and NOT in
;   rp_tmp2, which is only 1 byte wide.
; ═══════════════════════════════════════════════════════════
puts_imm:
        pla                     ; rp_tmp = the jsr's last byte: the
        sta rp_tmp              ;   .word follows it
        clc
        adc #2
        tay
        pla
        sta rp_tmp+1
        adc #0
        pha                     ; the return address past the .word
        tya
        pha
        ldy #2
        lda (rp_tmp),y
        tax                     ; str hi
        dey
        lda (rp_tmp),y          ; str lo
        jmp io_puts

; ═══════════════════════════════════════════════════════════
; Range info line family — "; TAG  AAAA-BBBB NNNNNb [free]"
;
;   info_line       complete "; TAG  AAAA-BBBB desc" line
;                     rp_save2=inv, rp_ptr2=tag, rp_addr=lo,
;                     rp_cnt=hi, rp_ptr=desc
;   info_line_head  prefix "; TAG  AAAA-BBBB "
;   info_line_tail  optional highlight + pad + newline (log_close)
;   free_line       "; TAG  AAAA-BBBB NNNNNb free"  (cmd_info rows,
;                     highlight flag from _info_mode)
;   prg_line        "; prg  AAAA-BBBB NNNNNb"       (exclusive end
;                     convention; decrements rp_cnt then falls into
;                     seg_line)
;   seg_line        "; TAG  AAAA-BBBB NNNNNb"       (inclusive end;
;                     caller pre-loads rp_ptr2=tag, rp_save2=highlight)
;
; Callers: asm_src.s (seg_line), repl.s (prg_line, free_line, info_line).
; ═══════════════════════════════════════════════════════════

info_line:
        jsr info_line_head
        lda rp_ptr
        ldx rp_ptr+1
        jsr io_puts
        jmp info_line_tail

info_line_head:
        ldy #LOG_INFO           ; "; " on a fresh row (auto-advance
        jsr log_open            ;   if mid-line)

        ; print tag
        lda rp_ptr2
        ldx rp_ptr2+1
        jsr io_puts

        ; pad the tag to column 7: at least one space
@tpad:  lda #' '
        jsr io_putc
        lda IO_CX
        cmp #7
        bcc @tpad

.ifdef PLATFORM_M65
        lda info_bank           ; the range's bank: "b." (a digit)
        ora #'0'
        jsr io_putc
        lda #'.'
        jsr io_putc
.endif
        ; print lo-hi + space
        lda rp_addr
        ldx rp_addr+1
        jsr io_puthex4
        lda #'-'
        jsr io_putc
        lda rp_cnt
        ldx rp_cnt+1
        jsr io_puthex4
        lda #' '
        jmp io_putc

free_line:
        ; compute rp_save2 from _info_mode (0=highlight, 1=no highlight)
        lda _info_mode
        eor #1
        sta rp_save2
        jsr _range_core         ; head + "NNNNNb"
        puts str_free_suf       ; " free"
        jmp info_line_tail

prg_line:
        lda #<str_tag_prg
        sta rp_ptr2
        lda #>str_tag_prg
        sta rp_ptr2+1           ; (read by io_puts only: no bank)
        lda #0
        sta rp_save2
        ; convert exclusive end → inclusive
        lda rp_cnt
        bne :+
        dec rp_cnt+1
:       dec rp_cnt
        ; fall through to seg_line

seg_line:
        jsr _range_core
        ; fall through to info_line_tail

info_line_tail:
        lda rp_save2
        beq log_close           ; no highlight: pad and newline

        ; inv: set bit 7 on the range only (AAAA-BBBB, m65 b.AAAA-BBBB),
        ; on the cursor's row — the head's (nothing between moves it)
        jsr _io_scr_setup
        ldy #7
@inv_lp:
        FAR_LDA _io_scr
        ora #$80
        FAR_STA _io_scr
        iny
        cpy #INFO_INV_END
        bcc @inv_lp
        ; fall through: pad and newline (the cursor is past the range)

; ── log_close — close an open log line ───────────────────
; Clears to end of line, then advances to next row.
log_close:
        jsr io_clear_eol
.ifdef PLATFORM_M65
        lda theme_fg            ; the foreground again, before the advance
        sta io_colour
.endif
        jmp newline

; ── _range_core — info_line_head + right-aligned size + 'b' ──
_range_core:
        jsr info_line_head
        ; size = hi - lo + 1
        lda rp_cnt
        sec
        sbc rp_addr
        tay
        lda rp_cnt+1
        sbc rp_addr+1
        tax
        iny
        bne :+
        inx
.ifdef PLATFORM_M65
        beq @bank               ; X wrapped: a whole bank, 65536
.endif
:       tya
        sec                     ; right-aligned
        jsr io_putdec_pd
        lda #'b'
        jmp io_putc
.ifdef PLATFORM_M65
@bank:  puts str_bank_size
        rts

.segment "RODATA"
str_bank_size:  .byte "65536b", 0
.segment "CODE"
.endif
