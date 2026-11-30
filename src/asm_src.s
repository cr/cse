; asm_src.s — Two-pass source assembler
; Owner: doc/modules/asm_src.md
;
; Reads source from the editor gap buffer (ed_read_line).
; Pass 0: collect labels/constants, compute instruction sizes.
; Pass 1: resolve references, emit bytes.
;
; Internal calling convention:
;   expr_ptr  — the parse pointer: process_line walks the line with it
;               (expr.s's expr_skip_ws / expr_adv / expr_add_y), and a
;               directive's handler reads its arguments from it
;   _as_wsize — word size (1/2/4) for emit_data_bytes; .res/.align's
;               fill byte
;   asm_tmp/asm_tmp2 — .res/.align: the complement of the fill count
;               (_fill; expr_eval and _emit_byte leave them alone)

        .setcpu         "6502"
        .include "platform.inc"
        .include "macros.inc"

        .export         asm_assemble, asm_set_cpu, asm_abort
        .export         asm_org, asm_size, asm_errors
.ifdef PLATFORM_M65
        .export         asm_def_bank
.endif
        .export         seg_print_save
        .export         cpu_names, cpu_lookup           ; repl.s `u`

        .import         io_is_blank, pet_to_scr             ; cse_io.s
        .import         asm_line                            ; asm_line.s
        .import         asm_err_code, asm_pass              ; asm_err.s
        .import         expr_error_str, expr_eval, expr_fwd ; expr.s
        .import         expr_skip_ws, expr_adv, expr_add_y  ; expr.s
        .import         fold_char_a, is_ident               ; expr.s
.ifdef PLATFORM_M65
        .import         expr_eval32, expr_bank              ; expr.s
        .import         info_bank                           ; log.s
.endif
        .import         sym_define, sym_clear, sym_stamp, sym_fwd   ; symtab.s
SYM_P0 = $40                    ; symtab.s pass-0 stamp (symtab.md § Pass stamp)
        .import         kernal_bank_out, kernal_bank_in     ; mem.s
.ifdef PLATFORM_M65
        .import         far_write_ok                        ; mem.s: the emit gate
.endif
.ifdef PLATFORM_C64
        .importzp       kernal_out                          ; zp.s
.endif
        .import         io_puts, io_putc, io_putdec, io_puthex4, io_clear_eol, newline
        .import         io_utoa, dec_buf                    ; cse_io.s (newline: screen.s)
        .import         log_open, log_close, seg_line, puts_imm   ; log.s
        .importzp       rp_addr, rp_cnt, rp_save2                 ; zp.s
        .import         str_tag_org
        .import         define_ws_syms                             ; gap_buffer.s
        .import         ed_read_line, ed_read_rewind              ; gap_buffer.s
.ifdef PLATFORM_C64
        .importzp       cur_project_name           ; zp.s
.else
        .import         cur_project_name           ; zp.s's BSS (zp.md)
.endif
        .import         clip_base               ; gap_buffer.s — the workspace's bound = workend+1
        .importzp       rp_ptr2                 ; zp.s — scratch pointer (repl/info_line)
        .importzp       asm_pc, asm_out, asm_len, asm_cpu, asm_tmp, asm_tmp2
        .importzp       expr_ptr, expr_val, expr_wide
        .importzp       sym_name, sym_val, sym_wide

        .importzp _as_wsize

; ── Imports: strings.s ──────────────────────────────────────
        .import s_err_sep, s_bad_val, s_exp_name, s_sym_full, s_dup_sym
        .import s_exp_quot, s_bad_insn, s_fwd_ref, str_cpu_err
        .import s_save_s, s_save_q_sp, s_save_default, s_trunc
        .import s_too_long, str_range, err_overflow

; ── BSS (all reset by asm_assemble before each run) ─────────────────────
.segment "BSS"
asm_org:       .res 2          ; origin of the first segment
_def_org:      .res 2          ; default origin (A/X): every pass starts here
.ifdef PLATFORM_M65
asm_def_bank:  .res 2          ; in: the default origin's bank (0: a CPU address)
.endif
_cpu_save:     .res 1          ; caller's asm_cpu: each pass starts with it
asm_size:      .res 2          ; total bytes emitted
asm_errors:    .res 2          ; error count (pass 1 only)
_line_num:      .res 2
_line_buf:      .res LINE_MAX + 1
MAX_LABEL = 23                  ; label name chars (local: after the dot)
INSN_MAX  = 57                  ; _insn_buf text chars (+ NUL)
_scope_name:    .res MAX_LABEL+1        ; last global label (for .local expansion)
_full_label:    .res 2*MAX_LABEL+2      ; scratch: "scope.local"
_insn_out       = _full_label   ; asm_line output scratch (process_line)
_insn_buf:      .res INSN_MAX+1 ; instruction text for asm_line, locals expanded
_eb_idx:        .res 1          ; .bas string length
_eb_end:        .res 1          ; .bas: from the string's start past its close
_ib_idx:        .res 1          ; write index into _insn_buf
_as_q           = _eb_end       ; the operand copy's quote state (.bas's
                                ;   _eb_end is a directive's, never live here)

; ── Segment tracking (streaming during pass 1) ──────────────────────────
_seg_pc:        .res 2          ; start address of current segment
_min_pc:        .res 2          ; global lowest origin
_max_pc:        .res 2          ; global highest byte (exclusive)
_seg_open:      .res 1          ; non-zero if a segment is open
_pc_wrap:       .res 1          ; non-zero once asm_pc wrapped past $FFFF
_oor:           .res 1          ; non-zero: this line dropped a byte (range)
_org_set:       .res 1          ; non-zero after first .org on pass 0
_dir_errs:      .res 1          ; asm_errors (low) before a directive

; ═══════════════════════════════════════════════════════════════════════════
.segment "CODE"
; ═══════════════════════════════════════════════════════════════════════════

        .include "log.inc"      ; LOG_ERR / LOG_WARN / LOG_INFO

; ── _emit_byte ────────────────────────────────────────────────────────────
; Emit byte in A to (asm_pc) on pass 1; advance asm_pc+asm_size always.
; The single gate for every output byte — c64: only the workspace,
; WORKSTART <= asm_pc < clip_base, as bp_range_check; m65: the write
; guard (mem.s far_write_ok: not CSE's page, the DOS buffers, banks
; 2-3) — and never after a wrap past $FFFF (_pc_wrap).  Otherwise the byte is
; dropped and _oor set — do_pass reports `range` once for the line.
; An asm_pc wrap past $FFFF sets _pc_wrap.  Preserves A and X.
_emit_byte:
        ldy asm_pass
        beq @adv
        ldy _pc_wrap
        bne @oor
.ifdef PLATFORM_M65
        pha                     ; the write guard (mem.s far_write_ok,
        txa                     ;   memory_design.md § The write guard)
        pha
        ldx #asm_pc
        jsr far_write_ok
        pla
        tax
        pla
        bcc @ok
        bcs @oor
.else
        ldy asm_pc+1
        cpy #>WORKSTART
        bcc @oor                ; below the workspace
        cpy clip_base+1
        bcc @ok
        bne @oor                ; at/above the clipboard and the source text
        ldy asm_pc
        cpy clip_base
        bcc @ok
.endif
@oor:   ldy #1
        sty _oor
        bne @adv                ; always
@ok:    ldy #0
        FAR_STA asm_pc
@adv:   inc asm_pc              ; asm_pc and asm_size += 1
        bne :+
        inc asm_pc+1
        bne :+
        inc _pc_wrap            ; $FFFF → $0000: later bytes are refused
:       inc asm_size
        bne :+
        inc asm_size+1
:       rts

; ── _emit_word ────────────────────────────────────────────────────────────
; Emit 16-bit little-endian word from A (lo) / X (hi).
_emit_word:
        jsr _emit_byte          ; emit lo byte (A)
        txa
        jmp _emit_byte          ; emit hi byte

; ── _word_end ─────────────────────────────────────────────────────────────
; Z=1 iff A ends a word: NUL, white space ($20/$A0/$09) or ';'.  The
; flags on entry are A's load's (its NUL test).  Keeps A, X, Y.
_word_end:
        beq @r
        cmp #';'
        beq @r
        jmp io_is_blank
@r:     rts

; ── fold_block ─────────────────────────────────────────────────────────────
; Fold shifted letters in (sym_name)[0..Y-1] to $41-$5A in place.
; Y preserved.  Clobbers A.
.proc fold_block
        tya
        pha                     ; save original Y
        dey
@lp:    lda (sym_name),y
        jsr fold_char_a
        sta (sym_name),y
        dey
        bpl @lp
        pla
        tay                     ; restore Y
        rts
.endproc

; ── .db / .dw / .dd, emit_data_bytes ───────────────────────────────────────
; Emit comma-separated values from expr_ptr, _as_wsize bytes each (1 / 2
; / 4), low first; in .db also quoted strings (_str_body, raw).
d_db:   lda #1
        .byte $2C               ; BIT abs: skip the next lda
.ifdef PLATFORM_M65
d_dd:   lda #4
        .byte $2C               ; BIT abs: skip lda #2
.endif
d_dw:   lda #2
        sta _as_wsize
emit_data_bytes:
_edb_loop:
        jsr expr_skip_ws
        cmp #';'
        beq _edb_rts
        cmp #'"'
        bne @expr
        ldx _as_wsize           ; a quoted string only in .db
        dex
        bne @expr
        jsr _str_body           ; X = 0: raw
        bcc _edb_comma
        jmp _exp_quot_err       ; the line ends inside the string
@expr:
.ifdef PLATFORM_M65
        lda _as_wsize
        cmp #4
        bne :+
        jsr expr_eval32         ; .dd: any 32 bits
        jmp @rc
:
.endif
        jsr expr_eval
@rc:    ; .db/.dw size is value-independent: every arg occupies
        ; exactly _as_wsize bytes whether the expression resolves
        ; or not.  Pass 0 ignores the rc; pass 1 reports a refused
        ; value and still lays out its _as_wsize bytes (whatever
        ; expr_val holds), so the layout pass 0 counted holds and the
        ; line's later values follow.
        ldy asm_pass
        beq @emit               ; pass 0: any rc → advance PC
        cmp #2
        bcs @bad                ; no `.db` range check on top of it
        ldx _as_wsize           ; .db on pass 1: the value must fit a
        dex                     ; byte, $00xx or -128..-1 ($FF80..)
        bne @emit
        ldx expr_val+1
        beq @emit
        inx
        bne @ovfl
        bit expr_val
        bmi @emit
@ovfl:  lda #<err_overflow      ; reported; the low byte is still
        ldx #>err_overflow      ; emitted so the layout does not move
        bne @err
@bad:   lda #<s_bad_val
        ldx #>s_bad_val
@err:   jsr emit_error
@emit:  ldx #0                  ; _as_wsize bytes, low first
:       lda expr_val,x
        jsr _emit_byte          ; (preserves X)
        inx
        cpx _as_wsize
        bne :-
_edb_comma:
        jsr expr_skip_ws
        cmp #','
        bne _edb_rts
        jsr expr_adv
        jmp _edb_loop
_edb_rts:
        rts

; ── .str / .scr ────────────────────────────────────────────────────────────
; A quoted string, raw (.str) or as screen codes (.scr), then .db's list.
d_str:  ldx #0                  ; no screen-code conversion
        .byte $2C               ; BIT abs: skip ldx #1
d_scr:  ldx #1                  ; convert to screen codes
        lda #1
        sta _as_wsize           ; the list after the string: .db's
        ldy #0
        lda (expr_ptr),y
        cmp #'"'
        bne :+
        jsr _str_body
        bcc _edb_comma
:       jmp _exp_quot_err

; ── _str_body ──────────────────────────────────────────────────────────────
; The quoted string at expr_ptr (on its opening quote), each byte through
; _emit_byte: raw (X = 0) or as the screen code CSE writes the character
; with (X ≠ 0; cse_io.md § pet_to_scr, assembler_syntax.md § .scr).
; C=0: expr_ptr past the closing quote.  C=1: the line ends inside the
; string (expr_ptr on the NUL).  Keeps X.
_str_body:
@lp:    jsr expr_adv
        ldy #0
        lda (expr_ptr),y
        beq @open
        cmp #'"'
        beq @close
        cpx #0
        beq @raw
        jsr pet_to_scr          ; A = the screen code
@raw:   jsr _emit_byte
        jmp @lp
@close: clc
        jmp expr_adv            ; past the closing quote
@open:  sec
        rts

; ── _eval_strict ───────────────────────────────────────────────────────────
; expr_eval for a value that sizes pass 0 (.res's count and fill,
; .align's boundary).  C=0: expr_val.  Else the directive is abandoned —
; the return goes to its caller — and the error reported: an undefined
; symbol (a forward reference on pass 0) is `fwd ref` even on pass 0
; (_vocal_fwd_err, counted); on pass 1 the symbol is defined, so the
; value is used — the assembly has already failed (asm_src.md § Design).
; Other errors follow the silent-pass-0 / vocal-pass-1 convention.
_eval_strict:
        jsr expr_eval
        cmp #2
        bcs :+
        rts
:       tax
        pla                     ; abandon the directive
        pla
        cpx #5                  ; ERR_UNDEFINED?
        beq _vocal_fwd_err
        jmp _bad_val_err

; ── _vocal_fwd_err ─────────────────────────────────────────────────────────
; `fwd ref` on pass 0 too: asm_pass is 1 for the emit_error call.  On
; pass 1 nothing — reported and counted on pass 0 already (a symbol
; defined nowhere too) — but the directive counts as having reported,
; so process_line's line-end check leaves the rest of the line alone
; (`.res nosuch, 1` is one error).
_vocal_fwd_err:
        lda asm_pass
        bne @p1
        inc asm_pass
        jsr _fwd_ref_err
        dec asm_pass
        rts
@p1:    dec _dir_errs           ; asm_errors no longer matches it
        rts

; ── emit_align ─────────────────────────────────────────────────────────────
; .align boundary   In: expr_ptr = operand start
; The pad is (-pc) mod b: x = pc - 1 - k*b, the first such value below
; 0, is its complement — _fill's count form.
emit_align:
        jsr _eval_strict        ; the boundary
        lda expr_val
        ora expr_val+1
        bne :+
        jmp _bad_val_err        ; .align 0
:       lda asm_pc
        clc
        sbc #0                  ; x = pc - 1
        sta asm_tmp
        lda asm_pc+1
        sbc #0
        sta asm_tmp2
        bcc @pad                ; pc = 0: x = -1, no pad
@mod:   lda asm_tmp             ; x -= b until it borrows
        sbc expr_val
        sta asm_tmp
        lda asm_tmp2
        sbc expr_val+1
        sta asm_tmp2
        bcs @mod
@pad:   lda #0                  ; the pad is $00
        sta _as_wsize
        beq _fill               ; always

; ── emit_reserve ───────────────────────────────────────────────────────────
; .res count [,fill]  In: expr_ptr = operand start
emit_reserve:
        jsr _eval_strict        ; the count
        lda expr_val
        eor #$FF
        sta asm_tmp             ; ~count: _fill counts it up to 0
        lda expr_val+1
        eor #$FF
        sta asm_tmp2
        lda #0
        sta _as_wsize           ; fill = 0 (default)
        jsr expr_skip_ws
        cmp #','
        bne _fill
        jsr expr_adv
        jsr _eval_strict        ; the fill
        lda expr_val
        sta _as_wsize           ; fill byte
; _fill — emit _as_wsize while asm_tmp/asm_tmp2, counted up, stays
; below 0 (the complement of the count)
_fill:
@lp:    inc asm_tmp
        bne :+
        inc asm_tmp2
        beq @r
:       lda _as_wsize
        jsr _emit_byte
        jmp @lp
@r:     rts

; ── The build's CPU set (build_system.md § Builds and CPU sets) ────────────
; Each member: its asm_cpu value, its name, NUL; $FF ends the list.
; `.cpu` and the REPL's `u` accept exactly these names.  The directive
; names follow in the same format (name_lookup).
.segment "RODATA"
cpu_names:
        .byte 0, "6502", 0
.ifdef CPU_6510
        .byte 1, "6510", 0
.endif
.ifdef CPU_65C02
        .byte 2, "65c02", 0
.endif
.ifdef CPU_45GS02
        .byte 3, "4510", 0
        .byte 4, "45gs02", 0
.endif
        .byte $FF
; The directives (assembler_syntax.md § Directives): each its handler's
; index into _dir_lo / _dir_hi, its name, NUL.
_dir_names:
        .byte 0, "align", 0, 1, "bas", 0, 2, "cpu", 0, 3, "const", 0
        .byte 4, "db", 0, 5, "dw", 0, 6, "org", 0, 7, "res", 0
        .byte 8, "str", 0, 9, "scr", 0
.ifdef PLATFORM_M65
        .byte 10, "dd", 0       ; 32-bit words (assembler_syntax.md)
.endif
        .byte $FF
_dir_lo:
        .lobytes emit_align-1, d_bas-1, set_cpu-1, d_const-1, d_db-1
        .lobytes d_dw-1, d_org-1, emit_reserve-1, d_str-1, d_scr-1
.ifdef PLATFORM_M65
        .lobytes d_dd-1
.endif
_dir_hi:
        .hibytes emit_align-1, d_bas-1, set_cpu-1, d_const-1, d_db-1
        .hibytes d_dw-1, d_org-1, emit_reserve-1, d_str-1, d_scr-1
.ifdef PLATFORM_M65
        .hibytes d_dd-1
.endif
.segment "CODE"

; ── cpu_lookup / name_lookup ───────────────────────────────────────────────
; In: expr_ptr → a word; name_lookup: X = the table's offset from
; cpu_names.  Out: C = 0, A = the entry's value and Y = the name's length
; when the word (ended by NUL, whitespace or ';') is a name of the table;
; else C = 1.  cpu_lookup: the build's CPU set.  Clobbers X, Y, asm_tmp.
cpu_lookup:
        ldx #0
name_lookup:
@entry: lda cpu_names,x
        bmi @none               ; $FF: no entry has that name
        sta asm_tmp
        ldy #0
@char:  inx
        lda cpu_names,x
        beq @name_end
        cmp (expr_ptr),y
        bne @skip
        iny
        bne @char
@name_end:
        lda (expr_ptr),y        ; the word must end with the name
        jsr _word_end
        beq @hit
        dex                     ; (X on the NUL: @skip stops there)
@skip:  inx                     ; to the name's NUL
        lda cpu_names,x
        bne @skip
        inx                     ; past it: the next entry
        bne @entry
@hit:   lda asm_tmp
        clc
        rts
@none:  sec
        rts

; ── set_cpu ────────────────────────────────────────────────────────────────
; `.cpu NAME` (assembler_syntax.md § .cpu): a member of the build's set.
set_cpu:
        jsr cpu_lookup
        bcs _bad_val_err
        sta asm_cpu
        jmp expr_add_y          ; past the name (the line's end check follows)

; ── process_directive ──────────────────────────────────────────────────────
; expr_ptr = first char of keyword (after '.').
; The word must be one of _dir_names exactly, ending at whitespace, ';'
; or NUL (assembler_syntax.md § Directives).  expr_ptr is set past it and
; its blanks, and the handler entered through _dir_lo/_dir_hi (RTS
; dispatch); it returns to our caller.  An unknown word is `bad insn`.
process_directive:
        ldx #_dir_names-cpu_names
        jsr name_lookup
        bcs _bad_insn_err       ; unknown directive
        jsr expr_add_y          ; past the name
        jsr expr_skip_ws        ; to the arguments
        ldx asm_tmp             ; the directive's index
        lda _dir_hi,x
        pha
        lda _dir_lo,x
        pha
        rts

; ── _sym_def — a user symbol's sym_define (labels, .const; by jmp) ─────────
; C=1 is `sym full`; sym_fwd = 0, the name already defined in this pass, is
; `dup sym` (assembler_syntax.md § Labels, One definition; the later value
; stays, the assembly has failed).
_sym_def:
        jsr sym_define
        bcs _sym_full_err
        lda sym_fwd
        beq _dup_sym_err
        rts

; ── The error tails ────────────────────────────────────────────────────────
; Each loads its message and enters emit_error: reached by jmp (a tail
; call — emit_error's rts returns to the handler's caller) or by jsr
; (returns to the handler).  A message's high byte is never 0.
_bad_insn_err:                  ; bad insn: a syntax error, an unknown directive
        lda #<s_bad_insn
        ldx #>s_bad_insn
        bne emit_error
_exp_quot_err:                  ; exp ": a string directive without its quote
        lda #<s_exp_quot
        ldx #>s_exp_quot
        bne emit_error
_exp_name_err:                  ; exp id: a missing or malformed name
        lda #<s_exp_name
        ldx #>s_exp_name
        bne emit_error
_too_long_err:                  ; too long: a label over MAX_LABEL, an
        lda #<s_too_long        ;   instruction text over INSN_MAX
        ldx #>s_too_long
        bne emit_error
_bad_val_err:                   ; bad val: a directive's value
        lda #<s_bad_val
        ldx #>s_bad_val
        bne emit_error
_fwd_ref_err:                   ; fwd ref
        lda #<s_fwd_ref
        ldx #>s_fwd_ref
        bne emit_error
_dup_sym_err:                   ; dup sym: a name defined twice
        lda #<s_dup_sym
        ldx #>s_dup_sym
        bne emit_error
_sym_full_err:                  ; sym full
        lda #<s_sym_full
        ldx #>s_sym_full
        ; fall through

; ── emit_error ─────────────────────────────────────────────────────────────
; Print error on pass 1 and increment error count.
;   In: A/X = PETSCII message pointer
emit_error:
        ldy asm_pass
        beq _log_rts            ; pass 0: silent, not counted
        inc asm_errors
        bne :+
        inc asm_errors+1
:       ldy #LOG_ERR
; _log_msg — the line `;?N: msg` (Y = LOG_ERR) or `;!N: msg` (LOG_WARN),
; N the line number.  In: Y = the tag, A/X = msg.  The KERNAL is banked
; in for the print through $01 directly — kernal_bank_in is a no-op
; while kernal_out = 1 — and out again after (the $FFFE RAM vector
; handles an IRQ meanwhile).  m65: no banking.
_log_msg:
        pha                     ; msg lo
        txa
        pha                     ; msg hi
        BANK_FORCE_IN
        jsr log_open            ; ";?" / ";!"
        lda _line_num
        ldx _line_num+1
        jsr io_putdec
        puts s_err_sep          ; ": "
        pla
        tax                     ; msg hi
        pla                     ; msg lo
        jsr io_puts
        jsr log_close           ; clear_eol
        BANK_FORCE_OUT
_log_rts:
        rts

; ── .const name expr ───────────────────────────────────────────────────────
; The name is NUL-terminated in the line buffer (nothing reads that byte
; again) and kept in asm_tmp/asm_tmp2 across expr_eval, whose label
; lookups repoint sym_name.  Defined on both passes (pass 1 re-stamps).
.proc d_const
        lda expr_ptr            ; sym_name = the name
        sta sym_name
        sta asm_tmp
        lda expr_ptr+1
        sta sym_name+1
        sta asm_tmp2
        ldy #0                  ; its length into Y
@scan:  lda (expr_ptr),y
        jsr is_ident
        bcs @end
        iny
        bne @scan
@end:   tya
        beq _exp_name_err
        lda (expr_ptr),y        ; name ends the line → no value
        beq _bad_val_err        ; (and nothing past the NUL to read)
        jsr io_is_blank         ; else white space must part it from the
        bne _bad_val_err        ;   value (`.const k+5` is no `.const k 5`)
        jsr fold_block          ; fold (sym_name)[0..Y-1]; Y preserved
        lda #0
        sta (expr_ptr),y        ; NUL-terminate
        iny
        jsr expr_add_y          ; expr_ptr past the name and its NUL
        jsr _name_ok            ; global-label grammar (no 5, no a.b)
        bcs @noname
.ifdef PLATFORM_M65
        jsr expr_eval32         ; a constant takes 32 bits (no range check)
.else
        jsr expr_eval
.endif
        cmp #2
        bcs @badval             ; (_bad_val_err is out of reach here)
        lda asm_tmp             ; the name again
        sta sym_name
        lda asm_tmp2
        sta sym_name+1
        lda asm_pass
        beq @def                ; define on both passes (pass 1 re-stamps)
        lda expr_fwd            ; pass 1: read a later-defined symbol?
        beq @def                ; → undefined on pass 0: fwd ref
        jmp _fwd_ref_err
@def:
.ifdef PLATFORM_M65
        ldx #3                  ; the constant's 32 bits
:       lda expr_val,x
        sta sym_val,x
        dex
        bpl :-
.else
        lda expr_val
        sta sym_val
        lda expr_val+1
        sta sym_val+1
.endif
        lda expr_wide
        sta sym_wide
        jmp _sym_def
@noname:
        jmp _exp_name_err
@badval:
        jmp _bad_val_err
.endproc

; ── .org / .bas: a new segment at expr_val ─────────────────────────────────
; .bas is an implicit .org BASIC_START (BASIC's program start; on m65
; bank 0's), then the stub (emit_bas).
d_bas:  lda #<BASIC_START
        sta expr_val
        lda #>BASIC_START
        sta expr_val+1
.ifdef PLATFORM_M65
        lda #0
        sta expr_val+2
        sta expr_val+3
.endif
        jsr _set_org
        jmp emit_bas

d_org:
.ifdef PLATFORM_M65
        jsr expr_eval32         ; a 28-bit address: flat above $FFFF
        cmp #2
        bcs @bad
        lda expr_val+2          ; -$FFFF..-1: its low word, bank 0, as
        and expr_val+3          ; the 16-bit consumers take it (expr.md)
        cmp #$FF
        bne @chk28
        lda expr_val
        ora expr_val+1
        beq @bad                ; $FFFF0000: no
        lda #0
        sta expr_val+2
        sta expr_val+3
@chk28: lda expr_val+3
        cmp #$10
        bcc _set_org
@bad:   jmp _bad_val_err
.else
        jsr expr_eval
        cmp #2
        bcc _set_org
        jmp _bad_val_err
.endif

; _set_org — close the segment, set asm_pc from expr_val (m65: the
; bank too, and expr_bank: the 16-bit consumers take this bank's values
; as their low words), clear the wrap state, take asm_org from the first
; .org/.bas of pass 0 (unless bytes came before it), open a segment.
_set_org:
        jsr _seg_log_close      ; the previous segment (old asm_pc;
                                ;   expr_val kept)
.ifdef PLATFORM_M65
        ldx #3
:       lda expr_val,x
        sta asm_pc,x            ; the new origin, its bank in asm_pc+2/+3
        dex
        bpl :-
        lda asm_pc+2
        sta expr_bank
        lda asm_pc+3
        sta expr_bank+1
.else
        lda expr_val
        sta asm_pc
        lda expr_val+1
        sta asm_pc+1
.endif
        lda #0
        sta _pc_wrap
        lda asm_pass
        ora _org_set
        bne _seg_log_open       ; pass 1, or not the first
        inc _org_set
        lda asm_size            ; bytes before the first .org: the
        ora asm_size+1          ; default segment is the first one
        bne _seg_log_open
        lda asm_pc
        sta asm_org
        lda asm_pc+1
        sta asm_org+1
        ; fall through
; _seg_log_open — open a new segment at current asm_pc.
;   No screen I/O — segment line printed at close time.
_seg_log_open:
        lda asm_pc
        sta _seg_pc
        lda asm_pc+1
        sta _seg_pc+1
        lda #1
        sta _seg_open
        rts

; ── Segment logging (streaming during pass 1) ───────────────────────────
; _seg_log_close — close current segment: update _min_pc / _max_pc and,
; on pass 1, print "; org  AAAA-BBBB NNNNNb" via the shared formatter,
; the KERNAL banked in around it (as _log_msg).  Suppresses empty
; segments (asm_pc == _seg_pc).
_seg_log_close:
        lda _seg_open
        bne :+
        rts                     ; not open
:       lda asm_pc
        cmp _seg_pc
        bne @nonempty
        lda asm_pc+1
        cmp _seg_pc+1
        beq @clear              ; empty: suppressed
@nonempty:
.ifdef PLATFORM_M65
        lda asm_pc+2            ; a flat segment: not in the save range
        ora asm_pc+3            ; (`s` saves CPU memory)
        bne @print
.endif
        lda _max_pc             ; _max_pc := asm_pc (the exclusive
        cmp asm_pc              ;   end) when above it
        lda _max_pc+1
        sbc asm_pc+1
        bcs @no_max
        lda asm_pc
        sta _max_pc
        lda asm_pc+1
        sta _max_pc+1
@no_max:
        lda _seg_pc             ; _min_pc := _seg_pc when below it
        cmp _min_pc
        lda _seg_pc+1
        sbc _min_pc+1
        bcs @print
        lda _seg_pc
        sta _min_pc
        lda _seg_pc+1
        sta _min_pc+1
@print: lda asm_pass
        beq @clear              ; print on pass 1 only
        BANK_FORCE_IN
.ifdef PLATFORM_M65
        lda asm_pc+2            ; the segment's bank: "b."
        sta info_bank
.endif
        lda #0
        sta rp_save2            ; no highlight
        lda #<str_tag_org
        sta rp_ptr2
        lda #>str_tag_org
        sta rp_ptr2+1
        lda _seg_pc
        sta rp_addr
        lda _seg_pc+1
        sta rp_addr+1
        lda asm_pc              ; the inclusive end, asm_pc - 1
        sec
        sbc #1
        sta rp_cnt
        lda asm_pc+1
        sbc #0
        sta rp_cnt+1
        jsr seg_line
.ifdef PLATFORM_M65
        lda #0                  ; info_bank is 0 outside a range row
        sta info_bank           ; (prg_line reads it)
.endif
        BANK_FORCE_OUT
@clear: lda #0
        sta _seg_open
        rts

; seg_print_save — print executable save command.
;   Called by repl @h_a after successful assembly (KERNAL banked in).
;   Format: AAAA:s "project" $BBBB
;
;   Project name is a clean stem (no `,s`/`,p` suffix, no trailing
;   dot — parse_ls_args normalises before storing).  The presence of
;   the `$BBBB` address argument alone tells the `s` command to save
;   as PRG (derived name = stem + ".").
seg_print_save:
        ; Skip if no segments (_min_pc still $FFFF sentinel)
        lda _min_pc
        and _min_pc+1
        cmp #$FF
        beq @ret
        lda _min_pc
        ldx _min_pc+1
        jsr io_puthex4
        lda #':'
        jsr io_putc
        puts s_save_s           ; "s ""
        lda #<cur_project_name  ; the filename: cur_project_name, or
        ldx #>cur_project_name  ;   "out" while it is empty
        ldy cur_project_name
        bne :+
        lda #<s_save_default
        ldx #>s_save_default
:       jsr io_puts
        puts s_save_q_sp        ; "" $"
        ; _max_pc is the first byte PAST the assembled range (exclusive
        ; end).  The `s` command uses the INCLUSIVE-end convention for
        ; its address argument, matching the `; TAG AAAA-BBBB NNNb`
        ; segment summary lines, so print _max_pc - 1.
        lda _max_pc
        sec
        sbc #1
        pha
        lda _max_pc+1
        sbc #0
        tax
        pla
        jsr io_puthex4
        jsr io_clear_eol
        jmp newline             ; advance so prompt goes on next row
@ret:   rts

; ── emit_bas ──────────────────────────────────────────────────────────────
; Emit a single-line BASIC SYS stub at asm_pc.
; expr_ptr points at the argument (past ".bas" and its blanks).
;
; Without string: `0 SYS NNNNN`
; With string:    `0 SYS NNNNN:REM TEXT`
;
; Layout: link(2) + linenum 0(2) + SYS(1) + 5 digits
;         + [':' + REM + ' ' + string(len)] + NUL(1) + end(2)
; Total:  13 bytes (no string) or 16 + len (with string).
;
; Uses asm_tmp/asm_tmp2 for SYS address, _eb_idx for string length.
BASIC_SYS = $9E
BASIC_REM = $8F

.proc emit_bas
        lda #$FF
        sta _eb_end             ; no string
        ldy #0
        sty _eb_idx             ; string length = 0 (no REM)
        lda (expr_ptr),y
        cmp #'"'
        bne @no_str
@slen:  iny
        lda (expr_ptr),y
        beq @slen_done
        cmp #'"'
        bne @slen
@slen_done:
        sta _eb_end             ; the closing quote, or 0: the line's end
        dey
        sty _eb_idx
@no_str:
        ; ── SYS address: always 5 digits; 13 bytes on without a string,
        ; 16 + len with one (13 + ':' + REM_tok + ' ' + len)
        lda _eb_idx
        beq @no_rem
        clc
        adc #16-13
@no_rem:
        clc
        adc #13
        adc asm_pc              ; (C=0: len is short)
        sta asm_tmp             ; SYS addr lo
        lda asm_pc+1
        adc #0
        sta asm_tmp2            ; SYS addr hi

        ; ── Emit single BASIC line ────────────────────────────────────
        ; Link → end marker = SYS_addr - 2
        lda asm_tmp
        sec
        sbc #2
        pha
        lda asm_tmp2
        sbc #0
        tax
        pla
        jsr _emit_word          ; link pointer

        lda #0
        tax
        jsr _emit_word          ; line number 0

        lda #BASIC_SYS
        jsr _emit_byte          ; SYS token

        ; 5-digit decimal SYS address (space-padded)
        lda asm_tmp
        ldx asm_tmp2
        sec                     ; padded — leading spaces OK for BASIC
        jsr io_utoa
        ldx #0
@sys:   lda dec_buf,x
        jsr _emit_byte
        inx
        cpx #5
        bne @sys

        ; Optional :REM string
        lda _eb_idx
        beq @no_tail
        lda #':'
        jsr _emit_byte
        lda #BASIC_REM
        jsr _emit_byte
        lda #' '                ; space after REM for readable LIST
        jsr _emit_byte
@no_tail:
        bit _eb_end
        bmi @no_body            ; no string
        ldx #0                  ; raw
        jsr _str_body           ; the text; expr_ptr past its quote
@no_body:
        lda #0
        jsr _emit_byte          ; NUL terminator
        tax
        jsr _emit_word          ; end of BASIC ($0000)
        lda _eb_end             ; an unterminated string: `exp "`
        beq @open
        rts
@open:  jmp _exp_quot_err
.endproc

; ── _name_ok ───────────────────────────────────────────────────────────────
; C=0 iff (sym_name) is a valid label: a letter then letters/digits
; (global), or '.' then one or more letters/digits (local).  The name is
; already folded to $41-$5A.  Clobbers A, Y.
.proc _name_ok
        ldy #0
        lda (sym_name),y
        cmp #'.'
        bne @glob
        iny                     ; local: the part after the dot
        lda (sym_name),y
        bne @lp                 ; "." alone → bad
        beq @bad
@glob:  cmp #$41
        bcc @bad                ; must start with a letter
        cmp #$5B
        bcs @bad
@lp:    lda (sym_name),y
        beq @good
        cmp #$30
        bcc @bad
        cmp #$3A
        bcc @next               ; digit
        cmp #$41
        bcc @bad
        cmp #$5B
        bcs @bad                ; not a letter
@next:  iny
        bne @lp
@bad:   sec
        rts
@good:  clc
        rts
.endproc

; ── define_label ───────────────────────────────────────────────────────────
; sym_name = NUL-terminated label name (caller replaced ':' with NUL).
; Stores the label address in the symbol table (both passes; pass 1
; re-stamps).
.proc define_label
        jsr _name_ok            ; grammar (assembler_syntax.md § Labels)
        bcc :+
        jmp _exp_name_err       ; a_b:, 5x:, a.b:, .: → exp id
:       ldy #0
        lda (sym_name),y
        cmp #'.'
        beq @local
        ; Global: update the scope (copy sym_name → _scope_name)
@gs:    lda (sym_name),y
        sta _scope_name,y
        beq @set_val
        iny
        cpy #MAX_LABEL+1
        bne @gs
        lda #0                  ; 24th char copied → too long:
        sta _scope_name         ; drop the scope, define nothing
@long:  jmp _too_long_err
@local: ; Local label: build "scope.name" in _full_label
        ldx #0
@sc:    lda _scope_name,y
        beq @sc_done
        sta _full_label,x
        inx
        iny
        bne @sc
@sc_done:
        lda #'.'
        sta _full_label,x
        inx
        ldy #1                  ; skip the '.' prefix in sym_name
@lc:    lda (sym_name),y
        beq @lc_done
        cpy #MAX_LABEL+1        ; Y = 1-based index into the local name
        beq @long               ; 24th char → too long, define nothing
        sta _full_label,x
        inx
        iny
        bne @lc
@lc_done:
        lda #0
        sta _full_label,x
        lda #<_full_label
        sta sym_name
        lda #>_full_label
        sta sym_name+1
@set_val:
.ifdef PLATFORM_M65
        lda asm_pc+2            ; flat: the segment's bank
        sta sym_val+2
        lda asm_pc+3
        sta sym_val+3
.endif
        lda asm_pc
        sta sym_val
        lda asm_pc+1
        sta sym_val+1
        beq :+                  ; wide when asm_pc > $FF
        lda #1
:       sta sym_wide
        jmp _sym_def            ; both passes: pass 1 re-stamps
.endproc

; ── process_line ───────────────────────────────────────────────────────────
; Parse and assemble one source line.
;   In: expr_ptr = NUL-terminated line text.  Nothing reads the line
;   after it: a name's NUL is never restored.
.proc process_line

; ── 1. Label loop ──────────────────────────────────────────────────────────
@lbl:   jsr expr_skip_ws        ; (Y = 0)
@wscan: lda (expr_ptr),y        ; the word: up to white space, NUL or ';'
        jsr _word_end
        beq @wend
        iny
        bne @wscan
@wend:  tya
        beq @rts                ; a blank line or a comment: done
        dey                     ; Y = last char index
        lda (expr_ptr),y
        cmp #':'
        bne @dispatch
        ; It's a label.  Define without the ':'.
        tya                     ; Y = name length (index of ':')
        bne :+
        jmp _exp_name_err       ; zero-length (lone ':') → exp id, line done
:       lda expr_ptr
        sta sym_name
        lda expr_ptr+1
        sta sym_name+1
        jsr fold_block
        lda #0
        sta (expr_ptr),y        ; NUL on the ':'
        iny
        jsr expr_add_y          ; the line goes on past the ':'
        jsr define_label
        jmp @lbl
@rts:   rts

; ── 2. Dispatch ────────────────────────────────────────────────────────────
@dispatch:
        ldy #0
        lda (expr_ptr),y
        cmp #'.'
        bne @insn
        jsr expr_adv            ; past the dot
        lda asm_errors
        sta _dir_errs
        jsr process_directive
        ; The directive's arguments end the line (pass 1, when it said
        ; nothing itself): whitespace, then the end or `;` —
        ; else `bad val` (assembler_syntax.md § Directives).
        lda asm_pass
        beq @rts
        lda asm_errors
        cmp _dir_errs
        bne @rts
        jsr expr_skip_ws
        tax                     ; (expr_skip_ws's Z is its compare's)
        beq @rts                ; NUL
        cmp #$0D                ; CR, LF: the line's end too (as
        beq @rts                ;   addr_mode's _au_is_end)
        cmp #$0A
        beq @rts
        cmp #';'
        beq @rts
        jmp _bad_val_err

; ── 3. Instruction ─────────────────────────────────────────────────────────
@insn:  ; Y = 0: the mnemonic word, at most 8 characters
@mne:   lda (expr_ptr),y
        jsr _word_end
        beq @mne_done
        cpy #8
        beq @mne_done
        sta _insn_buf,y
        iny
        bne @mne
@mne_done:
        sty _ib_idx
        jsr expr_add_y
        jsr expr_skip_ws
        cmp #';'
        beq @asm_insn

        ; Operand: copy into _insn_buf after a space, expanding each
        ; local reference `.name` to `scope.name` — outside quotes: in
        ; them `;` and `.` are characters, and the first character
        ; after the opening quote is taken whatever it is (`"""` is the
        ; quote; expr.md § Character literals).  @put bounds every
        ; byte (INSN_MAX) — a longer text is `too long`.
        lda #' '
        jsr @put
        lda #0                  ; outside quotes
        sta _as_q
@exp:   ldy #0
        lda (expr_ptr),y
        beq @asm_insn
        ldx _as_q               ; in quotes: copied as is
        bne @inq
        cmp #';'
        beq @asm_insn
        cmp #'"'
        bne @dot
        ldx #2                  ; an opening quote: its first character
        stx _as_q               ;   is taken, whatever it is
        bne @ecp                ; (always)
@dot:   cmp #'.'
        bne @ecp
        ldx _ib_idx             ; a dot inside a name (main.loop) is
        lda _insn_buf-1,x       ; qualified: no scope prefix
        jsr is_ident
        bcc @ecp
        iny
        lda (expr_ptr),y
        jsr is_ident
        bcs @ecp
        ldy #0
@sc2:   lda _scope_name,y
        beq @ecp
        jsr @put
        iny
        bne @sc2                ; (always: a scope name is short)
@inq:   dex                     ; 2 → 1: the first character, taken
        bne @q1
        cmp #'"'                ; 1: a quote closes them (X = 0)
        beq @q1
        inx                     ; else still inside (X = 1)
@q1:    stx _as_q
@ecp:   ldy #0
        lda (expr_ptr),y
        jsr @put
        jsr expr_adv
        jmp @exp

; @put — append A to _insn_buf; on overflow drop the return address and
; report `too long` (ends the line).  Preserves Y.  Clobbers X.
@put:   ldx _ib_idx
        cpx #INSN_MAX
        bcs @long
        sta _insn_buf,x
        inc _ib_idx
        rts
@long:  pla
        pla
        jmp _too_long_err

; ── 4. Assemble instruction ─────────────────────────────────────────────────
@asm_insn:
        ldx _ib_idx
        lda #0
        sta _insn_buf,x
        lda #<_insn_out         ; assemble into scratch; _emit_byte
        sta asm_out             ; places the bytes (both passes)
        lda #>_insn_out
        sta asm_out+1
        FAR_BANK asm_out, BANK_CSE
        lda #<_insn_buf
        ldx #>_insn_buf
        jsr asm_line
        tax
        beq @bad
        ldx #0
@emit:  lda _insn_out,x
        jsr _emit_byte          ; preserves X
        inx
        cpx asm_len
        bne @emit
        rts
@bad:   ; Dispatch error tag from asm_err_code (asm_err.s):
        ;   0 = ;?<line>: bad insn   (syntax)
        ;   1 = ;?<line>: <detail>   (expr_error_str text, no prefix)
        ;   2 = ;?<line>: cpu        (CPU gate rejected mnemonic)
        lda asm_err_code
        beq @bad_syn
        cmp #2
        beq @bad_cpu
        jsr expr_error_str      ; A/X = expr error string
        jmp emit_error
@bad_syn:
        jmp _bad_insn_err
@bad_cpu:
        lda #<str_cpu_err
        ldx #>str_cpu_err
        jmp emit_error
.endproc

; ── asm_abort / asm_set_cpu ─────────────────────────────────────────────────
; _cpu_save is the REPL's CPU outside an assembly.  asm_set_cpu (A) sets
; it and asm_cpu: cold init's default, the REPL's `u`.  asm_abort puts
; it back: main.s's refresh_body, for an assembly a warm start abandons
; (a .cpu line already run must not reach the REPL).  Clobbers A
; (asm_abort).
asm_abort:
        lda _cpu_save
asm_set_cpu:
        sta _cpu_save
        sta asm_cpu
        rts

; ── do_pass ────────────────────────────────────────────────────────────────
; Run one assembly pass over the editor source.
.proc do_pass
        jsr ed_read_rewind
        lda #0
        sta _line_num
        sta _line_num+1
        sta _pc_wrap
        lda _cpu_save           ; lines above a .cpu use the start CPU
        sta asm_cpu
        lda _def_org
        sta asm_pc
        lda _def_org+1
        sta asm_pc+1
.ifdef PLATFORM_M65
        lda asm_def_bank        ; the default segment: the default
        sta asm_pc+2            ; origin's bank (a flat current address)
        sta expr_bank
        lda asm_def_bank+1
        sta asm_pc+3
        sta expr_bank+1
.endif
        jsr _seg_log_open       ; open the default segment
@loop:  ; Call ed_read_line(_line_buf)
        lda #<_line_buf
        ldx #>_line_buf
        jsr ed_read_line       ; A = length, X = 0 / dropped / $FF EOF
        txa
        bmi @done               ; EOF
        inc _line_num
        bne :+
        inc _line_num+1
        ; Characters past the LINE_MAX-th were dropped (X != 0)?  A
        ; line of exactly LINE_MAX fits whole and is not truncated.
:       txa
        beq @no_trunc
        lda asm_pass
        beq @no_trunc
        ldy #LOG_WARN           ; `;!N: truncated` (s_trunc is
        lda #<(s_trunc+2)       ;   ": truncated": its text after
        ldx #>(s_trunc+2)       ;   the ": " _log_msg prints)
        jsr _log_msg
@no_trunc:
        lda #<_line_buf
        sta expr_ptr
        lda #>_line_buf
        sta expr_ptr+1
        jsr process_line
        lda _oor                ; a byte of this line was dropped?
        beq @loop
        dec _oor                ; (1 → 0)
        lda #<str_range
        ldx #>str_range
        jsr emit_error
        jmp @loop
@done:  rts
.endproc

; ── asm_assemble ──────────────────────────────────────────────────────────
; Run two-pass assembly of editor source.
;   In:  A/X = default origin (used if source has no .org)
;   Out: A/X = error count (uint16_t)
.proc asm_assemble
        sta asm_org
        stx asm_org+1
        sta _def_org
        stx _def_org+1
        lda asm_cpu
        sta _cpu_save           ; .cpu scope: restored per pass and after
        lda #0
        sta asm_errors
        sta asm_errors+1
        sta _org_set            ; reset segment logging state
        sta _max_pc
        sta _max_pc+1
        sta asm_pass            ; pass 0 first
        lda #$FF
        sta _min_pc
        sta _min_pc+1
        ; Clear symbol table (heap at fixed $E600 under KERNAL)
        jsr sym_clear

        ; Bank out KERNAL for both passes — KDATA tables and sym_table
        ; are both in RAM under KERNAL.  Order matters: do the actual
        ; bank_out FIRST, THEN set kernal_out=1.  Setting the flag
        ; first would make the bank_out call short-circuit (it now
        ; honours the flag like bank_in does), leaving KERNAL mapped
        ; in and the assembly passes reading garbage from ROM.
        ; With the flag set after, the inner sym_define / sym_lookup /
        ; asm_line bank helpers all become no-ops for the duration.
        jsr kernal_bank_out
.ifdef PLATFORM_C64
        lda #1
        sta kernal_out
.endif

        ; Pass 0 collects labels/constants, pass 1 emits code; each
        ; starts at _def_org with the default segment open, re-records
        ; the segments and stamps its symbols (pass 0 SYM_P0, pass 1 0:
        ; also the stamp after), the built-ins first.
        lda #SYM_P0
@pass:  sta sym_stamp
        lda #0
        sta asm_size
        sta asm_size+1
        sta _scope_name
        jsr define_ws_syms      ; workstart / workend
        jsr do_pass
        jsr _seg_log_close      ; close the pass's final segment
        ldx asm_pass
        bne @end
        inc asm_pass
        txa                     ; pass 1's stamp: 0
        beq @pass               ; always
@end:
.ifdef PLATFORM_M65
        lda #0                  ; no bank outlives the assembly: asm_pc's
        sta asm_pc+2            ; bank bytes and expr_bank to 0
        sta asm_pc+3
        sta expr_bank
        sta expr_bank+1
.endif

        ; Bank in KERNAL — clear flag FIRST so the bank_in actually fires.
.ifdef PLATFORM_C64
        lda #0
        sta kernal_out
.endif
        jsr kernal_bank_in

        lda _cpu_save           ; .cpu never leaks out of the assembly
        sta asm_cpu
        lda asm_errors
        ldx asm_errors+1
        rts
.endproc
