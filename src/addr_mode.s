; ─────────────────────────────────────────────────────────────────────────────
; Owner: doc/modules/addr_mode.md
; addr_mode.s  –  addressing-mode and operand parser
;
; Parses a null-terminated PETSCII argument string.
; Operand values parsed by expr_eval_nb: $hex, %binary, decimal,
; labels, * (PC), and arithmetic expressions.
;
; Whitespace (space $20, tab $A0) is tolerated between tokens.
; End-of-expression: null ($00), CR ($0D), LF ($0A), ';', '//'.
; '#' terminates when it appears after the operand; at the start of the
; argument it is the IMM prefix ('#$nn', '# 5') – a '#' followed only by
; whitespace and an end mark is a comment → IMP.
;
; Entry:
;   asm_ptr (ZP word)  – pointer to argument string (PETSCII), set by caller
;   Y = 0
;
; Exit:
;   X   – mode index (0 = IMP .. 15 = ZPREL, never 12 = REL; on m65 also
;          18 = ISPY `(e,sp),y`, 19 = ZPIZ `(e),z`; ALL_MODES order in
;          dev/instruction_set.py)
;   _au_far (m65) – nonzero for `[e]` / `[e],z` (ZPI / ZPIZ, far)
;   asm_opr[0]  – first (or only) operand byte
;   asm_opr[1]  – second operand byte  (absolute addresses: hi byte)
;   ZPREL: asm_opr = the second value, the branch target (both bytes);
;          asm_tmp2 = the first, the zero-page byte
;   For 2-byte absolute addresses $nnnn the bytes are little-endian:
;     asm_opr[0] = lo byte ($nn), asm_opr[1] = hi byte ($nn)
;
; Error: jmp asm_syntax_error / asm_expr_error (does not return)
; ─────────────────────────────────────────────────────────────────────────────

        .setcpu "6502"
        .include "platform.inc"

        .export mode_parse              ; main entry point
        .export asm_skip_ws             ; used by asm_line.s
        .export _au_commit              ; used by asm_line.s
        .export _au_no_acc              ; caller-set: nonzero → 'A' is a label
        .import io_is_blank             ; cse_io.s
        .import asm_syntax_error        ; provided by caller / test stub
        .import asm_expr_error          ; expr-specific error (sets asm_err_code=1)
        .import expr_eval_nb            ; no-banking expr evaluator (expr.s)
        .import expr_fwd                ; a forward / undefined read (expr.s)
        .import asm_pass                ; 0=pass 0 (sizing), 1=pass 1 (emit)
        .import sym_lookup              ; for ACC-shadow detection
        .import log_warn                ; emit ";!a shadow" directly on detection
        .import s_a_shadow              ; warning string (strings.s)
        .importzp expr_ptr, expr_val, expr_wide
        .importzp asm_pc                ; for forward-ref dummy value
        .importzp asm_ptr, asm_opr
        .include "cpu_set.inc"          ; MODE_*, the set's HAS_ZONE_D
.ifdef HAS_ZONE_D
        .importzp asm_tmp2              ; ZPREL's zero-page byte
.endif
        .importzp sym_name              ; sym_lookup input

; ── PETSCII character constants ──────────────────────────────────────────────
SC_LF   = $0A   ; line feed
SC_CR   = $0D   ; carriage return
SC_A    = $41   ; 'A'  (accumulator)
SC_X    = $58   ; 'X'
SC_Y    = $59   ; 'Y'
SC_HASH = $23   ; '#'  (IMM prefix / trailing comment start)
SC_LPAR = $28   ; '('
SC_RPAR = $29   ; ')'
SC_COMM = $2C   ; ','
SC_SLASH= $2F   ; '/'
SC_SEMI = $3B   ; ';'

; The mode indices are cpu_set.inc's MODE_* (ALL_MODES order).  MODE_REL
; is never returned: a branch target is ZP / ABS, asm_line's zone B
; computes the offset.  ZPI, AIX and ZPREL are the CMOS mode's and the
; 4510's; ISPY ((e,sp),y) and ZPIZ ((e),z) the 4510's.
.ifdef MEGA_SUPPORT
SC_S    = $53   ; 'S'
SC_P    = $50   ; 'P'
SC_Z    = $5A   ; 'Z'
SC_LBRK = $5B   ; '['  (far: a 32-bit pointer, 45GS02)
SC_RBRK = $5D   ; ']'
.endif

; ── BSS ──────────────────────────────────────────────────────────────────────
        .segment "BSS"
; ACC vs label disambiguation flag.  See doc/modules/addr_mode.md
; § ACC vs label disambiguation.
_au_no_acc:    .res 1   ; caller signal: 0 = `A` is ACC, nonzero = `A` is a label
.ifdef MEGA_SUPPORT
        .export _au_far
_au_far:       .res 1   ; result: 1 = the operand was written in brackets ([e], [e],z)
.endif

; ── RODATA ───────────────────────────────────────────────────────────────────
        .segment "RODATA"
_str_A: .byte 'A', 0    ; PETSCII "A\0" — sym_lookup probe for shadow detection

; ── Code ──────────────────────────────────────────────────────────────────────
        .segment "CODE"

; The scanning helpers chain into one another; each keeps X (mode_parse
; carries the mode in X to its exit through _au_check_end).
;
;   _au_next_ws    iny, then asm_skip_ws
;   _au_next_end   iny, then _au_ws_end
;   _au_ws_end     asm_skip_ws, then _au_is_end
;   _au_rpar_end   require ')', then _au_iny_check
;   _au_iny_check  iny, then _au_check_end

; ─── asm_skip_ws ─────────────────────────────────────────────────────────────
; Advance Y past spaces ($20) and tabs ($A0, $09).
; Out: A = the first other byte, N/Z from it.  X kept.
_au_next_ws:
        iny
asm_skip_ws:
        lda (asm_ptr),y
        jsr io_is_blank         ; space, $A0, $09
        bne @end
        iny
        bne asm_skip_ws         ; (Y wraps at 256 – safe for any sane line length)
@end:   ora #0                  ; N/Z from the byte
        rts

; ─── _au_ws_end / _au_is_end ─────────────────────────────────────────────────
; _au_is_end: is A (N/Z from it) an end of the expression — NUL, LF, CR,
; ';', '//'?  C=1 yes, C=0 no (A kept).  Y, X kept.
; '#' is NOT tested here; it is handled separately in _au_check_end and
; at the start of mode_parse (where it is the IMM prefix).
_au_next_end:
        iny
_au_ws_end:
        jsr asm_skip_ws
_au_is_end:
        beq @yes                ; $00 (null)
        cmp #SC_LF
        beq @yes
        cmp #SC_CR
        beq @yes
        cmp #SC_SEMI            ; ';'
        beq @yes
        cmp #SC_SLASH           ; '/' – a comment if '/' follows
        bne @no
        iny
        cmp (asm_ptr),y
        beq @yes_d              ; '//'
        dey
@no:    clc
        rts
@yes_d: dey
@yes:   sec
        rts

; ─── _au_check_end ───────────────────────────────────────────────────────────
; Skip whitespace, then require end-of-expression (null, LF, CR, ';', '//', '#').
; Jumps to asm_syntax_error if any other (non-comment) character follows.
; Ends every successfully-parsed operand: X (the mode) kept.
_au_rpar_end:
        cmp #SC_RPAR
        bne _au_syn
_au_iny_check:
        iny
_au_check_end:
        jsr _au_ws_end
        bcs @ok
        cmp #SC_HASH            ; '#'  (trailing comment, post-operand)
        bne _au_syn
@ok:    rts

_au_syn: jmp asm_syntax_error

; ─── _au_fwd_narrow ───────────────────────────────────────────────────────────
; A = _au_read_val's width (0 narrow / 1 wide).  For a zero-page-only form:
; a wide value that came from a forward reference (expr_fwd: pass 0's
; stand-in, or a pass-1 read of a symbol defined later) is narrow — on
; pass 0 always, on pass 1 when it fits a byte — so both passes size the
; form alike.  Out: A = the width, Z from it.  X, Y kept.
_au_fwd_narrow:
        cmp #0
        beq @r
        lda expr_fwd
        beq @wide
        lda asm_pass
        beq @narrow
        lda asm_opr+1
        bne @wide
@narrow:
        lda #0
        rts
@wide:  lda #1
@r:     rts

; ─── _au_ind_zp_shape ─────────────────────────────────────────────────────────
; After an indirect operand's expression: is the shape zero-page-only —
; `(e),…` (INY, ZPIZ), or on m65 `(e,sp),y`?  C=1 yes.  Y kept.
_au_ind_zp_shape:
        tya
        pha
        jsr asm_skip_ws
        cmp #SC_RPAR
        bne @comma
        jsr _au_next_ws         ; `)` then `,`: (e),y / (e),z
        cmp #SC_COMM
        bne @no
        beq @yes
@comma:
.ifdef MEGA_SUPPORT
        cmp #SC_COMM            ; `,` then `S`: (e,sp),y
        bne @no
        jsr _au_next_ws
        cmp #SC_S
        beq @yes
.endif
@no:    clc
        .byte $24               ; BIT zp: skip the sec
@yes:   sec
        pla
        tay
        rts

; ─── _au_commit ─────────────────────────────────────────────────────────────
; asm_ptr += Y; Y = 0.  Clobbers A.  (Exported: asm_line commits the
; mnemonic word with it.)
_au_commit:
        tya
        clc
        adc asm_ptr
        sta asm_ptr
        bcc :+
        inc asm_ptr+1
:       ldy #0
        rts

; ─── _au_read_val ────────────────────────────────────────────────────────────
; Parse an operand value via expr_eval_nb from asm_ptr + Y; store the
; result in asm_opr.
;
; Out:  A = 0 (ZP/narrow) or 1 (ABS/wide), Z from it
;       asm_opr[0..1] = little-endian value from expr_val
;       asm_ptr past the consumed expression; Y = 0
; Error (bad expression): jmp asm_expr_error (pass 0 undefined: dummy value)
_au_read_val:
        tya                     ; expr_ptr = asm_ptr + Y (the hot path:
        clc                     ;   no _au_commit, asm_ptr is set below)
        adc asm_ptr
        sta expr_ptr
        lda asm_ptr+1
        adc #0
        sta expr_ptr+1

        jsr expr_eval_nb

        ; Check for error (A >= 2)
        cmp #2
        bcc @val_ok

        ; Error — check for forward reference on pass 0
        cmp #5                  ; ERR_UNDEFINED?
        bne @err
        lda asm_pass
        bne @err                ; pass 1: real error
        ; Pass 0: substitute dummy value (asm_pc+2) for sizing
        lda asm_pc              ; (C = 1 from the cmp: + 1 + 1)
        adc #1
        sta expr_val
        lda asm_pc+1
        adc #0
        sta expr_val+1
        lda #1
        sta expr_wide           ; force ABS (conservative sizing)

@val_ok:
        tax                     ; the width

        ; Copy expr_val → asm_opr
        lda expr_val
        sta asm_opr
        lda expr_val+1
        sta asm_opr+1

        ; Sync expr_ptr → asm_ptr (expr_eval advanced past expression)
        lda expr_ptr
        sta asm_ptr
        lda expr_ptr+1
        sta asm_ptr+1

        ldy #0
        txa                     ; A = 0 (ZP) or 1 (ABS)
        rts

@err:   jmp asm_expr_error

; ─────────────────────────────────────────────────────────────────────────────
; mode_parse  –  main entry point
; ─────────────────────────────────────────────────────────────────────────────
mode_parse:
.ifdef MEGA_SUPPORT
        lda #0
        sta _au_far
.endif
        ; ── IMP: empty / end-of-expression ───────────────────────────────────
        jsr _au_ws_end
        bcs @ret_imp            ; (_au_is_end keeps A when C=0)

        ; ── ACC: bare 'A' (only if followed by end/whitespace, not ident) ─
        ; Gated on _au_no_acc: when the caller (asm_line) signals that
        ; the current profile rejects ACC, this whole branch is skipped
        ; so 'A' falls through to the value/label parser.  See
        ; doc/modules/addr_mode.md § ACC vs label disambiguation.
        cmp #SC_A
        bne @not_acc
        ldx _au_no_acc
        bne @not_acc            ; A still = SC_A; falls through to label parse
        ; Peek at the char after 'A' (relative to the operand start: commit
        ; the leading whitespace first, so 'A' is at Y=0) — whitespace, '#'
        ; or an end-of-expression mark → ACC; anything else → label.
        jsr _au_commit          ; 'A' at (asm_ptr),0
        iny
        lda (asm_ptr),y         ; Y=1: char after 'A' (Z set for NUL)
        jsr _au_is_end          ; NUL, CR, LF, ';', '//' (A kept if not)
        bcs @is_acc
        jsr io_is_blank         ; space, $A0, $09
        beq @is_acc
        cmp #SC_HASH
        beq @is_acc
        dey                     ; Y=0: back at 'A' → label parse
        lda #SC_A
        bne @not_acc            ; (always)
@is_acc:
        ; Pass-1 shadow detection runs FIRST, then we explicitly set Y=1
        ; (past the 'A', which _au_commit put at offset 0).  This avoids a tya/pha/pla/tay
        ; pair around sym_lookup + log_warn — both clobber Y, but Y is
        ; dead until we set it for `_au_check_end` below.  Pass 0 is
        ; suppressed so each shadow site produces exactly one warning
        ; (mode_parse runs once per pass; warning fires only on pass 1).
        lda asm_pass
        beq @no_shdw            ; pass 0 → skip detection + emit
        lda #<_str_A
        sta sym_name
        lda #>_str_A
        sta sym_name+1
        jsr sym_lookup
        bcs @no_shdw            ; not found → no shadow → no emit
        ; Symbol `A` is defined: emit ";!a shadow" directly via log_warn.
        ; This is the documented contract for the explicit `<acc-mne> A`
        ; form; see doc/modules/addr_mode.md § ACC vs label disambiguation.
        ; mode_parse runs banked out; the screen output needs the KERNAL
        ; (io_sync → PLOT), so bank it in around the warning.
        BANK_PUSH
        BANK_IN_A
        lda #<s_a_shadow
        ldx #>s_a_shadow
        jsr log_warn
        BANK_POP                ; back to the caller's banking
@no_shdw:
        ldy #1                  ; consume 'A' (Y is dead here)
        ldx #MODE_ACC
        jmp _au_check_end       ; validate end (Y advances past trailing ws)

@not_acc:
        ; ── IMM or trailing comment: '#' ─────────────────────────────────────
        cmp #SC_HASH
        bne @not_hash
        jsr _au_next_end        ; past '#'; tolerate space: '# $nn' = '#$nn'
        bcs @ret_imp            ; '#' at end → treat as comment → IMP
        jsr _au_read_val        ; parse value expression
        ldx #MODE_IMM
        jmp _au_check_end

@ret_imp:
        ldx #MODE_IMP
@rts:   rts

@not_hash:
        cmp #SC_LPAR
        beq @indirect
.ifdef MEGA_SUPPORT
        cmp #SC_LBRK
        beq @far
.endif
        ; ── Direct addressing: value expression ──────────────────────────────
        ; ZP ZPX ZPY and ABS ABX ABY are three apart: the width picks the
        ; base mode, the index adds 1 (X) or 2 (Y).
        jsr _au_read_val        ; parse expression → asm_opr, A=0(ZP)/1(ABS)
        ldx #MODE_ZP
        lsr                     ; C = wide
        bcc :+
        ldx #MODE_ABS
:       jsr _au_ws_end
        bcs @rts                ; → ZP / ABS (zone B: a branch target)
        cmp #SC_COMM            ; A kept by _au_is_end
        bne @syn
        jsr _au_next_ws         ; past ','
        inx                     ; ZPX / ABX
        cmp #SC_X
        beq @iny_chk
        inx                     ; ZPY / ABY
        cmp #SC_Y
        beq @iny_chk
        ; Not X or Y → ZPREL: expr,expr — the zero-page byte to asm_tmp2,
        ; the branch target (both bytes) to asm_opr.  Only a set with the
        ; digit zones has a ZPREL row (BBR / BBS); elsewhere the form is
        ; a syntax error, as its lookup would make it.
.ifdef HAS_ZONE_D
        cpx #MODE_ZPY
        beq @zprel              ; narrow
        lda #1                  ; wide: a forward zero-page byte is narrow
        jsr _au_fwd_narrow
        bne @syn
@zprel: lda asm_opr
        sta asm_tmp2
        jsr _au_read_val        ; parse second operand → asm_opr
        ldx #MODE_ZPREL
        jmp _au_check_end
.endif
.ifdef MEGA_SUPPORT
        ; ── Far: '[' — [$nn] → ZPI, [$nn],Z → ZPIZ, _au_far = 1 ──────────────
@far:   jsr _au_next_ws         ; past '['
        jsr _au_read_val
        jsr _au_fwd_narrow      ; a forward pointer: narrow
        bne @syn                ; narrow only
        inc _au_far
        jsr asm_skip_ws
        cmp #SC_RBRK
        bne @syn
        jsr _au_next_end        ; past ']'
        bcc @ind_z              ; ',Z' → ZPIZ (A kept)
        bcs @ret_zpi
.endif

@syn:   jmp asm_syntax_error
@iny_chk:
        jmp _au_iny_check

        ; ── Indirect family: '(' ─────────────────────────────────────────────
@indirect:
        jsr _au_next_ws         ; past '('
        jsr _au_read_val        ; parse expression → asm_opr, A=0(ZP)/1(ABS)
        beq @ind_1b             ; narrow → 1-byte indirect
        jsr _au_ind_zp_shape    ; wide: a zero-page-only shape takes a
        bcc @ind_abs            ;   forward pointer narrow
        lda #1
        jsr _au_fwd_narrow
        beq @ind_1b

@ind_abs:
        ; 2-byte: ($nnnn) or ($nnnn,X)  (asm_opr already set)
        jsr asm_skip_ws
        ldx #MODE_IND
        cmp #SC_COMM
        bne @rpar               ; ($nnnn) → IND
        ldx #MODE_AIX           ; ($nnnn,X) → AIX
        jsr _au_next_ws         ; past ','
@ix:    cmp #SC_X               ; the `X)` of AIX and INX; X = the mode
        bne @syn
        jsr _au_next_ws         ; past 'X'
@rpar:  jmp _au_rpar_end

@ind_1b:
        ; 1-byte indirect: ZPI / INX / INY  (asm_opr already set by _au_read_val)
        jsr asm_skip_ws
        cmp #SC_COMM
        beq @inx                ; ($nn,X) → INX
        cmp #SC_RPAR
        bne @syn
        jsr _au_next_end        ; past ')'
        bcc @ind_z
@ret_zpi:
        ldx #MODE_ZPI           ; ($nn) → ZPI
        rts
@ind_z:
        cmp #SC_COMM            ; A kept by _au_is_end
        bne @syn
        jsr _au_next_ws         ; past ','
.ifdef MEGA_SUPPORT
        ldx #MODE_ZPIZ          ; ($nn),Z / [$nn],Z → ZPIZ
        cmp #SC_Z
        beq @iny_chk
        ldx _au_far             ; [$nn],Y is no form
        bne @syn
.endif
        ldx #MODE_INY           ; ($nn),Y → INY
@y_end: cmp #SC_Y               ; X = the mode
        beq @iny_chk
        bne @syn

@inx:   jsr _au_next_ws         ; past ','
.ifdef MEGA_SUPPORT
        cmp #SC_S
        beq @ispy
.endif
        ldx #MODE_INX           ; ($nn,X) → INX
        bne @ix                 ; (always)

.ifdef MEGA_SUPPORT
@ispy:                          ; ($nn,SP),Y or ($nn,S),Y → ISPY
        iny                     ; past 'S'
        lda (asm_ptr),y
        cmp #SC_P
        bne :+
        iny                     ; past 'P'
:       jsr asm_skip_ws
        cmp #SC_RPAR
        bne @syn
        jsr _au_next_ws         ; past ')'
        cmp #SC_COMM
        bne @syn
        jsr _au_next_ws         ; past ','
        ldx #MODE_ISPY
        bne @y_end              ; (always)
.endif

; asm_syntax_error is imported – provided by the assembler's error handler
; (or by dev/asm_core_test_stub.s for host-side testing)
