; expr.s — Expression parser (recursive descent)
; Owner: doc/modules/expr.md
;
; Grammar:
;   expr     = add_term (('£' | '&' | '^') add_term)*      [parse_expr]
;   add_term = mul_term (('+' | '-') mul_term)*             [parse_add]
;   mul_term = factor (('*' | '/' | '<<' | '>>') factor)*   [parse_mul]
;   factor = '$' hex | '%' binary | decimal | '*'(PC) | label
;          | '-' factor | '!' factor | '<' factor | '>' factor
;          | '(' expr ')'
;
; Operators (C64 keyboard friendly):
;   &  = AND       £  = OR (pound key)    ^ = XOR (↑ key)    ! = NOT
;   +  = add       -  = subtract
;   *  = multiply  /  = integer divide    << = shift left     >> = shift right
;
; Return code in A:
;   0 = success, ZP-eligible (8-bit, result ≤ $FF, no wide factors)
;   1 = success, ABS (16-bit or forced wide)
;   2 = error: expected value
;   3 = error: overflow
;   4 = error: mismatched parentheses
;   5 = error: undefined symbol
;   6 = error: division by zero
;   7 = error: range (m65: outside -$FFFF..$FFFF for expr_eval; never
;       from expr_eval32)
;
; A value is EX_BYTES wide: 2 bytes on the c64, 4 on m65 (expr.md §
; 32-bit values: expr_wide 3 = FAR, the flat literal H.AAAA, the range
; rules).  One engine serves both: the operators loop over EX_BYTES.
;
; Width rule:
;   - $XX (1-2 hex digits) → narrow
;   - $XXX/$XXXX (3-4 hex digits) → wide
;   - decimal, binary → width from value (>$FF = wide)
;   - label → inherits sym_wide from definition
;   - * → wide if PC > $FF
;   - < and > → always narrow (clear wide)
;   - - (negate), ! → width from result
;   - +, -, *, /, <<, >>, &, £, ^ → wide if either operand wide OR
;     result > $FF (the left operand's width is stacked with its value)

        .export expr_eval
        .export expr_eval_nb            ; no-banking variant for callers already banked out
        .export expr_error_str
        .export last_err                ; asm_line sets 3 (overflow) on a $FFFF wrap
        .export expr_fwd                ; bit 7: undefined read; other bits: sym_fwd read
        .export expr_skip_ws, expr_adv, expr_add_y      ; asm_src's line scanner
        .export fold_char_a, is_ident                   ; asm_src's names
.ifdef PLATFORM_M65
        .export expr_eval32             ; 32 bits, no range check (expr.md § 32-bit values)
        .export expr_bank               ; the bank a 16-bit consumer also takes
        .export expr_reset              ; an abandoned batch's state cleared
.endif

        .import io_is_blank             ; cse_io.s
        .import sym_lookup, sym_fwd
        .import kernal_bank_out, kernal_bank_in
        .importzp sym_name, sym_val, sym_wide

; ── Imports: strings.s ──────────────────────────────────────
        .import err_str_lo, err_str_hi

; ── Return / error codes ───────────────────────────────────
RC_ZP        = 0
RC_ABS       = 1
ERR_EXPECTED = 2
ERR_OVERFLOW = 3
ERR_PAREN    = 4
ERR_UNDEFINED = 5
ERR_DIVZERO  = 6
ERR_RANGE    = 7                ; m65: outside -$FFFF..$FFFF for a 16-bit consumer

EXPR_FAR     = 3                ; m65 expr_wide: bit 1 FAR (FAR implies ABS)

EXPR_MAX_DEPTH = 10             ; nested factor levels: each '(' or unary prefix

.ifdef PLATFORM_M65
EX_BYTES     = 4                ; a value's bytes
ERR_LAST     = ERR_RANGE
.else
EX_BYTES     = 2
ERR_LAST     = ERR_DIVZERO
.endif

; ── ZP imports ─────────────────────────────────────────────
.importzp expr_ptr, expr_val, expr_wide
.importzp asm_pc

; ── ZP scratch (m65: BSS, below) ───────────────────────────
.ifndef PLATFORM_M65
.importzp _ex_tmp, _ex_digits
.endif

; ── BSS ────────────────────────────────────────────────────
.segment "BSS"
last_err:    .res 1
_ex_depth:   .res 1              ; parse_factor nesting depth (reset per eval)
expr_fwd:    .res 1              ; bit 7: undefined read; other bits: sym_fwd read
_mul_tmp:    .res EX_BYTES       ; multiply: shifted operand; divide: trial
_div_rem:    .res EX_BYTES       ; divide: remainder
.ifdef PLATFORM_M65
_ex_tmp:     .res 4              ; the left operand; parse_decimal's x10
_ex_digits:  .res 1              ; digit counter
_ex_far:     .res 1              ; bit 7: this evaluation takes 32 bits
expr_bank:   .res 2              ; a top word the range check also passes
_ex_sp:      .res 1              ; the operand stack's top (bytes)
; The pending left operands, one entry per operator waiting for its
; right operand: the operator, the width, the 4 value bytes.  At most
; three per expression level (one each in parse_expr / _add / _mul),
; and the depth guard admits 11 levels.
EX_ENTRY     = 6
EX_STK_SIZE  = 3 * (EXPR_MAX_DEPTH + 1) * EX_ENTRY
_ex_stk:     .res EX_STK_SIZE
.endif

        .segment "CODE"

; ── Macros ─────────────────────────────────────────────────
.macro PEEK_CHAR
        ldy #0
        lda (expr_ptr),y
.endmacro

; v <<= 1 over EX_BYTES bytes; C = the bit shifted out
.macro EX_ASL v
        asl v
  .repeat ::EX_BYTES-1, i
        rol v+1+i
  .endrep
.endmacro

; v = v << 1 | C over EX_BYTES bytes; C = the bit shifted out
.macro EX_ROL v
  .repeat ::EX_BYTES, i
        rol v+i
  .endrep
.endmacro

; v >>= 1 over EX_BYTES bytes; C = the bit shifted out
.macro EX_LSR v
        lsr v+EX_BYTES-1
  .repeat ::EX_BYTES-1, i
        ror v+EX_BYTES-2-i
  .endrep
.endmacro

; A := the OR of v's bytes above the low one (Z: all zero)
.macro EX_HIGH v
        lda v+1
  .repeat ::EX_BYTES-2, i
        ora v+2+i
  .endrep
.endmacro

; ── expr_skip_ws (skip_sp) ─────────────────────────────────
; expr_ptr past white space ($20/$A0/$09).  Out: A = the character
; there, Y = 0, Z = 0 (also at a NUL).  Exported for asm_src's line
; scanner.
:       inc expr_ptr
        bne skip_sp
        inc expr_ptr+1
expr_skip_ws:
skip_sp:
        PEEK_CHAR
        jsr io_is_blank         ; space, $A0, $09
        beq :-
        rts

; ── expr_adv — expr_ptr += 1.  Keeps A, X, Y.
expr_adv:
_ex_adv_ptr:
        inc expr_ptr
        bne :+
        inc expr_ptr+1
:       rts

; ── expr_add_y — expr_ptr += Y.  Clobbers A.
expr_add_y:
        tya
        clc
        adc expr_ptr
        sta expr_ptr
        bcc :+
        inc expr_ptr+1
:       rts

; ═══════════════════════════════════════════════════════════
; expr_eval — entry point
;   Returns A = 0 (ZP), 1 (ABS), or 2+ (error)
;
; expr_eval owns its own KERNAL banking — callers don't manage
; it.  Symbol lookups inside the expression go through sym_lookup,
; which reads sym_table / sym_heap under KERNAL.  By bracketing
; the whole evaluation with one bank pair here, the inner
; sym_lookup calls keep this banking (they save and restore $01;
; inside an asm_assemble batch, kernal_out=1 makes both helpers
; no-ops).  Either way, callers of expr_eval never need to think
; about KERNAL banking.
;
; Same wrapper structure as asm_line and dasm_insn.
;
; m65: expr_eval32 is the same evaluation without the range check
; (expr.md § 32-bit values): a 32-bit consumer's entry.
; ═══════════════════════════════════════════════════════════
.ifdef PLATFORM_M65
expr_eval32:
        lda #$80
        sta _ex_far             ; this evaluation takes 32 bits
.endif
.proc expr_eval
        jsr kernal_bank_out      ; (no-op inside an asm batch)
        jsr _expr_eval_inner
        pha                      ; save A across bank_in
        jsr kernal_bank_in
        pla
        rts
.endproc

; ── _expr_eval_inner / expr_eval_nb — the actual evaluator ──
; Runs with KERNAL banked out (or pre-banked by an outer batch).
; expr_eval_nb is the public alias for callers already banked out
; (mode_parse inside asm_line).
; Returns A = 0 (ZP), 1 (ABS), or 2+ (error).
; m65: a value outside -$FFFF..$FFFF is ERR_RANGE unless expr_eval32
; asked for 32 bits; a value inside keeps its low word for the 16-bit
; consumer (-1 is $FFFF, as on the c64).  The opt-in ends here.
expr_eval_nb:
.proc _expr_eval_inner
        lda #0
        sta expr_wide            ; start narrow
        sta _ex_depth
        sta expr_fwd
.ifdef PLATFORM_M65
        sta _ex_sp               ; the operand stack: empty
.endif
        jsr parse_expr           ; (the factor skips leading blanks)
        bcs @out                 ; A = the error
        lda #ERR_UNDEFINED       ; soft error: parsed through an
        bit expr_fwd             ; undefined symbol (expr_ptr is past
        bmi @out                 ; the whole expression)
.ifdef PLATFORM_M65
        bit _ex_far
        bmi @ok                  ; 32 bits asked for
        lda expr_val+2
        ora expr_val+3
        beq @ok                  ; 0 .. $FFFF
        lda expr_val+2           ; the caller's bank: its low word
        cmp expr_bank            ; (the same-bank rule)
        bne :+
        lda expr_val+3
        cmp expr_bank+1
        beq @ok
:       lda expr_val+2
        and expr_val+3
        cmp #$FF
        bne @range
        lda expr_val
        ora expr_val+1
        bne @ok                  ; -$FFFF .. -1
@range: lda #ERR_RANGE
        bne @out
.endif
@ok:    lda expr_wide
        ora expr_val+1
        beq @out                 ; A = RC_ZP: narrow, <= $FF
        lda #RC_ABS
@out:   sta last_err
.ifdef PLATFORM_M65
        ldx #0
        stx _ex_far              ; the opt-in lasts one evaluation
.endif
        rts
.endproc

; ═══════════════════════════════════════════════════════════
; The binary operators.  parse_expr / parse_add / parse_mul hand the
; operator Y at expr_ptr to _ex_binop, which keeps the left operand
; while it parses the right one a level tighter, then enters the
; operator through _ex_op_lo / _ex_op_hi (RTS dispatch).
; ═══════════════════════════════════════════════════════════
OP_AND = 0                      ; parse_expr's: the right operand a parse_add
OP_OR  = 1
OP_XOR = 2
OP_ADD = 3                      ; parse_add's: a parse_mul
OP_SUB = 4
OP_MUL = 5                      ; parse_mul's: a parse_factor
OP_DIV = 6
OP_SHL = 7                      ; two characters from here
OP_SHR = 8

.proc parse_expr
        jsr parse_add
        bcs @done
@op:    jsr skip_sp             ; A = the character
        ldy #OP_AND
        cmp #'&'
        beq @bin
        iny
        cmp #$5C                ; £ = OR (pound sign)
        beq @bin
        iny
        cmp #'^'
        beq @bin
        clc
@done:  rts
@bin:   jsr _ex_binop
        bcc @op
        rts
.endproc

.proc parse_add
        jsr parse_mul
        bcs @done
@op:    jsr skip_sp
        ldy #OP_ADD
        cmp #'+'
        beq @bin
        iny
        cmp #'-'
        beq @bin
        clc
@done:  rts
@bin:   jsr _ex_binop
        bcc @op
        rts
.endproc

; '*' alone (no operator context) = PC in parse_factor; here it is
; the binary multiply.
.proc parse_mul
        jsr parse_factor
        bcs @done
@op:    jsr skip_sp             ; A = the character, Y = 0
        iny                     ; Y = 1: the next character
        cmp #'*'
        beq @mul
        cmp #'/'
        beq @div
        cmp #'<'
        beq @shl
        cmp #'>'
        bne @done_clc
        cmp (expr_ptr),y        ; '>>'; a single > ends the expression
        bne @done_clc
        ldy #OP_SHR
        bne @bin
@shl:   cmp (expr_ptr),y        ; '<<'
        bne @done_clc
        ldy #OP_SHL
        bne @bin
@div:   cmp (expr_ptr),y        ; '//' starts a comment: not a divide
        beq @done_clc
        ldy #OP_DIV
        bne @bin
@mul:   ldy #OP_MUL
@bin:   jsr _ex_binop
        bcc @op
        rts
@done_clc:
        clc
@done:  rts
.endproc

; _ex_right — the right operand of the operator Y, a level tighter
_ex_right:
        cpy #OP_ADD
        bcc parse_add
        cpy #OP_MUL
        bcc parse_mul
        jmp parse_factor

; ── _ex_binop — the operator Y at expr_ptr: keep the left operand
;    (c64: on the hardware stack; m65: on the operand stack _ex_stk),
;    parse the right one a level tighter, take the left back into
;    _ex_tmp, merge the widths and run the operator (it returns to our
;    caller: expr_val the result, C=0; or C=1, A = the error) ──────
.proc _ex_binop
.ifdef PLATFORM_M65
        ldx _ex_sp
        cpx #EX_STK_SIZE        ; never at the depth limit; a guard
        bcc :+
        lda #ERR_OVERFLOW       ; C=1
        rts
:       tya
        sta _ex_stk,x           ; the operator
        lda expr_wide
        sta _ex_stk+1,x         ; the left operand's width
        lda expr_val
        sta _ex_stk+2,x
        lda expr_val+1
        sta _ex_stk+3,x
        lda expr_val+2
        sta _ex_stk+4,x
        lda expr_val+3
        sta _ex_stk+5,x
        txa
        adc #EX_ENTRY           ; C=0 from the cpx
        sta _ex_sp
.else
        lda expr_wide
        pha                     ; the left operand's width
        lda expr_val+1
        pha
        lda expr_val
        pha
        tya
        pha                     ; the operator
.endif
        cpy #OP_SHL
        bcc :+
        jsr _ex_adv_ptr         ; << >>: two characters
:       jsr _ex_adv_ptr         ; (the right operand's factor skips
        jsr _ex_right           ;   the blanks after the operator)
.ifdef PLATFORM_M65
        bcs @r                  ; the error in A
        lda _ex_sp
        sec
        sbc #EX_ENTRY
        sta _ex_sp
        tax
        lda _ex_stk+2,x
        sta _ex_tmp
        lda _ex_stk+3,x
        sta _ex_tmp+1
        lda _ex_stk+4,x
        sta _ex_tmp+2
        lda _ex_stk+5,x
        sta _ex_tmp+3
        ldy _ex_stk,x           ; the operator
        lda _ex_stk+1,x         ; the left operand's width
.else
        tax                     ; the error, if C=1
        pla
        tay                     ; the operator
        pla
        sta _ex_tmp
        pla
        sta _ex_tmp+1
        pla                     ; the left operand's width
        bcs @err
.endif
        ora expr_wide
        sta expr_wide
        lda _ex_op_hi,y
        pha
        lda _ex_op_lo,y
        pha
@r:     rts                     ; → the operator
.ifndef PLATFORM_M65
@err:   txa
        rts
.endif

.endproc

; The operators: _ex_tmp (left) op expr_val (right) → expr_val, then
; the result's class into expr_wide (_ex_class: C=0).
.proc _ex_ops
add:    jsr _ex_add
        jmp _ex_class
sub:    ldx #0
        sec
:       lda _ex_tmp,x
        sbc expr_val,x
        sta expr_val,x
        inx
        txa                     ; (no compare: C is the borrow)
        eor #EX_BYTES
        bne :-
        jmp _ex_class

; ── multiply: shift-and-add; the result wraps ──
mul:    ldx #EX_BYTES-1
:       lda expr_val,x
        sta _mul_tmp,x          ; the right operand, shifted right
        lda #0
        sta expr_val,x          ; the product
        dex
        bpl :-
        ldy #EX_BYTES*8
@ml:    EX_LSR _mul_tmp
        bcc :+
        jsr _ex_add             ; + the left operand, shifted left
:       EX_ASL _ex_tmp
        dey
        bne @ml
        jmp _ex_class

; ── divide: unsigned, shift-and-subtract; the remainder never needs
;    one more bit (it stays below the divisor) ──
div:    lda expr_val
  .repeat ::EX_BYTES-1, i
        ora expr_val+1+i
  .endrep
        bne :+
        lda #ERR_DIVZERO
        sec
        rts
:       lda #0
        ldx #EX_BYTES-1
:       sta _div_rem,x
        dex
        bpl :-
        ldy #EX_BYTES*8
@dl:    EX_ASL _ex_tmp          ; the dividend's top bit into the
        EX_ROL _div_rem         ; remainder; bit 0 takes the quotient
        ldx #0                  ; trial: remainder - divisor
        sec
:       lda _div_rem,x
        sbc expr_val,x
        sta _mul_tmp,x
        inx
        txa
        eor #EX_BYTES
        bne :-
        bcc @ds                 ; remainder < divisor
        ldx #EX_BYTES-1
:       lda _mul_tmp,x
        sta _div_rem,x
        dex
        bpl :-
        inc _ex_tmp             ; a quotient bit
@ds:    dey
        bne @dl
        beq _ex_tmp_val         ; always

; ── shifts: a count of EX_BYTES*8 or more shifts every bit out ──
shl:    jsr _ex_count
        beq _ex_tmp_val
:       EX_ASL _ex_tmp
        dex
        bne :-
        beq _ex_tmp_val         ; always
shr:    jsr _ex_count
        beq _ex_tmp_val
:       EX_LSR _ex_tmp
        dex
        bne :-
        ; fall through
.endproc

; _ex_tmp_val — expr_val := _ex_tmp, then _ex_class
_ex_tmp_val:
        ldx #EX_BYTES-1
:       lda _ex_tmp,x
        sta expr_val,x
        dex
        bpl :-
        bmi _ex_class           ; always

; the bitwise operators
_ex_and:
        ldx #EX_BYTES-1
:       lda _ex_tmp,x
        and expr_val,x
        sta expr_val,x
        dex
        bpl :-
        bmi _ex_class           ; always
_ex_or: ldx #EX_BYTES-1
:       lda _ex_tmp,x
        ora expr_val,x
        sta expr_val,x
        dex
        bpl :-
        bmi _ex_class           ; always
_ex_xor:
        ldx #EX_BYTES-1
:       lda _ex_tmp,x
        eor expr_val,x
        sta expr_val,x
        dex
        bpl :-
        ; fall through
; _ex_class — OR the class of expr_val into expr_wide: ABS above $FF
; (m65: FAR above $FFFF).  C=0.
_ex_class:
.ifdef PLATFORM_M65
        lda expr_val+2
        ora expr_val+3
        beq @n
        lda #EXPR_FAR
        bne @or
@n:
.endif
        lda expr_val+1
        beq @r
        lda #1
@or:    ora expr_wide
        sta expr_wide
@r:     clc
        rts

; _ex_add — expr_val += _ex_tmp; C = the carry out.  Clobbers A, X.
_ex_add:
        ldx #0
        clc
:       lda expr_val,x
        adc _ex_tmp,x
        sta expr_val,x
        inx
        txa
        eor #EX_BYTES
        bne :-
        rts

; _ex_count — the shift count expr_val, capped at EX_BYTES*8 (as many
; shifts clear every bit): X = it, Z = no shift.
_ex_count:
        ldx expr_val
        EX_HIGH expr_val
        bne @all
        cpx #EX_BYTES*8
        bcc @r
@all:   ldx #EX_BYTES*8
@r:     txa
        rts

; _ex_zero — expr_val := 0, _ex_digits := 0.  Clobbers A, X.
_ex_zero:
        lda #0
        sta _ex_digits
        ldx #EX_BYTES-1
:       sta expr_val,x
        dex
        bpl :-
        rts

.segment "RODATA"
_ex_op_lo:
        .byte <(_ex_and-1), <(_ex_or-1), <(_ex_xor-1)
        .byte <(_ex_ops::add-1), <(_ex_ops::sub-1), <(_ex_ops::mul-1)
        .byte <(_ex_ops::div-1), <(_ex_ops::shl-1), <(_ex_ops::shr-1)
_ex_op_hi:
        .byte >(_ex_and-1), >(_ex_or-1), >(_ex_xor-1)
        .byte >(_ex_ops::add-1), >(_ex_ops::sub-1), >(_ex_ops::mul-1)
        .byte >(_ex_ops::div-1), >(_ex_ops::shl-1), >(_ex_ops::shr-1)
.segment "CODE"

; _ex_lit_done — a literal's end: no digit is exp val; else its class
_ex_lit_done:
        lda _ex_digits
        bne _ex_class_j
_ex_expected:
        lda #ERR_EXPECTED
        sec
        rts
_ex_class_j:
        jmp _ex_class

.ifndef PLATFORM_M65
_ex_ovfl_adv:                   ; the c64 takes the offending digit
        jsr _ex_adv_ptr
.endif
_ex_ovfl:
        lda #ERR_OVERFLOW
        sec
        rts

; ═══════════════════════════════════════════════════════════
; parse_binary — after %: up to 16 digits (m65 32).  Width by value.
; The c64 takes a 17th digit, then answers ovfl; m65 refuses a 33rd.
; ═══════════════════════════════════════════════════════════
.proc parse_binary
        jsr _ex_zero
@loop:  jsr _ex_adv_ptr         ; past the %, then each digit
        PEEK_CHAR
        cmp #'0'
        beq @bit
        cmp #'1'
        bne _ex_lit_done
@bit:
.ifdef PLATFORM_M65
        ldx _ex_digits
        cpx #32
        bcs _ex_ovfl            ; a 33rd digit
.endif
        lsr                     ; '0' / '1': bit 0 into C
        EX_ROL expr_val         ; (c64: C = a 1 shifted out)
        bcs _ex_ovfl
        inc _ex_digits
.ifndef PLATFORM_M65
        lda _ex_digits
        cmp #17
        bcs _ex_ovfl_adv        ; a 17th digit
.endif
        bne @loop               ; always
.endproc

; ═══════════════════════════════════════════════════════════
; The literals.  parse_hex — after $: 1-4 hex digits (m65 1-8: 3-4
; wide, 5-8 FAR); 3+ digits are wide.  The c64 takes a fifth digit,
; then answers ovfl; m65 refuses a ninth.
; ═══════════════════════════════════════════════════════════
.proc parse_hex
        jsr _ex_zero
@loop:  jsr _ex_adv_ptr         ; past the $, then each digit
        PEEK_CHAR
        jsr hex_nybble
        bcs @done
.ifdef PLATFORM_M65
        ldx _ex_digits
        cpx #8
        bcs _ex_ovfl            ; a ninth digit
.endif
        ldx #4
:       EX_ASL expr_val
        dex
        bne :-
        ora expr_val
        sta expr_val
        inc _ex_digits
.ifndef PLATFORM_M65
        lda _ex_digits
        cmp #5
        bcs _ex_ovfl_adv        ; a fifth digit
.endif
        bne @loop               ; always
@done:  lda _ex_digits
        beq _ex_expected
        cmp #3
        bcc @narrow
        ldx #1
.ifdef PLATFORM_M65
        cmp #5
        bcc :+
        ldx #EXPR_FAR
:
.endif
        txa
        ora expr_wide
        sta expr_wide
@narrow:
        clc
        rts
.endproc

.proc _parse_factor_body
        jsr skip_sp             ; A = the character, Y = 0
        cmp #'$'
        beq parse_hex
        cmp #'%'
        beq parse_binary
        cmp #'('
        beq @paren
        cmp #'<'
        beq @lo_byte
        cmp #'>'
        beq @hi_byte
        cmp #'!'                ; NOT (complement)
        beq @complement
        cmp #'-'                ; unary minus (negate)
        beq @negate
        cmp #'*'
        beq @star
        cmp #'0'
        bcc @nondigit
        cmp #'9'+1
        bcs @chk_label
        jmp parse_decimal
@nondigit:
        cmp #'"'
        bne @chk_label
        jmp @chars
; ── * (program counter) ───────────────────────────────
@star:  jsr _ex_adv_ptr
        jsr _ex_zero            ; (m65: the upper word 0, flat)
        lda asm_pc
        sta expr_val
        lda asm_pc+1
        sta expr_val+1
        jmp _ex_class           ; wide if PC > $FF

; ── > (hi byte), < (lo byte) — narrow ────────────────
@hi_byte:
        jsr parse_factor_adv
        bcs @ret
        lda expr_val+1
        sta expr_val
        bcc @narrow             ; always
@lo_byte:
        jsr parse_factor_adv
        bcs @ret
@narrow:
        lda #0
        sta expr_val+1
.ifdef PLATFORM_M65
        sta expr_val+2
        sta expr_val+3
.endif
        sta expr_wide           ; < and > always produce ZP
        clc
@ret:   rts

; ── ( expr ) ──────────────────────────────────────────
@paren: jsr _ex_adv_ptr
        jsr parse_expr          ; (its factor skips the blanks)
        bcs @ret
        jsr skip_sp
        cmp #')'
        bne @err_paren
        jsr _ex_adv_ptr
        clc
        rts
@err_paren:
        lda #ERR_PAREN
        sec
        rts

; ── ! (complement / NOT) ──────────────────────────────
@complement:
        jsr parse_factor_adv
        bcs @ret                ; error: keep C=1 and the code in A
        ldx #EX_BYTES-1
:       lda expr_val,x
        eor #$FF
        sta expr_val,x
        dex
        bpl :-
        jmp _ex_class

; ── - (negate / unary minus): 0 - the value ──────────
@negate:
        jsr parse_factor_adv
        bcs @ret                ; error: keep C=1 and the code in A
        ldx #0
        sec
:       lda #0
        sbc expr_val,x
        sta expr_val,x
        inx
        txa
        eor #EX_BYTES
        bne :-
        jmp _ex_class

        ; a label: a letter (a shifted one $C1-$DA folded in place, as
        ; in the rest of the name; a `.name` local arrives scoped)
@chk_label:
        jsr fold_char_a
        cmp #$41
        bcc @err_expected
        cmp #$5B
        bcs @err_expected
        sta (expr_ptr),y        ; Y = 0
        bcc @label              ; always
@err_expected:
        jmp _ex_expected

; ── label ─────────────────────────────────────────────
@label: lda expr_ptr
        sta sym_name
        lda expr_ptr+1
        sta sym_name+1
@lscan: jsr _ex_adv_ptr
        PEEK_CHAR
        jsr is_ident            ; letters (folded), digits, '.'
        bcs @lend
        sta (expr_ptr),y        ; a shifted letter folded in place
        bcc @lscan              ; always
@lend:  pha                     ; End of identifier — NUL-terminate,
        lda #0                  ; lookup, restore
        sta (expr_ptr),y
        jsr sym_lookup
        pla
        ldy #0
        sta (expr_ptr),y
        bcs @err_undef
        ; sym_val, sym_wide, sym_fwd set by lookup.  A forward read
        ; (defined later in this pass) is wide: pass 0 sized it ABS.
.ifdef PLATFORM_M65
        ldx #3                  ; the symbol's 32 bits
:       lda sym_val,x
        sta expr_val,x
        dex
        bpl :-
.else
        lda sym_val
        sta expr_val
        lda sym_val+1
        sta expr_val+1
.endif
        lda sym_fwd
        ora expr_fwd
        sta expr_fwd
        lda sym_wide
        ora sym_fwd
        ora expr_wide
        sta expr_wide
.ifdef PLATFORM_M65
        jmp _ex_class           ; FAR when above $FFFF
.else
        clc
        rts
.endif

@err_undef:                     ; undefined: read as 0 (wide), note it,
        lda #$80                ; and parse on (expr.md § Undefined symbols)
        sta expr_fwd
        jsr _ex_zero
        lda #1
        sta expr_wide
        clc
        rts
; ── "c" "cc" "cccc" — characters (assembler_syntax.md § Numeric formats):
; their PETSCII codes, the first the low byte; one is ZP, two ABS, four
; FAR (c64: ovfl).  The first character after the quote is always one,
; so `"""` is the quote itself.  _ex_digits counts them.
@chars: jsr _ex_zero            ; expr_val and the count
@ch_adv:
        jsr _ex_adv_ptr         ; past the opening quote, a character
        PEEK_CHAR
        beq @ch_bad             ; the line ended: no closing quote
        ldx _ex_digits
        beq @ch_take            ; the first is always a character
        cmp #'"'
        beq @ch_close
        cpx #4
        bcs @ch_bad             ; a fifth
@ch_take:
.ifndef PLATFORM_M65
        cpx #2                  ; c64: two bytes of expr_val; the
        bcs @ch_count           ; count goes on, to tell 3, 4 and 5
.endif
        sta expr_val,x
@ch_count:
        inc _ex_digits
        bne @ch_adv             ; always
@ch_close:
        jsr _ex_adv_ptr         ; past the closing quote
        dex                     ; X = count - 1: 0, 1, (2: three), 3
        beq @ch_ok              ; one: ZP
        cpx #2
        beq @ch_bad             ; three
        bcc @ch_abs             ; two: ABS
.ifdef PLATFORM_M65
        ldx #EXPR_FAR           ; four: FAR
.else
        lda #ERR_OVERFLOW       ; four: 32 bits, the c64's are 16
        rts                     ; (C=1 from the cpx)
.endif
@ch_abs:
        txa                     ; c64: X = 1 here; m65: 1 or EXPR_FAR
        ora expr_wide
        sta expr_wide
@ch_ok: clc
        rts
@ch_bad:
        jmp _ex_expected

.endproc

; ═══════════════════════════════════════════════════════════
; parse_decimal — bare digits (the first one at expr_ptr), up to $FFFF
; (m65 $FFFFFFFF).  Width by value.  m65: a flat literal H.AAAA first
; (_ex_flat), as it begins with a digit.
; ═══════════════════════════════════════════════════════════
.proc parse_decimal
.ifdef PLATFORM_M65
        jsr _ex_flat
        bcs :+
        rts                     ; C=0: a flat literal
:
.endif
        jsr _ex_zero
@loop:  PEEK_CHAR
        cmp #'0'
        bcc @done
        cmp #'9'+1
        bcs @done
        and #$0F                ; the digit
        pha
        ldx #EX_BYTES-1         ; val = val * 10 = (val * 4 + val) * 2
:       lda expr_val,x
        sta _ex_tmp,x
        dex
        bpl :-
        jsr @shl1
        bcs @ovfl_pla
        jsr @shl1
        bcs @ovfl_pla
        jsr _ex_add
        bcs @ovfl_pla
        jsr @shl1
        bcs @ovfl_pla
        pla                     ; val += digit
        adc expr_val            ; C=0
        sta expr_val
        bcc @next
  .repeat ::EX_BYTES-1, i
        inc expr_val+1+i
        bne @next
  .endrep
        beq @ovfl               ; carried out of the top bit
@ovfl_pla:
        pla
@ovfl:  jmp _ex_ovfl
@next:  jsr _ex_adv_ptr
        jmp @loop
@done:  jmp _ex_class
@shl1:  EX_ASL expr_val
        rts
.endproc

; ═══════════════════════════════════════════════════════════
; parse_factor — single value or unary operator
;   Depth guard: every '(' and unary prefix recurses through here,
;   so counting entries bounds the recursion (and its stack use) at
;   EXPR_MAX_DEPTH levels; one more returns ERR_OVERFLOW.  `dec`
;   keeps the body's A and C.  parse_factor_adv first steps past a
;   prefix character.
; ═══════════════════════════════════════════════════════════
parse_factor_adv:
        jsr _ex_adv_ptr
parse_factor:
        inc _ex_depth
        lda _ex_depth
        cmp #EXPR_MAX_DEPTH+2   ; levels above the innermost value
        bcs @deep
        jsr _parse_factor_body
        dec _ex_depth
        rts
@deep:  lda #ERR_OVERFLOW        ; C=1 from the cmp
        rts

.ifdef PLATFORM_M65
; ═══════════════════════════════════════════════════════════
; _ex_flat — a flat literal at expr_ptr (repl.md § Banks): one to four
; hex digits valued up to $FFF (the bank word), a dot, exactly four
; hex digits.  C=0: parsed — expr_val = the 28-bit address, FAR,
; expr_ptr past it.  C=1: not that shape (expr_ptr kept; the caller
; reads a decimal).  The first character is a digit (the caller's).
; ═══════════════════════════════════════════════════════════
.proc _ex_flat
        jsr _ex_zero
        tay                     ; Y = 0
@bank:  lda (expr_ptr),y
        jsr hex_nybble
        bcs @dot
        cpy #4
        bcs @no                 ; a fifth digit
        ldx #4
:       asl expr_val+2
        rol expr_val+3
        dex
        bne :-
        ora expr_val+2
        sta expr_val+2
        iny
        bne @bank               ; always
@dot:   lda expr_val+3
        cmp #$10
        bcs @no                 ; above $FFF
        lda (expr_ptr),y
        cmp #'.'
        bne @no
        lda #4
        sta _ex_digits
@off:   iny
        lda (expr_ptr),y
        jsr hex_nybble
        bcs @no
        ldx #4
:       asl expr_val
        rol expr_val+1
        dex
        bne :-
        ora expr_val
        sta expr_val
        dec _ex_digits
        bne @off
        iny
        lda (expr_ptr),y
        jsr hex_nybble
        bcc @no                 ; a fifth offset digit
        jsr expr_add_y          ; past the literal
        lda #EXPR_FAR
        ora expr_wide
        sta expr_wide
        clc
        rts
@no:    sec
        rts
.endproc
.endif

; ═══════════════════════════════════════════════════════════
; hex_nybble — A = char → 0-15 (C=0) or C=1 if not hex: 0-9 and a-f
; as typed unshifted ($41-$46, or ASCII $61-$66)
; ═══════════════════════════════════════════════════════════
.proc hex_nybble
        cmp #$3A                ; '9'+1
        bcs @letter
        sbc #$2F                ; C=0: A - '0'; below '0' wraps high
        cmp #10                 ; C=0: a digit
        rts
@letter:
        ora #$20                ; fold uppercase $41-$46 → $61-$66
        sbc #$61                ; C=1: A - 'a'
        cmp #6
        bcs @r                  ; not a-f
        adc #10                 ; C=0
@r:     rts
.endproc

; ═══════════════════════════════════════════════════════════
; fold_char_a — fold PETSCII shifted uppercase $C1-$DA to plain
; uppercase $41-$5A.  In/out: A; keeps X, Y.
; is_ident — C=0 iff A (folded, returned in A) is an identifier
; character: a letter, a digit or '.'.  Keeps X, Y.
; ═══════════════════════════════════════════════════════════
fold_char_a:
        cmp #$C1
        bcc @r
        cmp #$DB
        bcs @r
        sbc #$7F                ; C=0: A - $80
@r:     rts

is_ident:
        jsr fold_char_a
        cmp #$41
        bcc @chkd
        cmp #$5B
        bcc @yes
@chkd:  cmp #$30
        bcc @chkp
        cmp #$3A
        bcc @yes
@chkp:  cmp #$2E
        beq @yes
        sec
        rts
@yes:   clc
        rts

.ifdef PLATFORM_M65
; ═══════════════════════════════════════════════════════════
; expr_reset — no bank, no 32-bit opt-in: after RESTORE abandoned an
; assembly or an evaluation (main.md § refresh_body).  Clobbers A.
; ═══════════════════════════════════════════════════════════
.proc expr_reset
        lda #0
        sta _ex_far
        sta expr_bank
        sta expr_bank+1
        rts
.endproc
.endif

; ═══════════════════════════════════════════════════════════
; expr_error_str — return pointer to error string
; ═══════════════════════════════════════════════════════════
.proc expr_error_str
        ldx last_err
        cpx #ERR_LAST+1         ; the valid codes
        bcc :+
        ldx #0
:       lda err_str_lo,x
        pha
        lda err_str_hi,x
        tax
        pla
        rts
.endproc
